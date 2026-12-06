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
 const app=setup();try{const {doc}=app;assert.equal(doc.querySelector('.hero-intro h1').firstChild.textContent.trim(),'Smarter Knowledge');
 assert.equal(doc.querySelector('.hero-intro h1 span').textContent,'Better Student Support');
 assert.deepEqual([...doc.querySelector('.account-actions').children].map(item=>item.textContent.trim()),['Login','Try Demo','Get Started']);
 assert.equal(doc.querySelector('.hero-trial').textContent.trim(),'Try Demo');
 assert.equal(doc.querySelector('.hero-trial').getAttribute('href'),'/demo/');
 for(const selector of ['.account-actions .demo-link','.glassnav .compact-demo'])assert.equal(doc.querySelector(selector).getAttribute('href'),doc.querySelector('.hero-trial').getAttribute('href'));
 assert.equal(doc.querySelectorAll('#feature-student .feature-card').length,5);assert.equal(doc.querySelectorAll('#feature-student .feature-dots button').length,5);assert.ok(doc.querySelector('a[href="#comparison"]'));
 const expected=['Policy Governance','Page Citations','Knowledge Gaps','Student Eligibility','AI Credits & Limits'];
 for(const card of doc.querySelectorAll('.comparison-card'))assert.deepEqual([...card.querySelectorAll('dt')].map(el=>el.textContent),expected);
 assert.equal(doc.querySelector('#comparison-title').textContent,'UniFlyleaf vs Ocelot');
 assert.equal(doc.querySelectorAll('.comparison-card')[1].querySelectorAll('dd').length,5);
 for(const dd of doc.querySelectorAll('.comparison-card dd'))assert.ok(dd.textContent.length<=42);
 assert.ok(doc.querySelector('.comparison-official img[src="assets/uniflyleaf-logo.png"]'));
 assert.ok(doc.querySelector('#about .about-card'));assert.equal(doc.querySelector('#request'),null);assert.equal(doc.querySelectorAll('#how .step').length,3);
 }finally{app.close()}
});
test('university Login and Try Demo are independent links',()=>{
 const app=setup();try{
  const login=app.doc.querySelector('.account-actions .login-link');
  assert.equal(login.tagName,'A');assert.equal(login.getAttribute('href'),'/pilot/login/');
  assert.equal(app.doc.querySelector('.account-actions .demo-link').getAttribute('href'),'/demo/');
  const gate=readFileSync(resolve(root,'web/landing/scripts/account-gate.js'),'utf8'), context={window:{},location:{assign:value=>{context.destination=value}}};
  vm.runInNewContext(gate,context);
  context.window.accountAction('login');assert.equal(context.destination,'/pilot/login/');
  const signIn=new JSDOM(readFileSync(resolve(root,'web/auth/sign-in/index.html'),'utf8'));
  assert.equal(signIn.window.document.querySelector('.demo-signin-link a').getAttribute('href'),'/demo/');
  signIn.window.close();
 }finally{app.close();}
});
test('all carousel dots, arrows, side-card activation and keyboard navigation work',()=>{
 const app=setup();try{const{doc,win}=app;assert.equal(app.active(),'Clear Answers');
 doc.querySelector('.feature-next').click();assert.equal(app.active(),'Direct Handbook References');doc.querySelector('.feature-prev').click();assert.equal(app.active(),'Clear Answers');
 const titles=['Ask Your Question','Smart AI Assistance','Clear Answers','Direct Handbook References','Made for Your University'];
 for(const [index,dot] of [...doc.querySelectorAll('#feature-student .feature-dots button')].entries()){dot.click();assert.equal(app.active(),titles[index]);assert.equal(dot.getAttribute('aria-pressed'),'true')}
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
 const app=setup();try{assert.deepEqual([...app.doc.querySelectorAll('main>section')].map(e=>e.id),['how','experience','about','comparison','faq']);assert.deepEqual([...app.doc.querySelectorAll('.glassnav .links a[href^="#"]')].map(e=>e.textContent),['How It Works','Inside','About','Comparison','FAQ']);assert.equal(app.doc.querySelector('#comparison img[alt="Ocelot"]').getAttribute('src'),'assets/ocelot-logo.svg')}finally{app.close()}
});

test('Student and Management reuse the carousel with independent selections and accessible tabs',()=>{
 const app=setup();
 try{
  const {doc,win}=app;
  const student=doc.querySelector('#feature-student'),management=doc.querySelector('#feature-management');
  const [st,mt]=doc.querySelectorAll('#experience [role="tab"]');
  const current=panel=>panel.querySelector('.feature-card[data-active="true"] h3').textContent;
  assert.equal(st.getAttribute('aria-selected'),'true');
  assert.equal(student.hidden,false);assert.equal(management.hidden,true);
  assert.equal(current(student),'Clear Answers');
  student.querySelector('.feature-prev').click();assert.equal(current(student),'Smart AI Assistance');
  st.focus();st.dispatchEvent(new win.KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));
  assert.equal(doc.activeElement,mt);assert.equal(mt.getAttribute('aria-selected'),'true');
  assert.equal(student.hidden,true);assert.equal(management.hidden,false);
  assert.equal(student.hasAttribute("inert"),true);assert.equal(student.getAttribute("aria-hidden"),"true");
  assert.equal(management.hasAttribute("inert"),false);assert.equal(management.getAttribute("aria-hidden"),null);
  assert.equal(current(management),'Dashboard Overview');
  assert.equal(management.querySelectorAll('img[src^="assets/product/management/"]').length,5);
  assert.doesNotMatch(management.textContent,/City University/i);
  management.querySelector('.feature-next').click();assert.equal(current(management),'Academic Catalog');
  [...management.querySelectorAll('[data-feature]')][0].click();assert.equal(current(management),'Knowledge Base');
  st.click();assert.equal(current(student),'Smart AI Assistance');
  mt.click();assert.equal(current(management),'Knowledge Base');
  for(let i=0;i<3;i++){st.click();mt.click();}
  assert.equal(doc.querySelectorAll('.feature-panels > .feature-panel:not([hidden]):not([inert])').length,1);
 }finally{app.close()}
});

