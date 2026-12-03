const {test}=require('node:test'),assert=require('node:assert/strict');
const {PGlite}=require('@electric-sql/pglite');
const {readFileSync}=require('node:fs'),{resolve}=require('node:path');
const root=resolve(__dirname,'../../..');
const migrations=['202611100001_private_chats.sql','202611110001_daily_quota.sql','202611110002_student_features.sql','202611180001_chat_management.sql','202611180002_guest_trial.sql','202611190001_guest_retry_leases.sql'];
const retention='202611190002_guest_content_retention.sql';
const id=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
const req=id(100),req2=id(101);
const answer={status:'answered',text:'Disposable answer',sources:[]};
async function setup(t,legacy=false){
 const db=new PGlite();t.after(()=>db.close());
 await db.exec(`create role anon;create role authenticated;create role service_role;
 create schema auth;create table auth.users(id uuid primary key);
 create function auth.uid() returns uuid language sql stable as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;
 create function auth.jwt() returns jsonb language sql stable as $$select coalesce(nullif(current_setting('request.jwt.claims',true),''),'{}')::jsonb$$;
 grant usage on schema public,auth to anon,authenticated,service_role;
 grant execute on function auth.uid(),auth.jwt() to anon,authenticated;
 alter default privileges in schema public grant execute on functions to service_role;
 set timezone='UTC';`);
 for(let n=1;n<=30;n++)await db.query('insert into auth.users values($1)',[id(n)]);
 for(const name of migrations)await db.exec(readFileSync(resolve(root,'supabase/migrations',name),'utf8'));
 if(legacy){
  await db.query("insert into public.handbook_guest_trials(owner_id,claimed_at,question,answer) values($1,now()-interval '100 days','legacy',$2)",[id(2),answer]);
  await db.query("insert into public.handbook_guest_trials(owner_id,question,answer) values($1,'failed',$2)",[id(3),{status:'unavailable'}]);
 }
 await db.exec(readFileSync(resolve(root,'supabase/migrations',retention),'utf8'));
 const as=async(n=2,guest=true)=>{await db.exec('reset role;set role authenticated');await db.query("select set_config('request.jwt.claim.sub',$1,false),set_config('request.jwt.claims',$2,false)",[id(n),JSON.stringify({is_anonymous:guest})]);};
 const admin=()=>db.exec('reset role');
 const status=async()=>(await db.query('select public.guest_trial_status() as s')).rows[0].s;
 const claim=(r=req)=>db.query('select public.claim_guest_trial($1)',[r]);
 const finish=(a=answer,r=req)=>db.query('select public.finish_guest_trial($1,$2,$3)',['Disposable question',a,r]);
 const clean=async(dry=true,size=100)=>(await db.query('select public.cleanup_guest_content($1,$2) as c',[dry,size])).rows[0].c;
 const row=async(n=2)=>(await db.query('select * from public.handbook_guest_trials where owner_id=$1',[id(n)])).rows[0];
 return {db,as,admin,status,claim,finish,clean,row};
}
test('success atomically records durable completion and cannot be overwritten',async t=>{
 const x=await setup(t);await x.as();await x.claim();await x.finish();
 assert.equal((await x.status()).remaining,0);await x.admin();let r=await x.row();
 assert.equal(r.completed,true);assert.ok(r.completed_at);assert.equal(r.content_deleted_at,null);assert.equal(r.lease_id,null);
 const saved=r.completed_at;await x.as();await assert.rejects(x.claim(),e=>e.code==='PT429');
 await assert.rejects(x.finish(),e=>e.code==='PT409');await x.admin();assert.deepEqual((await x.row()).completed_at,saved);
});
test('failed, malformed and expired attempts do not consume; fenced retry succeeds',async t=>{
 const x=await setup(t);await x.as();await x.claim();
 for(const a of [{status:'unavailable'},{text:'missing status'},{status:'bogus'},[]])await assert.rejects(x.finish(a),e=>e.code==='PT400');
 assert.equal((await x.status()).remaining,1);
 await assert.rejects(x.claim(req2),e=>e.code==='PT409');
 await x.admin();await x.db.query("update public.handbook_guest_trials set lease_expires_at=now()-interval '1 second' where owner_id=$1",[id(2)]);
 await x.as();await assert.rejects(x.finish(),e=>e.code==='PT409');await x.claim(req2);
 await assert.rejects(x.finish(answer,req),e=>e.code==='PT409');await x.finish(answer,req2);
 assert.equal((await x.status()).used,1);
});
test('status hides content at exact 30-day boundary independently of cleanup',async t=>{
 const x=await setup(t);await x.as();await x.claim();await x.finish();await x.admin();
 // The update and status call share statement_timestamp: exact boundary, not a timed sleep.
 async function at(age){return (await x.db.query(`update public.handbook_guest_trials set completed_at=statement_timestamp()-interval '${age}' where owner_id=$1 returning public.guest_trial_status() as s`,[id(2)])).rows[0].s;}
 assert.ok((await at('720 hours - 1 second')).turn);
 const expired=await at('720 hours');assert.equal(expired.turn,null);assert.equal(expired.remaining,0);
 assert.equal((await at('721 hours')).turn,null);assert.ok((await x.row()).answer,'No maintenance has run yet');
});
test('dry run, batches, idempotency and permanent consumption preserve unrelated data',async t=>{
 const x=await setup(t);
 await x.as(1,false);await x.db.query('select public.save_handbook_turn($1,0,$2,$3,$4)',[id(200),'Private question',{text:'Private answer'},'private']);
 await x.db.query("insert into public.student_profiles(name) values('Fixture student')");
 await x.db.query('insert into public.chat_feedback(chat_id,note) values($1,$2)',[id(200),'Private feedback']);
 for(const n of [2,3,4]){await x.as(n);await x.claim();await x.finish();}
 await x.admin();await x.db.exec("update public.handbook_guest_trials set completed_at=now()-interval '31 days'");
 const daily=await x.db.query('select * from public.handbook_guest_daily');
 const before=(await x.row()).answer;assert.equal((await x.clean(true,2)).batch_count,2);assert.deepEqual((await x.row()).answer,before);
 assert.equal((await x.clean(false,2)).batch_count,2);assert.equal((await x.clean(false,2)).batch_count,1);assert.equal((await x.clean(false)).batch_count,0);
 assert.deepEqual(await x.db.query('select * from public.handbook_guest_daily'),daily);
 for(const n of [2,3,4]){const r=await x.row(n);assert.equal(r.question,null);assert.equal(r.answer,null);assert.equal(r.completed,true);assert.ok(r.completed_at);assert.ok(r.content_deleted_at);await x.as(n);assert.equal((await x.status()).remaining,0);await assert.rejects(x.claim(),e=>e.code==='PT429');await x.admin();}
 for(const table of ['handbook_chats','handbook_turns','student_profiles','chat_feedback','handbook_daily_usage'])assert.equal((await x.db.query(`select count(*)::int n from public.${table}`)).rows[0].n,1);
});
test('legacy successes remain consumed, hidden and unpurged without invented timestamps',async t=>{
 const x=await setup(t,true);await x.as();let s=await x.status();assert.equal(s.used,1);assert.equal(s.turn,null);await assert.rejects(x.claim(),e=>e.code==='PT429');
 await x.admin();let r=await x.row();assert.equal(r.completed_at,null);assert.equal(r.completed,true);assert.equal((await x.clean(false)).batch_count,0);assert.deepEqual((await x.row()).answer,answer);
 // Even separately removing legacy content never restores the allowance.
 await x.db.query('update public.handbook_guest_trials set question=null,answer=null,content_deleted_at=now() where owner_id=$1',[id(2)]);
 await x.as();assert.equal((await x.status()).remaining,0);await assert.rejects(x.claim(),e=>e.code==='PT429');
 await x.as(3);assert.equal((await x.status()).remaining,1);await x.claim();await x.finish();assert.equal((await x.status()).remaining,0);
});
test('maintenance privileges and batch inputs fail closed',async t=>{
 const x=await setup(t);
 for(const role of ['anon','authenticated','service_role']){await x.db.exec(`reset role;set role ${role}`);await assert.rejects(x.clean(),e=>e.code==='42501');}
 await x.admin();for(const size of [0,-1,1001,null])await assert.rejects(x.clean(false,size),e=>e.code==='PT400');
 await assert.rejects(x.clean(null),e=>e.code==='PT400');
});
test('global daily cap remains twenty attempts and cleanup cannot replenish it',async t=>{
 const x=await setup(t);
 for(let n=2;n<=21;n++){await x.as(n);await x.claim();await x.db.query('select public.release_guest_trial($1)',[req]);}
 await x.admin();assert.equal((await x.clean(false)).batch_count,0);
 assert.equal((await x.db.query('select used from public.handbook_guest_daily')).rows[0].used,20);
 await x.as(22);await assert.rejects(x.claim(),e=>e.code==='PT503');assert.equal((await x.status()).remaining,1);
 await x.admin();assert.equal(await x.row(22),undefined,'Capacity rejection rolls back new trial row');
});
