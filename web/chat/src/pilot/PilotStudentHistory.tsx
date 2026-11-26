import {useCallback,useEffect,useRef,useState} from "react";
import {MessageSquare,MoreHorizontal,Trash2} from "lucide-react";
import {PopoverPortal,usePopover} from "../components/Popover";

type Entry={id:string;title:string};
export function PilotStudentHistory({items,active,disabled,select,remove}:{
 items:Entry[];active:string|null;disabled:boolean;select:(id:string)=>void;
 remove:(id:string)=>Promise<void>;
}){
 const [menu,setMenu]=useState<{entry:Entry;anchor:HTMLElement}|null>(null);
 const [confirm,setConfirm]=useState<Entry|null>(null);
 const [pending,setPending]=useState(false),[error,setError]=useState("");
 const popup=useRef<HTMLDivElement>(null),dialog=useRef<HTMLDialogElement>(null);
 const trigger=useRef<HTMLElement|null>(null);
 const closeMenu=useCallback(()=>setMenu(null),[]);
 const position=usePopover(menu?.anchor??null,popup,closeMenu);
 const restore=()=>{
  const target=trigger.current;
  (target?.isConnected&&target.getClientRects().length?target:
   document.querySelector<HTMLButtonElement>(".student-chat-restored .sidebar .new:enabled, .student-chat-restored .tools .mobile:enabled"))?.focus();
 };
 useEffect(()=>{if(menu)popup.current?.querySelector("button")?.focus()},[menu]);
 useEffect(()=>{
  if(!confirm)return;
  const node=dialog.current;
  node?.showModal();
  return()=>node?.close();
 },[confirm]);
 function show(entry:Entry,anchor:HTMLElement){
  if(disabled||pending)return;
  trigger.current=anchor;setMenu({entry,anchor});
 }
 function cancel(){
  if(pending)return;
  setConfirm(null);setError("");
  requestAnimationFrame(restore);
 }
 async function deleteChat(){
  if(!confirm||pending)return;
  setPending(true);setError("");
  try{await remove(confirm.id);setConfirm(null);requestAnimationFrame(restore)}
  catch{setError("This chat wasn’t deleted. Please try again.")}
  finally{setPending(false)}
 }
 return <>
  {items.map(entry=><div className="history-row" key={entry.id} data-active={entry.id===active}
   onContextMenu={event=>{
    event.preventDefault();const anchor=event.currentTarget.querySelector<HTMLButtonElement>(".chat-more");
    if(anchor)show(entry,anchor);
   }}
   onKeyDown={event=>{
    if(event.key!=="ContextMenu"&&!(event.shiftKey&&event.key==="F10"))return;
    event.preventDefault();const anchor=event.currentTarget.querySelector<HTMLButtonElement>(".chat-more");
    if(anchor)show(entry,anchor);
   }}>
   <button className="history-link" type="button" disabled={disabled||pending}
    aria-current={entry.id===active?"page":undefined} onClick={event=>{if(event.detail<2)select(entry.id)}}
    onDoubleClick={event=>show(entry,event.currentTarget)}>
    <MessageSquare aria-hidden="true"/><span>{entry.title}</span>
   </button>
   <button className="chat-more" type="button" disabled={disabled||pending} aria-label={'Manage '+entry.title}
    aria-haspopup="menu" aria-expanded={menu?.entry.id===entry.id}
    onClick={event=>menu?.entry.id===entry.id?closeMenu():show(entry,event.currentTarget)}>
    <MoreHorizontal aria-hidden="true"/>
   </button>
  </div>)}
  {menu&&<PopoverPortal><div className="chat-popover chat-context student-history-menu" style={position}
   ref={popup} role="menu" aria-label={"Manage "+menu.entry.title} onKeyDown={event=>{
    if(event.key==="Escape"||event.key==="Tab"){
     if(event.key==="Escape")event.preventDefault();
     closeMenu();restore();
    }
   }}>
   <button className="danger" type="button" role="menuitem" onClick={()=>{
    setConfirm(menu.entry);setError("");closeMenu();
   }}><Trash2 aria-hidden="true"/>Delete chat</button>
  </div></PopoverPortal>}
  {confirm&&<PopoverPortal><dialog className="chat-dialog student-history-dialog" ref={dialog}
   aria-labelledby="student-delete-chat-title" aria-describedby="student-delete-chat-description"
   onCancel={event=>{event.preventDefault();cancel()}} onClick={event=>{if(event.target===event.currentTarget)cancel()}}>
   <form onSubmit={event=>{event.preventDefault();void deleteChat()}}>
    <h2 id="student-delete-chat-title">Delete this chat permanently?</h2>
    <p id="student-delete-chat-description">This conversation and its messages will be permanently deleted. Your usage and limits won’t change.</p>
    {error&&<p role="alert">{error}</p>}
    <div className="dialog-actions">
     <button type="button" autoFocus disabled={pending} onClick={cancel}>Cancel</button>
     <button type="submit" className="danger-solid" disabled={pending}>{pending?"Deleting…":"Delete permanently"}</button>
    </div>
   </form>
  </dialog></PopoverPortal>}
 </>;
}
