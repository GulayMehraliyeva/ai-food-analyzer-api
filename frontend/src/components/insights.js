import { listMeals } from "../api.js";

export const nutrients = [["calories","Calories","kcal"],["protein","Protein","g"],["carbs","Carbs","g"],["fat","Fat","g"]];
export function percent(n, total) {
  if (!total) return "—";
  const p = n * 100 / total;
  return p > 0 && p < .5 ? "<1%" : p >= 99.5 && p < 100 ? ">99%" : Math.round(p) + "%";
}
export function sources(items) {
  const usda = items.filter(i => i.source === "usda");
  const ai = items.filter(i => i.source === "ai-estimate").length;
  return { usda:usda.length, ai, approximate: usda.filter(isApprox).length, other:items.length-usda.length-ai };
}
export function isApprox(i) {
  return i.source === "usda" && Number.isFinite(i.matchScore) && i.matchScore < 95;
}
export function difference(a,b) {
  const n = Math.round((b - a) * 10)/10;
  return n>0 ? "+"+n : String(n);
}
export function goalValue(input,metric) {
  const n=Number(input);
  return Number.isSafeInteger(n) && n>0 && ["meals","calories"].includes(metric) ? n : null;
}
// Calendar dates follow the browser's timezone, including daylight-saving boundaries.
export function period(count, now=new Date()) {
  const date=new Date(now);
  date.setHours(0,0,0,0);
  date.setDate(date.getDate()-count+1);
  const days=[];
  for(let i=0;i<count;i++){
    days.push({date:new Date(date),analyzed:0,unknown:0});
    date.setDate(date.getDate()+1);
  }
  return {days,start:days[0].date.toISOString(),end:date.toISOString()};
}

// Retain only anonymous counts after this request. Do not fetch photos or account profiles.
export async function readInsights(token,count,signal,load=listMeals,now=new Date()){
  const {days,start,end}=period(count,now);
  const dates=new Map(days.map(row=>[row.date.toDateString(),row]));
  const seen=new Set(), people=new Map();
  const stats={days,total:0,analyzed:0,estimated:0,onlyUSDA:0,unknown:0};
  const changed="Meal history changed while loading. Refresh to get a consistent view.";
  for(let page=1;;page++){
    if(signal?.aborted) throw new Error("Canceled");
    const {meals,meta}=await load(token,{page,perPage:50,start,end,signal});
    if(meta.total>500) throw new Error("This period contains over 500 meals. Choose a shorter range. No partial totals are shown.");
    if(page===1) stats.total=meta.total;
    if(meta.total!==stats.total || meta.page!==page || meals.length!==Math.min(50,stats.total-(page-1)*50)) throw new Error(changed);
    for(const m of meals){
      const day=dates.get(new Date(m.eatenAt).toDateString());
      if(!day || seen.has(m.id) || !m.ownerId || !["analyzed","unknown"].includes(m.status)) throw new Error(changed);
      seen.add(m.id);
      day[m.status]++;
      stats[m.status]++;
      if(m.status==="unknown") continue;
      if(!people.has(m.ownerId)) people.set(m.ownerId,new Set());
      people.get(m.ownerId).add(day);
      const src=sources(m.ingredients);
      if(src.ai) stats.estimated++;
      if(src.usda && !src.ai && !src.other) stats.onlyUSDA++;
    }
    if(seen.size===stats.total) break;
  }
  return {...stats,accounts:people.size,repeat:[...people.values()].filter(s=>s.size>=2).length};
}
