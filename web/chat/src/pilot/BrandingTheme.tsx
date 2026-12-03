import {usePresentedUniversityLogo} from "./UniversityLogoPresentation";
import {useEffect,useId,useRef,useState,type ChangeEvent,type FormEvent} from "react";
import {ChevronDown,CloudUpload,History,Info,Landmark,Laptop,MessageSquare,Palette as PaletteIcon,Plus,
 RotateCcw,Save,Smartphone,Trash2} from "lucide-react";
import {Composer} from "../components/Composer";
import {Wave} from "../components/Wave";
import {
 AppearanceToggle,BrandIdentity,COLORS,MODES,PilotThemeFrame,colorIssue,notifyBrandingPublished,useBrandLogo,
 type BrandConfig,type LoadLogo,type Mode,type Palette,type PublishedBrand
} from "./PilotBranding";
import {BrandingColorControls} from "./BrandingColorControls";
import {PilotStudentSurface,type StudentPreviewDevice} from "./PilotStudentSurface";

type Request = <T>(body?:unknown)=>Promise<T>;
type Data = {
 published:PublishedBrand;defaults:BrandConfig;revision:number;draft:(BrandConfig&{has_logo:boolean})|null;
 permissions:{write:boolean;publish:boolean};
 history:{version:number;display_name:string;published_at:string}[];
};
type LogoEdit = "keep"|"remove"|"replace";
const modeName:Record<Mode,string> = {light:"Light Mode",dark:"Dark Mode"};
const asConfig = ({display_name,light,dark}:BrandConfig):BrandConfig=>({display_name,light,dark});

async function encodeLogo(file:File){
 const data=new Uint8Array(await file.arrayBuffer());
 let binary="";
 for(let offset=0;offset<data.length;offset+=8192)binary+=String.fromCharCode(...data.subarray(offset,offset+8192));
 return {mime:file.type,original:btoa(binary)};
}

function ThemePreview({config,image}:{config:BrandConfig;image:string|null}){
 const [mode,setMode]=useState<Mode>("light");
 const [message,setMessage]=useState("");
 const [previewSent,setPreviewSent]=useState(false);
 return <section className="pilot-theme-preview" aria-label="Student Chat preview">
  <div className="pilot-brand-preview-heading"><h2>Student Chat preview</h2>
   <AppearanceToggle mode={mode} change={setMode} label="Preview appearance"/>
  </div>
  <PilotThemeFrame mode={mode} palette={config[mode]} className="workspace pilot-brand-sample">
   <Wave/>
   <aside className="sidebar">
    <BrandIdentity name={config.display_name} logo={image}/>
    <button className="new" type="button" onClick={()=>{setMessage("");setPreviewSent(false);}}><Plus/>New Chat</button>
    <footer className="pilot-brand-footer">Powered by UniFlyleaf</footer>
   </aside>
   <div className="center">
    <div className="welcome"><h3>Ready to assist you</h3>
     {previewSent&&<p role="status">Preview message cleared.</p>}
    </div>
    <Composer demo value={message} change={setMessage} send={()=>{if(message.trim()){setMessage("");setPreviewSent(true);}}}
      busy={false} options={{model:"Local mock",universities:[{id:"preview",name:config.display_name}]}} university="preview"
      chooseUniversity={()=>{}} error="" retry={()=>{}}/>
   </div>
  </PilotThemeFrame>
 </section>;
}

