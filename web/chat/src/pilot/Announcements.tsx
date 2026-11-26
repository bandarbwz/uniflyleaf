import {useCallback, useEffect, useId, useRef, useState, type FormEvent} from "react";
import {Archive, CalendarClock, ChevronDown, CircleCheck, CirclePlus, Clock3, FileText, History, Megaphone, Search, X} from "lucide-react";
import {AdminDateTimeField} from "./AcademicCatalogControls";
import {KnowledgeDrawer, KnowledgeSelect, useKnowledgeSplit} from "./KnowledgeBaseControls";

type Request = <T>(path:string, body?:unknown) => Promise<T>;
type LoadPoster = (path:string) => Promise<{url:string;type:string}>;
type DraftInput = {
  title:FormDataEntryValue|null;body:FormDataEntryValue|null;poster_text:string;poster_verified:boolean;
  targets:string[];remove_poster:boolean;revision:number|null;from_version:number|null;file:File|null;
};
type Content = {
  document_id:string; title:string; body:string; poster_text:string;
  poster_verified:boolean; targets:string[]; has_poster:boolean; legacy:boolean;
};
type Draft = Content & {revision:number;updated_at:string};
type Version = Content & {
  version:number;status:string;published_at:string;effective_at:string;
  expires_at:string|null;notify:boolean;
};
type Audience = {id:string;kind:string;name:string;parent_id:string|null};
type Feed = {
  drafts:Draft[];versions:Version[];audiences:Audience[];
  permissions:{write:boolean;publish:boolean;withdraw:boolean};
  audit:{document_id:string;version:number|null;action:string;occurred_at:string;detail:Record<string,unknown>}[];
};
type Selection = {id:string;version:number};
const fmt = new Intl.DateTimeFormat("en-MY", {
  dateStyle:"medium",timeStyle:"short",timeZone:"Asia/Kuala_Lumpur"
});
const time = (value:string) => fmt.format(new Date(value)) + " MYT";
const statuses:Record<string,string> = {
  draft:"Draft", published:"Published", scheduled:"Scheduled", expired:"Expired",
  withdrawn:"Withdrawn", superseded:"Superseded", schedule_cancelled:"Schedule cancelled"
};
const statusOptions = [{value:"all",label:"All statuses"},
  ...Object.entries(statuses).map(([value,label])=>({value,label}))];
const countCards = [
  {status:"draft", Icon:FileText}, {status:"published", Icon:CircleCheck},
  {status:"scheduled", Icon:CalendarClock}, {status:"expired", Icon:Clock3},
  {status:"withdrawn", Icon:Archive}
];
const emptyDraft:Draft = {
  document_id:"", revision:0, title:"", body:"", poster_text:"", poster_verified:false,
  targets:[], has_poster:false, legacy:false, updated_at:""
};

function Poster({path,load,title}:{path:string;load:LoadPoster;title:string}){
  const [image,setImage]=useState<string|null>(null);
  const [failed,setFailed]=useState(false);
  useEffect(()=>{
    let live=true;
    let url:string|undefined;
    setImage(null);setFailed(false);
    load(path).then(file=>{
      url=file.url;
      if(live)setImage(url);else URL.revokeObjectURL(url);
    }).catch(()=>{if(live)setFailed(true)});
    return ()=>{live=false;if(url)URL.revokeObjectURL(url)};
  },[path,load]);
  if(failed)return <p role="status">The private poster is unavailable.</p>;
  return image
    ? <figure className="pilot-poster"><img src={image} alt={"Poster for "+title}/>
        <a href={image} target="_blank" rel="noreferrer">Open full-size poster</a>
      </figure>
    : <p role="status">Loading poster…</p>;
}

async function encodePoster(file:File){
  if(!["image/png","image/jpeg"].includes(file.type) || file.size>2*1024*1024)
    throw new Error("Choose a PNG or JPEG of at most 2 MB.");
  const buffer=new Uint8Array(await file.arrayBuffer());
  let binary="";
  for(let offset=0;offset<buffer.length;offset+=8192){
    binary+=String.fromCharCode(...buffer.subarray(offset,offset+8192));
  }
  return {mime:file.type,original:btoa(binary)};
}

