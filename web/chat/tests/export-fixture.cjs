const {test}=require('node:test'),assert=require('node:assert/strict');
const {PGlite}=require('@electric-sql/pglite'),{readFileSync,readdirSync}=require('node:fs'),{resolve}=require('node:path');
const {pgcrypto}=require('@electric-sql/pglite/contrib/pgcrypto');
const root=resolve(__dirname,'../../..'),uid=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
async function setup(t,{through=null}={}){
 const db=new PGlite({extensions:{pgcrypto}});t.after(()=>db.close());
 await db.exec(`create role anon;create role authenticated;create role service_role;create schema auth;create schema storage;create table storage.objects(id uuid primary key default gen_random_uuid(),owner_id text);alter table storage.objects enable row level security;
 create table auth.users(id uuid primary key,email text,created_at timestamptz default now(),email_confirmed_at timestamptz,encrypted_password text,raw_user_meta_data jsonb);
 create table auth.sessions(id uuid primary key,user_id uuid references auth.users on delete cascade,created_at timestamptz default clock_timestamp());
 create table auth.identities(id uuid primary key default gen_random_uuid(),user_id uuid references auth.users on delete cascade,provider text,identity_data jsonb);
 create function auth.uid() returns uuid language sql stable as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;
 create function auth.jwt() returns jsonb language sql stable as $$select coalesce(nullif(current_setting('request.jwt.claims',true),''),'{}')::jsonb$$;
 grant usage on schema public,auth to anon,authenticated,service_role;
 grant execute on function auth.uid(),auth.jwt() to anon,authenticated;
 alter default privileges in schema public grant execute on functions to service_role;`);
 for(const n of [1,2]){
  await db.query("insert into auth.users(id,email,encrypted_password,raw_user_meta_data) values($1,$2,'SECRET_HASH','{\"access_token\":\"AUTH_SECRET\"}')",[uid(n),`fixture${n}@example.test`]);
  await db.query("insert into auth.identities(user_id,provider,identity_data) values($1,'email','{\"refresh_token\":\"IDENTITY_SECRET\"}'),($1,'google','{}')",[uid(n)]);
 }
 for(const file of readdirSync(resolve(root,'supabase/migrations')).filter(x=>x.endsWith('.sql')&&(!through||x.slice(0,12)<=through)).sort())await db.exec(readFileSync(resolve(root,'supabase/migrations',file),'utf8'));
 let seq=100, sid=uid(seq);
 async function as(n=1,method='password',opts={}){
  await db.exec('reset role');sid=opts.sid||uid(++seq);
  await db.query('insert into auth.sessions(id,user_id) values($1,$2) on conflict do nothing',[sid,uid(n)]);
  const timestamp=Math.floor(Date.now()/1000)+(opts.age||0);
  await db.exec('set role authenticated');
  await db.query("select set_config('request.jwt.claim.sub',$1,false),set_config('request.jwt.claims',$2,false)",[uid(n),JSON.stringify({session_id:sid,is_anonymous:!!opts.guest,iat:Math.floor(Date.now()/1000),amr:opts.amr||[{method,timestamp}],app_metadata:{provider:opts.provider||'google'}})]);
  return sid;
 }
 const start=async()=>(await db.query('select public.begin_handbook_export() as x')).rows[0].x;
 const download=async(id)=>(await db.query('select public.download_handbook_export($1) as x',[id])).rows[0].x;
 const admin=()=>db.exec('reset role');
 return {db,as,start,download,admin};
}

module.exports={setup,uid};
