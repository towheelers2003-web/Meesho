-- Phase 10: expenses (typed by the seller). Safe to run more than once.
create table if not exists expenses (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  spent_on date not null,
  category text not null check (category in ('packaging','shipping','advertising','tools','salary','rent','other')),
  amount numeric not null check (amount > 0 and amount < 100000000),
  note text,
  created_at timestamptz not null default now()
);

create index if not exists expenses_date on expenses (user_id, spent_on);

alter table expenses enable row level security;
drop policy if exists own_expenses on expenses;
create policy own_expenses on expenses for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
