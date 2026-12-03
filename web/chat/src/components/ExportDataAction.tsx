import {useEffect,useState} from "react";
import {exportService,type ExportChallenge} from "../lib/personal-export";
export function ExportDataAction({service=exportService}:{service?:Omit<typeof exportService,"download"|"redownload">&{redownload?:(part:number)=>Promise<void>;download:()=>Promise<{done:boolean;message:string;keepAvailable?:boolean}|void>}}){
 const [challenge,setChallenge]=useState<ExportChallenge|null>(()=>service.pending());
 const [partNumber,setPartNumber]=useState("1");
 const [password,setPassword]=useState(""),[busy,setBusy]=useState(false),[message,setMessage]=useState(()=>sessionStorage.getItem("uniflyleaf.export.error")||"");
 useEffect(()=>{sessionStorage.removeItem("uniflyleaf.export.error")},[]);
 async function download(){const result=await service.download();setChallenge(!result||(result.done&&!result.keepAvailable)?null:service.pending());setMessage(result?.message||"Your complete JSON export download has started.")}
 async function run(work:()=>Promise<void>){if(busy)return;setBusy(true);setMessage("");try{await work()}catch(error){setMessage(error instanceof Error?error.message:"Export failed. No file was created.")}finally{setPassword("");setBusy(false)}}
 return <div className="password-row"><div><h4>Your data</h4><p>Download your personal data as JSON.</p>
 {challenge&&<><p>{challenge.multipart?"This verified export can continue in this browser until its session expires. Keep every numbered part and the final manifest.":"Sign in again to the same account before downloading. Verification expires after five minutes."}</p>
 {!challenge.multipart&&challenge.methods.password&&<><label>Current password<input type="password" autoComplete="current-password" value={password} disabled={busy} onChange={e=>setPassword(e.target.value)}/></label><button disabled={busy||!password} onClick={()=>run(async()=>{await service.password(password);await download()})}>Verify password and export</button></>}
 {!challenge.multipart&&challenge.methods.google&&<button disabled={busy} onClick={()=>run(service.google)}>Verify with Google</button>}
 <button disabled={busy} onClick={()=>run(async()=>{await download()})}>{challenge.multipart?(challenge.data_complete?"Download JSON manifest":"Download next JSON part"):"Download after verification"}</button>
 {challenge.multipart&&service.redownload&&<><label>Previous JSON part<input type="number" min={1} max={challenge.parts||1} value={partNumber} onChange={e=>setPartNumber(e.target.value)} disabled={busy}/></label><button disabled={busy} onClick={()=>run(async()=>{await service.redownload!(Number(partNumber));setMessage("Previous JSON part download started. Active export progress was preserved.")})}>Re-download part</button></>}
 </>}
 <p role="status">{busy?"Preparing export…":message}</p></div><button disabled={busy} onClick={()=>run(async()=>setChallenge(await service.start()))}>Export My Data</button></div>
}
