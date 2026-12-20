import { useEffect, useState } from "react";
import { Routes, Route, NavLink, Link, useLocation } from "react-router-dom";
import { PawPrint, Menu, X, ArrowUpRight, MapPin, ShieldCheck, HeartHandshake, Snowflake, Plus, Search, Bell, ChevronRight } from "lucide-react";
import { api, USE_MOCK_API } from "./data/api";
import { adaptReports } from "./data/reportAdapter";
import ReportPage from "./pages/ReportPage";
import MapPage from "./pages/MapPage";
import VolunteerPage from "./pages/VolunteerPage";
import AdminPage from "./pages/AdminPage";
import ReportDetail from "./pages/ReportDetail";

function Header() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const links = [{to:"/",label:"Home"},{to:"/map",label:"Explore map"},{to:"/report",label:"Report an animal"},{to:"/volunteer",label:"Volunteer"}];
  return <header className="site-header">
    <div className="nav-wrap">
      <Link to="/" className="brand" onClick={()=>setOpen(false)}><span className="brand-mark"><PawPrint size={21}/></span><span>paw<span>shield</span><small>WINTER CARE NETWORK</small></span></Link>
      <nav className={open ? "nav-links mobile-open" : "nav-links"}>
        {links.map(l=><NavLink key={l.to} to={l.to} end={l.to==="/"} onClick={()=>setOpen(false)} className={({isActive})=>isActive?"nav-link active":"nav-link"}>{l.label}</NavLink>)}
        <Link className="btn btn-primary nav-cta" to="/report" onClick={()=>setOpen(false)}>Get help <ArrowUpRight size={16}/></Link>
      </nav>
      <button className="mobile-menu" onClick={()=>setOpen(!open)} aria-label="Toggle navigation">{open?<X/>:<Menu/>}</button>
    </div>
    {location.pathname.startsWith("/admin") && <div className="admin-strip">DEMO ADMIN WORKSPACE <span>Sample data only</span></div>}
  </header>
}

function Footer() {
  return <footer className="footer"><div className="footer-main"><div className="brand footer-brand"><span className="brand-mark"><PawPrint size={21}/></span><span>paw<span>shield</span><small>WINTER CARE NETWORK</small></span></div><p>Small acts of warmth can make a world of difference.</p><div className="footer-links"><Link to="/map">Explore cases</Link><Link to="/report">Report an animal</Link><Link to="/volunteer">Volunteer</Link></div></div><div className="footer-bottom"><span>© 2026 PawShield · Student hackathon prototype</span><span>AI supports prioritisation. People make the difference.</span></div></footer>
}

