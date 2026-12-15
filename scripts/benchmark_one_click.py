"""Measure live end-to-end one-click results (including save), without inventing accuracy labels."""
import argparse
import getpass
import json
import math
import mimetypes
import statistics
import time
from pathlib import Path
import httpx


def summarize(rows):
    times = sorted(r['seconds'] for r in rows)
    successful = [r for r in rows if r.get('status') == 'analyzed']
    return {
        'photos': len(rows), 'successful_saved_meals': len(successful),
        'unknown_saved': sum(r.get('status') == 'unknown' for r in rows),
        'failed_or_unverified': len(rows) - sum(r.get('status') in ('analyzed','unknown') for r in rows),
        'success_rate': round(len(successful)/len(rows), 3),
        'successful_within_15s': sum(r['seconds'] <= 15 for r in successful),
        'mean_seconds': round(statistics.mean(times), 3),
        'median_seconds': round(statistics.median(times), 3),
        'p95_seconds': times[math.ceil(.95*len(times))-1],
        'all_usda_saved_meals': sum(r.get('all_usda', False) for r in successful),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--photos', type=Path, required=True)
    parser.add_argument('--base-url', default='http://localhost:8080/api/v1')
    parser.add_argument('--output', type=Path, default=Path('benchmark-one-click.json'))
    parser.add_argument('--allow-ai-estimates', action='store_true', help='Deprecated: direct analysis always enables labelled AI fallback.')
    args = parser.parse_args()
    paths = sorted(p for p in args.photos.iterdir() if p.is_file() and p.suffix.lower() in ('.jpg','.jpeg','.png'))
    if not paths:
        parser.error('No JPEG/PNG test photographs in the supplied directory.')
    print('This benchmark saves real meals in the selected account. Use a dedicated test account; do not use private photos.')
    email = input('Test account email: ')
    password = getpass.getpass('Password: ')
    base = args.base_url.rstrip('/')
    report=[]
    with httpx.Client(timeout=165) as client:
        login=client.post(base+'/auth/login',json={'email':email,'password':password}); del password
        if login.status_code != 200:
            raise SystemExit(f'Login failed: HTTP {login.status_code}')
        headers={'Authorization':'Bearer '+login.json()['data']['accessToken']}
        for idx, path in enumerate(paths,1):
            entry={'photo_number':idx}; start=time.perf_counter()
            try:
                with path.open('rb') as photo:
                    r=client.post(base+'/analyze',headers=headers,files={'image':(path.name,photo,mimetypes.guess_type(path.name)[0])},data={'review':'false'})
                entry.update(http=r.status_code,seconds=round(time.perf_counter()-start,3))
                if r.status_code==201:
                    meal=r.json()['data']
                    check=client.get(base+'/meals/'+meal['id'],headers=headers)
                    if check.status_code==200 and check.json()['data']['id']==meal['id'] and meal['status'] in ('analyzed','unknown'):
                        ingredients=meal['ingredients']
                        entry.update(status=meal['status'],ingredient_count=len(ingredients),all_usda=bool(ingredients) and all(i.get('source')=='usda' for i in ingredients))
                    else:
                        entry['error']='saved_record_not_verified'
                else:
                    entry['error']=r.json().get('error',{}).get('code','HTTP_ERROR')
            except (httpx.HTTPError,ValueError,KeyError,TypeError) as exc:
                entry.update(seconds=entry.get('seconds',round(time.perf_counter()-start,3)),error=type(exc).__name__)
            report.append(entry); print(json.dumps(entry))
    result={'mode':'live one-click including save','allow_ai_estimates':True,'summary':summarize(report),'runs':report}
    args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result['summary'],indent=2))
    print('Report saved to',args.output)

if __name__=='__main__': main()
