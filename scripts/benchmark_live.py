"""Evaluate photo analysis against measured meals without saving benchmark meals to history.
Run on the host with Python + httpx. See docs/ACCURACY_EVALUATION.md.
"""
import argparse
import csv
import getpass
import json
import math
import mimetypes
import statistics
import time
from collections import defaultdict
from pathlib import Path

import httpx

KEYS = ("calories", "protein", "carbs", "fat")

def norm(s):
    return " ".join(s.strip().lower().split())

def percentage(pred, ref):
    return abs(pred-ref)/ref*100 if ref>0 else None

def average(values):
    values=[v for v in values if v is not None]
    return round(statistics.mean(values),2) if values else None

def load_reference(path):
    grouped=defaultdict(list)
    with path.open(newline="",encoding="utf-8-sig") as source:
        for row in csv.DictReader(source):
            grams=float(row["grams"]); facts={k:float(row[f"{k}_per100g"]) for k in KEYS}
            if grams<=0 or not math.isfinite(grams) or any(v<0 or not math.isfinite(v) for v in facts.values()):
                raise ValueError("Reference rows must have positive measured weight and finite nonnegative nutrients.")
            names={norm(row["ingredient"]),*(norm(x) for x in row.get("aliases","").split(";") if x.strip())}
            grouped[row["photo"]].append(dict(names=names, grams=grams, fdc=int(row["fdc_id"]), facts=facts))
    if not grouped: raise ValueError("Fill the reference CSV with your own measured meals before running.")
    return grouped

def compare(reference, rows):
    expected={k:sum(x["facts"][k]*x["grams"]/100 for x in reference) for k in KEYS}
    seen=set(); matches=[]; weights=[]; ids=[]
    for row in rows:
        match=next((i for i,x in enumerate(reference) if i not in seen and norm(row["name"]) in x["names"]),None)
        if match is not None:
            seen.add(match); matches.append(match); weights.append(percentage(row["grams"],reference[match]["grams"]))
            record=row.get("nutrition")
            ids.append(bool(record and record.get("fdcId")==reference[match]["fdc"]))
    complete=bool(rows) and all(r.get("nutrition") and r["nutrition"].get("source")=="usda" for r in rows)
    actual={k:sum(r["nutrition"]["per100g"][k]*r["grams"]/100 for r in rows) for k in KEYS} if complete else None
    result={"recognized":len(rows),"referenceIngredients":len(reference),"correctRecognitions":len(matches),"ingredientPrecision":len(matches)/len(rows) if rows else 0,
            "ingredientRecall":len(matches)/len(reference),"meanWeightAPE":average(weights),"exactReferenceFdcRate":sum(ids)/len(ids) if ids else None,"completeUSDA":complete}
    for k in KEYS:
        result[f"reference_{k}"]=round(expected[k],2)
        result[f"estimated_{k}"]=round(actual[k],2) if actual else None
        result[f"APE_{k}"]=round(percentage(actual[k],expected[k]),2) if actual and expected[k]>0 else None
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference",type=Path,help="CSV containing measured ingredients and reference USDA values")
    parser.add_argument("--photos",type=Path,default=Path("photos"))
    parser.add_argument("--base-url",default="http://localhost:8080/api/v1")
    parser.add_argument("--output",type=Path,default=Path("benchmark-results.json"))
    parser.add_argument("--use-total-weight",action="store_true",help="Send actual total measured weight to compare assisted estimation")
    args=parser.parse_args(); meals=load_reference(args.reference)
    email=input("Benchmark account email: "); password=getpass.getpass("Password: ")
    base=args.base_url.rstrip('/')
    with httpx.Client(timeout=165) as client:
        login=client.post(base+"/auth/login",json={"email":email,"password":password}); del password
        if login.status_code!=200: raise SystemExit(f"Login failed: HTTP {login.status_code}")
        auth={"Authorization":"Bearer "+login.json()["data"]["accessToken"]}
        report=[]
        for photo, reference in meals.items():
            file=args.photos/photo; mime=mimetypes.guess_type(file.name)[0]
            if mime not in ("image/jpeg","image/png") or not file.is_file(): raise SystemExit(f"Missing or invalid image: {file}")
            form={"review":"true","allowAiEstimates":"false"}
            if args.use_total_weight: form["totalWeight"]=str(sum(x["grams"] for x in reference))
            start=time.perf_counter(); entry={"photo":photo}
            try:
                with file.open("rb") as image:
                    response=client.post(base+"/analyze",headers=auth,files={"image":(file.name,image,mime)},data=form)
                entry.update(seconds=round(time.perf_counter()-start,3),http=response.status_code)
                if response.status_code==200:
                    draft=response.json()["data"]
                    try: entry.update(compare(reference,draft["ingredients"]))
                    finally: client.delete(base+f"/analysis-drafts/{draft['draftId']}",headers=auth)
                else: entry["errorCode"]=response.json().get("error",{}).get("code","HTTP_ERROR")
            except (httpx.HTTPError,ValueError,KeyError) as exc:
                entry.update(seconds=round(time.perf_counter()-start,3),error=type(exc).__name__)
            report.append(entry);print(photo,entry.get("http",entry.get("error")),entry["seconds"],"s")
    times=sorted(r["seconds"] for r in report); completed=[r for r in report if r.get("completeUSDA")]
    summary={"photos":len(report),"completedWithoutAIEstimates":len(completed),"completedWithin15Seconds":sum(r["seconds"]<=15 for r in completed),
             "meanSeconds":average(times),"medianSeconds":statistics.median(times),"p95Seconds":times[math.ceil(.95*len(times))-1],
             "meanCalorieAPE":average([r.get("APE_calories") for r in completed]),"meanProteinAPE":average([r.get("APE_protein") for r in completed]),
             "meanCarbsAPE":average([r.get("APE_carbs") for r in completed]),"meanFatAPE":average([r.get("APE_fat") for r in completed]),
             "meanIngredientPrecision":average([r.get("ingredientPrecision") for r in report]),"meanIngredientRecall":average([r.get("ingredientRecall") for r in report]),
             "assistedTotalWeight":args.use_total_weight}
    args.output.write_text(json.dumps({"summary":summary,"meals":report},indent=2),encoding="utf-8")
    print(json.dumps(summary,indent=2));print("Report saved to",args.output)

if __name__=="__main__": main()
