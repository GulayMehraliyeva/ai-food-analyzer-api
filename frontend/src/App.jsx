import MealTheme from "./components/MealTheme.jsx";
import { StillLife } from "./components/Art.jsx";
import { useEffect, useState } from "react";
import { getHealth, getAccount } from "./api.js";
import AuthPage from "./components/AuthPage.jsx";
import AdminPage from "./components/AdminPage.jsx";
import AnalyzePage from "./components/AnalyzePage.jsx";
import HistoryPage from "./components/HistoryPage.jsx";
import Dashboard from "./components/Dashboard.jsx";

function loadToken() {
  try {
    return sessionStorage.getItem("afa_jwt") || "";
  } catch {
    return "";
  }
}

export default function App() {
  const [page, setPage] = useState("analyze");
  const [token, setToken] = useState(loadToken);
  const [account, setAccount] = useState(null);
  const [health, setHealth] = useState({ state: "checking" });
  // Bumped after each analysis so the history page reloads when opened.
  const [historyVersion, setHistoryVersion] = useState(0);

  function signOut() { setToken(""); setAccount(null); setPage("analyze"); }
  useEffect(() => {
    if (!token) return;
    let active=true;
    const check=()=>getAccount(token).then(u=>{if(active)setAccount(u);}).catch(e=>{if(active&&e.status===401)signOut();});
    check(); const timer=setInterval(check,30000);
    return ()=>{active=false;clearInterval(timer);};
  },[token]);

  useEffect(() => {
    try {
      sessionStorage.setItem("afa_jwt", token);
    } catch {
      /* private mode */
    }
  }, [token]);

  useEffect(() => {
    let cancelled = false;
    const check = () =>
      getHealth()
        .then((r) => !cancelled && setHealth({ state: r.data.status === "ok" ? "ok" : "degraded", storage: r.data.storage, ai: r.data.aiProvider }))
        .catch(() => !cancelled && setHealth({ state: "down" }));
    check();
    const timer = setInterval(check, 30000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  const statusText = { checking: "Checking API...", ok: "API online", degraded: "API degraded (database)", down: "API unreachable" }[health.state];

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <img width="47" height="47" src="/citrus.svg" alt="" />
          <div>
            <h1>AI Food Analyzer</h1>
            <p>Snap a meal, get calories and macros.</p>
          </div>
        </div>
        <MealTheme />
        <div className="topbar-right">
          <span className={`status status-${health.state}`} title={health.storage || ""}>
            <i /> {statusText}
          </span>
          {account && <><span className="muted">{account.name} · {account.role}</span><button className="secondary" onClick={signOut}>Sign out</button></>}
        </div>
      </header>

      {health.ai === "mock" && (
        <div className="notice notice-warn" role="status">
          <strong>Offline test mode:</strong> the server has no AI key, so it does <em>not</em> look at your photo and
          returns made-up ingredients. Set <code>GEMINI_API_KEY</code> and <code>GEMINI_MODEL</code> in <code>.env</code> and
          restart for real analysis.
        </div>
      )}

      {!token ? <div className="welcome"><AuthPage onSession={s=>{setAccount(s.user);setToken(s.accessToken);setPage(s.user.role === "admin" ? "admin" : "analyze");}}/><StillLife /></div> : !account ? <main className="card"><p>Checking your session…</p><button className="secondary" onClick={signOut}>Return to sign in</button></main> : <>
      <nav className="tabs" aria-label="Pages">
        <button className={page === "dashboard" ? "active" : ""} onClick={() => setPage("dashboard")}>Dashboard</button>
        <button className={page === "analyze" ? "active" : ""} onClick={() => setPage("analyze")}>
          Analyze a meal
        </button>
        <button className={page === "history" ? "active" : ""} onClick={() => setPage("history")}>
          History
        </button>
        {account.role === "admin" && <button className={page === "admin" ? "active" : ""} onClick={()=>setPage("admin")}>Admin panel</button>}
      </nav>

      <main>
        {page === "dashboard" ? <Dashboard token={token} onAnalyze={()=>setPage("analyze")} onHistory={()=>setPage("history")}/> : page === "admin" && account.role === "admin" ? <AdminPage key={account.id} token={token} account={account}/> : page === "analyze" ? (
          <AnalyzePage key={token} token={token} onAnalyzed={() => setHistoryVersion((v) => v + 1)} />
        ) : (
          <HistoryPage key={`${token}-${historyVersion}`} token={token} ownerId={account.role === "admin" ? account.id : undefined} />
        )}
      </main>

      </>}
      <footer>CSCI 3509 &middot; Group 5 &middot; Nutrition estimates are approximate.</footer>
    </div>
  );
}
