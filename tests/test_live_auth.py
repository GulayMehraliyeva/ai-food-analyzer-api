import time
import jwt
import pytest
from app import accounts
from app.main import app

class Pool:
    def __init__(self): self.rows={}
    async def fetchrow(self,sql,*args):
        if sql.startswith('INSERT'):
            id,email,name,password_hash,role=args
            if email in self.rows: return None
            row=dict(id=id,email=email,name=name,password_hash=password_hash,role=role)
            self.rows[email]=row
            return row
        if 'email=$1' in sql: return self.rows.get(args[0])
        return next((r for r in self.rows.values() if r['id']==args[0]),None)

@pytest.fixture
def live(client,monkeypatch):
    monkeypatch.setenv('JWT_SECRET','s'*48)
    monkeypatch.setenv('WATCHDOG_TOKEN','w'*48)
    app.state.account_pool=Pool()
    yield client
    app.state.account_pool=None

def test_register_login_roles(live):
    body=dict(name='Test User',email='Test@example.com',password='long-test-password')
    r=live.post('/api/v1/auth/register',json=body)
    assert r.status_code==201,r.text
    data=r.json()['data']; assert data['user']['role']=='user'
    assert 'password_hash' not in data['user']
    assert app.state.account_pool.rows['test@example.com']['password_hash'].startswith('$argon2id$')
    token=data['accessToken']; headers={'Authorization':'Bearer '+token}
    assert live.get('/api/v1/auth/me',headers=headers).status_code==200
    assert live.get('/api/v1/monitoring',headers=headers).status_code==403
    assert live.get('/api/v1/meals',headers=headers).status_code==200
    assert live.post('/api/v1/auth/register',json=body).status_code==409
    assert live.post('/api/v1/auth/register',json={**body,'role':'admin'}).status_code==400
    assert live.post('/api/v1/auth/login',json={'email':body['email'],'password':'wrong'}).status_code==401
    assert live.post('/api/v1/auth/login',json={'email':body['email'],'password':body['password']}).status_code==200
    app.state.account_pool.rows['test@example.com']['role']='admin'
    assert live.get('/api/v1/monitoring',headers=headers).status_code==200

def test_invalid_tokens(live):
    for token in ('user-a-token','bad','w'*48):
        assert live.get('/api/v1/meals',headers={'Authorization':'Bearer '+token}).status_code==401
    assert live.get('/api/v1/monitoring',headers={'Authorization':'Bearer '+'w'*48}).status_code==200
    claims=dict(sub='x',role='admin',iat=int(time.time())-100,exp=int(time.time())-1,iss=accounts.ISSUER,aud=accounts.AUDIENCE)
    expired=jwt.encode(claims,accounts.secret(),algorithm='HS256')
    assert live.get('/api/v1/meals',headers={'Authorization':'Bearer '+expired}).status_code==401
