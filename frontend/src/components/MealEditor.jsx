import { useState } from "react";
import { updateMeal } from "../api.js";
import { MAX_INGREDIENTS, buildUpdateBody, validateRows } from "../utils.js";
import ErrorBanner from "./ErrorBanner.jsx";

/** FR-12: edit ingredient names or portions, then let the server recalculate the totals. */
export default function MealEditor({ meal, token, onSaved, onCancel }) {
  const [rows, setRows] = useState(meal.ingredients.map((i) => ({ name: i.name, grams: i.grams, confidence: i.confidence })));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [rowErrors, setRowErrors] = useState({});

  const change = (index, key, value) => setRows((rs) => rs.map((r, i) => (i === index ? { ...r, [key]: value } : r)));

  async function save(event) {
    event.preventDefault();
    const problems = validateRows(rows);
    setRowErrors(problems);
    if (Object.keys(problems).length) return;
    setSaving(true);
    setError(null);
    try {
      onSaved(await updateMeal(token, meal.id, buildUpdateBody(meal, rows)));
    } catch (e) {
      // Server-side field errors such as "ingredients[1].name": show them on the matching row.
      const mapped = {};
      for (const d of e.details || []) {
        const match = /^ingredients\[(\d+)\]/.exec(d.field);
        if (match) mapped[match[1]] = d.message;
      }
      setRowErrors(mapped);
      setError(Object.keys(mapped).length ? { message: "Some ingredients need attention." } : e);
      setSaving(false);
    }
  }

  return (
    <form className="editor" onSubmit={save}>
      <h3>Edit ingredients</h3>
      <p className="muted">Fix a name or a portion and the calories and macros are recalculated.</p>
      {rows.map((row, index) => (
        <div className="editor-row" key={index}>
          <input
            value={row.name}
            onChange={(e) => change(index, "name", e.target.value)}
            aria-label={`Ingredient ${index + 1} name`}
            placeholder="Ingredient"
          />
          <input
            type="number"
            min="0"
            max="2000"
            step="any"
            value={row.grams}
            onChange={(e) => change(index, "grams", e.target.value)}
            aria-label={`Ingredient ${index + 1} grams`}
          />
          <span className="unit">g</span>
          <button type="button" className="link danger" onClick={() => setRows((rs) => rs.filter((_, i) => i !== index))} aria-label={`Remove ingredient ${index + 1}`}>
            Remove
          </button>
          {rowErrors[index] && <p className="field-error">{rowErrors[index]}</p>}
        </div>
      ))}
      {rows.length < MAX_INGREDIENTS && (
        <button type="button" className="secondary small" onClick={() => setRows((rs) => [...rs, { name: "", grams: 100, confidence: 1 }])}>
          + Add ingredient
        </button>
      )}
      {error && <ErrorBanner error={error} />}
      <div className="buttons">
        <button type="submit" className="primary" disabled={saving}>
          {saving ? "Saving..." : "Save and recalculate"}
        </button>
        <button type="button" className="secondary" onClick={onCancel} disabled={saving}>
          Cancel
        </button>
      </div>
    </form>
  );
}
