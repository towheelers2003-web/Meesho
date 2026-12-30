-- Phase 7: inventory. Safe to run more than once. Adds columns and tables only; nothing is deleted.
-- product_variants.stock stays the AVAILABLE stock (Phase 4 already reads it).

alter table product_variants add column if not exists reserved int not null default 0 check (reserved >= 0);
alter table product_variants add column if not exists damaged int not null default 0 check (damaged >= 0);
alter table product_variants add column if not exists low_stock_at int not null default 5 check (low_stock_at >= 0);

create table if not exists stock_movements (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  variant_id uuid not null references product_variants(id) on delete cascade,
  product_id uuid not null references products(id) on delete cascade,
  sku text,
  kind text not null check (kind in ('opening','add','remove','adjust','reserve','release','ship',
    'damage','restore_damaged','write_off_damaged','return_restock')),
  d_available int not null default 0,
  d_reserved int not null default 0,
  d_damaged int not null default 0,
  available_after int not null,
  reserved_after int not null,
  damaged_after int not null,
  reason text,
  source text not null check (source in ('seller','bulk','order_event','return_event','migration')),
  ref text,
  created_at timestamptz not null default now()
);

-- The same order/return event can never move stock twice.
create unique index if not exists stock_movement_once
  on stock_movements (user_id, source, ref, kind, variant_id) where ref is not null;
create index if not exists stock_movements_variant on stock_movements (variant_id, created_at);

alter table stock_movements enable row level security;
drop policy if exists own_stock_movements on stock_movements;
create policy own_stock_movements on stock_movements for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- One atomic move: locks the row, refuses negative numbers, changes the stock and writes the history together.
create or replace function apply_stock_movement(
  p_variant uuid, p_kind text, p_d_avail int, p_d_res int, p_d_dmg int,
  p_reason text, p_source text, p_ref text default null)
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
                              'reserved', v.reserved, 'damaged', v.damaged);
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
  update product_variants
     set stock = stock + p_d_avail, reserved = reserved + p_d_res, damaged = damaged + p_d_dmg
   where id = p_variant;
  insert into stock_movements (user_id, variant_id, product_id, sku, kind, d_available, d_reserved, d_damaged,
      available_after, reserved_after, damaged_after, reason, source, ref)
  values (v.user_id, v.id, v.product_id, v.sku, p_kind, p_d_avail, p_d_res, p_d_dmg,
      v.stock + p_d_avail, v.reserved + p_d_res, v.damaged + p_d_dmg, p_reason, p_source, p_ref);
  return jsonb_build_object('duplicate', false, 'sku', v.sku, 'available', v.stock + p_d_avail,
                            'reserved', v.reserved + p_d_res, 'damaged', v.damaged + p_d_dmg);
end $$;

-- Existing stock gets an "opening" line so the history starts with the truth.
insert into stock_movements (user_id, variant_id, product_id, sku, kind, d_available, available_after,
    reserved_after, damaged_after, reason, source)
select v.user_id, v.id, v.product_id, v.sku, 'opening', v.stock, v.stock, v.reserved, v.damaged,
       'Stock that existed before inventory tracking', 'migration'
  from product_variants v
 where v.stock > 0 and not exists (select 1 from stock_movements m where m.variant_id = v.id);
