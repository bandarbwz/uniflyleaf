import {acceptPart,checkManifest,partFile,sections,type Progress} from "./export-parts";
import {session} from "./account-data";
import {localPreview} from "./preview-data";
export type ExportChallenge={challenge_id:string;expires_at:string;methods:{password:boolean;google:boolean};owner:string;multipart?:boolean;data_complete?:boolean;parts?:number};
const pendingKey="uniflyleaf.export.pending";
const maximum=8*1024*1024;
const progressKey="uniflyleaf.export.multipart";
function progress():Progress|null{try{const p=JSON.parse(sessionStorage.getItem(progressKey)||"null");if(p&&Date.parse(p.expires_at)>Date.now())return p}catch{}sessionStorage.removeItem(progressKey);return null}
function saveJSON(value:unknown,filename:string){const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:"application/json"})),link=document.createElement("a");try{link.href=url;link.download=filename;document.body.append(link);link.click()}finally{link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)}}
type Auth={signInWithPassword(value:{email:string;password:string}):Promise<{data:{user:{id:string}|null};error:Error|null}>;signInWithOAuth(value:{provider:"google";options:{redirectTo:string;queryParams:{prompt:string}}}):Promise<{error:Error|null}>};
async function auth():Promise<Auth>{return (await import(new URL("../auth/session.js",document.baseURI).href)).auth}
export function pendingExport():ExportChallenge|null{
 try{const value=JSON.parse(sessionStorage.getItem(pendingKey)||"null");if(!value||typeof value.challenge_id!=="string"||typeof value.owner!=="string"||!Number.isFinite(Date.parse(value.expires_at))||Date.parse(value.expires_at)<=Date.now()){sessionStorage.removeItem(pendingKey);return null}const p=progress();return p&&p.owner===value.owner?{...value,multipart:true,data_complete:p.data_complete,parts:p.next_part-1}:value}catch{sessionStorage.removeItem(pendingKey);return null}
}
async function post(path:string,body:object){
 if(localPreview)throw Error("Personal data export is unavailable in design preview.");
 const current=await session();if(!current)throw Error("Sign in again to export your data.");
 const response=await fetch("/api/account/export"+path,{method:"POST",headers:{"Content-Type":"application/json",Authorization:"Bearer "+current.access_token},body:JSON.stringify(body),cache:"no-store",credentials:"same-origin"});
 if(!response.headers.get("content-type")?.includes("application/json"))throw Error("Export was not completed. No file was created.");
 const text=await response.text();if(text.length>maximum)throw Error("Export exceeds the safe size. No file was created; authenticated multipart JSON delivery is required.");
 let data;try{data=JSON.parse(text)}catch{throw Error("Export was incomplete. No file was created.")}
 if(!response.ok)throw Error(typeof data.error==="string"?data.error:"Export failed. No file was created.");
 return {data,owner:current.user.id};
}
export async function beginExport():Promise<ExportChallenge>{
 sessionStorage.removeItem("uniflyleaf.export.oauth");sessionStorage.removeItem(progressKey);
 const {data,owner}=await post("/start",{});
 if(typeof data.challenge_id!=="string"||!Number.isFinite(Date.parse(data.expires_at))||!data.methods)throw Error("Export verification is unavailable.");
 const pending={challenge_id:data.challenge_id,expires_at:data.expires_at,methods:data.methods,owner};sessionStorage.setItem(pendingKey,JSON.stringify(pending));return pending;
}
export async function verifyExportPassword(password:string){
 sessionStorage.removeItem("uniflyleaf.export.oauth");
 const pending=pendingExport(),current=await session();
 if(!pending||!current||current.user.id!==pending.owner||!current.user.email)throw Error("Start a new export verification for your account.");
 const result=await(await auth()).signInWithPassword({email:current.user.email,password});
 if(result.error)throw Error("Password verification failed. No export was created.");
 if(result.data.user?.id!==pending.owner)throw Error("Verification must use the same account.");
}
export async function verifyExportGoogle(){
 const pending=pendingExport(),current=await session();
 if(!pending||!current||current.user.id!==pending.owner)throw Error("Start a new export verification for your account.");
 sessionStorage.removeItem("uniflyleaf.deletion.oauth");
 sessionStorage.removeItem("uniflyleaf.flow");sessionStorage.removeItem("uniflyleaf.recovery");
 sessionStorage.setItem("uniflyleaf.export.oauth","1");
 const callback=new URL("../auth/",document.baseURI).href;
 const result=await(await auth()).signInWithOAuth({provider:"google",options:{redirectTo:callback,queryParams:{prompt:"select_account"}}});
 if(result.error){sessionStorage.removeItem("uniflyleaf.export.oauth");throw Error("Google verification could not start. No export was created.")}
}
export async function downloadPersonalData(){
 let pending=pendingExport();if(!pending)throw Error("Export verification expired. Start again.");
 let state=progress();
 if(!state){
  const {data,owner}=await post("",{challenge_id:pending.challenge_id});
  if(owner!==pending.owner)throw Error("Export must use the same account.");
  if(data.format==="uniflyleaf.personal-data.v1"){
   if(data.account?.id!==owner||data.complete!==true)throw Error("Export is incomplete. No file was created.");
   saveJSON(data,"uniflyleaf-my-data.json");sessionStorage.removeItem(pendingKey);return {done:true,message:"Your complete JSON export download has started."};
  }
  if(data.format!=="uniflyleaf.personal-data.multipart.v1"||data.owner_id!==owner||data.next_part!==1)throw Error("Multipart session cannot be resumed without its saved progress. Start a new verified export.");
  state={owner,export_id:data.export_id,expires_at:data.expires_at,next_token:data.next_token,next_part:1,chain_sha256:"0".repeat(64),data_complete:false,counts:Object.fromEntries(sections.map(s=>[s,0]))};
  sessionStorage.setItem(progressKey,JSON.stringify(state));
  pending={...pending,expires_at:data.expires_at};sessionStorage.setItem(pendingKey,JSON.stringify(pending));
 }
 if(state.owner!==pending.owner)throw Error("Export session belongs to a different account.");
 if(state.data_complete){
  const {data,owner}=await post("/manifest",{export_id:state.export_id,continuation:state.next_token});
  if(owner!==state.owner)throw Error("Export account changed.");checkManifest(data,state);
  saveJSON(data,`uniflyleaf-${state.export_id}-manifest.json`);sessionStorage.removeItem("uniflyleaf.export.oauth");
  return {done:true,keepAvailable:true,message:`Manifest download started for ${data.part_count} JSON parts. Keep every numbered part with the manifest; reconstruction verifies completeness.`};
 }
 const {data,owner}=await post("/part",{export_id:state.export_id,continuation:state.next_token});
 if(owner!==state.owner)throw Error("Export account changed.");
 const updated=await acceptPart(data,state);
 saveJSON(partFile(data),`uniflyleaf-${state.export_id}-part-${data.part_number}.json`);
 sessionStorage.setItem(progressKey,JSON.stringify(updated));
 return {done:false,message:updated.data_complete?"All data parts received. Download the JSON manifest to finish.":`Part ${data.part_number} download started. Export is incomplete; continue with the next JSON part. You can resume in this browser while the export session is valid.`};
}
export async function redownloadPersonalPart(number:number){
 const state=progress();if(!state||!Number.isInteger(number)||number<1||number>=state.next_part)throw Error("Choose an already received part from this export.");
 const {data,owner}=await post("/part",{export_id:state.export_id,continuation:state.next_token,requested_part:number});
 if(owner!==state.owner||data.export_id!==state.export_id||data.part_number!==number||data.format!=="uniflyleaf.personal-data.part.v1")throw Error("Unexpected export part.");
 // Normal part hash checks apply without advancing the active continuation.
 const {sha256}=await import("./export-parts");if(await sha256(data.payload_json)!==data.sha256)throw Error("Export checksum failed.");
 saveJSON(partFile(data),`uniflyleaf-${state.export_id}-part-${number}.json`);
}
export const exportService={start:beginExport,password:verifyExportPassword,google:verifyExportGoogle,download:downloadPersonalData,pending:pendingExport,redownload:redownloadPersonalPart};
