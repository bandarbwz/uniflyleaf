import {Fragment,useCallback,useEffect,useRef,useState,type FormEvent,type ReactNode} from "react";
import {OriginalPDF} from "../components/OriginalPDF";
import {AppearanceToggle,BrandIdentity,PilotThemeFrame,useBrandLogo,usePublishedBranding,type Mode,type PublishedBrand} from "./PilotBranding";

export type Identity = {token:string;name:string};
export type Context = {
 id:string; name:string; role:"platform_owner"|"university_owner"|"university_admin"|"student";
 onboarding_status?:string|null;
};
export type Contexts = {contexts:Context[]; restrictions:{name:string;status:string}[]};
export type Request = <T>(path:string,body?:unknown,signal?:AbortSignal)=>Promise<T>;
const logo = "/auth/assets/uniflyleaf-logo.png";
const labels = {platform_owner:"Platform Owner",university_owner:"University Owner",university_admin:"University Admin",student:"Student"};
const formatStatus = (status:string)=>status.replaceAll("_"," ").replace(/^./,letter=>letter.toUpperCase());
const errorText = (cause:unknown)=>cause instanceof Error ? cause.message : "This request did not complete.";

export async function authorizeContext(request:Request,id:string,signal:AbortSignal){
 const context=await request<Context>("/api/pilot/context",{context:id},signal);
 return signal.aborted?null:context;
}

export function contextDestination(context:Context){
 if(context.role==="platform_owner")return "/pilot/platform/";
 if(context.role==="student")return "/pilot/chat/";
 return context.role==="university_owner"&&context.onboarding_status&&context.onboarding_status!=="activated"
  ? "/pilot/onboarding/" : "/pilot/admin/";
}

export function PilotAccessStatus({identity,data,select,signOut,reload,request,loading,registration,bootError}: {
 identity:Identity;data:Contexts|null;select:(context:Context)=>void;
 signOut:()=>void;reload:()=>void;request:Request;loading:boolean;registration:boolean;bootError:string;
}){
 const [notice,setNotice]=useState("");
 const [error,setError]=useState("");
 const [busy,setBusy]=useState(false);
 const choosing=!registration&&!loading&&(data?.contexts.length??0)>1;
 const noContext=!loading&&data?.contexts.length===0;
 async function register(){
  setBusy(true);setError("");setNotice("");
  try{
   const result=await request<{status:string}>("/api/pilot/registration",{});
   setNotice(result.status==="approved"?"Registration approved.":result.status==="pending"?
    "Your registration is waiting for university approval.":"Your university rejected this registration.");
   reload();
  }catch(cause){setError(errorText(cause))}finally{setBusy(false)}
 }
 return <main className="pilot-login pilot-onboarding-entry"><section>
  <img src={logo} alt="UniFlyleaf"/>
  <h1>{choosing?"Choose your workspace":registration?"Student registration":"University access"}</h1>
  <p>{identity.name}</p>
  {loading&&<p role="status">Checking your university access…</p>}
  {choosing&&data?.contexts.map(context=><button className="pilot-control" key={context.id}
    onClick={()=>select(context)}>{context.name} · {labels[context.role]}</button>)}
  {noContext&&<p>No active workspace is available for this account.</p>}
  {!loading&&!!data?.restrictions.length&&<ul>{data.restrictions.map((entry,index)=>
    <li key={index}>{entry.name} · {formatStatus(entry.status)}</li>)}</ul>}
  {(registration||noContext&&data?.restrictions.length===0)&&<button className="pilot-control" disabled={busy||loading}
    onClick={()=>void register()}>Register with verified university email</button>}
  {registration&&<a href="/pilot/access/">Continue to your workspace</a>}
  <button className="pilot-control" disabled={busy||loading} onClick={reload}>Check access again</button>
  <button className="pilot-control" onClick={signOut}>Sign out</button>
  {notice&&<p role="status">{notice}</p>}
  {(error||bootError)&&<p role="alert">{error||bootError}</p>}
 </section></main>;
}

const applicationFields = [
 ["university","University name",160],["country","Country",80],["website","Official university website",253],
 ["representative","Representative name",120],["position","Representative position",120],["email","Official work email",254],
 ["contact","Contact information",160],["notes","Application notes",1500],
] as const;
export function PilotApplication({request}:{request:Request}){
 const [kind,setKind]=useState("application");
 const [state,setState]=useState<"idle"|"saving"|"sent">("idle");
 const [error,setError]=useState("");
 async function submit(event:FormEvent<HTMLFormElement>){
  event.preventDefault();
  const form=new FormData(event.currentTarget);
  setState("saving");setError("");
  try{
   await request("/api/pilot/applications",{kind,...Object.fromEntries(applicationFields.map(([key])=>[key,form.get(key)]))});
   setState("sent");
  }catch(cause){setError(errorText(cause));setState("idle")}
 }
 return <main className="pilot-login pilot-onboarding-entry"><section>
  <img src={logo} alt="UniFlyleaf"/><h1>University applications</h1>
  {state==="sent"?<p role="status">Your request was received for review.</p>:<form className="pilot-event-editor" onSubmit={event=>void submit(event)}>
   <label>Request type<select value={kind} onChange={event=>setKind(event.target.value)}>
    <option value="application">Apply for UniFlyleaf</option><option value="demo">Request a Demo</option>
   </select></label>
   {applicationFields.map(([key,label,max])=><label key={key}>{label}{key==="notes"?<textarea name={key} maxLength={max}/>:
    <input name={key} required type={key==="email"?"email":key==="website"?"url":"text"} maxLength={max}/>}</label>)}
   <button className="pilot-primary" disabled={state==="saving"}>{kind==="demo"?"Request a Demo":"Submit application"}</button>
  </form>}
  {error&&<p role="alert">{error}</p>}
  <a href="/pilot/login/">Go to sign in</a>
 </section></main>;
}

