const {test}=require('node:test'),assert=require('node:assert/strict'),{readFileSync}=require('node:fs'),{resolve}=require('node:path'),vm=require('node:vm'),{JSDOM}=require('jsdom');
const root=resolve(__dirname,'../../..');
function setup(reduce=true){
 const html=readFileSync(resolve(root,'web/landing/index.html'),'utf8'),dom=new JSDOM(html,{url:'http://localhost/landing/'}),win=dom.window;
 Object.defineProperty(win.document,"hidden",{value:false,configurable:true});
 const timers=new Map();let nextTimer=0;
 const reduced={matches:reduce,addEventListener(){},removeEventListener(){}};
 win.HTMLElement.prototype.getBoundingClientRect=function(){return{left:0,top:0,width:320,height:460,right:320,bottom:460}};
 Object.defineProperty(win.HTMLElement.prototype,'offsetWidth',{get(){return 320}});
 win.HTMLElement.prototype.setPointerCapture=function(){this.capture=true};win.HTMLElement.prototype.hasPointerCapture=function(){return !!this.capture};win.HTMLElement.prototype.releasePointerCapture=function(){this.capture=false};
 const context={IntersectionObserver:class{constructor(callback){this.callback=callback}observe(target){this.callback([{target,isIntersecting:true,intersectionRatio:1}])}},window:win,document:win.document,innerWidth:1440,matchMedia:q=>q.includes('reduced-motion')?reduced:{matches:true,addEventListener(){},removeEventListener(){}},performance,queueMicrotask,HTMLElement:win.HTMLElement,Element:win.Element,SVGElement:win.SVGElement,requestAnimationFrame:()=>0,cancelAnimationFrame(){},fetch:async()=>({ok:true,json:async()=>({model:'configured-model-fixture',universities:[{id:'city',name:'City University Malaysia'}]})}),setTimeout:(callback,ms)=>{if(ms!==10_000)return setTimeout(callback,ms);const id=++nextTimer;timers.set(id,callback);return id},clearTimeout:id=>{timers.delete(id);clearTimeout(id)},console};
 try{vm.runInNewContext(readFileSync(resolve(root,'web/landing/scripts/bundles/experience.js'),'utf8'),context)}catch(error){throw Error('Landing verification setup: '+error.message)}
 return{win,doc:win.document,reduced,timers,tick:()=>{const callback=[...timers.values()][0];assert.ok(callback);timers.clear();callback()},close:()=>win.close(),active:()=>win.document.querySelector('.feature-card[data-active=true] h3').textContent};
}
test('landing contains the requested hero, five real product previews and approved comparison',()=>{
 const app=setup();try{const {doc}=app;assert.equal(doc.querySelector('.hero-trial').textContent.trim(),'Try Now for Free');assert.equal(doc.querySelector('.hero-trial').getAttribute('href'),'../chat/?guest=1');
 assert.equal(doc.querySelectorAll('.feature-card').length,5);assert.equal(doc.querySelectorAll('.feature-dots button').length,5);assert.ok(doc.querySelector('a[href="#comparison"]'));
 const expected=['Handbook Access','Answer Source','Focus','User Effort','Target Users'];
 for(const card of doc.querySelectorAll('.comparison-card'))assert.deepEqual([...card.querySelectorAll('dt')].map(el=>el.textContent),expected);
 assert.match(doc.querySelectorAll('.comparison-card')[1].textContent,/Can reference uploaded files; check page references/);
 assert.doesNotMatch(doc.querySelectorAll('.comparison-card')[1].textContent,/General answers without direct references/);
 assert.ok(doc.querySelector('.comparison-official img[src="assets/uniflyleaf-logo.png"]'));
 assert.ok(doc.querySelector('#about .about-card'));assert.ok(doc.querySelector('#request form'));assert.equal(doc.querySelectorAll('#how .step').length,3);
 }finally{app.close()}
});
test('all carousel dots, arrows, side-card activation and keyboard navigation work',()=>{
 const app=setup();try{const{doc,win}=app;assert.equal(app.active(),'Clear Answers');
 doc.querySelector('.feature-next').click();assert.equal(app.active(),'Direct Handbook References');doc.querySelector('.feature-prev').click();assert.equal(app.active(),'Clear Answers');
 const titles=['Ask Your Question','Smart AI Assistance','Clear Answers','Direct Handbook References','Made for Your University'];
 for(const [index,dot] of [...doc.querySelectorAll('.feature-dots button')].entries()){dot.click();assert.equal(app.active(),titles[index]);assert.equal(dot.getAttribute('aria-pressed'),'true')}
 doc.querySelector('.feature-card[data-index="1"] button').click();assert.equal(app.active(),titles[1]);
 doc.querySelector('.feature-stage').dispatchEvent(new win.KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));assert.equal(app.active(),titles[2]);assert.equal(doc.activeElement.getAttribute('aria-label'),'Show Clear Answers');
 doc.querySelector('.feature-stage').dispatchEvent(new win.KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true}));assert.equal(app.active(),titles[1]);
 }finally{app.close()}
});
test('horizontal swipe navigates, vertical gesture preserves page scrolling, reduced motion stays deterministic',()=>{
 const app=setup();try{const{doc,win}=app,stage=doc.querySelector('.feature-stage');
 const event=(type,x,y)=>{const e=new win.MouseEvent(type,{clientX:x,clientY:y,bubbles:true,button:0});Object.defineProperties(e,{pointerType:{value:'touch'},pointerId:{value:1}});stage.dispatchEvent(e)};
 event('pointerdown',100,100);event('pointermove',200,105);event('pointerup',200,105);stage.click();assert.equal(app.active(),'Smart AI Assistance');
 event('pointerdown',100,100);event('pointermove',104,200);event('pointerup',104,200);assert.equal(app.active(),'Smart AI Assistance');
 for(const card of doc.querySelectorAll('.feature-card')){assert.ok(card.style.transform.includes('translate3d'));assert.doesNotMatch(card.style.transform,/NaN/)}
 const inner=doc.querySelector('.feature-card-inner');inner.dispatchEvent(new win.MouseEvent('pointermove',{clientX:200,clientY:100,bubbles:true}));assert.equal(inner.style.transform,'');
 }finally{app.close()}
});
test('product model and university names use current API options, without fictional active universities',async()=>{
 const app=setup();try{await Promise.resolve();await Promise.resolve();await new Promise(resolve=>setImmediate(resolve));assert.equal(app.doc.querySelector('.product-model').textContent,'configured-model-fixture');assert.equal(app.doc.querySelectorAll('.product-university').length,1);assert.equal(app.doc.querySelector('.product-university').textContent,'City University Malaysia')}finally{app.close()}
});

