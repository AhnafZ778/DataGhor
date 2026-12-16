-- Optional demo list, managed only from a trusted database session.
-- The public API can read enabled tags. Never put customer data in this table.
begin;
create table public.dataghor_destinations (
    destination_tag text primary key check (destination_tag ~ '^[a-f0-9]{64}$'),
    enabled boolean not null default false
);
alter table public.dataghor_destinations enable row level security;
revoke all on public.dataghor_destinations from public, anon, authenticated;
grant select (destination_tag, enabled) on public.dataghor_destinations to anon;
create policy read_approved_destinations on public.dataghor_destinations
    for select to anon using (enabled is true);

-- SHA-256 of the two seeded demo UUIDs, company first, separated by a colon.
insert into public.dataghor_destinations (destination_tag, enabled)
values ('1ad75521a8f273b12a5073d347641592ba7645f489d7cfb8dc216119966b85c9', true);
commit;
