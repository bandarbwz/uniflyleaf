import {clearDeletedAccount} from "../../../../scripts/deferred-account-deletion/deletion-state.mjs";
import {session} from "./account-data";
import {localPreview} from "./preview-data";
export type DeletionState={operation_id:string;expires_at:string;owner:string;methods:{password:boolean;google:boolean};verified?:boolean;receipt?:string};
const key="uniflyleaf.deletion.pending";
type Auth={signInWithPassword:(value:{email:string;password:string})=>Promise<{data:{user:{id:string}|null};error:Error|null}>;signInWithOAuth:(value:object)=>Promise<{error:Error|null}>;signOut:(value:object)=>Promise<unknown>};
async function auth():Promise<Auth>{return(await import(new URL("../auth/session.js",document.baseURI).href)).auth}
export function pendingDeletion():DeletionState|null{try{const p=JSON.parse(sessionStorage.getItem(key)||"null");if(p&&typeof p.operation_id==="string"&&typeof p.owner==="string"&&Date.parse(p.expires_at)>Date.now())return p}catch{}return null}
async function post(path:string,body:object,recovery=false){
 if(localPreview)throw Error("Account deletion is unavailable in design preview.");
 const current=recovery?null:await session();if(!recovery&&!current)throw Error("Sign in again.");
 const response=await fetch("/api/account/delete"+path,{method:"POST",headers:{"Content-Type":"application/json",...(current?{Authorization:"Bearer "+current.access_token}:{})},body:JSON.stringify(body),cache:"no-store",credentials:"omit"});
 const result=await response.json();
 if(!response.ok&&result.status!=="blocked")throw Object.assign(Error(typeof result.error==="string"?result.error:"Deletion could not be verified."),{status:response.status});
 return result;
}
export async function startDeletion():Promise<DeletionState>{
 const old=pendingDeletion();if(old?.receipt)throw Error("Resume the deletion you already confirmed.");
 const current=await session();if(!current)throw Error("Sign in again.");
 const data=await post("/start",{});const state={...data,owner:current.user.id};
 if(typeof data.operation_id!=="string"||!data.methods||!Number.isFinite(Date.parse(data.expires_at)))throw Error("Deletion verification is unavailable.");
 sessionStorage.setItem(key,JSON.stringify(state));return state;
}
export async function verifyDeletionPassword(password:string){
 const p=pendingDeletion(),current=await session();if(!p||!current||p.owner!==current.user.id||!current.user.email)throw Error("Start verification for the same account.");
 const result=await(await auth()).signInWithPassword({email:current.user.email,password});
 if(result.error||result.data.user?.id!==p.owner)throw Error("Password verification failed. No deletion was authorized.");
 sessionStorage.setItem(key,JSON.stringify({...p,verified:true}));
}
export async function verifyDeletionGoogle(){
 const p=pendingDeletion(),current=await session();if(!p||!current||p.owner!==current.user.id)throw Error("Start verification for the same account.");
 sessionStorage.removeItem("uniflyleaf.export.oauth");sessionStorage.removeItem("uniflyleaf.flow");sessionStorage.removeItem("uniflyleaf.recovery");
 sessionStorage.setItem("uniflyleaf.deletion.oauth","1");
 const result=await(await auth()).signInWithOAuth({provider:"google",options:{redirectTo:new URL("../auth/",document.baseURI).href,queryParams:{prompt:"select_account"}}});
 if(result.error){sessionStorage.removeItem("uniflyleaf.deletion.oauth");throw Error("Google verification could not start.")}
}
export async function confirmDeletion(confirmation:string){
 const p=pendingDeletion();if(!p||confirmation!=="DELETE")throw Error("Type DELETE to confirm.");
 const receipt=p.receipt||Array.from(crypto.getRandomValues(new Uint8Array(32)),n=>n.toString(16).padStart(2,"0")).join("");
 // Persist BEFORE sending: an HTTP timeout must not lose the recovery capability.
 // Server acceptance extends validity; the pre-confirm record is harmless without server authorization.
 sessionStorage.setItem(key,JSON.stringify({...p,receipt,expires_at:new Date(Date.now()+86400000).toISOString()}));
 try{return await post("/confirm",{operation_id:p.operation_id,receipt,confirmation})}
 catch(error){
  // Discard an unaccepted receipt only after the scoped status RPC also rejects it.
  // A network error or an already accepted operation must retain its recovery state.
  if((error as {status?:number}).status===403||(error as {status?:number}).status===400){
   try{await post("/status",{operation_id:p.operation_id,receipt},true)}
   catch(statusError){if((statusError as {status?:number}).status===403&&(statusError as Error).message==="Deletion could not be verified. Keep the recovery state and retry this operation."){
    const {receipt:ignored,...original}=p;sessionStorage.setItem(key,JSON.stringify({...original,verified:false}));
   }}
  }
  throw error;
 }
}
export async function resumeDeletion(){const p=pendingDeletion();if(!p?.receipt)throw Error("No pending deletion receipt.");return post("/resume",{operation_id:p.operation_id,receipt:p.receipt},true)}
export async function finishDeletion(){
 const p=pendingDeletion();
 await clearDeletedAccount(await auth(),undefined,p?.owner);
 // Retain only the scoped receipt long enough for a read-only status check after navigation.
 if(p?.receipt)sessionStorage.setItem(key,JSON.stringify({operation_id:p.operation_id,receipt:p.receipt,owner:"deleted-account",expires_at:p.expires_at}));
 // A full navigation discards in-memory conversations and profile caches.
 location.replace(new URL("../auth/?deletion=resume",document.baseURI).href);
}
export const deletionService={pending:pendingDeletion,start:startDeletion,password:verifyDeletionPassword,google:verifyDeletionGoogle,confirm:confirmDeletion,resume:resumeDeletion,finish:finishDeletion};
