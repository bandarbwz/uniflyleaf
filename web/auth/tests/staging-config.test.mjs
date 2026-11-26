import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,mkdir,writeFile,readFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import production from '../production-defaults.js';
import {validateRuntimeConfig,guardAuthRedirects,verifyStagingBackend} from '../runtime-config.js';
import {prepare,verify} from '../../../scripts/prepare-staging.mjs';
const stage=()=>({environment:'staging',supabaseUrl:'https://abcdefghijklmnopqrst.supabase.co',publishableKey:'sb_publishable_SYNTHETIC_STAGE_KEY',apiOrigin:'https://api.stage.example.test',siteOrigin:'https://stage.example.test',allowedOrigins:['https://stage.example.test'],authRedirectUrls:['https://stage.example.test/auth/','https://stage.example.test/auth/?flow=recovery'],storageKey:'sb-abcdefghijklmnopqrst-auth-token'});
test('production destinations and SDK namespace are preserved for both existing origins',()=>{
 for(const site of production.allowedOrigins)assert.equal(validateRuntimeConfig(production,site).supabaseUrl,production.supabaseUrl);
 assert.equal(production.storageKey,'sb-qxowsytjuqrlwxdlkexk-auth-token');
 assert.throws(()=>validateRuntimeConfig(production,'https://stage.example.test'));
});
test('unresolved and mixed staging values are rejected before constructing an Auth client',()=>{
 const good=stage();assert.equal(validateRuntimeConfig(good,good.siteOrigin).environment,'staging');
 for(const [key,value] of [['supabaseUrl',production.supabaseUrl],['apiOrigin',production.apiOrigin],['publishableKey',production.publishableKey],['siteOrigin',production.siteOrigin],['storageKey',production.storageKey],['authRedirectUrls',production.authRedirectUrls],['publishableKey','sb_secret_intentionally_invalid_fixture'],['supabaseUrl','https://<PROJECT>.supabase.co']])assert.throws(()=>validateRuntimeConfig({...good,[key]:value},good.siteOrigin),key);
 assert.throws(()=>validateRuntimeConfig({...good,service_role:'forbidden'},good.siteOrigin));
 assert.throws(()=>validateRuntimeConfig(good,'https://uniflyleaf.vercel.app'));
});
test('OAuth and email redirect guards reject production or missing staging callbacks without calling SDK',async()=>{
 let calls=0;const sdk=Object.fromEntries(['signInWithOAuth','signUp','resend','resetPasswordForEmail'].map(k=>[k,async()=>{calls++;return{}}]));
 guardAuthRedirects(sdk,validateRuntimeConfig(stage()));
 assert.throws(()=>sdk.signInWithOAuth({options:{redirectTo:production.siteOrigin+'/auth/'}}));
 assert.throws(()=>sdk.signUp({options:{emailRedirectTo:production.siteOrigin+'/auth/'}}));
 assert.throws(()=>sdk.resetPasswordForEmail('fixture@example.test',{}));assert.equal(calls,0);
 await sdk.signInWithOAuth({options:{redirectTo:stage().siteOrigin+'/auth/'}});
 await sdk.resetPasswordForEmail('fixture@example.test',{redirectTo:stage().siteOrigin+'/auth/?flow=recovery'});assert.equal(calls,2);
});
test('actual session module uses only validated staging Auth config and its SDK storage key',async()=>{
 const src=(await readFile(new URL('../session.js',import.meta.url),'utf8')).replace(/^import .*;$/gm,'');
 const config=stage(),calls=[];const sdk={storageKey:config.storageKey};for(const m of ['signInWithOAuth','signUp','resend','resetPasswordForEmail'])sdk[m]=async()=>({});
 const code=src.replaceAll('export ','').replaceAll('import.meta.url',JSON.stringify(config.siteOrigin+'/auth/session.js'));
 const AsyncFunction=Object.getPrototypeOf(async function(){}).constructor;
 const run=new AsyncFunction('createClient','deployment','validateRuntimeConfig','guardAuthRedirects','verifyStagingBackend','location','sessionStorage','localStorage',code+';return {auth,authStorageKey};');
 const storage={getItem:()=>null,setItem(){},removeItem(){}};
 const result=await run((...args)=>{calls.push(args);return{auth:sdk}},config,validateRuntimeConfig,guardAuthRedirects,async()=>{}, {origin:config.siteOrigin},storage,storage);
 assert.equal(calls.length,1);assert.equal(calls[0][0],config.supabaseUrl);assert.equal(calls[0][2].auth.storageKey,config.storageKey);assert.equal(result.authStorageKey,config.storageKey);
 await assert.rejects(run(()=>{throw Error('SDK must never be reached')},production,validateRuntimeConfig,guardAuthRedirects,async()=>{},{origin:config.siteOrigin},storage,storage),/not approved/);
});
test('local staging artifact rewrites only the private copy and excludes linked projects/secrets; verifier catches mixed routing',async t=>{
 const dir=await mkdtemp(join(tmpdir(),'uf-staging-config-fixture-'));t.after(()=>rm(dir,{recursive:true,force:true}));
 const source=join(dir,'source');await mkdir(join(source,'auth'),{recursive:true});await mkdir(join(source,'.vercel'));
 await writeFile(join(source,'.env'),'synthetic-private-fixture');await writeFile(join(source,'.vercel','project.json'),'synthetic-production-link');
 const original=JSON.stringify({rewrites:[{source:'/api/:path*',destination:production.apiOrigin+'/api/:path*'}]});await writeFile(join(source,'vercel.json'),original);await writeFile(join(source,'auth/deployment-config.js'),'production fixture');
 const config=join(dir,'config.json');await writeFile(config,JSON.stringify(stage()));const out=join(dir,'artifact');
 await prepare(config,out,{source});const checked=await verify(out);assert.equal(checked.apiOrigin,stage().apiOrigin);assert.equal(await readFile(join(source,'vercel.json'),'utf8'),original);
 await assert.rejects(readFile(join(out,'.env')));await assert.rejects(readFile(join(out,'.vercel/project.json')));
 await mkdir(join(out,'.vercel'));await writeFile(join(out,'.vercel/project.json'),'synthetic-link');await assert.rejects(verify(out),/Unapproved/);await rm(join(out,'.vercel'),{recursive:true});
 await writeFile(join(out,'.env'),'synthetic');await assert.rejects(verify(out),/Unapproved/);await rm(join(out,'.env'));
 const routing=JSON.parse(await readFile(join(out,'vercel.json'),'utf8'));routing.rewrites[0].destination=production.apiOrigin+'/api/:path*';await writeFile(join(out,'vercel.json'),JSON.stringify(routing));await assert.rejects(verify(out),/Mixed/);
 await assert.rejects(prepare(config,out,{source}),/already exists/);
});
test('unprovisioned example is rejected and creates no artifact or live request',async t=>{
 const dir=await mkdtemp(join(tmpdir(),'uf-staging-placeholder-'));t.after(()=>rm(dir,{recursive:true,force:true}));
 const script=new URL('../../../scripts/prepare-staging.mjs',import.meta.url),example=new URL('../../../configs/staging.example.json',import.meta.url);
 const result=spawnSync(process.execPath,[fileURLToPath(script),'--config',fileURLToPath(example),'--output',join(dir,'not-created')],{encoding:'utf8'});
 assert.equal(result.status,1);assert.match(result.stderr,/configuration rejected/);await assert.rejects(readFile(join(dir,'not-created','STAGING-MANIFEST.json')));
});
test('staging namespace cleanup removes only the staged SDK token even if SDK logout fails',async()=>{
 const source=await readFile(new URL('../../../scripts/deferred-account-deletion/deletion-state.mjs',import.meta.url),'utf8');const {clearDeletedAccount}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
 const m=new Map([[stage().storageKey,'synthetic-stage-token'],[production.storageKey,'unrelated-production-token'],['uniflyleaf.export.pending','synthetic']]);
 const store={get length(){return m.size},key:i=>[...m.keys()][i],removeItem:k=>m.delete(k)};
 await clearDeletedAccount({storageKey:stage().storageKey,signOut:async()=>{throw Error('Synthetic failure')}},[store]);
 assert.equal(m.has(stage().storageKey),false);assert.equal(m.get(production.storageKey),'unrelated-production-token');assert.equal(m.has('uniflyleaf.export.pending'),false);
});


test('staging handshake rejects production, wrong project, and missing identity before any Auth call',async()=>{
 let calls=0;
 for(const value of [{environment:'production',project_ref:'qxowsytjuqrlwxdlkexk'},{environment:'staging',project_ref:'differentprojectref0'}])await assert.rejects(verifyStagingBackend(stage(),async(path,opts)=>{calls++;assert.equal(path,'/api/deployment');assert.equal(opts.method,'GET');assert.equal(opts.credentials,'omit');return{ok:true,json:async()=>value}}),/Mixed/);
 await assert.rejects(verifyStagingBackend(stage(),async()=>({ok:false})),/could not be verified/);
 await verifyStagingBackend(stage(),async()=>({ok:true,json:async()=>({environment:'staging',project_ref:'abcdefghijklmnopqrst'})}));
 await verifyStagingBackend(production,async()=>{throw Error('Production behavior must not add a request')});assert.equal(calls,2);
});
