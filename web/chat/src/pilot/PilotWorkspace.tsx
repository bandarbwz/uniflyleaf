import {useCallback, useEffect, useLayoutEffect, useRef, useState, type MouseEvent} from "react";
import {createRoot} from "react-dom/client";
import {Message,type MessageCitation} from "../components/Message";
import {providerModeLabel} from "./PilotProviderMode";
import {PilotRequestError,readPilotJson,withPilotDeadline} from "./PilotJsonResponse";
import {ClarificationContinuation,ownedActiveChat,rememberActiveChat,type Clarification} from "./PilotChatClarification";
import {PilotStudentSurface,StudentReference,studentCitationLabel,type StudentAcademicProfile,type StudentCitation,type StudentReferenceSelection} from "./PilotStudentSurface";
import {usePresentedUniversityLogo} from "./UniversityLogoPresentation";
import {DashboardOverview, type Overview} from "./DashboardOverview";
import {adminHref, UniversityAdminShell, useAdminNavigation} from "./UniversityAdminShell";
import {QuestionsAnalytics, type Analytics} from "./QuestionsAnalytics";
import {KnowledgeBase} from "./KnowledgeBase";
import {AcademicCatalog} from "./AcademicCatalog";
import {AdminAnnouncements,StudentAnnouncements} from "./Announcements";
import {StudentsManagement,type StudentUsage} from "./StudentsManagement";
import {PilotStudentHistory} from "./PilotStudentHistory";
import {studentConversationTitle} from "../lib/conversations";
import {AuditHistory} from "./AuditHistory";
import {authorizeContext,contextDestination,PilotAccessStatus,PilotApplication,UniversitySetup,type Context,type Contexts,type Identity} from "./PilotOnboarding";
import {allowsModule,UniversitySettings,universityModules,type AdminAccess,type AdminModule} from "./UniversitySettings";
import {BrandingTheme} from "./BrandingTheme";
import {PilotPlatformDashboard} from "./PilotPlatformDashboard";
import {useBrandLogo,usePilotAppearance,usePublishedBranding,
 type PublishedBrand} from "./PilotBranding";

interface HostedPilotSession {
  identity():Promise<Identity|null>;
  accessToken():Promise<string|null>;
  signOut():Promise<void>;
}
type DemoPilot = {id:string;university:string;visitor:string;fetch(url:string|URL,options:RequestInit):Promise<Response>};
const publicRole=location.pathname.match(/^\/demo\/(owner|student)\/?$/)?.[1];
const demoPilot=publicRole?(window as Window&{uniflyleafDemoPilot?:DemoPilot}).uniflyleafDemoPilot:undefined;
const hostedSession=publicRole?undefined:(window as Window&{uniflyleafHostedPilot?:HostedPilotSession}).uniflyleafHostedPilot;
const identityKey = "uniflyleaf-pilot-identity";
const contextKey = "uniflyleaf-pilot-context";
type Session = {token:string; name:string; role:"student"|"university_admin"; university_id:string; university:string; onboarding_status?:string|null};
type Answer = {text:string;status:string;sources:StudentCitation[];conversation_id?:string;revision?:number;language?:string;academic_context?:Clarification};
type ChatTurn = {turn?:number;question:string;answer:Answer};
type HistoryEntry = {id:string;updated_at:string;opening_question?:string|null};
type Usage = {daily_attempts:number;daily_limit:number;rolling_attempts:number;rolling_limit:number;limit_request_pending:boolean};
const timeMYT = (value:string) => new Intl.DateTimeFormat("en-MY", {
  dateStyle:"medium",timeStyle:"short",timeZone:"Asia/Kuala_Lumpur"
}).format(new Date(value))+" MYT";
const rootFor = (session:Session) => "/api/pilot/universities/"+session.university_id;

async function pilotFetch(url:string|URL, options:RequestInit) {
 if(publicRole){
  if(!demoPilot)throw Error("The demo workspace is unavailable.");
  return demoPilot.fetch(url,options);
 }
 if(!hostedSession)return fetch(url,options);
 const target=new URL(url,location.origin);
 if(target.origin!==location.origin||!target.pathname.startsWith("/api/pilot/")) throw new Error("Request unavailable.");
 const headers=new Headers(options.headers);
 headers.set("X-UniFlyleaf-Site-Origin",location.origin);
 if(headers.has("Authorization")){
  const token=await hostedSession.accessToken();
  if(!token)throw new PilotRequestError("Sign in again.","sign_in_required",401);
  headers.set("Authorization","Bearer "+token);
 }
 // Allow only the site origin as referrer, never an invitation or callback URL.
 return fetch(target,{...options,headers,credentials:"omit",redirect:"error",referrerPolicy:"origin"});
}

