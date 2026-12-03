import {useEffect, useState, type FormEvent} from "react";
import {Layers} from "lucide-react";
import {academicKinds, type AcademicData, type AcademicEntry, type Kind} from "./AcademicCatalog";
import {KnowledgeSelect} from "./KnowledgeBaseControls";
import type {Request} from "./KnowledgeBase";

export type Scope = {student_audience?:string;confirmed:boolean;legacy:boolean;targets:string[];labels:{id:string;name:string;kind:Kind}[]};
const modes=[{value:"",label:"Choose the scope"},{value:"university",label:"Entire university"},
  {value:"specific",label:"Specific academic entities"}];

export function AcademicScope({scope, revision, writable, path, request, catalogue, changed, officialControls=false}: {
  scope: Scope; revision?: number; writable: boolean; path: string; request: Request;
  catalogue?: Request; changed: () => void; officialControls?:boolean;
}) {
  const [mode,setMode]=useState(scope.targets.length?"specific":scope.confirmed?"university":"");
  const [audience,setAudience]=useState(scope.student_audience ?? "all");
  const audiences=[{value:"all",label:"All students"},{value:"local",label:"Local students"},{value:"international",label:"International students"}];
  const [targets,setTargets]=useState(scope.targets);
  const [choices,setChoices]=useState<AcademicEntry[]>([]);
  const [choiceError,setChoiceError]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [editing,setEditing]=useState(!scope.confirmed && !scope.legacy);
  const primary=officialControls?"qa-apply kb-action":"pilot-primary";
  const secondary=officialControls?"admin-pill kb-action":"pilot-control";
  useEffect(()=>{
    if(!writable || !editing || mode!=="specific" || !catalogue)return;
    let active=true;
    setChoiceError("");
    catalogue<AcademicData>("").then(data=>{if(active)setChoices(data.entries.filter(item=>item.selectable));},
      ()=>{if(active)setChoiceError("Academic Catalog viewing permission is needed to select an entity.");});
    return ()=>{active=false;};
  },[writable,editing,mode,catalogue]);

  async function save(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if(!mode || busy)return;
    if(mode==="specific" && !targets.length){setError("Select at least one academic entity.");return;}
    const confirmed=new FormData(event.currentTarget).get("confirm")==="on";
    setBusy(true);setError("");
    try {
      await request(path+"/scope",{mode,student_audience:audience,targets:mode==="specific"?targets:[],revision,confirmed});
      setEditing(false);changed();
    } catch(cause) {setError(cause instanceof Error?cause.message:"The academic scope could not be saved.");}
    finally {setBusy(false);}
  }

  return <section className="pilot-knowledge-workflow" aria-label="Academic scope">
    <h3>Academic scope</h3>
    {scope.legacy ? <p>Legacy university-wide scope</p> : !scope.confirmed ? <p>Scope not confirmed</p> :
      scope.labels.length ? <ul>{scope.labels.map(item=><li key={item.id}>{academicKinds[item.kind]} · {item.name}</li>)}</ul>
        : <p>Entire university</p>}
    {scope.confirmed&&<p>Student eligibility · {audiences.find(option=>option.value===(scope.student_audience??"all"))?.label}</p>}
    {writable && !editing && <button className={secondary} onClick={()=>setEditing(true)}>Edit academic scope</button>}
    {writable && editing && <form className="pilot-event-editor pilot-academic-editor" onSubmit={event=>void save(event)}>
      {officialControls?<KnowledgeSelect label="Applicable scope" value={mode} change={setMode}
        options={modes} icon={<Layers aria-hidden="true"/>} disabled={busy}/>:
      <label>Applicable scope <select value={mode} required onChange={event=>setMode(event.target.value)}>
        <option value="">Choose the scope</option><option value="university">Entire university</option>
        <option value="specific">Specific academic entities</option>
      </select></label>}
      <KnowledgeSelect label="Student eligibility" value={audience} change={setAudience} options={audiences}
        icon={<Layers aria-hidden="true"/>} disabled={busy}/>
      {mode==="specific"&&<>
        {choiceError && <p className="pilot-notice" role="alert">{choiceError}</p>}
        {!choiceError&&choices.length===0&&<p>No selectable academic entries.</p>}
        {choices.map(item=><label key={item.id} className="pilot-knowledge-confirm">
          <input type="checkbox" checked={targets.includes(item.id)} onChange={event=>setTargets(current=>event.target.checked
            ? [...current,item.id] : current.filter(id=>id!==item.id))}/>
          {academicKinds[item.kind]} · {item.name}{item.parent_id && " · "+(choices.find(parent=>parent.id===item.parent_id)?.name || "")}
        </label>)}
      </>}
      <label className="pilot-knowledge-confirm"><input type="checkbox" name="confirm" required/> Confirm applicability</label>
      {error&&<p role="alert" className="pilot-notice">{error}</p>}
      <div className="pilot-row"><button className={primary} disabled={busy||(officialControls&&!mode)}>Save academic scope</button>
        {scope.confirmed&&<button type="button" className={secondary} disabled={busy} onClick={()=>setEditing(false)}>Cancel</button>}
      </div>
    </form>}
  </section>;
}
