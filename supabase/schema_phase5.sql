-- Phase 5: upload tracking (queue, batches, history). Safe to run more than once.
-- Meesho has no public upload API we could verify, so these tables TRACK what the seller does in
-- Meesho's own Supplier Panel. "confirmed" is only ever set by the seller, and is labelled that way.

create table if not exists upload_batches (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  category text not null,
  export_id uuid,
  file_name text,
  storage_path text,
  item_count int not null default 0,
  created_at timestamptz not null default now()
);

create table if not exists upload_items (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  batch_id uuid not null references upload_batches(id) on delete cascade,
  product_id uuid not null references products(id) on delete cascade,
  category text not null,
  title text,
  sku text,
  variant_skus jsonb not null default '[]'::jsonb,
  attempt_no int not null default 1,
  status text not null default 'file_ready'
    check (status in ('file_ready','submitted','meesho_error','confirmed','cancelled')),
  confirmed_source text check (confirmed_source in ('seller')),
  meesho_ref text,
  response jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- A product can have only ONE live entry at a time. This is what stops double submissions,
-- even if the button is tapped twice or two phones are used.
create unique index if not exists one_live_upload_per_product
  on upload_items (user_id, product_id) where status in ('file_ready','submitted','confirmed');

create table if not exists upload_events (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  item_id uuid references upload_items(id) on delete cascade,
  batch_id uuid references upload_batches(id) on delete cascade,
  event text not null,
  detail jsonb,
  created_at timestamptz not null default now()
);

create index if not exists upload_items_batch on upload_items (batch_id);
create index if not exists upload_events_item on upload_events (item_id, created_at);

alter table upload_batches enable row level security;
alter table upload_items enable row level security;
alter table upload_events enable row level security;

drop policy if exists own_upload_batches on upload_batches;
create policy own_upload_batches on upload_batches for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
drop policy if exists own_upload_items on upload_items;
create policy own_upload_items on upload_items for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
drop policy if exists own_upload_events on upload_events;
create policy own_upload_events on upload_events for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
