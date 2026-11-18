import type {Conversation} from "./utils";
import type {Profile,Quota} from "./account-data";
// This existing design-preview route is isolated from authentication, Groq and production storage.
export const localPreview=["localhost","127.0.0.1"].includes(location.hostname)&&location.pathname.endsWith("/preview.html")&&new URLSearchParams(location.search).has("demo");
const key="uniflyleaf.phase2.preview.v1";
const quote="Students who arrive within the first thirty (30) minutes after the commencement of the examination will be allowed to take the examination. However, no additional time will be given to these students.";
export const previewQuota:Quota={used:0,remaining:10,limit:10,resets_at:new Date(Date.now()+86400000).toISOString()};
export function previewChats():Conversation[]{
 try{const stored=localStorage.getItem(key);if(stored)return JSON.parse(stored)}catch{/* Reset corrupt preview fixtures only. */}
 return [
 {id:"preview-exam",title:"Late Exam Arrival",updated_at:"2026-11-17T12:00:00Z",turns:[{question:"I reached the exam hall 20 minutes late. Can I enter, and do I get extra time?",answer:"Design preview — handbook excerpt (not a live AI response):\n"+quote,sources:[{pdf_page:20,quote}],progress:[]}]},
 ...["Tuition Refund","Student Pass Renewal","Repeating a Subject"].map((title,i)=>({id:"preview-"+i,title,updated_at:"2026-11-16T12:00:00Z",turns:[]}))];
}
export function savePreviewChats(items:Conversation[]){localStorage.setItem(key,JSON.stringify(items))}
export function previewProfile():Profile{return JSON.parse(localStorage.getItem(key+".profile")||'{"name":"Test Student","university":"City University Malaysia"}')}
export function savePreviewProfile(profile:Profile){localStorage.setItem(key+".profile",JSON.stringify(profile));return profile}
