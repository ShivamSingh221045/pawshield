import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Camera, MapPin, Navigation, UploadCloud, X, CheckCircle2, ArrowLeft, Info } from "lucide-react";

export default function ReportPage(){
  const [file,setFile]=useState(null),[preview,setPreview]=useState(""),[description,setDescription]=useState(""),[animal,setAnimal]=useState("Dog"),[location,setLocation]=useState(""),[coords,setCoords]=useState(null),[submitted,setSubmitted]=useState(false),[error,setError]=useState("");
  const inputRef=useRef(null);
  function chooseFile(f){if(!f)return;if(!["image/jpeg","image/png","image/webp"].includes(f.type)){setError("Please choose a JPG, PNG or WEBP image.");return;}if(f.size>5*1024*1024){setError("Image must be 5 MB or smaller.");return;}setError("");setFile(f);setPreview(URL.createObjectURL(f));}
  function locate(){if(!navigator.geolocation){setError("Geolocation is not available. You can enter the location manually.");return;}navigator.geolocation.getCurrentPosition(p=>{setCoords({lat:p.coords.latitude,lng:p.coords.longitude});setLocation("Current location captured");setError("");},()=>setError("Location permission was unavailable. Please enter a nearby address or landmark."),{enableHighAccuracy:true,timeout:10000});}
  function submit(e){e.preventDefault();if(!description.trim()||!location.trim()){setError("Please add a description and location.");return;}setError("");setSubmitted(true);}
  if(submitted)return <main className="form-page"><div className="success-card"><div className="success-icon"><CheckCircle2 size={36}/></div><div className="eyebrow">DEMO SUBMISSION COMPLETE</div><h1>Thank you for <em>noticing.</em></h1><p>Your sample report has been captured in this demo experience. It has <b>not</b> been sent to the PawShield backend or rescue teams.</p><div className="success-actions"><button className="btn btn-primary" onClick={()=>{setSubmitted(false);setFile(null);setPreview("");setDescription("");setLocation("");setCoords(null);}}>Create another report</button><Link className="btn btn-outline" to="/map">Explore map</Link></div></div></main>;
  return <main className="form-page"><div className="form-intro"><Link to="/" className="back-link"><ArrowLeft size={15}/> Back home</Link><div className="eyebrow">HELP US LOOK CLOSER</div><h1>Report an animal<br/><em>in need.</em></h1><p>A clear photo and a little context can help people understand what’s happening and where support may be needed.</p><div className="privacy-note"><Info size={17}/> Only share a location you are comfortable disclosing. Keep a safe distance from the animal.</div></div>
    <form className="report-form panel" onSubmit={submit}>
      <div className="form-title"><div><span className="form-step">01 / REPORT DETAILS</span><h2>Tell us what you saw</h2></div><span className="required-note">* Required</span></div>
      <label className="field-label">Animal type <span>*</span><select value={animal} onChange={e=>setAnimal(e.target.value)}><option>Dog</option><option>Cat</option><option>Other / Not sure</option></select></label>
      <label className="field-label">What’s happening? <span>*</span><textarea rows="4" value={description} onChange={e=>setDescription(e.target.value)} placeholder="Describe the animal, its condition and anything that may help a volunteer understand the situation..." required/></label>
      <div className="field-label">Add a photo <small>JPG, PNG or WEBP · up to 5 MB</small></div>
      <input ref={inputRef} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={e=>chooseFile(e.target.files?.[0])}/>
      {preview?<div className="upload-preview"><img src={preview} alt="Selected animal preview"/><div><b>{file.name}</b><small>{(file.size/1024/1024).toFixed(2)} MB</small><button type="button" className="remove-file" onClick={()=>{setFile(null);setPreview("");}}> <X size={14}/> Remove photo</button></div></div>:<button type="button" className="upload-box" onClick={()=>inputRef.current?.click()}><span><UploadCloud size={23}/></span><b>Choose an animal photo</b><small>Tap to browse your device</small></button>}
      <div className="form-divider"></div>
      <div className="form-title"><div><span className="form-step">02 / LOCATION</span><h2>Where did you see them?</h2></div></div>
      <label className="field-label">Address or nearby landmark <span>*</span><input value={location} onChange={e=>setLocation(e.target.value)} placeholder="e.g. near City Mall, Golghar" required/></label>
      <button type="button" className="location-button" onClick={locate}><Navigation size={16}/> Use my current location</button>
      {coords&&<p className="coords-text"><MapPin size={13}/> Location captured: {coords.lat.toFixed(5)}, {coords.lng.toFixed(5)}</p>}
      {error&&<p className="form-error">{error}</p>}
      <div className="form-footnote">This is a frontend demo. No report is transmitted or rescue response triggered.</div>
      <button type="submit" className="btn btn-primary submit-btn">Review demo report <Camera size={17}/></button>
    </form></main>
}
