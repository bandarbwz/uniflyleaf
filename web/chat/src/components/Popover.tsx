import {useLayoutEffect,useState,useEffect,type RefObject,type ReactNode} from "react";
import {createPortal} from "react-dom";

type Anchor=HTMLElement|{x:number;y:number};
export function usePopover(anchor:Anchor|null,popup:RefObject<HTMLElement|null>,close:()=>void){
 const [position,setPosition]=useState({left:8,top:8,width:200,maxHeight:300});
 useLayoutEffect(()=>{
  if(!anchor)return;
  function place(){
   const vw=window.visualViewport?.width??innerWidth, vh=window.visualViewport?.height??innerHeight;
   const ox=window.visualViewport?.offsetLeft??0,oy=window.visualViewport?.offsetTop??0;
   const rect=anchor instanceof HTMLElement?anchor.getBoundingClientRect():{left:anchor!.x,top:anchor!.y,bottom:anchor!.y,width:220};
   const width=Math.min(Math.max(rect.width,220),vw-16),height=Math.min(popup.current?.scrollHeight||180,320,vh-16);
   const top=rect.bottom+6+height<=oy+vh-8?rect.bottom+6:Math.max(oy+8,rect.top-height-6);
   setPosition({left:Math.max(ox+8,Math.min(rect.left,ox+vw-width-8)),top,width,maxHeight:Math.max(80,Math.min(320,oy+vh-top-8))});
  }
  place();window.addEventListener("resize",place);window.addEventListener("scroll",place,true);
  window.visualViewport?.addEventListener("resize",place);window.visualViewport?.addEventListener("scroll",place);
  return()=>{window.removeEventListener("resize",place);window.removeEventListener("scroll",place,true);window.visualViewport?.removeEventListener("resize",place);window.visualViewport?.removeEventListener("scroll",place)};
 },[anchor,popup]);
 useEffect(()=>{
  if(!anchor)return;
  function outside(event:PointerEvent){if(!popup.current?.contains(event.target as Node)&&!(anchor instanceof HTMLElement&&anchor.contains(event.target as Node)))close()}
  function focus(event:FocusEvent){if(!popup.current?.contains(event.target as Node)&&!(anchor instanceof HTMLElement&&anchor.contains(event.target as Node)))close()}
  document.addEventListener("pointerdown",outside);document.addEventListener("focusin",focus);
  return()=>{document.removeEventListener("pointerdown",outside);document.removeEventListener("focusin",focus)};
 },[anchor,close,popup]);
 return position;
}
export function PopoverPortal({children}:{children:ReactNode}){
 return createPortal(children,document.querySelector(".workspace")??document.body);
}
