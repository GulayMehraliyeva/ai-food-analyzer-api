"""Create private local configuration. Never print or overwrite existing credentials."""
from pathlib import Path
import argparse
import secrets

parser=argparse.ArgumentParser()
parser.add_argument('--final-defaults',action='store_true',help='Set final tested-model choices and timeout defaults, preserving credentials and DB password.')
args=parser.parse_args()
p=Path('.env')
existing=p.exists()
lines=(p.read_text() if existing else Path('.env.example').read_text()).splitlines()
def get(key):
    return next((line.split('=',1)[1] for line in lines if line.startswith(key+'=')),None)
def set_value(key,value):
    lines[:]=[line for line in lines if not line.startswith(key+'=')]
    lines.append(key+'='+value)
for key in ('JWT_SECRET','WATCHDOG_TOKEN'):
    if len(get(key) or '')<32: set_value(key,secrets.token_urlsafe(48))
if not get('POSTGRES_PASSWORD'):
    if existing and get('POSTGRES_PASSWORD') is None:
        # Prior Compose default used this password. Keep volume access on upgrade.
        set_value('POSTGRES_PASSWORD','food')
        print('Preserved legacy database default. Use a strong password for new databases.')
    else:
        set_value('POSTGRES_PASSWORD',secrets.token_urlsafe(32))
for key,value in {'GEMINI_MODEL':'gemini-3.1-flash-lite','GEMINI_FALLBACK_MODELS':'gemini-3.5-flash-lite','AI_TIMEOUT_SECONDS':'5','USDA_TIMEOUT_SECONDS':'4','ANALYSIS_TIMEOUT_SECONDS':'15','NUTRITION_CACHE_TTL_SECONDS':'86400'}.items():
    if args.final_defaults or not get(key): set_value(key,value)
p.write_text('\n'.join(lines)+'\n')
print('Private environment ready. Existing API keys, signing secrets and database password preserved when present.')
