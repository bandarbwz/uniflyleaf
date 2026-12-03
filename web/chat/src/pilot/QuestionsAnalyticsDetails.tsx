import {useEffect, useId, useRef, useState, type ReactNode} from "react";
import {X} from "lucide-react";
import {analyticsPeriodLabel, outcomeLabel, type OutcomeGroup} from "./QuestionsAnalyticsCharts";
import {analyticsQuery, formatDay, type AnalyticsFilters} from "./QuestionsAnalyticsFilters";
import type {Analytics, Outcome, QuestionRecord} from "./QuestionsAnalytics";

export type DetailView =
 | {kind:"records"|"attention"|"languages"|"topics"|"activity"}
 | {kind:"outcome";group:OutcomeGroup};

const labels:Record<Exclude<DetailView["kind"],"outcome">,string>={
 records:"Question records",attention:"Unanswered Questions",languages:"Question Languages",topics:"Top Topics",activity:"Question Activity details",
};

type Props={
 detail:DetailView;open:boolean;close:()=>void;data:Analytics;filters:AnalyticsFilters;load:(query:string)=>Promise<Analytics>;
 outcomes:Record<Outcome,string>;reasons:Partial<Record<Outcome,string>>;draftAction:(record:QuestionRecord)=>ReactNode;
 draftError:string;unclassified:string;privateQuestion:string;
};

export function QuestionsAnalyticsDetails(props:Props){
 const {detail,open,close,data,draftError,draftAction,reasons,unclassified}=props;
 const ref=useRef<HTMLDialogElement>(null);
 const closeButton=useRef<HTMLButtonElement>(null);
 const opener=useRef<HTMLElement|null>(null);
 const heading=useId();
 const title=detail.kind==="outcome"?outcomeLabel(detail.group):labels[detail.kind];
 const polished=detail.kind==="records"||detail.kind==="topics"?detail.kind:undefined;
 useEffect(()=>{
  const dialog=ref.current;
  if(!dialog)return;
  if(open&&!dialog.open){
   opener.current=document.activeElement instanceof HTMLElement?document.activeElement:null;
   dialog.showModal();
   closeButton.current?.focus();
  }else if(!open&&dialog.open){
   dialog.close();
   opener.current?.focus();
  }
 },[open]);
 const missing=data.counts.missing_knowledge;
 const insufficient=data.counts.insufficient_evidence;
 const classifications=detail.kind==="topics"?data.topics:data.languages;
 return <dialog ref={ref} className="qa-dialog" data-polished-dialog={polished} aria-labelledby={heading}
  onCancel={event=>{event.preventDefault();close();}}
  onClick={event=>{if(event.target===event.currentTarget)close();}}>
  <div className="qa-dialog-frame">
   <header><h2 id={heading}>{title}</h2>
    <button ref={closeButton} type="button" className="qa-close" aria-label="Close details" onClick={close}><X aria-hidden="true"/></button></header>
   <div className="qa-dialog-content">
    {detail.kind==="topics"||detail.kind==="languages"?<>
     <p>{detail.kind==="topics"?"Only academic topics with an available classification are shown.":
      "Language is measured independently of topic for retained university question records."} The original question stays private.</p>
     {detail.kind==="languages"&&data.language_coverage&&<p>
      {data.language_coverage.classified} of {data.language_coverage.eligible} retained university records classified
      {data.language_coverage.unclassified>0&&" · "+data.language_coverage.unclassified+" not classified"}.
     </p>}
     {classifications?.length?<ul className="qa-gap-list">{classifications.map(item=>
      <li key={item.label}><span>{item.label}</span><strong>{item.count}</strong></li>)}</ul>:
      <p className="qa-empty">{unclassified}</p>}
    </>:
    detail.kind==="activity"?<div className="qa-table-scroll" tabIndex={0} role="region" aria-label="Activity counts">
     <table className="qa-table"><thead><tr><th scope="col">Period (MYT)</th><th scope="col">Accepted requests</th><th scope="col">Successful answers</th></tr></thead>
     <tbody>{[...data.activity].reverse().map(row=><tr key={row.date}>
      <th scope="row">{analyticsPeriodLabel(row,data.period.bucket)}</th><td>{row.received}</td><td>{row.answered}</td>
     </tr>)}</tbody></table>
    </div>:
    detail.kind==="attention"?<>
     <p>Missing Knowledge: {missing} · Insufficient Evidence: {insufficient}</p>
     <p>Technical failures in this period: {data.counts.technical_failure}.</p>
     {draftError&&<p className="qa-message" role="alert">{draftError}</p>}
     {data.attention.length?<ul className="qa-gap-list">{data.attention.map(record=><li key={record.id}>
      <div><strong>{props.outcomes[record.status]}</strong><p>{formatDay(record.date)} · {reasons[record.status]}</p></div>
      {draftAction(record)}
     </li>)}</ul>:<p className="qa-empty">No retained knowledge gaps need review in this date range.</p>}
    </>:
    detail.kind==="outcome"&&detail.group==="other"?<p>Other outcomes group accepted requests outside the four reported categories.
     Individual statuses are available in the question records when the associated records are retained.</p>:
    <RecordPages {...props} status={detail.kind==="outcome"&&detail.group!=="other"?detail.group:undefined}/>}
   </div>
  </div>
 </dialog>;
}

