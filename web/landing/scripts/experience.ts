import {springValue} from 'motion';
import {attachTilt} from './tilt';

const experience=document.querySelector<HTMLElement>('#experience')!;
const panels=experience.querySelector<HTMLElement>('.feature-panels')!;
const reduced=matchMedia('(prefers-reduced-motion:reduce)');
const tabs=[...experience.querySelectorAll<HTMLButtonElement>('[role="tab"]')];
type Drag={x:number;y:number;time:number;pointer:number;moved:boolean};

function createCarousel(panel:HTMLElement){
 const stage=panel.querySelector<HTMLElement>('.feature-stage')!;
 const cards=[...stage.querySelectorAll<HTMLElement>('.feature-card')];
 const dots=[...panel.querySelectorAll<HTMLButtonElement>('[data-feature]')];
 const announcement=panel.querySelector<HTMLElement>('.feature-announcement')!;
 let active=2,drag:Drag|null=null,suppress=false;
 const wrap=(n:number)=>(n+cards.length)%cards.length;
 const spring={stiffness:260,damping:32,mass:.65,restDelta:.001};
 const positions=cards.map((_,i)=>springValue<number>(i-2,spring)),offset=springValue<number>(0,spring);
 let spacing=0;
 function renderCard(index:number){const relative=positions[index].get();cards[index].style.transform=`translate3d(${relative*spacing+offset.get()}px,${Math.abs(relative)*15}px,${-Math.abs(relative)*55}px) rotateZ(${relative*4.5}deg) scale(${1-Math.abs(relative)*.065})`}
 positions.forEach((position,index)=>position.on('change',()=>renderCard(index)));offset.on('change',()=>cards.forEach((_,i)=>renderCard(i)));
 function show(index:number,instant=false){
  active=wrap(index);
  const width=cards[0].offsetWidth;spacing=innerWidth<=650?Math.min(width*.79,210):width*.55;
  if(instant||reduced.matches)offset.jump(0);else offset.set(0);
  cards.forEach((card,i)=>{const relative=wrap(i-active+2)-2;
   card.dataset.active=String(i===active);card.style.zIndex=String(10-Math.abs(relative));const button=card.querySelector<HTMLButtonElement>('.feature-activate')!;button.tabIndex=i===active?0:-1;button.setAttribute('aria-current',String(i===active));
   if(instant||reduced.matches)positions[i].jump(relative);else positions[i].set(relative);
   renderCard(i);
  });
  dots.forEach((dot,i)=>dot.setAttribute('aria-pressed',String(i===active)));
  announcement.textContent=`${active+1} of ${cards.length}: ${cards[active].querySelector('h3')!.textContent}`;
 }
 cards.forEach((card,i)=>{card.querySelector('button')!.addEventListener('click',()=>show(i));attachTilt(card,card.querySelector<HTMLElement>('.feature-card-inner')!,3)});
 panel.querySelector('.feature-prev')!.addEventListener('click',()=>show(active-1));
 panel.querySelector('.feature-next')!.addEventListener('click',()=>show(active+1));
 dots.forEach((dot,i)=>dot.addEventListener('click',()=>show(i)));
 stage.addEventListener('keydown',event=>{const delta=event.key==='ArrowLeft'?-1:event.key==='ArrowRight'?1:0;if(delta){event.preventDefault();show(active+delta,true);cards[active].querySelector<HTMLButtonElement>('button')!.focus({preventScroll:true})}});
 stage.addEventListener('pointerdown',event=>{if(event.button!==0)return;drag={x:event.clientX,y:event.clientY,time:performance.now(),pointer:event.pointerId,moved:false}});
 stage.addEventListener('pointermove',event=>{if(!drag)return;const dx=event.clientX-drag.x,dy=event.clientY-drag.y;if(Math.abs(dy)>Math.abs(dx)&&!drag.moved)return;if(Math.abs(dx)>7){drag.moved=true;stage.setPointerCapture(event.pointerId);offset.jump(Math.max(-90,Math.min(90,dx*.35)))}});
 function release(event:PointerEvent){if(!drag)return;const dx=event.clientX-drag.x,moved=drag.moved;drag=null;if(stage.hasPointerCapture(event.pointerId))stage.releasePointerCapture(event.pointerId);if(moved){suppress=true;show(active+(Math.abs(dx)>35?(dx>0?-1:1):0))}}
 stage.addEventListener('pointerup',release);
 stage.addEventListener('pointercancel',()=>{drag=null;show(active,true)});
 stage.addEventListener('click',event=>{if(suppress){event.preventDefault();event.stopImmediatePropagation();suppress=false}},true);
 show(active,true);
 return {panel,stage,announcement,advance:()=>show(active+1),remeasure:()=>show(active,true),
   isDragging:()=>Boolean(drag),resetGesture:()=>{
    if(drag&&stage.hasPointerCapture(drag.pointer))stage.releasePointerCapture(drag.pointer);
    drag=null;suppress=false;
   }};
}

