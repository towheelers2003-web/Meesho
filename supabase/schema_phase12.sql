-- Phase 12 security hardening (already applied to the real project as migration "phase12_security_hardening").
-- Idempotent. Pins search_path on our functions and removes public execute on a Supabase helper function.
do $$
declare r record;
begin
  for r in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid=p.pronamespace
           where n.nspname='public' and p.proname in ('prevent_sku_change','next_product_sku','apply_stock_movement') loop
    execute format('alter function %s set search_path = public, pg_temp', r.sig);
  end loop;
  for r in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid=p.pronamespace
           where n.nspname='public' and p.proname='rls_auto_enable' loop
    execute format('revoke execute on function %s from public, anon, authenticated', r.sig);
  end loop;
end $$;
