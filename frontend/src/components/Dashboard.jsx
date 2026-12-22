import DailyGoal from './DailyGoal.jsx';
import {useEffect,useState} from 'react';
import {getSummary} from '../api.js';
import {formatDate,formatNumber} from '../utils.js';
import ErrorBanner from './ErrorBanner.jsx';
export default function Dashboard({userId,token,onAnalyze,onHistory}) {
 const [data,setData]=useState(null),[error,setError]=useState(null);
 useEffect(()=>{let active=true;const start=new Date();start.setHours(0,0,0,0);const end=new Date(start);end.setDate(end.getDate()+1);getSummary(token,start.toISOString(),end.toISOString()).then(d=>active&&setData(d)).catch(e=>active&&setError(e));return()=>{active=false;};},[token]);
 return <section className="card personal"><div className="history-head"><div><span className="eyebrow">YOUR DAILY OVERVIEW</span><h2>Today's nutrition</h2></div><button className="primary" onClick={onAnalyze}>Analyze a meal</button></div>{error&&<ErrorBanner error={error}/>} {!data&&!error&&<p>Loading your summary…</p>}{data&&<><p className="muted">Totals of your saved analyzed meals today, in your local time. These values are estimates.</p><div className="macros">{Object.entries(data.totals).map(([k,v])=><div className="macro" key={k}><span>{k}</span><strong>{formatNumber(v)}<small> {k==='calories'?'kcal':'g'}</small></strong></div>)}</div><p className="small muted">{data.mealCount} saved meals · {data.unknownCount} without nutrition · {data.estimatedMealCount} using one or more AI estimates</p><DailyGoal id={userId} data={data}/><h3>Today's recent meals</h3>{data.recentMeals.length===0?<p>No meals saved today.</p>:data.recentMeals.map(m=><div className="metric-tile" key={m.id}><b>{m.title}</b><p className="small muted">{formatDate(m.eatenAt)} · {m.status==='unknown'?'Unknown':`${formatNumber(m.totals.calories)} kcal`}</p></div>)}<button className="secondary" onClick={onHistory}>View meal history</button></>}</section>;
}
