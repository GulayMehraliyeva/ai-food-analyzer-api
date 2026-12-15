import {useState} from 'react';
import {signIn,signUp} from '../api.js';
export default function AuthPage({onSession}) {
  const [register,setRegister]=useState(false), [busy,setBusy]=useState(false), [error,setError]=useState('');
  async function submit(e) {
    e.preventDefault(); const f=new FormData(e.currentTarget); setError(''); setBusy(true);
    try {
      if(register && f.get('password')!==f.get('confirm')) throw new Error('Passwords do not match.');
      const session=register?await signUp(f.get('name'),f.get('email'),f.get('password')):await signIn(f.get('email'),f.get('password'));
      onSession(session);
    } catch(e) {setError(e.message);} finally {setBusy(false);}
  }
  return <main className="auth-wrap"><section className="card auth-card"><p className="muted">YOUR PERSONAL NUTRITION TRACKER</p><h2>{register?'Create your account':'Welcome back'}</h2><p className="muted">{register?'Start tracking your meals with AI.':'Sign in to access your meal history.'}</p><form key={String(register)} className="fields" onSubmit={submit}>
    {register&&<label>Full name<input name="name" autoComplete="name" required maxLength={100}/></label>}
    <label>Email address<input name="email" type="email" autoComplete="email" required maxLength={254}/></label>
    <label>Password<input name="password" type="password" autoComplete={register?'new-password':'current-password'} required minLength={register?12:1} maxLength={128}/>{register&&<small>At least 12 characters</small>}</label>
    {register&&<label>Confirm password<input name="confirm" type="password" autoComplete="new-password" required maxLength={128}/></label>}
    {error&&<p role="alert" className="banner error">{error}</p>}
    <button className="primary" disabled={busy}>{busy?'Please wait…':register?'Create account':'Sign in'}</button>
  </form><p className="auth-switch">{register?'Already have an account?':'New here?'} <button disabled={busy} className="link" onClick={()=>{setRegister(!register);setError('');}}>{register?'Sign in':'Create an account'}</button></p></section></main>;
}
