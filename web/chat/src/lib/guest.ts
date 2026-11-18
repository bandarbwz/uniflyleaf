import type {Turn} from './utils';
import type {Quota} from './account-data';
export const guestMode=!location.pathname.endsWith('/preview.html')&&new URLSearchParams(location.search).get('guest')==='1';
export const guestLimit="You've used your free message. Sign up or sign in to continue chatting, start new conversations, and access your chat history.";
export type GuestStatus={limit:number;used:number;remaining:number;turn?:{question:string;answer:{text:string;sources:Turn['sources']}}|null};
export async function startGuest():Promise<GuestStatus>{
 const response=await fetch('/api/guest/session',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:'{}',cache:'no-store'});
 if(!response.headers.get("content-type")?.includes("application/json"))throw Error("The free trial is unavailable. Please sign in to continue.");
 const data=await response.json();if(!response.ok)throw Error(data.error||'The free trial is unavailable. Please sign in to continue.');return data;
}
export const guestQuota=(status:GuestStatus):Quota=>({used:status.used,limit:1,remaining:status.remaining,resets_at:''});
