import {useEffect,useId,useLayoutEffect,useRef,useState,type KeyboardEvent} from "react";
import {CalendarDays,ChevronDown,ChevronLeft,ChevronRight,ChevronsLeft,ChevronsRight} from "lucide-react";
import {formatDay} from "./QuestionsAnalyticsFilters";

const monthLabel=new Intl.DateTimeFormat("en-MY",{year:"numeric",month:"long",timeZone:"UTC"});
const longDayLabel=new Intl.DateTimeFormat("en-MY",{year:"numeric",month:"long",day:"numeric",weekday:"long",timeZone:"UTC"});
const malaysiaDate=new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Kuala_Lumpur",year:"numeric",month:"2-digit",day:"2-digit"});
const weekdays=["Mo","Tu","We","Th","Fr","Sa","Su"];
const utc=(day:string)=>new Date(day+"T00:00:00Z");
const dateKey=(date:Date)=>date.getUTCFullYear()>=1&&date.getUTCFullYear()<=9999?date.toISOString().slice(0,10):"";
const isDay=(value:string)=>/^\d{4}-\d{2}-\d{2}$/.test(value)&&dateKey(utc(value))===value;
const monthOf=(day:string)=>day.slice(0,7)+"-01";
const daysIn=(first:string)=>{
 const date=utc(first);
 date.setUTCMonth(date.getUTCMonth()+1,0);
 return date.getUTCDate();
};
function monthStep(day:string,delta:number){
 const date=utc(monthOf(day));
 date.setUTCMonth(date.getUTCMonth()+delta);
 const month=dateKey(date);
 if(!month)return "";
 const number=Math.min(Number(day.slice(8)),daysIn(month));
 return month.slice(0,8)+String(number).padStart(2,"0");
}

