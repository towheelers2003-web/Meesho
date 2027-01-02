-- Phase 13: styled listing photos (banner, info card, multi-view, close-up) made from the seller's own photos.
-- Idempotent. They are stored as kind = 'styled' so the catalog generator (which reads kind = 'processed') never picks them up by accident.
alter table product_images drop constraint if exists product_images_kind_check;
alter table product_images add constraint product_images_kind_check check (kind in ('original','processed','styled'));
alter table product_images add column if not exists style text check (style in ('banner','infocard','multiview','closeup'));
