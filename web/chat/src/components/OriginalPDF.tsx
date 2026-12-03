import {useEffect,useRef,useState} from "react";
import type {RenderPDFOptions} from "../lib/pdf-viewer";
type Renderer={renderPage:(options:RenderPDFOptions)=>Promise<void>};
export function OriginalPDF({page,zoom,sourceUrl,viewerUrl}:{page:number;zoom:number|null;sourceUrl?:string;viewerUrl?:string}){
 const container=useRef<HTMLDivElement>(null),canvas=useRef<HTMLCanvasElement>(null),text=useRef<HTMLDivElement>(null);
 const [width,setWidth]=useState(0),[state,setState]=useState<"loading"|"ready"|"error">("loading"),[attempt,retry]=useState(0);
 useEffect(()=>{const observer=new ResizeObserver(entries=>setWidth(Math.round(entries[0].contentRect.width)));observer.observe(container.current!);return()=>observer.disconnect()},[]);
 useEffect(()=>{
  if(!width)return;
  const controller=new AbortController();setState("loading");
  const url=viewerUrl||new URL("preview-assets/pdf-viewer.js",document.baseURI).href;
  async function render(){
   const renderer:Renderer=await import(url);if(controller.signal.aborted)return;
   await renderer.renderPage({canvas:canvas.current!,text:text.current!,url:sourceUrl||new URL("preview-assets/handbook.pdf",document.baseURI).href,page,width,zoom,signal:controller.signal,ephemeral:Boolean(sourceUrl)});
   if(!controller.signal.aborted)setState("ready");
  }
  render().catch(()=>{if(!controller.signal.aborted)setState("error")});
  return()=>controller.abort();
 },[width,page,zoom,attempt,sourceUrl,viewerUrl]);
 return <div className="pdf-scroll" ref={container} aria-busy={state==="loading"} tabIndex={0} role="region" aria-label={"Original handbook — PDF page "+page}>
 {state==="loading"&&<p role="status">Loading original PDF…</p>}
 {state==="error"&&<p role="alert">The PDF could not be displayed. <button onClick={()=>retry(n=>n+1)}>Try again</button>, or open the original below.</p>}
 <div className="pdf-page" hidden={state!=="ready"}><canvas ref={canvas} aria-hidden="true"/><div ref={text} className="textLayer"/></div>
 </div>
}
