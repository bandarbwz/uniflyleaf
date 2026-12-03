import {useEffect, useId, useRef, useState, type FormEvent, type ReactNode} from "react";
import {CircleCheck, FileSpreadsheet, GraduationCap, Search, Settings2, UserPlus, Users, X} from "lucide-react";
import {KnowledgeDrawer, KnowledgeSelect, useKnowledgeSplit} from "./KnowledgeBaseControls";

type Request = <T>(path:string, body?:unknown)=>Promise<T>;
type Capacity = {allowance:number; occupied:number; reserved:number; available:number; admissible:number};
type Selection = {programme:string; intake:string};
type Academic = Selection & {faculty:string; additional:Selection[]};
type Student = {id:string; email:string; status:string; created_at:string; activated_at:string|null; academic:Academic|null};
type Entry = {id:string;name:string;kind:string;parent_id:string|null;selectable:boolean};
type Invite = {id:string;email:string;expires_at:string;status:string};
type Registration = {user_id:string;email:string;requested_at:string;decided_at:string|null;status:string};
type RegistrationPolicy = {
  individual:boolean;bulk:boolean;domain:boolean;automatic:boolean;domains:{domain:string;enabled:boolean}[];
};
type Permissions = {invite:boolean;approve:boolean;status:boolean;academic:boolean;limits:boolean};
type Dashboard = {
  capacity:Capacity;students:Student[];invitations:Invite[];registrations:Registration[];pending_count:number;
  settings:RegistrationPolicy|null;catalog:Entry[];permissions:Permissions;
};
type Delivery = {invitation_id:string;local_delivery_code?:string};
type ImportRow = Delivery & {row:number;email:string|null;status:string};
type ImportResult = {rows:ImportRow[];replayed:boolean};

const periods = ["day","week","month"] as const;
const kinds = ["questions","conversations"] as const;
type Period = typeof periods[number];
type Limit = `${typeof kinds[number]}_${Period}`;
type Limits = Partial<Record<Limit,number|null>>;
export type StudentUsage = {
  configured:boolean;defaults:Limits;overrides:Limits;effective:Record<Limit,number|null>;timezone:string;
  periods:Partial<Record<Period,{questions:number;conversations:number;resets_at:string}>>;
};
const moment = new Intl.DateTimeFormat("en-MY",{dateStyle:"medium",timeStyle:"short",timeZone:"Asia/Kuala_Lumpur"});
const date = (value:string) => moment.format(new Date(value))+" MYT";
const title = (value:string) => value.replaceAll("_"," ").replace(/^./,letter=>letter.toUpperCase());
const periodTitle:Record<Period,string> = {day:"Daily",week:"Weekly",month:"Monthly"};
const showLimit = (value:number|null) => value===null?"Unlimited":String(value);
const blankSelection:Selection = {programme:"",intake:""};
type Run = (action:()=>Promise<string>)=>Promise<void>;

function Code({value}:{value?:string}){
  if(!value)return null;
  return <details className="pilot-local-delivery">
    <summary>Synthetic delivery code</summary>
    <p>Paste this one-time code on the local student registration page using the invited identity.</p>
    <input readOnly aria-label="Local invitation code" value={value} onFocus={event=>event.currentTarget.select()}/>
  </details>;
}

const surfaceAction=(admin:boolean,primary=false)=>admin
  ? primary?"qa-apply kb-action":"admin-pill qa-choice"
  : primary?"pilot-primary":"pilot-control";
type Dirty = (dirty?:boolean)=>void;
type FormContext = {request:Request;run:Run;busy:boolean;admin?:boolean;dirty?:Dirty};
function RecordsRegion({admin,name,children}:{admin:boolean;name:string;children:ReactNode}){
  return admin?<div className="kb-table-scroll" role="region" aria-label={name} tabIndex={0}>{children}</div>:<>{children}</>;
}

function SingleInvitation({request,busy,run,code,onCode,admin=false,dirty}:FormContext&{
  code?:string;onCode:(value?:string)=>void;
}){
  const [email,setEmail]=useState("");
  return <form className={admin?"sm-form":"pilot-event-editor"} onSubmit={event=>{
    event.preventDefault();
    void run(async()=>{
      const data=await request<Delivery>("/invitations",{email});
      onCode(data.local_delivery_code);setEmail("");dirty?.(false);
      return admin&&!data.local_delivery_code?"Invitation reserved a seat.":"Invitation reserved a seat. Synthetic delivery is ready.";
    });
  }}>
    {!admin&&<h2>Invite one student</h2>}
    <label className={admin?"qa-field":undefined}>{admin?<span>Student email</span>:"Student email"}<input
      className={admin?"qa-input":undefined} data-kb-initial={admin?"":undefined} type="email"
      value={email} required maxLength={254} disabled={admin&&busy}
      onChange={event=>{setEmail(event.target.value);dirty?.(!!event.target.value);}}/></label>
    <button className={surfaceAction(admin,true)} disabled={busy}>Create invitation</button>
    <Code value={code}/>
  </form>;
}

