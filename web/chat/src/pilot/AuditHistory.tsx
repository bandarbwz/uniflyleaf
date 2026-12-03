import {useEffect, useId, useState, type FormEvent} from "react";
import {ChevronLeft, ChevronRight, ClipboardList, History, Layers, ListFilter, Search, SlidersHorizontal, UserRound} from "lucide-react";
import {AcademicDateField} from "./AcademicCatalogControls";
import {KnowledgeDrawer, KnowledgeSelect, useKnowledgeSplit} from "./KnowledgeBaseControls";

type AuditValue = string | number | boolean | AuditValue[] | {[key: string]: AuditValue} | null;
type AuditRecord = {
  id: string; original_id: string; source: string; occurred_at: string;
  action: string; action_label: string; category: string; resource: string | null;
  resource_id: string | null; draft_id: string | null; version: number | null;
  actor_id: string | null; actor_role: string | null;
  details?: {[key: string]: AuditValue};
};
type AuditPage = {
  items: AuditRecord[]; next_cursor: string | null; page_cursor: string; timezone: string;
  actions: {code: string; label: string; category: string}[];
};
type AuditRequest = <T>(path: string, signal: AbortSignal) => Promise<T>;

const notAvailable = "Not Available";
const myt = new Intl.DateTimeFormat("en-MY", {
  dateStyle: "medium", timeStyle: "long", timeZone: "Asia/Kuala_Lumpur",
});
const labels: Record<string, string> = {
  university_owner: "University Owner", university_admin: "University Admin", platform_owner: "Platform Owner",
  student: "Student", system: "System",
  status: "Status", revision: "Revision", effective_at: "Effective date", expires_at: "Expiry date",
  notify_students_again: "Notify Students Again", has_logo: "Has logo",
  title_changed: "Title changed", body_changed: "Content changed", file_supplied: "File supplied",
  allow_download: "Allow Download", reason: "Reason", domain_count: "Verified domain count",
};

function label(value: string) {
  return labels[value] ?? value.replaceAll("_", " ").replace(/^./, letter => letter.toUpperCase());
}

function timestamp(value: AuditValue | undefined) {
  if (typeof value !== "string" || !Number.isFinite(Date.parse(value))) return notAvailable;
  return myt.format(new Date(value));
}

function valueText(value: AuditValue | undefined): string {
  if (value == null) return notAvailable;
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) return value.length ? value.map(valueText).join(", ") : "None";
  if (typeof value === "object") {
    return Object.entries(value).map(([key, item]) => label(key) + " — " + valueText(item)).join(", ") || notAvailable;
  }
  return String(value);
}

function RecordDetails({record}: {record: AuditRecord}) {
  const {before, after, reason, ...attributes} = record.details ?? {};
  return <div className="uadmin-facts-wrap">
    <dl className="uadmin-facts">
      <div><dt>Record ID</dt><dd>{record.id}</dd></div>
      <div><dt>Original ID</dt><dd>{record.original_id}</dd></div>
      <div><dt>Audit source</dt><dd>{record.source}</dd></div>
      <div><dt>Recorded at (Malaysia time)</dt><dd><time dateTime={record.occurred_at}>{timestamp(record.occurred_at)}</time></dd></div>
      <div><dt>Recorded at (UTC)</dt><dd>{record.occurred_at}</dd></div>
      <div><dt>Category</dt><dd>{record.category}</dd></div>
      <div><dt>Affected resource</dt><dd>{record.resource ?? notAvailable}</dd></div>
      <div><dt>Resource ID</dt><dd>{record.resource_id ?? notAvailable}</dd></div>
      <div><dt>Draft ID</dt><dd>{record.draft_id ?? notAvailable}</dd></div>
      <div><dt>Version</dt><dd>{record.version ?? notAvailable}</dd></div>
      <div><dt>Actor ID</dt><dd>{record.actor_id ?? notAvailable}</dd></div>
      <div><dt>Historical role</dt><dd>{record.actor_role ? label(record.actor_role) : notAvailable}</dd></div>
      <div><dt>Previous values</dt><dd>{valueText(before)}</dd></div>
      <div><dt>New values</dt><dd>{valueText(after)}</dd></div>
      <div><dt>Reason</dt><dd>{valueText(reason)}</dd></div>
      {Object.entries(attributes).map(([key, value]) => <div key={key}><dt>{label(key)}</dt><dd>
        {key === "effective_at" || key === "expires_at" ? timestamp(value) : valueText(value)}
      </dd></div>)}
    </dl>
  </div>;
}