async function request<T>(url:string, session?:Identity, body?:unknown, requestId?:string, signal?:AbortSignal):Promise<T> {
 const response = await pilotFetch(url,{method:body===undefined?"GET":"POST",cache:"no-store",signal,
   headers:{...(session?{Authorization:"Bearer "+session.token}:{}),
            ...(body===undefined?{}:{"Content-Type":"application/json"}),
            ...(requestId?{"Idempotency-Key":requestId}:{})},
   body:body===undefined?undefined:JSON.stringify(body)});
 return readPilotJson<T>(response);
}
async function original(url:string, session:Session, onDenied?:()=>void) {
 const parsed=new URL(url,location.origin);
 if(parsed.origin!==location.origin || !parsed.pathname.startsWith(rootFor(session)+"/")) throw new Error("Source unavailable.");
 const response=await pilotFetch(parsed,{cache:"no-store",headers:{Authorization:"Bearer "+session.token}});
 if(response.status===403)onDenied?.();
 if(!response.ok) throw new Error("This original source is no longer available.");
 const blob=await response.blob();
 if(!["image/png","image/jpeg","application/pdf"].includes(blob.type)) throw new Error("Source type unavailable.");
 return {url:URL.createObjectURL(blob),type:blob.type};
}
async function brandingAsset(path:string,session:Session,signal:AbortSignal,onDenied?:()=>void){
 const url=new URL(path,location.origin);
 if(url.origin!==location.origin||!url.pathname.startsWith(rootFor(session)+"/"))throw new Error("Logo unavailable.");
 const response=await pilotFetch(url,{cache:"no-store",redirect:"error",signal,headers:{Authorization:"Bearer "+session.token}});
 if(response.status===403)onDenied?.();
 if(!response.ok)throw new Error("Logo unavailable.");
 return response.blob();
}
const descriptions: Record<AdminModule,string> = {
 overview:"Monitor student participation and AI answers for your university.",
 "questions-analytics":"Review question outcomes and gaps in university knowledge.",
 knowledge:"Manage drafts and inspect the university’s registered sources.",
 "academic-catalog":"Manage university faculties, programmes and intakes.",
 announcements:"Manage what students see and when it appears.",
 students:"Manage registration, Pilot seats and student usage.",
 branding:"Preview and publish your university’s identity.",
 audit:"Review your university’s recorded administrative changes.",
 settings:"Manage your university team, permissions and registration links.",
 onboarding:"Set up your university for final activation.",
 usage:"Review admitted attempts and current limits.",
};

