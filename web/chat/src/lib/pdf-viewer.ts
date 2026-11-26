// Loaded only when the student opens Original PDF. The document stays on this origin.
import {getDocument,GlobalWorkerOptions,TextLayer,type PDFDocumentProxy} from "pdfjs-dist";
GlobalWorkerOptions.workerSrc=new URL("pdf.worker.min.mjs",import.meta.url).href;
let documentPromise:Promise<PDFDocumentProxy>|undefined;
export type RenderPDFOptions={canvas:HTMLCanvasElement;text:HTMLDivElement;url:string;page:number;width:number;zoom:number|null;signal:AbortSignal;ephemeral?:boolean};
export async function renderPage({canvas,text,url,page,width,zoom,signal,ephemeral}:RenderPDFOptions){
 const isolated=ephemeral?getDocument({url}):undefined;
 if(!isolated&&!documentPromise)documentPromise=getDocument({url}).promise.catch(error=>{documentPromise=undefined;throw error});
 try{
 const pdf=await (isolated?.promise??documentPromise!);if(signal.aborted)return;
 const sheet=await pdf.getPage(page);if(signal.aborted)return;
 const base=sheet.getViewport({scale:1}),scale=Math.max(200,width-20)/base.width*(zoom??100)/100;
 const viewport=sheet.getViewport({scale}),ratio=Math.min(devicePixelRatio||1,2);
 canvas.width=Math.ceil(viewport.width*ratio);canvas.height=Math.ceil(viewport.height*ratio);
 canvas.style.width=viewport.width+"px";canvas.style.height=viewport.height+"px";
 text.parentElement!.style.width=viewport.width+"px";text.parentElement!.style.height=viewport.height+"px";
 text.style.setProperty("--total-scale-factor",String(scale));text.replaceChildren();
 const rendering=sheet.render({canvas,viewport,transform:ratio===1?undefined:[ratio,0,0,ratio,0,0]});
 const layer=new TextLayer({textContentSource:sheet.streamTextContent(),container:text,viewport});
 const cancel=()=>{rendering.cancel();layer.cancel()};signal.addEventListener("abort",cancel,{once:true});
 try{await Promise.all([rendering.promise,layer.render()])}finally{signal.removeEventListener("abort",cancel)}
 }finally{if(isolated)await isolated.destroy()}
}
