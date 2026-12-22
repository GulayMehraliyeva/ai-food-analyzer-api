import { useState } from "react";

export default function MealTheme() {
  const [theme, select] = useState(() => document.documentElement.dataset.theme || "light");
  const next = theme === "light" ? "dark" : "light";
  function toggle() {
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("afa_theme", next); } catch { /* In-memory choice still works. */ }
    select(next);
  }
  return (
    <button type="button" className="meal-theme" aria-label={`Switch to ${next} mode`}
      title={`Switch to ${next} mode`} onClick={toggle}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
        strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <g className="sun">
          <circle cx="12" cy="12" r="4.25" />
          {Array.from({length:8},(_,i)=><path key={i} d="M12 1v2.5" transform={`rotate(${45*i} 12 12)`}/>)}
        </g>
        <path className="moon" d="M20.5 14A9 9 0 0 1 10 3.5 9 9 0 1 0 20.5 14Z" />
      </svg>
    </button>
  );
}
