import {useEffect, useId, useLayoutEffect, useRef, useState, useSyncExternalStore, type KeyboardEvent, type ReactNode} from "react";
import {Check, ChevronDown, ClipboardList, FilePlus, FileText, X} from "lucide-react";

type Option<T extends string> = {value:T;label:string;icon?:ReactNode;disabled?:boolean};

export function KnowledgeSelect<T extends string>({label,value,options,change,icon,disabled}:{
 label:string;value:T;options:readonly Option<T>[];change:(value:T)=>void;icon?:ReactNode;disabled?:boolean;
}){
 const id=useId();
 const group=useRef<HTMLDivElement>(null);
 const trigger=useRef<HTMLButtonElement>(null);
 const list=useRef<HTMLDivElement>(null);
 const selected=Math.max(0,options.findIndex(option=>option.value===value));
 const selectable=options.flatMap((option,index)=>option.disabled?[]:[index]);
 const startingIndex=options[selected]?.disabled?(selectable[0]??selected):selected;
 const [open,setOpen]=useState(false);
 const [focusIndex,setFocusIndex]=useState(selected);

 function close(restore=false){
  setOpen(false);
  if(restore)trigger.current?.focus({preventScroll:true});
 }

 useEffect(()=>{
  if(!open)return;
  function dismiss(event:PointerEvent){
   if(event.target instanceof Node&&!group.current?.contains(event.target))setOpen(false);
  }
  document.addEventListener("pointerdown",dismiss);
  return ()=>document.removeEventListener("pointerdown",dismiss);
 },[open]);

 useEffect(()=>{
  if(!open||disabled)return;
  function focusOption(){
   const parent=list.current;
   const option=parent?.querySelectorAll<HTMLButtonElement>("button").item(focusIndex);
   if(!parent||!option||option.disabled)return;
   option.focus({preventScroll:true});
   const row=option.getBoundingClientRect(), box=parent.getBoundingClientRect();
   if(row.bottom>box.bottom)parent.scrollTop+=row.bottom-box.bottom;
   else if(row.top<box.top)parent.scrollTop-=box.top-row.top;
  }
  if(!window.requestAnimationFrame){focusOption();return;}
  const frame=window.requestAnimationFrame(focusOption);
  return ()=>window.cancelAnimationFrame(frame);
 },[open,disabled,focusIndex]);

 function navigate(event:KeyboardEvent){
  if(event.key==="Escape"&&open){
   event.preventDefault();event.stopPropagation();close(true);return;
  }
  const delta=event.key==="ArrowDown"?1:event.key==="ArrowUp"?-1:0;
  if(!open){
   if(!delta||disabled||!selectable.length)return;
   event.preventDefault();setFocusIndex(startingIndex);setOpen(true);return;
  }
  const position=selectable.indexOf(focusIndex);
  const index=event.key==="Home"?selectable[0]:event.key==="End"?selectable.at(-1):
   delta&&selectable.length?selectable[(position+delta+selectable.length)%selectable.length]:undefined;
  if(index!==undefined){event.preventDefault();setFocusIndex(index);}
 }

 const unavailable=disabled||!selectable.length;
 const expanded=open&&!unavailable;
 const active=options[selected];
 return <div ref={group} className="qa-field kb-select" onKeyDown={navigate} onBlur={event=>{
  if(event.relatedTarget instanceof Node&&!event.currentTarget.contains(event.relatedTarget))close();
 }}>
  <span>{label}</span>
  <button className="qa-input" type="button" ref={trigger} aria-label={label+": "+(active?.label??"No options available")}
   aria-controls={id} aria-expanded={expanded} aria-haspopup="listbox" disabled={unavailable}
   onClick={()=>{setFocusIndex(startingIndex);setOpen(!expanded);}}>
   {active?.icon||icon}<span>{active?.label??"No options available"}</span><ChevronDown aria-hidden="true"/>
  </button>
  <div id={id} className="qa-popover" data-open={expanded} role="listbox" aria-label={label}
   aria-hidden={!expanded} inert={!expanded}>
   <div ref={list} className="qa-options">
    {options.map((option,index)=><button key={option.value} type="button" role="option"
     aria-selected={option.value===value} disabled={option.disabled} tabIndex={expanded&&!option.disabled&&index===focusIndex?0:-1}
     onClick={()=>{change(option.value);close(true);}}>
     <span>{option.label}</span>{option.value===value&&<Check aria-hidden="true"/>}
    </button>)}
   </div>
  </div>
 </div>;
}

