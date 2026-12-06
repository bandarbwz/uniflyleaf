import {adminHref} from "./UniversityAdminShell";
import {useEffect, useState, type ReactNode} from "react";
import {ArrowUpRight, ChartNoAxesColumn, CircleCheck, CircleHelp, FileText, Layers, MessageSquare, Users} from "lucide-react";
import {AnimatedNumber,TrendIndicator} from "./AdminOverviewCharts";
import {AnalyticsActivity,AnalyticsOutcomes,type Activity,type Counts,type OutcomeCounts} from "./QuestionsAnalyticsCharts";
import {analyticsQuery,defaultFilters,formatDay,QuestionsAnalyticsFilters,type AnalyticsFilters,type Bucket} from "./QuestionsAnalyticsFilters";
import {QuestionsAnalyticsDetails,type DetailView} from "./QuestionsAnalyticsDetails";
import {useAdminCardMotion} from "./useAdminCardMotion";

const outcomes = {
  answered: "Answered",
  insufficient_evidence: "Insufficient Evidence",
  missing_knowledge: "Missing Knowledge",
  technical_failure: "Technical Failure",
  source_conflict: "Conflicting Sources",
  verification_failed: "Verification Failed",
  outcome_unavailable: "Outcome Unavailable",
  expired: "Request Expired",
  other_failure: "Other Failure",
  in_progress: "In Progress",
  academic_context_required: "Academic Context Required",
  nonacademic: "Non-academic Message",
} as const;
export type Outcome = keyof typeof outcomes;
export type QuestionRecord = {id:string;date:string;status:Outcome;draft_id:string|null;
 topic?:string|null;original_language?:string|null;summary?:string|null;translation?:string|null};
type ClassificationCount={label:string;count:number};
export type Analytics = {
 period:{from:string;to:string;bucket:Bucket};
 counts:Counts;
 outcomes?:OutcomeCounts;
 language_coverage?:{eligible:number;classified:number;unclassified:number};
 activity:Activity[];
 records:QuestionRecord[];
 attention:QuestionRecord[];
 topics?:ClassificationCount[];
 languages?:ClassificationCount[];
 next_cursor:string|null;
 can_create_draft:boolean;
};

const statuses=[
 {value:"all",label:"All Statuses"},{value:"knowledge_gap",label:"Knowledge Gaps"},
 ...Object.entries(outcomes)
  .map(([value,label])=>({value,label})),
];
const unclassified="Not Yet Classified";
const privateQuestion="Question text withheld for privacy";

const reasons: Partial<Record<Outcome, string>> = {
  insufficient_evidence: "Available sources did not provide enough evidence.",
  missing_knowledge: "No university knowledge was available to search.",
  technical_failure: "The answer or review service could not complete the request.",
  source_conflict: "Available sources give conflicting information.",
  verification_failed: "The answer could not be verified.",
  outcome_unavailable: "The original outcome is unavailable.",
  expired: "The request expired before completion.",
  other_failure: "The request did not complete.",
  academic_context_required: "The academic programme or intake needs confirmation.",
  nonacademic: "This message did not require a university knowledge answer.",
};

function Metric({label,value,detail,tone,icon}:{
 label:string;value:number|string;detail?:string;tone:string;icon:ReactNode;
}){
 return <div className="admin-glass admin-metric qa-metric" data-tone={tone} data-admin-card-motion="tilt">
  <dt><span className="admin-metric-icon">{icon}</span>{label}</dt>
  <dd>{typeof value==="number"?<AnimatedNumber value={value}/>:value}</dd>
  {detail&&<dd className="admin-metric-caption">{detail}</dd>}
  {label==="Questions Received"&&typeof value==="number"&&<dd className="admin-metric-trend">
   <TrendIndicator current={value}/>
  </dd>}
 </div>;
}

