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
  displayName?: string | null;
  isAdmin: boolean;
  isVip?: boolean;
  onLogout: () => void;
}

export function Navbar({ route, navigate, userEmail, displayName, isAdmin, isVip = false, onLogout }: NavbarProps) {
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
          <a
            href="https://discord.gg/uqB98J8DM"
            target="_blank"
            rel="noopener noreferrer"
            className="flex items-center gap-1.5 rounded-lg bg-[#5865F2]/20 px-3 py-1.5 text-sm font-medium text-[#A5B4FC] ring-1 ring-[#5865F2]/40 transition hover:bg-[#5865F2] hover:text-white"
            title="เข้า Discord ร้านค้า & ชุมชน"
          >
            <svg className="h-4 w-4 fill-current" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994.021-.041.001-.09-.041-.106a13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.028zM8.02 15.33c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.956-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.956 2.418-2.157 2.418zm7.975 0c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.955-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.946 2.418-2.157 2.418z" />
            </svg>
            Discord
          </a>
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
                  className="max-w-[160px] truncate text-xs font-medium text-slate-200"
                  title={displayName || "สมาชิก"}
                >
                  {displayName || "สมาชิก"}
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
