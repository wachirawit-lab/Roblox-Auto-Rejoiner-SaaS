import { Activity, BookOpen, CreditCard, Crown, LayoutDashboard, LogOut, Shield, Sparkles } from "lucide-react";

export type RouteName =
  | "home"
  | "guide"
  | "login"
  | "register"
  | "forgot-password"
  | "reset-password"
  | "dashboard"
  | "monitor"
  | "verify"
  | "topup"
  | "admin";

interface NavbarProps {
  route: RouteName;
  navigate: (r: RouteName) => void;
  userEmail: string | null;
  userId?: string | null;
  isAdmin: boolean;
  isVip?: boolean;
  onLogout: () => void;
}

export function Navbar({ route, navigate, userEmail, userId, isAdmin, isVip = false, onLogout }: NavbarProps) {
  const navBtn = (target: RouteName, label: string, icon: React.ReactNode) => (
    <button
      onClick={() => navigate(target)}
      className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition cursor-pointer ${
        route === target
          ? "bg-blue-600 text-white"
          : "text-slate-300 hover:bg-slate-800 hover:text-white"
      }`}
    >
      {icon}
      {label}
    </button>
  );

  return (
    <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-[#12151d]/90 backdrop-blur">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
        <button
          onClick={() => navigate("home")}
          className="flex items-center gap-2.5 text-left cursor-pointer"
        >
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-cyan-500 font-bold text-white shadow-lg shadow-blue-500/20">
            <Sparkles className="h-5 w-5" />
          </div>
          <div>
            <div className="flex items-center gap-1.5 text-sm font-extrabold tracking-tight text-white">
              <span>SAAS</span>
              <span className="rounded bg-cyan-500/15 px-1.5 py-0.5 text-[10px] font-bold text-cyan-300 ring-1 ring-cyan-500/30">
                ROBLOX BOT
              </span>
            </div>
            <div className="text-[11px] text-slate-400">Roblox Smart Auto-rejoin &amp; Account System</div>
          </div>
        </button>

        <nav className="flex items-center gap-1.5">
          {navBtn("guide", "คู่มือ", <BookOpen className="h-4 w-4" />)}
          {userEmail ? (
            <>
              {navBtn("dashboard", "แดชบอร์ด", <LayoutDashboard className="h-4 w-4" />)}
              {navBtn("monitor", "สถานะฟาร์ม", <Activity className="h-4 w-4" />)}
              {navBtn("topup", "เติมวันใช้งาน", <CreditCard className="h-4 w-4" />)}
              {isAdmin && navBtn("admin", "หลังบ้าน Admin", <Shield className="h-4 w-4" />)}
              <div className="ml-2 hidden items-center gap-2 border-l border-slate-800 pl-3 sm:flex">
                {(isVip || isAdmin) && (
                  <span
                    className="inline-flex items-center gap-1 rounded-full border border-amber-400/40 bg-amber-500/15 px-2 py-0.5 text-[10px] font-bold text-amber-300"
                    title="VIP ใช้ได้ทุกฟีเจอร์"
                  >
                    <Crown className="h-3 w-3" />
                    VIP
                  </span>
                )}
                <span
                  className="max-w-[160px] truncate text-xs font-mono text-slate-300"
                  title={userId || ""}
                >
                  {userId ? `ID: ${userId.slice(0, 8)}…` : "สมาชิก"}
                </span>
                <button
                  onClick={onLogout}
                  title="ออกจากระบบ"
                  className="rounded-lg bg-slate-800 p-1.5 text-slate-300 transition hover:bg-red-600/80 hover:text-white cursor-pointer"
                >
                  <LogOut className="h-4 w-4" />
                </button>
              </div>
            </>
          ) : (
            <>
              <button
                onClick={() => navigate("login")}
                className="rounded-lg px-3.5 py-1.5 text-sm font-medium text-slate-300 transition hover:bg-slate-800 hover:text-white cursor-pointer"
              >
                เข้าสู่ระบบ
              </button>
              <button
                onClick={() => navigate("register")}
                className="rounded-lg bg-blue-600 px-3.5 py-1.5 text-sm font-semibold text-white transition hover:bg-blue-500 cursor-pointer"
              >
                สมัครสมาชิก
              </button>
            </>
          )}
        </nav>
      </div>
    </header>
  );
}
