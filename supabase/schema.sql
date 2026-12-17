-- ============================================================================
-- Roblox Auto Rejoiner SaaS - Supabase PostgreSQL Schema & RLS Policies
-- Paste this entire file into Supabase Dashboard -> SQL Editor -> Run
-- ============================================================================

create extension if not exists pgcrypto;

-- 1. User Profiles (synced automatically with auth.users)
create table if not exists public.profiles (
    id uuid primary key references auth.users(id) on delete cascade,
    email text not null unique,
    display_name text not null default '',
    role text not null default 'user' check (role in ('user', 'admin')),
    is_banned boolean not null default false,
    created_at timestamptz not null default now()
);

create unique index if not exists idx_profiles_email_lower_unique
    on public.profiles (lower(trim(email)));
create unique index if not exists idx_profiles_display_name_lower_unique
    on public.profiles (lower(trim(display_name)))
    where trim(display_name) <> '';

-- 2. Subscription Plans
create table if not exists public.plans (
    id uuid primary key default gen_random_uuid(),
    name text not null,
    description text not null default '',
    duration_days integer not null check (duration_days > 0),
    price_thb integer not null check (price_thb > 0),
    max_devices integer not null default 1 check (max_devices >= 1),
    sort_order integer not null default 0,
    is_active boolean not null default true,
    created_at timestamptz not null default now()
);