function AdminThemePreview({config,image}:{config:BrandConfig;image:string|null}){
 const [mode,setMode]=useState<Mode>("light"), [device,setDevice]=useState<StudentPreviewDevice>("laptop");
 const [message,setMessage]=useState(""),[previewSent,setPreviewSent]=useState(false);
 return <section className="admin-glass brand-preview" aria-label="Student Chat preview" data-preview-device={device}>
  <div className="brand-panel-heading brand-preview-heading">
   <MessageSquare aria-hidden="true"/>
   <div><h2>Student Chat preview</h2><p>See your draft as students would see it.</p></div>
   <div className="brand-preview-options">
    <div className="brand-device-select" role="group" aria-label="Preview device">
     <button className="admin-pill qa-choice" type="button" aria-pressed={device==="laptop"}
      onClick={()=>setDevice("laptop")}><Laptop aria-hidden="true"/>Laptop</button>
     <button className="admin-pill qa-choice" type="button" aria-pressed={device==="mobile"}
      onClick={()=>setDevice("mobile")}><Smartphone aria-hidden="true"/>Mobile</button>
    </div>
    <AppearanceToggle mode={mode} change={setMode} label="Preview appearance"/>
   </div>
  </div>
  <div className="brand-preview-stage">
   <div className="brand-device-frame" data-device={device}>
    {device==="laptop"?<div className="brand-browser-chrome" aria-hidden="true">
     <div className="brand-browser-tabs"><span className="brand-window-lights"><i/><i/><i/></span><span className="brand-browser-tab">UniFlyleaf · Student Chat</span></div>
     <span className="brand-browser-address">Local design preview</span>
    </div>:<div className="brand-phone-top" aria-hidden="true"/>}
    <PilotStudentSurface device={device} name={config.display_name} image={image} mode={mode} palette={config[mode]}
     setMode={setMode} onStart={()=>{setMessage("");setPreviewSent(false);}}
     previewNotice={previewSent?"Preview message cleared. Nothing was sent.":undefined}
     composer={{
      demo:true,value:message,change:setMessage,busy:false,
      send:()=>{if(message.trim()){setMessage("");setPreviewSent(true);}},
      options:{model:"Local mock",universities:[{id:"preview",name:config.display_name}]},
      university:"preview",chooseUniversity:()=>{},error:"",retry:()=>{},
     }}/>
   </div>
  </div>
  <p className="brand-preview-help"><Info aria-hidden="true"/>Local preview only. Messages are not sent or saved.</p>
 </section>;
}

