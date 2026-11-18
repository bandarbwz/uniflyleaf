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