function Admin({session,signOut,onSwitch,onStudent}:{session:Session;signOut:()=>void;onSwitch?:()=>void;onStudent?:()=>void}){
 const root=rootFor(session);
 const {view,requested:requestedView,draft:requestedDraft,route,heading,navigate}=useAdminNavigation();
 const module = Object.prototype.hasOwnProperty.call(universityModules,view) ? view as AdminModule : null;
 const [access,setAccess]=useState<AdminAccess|null>(null);
 const [accessError,setAccessError]=useState("");
 const [denied,setDenied]=useState(false);
 const accessCheck=useRef<AbortController|null>(null);
 const refreshAccess=useCallback(()=>{
  accessCheck.current?.abort();
  const controller=new AbortController();
  accessCheck.current=controller;
  void request<AdminAccess>(root+"/admin/access",session,undefined,undefined,controller.signal).then(value=>{
   if(controller.signal.aborted)return;
   setAccess(value);setDenied(false);setAccessError("");
  },cause=>{
   if(controller.signal.aborted)return;
   setAccess(null);setDenied(cause instanceof PilotRequestError && cause.code==="forbidden");
   setAccessError(cause instanceof Error?cause.message:"University access is unavailable.");
  });
 },[root,session]);
 useEffect(()=>{
  refreshAccess();
  window.addEventListener("focus",refreshAccess);
  return ()=>{window.removeEventListener("focus",refreshAccess);accessCheck.current?.abort();};
 },[refreshAccess]);
 const adminRequest=useCallback(async<T,>(path:string,body?:unknown,signal?:AbortSignal)=>{
  try{return await request<T>(root+path,session,body,undefined,signal);}
  catch(cause){
   if(cause instanceof PilotRequestError && cause.code==="forbidden")refreshAccess();
   throw cause;
  }
 },[root,session,refreshAccess]);
 const canOpen=Boolean(access && module && allowsModule(access,module));
 const announcements = view==="announcements";
 const usageView = view==="usage";
 const students = view==="students";
 const branding = view==="branding";
 const audit = view==="audit";
 const settings = view==="settings";
 const onboarding = view==="onboarding";
 const analytics = view==="questions-analytics";
 const knowledge = view==="knowledge";
 const knowledgeLeave=useRef<(()=>boolean)|null>(null);
 function leaveKnowledge(){return !knowledge||!knowledgeLeave.current||knowledgeLeave.current();}
 function navigateWithDraft(event:MouseEvent<HTMLDivElement>){
  if(knowledge&&knowledgeLeave.current&&!event.defaultPrevented&&!event.button
    &&!event.metaKey&&!event.ctrlKey&&!event.shiftKey&&!event.altKey){
   const link=event.target instanceof Element?event.target.closest("a[href]"):null;
   if(link instanceof HTMLAnchorElement&&!link.target&&!link.hasAttribute("download")){
    const next=new URL(link.href);
    if(next.origin===location.origin&&!next.hash&&["/pilot/admin/","/pilot/onboarding/","/demo/owner/"].includes(next.pathname)
      &&next.pathname+next.search!==route&&!leaveKnowledge()){
     event.preventDefault();return;
    }
   }
  }
  navigate(event);
 }
 const academic = view==="academic-catalog";
 const academicLeave=useRef<(()=>boolean)|null>(null);
 function leaveAcademic(){return !academic||!academicLeave.current||academicLeave.current();}
 function navigateWithAcademicEditor(event:MouseEvent<HTMLDivElement>){
  if(academicLeave.current&&!event.defaultPrevented&&!event.button
    &&!event.metaKey&&!event.ctrlKey&&!event.shiftKey&&!event.altKey){
   const link=event.target instanceof Element?event.target.closest("a[href]"):null;
   if(link instanceof HTMLAnchorElement&&!link.target&&!link.hasAttribute("download")){
    const next=new URL(link.href);
    if(next.origin===location.origin&&!next.hash&&["/pilot/admin/","/pilot/onboarding/","/demo/owner/"].includes(next.pathname)
      &&next.pathname+next.search!==route&&!leaveAcademic()){
     event.preventDefault();return;
    }
   }
  }
  navigate(event);
 }
 const announcementLeave=useRef<(()=>boolean)|null>(null);
 function leaveAnnouncements(){return !announcements||!announcementLeave.current||announcementLeave.current();}
 function navigateWithAnnouncementEditor(event:MouseEvent<HTMLDivElement>){
  if(announcementLeave.current&&!event.defaultPrevented&&!event.button
    &&!event.metaKey&&!event.ctrlKey&&!event.shiftKey&&!event.altKey){
   const link=event.target instanceof Element?event.target.closest("a[href]"):null;
   if(link instanceof HTMLAnchorElement&&!link.target&&!link.hasAttribute("download")){
    const next=new URL(link.href);
    if(next.origin===location.origin&&!next.hash&&["/pilot/admin/","/pilot/onboarding/","/demo/owner/"].includes(next.pathname)
      &&next.pathname+next.search!==route&&!leaveAnnouncements()){
     event.preventDefault();return;
    }
   }
  }
  navigate(event);
 }
 const managementPage=students||branding||settings;
 const workspaceStyle=managementPage||audit?"glass":
  view==="overview"||analytics||knowledge||academic||announcements?"wash":undefined;
 const managementLeave=useRef<(()=>boolean)|null>(null);
 function leaveManagement(){return !managementPage||!managementLeave.current||managementLeave.current();}
 function navigateWithManagementEditor(event:MouseEvent<HTMLDivElement>){
  if(managementLeave.current&&!event.defaultPrevented&&!event.button
    &&!event.metaKey&&!event.ctrlKey&&!event.shiftKey&&!event.altKey){
   const link=event.target instanceof Element?event.target.closest("a[href]"):null;
   if(link instanceof HTMLAnchorElement&&!link.target&&!link.hasAttribute("download")){
    const next=new URL(link.href);
    if(next.origin===location.origin&&!next.hash&&["/pilot/admin/","/pilot/onboarding/","/demo/owner/"].includes(next.pathname)
      &&next.pathname+next.search!==route&&!leaveManagement()){
     event.preventDefault();return;
    }
   }
  }
  navigate(event);
 }

 const [usage,setUsage]=useState<Usage|null>(null);
 const [usageError,setUsageError]=useState("");
 useEffect(()=>{
  if(usageView && canOpen)void adminRequest<Usage>("/admin/usage").then(setUsage).catch(err=>setUsageError(err.message));
 },[adminRequest,usageView,canOpen]);
 const auditRequest=useCallback(<T,>(path:string,signal:AbortSignal)=>
  adminRequest<T>("/admin/audit"+path,undefined,signal),[adminRequest]);
 const settingsRequest=useCallback(<T,>(path:string,body?:unknown)=>
  adminRequest<T>("/admin/settings"+path,body),[adminRequest]);
 const brandingRequest=useCallback(<T,>(body?:unknown)=>
  adminRequest<T>("/admin/branding",body),[adminRequest]);
 const setupRequest=useCallback(<T,>(path:string,body?:unknown,signal?:AbortSignal)=>
  adminRequest<T>(path.slice(root.length),body,signal),[root,adminRequest]);
 const brandingLogo=useCallback((path:string,signal:AbortSignal)=>brandingAsset(path,session,signal,refreshAccess),[session,refreshAccess]);
 const loadBrand=useCallback((signal:AbortSignal)=>request<PublishedBrand>(
  root+"/branding",session,undefined,undefined,signal),[root,session]);
 const publishedBrand=usePublishedBranding(root,loadBrand);
 const brand=access?publishedBrand:null;
 const universityLogo=useBrandLogo(brand?.has_logo?root+"/branding/"+brand.version+"/logo":null,brandingLogo);
 const loadCatalogCount=useCallback(async (signal:AbortSignal)=>{
  const catalog=await adminRequest<{entries:unknown[]}>("/admin/academic",undefined,signal);
  return catalog.entries.length;
 },[adminRequest]);
 const studentsRequest=useCallback(<T,>(path:string,body?:unknown)=>
  adminRequest<T>("/admin/students"+path,body),[adminRequest]);
 const downloadTemplate=useCallback(async()=>{
  const response=await pilotFetch(root+"/admin/students/template",{
   cache:"no-store",headers:{Authorization:"Bearer "+session.token}
  });
  if(response.status===403)refreshAccess();
  if(!response.ok)throw new Error("The CSV template is unavailable.");
  const url=URL.createObjectURL(await response.blob());
  const link=document.createElement("a");
  link.href=url;link.download="student-invitations.csv";link.click();
  window.setTimeout(()=>URL.revokeObjectURL(url),1000);
 },[root,session,refreshAccess]);
 const announcementRequest=useCallback(<T,>(path:string,body?:unknown)=>
  adminRequest<T>("/admin/announcements"+path,body),[adminRequest]);
 const announcementPoster=useCallback((path:string)=>original(root+"/admin/announcements"+path,session,refreshAccess),
  [root,session,refreshAccess]);
 const loadOverview=useCallback(()=>adminRequest<Overview>("/admin/overview"),[adminRequest]);
 const loadMemberships=useCallback(async()=>(await loadOverview()).active_students,[loadOverview]);
 const loadAnalytics=useCallback((query:string)=>adminRequest<Analytics>("/admin/questions-analytics?"+query),[adminRequest]);
 const createKnowledgeDraft=useCallback((requestId:string)=>adminRequest<{id:string;status:"draft"}>(
  "/admin/questions-analytics/drafts",{request_id:requestId}),[adminRequest]);
 const knowledgeRequest=useCallback(<T,>(path:string,body?:unknown)=>adminRequest<T>("/admin/knowledge"+path,body),
  [adminRequest]);
 const academicRequest=useCallback(<T,>(path:string,body?:unknown)=>adminRequest<T>("/admin/academic"+path,body),
  [adminRequest]);
 const knowledgeAttachment=useCallback(async(path:string)=>{
  const response=await pilotFetch(root+"/admin/knowledge"+path,{cache:"no-store",headers:{Authorization:"Bearer "+session.token}});
  if(response.status===403)refreshAccess();
  if(!response.ok)throw new Error("The private draft file is unavailable.");
  return response.blob();
 },[root,session,refreshAccess]);
 const initialDraft=requestedDraft && /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(requestedDraft)
  ? requestedDraft : undefined;
 return <UniversityAdminShell access={access} view={view}
  setup={!!session.onboarding_status&&session.onboarding_status!=="activated"}
  brand={brand} university={brand?.display_name||session.university} logo={universityLogo}
  name={session.name} navigate={knowledge?navigateWithDraft:academic?navigateWithAcademicEditor:
   announcements?navigateWithAnnouncementEditor:managementPage?navigateWithManagementEditor:navigate}
  signOut={knowledge?()=>{if(leaveKnowledge())signOut();}:academic?()=>{if(leaveAcademic())signOut();}:
   announcements?()=>{if(leaveAnnouncements())signOut();}:
   managementPage?()=>{if(leaveManagement())signOut();}:signOut}
  onSwitch={knowledge&&onSwitch?()=>{if(leaveKnowledge())onSwitch();}:
   academic&&onSwitch?()=>{if(leaveAcademic())onSwitch();}:
   announcements&&onSwitch?()=>{if(leaveAnnouncements())onSwitch();}:
   managementPage&&onSwitch?()=>{if(leaveManagement())onSwitch();}:onSwitch}
  onStudent={access&&onStudent?(knowledge?()=>{if(leaveKnowledge())onStudent();}:
   academic?()=>{if(leaveAcademic())onStudent();}:
   announcements?()=>{if(leaveAnnouncements())onStudent();}:
   managementPage?()=>{if(leaveManagement())onStudent();}:onStudent):undefined}>
  <main className="admin-main" id="admin-main" tabIndex={-1}>
   <div className={workspaceStyle?"admin-page":"admin-page pilot-sheet"} data-admin-workspace={workspaceStyle}
    key={route+"|"+(access?[access.owner,...access.permissions].join(","):"locked")}>
   <div className="admin-titlebar">
    {canOpen&&(view==="overview"||analytics)&&<span>{publicRole?"University Admin · Demo":"University Admin"}</span>}
    <h1 ref={heading} tabIndex={-1}>{canOpen&&module?universityModules[module]:"University Administration"}</h1>
    {canOpen&&module&&<p>{descriptions[module]}</p>}
   </div>
   {!access ? <section className="pilot-overview-panel">{accessError?<><p role="alert">
     {denied?"University administration access is unavailable. Your membership may be suspended or revoked.":accessError}</p>
     <button className="pilot-control" onClick={refreshAccess}>Check access again</button></>:<p role="status">Checking university access…</p>}</section>
    : !canOpen ? <section className="pilot-overview-panel">
      {requestedView===null?<><h2>Limited access</h2><p>{access.permissions.length
       ?"Choose an available module from the sidebar.":"Your University Owner has not assigned any administration permissions."}</p></>:
      <p role="alert">You do not have permission to open this module.</p>}
    </section>
    : academic ? <AcademicCatalog request={academicRequest} leaveGuard={academicLeave}/>
    : knowledge ? <KnowledgeBase presentation="admin" request={knowledgeRequest} attachment={knowledgeAttachment} initialDraft={initialDraft}
        academicRequest={academicRequest} leaveGuard={knowledgeLeave}/>
    : analytics ? <QuestionsAnalytics load={loadAnalytics} createDraft={createKnowledgeDraft}
        loadMemberships={access&&allowsModule(access,"overview")?loadMemberships:undefined}/>
    : announcements ? <AdminAnnouncements request={announcementRequest} poster={announcementPoster}
        leaveGuard={announcementLeave}/>
    : students ? <StudentsManagement presentation="admin" request={studentsRequest} template={downloadTemplate} leaveGuard={managementLeave}/>
    : branding ? <BrandingTheme presentation="admin" key={root} root={root} request={brandingRequest}
       loadLogo={brandingLogo} leaveGuard={managementLeave}/>
    : audit ? <AuditHistory key={root} request={auditRequest}/>
    : onboarding ? <UniversitySetup adminHref={adminHref} root={root} request={setupRequest} asset={brandingLogo}
        renderStage={stage=>stage===1?<BrandingTheme root={root} request={brandingRequest} loadLogo={brandingLogo}/>:
          stage===2?<KnowledgeBase request={knowledgeRequest} attachment={knowledgeAttachment} academicRequest={academicRequest}/>:
          <StudentsManagement request={studentsRequest} template={downloadTemplate}/>}/>
    : settings ? <UniversitySettings request={settingsRequest} onChange={refreshAccess} adminHref={adminHref} demo={publicRole==="owner"}
       publishedName={brand?.display_name} leaveGuard={managementLeave}/>
    : usageView ? <>{usageError&&<p className="pilot-notice" role="alert">{usageError}</p>}
        {usage&&<section className="pilot-stats" aria-label="University AI usage">
         <div><span>Admitted attempts today</span><strong>{usage.daily_attempts} / {usage.daily_limit}</strong></div>
         <div><span>Admitted attempts over 30 days</span><strong>{usage.rolling_attempts} / {usage.rolling_limit}</strong></div>
        </section>}</>
    : <DashboardOverview load={loadOverview}
        catalog={access&&allowsModule(access,"academic-catalog")?loadCatalogCount:undefined}
        showStudents={!!access&&allowsModule(access,"students")} refreshOnFocus={!!publicRole}/>}
   </div>
  </main>
 </UniversityAdminShell>
}

