import { useState } from "react";
import { formatNumber } from "../utils.js";
import "./plate-share.css";

// Each mode uses only the listed ingredients, so rounding in meal totals can't skew the bars.
export function compareIngredients(items) {
  if (!Array.isArray(items) || items.length < 2 || items.some(i => ![i.grams, i.calories].every(v => Number.isFinite(v) && v >= 0))) return [];
  const weight = items.reduce((sum, i) => sum + i.grams, 0);
  const energy = items.reduce((sum, i) => sum + i.calories, 0);
  if (!weight || !energy) return [];
  return items.map(item => ({
    ...item,
    massShare: item.grams / weight,
    energyShare: item.calories / energy,
  }));
}

function percent(share) {
  if (share > 0 && share < .005) return "<1%";
  if (share >= .995 && share < 1) return ">99%";
  return Math.round(share * 100) + "%";
}

export default function PlateShare({ items, inspect }) {
  const [energy, setEnergy] = useState(false);
  const rows = compareIngredients(items);
  if (!rows.length) return null;
  // Keep the order fixed so the same row can be followed through the change.
  const highlight = rows.reduce((a, b) =>
    b.energyShare - b.massShare > a.energyShare - a.massShare ? b : a
  );
  return (
    <section className="plate-share" aria-label="Ingredient breakdown" data-energy={energy}>
      <div className="share-top">
        <h3>Inside your meal</h3>
        <div role="group" aria-label="Compare ingredients by" className="share-options">
          <button type="button" onClick={() => setEnergy(false)} aria-pressed={!energy}>Weight</button>
          <button type="button" onClick={() => setEnergy(true)} aria-pressed={energy}>Calories</button>
        </div>
      </div>
      <p className="share-sub" aria-live="polite">
        {energy ? "Share of estimated calories" : "Share of estimated weight"} across listed ingredients
      </p>
      <ul>
        {rows.map((row, index) => {
          const share = energy ? row.energyShare : row.massShare;
          return (
            <li key={index}>
              <button type="button" className="share-name" aria-haspopup="dialog" onClick={()=>inspect(index)}>{row.name}</button>
              <span className="share-track" aria-hidden="true"><i style={{transform: `scaleX(${share})`}} /></span>
              <span className="share-amount">{formatNumber(energy ? row.calories : row.grams)} {energy ? "kcal" : "g"}</span>
              <strong>{percent(share)}</strong>
            </li>
          );
        })}
      </ul>
      {energy && highlight.energyShare - highlight.massShare >= .05 && (
        <p className="share-fact">
          <strong>{highlight.name}</strong> accounts for {percent(highlight.massShare)} of the weight
          and {percent(highlight.energyShare)} of the calories.
        </p>
      )}
    </section>
  );
}
