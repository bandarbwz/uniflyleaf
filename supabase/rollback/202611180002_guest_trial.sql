-- Disable GUEST_TRIAL_ENABLED first. This rollback intentionally retains the ledger and guest exclusions.
-- Never restore the old guest-permissive student RLS policies while anonymous Auth is enabled.
begin;
revoke execute on function public.guest_trial_status(),public.claim_guest_trial(),public.finish_guest_trial(text,jsonb) from authenticated;
commit;