function Student({session,signOut,onSwitch,universities,chooseUniversity}:{
 session:Session;signOut:()=>void;onSwitch?:()=>void;universities:Context[];chooseUniversity:(context:Context)=>void;
}){
 const root=rootFor(session);
 const [mode,setMode]=usePilotAppearance();
 const loadBrand=useCallback((signal:AbortSignal)=>
  request<PublishedBrand>(root+"/branding",session,undefined,undefined,signal),[root,session]);
 const loadLogo=useCallback((path:string,signal:AbortSignal)=>brandingAsset(path,session,signal),[session]);
 const brand=usePublishedBranding(root,loadBrand);
 const brandedName=brand?.display_name??session.university;
 const universityLogo=useBrandLogo(brand?.has_logo?root+"/branding/"+brand.version+"/logo":null,loadLogo);
 const displayedLogo=usePresentedUniversityLogo(universityLogo);
 const announcementRequest=useCallback(<T,>(path:string,body?:unknown)=>
  request<T>(root+"/announcements"+path,session,body),[root,session]);
 const announcementPoster=useCallback((path:string)=>original(root+"/announcements"+path,session),[root,session]);
 const [question,setQuestion]=useState(""),[turns,setTurns]=useState<ChatTurn[]>([]),[active,setActive]=useState<string|null>(null);
 const [history,setHistory]=useState<HistoryEntry[]>([]),[remaining,setRemaining]=useState<number|null>(null),[busy,setBusy]=useState(false);
 const [error,setError]=useState(""),[reference,setReference]=useState<StudentReferenceSelection|null>(null);
 const referenceRequest=useRef(0);
 const referenceTrigger=useRef<HTMLButtonElement|null>(null);
 const clearReference=useCallback(()=>{referenceRequest.current++;referenceTrigger.current=null;setReference(null)},[]);
 const closeReference=useCallback(()=>{
  const trigger=referenceTrigger.current;
  clearReference();
  if(trigger?.isConnected)trigger.focus({preventScroll:true});
 },[clearReference]);
 const loadProfile=useCallback((signal:AbortSignal)=>request<StudentAcademicProfile>(root+"/academic-context",session,undefined,undefined,signal),[root,session]);
 const [pending,setPending]=useState<string|null>(null);
 const thread=useRef<HTMLElement>(null);
 const selection=useRef(0);
 const pendingKey=useRef<{question:string;conversation:string|null;key:string;resume:boolean}|null>(null);
 const [studentUsage,setStudentUsage]=useState<StudentUsage>();
 const [providerMode,setProviderMode]=useState<unknown>();
 const [indexState,setIndexState]=useState<"ready"|"preparing"|"unavailable">("ready");
 const [indexCheck,setIndexCheck]=useState(0);
 const [retryUntil,setRetryUntil]=useState(0),[retrySeconds,setRetrySeconds]=useState(0);
 useEffect(()=>{
  if(!retryUntil)return;
  const tick=()=>{const left=Math.max(0,Math.ceil((retryUntil-Date.now())/1000));
   setRetrySeconds(left);if(!left)setRetryUntil(0)};
  tick();
  const timer=setInterval(tick,1000);
  return()=>clearInterval(timer);
 },[retryUntil]);
 useEffect(()=>{
  if(!hostedSession)return;
  let mounted=true,timer:ReturnType<typeof setTimeout>|undefined,tries=0;
  const poll=async()=>{
   try{
    const {index}=await withPilotDeadline(signal=>request<{index:unknown}>(
     root+"/chat-readiness",session,undefined,undefined,signal),12_000);
    if(!mounted)return;
    if(index==="ready"||index==="preparing"||index==="unavailable")setIndexState(index);
    if(index!=="ready"){
     if(++tries<60)timer=setTimeout(()=>void poll(),5_000);
     else setIndexState("unavailable");
    }
   }catch{
    if(!mounted)return;
    if(++tries<6)timer=setTimeout(()=>void poll(),5_000);
    else setIndexState(current=>current==="preparing"?"unavailable":current);
   }
  };
  void poll();
  return()=>{mounted=false;clearTimeout(timer)};
 },[root,session.token,indexCheck]);
 useLayoutEffect(()=>{if(thread.current)thread.current.scrollTop=thread.current.scrollHeight},[turns,pending]);
 useLayoutEffect(()=>{
  const list=thread.current;
  if(!reference||!list)return;
  const compact=window.matchMedia("(max-width: 1000px)");
  function keepCitedAnswerVisible(){
   if(!list||!compact.matches)return;
   const chip=list.querySelector<HTMLButtonElement>(".answer-citation[aria-pressed=true]");
   const bubble=chip?.closest(".answer");
   if(!chip||!bubble)return;
   const view=list.getBoundingClientRect(),answer=bubble.getBoundingClientRect();
   const top=view.top+4,bottom=view.bottom-4;
   if(answer.height<=bottom-top){
    if(answer.bottom>bottom)list.scrollTop+=answer.bottom-bottom;
    else if(answer.top<top)list.scrollTop+=answer.top-top;
   }else{
    const anchor=chip.getBoundingClientRect();
    if(anchor.bottom>bottom)list.scrollTop+=anchor.bottom-bottom;
    else if(anchor.top<top)list.scrollTop+=anchor.top-top;
   }
  }
  keepCitedAnswerVisible();
  const observer=new ResizeObserver(keepCitedAnswerVisible);
  observer.observe(list);
  return ()=>observer.disconnect();
 },[reference]);
 useEffect(()=>()=>{referenceRequest.current++},[root]);
 async function refresh(){
  const [owned,usage]=await Promise.all([
   request<{conversations:HistoryEntry[]}>(root+"/conversations",session),
   request<{remaining:number|null;student_limits?:StudentUsage;provider_mode?:unknown}>(root+"/usage",session)
  ]).catch(err=>{setProviderMode(undefined);throw err;});
  setHistory(owned.conversations);setRemaining(usage.remaining);setStudentUsage(usage.student_limits);setProviderMode(usage.provider_mode);
  return owned.conversations;
 }
 useEffect(()=>{
  let mounted=true;
  const initial=selection.current;
  void refresh().then(chats=>{
   if(!mounted||selection.current!==initial)return;
   const activeChat=ownedActiveChat(session.university_id,chats);
   if(activeChat)return load(activeChat,initial);
  }).catch(err=>{if(mounted)setError(err.message)});
  return ()=>{mounted=false;selection.current++};
 },[root]);
 async function load(id:string, selected=++selection.current, freshReferenceRequest?:number){
  const result=await withPilotDeadline(signal=>request<{turns:ChatTurn[]}>(
   root+"/conversations/"+id,session,undefined,undefined,signal),12_000);
  if(selected!==selection.current)return;
  setTurns(result.turns);setActive(id);
  rememberActiveChat(session.university_id,id);
  const citations=result.turns.at(-1)?.answer.sources;
  if(freshReferenceRequest!==undefined&&freshReferenceRequest===referenceRequest.current&&citations?.length)
   void show(citations,0,{automatic:true});
 }
 async function send(resume=false){
  if(busy||Date.now()<retryUntil||indexState==="preparing"||(!resume&&!question.trim()))return;
  const submittedSelection=++selection.current;
  const text=resume?"Continue after updating my academic profile":question.trim();setQuestion("");setBusy(true);setPending(text);setError("");clearReference();
  const freshReferenceRequest=referenceRequest.current;
  if(pendingKey.current?.question!==text||pendingKey.current.conversation!==active||pendingKey.current.resume!==resume)
   pendingKey.current={question:text,conversation:active,key:crypto.randomUUID(),resume};
  try{
   const requestId=pendingKey.current.key;
   const answer=await withPilotDeadline(signal=>request<Answer>(root+"/chat",session,
    {question:text,...(active?{conversation_id:active}:{}),...(resume?{resume_context:true}:{})},
    requestId,signal),45_000);
   if(answer.conversation_id&&submittedSelection===selection.current){
    const id=answer.conversation_id;
    // The canonical POST already carries the committed answer and citations.
    // Do not postpone first paint to a second conversation round trip.
    const previous=active===id?turns:[];
    const last=previous.at(-1)?.turn??0;
    const turn=answer.revision;
    if(!turn||turn>last+1||turn<last){
     // If another tab committed a turn, resync instead of appending over it.
     await load(id,submittedSelection,freshReferenceRequest);
    }else{
     setTurns([...(turn===last?previous.slice(0,-1):previous),{turn,question:text,answer}]);
     setActive(id);
     rememberActiveChat(session.university_id,id);
     // The committed reply already includes the exact authorized excerpt.
     // Clicking another citation or opening the original still reauthorizes it.
     if(freshReferenceRequest===referenceRequest.current&&answer.sources?.length)
      setReference({source:answer.sources[0],citations:answer.sources,index:0});
    }
   }
   pendingKey.current=null;
   void refresh().catch(()=>{/* A history refresh cannot turn a displayed answer into a failed send. */});
  }catch(err){
   if(err instanceof PilotRequestError&&err.code&&!["unavailable","in_progress"].includes(err.code))pendingKey.current=null;
   const code=err instanceof PilotRequestError?err.code:undefined;
   const noEvidence=["provider_disclosure_withheld","candidate_disclosure_withheld","provider_input_limit"].includes(code??"");
   const preparing=code==="index_preparing"||code==="index_unavailable";
   const cooling=err instanceof PilotRequestError&&code==="dispatch_rate"&&err.retryAfter;
   if(cooling){setRetrySeconds(cooling);setRetryUntil(Date.now()+1000*cooling);}
   if(preparing){setIndexState(code==="index_preparing"?"preparing":"unavailable");setIndexCheck(n=>n+1);}
   const temporary=["provider_configuration","provider_timeout","provider_output","provider_unavailable","required_review_unavailable",
    "inference_failed","inference_disabled","capacity_busy","dispatch_rate","groq_budget","gemini_budget","unavailable"].includes(code??"");
   setError(preparing||cooling?"":
    noEvidence&&providerMode==="live"?"I couldn’t confirm that from the university sources I can use right now.":
    temporary||noEvidence?"I couldn’t finish that answer just now. Your question is still here so you can try again.":(err as Error).message);
   if(!resume)setQuestion(text);
  }
  finally{setBusy(false);setPending(null)}
 }
 const readCitation=useCallback((citation:StudentCitation)=>{
  const target=new URL(citation.source_url,location.origin);
  if(target.origin!==location.origin||!target.pathname.startsWith(root+"/"))throw Error("This reference is unavailable.");
  return request<StudentCitation>(target.pathname+target.search,session);
 },[root,session]);
 async function show(citations:StudentCitation[],index:number,options:{automatic?:boolean;trigger?:HTMLButtonElement}={}){
  const citation=citations[index];
  if(!citation)return;
  const query=++referenceRequest.current;
  if(!options.automatic){
   setError("");
   if(options.trigger)referenceTrigger.current=options.trigger;
  }
  try{
   const source=await readCitation(citation);
   if(query===referenceRequest.current)setReference({source,citations,index});
  }catch(err){
   if(query!==referenceRequest.current)return;
   clearReference();
   if(!options.automatic)setError((err as Error).message);
  }
 }
 const openOriginal=useCallback(async(source:StudentCitation)=>{
  // Reauthorize both the cited excerpt and the original. Never use an asset path from a stale turn.
  const selected=referenceRequest.current;
  let authorized:StudentCitation;
  try{authorized=await readCitation(source)}
  catch(err){if(selected===referenceRequest.current)clearReference();throw err}
  const path=authorized.pdf_url||authorized.poster_url||authorized.image_url;
  if(!path)throw Error("The university has not made this original available.");
  return original(path,session);
 },[readCitation,session,clearReference]);
 async function deleteConversation(id:string){
  const reply=await request<{deleted:string}>(root+"/conversations/"+id+"/delete",session,{confirm:true});
  if(reply.deleted!==id)throw Error("Unexpected response.");
  setHistory(chats=>chats.filter(chat=>chat.id!==id));
  if(active===id){
   selection.current++;rememberActiveChat(session.university_id,null);pendingKey.current=null;
   setActive(null);setTurns([]);clearReference();setError("");
  }
 }
 return <PilotStudentSurface name={brandedName} image={displayedLogo} mode={mode} palette={brand?.[mode]}
  setMode={setMode} onSwitch={onSwitch} settings={{name:session.name,university:brandedName,remaining,usage:studentUsage,loadProfile,signOut}}
  onStart={()=>{selection.current++;rememberActiveChat(session.university_id,null);pendingKey.current=null;setActive(null);setTurns([]);clearReference();setError("")}}
  history={close=>history.length?<PilotStudentHistory
   items={history.map(chat=>({id:chat.id,title:studentConversationTitle(chat.opening_question)}))}
   active={active} disabled={busy}
   select={id=>{clearReference();close();void load(id).catch(err=>setError(err.message))}}
   remove={deleteConversation}/>:<p className="student-no-chats">No saved conversations yet.</p>}
  conversation={turns.length>0||pending?<section className="thread" ref={thread} aria-label="Conversation">
     {turns.map((turn,index)=>{
      const labels=turn.answer.sources.map(studentCitationLabel);
      const citations:MessageCitation[]=turn.answer.sources.map((source,citationIndex)=>{
       const label=labels[citationIndex],duplicate=labels.filter(value=>value===label).length>1;
       return {id:`${source.id}:${citationIndex}`,label,
        accessibleLabel:duplicate?`${label}, reference ${labels.slice(0,citationIndex+1).filter(value=>value===label).length}`:undefined,
        selected:reference?.citations===turn.answer.sources&&reference.index===citationIndex,
        open:trigger=>void show(turn.answer.sources,citationIndex,{trigger})};
      });
      return <div key={index}>
       <Message turn={{question:turn.question,answer:turn.answer.text,progress:[]}} processing={false} citations={citations}/>
       {index===turns.length-1&&turn.answer.status==="academic_context_required"&&
        <ClarificationContinuation context={turn.answer.academic_context} language={turn.answer.language} busy={busy} resume={()=>void send(true)}/>}
      </div>;
     })}
     {pending&&<Message turn={{question:pending,answer:"",progress:[]}} processing/>}
    </section>:undefined}
  extras={<StudentAnnouncements request={announcementRequest} poster={announcementPoster}/>}
  composer={{demo:false,value:question,change:setQuestion,send:()=>void send(),busy,
   options:{model:publicRole&&providerMode==="demo"?"Demo · Source search":providerModeLabel(providerMode),universities:universities.length?universities.map(university=>({
    id:university.id,name:university.id===session.university_id?brandedName:university.name
   })):[{id:session.university_id,name:brandedName}]},
   university:session.university_id,chooseUniversity:id=>{
    const chosen=universities.find(university=>university.id===id);
    if(chosen&&id!==session.university_id)chooseUniversity(chosen);
   },error,sendPaused:indexState==="preparing"||retrySeconds>0,
   status:retrySeconds>0?`The AI is temporarily at capacity. Your question is saved here. Try again in ${retrySeconds}s.`:
    indexState==="preparing"?"Preparing your university sources. You can write your question while they load.":
    indexState==="unavailable"?"University sources are temporarily unavailable. You can try again.":"",
   retry:()=>void refresh()}}
  reference={reference?<StudentReference selection={reference} university={brandedName} close={closeReference}
   select={index=>void show(reference.citations,index)} openOriginal={openOriginal}/>:undefined}/>;

}

