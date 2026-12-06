import {useEffect,useLayoutEffect,useRef,useState,type ComponentProps,type ReactNode} from "react";
import {ChartColumn,Check,ChevronLeft,ChevronRight,Layers3,LogOut,Maximize2,Menu,Minimize2,Moon,Plus,Settings,Sun,UserRound,X,ZoomIn,ZoomOut} from "lucide-react";
import {Composer} from "../components/Composer";
import {OriginalPDF} from "../components/OriginalPDF";
import type {StudentUsage} from "./StudentsManagement";
import {Wave} from "../components/Wave";
import {BrandIdentity,PilotThemeFrame,type Mode,type Palette} from "./PilotBranding";

export type StudentPreviewDevice = "laptop"|"mobile";
const lightWordmark="/auth/assets/uniflyleaf-logo.png";
const darkWordmark="/landing/components/footer-wordmark.png";

function Attribution({mode,mobile=false}:{mode:Mode;mobile?:boolean}){
 return <div className={"pilot-brand-footer student-attribution"+(mobile?" student-attribution-mobile":"")}>
  <img src={mode==="dark"?darkWordmark:lightWordmark} alt="UniFlyleaf"/>
  <span>Powered by UniFlyleaf</span>
 </div>;
}

/** Public presentation surface. The caller supplies everything that reads or writes a real conversation. */
export function PilotStudentSurface({name,image,mode,palette,setMode,composer,onStart,history,conversation,
 extras,reference,onSwitch,settings,device,previewNotice}:{
 name:string;image:string|null;mode:Mode;palette?:Palette;setMode:(next:Mode)=>void;
 composer:ComponentProps<typeof Composer>;onStart:()=>void;history?:(close:()=>void)=>ReactNode;
 conversation?:ReactNode;extras?:ReactNode;reference?:ReactNode;onSwitch?:()=>void;settings?:Omit<SettingsProps,"mode"|"setMode"|"close">;
 device?:StudentPreviewDevice;previewNotice?:string;
}){
 const [mobile,setMobile]=useState(false);
 const [settingsOpen,setSettingsOpen]=useState(false);
 const settingsButton=useRef<HTMLButtonElement>(null),menuButton=useRef<HTMLButtonElement>(null);
 const closeChats=()=>setMobile(false);
 function closeSettings(){
  setSettingsOpen(false);
  const button=settingsButton.current;
  if(button?.getClientRects().length)button.focus();else menuButton.current?.focus();
 }
 useEffect(()=>{
  if(!mobile)return;
  function escape(event:KeyboardEvent){
   if(event.key==="Escape"&&!document.querySelector("dialog[open]")){
    setMobile(false);menuButton.current?.focus();
   }
  }
  window.addEventListener("keydown",escape);
  return ()=>window.removeEventListener("keydown",escape);
 },[mobile]);
 const ChatArea=device?"div":"main";
 return <PilotThemeFrame mode={mode} palette={palette}
  className={"workspace pilot-student pilot-student-surface"+(reference?" has-ref":"")+(device?" student-preview-"+device:" student-chat-restored")}>
  <Wave/>
  <aside className={"sidebar"+(mobile?" shown":"")}>
   {device?<BrandIdentity name={name} logo={image}/>:<div className="student-sidebar-identity">
    {image?<img src={image} alt={name}/>:<strong>{name}</strong>}
   </div>}
   <button className="new" disabled={composer.busy} onClick={()=>{onStart();closeChats()}}><Plus/>New Chat</button>
   {settings&&<button ref={settingsButton} className="feedback student-settings-trigger" aria-haspopup="dialog"
      onClick={()=>{closeChats();setSettingsOpen(true)}}><Settings/>Settings</button>}
   <h4>Previous Chats</h4>
   <nav aria-label="Previous chats">{history?history(closeChats):<p>No saved conversations in preview.</p>}</nav>
   {device?<Attribution mode={mode}/>:<div className="student-company-logo">
    <img src={mode==="dark"?darkWordmark:lightWordmark} alt="UniFlyleaf"/>
    <span>Powered by UniFlyleaf</span>
   </div>}
  </aside>
  <header className="tools">
   <button ref={menuButton} className="mobile" aria-label={mobile?"Close chat navigation":"Open chat navigation"}
    aria-expanded={mobile} onClick={()=>setMobile(!mobile)}>{device?"Chats":<Menu/>}</button>
   <span className="student-header-name" title={name}>{name}</span>
   <div className="student-mobile-brand">{device?<BrandIdentity name={name} logo={image}/>:<span>{name}</span>}</div>
   {onSwitch&&<button onClick={onSwitch}>{location.pathname.startsWith("/demo/")?"Switch demo role":"Switch workspace"}</button>}
  </header>
  <ChatArea className="center">
   {conversation??<div className="welcome">
    {device&&<img src={mode==="dark"?darkWordmark:lightWordmark} alt=""/>}
    {device?<h3>Ready to assist you</h3>:<h1>Welcome to {name}</h1>}
    <p>{device?"Ask about your university handbook or university announcements.":
     "Ask anything about your university, its policies, instructions, and academic guidelines."}</p>
    {previewNotice&&<p className="student-preview-notice" role="status">{previewNotice}</p>}
   </div>}
   {extras}
   <Composer {...composer}/>
   {device&&<Attribution mode={mode} mobile/>}
  </ChatArea>
  {device?reference:<div className="refslot student-reference-slot" id="student-reference"
    data-open={Boolean(reference)} inert={!reference}>{reference}</div>}
  {settings&&settingsOpen&&<StudentSettings {...settings} mode={mode} setMode={setMode} close={closeSettings}/>}
 </PilotThemeFrame>;
}

