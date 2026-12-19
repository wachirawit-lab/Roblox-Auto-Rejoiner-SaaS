import { useEffect, useState } from "react";
import { ArrowLeft, CheckCircle2, KeyRound, Mail } from "lucide-react";
import { getPublicOrigin, supabase } from "../lib/supabase";
import type { RouteName } from "../components/Navbar";

interface AuthPageProps {
  mode: "login" | "register" | "forgot-password" | "reset-password";
  navigate: (r: RouteName, search?: string) => void;
  onSuccess: () => Promise<void> | void;
}

function translateAuthError(raw: string): string {
  const msg = raw || "";
  const lower = msg.toLowerCase();
  if (lower.includes("user already registered") || lower.includes("already exists")) {
    return "อีเมลนี้ถูกสมัครใช้งานแล้ว กรุณาเข้าสู่ระบบหรือใช้อีเมลอื่น";
  }
  if (lower.includes("database error saving new user")) {
    return "ชื่อผู้ใช้หรืออีเมลนี้ถูกใช้งานแล้ว กรุณาลองใช้ชื่อหรืออีเมลอื่น";
  }
  if (lower.includes("invalid login credentials")) {
    return "อีเมลหรือรหัสผ่านไม่ถูกต้อง";
  }
  if (lower.includes("email not confirmed")) {
    return "กรุณากดยืนยันอีเมลก่อนเข้าสู่ระบบ";
  }
  if (lower.includes("password should be at least")) {
    return "รหัสผ่านต้องมีอย่างน้อย 6 ตัวอักษร";
  }
  if (lower.includes("new password should be different")) {
    return "รหัสผ่านใหม่ต้องไม่ซ้ำกับรหัสผ่านเดิม";
  }
  if (lower.includes("unsupported provider") || lower.includes("provider is not enabled")) {
    return "ระบบยังไม่ได้เปิดใช้งาน Google Login ใน Supabase (กรุณาเปิด Google Provider ใน Supabase Auth)";
  }
  if (lower.includes("otp_expired") || lower.includes("expired") || lower.includes("invalid link")) {
    return "ลิงก์ตั้งรหัสผ่านใหม่หมดอายุหรือถูกใช้งานไปแล้ว กรุณาขอลิงก์ใหม่อีกครั้ง";
  }
  if (lower.includes("rate limit") || lower.includes("too many requests") || lower.includes("email rate limit")) {
    return "ส่งอีเมลบ่อยเกินไป กรุณารอสักครู่แล้วลองใหม่อีกครั้ง";
  }
  if (lower.includes("access_denied")) {
    return "ยกเลิกการเข้าสู่ระบบด้วย Gmail (Google)";
  }
  return msg || "ดำเนินการไม่สำเร็จ";
}

function GoogleIcon() {
  return (
    <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#EA4335"
        d="M12 10.2v3.92h5.45c-.24 1.26-.96 2.33-2.04 3.04l3.3 2.56c1.92-1.77 3.03-4.38 3.03-7.48 0-.72-.06-1.41-.19-2.04H12z"
      />
      <path
        fill="#4285F4"
        d="M12 22c2.75 0 5.06-.91 6.75-2.46l-3.3-2.56c-.91.61-2.08.98-3.45.98-2.65 0-4.9-1.79-5.7-4.2H2.89v2.64C4.57 19.74 8.01 22 12 22z"
      />
      <path
        fill="#FBBC05"
        d="M6.3 13.76A5.98 5.98 0 0 1 5.98 12c0-.61.11-1.21.32-1.76V7.6H2.89A9.98 9.98 0 0 0 2 12c0 1.61.39 3.14 1.09 4.4l3.21-2.64z"
      />
      <path
        fill="#34A853"
        d="M12 6.04c1.5 0 2.84.52 3.9 1.53l2.92-2.92C17.05 3.01 14.74 2 12 2 8.01 2 4.57 4.26 2.89 7.6l3.41 2.64c.8-2.41 3.05-4.2 5.7-4.2z"
      />
    </svg>
  );
}

