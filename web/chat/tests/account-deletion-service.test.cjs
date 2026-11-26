const {test,afterEach}=require('node:test'),assert=require('node:assert/strict');
const {buildSync}=require('esbuild'),{readFileSync}=require('node:fs'),{resolve}=require('node:path');
const source=readFileSync(resolve(__dirname,'../src/lib/account-deletion.ts'),'utf8')
 .replace('import {session} from "./account-data";','const session=()=>globalThis.__deleteSession();')
 .replace('import {localPreview} from "./preview-data";','const localPreview=false;')
 .replace(/async function auth\(\):Promise<Auth>\{[^\n]+\}/,'async function auth(){return globalThis.__deleteAuth;}');
const code=buildSync({stdin:{contents:source,loader:'ts',resolveDir:resolve(__dirname,'../src/lib')},bundle:true,platform:'node',format:'cjs',write:false}).outputFiles[0].text;
const pendingKey='uniflyleaf.deletion.pending',owner='fixture-owner';
function setup(){const store=new Map(),calls=[];let authenticated=true;
 global.sessionStorage={getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)};
 global.document={baseURI:'https://example.test/chat/'};
 global.__deleteSession=async()=>authenticated?{access_token:'synthetic-session',user:{id:owner,email:'fixture@example.test'}}:null;
 global.__deleteAuth={signInWithPassword:async args=>{calls.push(['password',args]);return{data:{user:{id:owner}},error:null}},signInWithOAuth:async args=>{calls.push(['oauth',args]);return{error:null}}};
 const mod={exports:{}};new Function('module','exports','require',code)(mod,mod.exports,require);
 const op={operation_id:'00000000-0000-4000-8000-000000000001',expires_at:new Date(Date.now()+300000).toISOString(),methods:{password:true,google:true}};
 global.fetch=async(path,opts)=>{calls.push([path,JSON.parse(opts.body)]);return{ok:true,status:200,json:async()=>path.endsWith('/start')?op:{status:'pending'}}};
 return{service:mod.exports,store,calls,op,setAuthenticated:value=>authenticated=value};
}
afterEach(()=>{for(const key of ['sessionStorage','document','__deleteSession','__deleteAuth'])delete global[key];});
test('actual service reauthenticates using SDK, sends no password/user ID to backend, and confirms separately',async()=>{
 const x=setup();await x.service.startDeletion();await x.service.verifyDeletionPassword('fixture-only');
 assert.equal(x.service.pendingDeletion().verified,true);assert.equal(x.calls.filter(n=>String(n[0]).includes('/confirm')).length,0);
 await assert.rejects(x.service.confirmDeletion('yes'));let persisted=false;
 global.fetch=async(path,opts)=>{persisted=!!JSON.parse(x.store.get(pendingKey)).receipt;const body=JSON.parse(opts.body);assert.equal(path,'/api/account/delete/confirm');assert.deepEqual(Object.keys(body).sort(),['confirmation','operation_id','receipt']);assert.equal(body.confirmation,'DELETE');assert.equal(body.receipt.length,64);assert.equal(opts.credentials,'omit');return{ok:true,status:202,json:async()=>({status:'pending'})}};
 await x.service.confirmDeletion('DELETE');assert.equal(persisted,true);assert.ok(x.service.pendingDeletion().receipt);
});
test('Google service preserves PKCE callback and disarms conflicting export flow without using its proof',async()=>{
 const x=setup();await x.service.startDeletion();x.store.set('uniflyleaf.export.oauth','1');await x.service.verifyDeletionGoogle();
 const request=x.calls.find(n=>n[0]==='oauth')[1];assert.equal(request.provider,'google');assert.equal(request.options.redirectTo,'https://example.test/auth/');assert.equal(request.options.queryParams.prompt,'select_account');
 assert.equal(x.store.has('uniflyleaf.export.oauth'),false);assert.equal(x.store.get('uniflyleaf.deletion.oauth'),'1');
});
test('a network loss preserves receipt and explicit resume does not require the now-deleted Auth session',async()=>{
 const x=setup();await x.service.startDeletion();global.fetch=async()=>{throw Error('Synthetic timeout')};await assert.rejects(x.service.confirmDeletion('DELETE'));
 assert.ok(x.service.pendingDeletion().receipt);x.setAuthenticated(false);
 global.fetch=async(path,opts)=>{assert.equal(path,'/api/account/delete/resume');assert.equal(opts.headers.Authorization,undefined);return{ok:true,status:200,json:async()=>({status:'completed'})}};
 assert.equal((await x.service.resumeDeletion()).status,'completed');
});
test('an explicitly rejected unaccepted receipt can return to verification; accepted/uncertain receipts are retained',async()=>{
 for(const accepted of [false,true]){
  const x=setup();await x.service.startDeletion();await x.service.verifyDeletionPassword('fixture-only');
  global.fetch=async path=>({ok:path.endsWith('/status')&&accepted,status:path.endsWith('/status')&&accepted?202:403,json:async()=>path.endsWith('/status')&&accepted?{status:'pending'}:{error:'Deletion could not be verified. Keep the recovery state and retry this operation.'}});
  await assert.rejects(x.service.confirmDeletion('DELETE'));
  assert.equal(!!x.service.pendingDeletion().receipt,accepted);
  if(!accepted)assert.equal(x.service.pendingDeletion().verified,false);
 }
});
