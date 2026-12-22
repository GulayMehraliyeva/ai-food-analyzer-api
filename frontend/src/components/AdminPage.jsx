import Business from './Business.jsx';
import { useEffect, useState } from 'react';
import { getAdminOverview, listAdminUsers, setAdminUserStatus } from '../api.js';
import { formatDate } from '../utils.js';
import ErrorBanner from './ErrorBanner.jsx';
import HistoryPage from './HistoryPage.jsx';
import SystemMonitoring from './SystemMonitoring.jsx';

const SECTIONS = [['overview', 'Overview'], ['business', 'Business analytics'], ['users', 'Users'], ['meals', 'Meals'], ['monitoring', 'Monitoring']];

function Overview({token, onNavigate}) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let active = true;
    setError(null);
    setData(null);
    getAdminOverview(token).then(d => active && setData(d)).catch(e => active && setError(e));
    return () => { active = false; };
  }, [token, version]);
  const metrics = data && [
    ['Registered accounts', data.accounts], ['Active accounts', data.activeAccounts],
    ['Suspended accounts', data.suspendedAccounts], ['Administrators', data.admins],
    ['Saved meals', data.meals], ['Analyzed meals', data.analyzedMeals],
    ['Unrecognized meals', data.unknownMeals], ['Meals with AI estimates', data.estimatedMeals],
  ];
  return <section className="card admin-section">
    <div className="admin-heading"><div><span className="eyebrow">Database totals</span><h2>Application overview</h2></div><button className="secondary small" onClick={() => setVersion(v => v + 1)}>Refresh</button></div>
    <p className="muted">All accounts and saved meals, across the entire application. These are persistent database totals, not rolling monitoring counters.</p>
    {error && <ErrorBanner error={error}/>}
    {!data && !error && <p role="status">Loading overview…</p>}
    {data && <div className="admin-stat-grid">{metrics.map(([label,value]) => <div className="admin-stat" key={label}><span>{label}</span><strong>{value.toLocaleString()}</strong></div>)}</div>}
    <button className="product-entry" onClick={()=>onNavigate("business")}><b>Explore business analytics →</b> Daily activity, repeat use and nutrition coverage</button>
    <div className="admin-quick-grid">
      <button className="admin-quick" onClick={() => onNavigate('users')}><strong>Manage accounts</strong><span>Search users and manage access</span></button>
      <button className="admin-quick" onClick={() => onNavigate('meals')}><strong>Review saved meals</strong><span>Inspect and correct meal records</span></button>
      <button className="admin-quick" onClick={() => onNavigate('monitoring')}><strong>System health</strong><span>Live metrics and threshold alerts</span></button>
    </div>
  </section>;
}

