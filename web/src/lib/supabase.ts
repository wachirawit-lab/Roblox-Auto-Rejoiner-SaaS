import { createClient } from "@supabase/supabase-js";

const supabaseUrl =
  import.meta.env.VITE_SB_URL ||
  import.meta.env.VITE_SUPABASE_URL ||
  "https://placeholder.supabase.co";

const supabaseAnonKey =
  import.meta.env.VITE_SB_KEY ||
  import.meta.env.VITE_SUPABASE_ANON_KEY ||
  "placeholder-anon-key";

export const isSupabaseConfigured =
  Boolean(import.meta.env.VITE_SB_URL || import.meta.env.VITE_SUPABASE_URL) &&
  Boolean(import.meta.env.VITE_SB_KEY || import.meta.env.VITE_SUPABASE_ANON_KEY);

export const supabase = createClient(supabaseUrl, supabaseAnonKey);
