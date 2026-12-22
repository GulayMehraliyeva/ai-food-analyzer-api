import { useEffect, useState } from "react";
import { listMeals } from "../api.js";
import ErrorBanner from "./ErrorBanner.jsx";
import MealCard from "./MealCard.jsx";

const PER_PAGE = 6;

/** FR-11: previously analyzed meals, newest first, with paging. */
export default function HistoryPage({ token, isAdmin = false, ownerId, ownerLabel, onClearOwner }) {
  const [page, setPage] = useState(1);
  const [search,setSearch] = useState("");
  const [mealType,setMealType] = useState("");
  const [filterStatus,setFilterStatus] = useState("");
  const [date,setDate] = useState("");
  const start = date ? new Date(date+"T00:00:00").toISOString() : undefined;
  const end = date ? (()=>{const next=new Date(date+"T00:00:00");next.setDate(next.getDate()+1);return next.toISOString();})() : undefined;
  const [state, setState] = useState({ status: "loading", meals: [], meta: null, error: null });

  useEffect(() => {
    let cancelled = false;
    setState((s) => ({ ...s, status: "loading", error: null }));
    listMeals(token, { page, perPage: PER_PAGE, search, mealType, status:filterStatus, start, end, ownerId })
      .then(({ meals, meta }) => {
        if (cancelled) return;
        if (meals.length === 0 && meta.page > 1) setPage(meta.totalPages || 1); // last item of a page was deleted
        else setState({ status: "ready", meals, meta, error: null });
      })
      .catch((error) => !cancelled && setState({ status: "error", meals: [], meta: null, error }));
    return () => {
      cancelled = true;
    };
  }, [token, page, search, mealType, filterStatus, start, end, ownerId]);

  const replace = (updated) => setState((s) => ({ ...s, meals: s.meals.map((m) => (m.id === updated.id ? updated : m)) }));
  const removeLocal = () => {
    // Reload the current page so paging counts stay correct.
    setState((s) => ({ ...s, status: "loading" }));
    listMeals(token, { page, perPage: PER_PAGE, search, mealType, status:filterStatus, start, end, ownerId })
      .then(({ meals, meta }) => (meals.length === 0 && meta.page > 1 ? setPage(meta.totalPages || 1) : setState({ status: "ready", meals, meta, error: null })))
      .catch((error) => setState({ status: "error", meals: [], meta: null, error }));
  };

  const { status, meals, meta, error } = state;
  return (
    <section className="history">
      <div className="history-head">
        <h2>{isAdmin ? "All saved meals" : "Meal history"}</h2>
        {meta && <p className="muted">{meta.total} meal{meta.total === 1 ? "" : "s"}</p>}
      </div>

      {isAdmin && ownerId && <div className="card buttons"><span>Filtered by account: <strong>{ownerLabel || ownerId}</strong></span><button className="secondary small" onClick={onClearOwner}>Show all meals</button></div>}
      <div className="card history-filters"><label>Search meals<input value={search} onChange={e=>{setPage(1);setSearch(e.target.value);}} maxLength={100} placeholder="Title or ingredient"/></label><label>Meal type<select value={mealType} onChange={e=>{setPage(1);setMealType(e.target.value);}}><option value="">All types</option>{["breakfast","lunch","dinner","snack"].map(t=><option key={t}>{t}</option>)}</select></label><label>Status<select value={filterStatus} onChange={e=>{setPage(1);setFilterStatus(e.target.value);}}><option value="">All</option><option value="analyzed">Analyzed</option><option value="unknown">Unknown</option></select></label><label>Date<input type="date" value={date} onChange={e=>{setPage(1);setDate(e.target.value);}}/></label></div>
      {status === "loading" && (
        <div className="card loading" role="status">
          <div className="spinner" aria-hidden="true" />
          <p className="muted">Loading meals...</p>
        </div>
      )}
      {status === "error" && <ErrorBanner error={error} />}
      {status === "ready" && meals.length === 0 && (
        <div className="card placeholder">
          <h2>No matching meals</h2>
          <p className="muted">No saved meals match the current filters.</p>
        </div>
      )}
      {status !== "error" &&
        meals.map((meal) => (
          <MealCard key={meal.id} meal={meal} token={token} showOwner={isAdmin} collapsible onChange={replace} onDeleted={removeLocal} />
        ))}

      {meta && meta.totalPages > 1 && (
        <div className="pager">
          <button className="secondary" disabled={page <= 1 || status === "loading"} onClick={() => setPage(page - 1)}>
            Previous
          </button>
          <span>
            Page {meta.page} of {meta.totalPages}
          </span>
          <button className="secondary" disabled={page >= meta.totalPages || status === "loading"} onClick={() => setPage(page + 1)}>
            Next
          </button>
        </div>
      )}
    </section>
  );
}
