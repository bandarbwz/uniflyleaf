import {useEffect, useId, useRef, useState, type FormEvent} from "react";
import {CircleCheck, CirclePlus, Layers, Search, Sparkles, X} from "lucide-react";
import type {Request} from "./KnowledgeBase";
import {KnowledgeDrawer, KnowledgeSelect, useKnowledgeSplit} from "./KnowledgeBaseControls";
import {AcademicDateField} from "./AcademicCatalogControls";

export type Kind = "faculty" | "programme" | "intake";
type Lifecycle = "active" | "inactive" | "archived";
export type AcademicEntry = {
  id: string; kind: Kind; name: string; parent_id: string | null; code: string | null;
  aliases: string[]; status: Lifecycle; starts_on: string | null; ends_on: string | null;
  revision: number; selectable: boolean;
};
type Suggestion = {
  id: string; kind: Kind; name: string; source_id: string; source_version: number; page: number | null;
  supporting_text: string; proposed_parent: string | null; status: "pending" | "approved" | "rejected";
  proposed_edit?: Partial<AcademicEntry> | null;
};
type CatalogSource = {id:string;version:number;title:string;kind:string;status:string};
export type AcademicData = {entries: AcademicEntry[]; suggestions: Suggestion[]; can_manage: boolean;
  can_extract: boolean; sources: CatalogSource[]};
export const academicKinds = {faculty: "Faculty", programme: "Programme", intake: "Intake"} as const;
const states = {active: "Active", inactive: "Inactive", archived: "Archived"} as const;
const kindOptions = Object.entries(academicKinds).map(([value,label])=>({value:value as Kind,label}));
const statusOptions = Object.entries(states).map(([value,label])=>({value:value as Lifecycle,label}));
const searchText = (value: string) => value.normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]+/gu," ").trim();
const errorMessage = (cause: unknown) => cause instanceof Error ? cause.message : "The academic request could not be completed.";
const versionKey = (source:CatalogSource) => source.id+":"+source.version;

type EditorTarget = {entry?:AcademicEntry;suggestion?:Suggestion};
type Fields = {
 kind:Kind;name:string;code:string;parent_id:string;aliases:string;status:Lifecycle;starts_on:string;ends_on:string;
};
function originalFields(entry?:AcademicEntry,suggestion?:Suggestion):Fields{
 const proposed=suggestion?.proposed_edit;
 return {
  kind:entry?.kind||suggestion?.kind||"faculty",
  name:entry?.name||proposed?.name||suggestion?.name||"",
  code:entry?.code||proposed?.code||"",
  parent_id:entry?.parent_id||proposed?.parent_id||"",
  aliases:entry?.aliases.join("\n")||proposed?.aliases?.join("\n")||"",
  status:entry?.status||proposed?.status||"active",
  starts_on:entry?.starts_on||proposed?.starts_on||"",
  ends_on:entry?.ends_on||proposed?.ends_on||"",
 };
}

