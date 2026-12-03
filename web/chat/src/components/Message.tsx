import {useState} from "react";
import {Copy,ThumbsUp,ThumbsDown,Share2} from "lucide-react";
import {ChatReasoning} from "./ui/chat-reasoning";
import type {Turn} from "../lib/utils";
export type MessageCitation = {
 id:string;label:string;accessibleLabel?:string;selected?:boolean;open:(trigger:HTMLButtonElement)=>void;
};
export function Message({turn,processing,showSource,citations}:{turn:Turn;processing:boolean;
 showSource?:(page:number)=>void;citations?:MessageCitation[];
}){
const [vote,setVote]=useState(0),[notice,setNotice]=useState("");
const text=[turn.answer,turn.calculation].filter(Boolean).join("\n");
return <article className="turn"><div className="question"><span className="avatar">A</span><div><b>You</b><p>{turn.question}</p></div></div><div className="reply">{turn.progress.length>0 && <ChatReasoning defaultValue={processing?"progress":""} processing={processing} partsInAccordion={processing?turn.progress.slice(0,2):turn.progress} renderMessagePart={p=>p}/>}{processing?<span role="status" aria-label="Preparing response" className="typing">● ● ●</span>:<div className="answer" role="group" aria-label="UniFlyleaf response"><p>{turn.answer}{citations?.length?<>{' '}<span className="answer-citations">{citations.map(citation=>
 <button key={citation.id} type="button" className="answer-citation"
  aria-controls={citation.selected?"student-reference":undefined} aria-label={citation.accessibleLabel}
  aria-pressed={Boolean(citation.selected)} onClick={event=>citation.open(event.currentTarget)}>{citation.label}</button>)}</span></>:null}</p>{!citations&&Array.from(new Set(turn.sources?.map(source=>source.pdf_page))).filter(page=>Number.isInteger(page)&&page>0).map(page=><button key={page} onClick={()=>showSource?.(page)}>PDF p. {page}</button>)}{turn.calculation&&<><p>Here’s the calculation:</p><code>{turn.calculation}</code></>}<div className="actions"><button aria-label="Copy response" onClick={async()=>{try{await navigator.clipboard.writeText(text);setNotice("Copied")}catch{setNotice("Copy unavailable")}}}><Copy/></button>{[1,-1].map(v=><button key={v} aria-label={v===1?"Helpful":"Not helpful"} aria-pressed={vote===v} onClick={()=>setVote(vote===v?0:v)}>{v===1?<ThumbsUp/>:<ThumbsDown/>}</button>)}{typeof navigator.share==="function"&&<button aria-label="Share response" onClick={()=>navigator.share({text}).catch(()=>{})}><Share2/></button>}<small role="status">{notice}</small></div></div>}</div></article>;
}
