-- Phase 14: link Meesho inventory-file rows (Meesho product id + variation) to the seller's own product variants.
create table if not exists meesho_links (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  meesho_product_id text not null,
  variation text not null,
  variant_id uuid not null references product_variants(id) on delete cascade,
  catalog_name text,
  product_name text,
  created_at timestamptz not null default now(),
  unique (user_id, meesho_product_id, variation)
);
alter table meesho_links enable row level security;
drop policy if exists own_meesho_links on meesho_links;
create policy own_meesho_links on meesho_links for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
