create table if not exists products (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  label text,
  status text not null default 'queued' check (status in ('queued','processing','completed','published','failed')),
  error_message text,
  created_at timestamptz not null default now()
);

create table if not exists product_images (
  id uuid primary key default gen_random_uuid(),
  product_id uuid not null references products(id) on delete cascade,
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  storage_path text not null,
  kind text not null default 'original' check (kind in ('original','processed')),
  created_at timestamptz not null default now()
);

alter table products enable row level security;
alter table product_images enable row level security;

create policy own_products on products for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

create policy own_images on product_images for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

insert into storage.buckets (id, name, public)
values ('product-photos', 'product-photos', false)
on conflict (id) do nothing;

create policy own_photos on storage.objects for all to authenticated
  using (bucket_id = 'product-photos' and (storage.foldername(name))[1] = auth.uid()::text)
  with check (bucket_id = 'product-photos' and (storage.foldername(name))[1] = auth.uid()::text);