function Home() {
  const [filter,setFilter]=useState("All");
  const [reports,setReports]=useState([]);
  useEffect(()=>{let active=true;api.listReports().then(payload=>{if(active)setReports(adaptReports(payload));}).catch(()=>{});return()=>{active=false;};},[]);
  const shown=reports.filter(r=>filter==="All"||r.risk===filter);
  return <main>
    <section className="hero">
      <div className="hero-bg-orb orb-one"></div><div className="hero-bg-orb orb-two"></div>
      <div className="hero-inner">
        <div className="hero-copy">
          <div className="eyebrow light"><Snowflake size={14}/> WINTER CAN BE HARSH. KINDNESS CAN BE WARM.</div>
          <h1>Every paw<br/><em>deserves warmth.</em></h1>
          <p className="hero-lead">Spot an animal struggling in the cold? Let’s turn that moment of concern into a little more care, one report at a time.</p>
          <div className="hero-actions"><Link to="/report" className="btn btn-coral">Report an animal <ArrowUpRight size={17}/></Link><Link to="/map" className="btn btn-glass">Explore case map <MapPin size={16}/></Link></div>
          <div className="hero-note"><span className="note-dot"></span> A community-powered winter protection network</div>
        </div>
        <div className="hero-visual">
          <img src="https://images.unsplash.com/photo-1543466835-00a7907e9de1?w=1000" alt="A dog looking calmly toward the camera"/>
          <div className="image-sticker"><span className="sticker-icon"><HeartHandshake size={19}/></span><span><b>Care starts nearby</b><small>Notice · Report · Respond</small></span></div>
          <div className="snow-tag"><Snowflake size={16}/> WINTER CARE</div>
        </div>
      </div>
      <div className="hero-bottom"><span>BUILT FOR THE ONES WITHOUT A VOICE</span><span>GORAKHPUR, INDIA · {USE_MOCK_API?"MOCK EXPERIENCE":"LIVE API"}</span></div>
    </section>

    <section className="trust-row"><div><ShieldCheck/><span><b>Thoughtful reporting</b><small>Share what you see</small></span></div><div><MapPin/><span><b>Location-aware</b><small>Help starts close by</small></span></div><div><HeartHandshake/><span><b>Community-led</b><small>People helping paws</small></span></div></section>

    <section className="section how-section"><div className="section-heading"><div><div className="eyebrow">A LITTLE CARE GOES A LONG WAY</div><h2>From concern to <em>care.</em></h2></div><p>It doesn’t take a superhero to help an animal through winter. It takes someone who notices.</p></div>
      <div className="steps-grid"><article className="step-card"><span className="step-no">01</span><div className="step-icon"><Search/></div><h3>Notice</h3><p>See an animal without shelter, food or a safe place to rest?</p></article><article className="step-card"><span className="step-no">02</span><div className="step-icon"><MapPin/></div><h3>Report</h3><p>Share a photo, a short description and where the animal was seen.</p></article><article className="step-card"><span className="step-no">03</span><div className="step-icon"><HeartHandshake/></div><h3>Respond</h3><p>Volunteers can review nearby cases and coordinate practical help.</p></article></div>
    </section>

    <section className="section cases-section"><div className="section-heading"><div><div className="eyebrow">A WINDOW INTO THE COMMUNITY</div><h2>Cases that need <em>care.</em></h2></div><Link className="text-link" to="/map">Explore all cases <ArrowUpRight size={16}/></Link></div>
      <div className="filter-row">{["All","critical","high","medium","low"].map(f=><button key={f} className={filter===f?"filter-chip selected":"filter-chip"} onClick={()=>setFilter(f)}>{f==="All"?"All reports":`${f} priority`}</button>)}<span className="demo-label">{USE_MOCK_API?"MOCK REPORTS":"LIVE REPORTS"}</span></div>
      <div className="case-grid">{shown.slice(0,3).map(r=><Link to={`/reports/${r.id}`} className="case-card" key={r.id}><div className="case-photo">{r.image?<img src={r.image} alt={r.animal}/>:<div className="image-placeholder"><PawPrint size={28}/></div>}{r.risk&&<span className={`risk-pill ${r.risk}`}>{r.risk} priority</span>}</div><div className="case-body"><div className="case-meta"><span>{r.id}</span><span>{r.age}</span></div><h3>{r.title}</h3><p><MapPin size={14}/>{r.place}</p><div className="case-bottom"><span className={`status-dot ${r.status==="rescued"?"done":""}`}>{r.status}</span><span className="arrow-circle"><ArrowUpRight size={16}/></span></div></div></Link>)}</div>
    </section>

    <section className="volunteer-banner"><div className="banner-icon"><PawPrint size={28}/></div><div><div className="eyebrow light">YOUR TIME CAN CHANGE A DAY</div><h2>Be someone’s warm place.</h2><p>Join a community of people who believe every animal deserves care.</p></div><Link to="/volunteer" className="btn btn-light">Become a volunteer <ArrowUpRight size={16}/></Link></section>
    <div className="disclaimer">{USE_MOCK_API?"Mock experience: sample reports are illustrative and are not verified rescue requests.":"Live API experience: report information is provided by the PawShield backend. AI supports prioritisation and does not replace human judgement."}</div>
  </main>
}

function NotFound(){return <div className="empty-page"><PawPrint size={40}/><h1>Oops, this paw-print leads nowhere.</h1><Link className="btn btn-primary" to="/">Back home</Link></div>}

export default function App(){
  return <><Header/><Routes><Route path="/" element={<Home/>}/><Route path="/report" element={<ReportPage/>}/><Route path="/map" element={<MapPage/>}/><Route path="/reports/:reportId" element={<ReportDetail/>}/><Route path="/volunteer" element={<VolunteerPage/>}/><Route path="/volunteer/register" element={<VolunteerPage/>}/><Route path="/volunteer/dashboard" element={<VolunteerPage/>}/><Route path="/admin" element={<AdminPage/>}/><Route path="*" element={<NotFound/>}/></Routes><Footer/></>
}
