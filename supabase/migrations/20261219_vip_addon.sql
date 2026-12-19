-- Idempotent Migration: VIP Add-on (+49 THB / 30 days, independent of Serial Key) + Phase 2 Gem History
-- Admins automatically receive full VIP access via role = 'admin'.

-- 1. Account-level VIP expiry on public.profiles
alter table if exists public.profiles
    add column if not exists vip_expires_at timestamptz null;

comment on column public.profiles.vip_expires_at is 'Account-level VIP Add-on expiration (Admin always has full VIP access)';

-- 2. Plan kind ('license' vs 'vip_addon') on public.plans
alter table if exists public.plans
    add column if not exists kind text not null default 'license';

do $$
begin
    if not exists (
        select 1 from pg_constraint
        where conname = 'plans_kind_check'
          and conrelid = 'public.plans'::regclass
    ) then
        alter table public.plans
            add constraint plans_kind_check
            check (kind in ('license', 'vip_addon'));
    end if;
exception
    when undefined_table then null;
end $$;

-- 3. Seed default VIP Add-on plan (49 THB / 30 days) idempotently
insert into public.plans (name, description, duration_days, price_thb, max_devices, sort_order, is_active, kind)
select
    'VIP ใช้ได้ทุกฟีเจอร์ (30 วัน)',
    'กดยืนยัน Verify หลายจอต่อเนื่องบนมือถือ + ภาพอัปเดตไวรอได้ 20 นาที + ดูฟาร์มพร้อมกันสูงสุด 10 เครื่องทุก 30 วิ + กราฟเพชร 30 วัน & อ่านเพชรทุก 15 นาที + ตั้งเวลาพักตอนนอนแยกกลุ่มรายไอดี (ต่อแยกจาก Serial Key)',
    30,
    49,
    10,
    99,
    true,
    'vip_addon'
where not exists (
    select 1 from public.plans
    where kind = 'vip_addon' and duration_days = 30
);

-- 4. Phase 2: Per-node Gem OCR history for 30-day charts & Gem/hr calculation (Direct RLS, 0 Worker quota)
create table if not exists public.gem_history (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null default auth.uid() references public.profiles(id) on delete cascade,
    device_id text not null check (char_length(device_id) between 6 and 64),
    device_label text not null default '',
    total_gems bigint not null default 0,
    account_count integer not null default 0,
    verify_total integer not null default 0,
    recorded_at timestamptz not null default now()
);

create index if not exists idx_gem_history_user_recorded
    on public.gem_history(user_id, recorded_at desc);

alter table public.gem_history enable row level security;

drop policy if exists "gem_history_select_own" on public.gem_history;
create policy "gem_history_select_own"
    on public.gem_history for select
    using (auth.uid() = user_id);

drop policy if exists "gem_history_insert_own" on public.gem_history;
create policy "gem_history_insert_own"
    on public.gem_history for insert
    with check (auth.uid() = user_id);

drop policy if exists "gem_history_delete_own" on public.gem_history;
create policy "gem_history_delete_own"
    on public.gem_history for delete
    using (auth.uid() = user_id);

-- Keep gem_history out of supabase_realtime to protect free-tier quotas
do $$
begin
    alter publication supabase_realtime drop table public.gem_history;
exception
    when undefined_object then null;
    when object_not_in_prerequisite_state then null;
end $$;
