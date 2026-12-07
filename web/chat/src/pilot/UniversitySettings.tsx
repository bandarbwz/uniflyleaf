import {useCallback, useEffect, useId, useRef, useState, type FormEvent} from "react";
import {Building2, ChevronDown, ChevronRight, CreditCard, ListFilter, Search, UserPlus, Users} from "lucide-react";
import {KnowledgeDrawer, KnowledgeSelect, useKnowledgeSplit} from "./KnowledgeBaseControls";

export const universityModules = {
  overview: "Dashboard Overview",
  "questions-analytics": "Questions Analytics",
  knowledge: "Knowledge Base",
  "academic-catalog": "Academic Catalog",
  announcements: "Announcements",
  students: "Students Management",
  branding: "Branding & Theme",
  audit: "Audit History",
  settings: "Settings",
  onboarding: "University Setup",
  usage: "University AI usage",
} as const;

export type AdminModule = keyof typeof universityModules;
import {CommercialDetails, type CommercialSeats, type CreditBalance} from "./UniversityCommercialSummary";

export type AdminAccess = {owner: boolean; permissions: string[]};

const viewGrant: Partial<Record<AdminModule, string>> = {
  overview: "overview_read", "questions-analytics": "analytics_read", knowledge: "knowledge_read",
  "academic-catalog": "academic_read", announcements: "announcement_read", students: "student_read",
  branding: "branding_read", audit: "audit_read",
};

export function allowsModule(access: AdminAccess, module: AdminModule) {
  const permission = viewGrant[module];
  return access.owner || (permission !== undefined && access.permissions.includes(permission));
}

type Permission = {permission: string; module: keyof typeof universityModules; label: string; description: string; dependencies: string[]};
type TeamMember = {
  id: string; email: string | null; name: string | null; role: "owner" | "university_admin";
  status: string; invitation_status: string | null; created_at: string; activated_at: string | null;
  revision: number; permissions: string[];
};
type Invitation = {id: string; email: string; status: string; created_at: string; expires_at: string};
type SettingsData = {
  university: {slug: string; name: string; status: string; timezone: string};
  capacity: {rollout_seat_cap: number; active_students: number; reserved_student_invites: number; available_student_seats: number;
    admin_seat_cap: number; active_admins: number; reserved_admin_invites: number};
  subscription: {contracted_student_seats: number | null; contracted_admin_seats: number | null; status: string | null;
    starts_at?: string | null; ends_at?: string | null; ai_credits?: number | null;
    starts_on?: string | null; ends_on?: string | null; credits?: CreditBalance | null};
  commercial_seats?: CommercialSeats | null;
  registration: {individual: boolean; bulk: boolean; domain: boolean; automatic: boolean; domains: {domain: string; enabled: boolean}[]};
  permission_catalog: Permission[]; members: TeamMember[]; invitations: Invitation[];
};
type SettingsRequest = <T>(path: string, body?: unknown) => Promise<T>;
type Confirmation = {title: string; description: string; action: () => Promise<void>};
type Panel = "invite" | "permissions" | "confirmation";

const date = new Intl.DateTimeFormat("en-MY", {timeZone:"Asia/Kuala_Lumpur",dateStyle:"medium",timeStyle:"short"});
const text = (value: string | null) => value ? value.replaceAll("_"," ").replace(/^./, first=>first.toUpperCase()) : "Not Available";
const time = (value: string | null) => value && Number.isFinite(Date.parse(value)) ? date.format(new Date(value)) : "Not Available";
const yes = (value: boolean) => value ? "Enabled" : "Disabled";

