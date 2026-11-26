import {useEffect, useState, type FormEvent, type ReactNode} from "react";
import {Building2, ClipboardList, Coins, History, LayoutDashboard, ScrollText, Settings} from "lucide-react";
import type {Request} from "./PilotOnboarding";
import {CommercialDetails, type CommercialSeats, type CreditBalance, type SubscriptionSummary} from "./UniversityCommercialSummary";

const base = "/api/pilot/platform/";
const modules = [
 ["overview","Overview",LayoutDashboard],["applications","Applications",ClipboardList],
 ["universities","Universities",Building2],["subscriptions","Subscriptions",ScrollText],
 ["credits","AI Usage & Credits",Coins],["audit","Audit History",History],["settings","Settings",Settings],
] as const;
type View = typeof modules[number][0];
type List<T> = {items:T[];next_offset?:number|null};
type Status = "draft"|"confirmed"|"suspended";
type Application = {id:string;kind:string;status:string;created_at:string;details:Record<string,string>;
 university_id?:string|null;onboarding_status?:string|null;access_status?:string|null;invitation_expires_at?:string|null;
 review_notes:{id:number;note:string;occurred_at:string;actor_id:string}[]};
type University = {id:string;name:string;slug:string;country:string|null;owner:string|null;access_status:string;
 onboarding_status:string|null;application_status:string|null;activated_at:string|null;created_at:string;eligible:boolean;
 subscription:SubscriptionSummary|null;seats:CommercialSeats};
type Contract = {id:string;university_id:string;university:string;renewed_from:string|null;revision:number;reference:string;
 value:number;currency:string;starts_on:string;ends_on:string;student_seats:number;admin_seats:number;
 allocation:number;state:Status;status:string;notes:string;occurred_at:string;plan_name?:string|null};
type HistoryRecord={id:number;source:string;action:string;university?:string;university_id?:string;application_id?:string;
 actor_id?:string;reason?:string;before_state?:Record<string,string|number>;after_state?:Record<string,string|number>;occurred_at:string};
type Usage={accepted_attempts:number;successful_answers:number;unanswered:number;technical_failures:number};
type CreditPeriod={id:string;university_id:string;university:string;reference:string;starts_on:string;ends_on:string;
 status:string;balance:CreditBalance;usage:Usage};
type CreditEvent={id:number;action:string;units:number;actor_id:string|null;reason:string;occurred_at:string};
type Overview=Record<"total_universities"|"active_universities"|"onboarding_universities"|"awaiting_activation"|
 "suspended_universities"|"pending_applications"|"active_students"|"active_administrators",number> & {
 subscriptions:Record<string,number>;contracted_student_seats?:number;contracted_admin_seats?:number;credits:CreditBalance;usage:Usage;recent_activity:HistoryRecord[]};
type PlatformSettings={timezone:string;contract_mode:string;pilot_student_rollout_cap:number;
 inference_enabled:boolean;suggested_initial_credits:number};
type Command={action:string;target:string;fields:Record<string,unknown>;label:string};
type Queue=(command:Command)=>void;

const title=(value?:string|null)=>value ? value.replaceAll("_"," ").replace(/^./,letter=>letter.toUpperCase()) : "—";
const dateTime=new Intl.DateTimeFormat("en-MY",{dateStyle:"medium",timeStyle:"short",timeZone:"Asia/Kuala_Lumpur"});
const stamp=(value:string)=>dateTime.format(new Date(value));
const destination=(view:View,extra:Record<string,string>={})=>"/pilot/platform/?"+new URLSearchParams({view,...extra});
const resource=(view:View,fields:Record<string,string>={})=>base+view+
 (Object.keys(fields).length ? "?"+new URLSearchParams(fields) : "");
const todayMYT=()=>new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"2-digit",day:"2-digit",timeZone:"Asia/Kuala_Lumpur"}).format(new Date());
export const platformView=(value:string|null):View=>modules.find(([id])=>id===value)?.[0]||"overview";

