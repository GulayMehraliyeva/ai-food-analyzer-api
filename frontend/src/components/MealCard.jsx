import PlateShare, {compareIngredients} from "./PlateShare.jsx";
import { Inspection, Changes, SourceSummary } from "./MealDetails.jsx";
import { useState, useRef } from "react";
import { deleteMeal } from "../api.js";
import { formatDate, formatNumber } from "../utils.js";
import ErrorBanner from "./ErrorBanner.jsx";
import ImageThumb from "./ImageThumb.jsx";
import MealEditor from "./MealEditor.jsx";

function Macro({ label, value, unit, tone }) {
  return (
    <div className={`macro ${tone}`}>
      <span>{label}</span>
      <strong>
        {formatNumber(value)}
        <small> {unit}</small>
      </strong>
    </div>
  );
}

/** Result card: meal totals plus a calories/macros row for every ingredient. */
export default function MealCard({ meal, token, localPreview, onChange, onDeleted, collapsible = false, showOwner = false }) {
  const [editing, setEditing] = useState(false);
  const [open, setOpen] = useState(!collapsible);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [before, remember] = useState(null);
  const [selected, select] = useState(0);
  const stats = useRef(null);
  const showList = !compareIngredients(meal.ingredients).length;
  const unknown = meal.status === "unknown";

  async function remove() {
    if (!window.confirm(`Delete "${meal.title}" from the saved meal history?`)) return;
    setBusy(true);
    try {
      await deleteMeal(token, meal.id);
      onDeleted?.(meal.id);
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }

  return (
    <article className="card meal">
      <div className="meal-head">
        <ImageThumb token={token} mealId={meal.id} local={localPreview} alt={meal.title} />
        <div className="meal-title">
          <h2>{meal.title}</h2>
          <p className="muted">
            {meal.mealType} &middot; {formatDate(meal.eatenAt)}
            {showOwner && meal.ownerId && <> &middot; owner {meal.ownerId}</>}
          </p>
          <span className={`badge ${unknown ? "badge-unknown" : "badge-ok"}`}>{unknown ? "Not recognised" : "Analyzed"}</span>
        </div>
        {open && !editing && <button className="secondary" onClick={()=>setEditing(true)} disabled={busy}>Edit ingredients</button>}
        {collapsible && (
          <button className="link" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            {open ? "Hide" : "Details"}
          </button>
        )}
      </div>

      {!unknown && <>
        <div className="macros" aria-label="Meal totals">
          <Macro label="Calories" value={meal.totals.calories} unit="kcal" tone="cal" />
          <Macro label="Protein" value={meal.totals.protein} unit="g" tone="pro" />
          <Macro label="Carbs" value={meal.totals.carbs} unit="g" tone="carb" />
          <Macro label="Fat" value={meal.totals.fat} unit="g" tone="fat" />
        </div>
        <p className="muted small">Estimated portions and hidden oils can affect totals.{meal.ingredients.some(i=>i.source==="ai-estimate") && " Includes AI-estimated nutrition."}</p>
      </>}
      {open && <>
        {!editing && <Changes before={before} meal={meal}/>}
        {!editing && !unknown && meal.ingredients.length>0 && <>
          <PlateShare items={meal.ingredients} inspect={index=>{select(index);stats.current.showModal()}}/>
          <div className="line advanced">
            {showList?<h3>Ingredients ({meal.ingredients.length})</h3>:<span className="muted">Select an ingredient name to see its nutrition breakdown.</span>}
            <Inspection items={meal.ingredients} selected={selected} select={select} dialog={stats}
              edited={!!before || meal.updatedAt!==meal.createdAt}/>
          </div>
          {showList && <div className="item-list">
            {meal.ingredients.map((i,k)=><button type="button" key={k} aria-haspopup="dialog" onClick={()=>{select(k);stats.current.showModal()}}>
              <b>{i.name}</b><span>{i.source==="usda"?"USDA":i.source==="ai-estimate"?"AI estimate":i.source==="test-data"?"Offline test data":"Source unrecorded"}</span>
              <span>{i.grams} g</span><span>{formatNumber(i.calories)} kcal</span><span aria-hidden="true">›</span>
            </button>)}
          </div>}
          <SourceSummary items={meal.ingredients}/>
        </>}
        {unknown && !editing && <p className="banner info">No food identified. Choose Edit ingredients to enter the meal manually, or try a clearer photo.</p>}
        {error && <ErrorBanner error={error} onClose={()=>setError(null)}/>}
        {editing ? <MealEditor meal={meal} token={token} onSaved={updated=>{
          remember(meal);
          select(0);
          setEditing(false);
          onChange?.(updated);
        }} onCancel={()=>setEditing(false)}/> : onDeleted &&
          <button className="secondary danger delete-one" onClick={remove} disabled={busy}>{busy?"Deleting...":"Delete"}</button>}
      </>}
    </article>
  );
}