export type StudentAcademicProfile = {
 student_audience?: "local"|"international"|"unknown";
 state?: string;
 faculty_name?: string;
 programme_name?: string;
 intake_name?: string;
};
type SettingsProps = {
 mode:Mode;setMode:(mode:Mode)=>void;close:()=>void;
 name:string;university:string;remaining:number|null;usage?:StudentUsage;
 loadProfile:(signal:AbortSignal)=>Promise<StudentAcademicProfile>;signOut:()=>void;
};
const settingsTabs=[["Appearance",Sun],["Usage",ChartColumn],["Academic Profile",UserRound]] as const;

function StudentUsageMeters({usage,remaining}:{usage?:StudentUsage;remaining:number|null}){
 const today=usage?.periods.day;
 const questions=usage?.effective.questions_day;
 const conversations=usage?.effective.conversations_day;
 const left=typeof questions==="number"&&typeof today?.questions==="number"
  ?Math.max(0,questions-today.questions):remaining;
 const counters=[
  {label:"Daily Questions",value:today?.questions,limit:questions,remaining:false},
  {label:"Questions Remaining",value:left??undefined,limit:questions,remaining:true},
  {label:"Daily Conversation Limit",value:today?.conversations,limit:conversations,remaining:false},
 ];
 return <div className="student-usage-meters">{counters.map(({label,value,limit,remaining:showRemaining})=>{
  const finite=typeof limit==="number"&&limit>=0;
  const available=typeof value==="number";
  const text=limit===null?"Unlimited":finite&&available
   ?showRemaining?`${value} left`:`${value} / ${limit} used`
   :finite?`${limit} per day`:available?String(value):"Unavailable";
  return <div className="student-usage-meter" key={label}>
   <div><span>{label}</span><strong>{text}</strong></div>
   {finite&&available?<progress aria-label={label} aria-valuetext={text}
      max={Math.max(limit,1)} value={Math.min(Math.max(value,0),limit)}/>:
     <span className="student-usage-track" aria-hidden="true"/>}
  </div>;
 })}</div>;
}