test('automatic rotation pauses for hover and focus, and reduced motion disables it',async()=>{
 const app=setup(false);try{const {doc,win}=app,section=doc.querySelector('#experience');assert.equal(section.dataset.autoplay,'playing');app.tick();assert.equal(app.active(),'Direct Handbook References');
 const hover=new win.MouseEvent('pointerenter');Object.defineProperty(hover,'pointerType',{value:'mouse'});section.dispatchEvent(hover);assert.equal(section.dataset.autoplay,'paused');assert.equal(app.timers.size,0);
 section.dispatchEvent(new win.MouseEvent('pointerleave'));assert.equal(section.dataset.autoplay,'playing');
 doc.querySelector('.feature-next').focus();assert.equal(section.dataset.autoplay,'paused');doc.activeElement.blur();await Promise.resolve();assert.equal(section.dataset.autoplay,'playing');
 assert.equal(doc.querySelector('.feature-auto'),null);
 Object.defineProperty(doc,'hidden',{value:true});doc.dispatchEvent(new win.Event('visibilitychange'));assert.equal(app.timers.size,0);
 }finally{app.close()}
 const reduced=setup();try{assert.equal(reduced.doc.querySelector('#experience').dataset.autoplay,'reduced');assert.equal(reduced.timers.size,0)}finally{reduced.close()}
});
test('section and navigation order match, and the official comparison logo is preserved',()=>{
 const app=setup();try{assert.deepEqual([...app.doc.querySelectorAll('main>section')].map(e=>e.id),['how','experience','about','comparison','faq','request']);assert.deepEqual([...app.doc.querySelectorAll('.glassnav .links a')].map(e=>e.textContent),['How It Works','Inside','About','Comparison','FAQ','Request']);assert.equal(app.doc.querySelector('.openai-logo').getAttribute('src'),'assets/openai-logo.svg')}finally{app.close()}
});