function DraftEditor({draft,audiences,onSave,onClose,busy,onChange}:{
  draft:Draft;audiences:Audience[];onSave:(result:DraftInput)=>void;onClose:()=>void;busy:boolean;onChange:()=>void;
}){
  const [file,setFile]=useState<File|null>(null);
  const [preview,setPreview]=useState<string|null>(null);
  const [remove,setRemove]=useState(false);
  const [verified,setVerified]=useState(draft.poster_verified);
  const [targets,setTargets]=useState(draft.targets);
  useEffect(()=>{
    if(!file){setPreview(null);return;}
    const url=URL.createObjectURL(file);
    setPreview(url);
    return ()=>URL.revokeObjectURL(url);
  },[file]);
  return <form className="kb-draft-form" onChange={onChange} onSubmit={event=>{
    event.preventDefault();
    const form=new FormData(event.currentTarget);
    onSave({title:form.get("title"),body:form.get("body"),
      poster_text:remove?"":String(form.get("poster_text")||""),poster_verified:verified&&!remove,
      targets,remove_poster:remove,revision:draft.document_id?draft.revision:null,
      from_version:null,file});
  }}>
    <fieldset className="kb-draft-fields" disabled={busy}>
    <label className="qa-field"><span>Title</span><input className="qa-input" data-kb-initial name="title" required maxLength={120} defaultValue={draft.title}/></label>
    <label className="qa-field"><span>Announcement text</span><textarea className="qa-input" name="body" rows={4} maxLength={4800} defaultValue={draft.body}/></label>
    <label className="qa-field"><span>Poster (PNG or JPEG)</span><input className="qa-input" type="file" accept="image/png,image/jpeg" onChange={event=>{
      const next=event.currentTarget.files?.[0]||null;
      setFile(next);setRemove(false);setVerified(false);
    }}/></label>
    {preview&&<figure className="pilot-poster"><img src={preview} alt="New poster preview"/></figure>}
    {draft.has_poster&&!file&&<label className="pilot-check">
      <input type="checkbox" checked={remove} onChange={event=>{setRemove(event.target.checked);setVerified(false)}}/>
      Remove attached poster
    </label>}
    <label className="qa-field"><span>Poster transcript</span><textarea className="qa-input" name="poster_text" rows={3} maxLength={4800}
      disabled={remove||(!file&&!draft.has_poster)} defaultValue={draft.poster_text}/></label>
    <label className="pilot-check"><input type="checkbox" checked={verified}
      disabled={remove||(!file&&!draft.has_poster)} onChange={event=>setVerified(event.target.checked)}/>
      I checked the transcript against the poster
    </label>
    <fieldset className="pilot-announcement-audience">
      <legend>Academic audience</legend>
      <button type="button" className="admin-pill qa-choice" aria-pressed={!targets.length}
        onClick={()=>{if(targets.length){onChange();setTargets([]);}}}>University-wide</button>
      {audiences.map(item=><label className="pilot-check" key={item.id}>
        <input type="checkbox" checked={targets.includes(item.id)} onChange={event=>setTargets(previous=>
          event.target.checked?[...previous,item.id]:previous.filter(id=>id!==item.id))}/>
        {item.name} ({item.kind}){item.parent_id&&audiences.find(parent=>parent.id===item.parent_id)
          ? " · "+audiences.find(parent=>parent.id===item.parent_id)?.name : ""}
      </label>)}
      {targets.filter(id=>!audiences.some(item=>item.id===id)).map(id=><label className="pilot-check" key={id}>
        <input type="checkbox" checked onChange={()=>setTargets(previous=>previous.filter(target=>target!==id))}/>
        Inactive audience
      </label>)}
    </fieldset>
    </fieldset>
    <div className="kb-draft-actions">
      <button type="button" className="admin-pill qa-choice" onClick={onClose} disabled={busy}>Cancel</button>
      <button className="qa-apply" disabled={busy}>Save draft</button>
    </div>
  </form>;
}

