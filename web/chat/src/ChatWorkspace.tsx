import {GuestNotice} from "./components/GuestNotice";
import {guestMode,startGuest,guestQuota} from "./lib/guest";
import {SettingsDialog} from "./components/SettingsDialog";
import type {SettingsTab} from "./components/AccountMenu";
import {createRoot} from "react-dom/client";
import {useState,useEffect,useRef} from "react";
import {PanelRightOpen,Menu} from "lucide-react";
import {Wave} from "./components/Wave";
import {localPreview,previewChats,savePreviewChats} from "./lib/preview-data";
import {automaticTitle} from "./lib/conversations";
import {Sidebar} from "./components/Sidebar";
import {ReferencePanel} from "./components/ReferencePanel";
import {session,request,readQuota,type Quota} from "./lib/account-data";
import {Composer,type ChatOptions} from "./components/Composer";
import {Message} from "./components/Message";
import {logo,type Turn,type Conversation} from "./lib/utils";

const demo = localPreview;
function Workspace(){
 const [items,setItems]=useState<Conversation[]>(()=>demo?previewChats():[]);
 const [active,setActive]=useState(""),[draft,setDraft]=useState(""),[pending,setPending]=useState(""),[ref,setRef]=useState(false),[side,setSide]=useState(false),[dark,setDark]=useState(()=>localStorage.getItem("uniflyleaf.theme")==="dark");
 const feedback=useRef<HTMLDialogElement>(null),end=useRef<HTMLDivElement>(null);
 const [settings,setSettings]=useState<SettingsTab|null>(()=>!guestMode&&new URLSearchParams(location.search).get("export")==="1"?"Account":null);
 const activeView=useRef(active);activeView.current=active;
 const current=items.find(i=>i.id===active);
 const [options,setOptions]=useState<ChatOptions|null>(null);
 const [university,chooseUniversity]=useState(""),[error,setError]=useState(""),[attempt,retry]=useState(0);
 const serverIds=useRef(new Map<string,string>()),sending=useRef(false);
 const [quota,setQuota]=useState<Quota|null>(null),[page,setPage]=useState(1);
 const [sources,setSources]=useState<NonNullable<Turn["sources"]>>([]);
 const [feedbackId,setFeedbackId]=useState(""),[note,setNote]=useState(""),[feedbackStatus,setFeedbackStatus]=useState(""),[saving,setSaving]=useState(false);
 const [loading,setLoading]=useState(false),[guestReady,setGuestReady]=useState(false),[guestError,setGuestError]=useState("");
 const selection=useRef(0);
 useEffect(()=>{
   if(demo)return;
   let alive=true;
   if(guestMode){
     startGuest().then(status=>{if(!alive)return;setQuota(guestQuota(status));setGuestReady(true);
       if(status.turn){const turn:Turn={question:status.turn.question,answer:status.turn.answer.text,sources:status.turn.answer.sources,progress:[]};setItems([{id:"guest",title:"Guest trial",turns:[turn]}]);setActive("guest");showSource(turn.sources)}
     }).catch(error=>{if(alive)setGuestError(error instanceof Error?error.message:"The free trial is unavailable.")});
     return()=>{alive=false};
   }
   request<{conversations:Omit<Conversation,"turns">[]}>("conversations").then(({conversations})=>{
     if(!alive)return;
     for(const chat of conversations)serverIds.current.set(chat.id,chat.id);
     setItems(old=>[...old,...conversations.filter(chat=>!old.some(item=>serverIds.current.get(item.id)===chat.id)).map(chat=>({...chat,turns:[]}))]);
   }).catch(()=>{if(alive)setError("Could not load conversation history.")});
   readQuota().then(value=>{if(alive)setQuota(value)}).catch(()=>{if(alive)setError("Could not load message allowance.")});
   return ()=>{alive=false};
 },[]);
 async function openChat(id:string){
   if(guestMode){setGuestError("Sign in to start another conversation or access account features.");return}
   if(sending.current)return;
   const generation=++selection.current;
   select(id);setSources([]);setPage(1);setRef(false);setLoading(false);
   if(demo){showSource(items.find(item=>item.id===id)?.turns.at(-1)?.sources);return}
   if(!id||!serverIds.current.has(id))return;
   setLoading(true);
   try{
     const result=await request<{turns:{question:string;answer:{text:string;sources:Turn["sources"]}}[]}>("conversations/"+serverIds.current.get(id));
     if(generation!==selection.current)return;
     showSource(result.turns[result.turns.length-1]?.answer.sources);
     setItems(old=>old.map(item=>item.id===id?{...item,turns:result.turns.map(t=>({question:t.question,answer:t.answer.text,sources:t.answer.sources,progress:[]}))}:item));
   }catch{if(generation===selection.current)setError("Could not load this conversation.")}
   finally{if(generation===selection.current)setLoading(false)}
 }
 function showSource(evidence:Turn["sources"], selectedPage?:number){
   const valid=(evidence??[]).filter(source=>Number.isInteger(source.pdf_page)&&source.pdf_page>0&&source.quote?.trim());
   setSources(valid);
   setPage(selectedPage??valid[0]?.pdf_page??1);
   setRef(valid.length>0);
 }
 useEffect(()=>{if(demo)savePreviewChats(items)},[items]);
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
   if(!question || sending.current || (guestMode&&(!guestReady||quota?.remaining===0)) || (!demo && (!options || !university)))return;
   sending.current=true;
   const id=guestMode?"guest":active||crypto.randomUUID();
   const turn:Turn={question,answer:"",progress:[]};
   setItems(old=>old.some(item=>item.id===id)?old.map(item=>item.id===id?{...item,updated_at:new Date().toISOString(),turns:[...item.turns,turn]}:item):[{id,title:automaticTitle(question),updated_at:new Date().toISOString(),turns:[turn]},...old]);
   setActive(id);setDraft("");setPending(id);setError("");
   function finish(answer:string,sources:Turn["sources"]=[]){
     showSource(sources);
     setItems(old=>old.map(item=>item.id===id?{...item,turns:item.turns.map(entry=>entry===turn?{...turn,answer,sources}:entry)}:item));
   }
   try {
     if(demo){
       await new Promise(resolve=>setTimeout(resolve,850));
       finish("Local design preview. Your message was received. In a signed-in chat, your handbook answer appears here.");
       return;
     }
     const user=guestMode?null:await session();
     if(!guestMode&&!user)throw Error("Sign in to send a message.");
     const response=await fetch(guestMode?"/api/guest/chat":"/api/chat",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json",...(!guestMode?{Authorization:"Bearer "+user!.access_token}:{})},
       body:JSON.stringify({question,model:options!.model,university_id:university,...(!guestMode?{conversation_id:serverIds.current.get(id)}:{})})});
     const data=await response.json();
     if(data.quota)setQuota(data.quota);
     if(!response.ok || typeof data.text!=="string" || !data.conversation_id)throw Error(data.text||data.error||"Chat service unavailable.");
     if(!guestMode)serverIds.current.set(id,data.conversation_id);
     finish(data.text,data.sources);
   } catch(e){
     const message=e instanceof Error && !(e instanceof SyntaxError)?e.message:"Chat service unavailable.";
     finish(message);
     if(guestMode){try{const status=await startGuest();setQuota(guestQuota(status))}catch{setGuestReady(false);setGuestError("The trial could not be completed. Sign in to continue.")}}
     if(activeView.current===id)setDraft(previous=>previous || question);
   }
   finally{sending.current=false;setPending("");}
 }
 async function manageChat(id:string,action:import("./components/Sidebar").ChatAction,title?:string){
   if(sending.current)throw Error("Wait for the current response.");
   const savedId=serverIds.current.get(id);
   // Unsaved local drafts have no database row; never pretend that a saved row was removed.
   const result=!demo&&savedId?await request<{conversation?:Partial<Conversation>;deleted?:string}>("conversations/"+savedId+"/manage",{action,...(action==="rename"?{title}:{})}):null;
   if(action==="delete"){
     if(savedId&&!demo&&result?.deleted!==savedId)throw Error("Deletion was not confirmed.");
     setItems(old=>old.filter(item=>item.id!==id));serverIds.current.delete(id);
     if(activeView.current===id){++selection.current;select("");setSources([]);setRef(false);setLoading(false)}
   }else{
     if(savedId&&!demo){
       const row=result?.conversation;
       if(row?.id!==savedId || (action==="rename"?(row.title!==title||row.title_custom!==true):row.pinned!==(action==="pin")))throw Error("Save was not confirmed.");
     }
     setItems(old=>old.map(item=>item.id!==id?item:{...item,...(action==="rename"?{title:title!,title_custom:true}:{pinned:action==="pin"}),...result?.conversation,id}));
   }
 }
 return <div className={"workspace"+(dark?" dark":"")+(ref?" has-ref":"")}>
 <Sidebar guest={guestMode} canManage={id=>demo||serverIds.current.has(id)} manage={manageChat} disabled={Boolean(pending)} openSettings={guestMode?()=>setGuestError("Sign in to use account settings."):setSettings} items={guestMode?[]:items} active={active} open={side} onClose={()=>setSide(false)} onNew={()=>void openChat("")} onSelect={openChat} onFeedback={()=>{if(guestMode){setGuestError("Sign in to send conversation feedback.");setSide(false);return}setSide(false);setFeedbackId(serverIds.current.get(active)||"");setNote("");setFeedbackStatus("");feedback.current?.showModal()}}/>
 <Wave/>
 <header className="tools"><button className="mobile" aria-label="Show history" onClick={()=>setSide(true)}><Menu/></button></header>
 <section className="center">{!ref&&<button className="showRef" onClick={()=>setRef(true)} aria-label="Open reference"><PanelRightOpen/>Reference</button>}
 {current?.turns.length?<div className="thread">{current.turns.map((turn,i)=><Message showSource={page=>showSource(turn.sources,page)} key={active+":"+i} turn={turn} processing={active===pending&&i===current.turns.length-1}/>)}<div ref={end}/></div>:<div className="welcome"><img src={logo} alt="UniFlyleaf"/><h1>Ready to assist you</h1><p>Ask me anything about your courses, handbook, or university policies.</p></div>}
 {guestMode&&<GuestNotice used={quota?.remaining===0} error={guestError}/> }
 {!guestMode&&quota&&<small className="allowance">{quota.remaining} of {quota.limit} messages remaining today</small>}
 <Composer demo={demo} key={active} value={draft} change={setDraft} send={send} busy={Boolean(pending)||loading||quota?.remaining===0||(guestMode&&!guestReady)} options={options} university={university} chooseUniversity={chooseUniversity} error={error} retry={()=>retry(n=>n+1)}/></section>
 <div className="refslot" hidden={!ref}>{ref&&<ReferencePanel sources={sources} page={page} setPage={setPage} close={()=>setRef(false)}/>}</div>
 {settings&&<SettingsDialog currentQuota={quota} initial={settings} dark={dark} close={()=>setSettings(null)} theme={value=>{setDark(value);localStorage.setItem("uniflyleaf.theme",value?"dark":"light")}}/>}
 <dialog className="conversation-feedback" ref={feedback}><form onSubmit={async e=>{
   e.preventDefault();if(!feedbackId||saving||!note.trim())return;
   setSaving(true);
   try{await request("feedback",{conversation_id:feedbackId,note:note.trim()});feedback.current?.close()}
   catch{setFeedbackStatus("Could not save feedback. Please try again.")}
   finally{setSaving(false)}
 }}><h2>Conversation feedback</h2><label>What could be better?<textarea value={note} maxLength={2000} onChange={e=>setNote(e.target.value)}/></label>
 <p role="status">{feedbackId?feedbackStatus:"Open a saved conversation to leave feedback."}</p><button type="button" onClick={()=>feedback.current?.close()}>Close</button>
 <button className="new" disabled={!feedbackId||saving||!note.trim()}>Save feedback</button></form></dialog></div>
}
createRoot(document.getElementById("root")!).render(<Workspace/>);
