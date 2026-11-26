import {useId, useLayoutEffect, useRef, useState, type KeyboardEvent} from "react";
import {ChartNoAxesColumn, ClipboardCheck} from "lucide-react";
import {formatDay, type Bucket} from "./QuestionsAnalyticsFilters";
import type {Outcome} from "./QuestionsAnalytics";

export type Activity = {date:string;received:number;answered:number};
export type Counts = {received:number;answered:number;missing_knowledge:number;insufficient_evidence:number;technical_failure:number};
export type OutcomeGroup = Outcome|"other";
export type OutcomeCounts = Partial<Record<Outcome,number>>;
const compactDay=new Intl.DateTimeFormat("en-MY",{day:"numeric",month:"short",timeZone:"UTC"});
const compactMonth=new Intl.DateTimeFormat("en-MY",{month:"short",year:"2-digit",timeZone:"UTC"});
const percent=new Intl.NumberFormat("en-MY",{style:"percent",minimumFractionDigits:1,maximumFractionDigits:1});
const descriptions: Record<OutcomeGroup,string>={
 answered:"Successful answers",missing_knowledge:"Missing knowledge",insufficient_evidence:"Insufficient evidence",
 technical_failure:"Technical failures",source_conflict:"Conflicting sources",verification_failed:"Verification failed",
 outcome_unavailable:"Outcome unavailable",expired:"Request expired",other_failure:"Other failure",
 in_progress:"In progress",academic_context_required:"Academic context required",nonacademic:"Non-academic messages",
 other:"Other outcomes",
};
const coreOutcomes=["answered","missing_knowledge","insufficient_evidence","technical_failure"] as const;
const palette: Partial<Record<OutcomeGroup,string>>={
 answered:"blue",missing_knowledge:"amber",insufficient_evidence:"violet",technical_failure:"rose",
 source_conflict:"amber",verification_failed:"rose",academic_context_required:"violet",in_progress:"blue",
};

export function analyticsPeriodLabel(point:Activity,bucket:Bucket,compact=false){
 return (bucket==="week"&&!compact?"Week of ":"")+formatDay(point.date,bucket==="month"?compactMonth:compact?compactDay:undefined);
}

function usePlotSize(){
 const ref=useRef<SVGSVGElement>(null);
 const [size,setSize]=useState({width:620,height:146});
 useLayoutEffect(()=>{
  const node=ref.current;
  if(!node)return;
  function measure(){
   if(!node)return;
   const {width:w,height:h}=node.getBoundingClientRect();
   const width=Math.round(w),height=Math.round(h);
   if(width<160||height<90)return;
   setSize(previous=>previous.width===width&&previous.height===height?previous:{width,height});
  }
  measure();
  if(typeof ResizeObserver==="undefined")return;
  const observer=new ResizeObserver(measure);
  observer.observe(node);
  return ()=>observer.disconnect();
 },[]);
 return {ref,...size};
}

export function AnalyticsActivity({activity,bucket,onDetails}:{
 activity:Activity[];bucket:Bucket;onDetails:()=>void;
}){
 return <section className="admin-glass qa-panel qa-activity" aria-labelledby="qa-activity-title">
  <header className="qa-panel-heading"><ChartNoAxesColumn aria-hidden="true"/><div><h2 id="qa-activity-title">Question Activity</h2>
   <p>Accepted requests and successful answers over time.</p></div>
   <button type="button" className="admin-pill qa-view" onClick={onDetails} disabled={!activity?.length}>{bucket==="day"?"Daily counts":"Period counts"}</button>
  </header>
  {activity?.length?<ActivityPlot activity={activity} bucket={bucket}/>:
   <p className="qa-empty" role="status">Question activity is unavailable.</p>}
 </section>;
}

