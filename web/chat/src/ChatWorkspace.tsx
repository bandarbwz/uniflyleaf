import {SettingsDialog} from "./components/SettingsDialog";
import type {SettingsTab} from "./components/AccountMenu";
import {createRoot} from "react-dom/client";
import {useState,useEffect,useRef} from "react";
import {PanelRightOpen,Menu} from "lucide-react";
import {Wave} from "./components/Wave";
import {Sidebar} from "./components/Sidebar";
import {ReferencePanel} from "./components/ReferencePanel";
import {session} from "./lib/account-data";
import {Composer,type ChatOptions} from "./components/Composer";
import {Message} from "./components/Message";
import {historyTitles,logo,type Turn,type Conversation} from "./lib/utils";

const demo = location.pathname.endsWith("/preview.html") && new URLSearchParams(location.search).has("demo");
function Workspace(){
 const [items,setItems]=useState<Conversation[]>(()=>historyTitles.map((title,i)=>({id:String(i),title,turns:[]})));
 const [active,setActive]=useState(""),[draft,setDraft]=useState(""),[pending,setPending]=useState(""),[ref,setRef]=useState(()=>innerWidth>820),[side,setSide]=useState(false),[dark,setDark]=useState(()=>localStorage.getItem("uniflyleaf.theme")==="dark");
 const feedback=useRef<HTMLDialogElement>(null),end=useRef<HTMLDivElement>(null);
 const [settings,setSettings]=useState<SettingsTab|null>(null);
 const activeView=useRef(active);activeView.current=active;
 const current=items.find(i=>i.id===active);
 const [options,setOptions]=useState<ChatOptions|null>(null);
 const [university,chooseUniversity]=useState(""),[error,setError]=useState(""),[attempt,retry]=useState(0);
 const serverIds=useRef(new Map<string,string>()),sending=useRef(false);
 useEffect(()=>{
   const controller=new AbortController();
   async function load(){
     try {
       const response=await fetch("/api/chat/options",{signal:controller.signal,cache:"no-store"});
       if(!response.ok) throw Error();
       const data:ChatOptions=await response.json();
       if(!data.model || !data.universities?.length) throw Error();
       setOptions(data);chooseUniversity(data.universities[0].id);setError("");
     } catch {if(!controller.signal.aborted)setError("Chat options are unavailable.");}
   }
   void load();return ()=>controller.abort();
 },[attempt]);
 useEffect(()=>{end.current?.scrollIntoView({block:"nearest"})},[active,current?.turns.length,pending]);
 useEffect(()=>{
   function sync(){setDark(localStorage.getItem("uniflyleaf.theme")==="dark")}
   window.addEventListener("storage",sync);window.addEventListener("pageshow",sync);
   return ()=>{window.removeEventListener("storage",sync);window.removeEventListener("pageshow",sync)};
 },[]);
 function select(id:string){setActive(id);setDraft("");setError(options?"":"Chat options are unavailable.");setSide(false)}
 async function send(){
   const question=draft.trim();
   if(!question || sending.current || (!demo && (!options || !university)))return;
   sending.current=true;
   const id=active||crypto.randomUUID();
   const turn:Turn={question,answer:"",progress:[]};
   setItems(old=>old.some(item=>item.id===id)?old.map(item=>item.id===id?{...item,turns:[...item.turns,turn]}:item):[{id,title:question,turns:[turn]},...old]);
   setActive(id);setDraft("");setPending(id);setError("");
   function finish(answer:string){
     setItems(old=>old.map(item=>item.id===id?{...item,turns:item.turns.map(entry=>entry===turn?{...turn,answer}:entry)}:item));
   }
   try {
     if(demo){
       await new Promise(resolve=>setTimeout(resolve,850));
       finish("Local design preview. Your message was received. In a signed-in chat, your handbook answer appears here.");
       return;
     }
     const user=await session();
     if(!user)throw Error("Sign in to send a message.");
     const response=await fetch("/api/chat",{method:"POST",headers:{"Content-Type":"application/json",Authorization:"Bearer "+user.access_token},
       body:JSON.stringify({question,model:options!.model,university_id:university,conversation_id:serverIds.current.get(id)})});
     const data=await response.json();
     if(!response.ok || typeof data.text!=="string" || !data.conversation_id)throw Error(data.text||data.error||"Chat service unavailable.");
     serverIds.current.set(id,data.conversation_id);
     finish(data.text);
   } catch(e){
     const message=e instanceof Error && !(e instanceof SyntaxError)?e.message:"Chat service unavailable.";
     finish(message);
     if(activeView.current===id)setDraft(previous=>previous || question);
   }
   finally{sending.current=false;setPending("");}
 }
 return <div className={"workspace"+(dark?" dark":"")+(ref?" has-ref":"")}>
 <Sidebar openSettings={setSettings} items={items} active={active} open={side} onClose={()=>setSide(false)} onNew={()=>select("")} onSelect={select} onFeedback={()=>{setSide(false);feedback.current?.showModal()}}/>
 <Wave/>
 <header className="tools"><button className="mobile" aria-label="Show history" onClick={()=>setSide(true)}><Menu/></button></header>
 <section className="center">{!ref&&<button className="showRef" onClick={()=>setRef(true)} aria-label="Open reference"><PanelRightOpen/>Reference</button>}
 {current?.turns.length?<div className="thread">{current.turns.map((turn,i)=><Message key={active+":"+i} turn={turn} processing={active===pending&&i===current.turns.length-1}/>)}<div ref={end}/></div>:<div className="welcome"><img src={logo} alt="UniFlyleaf"/><h1>Ready to assist you</h1><p>Ask me anything about your courses, handbook, or university policies.</p></div>}
 <Composer demo={demo} key={active} value={draft} change={setDraft} send={send} busy={Boolean(pending)} options={options} university={university} chooseUniversity={chooseUniversity} error={error} retry={()=>retry(n=>n+1)}/></section>
 <div className="refslot" hidden={!ref}><ReferencePanel close={()=>setRef(false)}/></div>
 {settings&&<SettingsDialog initial={settings} dark={dark} close={()=>setSettings(null)} theme={value=>{setDark(value);localStorage.setItem("uniflyleaf.theme",value?"dark":"light")}}/>}
 <dialog ref={feedback}><form method="dialog"><h2>Conversation feedback</h2><label>What could be better?<textarea key={active} defaultValue={sessionStorage.getItem("preview-feedback-"+active)||""} name="comment"/></label><p>Saved on this device for the preview.</p><button>Close</button> <button className="new" onClick={e=>{const form=e.currentTarget.form;if(form)sessionStorage.setItem("preview-feedback-"+active,String(new FormData(form).get("comment")||""))}}>Save feedback</button></form></dialog></div>
}
createRoot(document.getElementById("root")!).render(<Workspace/>);
