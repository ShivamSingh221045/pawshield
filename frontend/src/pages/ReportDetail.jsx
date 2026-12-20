import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { MapPin, ArrowLeft, Clock3, Cloud, ShieldAlert, HeartHandshake, PawPrint } from "lucide-react";
import { api, USE_MOCK_API } from "../data/api";
import { getAccessToken } from "../data/auth";
import { adaptReport } from "../data/reportAdapter";
export default function ReportDetail(){
  const {reportId}=useParams();
  const [report,setReport]=useState(null),[loading,setLoading]=useState(true),[error,setError]=useState(""),[claiming,setClaiming]=useState(false);
  const token=getAccessToken();
  useEffect(()=>{let active=true;api.getReport(reportId).then(value=>{if(active)setReport(adaptReport(value));}).catch(err=>{if(active)setError(err.message||"Unable to load this report.");}).finally(()=>{if(active)setLoading(false);});return()=>{active=false;};},[reportId]);
  async function claim(){
    if(!token||!report)return;
    setClaiming(true);setError("");
    try{const updated=await api.claimReport(report.id,token);setReport(adaptReport(updated));}
    catch(err){setError(err.message||"Unable to claim report.");}
    finally{setClaiming(false);}
  }
  const r=report;
  if(loading)return <main className="empty-page"><h1>Loading report…</h1></main>;
  if(!r)return <main className="empty-page"><h1>We couldn't find that case.</h1>{error&&<p>{error}</p>}<Link className="btn btn-primary" to="/map">Back to map</Link></main>;
  return <main className="detail-page"><Link className="back-link" to="/map"><ArrowLeft size={15}/> Back to map</Link><div className="detail-grid"><div>{r.image?<img className="detail-image" src={r.image} alt={r.animal}/>:<div className="detail-image image-placeholder"><PawPrint size={42}/></div>}<div className="detail-description panel"><span className="form-step">WHAT WAS REPORTED</span><h2>About this sighting</h2><p>{r.description}</p><div className="detail-location"><MapPin size={17}/><span><b>{r.place}</b><small>{USE_MOCK_API?"Approximate mock location":"Coordinates returned by the PawShield API"}</small></span></div></div></div><div className="detail-info"><div className="eyebrow">CASE {r.id}</div><h1>{r.title}</h1><div className="detail-pills">{r.risk&&<span className={`risk-pill ${r.risk}`}>{r.risk} priority</span>}<span className="status-pill">{r.status}</span></div><div className="detail-facts"><div><Clock3/><span><small>Reported</small><b>{r.age}</b></span></div><div><Cloud/><span><small>Weather context</small><b>{r.weather}</b></span></div><div><ShieldAlert/><span><small>Animal</small><b>{r.animal}</b></span></div></div><div className="care-callout"><HeartHandshake/><div><b>How can you help?</b><p>Stay safe, avoid stressing the animal and contact a trusted local animal-welfare organisation if urgent assistance is needed.</p></div></div><p className="detail-disclaimer">{r.risk?"Risk classification is supplied by the backend analysis.":"Risk classification is pending backend analysis."}</p>{error&&<p className="form-error">{error}</p>}{token&&r.status==="open"?<button className="btn btn-primary full-btn" onClick={claim} disabled={claiming}>{claiming?"Claiming…":"Claim this case"} <HeartHandshake size={16}/></button>:<Link className="btn btn-primary full-btn" to="/volunteer">{r.status==="open"?"Sign in to claim":"Explore volunteering"} <HeartHandshake size={16}/></Link>}</div></div></main>;
}