function ActivityPlot({activity,bucket}:{activity:Activity[];bucket:Bucket}){
 const clip=useId(),gradient=useId(),summary=useId();
 const {ref,width,height}=usePlotSize();
 const [hover,setHover]=useState<number|null>(null);
 const [focused,setFocused]=useState(false);
 const [cursor,setCursor]=useState(0);
 const last=activity.length-1;
 const index=Math.min(last,Math.max(0,hover??cursor));
 const active=hover!==null||focused;
 const point=activity[index];
 const max=Math.max(1,...activity.map(row=>Math.max(row.received,row.answered)));
 const step=Math.max(1,Math.ceil(max/4));
 const topValue=max<4?max:4*step;
 const left=Math.max(29,String(topValue).length*8+10),right=width-27,top=11,bottom=height-23;
 const x=(i:number)=>last?left+i*(right-left)/last:(left+right)/2;
 const y=(value:number)=>bottom-value*(bottom-top)/topValue;
 const ticks=Array.from({length:topValue/step+1},(_,i)=>i*step);
 const labelStep=Math.max(1,Math.ceil(activity.length/Math.max(2,Math.floor((right-left)/65))));
 const values=(row:Activity)=>analyticsPeriodLabel(row,bucket)+" · "+row.received+" accepted · "+row.answered+" answered";
 const path=(series:"received"|"answered")=>activity.map((row,i)=>(i===0?"M":"L")+x(i)+" "+y(row[series])).join(" ");
 const outline=path("received");
 function navigate(event:KeyboardEvent<HTMLDivElement>){
  const next=event.key==="Home"?0:event.key==="End"?last:
   ["ArrowRight","ArrowUp"].includes(event.key)?index+1:["ArrowLeft","ArrowDown"].includes(event.key)?index-1:null;
  if(next===null)return;
  event.preventDefault();setHover(null);setCursor(Math.max(0,Math.min(last,next)));
 }
 function pointerIndex(clientX:number,node:HTMLDivElement){
  const box=node.getBoundingClientRect();
  const here=(clientX-box.left)*width/box.width;
  return Math.min(last,Math.max(0,Math.round((here-left)/(right-left)*last)));
 }
 return <div className="qa-activity-body">
  <div className="qa-plot" role="slider" tabIndex={0} aria-label="Question Activity date"
   aria-valuemin={1} aria-valuemax={activity.length} aria-valuenow={index+1} aria-valuetext={values(point)}
   onFocus={()=>setFocused(true)} onBlur={()=>setFocused(false)} onKeyDown={navigate}
   onPointerMove={event=>{if(event.pointerType==="mouse")setHover(pointerIndex(event.clientX,event.currentTarget));}}
   onPointerDown={event=>{
    if(event.pointerType==="mouse")return;
    setHover(null);setCursor(pointerIndex(event.clientX,event.currentTarget));
    event.currentTarget.focus({preventScroll:true});
   }} onPointerLeave={()=>setHover(null)}>
   <svg ref={ref} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
    <defs><clipPath id={clip}><rect className="admin-chart-reveal" width={width} height={height}/></clipPath>
     <linearGradient id={gradient} x2="0" y2="1"><stop stopColor="currentColor" stopOpacity=".23"/>
      <stop offset="1" stopColor="currentColor" stopOpacity="0"/></linearGradient></defs>
    {ticks.map(tick=><g key={tick}><line className="admin-chart-guide" x1={left} x2={right} y1={y(tick)} y2={y(tick)}/>
     <text x={left-8} y={y(tick)+4} textAnchor="end">{tick}</text></g>)}
    <g clipPath={"url(#"+clip+")"}>
     {last>0&&<path className="qa-received" fill={"url(#"+gradient+")"} d={outline+" L"+right+" "+bottom+" H"+left+" Z"}/>}
     <path className="qa-activity-line qa-received" fill="none" d={outline}/>
     <path className="qa-activity-line qa-answered" fill="none" d={path("answered")}/>
     {(activity.length<=31?activity:[]).map((row,i)=><g key={row.date}>
      <circle className="qa-received" data-outline={row.received===row.answered} cx={x(i)} cy={y(row.received)} r={row.received===row.answered?4:3}/>
      <circle className="qa-answered" cx={x(i)} cy={y(row.answered)} r="2.4"/>
     </g>)}
    </g>
    {active&&<g><line className="admin-chart-cursor" x1={x(index)} x2={x(index)} y1={top} y2={bottom}/>
     <circle className="qa-received" data-outline="true" cx={x(index)} cy={y(point.received)} r="5"/>
     <circle className="qa-answered" cx={x(index)} cy={y(point.answered)} r="3"/></g>}
    {activity.map((row,i)=>(i===last||i%labelStep===0&&last-i>=labelStep)?<text key={row.date} x={x(i)}
     y={height-5} textAnchor="middle">{analyticsPeriodLabel(row,bucket,true)}</text>:null)}
   </svg>
  </div>
  <div id={summary} className="qa-chart-caption" data-active={active}>
   {active?values(point):activity.some(row=>row.received)?"Hover or use the arrow keys for exact counts.":"No accepted requests in this period."}
  </div>
  <div className="qa-activity-legend"><span><i className="qa-received"/>Accepted requests</span><span><i className="qa-answered"/>Successful answers</span></div>
 </div>;
}