/** The original Settings navigation and appearance controls, backed only by Pilot session data. */
function StudentSettings({mode,setMode,close,name,university,remaining,usage,loadProfile,signOut}:SettingsProps){
 const dialog=useRef<HTMLDialogElement>(null);
 const [tab,setTab]=useState<typeof settingsTabs[number][0]>("Appearance");
 const [profile,setProfile]=useState<StudentAcademicProfile|null>(null);
 const [profileError,setProfileError]=useState(false);
 useEffect(()=>{
  const modal=dialog.current!;
  modal.showModal();
  return ()=>modal.close();
 },[]);
 useEffect(()=>{
  if(tab!=="Academic Profile")return;
  const controller=new AbortController();
  setProfile(null);setProfileError(false);
  void loadProfile(controller.signal).then(value=>{if(!controller.signal.aborted)setProfile(value)},
   ()=>{if(!controller.signal.aborted)setProfileError(true)});
  return ()=>controller.abort();
 },[tab,loadProfile]);
 function dismiss(){dialog.current?.close();close()}
 const audience=profile?.student_audience;
 const academicRows=[
  ["Student category",audience==="local"?"Local":audience==="international"?"International":"Not confirmed"],
  ["Faculty",profile?.faculty_name],["Academic programme",profile?.programme_name],["Intake",profile?.intake_name],
 ];
 return <dialog className="settings-dialog student-settings" ref={dialog} aria-labelledby="student-settings-title"
   onCancel={event=>{event.preventDefault();dismiss()}}
   onClick={event=>{if(event.target===dialog.current)dismiss()}}>
  <div className="settings-grid">
   <aside><h2 id="student-settings-title"><Settings/>Settings</h2>
    <nav aria-label="Settings sections">{settingsTabs.map(([label,Icon])=>
     <button key={label} aria-current={tab===label?"page":undefined} onClick={()=>setTab(label)}><Icon/>{label}</button>)}</nav>
    <button className="student-sign-out" onClick={signOut}><LogOut/>Sign out</button>
   </aside>
   <section aria-label={tab}><button className="settings-close" aria-label="Close settings" onClick={dismiss}><X/></button><h3>{tab}</h3>
   {tab==="Appearance"&&<><p>Choose your chat appearance.</p><div className="appearance">
    {(["light","dark"] as const).map(value=><button key={value} aria-pressed={mode===value} onClick={()=>setMode(value)}>
      {value==="light"?<Sun/>:<Moon/>}{value==="light"?"Light Mode":"Dark Mode"}{mode===value&&<Check/>}
    </button>)}</div></>}
   {tab==="Usage"&&<>
    <StudentUsageMeters usage={usage} remaining={remaining}/>
   </>}
   {tab==="Academic Profile"&&<>
    <dl className="student-settings-details"><dt>Student name</dt><dd>{name}</dd><dt>University</dt><dd>{university}</dd>
     {profile&&academicRows.filter(([,value])=>Boolean(value)).map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
     {profile?.state&&<><dt>Academic profile</dt><dd>{profile.state==="confirmed"?"Confirmed":"Not confirmed"}</dd></>}
    </dl>
    {!profile&&<p role={profileError?"alert":"status"}>{profileError?"Academic information could not be loaded.":"Loading academic information…"}</p>}
    {profile&&<p>Contact your university to update or confirm your academic details.</p>}
   </>}
   </section>
  </div>
 </dialog>;
}

export type StudentCitation = {
 id:string;title:string;quote:string;source_url:string;document_id?:string;
 poster_url?:string;image_url?:string;pdf_url?:string;pdf_page?:number|null;version?:number;kind?:string;historical?:boolean;
};
export function studentCitationLabel(source:StudentCitation){
 if(Number.isInteger(source.pdf_page)&&source.pdf_page!>0)return "PDF p. "+source.pdf_page;
 if(source.kind==="event"||source.kind==="announcement")return "Announcement";
 if(source.image_url)return "Image";
 return "Source";
}
export type StudentReferenceSelection = {citations:StudentCitation[];index:number;source:StudentCitation};
type StudentReferenceProps = {
 selection:StudentReferenceSelection;university:string;close:()=>void;select:(index:number)=>void;
 openOriginal:(source:StudentCitation)=>Promise<{url:string;type:string}>;
};
const viewerUrl="/chat/preview-assets/pdf-viewer.js";
type PdfRuntime={getDocument(options:{url:string}):{promise:Promise<{numPages:number}>;destroy:()=>Promise<void>}};

async function pdfPageCount(url:string){
 // The existing lazy viewer loads PDF.js and configures its worker. Read the page count from
 // the authorized blob, not a known handbook or an inferred maximum from the cited excerpts.
 await import(viewerUrl);
 const runtime=(globalThis as typeof globalThis&{pdfjsLib?:PdfRuntime}).pdfjsLib;
 if(!runtime)throw Error("The PDF viewer is unavailable.");
 const task=runtime.getDocument({url});
 try{return (await task.promise).numPages}finally{await task.destroy()}
}

/** Original reference layout and PDF renderer with Pilot citation IDs and no legacy source fallback. */
export function StudentReference({selection,university,close,select,openOriginal}:StudentReferenceProps){
 const {source,citations,index}=selection;
 const [expanded,setExpanded]=useState(false),[mode,setMode]=useState<"excerpts"|"original">(
   source.image_url ? "original" : "excerpts");
 const [page,setPage]=useState(source.pdf_page??1),[zoom,setZoom]=useState<number|null>(null);
 const [loaded,setMedia]=useState<{source:StudentCitation;url:string;type:string;pages:number|null}|null>(null);
 const media=loaded?.source===source&&mode==="original"?loaded:null;
 const [failure,setFailure]=useState(""),[attempt,setAttempt]=useState(0);
 const isPdf=typeof source.pdf_page==="number"&&Number.isInteger(source.pdf_page)&&source.pdf_page>0;
 const allowed=Boolean(source.pdf_url||source.image_url||source.poster_url);
 useEffect(()=>{
  function key(event:KeyboardEvent){
   if(event.defaultPrevented||event.key!=="Escape"||document.querySelector("dialog[open]"))return;
   if(expanded)setExpanded(false);else close();
  }
  window.addEventListener("keydown",key);
  return ()=>window.removeEventListener("keydown",key);
 },[expanded,close]);
 useLayoutEffect(()=>{
  setPage(source.pdf_page??1);
  if(source.image_url){setMode("original");setZoom(null)}
  else if(!isPdf||!source.pdf_url){setMode("excerpts");setZoom(null)}
 },[source,isPdf]);
 useEffect(()=>{
  setMedia(null);setFailure("");
  if(mode!=="original"||!allowed)return;
  let disposed=false,url:string|undefined;
  async function load(){
   const asset=await openOriginal(source);
   if(disposed){URL.revokeObjectURL(asset.url);return}
   url=asset.url;
   const pdf=asset.type==="application/pdf";
   if(isPdf!==pdf)throw Error("The original does not match the referenced document type.");
   let pages:number|null=null;
   if(pdf){
    try{pages=await pdfPageCount(asset.url)}
    catch{
     if(!disposed){
      setMedia({source,...asset,pages:null});
      setFailure("The PDF could not be rendered here. You can still open the authorized file in a new tab.");
     }
     return;
    }
   }
   if(!disposed){
    if(pages!==null&&(source.pdf_page??1)>pages)throw Error("The cited page is not available in the original PDF.");
    setMedia({source,...asset,pages});
   }
  }
  void load().catch(()=>{if(!disposed)setFailure("The original could not be opened. The cited excerpt is still available.")});
  return ()=>{disposed=true;if(url)URL.revokeObjectURL(url)};
  // Page and zoom change only the renderer, not the original permission check or blob.
 },[mode,allowed,source,openOriginal,attempt,isPdf]);
 const viewingPdf=mode==="original"&&isPdf;
 const hasOriginalTab=isPdf||allowed;
 const pageText=isPdf?`PDF page ${viewingPdf?page:source.pdf_page}${viewingPdf&&media?.pages?" / "+media.pages:""}`:
  citations.length>1?`Source ${index+1} of ${citations.length}`:"Source excerpt";
 return <aside aria-label="Reference" className={"reference"+(expanded?" expanded":"")}>
  <header><Layers3/><h2>Reference</h2><button aria-label="Close reference" onClick={close}><X/></button></header>
  {hasOriginalTab&&<nav className="reference-modes" aria-label="Reference viewing mode">
   <button aria-pressed={mode==="excerpts"} onClick={()=>setMode("excerpts")}>UniFlyleaf View</button>
   <button aria-pressed={mode==="original"} onClick={()=>setMode("original")}>{isPdf?"Original PDF":source.poster_url?"Original poster":"Original image"}</button>
  </nav>}
  <div className="refbar">
   {(isPdf||citations.length>1)&&<button aria-label={viewingPdf?"Previous PDF page":"Previous cited source"}
    disabled={viewingPdf?!media||page<=1:index===0} onClick={()=>viewingPdf?setPage(value=>value-1):select(index-1)}><ChevronLeft/></button>}
   <strong aria-live="polite">{pageText}</strong>
   {(isPdf||citations.length>1)&&<button aria-label={viewingPdf?"Next PDF page":"Next cited source"}
    disabled={viewingPdf?!media?.pages||page>=media.pages:index===citations.length-1}
    onClick={()=>viewingPdf?setPage(value=>value+1):select(index+1)}><ChevronRight/></button>}
   <button aria-label={expanded?"Reduce reference":"Expand reference"} aria-pressed={expanded}
    onClick={()=>setExpanded(!expanded)}>{expanded?<Minimize2/>:<Maximize2/>}</button>
  </div>
  {mode==="excerpts"?<article className="paper">
   <div className="paperhead">{university}</div><h3>{source.title}</h3><section>{source.quote}</section>
   {source.historical&&<p>Historical citation. Check current university policies before relying on it.</p>}
   <footer>{source.version?`Version ${source.version} · `:""}{isPdf?`PDF page ${source.pdf_page}`:"Source excerpt"}</footer>
  </article>:!allowed?<p role="status">The university has not made this original available. You can still read the cited excerpt.</p>:
  failure?<div className="student-reference-status"><p role="alert">{failure}</p>
   {media?.type==="application/pdf"&&<a href={media.url+"#page="+page} target="_blank" rel="noopener noreferrer">Open PDF in new tab</a>}
   <button onClick={()=>{setFailure("");setAttempt(n=>n+1)}}>Try again</button></div>:
  !media?<p role="status">Opening the authorized original…</p>:media.type==="application/pdf"?<>
   <div className="pdf-tools" role="group" aria-label="PDF zoom">
    <a href={media.url+"#page="+page} target="_blank" rel="noopener noreferrer">Open PDF in new tab</a>
    <button aria-label="Zoom out" disabled={zoom===50} onClick={()=>setZoom(value=>Math.max(50,(value??100)-25))}><ZoomOut/></button>
    <button aria-label="Fit PDF to panel width" onClick={()=>setZoom(null)}>{zoom===null?"Fit width":zoom+"%"}</button>
    <button aria-label="Zoom in" disabled={zoom===200} onClick={()=>setZoom(value=>Math.min(200,(value??100)+25))}><ZoomIn/></button>
   </div>
   <OriginalPDF page={page} zoom={zoom} sourceUrl={media.url} viewerUrl={viewerUrl}/>
  </>:<figure className="pilot-poster"><img src={media.url} alt={"Original "+source.title}/></figure>}
 </aside>;
}
