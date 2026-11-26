"""Run the pilot migration and seat races through a disposable PostgreSQL 17 socket."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import tempfile
from threading import Barrier
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
BIN = Path("/opt/homebrew/opt/postgresql@17/bin")
FIXTURES = json.loads((Path(__file__).parent / "fixtures/pilot_universities.json").read_text())
CITY, MERANTI = [row["id"] for row in FIXTURES["universities"]]
CITY_ADMIN, MERANTI_ADMIN, CITY_STUDENT, MERANTI_STUDENT, CANDIDATE, OTHER, UNCONFIRMED, GUEST = FIXTURES["users"]
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}


def quote(value):
    return "'" + value.replace("'", "''") + "'"


@pytest.fixture(scope="module")
def cluster():
    if not all((BIN / name).is_file() for name in ("initdb", "pg_ctl", "psql")):
        pytest.skip("Native PostgreSQL 17 tools are required for real pilot concurrency")
    with tempfile.TemporaryDirectory(prefix="uf-pilot-pg-", dir="/private/tmp") as temp:
        path = Path(temp).resolve()
        data = str(path / "data")

        def run(args, **kwargs):
            return subprocess.run([str(BIN / args[0]), *args[1:]], env=ENV, text=True,
                                  capture_output=True, check=True, timeout=20, **kwargs)

        run(["initdb", "-D", data, "-A", "trust", "--no-locale", "-E", "UTF8"])
        try:
            run(["pg_ctl", "-D", data, "-l", str(path / "server.log"), "-o",
                 f"-k {path} -p 55447 -c listen_addresses=''", "-w", "start"])
            command = [str(BIN / "psql"), "-X", "-qAt", "-v", "ON_ERROR_STOP=1",
                       "-h", str(path), "-p", "55447", "-d", "postgres"]

            def query(sql, *, check=True):
                result = subprocess.run(command + ["-c", sql], text=True, env=ENV,
                                        capture_output=True, timeout=12)
                if check:
                    assert result.returncode == 0, result.stderr
                    return result.stdout.strip()
                return result

            assert query("select inet_server_addr() is null, current_setting('data_directory')") == f"t|{data}"
            query("""
                create role anon;
                create role authenticated;
                create role service_role bypassrls;
                create role fixture_migrator nosuperuser;
                create role supabase_auth_admin nologin;
                grant create on database postgres to fixture_migrator;
                grant create on schema public to fixture_migrator;
                create schema auth;
                create table auth.users(id uuid primary key, email text not null,
                    email_confirmed_at timestamptz, is_anonymous boolean not null default false);
                create function auth.uid() returns uuid language sql stable as $$
                    select nullif(current_setting('request.jwt.claim.sub', true),'')::uuid
                $$;
                create function auth.jwt() returns jsonb language sql stable as $$
                    select coalesce(nullif(current_setting('request.jwt.claims', true),''),'{}')::jsonb
                $$;
                alter table auth.users owner to supabase_auth_admin;
                grant usage on schema auth to authenticated, fixture_migrator, supabase_auth_admin;
                grant select,references on auth.users to fixture_migrator;
                set role fixture_migrator;
                alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
                alter default privileges in schema public grant execute on functions to anon, authenticated, service_role;
            """)
            # Transactions in the actual migration are executed as a single migration.
            migration = ROOT / "supabase/migrations/202611220101_pilot_universities_memberships.sql"
            query('set role fixture_migrator;\n' + migration.read_text())
            yield query, command
        finally:
            if (path / "data/postmaster.pid").exists():
                run(["pg_ctl", "-D", data, "-w", "-m", "immediate", "stop"])


def as_user(user, sql):
    claims = json.dumps({"is_anonymous": user.get("anonymous", False), "email": user["email"]})
    return ("set role authenticated; set request.jwt.claim.sub=" + quote(user["id"])
            + "; set request.jwt.claims=" + quote(claims) + "; " + sql)


@pytest.fixture
def db(cluster):
    query, _ = cluster
    query("""
        truncate public.pilot_memberships, public.pilot_invitations,
          public.pilot_entitlements, public.pilot_universities, auth.users;
    """)
    query('update pilot_private.platform_student_capacity set rollout_student_cap=10')
    for tenant in FIXTURES["universities"]:
        query(f"insert into public.pilot_universities(id,slug,display_name) values "
              f"('{tenant['id']}',{quote(tenant['slug'])},{quote(tenant['display_name'])}); "
              f"insert into public.pilot_entitlements(university_id) values ('{tenant['id']}')")
    for user in FIXTURES["users"]:
        confirmed = "now()" if user.get("confirmed", True) else "null"
        anonymous = "true" if user.get("anonymous") else "false"
        query(f"insert into auth.users values ('{user['id']}',{quote(user['email'])},{confirmed},{anonymous})")
        if "tenant" in user:
            tenant = FIXTURES["universities"][user["tenant"]]["id"]
            query(f"insert into public.pilot_memberships(university_id,user_id,role) "
                  f"values ('{tenant}','{user['id']}','{user['role']}')")
    return query


def rpc(db, identity, name, *args):
    statement = f"select public.pilot_{name}({','.join(map(quote, args))})"
    return json.loads(db(as_user(identity, statement)))


def invite(db, user=CANDIDATE, *, tenant=CITY, admin=CITY_ADMIN):
    return rpc(db, admin, "invite_student", tenant, user["email"])


def accept(db, invitation, user=CANDIDATE, tenant=CITY):
    return rpc(db, user, "accept_invitation", tenant, invitation["token"])


def test_universities_begin_at_ten_and_admins_are_separate(db):
    assert db("select count(*) from public.pilot_universities") == "2"
    capacity = rpc(db, CITY_ADMIN, "seat_capacity", CITY)
    assert capacity == {
        "absolute_student_cap": 100, "platform_rollout_seat_cap": 10, "rollout_seat_cap": 10, "active_students": 2,
        "reserved_student_invites": 0, "available_student_seats": 7,
        "admin_seat_cap": 2, "active_admins": 1, "reserved_admin_invites": 0,
    }
    admin_invite = json.loads(db(
        f"select pilot_private.issue_invitation('{CITY}','{CANDIDATE['email']}','university_admin',true)"
    ))
    assert "token" in admin_invite
    assert accept(db, admin_invite)["role"] == "university_admin"
    assert rpc(db, CITY_ADMIN, "seat_capacity", CITY)["available_student_seats"] == 7
    result = db(f"select pilot_private.issue_invitation('{CITY}','{OTHER['email']}','university_admin',true)")
    assert json.loads(result) == {"error": "seat_limit"}


def test_invitation_is_hashed_verified_single_use(db):
    issued = rpc(db, CITY_ADMIN, "invite_student", CITY, " Candidate@EXAMPLE.INVALID ")
    token = issued["token"]
    assert len(token) == 64
    assert db(f"select token_hash=sha256(convert_to('{token}','UTF8')) "
              f"from public.pilot_invitations where id='{issued['invitation_id']}'") == "t"
    assert accept(db, issued, OTHER) == {"error": "invitation_unavailable"}
    forged_email = {**OTHER, "email": CANDIDATE["email"]}
    assert accept(db, issued, forged_email) == {"error": "invitation_unavailable"}
    assert accept(db, issued, tenant=MERANTI) == {"error": "invitation_unavailable"}
    assert accept(db, issued) == {"university_id": CITY, "role": "student"}
    assert accept(db, issued) == {"error": "invitation_unavailable"}
    assert db(f"select accepted_by from public.pilot_invitations where id='{issued['invitation_id']}'") == CANDIDATE["id"]


def test_unconfirmed_revoked_and_expired_invitations(db):
    waiting = invite(db, UNCONFIRMED)
    assert accept(db, waiting, UNCONFIRMED) == {"error": "invitation_unavailable"}
    revoked = invite(db)
    assert rpc(db, CITY_ADMIN, "revoke_invitation", CITY, revoked["invitation_id"]) == {"status": "revoked"}
    assert accept(db, revoked) == {"error": "invitation_unavailable"}
    expired = invite(db)
    db(f"update public.pilot_invitations set created_at=now()-interval '2 days', "
       f"expires_at=now()-interval '1 day' where id='{expired['invitation_id']}'")
    assert accept(db, expired) == {"error": "invitation_unavailable"}
    assert "token" in invite(db)


@pytest.mark.parametrize("platform_cap,reservations", [(10, 7), (25, 8)])
def test_reservations_count_towards_rollout_and_revocation_frees_seat(db, platform_cap, reservations):
    db(f"update pilot_private.platform_student_capacity set rollout_student_cap={platform_cap}")
    for index in range(reservations):
        assert "token" in invite(db, {"email": f"invite-{index}@example.invalid"})
    assert invite(db) == {"error": "seat_limit"}
    before = rpc(db, CITY_ADMIN, "seat_capacity", CITY)
    assert before["reserved_student_invites"] == reservations and before["available_student_seats"] == 0
    other_capacity = rpc(db, MERANTI_ADMIN, "seat_capacity", MERANTI)
    assert other_capacity["available_student_seats"] == (0 if platform_cap == 10 else 9)
    assert rpc(db, CITY_ADMIN, "revoke_student", CITY, CITY_STUDENT["id"]) == {"status": "revoked"}
    assert db(as_user(CITY_STUDENT, "select count(*) from public.pilot_universities")) == "0"
    assert "token" in invite(db)


def test_global_cap_and_student_101_across_two_universities(db):
    db(f"update public.pilot_entitlements set rollout_seat_cap=100;"
       "update pilot_private.platform_student_capacity set rollout_student_cap=100;"
       "insert into auth.users select gen_random_uuid(), 'student-' || n || '@example.invalid', now(), false "
       "from generate_series(1,96) n;"
       f"insert into public.pilot_memberships(university_id,user_id,role) "
       f"select '{CITY}',id,'student' from auth.users where email like 'student-%';")
    assert db("select count(*) from public.pilot_memberships where role='student'") == "99"
    final = invite(db, tenant=MERANTI, admin=MERANTI_ADMIN)
    assert invite(db, OTHER) == {"error": "seat_limit"}
    assert accept(db, final, tenant=MERANTI) == {"university_id": MERANTI, "role": "student"}
    assert db("select count(*) from public.pilot_memberships where role='student'") == "100"
    assert invite(db, OTHER, tenant=MERANTI, admin=MERANTI_ADMIN) == {"error": "seat_limit"}
    assert rpc(db, MERANTI_ADMIN, "seat_capacity", MERANTI)["available_student_seats"] == 0
    rejected = db("update public.pilot_entitlements set rollout_seat_cap=101", check=False)
    assert rejected.returncode and "check constraint" in rejected.stderr
    rejected = db("update pilot_private.platform_student_capacity set rollout_student_cap=101", check=False)
    assert rejected.returncode and "check constraint" in rejected.stderr


def test_two_distinct_valid_acceptances_compete_for_final_seat(db, cluster):
    first, second = invite(db), invite(db, OTHER)
    db(f"update public.pilot_entitlements set rollout_seat_cap=3 where university_id='{CITY}'")
    _, command = cluster
    # Hold the exact shared lock both transactions must acquire. Verify both
    # are waiting before releasing it to exercise real PostgreSQL overlap.
    with subprocess.Popen(command + ["-f", "-"], env=ENV, text=True, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as holder:
        holder.stdin.write("begin; select singleton from pilot_private.platform_student_capacity for update; "
                           "select 'LOCKED';\n")
        holder.stdin.flush()
        assert any(line.strip() == "LOCKED" for line in holder.stdout)
        barrier = Barrier(2)

        def attempt(pair):
            identity, invitation = pair
            barrier.wait(timeout=5)
            sql = ("set application_name='pilot-test-competitor'; "
                   + as_user(identity, f"select public.pilot_accept_invitation('{CITY}','{invitation['token']}')"))
            return json.loads(db(sql))

        with ThreadPoolExecutor(max_workers=2) as pool:
            tasks = [pool.submit(attempt, pair) for pair in [(CANDIDATE, first), (OTHER, second)]]
            deadline = time.monotonic() + 3
            try:
                while time.monotonic() < deadline:
                    if db("select count(*) from pg_stat_activity where application_name='pilot-test-competitor' "
                          "and wait_event_type='Lock'") == "2":
                        break
                    time.sleep(0.03)
                else:
                    pytest.fail("Both acceptance transactions did not contend on the live lock")
            finally:
                _, err = holder.communicate("commit;\n", timeout=5)
                assert holder.returncode == 0, err
            results = [task.result(timeout=8) for task in tasks]
    assert {"error": "seat_limit"} in results
    assert {"university_id": CITY, "role": "student"} in results
    assert rpc(db, CITY_ADMIN, "seat_capacity", CITY)["active_students"] == 3
    assert db("select count(*) from public.pilot_invitations where accepted_at is not null") == "1"


def test_stale_repeatable_read_cannot_overbook_from_an_old_snapshot(db, cluster):
    _, command = cluster
    final = invite(db)
    db(f"update public.pilot_entitlements set rollout_seat_cap=3 where university_id='{CITY}'")
    with subprocess.Popen(command + ["-v", "VERBOSITY=verbose", "-f", "-"], env=ENV,
                          text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as stale:
        stale.stdin.write("begin isolation level repeatable read; "
                          "select count(*) from public.pilot_memberships; select 'SNAPSHOT';\n")
        stale.stdin.flush()
        assert any(line.strip() == "SNAPSHOT" for line in stale.stdout)
        assert accept(db, final)["role"] == "student"
        _, error = stale.communicate(
            as_user(CITY_ADMIN, f"select public.pilot_invite_student('{CITY}','{OTHER['email']}');")
            + "\ncommit;\n", timeout=5,
        )
        assert stale.returncode != 0 and "40001" in error
    assert db("select count(*) from public.pilot_invitations") == "1"


@pytest.mark.parametrize("identity,allowed,other", [(CITY_STUDENT, CITY, MERANTI), (MERANTI_STUDENT, MERANTI, CITY)])
def test_students_can_read_only_their_active_tenant(db, identity, allowed, other):
    assert db(as_user(identity, "select id from public.pilot_universities")) == allowed
    assert db(as_user(identity, f"select count(*) from public.pilot_memberships where university_id='{other}'")) == "0"
    assert rpc(db, identity, "seat_capacity", other) == {"error": "forbidden"}
    assert invite(db, tenant=allowed, admin=identity) == {"error": "forbidden"}


def test_cross_tenant_admin_and_guest_are_denied(db):
    assert invite(db, tenant=MERANTI) == {"error": "forbidden"}
    assert rpc(db, CITY_ADMIN, "revoke_student", MERANTI, MERANTI_STUDENT["id"]) == {"error": "forbidden"}
    foreign_invite = invite(db, tenant=MERANTI, admin=MERANTI_ADMIN)
    assert rpc(db, CITY_ADMIN, "revoke_invitation", MERANTI, foreign_invite["invitation_id"]) == {"error": "forbidden"}
    assert rpc(db, CITY_ADMIN, "revoke_invitation", CITY, foreign_invite["invitation_id"]) == {"error": "invitation_unavailable"}
    assert db(as_user(GUEST, "select count(*) from public.pilot_memberships")) == "0"
    assert accept(db, foreign_invite, GUEST, MERANTI) == {"error": "forbidden"}


def test_expiration_and_suspension_remove_membership_access(db):
    db(f"update public.pilot_memberships set activated_at=now()-interval '2 days', "
       f"expires_at=now()-interval '1 day' where user_id='{CITY_STUDENT['id']}';")
    assert db(as_user(CITY_STUDENT, "select count(*) from public.pilot_memberships")) == "0"
    db(f"update public.pilot_universities set status='suspended' where id='{CITY}'")
    assert db(as_user(CITY_ADMIN, "select count(*) from public.pilot_universities")) == "0"
    assert invite(db) == {"error": "forbidden"}


@pytest.mark.parametrize("sql", [
    "set role anon; select * from public.pilot_universities",
    "set role service_role; select * from public.pilot_invitations",
    as_user(CITY_ADMIN, "select * from public.pilot_invitations"),
    as_user(CITY_ADMIN, "update public.pilot_entitlements set rollout_seat_cap=100"),
    as_user(CITY_ADMIN, "update pilot_private.platform_student_capacity set rollout_student_cap=100"),
    as_user(CITY_ADMIN, "update public.pilot_memberships set role='university_admin'"),
    as_user(CITY_ADMIN, f"select pilot_private.issue_invitation('{CITY}','x@example.invalid','university_admin',true)"),
    f"set role anon; select public.pilot_accept_invitation('{CITY}','invalid')",
])
def test_direct_grants_deny_private_or_privileged_operations(db, sql):
    result = db(sql, check=False)
    assert result.returncode and "permission denied" in result.stderr
