import { supabase } from "./supabase";

const STORAGE_KEY = "rbx_desktop_oauth_handoff";

export interface DesktopHandoffTarget {
  port: number;
  state: string;
  createdAt?: number;
}

export function captureDesktopParamsFromUrl(): DesktopHandoffTarget | null {
  try {
    const sp = new URLSearchParams(window.location.search);
    const rawPort = (sp.get("desktop_port") || "").trim();
    const rawState = (sp.get("desktop_state") || "").trim();
    if (!rawPort || !rawState) {
      return getPendingDesktopTarget();
    }
    if (!/^\d{4,5}$/.test(rawPort)) return null;
    const port = Number(rawPort);
    if (!Number.isInteger(port) || port < 1024 || port > 65535) return null;
    if (!/^[A-Za-z0-9_-]{16,128}$/.test(rawState)) return null;

    const target: DesktopHandoffTarget = { port, state: rawState, createdAt: Date.now() };
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(target));
    return target;
  } catch {
    return null;
  }
}

export function getPendingDesktopTarget(): DesktopHandoffTarget | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<DesktopHandoffTarget>;
    if (
      typeof parsed.port === "number" &&
      parsed.port >= 1024 &&
      parsed.port <= 65535 &&
      typeof parsed.state === "string" &&
      /^[A-Za-z0-9_-]{16,128}$/.test(parsed.state)
    ) {
      if (typeof parsed.createdAt === "number" && Date.now() - parsed.createdAt > 10 * 60_000) {
        clearDesktopTarget();
        return null;
      }
      return { port: parsed.port, state: parsed.state, createdAt: parsed.createdAt };
    }
  } catch {
    // ignore malformed sessionStorage
  }
  return null;
}

export function clearDesktopTarget(): void {
  try {
    sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // ignore
  }
}

export async function tryHandoffDesktopSession(): Promise<{
  attempted: boolean;
  ok: boolean;
  email?: string;
  error?: string;
}> {
  const target = captureDesktopParamsFromUrl();
  if (!target) {
    return { attempted: false, ok: false };
  }

  const { data } = await supabase.auth.getSession();
  const session = data.session;
  if (!session?.access_token || !session?.refresh_token) {
    return { attempted: false, ok: false };
  }

  try {
    const res = await fetch(`http://127.0.0.1:${target.port}/desktop-callback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        state: target.state,
        access_token: session.access_token,
        refresh_token: session.refresh_token,
        email: session.user?.email || "",
      }),
    });
    if (!res.ok) {
      const msg = await res.text().catch(() => `HTTP ${res.status}`);
      return { attempted: true, ok: false, error: msg };
    }
    clearDesktopTarget();
    return {
      attempted: true,
      ok: true,
      email: session.user?.email || "",
    };
  } catch {
    clearDesktopTarget();
    return {
      attempted: true,
      ok: false,
      error: "พอร์ตรับ Session บนโปรแกรมปิดอยู่หรือถูกบล็อกโดยเบราว์เซอร์",
    };
  }
}
