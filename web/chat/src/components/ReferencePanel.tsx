import {useEffect,useState} from "react";
import {Layers3,X,ChevronLeft,ChevronRight,Maximize2,Minimize2,ZoomIn,ZoomOut,ExternalLink} from "lucide-react";
import {OriginalPDF} from "./OriginalPDF";
import type {Turn} from "../lib/utils";

const HANDBOOK="preview-assets/handbook.pdf", PAGE_COUNT=59;
type Props={sources:NonNullable<Turn["sources"]>;page:number;setPage:(page:number)=>void;close:()=>void};
export function ReferencePanel({sources,page,setPage,close}:Props){
 const [expanded,setExpanded]=useState(false),[mode,setMode]=useState<"excerpts"|"pdf">("excerpts"),[pdfPage,setPdfPage]=useState(page),[zoom,setZoom]=useState<number|null>(null);
 const pages=Array.from(new Set(sources.map(source=>source.pdf_page))),index=pages.indexOf(page);
 const shown=mode==="pdf"?pdfPage:page;
 useEffect(()=>{setPdfPage(page)},[page]);
 useEffect(()=>{
  function key(event:KeyboardEvent){
   if(event.key!=="Escape"||document.querySelector("dialog[open]"))return;
   if(expanded)setExpanded(false);else close();
  }
  window.addEventListener("keydown",key);return()=>window.removeEventListener("keydown",key);
 },[expanded,close]);
 return <aside aria-label="Reference" className={"reference"+(expanded?" expanded":"")}>
 <header><Layers3/><h2>Reference</h2><button aria-label="Close reference" onClick={close}><X/></button></header>
 {index<0?<p>Handbook passages appear here when an answer cites a source.</p>:<>
 <nav className="reference-modes" aria-label="Reference viewing mode"><button aria-pressed={mode==="excerpts"} onClick={()=>setMode("excerpts")}>UniFlyleaf View</button><button aria-pressed={mode==="pdf"} onClick={()=>setMode("pdf")}>Original PDF</button></nav>
 <div className="refbar"><button aria-label={mode==="pdf"?"Previous PDF page":"Previous cited page"} disabled={mode==="pdf"?pdfPage<=1:index===0} onClick={()=>mode==="pdf"?setPdfPage(p=>p-1):setPage(pages[index-1])}><ChevronLeft/></button>
 <strong>PDF page {shown}{mode==="pdf"?" / "+PAGE_COUNT:""}</strong><button aria-label={mode==="pdf"?"Next PDF page":"Next cited page"} disabled={mode==="pdf"?pdfPage>=PAGE_COUNT:index===pages.length-1} onClick={()=>mode==="pdf"?setPdfPage(p=>p+1):setPage(pages[index+1])}><ChevronRight/></button>
 <button aria-label={expanded?"Reduce reference":"Expand reference"} aria-pressed={expanded} onClick={()=>setExpanded(!expanded)}>{expanded?<Minimize2/>:<Maximize2/>}</button></div>
 {mode==="excerpts"?<article className="paper"><div className="paperhead">City University Malaysia</div><h3>International Student Handbook</h3>
 {Array.from(new Set(sources.filter(s=>s.pdf_page===page).map(s=>s.quote))).map(quote=><section key={quote}>{quote}</section>)}<footer>Handbook excerpt · PDF page {page}</footer></article>:<>
 <div className="pdf-tools" role="group" aria-label="PDF zoom"><button aria-label="Zoom out" disabled={zoom===50} onClick={()=>setZoom(z=>Math.max(50,(z??100)-25))}><ZoomOut/></button><button aria-label="Fit PDF to panel width" onClick={()=>setZoom(null)}><span aria-live="polite">{zoom===null?"Fit width":zoom+"%"}</span></button><button aria-label="Zoom in" disabled={zoom===200} onClick={()=>setZoom(z=>Math.min(200,(z??100)+25))}><ZoomIn/></button></div>
 <OriginalPDF key={pdfPage+"-"+zoom} page={pdfPage} zoom={zoom}/>
 <p className="pdf-fallback">PDF not displaying? Use the link below to open it in your browser.</p>
 </>}
 <a className="sourceSwitch" href={HANDBOOK+"#page="+shown} target="_blank" rel="noreferrer">Open original handbook · page {shown}<ExternalLink/></a>
 </>}
 </aside>
}
