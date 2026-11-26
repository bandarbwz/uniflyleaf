const {test}=require('node:test'),assert=require('node:assert/strict');
const {PGlite}=require('@electric-sql/pglite'),{readFileSync,readdirSync}=require('node:fs'),{resolve}=require('node:path');
const root=resolve(__dirname,'../../..'),uid=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
const {setup}=require('./export-fixture.cjs');
test('empty account exports only allowlisted fields after fresh password sign-in',async t=>{
 const x=await setup(t);await x.as();const ticket=await x.start();await x.as();const data=await x.download(ticket.challenge_id);
 assert.equal(data.complete,true);assert.equal(data.account.id,uid(1));assert.equal(data.profile,null);assert.equal(data.messages.length,0);assert.equal(data.usage.length,0);
 assert.deepEqual(data.account.providers,['email','google']);
 assert.doesNotMatch(JSON.stringify(data),/SECRET_HASH|AUTH_SECRET|IDENTITY_SECRET|encrypted_password|access_token|refresh_token|previous_session/);
 await assert.rejects(x.download(ticket.challenge_id),e=>e.code==='PT403');
});
test('password and Google proofs require new same-owner live session and fresh AMR',async t=>{
 const x=await setup(t);const old=await x.as();let ticket=await x.start();
 await x.as(1,'token_refresh',{sid:old});await assert.rejects(x.download(ticket.challenge_id),e=>e.code==='PT403');
 await x.as(1,'password',{age:-3600});await assert.rejects(x.download(ticket.challenge_id),e=>e.code==='PT403');
 await x.as(1,'token_refresh');await assert.rejects(x.download(ticket.challenge_id),e=>e.code==='PT403');
 await x.as(2,'oauth');await assert.rejects(x.download(ticket.challenge_id),e=>e.code==='PT403');
 await x.as(1,'oauth',{provider:'github'});await assert.rejects(x.download(ticket.challenge_id),e=>e.code==='PT403');
 await x.as(1,'oauth');assert.equal((await x.download(ticket.challenge_id)).complete,true);
 ticket=await x.start();await x.as(1,'oauth',{age:3600});await assert.rejects(x.download(ticket.challenge_id),e=>e.code==='PT403');
 await x.as(1,'oauth',{amr:[{method:'oauth',timestamp:'not-a-time'}]});await assert.rejects(x.download(ticket.challenge_id),e=>e.code==='PT403');
 await x.as(1,'oauth');await x.admin();await x.db.exec('delete from auth.sessions');
 await x.db.exec('set role authenticated');await assert.rejects(x.download(ticket.challenge_id),e=>e.code==='PT403');
});
test('export passes existing row limits, includes attachments and isolates every category',async t=>{
 const x=await setup(t);await x.admin();
 await x.db.exec(`alter table public.handbook_turns disable trigger handbook_charge;
 insert into public.handbook_chats(id,owner_id,title) select ('10000000-0000-4000-8000-'||lpad(n::text,12,'0'))::uuid,'${uid(1)}','Fixture '||n from generate_series(1,1105) n;
 insert into public.handbook_chats values('${uid(2000)}','${uid(2)}','OTHER_USER',0,now(),false,false);
 insert into public.handbook_turns select id,1,'Own question','{"status":"answered","text":"Own answer","sources":[{"pdf_page":20,"quote":"Cited fixture","api_key":"SOURCE_SECRET"}],"access_token":"ANSWER_SECRET"}'::jsonb,'Own context' from public.handbook_chats where owner_id='${uid(1)}';
 insert into public.handbook_turns values('${uid(2000)}',1,'OTHER_QUESTION','{"text":"OTHER_ANSWER"}','other');
 insert into public.student_profiles(owner_id,name,photo) values('${uid(1)}','Owner',decode('89504e470d0a1a0a','hex')),('${uid(2)}','OTHER_PROFILE',null);
 insert into public.chat_feedback(chat_id,note) select id,'Own feedback' from public.handbook_chats where owner_id='${uid(1)}';
 insert into public.chat_feedback(chat_id,note) values('${uid(2000)}','OTHER_FEEDBACK');
 insert into public.handbook_daily_usage select '${uid(1)}',date '2020-01-01'+n,1 from generate_series(1,1105) n;
 insert into public.handbook_daily_usage values('${uid(2)}',date '2020-01-01',9);
 insert into public.handbook_guest_daily values(current_date,17);
 insert into public.university_submissions(owner_id,name,handbook) values('${uid(1)}','Own university',convert_to('%PDF-fixture','UTF8')),('${uid(2)}','OTHER_SUBMISSION',convert_to('%PDF-private','UTF8'));`);
 await x.as();const ticket=await x.start();await x.as();const data=await x.download(ticket.challenge_id);
 for(const category of ['conversations','messages','feedback','usage'])assert.equal(data[category].length,1105,category);
 assert.equal(data.university_submissions.length,1);assert.equal(Buffer.from(data.university_submissions[0].handbook.data,'base64').toString(),'%PDF-fixture');
 assert.equal(Buffer.from(data.profile.photo.data,'base64').toString('hex'),'89504e470d0a1a0a');
 assert.equal(data.messages[0].answer.sources[0].quote,'Cited fixture');
 assert.doesNotMatch(JSON.stringify(data),/OTHER_|SOURCE_SECRET|ANSWER_SECRET|AUTH_SECRET|IDENTITY_SECRET|SECRET_HASH|handbook_guest_daily|lease_id/);
});
test('large export starts a bound multipart session and consumes verification once',async t=>{
 const x=await setup(t);await x.admin();
 await x.db.query("insert into public.university_submissions(owner_id,name,handbook) select $1,'Large fixture',convert_to('%PDF-'||repeat('a',5242875),'UTF8') from generate_series(1,2)",[uid(1)]);
 await x.as();const ticket=await x.start();await x.as();const result=await x.download(ticket.challenge_id);assert.equal(result.format,'uniflyleaf.personal-data.multipart.v1');assert.equal((await x.download(ticket.challenge_id)).export_id,result.export_id);
 await x.admin();assert.ok((await x.db.query('select used_at from public.handbook_export_tickets')).rows[0].used_at);
});
test('single maximum-sized PDF is included without truncation',async t=>{
 const x=await setup(t);await x.admin();await x.db.query("insert into public.university_submissions(owner_id,name,handbook) values($1,'Maximum fixture',convert_to('%PDF-'||repeat('a',5242875),'UTF8'))",[uid(1)]);
 await x.as();const ticket=await x.start();await x.as();const data=await x.download(ticket.challenge_id);assert.equal(Buffer.from(data.university_submissions[0].handbook.data,'base64').length,5242880);
});
test('ticket expiry and durable start limits; anonymous and raw-table access denied',async t=>{
 const x=await setup(t);await x.as(1,'password',{guest:true});await assert.rejects(x.start(),e=>e.code==='PT401');
 await x.as();const ticket=await x.start();await x.admin();await x.db.exec("update public.handbook_export_tickets set expires_at=now()-interval '1 second'");await x.as();await assert.rejects(x.download(ticket.challenge_id),e=>e.code==='PT403');
 await x.start();await x.start();await assert.rejects(x.start(),e=>e.code==='PT429');
 await assert.rejects(x.db.query('select * from public.handbook_export_tickets'),e=>e.code==='42501');
 await assert.rejects(x.db.query('select public.build_handbook_export()'),e=>e.code==='42501');
 await x.db.exec('reset role;set role anon');await assert.rejects(x.start(),e=>e.code==='42501');
 await x.db.exec('reset role;set role service_role');await assert.rejects(x.start(),e=>e.code==='42501');
});
