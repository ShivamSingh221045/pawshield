import { useEffect, useState } from "react";
import { HeartHandshake, MapPin, CheckCircle2, ArrowUpRight, ShieldCheck, Navigation, PawPrint, LogOut } from "lucide-react";
import { api } from "../data/api";
import { clearAuthSession, loadAuthSession, saveAuthSession } from "../data/auth";
import { adaptReports } from "../data/reportAdapter";

export default function VolunteerPage(){
 const [session,setSession]=useState(()=>loadAuthSession());
 const [authMode,setAuthMode]=useState("login");
 const [authEmail,setAuthEmail]=useState(""),[authPassword,setAuthPassword]=useState(""),[authName,setAuthName]=useState(""),[authBusy,setAuthBusy]=useState(false);
 const [name,setName]=useState(()=>loadAuthSession()?.name||""),[contact,setContact]=useState(""),[area,setArea]=useState(""),[availability,setAvailability]=useState("available"),[coords,setCoords]=useState(null),[done,setDone]=useState(false),[reports,setReports]=useState([]),[busy,setBusy]=useState(false),[message,setMessage]=useState("");
 const token=session?.access_token||null;

 useEffect(()=>{let active=true;api.listReports({status:"open"}).then(payload=>{if(active)setReports(adaptReports(payload).filter(r=>r.status==="open"));}).catch(err=>{if(active)setMessage(err.message||"Unable to load open reports.");});return()=>{active=false;};},[]);

 async function handleAuth(e){
  e.preventDefault();setMessage("");setAuthBusy(true);
  try{
   const res=authMode==="signup"
    ? await api.signup({email:authEmail.trim(),password:authPassword,name:authName.trim()||null})
    : await api.login({email:authEmail.trim(),password:authPassword});
   const saved=saveAuthSession(res);
   setSession(saved);
   if(saved.name&&!name)setName(saved.name);
   setAuthPassword("");
   setMessage(authMode==="signup"?"Account created and signed in.":"Signed in.");
  }catch(err){setMessage(err.message||"Authentication failed.");}
  finally{setAuthBusy(false);}
 }

 function handleSignOut(){
  clearAuthSession();setSession(null);setDone(false);setMessage("Signed out.");
 }

 function locate(){
  if(!navigator.geolocation){setMessage("Geolocation is not available on this device.");return;}
  navigator.geolocation.getCurrentPosition(p=>{setCoords({latitude:p.coords.latitude,longitude:p.coords.longitude});setMessage("");},()=>setMessage("Enable location access to register your volunteer area."),{enableHighAccuracy:true,timeout:10000});
 }
 async function register(e){
  e.preventDefault();setMessage("");
  if(!token){setMessage("Please sign in first to register your volunteer profile.");return;}
  let targetCoords=coords;
  if(!targetCoords){
   const q=area.trim();
   if(!q){setMessage("Enter your city / neighbourhood or capture your location.");return;}
   setBusy(true);
   try{
    const resp=await fetch(`https://nominatim.openstreetmap.org/search?format=json&limit=1&q=${encodeURIComponent(q)}`);
    const results=await resp.json();
    if(!Array.isArray(results)||results.length===0){
     setMessage("Could not find that city/neighbourhood. Try a more specific name or capture coordinates.");
     setBusy(false);return;
    }
    targetCoords={latitude:parseFloat(results[0].lat),longitude:parseFloat(results[0].lon)};
    setCoords(targetCoords);
   }catch{
    setMessage("Location lookup failed. Please click 'Capture service-area coordinates'.");
    setBusy(false);return;
   }
  }
  setBusy(true);
  try{await api.registerVolunteer({name:name.trim(),contact_info:contact.trim()||null,latitude:targetCoords.latitude,longitude:targetCoords.longitude,max_radius_km:10,availability},token);setDone(true);}
  catch(err){setMessage(err.message||"Registration failed.");}
  finally{setBusy(false);}
 }
 async function claim(id){
  if(!token){setMessage("Please sign in first to claim a report.");return;}
  try{await api.claimReport(id,token);setReports(current=>current.filter(r=>r.id!==id));setMessage("Report claimed successfully.");}
  catch(err){setMessage(err.message||"Could not claim report.");}
 }

 return <main className="vol-page"><section className="vol-hero"><div><div className="eyebrow light">SHOW UP WITH A LITTLE WARMTH</div><h1>Be part of the<br/><em>helping paws.</em></h1><p>Offer your time, local knowledge or a helping hand. Every act of care matters.</p></div><div className="vol-hero-art"><HeartHandshake size={82}/><span>CARE IS A<br/>COMMUNITY ACT</span></div></section>
 <section className="vol-content"><div className="vol-form panel">
  {!session?(
   <div>
    <div className="eyebrow">VOLUNTEER ACCOUNT</div>
    <h2>{authMode==="signup"?"Create an account":"Sign in"}</h2>
    <p className="muted">Create an account or sign in first — then you can set your service area and claim open cases.</p>
    <form onSubmit={handleAuth}>
     {authMode==="signup"&&<label className="field-label">Full name<input value={authName} onChange={e=>setAuthName(e.target.value)} placeholder="Your name"/></label>}
     <label className="field-label">Email<input required type="email" value={authEmail} onChange={e=>setAuthEmail(e.target.value)} placeholder="you@example.org"/></label>
     <label className="field-label">Password<input required type="password" minLength={authMode==="signup"?8:1} value={authPassword} onChange={e=>setAuthPassword(e.target.value)} placeholder={authMode==="signup"?"Minimum 8 characters":"Your password"}/></label>
     <button className="btn btn-primary full-btn" disabled={authBusy}>{authBusy?"Please wait…":(authMode==="signup"?"Create account":"Sign in")} <ArrowUpRight size={16}/></button>
    </form>
    {message&&<p className="form-error" style={{marginTop:12}}>{message}</p>}
    <button type="button" className="location-button" style={{marginTop:10}} onClick={()=>{setAuthMode(m=>m==="login"?"signup":"login");setMessage("");}}>
     {authMode==="login"?"New here? Create a volunteer account":"Already have an account? Sign in"}
    </button>
   </div>
  ):(
   <>
    <div style={{marginBottom:24,paddingBottom:16,borderBottom:"1px solid rgba(0,0,0,0.08)",display:"flex",justifyContent:"space-between",alignItems:"center",gap:12}}>
     <div><div className="eyebrow">SIGNED IN</div><b>{session.name||session.email}</b><small style={{display:"block"}}>{session.email}</small></div>
     <button type="button" className="btn btn-outline" onClick={handleSignOut}><LogOut size={14}/> Sign out</button>
    </div>
    <div className="eyebrow">TAKE THE FIRST STEP</div><h2>Volunteer registration</h2><p className="muted">Register your availability and service area.</p>{done?<div className="inline-success"><CheckCircle2/><div><b>Thanks, {name}!</b><p>Your volunteer profile has been saved by the backend.</p></div></div>:<form onSubmit={register}><label className="field-label">Your name<input required value={name} onChange={e=>setName(e.target.value)} placeholder="Full name"/></label><label className="field-label">Contact information<input value={contact} onChange={e=>setContact(e.target.value)} placeholder="Phone or email" type="text"/></label><label className="field-label">City / neighbourhood<input value={area} onChange={e=>setArea(e.target.value)} placeholder="e.g. Agra, Lucknow, Delhi"/></label><button type="button" className="location-button" onClick={locate}><Navigation size={16}/> Capture GPS coordinates (optional)</button>{coords&&<p className="coords-text"><MapPin size={13}/> {coords.latitude.toFixed(5)}, {coords.longitude.toFixed(5)}</p>}<label className="field-label">Availability<select value={availability} onChange={e=>setAvailability(e.target.value)}><option value="available">Available</option><option value="unavailable">Unavailable</option></select></label><p className="privacy-note"><ShieldCheck size={16}/> Contact details are stored privately and never exposed in public nearby lookups.</p>{message&&<p className="form-error" style={{marginBottom:12}}>{message}</p>}<button className="btn btn-primary full-btn" disabled={busy}>{busy?"Submitting…":"Register as volunteer"} <ArrowUpRight size={16}/></button></form>}
   </>
  )}
 <p className="detail-disclaimer">Service radius is currently set to 10 km. Token is kept in session storage for this browser session.</p></div>
 <div className="nearby-panel"><div className="eyebrow">OPEN CASES</div><h2>Reports needing help</h2><p className="muted">Open reports are loaded from the PawShield API. Sign in to claim a case.</p>{reports.map(r=><article className="nearby-case" key={r.id}>{r.image?<img src={r.image} alt=""/>:<span className="nearby-image-placeholder"><PawPrint size={20}/></span>}<div><b>{r.title}</b><small><MapPin size={12}/>{r.place}</small>{r.risk&&<span className={`risk-pill ${r.risk}`}>{r.risk} priority</span>}</div><button className="claim-btn" onClick={()=>claim(r.id)} disabled={!token}>Claim</button></article>)}{reports.length===0&&<p className="muted">No open reports are currently available.</p>}</div></section></main>;
}
