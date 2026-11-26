import {useState} from "react";
import {deletionService,type DeletionState} from "../lib/account-deletion";
export function DeleteAccountAction({service=deletionService}:{service?:typeof deletionService}){
 const [state,setState]=useState<DeletionState|null>(()=>service.pending()),[open,setOpen]=useState(()=>Boolean(service.pending()));
 const [password,setPassword]=useState(""),[confirmation,setConfirmation]=useState(""),[busy,setBusy]=useState(false),[message,setMessage]=useState(()=>sessionStorage.getItem("uniflyleaf.deletion.error")||"");
 async function run(work:()=>Promise<void>){if(busy)return;setBusy(true);setMessage("");try{await work();setState(service.pending())}catch(e){setState(service.pending());setMessage(e instanceof Error?e.message:"Deletion could not be verified.")}finally{setPassword("");setBusy(false)}}
 async function result(data:{status:string;reason?:string}){
  if(data.status==="completed"){setMessage("Account deletion verified.");await service.finish()}
  else setMessage(data.status==="blocked"?"Deletion is blocked by a storage or schema dependency. Contact support; completion has not been verified.":"Deletion is pending. Keep this browser session and check again later. It has not been reported as complete.");
 }
 return <div className="password-row"><div><h4>Delete account</h4><p>Permanently delete your account and associated personal data.</p>
 {open&&<><p>This is irreversible and starts immediately after confirmation. You may use Export My Data above first; exporting is optional. Provider logs and backups follow separate retention rules.</p>
 {!state&&<button disabled={busy} onClick={()=>run(async()=>{setState(await service.start())})}>Start deletion verification</button>}
 {state&&!state.receipt&&<><p>Sign in again to the same account. Verification expires after five minutes.</p>
 {state.methods.password&&<><label>Current password for deletion<input type="password" autoComplete="current-password" value={password} disabled={busy} onChange={e=>setPassword(e.target.value)}/></label><button disabled={busy||!password} onClick={()=>run(async()=>{await service.password(password);setMessage("Identity checked. Final confirmation is still required.")})}>Verify password for deletion</button></>}
 {state.methods.google&&<button disabled={busy} onClick={()=>run(service.google)}>Verify Google for deletion</button>}
 <label>Type DELETE to confirm<input value={confirmation} autoComplete="off" disabled={busy} onChange={e=>setConfirmation(e.target.value)}/></label>
 <button disabled={busy||!state.verified||confirmation!=="DELETE"} onClick={()=>run(async()=>{await result(await service.confirm(confirmation))})}>Permanently delete my account</button></>}
 {state?.receipt&&<button disabled={busy} onClick={()=>run(async()=>{await result(await service.resume())})}>Check and resume deletion</button>}
 <p role="status">{busy?"Checking account deletion…":message}</p></>}
 </div><button disabled={busy} onClick={()=>setOpen(!open)}>{open?"Hide deletion options":"Delete Account"}</button></div>
}
