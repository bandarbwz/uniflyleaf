import {useEffect,useState} from "react";
import {Layers3,X,ChevronLeft,ChevronRight,Maximize2,Minimize2,Info} from "lucide-react";
export function ReferencePanel({close,page,setPage}:{close:()=>void;page:number;setPage:(page:number)=>void}){
const [expanded,setExpanded]=useState(false);
useEffect(()=>{function key(e:KeyboardEvent){if(e.key==="Escape"){if(expanded)setExpanded(false);else close()}}window.addEventListener("keydown",key);return()=>window.removeEventListener("keydown",key)},[expanded,close]);
return <aside aria-label="Reference" className={"reference"+(expanded?" expanded":"")}><header><Layers3/><h2>Reference</h2><button aria-label="Close reference" onClick={close}><X/></button></header><p>Relevant page from the university handbook.</p><div className="refbar"><button aria-label="Previous page" disabled={page===1} onClick={()=>{setPage(page-1)}}><ChevronLeft/></button><strong>Page {page} of 59</strong><button aria-label="Next page" disabled={page===59} onClick={()=>{setPage(page+1)}}><ChevronRight/></button><button aria-label="Expand reference" aria-pressed={expanded} onClick={()=>setExpanded(!expanded)}>{expanded?<Minimize2/>:<Maximize2/>}</button></div>
<iframe key={page} title={'City University handbook page '+page} src={'preview-assets/handbook.pdf#page='+page+'&toolbar=0'}/>
<a className="sourceSwitch" href={"preview-assets/handbook.pdf#page="+page} target="_blank" rel="noreferrer">Open handbook page {page}</a></aside>
}