type SetupStatus = {status:string;current_stage:number;access_status:string;completed_stages:number[];
 requirements:{branding:boolean;knowledge:boolean;students:boolean};preview_remaining:number;
 capacity:{allowance:number;occupied:number;reserved:number;available:number;admissible?:number};verified_domains:{domain:string;enabled:boolean}[]};
const stages = ["Branding & Theme","Knowledge Base","Students & Limits","Preview & Finish"] as const;
type PreviewSource = {id:string;title:string;quote:string;pdf_page:number;pdf_url:string|null};
type PreviewResponse = {text:string;sources:PreviewSource[];remaining:number};

function OwnerPreview({root,request,asset,initial}:{root:string;request:Request;asset:(path:string,signal:AbortSignal)=>Promise<Blob>;initial:number}){
 const [remaining,setRemaining]=useState(initial);
 const [question,setQuestion]=useState("");
 const [answer,setAnswer]=useState<PreviewResponse|null>(null);
 const [reference,setReference]=useState<PreviewSource|null>(null);
 const [pdfBlob,setPdfBlob]=useState<string|null>(null);
 const [error,setError]=useState("");
 const [busy,setBusy]=useState(false);
 const [mode,setMode]=useState<Mode>("light");
 const pathRef=useRef<AbortController|null>(null);
 const loadBrand=useCallback((signal:AbortSignal)=>request<PublishedBrand>(root+"/branding",undefined,signal),[root,request]);
 const brand=usePublishedBranding(root,loadBrand);
 const image=useBrandLogo(brand?.has_logo?root+"/branding/"+brand.version+"/logo":null,asset);
 useEffect(()=>()=>pathRef.current?.abort(),[]);
 useEffect(()=>()=>{if(pdfBlob)URL.revokeObjectURL(pdfBlob)},[pdfBlob]);
 async function send(event:FormEvent<HTMLFormElement>){
  event.preventDefault();setBusy(true);setError("");setAnswer(null);setReference(null);setPdfBlob(null);
  try{
   const result=await request<PreviewResponse>(root+"/onboarding/preview",{question});
   setAnswer(result);setRemaining(result.remaining);
  }catch(cause){setError(errorText(cause))}finally{setBusy(false)}
 }
 async function open(path:string){
  pathRef.current?.abort();
  const controller=new AbortController();
  pathRef.current=controller;
  try{
   const file=await asset(path,controller.signal);
   if(!controller.signal.aborted&&file.type==="application/pdf")setPdfBlob(URL.createObjectURL(file));
  }catch(cause){if(!controller.signal.aborted)setError(errorText(cause))}
 }
 return <PilotThemeFrame mode={mode} palette={brand?.[mode]} className="pilot-onboarding-preview">
  <BrandIdentity name={brand?.display_name??"University preview"} logo={image}/>
  <AppearanceToggle mode={mode} change={setMode}/>
  <h3>Student experience preview</h3><p>{remaining} of 5 preview attempts remaining today · Malaysia time</p>
  <form className="pilot-event-editor" onSubmit={event=>void send(event)}>
   <label>Ask the university handbook<textarea value={question} maxLength={1000} required onChange={event=>setQuestion(event.target.value)}/></label>
   <button className="pilot-primary" disabled={busy||remaining===0||!question.trim()}>Ask in preview</button>
  </form>
  {error&&<p role="alert">{error}</p>}
  {answer&&<section aria-label="Preview answer"><p>{answer.text}</p>
   {answer.sources.map(source=><button className="pilot-control" key={source.id}
    onClick={()=>{pathRef.current?.abort();setReference(source);setPdfBlob(null)}}>View reference · {source.title}</button>)}
  </section>}
  {reference&&<section className="pilot-overview-panel" aria-label="Reference">
   <h3>{reference.title}</h3><p>{reference.quote}</p>
   {reference.pdf_url&&<button className="pilot-control" onClick={()=>void open(reference.pdf_url!)}>Original PDF</button>}
   {pdfBlob&&<OriginalPDF page={reference.pdf_page||1} zoom={null} sourceUrl={pdfBlob} viewerUrl="/chat/preview-assets/pdf-viewer.js"/>}
  </section>}
 </PilotThemeFrame>;
}

