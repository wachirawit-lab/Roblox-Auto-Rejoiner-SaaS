-- Idempotent Migration: Add Gem OCR summary columns to farm_nodes
alter table if exists public.farm_nodes
    add column if not exists total_gems bigint not null default 0;

alter table if exists public.farm_nodes
    add column if not exists gem_updated_at timestamptz null;

comment on column public.farm_nodes.total_gems is 'Sum of latest OCR-read blue Gems across accounts on this node';
comment on column public.farm_nodes.gem_updated_at is 'Timestamp of the latest Gem OCR scan pushed by this node';
