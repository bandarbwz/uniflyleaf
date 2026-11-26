const {test}=require('node:test'),assert=require('node:assert/strict');
const {setup,uid}=require('./export-fixture.cjs');const receipt='c'.repeat(64);
const begin=async x=>(await x.db.query('select public.begin_account_deletion() x')).rows[0].x;
const confirm=async(x,id)=>(await x.db.query("select public.confirm_account_deletion($1,$2,'DELETE') x",[id,receipt])).rows[0].x;
const toggle=async(x,enabled)=>{await x.admin();await x.db.query("update public.handbook_release_controls set enabled=$1 where name='account_deletion'",[enabled])};
test('database deletion activation defaults disabled and direct RPC cannot create or fence an account',async t=>{
 const x=await setup(t);await x.as();await assert.rejects(begin(x),e=>e.code==='PT503');
 await x.db.query("insert into public.student_profiles(owner_id,name) values($1,'Still active')",[uid(1)]);
 await x.admin();assert.equal((await x.db.query('select enabled from public.handbook_release_controls')).rows[0].enabled,false);
 assert.equal(Number((await x.db.query('select count(*) n from public.handbook_account_deletions')).rows[0].n),0);
 await x.as();await assert.rejects(x.db.exec('update public.handbook_release_controls set enabled=true'),e=>e.code==='42501');
 await x.admin();await x.db.exec('set role service_role');await assert.rejects(x.db.exec('update public.handbook_release_controls set enabled=true'),e=>e.code==='42501');
});
test('shutdown rejects existing unconfirmed proof without creating pending state',async t=>{
 const x=await setup(t);await toggle(x,true);await x.as();const op=await begin(x);await toggle(x,false);await x.as();
 await assert.rejects(confirm(x,op.operation_id),e=>e.code==='PT503');
 await x.db.query("insert into public.student_profiles(owner_id,name) values($1,'Not fenced')",[uid(1)]);
 await x.admin();assert.equal((await x.db.query('select status from public.handbook_account_deletions')).rows[0].status,'verifying');
});
test('emergency shutdown preserves pending state and allows read-only receipt status, not execution leases',async t=>{
 const x=await setup(t);await toggle(x,true);await x.as();const op=await begin(x);await x.as();await confirm(x,op.operation_id);
 await toggle(x,false);await x.db.exec('set role service_role');
 assert.equal((await x.db.query('select public.account_deletion_status($1,$2) x',[op.operation_id,receipt])).rows[0].x.status,'pending');
 await assert.rejects(x.db.query('select public.claim_account_deletion($1,$2)',[op.operation_id,receipt]),e=>e.code==='PT503');
 await x.as();await assert.rejects(x.db.query("insert into public.student_profiles(owner_id,name) values($1,'Blocked')",[uid(1)]),e=>e.code==='PT409');
 await x.admin();assert.equal((await x.db.query('select status from public.handbook_account_deletions')).rows[0].status,'pending');
});
test('one fresh password session cannot authorize two pending exports; a separate fresh login can',async t=>{
 const x=await setup(t);await x.as();const one=await x.start(),two=await x.start();await x.as();
 assert.equal((await x.download(one.challenge_id)).complete,true);
 await assert.rejects(x.download(two.challenge_id),e=>e.code==='PT409');
 await x.as();assert.equal((await x.download(two.challenge_id)).complete,true);
});
test('single-use proof is per actual session across Google challenges and cannot be stolen by another user',async t=>{
 const x=await setup(t);await x.as();const one=await x.start(),two=await x.start();await x.as(2,'oauth');await assert.rejects(x.download(one.challenge_id),e=>e.code==='PT403');
 await x.as(1,'oauth');assert.equal((await x.download(one.challenge_id)).complete,true);await assert.rejects(x.download(two.challenge_id),e=>e.code==='PT409');
 await assert.rejects(x.db.exec('select * from public.handbook_export_auth_uses'),e=>e.code==='42501');
});
test('operator inspection is non-destructive, private, and can describe expired/lost-receipt cases without unfreezing',async t=>{
 const x=await setup(t);await toggle(x,true);await x.as();const op=await begin(x);await x.as();await confirm(x,op.operation_id);await x.admin();
 await x.db.exec("update public.handbook_account_deletions set expires_at=now()-interval '1 second'");
 const before=(await x.db.query('select * from public.handbook_account_deletions')).rows;
 await x.db.exec('set role service_role');const result=(await x.db.query('select public.inspect_account_deletion($1) x',[op.operation_id])).rows[0].x;
 assert.equal(result.status,'pending');assert.equal(result.receipt_expired,true);assert.equal(result.auth_present,true);assert.equal(result.requires_operator_review,true);
 assert.doesNotMatch(JSON.stringify(result),/owner_id|session_id|email|receipt_hash|question|answer|Fixture/);
 await x.admin();assert.deepEqual((await x.db.query('select * from public.handbook_account_deletions')).rows,before);
 await x.as();await assert.rejects(x.db.query('select public.inspect_account_deletion($1)',[op.operation_id]),e=>e.code==='42501');
 await assert.rejects(x.db.query("insert into public.student_profiles(owner_id,name) values($1,'Still fenced')",[uid(1)]),e=>e.code==='PT409');
});
test('operator inspection reports actual Auth absence or unexpected Storage without claiming completion',async t=>{
 const x=await setup(t);await toggle(x,true);await x.db.query('insert into storage.objects(owner_id) values($1)',[uid(1)]);await x.as();const op=await begin(x);await x.as();await confirm(x,op.operation_id);await x.admin();
 await x.db.exec('set role service_role');
 let result=(await x.db.query('select public.inspect_account_deletion($1) x',[op.operation_id])).rows[0].x;assert.equal(result.storage_objects,1);assert.equal(result.status,'pending');
 await x.admin();await x.db.exec('delete from storage.objects');await x.db.query('delete from auth.users where id=$1',[uid(1)]);await x.db.exec('set role service_role');
 result=(await x.db.query('select public.inspect_account_deletion($1) x',[op.operation_id])).rows[0].x;assert.equal(result.auth_present,false);assert.equal(result.status,'pending');assert.equal(result.identity_match_available,true);
});


test('migration transition cannot expose deletion RPC before the disabled activation guard exists',async t=>{
 const x=await setup(t,{through:'202611200003'});await x.as();await assert.rejects(begin(x),e=>e.code==='42501');
 await x.db.query("insert into public.student_profiles(owner_id,name) values($1,'Normal use preserved')",[uid(1)]);
 await x.admin();const {readFileSync}=require('node:fs'),{resolve}=require('node:path');await x.db.exec(readFileSync(resolve(__dirname,'../../../supabase/migrations/202611200004_release_safeguards.sql'),'utf8'));
 await x.as();await assert.rejects(begin(x),e=>e.code==='PT503');
});
