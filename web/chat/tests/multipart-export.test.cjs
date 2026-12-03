const {test}=require('node:test'),assert=require('node:assert/strict');
const {setup,uid}=require('./export-fixture.cjs');
const {mkdtempSync,writeFileSync,readFileSync,rmSync,existsSync}=require('node:fs');
const {tmpdir}=require('node:os'),{resolve,join}=require('node:path'),{spawnSync}=require('node:child_process'),{createHash}=require('node:crypto');
const sha=s=>createHash('sha256').update(s).digest('hex');
async function large(t){
 const x=await setup(t);await x.admin();
 await x.db.query("insert into public.university_submissions(owner_id,name,handbook) select $1,'Large fixture',convert_to('%PDF-'||repeat('a',5242875),'UTF8') from generate_series(1,2)",[uid(1)]);
 await x.db.exec(`alter table public.handbook_turns disable trigger handbook_charge;
 insert into public.handbook_chats(id,owner_id,title) select ('10000000-0000-4000-8000-'||lpad(n::text,12,'0'))::uuid,'${uid(1)}','Fixture '||n from generate_series(1,1105) n;
 insert into public.handbook_turns select id,1,'Own question','{"status":"answered","text":"Own answer","sources":[]}'::jsonb,'Own context' from public.handbook_chats;
 insert into public.chat_feedback(chat_id,note) select id,'Feedback fixture' from public.handbook_chats;
 insert into public.student_profiles(owner_id,name,photo) values('${uid(1)}','Own profile',decode('89504e470d0a1a0a','hex'));`);
 await x.as();const ticket=await x.start();const sid=await x.as();const info=await x.download(ticket.challenge_id);
 assert.equal(info.format,'uniflyleaf.personal-data.multipart.v1');
 const part=token=>x.db.query('select public.download_handbook_export_part($1,$2) p',[info.export_id,token]).then(r=>r.rows[0].p);
 const manifest=token=>x.db.query('select public.download_handbook_export_manifest($1,$2) m',[info.export_id,token]).then(r=>r.rows[0].m);
 return {...x,info,ticket,sid,part,manifest};
}
test('large export: bounded parts, retry/resume, complete reconstruction and corruption detection',async t=>{
 const x=await large(t),folder=mkdtempSync(join(tmpdir(),'uf-parts-fixture-'));t.after(()=>rmSync(folder,{recursive:true,force:true}));
 let token=x.info.next_token,chain='0'.repeat(64),number=0,first;
 await assert.rejects(x.manifest(token),e=>e.code==='PT409');
 while(true){
  const part=await x.part(token);number++;
  if(number===1){first=part;assert.deepEqual(await x.part(token),part,'Interrupted response can be downloaded again without advancing');}
  assert.equal(part.part_number,number);assert.equal(part.export_id,x.info.export_id);assert.equal(sha(part.payload_json),part.sha256);
  chain=sha(chain+number+':'+part.sha256);assert.equal(chain,part.chain_sha256);assert.ok(Buffer.byteLength(JSON.stringify(part))<786432);
  const entries=JSON.parse(part.payload_json);assert.ok(entries.length<=64);assert.ok(entries.reduce((n,e)=>n+Buffer.from(e.data,'base64').length,0)<=262144);
  const {next_token,data_complete,expires_at,...file}=part;
  writeFileSync(join(folder,`uniflyleaf-${part.export_id}-part-${number}.json`),JSON.stringify(file));
  token=next_token;if(data_complete)break;
  // Tests can advance the rate window without waiting; production callers cannot.
  if(number%40===0){await x.admin();await x.db.exec("update public.handbook_multipart_exports set rate_window=now()-interval '2 minutes'");await x.as(1,'token_refresh',{sid:x.sid});}
 }
 assert.ok(number>20);const m=await x.manifest(token);assert.equal(m.part_count,number);assert.equal(m.chain_sha256,chain);assert.equal(m.record_counts.messages,1105);
 assert.deepEqual(await x.manifest(token),m,'Finalization is idempotent');
 assert.deepEqual(await x.part(x.info.next_token),first,'Earlier received parts remain re-downloadable within this export');assert.deepEqual((await x.db.query('select public.download_handbook_export_part($1,$2,1) p',[x.info.export_id,token])).rows[0].p,first,'Current continuation can recover an earlier numbered part');
 const path=join(folder,'manifest.json');writeFileSync(path,JSON.stringify(m));
 const output=join(folder,'complete.json');const script=resolve(__dirname,'../../../scripts/reconstruct-personal-export.py');
 let run=spawnSync('python3',['-c',"import sys,runpy,tracemalloc; script=sys.argv.pop(1);tracemalloc.start();runpy.run_path(script,run_name='__main__');print(tracemalloc.get_traced_memory()[1])",script,path,output],{encoding:'utf8'});assert.equal(run.status,0,run.stderr);assert.ok(Number(run.stdout.trim().split('\n').at(-1))<8*1024*1024,'Reconstruction Python allocations remain below 8 MiB for a >10 MiB export');
 const data=JSON.parse(readFileSync(output));assert.equal(data.complete,true);assert.equal(data.conversations.length,1105);assert.equal(data.messages.length,1105);assert.equal(data.feedback.length,1105);assert.equal(new Set(data.messages.map(r=>r.conversation_id+':'+r.turn)).size,1105);
 for(const s of data.university_submissions){const bytes=Buffer.from(s.handbook.data,'base64');assert.equal(bytes.length,5242880);assert.equal(sha(bytes),sha(Buffer.from('%PDF-'+'a'.repeat(5242875))))}
 assert.equal(Buffer.from(data.profile.photo.data,'base64').toString('hex'),'89504e470d0a1a0a');
 const partPath=join(folder,`uniflyleaf-${x.info.export_id}-part-1.json`);const file=JSON.parse(readFileSync(partPath));file.payload_json+=' ';writeFileSync(partPath,JSON.stringify(file));
 const bad=join(folder,'bad.json');run=spawnSync('python3',[script,path,bad],{encoding:'utf8'});assert.notEqual(run.status,0);assert.equal(existsSync(bad),false);
});
test('tampered tokens, cross-user and different-session access, and expired sessions fail closed',async t=>{
 const x=await large(t);
 await assert.rejects(x.part('x'.repeat(72)),e=>e.code==='PT403');
 await x.as(2);await assert.rejects(x.part(x.info.next_token),e=>e.code==='PT403');
 await x.as(1);await assert.rejects(x.part(x.info.next_token),e=>e.code==='PT403');
 await x.as(1,'token_refresh',{sid:x.sid});assert.equal((await x.part(x.info.next_token)).part_number,1,'Refresh keeps authorization only for this already verified export');
 await x.admin();await x.db.exec("update public.handbook_multipart_exports set expires_at=now()-interval '1 second'");await x.as(1,'token_refresh',{sid:x.sid});await assert.rejects(x.part(x.info.next_token),e=>e.code==='PT403');
});
test('concurrent data changes invalidate every continuation and prevent complete manifest',async t=>{
 const x=await large(t);const first=await x.part(x.info.next_token);
 await x.admin();await x.db.query("update public.student_profiles set name='Changed' where owner_id=$1",[uid(1)]);await x.as(1,'token_refresh',{sid:x.sid});
 await assert.rejects(x.part(first.next_token),e=>e.code==='PT409');await assert.rejects(x.manifest(first.next_token),e=>e.code==='PT409');
 await x.admin();await x.db.query("update public.student_profiles set name='Own profile' where owner_id=$1",[uid(1)]);await x.as(1,'token_refresh',{sid:x.sid});await assert.rejects(x.part(first.next_token),e=>e.code==='PT409','Changing data back never restores an old version');
});
test('unrelated accounts and global counters do not invalidate an export; same-owner delete does',async t=>{
 const x=await large(t);await x.admin();await x.db.query("insert into public.student_profiles(owner_id,name) values($1,'Other')",[uid(2)]);await x.db.exec('insert into public.handbook_guest_daily values(current_date,1)');await x.as(1,'token_refresh',{sid:x.sid});
 const first=await x.part(x.info.next_token);assert.equal(first.part_number,1);
 await x.admin();await x.db.query('delete from public.handbook_chats where id=(select id from public.handbook_chats where owner_id=$1 limit 1)',[uid(1)]);await x.as(1,'token_refresh',{sid:x.sid});await assert.rejects(x.part(first.next_token),e=>e.code==='PT409');
});

