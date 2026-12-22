"""Admin API regression tests: real auth/router logic with a controlled database double."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import pytest

from app import accounts
from app.main import app
from app.routers.admin import OVERVIEW_SQL


class AdminPool:
    def __init__(self):
        self.rows = {}
        self.meal_counts = {"regular": 2, "second": 1, "admin": 0, "other-admin": 0}
        self.fail = False
        for identifier, email, name, role in [
            ("regular", "regular@example.com", "Regular User", "user"),
            ("second", "second@example.com", "Second User", "user"),
            ("admin", "admin@example.com", "Admin", "admin"),
            ("other-admin", "other@example.com", "Other Admin", "admin"),
        ]:
            self.rows[identifier] = dict(id=identifier, email=email, name=name, role=role,
                                        is_active=True, password_hash=accounts.hasher.hash('test-password-123'),
                                        created_at=datetime(2026, 12, 14, tzinfo=timezone.utc))
        self.rows['second']['is_active'] = False

    def check(self):
        if self.fail:
            raise RuntimeError('database failure')

    @asynccontextmanager
    async def acquire(self):
        self.check()
        yield self

    @asynccontextmanager
    async def transaction(self, **kwargs):
        assert kwargs == {'isolation': 'repeatable_read', 'readonly': True}
        yield

    def filtered(self, search, status):
        return sorted([row for row in self.rows.values()
                       if (search in row['name'].lower() or search in row['email'].lower())
                       and (status == 'all' or row['is_active'] == (status == 'active'))], key=lambda row: row['id'])

    async def fetchval(self, sql, search, status):
        self.check()
        assert 'count(*)' in sql and '$1' in sql and '$2' in sql
        return len(self.filtered(search, status))

    async def fetch(self, sql, search, status, limit, offset):
        self.check()
        assert 'LIMIT $3 OFFSET $4' in sql
        assert 'password_hash' not in sql
        return [dict(row, meal_count=self.meal_counts[row['id']]) for row in self.filtered(search,status)[offset:offset+limit]]

    async def fetchrow(self, sql, *args):
        self.check()
        if sql == OVERVIEW_SQL:
            return dict(accounts=len(self.rows),active_accounts=sum(r['is_active'] for r in self.rows.values()),
                        suspended_accounts=sum(not r['is_active'] for r in self.rows.values()),
                        admins=sum(r['role']=='admin' for r in self.rows.values()), meals=sum(self.meal_counts.values()),
                        analyzed_meals=2,unknown_meals=1,estimated_meals=1)
        if sql.startswith('WITH changed'):
            identifier, active = args
            assert "role='user'" in sql
            row = self.rows.get(identifier)
            if row is None or row['role'] != 'user':
                return None
            row['is_active'] = active
            return dict(row, meal_count=self.meal_counts[identifier])
        if 'email=$1' in sql:
            return next((r for r in self.rows.values() if r['email']==args[0]),None)
        return self.rows.get(args[0])


@pytest.fixture
def admin_env(client, monkeypatch):
    monkeypatch.setenv('JWT_SECRET', 's'*48)
    monkeypatch.setenv('WATCHDOG_TOKEN', 'w'*48)
    pool = AdminPool()
    app.state.account_pool = pool
    def auth(id):
        return {'Authorization': 'Bearer '+accounts.issue(pool.rows[id])}
    yield client, pool, auth
    app.state.account_pool = None


@pytest.mark.parametrize('path', ['/overview','/users'])
def test_admin_reads_require_role(admin_env, path):
    client, _, auth = admin_env
    url='/api/v1/admin'+path
    assert client.get(url).status_code == 401
    assert client.get(url,headers=auth('regular')).status_code == 403
    assert client.get(url,headers={'Authorization':'Bearer '+'w'*48}).status_code == 401
    assert client.get(url,headers=auth('admin')).status_code == 200


def test_admin_overview_counts(admin_env):
    client, _, auth = admin_env
    response=client.get('/api/v1/admin/overview',headers=auth('admin'))
    assert response.json()['data']==dict(accounts=4,activeAccounts=3,suspendedAccounts=1,admins=2,meals=3,analyzedMeals=2,unknownMeals=1,estimatedMeals=1)
    assert response.headers['cache-control']=='no-store'


def test_admin_user_list_search_status_pagination_and_no_secrets(admin_env):
    client, _, auth=admin_env
    headers=auth('admin')
    response=client.get('/api/v1/admin/users?perPage=2&page=2',headers=headers)
    assert response.status_code==200
    assert response.headers['cache-control']=='no-store'
    assert response.json()['meta']==dict(page=2,perPage=2,total=4,totalPages=2)
    assert len(response.json()['data'])==2
    response=client.get('/api/v1/admin/users?search=REGULAR&status=active',headers=headers)
    row=response.json()['data'][0]
    assert row['id']=='regular' and row['mealCount']==2 and row['isActive'] is True
    assert set(row)=={'id','name','email','role','isActive','createdAt','mealCount'}
    assert 'password_hash' not in response.text and 'test-password' not in response.text
    response=client.get('/api/v1/admin/users?status=suspended',headers=headers)
    assert [r['id'] for r in response.json()['data']]==['second']
    assert client.get('/api/v1/admin/users?search=%25',headers=headers).json()['data']==[]


@pytest.mark.parametrize('query',['perPage=51','page=0','status=bad'])
def test_admin_rejects_invalid_list_parameters(admin_env, query):
    client, _, auth=admin_env
    assert client.get('/api/v1/admin/users?'+query,headers=auth('admin')).status_code==400


def test_admin_suspension_blocks_login_and_existing_token_without_deleting_meals(admin_env):
    client,pool,auth=admin_env
    admin=auth('admin'); regular=auth('regular')
    path='/api/v1/admin/users/regular/status'
    assert client.get('/api/v1/auth/me',headers=regular).status_code==200
    response=client.patch(path,headers=admin,json={'isActive':False})
    assert response.status_code==200 and response.json()['data']['isActive'] is False
    assert response.json()['data']['mealCount']==2
    assert pool.meal_counts['regular']==2
    assert client.get('/api/v1/auth/me',headers=regular).status_code==401
    assert client.get('/api/v1/meals',headers=regular).status_code==401
    body={'email':'regular@example.com','password':'test-password-123'}
    assert client.post('/api/v1/auth/login',json=body).status_code==401
    response=client.patch(path,headers=admin,json={'isActive':True})
    assert response.status_code==200 and response.json()['data']['isActive'] is True
    login=client.post('/api/v1/auth/login',json=body)
    assert login.status_code==200
    fresh={'Authorization':'Bearer '+login.json()['data']['accessToken']}
    assert client.get('/api/v1/auth/me',headers=fresh).status_code==200


def test_admin_status_write_requires_role_and_protects_admins(admin_env):
    client,pool,auth=admin_env
    path='/api/v1/admin/users/'
    assert client.patch(path+'regular/status',json={'isActive':False}).status_code==401
    assert client.patch(path+'regular/status',headers=auth('regular'),json={'isActive':False}).status_code==403
    assert client.patch(path+'regular/status',headers={'Authorization':'Bearer '+'w'*48},json={'isActive':False}).status_code==401
    for target in ('admin','other-admin'):
        assert client.patch(path+target+'/status',headers=auth('admin'),json={'isActive':False}).status_code==403
        assert pool.rows[target]['is_active']
    assert client.patch(path+'missing/status',headers=auth('admin'),json={'isActive':False}).status_code==404
    assert pool.rows['regular']['is_active']


@pytest.mark.parametrize('body',[{}, {'isActive':'false'}, {'isActive':False,'role':'admin'}])
def test_admin_status_strict_schema(admin_env,body):
    client, pool, auth=admin_env
    assert client.patch('/api/v1/admin/users/regular/status',headers=auth('admin'),json=body).status_code==400
    assert pool.rows['regular']['is_active']


def test_admin_no_account_database(client):
    from tests.conftest import ADMIN
    for path in ('/users','/overview'):
        assert client.get('/api/v1/admin'+path,headers=ADMIN).status_code==503


def test_admin_query_failure_is_controlled(admin_env,monkeypatch):
    # Keep authentication operational while simulating the account list's DB failure.
    client,pool,auth=admin_env
    async def broken(*args,**kwargs):
        raise RuntimeError('private DB error')
    monkeypatch.setattr(pool,'fetch',broken)
    response=client.get('/api/v1/admin/users',headers=auth('admin'))
    assert response.status_code==503 and 'private DB error' not in response.text
