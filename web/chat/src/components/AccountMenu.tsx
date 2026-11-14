import {useEffect,useRef,useState} from "react";
import {ChartColumn,Settings,UserRound} from "lucide-react";
export type SettingsTab="Account"|"Usage"|"Appearance";
export function AccountMenu({openSettings}:{openSettings:(tab:SettingsTab)=>void}){
 const [open,setOpen]=useState(false);
 const root=useRef<HTMLDivElement>(null),trigger=useRef<HTMLButtonElement>(null);
 useEffect(()=>{
  if(!open)return;
  function outside(e:PointerEvent){if(!root.current?.contains(e.target as Node))setOpen(false)}
  function escape(e:KeyboardEvent){if(e.key==="Escape"){setOpen(false);trigger.current?.focus()}}
  document.addEventListener("pointerdown",outside);document.addEventListener("keydown",escape);
  return ()=>{document.removeEventListener("pointerdown",outside);document.removeEventListener("keydown",escape)};
 },[open]);
 function choose(tab:SettingsTab){setOpen(false);trigger.current?.focus();openSettings(tab)}
 return <div className="account-menu" ref={root}>{open&&<div className="account-popup"><button onClick={()=>choose("Account")}><Settings/>Settings</button><button onClick={()=>choose("Usage")}><ChartColumn/>Usage</button></div>}<button ref={trigger} className="avatar" aria-label="Account menu" aria-expanded={open} onClick={()=>setOpen(!open)}><UserRound/></button></div>;
}
