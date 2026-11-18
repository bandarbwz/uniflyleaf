import {useEffect,useRef,useState} from "react";
import {AccountMenu,type SettingsTab} from "./AccountMenu";
import {Plus,MessageSquare,X,MoreHorizontal,Pin,PinOff,Pencil,Trash2} from "lucide-react";
import {logo,type Conversation} from "../lib/utils";
import {displayTitle,orderedChats,TITLE_LIMIT} from "../lib/conversations";
import {PopoverPortal,usePopover} from "./Popover";
export type ChatAction="pin"|"unpin"|"rename"|"delete";
type Props={openSettings:(tab:SettingsTab)=>void;items:Conversation[];active:string;open:boolean;onClose:()=>void;onNew:()=>void;onSelect:(id:string)=>void;onFeedback:()=>void;manage:(id:string,action:ChatAction,title?:string)=>Promise<void>;disabled?:boolean;canManage?:(id:string)=>boolean;guest?:boolean};
export function Sidebar({items,active,open,openSettings,onClose,onNew,onSelect,onFeedback,manage,disabled,canManage,guest=false}:Props){
 const [menu,setMenu]=useState<{chat:Conversation;anchor:HTMLElement|{x:number;y:number}}|null>(null);
 const [dialog,setDialog]=useState<{chat:Conversation;action:"rename"|"delete"}|null>(null);
 const [title,setTitle]=useState(""),[busy,setBusy]=useState(false),[error,setError]=useState("");
 const popup=useRef<HTMLDivElement>(null),modal=useRef<HTMLDialogElement>(null),newChat=useRef<HTMLButtonElement>(null),hadDialog=useRef(false),returnFocus=useRef<HTMLButtonElement|null>(null);
 const position=usePopover(menu?.anchor??null,popup,()=>setMenu(null));
 useEffect(()=>{if(menu)popup.current?.querySelector<HTMLButtonElement>("button")?.focus()},[menu]);
 useEffect(()=>{if(dialog){hadDialog.current=true;const node=modal.current!;node.showModal();return()=>node.close()}if(hadDialog.current){hadDialog.current=false;restore()}},[dialog]);
 useEffect(()=>{if(!open)setMenu(null)},[open]);
 function restore(){(returnFocus.current?.isConnected?returnFocus.current:newChat.current)?.focus()}
 function dismiss(){if(busy)return;setDialog(null);setError("");restore()}
 function showMenu(chat:Conversation,anchor:HTMLElement|{x:number;y:number},button:HTMLButtonElement|null){if(disabled||busy||canManage?.(chat.id)===false)return;returnFocus.current=button;setError("");setMenu({chat,anchor})}
 async function perform(chat:Conversation,action:ChatAction,newTitle?:string){
  setBusy(true);setError("");
  try{await manage(chat.id,action,newTitle);setDialog(null);if(action!=="delete")restore()}
  catch{setError("Could not save this change. Your conversation has not been removed. Please try again.")}
  finally{setBusy(false)}
 }
 const titleValid=Boolean(title.trim())&&Array.from(title.trim()).length<=TITLE_LIMIT&&!/[\x00-\x1f\x7f-\x9f]/.test(title);
 return <aside className={"sidebar"+(open?" shown":"")}>
 <div className="sidebrand"><img src={logo} alt="UniFlyleaf"/><button className="mobile" aria-label="Close history" onClick={onClose}><X/></button></div>
 <button ref={newChat} className="new" onClick={onNew} disabled={disabled}><Plus/>New Chat</button><button className="feedback" onClick={onFeedback}><MessageSquare/>Feedback</button>
 <h4>Previous Chats</h4>{guest&&<p className="guest-history">Sign in to access your chat history and conversation controls.</p>}<nav aria-label="Previous chats">{orderedChats(items).map(chat=><div className="history-row" key={chat.id} data-active={chat.id===active} onContextMenu={event=>{event.preventDefault();showMenu(chat,{x:event.clientX,y:event.clientY},event.currentTarget.querySelector(".chat-more"))}}
 onKeyDown={event=>{if(event.key==="ContextMenu"||(event.shiftKey&&event.key==="F10")){event.preventDefault();showMenu(chat,event.currentTarget,event.currentTarget.querySelector(".chat-more"))}}}>
 <button className="history-link" aria-current={chat.id===active?"page":undefined} onClick={()=>onSelect(chat.id)} disabled={disabled}><MessageSquare/><span>{displayTitle(chat)}</span>{chat.pinned&&<Pin className="pinned-icon" aria-label="Pinned"/>}</button>
 <button className="chat-more" aria-label={"Manage "+displayTitle(chat)} aria-haspopup="menu" aria-expanded={menu?.chat.id===chat.id} disabled={disabled||busy||canManage?.(chat.id)===false} onClick={event=>menu?.chat.id===chat.id?setMenu(null):showMenu(chat,event.currentTarget,event.currentTarget)}><MoreHorizontal/></button>
 </div>)}</nav>
 {!dialog&&error&&<p className="history-error" role="alert">{error}</p>}
 {guest?<div className="guest-account"><a onClick={()=>sessionStorage.setItem("uniflyleaf.intent","chat")} href="../auth/sign-in/">Sign In</a><a onClick={()=>sessionStorage.setItem("uniflyleaf.intent","chat")} href="../auth/sign-up/">Sign Up</a></div>:<AccountMenu openSettings={openSettings}/>}
 {menu&&<PopoverPortal><div className="chat-popover chat-context" style={position} ref={popup} role="menu" aria-label={"Manage "+displayTitle(menu.chat)} onKeyDown={event=>{
  const buttons=Array.from(popup.current!.querySelectorAll<HTMLButtonElement>("[role=menuitem]"));const index=buttons.indexOf(document.activeElement as HTMLButtonElement);
  if(["ArrowDown","ArrowUp","Home","End"].includes(event.key)){event.preventDefault();buttons[event.key==="Home"?0:event.key==="End"?buttons.length-1:(index+(event.key==="ArrowDown"?1:-1)+buttons.length)%buttons.length]?.focus()}
  if(event.key==="Escape"){event.preventDefault();setMenu(null);restore()}else if(event.key==="Tab"){setMenu(null);restore()}
  event.stopPropagation();
 }}>
 <button role="menuitem" onClick={()=>{const chat=menu.chat;setMenu(null);void perform(chat,chat.pinned?"unpin":"pin")}}>{menu.chat.pinned?<PinOff/>:<Pin/>}{menu.chat.pinned?"Unpin":"Pin chat"}</button>
 <button role="menuitem" onClick={()=>{setTitle(displayTitle(menu.chat));setDialog({chat:menu.chat,action:"rename"});setMenu(null)}}><Pencil/>Rename</button>
 <button role="menuitem" className="danger" onClick={()=>{setDialog({chat:menu.chat,action:"delete"});setMenu(null)}}><Trash2/>Delete permanently</button>
 </div></PopoverPortal>}
 {dialog&&<PopoverPortal><dialog className="chat-dialog" ref={modal} aria-labelledby="chat-dialog-title" aria-describedby={dialog.action==="delete"?"delete-description":undefined} onCancel={event=>{event.preventDefault();dismiss()}} onClose={()=>{if(!busy){setDialog(null);restore()}}}>
 <form onSubmit={event=>{event.preventDefault();if(!busy&&(dialog.action==="delete"||titleValid))void perform(dialog.chat,dialog.action,dialog.action==="rename"?title.trim():undefined)}}>
 <h2 id="chat-dialog-title">{dialog.action==="delete"?"Delete this chat permanently?":"Rename chat"}</h2>
 {dialog.action==="delete"?<p id="delete-description">This conversation and its messages will be permanently deleted. This action cannot be undone.</p>:<label>Chat title<input autoFocus value={title} maxLength={160} disabled={busy} onChange={event=>setTitle(event.target.value)} aria-invalid={!titleValid}/><small>1–80 characters · {Array.from(title.trim()).length}/80</small></label>}
 {error&&<p role="alert">{error}</p>}<div className="dialog-actions"><button type="button" autoFocus={dialog.action==="delete"} disabled={busy} onClick={dismiss}>Cancel</button><button type="submit" className={dialog.action==="delete"?"danger-solid":"new"} disabled={busy||(dialog.action==="rename"&&!titleValid)}>{busy?"Saving…":dialog.action==="delete"?"Delete permanently":"Save title"}</button></div>
 </form></dialog></PopoverPortal>}
 </aside>
}
