import {useCallback, useEffect, useId, useRef, useState, type FormEvent} from "react";
import {ArrowLeft, CalendarDays, CircleCheck, CirclePlus, File, FileText, FileType, Image, Layers, Save, Search, X} from "lucide-react";
import {KnowledgeDrawer, KnowledgeSelect, useKnowledgeSplit, type KnowledgeDrawerKind} from "./KnowledgeBaseControls";
import {KnowledgeWorkflow, type Permissions} from "./KnowledgeWorkflow";
import {KnowledgeTranscript} from "./KnowledgeTranscript";
import {AcademicScope, type Scope} from "./AcademicScope";

const types = {instruction: "Written instructions", pdf: "PDF handbook", image: "Image / poster",
  event: "Event source", registered: "Registered source"} as const;
const statuses = {draft: "Draft", in_review: "In Review", approved: "Approved", scheduled: "Scheduled",
  published: "Published", superseded: "Superseded", expired: "Expired", withdrawn: "Withdrawn"} as const;
type DraftKind = "instruction" | "pdf" | "image";
const draftKinds = ["instruction", "pdf", "image"] as const;
const sourceIcons = {instruction:FileText, pdf:FileType, image:Image, event:CalendarDays, registered:File};
const typeOptions = [{value:"",label:"All types"},...Object.entries(types).map(([value,label])=>({value,label}))];
const statusOptions = [{value:"",label:"All statuses"},...Object.entries(statuses).map(([value,label])=>({value,label}))];
const isReview = (source:Source) => source.status==="in_review"||source.status==="approved";
export type Source = {
  id: string;
  version?: number;
  title: string;
  kind: keyof typeof types;
  status: keyof typeof statuses;
  created_at: string;
  updated_at: string;
  origin_reason?: "missing_knowledge" | "insufficient_evidence" | null;
  extraction?: "ocr_pending" | "extracted" | null;
  managed?: boolean;
  active?: boolean;
};
export type Detail = Source & {
  body: string;
  pages: {page: number; text: string}[];
  revision?: number;
  mime?: "application/pdf" | "image/png" | "image/jpeg" | null;
  mine?: boolean;
  author_recorded?: boolean;
  source_id?: string;
  published_at?: string|null;
  effective_at?: string|null;
  expires_at?: string|null;
  withdrawn_at?: string|null;
  allow_download?: boolean;
  created_by?: string|null;
  updated_by?: string|null;
  audit?: {action:string;actor:string;at:string;version?:number;detail:{reason?:string;allow_download?:boolean}}[];
  scope?: Scope;
};
type Catalogue = {
  can_write: boolean;
  permissions?: Permissions;
  limits: {pdf_bytes: number; pdf_pages: number; image_bytes: number};
  sources: Source[];
};
export type Request = <T>(path: string, body?: unknown) => Promise<T>;
type Attachment = (path: string) => Promise<Blob>;

const keyFor = (source: Source) => source.version === undefined ? source.id : source.id + ":" + source.version;
const pathFor = (source: Source) => source.version === undefined ? "/" + source.id
  : "/sources/" + source.id + "/" + source.version;
