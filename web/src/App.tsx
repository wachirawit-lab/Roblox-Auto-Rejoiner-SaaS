import { useEffect, useState } from "react";
import { Navbar, type RouteName } from "./components/Navbar";
import { apiFetch } from "./lib/api";
import { isSupabaseConfigured, supabase } from "./lib/supabase";
import { AdminPage } from "./pages/AdminPage";
import { AuthPage } from "./pages/AuthPage";
import { DashboardPage } from "./pages/DashboardPage";
import { LandingPage } from "./pages/LandingPage";
import { TopupPage } from "./pages/TopupPage";

function routeFromPath(): RouteName {
  const p = window.location.pathname.replace(/\/+$/, "") || "/";
  if (p === "/login") return "login";
  if (p === "/register") return "register";
  if (p === "/dashboard") return "dashboard";
  if (p === "/topup") return "topup";
  if (p === "/admin") return "admin";
  return "home";
}

export function App() {
  const [route, setRoute] = useState<RouteName>(routeFromPath);
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const [isAdmin, setIsAdmin] = useState(false);

  function navigate(target: RouteName) {
    const path = target === "home" ? "/" : `/${target}`;
    window.history.pushState({}, "", path);
    setRoute(target);
  }

  async function refreshSession() {
    const { data } = await supabase.auth.getSession();
    const email = data.session?.user?.email || null;
    setUserEmail(email);
    if (email) {
      try {
        const me = await apiFetch<{ profile: { role: string } }>("/api/license/me");
        setIsAdmin(me.profile?.role === "admin");
      } catch {
        setIsAdmin(false);
      }
    } else {
      setIsAdmin(false);
    }
  }

  useEffect(() => {
    refreshSession();
    const { data: sub } = supabase.auth.onAuthStateChange(() => {
      refreshSession();
    });
    const onPop = () => setRoute(routeFromPath());
    window.addEventListener("popstate", onPop);
    return () => {
      sub.subscription.unsubscribe();
      window.removeEventListener("popstate", onPop);
    };
  }, []);

  async function handleLogout() {
    await supabase.auth.signOut();
    setUserEmail(null);
    setIsAdmin(false);
    navigate("home");
  }

  return (
    <div className="min-h-screen bg-[#0f1117] text-slate-100">
      <Navbar
        route={route}
        navigate={navigate}
        userEmail={userEmail}
        isAdmin={isAdmin}
        onLogout={handleLogout}
      />

      {!isSupabaseConfigured && (
        <div className="mx-auto max-w-5xl px-4 pt-4">
          <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
            โหมดพรีวิว: กรุณาตั้งค่า <code>VITE_SUPABASE_URL</code> และ <code>VITE_SUPABASE_ANON_KEY</code> ใน Cloudflare Pages Environment Variables
          </div>
        </div>
      )}

      {route === "home" && <LandingPage navigate={navigate} isLoggedIn={Boolean(userEmail)} />}
      {route === "login" && <AuthPage mode="login" navigate={navigate} onSuccess={refreshSession} />}
      {route === "register" && <AuthPage mode="register" navigate={navigate} onSuccess={refreshSession} />}
      {route === "dashboard" &&
        (userEmail ? (
          <DashboardPage navigate={navigate} />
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
    </div>
  );
}
