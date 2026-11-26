const {test}=require('node:test'),assert=require('node:assert/strict');
const {setup,uid}=require('./export-fixture.cjs');
const receipt='a'.repeat(64);
async function fixture(t){const x=await setup(t);await x.admin();await x.db.exec("update public.handbook_release_controls set enabled=true where name='account_deletion'");
 x.begin=async()=>(await x.db.query('select public.begin_account_deletion() as x')).rows[0].x;
 x.confirm=async(id,secret=receipt,word='DELETE')=>(await x.db.query('select public.confirm_account_deletion($1,$2,$3) as x',[id,secret,word])).rows[0].x;
 x.claim=async(id,secret=receipt)=>{await x.admin();await x.db.exec('set role service_role');return(await x.db.query('select public.claim_account_deletion($1,$2) as x',[id,secret])).rows[0].x};
 x.finish=async(id,fence,failed=false)=>(await x.db.query('select public.finish_account_deletion($1,$2,$3,$4) as x',[id,receipt,fence,failed])).rows[0].x;
 x.ready=async()=>{await x.as();const op=await x.begin();await x.as();await x.confirm(op.operation_id);return op};return x;
}
test('deletion requires fresh operation-scoped password or Google proof and explicit confirmation',async t=>{
 const x=await fixture(t);const original=await x.as();const op=await x.begin();
 await assert.rejects(x.confirm(op.operation_id),e=>e.code==='PT403');
 await x.as(1,'token_refresh');await assert.rejects(x.confirm(op.operation_id),e=>e.code==='PT403');
 await x.as(1,'password',{age:-3600});await assert.rejects(x.confirm(op.operation_id),e=>e.code==='PT403');
 await x.as(2);await assert.rejects(x.confirm(op.operation_id),e=>e.code==='PT403');
 await x.as(1,'oauth',{provider:'github'});await assert.rejects(x.confirm(op.operation_id),e=>e.code==='PT403');
 await x.as(1,'password');await assert.rejects(x.confirm(op.operation_id,receipt,'yes'),e=>e.code==='PT400');
 await assert.rejects(x.confirm(op.operation_id,'bad'),e=>e.code==='PT400');
 assert.equal((await x.confirm(op.operation_id)).status,'pending');
 assert.equal((await x.confirm(op.operation_id)).status,'pending'); // same confirmed operation only
 await x.as();await assert.rejects(x.confirm(op.operation_id),e=>e.code==='PT403');
 await assert.rejects(x.begin(),e=>e.code==='PT409');
});
test('Google authorizes deletion independently from an export ticket',async t=>{
 const x=await fixture(t);await x.as();const exportTicket=await x.start(),op=await x.begin();await x.as(1,'oauth');
 await assert.rejects(x.confirm(exportTicket.challenge_id),e=>e.code==='PT403');
 assert.equal((await x.confirm(op.operation_id)).status,'pending');
});
test('expired, superseded and future AMR proofs cannot delete; start quota persists',async t=>{
 const x=await fixture(t);await x.as();let op=await x.begin();await x.admin();await x.db.exec("update public.handbook_account_deletions set expires_at=now()-interval '1 second'");await x.as();await assert.rejects(x.confirm(op.operation_id),e=>e.code==='PT403');
 const second=await x.begin();await x.as(1,'password',{age:3600});await assert.rejects(x.confirm(second.operation_id),e=>e.code==='PT403');
 await x.as();op=await x.begin();await assert.rejects(x.confirm(second.operation_id),e=>e.code==='PT403');await assert.rejects(x.begin(),e=>e.code==='PT429');
});
test('guests and browser roles cannot access administrative deletion RPCs or records',async t=>{
 const x=await fixture(t);await x.as(1,'password',{guest:true});await assert.rejects(x.begin(),e=>e.code==='PT401');
 await x.as();const op=await x.begin();
 await assert.rejects(x.db.query('select * from public.handbook_account_deletions'),e=>e.code==='42501');
 await assert.rejects(x.db.query('select public.claim_account_deletion($1,$2)',[op.operation_id,receipt]),e=>e.code==='42501');
 await x.admin();await x.db.exec('set role anon');await assert.rejects(x.begin(),e=>e.code==='42501');
});
test('pending deletion blocks direct owner writes and export starts but preserves unrelated users',async t=>{
 const x=await fixture(t);await x.admin();await x.db.query("insert into public.student_profiles(owner_id,name) values($1,'Owner'),($2,'Other')",[uid(1),uid(2)]);
 const op=await x.ready();
 await assert.rejects(x.db.query("update public.student_profiles set name='Changed' where owner_id=$1",[uid(1)]),e=>e.code==='PT409');
 await assert.rejects(x.db.query('select public.save_handbook_turn($1,0,$2,$3::jsonb,$2)',[uid(14),'Fixture','{"text":"Fixture"}']),e=>e.code==='PT409');
 await assert.rejects(x.start(),e=>e.code==='PT409');
 await x.as(2);await x.db.query("update public.student_profiles set name='Safe other' where owner_id=$1",[uid(2)]);
 await x.admin();assert.equal((await x.db.query('select name from public.student_profiles where owner_id=$1',[uid(2)])).rows[0].name,'Safe other');
 assert.equal((await x.claim(op.operation_id)).status,'claimed');
});
test('Auth cascade deletes all owned bytea content and exports, preserving global counters and other accounts',async t=>{
 const x=await fixture(t);await x.admin();await x.db.exec(`
 insert into public.handbook_chats(id,owner_id,title) values('${uid(11)}','${uid(1)}','Owner'),('${uid(12)}','${uid(2)}','Other');
 alter table public.handbook_turns disable trigger handbook_charge;
 insert into public.handbook_daily_usage values('${uid(1)}',current_date,1);
 insert into public.handbook_turns values('${uid(11)}',1,'Fixture','{"text":"Fixture"}','Fixture');
 insert into public.chat_feedback(chat_id,note) values('${uid(11)}','Fixture');
 insert into public.student_profiles(owner_id,name,photo) values('${uid(1)}','Owner',decode('89504e470d0a1a0a','hex')),('${uid(2)}','Other',null);
 insert into public.university_submissions(owner_id,name,handbook) values('${uid(1)}','Fixture',convert_to('%PDF-fixture','UTF8'));
 insert into public.handbook_guest_daily values(current_date,17);`);
 await x.as();let ticket=await x.start();await x.as();await x.download(ticket.challenge_id);
 const op=await x.ready(),claim=await x.claim(op.operation_id);
 assert.equal(claim.owner_id,uid(1));
 // Models Auth Admin's hard-delete transaction; no production Auth instance is contacted.
 await x.admin();await x.db.query('delete from auth.users where id=$1',[uid(1)]);
 await x.db.exec('set role service_role');assert.equal((await x.finish(op.operation_id,claim.lease_id)).status,'completed');
 assert.equal((await x.claim(op.operation_id)).status,'completed');
 await x.admin();
 for(const table of ['handbook_turns','chat_feedback','university_submissions','handbook_daily_usage','handbook_export_tickets','handbook_multipart_exports','handbook_export_part_receipts'])assert.equal(Number((await x.db.query(`select count(*) n from public.${table}`)).rows[0].n),0,table);
 assert.equal((await x.db.query('select used from public.handbook_guest_daily')).rows[0].used,17);
 assert.equal((await x.db.query('select name from public.student_profiles')).rows[0].name,'Other');
 const saved=(await x.db.query('select * from public.handbook_account_deletions where id=$1',[op.operation_id])).rows[0];
 assert.equal(saved.owner_id,null);assert.equal(saved.previous_session,null);assert.equal(saved.verified_session,null);
 await x.db.exec('set role authenticated');await x.db.query("select set_config('request.jwt.claim.sub',$1,false)",[uid(1)]);
 assert.equal((await x.db.query('select * from public.handbook_chats')).rows.length,0);
 await assert.rejects(x.db.query("insert into public.student_profiles(owner_id,name) values($1,'No resurrection')",[uid(1)]),e=>e.code==='PT409');
});
test('lease fences concurrent attempts, verifies absence, and allows explicit retry after failure or expiry',async t=>{
 const x=await fixture(t),op=await x.ready(),first=await x.claim(op.operation_id);
 assert.equal((await x.claim(op.operation_id)).status,'pending');
 await assert.rejects(x.finish(op.operation_id,uid(999)),e=>e.code==='PT409');
 assert.equal((await x.finish(op.operation_id,first.lease_id)).status,'pending'); // Auth still present
 const second=await x.claim(op.operation_id);assert.notEqual(first.lease_id,second.lease_id);
 assert.equal((await x.finish(op.operation_id,second.lease_id,true)).status,'pending');
 const third=await x.claim(op.operation_id);await x.admin();await x.db.exec("update public.handbook_account_deletions set lease_until=now()-interval '1 second'");
 const fourth=await x.claim(op.operation_id);assert.notEqual(third.lease_id,fourth.lease_id);
 await assert.rejects(x.finish(op.operation_id,third.lease_id),e=>e.code==='PT409');
 await assert.rejects(x.claim(op.operation_id,'b'.repeat(64)),e=>e.code==='PT403');
});
test('Storage ownership blocks before Auth deletion and never removes Storage objects',async t=>{
 const x=await fixture(t);await x.admin();await x.db.query('insert into storage.objects(owner_id) values($1)',[uid(1)]);
 const op=await x.ready();assert.deepEqual(await x.claim(op.operation_id),{status:'blocked',reason:'storage_blocked'});
 await x.admin();assert.equal(Number((await x.db.query('select count(*) n from storage.objects')).rows[0].n),1);
 assert.equal(Number((await x.db.query('select count(*) n from auth.users')).rows[0].n),2);
 await x.db.exec('drop table storage.objects');assert.equal((await x.claim(op.operation_id)).reason,'dependency_blocked');
});