function Facts({rows}: {rows: [string, string | number][]}) {
  return <dl className="uadmin-facts">{rows.map(([label,value])=>
    <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>;
}

function PermissionEditor({member, catalog, save, busy, markDirty}: {
  member: TeamMember; catalog: Permission[]; save: (revision: number, permissions: string[]) => void; busy: boolean;
  markDirty: (value: boolean) => void;
}) {
  const [selected,setSelected]=useState(member.permissions);
  const [preview,setPreview]=useState(false);
  const dirty=selected.length!==member.permissions.length || selected.some(value=>!member.permissions.includes(value));
  const effective=catalog.filter(item=>selected.includes(item.permission)&&item.dependencies.every(dep=>selected.includes(dep)));
  const modules=Object.keys(universityModules) as AdminModule[];
  const missing=catalog.filter(item=>selected.includes(item.permission)&&!effective.includes(item));
  const names=new Map(catalog.map(item=>[item.permission,item.label]));
  function update(next: string[]) {
    setSelected(next);
    markDirty(next.length!==member.permissions.length || next.some(value=>!member.permissions.includes(value)));
  }
  return <div className="uadmin-permissions">
    <p>{member.name ?? member.email ?? "University Admin"} · {text(member.status)}</p>
    {member.status==="suspended"&&<p>These grants apply only after reactivation.</p>}
    {modules.map(module=>{
      const items=catalog.filter(item=>item.module===module);
      return items.length ? <details key={module} open className="uadmin-permission-module">
        <summary><span>{universityModules[module]}</span><small>{items.filter(item=>selected.includes(item.permission)).length} selected</small><ChevronDown aria-hidden="true"/></summary>
        {items.map(item=><label className="uadmin-permission-option" key={item.permission}>
          <input type="checkbox" checked={selected.includes(item.permission)} disabled={busy}
            onChange={event=>update(event.target.checked ? [...selected,item.permission] : selected.filter(value=>value!==item.permission))}/>
          <span>{item.label}<small>{item.description}{item.dependencies.length>0&&
            " Requires "+item.dependencies.map(dep=>names.get(dep)).join(", ")+ "."}</small></span>
        </label>)}
      </details> : null;
    })}
    {missing.length>0&&<p className="uadmin-note" role="status">Select the required grants for {missing.map(item=>item.label).join(", ")} to save.</p>}
    <div className="uadmin-row-actions">
      <button className="qa-apply" disabled={!dirty || busy || !!missing.length} onClick={()=>save(member.revision,selected)}>Save permissions</button>
      <button className="admin-pill qa-choice" disabled={!dirty || busy} onClick={()=>update(member.permissions)}>Discard changes</button>
      <button className="admin-pill qa-choice" aria-expanded={preview} onClick={()=>setPreview(!preview)}>Preview administrator access</button>
      {dirty&&<span role="status">Unsaved changes</span>}
    </div>
    {preview&&<section className="uadmin-permission-preview" aria-label="Administrator access preview">
      <h3>{member.status==="suspended"?"Access after reactivation":"Access with selected permissions"}</h3>
      {effective.length ? <ul>{modules.map(module=>{
        const actions=effective.filter(item=>item.module===module);
        return actions.length ? <li key={module}><strong>{universityModules[module]}</strong> · {actions.map(item=>item.label).join(", ")}</li> : null;
      })}</ul> : <p>Limited access. No administration modules are available.</p>}
    </section>}
  </div>;
}

export function UniversitySettings({request, onChange, leaveGuard, publishedName, adminHref, demo = false}: {
  request: SettingsRequest; onChange: ()=>void; leaveGuard?:{current:(()=>boolean)|null}; publishedName?:string;
  adminHref:(view:AdminModule)=>string; demo?:boolean;
}) {
  const [data,setData]=useState<SettingsData|null>(null);
  const [query,setQuery]=useState("");
  const [status,setStatus]=useState("");
  const [tab,setTab]=useState<"members"|"invitations">("members");
  const [memberId,setMemberId]=useState("");
  const [email,setEmail]=useState("");
  const [code,setCode]=useState("");
  const [notice,setNotice]=useState("");
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const [attempt,setAttempt]=useState(0);
  const [confirmation,setConfirmation]=useState<Confirmation|null>(null);
  const [panel,setPanel]=useState<Panel>("invite");
  const [panelOpen,setPanelOpen]=useState(false);
  const dirty=useRef(false);
  const pending=useRef(false);
  const drawerId=useId(), teamId=useId(), filterId=useId();
  const split=useKnowledgeSplit();

  const canLeave=useCallback(()=>{
    return !pending.current&&(!dirty.current||window.confirm("Discard unsaved changes to these settings?"));
  },[]);
  useEffect(()=>{
    if(!panelOpen)return;
    const currentRoute=location.pathname+location.search;
    function beforeUnload(event:BeforeUnloadEvent){
      if(dirty.current||pending.current){event.preventDefault();event.returnValue="";}
    }
    function onHistory(event:PopStateEvent){
      if(location.pathname+location.search===currentRoute||canLeave())return;
      event.stopImmediatePropagation();
      history.pushState(null,"",currentRoute);
    }
    if(leaveGuard)leaveGuard.current=canLeave;
    window.addEventListener("beforeunload",beforeUnload);
    window.addEventListener("popstate",onHistory,true);
    return ()=>{
      if(leaveGuard?.current===canLeave)leaveGuard.current=null;
      window.removeEventListener("beforeunload",beforeUnload);
      window.removeEventListener("popstate",onHistory,true);
    };
  },[panelOpen,leaveGuard,canLeave]);

  useEffect(()=>{
    let current=true;
    void request<SettingsData>("").then(result=>{if(current)setData(result);},cause=>{
      if(current)setError(cause instanceof Error?cause.message:"University settings are unavailable.");
    });
    return ()=>{current=false;};
  },[request,attempt]);

  async function run(action: ()=>Promise<void>) {
    if(pending.current)return;
    pending.current=true;
    setBusy(true);setError("");setNotice("");setCode("");
    try{
      await action();
      if(panel==="confirmation")setPanelOpen(false);
      setData(await request<SettingsData>(""));
      onChange();
    }catch(cause){
      if(panel==="confirmation")setPanelOpen(false);
      setError(cause instanceof Error?cause.message:"The team action failed.");
    }finally{pending.current=false;setBusy(false);}
  }

  function openPanel(next: Panel) {
    if(!canLeave())return false;
    dirty.current=false;setError("");setNotice("");setPanel(next);setPanelOpen(true);
    return true;
  }

  function closePanel() {
    if(!canLeave())return;
    dirty.current=false;setPanelOpen(false);
  }

  function refreshTeam() {
    if(!canLeave())return;
    dirty.current=false;setPanelOpen(false);setError("");setMemberId("");setAttempt(value=>value+1);
  }

  function invite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if(!event.currentTarget.reportValidity())return;
    void run(async()=>{
      const result=await request<{local_delivery_code:string}>("/invitations",{email});
      dirty.current=false;setPanelOpen(false);setEmail("");setCode(result.local_delivery_code);setTab("invitations");setStatus("");
      setNotice("Administrator invitation created.");
    });
  }

  function confirmInvitation(invitation: Invitation, action: "resend"|"revoke") {
    if(!openPanel("confirmation"))return;
    setConfirmation({title:action==="resend"?"Resend invitation":"Revoke invitation",
      description:action==="resend"?"A new code replaces the current code. The reserved seat stays the same.":"The current code will become unusable and its seat reservation will be released.",
      action:async()=>{
        const result=await request<{local_delivery_code?:string}>("/invitations/"+invitation.id,{action,confirm:true});
        setCode(result.local_delivery_code ?? "");
        setNotice(action==="resend"?"New invitation code created.":"Invitation revoked.");
      }});
  }

  function confirmMember(member: TeamMember, action: "suspend"|"reactivate"|"revoke") {
    if(!openPanel("confirmation"))return;
    setConfirmation({title:text(action)+" administrator",description:action==="suspend"?
      "This administrator will lose university access and release their occupied seat.":
      action==="reactivate"?"An available administrator seat is required. The saved permissions will apply.":
      "This administrator will lose university access and their delegated permissions will be cleared.",
      action:async()=>{
        await request("/members/"+member.id+"/status",{revision:member.revision,action,confirm:true});
        setNotice(action==="suspend"?"Administrator suspended.":action==="reactivate"?"Administrator reactivated.":"Administrator membership revoked.");
      }});
  }

  if(!data)return <section className="qa-design admin-glass uadmin-surface" data-admin-controls="">{error?<><p role="alert">{error}</p>
    <button className="admin-pill qa-choice" onClick={()=>{setError("");setAttempt(value=>value+1);}}>Retry settings</button></>:
    <p role="status">Loading university settings…</p>}</section>;
  const {university,capacity,subscription,registration}=data;
  const matches=(email: string | null,name?: string | null)=>[email,name].some(value=>value?.toLowerCase().includes(query.trim().toLowerCase()));
  const members=data.members.filter(member=>matches(member.email,member.name)&&(!status||member.status===status));
  const invitations=data.invitations.filter(item=>matches(item.email)&&(!status||item.status===status));
  const member=data.members.find(item=>item.id===memberId&&item.role!=="owner"&&["active","suspended"].includes(item.status));
  const opened=panelOpen&&(panel!=="permissions"||!!member);
  const title=panel==="invite"?"Invite administrator":panel==="permissions"?"Roles & Permissions":confirmation?.title??"Confirm team action";
  const feedback=<>
    {notice&&<p className="uadmin-note" role="status">{notice}</p>}
    {error&&<div className="uadmin-error"><p role="alert">{error}</p>
      <button className="admin-pill qa-choice" disabled={busy} onClick={refreshTeam}>Refresh team</button>
    </div>}
  </>;
  return <div className="qa-design kb-design settings-design uadmin-lower" data-admin-controls="" data-kb-design="" data-kb-layout=""
    data-panel-open={split&&opened}>
    <div className="kb-layout"><div className="kb-main-column">
    <div className="uadmin-setting-top">
      <section className="admin-glass uadmin-surface">
        <h2 className="uadmin-heading"><Building2 aria-hidden="true"/>General University Settings</h2>
        <Facts rows={[...(publishedName&&publishedName!==university.name?[["Published display name",publishedName] as [string,string]]:[]),
          ["Registered university name",university.name],["Tenant identifier",university.slug],
          ["University status",text(university.status)],["Timezone",university.timezone]]}/>
        <a className="admin-pill qa-choice" href={adminHref("branding")}>Manage Branding &amp; Theme<ChevronRight aria-hidden="true"/></a>
      </section>
      <section className="admin-glass uadmin-surface">
        <h2 className="uadmin-heading"><ListFilter aria-hidden="true"/>Registration Settings</h2>
        <Facts rows={[["Individual invitations",yes(registration.individual)],["CSV invitations",yes(registration.bulk)],
          ["Domain registration",yes(registration.domain)],["Approval",registration.automatic?"Automatic for eligible students":"Manual"],
          ["Enabled verified domains",registration.domains.filter(item=>item.enabled).length]]}/>
        <a className="admin-pill qa-choice" href={adminHref("students")}>Manage student registration<ChevronRight aria-hidden="true"/></a>
      </section>
    </div>
    <section className="admin-glass uadmin-surface uadmin-team" aria-labelledby={teamId}>
      <div className="uadmin-heading-row">
        <h2 className="uadmin-heading" id={teamId}><Users aria-hidden="true"/>Team Management</h2>
        <button className="qa-apply uadmin-inline" disabled={busy} aria-haspopup="dialog" aria-controls={drawerId}
          aria-expanded={opened&&panel==="invite"} onClick={()=>{
            if(opened&&panel==="invite")return;
            if(openPanel("invite"))setEmail("");
          }}><UserPlus aria-hidden="true"/>Invite administrator</button>
      </div>
      <div className="uadmin-seat-facts">
        <Facts rows={[["Pilot administrator seats",capacity.admin_seat_cap],["Occupied",capacity.active_admins],
          ["Reserved",capacity.reserved_admin_invites],["Available",Math.max(0,capacity.admin_seat_cap-capacity.active_admins-capacity.reserved_admin_invites)]]}/>
      </div>
      {!opened&&feedback}
      {code&&<div className="uadmin-delivery">
        <label className="qa-field"><span>Local invitation code</span>
          <input className="qa-input" readOnly value={code} onFocus={event=>event.currentTarget.select()}/>
        </label>
        <div className="uadmin-row-actions">
          {demo ? <button className="admin-pill qa-choice" disabled={busy} onClick={()=>void run(async()=>{
            await request("/invitation-preview",{code});setNotice("Demo invitation accepted. No real account or email was changed.");
          })}>Try accepting the demo invitation</button> : <a className="admin-pill qa-choice" href="/pilot/admin/invitation/">Open administrator invitation acceptance</a>}
          <button className="admin-pill qa-choice" onClick={()=>setCode("")}>Hide code</button>
        </div>
      </div>}
      <div className="uadmin-segmented" role="group" aria-label="Team view">
        <button className="admin-pill qa-choice" aria-pressed={tab==="members"} onClick={()=>{setTab("members");setStatus("");}}>Members</button>
        <button className="admin-pill qa-choice" aria-pressed={tab==="invitations"} onClick={()=>{setTab("invitations");setStatus("");}}>Invitations</button>
      </div>
      <div className="uadmin-team-filter" role="group" aria-label="Team filters">
        <div className="qa-field">
          <label htmlFor={filterId}>Search team</label>
          <div className="qa-input kb-search"><Search aria-hidden="true"/><input id={filterId} type="search" value={query}
            placeholder={tab==="members"?"Name or email":"Email address"} onChange={event=>setQuery(event.target.value)}/></div>
        </div>
        <KnowledgeSelect label="Status" value={status} change={setStatus} icon={<ListFilter aria-hidden="true"/>}
          options={[{value:"",label:"All statuses"},...(tab==="members"?["active","suspended","revoked","expired"]:["invited","expired","revoked"])
            .map(value=>({value,label:text(value)}))]}/>
      </div>
      <div className="kb-table-scroll" tabIndex={0} role="region" aria-label={tab==="members"?"University team":"Administrator invitations"}>
        {tab==="members"?<table className="kb-table uadmin-team-table">
          <thead><tr>{["Administrator","Role","Membership","Invitation","Created","Activated","Permissions","Actions"]
            .map(title=><th key={title} scope="col">{title}</th>)}</tr></thead>
          <tbody>{members.map(item=><tr key={item.id}><td><strong>{item.name??"Not Available"}</strong>
            {item.email&&item.email!==item.name&&<small>{item.email}</small>}</td>
            <td>{item.role==="owner"?"University Owner":"University Admin"}</td><td><span className="kb-status" data-state={item.status}>{text(item.status)}</span></td>
            <td>{text(item.invitation_status)}</td><td>{time(item.created_at)}</td><td>{time(item.activated_at)}</td>
            <td>{item.role==="owner"?"Full access":item.permissions.length+" assigned"}</td>
            <td>{item.role!=="owner"&&["active","suspended","expired"].includes(item.status)&&<div className="uadmin-row-actions">
              {item.status!=="expired"&&<button className="admin-pill qa-choice" disabled={busy}
                aria-haspopup="dialog" aria-controls={drawerId} aria-expanded={opened&&panel==="permissions"&&member?.id===item.id}
                onClick={()=>{
                  if(opened&&panel==="permissions"&&member?.id===item.id)return;
                  if(openPanel("permissions"))setMemberId(item.id);
                }}>Edit permissions</button>}
              {item.status==="suspended"?<button className="admin-pill qa-choice" disabled={busy} aria-haspopup="dialog" onClick={()=>confirmMember(item,"reactivate")}>Reactivate</button>:
                item.status==="active"&&<button className="admin-pill qa-choice" disabled={busy} aria-haspopup="dialog" onClick={()=>confirmMember(item,"suspend")}>Suspend</button>}
              <button className="admin-pill qa-choice" disabled={busy} aria-haspopup="dialog" onClick={()=>confirmMember(item,"revoke")}>Revoke access</button>
            </div>}</td></tr>)}</tbody>
        </table>:<table className="kb-table uadmin-invitations-table">
          <thead><tr>{["Email","Status","Created","Expires","Actions"].map(title=><th key={title} scope="col">{title}</th>)}</tr></thead>
          <tbody>{invitations.map(item=><tr key={item.id}><td>{item.email}</td><td><span className="kb-status" data-state={item.status}>{text(item.status)}</span></td>
            <td>{time(item.created_at)}</td><td>{time(item.expires_at)}</td><td>{item.status==="invited"&&<div className="uadmin-row-actions">
              <button className="admin-pill qa-choice" disabled={busy} aria-haspopup="dialog" onClick={()=>confirmInvitation(item,"resend")}>Resend</button>
              <button className="admin-pill qa-choice" disabled={busy} aria-haspopup="dialog" onClick={()=>confirmInvitation(item,"revoke")}>Revoke invitation</button>
            </div>}</td></tr>)}</tbody>
        </table>}
        {(tab==="members"?members:invitations).length===0&&<p className="uadmin-empty">
          {tab==="members"?"No team members match these filters.":"No invitations match these filters."}</p>}
      </div>
    </section>
    <section className="admin-glass uadmin-surface uadmin-subscription">
      <h2 className="uadmin-heading"><CreditCard aria-hidden="true"/>Subscription Information</h2>
      {subscription.status?<CommercialDetails subscription={subscription} seats={data.commercial_seats}/>:
      <Facts rows={[["Contracted student seats",subscription.contracted_student_seats??"Not Configured"],
        ["Contracted administrator seats",subscription.contracted_admin_seats??"Not Configured"],
        ["Pilot student seat limit",capacity.rollout_seat_cap],["Occupied student seats",capacity.active_students],
        ["Reserved student invitations",capacity.reserved_student_invites],["Available student seats",capacity.available_student_seats],
        ["Subscription status",subscription.status??"Not Configured"],
        ["Subscription duration",subscription.starts_at&&subscription.ends_at?time(subscription.starts_at)+" – "+time(subscription.ends_at):"Not Configured"],
        ["University AI credits",subscription.ai_credits??"Not Configured"]]}/> }
    </section>
    </div><div className="kb-side-slot">
      <KnowledgeDrawer kind={panel==="invite"?"new":panel==="permissions"?"edit":"source"} open={opened} split={split} id={drawerId}
        title={title} description={panel==="invite"?"Invite a delegated administrator to this university.":undefined}
        locked={busy} close={closePanel}>
        {opened&&(notice||error)&&<div className="uadmin-drawer-message">{feedback}</div>}
        {panel==="invite"?<form className="uadmin-drawer-form" onSubmit={invite}>
          <label className="qa-field"><span>Administrator email</span>
            <input className="qa-input" data-kb-initial type="email" value={email} required maxLength={254} disabled={busy}
              onChange={event=>{setEmail(event.target.value);dirty.current=!!event.target.value.trim();}}/>
          </label>
          <div className="uadmin-row-actions">
            <button className="admin-pill qa-choice" type="button" disabled={busy} onClick={closePanel}>Cancel</button>
            <button className="qa-apply" type="submit" disabled={busy}>{busy?"Creating invitation…":"Create invitation"}</button>
          </div>
        </form>:panel==="permissions"&&member?
          <PermissionEditor key={member.id+":"+member.revision} member={member} catalog={data.permission_catalog} busy={busy}
            markDirty={value=>{dirty.current=value;}}
            save={(revision,permissions)=>void run(async()=>{
              await request("/members/"+member.id+"/permissions",{revision,permissions});
              dirty.current=false;setNotice("Administrator permissions saved.");
            })}/>
          :panel==="confirmation"&&confirmation?<section className="uadmin-drawer-form" role="group" aria-label={confirmation.title}>
            <p>{confirmation.description}</p>
            <div className="uadmin-row-actions">
              <button className="admin-pill qa-choice" type="button" data-kb-initial disabled={busy} onClick={closePanel}>Cancel</button>
              <button className="qa-apply" type="button" disabled={busy} onClick={()=>void run(confirmation.action)}>Confirm</button>
            </div>
          </section>:null}
      </KnowledgeDrawer>
    </div></div>
  </div>;
}
