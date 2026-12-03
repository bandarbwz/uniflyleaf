-- LOCAL ONLY. Apply after 202611200003; activation remains OFF. No jobs or retention policy.
begin;
create table public.handbook_release_controls (
 name text primary key check(name='account_deletion'), enabled boolean not null default false
);
insert into public.handbook_release_controls(name) values('account_deletion');
alter table public.handbook_release_controls enable row level security;
revoke all on public.handbook_release_controls from public,anon,authenticated;

create function public.guard_deletion_storage_activation() returns trigger
language plpgsql security definer set search_path='' as $$begin
 if NEW.enabled and not public.account_deletion_storage_ready() then
  raise sqlstate 'PT503' using message='Account deletion requires verified Storage guards';
 end if;
 return NEW;
end; $$;
create trigger deletion_storage_activation before insert or update on public.handbook_release_controls
 for each row execute function public.guard_deletion_storage_activation();

create function public.require_account_deletion_enabled() returns void
language plpgsql security definer set search_path='' as $$
declare active boolean;
begin
 -- Hold the control row until the transaction ends: shutdown and new authorization serialize.
 select enabled into active from public.handbook_release_controls where name='account_deletion' for share;
 if active is distinct from true then raise sqlstate 'PT503' using message='Account deletion is disabled'; end if;
end; $$;
create function public.guard_deletion_activation() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if TG_OP='UPDATE' and (OLD.status<>'verifying' or NEW.status<>'pending') then return NEW; end if;
 perform public.require_account_deletion_enabled();
 if not public.account_deletion_storage_ready() then
  raise sqlstate 'PT503' using message='Account deletion requires verified Storage guards';
 end if;
 return NEW;
end; $$;
create trigger deletion_activation before insert or update on public.handbook_account_deletions
 for each row execute function public.guard_deletion_activation();

-- A database shutdown also stops new administrative execution leases. Status remains read-only.
alter function public.claim_account_deletion(uuid,text) rename to claim_account_deletion_before_activation;
create function public.claim_account_deletion(operation_id uuid,receipt text) returns jsonb
language plpgsql security definer set search_path='' as $$begin
 perform public.require_account_deletion_enabled();
 return public.claim_account_deletion_before_activation(operation_id,receipt);
end; $$;

-- One fresh signed Auth session authorizes one export, not several independent tickets.
-- Ticket pruning cannot reopen a usable proof: pruning is later than the five-minute window.
create table public.handbook_export_auth_uses (
 session_id uuid primary key,
 owner_id uuid not null references auth.users(id) on delete cascade,
 ticket_id uuid not null unique references public.handbook_export_tickets(id) on delete cascade
);
alter table public.handbook_export_auth_uses enable row level security;
revoke all on public.handbook_export_auth_uses from public,anon,authenticated;
alter function public.authorize_handbook_export(uuid) rename to authorize_handbook_export_before_single_use;
create function public.authorize_handbook_export(challenge_id uuid) returns public.handbook_export_tickets
language plpgsql security definer set search_path='' as $$
declare ticket public.handbook_export_tickets; sid uuid;
begin
 ticket:=public.authorize_handbook_export_before_single_use(challenge_id);
 sid:=nullif(auth.jwt()->>'session_id','')::uuid;
 begin
  insert into public.handbook_export_auth_uses(session_id,owner_id,ticket_id) values(sid,ticket.owner_id,ticket.id);
 exception when unique_violation then
  raise sqlstate 'PT409' using message='Fresh authentication has already authorized an export; sign in again for another export';
 end;
 return ticket;
end; $$;

-- Non-destructive operator inspection only. No receipt renewal, cancellation, unfreeze,
-- Auth deletion or completion update. Owner authorization/runbook is still required.
create function public.inspect_account_deletion(operation_id uuid) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare op public.handbook_account_deletions; storage_count bigint; counts jsonb;
begin
 select * into op from public.handbook_account_deletions where id=operation_id;
 if not found then raise sqlstate 'PT404' using message='Operation unavailable'; end if;
 if op.owner_id is not null and to_regclass('storage.objects') is not null then
  execute 'select count(*) from storage.objects o where coalesce(nullif(to_jsonb(o)->>''owner_id'',''''),to_jsonb(o)->>''owner'')=$1' into storage_count using op.owner_id::text;
 end if;
 select jsonb_build_object(
 'chats',(select count(*) from public.handbook_chats where owner_id=op.owner_id),
 'profiles',(select count(*) from public.student_profiles where owner_id=op.owner_id),
 'submissions',(select count(*) from public.university_submissions where owner_id=op.owner_id),
 'usage',(select count(*) from public.handbook_daily_usage where student=op.owner_id),
 'guest_trials',(select count(*) from public.handbook_guest_trials where owner_id=op.owner_id),
 'export_tickets',(select count(*) from public.handbook_export_tickets where owner_id=op.owner_id),
 'export_sessions',(select count(*) from public.handbook_multipart_exports where owner_id=op.owner_id),
 'export_auth_uses',(select count(*) from public.handbook_export_auth_uses where owner_id=op.owner_id)) into counts;
 return jsonb_build_object('status',op.status,'receipt_expired',op.expires_at<=statement_timestamp(),
 'lease_active',coalesce(op.lease_until>statement_timestamp(),false),
 'identity_match_available',op.owner_id is not null,
 'auth_present',case when op.owner_id is null then null else exists(select 1 from auth.users where id=op.owner_id) end,
 'owned_rows',counts,'storage_objects',storage_count,'requires_operator_review',true);
end; $$;
revoke all on function public.require_account_deletion_enabled(),public.guard_deletion_activation(),public.guard_deletion_storage_activation(),public.claim_account_deletion_before_activation(uuid,text),public.claim_account_deletion(uuid,text),public.authorize_handbook_export_before_single_use(uuid),public.authorize_handbook_export(uuid),public.inspect_account_deletion(uuid) from public,anon,authenticated;
do $$begin if exists(select 1 from pg_roles where rolname='service_role') then
 revoke all on public.handbook_release_controls,public.handbook_export_auth_uses from service_role;
 revoke all on function public.require_account_deletion_enabled(),public.guard_deletion_activation(),public.guard_deletion_storage_activation(),public.claim_account_deletion_before_activation(uuid,text),public.authorize_handbook_export_before_single_use(uuid),public.authorize_handbook_export(uuid) from service_role;
 grant execute on function public.claim_account_deletion(uuid,text),public.finish_account_deletion(uuid,text,uuid,boolean),public.account_deletion_status(uuid,text),public.inspect_account_deletion(uuid) to service_role;
end if;end $$;
grant execute on function public.begin_account_deletion(),public.confirm_account_deletion(uuid,text,text) to authenticated;
notify pgrst,'reload schema';
commit;
