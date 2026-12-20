import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { HeartHandshake, MapPin, CheckCircle2, ArrowUpRight, ShieldCheck, Navigation, PawPrint } from "lucide-react";
import { api, USE_MOCK_API } from "../data/api";
import { adaptReports } from "../data/reportAdapter";

// D1 auth will provide this token. No login or token-storage scheme is assumed here.
const getAccessToken = () => null;

export default function VolunteerPage(){
 const [name,setName]=useState(""),[contact,setContact]=useState(""),[area,setArea]=useState(""),[availability,setAvailability]=useState("available"),[coords,setCoords]=useState(null),[done,setDone]=useState(false),[reports,setReports]=useState([]),[busy,setBusy]=useState(false),[message,setMessage]=useState("");
 const token=getAccessToken();
 useEffect(()=>{let active=true;api.listReports({status:"open"}).then(payload=>{if(active)setReports(adaptReports(payload).filter(r=>r.status==="open"));}).catch(err=>{if(active)setMessage(err.message||"Unable to load open reports.");});return()=>{active=false;};},[]);
 function locate(){
  if(!navigator.geolocation){setMessage("Geolocation is not available on this device.");return;}
  navigator.geolocation.getCurrentPosition(p=>{setCoords({latitude:p.coords.latitude,longitude:p.coords.longitude});setMessage("");},()=>setMessage("Enable location access to register your volunteer area."),{enableHighAccuracy:true,timeout:10000});
 }
 async function register(e){
  e.preventDefault();setMessage("");
  if(!coords){setMessage("Capture your location before registration.");return;}
  if(!token){setMessage("Volunteer registration is ready, but it requires the D1 authentication token. No profile was created.");return;}
  setBusy(true);
  try{await api.registerVolunteer({name:name.trim(),contact_info:contact.trim()||null,latitude:coords.latitude,longitude:coords.longitude,max_radius_km:10,availability},token);setDone(true);}
  catch(err){setMessage(err.message||"Registration failed.");}
  finally{setBusy(false);}
 }
 async function claim(id){
  if(!token){setMessage("Claiming a report requires the D1 authentication token. No claim was sent.");return;}
  try{await api.claimReport(id,token);setReports(current=>current.filter(r=>r.id!==id));setMessage("Report claimed successfully.");}
  catch(err){setMessage(err.message||"Could not claim report.");}
 }
 return <main className="vol-page"><section className="vol-hero"><div><div className="eyebrow light">SHOW UP WITH A LITTLE WARMTH</div><h1>Be part of the<br/><em>helping paws.</em></h1><p>Offer your time, local knowledge or a helping hand. Every act of care matters.</p></div><div className="vol-hero-art"><HeartHandshake size={82}/><span>CARE IS A<br/>COMMUNITY ACT</span></div></section>
 <section className="vol-content"><div className="vol-form panel"><div className="eyebrow">TAKE THE FIRST STEP</div><h2>Volunteer registration</h2><p className="muted">Register your availability and service area.</p>{done?<div className="inline-success"><CheckCircle2/><div><b>Thanks, {name}!</b><p>Your volunteer profile has been saved by the backend.</p></div></div>:<form onSubmit={register}><label className="field-label">Your name<input required value={name} onChange={e=>setName(e.target.value)} placeholder="Full name"/></label><label className="field-label">Contact information<input value={contact} onChange={e=>setContact(e.target.value)} placeholder="Phone or email" type="text"/></label><label className="field-label">Neighbourhood (reference only; coordinates are used for matching)<input value={area} onChange={e=>setArea(e.target.value)} placeholder="City / neighbourhood"/></label><button type="button" className="location-button" onClick={locate}><Navigation size={16}/> Capture service-area coordinates</button>{coords&&<p className="coords-text"><MapPin size={13}/> {coords.latitude.toFixed(5)}, {coords.longitude.toFixed(5)}</p>}<label className="field-label">Availability<select value={availability} onChange={e=>setAvailability(e.target.value)}><option value="available">Available</option><option value="unavailable">Unavailable</option></select></label><p className="privacy-note"><ShieldCheck size={16}/> Registration and profile updates require an authenticated volunteer account.</p><button className="btn btn-primary full-btn" disabled={busy}>{busy?"Submitting…":"Register as volunteer"} <ArrowUpRight size={16}/></button></form>}
 <p className="detail-disclaimer">Service radius is currently set to 10 km. Protected volunteer actions remain gated until the D1 authentication provider is connected.</p></div>
 <div className="nearby-panel"><div className="eyebrow">OPEN CASES</div><h2>Reports needing help</h2><p className="muted">Open reports are loaded from the PawShield API. Claiming requires volunteer authentication.</p>{reports.map(r=><article className="nearby-case" key={r.id}>{r.image?<img src={r.image} alt=""/>:<span className="nearby-image-placeholder"><PawPrint size={20}/></span>}<div><b>{r.title}</b><small><MapPin size={12}/>{r.place}</small>{r.risk&&<span className={`risk-pill ${r.risk}`}>{r.risk} priority</span>}</div><button className="claim-btn" onClick={()=>claim(r.id)} disabled={!token}>Claim</button></article>)}{reports.length===0&&<p className="muted">No open reports are currently available.</p>}<p className="detail-disclaimer">The claim endpoint is wired but remains unavailable until an authenticated token is supplied by the approved auth integration.</p></div></section>{message&&<p className="form-error" style={{maxWidth:1120,margin:"0 auto 24px"}}>{message}</p>}</main>;
}
