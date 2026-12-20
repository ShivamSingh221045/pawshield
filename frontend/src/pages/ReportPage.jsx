import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Camera, MapPin, Navigation, UploadCloud, X, CheckCircle2, ArrowLeft, Info } from "lucide-react";
import { api, USE_MOCK_API } from "../data/api";

const MAX_FILE_SIZE = 10 * 1024 * 1024;
const ALLOWED_TYPES = ["image/jpeg", "image/png"];

export default function ReportPage(){
  const [file,setFile]=useState(null),[preview,setPreview]=useState(""),[description,setDescription]=useState(""),[location,setLocation]=useState(""),[coords,setCoords]=useState(null),[submitted,setSubmitted]=useState(false),[error,setError]=useState(""),[busy,setBusy]=useState(false);
  const inputRef=useRef(null);
  function chooseFile(f){
    if(!f)return;
    if(!ALLOWED_TYPES.includes(f.type)){setError("Please choose a JPG or PNG image.");return;}
    if(f.size>MAX_FILE_SIZE){setError("Image must be 10 MB or smaller.");return;}
    setError("");setFile(f);setPreview(URL.createObjectURL(f));
  }
  function locate(){
    if(!navigator.geolocation){setError("Geolocation is not available. Please use a device with location support.");return;}
    navigator.geolocation.getCurrentPosition(p=>{setCoords({latitude:p.coords.latitude,longitude:p.coords.longitude});setLocation(current=>current||"Current location captured");setError("");},()=>setError("Location permission was unavailable. Please enable location access to submit accurate coordinates."),{enableHighAccuracy:true,timeout:10000});
  }
  async function submit(e){
    e.preventDefault();
    if(!description.trim()){setError("Please add a description.");return;}
    if(!file){setError("Please add a JPG or PNG photo.");return;}
    if(!coords){setError("Please capture your current location so the report includes valid coordinates.");return;}
    setError("");setBusy(true);
    try{
      if(!USE_MOCK_API){
        // Step 1: request metadata and a presigned upload URL from the PawShield API.
        const created=await api.createReport({
          description:description.trim(),
          latitude:coords.latitude,
          longitude:coords.longitude,
          content_type:file.type,
          file_size_bytes:file.size,
        });
        if(!created?.report_id||!created?.upload_url)throw new Error("The API did not return the required report_id and upload_url.");
        // Step 2: send only Content-Type to S3. No API auth/request ID headers.
        await api.uploadToPresignedUrl(created.upload_url,file);
        // Step 3: tell the backend the S3 upload has completed.
        await api.confirmUpload(created.report_id);
      }
      setSubmitted(true);
    }catch(err){setError(err.message||"Could not submit the report. Please try again.");}
    finally{setBusy(false);}
  }
  if(submitted)return <main className="form-page"><div className="success-card"><div className="success-icon"><CheckCircle2 size={36}/></div><div className="eyebrow">{USE_MOCK_API?"DEMO SUBMISSION COMPLETE":"REPORT SUBMITTED"}</div><h1>Thank you for <em>noticing.</em></h1><p>{USE_MOCK_API?"This is a local preview. The report has not been sent to the PawShield backend.":"Your report and photo have been submitted. The backend will process the image and update its status."}</p><div className="success-actions"><button className="btn btn-primary" onClick={()=>{setSubmitted(false);setFile(null);setPreview("");setDescription("");setLocation("");setCoords(null);}}>Create another report</button><Link className="btn btn-outline" to="/map">Explore map</Link></div></div></main>;
  return <main className="form-page"><div className="form-intro"><Link to="/" className="back-link"><ArrowLeft size={15}/> Back home</Link><div className="eyebrow">HELP US LOOK CLOSER</div><h1>Report an animal<br/><em>in need.</em></h1><p>A clear photo and a little context can help people understand what’s happening and where support may be needed.</p><div className="privacy-note"><Info size={17}/> Only share a location you are comfortable disclosing. Keep a safe distance from the animal.</div></div>
    <form className="report-form panel" onSubmit={submit}>
      <div className="form-title"><div><span className="form-step">01 / REPORT DETAILS</span><h2>Tell us what you saw</h2></div><span className="required-note">* Required</span></div>
      <label className="field-label">What’s happening? <span>*</span><textarea rows="4" value={description} onChange={e=>setDescription(e.target.value)} placeholder="Describe the animal, its condition and anything that may help a volunteer understand the situation..." required maxLength={1000}/></label>
      <div className="field-label">Add a photo <small>JPG or PNG · up to 10 MB</small></div>
      <input ref={inputRef} type="file" accept="image/jpeg,image/png" hidden onChange={e=>chooseFile(e.target.files?.[0])}/>
      {preview?<div className="upload-preview"><img src={preview} alt="Selected animal preview"/><div><b>{file.name}</b><small>{(file.size/1024/1024).toFixed(2)} MB</small><button type="button" className="remove-file" onClick={()=>{setFile(null);setPreview("");}}> <X size={14}/> Remove photo</button></div></div>:<button type="button" className="upload-box" onClick={()=>inputRef.current?.click()}><span><UploadCloud size={23}/></span><b>Choose an animal photo</b><small>JPG or PNG, maximum 10 MB</small></button>}
      <div className="form-divider"></div>
      <div className="form-title"><div><span className="form-step">02 / LOCATION</span><h2>Where did you see them?</h2></div></div>
      <label className="field-label">Nearby landmark (optional; coordinates are sent to the API)<input value={location} onChange={e=>setLocation(e.target.value)} placeholder="e.g. near City Mall, Golghar"/></label>
      <button type="button" className="location-button" onClick={locate}><Navigation size={16}/> Use my current location</button>
      {coords&&<p className="coords-text"><MapPin size={13}/> Location captured: {coords.latitude.toFixed(5)}, {coords.longitude.toFixed(5)}</p>}
      {error&&<p className="form-error">{error}</p>}
      <div className="form-footnote">{USE_MOCK_API?"Local mock mode is enabled. Submissions are not transmitted.":"Your description and captured coordinates are sent to the PawShield API; the image is uploaded directly to private S3. Landmark text is not sent."}</div>
      <button type="submit" className="btn btn-primary submit-btn" disabled={busy}>{busy?"Submitting…":USE_MOCK_API?"Preview demo report":"Submit report"} <Camera size={17}/></button>
    </form></main>;
}
