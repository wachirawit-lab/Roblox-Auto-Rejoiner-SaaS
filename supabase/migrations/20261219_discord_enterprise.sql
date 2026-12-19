-- Enterprise Discord Integration: account binding, 1-time link codes, and remote PC commands

alter table public.profiles
  add column if not exists discord_user_id text,
  add column if not exists discord_username text,
  add column if not exists discord_alert_thread_id text,
  add column if not exists discord_linked_at timestamptz;

create unique index if not exists idx_profiles_discord_user_id
  on public.profiles (discord_user_id)
  where discord_user_id is not null;

-- One-time 8-char codes generated on Web Dashboard to link SAAS account <-> Discord
create table if not exists public.discord_link_codes (
  code text primary key,
  user_id uuid not null references public.profiles(id) on delete cascade,
  expires_at timestamptz not null,
  used_at timestamptz,
  created_at timestamptz not null default now()
);

create index if not exists idx_discord_link_codes_user
  on public.discord_link_codes (user_id, created_at desc);

alter table public.discord_link_codes enable row level security;

drop policy if exists "Users read own discord link codes" on public.discord_link_codes;
create policy "Users read own discord link codes"
  on public.discord_link_codes for select
  using (auth.uid() = user_id);

drop policy if exists "Users create own discord link codes" on public.discord_link_codes;
create policy "Users create own discord link codes"
  on public.discord_link_codes for insert
  with check (auth.uid() = user_id);

-- Remote commands queued from Discord / Web -> Desktop PC (e.g., start_farm, stop_farm, scan_gems)
create table if not exists public.device_commands (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  device_id text not null,
  command text not null check (command in ('start_farm', 'stop_farm', 'scan_gems')),
  payload jsonb not null default '{}'::jsonb,
  status text not null default 'queued' check (status in ('queued', 'done', 'error', 'expired')),
  source text not null default 'discord',
  created_at timestamptz not null default now(),
  expires_at timestamptz not null default (now() + interval '5 minutes'),
  acked_at timestamptz
);

create index if not exists idx_device_commands_poll
  on public.device_commands (user_id, device_id, status, created_at asc);

alter table public.device_commands enable row level security;

drop policy if exists "Users manage own device commands" on public.device_commands;
create policy "Users manage own device commands"
  on public.device_commands for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);
