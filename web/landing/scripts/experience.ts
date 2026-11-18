import {springValue} from 'motion';
import {attachTilt} from './tilt';
const stage=document.querySelector<HTMLElement>('.feature-stage')!;
const cards=[...stage.querySelectorAll<HTMLElement>('.feature-card')],dots=[...document.querySelectorAll<HTMLButtonElement>('[data-feature]')];
const reduced=matchMedia('(prefers-reduced-motion:reduce)');let active=2,drag:{x:number;y:number;time:number;pointer:number;moved:boolean}|null=null,suppress=false;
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
 dots.forEach((dot,i)=>dot.setAttribute('aria-pressed',String(i===active)));document.querySelector('.feature-announcement')!.textContent=`${active+1} of 5: ${cards[active].querySelector('h3')!.textContent}`;
}
cards.forEach((card,i)=>{card.querySelector('button')!.addEventListener('click',()=>show(i));attachTilt(card,card.querySelector<HTMLElement>('.feature-card-inner')!,3)});
document.querySelector('.feature-prev')!.addEventListener('click',()=>show(active-1));document.querySelector('.feature-next')!.addEventListener('click',()=>show(active+1));dots.forEach((dot,i)=>dot.addEventListener('click',()=>show(i)));
stage.addEventListener('keydown',event=>{const delta=event.key==='ArrowLeft'?-1:event.key==='ArrowRight'?1:0;if(delta){event.preventDefault();show(active+delta,true);cards[active].querySelector<HTMLButtonElement>('button')!.focus({preventScroll:true})}});
stage.addEventListener('pointerdown',event=>{if(event.button!==0)return;drag={x:event.clientX,y:event.clientY,time:performance.now(),pointer:event.pointerId,moved:false}});
stage.addEventListener('pointermove',event=>{if(!drag)return;const dx=event.clientX-drag.x,dy=event.clientY-drag.y;if(Math.abs(dy)>Math.abs(dx)&&!drag.moved)return;if(Math.abs(dx)>7){drag.moved=true;stage.setPointerCapture(event.pointerId);offset.jump(Math.max(-90,Math.min(90,dx*.35)))}});
function release(event:PointerEvent){if(!drag)return;const dx=event.clientX-drag.x,moved=drag.moved;drag=null;if(stage.hasPointerCapture(event.pointerId))stage.releasePointerCapture(event.pointerId);if(moved){suppress=true;show(active+(Math.abs(dx)>35?(dx>0?-1:1):0))}}
stage.addEventListener('pointerup',release);stage.addEventListener('pointercancel',()=>{drag=null;show(active,true)});stage.addEventListener('click',event=>{if(suppress){event.preventDefault();event.stopImmediatePropagation();suppress=false}},true);
window.addEventListener('resize',()=>show(active,true));reduced.addEventListener('change',()=>show(active,true));
document.querySelectorAll<HTMLElement>('.comparison-slot').forEach(slot=>attachTilt(slot,slot.querySelector<HTMLElement>('.comparison-card')!,6));
fetch('/api/chat/options',{cache:'no-store'}).then(response=>{if(!response.ok)throw Error();return response.json()}).then(data=>{document.querySelectorAll('.product-model').forEach(el=>el.textContent=data.model);document.querySelectorAll('.product-university').forEach(el=>el.textContent=data.universities[0].name)}).catch(()=>{/* Static preview retains only the known City University handbook. */});
show(active,true);

// Slow explanatory rotation, paused whenever the visitor is reading or interacting.
const experience = stage.closest<HTMLElement>('#experience')!;
const announcement = experience.querySelector<HTMLElement>('.feature-announcement')!;
const rotationIntervalMs = 10_000;
let timer: ReturnType<typeof setTimeout> | undefined;
let hovered = false, focused = false, visible = false;

function scheduleRotation() {
  clearTimeout(timer);
  const canRotate = visible && !reduced.matches && !document.hidden
    && !hovered && !focused && !drag;
  experience.dataset.autoplay = reduced.matches ? 'reduced' : canRotate ? 'playing' : 'paused';
  announcement.setAttribute('aria-live', canRotate ? 'off' : 'polite');
  if (canRotate) {
    timer = setTimeout(() => {
      show(active + 1);
      scheduleRotation();
    }, rotationIntervalMs);
  }
}
experience.addEventListener('pointerenter',event=>{if(event.pointerType==='mouse'){hovered=true;scheduleRotation()}});
experience.addEventListener('pointerleave',()=>{hovered=false;scheduleRotation()});
experience.addEventListener('focusin',()=>{focused=true;scheduleRotation()});
experience.addEventListener('focusout',()=>queueMicrotask(()=>{focused=experience.contains(document.activeElement);scheduleRotation()}));
for(const name of ['pointerdown','pointerup','pointercancel','keydown','click','wheel'])experience.addEventListener(name,scheduleRotation,{passive:true});
document.addEventListener('visibilitychange',scheduleRotation);reduced.addEventListener('change',scheduleRotation);
const visibility=new IntersectionObserver(entries=>{visible=entries.some(entry=>entry.isIntersecting&&entry.intersectionRatio>=.5);scheduleRotation()},{threshold:.5});visibility.observe(stage);scheduleRotation();
