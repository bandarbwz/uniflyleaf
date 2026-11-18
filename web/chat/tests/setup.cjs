const {JSDOM}=require('jsdom');
const dom=new JSDOM('<!doctype html><html><body></body></html>',{url:'http://localhost/chat/preview.html?demo'});
for(const key of ['window','document','HTMLElement','HTMLButtonElement','HTMLDialogElement','Element','Node','Event','KeyboardEvent','MouseEvent','location','localStorage','sessionStorage','getComputedStyle'])global[key]=dom.window[key];
Object.defineProperty(global,'navigator',{value:dom.window.navigator,configurable:true});
global.innerWidth=1440;global.innerHeight=900;global.IS_REACT_ACT_ENVIRONMENT=true;
global.ResizeObserver=class{observe(){}disconnect(){}};
HTMLElement.prototype.scrollIntoView=function(){};
HTMLDialogElement.prototype.showModal=function(){this.setAttribute('open','')};
HTMLDialogElement.prototype.close=function(){this.removeAttribute('open');this.dispatchEvent(new Event('close'))};
