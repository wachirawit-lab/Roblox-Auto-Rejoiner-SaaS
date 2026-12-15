import { useState } from "react";
import { CheckCircle2 } from "lucide-react";
import { supabase } from "../lib/supabase";
import type { RouteName } from "../components/Navbar";

interface AuthPageProps {
  mode: "login" | "register";
  navigate: (r: RouteName) => void;
  onSuccess: () => Promise<void> | void;
}

export function AuthPage({ mode, navigate, onSuccess }: AuthPageProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [pendingConfirmEmail, setPendingConfirmEmail] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setPendingConfirmEmail(null);
    setLoading(true);
    try {
      const cleanEmail = email.trim();
      if (mode === "register") {
        const { data, error: err } = await supabase.auth.signUp({
          email: cleanEmail,
          password,
          options: {
            data: { display_name: displayName.trim() || cleanEmail.split("@")[0] },
          },
        });
        if (err) throw err;

        // If session returned immediately, or try immediate signIn when Confirm Email is OFF
        if (data.session) {
          await onSuccess();
          navigate("dashboard");
          return;
        }

        const signIn = await supabase.auth.signInWithPassword({
          email: cleanEmail,
          password,
        });
        if (!signIn.error && signIn.data.session) {
          await onSuccess();
          navigate("dashboard");
          return;
        }

        // Supabase still requires email confirmation -> hide signup form cleanly
        setPendingConfirmEmail(cleanEmail);
      } else {
        const { error: err } = await supabase.auth.signInWithPassword({
          email: cleanEmail,
          password,
        });
        if (err) throw err;
        await onSuccess();
        navigate("dashboard");
      }
    } catch (err) {
      setError((err as Error).message || "ดำเนินการไม่สำเร็จ");
    } finally {
      setLoading(false);
    }
  }

  if (pendingConfirmEmail) {
    return (
      <div className="mx-auto max-w-md px-4 py-14">
        <div className="rounded-2xl border border-emerald-500/40 bg-[#151922] p-7 text-center shadow-2xl">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-emerald-500/15 text-emerald-400">
            <CheckCircle2 className="h-7 w-7" />
          </div>
          <h1 className="mt-4 text-xl font-bold text-white">สมัครสมาชิกสำเร็จ!</h1>
          <p className="mt-2 text-sm text-slate-300">
            ระบบได้ส่งลิงก์ยืนยันไปยัง <strong className="text-cyan-300">{pendingConfirmEmail}</strong> แล้ว
            กรุณากดยืนยันในอีเมลแล้วเข้าสู่ระบบได้เลยครับ
          </p>
          <button
            onClick={() => {
              setPendingConfirmEmail(null);
              navigate("login");
            }}
            className="mt-6 w-full rounded-xl bg-blue-600 py-2.5 text-sm font-bold text-white transition hover:bg-blue-500 cursor-pointer"
          >
            ไปหน้าเข้าสู่ระบบ
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-md px-4 py-14">
      <div className="rounded-2xl border border-slate-800 bg-[#151922] p-7 shadow-2xl">
        <h1 className="text-xl font-bold text-white">
          {mode === "login" ? "เข้าสู่ระบบสมาชิก" : "สมัครสมาชิกใหม่"}
        </h1>
        <p className="mt-1 text-sm text-slate-400">
          {mode === "login"
            ? "จัดการ License Key, เติมวันใช้งาน และดาวน์โหลดเวอร์ชันล่าสุด"
            : "สร้างบัญชีเพื่อรับ License Key และเติมวันใช้งานผ่าน PromptPay"}
        </p>

        {error && (
          <div className="mt-4 rounded-xl border border-red-500/40 bg-red-500/10 px-3.5 py-2.5 text-sm text-red-300">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          {mode === "register" && (
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-300">ชื่อที่แสดง</label>
              <input
                type="text"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="เช่น Wachirawit"
                className="w-full rounded-xl border border-slate-700 bg-[#0f1219] px-3.5 py-2.5 text-sm text-white outline-none focus:border-blue-500"
              />
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-300">อีเมล</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="name@example.com"
              className="w-full rounded-xl border border-slate-700 bg-[#0f1219] px-3.5 py-2.5 text-sm text-white outline-none focus:border-blue-500"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-300">รหัสผ่าน</label>
            <input
              type="password"
              required
              minLength={6}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="อย่างน้อย 6 ตัวอักษร"
              className="w-full rounded-xl border border-slate-700 bg-[#0f1219] px-3.5 py-2.5 text-sm text-white outline-none focus:border-blue-500"
            />
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-xl bg-blue-600 py-2.5 text-sm font-bold text-white transition hover:bg-blue-500 disabled:opacity-50 cursor-pointer"
          >
            {loading
              ? "กำลังดำเนินการ..."
              : mode === "login"
                ? "เข้าสู่ระบบ"
                : "สมัครสมาชิก"}
          </button>
        </form>

        <div className="mt-5 text-center text-xs text-slate-400">
          {mode === "login" ? (
            <>
              ยังไม่มีบัญชีใช่ไหม?{" "}
              <button
                onClick={() => navigate("register")}
                className="font-semibold text-blue-400 hover:underline cursor-pointer"
              >
                สมัครสมาชิก
              </button>
            </>
          ) : (
            <>
              มีบัญชีอยู่แล้ว?{" "}
              <button
                onClick={() => navigate("login")}
                className="font-semibold text-blue-400 hover:underline cursor-pointer"
              >
                เข้าสู่ระบบ
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
