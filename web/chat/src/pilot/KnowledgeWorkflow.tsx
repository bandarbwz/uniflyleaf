import {useEffect, useState, type FormEvent} from "react";
import {Layers} from "lucide-react";
import {AdminDateTimeField} from "./AcademicCatalogControls";
import {KnowledgeSelect} from "./KnowledgeBaseControls";
import type {Detail, Request, Source} from "./KnowledgeBase";

type Audit = {action: string; actor: string; at: string; version?: number; detail: {reason?: string; allow_download?: boolean}};
const scopeKinds = {faculty:"Faculty", programme:"Programme", intake:"Intake"} as const;
type ScopeWarning = {state:"university_wide"} | {state:"protected";known_scoped?:boolean} |
  {state:"named";labels:{kind:keyof typeof scopeKinds;name:string}[]};
type Conflict = {type: string; source_claim:string; proposed_claim:string; can_supersede:boolean;
  academic_scope?:ScopeWarning; student_audience?:string; effective_at?:string|null; expires_at?:string|null; proposed_page: number; proposed_text: string; source_title: string;
  source_version: number; source_page: number; source_text: string};
type Plan = {state?: "preparing"; fingerprint?: string; conflicts?: Conflict[]; validation_error?: string; history: Audit[]};
export type Permissions = Partial<Record<"knowledge_write"|"knowledge_submit"|"knowledge_review"|"knowledge_publish"|
  "knowledge_withdraw"|"knowledge_override"|"knowledge_download", boolean>>;
const dateOptions = {dateStyle:"medium",timeStyle:"short",timeZone:"Asia/Kuala_Lumpur"} as const;
const date = (value?: string | null) => value ? new Date(value).toLocaleString("en-MY", dateOptions) : "—";
const errorText = (cause: unknown) => cause instanceof Error ? cause.message : "The action could not be completed.";

function AcademicWarningScope({scope}: {scope?:ScopeWarning}) {
  const description = scope?.state==="university_wide" ? "Entire university" :
    scope?.state==="named" ? scope.labels.map(item=>scopeKinds[item.kind]+" · "+item.name).join(" / ") :
    scope?.state==="protected"&&scope.known_scoped ? "Scoped source · labels unavailable" :
    "Scope labels unavailable";
  return <p>Academic scope · {description}</p>;
}

function AuditHistory({entries}: {entries: Audit[]}) {
  if (!entries.length) return null;
  return <details className="pilot-knowledge-history"><summary>Audit history</summary>
    <ul>{entries.map((entry,index)=><li key={index}><strong>{entry.action.replaceAll("_"," ")}</strong>
      {entry.version && <> · v{entry.version}</>} · {date(entry.at)} · <code>{entry.actor}</code>
      {entry.detail.reason && <p>{entry.detail.reason}</p>}
      {typeof entry.detail.allow_download === "boolean" && <p>{entry.detail.allow_download ? "Download allowed" : "Download disabled"}</p>}
    </li>)}</ul>
  </details>;
}

