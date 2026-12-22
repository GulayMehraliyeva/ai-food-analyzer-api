import PlateShare from "./PlateShare.jsx";
import { useState } from "react";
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
        {collapsible && (
          <button className="link" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            {open ? "Hide" : "Details"}
          </button>
        )}
      </div>

      {!unknown && <p className="muted small">Estimated nutrition — portions, preparation and hidden oils can affect accuracy. You can edit ingredients if needed.</p>}
      {meal.ingredients.some(i => i.source === "ai-estimate") && <p className="muted small">Some nutrients are AI estimates, not verified USDA values. Totals include these estimates.</p>}
      <div className="macros" aria-label="Meal totals">
        <Macro label="Calories" value={meal.totals.calories} unit="kcal" tone="cal" />
        <Macro label="Protein" value={meal.totals.protein} unit="g" tone="pro" />
        <Macro label="Carbs" value={meal.totals.carbs} unit="g" tone="carb" />
        <Macro label="Fat" value={meal.totals.fat} unit="g" tone="fat" />
      </div>

      {open && (
        <>
          {!unknown && !editing && <PlateShare items={meal.ingredients} />}
          {unknown ? (
            <div className="banner info">
              We could not identify this meal, so no nutrition was calculated. Try a clearer photo, or add the ingredients yourself with
              &ldquo;Edit ingredients&rdquo;.
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Ingredient</th>
                    <th>Amount</th>
                    <th>AI confidence</th>
                    <th>kcal</th>
                    <th>Protein</th>
                    <th>Carbs</th>
                    <th>Fat</th>
                  </tr>
                </thead>
                <tbody>
                  {meal.ingredients.map((i) => (
                    <tr key={i.name}>
                      <td data-label="Ingredient">{i.name}{i.source === "usda" && <small className="muted source-description">{i.fdcId ? <a href={`https://fdc.nal.usda.gov/food-details/${i.fdcId}/nutrients`} target="_blank" rel="noreferrer">USDA #{i.fdcId}</a> : "USDA"} · {i.matchedDescription}{i.matchScore < 95 && <span> · Approximate match</span>}</small>}{i.source === "ai-estimate" && <span className="badge-estimate" title="No sufficiently reliable USDA match was selected; nutrition is an unverified AI estimate.">AI estimate</span>}{!i.source && <small className="muted source-description">Source not recorded (legacy or test record)</small>}</td>
                      <td data-label="Amount">{formatNumber(i.grams)} g</td>
                      <td data-label="Confidence">{Math.round(i.confidence * 100)}%{i.portionUncertainty && <small className="source-description">Portion: {i.portionUncertainty}</small>}</td>
                      <td data-label="kcal">{formatNumber(i.calories)}</td>
                      <td data-label="Protein">{formatNumber(i.protein)} g</td>
                      <td data-label="Carbs">{formatNumber(i.carbs)} g</td>
                      <td data-label="Fat">{formatNumber(i.fat)} g</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {meal.ingredients?.some((i) => i.source === "ai-estimate") && (
            <p className="muted small">
              Items marked &ldquo;AI estimate&rdquo; did not have a sufficiently reliable USDA match, so their nutrition is the AI&rsquo;s own rough estimate.
            </p>
          )}

          {error && <ErrorBanner error={error} onClose={() => setError(null)} />}

          {editing ? (
            <MealEditor
              meal={meal}
              token={token}
              onSaved={(updated) => {
                setEditing(false);
                onChange?.(updated);
              }}
              onCancel={() => setEditing(false)}
            />
          ) : (
            <div className="buttons">
              <button className="secondary" onClick={() => setEditing(true)} disabled={busy}>
                Edit ingredients
              </button>
              {onDeleted && (
                <button className="secondary danger" onClick={remove} disabled={busy}>
                  {busy ? "Deleting..." : "Delete"}
                </button>
              )}
            </div>
          )}
        </>
      )}
    </article>
  );
}