test('Storage browser writes are fenced and stale JWTs cannot read after Auth deletion',async t=>{
 const x=await fixture(t);await x.admin();await x.db.exec("grant usage on schema storage to authenticated;grant select,insert,update on storage.objects to authenticated;create policy fixture_storage_owner on storage.objects to authenticated using(owner_id=auth.uid()::text) with check(owner_id=auth.uid()::text);");
 await x.as();await x.db.query('insert into storage.objects(owner_id) values($1)',[uid(1)]);
 await x.admin();await x.db.exec('delete from storage.objects'); // Own disposable fixture only.
 const op=await x.ready();await assert.rejects(x.db.query('insert into storage.objects(owner_id) values($1)',[uid(1)]),e=>e.code==='PT409');
 const claim=await x.claim(op.operation_id);await x.admin();await x.db.query('delete from auth.users where id=$1',[uid(1)]);
 await x.db.exec('set role service_role');assert.equal((await x.finish(op.operation_id,claim.lease_id)).status,'completed');
 await x.db.exec('set role authenticated');assert.equal((await x.db.query('select * from storage.objects')).rows.length,0);
 await assert.rejects(x.db.query('insert into storage.objects(owner_id) values($1)',[uid(1)]),e=>e.code==='PT409');
});


test('pending account deletion does not block approved content-only guest retention or restore trial eligibility',async t=>{
 const x=await fixture(t);await x.admin();await x.db.query("insert into public.handbook_guest_trials(owner_id,completed,completed_at,question,answer) values($1,true,now()-interval '31 days','Fixture','{\"text\":\"Fixture\"}')",[uid(1)]);
 await x.ready();await x.admin();const result=(await x.db.query('select public.cleanup_guest_content(false,10) as x')).rows[0].x;
 assert.equal(result.batch_count,1);const row=(await x.db.query('select completed,question,answer from public.handbook_guest_trials where owner_id=$1',[uid(1)])).rows[0];
 assert.equal(row.completed,true);assert.equal(row.question,null);assert.equal(row.answer,null);
 await assert.rejects(x.db.query('update public.handbook_guest_trials set completed=false where owner_id=$1',[uid(1)]),e=>e.code==='PT409');
});
