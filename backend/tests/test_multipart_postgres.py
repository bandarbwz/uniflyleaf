"""Native locking proof in a brand-new fixture cluster; no existing database used."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import pytest

ROOT=Path(__file__).resolve().parents[2]
BIN=Path('/opt/homebrew/opt/postgresql@17/bin')
UID='00000000-0000-4000-8000-000000000001'
OLD='00000000-0000-4000-8000-000000000010'
NEW='00000000-0000-4000-8000-000000000011'

def test_native_writer_cannot_mix_data_between_version_check_and_part_read():
    if not all((BIN/n).exists() for n in ('initdb','pg_ctl','psql')):pytest.skip('PostgreSQL 17 not installed; no installation attempted')
    folder=Path(tempfile.mkdtemp(prefix='uf-multipart-fixture-'));started=False;first=None
    env={k:v for k,v in os.environ.items() if not k.startswith('PG')}
    def run(name,*args):return subprocess.run([str(BIN/name),*args],env=env,text=True,capture_output=True,check=True,timeout=30)
    def cmd(sql):return [str(BIN/'psql'),'-X','-qAt','-v','ON_ERROR_STOP=1','-h',str(folder),'-p','55440','-d','postgres','-c',sql]
    def query(sql,check=True):return subprocess.run(cmd(sql),env=env,text=True,capture_output=True,check=check,timeout=25)
    def claims(sid):return f"set role authenticated;select set_config('request.jwt.claim.sub','{UID}',false);select set_config('request.jwt.claims',jsonb_build_object('session_id','{sid}','is_anonymous',false,'amr',jsonb_build_array(jsonb_build_object('method','password','timestamp',floor(extract(epoch from clock_timestamp()))::bigint)))::text,false);"
    try:
        run('initdb','-D',str(folder/'data'),'-A','trust','--no-locale')
        run('pg_ctl','-D',str(folder/'data'),'-l',str(folder/'server.log'),'-o',f"-k {folder} -p 55440 -c listen_addresses=''",'-w','start');started=True
        query(f"create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key,email text,created_at timestamptz default now(),email_confirmed_at timestamptz,encrypted_password text);create table auth.identities(user_id uuid,provider text);create table auth.sessions(id uuid,user_id uuid,created_at timestamptz default clock_timestamp());create function auth.uid() returns uuid language sql stable as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;create function auth.jwt() returns jsonb language sql stable as $$select coalesce(nullif(current_setting('request.jwt.claims',true),''),'{{}}')::jsonb$$;grant usage on schema public,auth to anon,authenticated;grant execute on function auth.uid(),auth.jwt() to anon,authenticated;insert into auth.users(id,email,encrypted_password) values('{UID}','fixture@example.test','fixture-hash');insert into auth.identities values('{UID}','email');insert into auth.sessions(id,user_id) values('{OLD}','{UID}');")
        for file in sorted((ROOT/'supabase/migrations').glob('*.sql')):query(file.read_text())
        query(f"insert into public.student_profiles(owner_id,name) values('{UID}','Original fixture');insert into public.university_submissions(owner_id,name,handbook) select '{UID}','fixture',convert_to('%PDF-'||repeat('a',5242875),'UTF8') from generate_series(1,2);")
        ticket=json.loads(query(claims(OLD)+'select public.begin_handbook_export();').stdout.strip().splitlines()[-1])
        query(f"insert into auth.sessions(id,user_id) values('{NEW}','{UID}');")
        info=json.loads(query(claims(NEW)+f"select public.download_handbook_export('{ticket['challenge_id']}');").stdout.strip().splitlines()[-1])
        # Interactive stdin keeps the transaction open until the coordinator releases it;
        # no timing assumption about psql output buffering or pg_sleep is required.
        # Lock through the actual checked boundary (account fence before version lock).
        first=subprocess.Popen(cmd('')[:-2]+['-f','-'],env=env,text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        first.stdin.write(f"begin;{claims(NEW)}reset role;select (public.checked_handbook_multipart('{info['export_id']}')).id;set role authenticated;select 'LOCKED';\n");first.stdin.flush()
        for line in first.stdout:
            if line.strip()=='LOCKED':break
        else:pytest.fail('Fixture did not acquire its version lock')
        with ThreadPoolExecutor(1) as pool:
            writer=pool.submit(query,f"/* UF_WRITER_FIXTURE */ update public.student_profiles set name='Changed fixture' where owner_id='{UID}';")
            observed=False
            for _ in range(25):
                if query("select exists(select 1 from pg_stat_activity where wait_event_type='Lock' and query like '%UF_WRITER_FIXTURE%');").stdout.strip()=='t':observed=True;break
                time.sleep(0.02)
            assert observed,'Concurrent writer must wait for the export version lock'
            first.stdin.write(f"select public.download_handbook_export_part('{info['export_id']}','{info['next_token']}');commit;\n");first.stdin.flush()
            output,error=first.communicate(timeout=15);assert first.returncode==0,error
            writer.result(timeout=15)
        part=json.loads(next(line for line in output.splitlines() if line.startswith('{')))
        profile=next(e for e in json.loads(part['payload_json']) if e['section']=='profile')
        assert json.loads(base64.b64decode(profile['data']))['name']=='Original fixture'
        result=query(claims(NEW)+f"select public.download_handbook_export_part('{info['export_id']}','{part['next_token']}');",check=False)
        assert result.returncode!=0 and 'Account data changed' in result.stderr
    finally:
        if first and first.poll() is None:first.terminate();first.communicate(timeout=10)
        if started:run('pg_ctl','-D',str(folder/'data'),'-m','immediate','-w','stop')
        shutil.rmtree(folder)