function PublishForm({draft,revision,busy,onPublish,onChange}:{
  draft:Draft;revision:boolean;busy:boolean;onPublish:(data:unknown)=>void;onChange:()=>void;
}){
  function publish(event:FormEvent<HTMLFormElement>){
    event.preventDefault();
    if(!event.currentTarget.reportValidity())return;
    const data=new FormData(event.currentTarget);
    const effective=data.get("effective");
    const expires=data.get("expires");
    onPublish({revision:draft.revision,effective_at:effective?effective+"+08:00":null,
      expires_at:expires?expires+"+08:00":null,notify:data.has("notify")});
  }
  return <form className="an-publish" onSubmit={publish}>
    <AdminDateTimeField label="Effective date and time (MYT)" name="effective" disabled={busy} onChange={onChange}/>
    <p>Leave the effective date empty to publish now.</p>
    <AdminDateTimeField label="Expiry date and time (MYT)" name="expires" disabled={busy} onChange={onChange}/>
    {revision&&<label className="pilot-check"><input type="checkbox" name="notify" disabled={busy} onChange={onChange}/>Notify Students Again</label>}
    <button className="qa-apply" disabled={busy||(!draft.body&&!draft.has_poster)}>Publish or schedule</button>
  </form>;
}

type Panel = {mode:"new"|"edit"|"details"; selection:Selection|null; editor:Draft|null; cycle:number};
type MutationResult = {message:string; reveal?:Selection};