function InvitationImport({request,template,busy,run,admin=false,dirty}:FormContext&{template:()=>Promise<void>}){
  const [csv,setCSV]=useState(""),[batch,setBatch]=useState<string>(),[result,setResult]=useState<ImportResult|null>(null);
  const [confirmed,setConfirmed]=useState(false),[reading,setReading]=useState(false);
  const [fileError,setFileError]=useState("");
  const importRead=useRef(0);
  function changeCSV(value:string){
    setCSV(value);setBatch(undefined);setResult(null);setConfirmed(false);
  }
  return <form className={admin?"sm-form":"pilot-event-editor"} onSubmit={event=>{
    event.preventDefault();
    if(busy||reading||confirmed||!csv)return;
    const preview=!result;
    if(!preview&&!result.rows.some(row=>row.status==="ready"))return;
    const key=preview?null:(batch??crypto.randomUUID());
    if(key)setBatch(key);
    void run(async()=>{
      const output=await request<ImportResult>("/invitations/bulk",{csv,batch:key,confirm:!preview});
      setResult(output);setConfirmed(!preview);
      if(!preview)dirty?.(false);
      return preview?"Review the rows before creating invitations.":output.replayed?"Previous import results loaded.":"Import results recorded.";
    });
  }}>
    {!admin&&<h2>Import invitations</h2>}
    {admin&&<p className="sm-muted">Use the email column in the template. Preview validates up to 100 rows without creating invitations.</p>}
    <button type="button" className={surfaceAction(admin)} disabled={busy} onClick={()=>void run(async()=>{
      await template();return "CSV template downloaded.";
    })}>Download CSV template</button>
    <label className={admin?"qa-field":undefined}>{admin?<span>Student CSV</span>:"Student CSV"}
      <input className={admin?"qa-input":undefined} type="file"
      disabled={admin&&busy} accept=".csv,text/csv" onChange={async event=>{
      const selected=event.currentTarget.files?.[0];
      const read=++importRead.current;
      changeCSV("");setFileError("");setReading(false);dirty?.(!!selected);
      if(!selected)return;
      if(selected.size>32768){setFileError("Choose a CSV no larger than 32 KiB.");return;}
      setReading(true);
      try{
        const content=new TextDecoder("utf-8",{fatal:true}).decode(await selected.arrayBuffer());
        if(read===importRead.current)changeCSV(content);
      }catch{
        if(read===importRead.current)setFileError("This file could not be read as UTF-8.");
      }finally{
        if(read===importRead.current)setReading(false);
      }
    }}/></label>
    {fileError&&<p role="alert">{fileError}</p>}
    {reading&&<p role="status">Reading CSV…</p>}
    {result&&<RecordsRegion admin={admin} name="CSV invitation results">
      <table className={admin?"kb-table sm-table sm-import-table":"pilot-table"}><thead>
        <tr><th scope="col">Row</th><th scope="col">Email</th><th scope="col">Result</th></tr></thead>
        <tbody>{result.rows.map(row=><tr key={row.row}><td>{row.row}</td><td>{row.email||"—"}</td>
          <td>{title(row.status)}<Code value={row.local_delivery_code}/></td></tr>)}</tbody>
      </table>
    </RecordsRegion>}
    {!confirmed&&<button className={surfaceAction(admin,true)}
      disabled={busy||reading||!csv||!!result&&!result.rows.some(row=>row.status==="ready")}>
      {result?"Confirm and create eligible invitations":"Preview CSV"}
    </button>}
  </form>;
}

function InvitationHistory({dashboard,request,busy,run,onCode,admin=false,code}:FormContext&{
  dashboard:Dashboard;onCode:(value?:string)=>void;code?:string;
}){
  return <section className={admin?"admin-glass sm-records":undefined} aria-label="Invitation history">
    {admin&&<h2>Invitation history</h2>}
    <RecordsRegion admin={admin} name="Invitation records">
      <table className={admin?"kb-table sm-table":"pilot-table"}><thead>
        <tr><th scope="col">Email</th><th scope="col">Status</th><th scope="col">Expires</th><th scope="col">Actions</th></tr></thead>
        <tbody>{dashboard.invitations.map(row=><tr key={row.id}>
          <td>{row.email}</td><td><span className={admin?"kb-status":"pilot-status"} data-state={row.status}>{title(row.status)}</span></td>
          <td>{date(row.expires_at)}</td><td><div className="pilot-row">
            {["pending","expired"].includes(row.status)&&<button type="button" className={admin?surfaceAction(true):undefined}
              disabled={busy} onClick={()=>void run(async()=>{
              const data=await request<Delivery>("/invitations/"+row.id,{action:"resend"});
              onCode(data.local_delivery_code);return admin&&!data.local_delivery_code
                ?"Invitation resent. The previous code is invalid.":"New delivery code ready. The previous code is invalid.";
            })}>Resend</button>}
            {row.status==="pending"&&<button type="button" className={admin?surfaceAction(true):undefined} disabled={busy} onClick={()=>{
              if(!window.confirm("Revoke this invitation and release its reserved seat?"))return;
              void run(async()=>{await request("/invitations/"+row.id,{action:"revoke"});onCode(undefined);return "Invitation revoked.";});
            }}>Revoke</button>}
          </div></td>
        </tr>)}</tbody>
      </table>
    </RecordsRegion>
    {!dashboard.invitations.length&&<p className="pilot-empty">No invitations yet.</p>}
    {admin&&<Code value={code}/>}
  </section>;
}

function Invitations({request,dashboard,template,busy,run}:FormContext&{dashboard:Dashboard;template:()=>Promise<void>}){
  const [code,setCode]=useState<string>();
  return <div className="pilot-students-stack">
    <div className="pilot-students-columns">
      <SingleInvitation request={request} busy={busy} run={run} code={code} onCode={setCode}/>
      <InvitationImport request={request} busy={busy} run={run} template={template}/>
    </div>
    <InvitationHistory request={request} dashboard={dashboard} busy={busy} run={run} onCode={setCode}/>
  </div>;
}

type Decision={id:string;email:string;action:"approve"|"reject"};
function RegistrationDecision({decision,request,run,busy,onClose,admin=false}:FormContext&{decision:Decision;onClose:()=>void}){
  return <section className={admin?"sm-form":"pilot-notice"} aria-label="Confirm registration decision">
    <p>{title(decision.action)} registration for {decision.email}?</p>
    <div className="pilot-row">
      <button className={surfaceAction(admin,true)} disabled={busy} onClick={()=>void run(async()=>{
        await request("/"+decision.id+"/decision",{action:decision.action});
        onClose();
        return decision.action==="approve"?"Registration approved.":"Registration rejected.";
      })}>Confirm {decision.action==="approve"?"approval":"rejection"}</button>
      <button className={surfaceAction(admin)} disabled={busy} onClick={onClose}>Cancel</button>
    </div>
  </section>;
}