-- 3. License Keys (1 key per user or gifted by Admin)
create table if not exists public.licenses (
    id uuid primary key default gen_random_uuid(),
    user_id uuid references public.profiles(id) on delete set null,
    license_key text not null unique,
    hwid text,
    expires_at timestamptz not null,
    status text not null default 'active' check (status in ('active', 'suspended', 'expired')),
    is_trial boolean not null default false,
    claim_ip text,
    hwid_reset_count integer not null default 0,
    last_hwid_reset_at timestamptz,
    last_seen_at timestamptz,
    app_version text,
    note text not null default '',
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

-- Permanent lock of Machine HWIDs that have already consumed a Free Trial
create table if not exists public.used_trial_hwids (
    hwid text primary key,
    user_id uuid references public.profiles(id) on delete set null,
    license_key text not null,
    created_at timestamptz not null default now()
);

create index if not exists idx_licenses_user_id on public.licenses(user_id);
create index if not exists idx_licenses_key on public.licenses(license_key);

-- 4. PromptPay / SlipOK Payments
create table if not exists public.payments (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.profiles(id) on delete cascade,
    plan_id uuid not null references public.plans(id) on delete restrict,
    license_id uuid references public.licenses(id) on delete set null,
    amount_thb integer not null check (amount_thb > 0),
    slip_trans_ref text unique, -- Prevents slip replay attacks 100%
    slip_sender_name text not null default '',
    status text not null default 'pending' check (status in ('pending', 'paid', 'rejected')),
    reject_reason text not null default '',
    raw_verify_response jsonb,
    verified_at timestamptz,
    created_at timestamptz not null default now()
);

create index if not exists idx_payments_user_id on public.payments(user_id);
create index if not exists idx_payments_status on public.payments(status);
create index if not exists idx_payments_created_at on public.payments(created_at desc);

-- 5. Desktop App Releases (GitHub Releases Auto-Updater metadata)
create table if not exists public.app_releases (
    id uuid primary key default gen_random_uuid(),
    version text not null unique,
    download_url text not null,
    sha256 text not null default '',
    changelog text not null default '',
    is_mandatory boolean not null default false,
    published_at timestamptz not null default now()
);

-- 6. Zero-Knowledge E2EE Cloud Backups (Desktop Auto Rejoiner + RAM Configs)
create table if not exists public.cloud_backups (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.profiles(id) on delete cascade,
    slot_name text not null default 'default',
    version integer not null default 1 check (version >= 1),
    ciphertext_b64 text not null,
    nonce_b64 text not null,
    kdf_salt_b64 text not null,
    kdf_alg text not null default 'PBKDF2-HMAC-SHA256',
    kdf_iterations integer not null default 600000 check (kdf_iterations >= 310000),
    aad_context text not null,
    payload_sha256 text not null,
    device_label text not null default '',
    includes_account_data boolean not null default false,
    item_summary jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_cloud_backups_user_slot_ver
    on public.cloud_backups(user_id, slot_name, version desc);
create index if not exists idx_cloud_backups_user_created
    on public.cloud_backups(user_id, created_at desc);

-- ============================================================================
-- Automatic Profile Creation Trigger on Supabase Auth Signup
-- ============================================================================
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer set search_path = public
as $$
declare
    assigned_role text := 'user';
    candidate_name text;
begin
    -- Fixed admin strictly for wachirawit.kru@gmail.com only
    if lower(coalesce(new.email, '')) = 'wachirawit.kru@gmail.com' then
        assigned_role := 'admin';
    end if;

    candidate_name := nullif(
        trim(
            coalesce(
                new.raw_user_meta_data ->> 'display_name',
                new.raw_user_meta_data ->> 'full_name',
                new.raw_user_meta_data ->> 'name',
                split_part(coalesce(new.email, ''), '@', 1)
            )
        ),
        ''
    );
    if candidate_name is null then
        candidate_name := 'user_' || left(new.id::text, 6);
    end if;

    begin
        insert into public.profiles (id, email, display_name, role)
        values (new.id, new.email, candidate_name, assigned_role)
        on conflict (id) do nothing;
    exception when unique_violation then
        insert into public.profiles (id, email, display_name, role)
        values (new.id, new.email, candidate_name || '_' || left(new.id::text, 6), assigned_role)
        on conflict (id) do nothing;
    end;
    return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
    after insert on auth.users
    for each row execute procedure public.handle_new_user();

-- Auto-update updated_at on licenses
create or replace function public.touch_updated_at()
returns trigger
language plpgsql
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

drop trigger if exists trg_licenses_updated_at on public.licenses;
create trigger trg_licenses_updated_at
    before update on public.licenses
    for each row execute procedure public.touch_updated_at();

-- ============================================================================
-- Row Level Security (RLS) - Users can ONLY read their own records
-- All mutations (license extension, slip verify, admin ops) run via Worker API
-- ============================================================================
alter table public.profiles enable row level security;
alter table public.plans enable row level security;
alter table public.licenses enable row level security;
alter table public.used_trial_hwids enable row level security;
alter table public.payments enable row level security;
alter table public.app_releases enable row level security;

-- Profiles: users read own profile only
drop policy if exists "profiles_select_own" on public.profiles;
create policy "profiles_select_own"
    on public.profiles for select
    using (auth.uid() = id);

-- Plans: anyone can view active plans
drop policy if exists "plans_select_active" on public.plans;
create policy "plans_select_active"
    on public.plans for select
    using (is_active = true);

-- Licenses: users read own licenses only
drop policy if exists "licenses_select_own" on public.licenses;
create policy "licenses_select_own"
    on public.licenses for select
    using (auth.uid() = user_id);

-- Payments: users read own payments only
drop policy if exists "payments_select_own" on public.payments;
create policy "payments_select_own"
    on public.payments for select
    using (auth.uid() = user_id);

-- App Releases: anyone can read published releases
drop policy if exists "releases_select_all" on public.app_releases;
create policy "releases_select_all"
    on public.app_releases for select
    using (true);

-- Cloud Backups: strict RLS (users read own encrypted snapshots only; writes go via Worker)
alter table public.cloud_backups enable row level security;

drop policy if exists "cloud_backups_select_own" on public.cloud_backups;
create policy "cloud_backups_select_own"
    on public.cloud_backups for select
    using (auth.uid() = user_id);

-- 8. LIVE FARM MONITOR TELEMETRY (Zero-Executor, Direct RLS + Realtime)
create table if not exists public.farm_nodes (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null default auth.uid() references public.profiles(id) on delete cascade,
    device_id text not null check (char_length(device_id) between 6 and 64),
    device_label text not null default '',
    app_version text not null default '',
    run_mode text not null default 'idle',
    game_name text not null default '',
    place_id text not null default '',
    ram_used_gb numeric(6,2) not null default 0,
    ram_total_gb numeric(6,2) not null default 0,
    total_accounts integer not null default 0,
    online_count integer not null default 0,
    verify_count integer not null default 0,
    disconnected_count integer not null default 0,
    banned_count integer not null default 0,
    total_rejoins integer not null default 0,
    session_started_at timestamptz null,
    accounts jsonb not null default '[]'::jsonb check (
        jsonb_typeof(accounts) = 'array' and octet_length(accounts::text) <= 65536
    ),
    last_heartbeat_at timestamptz not null default now(),
    created_at timestamptz not null default now(),
    unique (user_id, device_id)
);

create index if not exists idx_farm_nodes_user_heartbeat
    on public.farm_nodes(user_id, last_heartbeat_at desc);

alter table public.farm_nodes enable row level security;

drop policy if exists "farm_nodes_select_own" on public.farm_nodes;
create policy "farm_nodes_select_own"
    on public.farm_nodes for select
    using (auth.uid() = user_id);

drop policy if exists "farm_nodes_insert_own" on public.farm_nodes;
create policy "farm_nodes_insert_own"
    on public.farm_nodes for insert
    with check (auth.uid() = user_id);

drop policy if exists "farm_nodes_update_own" on public.farm_nodes;
create policy "farm_nodes_update_own"
    on public.farm_nodes for update
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "farm_nodes_delete_own" on public.farm_nodes;
create policy "farm_nodes_delete_own"
    on public.farm_nodes for delete
    using (auth.uid() = user_id);

-- Keep farm_nodes out of supabase_realtime publication to avoid 200-connection / 2M-message limits & WAL overhead at 1,000+ PCs
do $$
begin
    alter publication supabase_realtime drop table public.farm_nodes;
exception
    when undefined_object then null;
    when object_not_in_prerequisite_state then null;
end $$;

-- ============================================================================
-- Default Starter Plans & Initial Release Entry (customize anytime in /admin)
-- ============================================================================
insert into public.plans (name, description, duration_days, price_thb, max_devices, sort_order, is_active)
select * from (values
    ('แพ็กเกจ 30 วัน', '1 คีย์ ใช้ได้ 1 เครื่อง • ครบทุกฟีเจอร์ + อัปเดตฟรี', 30, 29, 1, 1, true),
    ('แพ็กเกจ 90 วัน', '1 คีย์ ใช้ได้ 1 เครื่อง • สุดคุ้ม ประหยัดกว่าเดิม', 90, 60, 1, 2, true),
    ('แพ็กเกจ 365 วัน (รายปี)', '1 คีย์ ใช้ได้ 1 เครื่อง • สายฟาร์มยาว 1 ปีเต็ม คุ้มที่สุด', 365, 149, 1, 3, true)
) as v(name, description, duration_days, price_thb, max_devices, sort_order, is_active)
where not exists (select 1 from public.plans);

insert into public.app_releases (version, download_url, changelog, is_mandatory)
values (
    '1.0.1',
    '/downloads/RobloxAutoRejoiner_Setup_v1.0.1.exe',
    'เวอร์ชัน 1.0.1: โหมดตัวหลัก Join Server + ตัวอื่น Follow อัตโนมัติ, จำค่า Place ID & Private Server Link (ซิงค์ RAMSettings.ini), ตรวจจับหลุดระดับ UDP (Error 267/273/276/529/773), รอ Security ครบทุกจอก่อนเปิดจอถัดไป, ล้าง Tray ค้างอัตโนมัติ, Setup Pagefile 16/32/64 GB, คำนวณจอสูงสุด, คู่มือในตัว, อัปเดตอัตโนมัติ 1 คลิก',
    false
)
on conflict (version) do nothing;

-- ============================================================================
-- HOW TO PROMOTE YOUR OWN ACCOUNT TO ADMIN (run after signing up once):
-- update public.profiles set role = 'admin' where email = 'your-email@example.com';
-- ============================================================================
