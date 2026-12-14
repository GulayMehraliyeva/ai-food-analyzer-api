import time
import hashlib
from collections import defaultdict, deque
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from app import accounts
from app.auth import get_current_user, User
from app.config import API_PREFIX
from app.errors import success_response, ApiError

router=APIRouter(prefix=API_PREFIX+'/auth',tags=['Authentication'])
class Login(BaseModel):
    model_config=ConfigDict(extra='forbid')
    email: str=Field(max_length=254)
    password: str=Field(min_length=1,max_length=128)
class Register(Login):
    name: str=Field(min_length=1,max_length=100)


def throttle(request, operation, email):
    """Bound expensive Argon2 work and repeated authentication attempts."""
    now = time.monotonic()
    buckets = getattr(request.app.state, "auth_buckets", None)
    if buckets is None:
        buckets = request.app.state.auth_buckets = {}
    # Nginx may share the proxy IP; keep a generous IP limit and a tighter account limit.
    identity = hashlib.sha256(email.strip().lower().encode()).hexdigest()
    host = request.client.host if request.client else "unknown"
    limits = [(f"{operation}:account:{identity}", 10 if operation == "login" else 5, 300),
              (f"{operation}:host:{host}", 60 if operation == "login" else 20, 60)]
    for key in list(buckets):
        if not buckets[key] or now-buckets[key][-1] > 300:
            buckets.pop(key, None)
    if len(buckets) > 4096:
        raise ApiError(429, "RATE_LIMITED", "Too many authentication attempts. Try again later.", headers={"Retry-After":"60"})
    for key, limit, seconds in limits:
        q = buckets.setdefault(key, deque())
        while q and now-q[0] >= seconds:
            q.popleft()
        if len(q) >= limit:
            raise ApiError(429, "RATE_LIMITED", "Too many authentication attempts. Try again later.", headers={"Retry-After":str(seconds)})
    for key, _, _ in limits:
        buckets[key].append(now)

def session(row):
    return {'accessToken':accounts.issue(row),'tokenType':'Bearer','expiresIn':accounts.TTL,'user':accounts.public(row)}

@router.post('/register',status_code=201)
async def register(body:Register,request:Request):
    throttle(request, "register", body.email)
    row=await accounts.create(request.app.state.account_pool,body.email,body.name,body.password)
    return success_response('Account created.',session(row),status_code=201)

@router.post('/login')
async def login(body:Login,request:Request):
    throttle(request, "login", body.email)
    row=await accounts.authenticate(request.app.state.account_pool,body.email,body.password)
    return success_response('Signed in.',session(row))

@router.get('/me')
async def me(request:Request,user:User=Depends(get_current_user)):
    row=await accounts.query(request.app.state.account_pool,'SELECT * FROM accounts WHERE id=$1',user.id)
    if row is None:
        from app.errors import ApiError, ErrorCode
        raise ApiError(401,ErrorCode.INVALID_TOKEN,'Account no longer exists.')
    return success_response('Current account.',accounts.public(row))