function RegistrationQueue({dashboard,busy,onDecision,admin=false,children}:{
  dashboard:Dashboard;busy:boolean;onDecision:(decision:Decision)=>void;admin?:boolean;children?:ReactNode;
}){
  return <section className={admin?"admin-glass sm-records":undefined} aria-label="Registration queue">
    {admin&&<h2>Registration requests</h2>}
    <RecordsRegion admin={admin} name="Registration records">
      <table className={admin?"kb-table sm-table":"pilot-table"}><thead>
        <tr><th scope="col">Verified email</th><th scope="col">Requested</th><th scope="col">Status</th><th scope="col">Actions</th></tr></thead>
        <tbody>{dashboard.registrations.map(row=><tr key={row.user_id}><td>{row.email}</td><td>{date(row.requested_at)}</td>
          <td>{admin?<span className="kb-status" data-state={row.status}>{title(row.status)}</span>:title(row.status)}
          {row.decided_at&&<small>{date(row.decided_at)}</small>}</td>
          <td><div className="pilot-row">{row.status==="pending"&&(["approve","reject"] as const).map(action=>
            <button type="button" className={admin?surfaceAction(true):undefined} key={action} disabled={busy}
             onClick={()=>onDecision({id:row.user_id,email:row.email,action})}>{title(action)}</button>)}</div></td>
        </tr>)}</tbody>
      </table>
    </RecordsRegion>
    {children}
    {!dashboard.registrations.length&&<p className="pilot-empty">No registration requests yet.</p>}
  </section>;
}

function RegistrationPolicyEditor({initial,request,busy,run,admin=false,dirty}:FormContext&{initial:RegistrationPolicy}){
  const [policy,setPolicy]=useState(initial);
  function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault();
    const {domains,...settings}=policy;
    void run(async()=>{
      const updated=await request<RegistrationPolicy>("/settings",{settings,domains:domains.filter(row=>row.enabled).map(row=>row.domain)});
      setPolicy(updated);dirty?.(false);return "Registration policy saved.";
    });
  }
  return <form className={admin?"sm-form":"pilot-event-editor"} onSubmit={submit}>
    {!admin&&<h2>Registration policy</h2>}
    {(["individual","bulk","domain","automatic"] as const).map((field,index)=><label className="pilot-check" key={field}>
      <input type="checkbox" checked={policy[field]} disabled={admin&&busy||field==="automatic"&&!policy.domain}
        onChange={event=>{const checked=event.target.checked;dirty?.();setPolicy(current=>({
          ...current,[field]:checked,...(field==="domain"&&!checked?{automatic:false}:{})
        }));}}/>
      {["Individual invitations","CSV invitations","Verified-domain registration","Approve verified registrations automatically"][index]}
    </label>)}
    <fieldset className="pilot-announcement-audience"><legend>Verified university domains</legend>
      {!policy.domains.length&&<p>No domains have been verified for this university.</p>}
      {policy.domains.map(row=><label className="pilot-check" key={row.domain}>
        <input type="checkbox" checked={row.enabled} disabled={admin&&busy} onChange={event=>{
          const enabled=event.target.checked;dirty?.();
          setPolicy(current=>({...current,domains:current.domains.map(item=>item.domain===row.domain?{...item,enabled}:item)}));
        }}/>{row.domain}
      </label>)}
    </fieldset>
    <button className={surfaceAction(admin,true)} disabled={busy}>Save registration policy</button>
  </form>;
}

function Registrations({dashboard,request,busy,run}:FormContext&{dashboard:Dashboard}){
  const [decision,setDecision]=useState<Decision|null>(null);
  if(!dashboard.settings)return null;
  return <div className="pilot-students-columns">
    <RegistrationQueue dashboard={dashboard} busy={busy} onDecision={setDecision}>
      {decision&&<RegistrationDecision decision={decision} request={request} run={run} busy={busy} onClose={()=>setDecision(null)}/>}
    </RegistrationQueue>
    <RegistrationPolicyEditor initial={dashboard.settings} request={request} run={run} busy={busy}/>
  </div>;
}

function EligibilityEditor({student, request, run, busy}:FormContext & {student:Student}) {
  const [saved,setSaved]=useState("");
  const [value,setValue]=useState("");
  const [error,setError]=useState(false);
  const path="/"+student.id+"/eligibility";
  useEffect(()=>{
    let current=true;
    setSaved("");setValue("");setError(false);
    request<{audience:string}>(path).then(row=>{
      if(current){setSaved(row.audience);setValue(row.audience);}
    },()=>{if(current)setError(true);});
    return ()=>{current=false;};
  },[path,request]);
  return <div className="sm-form">
    {error?<p role="alert">Student eligibility could not be loaded.</p>:
      <KnowledgeSelect label="Student eligibility" value={value} change={setValue}
        disabled={busy||!saved} icon={<GraduationCap aria-hidden="true"/>}
        options={[{value:"unknown",label:"Unconfirmed"},{value:"local",label:"Local student"},
          {value:"international",label:"International student"}]}/>}
    <button type="button" className="admin-pill" disabled={busy||!saved||saved===value}
      onClick={()=>void run(async()=>{
        const result=await request<{audience:string}>(path,{audience:value});
        setSaved(result.audience);return "Student eligibility updated.";
      })}>Confirm student eligibility</button>
  </div>;
}

