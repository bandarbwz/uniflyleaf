import {ExportDataAction} from "./ExportDataAction";
import {useEffect,useRef,useState} from "react";
import {ChartColumn,Check,Moon,Settings,Sun,UserRound,X} from "lucide-react";
import type {SettingsTab} from "./AccountMenu";
import {session,cachedProfile,readProfile,saveName,readQuota,resetPassword,signOut,type Profile,type Quota} from "../lib/account-data";
const tabs=[["Account",UserRound],["Usage",ChartColumn],["Appearance",Sun]] as const;
export function SettingsDialog({initial,dark,theme,close,currentQuota}:{currentQuota:Quota|null;initial:SettingsTab;dark:boolean;theme:(dark:boolean)=>void;close:()=>void}){
 const dialog=useRef<HTMLDialogElement>(null),generation=useRef(0);
 const [tab,setTab]=useState(initial),[email,setEmail]=useState(""),[name,setName]=useState(""),[profile,setProfile]=useState<Profile|null>(null),[quota,setQuota]=useState<Quota|null>(currentQuota),[message,status]=useState(""),[busy,setBusy]=useState(false);
 useEffect(()=>{
  const modal=dialog.current!;
  function escape(event:KeyboardEvent){if(event.key==="Escape"){event.preventDefault();event.stopImmediatePropagation();modal.close()}}
  window.addEventListener("keydown",escape,true);
  modal.showModal();
  return ()=>{window.removeEventListener("keydown",escape,true);modal.close()};
 },[]);
 useEffect(()=>{
  let alive=true;const version=++generation.current;status("");
  const current=()=>alive&&version===generation.current;
  if(tab==="Appearance" || (tab==="Account" && profile) || (tab==="Usage" && quota && Date.parse(quota.resets_at)>Date.now()))return;
  status("Loading…");
  async function load(){
   const user=await session();if(!current())return;
   if(!user){status(tab==="Usage"?"Sign in to view your usage.":"Sign in to view your account.");return}
   setEmail(user.user.email||"");
   const cached=cachedProfile(user.user.id);if(cached){setProfile(cached);setName(cached.name)}
   if(tab==="Usage"){const data=await readQuota();if(current()){setQuota(data);status("")}}
   else {const data=await readProfile();if(current()){status("");setProfile(data);setName(data.name)}}
  }
  load().catch(()=>{if(current())status(tab==="Usage"?"Usage is currently unavailable.":"Profile details are currently unavailable.")});
  return ()=>{alive=false};
 },[tab]);
 async function action(work:()=>Promise<void>){++generation.current;setBusy(true);status("");try{await work()}catch{status("Unable to complete this request. Please try again.")}finally{setBusy(false)}}
 return <dialog className="settings-dialog" ref={dialog} aria-labelledby="settings-title" onClose={close} onCancel={e=>{e.preventDefault();close()}} onClick={e=>{if(e.target===dialog.current){const r=dialog.current!.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)close()}}}>
 <div className="settings-grid"><aside><h2 id="settings-title"><Settings/>Settings</h2><nav aria-label="Settings sections">{tabs.map(([label,Icon])=><button disabled={busy} key={label} aria-current={tab===label?"page":undefined} onClick={()=>setTab(label)}><Icon/>{label}</button>)}</nav></aside>
 <section><button className="settings-close" aria-label="Close settings" onClick={close}><X/></button><h3>{tab}</h3>
 {tab==="Account"&&<><p>Manage your account information.</p><label>Full Name<input value={name} placeholder={!profile?"Loading saved profile…":undefined} maxLength={100} disabled={!profile||busy} onChange={e=>{++generation.current;setName(e.target.value);status("")}}/></label>
 {profile&&name.trim()!==profile.name&&<button disabled={busy||!name.trim()} onClick={()=>action(async()=>{const saved=await saveName(name.trim(),profile.university);setProfile(saved);setName(saved.name);status("Name saved.")})}>Save name</button>}
 <label>Email<input readOnly value={email}/></label><label>University<select disabled value={profile?.university||""}><option>{profile?.university||""}</option></select></label>
 <ExportDataAction/><div className="password-row"><div><h4>Password</h4><p>Reset your password.</p></div><button disabled={!email||busy} onClick={()=>action(async()=>{await resetPassword(email);status("Check your email for password recovery instructions.")})}>Reset Password</button></div><button disabled={busy} onClick={()=>action(signOut)}>Sign out</button></>}
 {tab==="Usage"&&quota&&<><p>Daily message usage</p><h4>{quota.used} of {quota.limit} messages used</h4><progress max={quota.limit} value={quota.used}/><p>{quota.remaining} remaining · {Math.round(quota.used*100/quota.limit)}% used</p><p>Resets {new Date(quota.resets_at).toLocaleString("en-MY",{timeZone:"Asia/Kuala_Lumpur"})} (Malaysia time)</p></>}
 {tab==="Appearance"&&<><p>Choose your chat appearance.</p><div className="appearance">{[false,true].map(n=><button key={String(n)} aria-pressed={dark===n} onClick={()=>theme(n)}>{n?<Moon/>:<Sun/>}{n?"Dark Mode":"Light Mode"}{dark===n&&<Check/>}</button>)}</div></>}
 <p role="status">{message}</p></section></div></dialog>
}