test('five university FAQs preserve the original toggles and answer relationships',()=>{
 const app=setup();
 try{
  const {doc}=app;
  vm.runInNewContext(readFileSync(resolve(root,'web/landing/scripts/faq.js'),'utf8'),{document:doc});
  const qas=[...doc.querySelectorAll('#faq .qa')];
  assert.equal(qas.length,5);
  assert.equal(doc.querySelector('a[href="#request-section"]'),null);
  const ids=new Set();
  for(const qa of qas){
   const button=qa.querySelector('button');
   const id=button.getAttribute('aria-controls');
   const answer=doc.getElementById(id);
   assert.ok(!ids.has(id));ids.add(id);
   assert.equal(answer,qa.querySelector('.answer'));
   assert.equal(button.getAttribute('aria-expanded'),'false');
   button.click();assert.equal(button.getAttribute('aria-expanded'),'true');assert.equal(answer.inert,false);
   button.click();assert.equal(button.getAttribute('aria-expanded'),'false');assert.equal(answer.inert,true);
  }
 }finally{app.close()}
});

function setupShelf(){
 const html=readFileSync(resolve(root,'web/landing/library.html'),'utf8');
 const dom=new JSDOM(html,{url:'http://localhost/landing/library.html',pretendToBeVisual:true});
 const {window:win}=dom,{document:doc}=win;
 Object.defineProperty(doc,'fonts',{value:{ready:Promise.resolve()}});
 Object.defineProperty(win.HTMLElement.prototype,'offsetHeight',{get(){return 360}});
 win.HTMLElement.prototype.getBoundingClientRect=()=>({left:0,top:0,width:320,height:360,right:320,bottom:360});
 win.HTMLElement.prototype.getAnimations=()=>[];
 win.HTMLElement.prototype.animate=()=>({});
 const frames=[], reduced={matches:false,addEventListener(){}};
 const context=vm.createContext({
  window:win,document:doc,parent:win,innerWidth:1440,innerHeight:900,Image:win.Image,performance,
  matchMedia:()=>reduced,requestAnimationFrame:callback=>frames.push(callback),setTimeout,clearTimeout,
  ResizeObserver:class{observe(){}},
  IntersectionObserver:class{constructor(cb){this.cb=cb}observe(target){this.cb([{target,intersectionRatio:1}])}},
 });
 vm.runInContext(readFileSync(resolve(root,'web/landing/scripts/library.js'),'utf8'),context);
 return {win,doc,value:()=>vm.runInContext('T',context),reduced,
  frame:ms=>{assert.equal(frames.length,1,'animation loop must remain alive');frames.shift()(ms)},
  close:()=>win.close()};
}

test('book shelf remains animated, advances after three seconds, and responds to both arrows',()=>{
 const shelf=setupShelf();
 try{
  const start=shelf.value();
  shelf.frame(100);shelf.frame(3099);assert.equal(shelf.value(),start);
  shelf.frame(3100);assert.equal(shelf.value(),start+1);
  shelf.doc.querySelector('#prev').click();assert.equal(shelf.value(),start);
  shelf.frame(3116);
  shelf.doc.querySelector('#next').click();assert.equal(shelf.value(),start+1);
  shelf.frame(3132);
 }finally{shelf.close()}
});

test('book shelf pauses on hover and lets vertical wheel scrolling stay native',()=>{
 const shelf=setupShelf();
 try{
  const start=shelf.value(), element=shelf.doc.querySelector('#shelf');
  const pointer=(type)=>{const event=new shelf.win.Event(type);Object.defineProperty(event,'pointerType',{value:'mouse'});return event};
  element.dispatchEvent(pointer('pointerenter'));
  shelf.frame(100);shelf.frame(4100);assert.equal(shelf.value(),start);
  const scroll=new shelf.win.WheelEvent('wheel',{deltaY:200,cancelable:true});
  shelf.win.dispatchEvent(scroll);assert.equal(scroll.defaultPrevented,false);
  element.dispatchEvent(pointer('pointerleave'));
  shelf.frame(4200);shelf.frame(7199);assert.equal(shelf.value(),start);
  shelf.frame(7200);assert.equal(shelf.value(),start+1);
 }finally{shelf.close()}
});
