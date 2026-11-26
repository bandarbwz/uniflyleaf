import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('../../../scripts/deferred-account-deletion/deletion-state.mjs',import.meta.url),'utf8');
const {readDeletion,verifyDeletionReturn,clearDeletedAccount,renderDeletionRecovery}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const pending={owner:'fixture-owner',operation_id:'fixture-operation',expires_at:'2099-01-01T00:00:00Z'};
function storage(entries=[]){const m=new Map(entries);return{get length(){return m.size},key:i=>[...m.keys()][i],getItem:k=>m.get(k)||null,setItem:(k,v)=>m.set(k,v),removeItem:k=>m.delete(k)}}
const auth=(user,error=null)=>({storageKey:"sb-qxowsytjuqrlwxdlkexk-auth-token",getUser:async()=>({data:{user},error})});
test('deletion Google continuity validates same registered identity without authorizing deletion itself',async()=>{
 assert.equal((await verifyDeletionReturn(auth({id:pending.owner}),pending)).verified,true);
 for(const p of [null,{...pending,expires_at:'bad'},{...pending,expires_at:'2000-01-01'},{...pending,receipt:'a'.repeat(64)}])await assert.rejects(verifyDeletionReturn(auth({id:pending.owner}),p));
 for(const user of [null,{id:'other'},{id:pending.owner,is_anonymous:true}])await assert.rejects(verifyDeletionReturn(auth(user),pending));
});
test('confirmed session cleanup covers SDK tokens and personal caches in both stores even after Auth is gone',async()=>{
 const stores=[storage([['sb-qxowsytjuqrlwxdlkexk-auth-token','fixture-secret'],['uniflyleaf.email','fixture-email'],['uniflyleaf.export.multipart','fixture-progress'],['unrelated-app','keep']]),storage([['uniflyleaf.deletion.pending','fixture-receipt'],['sb-otherproject-auth-token','keep']])];
 await clearDeletedAccount({storageKey:"sb-qxowsytjuqrlwxdlkexk-auth-token",signOut:async()=>{throw Error('Already deleted')}},stores);
 assert.equal(stores[0].getItem('unrelated-app'),'keep');assert.equal(stores[1].getItem('sb-otherproject-auth-token'),'keep');
 assert.equal(stores[0].getItem('uniflyleaf.email'),null);assert.equal(stores[0].getItem('sb-qxowsytjuqrlwxdlkexk-auth-token'),null);assert.equal(stores[1].getItem('uniflyleaf.deletion.pending'),null);
});
test('receipt is never put into a URL and malformed/expired browser recovery state is rejected',()=>{
 for(const p of [{...pending,receipt:'bad'},{...pending,expires_at:'2000-01-01'}])assert.equal(readDeletion(storage([['uniflyleaf.deletion.pending',JSON.stringify(p)]])),null);
 assert.equal(readDeletion(storage([['uniflyleaf.deletion.pending',JSON.stringify(pending)]])).owner,pending.owner);
 assert.doesNotMatch(source,/console\.|location\.(?:assign|replace).*receipt/);
});
const callbackSource=readFileSync(new URL('../account.js',import.meta.url),'utf8').replace(/^import .*;$/gm,'')
 .replace('await import("./session.js")','legacySession').replaceAll('import.meta.url',JSON.stringify('https://example.test/auth/account.js'));
const AsyncFunction=Object.getPrototypeOf(async function(){}).constructor;
async function callback({query='?code=fixture',recover=false,flow='',fail=false,exporting=false}={}){
 const stored=storage([['uniflyleaf.deletion.pending',JSON.stringify(pending)],['uniflyleaf.deletion.oauth','1'],['uniflyleaf.deletion.error','stale'],['uniflyleaf.flow',flow]]),events=[];
 if(exporting)stored.setItem('uniflyleaf.export.oauth','1');
 const execute=new AsyncFunction('legacySession','icon','wireDigits','verifyAuthCallback','verifyExportReturn','signin','signup','reset','verify','password','pageUrl','sessionStorage','location','history','document',callbackSource);
 await execute({auth:auth({id:pending.owner}),destination:()=>'/chat/',rememberSession:()=>{}},()=>'',()=>{},async()=>{events.push('verify');if(fail)throw Error('synthetic failure');return recover},async()=>{events.push('export')}, {},{},{},{},{},route=>'/auth/'+(route||'signin')+'/',stored,{search:query,pathname:'/auth/',hash:'',replace:url=>events.push(url)},{replaceState:(_a,_b,url)=>events.push(url)},{body:{dataset:{}}});
 return{stored,events};
}
test('direct legacy recovery URL is cleared and returns to sign-in without verification or deletion UI',async()=>{
 const x=await callback({query:'?deletion=resume'});
 assert.deepEqual(x.events,['/auth/','/auth/signin/']);
 assert.equal(x.stored.getItem('uniflyleaf.deletion.oauth'),null);
 assert.equal(x.stored.getItem('uniflyleaf.deletion.error'),null);
 assert.deepEqual(JSON.parse(x.stored.getItem('uniflyleaf.deletion.pending')),pending);
});
test('stale deletion flags cannot change ordinary Google OAuth or its error path',async()=>{
 const x=await callback({query:'?code=fixture&deletion=resume'});
 assert.deepEqual(x.events,['/auth/','verify','/chat/']);
 assert.equal((await callback({fail:true})).events.at(-1),'/auth/reset/');
});
test('stale deletion flags cannot intercept Google export or password recovery',async()=>{
 const x=await callback({exporting:true});
 assert.deepEqual(x.events,['/auth/','verify','export','https://example.test/chat/?export=1']);
 for(const opts of [{query:'?token_hash=fixture&type=recovery',recover:true},{query:'?code=fixture&flow=recovery',recover:true},{flow:'recovery',recover:true}]){const y=await callback(opts);assert.equal(y.events.at(-1),'/auth/password/');assert.equal(y.stored.getItem('uniflyleaf.deletion.oauth'),null);}
 assert.equal((await callback({query:'?token_hash=fixture&type=email'})).events.at(-1),'/chat/');
});