export function AdminAnnouncements({request,poster,leaveGuard}:{request:Request;poster:LoadPoster;
  leaveGuard?:{current:(()=>boolean)|null}}){
  const [feed,setFeed]=useState<Feed|null>(null);
  const [panel,setPanel]=useState<Panel>({mode:"new",selection:null,editor:null,cycle:0});
  const [opened,setOpened]=useState(false);
  const [filter,setFilter]=useState("all"),[search,setSearch]=useState("");
  const [busy,setBusy]=useState(false),[error,setError]=useState(""),[note,setNote]=useState("");
  const [historyOpen,setHistoryOpen]=useState(false);
  const dirty=useRef(false), pending=useRef(false);
  const loadEpoch=useRef(0), searchBox=useRef<HTMLInputElement>(null);
  const panelId=useId(), historyId=useId(), searchId=useId();
  const split=useKnowledgeSplit();
  const open=opened&&!!feed;
  const refresh=useCallback(async()=>{
    const epoch=++loadEpoch.current;
    const result=await request<Feed>("");
    if(epoch===loadEpoch.current)setFeed(result);
  },[request]);
  useEffect(()=>{
    void refresh().catch(err=>setError(err.message));
    return ()=>{loadEpoch.current++;};
  },[refresh]);

  function canLeave(){
    return !pending.current&&(!dirty.current||window.confirm("Discard unsaved changes to this announcement?"));
  }
  const markDirty=()=>{dirty.current=true;};
  useEffect(()=>{
    if(!open)return;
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
  },[open,leaveGuard]);

  function closePanel(){
    if(!canLeave())return;
    dirty.current=false;setOpened(false);setError("");
  }
  function showPanel(mode:Panel["mode"], selection:Selection|null, editor:Draft|null=null){
    if(open&&mode===panel.mode&&selection?.id===panel.selection?.id&&selection?.version===panel.selection?.version)return;
    if(!canLeave())return;
    dirty.current=false;setError("");setNote("");
    setPanel(prev=>({mode,selection,editor,cycle:prev.cycle+1}));setOpened(true);
  }

  async function run(action:()=>Promise<MutationResult>){
    if(pending.current)return;
    pending.current=true;setBusy(true);setError("");setNote("");
    try{
      const result=await action();
      let refreshFailed=false;
      try{await refresh();}
      catch{refreshFailed=true;}
      if(result.reveal){
        dirty.current=false;
        const selection=result.reveal;
        setPanel(prev=>({mode:"details",selection,editor:null,cycle:prev.cycle+1}));setOpened(true);
      }
      setNote(result.message);
      if(refreshFailed)setError("The action completed, but announcements could not refresh. Reload the page to see the latest state.");
    }catch(err){setError((err as Error).message);}
    finally{pending.current=false;setBusy(false);}
  }

  const {selection,editor}=panel;
  const draft=feed?.drafts.find(row=>row.document_id===selection?.id);
  const version=feed?.versions.find(row=>row.document_id===selection?.id&&row.version===selection?.version);
  const selected=selection?.version===0?draft:version;
  const selectedVersion=version?.version??0;
  const rows=feed?[
    ...feed.drafts.map(row=>({...row,version:0,status:"draft",date:row.updated_at})),
    ...feed.versions.map(row=>({...row,date:row.effective_at}))
  ]:[];
  const filtered=rows.filter(row=>(filter==="all"||filter===row.status)
    && (row.title+" "+row.body).toLowerCase().includes(search.trim().toLowerCase()));
  function openRevision(row:Content,from:number){
    const working=feed?.drafts.find(item=>item.document_id===row.document_id&&!item.legacy);
    if(working){showPanel("edit",{id:working.document_id,version:0},working);return;}
    showPanel("edit",{id:row.document_id,version:from},{...row,revision:0,updated_at:""});
  }
  const newAction=()=> <button type="button" className="qa-apply an-new" aria-haspopup="dialog"
    aria-controls={panelId} aria-expanded={open&&panel.mode==="new"} disabled={busy}
    onClick={()=>showPanel("new",null,emptyDraft)}><CirclePlus aria-hidden="true"/>New announcement</button>;
  const messages=<>
    {error&&<p className="kb-notice" role="alert">{error}</p>}
    {note&&<p className="kb-notice" role="status">{note}</p>}
  </>;
  const panelTitle=panel.mode==="new"?"New announcement":panel.mode==="edit"?"Edit announcement":"Announcement details";
  return <section aria-label="University announcements" className="qa-design kb-design an-design"
    data-admin-controls="" data-kb-design="" data-kb-layout="" data-panel-open={open}>
    {!feed&&<div className="admin-glass an-loading">
      {messages}
      {!error?<p role="status">Loading announcements…</p>:
        <button type="button" className="admin-pill qa-choice" disabled={busy} onClick={async()=>{
          setError("");setBusy(true);
          try{await refresh();}catch(cause){setError((cause as Error).message);}
          finally{setBusy(false);}
        }}>Retry</button>}
    </div>}
    {feed&&<div className="kb-layout">
      <div className="kb-main-column">
        <div className="admin-glass an-tools" aria-label="Announcement filters" role="group">
          <div className="qa-field">
            <label htmlFor={searchId}>Search announcements</label>
            <div className="qa-input an-search"><Search aria-hidden="true"/>
              <input ref={searchBox} id={searchId} type="search" value={search}
                placeholder="Search by title or text" onChange={event=>setSearch(event.target.value)}/>
              {search&&<button className="qa-clear" type="button" aria-label="Clear search"
                onClick={()=>{setSearch("");searchBox.current?.focus();}}><X aria-hidden="true"/></button>}
            </div>
          </div>
          <KnowledgeSelect label="Status" options={statusOptions} value={filter} change={setFilter}
            icon={<CircleCheck aria-hidden="true"/>}/>
          {feed.permissions.write&&newAction()}
        </div>

        <section className="an-stats" aria-label="Announcement counts">
          {countCards.map(({status,Icon})=><article key={status} className="admin-glass an-count" data-state={status}>
            <span className="an-count-icon"><Icon aria-hidden="true"/></span>
            <span>{statuses[status]}</span><strong>{rows.filter(row=>row.status===status).length}</strong>
          </article>)}
        </section>

        <section className="admin-glass an-catalogue" aria-label="Announcement records">
          {!open&&messages}
          <div className="kb-table-scroll" tabIndex={filtered.length?0:undefined} role="region" aria-label="Announcements table">
            <table className="kb-table an-table">
              <thead><tr><th scope="col">Announcement</th><th scope="col">Status</th><th scope="col">Effective or updated</th></tr></thead>
              <tbody>{filtered.map(row=>{
                const active=open&&selection?.id===row.document_id&&selection?.version===row.version;
                return <tr key={row.document_id+":"+row.version} data-selected={active}>
                  <td><button type="button" className="kb-source-link" aria-haspopup="dialog" aria-controls={panelId}
                    aria-expanded={active} disabled={busy}
                    onClick={()=>showPanel("details",{id:row.document_id,version:row.version})}>
                    <Megaphone aria-hidden="true"/><span>{row.title}</span>
                  </button><small>{row.version?"Version "+row.version:"Working draft"}</small></td>
                  <td><span className="kb-status" data-state={row.status}>{statuses[row.status]}</span></td>
                  <td><time dateTime={row.date}>{time(row.date)}</time></td>
                </tr>;
              })}</tbody>
            </table>
          </div>
          {!filtered.length&&<div className="an-empty">
            <span className="an-empty-icon"><Megaphone aria-hidden="true"/></span>
            <h2>{rows.length?"No announcements match these filters.":"No announcements yet."}</h2>
            <p>{rows.length?"Change the search or status to see other announcements.":
              feed.permissions.write?"Create your first announcement to keep students informed.":"Announcements will appear here when available."}</p>
            {!rows.length&&feed.permissions.write&&newAction()}
          </div>}

          <div className="an-history">
            <button type="button" className="admin-pill qa-choice an-history-toggle" aria-controls={historyId}
              aria-expanded={historyOpen} onClick={()=>setHistoryOpen(value=>!value)}>
              <History aria-hidden="true"/><span>Publication history</span><ChevronDown aria-hidden="true"/>
            </button>
            <div className="an-history-content" id={historyId} data-open={historyOpen} aria-hidden={!historyOpen} inert={!historyOpen}>
              <div className="an-history-inner">
                {!feed.audit.length?<p className="kb-notice">No announcement activity yet.</p>:
                  <div className="kb-table-scroll" tabIndex={0} role="region" aria-label="Publication history records">
                    <table className="kb-table an-history-table">
                      <thead><tr>{["Announcement","Action","Version","Recorded"].map(label=><th scope="col" key={label}>{label}</th>)}</tr></thead>
                      <tbody>{feed.audit.map((entry,index)=><tr key={entry.document_id+entry.occurred_at+index}>
                        <td>{rows.find(row=>row.document_id===entry.document_id&&
                          (entry.version===null||row.version===entry.version))?.title||"Announcement"}</td>
                        <td>{entry.action.replace(/^announcement_/,"").replaceAll("_"," ")}</td>
                        <td>{entry.version!==null?"v"+entry.version:"—"}</td>
                        <td><time dateTime={entry.occurred_at}>{time(entry.occurred_at)}</time></td>
                      </tr>)}</tbody>
                    </table>
                  </div>}
              </div>
            </div>
          </div>
        </section>
      </div>
      <div className="kb-side-slot">
        <KnowledgeDrawer kind={panel.mode==="details"?"source":panel.mode} open={open} split={split} id={panelId}
          title={panelTitle} description={panel.mode==="new"?"Create a draft for your university.":undefined}
          locked={busy} close={closePanel}>
          {open&&messages}
          {editor&&feed.permissions.write&&panel.mode!=="details"
            ?<DraftEditor key={panel.cycle} draft={editor} audiences={feed.audiences}
              onClose={closePanel} onChange={markDirty} busy={busy} onSave={value=>void run(async()=>{
                const {file,...data}=value;
                if(editor.document_id&&editor.revision===0)data.from_version=selection?.version??0;
                const saved=await request<{id:string}>(editor.document_id?"/"+editor.document_id:"",{
                  ...data,...(file?{file:await encodePoster(file)}:{})
                });
                return {message:"Draft saved.",reveal:{id:saved.id,version:0}};
              })}/>
            :panel.mode==="details"&&selected&&<div className="an-details">
              <h3>{selected.title}</h3>
              {selected.body&&<p className="pilot-announcement-text">{selected.body}</p>}
              <p>{selected.targets.length?selected.targets.map(id=>feed.audiences.find(item=>item.id===id)?.name||"Inactive audience").join(", "):"University-wide"}</p>
              {selected.has_poster&&<Poster key={selected.document_id+":"+selectedVersion+":"+draft?.revision}
                path={"/"+selected.document_id+"/"+selectedVersion+"/poster"} load={poster} title={selected.title}/>}
              {selected.poster_text&&<p className="pilot-announcement-text">
                {selected.poster_verified?"Verified poster text":"Unverified poster transcript"}{" · "}{selected.poster_text}
              </p>}
              {selected.has_poster&&!selected.poster_verified&&<p>Poster text is pending verification. Only written announcement text is searchable.</p>}
              {version&&<>
                <p>Published {time(version.published_at)} · Effective {time(version.effective_at)}</p>
                {version.expires_at&&<p>Expires {time(version.expires_at)}</p>}
                {version.notify&&<p>Notify Students Again enabled for this version.</p>}
              </>}
              {feed.permissions.write&&<button type="button" className="admin-pill qa-choice" disabled={busy} onClick={()=>{
                if(selection?.version===0&&draft&&!draft.legacy)showPanel("edit",selection,draft);
                else openRevision(selected,selectedVersion);
              }}>{selection?.version===0?"Edit draft":"Create new version"}</button>}
              {selection?.version===0&&draft&&!draft.legacy&&feed.permissions.publish&&<PublishForm
                key={panel.cycle+":"+draft.revision} draft={draft} busy={busy} onChange={markDirty}
                revision={feed.versions.some(row=>row.document_id===draft.document_id)} onPublish={body=>void run(async()=>{
                  const result=await request<{version:number}>("/"+draft.document_id+"/publish",body);
                  return {message:"Publication saved.",reveal:{id:draft.document_id,version:result.version}};
                })}/>}
              {version&&((version.status==="published"&&feed.permissions.withdraw)
                ||(version.status==="scheduled"&&feed.permissions.publish))&&<button type="button" className="admin-pill qa-choice"
                disabled={busy} onClick={()=>{
                  const scheduled=version.status==="scheduled";
                  if(!window.confirm(scheduled?"Cancel this scheduled publication?":"Withdraw this announcement?"))return;
                  void run(async()=>{
                    await request("/"+version.document_id+(scheduled?"/cancel-schedule":"/withdraw"),{version:version.version});
                    return {message:scheduled?"Schedule cancelled.":"Announcement withdrawn."};
                  });
                }}>{version.status==="scheduled"?"Cancel scheduled publication":"Withdraw"}</button>}
            </div>}
        </KnowledgeDrawer>
      </div>
    </div>}
  </section>;
}

