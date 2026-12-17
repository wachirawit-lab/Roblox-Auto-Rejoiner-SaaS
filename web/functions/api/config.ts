import { getCfg, jsonResponse, resolvePublicOrigin, type Env } from "./_shared/types";

export const onRequestGet: PagesFunction<Env> = async ({ request, env }) => {
  const cfg = getCfg(env);
  return jsonResponse({
    ok: true,
    supabaseUrl: cfg.publicSupabaseUrl,
    supabaseKey: cfg.publicAnonKey,
    siteUrl: resolvePublicOrigin(env, request.url),
  });
};
