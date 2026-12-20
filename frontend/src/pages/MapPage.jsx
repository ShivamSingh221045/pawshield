import { useEffect, useMemo, useState } from "react";
import { MapContainer, TileLayer, Marker, Popup, CircleMarker, useMap } from "react-leaflet";
import L from "leaflet";
import { Link } from "react-router-dom";
import { MapPin, SlidersHorizontal, List, Map as MapIcon, Search, X, ArrowUpRight, PawPrint } from "lucide-react";
import { api, USE_MOCK_API } from "../data/api";
import { adaptReports } from "../data/reportAdapter";

const makeIcon = (risk) => L.divIcon({
  className:"custom-marker",
  html:`<span class="marker marker-${risk || "pending"}"></span>`,
  iconSize:[22,22],iconAnchor:[11,11]
});
const icons = {
  high:makeIcon("high"),
  medium:makeIcon("medium"),
  low:makeIcon("low"),
  critical:makeIcon("critical"),
  pending:makeIcon("pending"),
};
function Recenter({center}){const map=useMap();map.setView(center,map.getZoom());return null;}

export default function MapPage(){
  const [risk,setRisk]=useState("All"),[status,setStatus]=useState("All"),[query,setQuery]=useState(""),[selected,setSelected]=useState(null),[view,setView]=useState("map");
  const [allReports,setAllReports]=useState([]),[heatmap,setHeatmap]=useState([]),[loading,setLoading]=useState(true),[error,setError]=useState("");
  useEffect(()=>{
    let active=true;
    Promise.all([api.listReports(),api.getHeatmap().catch(()=>({points:[]}))])
      .then(([reportPayload,heatPayload])=>{
        if(!active)return;
        setAllReports(adaptReports(reportPayload));
        setHeatmap(heatPayload?.points||[]);
      })
      .catch(err=>{if(active)setError(err.message||"Unable to load reports.");})
      .finally(()=>{if(active)setLoading(false);});
    return()=>{active=false;};
  },[]);
  const reports=useMemo(()=>allReports.filter(r=>(risk==="All"||r.risk===risk)&&(status==="All"||r.status===status)&&(`${r.title} ${r.place} ${r.animal}`.toLowerCase().includes(query.toLowerCase()))),[allReports,risk,status,query]);
  const center=[26.755,83.383];
  return <main className="map-page"><div className="map-heading"><div><div className="eyebrow">COMMUNITY CASE EXPLORER</div><h1>Care, <em>closer to home.</em></h1><p>Explore reported animal-welfare cases around the community.</p></div><span className="demo-label">{USE_MOCK_API?"MOCK DATA":"LIVE API DATA"}</span></div>
    <div className="map-toolbar"><div className="search-wrap"><Search size={17}/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search by area or animal..."/>{query&&<button onClick={()=>setQuery("")}><X size={14}/></button>}</div><div className="toolbar-filters"><select value={risk} onChange={e=>setRisk(e.target.value)}><option value="All">All risks</option><option value="critical">Critical</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></select><select value={status} onChange={e=>setStatus(e.target.value)}><option value="All">All statuses</option><option value="processing">Processing</option><option value="open">Open</option><option value="claimed">Claimed</option><option value="in_progress">In progress</option><option value="rescued">Rescued</option><option value="closed">Closed</option><option value="failed">Failed</option></select></div><div className="view-toggle"><button className={view==="map"?"active":""} onClick={()=>setView("map")}><MapIcon size={16}/></button><button className={view==="list"?"active":""} onClick={()=>setView("list")}><List size={16}/></button></div></div>
    {error&&<p className="form-error">{error}</p>}
    <div className={`map-layout ${view==="list"?"list-only":""}`}><div className="map-canvas"><MapContainer center={center} zoom={13} scrollWheelZoom={true}><TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"/><Recenter center={center}/>{heatmap.map((point,i)=><CircleMarker key={`heat-${i}`} center={[point.latitude,point.longitude]} radius={Math.max(5,Math.min(18,5+point.intensity*13))} pathOptions={{color:point.max_risk_level==="critical"?"#8d3150":"#d4a449",fillOpacity:0.16,weight:1}}><Popup>{point.report_count} report(s) · {point.max_risk_level} hotspot</Popup></CircleMarker>)}{reports.filter(r=>Number.isFinite(r.lat)&&Number.isFinite(r.lng)).map(r=><Marker key={r.id} position={[r.lat,r.lng]} icon={icons[r.risk]||icons.pending} eventHandlers={{click:()=>setSelected(r)}}><Popup><b>{r.title}</b><br/>{r.place}<br/><Link to={`/reports/${r.id}`}>View case →</Link></Popup></Marker>)}</MapContainer><div className="map-legend"><b>Risk level</b><span><i className="legend-dot critical"></i>Critical</span><span><i className="legend-dot high"></i>High</span><span><i className="legend-dot medium"></i>Medium</span><span><i className="legend-dot low"></i>Low</span><small>Heatmap circles show aggregated hotspots.</small></div></div>
      <aside className="map-side"><div className="side-head"><div><span className="form-step">REPORT FEED</span><h2>{loading?"Loading…":`${reports.length} reports`}</h2></div><SlidersHorizontal size={18}/></div>{reports.length===0?<div className="no-results">{loading?"Loading reports…":"No reports match these filters."}</div>:reports.map(r=><div key={r.id}><button className={`map-report ${selected?.id===r.id?"chosen":""}`} onClick={()=>setSelected(cur=>cur?.id===r.id?null:r)}>{r.image?<img src={r.image} alt=""/>:<span className="map-report-placeholder"><PawPrint size={20}/></span>}<span className="map-report-content"><b>{r.title}</b><small><MapPin size={12}/>{r.place}</small><span className="map-report-tags"><i className={`risk-dot ${r.risk||"pending"}`}></i>{r.risk||"risk pending"} · {r.status}</span></span></button>{selected?.id===r.id&&<div className="selected-case" style={{margin:"8px 0 12px"}}><button className="close-selected" onClick={()=>setSelected(null)}><X size={15}/></button><span className="form-step">SELECTED CASE</span><h3>{selected.title}</h3><p>{selected.description}</p><Link className="text-link" to={`/reports/${selected.id}`}>View report details <ArrowUpRight size={14}/></Link></div>}</div>)}
      </aside></div><p className="map-disclaimer">{USE_MOCK_API?"Mock mode is enabled; reports are illustrative sample data.":"Report pins and heatmap are loaded from the PawShield API. Heatmap circles represent aggregated report hotspots."}</p>
  </main>;
}
