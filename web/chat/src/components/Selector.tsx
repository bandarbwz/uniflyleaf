import {useEffect,useId,useRef,useState,type ReactNode} from "react";
import {Check,ChevronDown} from "lucide-react";
import {PopoverPortal,usePopover} from "./Popover";
type Option={value:string;label:string};
export function Selector({label,icon,options,value,onChange,disabled=false}:{label:string;icon:ReactNode;options:Option[];value:string;onChange:(value:string)=>void;disabled?:boolean}){
 const id=useId(),trigger=useRef<HTMLButtonElement>(null),list=useRef<HTMLDivElement>(null);
 const [open,setOpen]=useState(false),[highlight,setHighlight]=useState(0);
 const selected=options.findIndex(option=>option.value===value);
 const position=usePopover(open?trigger.current:null,list,()=>setOpen(false));
 useEffect(()=>{if(open)list.current?.focus()},[open]);
 useEffect(()=>{if(disabled)setOpen(false)},[disabled]);
 function close(){setOpen(false);trigger.current?.focus()}
 function show(){setHighlight(Math.max(0,selected));setOpen(true)}
 function choose(index:number){if(options[index])onChange(options[index].value);close()}
 return <div className="selector"><button ref={trigger} type="button" className="selector-trigger" aria-label={label} aria-haspopup="listbox" aria-expanded={open} aria-controls={open?id:undefined} disabled={disabled}
 onClick={()=>open?setOpen(false):show()} onKeyDown={event=>{if(["ArrowDown","ArrowUp"].includes(event.key)){event.preventDefault();show()}}}>
 {icon}<span>{options[selected]?.label??label}</span><ChevronDown className="select-chevron"/></button>
 {open&&<PopoverPortal><div ref={list} id={id} className="chat-popover selector-list" style={position} role="listbox" aria-label={label} tabIndex={-1} aria-activedescendant={id+"-"+highlight}
 onKeyDown={event=>{
  if(["ArrowDown","ArrowUp","Home","End","Enter"," ","Escape"].includes(event.key))event.preventDefault();
  event.stopPropagation();
  if(event.key==="ArrowDown")setHighlight(n=>(n+1)%options.length);
  else if(event.key==="ArrowUp")setHighlight(n=>(n-1+options.length)%options.length);
  else if(event.key==="Home")setHighlight(0);else if(event.key==="End")setHighlight(options.length-1);
  else if(event.key==="Enter"||event.key===" ")choose(highlight);
  else if(event.key==="Escape")close();else if(event.key==="Tab"){setOpen(false);trigger.current?.focus()}
  else if(event.key.length===1){const found=options.findIndex(option=>option.label.toLowerCase().startsWith(event.key.toLowerCase()));if(found>=0)setHighlight(found)}
 }}>
 {options.map((option,index)=><div role="option" id={id+"-"+index} key={option.value} aria-selected={option.value===value} data-highlighted={highlight===index} onPointerMove={()=>setHighlight(index)} onClick={()=>choose(index)}><span>{option.label}</span>{option.value===value&&<Check/>}</div>)}
 </div></PopoverPortal>}</div>
}