test('metadata split across UTF-8 byte boundaries reconstructs exactly; private helpers remain inaccessible',async t=>{
 const x=await large(t);await x.admin();const chat=(await x.db.query('select id from public.handbook_chats order by id limit 1')).rows[0].id;
 await x.db.query("update public.handbook_turns set answer=jsonb_build_object('status','answered','text',repeat('🦋',100000),'sources','[]'::jsonb) where chat_id=$1",[chat]);
 await x.as();const ticket=await x.start();await x.as();const info=await x.download(ticket.challenge_id);
 let token=info.next_token,chunks=[];
 for(let n=0;n<60;n++){
  const r=(await x.db.query('select public.download_handbook_export_part($1,$2) p',[info.export_id,token])).rows[0].p;
  for(const e of JSON.parse(r.payload_json))if(e.section==='messages'&&e.record_id===chat+':1')chunks.push(e);
  if(chunks.length&&chunks.at(-1).offset+Buffer.from(chunks.at(-1).data,'base64').length===chunks.at(-1).total_bytes)break;
  token=r.next_token;
 }
 assert.ok(chunks.length>1);const bytes=Buffer.concat(chunks.map(e=>Buffer.from(e.data,'base64')));assert.equal(JSON.parse(bytes.toString()).answer.text,'🦋'.repeat(100000));
 for(const sql of ['select * from public.handbook_export_part_receipts','select * from public.handbook_multipart_exports',"select public.handbook_export_piece('{}'::jsonb,1)"] )await assert.rejects(x.db.query(sql),e=>e.code==='42501');
});

test('starting another verification does not prune a still-active multipart export',async t=>{
 const x=await large(t);await x.admin();await x.db.query("update public.handbook_export_tickets set created_at=now()-interval '61 minutes' where id=$1",[x.ticket.challenge_id]);
 await x.as(1,'token_refresh',{sid:x.sid});await x.start();assert.equal((await x.part(x.info.next_token)).part_number,1);
});
