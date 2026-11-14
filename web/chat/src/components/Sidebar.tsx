import {AccountMenu,type SettingsTab} from "./AccountMenu";
import {Plus,MessageSquare,X} from "lucide-react";
import {logo,type Conversation} from "../lib/utils";
export function Sidebar({items,active,open,openSettings,onClose,onNew,onSelect,onFeedback}:{openSettings:(tab:SettingsTab)=>void;items:Conversation[];active:string;open:boolean;onClose:()=>void;onNew:()=>void;onSelect:(id:string)=>void;onFeedback:()=>void}){
return <aside className={"sidebar"+(open?" shown":"")}><div className="sidebrand"><img src={logo} alt="UniFlyleaf"/><button className="mobile" aria-label="Close history" onClick={onClose}><X/></button></div><button className="new" onClick={onNew}><Plus/>New Chat</button><button className="feedback" onClick={onFeedback}><MessageSquare/>Feedback</button><h4>Previous Chats</h4><nav>{items.map(i=><button key={i.id} aria-current={i.id===active?"page":undefined} onClick={()=>onSelect(i.id)}><MessageSquare/>{i.title}</button>)}</nav><AccountMenu openSettings={openSettings}/></aside>
}
