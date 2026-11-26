import topics from "./conversation-titles.json";
import type {Conversation} from "./utils";

export const TITLE_LIMIT = 80;
export function automaticTitle(question:string):string {
 const normalized=question.toLowerCase().replace(/[^a-z0-9 ]/g," ").replace(/\s+/g," ").trim();
 return topics.find(topic=>topic.patterns.every(pattern=>new RegExp(pattern).test(normalized)))?.title ?? "Student Enquiry";
}
export function displayTitle(chat:{title:string;title_custom?:boolean}):string {
 if(chat.title_custom)return chat.title;
 return automaticTitle(chat.title);
}
export function orderedChats(items:Conversation[]):Conversation[] {
 return [...items].sort((a,b)=>Number(Boolean(b.pinned))-Number(Boolean(a.pinned)) || (Date.parse(b.updated_at||"")||0)-(Date.parse(a.updated_at||"")||0));
}

const compactTopics:Record<string,string> = {
 "Late Exam Arrival":"Late Exam","Student Pass Renewal":"Pass Renewal",
 "Repeating a Subject":"Repeat Subject","Subject Registration":"Subject Registration",
 "Graduation Requirements":"Graduation","Attendance Requirements":"Attendance",
};
const titleFiller=new Set(`i im i'm me my we our you your a an the this that these those
 can can't cannot can’t could would will should do does did not am is are was were have has
 how what when where which who why if in for with from to at on of and or but about please
 help need want any all already just get got tell show provide unable possible possible
 أنا انا لي في من على إلى الى عن هل كيف متى وين أين اين ما ماذا هذا هذي هذه عندي أبغى ابغى
 بدي أحتاج احتاج ممكن لو سمحت أقدر اقدر لا لم لن أريد اريد أفعل افعل أسوي اسوي أعمل اعمل`
 .trim().split(/\s+/u));

/** Two short words from the owned first turn, never another AI request. */
export function studentConversationTitle(question?:string|null):string {
 const text=(question??"").normalize("NFKC")
  .replace(/https?:\/\/\S+|www\.\S+|\S+@\S+|\d[\d ().+-]{5,}\d/gi," ")
  .replace(/[\p{Cf}\p{Cc}]/gu," ").trim();
 if(!text)return "New Chat";
 const arabic=/\p{Script=Arabic}/u.test(text);
 if(!arabic){
  if(/\bgraduat(?:e|ion|ing)\b/i.test(text))return "Graduation";
  const topic=automaticTitle(text);
  if(topic!=="Student Enquiry")return compactTopics[topic]??topic.split(/\s+/u).slice(0,2).join(" ");
 }
 const words=(text.match(/[\p{L}][\p{L}\p{M}]*(?:['’][\p{L}\p{M}]+)*/gu)??[])
  .filter(word=>{
   const key=word.toLowerCase();
   return !titleFiller.has(key)&&!titleFiller.has(key.replace(/[\u064b-\u065f]/gu,""));
  }).slice(0,2);
 if(!words.length)return "New Chat";
 const short=words.map(word=>{
  const chars=Array.from(word);
  return chars.length>22?chars.slice(0,21).join("")+"…":word;
 }).join(" ");
 return arabic?short:short[0].toUpperCase()+short.slice(1);
}