export function QuestionsAnalytics({load,createDraft,loadMemberships}:{
 load:(query:string)=>Promise<Analytics>;
 createDraft:(requestId:string)=>Promise<{id:string;status:"draft"}>;
 loadMemberships?:()=>Promise<number>;
}){
 const surface=useAdminCardMotion<HTMLDivElement>();
 const [filters,setFilters]=useState(defaultFilters);
 const [fields,setFields]=useState(defaultFilters);
 const [data,setData]=useState<Analytics|null>(null);
 const [error,setError]=useState("");
 const [attempt,setAttempt]=useState(0);
 const [drafts,setDrafts]=useState<Record<string,string>>({});
 const [draftBusy,setDraftBusy]=useState("");
 const [draftError,setDraftError]=useState("");
 const [memberships,setMemberships]=useState<number|null>(null);
 const [membershipError,setMembershipError]=useState(false);
 const [dialog,setDialog]=useState<{detail:DetailView;open:boolean}|null>(null);

 useEffect(()=>{
  let active=true;
  load(analyticsQuery(filters)).then(result=>{
   if(active)setData(result);
  },()=>{if(active)setError("Questions Analytics could not be loaded. Check your access and filters, then try again.");});
  return ()=>{active=false;};
 },[load,filters,attempt]);

 useEffect(()=>{
  if(!loadMemberships)return;
  let active=true;
  loadMemberships().then(value=>{if(active)setMemberships(value);},()=>{if(active)setMembershipError(true);});
  return ()=>{active=false;};
 },[loadMemberships]);

 function apply(next:AnalyticsFilters){
  setData(null);setError("");setDialog(null);setDraftError("");
  setFilters({...next,q:next.q.trim()});
 }
 function show(detail:DetailView){setDraftError("");setDialog({detail,open:true});}
 async function saveDraft(record:QuestionRecord){
  setDraftBusy(record.id);setDraftError("");
  try{
   const result=await createDraft(record.id);
   setDrafts(current=>({...current,[record.id]:result.id}));
  }catch{setDraftError("The draft could not be saved. Confirm your permissions and that this question is still eligible.");}
  finally{setDraftBusy("");}
 }
 function draftAction(record:QuestionRecord){
  const draft=record.draft_id||drafts[record.id];
  if(draft)return <a className="admin-pill" href={adminHref("knowledge")+"&draft="+encodeURIComponent(draft)}>Open Knowledge Base draft</a>;
  if(!data?.can_create_draft||!["missing_knowledge","insufficient_evidence"].includes(record.status))return null;
  return <button type="button" className="admin-pill" disabled={!!draftBusy} onClick={()=>void saveDraft(record)}>
   {draftBusy===record.id?"Saving…":"Add Missing Knowledge"}
  </button>;
 }

 const counts=data?.counts;
 const rate=counts?.received?(counts.answered/counts.received*100).toFixed(1)+"%":"—";
 const suggestions=[...new Set([
  ...(data?.records.flatMap(record=>[outcomes[record.status],record.date])??[]),
  ...(data?.topics?.map(row=>row.label)??[]),...(data?.languages?.map(row=>row.label)??[]),
 ])];
 return <div ref={surface} className="qa-design" data-qa-polish="">
  <QuestionsAnalyticsFilters value={fields} period={data?.period} setValue={setFields}
   apply={()=>apply(fields)} reset={()=>{setFields(defaultFilters);apply(defaultFilters);}}
   options={statuses} suggestions={suggestions} loading={!data&&!error}/>
  {error&&<div className="admin-glass qa-message"><p role="alert">{error}</p>
   <button type="button" className="admin-pill" onClick={()=>{setError("");setAttempt(i=>i+1);}}>Retry analytics</button></div>}
  {!data&&!error&&<p className="qa-loading" role="status">Loading questions analytics…</p>}
  {data&&counts&&<>
   <dl className="admin-metrics qa-metrics" aria-label="Question metrics">
    <Metric label="Questions Received" value={counts.received} detail="Accepted requests" tone="blue" icon={<MessageSquare aria-hidden="true"/>}/>
    <Metric label="Successfully Answered" value={counts.answered} tone="green" icon={<CircleCheck aria-hidden="true"/>}/>
    <Metric label="Unanswered (Knowledge)" value={counts.missing_knowledge+counts.insufficient_evidence}
     detail={counts.missing_knowledge+" missing knowledge · "+counts.insufficient_evidence+" insufficient evidence"}
     tone="amber" icon={<CircleHelp aria-hidden="true"/>}/>
    <Metric label="Answer Rate" value={rate} detail="Answers ÷ accepted requests" tone="violet" icon={<ChartNoAxesColumn aria-hidden="true"/>}/>
   </dl>
   <div className="qa-chart-grid">
    <AnalyticsActivity activity={data.activity} bucket={data.period.bucket} onDetails={()=>show({kind:"activity"})}/>
    <AnalyticsOutcomes counts={counts} outcomes={data.outcomes} onOpen={group=>show({kind:"outcome",group})}/>
   </div>
   <div className="qa-support-grid">
    <section className="admin-glass qa-panel" aria-labelledby="qa-topics-heading">
     <header className="qa-panel-heading"><Layers aria-hidden="true"/><div><h2 id="qa-topics-heading">Top Topics</h2></div>
      <button className="admin-pill qa-view" type="button" onClick={()=>show({kind:"topics"})}>View details</button>
     </header>
     {data.topics?.length?<ul className="qa-gap-list">{data.topics.slice(0,3).map(topic=>
      <li key={topic.label}><span>{topic.label}</span><strong>{topic.count}</strong></li>)}</ul>:
      <p className="qa-empty">Topic classification data is not available yet.</p>}
     <button type="button" className="qa-text-button" onClick={()=>show({kind:"languages"})}>Question Languages<ArrowUpRight aria-hidden="true"/></button>
    </section>
    <section className="admin-glass qa-panel" aria-labelledby="qa-students-heading">
     <header className="qa-panel-heading"><Users aria-hidden="true"/><div><h2 id="qa-students-heading">Student Activity</h2></div></header>
     {!loadMemberships||membershipError?<p className="qa-empty">Membership data is unavailable.</p>:
      memberships===null?<p className="qa-empty" role="status">Loading memberships…</p>:
      <p className="qa-memberships"><strong><AnimatedNumber value={memberships}/></strong>Current active memberships</p>}
    </section>
    <section className="admin-glass qa-panel" aria-labelledby="qa-records-heading">
     <header className="qa-panel-heading"><FileText aria-hidden="true"/><div><h2 id="qa-records-heading">Recent Student Questions</h2>
      <p>Latest records matching your filters.</p></div>
      <button type="button" className="admin-pill qa-view" onClick={()=>show({kind:"records"})}>View all<ArrowUpRight aria-hidden="true"/></button>
     </header>
     {data.records.length?<ul className="qa-recent-list">{data.records.slice(0,1).map(record=><li key={record.id}>
      <span>{record.translation||record.summary||privateQuestion}<small>{record.topic||unclassified}
       {(record.translation||record.summary)&&" · "+(record.translation?"Verified English rendering":"Generalized intent summary")}</small></span>
      <time dateTime={record.date}>{formatDay(record.date)}</time>
      <span className="qa-status" data-status={record.status}>{outcomes[record.status]}</span>
     </li>)}</ul>:<p className="qa-empty">No records match these filters.</p>}
     <button type="button" className="qa-text-button" onClick={()=>show({kind:"attention"})}>Unanswered Questions<ArrowUpRight aria-hidden="true"/></button>
    </section>
   </div>
   {dialog&&<QuestionsAnalyticsDetails key={dialog.detail.kind==="outcome"?dialog.detail.group:dialog.detail.kind}
    detail={dialog.detail} open={dialog.open} close={()=>setDialog({...dialog,open:false})}
    data={data} filters={filters} load={load} outcomes={outcomes} reasons={reasons}
    draftAction={draftAction} draftError={draftError} unclassified={unclassified} privateQuestion={privateQuestion}/>}
  </>}
 </div>;
}