function storedIdentity():Identity|null{
 try{
  const value=JSON.parse(sessionStorage.getItem(identityKey)||"null");
  return value&&typeof value.token==="string"&&typeof value.name==="string" ? {token:value.token,name:value.name}:null;
 }catch{return null}
}

function App(){
 const pathname=location.pathname;
 const choose=new URLSearchParams(location.search).get("choose")==="1";
 const registration=pathname==="/pilot/join/"||pathname==="/pilot/admin/invitation/";
 const application=pathname==="/pilot/apply/";
 const [identity,setIdentity]=useState(()=>hostedSession?null:storedIdentity());
 const [hostedAuthState,setHostedAuthState]=useState(hostedSession&&!application?"pending":"ready");
 const [contexts,setContexts]=useState<Contexts|null>(null);
 const [context,setContext]=useState<Context|null>(null);
 const [attempt,setAttempt]=useState(0);
 const [busy,setBusy]=useState(!!identity);
 const [error,setError]=useState("");
 const active=useRef<AbortController|null>(null);
 const call=useCallback(<T,>(path:string,body?:unknown,signal?:AbortSignal)=>request<T>(path,identity??undefined,body,undefined,signal),
  [identity]);

 useEffect(()=>{
  if(!hostedSession||application)return;
  let active=true;
  void hostedSession.identity().then(value=>{
   if(active){setIdentity(value);setHostedAuthState("ready");}
  }).catch(()=>{if(active)setHostedAuthState("unavailable");});
  return ()=>{active=false;};
 },[application]);

 function resetSession(){
  active.current?.abort();
  rememberActiveChat("",null);sessionStorage.removeItem(identityKey);sessionStorage.removeItem(contextKey);
  setIdentity(null);setContext(null);setContexts(null);setBusy(false);
 }
 async function signOut(){
  try{
   if(hostedSession)await hostedSession.signOut();
   else if(identity)await call("/pilot/local-auth/logout",{},AbortSignal.timeout(5000));
  }catch{}
  resetSession();setError("");location.replace("/pilot/login/");
 }
 function acceptContext(selected:Context,stay:boolean){
  sessionStorage.setItem(contextKey,selected.id);
  const destination=contextDestination(selected);
  const sameArea=pathname==="/pilot/admin/"&&(selected.role==="university_owner"||selected.role==="university_admin");
  if(stay&&(pathname===destination||sameArea)){setContext(selected);setBusy(false);}
  else location.replace(destination);
 }
 function switchContext(){
  active.current?.abort();rememberActiveChat("",null);sessionStorage.removeItem(contextKey);setContext(null);setContexts(null);
  location.assign("/pilot/access/?choose=1");
 }
 function select(selected:Context){
  active.current?.abort();
  const controller=new AbortController();active.current=controller;setContext(null);setBusy(true);setError("");
  void authorizeContext(call,selected.id,controller.signal).then(result=>{
   if(result&&!controller.signal.aborted)acceptContext(result,true);
  }).catch(cause=>{
   if(!controller.signal.aborted){setBusy(false);setError(cause.message);}
  });
 }
 useEffect(()=>{
  if(application||hostedAuthState!=="ready")return;
  if(!identity){
   location.replace(registration?"/pilot/login/?next=join":"/pilot/login/");
   return;
  }
  const controller=new AbortController();active.current=controller;setBusy(true);setContext(null);setError("");
  void (async()=>{
   const next=await call<Contexts>("/api/pilot/contexts",undefined,controller.signal);
   if(controller.signal.aborted)return;
   setContexts(next);
   const saved=sessionStorage.getItem(contextKey);
   const existing=next.contexts.find(item=>item.id===saved);
   const target=registration?null:next.contexts.length===1?next.contexts[0]:choose?null:existing;
   if(!target){setBusy(false);return;}
   const confirmed=await authorizeContext(call,target.id,controller.signal);
   if(confirmed&&!controller.signal.aborted)acceptContext(confirmed,true);
  })().catch(cause=>{
   if(controller.signal.aborted)return;
   if(cause instanceof PilotRequestError&&cause.status===401){
    resetSession();location.replace("/pilot/login/?expired=1");
   }else{setError(cause.message);setBusy(false);}
  });
  return ()=>{controller.abort();active.current?.abort()};
 },[identity,call,attempt,application,choose,registration,hostedAuthState]);
 if(application)return <PilotApplication request={call}/>;
 if(hostedAuthState==="unavailable")return <main className="pilot-login"><section>
  <p role="alert">Hosted university authentication is unavailable.</p>
 </section></main>;
 if(!identity)return null;
 if(!context||registration)return <PilotAccessStatus identity={identity} data={contexts} select={select}
  signOut={signOut} reload={()=>setAttempt(value=>value+1)} loading={busy} registration={registration} bootError={error} request={call}/>;
 const onSwitch=contexts&&contexts.contexts.length>1?switchContext:undefined;
 if(context.role==="platform_owner")return <PilotPlatformDashboard request={call} leave={onSwitch} signOut={signOut} localTools={!hostedSession}/>;
 const session:Session={...identity,role:context.role==="student"?"student":"university_admin",
  university_id:context.id,university:context.name,onboarding_status:context.onboarding_status};
 const studentContexts=contexts?.contexts.filter(item=>item.role==="student")??[];
 const studentContext=studentContexts.length===1?studentContexts[0]:null;
 return context.role==="student"?<Student key={context.id} session={session} signOut={signOut} onSwitch={onSwitch}
  universities={studentContexts} chooseUniversity={select}/>:
  <Admin key={context.id} session={session} signOut={signOut} onSwitch={onSwitch}
   onStudent={studentContext?()=>select(studentContext):undefined}/>;
}
function DemoApp(){
 if(!demoPilot)return <p role="alert">The demo workspace is unavailable.</p>;
 const leave=()=>location.assign("/demo/");
 const session:Session={token:"demo-only",name:publicRole==="owner"?"Demo Owner":demoPilot.visitor,
  university_id:demoPilot.id,university:demoPilot.university,onboarding_status:"activated",
  role:publicRole==="owner"?"university_admin":"student"};
 return publicRole==="owner"?<Admin session={session} signOut={leave} onSwitch={leave} onStudent={()=>location.assign("/demo/student/")}/>:
  <Student session={session} signOut={leave} onSwitch={leave} universities={[]} chooseUniversity={()=>{}}/>;
}
createRoot(document.getElementById("pilot-root")!).render(publicRole?<DemoApp/>:<App/>);
