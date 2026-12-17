-- Idempotent Migration: End-to-End Encrypted Cloud Backups table & RLS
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

alter table public.cloud_backups enable row level security;

drop policy if exists "cloud_backups_select_own" on public.cloud_backups;
create policy "cloud_backups_select_own"
    on public.cloud_backups for select
    using (auth.uid() = user_id);
