import { getCfg, type Env } from "./types";

/**
 * Lightweight, 100% Workers-native Supabase PostgREST + Auth REST client using Service Role key.
 */
export class SupabaseAdmin {
  private readonly baseUrl: string;
  private readonly serviceKey: string;

  constructor(env: Env) {
    const cfg = getCfg(env);
    this.baseUrl = cfg.supabaseUrl;
    this.serviceKey = cfg.supabaseSecretKey;
  }

  private headers(extra?: Record<string, string>): Record<string, string> {
    const base: Record<string, string> = {
      apikey: this.serviceKey,
      "Content-Type": "application/json",
    };
    // New Supabase sb_secret_* keys authenticate via `apikey` only; legacy JWT keys also use Bearer
    if (!this.serviceKey.startsWith("sb_secret_")) {
      base.Authorization = `Bearer ${this.serviceKey}`;
    }
    return { ...base, ...extra };
  }

  async getUserByJwt(jwt: string): Promise<{ id: string; email: string } | null> {
    const res = await fetch(`${this.baseUrl}/auth/v1/user`, {
      headers: {
        apikey: this.serviceKey,
        Authorization: `Bearer ${jwt}`,
      },
    });
    if (!res.ok) return null;
    const data = (await res.json()) as { id?: string; email?: string };
    if (!data.id || !data.email) return null;
    return { id: data.id, email: data.email };
  }

  async createConfirmedUser(
    email: string,
    password: string,
    displayName: string
  ): Promise<{ id: string; email: string }> {
    const res = await fetch(`${this.baseUrl}/auth/v1/admin/users`, {
      method: "POST",
      headers: this.headers(),
      body: JSON.stringify({
        email,
        password,
        email_confirm: true,
        user_metadata: { display_name: displayName },
      }),
    });
    const raw = (await res.json().catch(() => ({}))) as {
      id?: string;
      email?: string;
      msg?: string;
      message?: string;
      error_description?: string;
      error?: string;
    };
    if (!res.ok || !raw.id) {
      const errMsg = raw.msg || raw.message || raw.error_description || raw.error || `HTTP ${res.status}`;
      throw new Error(errMsg);
    }
    return { id: raw.id, email: raw.email || email };
  }

  async generateRecoveryLink(
    email: string,
    redirectTo: string
  ): Promise<{ hashedToken: string; actionLink: string }> {
    const res = await fetch(`${this.baseUrl}/auth/v1/admin/generate_link`, {
      method: "POST",
      headers: this.headers(),
      body: JSON.stringify({
        type: "recovery",
        email,
        options: { redirect_to: redirectTo },
      }),
    });
    const raw = (await res.json().catch(() => ({}))) as {
      msg?: string;
      message?: string;
      error?: string;
      action_link?: string;
      hashed_token?: string;
      properties?: { action_link?: string; hashed_token?: string };
    };
    const hashedToken = raw.properties?.hashed_token || raw.hashed_token || "";
    const actionLink = raw.properties?.action_link || raw.action_link || "";
    if (!res.ok || !hashedToken) {
      const errMsg = raw.msg || raw.message || raw.error || `HTTP ${res.status}`;
      throw new Error(errMsg);
    }
    return { hashedToken, actionLink };
  }

  async select<T = Record<string, unknown>>(table: string, query: string): Promise<T[]> {
    const res = await fetch(`${this.baseUrl}/rest/v1/${table}?${query}`, {
      headers: this.headers(),
    });
    if (!res.ok) {
      const txt = await res.text();
      throw new Error(`Supabase select ${table} failed (${res.status}): ${txt}`);
    }
    return (await res.json()) as T[];
  }

  async insert<T = Record<string, unknown>>(
    table: string,
    payload: Record<string, unknown> | Record<string, unknown>[]
  ): Promise<T[]> {
    const res = await fetch(`${this.baseUrl}/rest/v1/${table}`, {
      method: "POST",
      headers: this.headers({ Prefer: "return=representation" }),
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const txt = await res.text();
      throw new Error(`Supabase insert ${table} failed (${res.status}): ${txt}`);
    }
    return (await res.json()) as T[];
  }

  async update<T = Record<string, unknown>>(
    table: string,
    query: string,
    payload: Record<string, unknown>
  ): Promise<T[]> {
    const res = await fetch(`${this.baseUrl}/rest/v1/${table}?${query}`, {
      method: "PATCH",
      headers: this.headers({ Prefer: "return=representation" }),
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const txt = await res.text();
      throw new Error(`Supabase update ${table} failed (${res.status}): ${txt}`);
    }
    return (await res.json()) as T[];
  }

  async remove(table: string, query: string): Promise<void> {
    const res = await fetch(`${this.baseUrl}/rest/v1/${table}?${query}`, {
      method: "DELETE",
      headers: this.headers(),
    });
    if (!res.ok) {
      const txt = await res.text();
      throw new Error(`Supabase delete ${table} failed (${res.status}): ${txt}`);
    }
  }
}
