"""Run inside backend container: python -m scripts.create_admin"""
import asyncio
import getpass
import os

from dotenv import load_dotenv

load_dotenv()


from app import accounts, db
from app.errors import ApiError






async def main():
    email=input('Admin email: ')
    name=input('Admin name: ')
    password=getpass.getpass('Password (at least 12 characters): ')
    if password!=getpass.getpass('Confirm password: '):
        raise SystemExit('Passwords do not match.')
    pool=await db.create_pool(os.environ['DATABASE_URL'])
    try:
        await pool.execute(accounts.SCHEMA)
        await accounts.create(pool,email,name,password,'admin')
        print('Administrator created. Sign in through the website.')
    except ApiError as exc:
        raise SystemExit(exc.message)
    finally:
        await pool.close()

if __name__=='__main__': asyncio.run(main())
