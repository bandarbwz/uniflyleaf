"""Real PostgreSQL locks/cascades in a newly initialized fixture; no production connections."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

ROOT=Path(__file__).resolve().parents[2]
BIN=Path('/opt/homebrew/opt/postgresql@17/bin')
UID='00000000-0000-4000-8000-000000000001'
OLD='00000000-0000-4000-8000-000000000010'
NEW='00000000-0000-4000-8000-000000000011'
RECEIPT='a'*64
OTHER='00000000-0000-4000-8000-000000000002'

STORAGE_POLICY = """
create policy live_account_required on storage.objects as restrictive for all to authenticated
using (public.account_identity_exists()) with check (public.account_identity_exists());
"""

def test_native_managed_roles_preserve_migrations_storage_and_deletion_guards():
    if not all((BIN/n).exists() for n in ('initdb','pg_ctl','psql')):
        pytest.skip('PostgreSQL 17 absent; no installation attempted')
    folder=Path(tempfile.mkdtemp(prefix='uf-delete-fixture-'));started=False;first=None
    env={k:v for k,v in os.environ.items() if not k.startswith('PG')}
    def run(name,*args):return subprocess.run([str(BIN/name),*args],env=env,text=True,capture_output=True,check=True,timeout=30)
    def cmd(sql):return [str(BIN/'psql'),'-X','-qAt','-v','ON_ERROR_STOP=1','-h',str(folder),'-p','55441','-d','postgres','-c',sql]
    def query(sql,check=True):
        result = subprocess.run(cmd(sql),env=env,text=True,capture_output=True,timeout=20)
        if check and result.returncode:
            pytest.fail(result.stderr)
        return result
    def claims(sid):return f"set role authenticated;select set_config('request.jwt.claim.sub','{UID}',false);select set_config('request.jwt.claims',jsonb_build_object('session_id','{sid}','is_anonymous',false,'amr',jsonb_build_array(jsonb_build_object('method','password','timestamp',floor(extract(epoch from clock_timestamp()))::bigint)))::text,false);"
    def hold(sql):
        process=subprocess.Popen(cmd('')[:-2]+['-f','-'],env=env,text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        process.stdin.write("begin;"+sql+"select 'LOCKED';\n");process.stdin.flush();lines=[]
        for line in process.stdout:
            if line.strip()=='LOCKED':return process,lines
            lines.append(line.strip())
        raise AssertionError('Fixture did not acquire its lock: '+process.stderr.read())
    def wait_lock(tag):
        for _ in range(50):
            if query(f"select exists(select 1 from pg_stat_activity where wait_event_type='Lock' and query like '%{tag}%');").stdout.strip()=='t':return
            time.sleep(.02)
        pytest.fail('Expected concurrent fixture operation to block')
    def release(process):
        process.stdin.write('commit;\n');process.stdin.flush();out,err=process.communicate(timeout=15);assert process.returncode==0,err
    try:
        run('initdb','-D',str(folder/'data'),'-A','trust','--no-locale')
        run('pg_ctl','-D',str(folder/'data'),'-l',str(folder/'server.log'),'-o',f"-k {folder} -p 55441 -c listen_addresses=''",'-w','start');started=True
        query(f"create role anon;create role authenticated;create role service_role;create schema auth;create schema storage;create table storage.objects(owner_id text);create table auth.users(id uuid primary key,email text,created_at timestamptz default now(),email_confirmed_at timestamptz,encrypted_password text);create table auth.identities(user_id uuid references auth.users on delete cascade,provider text);create table auth.sessions(id uuid,user_id uuid references auth.users on delete cascade,created_at timestamptz default clock_timestamp());create function auth.uid() returns uuid language sql stable as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;create function auth.jwt() returns jsonb language sql stable as $$select coalesce(nullif(current_setting('request.jwt.claims',true),''),'{{}}')::jsonb$$;grant usage on schema public,auth to anon,authenticated,service_role;grant execute on function auth.uid(),auth.jwt() to anon,authenticated;insert into auth.users(id,email,encrypted_password) values('{UID}','fixture@example.test','fixture-hash');insert into auth.identities values('{UID}','email');insert into auth.sessions(id,user_id) values('{OLD}','{UID}');")
        # Mirror the Step 8B ACL boundary: postgres can read/attach triggers but
        # cannot inherit or SET ROLE to the managed Storage or Auth owners.
        query(f"""
            create role fixture_migrator nosuperuser bypassrls;
            create role supabase_storage_admin nologin;
            create role supabase_auth_admin nologin;
            alter table storage.objects owner to supabase_storage_admin;
            alter table auth.users owner to supabase_auth_admin;
            alter table auth.sessions owner to supabase_auth_admin;
            alter table auth.identities owner to supabase_auth_admin;
            alter table storage.objects enable row level security;
            grant usage on schema auth,storage to fixture_migrator;
            grant usage,create on schema public to fixture_migrator;
            grant usage on schema auth,storage to supabase_storage_admin;
            grant usage on schema auth to supabase_auth_admin;
            grant select,references,trigger on auth.users to fixture_migrator;
            grant select on auth.sessions to fixture_migrator;
            grant select,trigger on auth.identities to fixture_migrator;
            grant select,trigger on storage.objects to fixture_migrator;
            grant usage on schema storage to authenticated;
            grant select,insert,update on storage.objects to authenticated;
            create policy fixture_storage_owner on storage.objects to authenticated
                using (owner_id=auth.uid()::text) with check (owner_id=auth.uid()::text);
            insert into auth.users(id,email) values('{OTHER}','other@example.test');
            insert into storage.objects values('{UID}'),('{OTHER}');
            set role fixture_migrator;
            alter default privileges in schema public grant execute on functions to service_role;
        """)
        assert query("""
            set role fixture_migrator;
            select not rolsuper
              and not pg_has_role(current_user,'supabase_storage_admin','USAGE')
              and not pg_has_role(current_user,'supabase_storage_admin','SET')
              and has_table_privilege('storage.objects','TRIGGER')
            from pg_roles where rolname=current_user;
        """).stdout.strip() == 't'
        old_ddl = query(
            "set role fixture_migrator;create policy fixture_unavailable on storage.objects using (false);",
            check=False)
        assert old_ddl.returncode != 0 and 'must be owner of table objects' in old_ddl.stderr

        # This probe specifically tests the installation boundary between 003 and 004.
        files = sorted(path for path in (ROOT/'supabase/migrations').glob('*.sql')
                       if path.name <= '202611200004_release_safeguards.sql')
        assert len(files) == 11
        for file in files[:-1]:
            query('set role fixture_migrator;\n' + file.read_text())
        assert query("""
            select not has_function_privilege('authenticated','public.begin_account_deletion()','EXECUTE')
              and not has_function_privilege('authenticated','public.confirm_account_deletion(uuid,text,text)','EXECUTE')
              and not has_function_privilege('service_role','public.claim_account_deletion(uuid,text)','EXECUTE')
              and not has_function_privilege('service_role','public.finish_account_deletion(uuid,text,uuid,boolean)','EXECUTE')
              and not has_function_privilege('service_role','public.account_deletion_status(uuid,text)','EXECUTE');
        """).stdout.strip() == 't'
        query('set role fixture_migrator;\n' + files[-1].read_text())
        assert query("""
            select c.relrowsecurity
              and not public.account_deletion_storage_ready()
              and not (select enabled from public.handbook_release_controls)
              and not has_function_privilege('authenticated','public.account_deletion_storage_ready()','EXECUTE')
              and not has_function_privilege('service_role','public.account_deletion_storage_ready()','EXECUTE')
            from pg_class c where c.oid='storage.objects'::regclass;
        """).stdout.strip() == 't'
        enable = "set role fixture_migrator;update public.handbook_release_controls set enabled=true;"
        denied = query(enable, check=False)
        assert denied.returncode != 0 and 'requires verified Storage guards' in denied.stderr
        denied = query(claims(OLD) + 'select public.begin_account_deletion();', check=False)
        assert denied.returncode != 0 and 'Account deletion is disabled' in denied.stderr
        # The hosted-style install preserves Auth rows and existing Storage ownership policies.
        assert query("select count(*) from auth.users;").stdout.strip() == '2'
        assert query(claims(OLD) + 'select owner_id from storage.objects;').stdout.splitlines()[-1] == UID
        assert query(claims(OLD).replace(UID, OTHER) + 'select owner_id from storage.objects;').stdout.splitlines()[-1] == OTHER
        # A policy with the correct name but no live-user predicate is not sufficient.
        storage_owner = 'set role supabase_storage_admin;'
        query(storage_owner + "create policy live_account_required on storage.objects as restrictive for all to authenticated using (true) with check (true);")
        denied = query(enable, check=False)
        assert denied.returncode != 0 and 'requires verified Storage guards' in denied.stderr
        query(storage_owner + 'drop policy live_account_required on storage.objects;' + STORAGE_POLICY)
        assert query('select public.account_deletion_storage_ready();').stdout.strip() == 't'
        assert query(claims(OLD) + 'select owner_id from storage.objects;').stdout.splitlines()[-1] == UID
        # Only the owned fixture object is cleared before an administrative deletion can proceed.
        query(f"delete from storage.objects where owner_id='{UID}';")

        # Two simultaneous independent export challenges compete for one fresh login.
        one=json.loads(query(claims(OLD)+'select public.begin_handbook_export();').stdout.strip().splitlines()[-1])
        two=json.loads(query(claims(OLD)+'select public.begin_handbook_export();').stdout.strip().splitlines()[-1])
        export_sid='00000000-0000-4000-8000-000000000099'
        query(f"insert into auth.sessions(id,user_id) values('{export_sid}','{UID}');")
        first,lines=hold(claims(export_sid)+f"select public.download_handbook_export('{one['challenge_id']}');")
        assert any(line.startswith('{') and json.loads(line).get('complete') for line in lines)
        with ThreadPoolExecutor(1) as pool:
            competitor=pool.submit(query,claims(export_sid)+f"/* UF_EXPORT_PROOF */ select public.download_handbook_export('{two['challenge_id']}');",False)
            wait_lock('UF_EXPORT_PROOF');release(first);first=None
            denied=competitor.result();assert denied.returncode!=0 and 'already authorized an export' in denied.stderr
        query(enable)
        # Loss of the expected policy blocks the new operation even with the flag on.
        query(storage_owner + 'drop policy live_account_required on storage.objects;')
        denied=query(claims(OLD)+'select public.begin_account_deletion();',check=False)
        assert denied.returncode!=0 and 'requires verified Storage guards' in denied.stderr
        query(storage_owner + STORAGE_POLICY)
        op=json.loads(query(claims(OLD)+'select public.begin_account_deletion();').stdout.strip().splitlines()[-1])['operation_id']
        query(f"insert into auth.sessions(id,user_id) values('{NEW}','{UID}');")
        # A real in-flight data write must commit before confirmation can freeze the account.
        first,_=hold(f"insert into public.student_profiles(owner_id,name) values('{UID}','Fixture');")
        with ThreadPoolExecutor(1) as pool:
            confirmer=pool.submit(query,claims(NEW)+f"/* UF_DELETE_CONFIRM */ select public.confirm_account_deletion('{op}','{RECEIPT}','DELETE');")
            wait_lock('UF_DELETE_CONFIRM');release(first);first=None
            assert json.loads(confirmer.result().stdout.strip().splitlines()[-1])['status']=='pending'
        blocked=query(claims(NEW)+f"update public.student_profiles set name='Must not persist' where owner_id='{UID}';",check=False)
        assert blocked.returncode!=0 and 'Account deletion is pending' in blocked.stderr
        assert query('select name from public.student_profiles;').stdout.strip()=='Fixture'
        query(storage_owner + 'drop policy live_account_required on storage.objects;')
        blocked = query(f"set role service_role;select public.claim_account_deletion('{op}','{RECEIPT}');")
        assert json.loads(blocked.stdout.strip()) == {'status':'blocked','reason':'dependency_blocked'}
        assert query('select attempts from public.handbook_account_deletions;').stdout.strip() == '0'
        query(storage_owner + STORAGE_POLICY)
        # Cross-process claim serialization: only one administrative lease escapes.
        first,lines=hold(f"set role service_role;select public.claim_account_deletion('{op}','{RECEIPT}');")
        claim=json.loads(next(line for line in lines if line.startswith('{')))
        with ThreadPoolExecutor(1) as pool:
            competitor=pool.submit(query,f"set role service_role;/* UF_DELETE_CLAIM */ select public.claim_account_deletion('{op}','{RECEIPT}');")
            wait_lock('UF_DELETE_CLAIM');release(first);first=None
            assert json.loads(competitor.result().stdout.strip().splitlines()[-1])['status']=='pending'
        # Models only the database portion of Auth Admin hard-delete, not a live Auth API call.
        query(f"delete from auth.users where id='{UID}';")
        result=query(f"set role service_role;select public.finish_account_deletion('{op}','{RECEIPT}','{claim['lease_id']}');")
        assert json.loads(result.stdout.strip().splitlines()[-1])['status']=='completed'
        assert query('select count(*) from public.student_profiles;').stdout.strip()=='0'
        assert query(f"select owner_id is null and verified_session is null from public.handbook_account_deletions where id='{op}';").stdout.strip()=='t'
        # A residual synthetic row models a stale-JWT read without assuming missing objects prove isolation.
        query(f"insert into storage.objects values('{UID}');")
        assert query(claims(NEW)+'select count(*) from storage.objects;').stdout.splitlines()[-1] == '0'
        assert query(claims(NEW).replace(UID, OTHER)+'select owner_id from storage.objects;').stdout.splitlines()[-1] == OTHER
    finally:
        if first and first.poll() is None:first.terminate();first.communicate(timeout=10)
        if started:run('pg_ctl','-D',str(folder/'data'),'-m','immediate','-w','stop')
        shutil.rmtree(folder)