const wideLayout="(min-width: 1180px)";
function layoutMatches(){return typeof window.matchMedia==="function"&&window.matchMedia(wideLayout).matches;}
function listenLayout(change:()=>void){
 const media=window.matchMedia?.(wideLayout);
 media?.addEventListener("change",change);
 return ()=>media?.removeEventListener("change",change);
}
export function useKnowledgeSplit(){return useSyncExternalStore(listenLayout,layoutMatches,()=>false);}

export type KnowledgeDrawerKind="new"|"queue"|"source"|"edit";

export function KnowledgeDrawer({kind,open,split,id,title,description,locked,close,children}:{
 kind:KnowledgeDrawerKind;open:boolean;split:boolean;id:string;title:string;description?:string;locked:boolean;close:()=>void;children:ReactNode;
}){
 const heading=useId(), hint=useId();
 const dialog=useRef<HTMLDialogElement>(null);
 const closeButton=useRef<HTMLButtonElement>(null);
 const opener=useRef<HTMLElement|null>(null);
 const wasSplit=useRef(false);
 const content=useRef<HTMLDivElement>(null);
 const outside=useRef(false);
 const Icon=kind==="new"?FilePlus:kind==="queue"?ClipboardList:FileText;

 useLayoutEffect(()=>{
  const node=dialog.current;
  if(!node)return;
  if(open){
   if(node.open&&wasSplit.current!==split){
    // Move the same dialog in or out of the top layer without remounting a draft form.
    node.close();
   }else if(!node.open){
    opener.current=document.activeElement instanceof HTMLElement?document.activeElement:null;
   }
   if(!node.open){
    if(split)node.show();
    else node.showModal();
   }
   wasSplit.current=split;
   node.scrollTop=0;
   const primary=content.current?.querySelector<HTMLElement>("[data-kb-initial]")||closeButton.current;
   primary?.focus({preventScroll:true});
  }else if(node.open){
   const restore=!wasSplit.current||node.contains(document.activeElement)||document.activeElement===document.body;
   node.close();
   if(restore){
    const last=opener.current;
    if(last?.isConnected&&!last.matches(":disabled"))last.focus({preventScroll:true});
    else node.closest(".kb-design")?.querySelector<HTMLElement>(".kb-search input")?.focus({preventScroll:true});
   }
  }
 },[open,kind,split]);

 function isOutside(target:EventTarget|null,x:number,y:number){
  const node=dialog.current;
  if(!node||target!==node)return false;
  const bounds=node.getBoundingClientRect();
  return x<bounds.left||x>bounds.right||y<bounds.top||y>bounds.bottom;
 }
 return <dialog ref={dialog} id={id} className="kb-drawer" data-panel={kind} data-presentation={split?"split":"modal"}
  inert={!open} aria-labelledby={heading}
  aria-describedby={description?hint:undefined} onCancel={event=>{event.preventDefault();if(!locked)close();}}
  onKeyDown={event=>{
   if(split&&event.key==="Escape"&&!event.defaultPrevented){
    event.preventDefault();if(!locked)close();
   }
  }}
  onPointerDown={event=>{outside.current=!split&&isOutside(event.target,event.clientX,event.clientY);}}
  onClick={event=>{
   if(!locked&&outside.current&&isOutside(event.target,event.clientX,event.clientY))close();
   outside.current=false;
  }}>
  <div className="kb-drawer-frame">
   <header className="kb-drawer-header">
    <span className="kb-drawer-icon"><Icon aria-hidden="true"/></span>
    <div><h2 id={heading}>{title}</h2>{description&&<p id={hint}>{description}</p>}</div>
    <button type="button" className="kb-close" ref={closeButton} aria-label={"Close "+title}
     disabled={locked} onClick={close}><X aria-hidden="true"/></button>
   </header>
   <div className="kb-drawer-content" ref={content}>{children}</div>
  </div>
 </dialog>;
}
