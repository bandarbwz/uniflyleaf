import {springValue} from 'motion';
// The incumbent About interaction: stiffness 260, damping 32, mass .65, ±10°.
export function attachTilt(slot:HTMLElement,card:HTMLElement,maximum=10){
 const reduced=matchMedia('(prefers-reduced-motion: reduce)'),fine=matchMedia('(hover:hover) and (pointer:fine)');
 const options={stiffness:260,damping:32,mass:.65,restDelta:.001};
 const rx=springValue<number>(0,options),ry=springValue<number>(0,options);
 const render=()=>{card.style.transform=`rotateX(${rx.get()}deg) rotateY(${ry.get()}deg)`};
 const a=rx.on('change',render),b=ry.on('change',render);
 function reset(){if(reduced.matches||!fine.matches){rx.jump(0);ry.jump(0)}else{rx.set(0);ry.set(0)}}
 function move(event:PointerEvent){if(event.pointerType!=='mouse'||reduced.matches||!fine.matches)return;const r=slot.getBoundingClientRect(),x=Math.max(0,Math.min(1,(event.clientX-r.left)/r.width)),y=Math.max(0,Math.min(1,(event.clientY-r.top)/r.height));card.style.setProperty('--x',100*x+'%');card.style.setProperty('--y',100*y+'%');card.style.setProperty('--dx',(.5-x)*6+'px');card.style.setProperty('--dy',12-4*y+'px');rx.set((1-2*y)*maximum);ry.set((2*x-1)*maximum)}
 slot.addEventListener('pointermove',move);slot.addEventListener('pointerleave',reset);slot.addEventListener('pointercancel',reset);reduced.addEventListener('change',reset);fine.addEventListener('change',reset);
 return()=>{a();b();rx.destroy();ry.destroy();slot.removeEventListener('pointermove',move);slot.removeEventListener('pointerleave',reset);slot.removeEventListener('pointercancel',reset);reduced.removeEventListener('change',reset);fine.removeEventListener('change',reset)};
}