export function StudentAnnouncements({request,poster}:{request:Request;poster:LoadPoster}){
  const [versions,setVersions]=useState<Version[]>([]);
  const [selected,setSelected]=useState<Selection|null>(null);
  const [busy,setBusy]=useState(false);
  const detailsId=useId();
  const [error,setError]=useState("");
  const read=useRef(0);
  const refresh=useCallback(async()=>{
    const query=++read.current;
    try{
      const result=await request<{versions:Version[]}>("");
      if(query===read.current){setVersions(result.versions);setError("");}
    }catch(err){
      if(query===read.current){setVersions([]);setError((err as Error).message);}
    }
  },[request]);
  useEffect(()=>{
    void refresh();
    const timer=window.setInterval(()=>{if(!document.hidden)void refresh()},30000);
    window.addEventListener("focus",refresh);
    return ()=>{read.current++;window.clearInterval(timer);window.removeEventListener("focus",refresh)};
  },[refresh]);
  const current=versions.find(row=>row.document_id===selected?.id&&row.version===selected.version);
  async function dismiss(row:Version){
    setBusy(true);
    try{
      await request("/"+row.document_id+"/dismiss",{version:row.version});
      setVersions(previous=>previous.filter(item=>item.document_id!==row.document_id));
      await refresh();
    }
    catch(err){setError((err as Error).message)}
    finally{setBusy(false)}
  }
  if(!versions.length&&!error)return null;
  return <section className="pilot-student-announcements" aria-label="University announcements">
    {error&&<p className="student-announcement-error" role="alert">{error}</p>}
    <div className="student-announcement-list">
      {versions.map((row,index)=>{
        const expanded=current===row;
        const bodyId=detailsId+"-"+index;
        return <article className="student-announcement-card" key={row.document_id+":"+row.version}>
          <span className="student-announcement-icon" aria-hidden="true"><Megaphone/></span>
          <div className="student-announcement-content">
            <h3>{row.title}</h3>
            {row.body&&<p className={"pilot-announcement-text"+(expanded?"":" student-announcement-summary")}>{row.body}</p>}
            <div className="student-announcement-actions">
              <button className="student-announcement-more" aria-expanded={expanded} aria-controls={bodyId}
                onClick={()=>setSelected(expanded?null:{id:row.document_id,version:row.version})}>
                {expanded?"Close details":"More information"}
              </button>
              <button className="student-announcement-ignore" disabled={busy} onClick={()=>void dismiss(row)}>Ignore</button>
            </div>
            <section id={bodyId} hidden={!expanded} aria-label="Announcement details" className="student-announcement-details">
              {expanded&&<>
                {row.has_poster&&<Poster path={"/"+row.document_id+"/"+row.version+"/poster"} load={poster} title={row.title}/>}
                {row.poster_verified&&<p className="pilot-announcement-text">{row.poster_text}</p>}
                <p>Effective {time(row.effective_at)}{row.expires_at?" · Expires "+time(row.expires_at):""}</p>
              </>}
            </section>
          </div>
        </article>;
      })}
    </div>
  </section>;
}