export function KnowledgeWorkflow({detail, path, permissions, sources, request, changed, open, officialControls=false}: {
  detail: Detail; path: string; permissions: Permissions; sources: Source[]; request: Request;
  changed: () => void; open: (path: string) => void; officialControls?:boolean;
}) {
  const [replacements,setReplacements]=useState<Record<string,string>>({});
  const [plan,setPlan] = useState<Plan | null>(null);
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState("");
  const [returning,setReturning] = useState(false);
  const [withdrawing,setWithdrawing] = useState(false);
  const [reviewNote,setReviewNote] = useState("");
  const [choice,setChoice] = useState("");
  const isVersion = !!detail.managed;
  const versionRows = isVersion ? sources.filter(source => source.managed && source.id === detail.source_id) : [];
  const versions = versionRows.map(source=>({value:"/sources/"+source.id+"/"+source.version,
    label:"Version "+source.version+" · "+source.status+(source.active?" · active":"")}));
  const chooseVersion = (next:string) => {setChoice(next);open(next);};
  const secondary=officialControls?"admin-pill kb-action":"pilot-control";
  const primary=officialControls?"qa-apply kb-action":"pilot-primary";

  useEffect(()=>{
    if (isVersion || !["in_review","approved"].includes(detail.status)) return;
    setReplacements({});
    let active=true;
    let timer:ReturnType<typeof setTimeout>|undefined;
    const deadline=Date.now()+5*60*1000;
    function load(){
      request<Plan>(path+"/review").then(value=>{
        if(!active)return;
        setPlan(value);
        if(value.state==="preparing"){
          if(Date.now()<deadline)timer=setTimeout(load,3000);
          else setError("The review is taking longer than expected. Reopen the source to check again.");
        }
      },cause=>{if(active)setError(errorText(cause));});
    }
    load();
    return ()=>{active=false;if(timer)clearTimeout(timer);};
  },[isVersion,detail.status,path,request]);

  async function mutate(action: string, payload: unknown, next?: (response: {id: string;version?: number}) => void) {
    if(busy)return;
    setBusy(true);setError("");
    try {
      const result=await request<{id:string;version?:number}>(path+"/"+action,payload);
      if(next)next(result);
      changed();
    } catch(cause) {setError(errorText(cause));}
    finally {setBusy(false);}
  }
  const transition = (action: string, note: string | null = null) => void mutate("transition",
    {action,reason:note,revision:detail.revision});
  function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if(officialControls&&!event.currentTarget.reportValidity())return;
    const data = new FormData(event.currentTarget);
    void mutate("publish",{revision:detail.revision,fingerprint:plan?.fingerprint, effective:data.get("effective"),
      expires:data.get("expires"),override_reason:reviewNote,
      ...(data.get("allow_original")==="on"?{allow_original:true}:{}),
      ...(Object.keys(replacements).length?{replacements:Object.entries(replacements).map(([previous,replacement])=>({previous,replacement}))}:{}),confirm:data.get("confirm")==="on"},
      result=>open("/sources/"+result.id+"/"+result.version));
  }

  if(!isVersion && detail.status!=="draft" && detail.status!=="in_review" && detail.status!=="approved")return null;
  return <section className="pilot-knowledge-workflow" aria-label={isVersion?"Version workflow":"Review workflow"}>
    <h3>{isVersion?"Version management":"Review and publication"}</h3>
    {error&&<p className="pilot-notice" role="alert">{error}</p>}
    {plan?.state==="preparing"&&!error&&<p className="pilot-notice" role="status">
      Checking the published sources for conflicts. You can keep this page open while the review runs.
    </p>}
    {isVersion ? <>
      <dl className="pilot-knowledge-facts">
        <div><dt>Version</dt><dd>{detail.version}</dd></div>
        <div><dt>Current active</dt><dd>{detail.active?"Yes":"No"}</dd></div>
        <div><dt>Published (MYT)</dt><dd>{date(detail.published_at)}</dd></div>
        <div><dt>Effective (MYT)</dt><dd>{date(detail.effective_at)}</dd></div>
        <div><dt>Expiry (MYT)</dt><dd>{date(detail.expires_at)}</dd></div>
        <div><dt>Withdrawn (MYT)</dt><dd>{date(detail.withdrawn_at)}</dd></div>
        <div><dt>Author / last editor</dt><dd>{detail.created_by || "Unavailable"} / {detail.updated_by || "Unavailable"}</dd></div>
      </dl>
      {versions.length>0&&(officialControls
        ? <KnowledgeSelect label="Version history" value={choice||path} options={versions} change={chooseVersion}
            icon={<Layers aria-hidden="true"/>}/>
        : <label className="pilot-version-selector">Version history
            <select value={choice||path} onChange={event=>chooseVersion(event.target.value)}>
              {versions.map(version=><option key={version.value} value={version.value}>{version.label}</option>)}
            </select>
          </label>)}
      {(detail.kind==="pdf"||detail.kind==="image")&&
        <p>Students {detail.allow_download?"can":"cannot"} open the original file from a chat reference.</p>}
      <div className="pilot-row">
        {permissions.knowledge_write&&<button className={secondary} disabled={busy}
          onClick={()=>void mutate("clone",{},result=>open("/"+result.id))}>Create replacement draft</button>}
        {permissions.knowledge_download&&(detail.kind==="pdf"||detail.kind==="image")&&<button className={secondary} disabled={busy}
          onClick={()=>void mutate("download",{allow_download:!detail.allow_download})}>
          {detail.allow_download?"Disable original access":"Allow original access"}</button>}
        {permissions.knowledge_withdraw&&detail.status!=="withdrawn"&&!withdrawing&&
          <button className={secondary} disabled={busy} onClick={()=>setWithdrawing(true)}>Withdraw version</button>}
      </div>
      {withdrawing&&<form className="pilot-event-editor" onSubmit={event=>{event.preventDefault();
        void mutate("withdraw",{confirm:true,reason:reviewNote});}}>
        <label className={officialControls?"qa-field":undefined}>{officialControls?<span>Withdrawal reason</span>:"Withdrawal reason "}
          <textarea className={officialControls?"qa-input":undefined} required maxLength={1000} value={reviewNote} onChange={e=>setReviewNote(e.target.value)}/></label>
        <button className={primary} disabled={busy}>Confirm withdrawal</button>
        <button type="button" className={secondary} onClick={()=>setWithdrawing(false)}>Cancel</button>
      </form>}
      <AuditHistory entries={detail.audit || []}/>
    </> : <>
      {detail.status==="draft"&&permissions.knowledge_submit&&
        <button className={secondary} disabled={busy} onClick={()=>transition("submit")}>Submit for review</button>}
      {detail.status==="in_review"&&permissions.knowledge_review&&
        <button className={secondary} disabled={busy} onClick={()=>transition("approve")}>Approve draft</button>}
      {detail.status!=="draft"&&permissions.knowledge_review&&!returning&&
        <button className={secondary} disabled={busy} onClick={()=>setReturning(true)}>Return for changes</button>}
      {returning&&<form className="pilot-event-editor" onSubmit={event=>{event.preventDefault();transition("return",reviewNote);}}>
        <label className={officialControls?"qa-field":undefined}>{officialControls?<span>Changes required</span>:"Changes required "}
          <textarea className={officialControls?"qa-input":undefined} required maxLength={1000} value={reviewNote} onChange={e=>setReviewNote(e.target.value)}/></label>
        <button className={secondary} disabled={busy}>Return draft</button>
        <button type="button" className={secondary} onClick={()=>setReturning(false)}>Cancel</button>
      </form>}
      {plan?.validation_error&&<p className="pilot-notice">{plan.validation_error}</p>}
      {plan?.conflicts && <section aria-label="Conservative conflict check">
        <h4>Potential conflicts and duplicates</h4>
        {plan.conflicts.length===0&&<p>No matches were flagged by the local comparison.</p>}
        {plan.conflicts.map((flag,index)=><details key={index}>
          <summary>{flag.type.replaceAll("_"," ")} · {flag.source_title} · v{flag.source_version} · page {flag.source_page}</summary>
          <p>Proposed page {flag.proposed_page}</p><blockquote>{flag.proposed_text}</blockquote>
          <p>{flag.source_title} · version {flag.source_version} · page {flag.source_page}</p><blockquote>{flag.source_text}</blockquote>
          <AcademicWarningScope scope={flag.academic_scope}/>
          <p>Audience · {flag.student_audience||"all"}{flag.effective_at&&" · Effective "+date(flag.effective_at)}
            {flag.expires_at&&" · Until "+date(flag.expires_at)}</p>
          {detail.status==="approved"&&permissions.knowledge_override&&flag.can_supersede&&
            <label className="pilot-knowledge-confirm"><input type="checkbox"
              checked={replacements[flag.source_claim]===flag.proposed_claim}
              onChange={event=>setReplacements(current=>{
                const next={...current};
                if(event.target.checked)next[flag.source_claim]=flag.proposed_claim;else delete next[flag.source_claim];
                return next;
              })}/>Replace this exact statement when the new version takes effect</label>}
        </details>)}
      </section>}
      {detail.status==="approved"&&permissions.knowledge_publish&&plan?.fingerprint&&!returning&&
        <form className="pilot-event-editor" onSubmit={publish}>
          <h4>Schedule publication</h4><p>University time zone · Asia/Kuala_Lumpur</p>
          {officialControls? <>
            <AdminDateTimeField label="Effective date and time" name="effective" disabled={busy}/>
            <AdminDateTimeField label="Expiry date and time" name="expires" disabled={busy}/>
          </>:<>
            <label>Effective date and time <input type="datetime-local" name="effective"/></label>
            <label>Expiry date and time <input type="datetime-local" name="expires"/></label>
          </>}
          {!!plan.conflicts?.length&&!permissions.knowledge_override
            ? <p>Resolve flagged passages before publication. Your account cannot override them.</p>
            : <>
              <label className={officialControls?"qa-field":undefined}>{officialControls
                ? <span>{plan.conflicts?.length?"Override reason":"Resolution note (optional)"}</span>
                : plan.conflicts?.length?"Override reason":"Resolution note (optional)"}
                <textarea className={officialControls?"qa-input":undefined} value={reviewNote} onChange={e=>setReviewNote(e.target.value)}
                  required={!!plan.conflicts?.length} maxLength={1000}/></label>
              {(detail.kind==="pdf" || detail.kind==="image")&&permissions.knowledge_download&&
                <label className="pilot-knowledge-confirm"><input type="checkbox" name="allow_original"
                  disabled={busy}/> Let eligible students open the original from chat</label>}
              <label className="pilot-knowledge-confirm"><input type="checkbox" name="confirm" required/> Confirm publication</label>
              <button className={primary} disabled={busy}>Publish version</button>
            </>}
        </form>}
      {plan&&<AuditHistory entries={plan.history}/>}
    </>}
  </section>;
}
