import { useMemo, useState } from "react";
import { MapContainer, TileLayer, Marker, Popup, useMap } from "react-leaflet";
import L from "leaflet";
import { Link } from "react-router-dom";
import { MapPin, SlidersHorizontal, List, Map as MapIcon, Search, X, ArrowUpRight } from "lucide-react";
import { demoReports } from "../data/demo";

const icons={
  High:L.divIcon({className:"custom-marker",html:'<span class="marker marker-high"></span>',iconSize:[22,22],iconAnchor:[11,11]}),
  Medium:L.divIcon({className:"custom-marker",html:'<span class="marker marker-medium"></span>',iconSize:[22,22],iconAnchor:[11,11]}),
  Low:L.divIcon({className:"custom-marker",html:'<span class="marker marker-low"></span>',iconSize:[22,22],iconAnchor:[11,11]})
};
function Recenter({center}){const map=useMap();map.setView(center,map.getZoom());return null;}

export default function MapPage(){
  const [risk,setRisk]=useState("All"),[status,setStatus]=useState("All"),[query,setQuery]=useState(""),[selected,setSelected]=useState(null),[view,setView]=useState("map");
  const reports=useMemo(()=>demoReports.filter(r=>(risk==="All"||r.risk===risk)&&(status==="All"||r.status===status)&&(`${r.title} ${r.place} ${r.animal}`.toLowerCase().includes(query.toLowerCase()))),[risk,status,query]);
  const center=[26.755,83.383];
  return <main className="map-page"><div className="map-heading"><div><div className="eyebrow">COMMUNITY CASE EXPLORER</div><h1>Care, <em>closer to home.</em></h1><p>Explore reported animal-welfare cases around the community.</p></div><span className="demo-label">DEMO DATA · NOT LIVE</span></div>
    <div className="map-toolbar"><div className="search-wrap"><Search size={17}/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search by area or animal..."/>{query&&<button onClick={()=>setQuery("")}><X size={14}/></button>}</div><div className="toolbar-filters"><select value={risk} onChange={e=>setRisk(e.target.value)}><option>All</option><option>High</option><option>Medium</option><option>Low</option></select><select value={status} onChange={e=>setStatus(e.target.value)}><option>All</option><option>Open</option><option>In progress</option><option>Resolved</option></select></div><div className="view-toggle"><button className={view==="map"?"active":""} onClick={()=>setView("map")}><MapIcon size={16}/></button><button className={view==="list"?"active":""} onClick={()=>setView("list")}><List size={16}/></button></div></div>
    <div className={`map-layout ${view==="list"?"list-only":""}`}><div className="map-canvas"><MapContainer center={center} zoom={13} scrollWheelZoom={true}><TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"/><Recenter center={center}/>{reports.map(r=><Marker key={r.id} position={[r.lat,r.lng]} icon={icons[r.risk]} eventHandlers={{click:()=>setSelected(r)}}><Popup><b>{r.title}</b><br/>{r.place}<br/><Link to={`/reports/${r.id}`}>View case →</Link></Popup></Marker>)}</MapContainer><div className="map-legend"><b>Priority</b><span><i className="legend-dot high"></i>High</span><span><i className="legend-dot medium"></i>Medium</span><span><i className="legend-dot low"></i>Low</span></div></div>
      <aside className="map-side"><div className="side-head"><div><span className="form-step">REPORT FEED</span><h2>{reports.length} sample cases</h2></div><SlidersHorizontal size={18}/></div>{reports.length===0?<div className="no-results">No demo cases match these filters.</div>:reports.map(r=><button className={`map-report ${selected?.id===r.id?"chosen":""}`} key={r.id} onClick={()=>setSelected(r)}><img src={r.image} alt=""/><span className="map-report-content"><b>{r.title}</b><small><MapPin size={12}/>{r.place}</small><span className="map-report-tags"><i className={`risk-dot ${r.risk.toLowerCase()}`}></i>{r.risk} priority · {r.status}</span></span></button>)}
      {selected&&<div className="selected-case"><button className="close-selected" onClick={()=>setSelected(null)}><X size={15}/></button><span className="form-step">SELECTED CASE</span><h3>{selected.title}</h3><p>{selected.description}</p><Link className="text-link" to={`/reports/${selected.id}`}>View report details <ArrowUpRight size={14}/></Link></div>}
      </aside></div><p className="map-disclaimer">Map pins and case details are seeded demonstration data. They do not represent verified current incidents. Location precision is illustrative.</p>
  </main>
}