function useResource<T>(request:Request,path:string,refresh:number){
 const [state,setState]=useState<{path:string;value:T|null;error:string}>({path,value:null,error:""});
 useEffect(()=>{
  const control=new AbortController();
  setState({path,value:null,error:""});
  if(path)void request<T>(path,undefined,control.signal).then(value=>{
   if(!control.signal.aborted)setState({path,value,error:""});
  }).catch(cause=>{
   if(!control.signal.aborted)setState({path,value:null,error:cause.message||"This view is unavailable."});
  });
  return ()=>control.abort();
 },[request,path,refresh]);
 return state.path===path?state:{value:null,error:""};
}

function Facts({rows}:{rows:[string,ReactNode][]}){
 return <dl className="pilot-platform-facts">{rows.map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>;
}
function UsageFacts({usage}:{usage:Usage}){
 return <Facts rows={[["Accepted attempts",usage.accepted_attempts],["Successful answers",usage.successful_answers],
  ["Unanswered",usage.unanswered],["Technical failures",usage.technical_failures]]}/>;
}
function Balance({balance}:{balance:CreditBalance}){
 return <Facts rows={[["Allocated",balance.allocated],["Adjusted",balance.adjusted??0],["Consumed",balance.consumed],
  ["Reserved",balance.reserved],["Available",balance.available],["Expired",balance.expired??0]]}/>;
}
function Activity({rows,expanded=false}:{rows:HistoryRecord[];expanded?:boolean}){
 return rows.length?<div className="pilot-platform-records">{rows.map(row=><article key={row.source+row.id}>
  <h3>{title(row.action)}</h3>
  <p>{stamp(row.occurred_at)} · {row.university||row.university_id||"Platform"}{row.application_id&&" · Application "+row.application_id}</p>
  {expanded&&<><p>Actor: {row.actor_id||"System"}</p>{row.reason&&<p>{row.reason}</p>}
   {[["Previous",row.before_state],["New",row.after_state]].map(([label,details])=>details&&Object.keys(details).length>0&&
    <div key={String(label)}><strong>{String(label)}</strong><Facts rows={Object.entries(details).map(([name,value])=>[title(name),value])}/></div>)}</>}
 </article>)}</div>:<p className="pilot-empty">No platform activity to show.</p>;
}
function OverviewView({data}:{data:Overview}){
 const metrics:[string,number][]=[["Universities",data.total_universities],["Active universities",data.active_universities],
  ["Onboarding",data.onboarding_universities],["Awaiting activation",data.awaiting_activation],
  ["Suspended",data.suspended_universities],["Pending applications",data.pending_applications],
  ["Active students",data.active_students],["Active administrators",data.active_administrators]];
 return <div className="pilot-overview">
  <dl className="pilot-overview-metrics pilot-platform-metrics">{metrics.map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
  <div className="pilot-overview-panels">
   <section className="pilot-overview-panel"><h2>Use over the last 30 days</h2><UsageFacts usage={data.usage}/></section>
   <section className="pilot-overview-panel"><h2>Subscriptions</h2>
    <Facts rows={[
     ["Active subscriptions",data.subscriptions.active??0],
     ["Contracted student seats",data.contracted_student_seats??"Not available"],
     ["Contracted administrator seats",data.contracted_admin_seats??"Not available"],
     ...Object.entries(data.subscriptions).filter(([status])=>status!=="active")
      .map(([status,count]):[string,number]=>[title(status),count])
    ]}/>
    <p>Contracted seats cover current active contracts. Pilot caps and occupancy are reported separately.</p>
   </section>
  </div>
  <section className="pilot-overview-panel"><h2>Commercial credits for current contracts</h2>
   <Facts rows={[["Allocated",data.credits.allocated],["Net adjustments",data.credits.adjusted??"Not available"],
    ["Consumed",data.credits.consumed],["Reserved",data.credits.reserved],["Available",data.credits.available]]}/></section>
  <section className="pilot-overview-panel"><h2>Recent platform activity</h2><Activity rows={data.recent_activity}/></section>
 </div>;
}
function ApplicationCard({item,queue}:{item:Application;queue:Queue}){
 const [slug,setSlug]=useState("");
 const [note,setNote]=useState("");
 const accept=(action:string,label:string,fields:Record<string,unknown>={})=>queue({action,target:item.id,fields,label});
 return <article className="pilot-overview-panel pilot-platform-card">
  <h2>{item.details.university}</h2>
  <p>{item.kind==="demo"?"Request a Demo":"University application"} · {title(item.status)} · {stamp(item.created_at)}</p>
  <Facts rows={[["Country",item.details.country],["Representative",item.details.representative],["Position",item.details.position],
   ["Work email",item.details.email],["Contact",item.details.contact],["Website",item.details.website],
   ["Onboarding",title(item.onboarding_status)],["University access",title(item.access_status)]]}/>
  {item.details.notes&&<p>{item.details.notes}</p>}
  <div className="pilot-row">
   {item.status==="submitted"&&<button className="pilot-control" onClick={()=>accept("review","Start review")}>Start review</button>}
   {item.status==="under_review"&&<>
    <button className="pilot-primary" onClick={()=>accept("approve","Approve application")}>Approve application</button>
    <button className="pilot-control" onClick={()=>accept("reject","Reject application")}>Reject application</button>
   </>}
   {item.onboarding_status==="owner_invitation_pending"&&(item.invitation_expires_at?<>
    <button className="pilot-control" onClick={()=>accept("resend_owner","Resend Owner invitation")}>Resend Owner invitation</button>
    <button className="pilot-control" onClick={()=>accept("revoke_owner","Revoke Owner invitation")}>Revoke Owner invitation</button>
   </>:<button className="pilot-primary" onClick={()=>accept("invite_owner","Invite first Owner")}>Invite first Owner</button>)}
   {item.onboarding_status==="awaiting_final_activation"&&<button className="pilot-primary" onClick={()=>accept("activate","Activate university")}>Activate university</button>}
   {item.university_id&&<a className="pilot-control" href={destination("subscriptions",{university_id:item.university_id})}>View subscriptions</a>}
  </div>
  {item.kind==="application"&&item.status==="approved"&&!item.university_id&&
   <form className="pilot-event-editor" onSubmit={event=>{event.preventDefault();accept("provision","Provision university",{slug:slug.trim()});}}>
    <label>Tenant identifier<input required maxLength={63} pattern="[a-z0-9]+(-[a-z0-9]+)*" value={slug} onChange={event=>setSlug(event.target.value)}/></label>
    <button className="pilot-primary">Provision university</button>
   </form>}
  <details><summary>Internal review notes</summary>
   {item.review_notes.map(entry=><p key={entry.id}>{stamp(entry.occurred_at)} · {entry.note}</p>)}
   <form className="pilot-event-editor" onSubmit={event=>{event.preventDefault();accept("application_note","Add internal review note",{note:note.trim()});}}>
    <label>Review note<textarea required maxLength={1500} value={note} onChange={event=>setNote(event.target.value)}/></label>
    <button className="pilot-control">Add note</button>
   </form>
  </details>
 </article>;
}
function UniversityCard({item,queue}:{item:University;queue:Queue}){
 return <article className="pilot-overview-panel pilot-platform-card">
  <h2>{item.name}</h2><p>{item.slug} · {title(item.access_status)}</p>
  <Facts rows={[["Country",item.country||"Not recorded"],["Primary University Owner",item.owner||"Not assigned"],
   ["Application",title(item.application_status)],["Onboarding",title(item.onboarding_status)],
   ["Eligible subscription or legacy Pilot access",item.eligible?"Yes":"No"],
   ["Activated",item.activated_at?stamp(item.activated_at):"—"]]}/>
  <CommercialDetails subscription={item.subscription} seats={item.seats}/>
  <div className="pilot-row">
   <a className="pilot-control" href={destination("subscriptions",{university_id:item.id})}>Manage subscriptions</a>
   <a className="pilot-control" href={destination("credits",{university_id:item.id})}>View AI credits</a>
   {item.access_status==="active"&&<button className="pilot-control" onClick={()=>queue({action:"suspend",target:item.id,
    fields:{},label:"Suspend "+item.name})}>Suspend university</button>}
   {item.access_status==="suspended"&&<button className="pilot-primary" onClick={()=>queue({action:"reactivate",target:item.id,
    fields:{},label:"Reactivate "+item.name})}>Reactivate university</button>}
  </div>
 </article>;
}
type ContractEditorState={item?:Contract;renew?:boolean};
function ContractEditor({editor,university,queue,cancel}:{editor:ContractEditorState;university:string;queue:Queue;cancel:()=>void}){
 const {item,renew}=editor;
 const locked=!!item&&!renew&&item.state!=="draft";
 function submit(event:FormEvent<HTMLFormElement>){
  event.preventDefault();
  const form=new FormData(event.currentTarget);
  queue({action:"contract_save",target:item?.university_id||university,label:renew?"Save subscription renewal":
   item?"Save contract amendment":"Create subscription contract",fields:{
    period_id:item&&!renew?item.id:null,renewed_from:renew?item?.id:item?.renewed_from??null,
    revision:item&&!renew?item.revision:0,reference:form.get("reference"),value:form.get("value"),
    plan_name:String(form.get("plan_name")??"").trim()||null,
    currency:String(form.get("currency")).toUpperCase(),starts_on:form.get("starts_on"),ends_on:form.get("ends_on"),
    student_seats:Number(form.get("students")),admin_seats:Number(form.get("admins")),allocation:Number(form.get("credits")),
    state:form.get("state"),notes:form.get("notes"),
   }});
 }
 return <form className="pilot-event-editor" onSubmit={submit}>
  <h2>{renew?"Renew subscription":item?"Amend subscription":"New subscription"}</h2>
  <div className="pilot-platform-form">
   <label>Contract reference<input required name="reference" maxLength={120} defaultValue={renew?"":item?.reference}/></label>
   <label>Subscription plan<input name="plan_name" required={!item||renew} maxLength={120}
    pattern={".*\\S.*"} defaultValue={item?.plan_name??""}/></label>
   <label>Contract value<input required name="value" type="number" min={0} max={999999999999.99} step="0.01" defaultValue={item?.value}/></label>
   <label>Currency<input required name="currency" minLength={3} maxLength={3} pattern="[A-Za-z]{3}" defaultValue={item?.currency||"MYR"}/></label>
   <label>Start date<input required name="starts_on" type="date" readOnly={locked} defaultValue={renew?"":item?.starts_on||todayMYT()}/></label>
   <label>End date (inclusive)<input required name="ends_on" type="date" readOnly={locked} defaultValue={renew?"":item?.ends_on}/></label>
   <label>Student seat allowance<input required name="students" type="number" min={0} max={100000} defaultValue={item?.student_seats??10}/></label>
   <label>Administrator seat allowance<input required name="admins" type="number" min={1} max={100000} defaultValue={item?.admin_seats??2}/></label>
   <label>Initial AI credit allocation<input required name="credits" type="number" min={0} max={10000000} readOnly={locked}
    defaultValue={renew?100:item?.allocation??100}/></label>
   <label>Subscription status<select name="state" defaultValue={renew?"draft":item?.state||"draft"}>
    {!locked&&<option value="draft">Draft</option>}<option value="confirmed">Confirmed</option>
    {locked&&<option value="suspended">Suspended</option>}
   </select></label>
  </div>
  <label>Private contract notes<textarea name="notes" maxLength={2000} defaultValue={renew?"":item?.notes}/></label>
  <div className="pilot-row"><button className="pilot-primary">Review contract</button><button type="button" className="pilot-control" onClick={cancel}>Cancel</button></div>
 </form>;
}
function ContractCard({item,edit,showHistory}:{item:Contract;edit:(state:ContractEditorState)=>void;showHistory:()=>void}){
 return <article className="pilot-overview-panel pilot-platform-card">
  <h2>{item.reference}</h2><p>{item.university} · {title(item.status)} · Version {item.revision}</p>
  <Facts rows={[["Subscription plan",item.plan_name??"Not recorded"],
   ["Value",item.currency+" "+Number(item.value).toFixed(2)],["Dates",item.starts_on+" through "+item.ends_on],
   ["Student seats",item.student_seats],["Administrator seats",item.admin_seats],["Initial credits",item.allocation]]}/>
  {item.notes&&<p>{item.notes}</p>}
  <div className="pilot-row">
   {item.status!=="expired"&&<button className="pilot-control" onClick={()=>edit({item})}>Amend contract</button>}
   {item.status!=="draft"&&<button className="pilot-control" onClick={()=>edit({item,renew:true})}>Renew contract</button>}
   <button className="pilot-control" onClick={showHistory}>Version history</button>
  </div>
 </article>;
}
function CreditCard({item,queue,ledger}:{item:CreditPeriod;queue:Queue;ledger:()=>void}){
 const [units,setUnits]=useState(1);
 return <article className="pilot-overview-panel pilot-platform-card">
  <h2>{item.university}</h2><p>{item.reference} · {title(item.status)}</p>
  <Balance balance={item.balance}/>
  <h3>Use over the last 30 days</h3><UsageFacts usage={item.usage}/>
  {item.status!=="expired"&&<form className="pilot-event-editor" onSubmit={event=>{event.preventDefault();
    queue({action:"credit_adjust",target:item.university_id,fields:{period_id:item.id,units},label:"Adjust AI credits"});}}>
   <label>Credit adjustment<input type="number" required min={-10000000} max={10000000} value={units} onChange={event=>setUnits(event.target.valueAsNumber)}/></label>
   <button className="pilot-primary" disabled={!units}>Review adjustment</button>
  </form>}
  <button className="pilot-control" onClick={ledger}>View credit ledger</button>
 </article>;
}
function SettingsView({data,request,localTools}:{data:PlatformSettings;request:Request;localTools:boolean}){
 const [notice,setNotice]=useState("");
 const [busy,setBusy]=useState(false);
 function mock(path:string,body:unknown,message:string){
  setBusy(true);setNotice("");
  void request(path,body).then(()=>setNotice(message),cause=>setNotice(cause.message)).finally(()=>setBusy(false));
 }
 return <div className="pilot-overview">
  <section className="pilot-overview-panel"><h2>Platform configuration</h2>
   <Facts rows={[["Timezone",data.timezone],["Contract model",title(data.contract_mode)],
    ["Pilot rollout student safety cap",data.pilot_student_rollout_cap],["Pilot inference",data.inference_enabled?"On":"Off"],
    ["Suggested initial AI credits",data.suggested_initial_credits]]}/>
  </section>
  {localTools&&<details className="pilot-overview-panel"><summary>Local onboarding tools</summary>
   <div className="pilot-row">
    <button className="pilot-primary" disabled={busy} onClick={()=>mock("/api/pilot/local/delivery",{fail:false},"Mock delivery processed.")}>Process mock delivery</button>
    <button className="pilot-control" disabled={busy} onClick={()=>mock("/api/pilot/local/delivery",{fail:true},"Mock delivery failure recorded.")}>Simulate delivery failure</button>
   </div>
   <form className="pilot-event-editor" onSubmit={event=>{event.preventDefault();const data=new FormData(event.currentTarget);
    mock("/api/pilot/local/dns",{domain:data.get("domain"),value:data.get("record")},"Mock TXT record saved.");}}>
    <label>Synthetic domain<input name="domain" required/></label><label>TXT value<input name="record" required/></label>
    <button className="pilot-control" disabled={busy}>Save mock TXT record</button>
   </form>
   {notice&&<p role="status">{notice}</p>}
  </details>}
 </div>;
}

export function PilotPlatformDashboard({request,leave,signOut,localTools=true}:{request:Request;leave?:()=>void;signOut:()=>void;localTools?:boolean}){
 const query=new URLSearchParams(location.search);
 const view=platformView(query.get("view"));
 const university=query.get("university_id")||"";
 const [search,setSearch]=useState("");
 const [filter,setFilter]=useState({search:"",status:"",offset:0});
 const [refresh,setRefresh]=useState(0);
 const [selectedUniversity,setUniversity]=useState(university);
 const [editor,setEditor]=useState<ContractEditorState|null>(null);
 const [details,setDetails]=useState<{id:string;universityId:string}|null>(null);
 const [detailOffset,setDetailOffset]=useState(0);
 const [pending,setPending]=useState<(Command&{requestId:string})|null>(null);
 const [reason,setReason]=useState("");
 const [saving,setSaving]=useState(false);
 const [notice,setNotice]=useState("");
 const [failure,setFailure]=useState("");
 const heading=modules.find(([id])=>id===view)?.[1];
 const isList=view!=="overview"&&view!=="settings";
 const path=resource(view,isList?{search:filter.search,status:filter.status,offset:String(filter.offset),
  ...(university?{university_id:university}:{})}:{});
 const state=useResource<Overview|PlatformSettings|List<Application|University|Contract|CreditPeriod|HistoryRecord>>(request,path,refresh);
 const universities=useResource<List<University>>(request,view==="subscriptions"?resource("universities",
  university?{university_id:university}:{search:filter.search}):"",refresh);
 const side=useResource<{items:CreditEvent[];balance?:CreditBalance;versions?:Contract[]}>(request,
  details?resource(view,{period_id:details.id,university_id:details.universityId,offset:String(detailOffset)}):"",refresh);
 const queue:Queue=command=>{setPending({...command,requestId:crypto.randomUUID()});setReason("");setFailure("");setNotice("");};
 function inspect(id:string,universityId:string){setDetails({id,universityId});setDetailOffset(0);}
 async function execute(event:FormEvent<HTMLFormElement>){
  event.preventDefault();
  if(!pending||saving)return;
  setSaving(true);setFailure("");
  try{
   await request(base+"actions",{action:pending.action,target:pending.target,request_id:pending.requestId,
    fields:{...pending.fields,reason:reason.trim(),confirm:true}});
   setNotice(pending.label+" completed.");setPending(null);setEditor(null);setRefresh(value=>value+1);
  }catch(cause){setFailure(cause instanceof Error?cause.message:"This action could not be completed.");}
  finally{setSaving(false);}
 }
 const list=state.value&&"items" in state.value ? state.value : null;
 const options=view==="applications"?["submitted","under_review","approved","rejected"]:
  view==="universities"?["active","setup_only","suspended"]:
  view==="subscriptions"?["draft","scheduled","active","suspended","expired"]:[];
 return <div className="pilot-admin pilot-platform">
  <aside className="pilot-admin-nav">
   <img src="/auth/assets/uniflyleaf-logo.png" alt="UniFlyleaf"/>
   <nav aria-label="Platform navigation">{modules.map(([id,label,Icon])=><a className="pilot-overview-link" key={id}
    href={destination(id)} aria-current={view===id?"page":undefined}><Icon/>{label}</a>)}</nav>
  </aside>
  <header className="pilot-admin-top"><span>Platform Owner</span><div className="pilot-row">
   {leave&&<button onClick={leave}>Switch workspace</button>}<button onClick={signOut}>Sign out</button>
  </div></header>
  <main className="pilot-sheet">
   <div className="pilot-titlebar"><h1>{heading}</h1></div>
   {state.error&&<div role="alert" className="pilot-notice">{state.error} <button className="pilot-control"
    onClick={()=>setRefresh(value=>value+1)}>Retry</button></div>}
   {notice&&<p role="status" className="pilot-notice">{notice}</p>}
   {pending&&<form className="pilot-event-editor pilot-platform-confirm" onSubmit={event=>void execute(event)}>
    <h2>{pending.label}</h2>
    <label>Reason<textarea required minLength={3} maxLength={500} value={reason} onChange={event=>setReason(event.target.value)}/></label>
    {failure&&<p role="alert" className="pilot-notice">{failure}</p>}
    <div className="pilot-row"><button className="pilot-primary" disabled={saving||reason.trim().length<3}>Confirm action</button>
     <button className="pilot-control" type="button" disabled={saving} onClick={()=>setPending(null)}>Cancel</button></div>
   </form>}
   {isList&&<form className="pilot-platform-filter" onSubmit={event=>{event.preventDefault();
    const form=new FormData(event.currentTarget);setFilter({search:search.trim(),status:String(form.get("status")||""),offset:0});}}>
    <label>Search<input value={search} onChange={event=>setSearch(event.target.value)} maxLength={120}/></label>
    {!!options.length&&<label>Status<select name="status" defaultValue={filter.status}><option value="">All statuses</option>
     {options.map(status=><option value={status} key={status}>{title(status)}</option>)}</select></label>}
    <button className="pilot-control">Apply filters</button>
   </form>}
   {view==="subscriptions"&&<>
    {universities.error&&<p role="alert">{universities.error}</p>}
    {!editor&&<div className="pilot-platform-filter"><label>University<select value={selectedUniversity}
     onChange={event=>setUniversity(event.target.value)}><option value="">Select a university</option>
     {universities.value?.items.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
     <button className="pilot-primary" disabled={!selectedUniversity} onClick={()=>setEditor({})}>New subscription</button></div>}
    {editor&&<ContractEditor key={editor.item?.id+":"+editor.renew+":"+selectedUniversity}
     editor={editor} university={selectedUniversity} queue={queue} cancel={()=>setEditor(null)}/>}
   </>}
   {!state.value&&!state.error&&<p role="status" className="pilot-empty">Loading {heading?.toLowerCase()}…</p>}
   {view==="overview"&&state.value&&<OverviewView data={state.value as Overview}/>}
   {view==="settings"&&state.value&&<SettingsView data={state.value as PlatformSettings} request={request} localTools={localTools}/>}
   {details&&<section className="pilot-overview-panel pilot-platform-card">
    <h2>{view==="subscriptions"?"Contract version history":"Credit ledger"}</h2>
    <button className="pilot-control" onClick={()=>setDetails(null)}>Close details</button>
    {side.error&&<p role="alert">{side.error}</p>}
    {!side.value&&!side.error&&<p role="status">Loading details…</p>}
    {side.value?.balance&&<Balance balance={side.value.balance}/>}
    {side.value?.versions?.map(entry=><article key={entry.revision}>
     <h3>Version {entry.revision} · {title(entry.state)}</h3><p>{stamp(entry.occurred_at)} · {entry.reference}</p>
     <p>Subscription plan · {entry.plan_name??"Not recorded"}</p>
     <p>{entry.starts_on} through {entry.ends_on} · {entry.currency} {Number(entry.value).toFixed(2)}</p>
     <p>{entry.student_seats} student seats · {entry.admin_seats} administrator seats · {entry.allocation} initial credits</p>
     {entry.notes&&<p>{entry.notes}</p>}
    </article>)}
    {view==="credits"&&side.value?.items.slice(0,50).map(entry=><article key={entry.id}>
     <h3>{title(entry.action)} · {entry.units}</h3><p>{stamp(entry.occurred_at)} · {entry.reason}</p>
    </article>)}
    {view==="credits"&&side.value?.items.length===0&&<p>No credit events recorded.</p>}
    {detailOffset>0&&<button className="pilot-control" onClick={()=>setDetailOffset(value=>value-50)}>Previous ledger page</button>}
    {side.value&&side.value.items.length===51&&<button className="pilot-control" onClick={()=>setDetailOffset(value=>value+50)}>Next ledger page</button>}
   </section>}
   {list&&<div className="pilot-overview">
    {!list.items.length&&<p className="pilot-empty">No records match this view.</p>}
    {view==="applications"&&(list.items as Application[]).map(item=><ApplicationCard key={item.id} item={item} queue={queue}/>)}
    {view==="universities"&&(list.items as University[]).map(item=><UniversityCard key={item.id} item={item} queue={queue}/>)}
    {view==="subscriptions"&&(list.items as Contract[]).map(item=><ContractCard key={item.id} item={item}
     edit={setEditor} showHistory={()=>inspect(item.id,item.university_id)}/>)}
    {view==="credits"&&(list.items as CreditPeriod[]).map(item=><CreditCard key={item.id} item={item}
     queue={queue} ledger={()=>inspect(item.id,item.university_id)}/>)}
    {view==="audit"&&<Activity rows={list.items as HistoryRecord[]} expanded/>}
    {(filter.offset>0||list.next_offset!=null)&&<div className="pilot-row">
     {filter.offset>0&&<button className="pilot-control" onClick={()=>setFilter({...filter,offset:Math.max(0,filter.offset-50)})}>Previous page</button>}
     {list.next_offset!=null&&<button className="pilot-control" onClick={()=>setFilter({...filter,offset:list.next_offset??0})}>Next page</button>}
    </div>}
   </div>}
  </main>
 </div>;
}
