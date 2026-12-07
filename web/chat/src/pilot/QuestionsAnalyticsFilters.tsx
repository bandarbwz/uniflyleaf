import {useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode} from "react";
import {CalendarDays, Check, ChevronDown, ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, CircleCheck, Layers, Search, SlidersHorizontal, X} from "lucide-react";

export type Bucket = "day" | "week" | "month";
export type AnalyticsFilters = {from: string; to: string; bucket: Bucket; status: string; q: string};
export const defaultFilters: AnalyticsFilters = {from:"",to:"",bucket:"day",status:"all",q:""};
export const dayLabel = new Intl.DateTimeFormat("en-MY",{year:"numeric",month:"short",day:"numeric",timeZone:"UTC"});
const months = new Intl.DateTimeFormat("en-MY",{year:"numeric",month:"long",timeZone:"UTC"});
const longDay = new Intl.DateTimeFormat("en-MY",{year:"numeric",month:"long",day:"numeric",weekday:"long",timeZone:"UTC"});
const reportToday = new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Kuala_Lumpur",year:"numeric",month:"2-digit",day:"2-digit"});
const utc = (day:string) => new Date(day+"T00:00:00Z");
const iso = (date:Date) => date.toISOString().slice(0,10);
export const formatDay = (day:string, label=dayLabel) => {
 const date=utc(String(day??"").slice(0,10));
 return Number.isFinite(date.getTime())?label.format(date):"—";
};
const moveDay = (day:string, delta:number) => {const date=utc(day);date.setUTCDate(date.getUTCDate()+delta);return iso(date);};
const moveMonth = (day:string, delta:number) => {const date=utc(day.slice(0,7)+"-01");date.setUTCMonth(date.getUTCMonth()+delta);return iso(date);};
type DateRange = Pick<AnalyticsFilters,"from"|"to">;
type Option = {value:string;label:string};
type Control = "date"|"bucket"|"status"|"search";
function whenVisible(callback:()=>void){
 if(!window.requestAnimationFrame){callback();return;}
 const frame=window.requestAnimationFrame(callback);
 return ()=>window.cancelAnimationFrame(frame);
}
const groups: Option[] = [{value:"day",label:"By Day"},{value:"week",label:"By Week"},{value:"month",label:"By Month"}];

export function analyticsQuery(filters:AnalyticsFilters, cursor?: string | null) {
 const query=new URLSearchParams();
 for(const [key,value] of Object.entries(filters))if(value)query.set(key,value);
 if(cursor)query.set("after",cursor);
 return query.toString();
}

function validRange(range:DateRange,today:string) {
 return !!range.from&&!!range.to&&range.from<=range.to&&range.to<=today&&moveDay(range.to,-365)<=range.from;
}

function Panel({id,open,label,role,children}:{
 id:string;open:boolean;label:string;role:"dialog"|"listbox";children:ReactNode;
}) {
 return <div id={id} className="qa-popover" data-open={open} role={role} aria-label={label} aria-hidden={!open}
  inert={!open}>{children}</div>;
}