function RecordPages({status,open,data,filters,load,outcomes,reasons,draftAction,draftError,unclassified,privateQuestion}:
 Props & {status?:Exclude<OutcomeGroup,"other">}){
 const [pages,setPages]=useState<(string|null)[]>([null]);
 const [response,setResponse]=useState<Analytics|null>(null);
 const [failure,setFailure]=useState(false);
 const [attempt,setAttempt]=useState(0);
 const cursor=pages.at(-1);
 const readSeparately=!!cursor||!!status;
 useEffect(()=>{
  if(!open||!readSeparately)return;
  let active=true;
  const query=analyticsQuery(status?{...filters,status,q:""}:filters,cursor);
  load(query).then(value=>{if(active)setResponse(value);},()=>{if(active)setFailure(true);});
  return ()=>{active=false;};
 },[open,readSeparately,filters,status,cursor,load,attempt]);
 const result=readSeparately?response:data;
 function page(next:(string|null)[]){
  setResponse(null);setFailure(false);setPages(next);
 }
 return <>
  <p>Search uses dates, outcome labels, languages, and approved academic intent summaries. An English rendering is shown only when a verified equivalent exists. A generalized intent summary is not a translation. Other text is withheld. Original question text stays private.</p>
  {draftError&&<p className="qa-message" role="alert">{draftError}</p>}
  {failure?<><p role="alert">Question records could not be loaded.</p>
   <button className="admin-pill" type="button" onClick={()=>{setFailure(false);setAttempt(i=>i+1);}}>Retry records</button></>:
   !result?<p className="qa-empty" role="status">Loading question records…</p>:
   result.records.length?<div className="qa-table-scroll" role="region" aria-label="Recent question records" tabIndex={0}>
    <table className="qa-table qa-record-table">
     <thead><tr>{["Question","Date (MYT)","Topic","Language","Status","Reason","Knowledge Draft"].map(label=><th key={label} scope="col">{label}</th>)}</tr></thead>
     <tbody>{result.records.map(record=><tr key={record.id}>
      <td>{record.translation||record.summary||privateQuestion}
       {(record.translation||record.summary)&&<small> · {record.translation?"Verified English rendering":"Generalized intent summary"}</small>}</td><td><time dateTime={record.date}>{formatDay(record.date)}</time></td>
      <td>{record.topic||unclassified}</td><td>{record.original_language||unclassified}</td>
      <td><span className="qa-status" data-status={record.status}>{outcomes[record.status]}</span></td>
      <td>{reasons[record.status]||"—"}</td><td>{draftAction(record)||"—"}</td>
     </tr>)}</tbody>
    </table>
   </div>:<p className="qa-empty">No records match these filters.</p>}
  {(pages.length>1||result?.next_cursor)&&<nav className="qa-page-controls" aria-label="Question records pages">
   <button className="admin-pill" type="button" disabled={pages.length<2} onClick={()=>page(pages.slice(0,-1))}>Previous</button>
   <span>Page {pages.length}</span>
   <button className="admin-pill" type="button" disabled={!result?.next_cursor} onClick={()=>{
    if(result?.next_cursor)page([...pages,result.next_cursor]);
   }}>Next</button>
  </nav>}
 </>;
}
