-- Phase 6: catalog status + history. Safe to run more than once.
-- Statuses here are set by the SELLER (or read from Meesho's result file). The app never claims
-- to know Meesho's status by itself.

create table if not exists catalog_status (
  product_id uuid primary key references products(id) on delete cascade,
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  status text not null check (status in ('pending','approved','rejected','blocked','other')),
  meesho_text text,
  reason text,
  source text not null default 'seller' check (source in ('seller','meesho_file')),
  updated_at timestamptz not null default now()
);

create table if not exists catalog_status_history (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  product_id uuid not null references products(id) on delete cascade,
  status text not null,
  meesho_text text,
  reason text,
  source text not null default 'seller',
  created_at timestamptz not null default now()
);

create index if not exists catalog_status_history_p on catalog_status_history (product_id, created_at);

alter table catalog_status enable row level security;
alter table catalog_status_history enable row level security;

drop policy if exists own_catalog_status on catalog_status;
create policy own_catalog_status on catalog_status for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists own_catalog_status_history on catalog_status_history;
create policy own_catalog_status_history on catalog_status_history for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