type BrandingGuard = {current:(()=>boolean)|null};
export function BrandingTheme({root,request,loadLogo,presentation,leaveGuard}:{
 root:string;request:Request;loadLogo:LoadLogo;presentation?:"admin";leaveGuard?:BrandingGuard;
}){
 const admin=presentation==="admin";
 const [data,setData]=useState<Data|null>(null);
 const [config,setConfig]=useState<BrandConfig|null>(null);
 const [logoEdit,setLogoEdit]=useState<LogoEdit>("keep");
 const [file,setFile]=useState<File|null>(null);
 const [preview,setPreview]=useState<{file:File;url:string}|null>(null);
 const [busy,setBusy]=useState(false),[error,setError]=useState(""),[status,setStatus]=useState("");
 const [historyOpen,setHistoryOpen]=useState(false);
 const [openColor,setOpenColor]=useState<`${Mode}.${keyof Palette}`|null>(null);
 const upload=useRef<HTMLInputElement>(null), pending=useRef(false), latest=useRef(false);
 const historyId=useId(), logoHint=useId();
 const saved=data?.draft??data?.published;
 const savedPath=saved?.has_logo?(data?.draft?root+"/admin/branding/"+data.revision+"/logo":
  root+"/branding/"+data?.published.version+"/logo"):null;
 const savedLogo=useBrandLogo(savedPath,loadLogo);
 useEffect(()=>{
  let live=true;
  request<Data>().then(value=>{
   if(live){setData(value);setConfig(asConfig(value.draft??value.published));}
  }).catch(err=>{if(live)setError(err.message);});
  return ()=>{live=false;};
 },[request]);
 useEffect(()=>{
  if(!file)return;
  const url=URL.createObjectURL(file);
  setPreview({file,url});
  return ()=>URL.revokeObjectURL(url);
 },[file]);

 const dirty=!!config&&!!saved&&(JSON.stringify(config)!==JSON.stringify(asConfig(saved))||logoEdit!=="keep");
 const validation=config?MODES.flatMap(mode=>COLORS.map(field=>colorIssue(mode,config[mode][field]))):[];
 const valid=!!config&&config.display_name.trim().length>=1&&config.display_name.trim().length<=160&&!validation.some(Boolean);
 const source=logoEdit==="remove"?null:logoEdit==="replace"?(preview?.file===file?preview?.url??null:null):savedLogo;
 const image=usePresentedUniversityLogo(source);
 latest.current=dirty;

 useEffect(()=>{
  if(!admin||!leaveGuard)return;
  const currentRoute=location.pathname+location.search;
  const guard=()=>!pending.current&&(!latest.current||window.confirm("Leave without saving your branding changes?"));
  function beforeUnload(event:BeforeUnloadEvent){
   if(pending.current||latest.current){event.preventDefault();event.returnValue="";}
  }
  function onHistory(event:PopStateEvent){
   if(location.pathname+location.search===currentRoute||guard())return;
   event.stopImmediatePropagation();history.pushState(null,"",currentRoute);
  }
  leaveGuard.current=guard;
  window.addEventListener("beforeunload",beforeUnload);
  window.addEventListener("popstate",onHistory,true);
  return ()=>{
   if(leaveGuard.current===guard)leaveGuard.current=null;
   window.removeEventListener("beforeunload",beforeUnload);
   window.removeEventListener("popstate",onHistory,true);
  };
 },[admin,leaveGuard]);

 async function change(action?:"save"|"publish"|"discard"|"restore"){
  if(pending.current)return;
  pending.current=true;
  setBusy(true);setError("");setStatus("");
  try{
   if(action){
    const working=action==="save"&&config?{
     config:{...config,display_name:config.display_name.trim()},logo_action:logoEdit,
     ...(logoEdit==="replace"&&file?{file:await encodeLogo(file)}:{})
    }:{};
    await request({action,revision:data?.revision,...working});
    if(action==="publish")notifyBrandingPublished(root);
   }
   const updated=await request<Data>();
   setData(updated);setConfig(asConfig(updated.draft??updated.published));setLogoEdit("keep");setFile(null);
   setStatus(action?{
    save:"Draft saved. Students still see the published branding.",publish:"Theme published.",
    discard:"Unpublished changes discarded.",restore:"Default branding saved as a draft."
   }[action]:"Branding reloaded.");
  }catch(err){setError((err as Error).message);}
  finally{pending.current=false;setBusy(false);}
 }

 function submit(event:FormEvent<HTMLFormElement>){event.preventDefault();if(valid&&dirty)void change("save");}
 function pickLogo(event:ChangeEvent<HTMLInputElement>){
  const selected=event.currentTarget.files?.[0];
  if(!selected)return;
  if(!["image/png","image/jpeg"].includes(selected.type)||selected.size>2097152){
   if(admin)event.currentTarget.value="";
   setError("Choose a PNG or JPEG logo of at most 2 MiB.");return;
  }
  setError("");setFile(selected);setLogoEdit("replace");
 }

 if(admin)return <section className="qa-design brand-admin" data-admin-controls="" aria-label="University branding settings">
  <p className="brand-apply-note"><Info aria-hidden="true"/>Publishing updates the university name, logo, and theme across Student Chat and all administration pages.</p>
  {error&&<div className="admin-glass brand-feedback" role="alert">
   <p>{error}</p>{!data&&<button className="admin-pill qa-choice" disabled={busy} onClick={()=>void change()}>Reload branding</button>}
  </div>}
  {status&&<p className="brand-status" role="status">{status}</p>}
  {!data&&!error&&<p className="admin-glass brand-feedback" role="status">Loading university branding…</p>}
  {data&&config&&<>
   <div className="brand-layout">
    <div className="brand-management">
     <p className="brand-status">
      {data.published.version?`Published version ${data.published.version}`:"Default branding is active"}
      {" · "}{data.draft?"Unpublished draft":"No saved draft"}{dirty?" · Unsaved changes":""}
     </p>
     <form className="brand-editor" onSubmit={submit}>
      <section className="admin-glass brand-card">
       <div className="brand-panel-heading"><Landmark aria-hidden="true"/><div>
        <h2>University identity</h2><p>Set the display name and logo students and administrators see.</p>
       </div></div>
       <fieldset className="brand-identity-fields" disabled={busy||!data.permissions.write}>
        <label className="qa-field"><span>University display name</span>
         <input className="qa-input" required maxLength={160} value={config.display_name}
          onChange={event=>setConfig({...config,display_name:event.currentTarget.value})}/>
        </label>
        <div className="qa-field"><span>University logo</span>
         <div className="brand-logo-row">
          <div className="brand-logo-stage">
           {image?<img src={image} alt="University logo preview"/>:<span aria-label="No university logo preview">
            {Array.from(config.display_name.trim()||data.defaults.display_name)[0]?.toUpperCase()??"U"}
           </span>}
          </div>
          <div className="brand-logo-options">
           <input key={data.revision+":"+logoEdit} ref={upload} hidden type="file" aria-label="University logo"
            aria-describedby={logoHint} accept="image/png,image/jpeg" onChange={pickLogo}/>
           {data.permissions.write&&<div className="brand-logo-actions">
            <button className="admin-pill qa-choice" type="button" onClick={()=>upload.current?.click()}>
             <CloudUpload aria-hidden="true"/>{saved?.has_logo||file?"Change Logo":"Choose Logo"}
            </button>
            {(saved?.has_logo||file)&&logoEdit!=="remove"&&<button className="admin-pill qa-choice"
             type="button" onClick={()=>{setFile(null);setLogoEdit("remove");}}><Trash2 aria-hidden="true"/>Remove Logo</button>}
            {logoEdit!=="keep"&&<button className="admin-pill qa-choice" type="button"
             onClick={()=>{setFile(null);setLogoEdit("keep");}}>Reset logo selection</button>}
           </div>}
           <small id={logoHint}>PNG or JPEG, up to 2 MiB. Transparent PNG works best.</small>
           {file&&<small>{file.name}</small>}
          </div>
         </div>
        </div>
       </fieldset>
      </section>
      <section className="admin-glass brand-card">
       <div className="brand-panel-heading"><PaletteIcon aria-hidden="true"/><div>
        <h2>Theme colors</h2><p>Choose a coordinated palette or adjust colors in either appearance.</p>
       </div></div>
       <BrandingColorControls draft={config} disabled={busy||!data.permissions.write} openColor={openColor}
        setOpenColor={setOpenColor} change={setConfig}/>
      </section>
      {(data.permissions.write||data.permissions.publish)&&<div className="admin-glass brand-actions">
       {data.permissions.write&&<>
        <button type="submit" className="qa-apply" disabled={busy||!dirty||!valid}><Save aria-hidden="true"/>Save Draft</button>
        <button type="button" className="admin-pill qa-choice" disabled={busy||(!data.draft&&!dirty)} onClick={()=>{
         if(window.confirm("Discard unpublished branding changes?"))void change(data.draft?"discard":undefined);
        }}><RotateCcw aria-hidden="true"/>Discard Unpublished Changes</button>
        <button type="button" className="admin-pill qa-choice" disabled={busy}
         onClick={()=>void change("restore")}><RotateCcw aria-hidden="true"/>Restore Default Branding</button>
       </>}
       {data.permissions.publish&&<button type="button" className="qa-apply" disabled={busy||!data.draft||dirty}
        onClick={()=>void change("publish")}><CloudUpload aria-hidden="true"/>Publish Theme</button>}
      </div>}
     </form>
     <section className="admin-glass brand-versions">
      <button className="admin-pill qa-choice brand-history-toggle" type="button" aria-expanded={historyOpen}
       aria-controls={historyId} onClick={()=>setHistoryOpen(value=>!value)}>
       <History aria-hidden="true"/><span>Published versions</span><ChevronDown aria-hidden="true"/>
      </button>
      <div className="brand-history-body" id={historyId} data-open={historyOpen} aria-hidden={!historyOpen} inert={!historyOpen}>
       <div>{data.history.length?<ol>{data.history.map(row=><li key={row.version}>
        <strong>v{row.version}</strong><span>{row.display_name}</span>
        <time dateTime={row.published_at}>{new Intl.DateTimeFormat("en-MY",{dateStyle:"medium",timeStyle:"short",timeZone:"Asia/Kuala_Lumpur"}).format(new Date(row.published_at))} MYT</time>
       </li>)}</ol>:<p>No custom branding has been published.</p>}</div>
      </div>
     </section>
    </div>
    <AdminThemePreview config={{...config,display_name:config.display_name.trim()||data.defaults.display_name}} image={image}/>
   </div>
  </>}
 </section>;

 return <section className="pilot-brand-panel" aria-label="University branding settings">
  {error&&<div className="pilot-notice" role="alert"><p>{error}</p>
   <button type="button" className="pilot-control" disabled={busy} onClick={()=>void change()}>Reload branding</button>
  </div>}
  {status&&<p className="pilot-notice" role="status">{status}</p>}
  {!data&&!error&&<p role="status">Loading university branding…</p>}
  {data&&config&&<>
   <p className="pilot-brand-status">{data.published.version?`Published version ${data.published.version}`:"Default branding is active"}
    {" · "}{data.draft?"Unpublished draft":"No saved draft"}{dirty?" · Unsaved changes":""}</p>
   <div className="pilot-brand-grid">
    <form className="pilot-event-editor pilot-brand-editor" onSubmit={submit}>
     <h2>University identity</h2>
     <fieldset disabled={busy||!data.permissions.write}>
      <label>University display name<input required maxLength={160} value={config.display_name}
        onChange={event=>setConfig({...config,display_name:event.target.value})}/></label>
      <label>University logo<input key={data.revision+":"+logoEdit} type="file" accept="image/png,image/jpeg"
       onChange={pickLogo}/></label>
      <p>PNG or JPEG, up to 2 MiB.</p>
      {file&&<p>{file.name}</p>}
      {(saved?.has_logo||file)&&logoEdit!=="remove"&&<button className="pilot-control" type="button" onClick={()=>{setFile(null);setLogoEdit("remove");}}>
       Remove logo
      </button>}
      {logoEdit!=="keep"&&<button className="pilot-control" type="button" onClick={()=>{setFile(null);setLogoEdit("keep");}}>
       Reset logo selection
      </button>}
     </fieldset>
     <div className="pilot-brand-palettes">
      {MODES.map(mode=><fieldset key={mode} disabled={busy||!data.permissions.write}><legend>{modeName[mode]}</legend>
       {COLORS.map(field=>{
        const id=`branding-${mode}-${field}`;
        const issue=colorIssue(mode,config[mode][field]);
        return <label key={field}>{modeName[mode]} {field} color
         <input maxLength={7} value={config[mode][field]} spellCheck={false} autoComplete="off"
          aria-invalid={!!issue} aria-describedby={issue?id:undefined}
          onChange={event=>setConfig({...config,[mode]:{...config[mode],[field]:event.target.value}})}/>
         {issue&&<span className="pilot-brand-field-error" id={id}>{issue}</span>}
        </label>;
       })}
      </fieldset>)}
     </div>
     <div className="pilot-row">
      {data.permissions.write&&<>
       <button type="submit" className="pilot-primary" disabled={busy||!dirty||!valid}>Save Draft</button>
       <button type="button" className="pilot-control" disabled={busy||(!data.draft&&!dirty)} onClick={()=>{
        if(!window.confirm("Discard unpublished branding changes?"))return;
        void change(data.draft?"discard":undefined);
       }}>Discard Unpublished Changes</button>
       <button type="button" className="pilot-control" disabled={busy} onClick={()=>void change("restore")}>Restore Default Branding</button>
      </>}
      {data.permissions.publish&&<button type="button" className="pilot-primary" disabled={busy||!data.draft||dirty}
       onClick={()=>void change("publish")}>Publish Theme</button>}
     </div>
    </form>
    <ThemePreview config={{...config,display_name:config.display_name.trim()||data.defaults.display_name}} image={image}/>
   </div>
   <details><summary>Published versions</summary>
    {data.history.length?<ol>{data.history.map(row=><li key={row.version}>v{row.version} · {row.display_name}
     {" · "}{new Intl.DateTimeFormat("en-MY",{dateStyle:"medium",timeStyle:"short",timeZone:"Asia/Kuala_Lumpur"}).format(new Date(row.published_at))} MYT
    </li>)}</ol>:<p>No custom branding has been published.</p>}
   </details>
  </>}
 </section>;
}