export function AcademicDateField({label,value,change,disabled}:{
 label:string;value:string;change:(value:string)=>void;disabled?:boolean;
}){
 const id=useId(), today=malaysiaDate.format(new Date());
 const group=useRef<HTMLDivElement>(null),trigger=useRef<HTMLButtonElement>(null),panel=useRef<HTMLDivElement>(null);
 const pendingFocus=useRef(false);
 const supportsPopover=typeof HTMLElement!=="undefined"&&"showPopover" in HTMLElement.prototype;
 const [open,setOpen]=useState(false);
 const [focused,setFocused]=useState(()=>isDay(value)?value:today);
 const [month,setMonth]=useState(()=>monthOf(focused));
 const expanded=open&&!disabled;
 const caption=isDay(value)?formatDay(value):"Choose date";

 function close(restore=false){
  setOpen(false);
  if(restore)trigger.current?.focus({preventScroll:true});
 }

 function begin(){
  if(expanded){close();return;}
  const selected=isDay(value)?value:today;
  pendingFocus.current=true;
  setFocused(selected);setMonth(monthOf(selected));setOpen(true);
 }

 // Top-layer positioning keeps the styled popup usable near the bottom of a scrolling editor.
 useLayoutEffect(()=>{
  const box=panel.current;
  if(!box||!supportsPopover)return;
  if(!expanded){
   if(box.matches(":popover-open"))box.hidePopover();
   return;
  }
  if(!box.matches(":popover-open"))box.showPopover();
  function place(){
   const anchor=trigger.current;
   if(!anchor||!box)return;
   const {left,top,bottom}=anchor.getBoundingClientRect();
   const {width,height}=box.getBoundingClientRect();
   const viewport=window.visualViewport;
   const x=viewport?.offsetLeft??0,y=viewport?.offsetTop??0;
   const right=x+(viewport?.width??window.innerWidth),end=y+(viewport?.height??window.innerHeight);
   const wanted=bottom+6+height<=end-8||bottom+top<end+y?bottom+6:top-height-6;
   box.style.left=Math.max(x+8,Math.min(left,right-width-8))+"px";
   box.style.top=Math.max(y+8,Math.min(wanted,end-height-8))+"px";
  }
  place();
  document.addEventListener("scroll",place,true);
  window.addEventListener("resize",place);
  window.visualViewport?.addEventListener("resize",place);
  window.visualViewport?.addEventListener("scroll",place);
  return ()=>{
   document.removeEventListener("scroll",place,true);
   window.removeEventListener("resize",place);
   window.visualViewport?.removeEventListener("resize",place);
   window.visualViewport?.removeEventListener("scroll",place);
  };
 },[expanded,month,supportsPopover]);

 useEffect(()=>{
  if(!expanded)return;
  function dismiss(event:PointerEvent){
   if(event.target instanceof Node&&!group.current?.contains(event.target))setOpen(false);
  }
  document.addEventListener("pointerdown",dismiss);
  return ()=>document.removeEventListener("pointerdown",dismiss);
 },[expanded]);

 useEffect(()=>{
  if(!expanded||!pendingFocus.current)return;
  function focusDay(){
   pendingFocus.current=false;
   panel.current?.querySelector<HTMLElement>('[data-date="'+focused+'"]')?.focus({preventScroll:true});
  }
  if(!window.requestAnimationFrame){focusDay();return;}
  const frame=window.requestAnimationFrame(focusDay);
  return ()=>window.cancelAnimationFrame(frame);
 },[expanded,focused,month]);

 function moveMonth(delta:number){
  const next=monthStep(focused,delta);
  if(next){setFocused(next);setMonth(monthOf(next));}
 }

 function navigate(event:KeyboardEvent<HTMLButtonElement>,day:string){
  const date=utc(day), offset:Record<string,number>={
   ArrowLeft:-1,ArrowRight:1,ArrowUp:-7,ArrowDown:7,
   Home:-(date.getUTCDay()+6)%7, End:6-(date.getUTCDay()+6)%7,
  };
  let next="";
  if(event.key==="PageUp"||event.key==="PageDown"){
   const distance=event.shiftKey?12:1;
   next=monthStep(day,event.key==="PageUp"?-distance:distance);
  }else if(Object.hasOwn(offset,event.key)){
   date.setUTCDate(date.getUTCDate()+offset[event.key]);
   next=dateKey(date);
  }else return;
  event.preventDefault();
  if(next&&next!==day){
   pendingFocus.current=true;setFocused(next);setMonth(monthOf(next));
  }
 }

 return <div ref={group} className="qa-field qa-date ac-date" onKeyDown={event=>{
  if(event.key==="Escape"&&expanded){event.preventDefault();event.stopPropagation();close(true);}
 }} onBlur={event=>{
  if(event.relatedTarget instanceof Node&&!event.currentTarget.contains(event.relatedTarget))close();
 }}>
  <span>{label}</span>
  <button className="qa-input" type="button" ref={trigger} disabled={disabled} aria-label={label+": "+caption}
   data-date={value||""} aria-expanded={expanded} aria-controls={id} aria-haspopup="dialog" onClick={begin} onKeyDown={event=>{
    if(!expanded&&!disabled&&["ArrowDown","ArrowUp"].includes(event.key)){event.preventDefault();begin();}
   }}><CalendarDays aria-hidden="true"/><span>{caption}</span><ChevronDown aria-hidden="true"/></button>
  <div id={id} ref={panel} className="qa-popover ac-date-panel" popover={supportsPopover?"manual":undefined} data-open={expanded}
   role="dialog" aria-label={label+" calendar"} aria-hidden={!expanded} inert={!expanded}>
   <div className="qa-calendar-heading">
    <div>
     <button type="button" aria-label="Previous year" disabled={!monthStep(focused,-12)} onClick={()=>moveMonth(-12)}>
      <ChevronsLeft aria-hidden="true"/>
     </button>
     <button type="button" aria-label="Previous month" disabled={!monthStep(focused,-1)} onClick={()=>moveMonth(-1)}>
      <ChevronLeft aria-hidden="true"/>
     </button>
    </div>
    <strong aria-live="polite">{formatDay(month,monthLabel)}</strong>
    <div>
     <button type="button" aria-label="Next month" disabled={!monthStep(focused,1)} onClick={()=>moveMonth(1)}>
      <ChevronRight aria-hidden="true"/>
     </button>
     <button type="button" aria-label="Next year" disabled={!monthStep(focused,12)} onClick={()=>moveMonth(12)}>
      <ChevronsRight aria-hidden="true"/>
     </button>
    </div>
   </div>
   <div className="qa-calendar-grid">
    {weekdays.map(day=><span className="qa-weekday" key={day}>{day}</span>)}
    {Array.from({length:(utc(month).getUTCDay()+6)%7},(_,i)=><span key={"blank"+i}/>)}
    {Array.from({length:daysIn(month)},(_,i)=>{
     const day=month.slice(0,8)+String(i+1).padStart(2,"0");
     const chosen=day===value;
     return <button type="button" key={day} data-date={day} data-day={day} data-range={chosen?"edge":undefined}
      aria-label={formatDay(day,longDayLabel)} aria-current={day===today?"date":undefined} aria-pressed={chosen} tabIndex={day===focused?0:-1}
      onFocus={()=>setFocused(day)} onKeyDown={event=>navigate(event,day)} onClick={()=>{change(day);close(true);}}>{i+1}</button>;
    })}
   </div>
   <div className="qa-popover-actions">
    <button type="button" className="admin-pill" disabled={!value} onClick={()=>{change("");close(true);}}>Clear date</button>
    <button type="button" className="admin-pill" onClick={()=>close(true)}>Cancel</button>
   </div>
  </div>
 </div>;
}

/** Keep each consumer's existing datetime-local FormData contract, without timezone conversion. */
export function AdminDateTimeField({label,name,disabled,onChange}:{
 label:string;name:string;disabled?:boolean;onChange?:()=>void;
}){
 const [day,setDay]=useState("");
 const [time,setTime]=useState("");
 const timeInput=useRef<HTMLInputElement>(null);
 const complete=isDay(day)&&/^([01]\d|2[0-3]):[0-5]\d$/.test(time);

 useLayoutEffect(()=>{
  timeInput.current?.setCustomValidity(!day&&time?"Choose a date for this time.":"");
 },[day,time]);

 return <fieldset className="admin-datetime" disabled={disabled}>
  <legend>{label}</legend>
  <div className="admin-datetime-parts">
   <AcademicDateField label="Date" value={day} disabled={disabled} change={value=>{setDay(value);onChange?.();}}/>
   <label className="qa-field admin-time">
    <span>Time</span>
    <input ref={timeInput} className="qa-input" type="time" step={60} value={time} required={!!day}
     onChange={event=>{setTime(event.target.value);onChange?.();}}/>
   </label>
   <input type="hidden" name={name} value={complete?day+"T"+time:""}/>
  </div>
 </fieldset>;
}
