-- Phase 4: Meesho catalog generator. Safe to run more than once.

create table if not exists catalog_templates (
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  category text not null check (category in
    ('kurtis','suits','western_wear','dresses','coord_sets','tops_shirts','bottomwear')),
  original_name text,
  storage_path text not null,
  sheet_name text,
  header_row int not null check (header_row >= 1),
  data_start_row int,
  columns jsonb not null default '[]'::jsonb,
  warnings jsonb not null default '[]'::jsonb,
  updated_at timestamptz not null default now(),
  primary key (user_id, category)
);

alter table catalog_templates add column if not exists data_start_row int;

create table if not exists catalog_exports (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  category text not null,
  file_name text,
  storage_path text,
  status text not null check (status in ('ok','partial','blocked')),
  product_count int not null default 0,
  row_count int not null default 0,
  issues jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now()
);

alter table catalog_templates enable row level security;
alter table catalog_exports enable row level security;

drop policy if exists own_templates on catalog_templates;
create policy own_templates on catalog_templates for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists own_exports on catalog_exports;
create policy own_exports on catalog_exports for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

insert into storage.buckets (id, name, public)
values ('catalog-files', 'catalog-files', false)
on conflict (id) do nothing;

drop policy if exists own_catalog_files on storage.objects;
create policy own_catalog_files on storage.objects for all to authenticated
  using (bucket_id = 'catalog-files' and (storage.foldername(name))[1] = auth.uid()::text)
  with check (bucket_id = 'catalog-files' and (storage.foldername(name))[1] = auth.uid()::text);