function EntryEditor({entries,entry,suggestion,save,close,dirty,pending}:{
 entries:AcademicEntry[];entry?:AcademicEntry;suggestion?:Suggestion;
 save:(fields:object,amend:boolean)=>Promise<void>;close:()=>void;dirty:(value:boolean)=>void;pending:(value:boolean)=>void;
}){
 const [initial]=useState(()=>originalFields(entry,suggestion));
 const [fields,setFields]=useState(initial);
 const [busy,setBusy]=useState(false);
 const saving=useRef(false);
 const [error,setError]=useState("");
 const candidate=searchText(fields.name);
 const resembles=candidate.length>=5?entries.filter(item=>item.kind===fields.kind&&item.id!==entry?.id
  &&[item.name,...item.aliases].some(label=>{
   const other=searchText(label);
   return other.length>=5&&(candidate.includes(other)||other.includes(candidate));
  })).slice(0,5):[];
 const parents=entries.filter(item=>item.kind===(fields.kind==="programme"?"faculty":"programme")
  &&(item.selectable||item.id===entry?.parent_id));
 const parentLabel=fields.kind==="programme"?"Parent faculty":"Parent programme";

 function update(changes:Partial<Fields>){
  const next={...fields,...changes};
  setFields(next);
  dirty((Object.keys(initial) as (keyof Fields)[]).some(key=>initial[key]!==next[key]));
 }

 async function submit(event:FormEvent<HTMLFormElement>){
  event.preventDefault();
  if(saving.current)return;
  setError("");
  if(fields.kind!=="faculty"&&!entry&&!parents.some(parent=>parent.id===fields.parent_id)){
   setError("Select the parent.");return;
  }
  if(fields.ends_on&&(!fields.starts_on||fields.ends_on<fields.starts_on)){
   setError("Choose an end date on or after the start date.");return;
  }
  const amend=(event.nativeEvent as SubmitEvent).submitter?.getAttribute("value")==="edit";
  saving.current=true;setBusy(true);pending(true);
  try{
   await save({
    kind:fields.kind,name:fields.name,code:fields.code||null,
    status:entry?.status==="archived"?"archived":fields.status,
    parent_id:entry?entry.parent_id:fields.kind==="faculty"?null:fields.parent_id||null,
    starts_on:fields.starts_on||null,ends_on:fields.ends_on||null,
    aliases:fields.aliases.split("\n").map(value=>value.trim()).filter(Boolean),
   },amend);
  }catch(cause){setError(errorMessage(cause));}
  finally{saving.current=false;pending(false);setBusy(false);}
 }

 return <form className="ac-editor" onSubmit={event=>void submit(event)}>
  <div className="ac-editor-fields">
   {suggestion&&<p className="kb-notice">{suggestion.supporting_text}
    {suggestion.proposed_parent&&" · Suggested parent: "+suggestion.proposed_parent}</p>}
   <KnowledgeSelect label="Entity type" value={fields.kind} options={kindOptions} disabled={!!entry||!!suggestion||busy}
    change={kind=>update({kind,parent_id:""})}/>
   <label className="kb-field">Name
    <input className="qa-input" name="name" required maxLength={160} data-kb-initial="" disabled={busy}
     value={fields.name} onChange={event=>update({name:event.target.value})}/></label>
   {resembles.length>0&&<p className="kb-notice">Review similar names: {resembles.map(item=>item.name).join(", ")}.</p>}
   {fields.kind!=="faculty"&&<KnowledgeSelect key={fields.kind} label={parentLabel} value={fields.parent_id}
    options={[{value:"",label:"Select the parent"},...parents.map(parent=>({value:parent.id,label:parent.name}))]}
    disabled={!!entry||busy} change={parent_id=>update({parent_id})}/>}
   <label className="kb-field">Code (optional)
    <input className="qa-input" name="code" maxLength={40} disabled={busy} value={fields.code}
     onChange={event=>update({code:event.target.value})}/></label>
   <label className="kb-field">Aliases (one per line)
    <textarea className="qa-input" name="aliases" rows={3} disabled={busy} value={fields.aliases}
     onChange={event=>update({aliases:event.target.value})}/></label>
   <KnowledgeSelect label="Lifecycle status" value={fields.status} options={statusOptions} disabled={entry?.status==="archived"||busy}
    change={status=>update({status})}/>
   <div className="ac-dates">
    <AcademicDateField label="Start date (optional)" value={fields.starts_on} disabled={busy}
     change={starts_on=>update({starts_on})}/>
    <AcademicDateField label="End date (optional)" value={fields.ends_on} disabled={busy}
     change={ends_on=>update({ends_on})}/>
   </div>
   {error&&<p className="kb-notice" role="alert">{error}</p>}
  </div>
  <div className="kb-draft-actions">
   <button type="button" className="admin-pill kb-action" disabled={busy} onClick={close}>Cancel</button>
   {suggestion&&<button className="admin-pill kb-action" value="edit" disabled={busy}>Save suggestion edits</button>}
   <button className="qa-apply kb-action" disabled={busy}>{suggestion?"Approve academic entry":"Save academic entry"}</button>
  </div>
 </form>;
}