export function UniversitySetup({root,request,asset,renderStage,adminHref}:{root:string;request:Request;
 adminHref:(view:"overview"|"academic-catalog")=>string;
 asset:(path:string,signal:AbortSignal)=>Promise<Blob>;renderStage:(stage:number)=>ReactNode}){
 const [setup,setSetup]=useState<SetupStatus|null>(null);
 const [domain,setDomain]=useState("");
 const [challenge,setChallenge]=useState<{host:string;value:string}|null>(null);
 const [error,setError]=useState("");
 const [notice,setNotice]=useState("");
 const [busy,setBusy]=useState(false);
 const path=root+"/onboarding";
 async function refresh(){setSetup(await request<SetupStatus>(path))}
 useEffect(()=>{let live=true;void request<SetupStatus>(path).then(data=>{if(live)setSetup(data)},cause=>{if(live)setError(errorText(cause))});
  return ()=>{live=false}},[request,path]);
 async function run(work:()=>Promise<void>){
  setBusy(true);setError("");setNotice("");
  try{await work()}catch(cause){setError(errorText(cause))}finally{setBusy(false)}
 }
 function move(stage:number,submit=false){
  void run(async()=>{
   const result=await request<SetupStatus>(path,{stage,submit});setSetup(result);
   if(submit)setNotice("Submitted for final activation.");
  });
 }
 function domainAction(action:string,value=domain){
  void run(async()=>{
   const result=await request<{status:string;host?:string;value?:string}>(path+"/domains",{domain:value,action});
   setChallenge(result.host&&result.value?{host:result.host,value:result.value}:null);
   if(action!=="start")setNotice("Domain "+result.status+".");
   await refresh();
  });
 }
 if(!setup)return <p role={error?"alert":"status"}>{error||"Loading university setup…"}</p>;
 const current=setup.current_stage;
 const ready=Object.values(setup.requirements).every(Boolean);
 return <div className="pilot-overview pilot-onboarding">
  <section className="pilot-overview-panel">
   <h2>{formatStatus(setup.status)}</h2>
   {notice&&<p role="status">{notice}</p>}
   {error&&<p role="alert" className="pilot-notice">{error}</p>}
   <button className="pilot-control" disabled={busy} onClick={()=>void run(refresh)}>Refresh setup</button>
   {setup.status==="activated"&&<a href={adminHref("overview")}>Open university administration</a>}
   {setup.status==="awaiting_final_activation"&&<p>The platform must activate the university before students can use it.</p>}
   {setup.status==="setup_in_progress"&&<nav className="pilot-row" aria-label="Setup stages">
    {stages.map((stage,index)=><button className="pilot-control" aria-pressed={index+1===current}
     disabled={busy} key={stage} onClick={()=>move(index+1)}>{stage}</button>)}
   </nav>}
   <dl className="pilot-knowledge-facts">
    {Object.entries(setup.requirements).map(([area,done])=><div key={area}><dt>{formatStatus(area)}</dt><dd>{done?"Ready":"Required"}</dd></div>)}
    <div><dt>Student seats available</dt><dd>{setup.capacity.admissible??setup.capacity.available}</dd></div>
   </dl>
  </section>
  {setup.status==="setup_in_progress"&&<>
   {current===2&&<section className="pilot-overview-panel">
    <h2>Academic Catalog</h2>
    <p>University-wide knowledge does not need catalogue entries. For knowledge limited to a faculty, programme, or intake, set up an active faculty, programme, and intake before submitting.</p>
    <a className="pilot-control" href={adminHref("academic-catalog")}>Open Academic Catalog</a>
   </section>}
   {current<4&&<Fragment key={current+":"+(current===3?setup.verified_domains.map(row=>row.domain).join(","):"")}>
    {renderStage(current)}
   </Fragment>}
   {current===3&&<section className="pilot-overview-panel">
    <h2>Domain ownership</h2>
    <label>Synthetic university domain<input value={domain} maxLength={240} onChange={event=>setDomain(event.target.value)}/></label>
    <div className="pilot-row">
     <button className="pilot-control" disabled={busy||!domain} onClick={()=>domainAction("start")}>Create DNS challenge</button>
     <button className="pilot-control" disabled={busy||!domain} onClick={()=>domainAction("verify")}>Verify DNS record</button>
    </div>
    {challenge&&<div><p>Mock TXT host <code>{challenge.host}</code></p>
     <label>TXT proof<input readOnly value={challenge.value} onFocus={event=>event.currentTarget.select()}/></label></div>}
    <ul>{setup.verified_domains.map(row=><li key={row.domain}>{row.domain} · {row.enabled?"Registration enabled":"Verified"}
     <button className="pilot-control" disabled={busy} onClick={()=>domainAction("revoke",row.domain)}>Revoke domain</button></li>)}</ul>
    <p>Enable a verified domain in Students Management to allow registrations after activation.</p>
   </section>}
   {current===4&&<section className="pilot-overview-panel">
    <OwnerPreview root={root} request={request} asset={asset} initial={setup.preview_remaining}/>
    <button className="pilot-primary" disabled={busy||!ready} onClick={()=>move(4,true)}>Submit for final activation</button>
   </section>}
   {current<4&&<button className="pilot-control" disabled={busy} onClick={()=>move(current+1)}>Save progress and continue</button>}
  </>}
 </div>;
}
