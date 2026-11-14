import {useState} from "react";
import {Copy,ThumbsUp,ThumbsDown,Share2} from "lucide-react";
import {ChatReasoning} from "./ui/chat-reasoning";
import type {Turn} from "../lib/utils";
export function Message({turn,processing}:{turn:Turn;processing:boolean}){
const [vote,setVote]=useState(0),[notice,setNotice]=useState("");
const text=[turn.answer,turn.calculation].filter(Boolean).join("\n");
return <article className="turn"><div className="question"><span className="avatar">A</span><div><b>You</b><p>{turn.question}</p></div></div><h3 className="identity"><span className="assistant-mark" aria-label="UniFlyleaf"><img src="../landing/components/footer-wordmark.png" alt=""/></span></h3><div className="reply">{turn.progress.length>0 && <ChatReasoning defaultValue={processing?"progress":""} processing={processing} partsInAccordion={processing?turn.progress.slice(0,2):turn.progress} renderMessagePart={p=>p}/>}{processing?<span role="status" aria-label="Preparing response" className="typing">● ● ●</span>:<div className="answer"><p>{turn.answer}</p>{turn.calculation&&<><p>Here’s the calculation:</p><code>{turn.calculation}</code></>}<div className="actions"><button aria-label="Copy response" onClick={async()=>{try{await navigator.clipboard.writeText(text);setNotice("Copied")}catch{setNotice("Copy unavailable")}}}><Copy/></button>{[1,-1].map(v=><button key={v} aria-label={v===1?"Helpful":"Not helpful"} aria-pressed={vote===v} onClick={()=>setVote(vote===v?0:v)}>{v===1?<ThumbsUp/>:<ThumbsDown/>}</button>)}{typeof navigator.share==="function"&&<button aria-label="Share response" onClick={()=>navigator.share({text}).catch(()=>{})}><Share2/></button>}<small role="status">{notice}</small></div></div>}</div></article>;
}
