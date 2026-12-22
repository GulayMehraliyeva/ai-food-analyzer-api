"""Persistent accounts, password hashing and signed, expiring access tokens."""
import asyncio
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from app.errors import ApiError, ErrorCode
from app.monitoring import monitor

hasher = PasswordHasher()
DUMMY_HASH = hasher.hash('not-a-real-account-password')
ISSUER = 'ai-food-analyzer'
AUDIENCE = 'food-analyzer-api'
TTL = 3600
SCHEMA = '''CREATE TABLE IF NOT EXISTS accounts (
 id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
 password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('user','admin')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 is_active BOOLEAN NOT NULL DEFAULT TRUE);
 ALTER TABLE accounts ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;'''

def secret():
    value = os.environ.get('JWT_SECRET','')
    if len(value) < 32:
        raise RuntimeError('JWT_SECRET must have at least 32 characters')
    return value

def normalize_email(email):
    value = email.strip().lower()
    if len(value)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',value):
        raise ApiError(400, ErrorCode.VALIDATION_ERROR, 'Enter a valid email address.')
    return value

def public(row):
    return {k: row[k] for k in ('id','email','name','role')}

def issue(row):
    now = datetime.now(timezone.utc)
    return jwt.encode({'sub':row['id'],'role':row['role'],'iat':now,'exp':now+timedelta(seconds=TTL),'iss':ISSUER,'aud':AUDIENCE},secret(),algorithm='HS256')

def decode(token):
    return jwt.decode(token,secret(),algorithms=['HS256'],issuer=ISSUER,audience=AUDIENCE,options={'require':['sub','role','iat','exp','iss','aud']})

async def query(pool, sql, *args):
    if pool is None:
        raise ApiError(503,ErrorCode.SERVICE_UNAVAILABLE,'Account database is unavailable.')
    try:
        return await pool.fetchrow(sql,*args)
    except Exception as exc:
        monitor.record_db_error()
        raise ApiError(503,ErrorCode.SERVICE_UNAVAILABLE,'Account database is unavailable.') from exc

async def create(pool,email,name,password,role='user'):
    email=normalize_email(email)
    name=name.strip()
    if not 1<=len(name)<=100 or not 12<=len(password)<=128:
        raise ApiError(400,ErrorCode.VALIDATION_ERROR,'Name must be 1–100 characters and password 12–128 characters.')
    hashed=await asyncio.to_thread(hasher.hash,password)
    row=await query(pool,'''INSERT INTO accounts(id,email,name,password_hash,role) VALUES($1,$2,$3,$4,$5) ON CONFLICT(email) DO NOTHING RETURNING *''',str(uuid.uuid4()),email,name,hashed,role)
    if row is None:
        raise ApiError(409,ErrorCode.CONFLICT,'An account with this email already exists.')
    return row

async def authenticate(pool,email,password):
    row=await query(pool,'SELECT * FROM accounts WHERE email=$1',normalize_email(email))
    try:
        valid=await asyncio.to_thread(hasher.verify,row['password_hash'] if row else DUMMY_HASH,password)
    except VerificationError:
        valid=False
    if not row or not valid or not row.get('is_active', True):
        raise ApiError(401,ErrorCode.UNAUTHORIZED,'Incorrect email or password.')
    return row
