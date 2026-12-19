-- Idempotent Migration: Ephemeral Remote Verify (Zero Cloudflare Worker Quota, Direct RLS)
-- Human-in-the-loop only: stores a single overwritten JPEG snapshot per verifying account
-- and short-lived user-initiated pointer commands clamped to the target Roblox window.

create table if not exists public.verify_sessions (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null default auth.uid() references public.profiles(id) on delete cascade,
    device_id text not null check (char_length(device_id) between 6 and 64),
    device_label text not null default '',
    username text not null check (char_length(username) between 1 and 64),
    pid integer null,
    status text not null default 'pending' check (status in ('pending', 'resolved', 'expired', 'closed')),
    frame_b64 text not null default '' check (octet_length(frame_b64) <= 262144),
    frame_w integer not null default 0,
    frame_h integer not null default 0,
    frame_seq integer not null default 0,
    frame_updated_at timestamptz null,
    expires_at timestamptz not null default (now() + interval '10 minutes'),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (user_id, device_id, username)
);

create index if not exists idx_verify_sessions_user_status
    on public.verify_sessions(user_id, status, updated_at desc);

create table if not exists public.verify_commands (
    id uuid primary key default gen_random_uuid(),
    session_id uuid not null references public.verify_sessions(id) on delete cascade,
    user_id uuid not null default auth.uid() references public.profiles(id) on delete cascade,
    action text not null check (action in ('click', 'drag', 'hold', 'refresh', 'close')),
    x1 real not null default 0 check (x1 between 0 and 1),
    y1 real not null default 0 check (y1 between 0 and 1),
    x2 real null check (x2 is null or (x2 between 0 and 1)),
    y2 real null check (y2 is null or (y2 between 0 and 1)),
    duration_ms integer not null default 0 check (duration_ms between 0 and 12000),
    status text not null default 'queued' check (status in ('queued', 'done', 'error')),
    created_at timestamptz not null default now(),
    expires_at timestamptz not null default (now() + interval '2 minutes')
);

create index if not exists idx_verify_commands_session_queued
    on public.verify_commands(session_id, status, created_at asc);

alter table public.verify_sessions enable row level security;
alter table public.verify_commands enable row level security;

drop policy if exists "verify_sessions_select_own" on public.verify_sessions;
create policy "verify_sessions_select_own"
    on public.verify_sessions for select
    using (auth.uid() = user_id);

drop policy if exists "verify_sessions_insert_own" on public.verify_sessions;
create policy "verify_sessions_insert_own"
    on public.verify_sessions for insert
    with check (auth.uid() = user_id);

drop policy if exists "verify_sessions_update_own" on public.verify_sessions;
create policy "verify_sessions_update_own"
    on public.verify_sessions for update
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "verify_sessions_delete_own" on public.verify_sessions;
create policy "verify_sessions_delete_own"
    on public.verify_sessions for delete
    using (auth.uid() = user_id);

drop policy if exists "verify_commands_select_own" on public.verify_commands;
create policy "verify_commands_select_own"
    on public.verify_commands for select
    using (auth.uid() = user_id);

drop policy if exists "verify_commands_insert_own" on public.verify_commands;
create policy "verify_commands_insert_own"
    on public.verify_commands for insert
    with check (auth.uid() = user_id);

drop policy if exists "verify_commands_update_own" on public.verify_commands;
create policy "verify_commands_update_own"
    on public.verify_commands for update
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "verify_commands_delete_own" on public.verify_commands;
create policy "verify_commands_delete_own"
    on public.verify_commands for delete
    using (auth.uid() = user_id);

-- Keep both tables out of supabase_realtime to protect free-tier connection/message quotas
do $$
begin
    alter publication supabase_realtime drop table public.verify_sessions;
exception
    when undefined_object then null;
    when object_not_in_prerequisite_state then null;
end $$;

do $$
begin
    alter publication supabase_realtime drop table public.verify_commands;
exception
    when undefined_object then null;
    when object_not_in_prerequisite_state then null;
end $$;

-- Idempotent upgrade: allow up to 12,000 ms real human hold duration
do $$
begin
    if exists (
        select 1 from pg_constraint
        where conname = 'verify_commands_duration_ms_check'
          and conrelid = 'public.verify_commands'::regclass
    ) then
        alter table public.verify_commands drop constraint verify_commands_duration_ms_check;
    end if;
    alter table public.verify_commands
        add constraint verify_commands_duration_ms_check
        check (duration_ms between 0 and 12000);
exception
    when undefined_table then null;
end $$;