const chatEntry=readFileSync(new URL('../../chat/entry.js',import.meta.url),'utf8')
 .replace(/^import .*;$/gm,'').replace(/await import\("\.\/preview-assets\/chat\.js"\)/,'await loadChat()');
async function openChat(query, authenticated){
 const url=new URL('/chat/'+query,'https://example.test'),events=[],listeners={};
 const stored=storage([['uniflyleaf.deletion.pending',JSON.stringify(pending)]]);
 const execute=new AsyncFunction('signedIn','location','history','sessionStorage','window','document','loadChat',chatEntry);
 await execute(async()=>authenticated,{href:url.href,search:url.search,replace:value=>events.push(value)},
  {replaceState:(_a,_b,target)=>events.push(target)},stored,{addEventListener:(name,fn)=>{listeners[name]=fn}}, {},async()=>events.push('chat'));
 return {events,stored,listeners};
}
test('unauthenticated chat entry ignores old receipts and routes to ordinary sign-in',async()=>{
 const result=await openChat('?deletion=1',false);
 assert.deepEqual(result.events,['https://example.test/chat/','../auth/sign-in/']);
 assert.equal(result.stored.getItem('uniflyleaf.intent'),'chat');
 assert.ok(result.listeners.pageshow);
 assert.equal(result.listeners.storage,undefined);
});
test('chat entry strips deletion return while preserving signed-in export and guest navigation',async()=>{
 assert.deepEqual((await openChat('?deletion=1&export=1',true)).events,['https://example.test/chat/?export=1','chat']);
 assert.deepEqual((await openChat('?deletion=1&guest=1',false)).events,['https://example.test/chat/?guest=1','chat']);
});

test('recovery renders success only after verified server completion; first load only reads status',async t=>{
 const {createRequire}=await import('node:module');const {JSDOM}=createRequire(new URL('../../chat/package.json',import.meta.url))('jsdom');
 const dom=new JSDOM('<div id="form-area"></div>',{url:'https://example.test/auth/?deletion=resume'});
 const saved={document:globalThis.document,sessionStorage:globalThis.sessionStorage,localStorage:globalThis.localStorage,fetch:globalThis.fetch};
 Object.assign(globalThis,{document:dom.window.document,sessionStorage:dom.window.sessionStorage,localStorage:dom.window.localStorage});
 t.after(()=>{for(const [key,value] of Object.entries(saved))if(value===undefined)delete globalThis[key];else globalThis[key]=value;dom.window.close()});
 sessionStorage.setItem('uniflyleaf.deletion.pending',JSON.stringify({...pending,receipt:'a'.repeat(64)}));
 sessionStorage.setItem('uniflyleaf.export.multipart','fixture');let ok=false,requests=[],signedOut=0;
 globalThis.fetch=async(path,opts)=>{requests.push(path);assert.equal(opts.credentials,'omit');assert.equal(JSON.parse(opts.body).receipt,'a'.repeat(64));return{ok,json:async()=>({status:'completed'})}};
 await renderDeletionRecovery({storageKey:"sb-qxowsytjuqrlwxdlkexk-auth-token",signOut:async()=>{signedOut++;return{}}});
 assert.deepEqual(requests,['/api/account/delete/status']);assert.equal(signedOut,0);assert.doesNotMatch(document.querySelector('[role="status"]').textContent,/has been verified/);
 ok=true;await document.querySelector('button').onclick();
 assert.deepEqual(requests,['/api/account/delete/status','/api/account/delete/resume']);assert.equal(signedOut,1);assert.match(document.querySelector('[role="status"]').textContent,/has been verified/);
 assert.equal(sessionStorage.getItem('uniflyleaf.export.multipart'),null);assert.equal(sessionStorage.getItem('uniflyleaf.deletion.pending'),null);assert.equal(localStorage.getItem('uniflyleaf.account.deleted'),null);
});


test('cleanup cannot sign out a different account that signed in while deletion was finishing',async()=>{
 const stores=[storage([['uniflyleaf.deletion.pending','fixture-receipt']]),storage([['sb-qxowsytjuqrlwxdlkexk-auth-token','other-account-session']])];let signedOut=0;
 await clearDeletedAccount({getSession:async()=>({data:{session:{user:{id:'different-account'}}}}),signOut:async()=>{signedOut++}},stores,'deleted-owner');
 assert.equal(signedOut,0);assert.equal(stores[1].getItem('sb-qxowsytjuqrlwxdlkexk-auth-token'),'other-account-session');assert.equal(stores[0].getItem('uniflyleaf.deletion.pending'),null);
});
