import {useEffect,useId,useRef,type CSSProperties} from "react";
import {Check,ChevronDown,Pipette} from "lucide-react";
import {COLORS,DEFAULT_COLORS,MODES,colorIssue,type BrandConfig,type Mode,type Palette} from "./PilotBranding";

export const brandPresets:readonly {label:string;palettes:Pick<BrandConfig,"light"|"dark">}[]=[
 {label:"UniFlyleaf Blue",palettes:DEFAULT_COLORS},
 {label:"Crimson",palettes:{light:{primary:"#67172d",secondary:"#a92646"},dark:{primary:"#ffd7de",secondary:"#ffa1b2"}}},
 {label:"Forest",palettes:{light:{primary:"#154432",secondary:"#256c4c"},dark:{primary:"#d3f5df",secondary:"#8fddb4"}}},
 {label:"Violet",palettes:{light:{primary:"#3e245f",secondary:"#684299"},dark:{primary:"#f0dfff",secondary:"#d6b3fa"}}},
 {label:"Amber",palettes:{light:{primary:"#664014",secondary:"#805122"},dark:{primary:"#fff0d4",secondary:"#f7c782"}}}
];

type HSL=[number,number,number];
function toHsl(hex:string):HSL{
 const [r,g,b]=[1,3,5].map(pos=>Number.parseInt(hex.slice(pos,pos+2),16)/255);
 const max=Math.max(r,g,b), min=Math.min(r,g,b), d=max-min, light=(max+min)/2;
 if(!d)return [0,0,Math.round(light*100)];
 const hue=max===r?(g-b)/d:max===g?(b-r)/d+2:(r-g)/d+4;
 return [Math.round((hue*60+360)%360)%360,Math.round(d/(1-Math.abs(2*light-1))*100),Math.round(light*100)];
}
function toHex([h,s,l]:HSL){
 const saturation=s/100, light=l/100, a=saturation*Math.min(light,1-light);
 const channel=(n:number)=>{
  const k=(n+h/30)%12;
  return Math.round((light-a*Math.max(-1,Math.min(k-3,9-k,1)))*255).toString(16).padStart(2,"0");
 };
 return "#"+channel(0)+channel(8)+channel(4);
}

type ColorKey=`${Mode}.${keyof Palette}`;
const modeName:Record<Mode,string>={light:"Light Mode",dark:"Dark Mode"};
const heading=(field:keyof Palette)=>field==="primary"?"Primary":"Secondary";