function Users({token, account, onViewMeals}) {
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('all');
  const [page, setPage] = useState(1);
  const [version, setVersion] = useState(0);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    setData(null); setError(null);
    listAdminUsers(token, {page, search, status}).then(d => {
      if (!active) return;
      if (d.users.length === 0 && page > 1) setPage(Math.max(1, d.meta.totalPages));
      else setData(d);
    }).catch(e => active && setError(e));
    return () => {active = false;};
  }, [token, page, search, status, version]);

  async function changeStatus(user) {
    const verb = user.isActive ? 'Suspend' : 'Reactivate';
    if (!window.confirm(`${verb} ${user.name} (${user.email})? ${user.isActive ? 'The user will no longer be able to access the application. Their saved meals will be preserved.' : 'The user will be allowed to sign in again.'}`)) return;
    setBusy(true); setNotice(''); setError(null);
    try {
      const changed = await setAdminUserStatus(token, user.id, !user.isActive);
      setNotice(`${changed.name}: account ${changed.isActive ? 'reactivated' : 'suspended'}.`);
      setVersion(v => v + 1);
    } catch(e) { setError(e); }
    finally { setBusy(false); }
  }

  return <section className="card admin-section">
    <div className="admin-heading"><div><span className="eyebrow">Access management</span><h2>Registered users</h2></div><button className="secondary small" disabled={busy} onClick={() => setVersion(v => v + 1)}>Refresh</button></div>
    <p className="muted">Suspension is reversible and preserves meal history. Administrator accounts are protected; passwords and tokens are never displayed.</p>
    <div className="fields admin-filters">
      <label>Search name or email<input maxLength={100} value={search} disabled={busy} onChange={e=>{setSearch(e.target.value);setPage(1);}} placeholder="e.g. user@example.com"/></label>
      <label>Account status<select value={status} disabled={busy} onChange={e=>{setStatus(e.target.value);setPage(1);}}><option value="all">All accounts</option><option value="active">Active</option><option value="suspended">Suspended</option></select></label>
    </div>
    {notice && <p className="banner info" role="status">{notice}</p>}
    {error && <ErrorBanner error={error}/>}
    {!data && !error && <p role="status">Loading accounts…</p>}
    {data && <><p className="muted small">{data.meta.total} matching account{data.meta.total === 1 ? '' : 's'}</p>
      {data.users.length === 0 ? <p>No matching accounts.</p> : <div className="table-wrap"><table className="admin-users-table"><thead><tr><th>Account</th><th>Role</th><th>Status</th><th>Joined</th><th>Meals</th><th>Actions</th></tr></thead><tbody>
        {data.users.map(user=><tr key={user.id}>
          <td data-label="Account"><div className="admin-identity"><strong>{user.name}{user.id===account.id?' (you)':''}</strong><span className="muted small">{user.email}</span></div></td>
          <td data-label="Role">{user.role==='admin'?'Administrator':'User'}</td>
          <td data-label="Status"><span className={`badge ${user.isActive?'badge-ok':'badge-unknown'}`}>{user.isActive?'Active':'Suspended'}</span></td>
          <td data-label="Joined">{formatDate(user.createdAt)}</td>
          <td data-label="Meals">{user.mealCount}</td>
          <td data-label="Actions"><div className="buttons"><button className="secondary small" disabled={busy} onClick={()=>onViewMeals(user)}>View meals</button>{user.role==='user' && user.id!==account.id && <button className={`secondary small ${user.isActive?'danger':''}`} disabled={busy} onClick={()=>changeStatus(user)}>{user.isActive?'Suspend':'Reactivate'}</button>}</div></td>
        </tr>)}
      </tbody></table></div>}
      {data.meta.totalPages>1 && <div className="pager"><button className="secondary" disabled={busy||page<=1} onClick={()=>setPage(p=>p-1)}>Previous</button><span>Page {page} of {data.meta.totalPages}</span><button className="secondary" disabled={busy||page>=data.meta.totalPages} onClick={()=>setPage(p=>p+1)}>Next</button></div>}
    </>}
  </section>;
}

export default function AdminPage({token, account}) {
  const [section, setSection] = useState('overview');
  const [owner, setOwner] = useState(null);
  function navigate(next) { setOwner(null); setSection(next); }
  return <div className="admin-shell">
    <aside className="card admin-sidebar">
      <span className="eyebrow">Restricted access</span><h2>Admin panel</h2><p className="muted small">Signed in as {account.name}</p>
      <nav aria-label="Administration sections">{SECTIONS.map(([key,label])=><button key={key} type="button" className={section===key?'admin-nav active':'admin-nav'} aria-current={section===key?'page':undefined} onClick={()=>navigate(key)}>{label}</button>)}</nav>
      <a className="admin-inbox-link" href="http://localhost:8081" target="_blank" rel="noopener noreferrer">Notification inbox <svg aria-hidden="true" width="13" height="13" viewBox="0 0 16 16" stroke="currentColor" strokeWidth="1.8" fill="none"><path d="M3 13L13 3M4 3h9v9"/></svg></a>
      <p className="muted small">Independent operations service</p>
    </aside>
    <div className="admin-main">
      {section==='overview' && <Overview token={token} onNavigate={navigate}/>}
      {section==='business' && <Business token={token}/>}
      {section==='users' && <Users token={token} account={account} onViewMeals={user=>{setOwner(user);setSection('meals');}}/>}
      {section==='meals' && <HistoryPage key={owner?.id || 'all'} token={token} isAdmin ownerId={owner?.id} ownerLabel={owner?.name} onClearOwner={()=>setOwner(null)}/>}
      {section==='monitoring' && <SystemMonitoring token={token}/>}
    </div>
  </div>;
}
