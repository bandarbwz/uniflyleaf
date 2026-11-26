"""Optional native concurrency test: NEW disposable cluster, never a configured database."""
from pathlib import Path
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor

import pytest

ROOT = Path(__file__).resolve().parents[2]
BIN = Path('/opt/homebrew/opt/postgresql@17/bin')


def test_native_retention_claim_and_cleanup_locks():
    if not all((BIN / name).is_file() for name in ('initdb', 'pg_ctl', 'psql')):
        pytest.skip('Native PostgreSQL 17 tools not installed; no installation attempted')
    # A fresh tmp cluster contains fixture identities only, never restored production data.
    directory = Path(tempfile.mkdtemp(prefix='uf-retention-fixture-', dir='/private/tmp'))
    started = False
    env = {'PATH': '/usr/bin:/bin', 'LANG': 'C', 'LC_ALL': 'C'}
    def run(name, *args):
        return subprocess.run([str(BIN/name), *args], env=env, text=True,
                              capture_output=True, check=True, timeout=30)
    def command(sql):
        return [str(BIN/'psql'), '-X', '-qAt', '-v', 'ON_ERROR_STOP=1',
                '-h', str(directory), '-p', '55439', '-d', 'postgres', '-c', sql]
    def query(sql, check=True):
        return subprocess.run(command(sql), env=env, text=True, capture_output=True,
                              check=check, timeout=20)
    uid = '00000000-0000-4000-8000-000000000002'
    recent = '00000000-0000-4000-8000-000000000003'
    legacy = '00000000-0000-4000-8000-000000000004'
    student = '00000000-0000-4000-8000-000000000005'
    chat = '00000000-0000-4000-8000-000000000006'
    request = '10000000-0000-4000-8000-000000000001'
    other = '10000000-0000-4000-8000-000000000002'
    as_guest = ("set role authenticated;select set_config('request.jwt.claim.sub','"+uid+"',false);"
                "select set_config('request.jwt.claims','{\"is_anonymous\":true}',false);")
    first = None
    try:
        run('initdb', '-D', str(directory/'data'), '-A', 'trust', '--no-locale')
        # Unix socket in the private temp directory; no TCP listener or remote credentials.
        run('pg_ctl', '-D', str(directory/'data'), '-l', str(directory/'server.log'),
            '-o', f"-k {directory} -p 55439 -c listen_addresses=''", '-w', 'start')
        started = True
        socket_and_directory = query(
            "select (inet_server_addr() is null)::text || '|' || current_setting('data_directory');"
        ).stdout.strip()
        assert socket_and_directory == f'true|{directory / "data"}'
        query("create role anon;create role authenticated;create schema auth;"
              "create table auth.users(id uuid primary key,email text,email_confirmed_at timestamptz);create table auth.identities(user_id uuid,provider text);"
              "create function auth.uid() returns uuid language sql stable as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;"
              "create function auth.jwt() returns jsonb language sql stable as $$select coalesce(nullif(current_setting('request.jwt.claims',true),''),'{}')::jsonb$$;"
              "grant usage on schema public,auth to anon,authenticated;"
              "grant execute on function auth.uid(),auth.jwt() to anon,authenticated;"
              f"insert into auth.users values('{uid}');")
        for path in sorted((ROOT/'supabase/migrations').glob('*.sql')):
            query(path.read_text())
        # Exercise the same operator SQL against the isolated socket and all eleven migrations.
        rehearsal = ROOT/'scripts/staging/rehearse-guest-cleanup.sql'
        def rehearse(identity, alternate_socket=False):
            args = command('')[:-2]
            if alternate_socket:
                args[args.index('-h')+1] = str(Path('/tmp')/directory.name)
            return subprocess.run(
                args + ['-v', f'fixture_id={identity}', '-f', str(rehearsal)],
                env=env, capture_output=True, text=True, timeout=20,
            )

        query("alter table auth.users add column is_anonymous boolean not null default false")
        wrong_target = rehearse(uid, alternate_socket=True)
        assert wrong_target.returncode and 'Rehearsal target rejected' in wrong_target.stderr
        refused = rehearse(uid)
        assert refused.returncode and 'anonymous fixture identity required' in refused.stderr
        query(f"update auth.users set is_anonymous=true where id='{uid}'")
        query(f"insert into auth.users(id) values('{student}');"
              f"insert into public.handbook_chats(id,owner_id,title) values('{chat}','{student}','synthetic student history');"
              "insert into public.handbook_guest_daily(day,used) values(date '2000-01-01',7)")
        query("""create function public.fixture_cleanup_failure() returns trigger language plpgsql as $$
                 begin raise exception 'synthetic post-update failure'; end $$;
                 create trigger fixture_failure after update on public.handbook_guest_trials
                 for each row when (new.content_deleted_at is not null)
                 execute function public.fixture_cleanup_failure()""")
        interrupted = rehearse(uid)
        assert interrupted.returncode and 'synthetic post-update failure' in interrupted.stderr
        assert query('select count(*) from public.handbook_guest_trials').stdout.strip() == '0'
        query('drop trigger fixture_failure on public.handbook_guest_trials')
        passed = rehearse(uid)
        assert passed.returncode == 0, passed.stderr
        assert 'passed and rolled back' in passed.stdout
        assert query('select count(*) from public.handbook_guest_trials').stdout.strip() == '0'
        assert query(f"select title from public.handbook_chats where id='{chat}'").stdout.strip() == 'synthetic student history'
        assert query("select used from public.handbook_guest_daily where day=date '2000-01-01'").stdout.strip() == '7'
        query(f"insert into auth.users(id,is_anonymous) values('{other}',true)")
        query(f"insert into public.handbook_guest_trials(owner_id,completed,completed_at,question) "
              f"values('{other}',true,now()-interval '40 days','synthetic outside allowlist')")
        refused = rehearse(uid)
        assert refused.returncode and 'requires an empty guest table' in refused.stderr
        assert query(f"select count(*) from public.handbook_guest_trials where owner_id='{other}' "
                     "and question is not null and content_deleted_at is null").stdout.strip() == '1'
        # Remove only this disposable local sentinel before the existing race tests.
        query(f"delete from public.handbook_guest_trials where owner_id='{other}'")
        # Hold a successful claim's row lock while another connection competes.
        sql = f"begin;{as_guest}select public.claim_guest_trial('{request}');select 'LOCKED';select pg_sleep(1);commit;"
        first = subprocess.Popen(command(sql), env=env, text=True,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        for line in first.stdout:
            if line.strip() == 'LOCKED':
                break
        else:
            pytest.fail('Fixture claim did not acquire its row lock')
        second = query(as_guest+f"select public.claim_guest_trial('{other}');", check=False)
        first.communicate(timeout=10)
        assert first.returncode == 0
        assert second.returncode != 0 and 'already in progress' in second.stderr
        query(as_guest+f"select public.finish_guest_trial('fixture','{{\"status\":\"answered\",\"text\":\"fixture\"}}'::jsonb,'{request}');")
        query(f"""
            insert into auth.users(id) values ('{recent}'), ('{legacy}');
            insert into public.handbook_guest_trials(owner_id,question,answer,completed,completed_at) values
              ('{recent}','synthetic recent question','{{"status":"answered","text":"recent"}}',true,now()-interval '719 hours'),
              ('{legacy}','synthetic legacy question','{{"status":"answered","text":"legacy"}}',true,null);
            do $$ begin
              update public.handbook_guest_trials
                set completed_at=statement_timestamp()-interval '720 hours'+interval '1 microsecond'
                where owner_id='{uid}';
              perform set_config('request.jwt.claim.sub','{uid}',true);
              perform set_config('request.jwt.claims','{{"is_anonymous":true}}',true);
              if public.guest_trial_status()->'turn' = 'null'::jsonb
                or public.cleanup_guest_content(true,100)->>'batch_count' <> '0' then
                raise exception 'Content changed before the retention boundary';
              end if;
              update public.handbook_guest_trials set completed_at=statement_timestamp()-interval '720 hours'
                where owner_id='{uid}';
              if public.guest_trial_status()->'turn' <> 'null'::jsonb
                or public.guest_trial_status()->>'used' <> '1'
                or public.cleanup_guest_content(true,100)->>'batch_count' <> '1' then
                raise exception 'Exact retention boundary or consumed state is incorrect';
              end if;
            end $$;
        """)
        denied = query(as_guest + "select public.cleanup_guest_content(false,1);", check=False)
        assert denied.returncode != 0 and 'permission denied' in denied.stderr
        transaction = query(
            "begin; select public.cleanup_guest_content(false,1)->>'batch_count'; select 1/0; commit;",
            check=False,
        )
        assert transaction.returncode != 0 and 'division by zero' in transaction.stderr
        assert transaction.stdout.strip() == '1'
        assert query("select public.cleanup_guest_content(true,100)->>'batch_count';").stdout.strip() == '1'
        # Separate sessions can run maintenance simultaneously; exactly one removes content.
        with ThreadPoolExecutor(2) as pool:
            counts = list(pool.map(lambda _: query("select public.cleanup_guest_content(false,1)->>'batch_count';").stdout.strip(), range(2)))
        assert sorted(counts) == ['0', '1']
        assert query(f"select completed and question is null and answer is null and content_deleted_at is not null from public.handbook_guest_trials where owner_id='{uid}';").stdout.strip() == 't'
        assert query(f"select count(*) from public.handbook_guest_trials where owner_id in ('{recent}','{legacy}') and answer is not null and content_deleted_at is null;").stdout.strip() == '2'
        assert query(f"select title from public.handbook_chats where id='{chat}';").stdout.strip() == 'synthetic student history'
        assert query("select public.cleanup_guest_content(false,100)->>'batch_count';").stdout.strip() == '0'
        assert query("select used from public.handbook_guest_daily where day=(now() at time zone 'Asia/Kuala_Lumpur')::date;").stdout.strip() == '1'
        rejected = query(as_guest+f"select public.claim_guest_trial('{other}');", check=False)
        assert rejected.returncode != 0 and 'consumed' in rejected.stderr
    finally:
        if first and first.poll() is None:
            first.terminate()
            first.communicate(timeout=10)
        if started:
            # Stop only the fresh fixture cluster, not any pre-existing local server.
            run('pg_ctl', '-D', str(directory/'data'), '-m', 'immediate', '-w', 'stop')
        shutil.rmtree(directory)