function DatePicker({range,onChange,open,toggle,close}:{
 range:DateRange;onChange:(value:DateRange)=>void;open:boolean;toggle:()=>void;close:()=>void;
}) {
 const today=reportToday.format(new Date());
 const id=useId();
 const trigger=useRef<HTMLButtonElement>(null);
 const days=useRef<HTMLDivElement>(null);
 const focusNext=useRef(false);
 const [month,setMonth]=useState(today.slice(0,7)+"-01");
 const [selected,setSelected]=useState(range);
 const [focused,setFocused]=useState(today);
 function start(){
  if(!open){
   const day=range.to||today;
   setMonth(day.slice(0,7)+"-01");setSelected(range);setFocused(day);
   focusNext.current=true;
  }
  toggle();
 }
 useEffect(()=>{
  if(!open||!focusNext.current)return;
  return whenVisible(()=>{
   focusNext.current=false;
   days.current?.querySelector<HTMLButtonElement>('[data-day="'+focused+'"]')?.focus({preventScroll:true});
  });
 },[open,focused,month]);

 function select(day:string){
  setFocused(day);
  setSelected(previous=>previous.from&&!previous.to
   ? {from:day<previous.from?day:previous.from,to:day<previous.from?previous.from:day}
   : {from:day,to:""});
 }
 function changeMonth(delta:number){
  const date=moveMonth(month,delta);setMonth(date);setFocused(date);
 }
 function navigate(event:KeyboardEvent<HTMLButtonElement>,day:string){
  const moves:Record<string,number>={ArrowLeft:-1,ArrowRight:1,ArrowUp:-7,ArrowDown:7};
  const offset=moves[event.key];
  if(offset===undefined)return;
  event.preventDefault();
  const target=moveDay(day,offset);
  if(target>today)return;
  focusNext.current=true;setMonth(target.slice(0,7)+"-01");setFocused(target);
 }
 const firstPosition=(utc(month).getUTCDay()+6)%7;
 const count=utc(moveDay(moveMonth(month,1),-1)).getUTCDate();
 const caption=range.from&&range.to?formatDay(range.from)+" – "+formatDay(range.to):"Select date range";
 const presets=[
  {label:"Last 7 Days",from:moveDay(today,-6)},
  {label:"Last 30 Days",from:moveDay(today,-29)},
  {label:"This Month",from:today.slice(0,7)+"-01"},
 ];
 return <div className="qa-field qa-date">
  <span>Date Range</span>
  <button ref={trigger} type="button" className="qa-input" aria-label={"Date Range: "+caption} aria-expanded={open}
   aria-controls={id} aria-haspopup="dialog" onClick={start}><CalendarDays aria-hidden="true"/><span>{caption}</span><ChevronDown aria-hidden="true"/></button>
  <Panel id={id} open={open} label="Date range calendar" role="dialog">
   <div className="qa-calendar-presets" aria-label="Date range presets">{presets.map(p=><button type="button" key={p.label}
    aria-pressed={selected.from===p.from&&selected.to===today} onClick={()=>{
     setSelected({from:p.from,to:today});setMonth(today.slice(0,7)+"-01");setFocused(today);
    }}>{p.label}</button>)}</div>
   <div className="qa-calendar-heading">
    <div>
     <button type="button" aria-label="Previous year" onClick={()=>changeMonth(-12)}><ChevronsLeft aria-hidden="true"/></button>
     <button type="button" aria-label="Previous month" onClick={()=>changeMonth(-1)}><ChevronLeft aria-hidden="true"/></button>
    </div>
    <strong aria-live="polite">{formatDay(month,months)}</strong>
    <div>
     <button type="button" aria-label="Next month" disabled={moveMonth(month,1)>today} onClick={()=>changeMonth(1)}>
      <ChevronRight aria-hidden="true"/></button>
     <button type="button" aria-label="Next year" disabled={moveMonth(month,12)>today} onClick={()=>changeMonth(12)}>
      <ChevronsRight aria-hidden="true"/></button>
    </div>
   </div>
   <div className="qa-calendar-grid" ref={days}>
    {["Mo","Tu","We","Th","Fr","Sa","Su"].map(day=><span className="qa-weekday" key={day}>{day}</span>)}
    {Array.from({length:firstPosition},(_,i)=><span key={"blank"+i}/>)}
    {Array.from({length:count},(_,i)=>{
     const day=moveDay(month,i);
     const edge=day===selected.from||day===selected.to;
     const inside=selected.from&&selected.to&&day>selected.from&&day<selected.to;
     return <button type="button" key={day} data-day={day} data-range={edge?"edge":inside?"inside":undefined}
      aria-label={formatDay(day,longDay)} aria-current={day===today?"date":undefined} aria-pressed={Boolean(edge||inside)}
      disabled={day>today} tabIndex={day===focused?0:-1}
      onFocus={()=>setFocused(day)} onKeyDown={event=>navigate(event,day)} onClick={()=>select(day)}>{i+1}</button>;
    })}
   </div>
   {!validRange(selected,today)&&<p className="qa-calendar-help">Choose a start and end date within 366 days.</p>}
   <div className="qa-popover-actions">
    <button type="button" className="admin-pill" onClick={()=>{close();trigger.current?.focus();}}>Cancel</button>
    <button type="button" className="qa-apply" disabled={!validRange(selected,today)} onClick={()=>{
     onChange(selected);close();trigger.current?.focus();
    }}>Apply range</button>
   </div>
  </Panel>
 </div>;
}

function Select({label,options,value,icon,open,toggle,close,onChange}:{
 label:string;options:Option[];value:string;icon:ReactNode;open:boolean;toggle:()=>void;close:()=>void;onChange:(value:string)=>void;
}) {
 const id=useId();
 const trigger=useRef<HTMLButtonElement>(null);
 const list=useRef<HTMLDivElement>(null);
 const index=Math.max(0,options.findIndex(option=>option.value===value));
 const [focusIndex,setFocusIndex]=useState(index);
 useEffect(()=>{
  if(!open)return;
  return whenVisible(()=>{
   const option=list.current?.querySelectorAll("button").item(focusIndex);
   option?.focus({preventScroll:true});
   option?.scrollIntoView?.({block:"nearest",inline:"nearest"});
  });
 },[open,focusIndex]);
 function navigate(event:KeyboardEvent){
  const next=event.key==="ArrowDown"?(focusIndex+1)%options.length:
   event.key==="ArrowUp"?(focusIndex+options.length-1)%options.length:
   event.key==="Home"?0:event.key==="End"?options.length-1:null;
  if(next!==null){event.preventDefault();setFocusIndex(next);}
 }
 return <div className="qa-field">
  <span>{label}</span>
  <button ref={trigger} type="button" className="qa-input" aria-label={label+": "+options[index].label}
   aria-expanded={open} aria-controls={id} aria-haspopup="listbox"
   onClick={()=>{setFocusIndex(index);toggle();}} onKeyDown={event=>{
    if(open){navigate(event);return;}
    if(["ArrowDown","ArrowUp"].includes(event.key)){event.preventDefault();setFocusIndex(index);toggle();}
   }}>{icon}<span>{options[index].label}</span><ChevronDown aria-hidden="true"/></button>
  <Panel id={id} open={open} label={label} role="listbox">
   <div ref={list} className="qa-options" onKeyDown={navigate}>
    {options.map((option,i)=><button type="button" role="option" key={option.value} aria-selected={option.value===value}
     tabIndex={i===focusIndex?0:-1} onClick={()=>{onChange(option.value);close();trigger.current?.focus();}}>
     <span>{option.label}</span>{option.value===value&&<Check aria-hidden="true"/>}</button>)}
   </div>
  </Panel>
 </div>;
}