function AcademicEditor({student,catalog,request,run,busy,admin=false,dirty}:FormContext&{student:Student;catalog:Entry[]}){
  const [pairs,setPairs]=useState<Selection[]>(()=>student.academic?[student.academic,...student.academic.additional]:[blankSelection]);
  const [editing,setEditing]=useState(false);
  const display=(id:string)=>catalog.find(row=>row.id===id)?.name||"Unavailable academic entry";
  function replace(index:number,value:Selection){
    dirty?.();
    setPairs(current=>current.map((pair,i)=>i===index?value:pair));
  }
  return <section className="pilot-students-stack">
    <h3>Academic associations</h3>
    {["active","suspended"].includes(student.status)&&<EligibilityEditor student={student} request={request} run={run} busy={busy}/>}
    {!editing&&<>
      {student.academic?<ul>{[student.academic,...student.academic.additional].map((pair,index)=><li key={pair.programme}>
        {index===0?"Primary · ":""}{display(pair.programme)} · {display(pair.intake)}
      </li>)}</ul>:<p>No confirmed academic profile.</p>}
      {["active","suspended"].includes(student.status)&&<button className={surfaceAction(admin)}
        onClick={()=>{setPairs(student.academic?[student.academic,...student.academic.additional]:[blankSelection]);setEditing(true)}}>
        Edit academic profile
      </button>}
    </>}
    {editing&&<form className={admin?"sm-form":"pilot-students-stack"} onSubmit={event=>{
      event.preventDefault();
      if(admin&&pairs.some(pair=>!pair.programme||!pair.intake))return;
      void run(async()=>{
        const [primary,...additional]=pairs;
        const fields=(row:Selection)=>({programme:row.programme,intake:row.intake});
        await request("/"+student.id+"/academic",{...fields(primary),additional:additional.map(fields)});
        dirty?.(false);setEditing(false);return "Academic profile confirmed.";
      });
    }}>
      {pairs.map((pair,index)=><fieldset key={index} className="pilot-announcement-audience">
        <legend>{index===0?"Primary programme":"Additional programme "+index}</legend>
        {admin?<div className="sm-academic-selects">
          <KnowledgeSelect label="Programme" value={pair.programme} disabled={busy} icon={<GraduationCap aria-hidden="true"/>}
            options={[{value:"",label:"Select programme"},...catalog
              .filter(row=>row.kind==="programme"&&(row.selectable||row.id===pair.programme))
              .map(row=>({value:row.id,label:row.name+" · "+display(row.parent_id||""),disabled:!row.selectable}))]}
            change={programme=>replace(index,{programme,intake:""})}/>
          <KnowledgeSelect label="Intake" value={pair.intake} disabled={busy||!pair.programme}
            options={[{value:"",label:"Select intake"},...catalog
              .filter(row=>row.kind==="intake"&&row.parent_id===pair.programme&&(row.selectable||row.id===pair.intake))
              .map(row=>({value:row.id,label:row.name,disabled:!row.selectable}))]}
            change={intake=>replace(index,{...pair,intake})}/>
        </div>:<>
        <label>Programme<select required value={pair.programme} onChange={event=>replace(index,{programme:event.target.value,intake:""})}>
          <option value="">Select programme</option>
          {catalog.filter(row=>row.kind==="programme"&&(row.selectable||row.id===pair.programme)).map(row=>
            <option value={row.id} key={row.id} disabled={!row.selectable}>{row.name} · {display(row.parent_id||"")}</option>)}
        </select></label>
        <label>Intake<select required value={pair.intake} onChange={event=>replace(index,{...pair,intake:event.target.value})}>
          <option value="">Select intake</option>
          {catalog.filter(row=>row.kind==="intake"&&row.parent_id===pair.programme&&(row.selectable||row.id===pair.intake)).map(row=>
            <option value={row.id} key={row.id} disabled={!row.selectable}>{row.name}</option>)}
        </select></label>
        </>}
        {index>0&&<button type="button" className={surfaceAction(admin)} disabled={admin&&busy}
          onClick={()=>{dirty?.();setPairs(current=>current.filter((_,i)=>i!==index));}}>Remove programme</button>}
      </fieldset>)}
      <div className="pilot-row">
        {pairs.length<10&&<button type="button" className={surfaceAction(admin)} disabled={admin&&busy}
          onClick={()=>{dirty?.();setPairs(current=>[...current,blankSelection]);}}>Add programme</button>}
        <button className={surfaceAction(admin,true)} disabled={busy||admin&&pairs.some(pair=>!pair.programme||!pair.intake)}>Confirm profile</button>
        <button type="button" className={surfaceAction(admin)} disabled={admin&&busy}
          onClick={()=>{dirty?.(false);setEditing(false);}}>Cancel</button>
      </div>
    </form>}
  </section>;
}

