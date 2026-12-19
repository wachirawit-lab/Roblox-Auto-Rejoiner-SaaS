import type { SupabaseAdmin } from "./supabaseAdmin";
import type { Env } from "./types";

export interface ReleaseManifest {
  version: string;
  download_url: string;
  sha256?: string;
  changelog?: string;
  is_mandatory?: boolean;
  published_at?: string;
}

function parseSemver(v: string): [number, number, number] {
  const parts = (v || "0.0.0")
    .trim()
    .replace(/^v/i, "")
    .split(".")
    .map((n) => parseInt(n, 10) || 0);
  return [parts[0] || 0, parts[1] || 0, parts[2] || 0];
}

export function compareVersionsDesc(a: string, b: string): number {
  const pa = parseSemver(a);
  const pb = parseSemver(b);
  for (let i = 0; i < 3; i++) {
    if (pb[i] !== pa[i]) return pb[i] - pa[i];
  }
  return 0;
}

/**
 * Reads `/downloads/latest-release.json` bundled in Cloudflare Static Assets and
 * automatically inserts/updates that release + SHA-256 into Supabase `app_releases`.
 * Safe against concurrent requests and non-fatal if Supabase sync fails temporarily.
 */
export async function syncBundledReleaseToSupabase(
  db: SupabaseAdmin,
  env: Env,
  requestUrl: string
): Promise<ReleaseManifest | null> {
  if (!env.ASSETS?.fetch) return null;

  let manifest: ReleaseManifest | null = null;
  try {
    const manifestUrl = new URL("/downloads/latest-release.json", requestUrl);
    const res = await env.ASSETS.fetch(new Request(manifestUrl.toString()));
    if (!res.ok) return null;
    manifest = (await res.json()) as ReleaseManifest;
  } catch {
    return null;
  }

  const version = (manifest?.version || "").trim().replace(/^v/i, "");
  const downloadUrl = (manifest?.download_url || "").trim();
  const sha256 = (manifest?.sha256 || "").trim().toLowerCase();
  if (!version || !downloadUrl) return null;

  try {
    const existing = await db.select<ReleaseManifest>(
      "app_releases",
      `version=eq.${encodeURIComponent(version)}&select=version,download_url,sha256,changelog,is_mandatory,published_at&limit=1`
    );

    if (existing.length === 0) {
      await db.insert("app_releases", {
        version,
        download_url: downloadUrl,
        sha256,
        changelog: (manifest?.changelog || `อัปเดตเวอร์ชัน ${version}`).trim(),
        is_mandatory: Boolean(manifest?.is_mandatory),
        published_at: manifest?.published_at || new Date().toISOString(),
      });
    } else {
      const cur = existing[0];
      const curSha = (cur.sha256 || "").trim().toLowerCase();
      const curUrl = (cur.download_url || "").trim();
      const needsPatch =
        (sha256 && curSha !== sha256) ||
        curUrl !== downloadUrl ||
        (!(cur.changelog || "").trim() && Boolean(manifest?.changelog?.trim()));

      if (needsPatch) {
        const patch: Record<string, unknown> = {
          download_url: downloadUrl,
          published_at: new Date().toISOString(),
        };
        if (sha256) patch.sha256 = sha256;
        if (!(cur.changelog || "").trim() && manifest?.changelog?.trim()) {
          patch.changelog = manifest.changelog.trim();
        }
        await db.update("app_releases", `version=eq.${encodeURIComponent(version)}`, patch);
      }
    }
  } catch {
    // Non-fatal: still return manifest so downloads never break even if DB write fails
  }

  return manifest;
}

const RELEASE_CACHE_TTL_MS = 10 * 60 * 1000;
let cachedRelease: ReleaseManifest | null = null;
let cachedReleaseExpiresAt = 0;

export async function getSyncedLatestRelease(
  db: SupabaseAdmin,
  env: Env,
  requestUrl: string
): Promise<ReleaseManifest | null> {
  const now = Date.now();
  if (cachedRelease && now < cachedReleaseExpiresAt) {
    return cachedRelease;
  }

  const manifest = await syncBundledReleaseToSupabase(db, env, requestUrl);
  const rows = await db.select<ReleaseManifest>(
    "app_releases",
    "select=version,download_url,sha256,changelog,is_mandatory,published_at&order=published_at.desc&limit=10"
  );
  let latest: ReleaseManifest | null = manifest;
  if (rows.length > 0) {
    rows.sort((a, b) => compareVersionsDesc(a.version || "", b.version || ""));
    latest = rows[0];
  }

  if (latest) {
    cachedRelease = latest;
    cachedReleaseExpiresAt = now + RELEASE_CACHE_TTL_MS;
  }
  return latest;
}
