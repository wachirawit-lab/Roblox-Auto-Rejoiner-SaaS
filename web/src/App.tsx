import { useEffect, useState } from "react";
import { Navbar, type RouteName } from "./components/Navbar";
import { apiFetch } from "./lib/api";
import { captureDesktopParamsFromUrl, tryHandoffDesktopSession } from "./lib/desktopAuth";
import { ensureSupabaseReady, isSupabaseConfigured, supabase } from "./lib/supabase";
import { AdminPage } from "./pages/AdminPage";
import { AuthPage } from "./pages/AuthPage";
import { DashboardPage } from "./pages/DashboardPage";
import { FarmMonitorPage } from "./pages/FarmMonitorPage";
import { VerifyPage } from "./pages/VerifyPage";
import { GuidePage } from "./pages/GuidePage";
import { LandingPage } from "./pages/LandingPage";
import { TopupPage } from "./pages/TopupPage";

interface TgWebApp {
  initData?: string;
  initDataUnsafe?: { start_param?: string };
  ready?: () => void;
  expand?: () => void;
  close?: () => void;
}

function getTelegramWebApp(): TgWebApp | null {
  const w = window as unknown as { Telegram?: { WebApp?: TgWebApp } };
  return w?.Telegram?.WebApp || null;
}

function getInitialTgStartSession(): string {
  const params = new URLSearchParams(window.location.search);
  const raw = (
    params.get("tgWebAppStartParam") ||
    getTelegramWebApp()?.initDataUnsafe?.start_param ||
    ""
  ).trim();
  if (raw.startsWith("s_") && raw.length > 2) {
    return raw.slice(2);
  }
  return "";
}

function routeFromPath(): RouteName {
  const p = window.location.pathname.replace(/\/+$/, "") || "/";
  if (p === "/guide") return "guide";
  if (p === "/login") return "login";
  if (p === "/register") return "register";
  if (p === "/forgot-password") return "forgot-password";
  if (p === "/reset-password") return "reset-password";
  if (p === "/dashboard") return "dashboard";
  if (p === "/monitor") return "monitor";
  if (p === "/verify") return "verify";
  if (p === "/topup") return "topup";
  if (p === "/admin") return "admin";
  if (getInitialTgStartSession() || new URLSearchParams(window.location.search).get("tg") === "1") {
    return "verify";
  }
  return "home";
}

