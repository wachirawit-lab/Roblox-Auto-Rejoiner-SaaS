-- Idempotent Migration: Live Farm Monitor Telemetry (Zero-Executor, Direct RLS, Zero Cloudflare Worker Quota)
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
