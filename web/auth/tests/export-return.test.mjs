import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('../export-return.js',import.meta.url),'utf8');
const {verifyExportReturn}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const pending={owner:'fixture-owner',challenge_id:'fixture-challenge',expires_at:'2099-01-01T00:00:00Z'};
const auth=(user,error=null)=>({getUser:async()=>({data:{user},error})});
test('Google export return validates the same registered identity using Auth, not local token fields',async()=>{
 assert.equal(await verifyExportReturn(auth({id:'fixture-owner',is_anonymous:false}),pending),true);
});
for(const [name,user,error] of [['different account',{id:'other'},null],['anonymous',{id:'fixture-owner',is_anonymous:true},null],['missing',null,null],['Auth failure',{id:'fixture-owner'},Error('unavailable')]])test('rejects '+name,async()=>{
 await assert.rejects(verifyExportReturn(auth(user,error),pending));
});
for(const value of [null,{}, {...pending,expires_at:'invalid'},{...pending,expires_at:'2000-01-01T00:00:00Z'}])test('rejects missing or expired export continuity: '+JSON.stringify(value),async()=>{
 await assert.rejects(verifyExportReturn(auth({id:'fixture-owner'}),value));
});


// Execute the actual account callback branch with synthetic SDK/browser boundaries.
const callbackSource=readFileSync(new URL('../account.js',import.meta.url),'utf8').replace(/^import .*;$/gm,'')
 .replace('await import("./session.js")','legacySession').replaceAll('import.meta.url',JSON.stringify('https://example.test/auth/account.js'));
const AsyncFunction=Object.getPrototypeOf(async function(){}).constructor;
async function callback({exporting=true,user={id:'fixture-owner'},recover=false,fail=false,query="?code=synthetic-onetime-code",recoveryState=false}={}){
 const stored=new Map(exporting?[['uniflyleaf.export.pending',JSON.stringify(pending)],['uniflyleaf.export.oauth','1']]:[]),events=[];
 if(recoveryState)stored.set('uniflyleaf.flow','recovery');
 const sessionStorage={getItem:k=>stored.get(k)||null,setItem:(k,v)=>stored.set(k,v),removeItem:k=>stored.delete(k)};
 const location={search:query,replace:url=>events.push(['navigate',url])};
 const history={replaceState:()=>events.push(['strip'])};
 const sdk={getUser:async()=>({data:{user},error:null})};
 const verify=async()=>{events.push(['verify']);if(fail)throw Error('PRIVATE_PROVIDER_DETAIL');return recover};
 const execute=new AsyncFunction('legacySession','icon','wireDigits','verifyAuthCallback','verifyExportReturn','signin','signup','reset','verify','password','pageUrl','sessionStorage','location','history','document',callbackSource);
 await execute({auth:sdk,destination:()=>'/chat/',rememberSession:()=>{}},()=>'',()=>{},verify,verifyExportReturn,{},{},{},{},{},route=>'/auth/'+route+'/',sessionStorage,location,history,{body:{dataset:{}}});
 return {stored,events};
}
test('actual Google export callback strips code and returns to account settings after same-user verification',async()=>{
 const x=await callback();assert.deepEqual(x.events,[['strip'],['verify'],['navigate','https://example.test/chat/?export=1']]);assert.equal(x.stored.has('uniflyleaf.export.oauth'),false);
});
test('actual failed or wrong-account Google export callback never triggers password recovery or creates a file',async()=>{
 for(const opts of [{user:{id:'other'}},{fail:true}]){const x=await callback(opts);assert.equal(x.events.at(-1)[1],'https://example.test/chat/?export=1');assert.match(x.stored.get('uniflyleaf.export.error'),/No file was created/);assert.equal(x.stored.has('uniflyleaf.export.pending'),false);assert.doesNotMatch([...x.stored.values()].join(''),/PRIVATE_PROVIDER_DETAIL/);}
});
test('actual normal OAuth and recovery callbacks retain their existing destinations',async()=>{
 assert.equal((await callback({exporting:false})).events.at(-1)[1],'/chat/');
 const x=await callback({exporting:false,recover:true});assert.equal(x.events.at(-1)[1],'/auth/password/');assert.equal(x.stored.get('uniflyleaf.recovery'),'1');
});

test('stale export flag cannot intercept existing email verification or password recovery',async()=>{
 for(const opts of [{query:'?token_hash=fixture&type=recovery',recover:true},{query:'?code=fixture&flow=recovery',recover:true},{recoveryState:true,recover:true}]){
  const x=await callback(opts);assert.equal(x.events.at(-1)[1],'/auth/password/');assert.equal(x.stored.has('uniflyleaf.export.oauth'),false);
 }
 const normal=await callback({query:'?token_hash=fixture&type=email'});assert.equal(normal.events.at(-1)[1],'/chat/');
});