const dateLabel = new Intl.DateTimeFormat("en-MY", {dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kuala_Lumpur"});
const dateText = (value: string) => dateLabel.format(new Date(value));
const mib = (bytes: number) => (bytes / (1024 * 1024)).toLocaleString("en-MY", {maximumFractionDigits: 2});
const message = (cause: unknown) => cause instanceof Error ? cause.message : "The request could not be completed.";

async function encodeOriginal(file: File) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let text = "";
  for (let offset = 0; offset < bytes.length; offset += 8192)
    text += String.fromCharCode(...bytes.subarray(offset, offset + 8192));
  return {mime: file.type, original: btoa(text)};
}

function DraftForm({detail, limits, busy, submit, cancel, floating, dirty, pending}: {
  detail?: Detail;
  limits: Catalogue["limits"];
  busy: boolean;
  submit: (body: unknown) => Promise<void>;
  cancel: () => void;
  floating?: boolean;
  dirty?: (value:boolean)=>void;
  pending?: (value:boolean)=>void;
}) {
  const [kind, setKind] = useState<DraftKind>(detail?.kind as DraftKind || "instruction");
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState("");
  const [encoding, setEncoding] = useState(false);
  const disabled = busy || encoding;
  const [title,setTitle] = useState(detail?.title||"");
  const [instructions,setInstructions] = useState(detail?.body||"");
  const editing=useRef(false);

  function updateTitle(next:string){
    setTitle(next); dirty?.(next!==(detail?.title||"") || instructions!==(detail?.body||"") || kind!==(detail?.kind||"instruction") || !!file);
  }
  function updateBody(next:string){
    setInstructions(next); dirty?.(title!==(detail?.title||"") || next!==(detail?.body||"") || kind!==(detail?.kind||"instruction") || !!file);
  }
  function updateKind(next:DraftKind){
    setKind(next); setFile(null);
    dirty?.(title!==(detail?.title||"") || instructions!==(detail?.body||"") || next!==(detail?.kind||"instruction"));
  }
  function updateFile(next:File|null){
    setFile(next);
    dirty?.(title!==(detail?.title||"") || instructions!==(detail?.body||"") || kind!==(detail?.kind||"instruction") || !!next);
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled || editing.current) return;
    const values = new FormData(event.currentTarget);
    const size = kind === "pdf" ? limits.pdf_bytes : limits.image_bytes;
    if (file && file.size > size) {
      setError("Choose a file of at most " + mib(size) + " MiB.");
      return;
    }
    setError("");
    editing.current=true;
    setEncoding(true);
    pending?.(true);
    try {
      await submit({title: String(values.get("title")).trim(), kind, body: String(values.get("body") || ""),
        ...(detail ? {revision: detail.revision} : {}), ...(file ? {file: await encodeOriginal(file)} : {})});
    } catch (cause) {
      setError(message(cause));
    } finally {
      editing.current=false;
      pending?.(false);
      setEncoding(false);
    }
  }

  if(floating){
    const KindIcon=sourceIcons[kind];
    return <form className="kb-draft-form" onSubmit={event=>void onSubmit(event)}>
      <div className="kb-draft-fields">
        <label className="kb-field"><span>Title <b aria-hidden="true">*</b></span>
          <input name="title" className="qa-input" required maxLength={160} value={title} disabled={disabled}
            data-kb-initial="" placeholder="Enter a clear and descriptive title…" onChange={event=>updateTitle(event.target.value)}/>
        </label>
        <KnowledgeSelect label="Source type" value={kind} change={updateKind} disabled={!!detail||disabled}
          icon={<KindIcon aria-hidden="true"/>} options={draftKinds.map(value=>({value,label:types[value]}))}/>
        {kind==="instruction"?<label className="kb-field"><span>Instructions</span>
          <textarea className="qa-input" name="body" rows={7} maxLength={40000} value={instructions}
            disabled={disabled} placeholder="Provide the content, guidance, or instructions…"
            onChange={event=>updateBody(event.target.value)}/></label>:
          <label className="kb-field"><span>{detail?"Replace file (optional)":"Draft file"}</span>
            <input key={kind} className="qa-input" type="file" required={!detail} disabled={disabled}
              accept={kind==="pdf"?"application/pdf,.pdf":"image/png,image/jpeg,.png,.jpg,.jpeg"}
              onChange={event=>updateFile(event.currentTarget.files?.[0]||null)}/>
            <small>{kind==="pdf"?`Up to ${mib(limits.pdf_bytes)} MiB and ${limits.pdf_pages} pages.`
              :`PNG or JPEG, up to ${mib(limits.image_bytes)} MiB. OCR pending.`}</small>
          </label>}
        {error&&<p role="alert" className="kb-notice">{error}</p>}
      </div>
      <div className="kb-draft-actions">
        <button className="admin-pill kb-action" type="button" disabled={disabled} onClick={cancel}>Cancel</button>
        <button className="qa-apply kb-action" disabled={disabled}>
          <Save aria-hidden="true"/>{disabled?"Saving…":"Save Draft"}
        </button>
      </div>
    </form>;
  }

  return <form className="pilot-event-editor" onSubmit={event => void onSubmit(event)}>
    <h2>{detail ? "Edit draft" : "New draft"}</h2>
    <label>Title <input name="title" required maxLength={160} defaultValue={detail?.title} disabled={disabled}/></label>
    <label>Source type <select value={kind} disabled={!!detail || disabled}
      onChange={event => {setKind(event.target.value as DraftKind); setFile(null);}}>
      {(["instruction", "pdf", "image"] as const).map(value => <option key={value} value={value}>{types[value]}</option>)}
    </select></label>
    {kind === "instruction" ? <label>Instructions
      <textarea name="body" rows={7} maxLength={40000} defaultValue={detail?.body} disabled={disabled}/>
    </label> : <label>{detail ? "Replace file (optional)" : "Draft file"}
      <input key={kind} type="file" required={!detail} disabled={disabled}
        accept={kind === "pdf" ? "application/pdf,.pdf" : "image/png,image/jpeg,.png,.jpg,.jpeg"}
        onChange={event => setFile(event.currentTarget.files?.[0] || null)}/>
      <small>{kind === "pdf" ? `Up to ${mib(limits.pdf_bytes)} MiB and ${limits.pdf_pages} pages.`
        : `PNG or JPEG, up to ${mib(limits.image_bytes)} MiB. OCR pending.`}</small>
    </label>}
    {error && <p role="alert" className="pilot-notice">{error}</p>}
    <div className="pilot-row"><button className="pilot-primary" disabled={disabled}>{disabled ? "Saving…" : "Save draft"}</button>
      <button type="button" className="pilot-control" onClick={cancel} disabled={disabled}>Cancel</button></div>
  </form>;
}

