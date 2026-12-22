import {useEffect,useState,useLayoutEffect,useRef} from "react";
import {percent,readInsights} from "./insights.js";

const label = (date,short=false)=>date.toLocaleDateString("en-GB",short?{day:"numeric",month:"short"}:{weekday:"short",day:"numeric",month:"short"});
function Measure({n,total,title,children}){
  return <div className="measure"><div className="line"><b>{title}</b><strong>{percent(n,total)}</strong></div>
    <div className="track" aria-hidden="true"><i style={{width:(total?100*n/total:0)+"%"}}/></div>
    <p>{children}</p></div>
}
function Activity({data:d}){
  const {days}=d;
  const [selected,select]=useState(days.length-1);
  const scroll=useRef(null);
  useLayoutEffect(()=>{
    if(scroll.current) scroll.current.scrollLeft=scroll.current.scrollWidth;
  },[days]);
  const pick=days[selected];
  const peak=Math.max(1,...days.map(x=>x.analyzed+x.unknown));
  if(!d.total) return <div className="no-activity"><h3>No meals in this period</h3><p>Choose a longer range or refresh after the next save.</p></div>;
  return <>
    <div className="statline">
      <div><small>Saved meals</small><b>{d.total}</b></div>
      <div><small>With nutrition</small><b>{d.analyzed}</b></div>
      <div><small>Unrecognized</small><b>{d.unknown}</b></div>
      <div><small>Contributing accounts</small><b>{d.accounts}</b></div>
    </div>
    <div className="line"><h3>Meals by day</h3>
      <div className="key"><span>With nutrition</span><span>Unrecognized</span></div>
    </div>
    {days.length>7 && <p className={days.length===14?"muted scroll-tip short-tip":"muted scroll-tip"}>Scroll sideways for earlier dates.</p>}
    <div className="chart-scroll" ref={scroll}>
      <div className="daychart" style={{minWidth:days.length*34}} role="group" aria-label="Daily totals. Choose a day for details.">
        {days.map((day,i)=>{
          const count=day.analyzed+day.unknown;
          return <button type="button" key={i} aria-label={`${label(day.date)}, ${day.analyzed} with nutrition, ${day.unknown} unrecognized`}
            aria-pressed={i===selected} onClick={()=>select(i)} onFocus={()=>select(i)}>
            <span className="bars"><b>{count}</b>
              <i style={{height:day.unknown*113/peak}}/><i style={{height:day.analyzed*113/peak}}/>
            </span>
            <span>{days.length===7?day.date.toLocaleDateString("en-GB",{weekday:"short"}):day.date.getDate()}</span>
          </button>
        })}
      </div>
    </div>
    <p className="daydetail" aria-live="polite"><b>{label(pick.date)}</b> · {pick.analyzed} with nutrition · {pick.unknown} unrecognized</p>
    <div className="insight-grid">
      <Measure n={d.analyzed} total={d.total} title="Nutrition coverage">{d.analyzed} of {d.total} saved meals have nutrition totals.</Measure>
      <Measure n={d.repeat} total={d.accounts} title="Repeat use">{d.repeat} of {d.accounts} contributing accounts saved analyzed meals on multiple days.</Measure>
      <Measure n={d.onlyUSDA} total={d.analyzed} title="USDA only">{d.onlyUSDA} of {d.analyzed} analyzed meals use USDA for every ingredient.</Measure>
      <Measure n={d.estimated} total={d.analyzed} title="Includes AI estimates">{d.estimated} of {d.analyzed} analyzed meals use AI nutrition for at least one ingredient.</Measure>
    </div>
    <details className="explain"><summary>How to read these numbers</summary>
      <p>These are current records by meal date, including admin meals. Deleted meals and failed requests are absent. Coverage measures saved results, not AI accuracy or upload success.</p>
      <p>A contributing account has at least one analyzed meal. Repeat use counts accounts with analyzed meals on two or more local dates. It does not measure long-term retention. AI estimates refer to nutrition, separate from image recognition. {d.analyzed-d.onlyUSDA-d.estimated} analyzed meals have other or incomplete sources without an AI nutrition label. A dash means no eligible records.</p>
    </details>
  </>
}
export default function Business({token}){
  const [count,range]=useState(7), [version,refresh]=useState(0);
  const [state,set]=useState({});
  useEffect(()=>{
    const ctl=new AbortController();
    set({});
    readInsights(token,count,ctl.signal).then(data=>{
      if(!ctl.signal.aborted) set({data,stamp:new Date()});
    }).catch(e=>{if(!ctl.signal.aborted) set({error:e.message||"Could not load meals. Please refresh."})});
    return ()=>ctl.abort();
  },[token,count,version]);
  const d=state.data?.days.length===count ? state.data : null;
  return <section className="card biz">
    <div className="line"><h2>Business analytics</h2>
      <button className="secondary small" onClick={()=>refresh(version+1)} disabled={!d&&!state.error}>Refresh</button></div>
    <div className="line period"><div className="share-options" role="group" aria-label="Period including today">
      {[7,14,30].map(n=><button key={n} aria-pressed={count===n} onClick={()=>range(n)}>{n} days</button>)}</div>
      {d&&<p className="muted">{label(d.days[0].date,true)} – {label(d.days[count-1].date,true)} · Local time · Updated {state.stamp.toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"})}</p>}</div>
    {state.error?<p role="alert">{state.error}</p>:!d?<p role="status">Loading saved meals…</p>:<Activity key={count} data={d}/>}
  </section>;
}