export function QuestionsAnalyticsFilters({value,period,setValue,apply,reset,options,suggestions,loading}:{
 value:AnalyticsFilters;period?:DateRange;setValue:(value:AnalyticsFilters)=>void;apply:()=>void;reset:()=>void;
 options:Option[];suggestions:string[];loading:boolean;
}) {
 const form=useRef<HTMLFormElement>(null);
 const suggestionList=useId();
 const [control,setControl]=useState<Control|null>(null);
 const [active,setActive]=useState(-1);
 const close=()=>setControl(null);
 const toggle=(next:Control)=>setControl(current=>current===next?null:next);
 const displayed=value.from&&value.to?value:period??value;
 const matches=suggestions.filter(text=>text.toLowerCase().includes(value.q.trim().toLowerCase())).slice(0,6);
 const searching=control==="search"&&matches.length>0;
 useEffect(()=>{
  if(!control)return;
  const dismiss=(event:PointerEvent)=>{if(event.target instanceof Node&&!form.current?.contains(event.target))setControl(null);};
  document.addEventListener("pointerdown",dismiss);
  return ()=>document.removeEventListener("pointerdown",dismiss);
 },[control]);
 function submit(event:FormEvent){event.preventDefault();close();apply();}
 function choose(query:string){setValue({...value,q:query});close();setActive(-1);}
 return <form ref={form} className="admin-glass qa-filters" aria-label="Analytics filters" onSubmit={submit} onKeyDown={event=>{
  if(event.key!=="Escape"||!control)return;
  event.preventDefault();event.stopPropagation();
  const expanded=form.current?.querySelector<HTMLElement>('[aria-expanded="true"]');
  close();expanded?.focus();
 }}>
  <DatePicker range={displayed} onChange={next=>setValue({...value,...next})} open={control==="date"}
   toggle={()=>toggle("date")} close={close}/>
  <Select label="Group Activity" options={groups} value={value.bucket} icon={<Layers aria-hidden="true"/>}
   open={control==="bucket"} toggle={()=>toggle("bucket")} close={close}
   onChange={bucket=>setValue({...value,bucket:bucket as Bucket})}/>
  <Select label="Record Status" options={options} value={value.status} icon={<CircleCheck aria-hidden="true"/>}
   open={control==="status"} toggle={()=>toggle("status")} close={close} onChange={status=>setValue({...value,status})}/>
  <div className="qa-field qa-search">
   <label htmlFor={suggestionList+"-input"}>Search Records</label>
   <div className="qa-input"><Search aria-hidden="true"/>
    <input id={suggestionList+"-input"} type="search" role="combobox" aria-autocomplete="list" aria-expanded={searching}
     aria-controls={suggestionList} aria-activedescendant={searching&&active>=0&&active<matches.length?suggestionList+"-"+active:undefined}
     placeholder="Date, outcome, topic, or language" value={value.q} maxLength={80}
     onFocus={()=>{setControl("search");setActive(-1);}} onBlur={()=>{if(control==="search")close();}}
     onChange={event=>{setValue({...value,q:event.target.value});setControl("search");setActive(-1);}}
     onKeyDown={event=>{
      if(matches.length&&["ArrowDown","ArrowUp"].includes(event.key)){
       event.preventDefault();setControl("search");
       setActive(i=>event.key==="ArrowDown"?(i+1)%matches.length:i<1?matches.length-1:i-1);
      }else if(searching&&active>=0&&active<matches.length&&event.key==="Enter"){event.preventDefault();choose(matches[active]);}
     }}/>
    {value.q&&<button type="button" className="qa-clear" aria-label="Clear search" onClick={()=>{
     setValue({...value,q:""});setActive(-1);form.current?.querySelector("input")?.focus();
    }}><X aria-hidden="true"/></button>}
   </div>
   <Panel id={suggestionList} open={searching} label="Search suggestions" role="listbox">
    <div className="qa-options">{matches.map((query,i)=><button type="button" key={query} role="option" tabIndex={-1}
     id={suggestionList+"-"+i} aria-selected={i===active} onMouseDown={event=>event.preventDefault()}
     onClick={()=>choose(query)}>{query}</button>)}</div>
   </Panel>
  </div>
  <div className="qa-filter-actions">
   <button className="qa-apply" disabled={loading}><SlidersHorizontal aria-hidden="true"/>{loading?"Applying…":"Apply Filters"}</button>
   <button type="button" className="admin-pill" disabled={loading} onClick={()=>{close();reset();}}>Reset</button>
  </div>
  <p className="qa-filter-help">Record Status and Search filter question records only. Totals cover the selected date range.</p>
 </form>;
}
