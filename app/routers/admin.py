"""Dedicated, server-authorized administration of accounts and system-wide totals."""
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, StrictBool

from app import accounts
from app.auth import User, get_current_user
from app.config import API_PREFIX
from app.errors import ApiError, ErrorCode, success_response
from app.monitoring import monitor

router = APIRouter(prefix=f"{API_PREFIX}/admin", tags=["Administration"])


async def require_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise ApiError(403, ErrorCode.FORBIDDEN, "Administrator access required.")
    return user


def account_pool(request: Request):
    pool = getattr(request.app.state, "account_pool", None)
    if pool is None:
        raise ApiError(503, ErrorCode.SERVICE_UNAVAILABLE, "Account database is unavailable.")
    return pool


def account_info(row):
    # Whitelist fields; never serialize a password hash or credentials.
    return {"id": row["id"], "name": row["name"], "email": row["email"],
            "role": row["role"], "isActive": row["is_active"],
            "createdAt": row["created_at"].isoformat(), "mealCount": row["meal_count"]}


OVERVIEW_SQL = """SELECT
 (SELECT count(*) FROM accounts) AS accounts,
 (SELECT count(*) FROM accounts WHERE is_active) AS active_accounts,
 (SELECT count(*) FROM accounts WHERE NOT is_active) AS suspended_accounts,
 (SELECT count(*) FROM accounts WHERE role='admin') AS admins,
 count(*) AS meals,
 count(*) FILTER (WHERE status='analyzed') AS analyzed_meals,
 count(*) FILTER (WHERE status='unknown') AS unknown_meals,
 count(*) FILTER (WHERE status='analyzed' AND ingredients @> '[{"source":"ai-estimate"}]'::jsonb) AS estimated_meals
 FROM meals"""


@router.get("/overview", summary="System-wide account and meal totals")
async def overview(request: Request, user: User = Depends(require_admin)):
    row = await accounts.query(account_pool(request), OVERVIEW_SQL)
    return success_response("Administration overview.", {
        "accounts": row["accounts"], "activeAccounts": row["active_accounts"],
        "suspendedAccounts": row["suspended_accounts"], "admins": row["admins"],
        "meals": row["meals"], "analyzedMeals": row["analyzed_meals"],
        "unknownMeals": row["unknown_meals"], "estimatedMeals": row["estimated_meals"],
    })


# Literal substring search, not SQL wildcard matching. Parameters are bound by asyncpg.
ACCOUNT_FILTER = """WHERE ($1='' OR strpos(lower(a.name),$1)>0 OR strpos(lower(a.email),$1)>0)
 AND ($2='all' OR ($2='active' AND a.is_active) OR ($2='suspended' AND NOT a.is_active))"""
ACCOUNT_COLUMNS = """a.id,a.name,a.email,a.role,a.is_active,a.created_at,
 (SELECT count(*) FROM meals m WHERE m.owner_id=a.id) AS meal_count"""


@router.get("/users", summary="Search and paginate registered accounts")
async def list_users(request: Request, page: int = Query(1, ge=1, le=1000000),
                     perPage: int = Query(10, ge=1, le=50),
                     search: str = Query("", max_length=100),
                     status: str = Query("all", pattern="^(all|active|suspended)$"),
                     user: User = Depends(require_admin)):
    pool = account_pool(request)
    needle = search.strip().lower()
    try:
        # Count and page share the same read snapshot, including the per-account counts.
        async with pool.acquire() as conn:
            async with conn.transaction(isolation="repeatable_read", readonly=True):
                total = await conn.fetchval("SELECT count(*) FROM accounts a " + ACCOUNT_FILTER, needle, status)
                rows = await conn.fetch("SELECT " + ACCOUNT_COLUMNS + " FROM accounts a " + ACCOUNT_FILTER +
                                        " ORDER BY a.created_at DESC,a.id LIMIT $3 OFFSET $4",
                                        needle, status, perPage, (page-1)*perPage)
    except Exception as exc:
        monitor.record_db_error()
        raise ApiError(503, ErrorCode.SERVICE_UNAVAILABLE, "Account database is unavailable.") from exc
    return success_response("Registered accounts.", [account_info(row) for row in rows], meta={
        "page": page, "perPage": perPage, "total": total, "totalPages": (total+perPage-1)//perPage,
    })


class AccountStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    isActive: StrictBool


@router.patch("/users/{account_id}/status", summary="Suspend or reactivate a regular account")
async def set_account_status(account_id: str, body: AccountStatus, request: Request,
                             user: User = Depends(require_admin)):
    pool = account_pool(request)
    # Never suspend an administrator, including the current administrator. No role editing.
    if account_id == user.id:
        raise ApiError(403, ErrorCode.FORBIDDEN, "You cannot suspend or modify your own administrator account.")
    row = await accounts.query(pool, """WITH changed AS (
        UPDATE accounts SET is_active=$2 WHERE id=$1 AND role='user'
        RETURNING id,name,email,role,is_active,created_at)
        SELECT c.*, (SELECT count(*) FROM meals m WHERE m.owner_id=c.id) AS meal_count FROM changed c""",
        account_id, body.isActive)
    if row is None:
        existing = await accounts.query(pool, "SELECT role FROM accounts WHERE id=$1", account_id)
        if existing is None:
            raise ApiError(404, ErrorCode.NOT_FOUND, "Account not found.")
        raise ApiError(403, ErrorCode.FORBIDDEN, "Administrator accounts cannot be suspended or modified here.")
    return success_response("Account reactivated." if body.isActive else "Account suspended.", account_info(row))
