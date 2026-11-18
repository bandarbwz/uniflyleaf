const {test}=require('node:test'),assert=require('node:assert/strict'),{PGlite}=require('@electric-sql/pglite'),{readFileSync}=require('node:fs'),{resolve}=require('node:path');
const root=resolve(__dirname,'../../..'),student='00000000-0000-4000-8000-000000000001',guest='00000000-0000-4000-8000-000000000002',cid='00000000-0000-4000-8000-000000000010';
test('guest PostgreSQL allowance is one, atomic, durable, capped and separate from private accounts',async()=>{
 const db=new PGlite();try{
 await db.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);
 create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;
 create function auth.jwt() returns jsonb language sql stable as $$ select coalesce(nullif(current_setting('request.jwt.claims',true),''),'{}')::jsonb $$;
 grant usage on schema public,auth to anon,authenticated;grant execute on function auth.uid(),auth.jwt() to anon,authenticated;
 insert into auth.users values('${student}'),('${guest}');`);
 for(const file of ['202611100001_private_chats.sql','202611110001_daily_quota.sql','202611110002_student_features.sql','202611180001_chat_management.sql','202611180002_guest_trial.sql'])await db.exec(readFileSync(resolve(root,'supabase/migrations',file),'utf8'));
 const as=async(id,anonymous)=>{await db.exec(`reset role;set role authenticated;select set_config('request.jwt.claim.sub','${id}',false);select set_config('request.jwt.claims','{"is_anonymous":${anonymous}}',false)`)};
 const status=async()=>(await db.query('select public.guest_trial_status() as value')).rows[0].value;
 await as(student,false);
 await db.query('select public.save_handbook_turn($1,0,$2,$3,$4)',[cid,'A private fixture',{text:'Private reply'},'private']);
 assert.equal((await db.query('select public.handbook_quota() as q')).rows[0].q.remaining,9);
 await assert.rejects(db.query('select public.claim_guest_trial()'),e=>e.code==='PT401');
 await as(guest,true);assert.equal((await status()).remaining,1);
 assert.equal((await db.query('select * from public.handbook_chats')).rows.length,0);
 assert.equal((await db.query('select * from public.handbook_turns')).rows.length,0);
 await assert.rejects(db.query('select public.handbook_quota()'),e=>e.code==='PT401');
 await assert.rejects(db.query('select public.manage_handbook_chat($1,$2,null)',[cid,'delete']),e=>e.code==='PT401');
 await assert.rejects(db.query('select public.save_handbook_turn($1,0,$2,$3,$4)',[cid,'Attempt',{text:'Untrusted'},'untrusted']));
 await assert.rejects(db.query("insert into public.student_profiles(name) values ('Guest')"),e=>e.code==='42501');
 await db.exec('select public.claim_guest_trial()');assert.equal((await status()).remaining,0);
 await assert.rejects(db.exec('select public.claim_guest_trial()'),e=>e.code==='PT429');
 await db.query('select public.finish_guest_trial($1,$2)',['Fixture question',{text:'Grounded fixture',sources:[{pdf_page:20,quote:'Fixture evidence'}]}]);
 await as(guest,true);assert.equal((await status()).turn.answer.text,'Grounded fixture');assert.equal((await status()).remaining,0);
 await assert.rejects(db.query('select public.finish_guest_trial($1,$2)',['Overwrite',{text:'Bad'}]),e=>e.code==='PT409');
 await as(student,false);assert.equal((await db.query('select public.handbook_quota() as q')).rows[0].q.used,1);assert.equal((await db.query('select * from public.handbook_chats')).rows.length,1);
 for(let i=3;i<=22;i++){
  const id='00000000-0000-4000-8000-'+String(i).padStart(12,'0');await db.exec(`reset role;insert into auth.users values('${id}')`);await as(id,true);
  if(i<22)await db.exec('select public.claim_guest_trial()');else{await assert.rejects(db.exec('select public.claim_guest_trial()'),e=>e.code==='PT503');assert.equal((await status()).remaining,1,'Global capacity failure must roll the claim back')}
 }
 await db.exec('reset role');assert.equal((await db.query('select count(*) as n from public.handbook_guest_trials')).rows[0].n,20);
 }finally{await db.close()}
});