export function AnalyticsOutcomes({counts,outcomes,onOpen}:{counts:Counts;outcomes?:OutcomeCounts;onOpen:(group:OutcomeGroup)=>void}){
 const revealId=useId();
 const [hover,setHover]=useState<OutcomeGroup|null>(null);
 const [focus,setFocus]=useState<OutcomeGroup|null>(null);
 const active=hover??focus;
 const slices:{key:OutcomeGroup;count:number}[]=coreOutcomes.map(key=>({key,count:outcomes?outcomes[key]??0:counts[key]}));
 if(outcomes){
  for(const key of Object.keys(descriptions) as OutcomeGroup[]){
   if(key==="other"||(coreOutcomes as readonly OutcomeGroup[]).includes(key))continue;
   const count=outcomes[key];
   if(count)slices.push({key,count});
  }
 }else{
  // Older local snapshots lack details beyond their headline counts.
  const rest=counts.received-slices.reduce((total,slice)=>total+slice.count,0);
  if(rest>0)slices.push({key:"other",count:rest});
 }
 const selected=slices.find(s=>s.key===active);
 const ratio=(count:number)=>counts.received?count/counts.received:0;
 const tooltip=(slice:typeof slices[number])=>descriptions[slice.key]+": "+slice.count+" ("+percent.format(ratio(slice.count))+")";
 const showRing=counts.received>0;
 let offset=0;
 return <section className="admin-glass qa-panel qa-outcomes" aria-labelledby="qa-outcomes-title">
  <header className="qa-panel-heading"><ClipboardCheck aria-hidden="true"/><div><h2 id="qa-outcomes-title">Question Outcomes</h2></div></header>
  <div className="qa-outcome-body">
   <figure className="qa-donut" aria-label={counts.received+" accepted requests"}>
    <svg viewBox="0 0 140 140" aria-hidden="true" onPointerLeave={()=>setHover(null)}>
     <circle className="qa-donut-track" cx="70" cy="70" r="53"/>
     {showRing&&<>
      <defs>
       <mask id={revealId} maskUnits="userSpaceOnUse" x="0" y="0" width="140" height="140">
        {/* Reveal the fixed arcs together instead of redrawing their individual shapes. */}
        <circle className="qa-donut-reveal" cx="70" cy="70" r="53" transform="rotate(-90 70 70)"
         pathLength="100" strokeDasharray="100 100" strokeDashoffset="0"/>
       </mask>
      </defs>
      <g mask={"url(#"+revealId+")"}>
      {slices.map(slice=>{
       if(!slice.count)return null;
       const size=ratio(slice.count)*100, start=offset;offset+=size;
       return <circle key={slice.key} className="qa-donut-segment" data-tone={palette[slice.key]??"muted"}
        data-muted={Boolean(active&&active!==slice.key)} cx="70" cy="70" r="53" transform="rotate(-90 70 70)"
        pathLength="100" strokeDasharray={size+" "+(100-size)} strokeDashoffset={-start}
        onPointerEnter={()=>setHover(slice.key)} onClick={()=>onOpen(slice.key)}><title>{tooltip(slice)}</title></circle>;
      })}
      </g>
     </>}
    </svg>
    <figcaption><strong>{selected?.count??counts.received}</strong><span>{selected?percent.format(ratio(selected.count)):"Total"}</span></figcaption>
   </figure>
   <div className="qa-outcome-legend" aria-label="Outcome breakdown">
    {slices.map(slice=><button key={slice.key} type="button" className="qa-legend-item" data-tone={palette[slice.key]??"muted"}
     data-selected={active===slice.key} title={tooltip(slice)} aria-label={tooltip(slice)} onClick={()=>onOpen(slice.key)}
     onPointerEnter={()=>setHover(slice.key)} onPointerLeave={()=>setHover(null)}
     onFocus={()=>setFocus(slice.key)} onBlur={()=>setFocus(null)}>
     <i aria-hidden="true"/><span>{descriptions[slice.key]}</span><span>{slice.count} ({percent.format(ratio(slice.count))})</span>
    </button>)}
   </div>
  </div>
 </section>;
}

export function outcomeLabel(group:OutcomeGroup){return descriptions[group]??"Outcome unavailable";}
