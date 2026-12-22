import {nutrients,sources,isApprox,difference} from "./insights.js";
import {formatNumber as fmt} from "../utils.js";

function Source({i}) {
  if(i.source==="ai-estimate") return <span className="badge-estimate">AI estimate</span>;
  if(i.source==="test-data") return <span>Offline test data</span>;
  if(i.source!=="usda") return <span>Source unrecorded</span>;
  return <span>{i.fdcId?<a href={`https://fdc.nal.usda.gov/food-details/${i.fdcId}/nutrients`} target="_blank" rel="noreferrer">USDA #{i.fdcId} <svg aria-hidden="true" width="13" height="13" viewBox="0 0 16 16" stroke="currentColor" strokeWidth="1.8" fill="none"><path d="M3 13L13 3M4 3h9v9"/></svg></a>:"USDA"}
    {i.matchedDescription && " · "+i.matchedDescription}{isApprox(i) && " · Approximate match"}</span>;
}
export function SourceSummary({items}){
  const s=sources(items);
  return <details className="explain sources"><summary>Nutrition sources <span className="muted">{s.usda} USDA · {s.ai} AI {s.ai===1?"estimate":"estimates"}{s.other>0&&` · ${s.other} other`}</span></summary>
    <p>{s.usda>0&&`${s.approximate} approximate USDA ${s.approximate===1?"match":"matches"}. The reference food may differ from your recipe. `}{s.ai>0&&"AI nutrition estimates are unverified. "}{s.other>0&&"Other includes offline data or missing nutrition sources."}</p>
    {items.map((i,index)=><div className="reference" key={index}><b>{i.name}</b><Source i={i}/></div>)}
  </details>
}
export function Inspection({items,selected,select,dialog,edited}){
  const i=items[selected];
  function show(index){ select(index); dialog.current.showModal() }
  const exact=i?.per100g?.calories;
  return <>
    <button className="secondary small" type="button" aria-haspopup="dialog" onClick={()=>show(0)}>Advanced stats</button>
    <dialog className="stats-dialog" aria-label="Advanced stats" ref={dialog} onClick={e=>{if(e.target===e.currentTarget)dialog.current.close()}}>
      {i&&<div className="statbody">
        <div className="line"><h2>Advanced stats</h2><button className="secondary small" type="button" onClick={()=>dialog.current.close()}>Close</button></div>
        <label>Ingredient<select value={selected} onChange={e=>select(Number(e.target.value))}>{items.map((x,k)=><option key={k} value={k}>{x.name}</option>)}</select></label>
        <div className="equation">
          <b>{i.grams} g · {fmt(i.calories)} kcal</b>
          {Number.isFinite(exact)?<p>{i.grams} ÷ 100 × {exact} ≈ {fmt(i.calories)} kcal</p>:<p>Per-100 g values were not saved for this ingredient.</p>}
          <Source i={i}/>
        </div>
        <div className="facts">
          <div><b>Nutrient</b><b>Per 100 g</b><b>This portion</b></div>
          {nutrients.map(([key,name,unit])=><div key={key}><span>{name}</span><span>{Number.isFinite(i.per100g?.[key])?i.per100g[key]+" "+unit:"—"}</span><b>{fmt(i[key])} {unit}</b></div>)}
        </div>
        {i.preparation&&<p>Preparation: {i.preparation}</p>}
        <p>Portion uncertainty: <b>{i.portionUncertainty||"Unrecorded"}</b></p>
        {edited?<p className="muted">This record was edited. The image model did not reassess your changes.</p>:<>
          <p>Identification confidence: <b>{Number.isFinite(i.confidence)?Math.round(i.confidence*100)+"%":"Unrecorded"}</b></p>
          <p className="muted">This is the model’s estimate for the ingredient name. It does not verify the weight or nutrition.</p></>}
      </div>}
    </dialog>
  </>;
}

export function Changes({before,meal}){
  if(!before) return null;
  if(before.status==="unknown") return <p role="status">Saved with nutrition totals.</p>;
  const amounts=meal.ingredients.filter(i=>before.ingredients.some(j=>j.name===i.name&&j.grams!==i.grams));
  return <div className="changes" role="status">
    <strong>Saved · {fmt(before.totals.calories)} → {fmt(meal.totals.calories)} kcal ({difference(before.totals.calories,meal.totals.calories)} kcal)</strong>
    <details><summary>Compare changes</summary>
      {amounts.map(i=><p key={i.name}>{i.name} · {before.ingredients.find(j=>j.name===i.name).grams} g → {i.grams} g</p>)}
      <div className="facts compare">
        <div><b>Nutrient</b><b>Before</b><b>After</b><b>Change</b></div>
        {nutrients.map(([k,name,unit])=><div key={k}><span>{name} ({unit})</span><span>{fmt(before.totals[k])}</span><span>{fmt(meal.totals[k])}</span><b>{difference(before.totals[k],meal.totals[k])}</b></div>)}
      </div>
    </details>
  </div>
}