const carousels=tabs.map(tab=>createCarousel(document.getElementById(tab.getAttribute('aria-controls')!)!));
let mode=0;
const current=()=>carousels[mode];
const rotationIntervalMs=10_000;
const stageVisibility=new Map<Element,boolean>();
let timer:ReturnType<typeof setTimeout>|undefined;
let hovered=false,focused=false;

function scheduleRotation(){
 clearTimeout(timer);
 const carousel=current();
 const canRotate=Boolean(stageVisibility.get(carousel.stage)) && !reduced.matches && !document.hidden
   && !hovered && !focused && !carousel.isDragging();
 experience.dataset.autoplay=reduced.matches?'reduced':canRotate?'playing':'paused';
 carousel.announcement.setAttribute('aria-live',canRotate?'off':'polite');
 if(canRotate)timer=setTimeout(()=>{
  carousel.advance();scheduleRotation();
 },rotationIntervalMs);
}

function selectMode(index:number){
 if(mode===index)return;
 const previous=current();
 if(previous.panel.contains(document.activeElement))tabs[index].focus({preventScroll:true});
 previous.resetGesture();
 previous.announcement.setAttribute('aria-live','off');
 mode=index;
 tabs.forEach((tab,i)=>{
  tab.setAttribute('aria-selected',String(i===index));
  tab.tabIndex=i===index?0:-1;
  const panel=carousels[i].panel;
  panel.hidden=i!==index;
  panel.toggleAttribute('inert',i!==index);
  if(i===index)panel.removeAttribute('aria-hidden');
  else panel.setAttribute('aria-hidden','true');
 });
 current().remeasure();
 scheduleRotation();
}

tabs.forEach((tab,index)=>{
 tab.addEventListener('click',()=>selectMode(index));
 tab.addEventListener('keydown',event=>{
  const size=tabs.length;
  const next=event.key==='ArrowRight'?(index+1)%size:event.key==='ArrowLeft'?(index+size-1)%size:
    event.key==='Home'?0:event.key==='End'?size-1:-1;
  if(next<0)return;
  event.preventDefault();
  tabs[next].focus({preventScroll:true});
  selectMode(next);
 });
});
panels.dataset.ready='true';
experience.querySelector<HTMLElement>('.feature-mode')!.hidden=false;
window.addEventListener('resize',()=>current().remeasure());
reduced.addEventListener('change',()=>{current().remeasure();scheduleRotation()});

document.querySelectorAll<HTMLElement>('.comparison-slot').forEach(slot=>attachTilt(slot,slot.querySelector<HTMLElement>('.comparison-card')!,6));
fetch('/api/chat/options',{cache:'no-store'}).then(response=>{if(!response.ok)throw Error();return response.json()}).then(data=>{carousels[0].panel.querySelectorAll('.product-model').forEach(el=>el.textContent=data.model);carousels[0].panel.querySelectorAll('.product-university').forEach(el=>el.textContent=data.universities[0].name)}).catch(()=>{/* Static preview retains only the known City University handbook. */});
experience.addEventListener('pointerenter',event=>{if(event.pointerType==='mouse'){hovered=true;scheduleRotation()}});
experience.addEventListener('pointerleave',()=>{hovered=false;scheduleRotation()});
experience.addEventListener('focusin',()=>{focused=true;scheduleRotation()});
experience.addEventListener('focusout',()=>queueMicrotask(()=>{focused=experience.contains(document.activeElement);scheduleRotation()}));
for(const name of ['pointerdown','pointerup','pointercancel','keydown','click','wheel'])experience.addEventListener(name,scheduleRotation,{passive:true});
document.addEventListener('visibilitychange',scheduleRotation);
const visibility=new IntersectionObserver(entries=>{
 entries.forEach(entry=>stageVisibility.set(entry.target,entry.isIntersecting&&entry.intersectionRatio>=.5));
 scheduleRotation();
},{threshold:.5});
carousels.forEach(carousel=>visibility.observe(carousel.stage));
scheduleRotation();
