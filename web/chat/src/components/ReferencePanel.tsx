import {useEffect,useState} from "react";
import {Layers3,X,ChevronLeft,ChevronRight,Maximize2,Minimize2} from "lucide-react";
import type {Turn} from "../lib/utils";

type Props = {sources:NonNullable<Turn["sources"]>;page:number;setPage:(page:number)=>void;close:()=>void};
export function ReferencePanel({sources,page,setPage,close}:Props){
 const [expanded,setExpanded]=useState(false);
 const pages=Array.from(new Set(sources.map(source=>source.pdf_page)));
 const index=pages.indexOf(page);
 useEffect(()=>{
   function key(event:KeyboardEvent){
     if(event.key!=="Escape" || document.querySelector("dialog[open]"))return;
     if(expanded)setExpanded(false);else close();
   }
   window.addEventListener("keydown",key);
   return ()=>window.removeEventListener("keydown",key);
 },[expanded,close]);
 return <aside aria-label="Reference" className={"reference"+(expanded?" expanded":"")}>
   <header><Layers3/><h2>Reference</h2><button aria-label="Close reference" onClick={close}><X/></button></header>
   {index<0?<p>Handbook passages appear here when an answer cites a source.</p>:<>
     <div className="refbar"><button aria-label="Previous cited page" disabled={index===0} onClick={()=>setPage(pages[index-1])}><ChevronLeft/></button>
     <strong>PDF page {page}</strong><button aria-label="Next cited page" disabled={index===pages.length-1} onClick={()=>setPage(pages[index+1])}><ChevronRight/></button>
     <button aria-label="Expand reference" aria-pressed={expanded} onClick={()=>setExpanded(!expanded)}>{expanded?<Minimize2/>:<Maximize2/>}</button></div>
     <article className="paper"><div className="paperhead">City University Malaysia</div><h3>International Student Handbook</h3>
     {Array.from(new Set(sources.filter(s=>s.pdf_page===page).map(s=>s.quote))).map(quote=><section key={quote}>{quote}</section>)}
     <footer>Handbook excerpt · PDF page {page}</footer></article>
     <a className="sourceSwitch" href={"preview-assets/handbook.pdf#page="+page} target="_blank" rel="noreferrer">Open original handbook · page {page} ↗</a>
   </>}
 </aside>
}
