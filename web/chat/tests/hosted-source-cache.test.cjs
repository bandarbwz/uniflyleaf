const {test}=require('node:test');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {resolve}=require('node:path');
const {PGlite}=require('@electric-sql/pglite');
const migration=resolve(__dirname,'../../../supabase/migrations/202611220213_pilot_hosted_source_vectors.sql');
const campus='10000000-0000-4000-8000-000000000001';
const other='10000000-0000-4000-8000-000000000002';
const doc='10000000-0000-4000-8000-000000000003';
const cid='10000000-0000-4000-8000-000000000004';

test('PostgreSQL source cache fences worker, tenant, role, and revision',async()=>{
 const db=new PGlite();
 try{
  await db.exec("create role anon;create role authenticated;create role service_role;create schema pilot_private;");
  await db.exec("create table public.pilot_universities(id uuid primary key); "+
    "create table public.pilot_source_versions(university_id uuid,document_id uuid,version int,bundle_sha256 text,effective_at timestamptz);");
  await db.query("insert into public.pilot_universities values ($1),($2)",[campus,other]);
  await db.query("insert into public.pilot_source_versions values ($1,$2,1,'fixture',now())",[campus,doc]);
  await db.exec(
    "create function pilot_private.active_role(u uuid) returns text language sql stable as $$"+
    " select case when u::text=current_setting('pilot.tenant',true) then current_setting('pilot.role',true) end $$; "+
    "create function pilot_private.ai_runtime_worker(secret text) returns boolean language sql stable as $$ select secret='fixture-worker' $$; "+
    "create function pilot_private.publication_admitted(uuid,uuid,int) returns boolean language sql stable as $$ select true $$;"+
    "create function pilot_private.source_visible(uuid,uuid,int) returns boolean language sql stable as $$"+
    " select coalesce(current_setting('pilot.visibility',true),'yes')='yes' $$;");
  await db.exec("create function public.pilot_current_chunk_registry(u uuid) returns jsonb language sql stable as $$"+
    " select jsonb_build_object('chunks', case when pilot_private.source_visible(u,null,null) then jsonb_build_array("+
    " jsonb_build_object('id','"+cid+"','university_id',u,'document_id','"+doc+"','version',1,'pdf_page',7)) "+
    " else '[]'::jsonb end) $$;");
  await db.exec(readFileSync(migration,'utf8'));
  const settings=async (tenant,role='student',visibility='yes')=>
    db.query("select set_config('pilot.tenant',$1,false),set_config('pilot.role',$2,false),set_config('pilot.visibility',$3,false)",
       [tenant,role,visibility]);
  await settings(campus);
  await db.exec("set role authenticated");
  const snap=async()=> (await db.query("select public.pilot_hosted_source_snapshot($1) as data",[campus])).rows[0].data;
  const first=await snap();
  assert.equal(first.chunks.length,1);
  assert.equal(first.versions[0].document_id, doc);
  assert.match(first.guard,/^[0-9a-f]{64}$/);
  const cache=async (guard=first.guard,worker='fixture-worker',payload=null)=>(
      await db.query("select public.pilot_hosted_source_cache($1,$2,$3,$4,$5) as data",
                     [campus,worker,guard,'d'.repeat(64),payload])).rows[0].data;
  assert.deepEqual(await cache(),{payload:null});
  assert.deepEqual(await cache(first.guard,'wrong'),{error:'forbidden'});
  assert.deepEqual(await cache(first.guard,'fixture-worker','A'.repeat(100)),{stored:true});
  assert.deepEqual(await cache(),{payload:'A'.repeat(100)});
  await assert.rejects(db.query("select * from pilot_private.hosted_source_vectors"),e=>e.code==='42501');
  await settings(other);
  assert.deepEqual(await cache(),{error:'forbidden'});
  await settings(campus,'university_admin');
  assert.deepEqual(await snap(),{error:'forbidden'});
  await settings(campus,'student','no');
  assert.notEqual((await snap()).guard,first.guard);
  assert.deepEqual(await cache(),{error:'source_changed'});
  await settings(campus);
  await db.exec("reset role; update public.pilot_source_versions set bundle_sha256='different-edition'; set role authenticated;");
  assert.notEqual((await snap()).guard,first.guard);
  assert.deepEqual(await cache(),{error:'source_changed'});
  await db.exec("reset role; set role anon;");
  await assert.rejects(snap(),e=>e.code==='42501');
 }finally{await db.close();}
});
