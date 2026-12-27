-- Phase 3: catalog data. Run once in the Supabase SQL Editor.

alter table products
  add column if not exists sku text,
  add column if not exists title text,
  add column if not exists description text,
  add column if not exists hsn_code text,
  add column if not exists gst_percent numeric check (gst_percent >= 0 and gst_percent <= 100),
  add column if not exists catalog_status text not null default 'draft' check (catalog_status in ('draft','ready')),
  add column if not exists ai_category text,
  add column if not exists ai_category_confidence numeric check (ai_category_confidence between 0 and 1),
  add column if not exists ai_question text,
  add column if not exists category_confirmed boolean not null default false;

create unique index if not exists products_sku_unique on products (user_id, sku) where sku is not null;

create or replace function prevent_sku_change() returns trigger language plpgsql as $$
begin
  if old.sku is not null and new.sku is distinct from old.sku then
    raise exception 'A SKU cannot be changed once it has been created';
  end if;
  return new;
end $$;

drop trigger if exists products_sku_lock on products;
create trigger products_sku_lock before update on products
  for each row execute function prevent_sku_change();

create table if not exists product_attributes (
  id uuid primary key default gen_random_uuid(),
  product_id uuid not null references products(id) on delete cascade,
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  key text not null,
  value text,
  source text not null default 'user' check (source in ('ai','user')),
  confidence numeric check (confidence between 0 and 1),
  confirmed boolean not null default false,
  updated_at timestamptz not null default now(),
  unique (product_id, key)
);

create table if not exists product_variants (
  id uuid primary key default gen_random_uuid(),
  product_id uuid not null references products(id) on delete cascade,
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  size text not null,
  sku text not null,
  stock int not null default 0 check (stock >= 0),
  created_at timestamptz not null default now(),
  unique (product_id, size),
  unique (user_id, sku)
);

create table if not exists product_pricing (
  product_id uuid primary key references products(id) on delete cascade,
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  purchase_cost numeric check (purchase_cost >= 0),
  packaging_cost numeric check (packaging_cost >= 0),
  profit_type text check (profit_type in ('amount','percent')),
  profit_value numeric check (profit_value >= 0),
  fee_percent numeric check (fee_percent >= 0 and fee_percent < 100),
  fee_fixed numeric check (fee_fixed >= 0),
  mrp numeric check (mrp >= 0),
  selling_price numeric check (selling_price >= 0),
  updated_at timestamptz not null default now()
);

create table if not exists product_events (
  id uuid primary key default gen_random_uuid(),
  product_id uuid not null references products(id) on delete cascade,
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  event text not null,
  detail jsonb,
  created_at timestamptz not null default now()
);

create table if not exists sku_counters (
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  prefix text not null,
  year int not null,
  last_n int not null,
  primary key (user_id, prefix, year)
);

create table if not exists seller_settings (
  user_id uuid primary key default auth.uid() references auth.users(id) on delete cascade,
  business_name text,
  gstin text,
  default_sizes text[] not null default '{}',
  default_stock int check (default_stock >= 0),
  packaging_cost numeric check (packaging_cost >= 0),
  fee_percent numeric check (fee_percent >= 0 and fee_percent < 100),
  fee_fixed numeric check (fee_fixed >= 0),
  profit_type text check (profit_type in ('amount','percent')),
  profit_value numeric check (profit_value >= 0),
  title_max_len int not null default 100 check (title_max_len between 30 and 250),
  updated_at timestamptz not null default now()
);

alter table product_attributes enable row level security;
alter table product_variants enable row level security;
alter table product_pricing enable row level security;
alter table product_events enable row level security;
alter table sku_counters enable row level security;
alter table seller_settings enable row level security;

create policy own_attributes on product_attributes for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy own_variants on product_variants for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy own_pricing on product_pricing for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy own_events on product_events for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy own_sku_counters on sku_counters for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy own_settings on seller_settings for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- Hands out the next free SKU, for example KRT-2026-0001. Safe against double-taps.
create or replace function next_product_sku(p_category text) returns text
language plpgsql as $$
declare
  pfx text;
  yr int := extract(year from now())::int;
  n int;
begin
  pfx := case p_category
    when 'kurtis' then 'KRT'
    when 'suits' then 'SUT'
    when 'western_wear' then 'WST'
    when 'dresses' then 'DRS'
    when 'coord_sets' then 'CRD'
    when 'tops_shirts' then 'TOP'
    when 'bottomwear' then 'BTM'
    else null end;
  if pfx is null then
    raise exception 'Unknown category: %', p_category;
  end if;
  insert into sku_counters (user_id, prefix, year, last_n)
  values (auth.uid(), pfx, yr, 1)
  on conflict (user_id, prefix, year)
  do update set last_n = sku_counters.last_n + 1
  returning last_n into n;
  return pfx || '-' || yr || '-' || lpad(n::text, 4, '0');
end $$;