export function AcademicCatalog({request,leaveGuard}: {request:Request;leaveGuard?:{current:(()=>boolean)|null}}){
 const [data,setData]=useState<AcademicData|null>(null);
 const [error,setError]=useState("");
 const [notice,setNotice]=useState("");
 const [reload,setReload]=useState(0);
 const [term,setTerm]=useState("");
 const [kind,setKind]=useState("");
 const [status,setStatus]=useState("");
 const [editor,setEditor]=useState<EditorTarget>({});
 const [editorOpen,setEditorOpen]=useState(false);
 const [cycle,setCycle]=useState(0);
 const [busy,setBusy]=useState(false);
 const [extracting,setExtracting]=useState(false);
 const [sourceKey,setSourceKey]=useState("");
 const [editorPending,setEditorPending]=useState(false);
 const dirty=useRef(false);
 const pending=useRef(false);
 const split=useKnowledgeSplit();
 const panelId=useId(), searchId=useId();
 const searchInput=useRef<HTMLInputElement>(null);

 useEffect(()=>{
  let active=true;
  request<AcademicData>("").then(value=>{if(active){setData(value);setError("");}},
   cause=>{if(active)setError(errorMessage(cause));});
  return ()=>{active=false;};
 },[request,reload]);

 const open=editorOpen&&!!data?.can_manage;
 function canLeaveEditor(){
  return !pending.current&&(!dirty.current||window.confirm("Discard unsaved changes to this academic entry?"));
 }
 useEffect(()=>{
  if(!open||!leaveGuard)return;
  const currentRoute=location.pathname+location.search;
  const guard=()=>canLeaveEditor();
  function beforeUnload(event:BeforeUnloadEvent){
   if(dirty.current||pending.current){event.preventDefault();event.returnValue="";}
  }
  function onHistory(event:PopStateEvent){
   if(location.pathname+location.search===currentRoute||guard())return;
   event.stopImmediatePropagation();
   history.pushState(null,"",currentRoute);
  }
  leaveGuard.current=guard;
  window.addEventListener("beforeunload",beforeUnload);
  // Only this editor guards a cancelled back/forward action. The shared navigation is unchanged.
  window.addEventListener("popstate",onHistory,true);
  return ()=>{
   if(leaveGuard.current===guard)leaveGuard.current=null;
   window.removeEventListener("beforeunload",beforeUnload);
   window.removeEventListener("popstate",onHistory,true);
  };
 },[open,leaveGuard]);

 function closeEditor(){
  if(!canLeaveEditor())return;
  dirty.current=false;setEditorOpen(false);
 }
 function openEditor(next:EditorTarget){
  if(!canLeaveEditor())return;
  dirty.current=false;setCycle(value=>value+1);setEditor(next);setEditorOpen(true);
 }

 async function save(fields:object,amend:boolean){
  const entity=editor.entry;
  const suggestion=editor.suggestion;
  const result=suggestion?await request("/suggestions/"+suggestion.id,{action:amend?"edit":"approve",fields})
   :await request<{similar:{name:string}[]}>("/entries"+(entity?"/"+entity.id:""),
    entity?{fields,revision:entity.revision}:{fields});
  const similar=result&&typeof result==="object"&&"similar" in result?result.similar as {name:string}[]:[];
  setNotice(similar.length?"Entry saved. Review similar names: "+similar.map(item=>item.name).join(", ")+"."
   :suggestion?amend?"Suggestion edits saved for review.":"Suggestion approved. Academic entry created.":"Academic entry saved.");
  dirty.current=false;setEditorOpen(false);setReload(value=>value+1);
 }

 const selectedSource=data?.sources.find(item=>versionKey(item)===sourceKey);
 function suggestionSource(item:Suggestion){
  const source=data?.sources.find(source=>source.id===item.source_id&&source.version===item.source_version);
  const location=item.page?(source?.kind==="image"?" · Original image":" · PDF page "+item.page):"";
  return (source?.title??item.source_id)+" · v"+item.source_version+location;
 }
 async function extract(event:FormEvent<HTMLFormElement>){
  event.preventDefault();
  if(!data?.can_extract||!selectedSource||busy)return;
  setBusy(true);setExtracting(true);setError("");
  try{
   const result=await request<{candidates:number}>("/extract",{document_id:selectedSource.id,version:selectedSource.version});
   setNotice(result.candidates?"Extraction complete. Review the candidates below.":"No labeled academic entries were found.");
   setReload(value=>value+1);
  }catch(cause){setError(errorMessage(cause));}
  finally{setBusy(false);setExtracting(false);}
 }

 async function reject(id:string){
  if(busy||!data?.can_manage)return;
  setBusy(true);setError("");
  try{
   await request("/suggestions/"+id,{action:"reject"});setNotice("Suggestion rejected.");setReload(value=>value+1);
  }catch(cause){setError(errorMessage(cause));}
  finally{setBusy(false);}
 }

 if(!data)return error?<div>
  <p className="pilot-notice" role="alert">{error}</p>
  <button className="admin-pill" onClick={()=>{setError("");setReload(value=>value+1);}}>Retry Academic Catalog</button>
 </div>:<p role="status" className="pilot-empty">Loading Academic Catalog…</p>;
 const shown=data.entries.filter(item=>(!kind||kind===item.kind)&&(!status||status===item.status)
  &&[item.name,item.code||"",...item.aliases].some(label=>searchText(label).includes(searchText(term))));
 const title=editor.entry?"Edit academic entry":editor.suggestion?"Review extraction suggestion":"New academic entry";
 const panel=editor.entry?"edit":editor.suggestion?"source":"new";
 const sourceOptions=[{value:"",label:"Select a version"},...data.sources.map(source=>({
  value:versionKey(source),label:source.title+" · v"+source.version,
 }))];

 return <div className="qa-design kb-design ac-design" data-kb-design="" data-kb-layout="" data-admin-controls="" data-panel-open={split&&open}>
  <div className="kb-layout">
   <div className="kb-main-column">
    <section className="admin-glass ac-entries" aria-labelledby="academic-entries-title">
     <header className="ac-heading"><Layers aria-hidden="true"/><h2 id="academic-entries-title">Academic entries</h2></header>
     <div className="ac-filters">
      <div className="qa-field ac-search">
       <label htmlFor={searchId}>Search catalog</label>
       <div className="qa-input kb-search"><Search aria-hidden="true"/>
        <input id={searchId} type="search" ref={searchInput} value={term}
         placeholder="Search catalog…" onChange={event=>setTerm(event.target.value)}/>
        {term&&<button type="button" className="qa-clear" aria-label="Clear search" onClick={()=>{
         setTerm("");searchInput.current?.focus({preventScroll:true});
        }}><X aria-hidden="true"/></button>}
       </div>
      </div>
      <KnowledgeSelect label="Entity type" value={kind} options={[{value:"",label:"All types"},...kindOptions]}
       change={setKind} icon={<Layers aria-hidden="true"/>}/>
      <KnowledgeSelect label="Status" value={status} options={[{value:"",label:"All statuses"},...statusOptions]}
       change={setStatus} icon={<CircleCheck aria-hidden="true"/>}/>
      {data.can_manage&&<button className="qa-apply kb-action ac-new" type="button" aria-haspopup="dialog"
       aria-controls={panelId} aria-expanded={open&&panel==="new"} disabled={editorPending}
       onClick={()=>open&&panel==="new"?closeEditor():openEditor({})}>
       <CirclePlus aria-hidden="true"/>New academic entry
      </button>}
     </div>
     {notice&&<p className="kb-notice" role="status">{notice}</p>}
     {error&&<p className="kb-notice" role="alert">{error}</p>}
     {shown.length?<div className="kb-table-scroll" role="region" aria-label="Academic entries" tabIndex={0}>
      <table className="kb-table ac-table">
       <thead><tr>{["Name","Type","Code","Parent","Status"].map(label=><th key={label} scope="col">{label}</th>)}
        {data.can_manage&&<th scope="col">Action</th>}</tr></thead>
       <tbody>{shown.map(item=><tr key={item.id}>
        <td>{item.name}{item.aliases.length>0&&<small>{item.aliases.join(", ")}</small>}</td>
        <td>{academicKinds[item.kind]}</td><td>{item.code||"—"}</td>
        <td>{data.entries.find(parent=>parent.id===item.parent_id)?.name||"—"}</td>
        <td><span className="kb-status" data-state={item.status}>{states[item.status]}</span></td>
        {data.can_manage&&<td><button type="button" className="admin-pill kb-action" aria-haspopup="dialog"
         aria-label={`Edit ${item.name}`} disabled={editorPending} onClick={()=>openEditor({entry:item})}>Edit</button></td>}
       </tr>)}</tbody>
      </table>
     </div>:<p className="kb-notice">{data.entries.length?"No academic entries match your filters.":"No academic entries yet."}</p>}
    </section>
    {data.can_manage&&<section className="admin-glass ac-suggestions" aria-labelledby="academic-suggestions-title">
     <header className="ac-heading"><Sparkles aria-hidden="true"/><h2 id="academic-suggestions-title">Extraction suggestions</h2></header>
     <p>Local matching finds labeled entries and verified image headings. Review each candidate before adding it to the catalog.</p>
     {data.can_extract&&data.sources.length>0&&<form className="ac-extract" onSubmit={event=>void extract(event)}>
      <KnowledgeSelect label="Knowledge source" value={selectedSource?sourceKey:""} options={sourceOptions} icon={<Layers aria-hidden="true"/>}
       change={setSourceKey} disabled={extracting}/>
      <button className="admin-pill kb-action" disabled={busy||!selectedSource}>
       <Layers aria-hidden="true"/>{extracting?"Extracting suggestions…":"Extract suggestions"}
      </button>
     </form>}
     {!data.suggestions.length?<p className="kb-notice">No suggestions have been recorded.</p>
      :<ul className="ac-candidates">{data.suggestions.map(item=><li key={item.id}>
       <div className="ac-candidate-main"><strong>{item.name}</strong> · {academicKinds[item.kind]}
        <span className="kb-status" data-state={item.status}>{item.status}</span>
        <small>{suggestionSource(item)}</small>
        <blockquote>{item.supporting_text}</blockquote>
        {item.proposed_parent&&<small>Suggested parent: {item.proposed_parent}</small>}
       </div>
       {item.status==="pending"&&<div className="pilot-row ac-candidate-actions">
        <button type="button" className="admin-pill kb-action" aria-haspopup="dialog" disabled={busy||editorPending}
         onClick={()=>openEditor({suggestion:item})}>Review {item.name}</button>
        <button type="button" className="admin-pill kb-action" disabled={busy||editorPending}
         onClick={()=>void reject(item.id)}>Reject {item.name}</button>
       </div>}
      </li>)}</ul>}
    </section>}
   </div>
   <div className="kb-side-slot">
    <KnowledgeDrawer kind={panel} id={panelId} split={split} title={title} open={open} locked={editorPending} close={closeEditor}>
     {cycle>0&&data.can_manage&&<EntryEditor key={cycle} entries={data.entries} entry={editor.entry} suggestion={editor.suggestion}
      save={save} close={closeEditor} dirty={value=>{dirty.current=value;}}
      pending={value=>{pending.current=value;setEditorPending(value);}}/>}
    </KnowledgeDrawer>
   </div>
  </div>
 </div>;
}