function ColorField({mode,field,value,open,toggle,change,disabled}:{
 mode:Mode;field:keyof Palette;value:string;open:boolean;disabled:boolean;toggle:(state:boolean)=>void;
 change:(color:string)=>void;
}){
 const id=useId(), group=useRef<HTMLDivElement>(null);
 const trigger=useRef<HTMLButtonElement>(null);
 const parsed=/^#[0-9a-f]{6}$/i.test(value)?value:DEFAULT_COLORS[mode][field];
 const hsl=toHsl(parsed), issue=colorIssue(mode,value);
 const label=modeName[mode]+" "+field+" color";
 useEffect(()=>{
  if(!open)return;
  function dismiss(event:PointerEvent){
   if(event.target instanceof Node&&!group.current?.contains(event.target))toggle(false);
  }
  document.addEventListener("pointerdown",dismiss);
  return ()=>document.removeEventListener("pointerdown",dismiss);
 },[open,toggle]);
 function update(index:number,value:number){
  const next=[...hsl] as HSL;next[index]=value;change(toHex(next));
 }
 return <div ref={group} className="qa-field brand-color-field" onKeyDown={event=>{
  if(event.key!=="Escape"||!open)return;
  event.preventDefault();event.stopPropagation();toggle(false);trigger.current?.focus();
 }} onBlur={event=>{
  if(open&&event.relatedTarget instanceof Node&&!event.currentTarget.contains(event.relatedTarget))toggle(false);
 }}>
  <label htmlFor={id}>{heading(field)}</label>
  <div className="qa-input brand-color-value">
   <button type="button" ref={trigger} disabled={disabled} className="brand-color-swatch"
    style={{"--brand-color":parsed} as CSSProperties} aria-label={"Choose "+label.toLowerCase()}
    aria-controls={id+"-picker"} aria-expanded={open} aria-haspopup="dialog"
    onClick={()=>toggle(!open)}/>
   <input id={id} value={value} maxLength={7} disabled={disabled} aria-label={label}
    spellCheck={false} autoComplete="off" aria-invalid={!!issue} aria-describedby={issue?id+"-error":undefined}
    onChange={event=>change(event.currentTarget.value)}/>
   <button type="button" className="brand-color-chevron" aria-label={(open?"Close ":"Open ")+label.toLowerCase()+" picker"}
    aria-controls={id+"-picker"} aria-expanded={open} disabled={disabled} onClick={()=>toggle(!open)}>
    <ChevronDown aria-hidden="true"/>
   </button>
  </div>
  <div className="qa-popover brand-color-popover" id={id+"-picker"} data-open={open}
   aria-hidden={!open} inert={!open} role="dialog" aria-label={label+" picker"}>
   <div className="brand-color-picked" style={{"--brand-color":parsed} as CSSProperties}>
    <span aria-hidden="true"/><output>{parsed.toUpperCase()}</output>
   </div>
   {["Hue","Saturation","Lightness"].map((name,index)=><label key={name} className="brand-slider">
    <span>{name}<output>{hsl[index]}{index===0?"°":"%"}</output></span>
    <input type="range" className={"brand-slider-"+name.toLowerCase()} min={0} max={index===0?359:100}
     step={1} value={hsl[index]} aria-label={name} style={{"--brand-hue":hsl[0]} as CSSProperties}
     onChange={event=>update(index,Number(event.currentTarget.value))}/>
   </label>)}
  </div>
  {issue&&<span id={id+"-error"} className="brand-error">{issue}</span>}
 </div>;
}

export function BrandingColorControls({draft,disabled,openColor,setOpenColor,change}:{
 draft:BrandConfig;disabled:boolean;openColor:ColorKey|null;setOpenColor:(key:ColorKey|null)=>void;
 change:(next:BrandConfig)=>void;
}){
 const selected=brandPresets.findIndex(({palettes})=>MODES.every(mode=>COLORS.every(field=>
  draft[mode][field].toLowerCase()===palettes[mode][field].toLowerCase())));
 return <div className="brand-color-controls">
  <div className="brand-color-groups">{MODES.map(mode=><fieldset key={mode} disabled={disabled}>
   <legend>{modeName[mode]}</legend>
   <div className="brand-color-pair">{COLORS.map(field=>{
    const key=`${mode}.${field}` as const;
    return <ColorField key={key} mode={mode} field={field} value={draft[mode][field]} disabled={disabled}
     open={!disabled&&openColor===key} toggle={open=>setOpenColor(open?key:null)}
     change={color=>change({...draft,[mode]:{...draft[mode],[field]:color}})}/>;
   })}</div>
  </fieldset>)}</div>
  <div className="brand-presets" role="group" aria-label="Theme presets">
   <h3>Theme presets</h3>
   <div className="brand-preset-options">
    {brandPresets.map(({label,palettes},index)=><button key={label} type="button" className="admin-pill qa-choice brand-preset"
     aria-label={label} aria-pressed={selected===index} title={label} disabled={disabled}
     onClick={()=>{setOpenColor(null);change({...draft,...palettes});}}>
     <span className="brand-preset-colors" aria-hidden="true">
      {[palettes.light.primary,palettes.light.secondary,palettes.dark.secondary,palettes.dark.primary].map(color=>
       <i key={color} style={{"--brand-color":color} as CSSProperties}/>)}
     </span>
     {selected===index&&<Check aria-hidden="true"/>}
    </button>)}
    <button type="button" className="admin-pill qa-choice brand-custom" aria-pressed={selected<0} disabled={disabled}
     onClick={event=>{
      setOpenColor("light.primary");
      event.currentTarget.closest(".brand-color-controls")?.querySelector<HTMLButtonElement>(".brand-color-swatch")?.focus();
     }}><Pipette aria-hidden="true"/>Custom color</button>
   </div>
  </div>
 </div>;
}
