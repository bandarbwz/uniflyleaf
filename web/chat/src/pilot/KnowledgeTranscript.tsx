import {useEffect,useId,useRef,useState} from "react";
import {FileText} from "lucide-react";
import {KnowledgeSelect} from "./KnowledgeBaseControls";
import type {Detail,Request} from "./KnowledgeBase";

const maxText=16_000;
const ocrUrl="/pilot/ocr-assets/v1/ocr-image.js";
const browserCanRead=()=>typeof Worker==="function"&&typeof createImageBitmap==="function"&&typeof WebAssembly==="object";

export function KnowledgeTranscript({detail,path,request,locked,changed,dirty,pending,loadImage,autoImage=false,onAutoImage}:{
  detail:Detail;path:string;request:Request;locked:boolean;changed:()=>void;
  dirty:(value:boolean)=>void;pending:(value:boolean)=>void;
  loadImage?:()=>Promise<Blob>;autoImage?:boolean;onAutoImage?:()=>void;
}){
  const image=detail.kind==="image";
  const initialPage=detail.pages.find(page=>!page.text)?.page??detail.pages[0]?.page??1;
  const original=(page:number)=>detail.pages.find(item=>item.page===page)?.text??"";
  const [open,setOpen]=useState(false);
  const [page,setPage]=useState(initialPage);
  const [value,setValue]=useState(()=>original(initialPage));
  const [confirmed,setConfirmed]=useState(false);
  const [busy,setBusy]=useState(false);
  const [message,setMessage]=useState("");
  const textId=useId();
  const automatic=useRef(autoImage);
  const canReadImage=!!loadImage&&browserCanRead();
  const canDiscard=()=>value===original(page)||window.confirm("Discard unsaved source text?");
  const unavailable=busy||locked;
  useEffect(()=>{
    if(automatic.current && canReadImage && !detail.pages[0]?.text && !locked){
      automatic.current=false;
      onAutoImage?.();
      setOpen(true);
      void suggest();
    }
  },[canReadImage,locked]); // Only newly uploaded, not manually opened, drafts auto-read.
  useEffect(()=>()=>{dirty(false);pending(false);},[dirty,pending]);

  function select(next:number){
    if(next===page||!canDiscard())return;
    setPage(next);setValue(original(next));setConfirmed(false);setMessage("");
    dirty(false);
  }
  function change(text:string){
    setValue(text);setConfirmed(false);dirty(text!==original(page));
  }
  async function suggest(profile?: "fast-english"){
    if(unavailable||!canDiscard())return;
    setBusy(true);pending(true);setMessage("");
    try{
      if(canReadImage && loadImage && !profile){
        const asset=await loadImage();
        if(asset.type!==detail.mime)throw Error("The draft file type could not be verified.");
        const local=await import(ocrUrl) as {readImageText:(image:Blob)=>Promise<string>};
        change(await local.readImageText(asset));
        setMessage("Read on this device. Check the text against the original before saving.");
        return;
      }
      const reply=await request<{page:number;revision:number;text:string;requires_review:true}>(path+"/ocr-suggestion",{
        page,revision:detail.revision,...(profile?{profile}:{}),
      });
      if(reply.page!==page||reply.revision!==detail.revision||reply.requires_review!==true)
        throw new Error("The draft changed. Reopen it before reviewing text.");
      change(reply.text);setMessage("Suggestion only. Compare every line with the original before confirming.");
    }catch(cause){setMessage(cause instanceof Error?cause.message:"Local OCR could not process this page.");}
    finally{setBusy(false);pending(false);}
  }
  async function save(event:React.FormEvent){
    event.preventDefault();
    if(unavailable||!confirmed||!value.trim()||value.length>maxText)return;
    setBusy(true);pending(true);setMessage("");
    try{
      await request(path+"/ocr-correction",{page,revision:detail.revision,text:value,confirmed:true});
      dirty(false);changed();
    }catch(cause){setMessage(cause instanceof Error?cause.message:"The reviewed text could not be saved.");}
    finally{setBusy(false);pending(false);}
  }
  if(!open)return <button type="button" className="admin-pill kb-action" disabled={locked}
    onClick={()=>setOpen(true)}><FileText aria-hidden="true"/> Review source text</button>;
  return <form className="pilot-knowledge-detail" onSubmit={event=>void save(event)} aria-label="Review source text">
    <h3>Review source text</h3>
    <p>Compare with the private original. Saving changes only this draft and does not approve or publish it.</p>
    {!image&&<KnowledgeSelect label="Source page" value={String(page)}
      options={detail.pages.map(item=>({value:String(item.page),label:"PDF page "+item.page+(item.text?"":" · OCR Pending")}))}
      change={next=>select(Number(next))} disabled={unavailable}/>}
    <div className="pilot-row">
      <button type="button" className="admin-pill kb-action" disabled={unavailable} onClick={()=>void suggest()}>
        {busy?"Reading…":canReadImage?"Read image on this device":"Suggest text with local OCR"}
      </button>
      {image&&!canReadImage&&<button type="button" className="admin-pill kb-action" disabled={unavailable}
        onClick={()=>void suggest("fast-english")}>Suggest English poster text</button>}
    </div>
    <label className="qa-field" htmlFor={textId}>
      <span>{image?"Image transcript":"Page transcript"}</span>
      <textarea className="qa-input" id={textId} rows={8} maxLength={maxText} disabled={unavailable}
        value={value} onChange={event=>change(event.target.value)}/>
    </label>
    <label>
      <input type="checkbox" checked={confirmed} disabled={unavailable||!value.trim()}
        onChange={event=>setConfirmed(event.target.checked)}/>
      {" "}I checked this text against the original and corrected errors.
    </label>
    {message&&<p className="pilot-notice" role="status">{message}</p>}
    <div className="pilot-row">
      <button className="qa-apply kb-action" type="submit"
        disabled={unavailable||!confirmed||!value.trim()||value.length>maxText}>Save verified text</button>
      <button type="button" className="admin-pill kb-action" disabled={unavailable} onClick={()=>{
        if(canDiscard()){setValue(original(page));setConfirmed(false);setMessage("");setOpen(false);dirty(false);}
      }}>Close text review</button>
    </div>
  </form>;
}
