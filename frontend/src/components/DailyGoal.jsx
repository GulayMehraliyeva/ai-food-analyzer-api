import {useState} from "react";
import {goalValue} from "./insights.js";
import {formatNumber} from "../utils.js";

export default function DailyGoal({id,data}){
  const key="afa_goal_"+id;
  const [goal,choose]=useState(()=>{
    try{
      const saved=JSON.parse(localStorage.getItem(key));
      return saved&&goalValue(saved.value,saved.metric)?saved:null;
    }catch{return null}
  });
  const [editing,edit]=useState(false),[notice,setNotice]=useState("");
  const actual=goal?.metric==="calories"?data.totals.calories:data.mealCount-data.unknownCount;
  function save(next){
    setNotice("");
    try{if(next) localStorage.setItem(key,JSON.stringify(next));else localStorage.removeItem(key)}
    catch{setNotice("Browser storage unavailable. This change applies to this view only.")}
    choose(next);edit(false);
  }
  return <section className="daily-goal">
    {editing?<form className="fields" onSubmit={e=>{
      e.preventDefault();
      const {metric,value}=e.currentTarget.elements;
      const amount=goalValue(value.value,metric.value);
      if(amount)save({metric:metric.value,value:amount});
      else setNotice("Enter a positive whole number.");
    }}>
      <label>Track<select name="metric" defaultValue={goal?.metric||"meals"}><option value="meals">Meals with nutrition</option><option value="calories">Calories (kcal)</option></select></label>
      <label>Daily goal<input name="value" type="number" required min="1" step="1" defaultValue={goal?.value}/></label>
      <div className="buttons"><button className="primary">Save goal</button><button type="button" className="secondary" onClick={()=>edit(false)}>Cancel</button>
      {goal&&<button type="button" className="link danger" onClick={()=>save(null)}>Remove goal</button>}</div>
    </form>:<><div className="line"><h3>{goal?`${formatNumber(actual)} of ${goal.value} ${goal.metric==="calories"?"kcal":"meals with nutrition"}`:"Daily goal"}</h3>
      <button className="secondary small" onClick={()=>{edit(true);setNotice("")}}>{goal?"Edit goal":"Set a goal"}</button></div>
      {goal&&<progress aria-label="Daily goal progress" value={Math.min(goal.value,actual)} max={goal.value}/>}</>}
    <p className="muted">Optional, set by you and saved for this account in this browser.</p>
    {notice&&<p role="status">{notice}</p>}
  </section>
}
