import {useEffect,useLayoutEffect,useRef,useState,type ReactNode} from "react";

export type Mode = "light"|"dark";
export type Palette = {primary:string;secondary:string};
export type BrandConfig = {display_name:string;light:Palette;dark:Palette};
export type PublishedBrand = BrandConfig & {version:number;has_logo:boolean};
export type LoadLogo = (path:string,signal:AbortSignal)=>Promise<Blob>;
export const DEFAULT_COLORS:Record<Mode,Palette> = {
 light:{primary:"#193153",secondary:"#345f91"},
 dark:{primary:"#b8d2f3",secondary:"#98c6ff"}
};
export const MODES = ["light","dark"] as const;
export const COLORS = ["primary","secondary"] as const;
const SURFACES:Record<Mode,string[]> = {light:["#edf4fc","#ffffff"],dark:["#193153","#263c65"]};
const themePreference = "uniflyleaf.theme";

function luminance(hex:string){
 const weights=[0.2126,0.7152,0.0722];
 return weights.reduce((sum,weight,i)=>{
  const value=parseInt(hex.slice(i*2+1,i*2+3),16)/255;
  return sum+weight*(value<=0.04045?value/12.92:((value+0.055)/1.055)**2.4);
 },0);
}

export function colorIssue(mode:Mode,color:string){
 if(!/^#[0-9a-f]{6}$/i.test(color))return "Enter a six-digit hex color, such as #193153.";
 const lightness=luminance(color);
 if(SURFACES[mode].some(surface=>{
  const background=luminance(surface);
  return (Math.max(lightness,background)+0.05)/(Math.min(lightness,background)+0.05)<4.5;
 }))return mode==="light"?"Choose a darker color for sufficient contrast.":"Choose a lighter color for sufficient contrast.";
 return "";
}

function blend(color:string,neutral:string,part:number){
 return "#"+[1,3,5].map(offset=>Math.round(parseInt(color.slice(offset,offset+2),16)*part
  +parseInt(neutral.slice(offset,offset+2),16)*(1-part)).toString(16).padStart(2,"0")).join("");
}

function contrast(first:string,second:string){
 const a=luminance(first),b=luminance(second);
 return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
}

/** Presentation only. A published configuration still contains just the two colors per mode. */
export function deriveBrandTokens(mode:Mode,primary:string,secondary:string){
 const dark=mode==="dark";
 const neutral=dark?"#000000":"#ffffff";
 const base=blend(secondary,neutral,dark ? .12 : .075);
 const glass=blend(secondary,neutral,dark ? .18 : .045);
 const surface=blend(secondary,neutral,dark ? .235 : .10);
 const control=blend(secondary,neutral,dark ? .22 : .15);
 const grounds=[base,glass,surface,control];
 const read=(color:string)=> {
  const target=dark?"#ffffff":"#000000";
  for(let step=0;step<=20;step++){
   const candidate=blend(color,target,1-step/20);
   if(grounds.every(ground=>contrast(candidate,ground)>=4.5))return candidate;
  }
  return target;
 };
 return {
  "--tenant-base":base,"--tenant-glass":glass,"--tenant-surface":surface,"--tenant-control":control,
  "--tenant-ink":read(blend(primary,dark?"#ffffff":"#000000",dark ? .56 : .78)),
  "--tenant-muted":read(blend(primary,neutral,dark ? .72 : .76)),
  "--tenant-accent":read(secondary),"--tenant-lift":blend(secondary,neutral,dark ? .75 : .60),
  "--tenant-line":blend(secondary,surface,dark ? .39 : .32),
 };
}

const brandingPublished = "uniflyleaf:branding-published";

function publicationChannel(scope:string){
 if(typeof window.BroadcastChannel !== "function")return null;
 try{return new window.BroadcastChannel(brandingPublished+":"+scope);}
 catch{return null;}
}

export function notifyBrandingPublished(scope:string){
 const channel=publicationChannel(scope);
 if(!channel){
  window.dispatchEvent(new window.CustomEvent(brandingPublished,{detail:scope}));
  return;
 }
 channel.postMessage(null);
 channel.close();
}

export function usePublishedBranding(scope:string,load:(signal:AbortSignal)=>Promise<PublishedBrand>){
 const [record,setRecord]=useState<{scope:string;value:PublishedBrand}|null>(null);
 useEffect(()=>{
  let controller:AbortController;
  let live=true;
  function refresh(){
   controller?.abort();
   const current=new AbortController();
   controller=current;
   load(current.signal).then(value=>{
    if(live&&!current.signal.aborted)setRecord({scope,value});
   }).catch(()=>{
    if(live&&!current.signal.aborted)setRecord(null);
   });
  }
  function onPublished(event:Event){
   if((event as CustomEvent<string>).detail===scope)refresh();
  }
  const channel=publicationChannel(scope);
  channel?.addEventListener("message",refresh);
  window.addEventListener(brandingPublished,onPublished);
  refresh();
  window.addEventListener("focus",refresh);
  const timer=window.setInterval(()=>{if(!document.hidden)refresh()},30000);
  return ()=>{
   live=false;controller.abort();window.removeEventListener("focus",refresh);window.clearInterval(timer);
   window.removeEventListener(brandingPublished,onPublished);
   channel?.close();
  };
 },[scope,load]);
 return record?.scope===scope?record.value:null;
}

export function useBrandLogo(path:string|null,load:LoadLogo){
 const [asset,setAsset]=useState<{path:string;url:string;load:LoadLogo}|null>(null);
 useEffect(()=>{
  if(!path)return;
  const controller=new AbortController();
  let url:string|undefined;
  load(path,controller.signal).then(blob=>{
   if(controller.signal.aborted||!["image/png","image/jpeg"].includes(blob.type))return;
   url=URL.createObjectURL(blob);
   setAsset({path,url,load});
  }).catch(()=>{});
  return ()=>{controller.abort();if(url)URL.revokeObjectURL(url);};
 },[path,load]);
 return asset?.path===path&&asset.load===load?asset.url:null;
}

function savedMode():Mode{
 try{return localStorage.getItem(themePreference)==="dark"?"dark":"light";}
 catch{return "light";}
}

export function usePilotAppearance(){
 const [mode,update]=useState<Mode>(savedMode);
 useEffect(()=>{
  function sync(){update(savedMode());}
  window.addEventListener("storage",sync);
  window.addEventListener("pageshow",sync);
  return ()=>{window.removeEventListener("storage",sync);window.removeEventListener("pageshow",sync);};
 },[]);
 function setMode(value:Mode){
  update(value);
  try{localStorage.setItem(themePreference,value);}catch{/* The current tab still switches mode. */}
 }
 return [mode,setMode] as const;
}

export function AppearanceToggle({mode,change,label="Chat appearance"}:{mode:Mode;change:(mode:Mode)=>void;label?:string}){
 return <div className="theme pilot-appearance" role="group" aria-label={label}>
  {MODES.map(value=><button key={value} type="button" aria-pressed={mode===value}
    onClick={()=>change(value)}>{value==="light"?"Light":"Dark"}</button>)}
 </div>;
}

export function BrandIdentity({name,logo}:{name:string;logo:string|null}){
 const mark=Array.from(name.trim()).find(char=>char.trim())?.toUpperCase()||"U";
 return <div className="sidebrand pilot-brand-identity">
  {logo?<img className="pilot-brand-logo" alt="" src={logo}/>:<span className="pilot-brand-mark" aria-hidden="true">{mark}</span>}
  <strong>{name}</strong>
 </div>;
}

export function PilotThemeFrame({mode,palette,className,children}:{mode:Mode;palette?:Palette;className:string;children:ReactNode}){
 const container=useRef<HTMLDivElement>(null);
 const primary=palette&&!colorIssue(mode,palette.primary)?palette.primary:DEFAULT_COLORS[mode].primary;
 const secondary=palette&&!colorIssue(mode,palette.secondary)?palette.secondary:DEFAULT_COLORS[mode].secondary;
 const isCustom=primary.toLowerCase()!==DEFAULT_COLORS[mode].primary||secondary.toLowerCase()!==DEFAULT_COLORS[mode].secondary;
 useLayoutEffect(()=>{
  const style=container.current?.style;
  style?.setProperty("--pilot-brand-primary",primary);
  style?.setProperty("--pilot-brand-secondary",secondary);
  for(const [key,value] of Object.entries(deriveBrandTokens(mode,primary,secondary)))style?.setProperty(key,value);
 },[mode,primary,secondary]);
 return <div ref={container} className={className+" pilot-themed"+(mode==="dark"?" dark":"")} data-ui
  data-brand-custom={isCustom?"true":undefined}>
  {children}
 </div>;
}
