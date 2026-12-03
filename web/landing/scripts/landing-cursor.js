// Restored Landing cursor: original 58px ring, 0.4 follow easing and book states.
(() => {
 if(!document.documentElement.classList.contains('landing-page'))return;
 const pointer=document.querySelector('#sitePointer'),frame=document.querySelector('#library'),fine=matchMedia('(pointer:fine)'),motion=matchMedia('(prefers-reduced-motion:reduce)');
 let x=0,y=0,px=0,py=0,pending=0;
 function follow(){pending=0;const k=motion.matches?1:.4;px+=(x-px)*k;py+=(y-py)*k;pointer.style.transform=`translate3d(${px-29}px,${py-29}px,0)`;if(Math.abs(px-x)+Math.abs(py-y)>.25)pending=requestAnimationFrame(follow)}
 function hide(){cancelAnimationFrame(pending);pending=0;document.body.classList.remove('tracking');frame?.contentDocument?.body.classList.remove('landing-tracking')}
 function contrast(target,kind){
  if(kind==='open'||kind==='spine')return true;
  if(target.closest('.uf-start'))return true;
  for(let el=target;el;el=el.parentElement){const color=getComputedStyle(el).backgroundColor.match(/[\d.]+/g);if(!color||(color.length===4&&Number(color[3])<.6))continue;const [r,g,b]=color.map(Number);return .2126*r+.7152*g+.0722*b<112}return false;
 }
 window.uniPointer=(lx,ly,kind='',inside=false,target=document.body)=>{
  if(!fine.matches)return hide();const box=inside?frame.getBoundingClientRect():{left:0,top:0};x=lx+box.left;y=ly+box.top;
  if(!document.body.classList.contains('tracking')){px=x;py=y}document.body.classList.add('tracking');pointer.className=kind;pointer.classList.toggle('light',contrast(target,kind));if(!pending)follow();
 };
 function track(event,inside=false){if(event.pointerType!=='mouse')return hide();const doc=inside?frame.contentDocument:document;const target=doc.elementFromPoint(event.clientX,event.clientY)||event.target,book=inside&&target.closest('.tape');const kind=book?(book.tabIndex===0?'open':'spine'):(target.closest('button,a,input,label,summary')?'btn':'');window.uniPointer(event.clientX,event.clientY,kind,inside,target);if(inside)frame.contentDocument.body.classList.add('landing-tracking')}
 document.addEventListener('pointermove',event=>track(event));document.documentElement.addEventListener('pointerleave',hide);window.addEventListener('blur',hide);fine.addEventListener('change',hide);
 function bind(){const doc=frame.contentDocument;if(!doc?.body||doc.body.dataset.landingCursor)return;doc.body.dataset.landingCursor='true';const style=doc.createElement('style');style.textContent='@media(pointer:fine){body.landing-tracking,body.landing-tracking *{cursor:none!important}}';doc.head.append(style);doc.addEventListener('pointermove',event=>track(event,true));doc.documentElement.addEventListener('pointerleave',hide)}
 frame.addEventListener('load',bind);bind();
})();