function LimitsEditor({request,student,run,busy,admin=false,dirty}:FormContext&{student?:string}){
  const [snapshot,setSnapshot]=useState<StudentUsage>();
  const [limits,setLimits]=useState<Limits>({});
  const [error,setError]=useState("");
  const path=student?"/"+student+"/limits":"/limits";
  useEffect(()=>{
    let live=true;
    request<StudentUsage>(path).then(data=>{
      if(live){setSnapshot(data);setLimits(student?data.overrides:data.defaults);}
    }).catch(err=>{if(live)setError(err.message)});
    return ()=>{live=false;};
  },[request,path,student]);
  if(!snapshot)return <p role={error?"alert":"status"}>{error||"Loading usage limits…"}</p>;
  function setField(key:Limit,value:number|null|undefined){
    dirty?.();
    setLimits(current=>{
      const next={...current};
      if(value===undefined)delete next[key];else next[key]=value;
      return next;
    });
  }
  const options=[{value:"inherit",label:student?"Inherit":"Pilot default"},
    {value:"unlimited",label:"Unlimited"},{value:"fixed",label:"Set number"}];
  const setting=(kind:typeof kinds[number],period:Period)=>{
    const field:Limit=`${kind}_${period}`;
    const value=limits[field];
    const mode=value===undefined?"inherit":value===null?"unlimited":"fixed";
    const label=periodTitle[period]+" "+kind;
    const setMode=(selected:string)=>setField(field,selected==="inherit"?undefined:selected==="unlimited"?null:snapshot.effective[field]??0);
    const input=<input className={admin?"qa-input":undefined} type="number" aria-label={label+" value"} required min={0} max={10000}
      value={value??""} disabled={admin&&busy} onChange={event=>setField(field,event.target.value===""?0:Number(event.target.value))}/>;
    const control=admin?<div className="sm-limit-choice">
      <KnowledgeSelect label={label+" mode"} options={options} value={mode} change={setMode} disabled={busy}/>
      {mode==="fixed"&&<label className="qa-field">Limit number{input}</label>}
    </div>:<div className="pilot-row">
      <select aria-label={label+" mode"} value={mode} onChange={event=>setMode(event.target.value)}>
        {options.map(option=><option value={option.value} key={option.value}>{option.label}</option>)}
      </select>{mode==="fixed"&&input}
    </div>;
    const origin=Object.hasOwn(student?snapshot.overrides:snapshot.defaults,field)
      ?student?"Overridden":"University default":student?"Inherited":"Pilot default";
    return {field,label,control,origin};
  };
  return <form className={admin?"sm-form":"pilot-event-editor"} onSubmit={event=>{
    event.preventDefault();
    void run(async()=>{
      const updated=await request<StudentUsage>(path,{limits});
      setSnapshot(updated);setLimits(student?updated.overrides:updated.defaults);
      dirty?.(false);return "Usage limits saved.";
    });
  }}>
    {!admin&&<h2>{student?"Student usage limits":"University default student limits"}</h2>}
    <p>Periods reset in Malaysia time. Weekly limits reset on Monday and monthly limits on the first day.</p>
    {!snapshot.configured&&<p>The existing pilot allowance applies until limits are configured.</p>}
    {admin?<div className="sm-limit-list">
      {kinds.flatMap(kind=>periods.map(period=>{
        const {field,label,control,origin}=setting(kind,period);
        return <section className="sm-limit-row" key={field} aria-label={label}>
          <div className="sm-limit-meta"><strong>{label}</strong>
            <span>Effective limit: {showLimit(snapshot.effective[field])} · {origin}</span>
            {student&&<span>Used or reserved: {snapshot.periods[period]?.[kind]??"—"}</span>}
          </div>
          {control}
        </section>;
      }))}
    </div>:<table className="pilot-table">
      <thead><tr><th>Limit</th><th>Setting</th><th>Current effective limit</th>{student&&<th>Used or reserved</th>}</tr></thead>
      <tbody>{kinds.flatMap(kind=>periods.map(period=>{
        const {field,label,control,origin}=setting(kind,period);
        return <tr key={field}><td>{label}</td><td>{control}</td><td>{showLimit(snapshot.effective[field])}
          <small>{origin}</small>
        </td>{student&&<td>{snapshot.periods[period]?.[kind]??"—"}</td>}</tr>;
      }))}</tbody>
    </table>}
    <div className="pilot-row">
      <button className={surfaceAction(admin,true)} disabled={busy}>Save usage limits</button>
      {student&&<button type="button" className={surfaceAction(admin)} disabled={admin&&busy}
        onClick={()=>{dirty?.();setLimits({});}}>Inherit all defaults</button>}
    </div>
  </form>;
}

