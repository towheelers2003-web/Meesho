alter table products add column if not exists category text
  check (category in ('kurtis','suits','western_wear','dresses','coord_sets','tops_shirts','bottomwear'));

alter table product_images
  add column if not exists view text not null default 'other' check (view in ('front','back','detail','other')),
  add column if not exists proc_status text not null default 'pending' check (proc_status in ('pending','processing','done','review','failed')),
  add column if not exists source_image_id uuid references product_images(id) on delete cascade,
  add column if not exists is_main boolean not null default false,
  add column if not exists qc jsonb,
  add column if not exists phash text,
  add column if not exists width int,
  add column if not exists height int,
  add column if not exists bytes int,
  add column if not exists error_message text;

-- Phase 1 photos: treat the first photo of each product as the front view.
update product_images set view = 'front'
where kind = 'original' and view = 'other'
  and id in (select distinct on (product_id) id from product_images
             where kind = 'original' order by product_id, created_at);