export function AuthPage({ mode, navigate, onSuccess }: AuthPageProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [loading, setLoading] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const [error, setError] = useState("");
  const [infoMessage, setInfoMessage] = useState("");
  const [hasRecoverySession, setHasRecoverySession] = useState(false);
  const [checkingRecovery, setCheckingRecovery] = useState(mode === "reset-password");

  useEffect(() => {
    setError("");
    setInfoMessage("");

    // Surface OAuth or recovery errors passed back in query/hash
    const searchParams = new URLSearchParams(window.location.search);
    const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    const urlErr =
      searchParams.get("error_description") ||
      hashParams.get("error_description") ||
      searchParams.get("error") ||
      hashParams.get("error");

    if (urlErr) {
      setError(translateAuthError(urlErr));
      window.history.replaceState({}, "", window.location.pathname);
    }

    if (mode !== "reset-password") {
      setCheckingRecovery(false);
      return;
    }

    let cancelled = false;
    setCheckingRecovery(true);

    async function checkSession() {
      const tokenHash = searchParams.get("token_hash");
      const otpType = (searchParams.get("type") || "recovery") as "recovery" | "email" | "signup" | "magiclink";

      if (tokenHash) {
        const { data: verifyData, error: verifyErr } = await supabase.auth.verifyOtp({
          token_hash: tokenHash,
          type: otpType,
        });
        window.history.replaceState({}, "", window.location.pathname);
        if (!cancelled) {
          if (verifyErr) {
            setError(translateAuthError(verifyErr.message));
            setHasRecoverySession(false);
          } else {
            setHasRecoverySession(Boolean(verifyData.session));
          }
          setCheckingRecovery(false);
        }
        return;
      }

      const { data } = await supabase.auth.getSession();
      if (!cancelled) {
        setHasRecoverySession(Boolean(data.session));
        setCheckingRecovery(false);
      }
    }

    // Check immediately for ?token_hash= or wait briefly if PKCE ?code= exchange is still finishing
    const delayMs = searchParams.get("token_hash") ? 0 : 250;
    const timer = setTimeout(checkSession, delayMs);
    const { data: sub } = supabase.auth.onAuthStateChange((event, session) => {
      if (cancelled) return;
      if (event === "PASSWORD_RECOVERY" || session) {
        setHasRecoverySession(Boolean(session));
        setCheckingRecovery(false);
      }
    });

    return () => {
      cancelled = true;
      clearTimeout(timer);
      sub.subscription.unsubscribe();
    };
  }, [mode]);

  async function handleGoogleAuth() {
    setError("");
    setInfoMessage("");
    const publicOrigin = getPublicOrigin();
    if (!publicOrigin) {
      setError(
        "ห้ามใช้ localhost หรือ 127.0.0.1 ในลิงก์เข้าสู่ระบบ กรุณาเปิดผ่าน URL เว็บไซต์จริงหรือตั้งค่า SITE_URL ใน Cloudflare"
      );
      return;
    }
    setGoogleLoading(true);
    try {
      const { error: oauthErr } = await supabase.auth.signInWithOAuth({
        provider: "google",
        options: {
          redirectTo: `${publicOrigin}/dashboard`,
        },
      });
      if (oauthErr) throw oauthErr;
    } catch (err) {
      setError(translateAuthError((err as Error).message));
      setGoogleLoading(false);
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setInfoMessage("");
    setLoading(true);
    try {
      const cleanEmail = email.trim().toLowerCase();

      if (mode === "forgot-password") {
        const apiRes = await fetch("/api/auth/forgot-password", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email: cleanEmail }),
        });
        const apiData = (await apiRes.json().catch(() => ({}))) as {
          ok?: boolean;
          mode?: "website_email" | "supabase_recover";
          site_origin?: string;
          message?: string;
          error?: string;
        };
        if (!apiRes.ok || !apiData.ok) {
          throw new Error(apiData.error || "ไม่สามารถส่งลิงก์ตั้งรหัสผ่านใหม่ได้");
        }

        if (apiData.mode === "website_email") {
          setInfoMessage(
            apiData.message ||
              `ส่งอีเมลพร้อมลิงก์ตั้งรหัสผ่านใหม่จากเว็บไซต์ไปที่ ${cleanEmail} แล้ว กรุณาตรวจสอบกล่องข้อความ (รวมถึง Spam / จดหมายขยะ)`
          );
          return;
        }

        const publicOrigin = apiData.site_origin || getPublicOrigin();
        if (!publicOrigin) {
          throw new Error(
            "ห้ามใช้ localhost หรือ 127.0.0.1 ในลิงก์ยืนยัน กรุณาเปิดผ่าน URL เว็บไซต์จริงหรือตั้งค่า SITE_URL ใน Cloudflare"
          );
        }

        const { error: resetErr } = await supabase.auth.resetPasswordForEmail(cleanEmail, {
          redirectTo: `${publicOrigin}/reset-password`,
        });
        if (resetErr) throw resetErr;
        setInfoMessage(
          `ส่งลิงก์ตั้งรหัสผ่านใหม่ไปที่ ${cleanEmail} (${publicOrigin}/reset-password) แล้ว กรุณาตรวจสอบกล่องข้อความ (รวมถึง Spam / จดหมายขยะ)`
        );
        return;
      }

      if (mode === "reset-password") {
        if (password.length < 6) {
          setError("รหัสผ่านใหม่ต้องมีอย่างน้อย 6 ตัวอักษร");
          return;
        }
        if (password !== confirmPassword) {
          setError("รหัสผ่านใหม่และการยืนยันรหัสผ่านไม่ตรงกัน");
          return;
        }
        const { error: updErr } = await supabase.auth.updateUser({ password });
        if (updErr) throw updErr;
        setInfoMessage("ตั้งรหัสผ่านใหม่สำเร็จ! กำลังเข้าสู่หน้าแดชบอร์ด...");
        await onSuccess();
        navigate("dashboard");
        return;
      }

      if (mode === "register") {
        const cleanUsername = displayName.trim();
        if (cleanUsername.length < 2) {
          setError("กรุณากรอกชื่อผู้ใช้ (Username) อย่างน้อย 2 ตัวอักษร");
          return;
        }

        // Create already-confirmed user on server (no email verification needed) + duplicate check
        const regRes = await fetch("/api/auth/register", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            username: cleanUsername,
            email: cleanEmail,
            password,
          }),
        });
        const regData = (await regRes.json().catch(() => ({}))) as {
          ok?: boolean;
          error?: string;
        };
        if (!regRes.ok || !regData.ok) {
          throw new Error(regData.error || "สมัครสมาชิกไม่สำเร็จ");
        }

        // Auto-login immediately right after registration!
        const { error: signInErr } = await supabase.auth.signInWithPassword({
          email: cleanEmail,
          password,
        });
        if (signInErr) throw signInErr;
        await onSuccess();
        navigate("dashboard");
        return;
      } else {
        const { error: err } = await supabase.auth.signInWithPassword({
          email: cleanEmail,
          password,
        });
        if (err) throw err;
        await onSuccess();
        const curPath = window.location.pathname.replace(/\/+$/, "");
        if (curPath === "/verify" || curPath === "/monitor") {
          navigate(curPath === "/verify" ? "verify" : "monitor", window.location.search);
        } else {
          navigate("dashboard");
        }
      }
    } catch (err) {
      setError(translateAuthError((err as Error).message));
    } finally {
      setLoading(false);
    }
  }

  const title =
    mode === "login"
      ? "เข้าสู่ระบบสมาชิก"
      : mode === "register"
        ? "สมัครสมาชิกใหม่"
        : mode === "forgot-password"
          ? "ลืมรหัสผ่านใช่ไหม?"
          : "ตั้งรหัสผ่านใหม่";

  const subtitle =
    mode === "login"
      ? "จัดการ License Key, เติมวันใช้งาน และดาวน์โหลดเวอร์ชันล่าสุด"
      : mode === "register"
        ? "สร้างบัญชีเพื่อรับ License Key และเติมวันใช้งานผ่าน PromptPay"
        : mode === "forgot-password"
          ? "กรอกอีเมลที่ใช้สมัครสมาชิก ระบบจะส่งลิงก์ตั้งรหัสผ่านใหม่ให้ทางอีเมล"
          : "กรอกรหัสผ่านใหม่ที่ต้องการใช้งานสำหรับบัญชีของคุณ";

  return (
    <div className="mx-auto max-w-md px-4 py-14">
      <div className="rounded-2xl border border-slate-800 bg-[#151922] p-7 shadow-2xl">
        <h1 className="text-xl font-bold text-white">{title}</h1>
        <p className="mt-1 text-sm text-slate-400">{subtitle}</p>

        {error && (
          <div className="mt-4 rounded-xl border border-red-500/40 bg-red-500/10 px-3.5 py-2.5 text-sm text-red-300">
            {error}
          </div>
        )}

        {infoMessage && (
          <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-3.5 py-3 text-sm text-emerald-300">
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
            <div>{infoMessage}</div>
          </div>
        )}

        {/* Google / Gmail OAuth Button on Login & Register */}
        {(mode === "login" || mode === "register") && (
          <>
            <button
              type="button"
              disabled={googleLoading || loading}
              onClick={handleGoogleAuth}
              className="mt-5 flex w-full items-center justify-center gap-2.5 rounded-xl border border-slate-700 bg-white px-4 py-2.5 text-sm font-bold text-slate-900 shadow-sm transition hover:bg-slate-100 disabled:opacity-50 cursor-pointer"
            >
              <GoogleIcon />
              {googleLoading
                ? "กำลังเชื่อมต่อ Google..."
                : mode === "login"
                  ? "เข้าสู่ระบบด้วย Gmail (Google)"
                  : "สมัคร / เข้าใช้งานด้วย Gmail (Google)"}
            </button>

            <div className="my-5 flex items-center gap-3 text-xs text-slate-500">
              <div className="h-px flex-1 bg-slate-800" />
              <span>หรือใช้อีเมลและรหัสผ่าน</span>
              <div className="h-px flex-1 bg-slate-800" />
            </div>
          </>
        )}

        {mode === "reset-password" && !checkingRecovery && !hasRecoverySession ? (
          <div className="mt-5 space-y-4">
            <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-3.5 text-xs leading-relaxed text-amber-200">
              ไม่พบสิทธิ์การตั้งรหัสผ่านใหม่ หรือลิงก์จากอีเมลหมดอายุแล้ว กรุณากดปุ่มด้านล่างเพื่อขอลิงก์ตั้งรหัสผ่านใหม่อีกครั้ง
            </div>
            <button
              type="button"
              onClick={() => navigate("forgot-password")}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 py-2.5 text-sm font-bold text-white transition hover:bg-blue-500 cursor-pointer"
            >
              <Mail className="h-4 w-4" /> ขอลิงก์ตั้งรหัสผ่านใหม่
            </button>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className={mode === "forgot-password" || mode === "reset-password" ? "mt-5 space-y-4" : "space-y-4"}>
            {mode === "register" && (
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-300">
                  ชื่อผู้ใช้ (Username)
                </label>
                <input
                  type="text"
                  required
                  minLength={2}
                  maxLength={32}
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="เช่น wachirawit (ห้ามซ้ำกับผู้อื่น)"
                  className="w-full rounded-xl border border-slate-700 bg-[#0f1219] px-3.5 py-2.5 text-sm text-white outline-none focus:border-blue-500"
                />
              </div>
            )}

            {mode !== "reset-password" && (
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-300">อีเมล</label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@gmail.com"
                  className="w-full rounded-xl border border-slate-700 bg-[#0f1219] px-3.5 py-2.5 text-sm text-white outline-none focus:border-blue-500"
                />
              </div>
            )}

            {(mode === "login" || mode === "register") && (
              <div>
                <div className="mb-1 flex items-center justify-between">
                  <label className="block text-xs font-semibold text-slate-300">รหัสผ่าน</label>
                  {mode === "login" && (
                    <button
                      type="button"
                      onClick={() => navigate("forgot-password")}
                      className="text-xs font-semibold text-blue-400 hover:text-blue-300 hover:underline cursor-pointer"
                    >
                      ลืมรหัสผ่าน?
                    </button>
                  )}
                </div>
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
            )}

            {mode === "reset-password" && (
              <>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-300">รหัสผ่านใหม่</label>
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
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-300">ยืนยันรหัสผ่านใหม่</label>
                  <input
                    type="password"
                    required
                    minLength={6}
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="กรอกรหัสผ่านใหม่อีกครั้ง"
                    className="w-full rounded-xl border border-slate-700 bg-[#0f1219] px-3.5 py-2.5 text-sm text-white outline-none focus:border-blue-500"
                  />
                </div>
              </>
            )}

            <button
              type="submit"
              disabled={loading || googleLoading || checkingRecovery}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 py-2.5 text-sm font-bold text-white transition hover:bg-blue-500 disabled:opacity-50 cursor-pointer"
            >
              {mode === "forgot-password" && <Mail className="h-4 w-4" />}
              {mode === "reset-password" && <KeyRound className="h-4 w-4" />}
              {checkingRecovery
                ? "กำลังตรวจสอบลิงก์..."
                : loading
                  ? "กำลังดำเนินการ..."
                  : mode === "login"
                    ? "เข้าสู่ระบบ"
                    : mode === "register"
                      ? "สมัครสมาชิก"
                      : mode === "forgot-password"
                        ? "ส่งลิงก์ตั้งรหัสผ่านใหม่ทางอีเมล"
                        : "บันทึกรหัสผ่านใหม่"}
            </button>
          </form>
        )}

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
          ) : mode === "register" ? (
            <>
              มีบัญชีอยู่แล้ว?{" "}
              <button
                onClick={() => navigate("login")}
                className="font-semibold text-blue-400 hover:underline cursor-pointer"
              >
                เข้าสู่ระบบ
              </button>
            </>
          ) : (
            <button
              onClick={() => navigate("login")}
              className="inline-flex items-center gap-1 font-semibold text-blue-400 hover:underline cursor-pointer"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> กลับไปหน้าเข้าสู่ระบบ
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
