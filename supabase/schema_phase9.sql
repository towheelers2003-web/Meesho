-- Phase 9: returns, RTO, settlements, audit. Safe to run more than once. Nothing is deleted.

-- 1. A separate bucket for returned stock that has not been inspected yet.
alter table product_variants add column if not exists returned_hold int not null default 0 check (returned_hold >= 0);
alter table stock_movements add column if not exists d_hold int not null default 0;
alter table stock_movements add column if not exists hold_after int not null default 0;

alter table stock_movements drop constraint if exists stock_movements_kind_check;
alter table stock_movements add constraint stock_movements_kind_check check (kind in (
  'opening','add','remove','adjust','reserve','release','ship','damage','restore_damaged','write_off_damaged',
  'return_restock','return_receive','return_good','return_damaged','return_lost'));

drop function if exists apply_stock_movement(uuid, text, int, int, int, text, text, text);
create or replace function apply_stock_movement(
  p_variant uuid, p_kind text, p_d_avail int, p_d_res int, p_d_dmg int,
  p_reason text, p_source text, p_ref text default null, p_d_hold int default 0)
returns jsonb language plpgsql security invoker as $$
declare v product_variants%rowtype;
begin
  select * into v from product_variants where id = p_variant for update;
  if not found then
    raise exception 'Variant not found' using errcode = 'P0002';
  end if;
  if p_ref is not null and exists (
      select 1 from stock_movements
      where user_id = v.user_id and source = p_source and ref = p_ref and kind = p_kind and variant_id = p_variant) then
    return jsonb_build_object('duplicate', true, 'sku', v.sku, 'available', v.stock,
                              'reserved', v.reserved, 'damaged', v.damaged, 'hold', v.returned_hold);
  end if;
  if v.stock + p_d_avail < 0 then
    raise exception 'Not enough available stock for % (have %, need %)', v.sku, v.stock, -p_d_avail using errcode = 'P0001';
  end if;
  if v.reserved + p_d_res < 0 then
    raise exception 'Not enough reserved stock for % (have %, need %)', v.sku, v.reserved, -p_d_res using errcode = 'P0001';
  end if;
  if v.damaged + p_d_dmg < 0 then
    raise exception 'Not enough damaged stock for % (have %, need %)', v.sku, v.damaged, -p_d_dmg using errcode = 'P0001';
  end if;
  if v.returned_hold + p_d_hold < 0 then
    raise exception 'Not enough returned stock waiting for inspection for % (have %, need %)', v.sku, v.returned_hold, -p_d_hold using errcode = 'P0001';
  end if;
  update product_variants
     set stock = stock + p_d_avail, reserved = reserved + p_d_res, damaged = damaged + p_d_dmg,
         returned_hold = returned_hold + p_d_hold
   where id = p_variant;
  insert into stock_movements (user_id, variant_id, product_id, sku, kind, d_available, d_reserved, d_damaged, d_hold,
      available_after, reserved_after, damaged_after, hold_after, reason, source, ref)
  values (v.user_id, v.id, v.product_id, v.sku, p_kind, p_d_avail, p_d_res, p_d_dmg, p_d_hold,
      v.stock + p_d_avail, v.reserved + p_d_res, v.damaged + p_d_dmg, v.returned_hold + p_d_hold, p_reason, p_source, p_ref);
  return jsonb_build_object('duplicate', false, 'sku', v.sku, 'available', v.stock + p_d_avail,
                            'reserved', v.reserved + p_d_res, 'damaged', v.damaged + p_d_dmg,
                            'hold', v.returned_hold + p_d_hold);
end $$;

-- 2. Returns and RTO
create table if not exists returns (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  order_id uuid references orders(id) on delete set null,
  order_ref text not null,
  sku text not null,
  variant_id uuid references product_variants(id) on delete set null,
  product_id uuid references products(id) on delete set null,
  category text,
  qty int not null check (qty > 0),
  kind text not null check (kind in ('return','rto')),
  reason text,
  status text not null default 'open' check (status in ('open','received','inspected','cancelled')),
  good_qty int not null default 0 check (good_qty >= 0),
  damaged_qty int not null default 0 check (damaged_qty >= 0),
  lost_qty int not null default 0 check (lost_qty >= 0),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, order_ref, sku, kind)
);

create table if not exists return_events (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  return_id uuid not null references returns(id) on delete cascade,
  event text not null,
  detail jsonb,
  created_at timestamptz not null default now()
);

-- 3. Settlements (money). Values come only from the seller's statement file or from the seller typing them.
create table if not exists settlement_imports (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  file_name text,
  row_count int not null default 0,
  new_count int not null default 0,
  skipped_count int not null default 0,
  issues jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now()
);

create table if not exists settlements (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  row_key text not null,
  order_ref text,
  sku text,
  settlement_date date,
  gross_sale numeric,
  deductions numeric,
  refund numeric,
  net_amount numeric not null,
  net_source text not null check (net_source in ('file','computed','typed')),
  payment_ref text,
  source text not null check (source in ('statement_import','manual')),
  import_id uuid references settlement_imports(id) on delete set null,
  created_at timestamptz not null default now(),
  unique (user_id, row_key)
);

create table if not exists settlement_import_settings (
  user_id uuid primary key default auth.uid() references auth.users(id) on delete cascade,
  mapping jsonb not null default '{}'::jsonb,
  date_order text not null default 'dmy' check (date_order in ('dmy','mdy')),
  updated_at timestamptz not null default now()
);

-- 4. Money audit trail: the app can add lines and read them, never change or delete them.
create table if not exists finance_audit (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  event text not null,
  ref text,
  detail jsonb,
  created_at timestamptz not null default now()
);

create index if not exists returns_status on returns (user_id, status);
create index if not exists settlements_date on settlements (user_id, settlement_date);
create index if not exists settlements_order on settlements (user_id, order_ref);
create index if not exists return_events_return on return_events (return_id, created_at);

alter table returns enable row level security;
alter table return_events enable row level security;
alter table settlement_imports enable row level security;
alter table settlements enable row level security;
alter table settlement_import_settings enable row level security;
alter table finance_audit enable row level security;

drop policy if exists own_returns on returns;
create policy own_returns on returns for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
drop policy if exists own_return_events on return_events;
create policy own_return_events on return_events for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
drop policy if exists own_settlement_imports on settlement_imports;
create policy own_settlement_imports on settlement_imports for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
drop policy if exists own_settlements on settlements;
create policy own_settlements on settlements for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
drop policy if exists own_settlement_import_settings on settlement_import_settings;
create policy own_settlement_import_settings on settlement_import_settings for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
drop policy if exists audit_read on finance_audit;
create policy audit_read on finance_audit for select to authenticated using (auth.uid() = user_id);
drop policy if exists audit_add on finance_audit;
create policy audit_add on finance_audit for insert to authenticated with check (auth.uid() = user_id);