export function AuditHistory({request}: {request: AuditRequest}) {
  const initial = {filters: "", cursors: [null] as (string | null)[]};
  const [selection, setSelection] = useState(initial);
  const [category, setCategory] = useState("");
  const [action, setAction] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [actions, setActions] = useState<AuditPage["actions"]>([]);
  const [page, setPage] = useState<AuditPage | null>(null);
  const [selected, setSelected] = useState<{id:string} | null>(null);
  const [record, setRecord] = useState<AuditRecord | null>(null);
  const [error, setError] = useState("");
  const [detailError, setDetailError] = useState("");
  const filtersId = useId(), searchId = useId(), actorId = useId(), recordsId = useId(), drawerId = useId();
  const split = useKnowledgeSplit();

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams(selection.filters);
    const cursor = selection.cursors[selection.cursors.length - 1];
    if (cursor) params.set("cursor", cursor);
    void request<AuditPage>("?" + params, controller.signal).then(data => {
      if (controller.signal.aborted) return;
      setActions(data.actions);
      setPage(data);
    }).catch(err => {
      if (!controller.signal.aborted) setError(err.message);
    });
    return () => controller.abort();
  }, [request, selection]);

  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    void request<AuditRecord>("/" + encodeURIComponent(selected.id), controller.signal).then(data => {
      if (!controller.signal.aborted) setRecord(data);
    }).catch(err => {
      if (!controller.signal.aborted) {
        setDetailError(err.message);
        if (err.code === "forbidden") setPage(null);
      }
    });
    return () => controller.abort();
  }, [request, selected]);

  function navigate(filters: string, cursors: (string | null)[] = [null]) {
    setPage(null);
    setError("");
    setDetailError("");
    setSelected(null);
    setRecord(null);
    setSelection({filters, cursors});
  }

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const params = new URLSearchParams();
    new FormData(event.currentTarget).forEach((value, key) => {
      if (typeof value === "string" && value.trim()) params.set(key, value.trim());
    });
    navigate(params.toString());
  }

  function show(id: string) {
    if (selected?.id === id && !detailError) return;
    setRecord(null);
    setDetailError("");
    setSelected({id});
  }

  function closeDetails() {
    setSelected(null);
    // Keep the last contents until the drawer finishes closing. A new selection clears them.
  }

  const categories = [...new Set(actions.map(action => action.category))];
  const currentPage = selection.cursors.length;
  return <div className="qa-design kb-design aud-design uadmin-lower" data-admin-controls="" data-kb-design=""
    data-kb-layout="" data-panel-open={split&&!!selected}>
    <div className="kb-layout"><div className="kb-main-column">
    <section className="admin-glass uadmin-surface" aria-labelledby={filtersId}>
      <h2 className="uadmin-heading" id={filtersId}><ListFilter aria-hidden="true"/>Filters</h2>
      <form className="aud-filters" aria-label="Audit filters" onSubmit={apply}>
        <div className="qa-field aud-search">
          <label htmlFor={searchId}>Search</label>
          <div className="qa-input kb-search"><Search aria-hidden="true"/>
            <input id={searchId} type="search" name="q" maxLength={100} placeholder="Action or resource ID"/>
          </div>
        </div>
        <KnowledgeSelect label="Category" options={[{value:"",label:"All categories"},...categories.map(item=>({value:item,label:item}))]}
          value={category} change={value=>{setCategory(value);setAction("");}} icon={<Layers aria-hidden="true"/>}/>
        <KnowledgeSelect label="Action" options={[{value:"",label:"All actions"},...actions.filter(item=>!category||item.category===category)
          .map(item=>({value:item.code,label:item.label}))]} value={action} change={setAction} icon={<History aria-hidden="true"/>}/>
        <div className="qa-field aud-actor">
          <label htmlFor={actorId}>Actor ID</label>
          <div className="qa-input"><UserRound aria-hidden="true"/>
            <input id={actorId} name="actor" maxLength={36} placeholder="Actor UUID"/>
          </div>
        </div>
        <AcademicDateField label="From" value={from} change={setFrom}/>
        <AcademicDateField label="To" value={to} change={setTo}/>
        <input type="hidden" name="category" value={category}/>
        <input type="hidden" name="action" value={action}/>
        <input type="hidden" name="from" value={from}/>
        <input type="hidden" name="to" value={to}/>
        <button type="submit" className="qa-apply uadmin-inline"><SlidersHorizontal aria-hidden="true"/>Apply filters</button>
      </form>
    </section>
    <section className="admin-glass uadmin-surface" aria-labelledby={recordsId}>
      <h2 className="uadmin-heading" id={recordsId}><ClipboardList aria-hidden="true"/>Audit Records</h2>
      {error && <div className="uadmin-empty"><p role="alert">{error}</p>
        <button className="admin-pill qa-choice" onClick={() => navigate(selection.filters)}>Reload first page</button></div>}
      {!page && !error && !detailError && <p className="uadmin-empty" role="status">Loading audit history…</p>}
      {page && <>
      {!page.items.length ? <p className="pilot-overview-empty">{selection.filters
        ? "No audit records match these filters." : "No administrative activity has been recorded yet."}</p>
        : <div className="kb-table-scroll" role="region" aria-label="Audit records" tabIndex={0}>
          <table className="kb-table aud-table">
            <thead><tr>{["Date (MYT)", "Category", "Action", "Affected resource", "Actor", "Details"].map(name =>
              <th key={name} scope="col">{name}</th>)}</tr></thead>
            <tbody>{page.items.map(item => <tr key={item.id} data-selected={selected?.id === item.id}>
              <td><time dateTime={item.occurred_at}>{timestamp(item.occurred_at)}</time></td>
              <td>{item.category}</td><td>{item.action_label}</td><td>{item.resource ?? notAvailable}</td>
              <td title={item.actor_id ?? undefined}>{item.actor_id ? "…" + item.actor_id.slice(-8) : item.actor_role ? label(item.actor_role) : notAvailable}</td>
              <td><button className="admin-pill qa-choice" aria-expanded={selected?.id === item.id} aria-controls={drawerId} aria-haspopup="dialog"
                aria-label={"View details for " + item.id} onClick={() => show(item.id)}>View details</button></td>
            </tr>)}</tbody>
          </table>
        </div>}
      {(currentPage > 1 || page.next_cursor) && <div className="uadmin-pagination">
        <button className="admin-pill qa-choice" disabled={currentPage === 1}
          onClick={() => navigate(selection.filters, selection.cursors.slice(0, -1))}><ChevronLeft aria-hidden="true"/>Previous</button>
        <span>Page {currentPage}</span>
        <button className="admin-pill qa-choice" disabled={!page.next_cursor} onClick={() => {
          if (page.next_cursor) navigate(selection.filters,
            [...selection.cursors.slice(0, -1), page.page_cursor, page.next_cursor]);
        }}>Next<ChevronRight aria-hidden="true"/></button>
      </div>}
      </>}
    </section>
    </div><div className="kb-side-slot">
      <KnowledgeDrawer kind="source" open={!!selected} split={split} id={drawerId}
        title={record?.action_label ?? "Audit record"} description="Read-only record" locked={false} close={closeDetails}>
        {detailError && <p className="uadmin-drawer-message" role="alert">{detailError}</p>}
        {selected && !record && !detailError && <p className="uadmin-drawer-message" role="status">Loading audit details…</p>}
        {record && <RecordDetails record={record}/>}
      </KnowledgeDrawer>
    </div></div>
  </div>;
}
