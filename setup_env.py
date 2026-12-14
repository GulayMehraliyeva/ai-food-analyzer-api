"""Create or normalize private configuration without printing secrets."""
from pathlib import Path
import argparse
import secrets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--final-defaults', action='store_true', help='Select hosted Gemma and final timeouts; preserve credentials.')
    args = parser.parse_args()
    path = Path(__file__).resolve().parent / '.env'
    template = path.with_name('.env.example')
    def parse(text):
        result = {}
        for line in text.splitlines():
            if line.strip() and not line.lstrip().startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                result[k.strip()] = v.strip()
        return result
    defaults = parse(template.read_text(encoding='utf-8'))
    existing = path.exists()
    old = parse(path.read_text(encoding='utf-8-sig')) if existing else {}
    values = {**defaults, **{k:v for k,v in old.items() if not k.startswith(('KAGGLE_', 'DEEPSEEK_'))}}
    if args.final_defaults:
        for k in ('AI_PROVIDER','GEMINI_MODEL','GEMINI_FALLBACK_MODELS','AI_TIMEOUT_SECONDS','ANALYSIS_TIMEOUT_SECONDS','USDA_TIMEOUT_SECONDS'):
            values[k] = defaults[k]
    for k in ('JWT_SECRET','WATCHDOG_TOKEN'):
        if len(values[k]) < 32 or values[k].startswith('YOUR_'):
            values[k] = secrets.token_urlsafe(48)
    if not values['POSTGRES_PASSWORD'] or values['POSTGRES_PASSWORD'].startswith('YOUR_'):
        if existing:
            raise SystemExit('Existing .env has no usable database password. Restore the actual password before continuing; do not delete volumes.')
        values['POSTGRES_PASSWORD'] = secrets.token_urlsafe(32)
    path.write_text('# Private configuration — never commit.\n' + ''.join(f'{k}={v}\n' for k,v in values.items()), encoding='utf-8')
    print('Private .env ready. Fill in Google and USDA keys. Database password preserved if previously configured.')

if __name__ == '__main__':
    main()
