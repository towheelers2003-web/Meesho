-- Phase 8: orders and dispatch. Safe to run more than once. Adds tables only.
-- Orders come from a file the seller downloads from Meesho (or are typed in by hand). We never store the
-- customer's name, phone or address.

create table if not exists order_imports (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  file_name text,
  row_count int not null default 0,
  new_count int not null default 0,
  updated_count int not null default 0,
  skipped_count int not null default 0,
  issues jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now()
);

create table if not exists orders (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  order_ref text not null,
  sku text not null,
  variant_id uuid references product_variants(id) on delete set null,
  product_id uuid references products(id) on delete set null,
  category text,
  size text,
  colour text,
  qty int not null default 1 check (qty > 0),
  order_date date,
  dispatch_by date,
  meesho_status text,
  status text not null default 'new' check (status in ('new','ready_to_ship','shipped','delivered','cancelled')),
  stock_state text not null default 'none' check (stock_state in ('none','reserved','shipped','released')),
  tracking_id text,
  courier text,
  source text not null default 'csv_import' check (source in ('csv_import','manual')),
  import_id uuid references order_imports(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, order_ref, sku)
);

create table if not exists order_events (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  order_id uuid not null references orders(id) on delete cascade,
  event text not null,
  detail jsonb,
  created_at timestamptz not null default now()
);

create table if not exists order_import_settings (
  user_id uuid primary key default auth.uid() references auth.users(id) on delete cascade,
  mapping jsonb not null default '{}'::jsonb,
  date_order text not null default 'dmy' check (date_order in ('dmy','mdy')),
  updated_at timestamptz not null default now()
);

create index if not exists orders_status on orders (user_id, status);
create index if not exists orders_dispatch on orders (user_id, dispatch_by);
create index if not exists order_events_order on order_events (order_id, created_at);

alter table order_imports enable row level security;
alter table orders enable row level security;
alter table order_events enable row level security;
alter table order_import_settings enable row level security;

drop policy if exists own_order_imports on order_imports;
create policy own_order_imports on order_imports for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
drop policy if exists own_orders on orders;
create policy own_orders on orders for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
drop policy if exists own_order_events on order_events;
create policy own_order_events on order_events for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
drop policy if exists own_order_import_settings on order_import_settings;
create policy own_order_import_settings on order_import_settings for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