export function App() {
  const [route, setRoute] = useState<RouteName>(routeFromPath);
  const [ready, setReady] = useState<boolean>(isSupabaseConfigured);
  const [configured, setConfigured] = useState<boolean>(isSupabaseConfigured);
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const [displayName, setDisplayName] = useState<string | null>(null);
  const [isAdmin, setIsAdmin] = useState(false);
  const [isVip, setIsVip] = useState(false);
  const [vipExpiresAt, setVipExpiresAt] = useState<string | null>(null);
  const [desktopNotice, setDesktopNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [isTgMiniApp, setIsTgMiniApp] = useState<boolean>(() => {
    const params = new URLSearchParams(window.location.search);
    return Boolean(getTelegramWebApp()?.initData) || params.get("tg") === "1" || Boolean(params.get("tgWebAppStartParam"));
  });

  function navigate(target: RouteName, search = "") {
    const path = target === "home" ? "/" : `/${target}`;
    window.history.pushState({}, "", `${path}${search}`);
    setRoute(target);
  }

  async function refreshSession() {
    const { data } = await supabase.auth.getSession();
    const email = data.session?.user?.email || null;
    const meta = (data.session?.user?.user_metadata || {}) as Record<string, unknown>;
    const metaName = String(
      meta.display_name || meta.username || meta.full_name || meta.name || ""
    ).trim();
    setUserEmail(email);
    if (metaName) setDisplayName(metaName);
    if (email) {
      let resolvedName = metaName;
      try {
        const me = await apiFetch<{
          profile: { role: string; display_name?: string | null };
          is_vip?: boolean;
          vip_expires_at?: string | null;
        }>("/api/license/me");
        const adminFlag = me.profile?.role === "admin";
        const profName = String(me.profile?.display_name || "").trim();
        if (profName) {
          resolvedName = profName;
          setDisplayName(profName);
        }
        setIsAdmin(adminFlag);
        setIsVip(adminFlag || Boolean(me.is_vip));
        setVipExpiresAt(me.vip_expires_at || null);
      } catch {
        setIsAdmin(false);
        setIsVip(false);
        setVipExpiresAt(null);
      }
      const handoff = await tryHandoffDesktopSession();
      if (handoff.attempted) {
        if (handoff.ok) {
          setDesktopNotice({
            ok: true,
            text: `เชื่อมต่อบัญชี ${resolvedName || "สมาชิก"} เข้าสู่โปรแกรม SAAS - Roblox Smart Auto-rejoin & Account System เรียบร้อยแล้ว! คุณสามารถปิดแท็บนี้แล้วกลับไปใช้งานที่ตัวโปรแกรมได้ทันที`,
          });
        } else {
          setDesktopNotice({
            ok: false,
            text: `เข้าสู่ระบบบนเว็บสำเร็จ แต่ส่ง Session กลับไปยังโปรแกรมไม่ได้ (${handoff.error || "พอร์ตปิดอยู่"}) — สามารถ Login ด้วยอีเมล/รหัสผ่านในหน้าโปรแกรมโดยตรงได้ทันที`,
          });
        }
      }
    } else {
      setDisplayName(null);
      setIsAdmin(false);
      setIsVip(false);
      setVipExpiresAt(null);
    }
  }

  useEffect(() => {
    const tgApp = getTelegramWebApp();
    if (tgApp) {
      try {
        tgApp.ready?.();
        tgApp.expand?.();
        if (tgApp.initData) setIsTgMiniApp(true);
      } catch {
        // Ignore outside Telegram
      }
    }
    const tgSid = getInitialTgStartSession();
    if (tgSid) {
      navigate("verify", `?session=${encodeURIComponent(tgSid)}&tg=1`);
    }
    captureDesktopParamsFromUrl();
    let unsub: (() => void) | null = null;
    ensureSupabaseReady().then((ok) => {
      setConfigured(ok);
      setReady(true);
      if (ok) {
        refreshSession();
        const { data: sub } = supabase.auth.onAuthStateChange((event) => {
          refreshSession();
          if (event === "PASSWORD_RECOVERY") {
            navigate("reset-password");
          }
        });
        unsub = () => sub.subscription.unsubscribe();
      }
    });
    const onPop = () => setRoute(routeFromPath());
    window.addEventListener("popstate", onPop);
    return () => {
      if (unsub) unsub();
      window.removeEventListener("popstate", onPop);
    };
  }, []);

  async function handleLogout() {
    await supabase.auth.signOut();
    setUserEmail(null);
    setDisplayName(null);
    setIsAdmin(false);
    setIsVip(false);
    setVipExpiresAt(null);
    navigate("home");
  }

  return (
    <div className="min-h-screen bg-[#0f1117] text-slate-100">
      {!(isTgMiniApp && route === "verify") && (
        <Navbar
          route={route}
          navigate={navigate}
          userEmail={userEmail}
          displayName={displayName}
          isAdmin={isAdmin}
          isVip={isVip}
          onLogout={handleLogout}
        />
      )}

      {ready && !configured && (
        <div className="mx-auto max-w-5xl px-4 pt-4">
          <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
            โหมดพรีวิว: กรุณาตั้งค่า <code>VITE_SB_URL</code> และ <code>VITE_SB_KEY</code> ใน Cloudflare Runtime หรือ Build variables
          </div>
        </div>
      )}

      {desktopNotice && (
        <div className="mx-auto max-w-5xl px-4 pt-4">
          <div
            className={`rounded-xl border px-4 py-3 text-sm font-medium ${
              desktopNotice.ok
                ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-200"
                : "border-amber-500/50 bg-amber-500/15 text-amber-200"
            }`}
          >
            {desktopNotice.text}
          </div>
        </div>
      )}

      {!ready ? (
        <div className="mx-auto max-w-md px-4 py-20 text-center text-sm text-slate-400">
          กำลังเชื่อมต่อระบบ...
        </div>
      ) : (
        <>
          {route === "home" && <LandingPage navigate={navigate} isLoggedIn={Boolean(userEmail)} />}
          {route === "guide" && <GuidePage navigate={navigate} isLoggedIn={Boolean(userEmail)} />}
          {route === "login" && <AuthPage mode="login" navigate={navigate} onSuccess={refreshSession} />}
          {route === "register" && <AuthPage mode="register" navigate={navigate} onSuccess={refreshSession} />}
          {route === "forgot-password" && (
            <AuthPage mode="forgot-password" navigate={navigate} onSuccess={refreshSession} />
          )}
          {route === "reset-password" && (
            <AuthPage mode="reset-password" navigate={navigate} onSuccess={refreshSession} />
          )}
          {route === "dashboard" &&
            (userEmail ? (
              <DashboardPage navigate={navigate} />
            ) : (
              <AuthPage mode="login" navigate={navigate} onSuccess={refreshSession} />
            ))}
          {route === "monitor" &&
            (userEmail ? (
              <FarmMonitorPage navigate={navigate} isVip={isVip || isAdmin} isAdmin={isAdmin} vipExpiresAt={vipExpiresAt} />
            ) : (
              <AuthPage mode="login" navigate={navigate} onSuccess={refreshSession} />
            ))}
          {route === "verify" &&
            (userEmail ? (
              <VerifyPage navigate={navigate} isVip={isVip || isAdmin} isAdmin={isAdmin} />
            ) : (
              <AuthPage mode="login" navigate={navigate} onSuccess={refreshSession} />
            ))}
          {route === "topup" &&
            (userEmail ? (
              <TopupPage navigate={navigate} />
            ) : (
              <AuthPage mode="login" navigate={navigate} onSuccess={refreshSession} />
            ))}
          {route === "admin" &&
            (isAdmin ? (
              <AdminPage />
            ) : (
              <div className="mx-auto max-w-md px-4 py-16 text-center text-sm text-slate-400">
                หน้านี้สำหรับผู้ดูแลระบบ (Admin) เท่านั้น
              </div>
            ))}
        </>
      )}
    </div>
  );
}