function Preview({detail}: {detail: Detail}) {
  return <>
    <dl className="pilot-knowledge-facts">
      <div><dt>Status</dt><dd>{statuses[detail.status]}</dd></div>
      <div><dt>Source type</dt><dd>{types[detail.kind]}</dd></div>
      <div><dt>Created (MYT)</dt><dd>{dateText(detail.created_at)}</dd></div>
      <div><dt>Last updated (MYT)</dt><dd>{dateText(detail.updated_at)}</dd></div>
      {detail.status === "draft" && <div><dt>Author</dt><dd>{detail.mine ? "You" :
        detail.author_recorded ? "University administrator" : "Unavailable"}</dd></div>}
      {detail.origin_reason && <div><dt>Origin</dt><dd>Questions Analytics · {detail.origin_reason === "missing_knowledge" ?
        "Missing Knowledge" : "Insufficient Evidence"}</dd></div>}
    </dl>
    {detail.extraction === "ocr_pending" && <p className="pilot-notice">OCR Pending. This source is not searchable.</p>}
    {!detail.managed && detail.version && <p>Read-only registry source. Dates reflect publication and withdrawal.</p>}
    <h3>Preview</h3>
    {detail.body && <p className="pilot-knowledge-text">{detail.body}</p>}
    {detail.pages.length > 0 && <div className="pilot-knowledge-pages">
      {detail.pages.map(page => <details key={page.page}><summary>{detail.kind==="image"?"Image transcript":"PDF page "+page.page}{page.text ? "" : " · OCR Pending"}</summary>
        <p className="pilot-knowledge-text">{page.text || "No text could be extracted from this page."}</p>
      </details>)}
    </div>}
    {!detail.body && !detail.pages.length && !detail.mime && <p>No text preview is available for this source.</p>}
  </>;
}