function LegacyStudentsManagement({request,template}:{request:Request;template:()=>Promise<void>}){
  const [dashboard,setDashboard]=useState<Dashboard>();
  const [tab,setTab]=useState("Students"),[busy,setBusy]=useState(false),[error,setError]=useState(""),[note,setNote]=useState("");
  const [search,setSearch]=useState(""),[filter,setFilter]=useState("all"),[selected,setSelected]=useState("");
  useEffect(()=>{
    let live=true;
    request<Dashboard>("").then(data=>{if(live)setDashboard(data)}).catch(err=>{if(live)setError(err.message)});
    return ()=>{live=false;};
  },[request]);
  async function run(action:()=>Promise<string>){
    if(busy)return;
    setBusy(true);setError("");setNote("");
    try{const message=await action();setDashboard(await request<Dashboard>(""));setNote(message)}
    catch(err){setError((err as Error).message)}
    finally{setBusy(false)}
  }
  const student=dashboard?.students.find(row=>row.id===selected);
  return <section className="pilot-students-stack" aria-label="Students management">
    {error&&<p role="alert" className="pilot-notice">{error}</p>}
    {note&&<p role="status" className="pilot-notice">{note}</p>}
    {!dashboard&&!error&&<p role="status">Loading student records…</p>}
    {!dashboard&&error&&<button className="pilot-control" onClick={()=>void run(async()=>"Student records refreshed.")}>Retry</button>}
    {dashboard&&<>
      <dl className="pilot-students-metrics">
        {[
          ["Registered",dashboard.students.filter(row=>row.activated_at!==null).length],
          ["Active",dashboard.capacity.occupied],["Pending approval",dashboard.pending_count],
          ["Suspended",dashboard.students.filter(row=>row.status==="suspended").length],
          ["Occupied seats",dashboard.capacity.occupied],["Reserved seats",dashboard.capacity.reserved],
          ["Available seats",dashboard.capacity.admissible],["Effective student seat cap",dashboard.capacity.allowance]
        ].map(([name,value])=><div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}
      </dl>
      {dashboard.capacity.admissible<dashboard.capacity.available&&<p role="status">The platform rollout cap currently allows {dashboard.capacity.admissible} more allocations.</p>}
      <nav className="pilot-legacy-nav" aria-label="Student management sections">
        {["Students",...(dashboard.permissions.invite?["Invitations"]:[]),
          ...(dashboard.permissions.approve?["Registration requests"]:[]),...(dashboard.permissions.limits?["Default limits"]:[])
        ].map(name=><button className="pilot-control" aria-current={tab===name?"page":undefined} disabled={busy} onClick={()=>{setTab(name);void run(async()=> "");}} key={name}>{name}</button>)}
      </nav>
      {tab==="Students"&&<div className="pilot-students-stack">
        <div className="pilot-announcement-tools pilot-row">
          <label>Search students<input type="search" value={search} onChange={event=>setSearch(event.target.value)}/></label>
          <label>Status<select value={filter} onChange={event=>setFilter(event.target.value)}>
            {["all","active","pending","suspended","revoked","expired"].map(value=><option key={value} value={value}>{value==="all"?"All statuses":title(value)}</option>)}
          </select></label>
        </div>
        <div className="pilot-students-columns">
          <section aria-label="Student roster">
            <table className="pilot-table"><thead><tr><th>Student email</th><th>Status</th><th>Joined or requested</th></tr></thead>
              <tbody>{dashboard.students.filter(row=>(filter==="all"||row.status===filter)
                &&row.email?.toLowerCase().includes(search.trim().toLowerCase())).map(row=><tr key={row.id} data-selected={selected===row.id}>
                <td><button onClick={()=>setSelected(row.id)}>{row.email||"Email unavailable"}</button></td>
                <td><span className="pilot-status" data-state={row.status}>{title(row.status)}</span></td>
                <td>{date(row.activated_at||row.created_at)}</td>
              </tr>)}</tbody>
            </table>
            {!dashboard.students.some(row=>(filter==="all"||row.status===filter)
              &&row.email?.toLowerCase().includes(search.trim().toLowerCase()))
              &&<p className="pilot-empty">{dashboard.students.length?"No students match these filters.":"No students yet."}</p>}
          </section>
          {student&&<section className="pilot-event-editor" aria-label="Student details" key={student.id}>
            <h2>{student.email||"Student"}</h2><p>{title(student.status)}</p>
            {dashboard.permissions.status&&<div className="pilot-row">
              {(student.status==="active"?["suspend","revoke"]:student.status==="suspended"?["reactivate","revoke"]:[]).map(action=>
                <button key={action} className="pilot-control" disabled={busy} onClick={()=>{
                  if(!window.confirm(title(action)+" this student's university membership?"))return;
                  void run(async()=>{
                    await request("/"+student.id+"/status",{action});return "Membership updated.";
                  });
                }}>{title(action)}</button>)}
            </div>}
            {dashboard.permissions.academic&&<AcademicEditor student={student} catalog={dashboard.catalog} request={request} run={run} busy={busy}/>}
            {dashboard.permissions.limits&&<LimitsEditor student={student.id} request={request} run={run} busy={busy}/>}
          </section>}
        </div>
      </div>}
      {tab==="Invitations"&&dashboard.permissions.invite&&<Invitations request={request} dashboard={dashboard} template={template} busy={busy} run={run}/>}
      {tab==="Registration requests"&&dashboard.permissions.approve&&<Registrations dashboard={dashboard} request={request} busy={busy} run={run}/>}
      {tab==="Default limits"&&dashboard.permissions.limits&&<LimitsEditor request={request} busy={busy} run={run}/>}
    </>}
  </section>;
}

type LeaveGuard={current:(()=>boolean)|null};
type AdminPanel =
  | {kind:"student"|"limits";id:string}
  | {kind:"invite"|"bulk"|"policy"|"default"}
  | {kind:"decision";decision:Decision};
const states=["all","active","pending","suspended","revoked","expired"];
const studentStates=states.map(value=>({value,label:value==="all"?"All statuses":title(value)}));

function AdminStudentManagement({request,template,leaveGuard}:{
  request:Request;template:()=>Promise<void>;leaveGuard?:LeaveGuard;
}){
  const [dashboard,setDashboard]=useState<Dashboard>();
  const [tab,setTab]=useState("Students");
  const [busy,setBusy]=useState(false),[error,setError]=useState(""),[note,setNote]=useState("");
  const [search,setSearch]=useState(""),[filter,setFilter]=useState("all");
  const [code,setCode]=useState<string>();
  const [panel,setPanel]=useState<AdminPanel>(),[requestedOpen,setOpen]=useState(false);
  const [panelVersion,setPanelVersion]=useState(0);
  const busyRef=useRef(false),dirtyRef=useRef(false),searchInput=useRef<HTMLInputElement>(null);
  const panelId=useId(),searchId=useId(),desk=useKnowledgeSplit();

  useEffect(()=>{
    let live=true;
    request<Dashboard>("").then(data=>{if(live)setDashboard(data);}).catch(err=>{if(live)setError(errorText(err));});
    return ()=>{live=false;};
  },[request]);
  function errorText(err:unknown){return err instanceof Error?err.message:"Student records could not be updated.";}
  const dirty:Dirty=(value=true)=>{dirtyRef.current=value;};

  function mayLeave(){return !busyRef.current&&(!dirtyRef.current||window.confirm("Discard your unsaved student management changes?"));}
  useEffect(()=>{
    if(!leaveGuard)return;
    leaveGuard.current=mayLeave;
    const route=location.pathname+location.search;
    const beforeUnload=(event:BeforeUnloadEvent)=>{
      if(!dirtyRef.current&&!busyRef.current)return;
      event.preventDefault();event.returnValue="";
    };
    const historyChange=(event:PopStateEvent)=>{
      if(location.pathname+location.search===route||mayLeave())return;
      event.stopImmediatePropagation();
      history.pushState(null,"",route);
    };
    window.addEventListener("beforeunload",beforeUnload);
    window.addEventListener("popstate",historyChange,true);
    return ()=>{
      if(leaveGuard.current===mayLeave)leaveGuard.current=null;
      window.removeEventListener("beforeunload",beforeUnload);
      window.removeEventListener("popstate",historyChange,true);
    };
  },[leaveGuard]);

  async function run(action:()=>Promise<string>){
    if(busyRef.current)return;
    busyRef.current=true;setBusy(true);setError("");setNote("");
    try{
      const message=await action();
      setNote(message);
      setDashboard(await request<Dashboard>(""));
    }catch(err){setError(errorText(err));}
    finally{busyRef.current=false;setBusy(false);}
  }
  function show(next:AdminPanel){
    if(!mayLeave())return;
    dirty(false);setError("");setNote("");setPanelVersion(value=>value+1);
    setPanel(next);setOpen(true);
  }
  function close(){
    if(!mayLeave())return;
    dirty(false);setOpen(false);
  }
  function changeTab(next:string){
    if(!mayLeave())return;
    dirty(false);setOpen(false);setPanel(undefined);setCode(undefined);setTab(next);
    void run(async()=>"");
  }

  const permissions=dashboard?.permissions;
  const student=panel&&"id" in panel?dashboard?.students.find(row=>row.id===panel.id):undefined;
  const allowed=!!panel&&(panel.kind==="student"?!!student:panel.kind==="limits"?!!permissions?.limits&&!!student:
    panel.kind==="default"?!!permissions?.limits:panel.kind==="policy"||panel.kind==="decision"?!!permissions?.approve:
    !!permissions?.invite);
  const open=requestedOpen&&allowed;
  const roster=dashboard?.students.filter(row=>(filter==="all"||row.status===filter)
    &&row.email?.toLowerCase().includes(search.trim().toLowerCase()))??[];
  const context={request,busy,run,admin:true as const,dirty};
  const heading=panel?.kind==="student"?"Student details":panel?.kind==="invite"?"Invite one student":
    panel?.kind==="bulk"?"Import invitations":panel?.kind==="policy"?"Registration policy":
    panel?.kind==="decision"?(panel.decision.action==="approve"?"Approve registration":"Reject registration"):
    panel?.kind==="default"?"University default student limits":"Student usage limits";

  const detail=student&&dashboard&&permissions&&<section className="sm-form" aria-label="Selected student">
    <div className="sm-student-details">
      <h3>{student.email||"Student"}</h3>
      <span className="kb-status" data-state={student.status}>{title(student.status)}</span>
      <p>Joined or requested {date(student.activated_at||student.created_at)}</p>
    </div>
    {permissions.status&&<div className="pilot-row">
      {(student.status==="active"?["suspend","revoke"]:student.status==="suspended"?["reactivate","revoke"]:[]).map(action=>
        <button key={action} type="button" className={surfaceAction(true)} disabled={busy} onClick={()=>{
          if(!mayLeave()||!window.confirm(title(action)+" this student's university membership?"))return;
          void run(async()=>{
            await request("/"+student.id+"/status",{action});
            dirty(false);setPanelVersion(value=>value+1);return "Membership updated.";
          });
        }}>{title(action)}</button>)}
    </div>}
    {permissions.academic&&<AcademicEditor {...context} student={student} catalog={dashboard.catalog}/>}
    {permissions.limits&&<button type="button" className={surfaceAction(true)} disabled={busy}
      onClick={()=>show({kind:"limits",id:student.id})}>Edit student usage limits</button>}
  </section>;
  const panelBody=panel?.kind==="student"?detail:panel?.kind==="invite"?
    <SingleInvitation {...context} code={code} onCode={setCode}/>:panel?.kind==="bulk"?
    <InvitationImport {...context} template={template}/>:panel?.kind==="policy"&&dashboard?.settings?
    <RegistrationPolicyEditor {...context} initial={dashboard.settings}/>:panel?.kind==="decision"?
    <RegistrationDecision {...context} decision={panel.decision} onClose={()=>setOpen(false)}/>:panel?.kind==="default"?
    <LimitsEditor {...context}/>:panel?.kind==="limits"&&student?
    <LimitsEditor {...context} student={student.id}/>:null;

  return <section className="sm-design qa-design kb-design" aria-label="Students management"
    data-admin-controls="" data-kb-design="" data-kb-layout="" data-panel-open={open}>
    {!dashboard?<div className="admin-glass sm-records">
      <p role={error?"alert":"status"}>{error||"Loading student records…"}</p>
      {error&&<button type="button" className={surfaceAction(true)} disabled={busy}
        onClick={()=>void run(async()=>"Student records refreshed.")}>Retry</button>}
    </div>:<div className="kb-layout">
      <div className="kb-main-column sm-main">
        <div className="sm-overview">
          <section className="admin-glass sm-summary" aria-labelledby="sm-seat-title">
            <h2 id="sm-seat-title"><GraduationCap aria-hidden="true"/>Seat capacity</h2>
            <dl>
              <div><dt>Student seat cap</dt><dd>{dashboard.capacity.allowance}</dd></div>
              <div><dt>Occupied</dt><dd>{dashboard.capacity.occupied}</dd></div>
              <div><dt>Reserved</dt><dd>{dashboard.capacity.reserved}</dd></div>
              <div><dt>Available at university</dt><dd>{dashboard.capacity.available}</dd></div>
            </dl>
            {dashboard.capacity.admissible<dashboard.capacity.available&&<p role="status">The platform rollout cap currently allows {dashboard.capacity.admissible} more allocations.</p>}
          </section>
          <section className="admin-glass sm-summary" aria-labelledby="sm-enrollment-title">
            <h2 id="sm-enrollment-title"><Users aria-hidden="true"/>Student enrollment</h2>
            <dl>
              <div><dt>Registered</dt><dd>{dashboard.students.filter(row=>row.activated_at!==null).length}</dd></div>
              <div><dt>Active</dt><dd>{dashboard.capacity.occupied}</dd></div>
              <div><dt>Pending approval</dt><dd>{dashboard.pending_count}</dd></div>
              <div><dt>Suspended</dt><dd>{dashboard.students.filter(row=>row.status==="suspended").length}</dd></div>
            </dl>
          </section>
        </div>

        <nav className="sm-navigation admin-glass" aria-label="Student management sections">
          {["Students",...(dashboard.permissions.invite?["Invitations"]:[]),...(dashboard.permissions.approve?["Registration requests"]:[])]
            .map(name=><button type="button" className={surfaceAction(true)} aria-current={tab===name?"page":undefined}
              disabled={busy} onClick={()=>changeTab(name)} key={name}>{name}</button>)}
          {dashboard.permissions.limits&&<button type="button" className={surfaceAction(true)}
            disabled={busy} aria-haspopup="dialog" aria-controls={open?panelId:undefined}
            onClick={()=>show({kind:"default"})}>Default limits</button>}
        </nav>

        {!open&&error&&<p className="sm-notice" role="alert">{error}</p>}
        {!open&&note&&<p className="sm-notice" role="status">{note}</p>}
        {tab==="Students"&&<>
          <div className="admin-glass sm-filters" aria-label="Student filters" role="group">
            <div className="qa-field">
              <label htmlFor={searchId}>Search students</label>
              <div className="qa-input kb-search">
                <Search aria-hidden="true"/><input ref={searchInput} id={searchId} type="search" placeholder="Search by email"
                  value={search} onChange={event=>setSearch(event.target.value)}/>
                {search&&<button className="qa-clear" type="button" aria-label="Clear search"
                  onClick={()=>{setSearch("");searchInput.current?.focus();}}><X aria-hidden="true"/></button>}
              </div>
            </div>
            <KnowledgeSelect label="Status" value={filter} options={studentStates} change={setFilter} icon={<CircleCheck aria-hidden="true"/>}/>
          </div>
          <section className="admin-glass sm-records" aria-label="Student roster">
            <h2>Student roster</h2>
            <div role="region" aria-label="Student records" className="kb-table-scroll" tabIndex={roster.length?0:undefined}>
              <table className="kb-table sm-table"><thead><tr>
                <th scope="col">Student email</th><th scope="col">Status</th><th scope="col">Joined or requested</th>
              </tr></thead>
              <tbody>{roster.map(row=><tr key={row.id} data-selected={open&&student?.id===row.id}>
                <td><button type="button" className="kb-source-link" disabled={busy}
                  aria-haspopup="dialog" aria-controls={open?panelId:undefined} onClick={()=>show({kind:"student",id:row.id})}>
                  {row.email||"Email unavailable"}
                </button></td>
                <td><span className="kb-status" data-state={row.status}>{title(row.status)}</span></td>
                <td>{date(row.activated_at||row.created_at)}</td>
              </tr>)}</tbody></table>
            </div>
            {!roster.length&&<p className="pilot-empty">{dashboard.students.length?"No students match these filters.":"No students yet."}</p>}
          </section>
        </>}
        {tab==="Invitations"&&dashboard.permissions.invite&&<>
          <div className="admin-glass sm-actionbar">
            <button className={surfaceAction(true,true)} type="button" disabled={busy} aria-haspopup="dialog"
              onClick={()=>show({kind:"invite"})}><UserPlus aria-hidden="true"/>Invite one student</button>
            <button className={surfaceAction(true)} type="button" disabled={busy} aria-haspopup="dialog"
              onClick={()=>show({kind:"bulk"})}><FileSpreadsheet aria-hidden="true"/>Import invitations</button>
          </div>
          <InvitationHistory {...context} dashboard={dashboard} code={panel?.kind==="invite"&&open?undefined:code} onCode={setCode}/>
        </>}
        {tab==="Registration requests"&&dashboard.permissions.approve&&dashboard.settings&&<>
          <div className="admin-glass sm-actionbar">
            <button className={surfaceAction(true)} type="button" disabled={busy} aria-haspopup="dialog"
              onClick={()=>show({kind:"policy"})}><Settings2 aria-hidden="true"/>Registration policy</button>
          </div>
          <RegistrationQueue dashboard={dashboard} busy={busy} admin onDecision={decision=>show({kind:"decision",decision})}/>
        </>}
      </div>

      <div className="kb-side-slot">
        <KnowledgeDrawer kind={panel?.kind==="invite"||panel?.kind==="bulk"?"new":panel?.kind==="student"?"source":"edit"}
          open={open} split={desk} id={panelId} title={heading}
          description={panel?.kind==="limits"?student?.email:undefined} locked={busy} close={close}>
          <div className="sm-drawer-content" key={panelVersion}>
            {open&&error&&<p className="sm-notice" role="alert">{error}</p>}
            {open&&note&&<p className="sm-notice" role="status">{note}</p>}
            {allowed&&panelBody}
          </div>
        </KnowledgeDrawer>
      </div>
    </div>}
  </section>;
}

export function StudentsManagement({request,template,presentation,leaveGuard}:{
  request:Request;template:()=>Promise<void>;presentation?:"admin";leaveGuard?:LeaveGuard;
}){
  return presentation==="admin"?<AdminStudentManagement request={request} template={template} leaveGuard={leaveGuard}/>:
    <LegacyStudentsManagement request={request} template={template}/>;
}

export function StudentLimitSummary({usage}:{usage:StudentUsage}){
  return <details className="pilot-student-limit-summary">
    <summary>Question and conversation limits</summary>
    <ul>{periods.map(period=><li key={period}>{periodTitle[period]} · {usage.periods[period]?.questions??0} questions
       / {showLimit(usage.effective[`questions_${period}`])} · {usage.periods[period]?.conversations??0} conversations
       / {showLimit(usage.effective[`conversations_${period}`])}</li>)}</ul>
  </details>;
}