export function KnowledgeBase({request, attachment, initialDraft, academicRequest, presentation, leaveGuard}: {
  request: Request; attachment: Attachment; initialDraft?: string; academicRequest?: Request; presentation?:"admin";
  leaveGuard?:{current:(()=>boolean)|null};
}) {
  const [catalogue, setCatalogue] = useState<Catalogue | null>(null);
  const [selection, setSelection] = useState(initialDraft ? "/" + initialDraft : "");
  const [detail, setDetail] = useState<Detail | null>(null);
  const [mode, setMode] = useState<"preview" | "new" | "edit">("preview");
  const [term, setTerm] = useState("");
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const [queue, setQueue] = useState(false);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [error, setError] = useState("");
  const [detailError, setDetailError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [original, setOriginal] = useState<{url: string; mime: string} | null>(null);
  const admin=presentation==="admin";
  const [drawer,setDrawer]=useState<{kind:KnowledgeDrawerKind;open:boolean;cycle:number}>(
    {kind:initialDraft?"source":"new",open:!!initialDraft,cycle:0});
  const [fromQueue,setFromQueue]=useState(false);
  const draftDirty=useRef(false);
  const draftPending=useRef(false);
  const [encoding,setEncoding]=useState(false);
  const autoImageDraft = useRef<string|null>(null);
  const locked=busy||encoding;
  const wide=useKnowledgeSplit();
  const panelId=useId(), searchId=useId();
  const searchInput=useRef<HTMLInputElement>(null);
  const inline=wide&&(drawer.kind==="new"||drawer.kind==="queue");

  function showDrawer(kind:KnowledgeDrawerKind){
    draftDirty.current=false;
    setDrawer(current=>({kind,open:true,cycle:current.cycle+1}));
  }
  function allowDiscard(){
    return !draftDirty.current||window.confirm("Discard unsaved changes to this draft?");
  }
  function canLeaveDraft(){
    return !busy&&!draftPending.current&&allowDiscard();
  }
  function requestClose(){
    if(!canLeaveDraft())return;
    draftDirty.current=false;
    setDrawer(current=>({...current,open:false}));
  }
  function exitDraft(){
    if(drawer.kind!=="edit"){requestClose();return;}
    if(busy||draftPending.current||!allowDiscard())return;
    setMode("preview");
    showDrawer("source");
  }
  const onPending=useCallback((value:boolean)=>{
    draftPending.current=value;setEncoding(value);
  },[]);
  const onTranscriptDirty=useCallback((value:boolean)=>{draftDirty.current=value;},[]);

  useEffect(()=>{
    if(!drawer.open||!leaveGuard||(!inline&&drawer.kind!=="source"&&drawer.kind!=="edit"))return;
    function ask(){
      if(busy||draftPending.current)return false;
      return !draftDirty.current||window.confirm("Discard unsaved changes to this draft?");
    }
    function unload(event:BeforeUnloadEvent){
      if(draftDirty.current||draftPending.current){event.preventDefault();event.returnValue="";}
    }
    leaveGuard.current=ask;
    window.addEventListener("beforeunload",unload);
    return ()=>{
      if(leaveGuard.current===ask)leaveGuard.current=null;
      window.removeEventListener("beforeunload",unload);
    };
  },[inline,drawer.open,drawer.kind,leaveGuard,busy]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    request<Catalogue>("").then(result => {
      if (active) setCatalogue(result);
    }, cause => {
      if (active) {setCatalogue(null); setError(message(cause));}
    }).finally(() => {if (active) setLoading(false);});
    return () => {active = false;};
  }, [request, refresh]);

  useEffect(() => {
    if (!selection) return;
    let active = true;
    setDetailLoading(true);
    setDetailError("");
    setDetail(null);
    setOriginal(null);
    request<Detail>(selection).then(result => {
      if (active) setDetail(result);
    }, cause => {
      if (active) setDetailError(message(cause));
    }).finally(() => {if (active) setDetailLoading(false);});
    return () => {active = false;};
  }, [request, selection, refresh]);

  useEffect(() => () => {if (original) URL.revokeObjectURL(original.url);}, [original]);

  function select(source: Source, viaQueue=false) {
    if(admin&&drawer.open&&!canLeaveDraft())return;
    const next = pathFor(source);
    if (next !== selection) {setDetail(null); setOriginal(null); if(admin)setDetailLoading(true);}
    else if (detailError && !detail) setRefresh(value => value + 1);
    setMode("preview");
    setConfirming(false);
    setDetailError("");
    setSelection(next);
    if(admin){setFromQueue(viaQueue);showDrawer("source");}
  }

  function open(next: string) {
    setDetail(null);
    setOriginal(null);
    setMode("preview");
    setSelection(next);
  }

  async function save(body: unknown) {
    setBusy(true);
    try {
      const result = await request<{id: string}>(mode === "new" ? "" : selection + "/save", body);
      if(body && typeof body==="object" && "kind" in body && body.kind==="image" && "file" in body)
        autoImageDraft.current=result.id;
      setMode("preview");
      setSelection("/" + result.id);
      setNotice("Draft saved.");
      if(admin){
        setDetail(null);setOriginal(null);setDetailLoading(true);setFromQueue(false);showDrawer("source");
      }
      setRefresh(value => value + 1);
    } finally {
      setBusy(false);
    }
  }

  async function deleteDraft() {
    if (!detail || !confirming || busy) return;
    setBusy(true);
    setDetailError("");
    try {
      await request(selection + "/delete", {confirm: true, revision: detail.revision});
      setSelection("");
      setDetail(null);
      setOriginal(null);
      setConfirming(false);
      setNotice("Draft deleted.");
      if(admin)setDrawer(current=>({...current,open:false}));
      setRefresh(value => value + 1);
    } catch (cause) {
      setDetailError(message(cause));
    } finally {
      setBusy(false);
    }
  }

  async function loadOriginal() {
    if (!detail?.mime || busy) return;
    setBusy(true);
    setDetailError("");
    try {
      const blob = await attachment(selection + "/file");
      if (blob.type !== detail.mime) throw new Error("The draft file type could not be verified.");
      setOriginal({url: URL.createObjectURL(blob), mime: blob.type});
    } catch (cause) {
      setDetailError(message(cause));
    } finally {
      setBusy(false);
    }
  }

  if (error) return <>
    <p role="alert" className="pilot-notice">{error}</p>
    <button className="pilot-control" onClick={() => setRefresh(value => value + 1)}>Retry Knowledge Base</button>
  </>;
  if (!catalogue) return <p role="status" className="pilot-empty">Loading knowledge sources…</p>;
  const shown = catalogue.sources.filter(source => (!kind || source.kind === kind)
    && (queue ? ["in_review","approved"].includes(source.status) : !status || source.status === status)
    && source.title.toLocaleLowerCase().includes(term.trim().toLocaleLowerCase()));

  const detailAction=admin?"admin-pill kb-action":"pilot-control";
  const confirmAction=admin?"qa-apply kb-action":"pilot-primary";
  const renderPreview=()=> (<>
      {detailError && <p className="pilot-notice" role="alert">{detailError}</p>}
      {detailLoading && selection && <p className="pilot-empty" role="status">Loading source details…</p>}
      {selection && detail && <section className={admin?"pilot-knowledge-detail kb-source-detail":"pilot-overview-panel pilot-knowledge-detail"}
        aria-label={admin?"Source details":undefined} aria-labelledby={admin?undefined:"knowledge-detail"}>
        {!admin&&<h2 id="knowledge-detail">{detail.title}</h2>}
        <Preview detail={detail}/>
        {detail.mime && !original && <button className={detailAction} disabled={busy} onClick={() => void loadOriginal()}>
          {detail.kind === "image" ? "Load private image" : "Prepare original PDF download"}
        </button>}
        {original && <>
          {detail.kind === "image" && <img className="pilot-knowledge-image" src={original.url} alt="Original draft image"/>}
          <a href={original.url} download={"knowledge-draft." + (original.mime === "application/pdf" ? "pdf"
            : original.mime === "image/png" ? "png" : "jpg")}>Download original</a>
        </>}
        {catalogue.can_write&&detail.status==="draft"&&detail.mime&&detail.revision!==undefined&&
          (detail.kind==="pdf"||detail.kind==="image")&&<KnowledgeTranscript
            key={detail.id+":"+detail.revision} detail={detail} path={selection} request={request}
            loadImage={detail.kind==="image"?()=>attachment(selection+"/file"):undefined}
            autoImage={autoImageDraft.current===detail.id} onAutoImage={()=>{autoImageDraft.current=null;}}
            locked={busy} changed={()=>{setNotice("Verified source text saved as a draft.");setRefresh(value=>value+1);}}
            dirty={onTranscriptDirty} pending={onPending}/>}
        {catalogue.can_write && detail.status === "draft" && <div className="pilot-row">
          <button className={detailAction} disabled={locked} onClick={() => {if(!allowDiscard())return;setMode("edit"); setConfirming(false); if(admin)showDrawer("edit");}}>Edit draft</button>
          {!confirming && <button className={detailAction} disabled={locked} onClick={() => {if(allowDiscard())setConfirming(true);}}>Delete draft</button>}
          {confirming && <div role="group" aria-label="Confirm draft deletion" className="pilot-row">
            <p>Delete this unpublished draft and its private file?</p>
            <button className={confirmAction} disabled={busy} onClick={() => void deleteDraft()}>Confirm deletion</button>
            <button className={detailAction} disabled={busy} onClick={() => setConfirming(false)}>Keep draft</button>
          </div>}
        </div>}
        {detail.scope&&<AcademicScope key={selection+":academic:"+refresh} scope={detail.scope} revision={detail.revision}
          writable={catalogue.can_write&&detail.status==="draft"} path={selection} request={request}
          catalogue={academicRequest} changed={()=>setRefresh(value=>value+1)} officialControls={admin}/>}
        {(detail.managed || detail.version === undefined) &&
          <KnowledgeWorkflow key={selection+":"+detail.revision+":"+refresh} detail={detail} path={selection}
            request={request} permissions={catalogue.permissions || {}} sources={catalogue.sources}
            open={open} changed={()=>setRefresh(value=>value+1)} officialControls={admin}/>}
      </section>}
    </>);
  if(admin){
    const pending=catalogue.sources.filter(isReview);
    const shownSources=catalogue.sources.filter(source=>(!kind||source.kind===kind)
      &&(!status||source.status===status)&&source.title.toLocaleLowerCase().includes(term.trim().toLocaleLowerCase()));
    const inForm=drawer.kind==="new"||drawer.kind==="edit";
    const title=drawer.kind==="new"?"New Draft":drawer.kind==="edit"?"Edit Draft":
      drawer.kind==="queue"?"Review Queue":detail?.title||"Source Details";
    const hint=drawer.kind==="new"?"Create a knowledge draft for your university.":drawer.kind==="queue"?
      "Sources awaiting review or publication.":drawer.kind==="edit"?detail?.title:undefined;
    function statusTag(source:Source){
      return <span className="kb-status" data-state={source.status}>{statuses[source.status]}</span>;
    }
    const queueOpen=drawer.open&&drawer.kind==="queue";
    const draftOpen=drawer.open&&drawer.kind==="new";
    return <div className="qa-design kb-design" data-kb-design="" data-kb-layout="" data-admin-controls=""
      data-panel-open={inline&&drawer.open}>
      <div className="kb-layout">
      <div className="kb-main-column">
      <div className="admin-glass kb-toolbar" aria-label="Knowledge source filters" role="group">
        <div className="qa-field kb-search-field">
          <label htmlFor={searchId}>Search sources</label>
          <div className="qa-input kb-search"><Search aria-hidden="true"/>
            <input id={searchId} type="search" ref={searchInput} value={term}
              placeholder="Search sources…" onChange={event=>setTerm(event.target.value)}/>
            {term&&<button type="button" className="qa-clear" aria-label="Clear search" onClick={()=>{
              setTerm("");searchInput.current?.focus({preventScroll:true});
            }}><X aria-hidden="true"/></button>}
          </div>
        </div>
        <KnowledgeSelect label="Source type" value={kind} options={typeOptions} change={setKind} icon={<Layers aria-hidden="true"/>}/>
        <KnowledgeSelect label="Status" value={status} options={statusOptions} change={setStatus} icon={<CircleCheck aria-hidden="true"/>}/>
        <div className="kb-toolbar-actions">
          <button type="button" className="admin-pill kb-action" aria-haspopup="dialog"
            aria-controls={panelId} aria-expanded={queueOpen} disabled={locked} onClick={()=>{
              if(queueOpen){requestClose();return;}
              if(canLeaveDraft())showDrawer("queue");
            }}>Review Queue</button>
          {catalogue.can_write&&<button className="qa-apply kb-action" type="button" aria-haspopup="dialog"
            aria-controls={panelId} aria-expanded={draftOpen} disabled={locked} onClick={()=>{
              if(draftOpen){requestClose();return;}
              if(!canLeaveDraft())return;
              setMode("new");setConfirming(false);setFromQueue(false);showDrawer("new");
            }}><CirclePlus aria-hidden="true"/>New Draft</button>}
        </div>
      </div>
      <section className="admin-glass kb-catalogue" aria-labelledby="knowledge-sources">
        <header><h2 id="knowledge-sources">Knowledge sources</h2></header>
        {notice&&<p className="kb-notice" role="status">{notice}</p>}
        {loading&&<p className="kb-notice" role="status">Refreshing sources…</p>}
        {shownSources.length?<div className="kb-table-scroll" role="region" aria-label="Knowledge sources table" tabIndex={0}>
          <table className="kb-table">
            <thead><tr>{["Title","Type","Status","Created","Last updated"].map(label=><th key={label} scope="col">{label}</th>)}</tr></thead>
            <tbody>{shownSources.map(source=>{
              const Icon=sourceIcons[source.kind];
              return <tr key={keyFor(source)} data-selected={drawer.open&&drawer.kind==="source"&&selection===pathFor(source)}>
                <td><button className="kb-source-link" type="button" disabled={locked} onClick={()=>select(source)}>
                  <Icon aria-hidden="true"/><span>{source.title}{source.managed&&" · v"+source.version}
                    {source.origin_reason&&<small>Questions Analytics</small>}</span>
                </button></td>
                <td>{types[source.kind]}</td>
                <td>{statusTag(source)}{source.extraction==="ocr_pending"&&<small>OCR Pending</small>}</td>
                <td><time dateTime={source.created_at}>{dateText(source.created_at)}</time></td>
                <td><time dateTime={source.updated_at}>{dateText(source.updated_at)}</time></td>
              </tr>;
            })}</tbody>
          </table>
        </div>:<p className="kb-notice">{catalogue.sources.length?"No sources match your filters.":"No knowledge sources yet."}</p>}
      </section>
      </div>
      <div className="kb-side-slot">
      <KnowledgeDrawer kind={drawer.kind} id={panelId} split={inline} title={title} description={hint} open={drawer.open}
        locked={locked} close={requestClose}>
        {inForm ? (drawer.open||drawer.cycle>0)&&((drawer.kind==="new"||detail)&&
          <DraftForm key={drawer.cycle} detail={drawer.kind==="edit"?detail||undefined:undefined} limits={catalogue.limits}
            floating busy={busy} dirty={value=>{draftDirty.current=value;}} pending={onPending} submit={save} cancel={exitDraft}/>) :
        drawer.kind==="queue"?<div className="kb-queue">
          {pending.length?<ul>{pending.map(source=>{
            const Icon=sourceIcons[source.kind];
            return <li key={keyFor(source)}>
              <button type="button" className="kb-source-link" onClick={()=>select(source,true)}>
                <Icon aria-hidden="true"/><span>{source.title}<small>{types[source.kind]}</small></span>
              </button>{statusTag(source)}
            </li>;
          })}</ul>:<p className="kb-notice">No sources are awaiting review or publication.</p>}
        </div>:<div className="kb-source-body">
          {fromQueue&&<button type="button" className="admin-pill kb-action" onClick={()=>showDrawer("queue")}>
            <ArrowLeft aria-hidden="true"/>Back to Review Queue</button>}
          {renderPreview()}
        </div>}
      </KnowledgeDrawer>
      </div>
      </div>
    </div>;
  }

  return <div className="pilot-overview pilot-knowledge">
    {notice && <p role="status" className="pilot-notice">{notice}</p>}
    <section className="pilot-overview-panel" aria-labelledby="knowledge-sources">
      <h2 id="knowledge-sources">Knowledge sources</h2>
      <div className="pilot-analytics-filters">
        <label>Search sources <input type="search" value={term} onChange={event => setTerm(event.target.value)}/></label>
        <label>Source type <select value={kind} onChange={event => setKind(event.target.value)}>
          <option value="">All types</option>{Object.entries(types).map(([value, label]) =>
            <option key={value} value={value}>{label}</option>)}
        </select></label>
        <label>Status <select value={status} disabled={queue} onChange={event => setStatus(event.target.value)}>
          <option value="">All statuses</option>{Object.entries(statuses).map(([value, label]) =>
            <option key={value} value={value}>{label}</option>)}
        </select></label>
        <button className="pilot-control" aria-pressed={queue} onClick={()=>setQueue(value=>!value)}>Review queue</button>
        {catalogue.can_write && <button className="pilot-primary" disabled={busy}
          onClick={() => {setMode("new"); setConfirming(false); setNotice("");}}>New draft</button>}
      </div>
      {loading && <p role="status">Refreshing sources…</p>}
      {shown.length ? <div className="pilot-analytics-scroll" tabIndex={0} role="region" aria-label="Knowledge sources table">
        <table className="pilot-table"><thead><tr>{["Title", "Type", "Status", "Created", "Last updated"].map(label =>
          <th key={label} scope="col">{label}</th>)}</tr></thead>
          <tbody>{shown.map(source => <tr key={keyFor(source)} data-selected={pathFor(source) === selection}>
            <td><button onClick={() => select(source)} disabled={busy}>{source.title}{source.managed && " · v"+source.version}</button>
              {source.origin_reason && <small>Questions Analytics</small>}</td>
            <td>{types[source.kind]}</td><td><span className="pilot-status" data-state={source.status}>{statuses[source.status]}</span>
              {source.extraction === "ocr_pending" && <small>OCR Pending</small>}</td>
            <td>{dateText(source.created_at)}</td><td>{dateText(source.updated_at)}</td>
          </tr>)}</tbody>
        </table>
      </div> : <p className="pilot-overview-empty">{catalogue.sources.length ? "No sources match your filters." : "No knowledge sources yet."}</p>}
    </section>
    {mode === "new" && <DraftForm limits={catalogue.limits} busy={busy} submit={save} cancel={() => setMode("preview")}/>}
    {mode === "edit" && detail && <DraftForm key={detail.id} detail={detail} limits={catalogue.limits}
      busy={busy} submit={save} cancel={() => setMode("preview")}/>}
    {mode === "preview" && renderPreview()}
  </div>;
}
