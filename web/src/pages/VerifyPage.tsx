import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  CheckCircle2,
  ChevronRight,
  Crown,
  Hand,
  MousePointerClick,
  Move,
  RefreshCw,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import { supabase } from "../lib/supabase";
import type { RouteName } from "../components/Navbar";

interface VerifySessionRow {
  id: string;
  device_id: string;
  device_label: string;
  username: string;
  pid: number | null;
  status: "pending" | "resolved" | "expired" | "closed";
  frame_b64: string;
  frame_w: number;
  frame_h: number;
  frame_seq: number;
  frame_updated_at: string | null;
  expires_at: string;
  updated_at: string;
}

type PointerMode = "hold" | "click" | "drag";

const SESSION_COLS =
  "id,device_id,device_label,username,pid,status,frame_b64,frame_w,frame_h,frame_seq,frame_updated_at,expires_at,updated_at";

const POLL_MS = 1500;

function isMissingVerifyTableErr(err: { code?: string; message?: string } | null): boolean {
  if (!err) return false;
  const msg = `${err.code || ""} ${err.message || ""}`.toLowerCase();
  return (
    msg.includes("pgrst205") ||
    msg.includes("42p01") ||
    msg.includes("could not find the table") ||
    (msg.includes("verify_sessions") && msg.includes("does not exist"))
  );
}

function clamp01(v: number): number {
  return Math.max(0.01, Math.min(0.99, v));
}

export function VerifyPage({
  navigate,
  isVip = false,
  isAdmin = false,
}: {
  navigate: (r: RouteName, search?: string) => void;
  isVip?: boolean;
  isAdmin?: boolean;
}) {
  const hasVip = isVip || isAdmin;
  const tgWebApp = (
    window as unknown as {
      Telegram?: {
        WebApp?: { initData?: string; initDataUnsafe?: { start_param?: string }; close?: () => void };
      };
    }
  )?.Telegram?.WebApp;
  const isTgMiniApp =
    Boolean(tgWebApp?.initData) || new URLSearchParams(window.location.search).get("tg") === "1";
  const pollMs = hasVip ? 900 : POLL_MS;
  const [sessions, setSessions] = useState<VerifySessionRow[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [tableMissing, setTableMissing] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [resolvedBanner, setResolvedBanner] = useState("");
  const [sending, setSending] = useState(false);
  const [mode, setMode] = useState<PointerMode>("hold");
  const [holdingMs, setHoldingMs] = useState<number>(0);
  const [lastHoldMs, setLastHoldMs] = useState<number>(0);
  const [holdAttemptsBySession, setHoldAttemptsBySession] = useState<Record<string, number>>({});
  const [marker, setMarker] = useState<{ x: number; y: number; x2?: number; y2?: number } | null>(null);

  const imgRef = useRef<HTMLImageElement | null>(null);
  const dragStartRef = useRef<{ x: number; y: number; ts: number } | null>(null);
  const holdTimerRef = useRef<number | null>(null);
  const isVisibleRef = useRef<boolean>(typeof document !== "undefined" ? !document.hidden : true);
  const initialQueryAppliedRef = useRef(false);
  const hadSelectedRef = useRef<{ id: string; username: string } | null>(null);
  const interactedSessionIdsRef = useRef<Set<string>>(new Set());

  const fetchSessions = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      const { data, error: sbErr } = await supabase
        .from("verify_sessions")
        .select(SESSION_COLS)
        .eq("status", "pending")
        .order("updated_at", { ascending: false })
        .limit(25);

      if (sbErr) {
        if (isMissingVerifyTableErr(sbErr)) {
          setTableMissing(true);
          setError("");
          return;
        }
        setError(sbErr.message || "โหลดรายการ Verify ไม่สำเร็จ");
        return;
      }

      setTableMissing(false);
      setError("");
      const nowMs = Date.now();
      const active = ((data || []) as VerifySessionRow[]).filter((s) => {
        const exp = Date.parse(s.expires_at);
        return !Number.isFinite(exp) || exp > nowMs;
      });
      setSessions(active);

      const trackedPrev = hadSelectedRef.current;
      if (
        trackedPrev &&
        !active.some((s) => s.id === trackedPrev.id) &&
        interactedSessionIdsRef.current.has(trackedPrev.id)
      ) {
        setResolvedBanner(`✅ [${trackedPrev.username}] ยืนยัน Verify สำเร็จ! ปิดเซสชันอัตโนมัติแล้ว`);
        hadSelectedRef.current = null;
      }

      if (!initialQueryAppliedRef.current) {
        initialQueryAppliedRef.current = true;
        const params = new URLSearchParams(window.location.search);
        const startParam = (
          params.get("tgWebAppStartParam") ||
          tgWebApp?.initDataUnsafe?.start_param ||
          ""
        ).trim();
        const tgSession = startParam.startsWith("s_") && startParam.length > 2 ? startParam.slice(2) : "";
        const qSession = (params.get("session") || tgSession || "").trim();
        const qDevice = (params.get("device") || "").trim();
        const qUser = (params.get("user") || "").trim().toLowerCase();
        if (qSession && active.some((s) => s.id === qSession)) {
          setSelectedId(qSession);
          return;
        }
        if (qDevice || qUser) {
          const matched = active.find(
            (s) =>
              (!qDevice || s.device_id === qDevice) &&
              (!qUser || s.username.toLowerCase() === qUser)
          );
          if (matched) {
            setSelectedId(matched.id);
            return;
          }
        }
      }

      setSelectedId((prev) => {
        if (prev && active.some((s) => s.id === prev)) return prev;
        return active[0]?.id || "";
      });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "เกิดข้อผิดพลาด");
    } finally {
      if (!quiet) setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchSessions(false);
    const onVis = () => {
      isVisibleRef.current = !document.hidden;
      if (isVisibleRef.current) fetchSessions(true);
    };
    document.addEventListener("visibilitychange", onVis);
    const timer = window.setInterval(() => {
      if (isVisibleRef.current) fetchSessions(true);
    }, pollMs);
    return () => {
      document.removeEventListener("visibilitychange", onVis);
      window.clearInterval(timer);
    };
  }, [fetchSessions, pollMs]);

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === selectedId) || sessions[0] || null,
    [sessions, selectedId]
  );

  useEffect(() => {
    if (activeSession) {
      hadSelectedRef.current = { id: activeSession.id, username: activeSession.username };
    }
  }, [activeSession]);

  function showNotice(text: string) {
    setNotice(text);
    window.setTimeout(() => {
      setNotice((cur) => (cur === text ? "" : cur));
    }, 2400);
  }

  async function queueCommand(
    action: "click" | "drag" | "hold" | "refresh" | "close",
    x1 = 0.5,
    y1 = 0.5,
    x2?: number,
    y2?: number,
    durationMs = 0
  ) {
    if (!activeSession) return;
    if (action === "click" || action === "drag" || action === "hold") {
      interactedSessionIdsRef.current.add(activeSession.id);
    }
    setSending(true);
    try {
      const { data: sessData } = await supabase.auth.getSession();
      const uid = sessData.session?.user?.id;
      if (!uid) {
        setError("กรุณาเข้าสู่ระบบใหม่อีกครั้ง");
        return;
      }
      const expIso = new Date(Date.now() + 2 * 60_000).toISOString();
      const { error: insErr } = await supabase.from("verify_commands").insert({
        session_id: activeSession.id,
        user_id: uid,
        action,
        x1: clamp01(x1),
        y1: clamp01(y1),
        x2: x2 !== undefined ? clamp01(x2) : null,
        y2: y2 !== undefined ? clamp01(y2) : null,
        duration_ms: Math.max(0, Math.min(12000, Math.round(durationMs))),
        status: "queued",
        expires_at: expIso,
      });
      if (insErr) {
        setError(insErr.message || "ส่งคำสั่งไม่สำเร็จ");
        return;
      }
      if (action === "click") showNotice("ส่งคลิกแล้ว กำลังอัปเดตภาพ...");
      else if (action === "hold") showNotice(`ส่งกดค้าง ${(durationMs / 1000).toFixed(1)} วิ แล้ว...`);
      else if (action === "drag") showNotice("ส่งคำสั่งลากแล้ว กำลังอัปเดตภาพ...");
      else if (action === "refresh") showNotice("ขอภาพใหม่แล้ว...");
      window.setTimeout(() => fetchSessions(true), action === "hold" ? durationMs + 700 : 850);
    } finally {
      setSending(false);
    }
  }

  async function handleCloseSession() {
    if (!activeSession) return;
    setSending(true);
    try {
      await queueCommand("close");
      await supabase
        .from("verify_sessions")
        .update({
          status: "closed",
          frame_b64: "",
          updated_at: new Date().toISOString(),
        })
        .eq("id", activeSession.id);
      showNotice("ปิด Session และลบภาพหน้าจอแล้ว");
      await fetchSessions(true);
    } finally {
      setSending(false);
    }
  }

  function getNormPoint(e: React.PointerEvent<HTMLImageElement>): { x: number; y: number } | null {
    const el = imgRef.current;
    if (!el) return null;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 1 || rect.height <= 1) return null;
    return {
      x: clamp01((e.clientX - rect.left) / rect.width),
      y: clamp01((e.clientY - rect.top) / rect.height),
    };
  }

  function stopHoldTimer() {
    if (holdTimerRef.current !== null) {
      window.clearInterval(holdTimerRef.current);
      holdTimerRef.current = null;
    }
    setHoldingMs(0);
  }

  useEffect(() => {
    return () => {
      if (holdTimerRef.current !== null) {
        window.clearInterval(holdTimerRef.current);
      }
    };
  }, []);

  function handlePointerDown(e: React.PointerEvent<HTMLImageElement>) {
    if (!activeSession || sending) return;
    const pt = getNormPoint(e);
    if (!pt) return;
    const startTs = Date.now();
    dragStartRef.current = { x: pt.x, y: pt.y, ts: startTs };
    if (mode === "hold") {
      stopHoldTimer();
      setHoldingMs(1);
      holdTimerRef.current = window.setInterval(() => {
        const elapsed = Math.min(12000, Date.now() - startTs);
        setHoldingMs(elapsed);
      }, 45);
    }
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      // Ignore if unsupported
    }
  }

  function handlePointerCancel() {
    dragStartRef.current = null;
    stopHoldTimer();
  }

  function handlePointerUp(e: React.PointerEvent<HTMLImageElement>) {
    const start = dragStartRef.current;
    dragStartRef.current = null;
    stopHoldTimer();
    if (!start || !activeSession || sending) return;
    const end = getNormPoint(e) || start;
    const dist = Math.hypot(end.x - start.x, end.y - start.y);

    if (mode === "drag" || (mode === "click" && dist > 0.06)) {
      setMarker({ x: start.x, y: start.y, x2: end.x, y2: end.y });
      queueCommand("drag", start.x, start.y, end.x, end.y, 380);
    } else if (mode === "hold") {
      const actualMs = Math.max(250, Math.min(12000, Date.now() - start.ts));
      setLastHoldMs(actualMs);
      setHoldAttemptsBySession((prev) => ({
        ...prev,
        [activeSession.id]: (prev[activeSession.id] || 0) + 1,
      }));
      setMarker({ x: start.x, y: start.y });
      queueCommand("hold", start.x, start.y, undefined, undefined, actualMs);
    } else {
      setMarker({ x: end.x, y: end.y });
      queueCommand("click", end.x, end.y);
    }
    window.setTimeout(() => setMarker(null), 1100);
  }

  const remainingMin = activeSession
    ? Math.max(0, Math.ceil((Date.parse(activeSession.expires_at) - Date.now()) / 60_000))
    : 0;

  return (
    <div className="mx-auto max-w-2xl px-3 py-4 sm:px-4 sm:py-6">
      <div className="mb-3 flex items-center justify-between gap-2">
        {isTgMiniApp && tgWebApp?.close ? (
          <button
            onClick={() => tgWebApp.close?.()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800 cursor-pointer"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            ปิดหน้าต่าง
          </button>
        ) : (
          <button
            onClick={() => navigate("monitor")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800 cursor-pointer"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            กลับไป Monitor
          </button>
        )}
        <div className="flex items-center gap-1.5 text-sm font-bold text-amber-300">
          <ShieldAlert className="h-4 w-4" />
          {isTgMiniApp ? "Telegram Verify" : "Remote Verify"}
        </div>
        <button
          onClick={() => fetchSessions(false)}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800 cursor-pointer"
          title="รีเฟรชรายการ"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
        </button>
      </div>

      {tableMissing && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-200">
          <div className="font-semibold">ยังไม่ได้รัน Migration สำหรับ Remote Verify</div>
          <p className="mt-1 text-xs text-amber-100/80">
            กรุณารันไฟล์ SQL <code>supabase/migrations/20261219_verify_sessions.sql</code> ใน Supabase SQL Editor
            ก่อนใช้งานฟีเจอร์นี้
          </p>
        </div>
      )}

      {error && (
        <div className="mb-3 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
          {error}
        </div>
      )}

      {notice && (
        <div className="mb-3 rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-3 py-2 text-xs text-emerald-200">
          {notice}
        </div>
      )}

      {resolvedBanner && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-500/50 bg-emerald-500/15 px-3.5 py-2.5 text-xs font-semibold text-emerald-200">
          <span>{resolvedBanner}</span>
          {isTgMiniApp && tgWebApp?.close && sessions.length === 0 && (
            <button
              onClick={() => tgWebApp.close?.()}
              className="rounded-lg bg-emerald-600 px-3 py-1 text-xs font-bold text-white hover:bg-emerald-500 cursor-pointer"
            >
              ปิดหน้าต่างกลับ Telegram
            </button>
          )}
        </div>
      )}

      {!loading && !tableMissing && sessions.length === 0 && (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-8 text-center">
          <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-400" />
          <div className="mt-3 text-base font-bold text-white">ไม่มีไอดีที่ติด Verify ค้างอยู่</div>
          <p className="mt-1 text-xs text-slate-400">
            เมื่อโปรแกรมบน PC ตรวจพบหน้ายืนยัน Security จะส่งปุ่มเปิดมาที่ Telegram อัตโนมัติ (ภาพหน้าจอเก่าถูกลบทิ้งแล้ว)
          </p>
          <button
            onClick={() => navigate("monitor")}
            className="mt-4 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-500 cursor-pointer"
          >
            ดูหน้า Farm Monitor
          </button>
        </div>
      )}

      {sessions.length > 0 && activeSession && (
        <div className="space-y-3">
          {/* Verify Queue switcher (multi-device fast jump unlocked for VIP / Admin) */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {(hasVip ? sessions : sessions.slice(0, 1)).map((s) => {
                const isSel = s.id === activeSession.id;
                return (
                  <button
                    key={s.id}
                    onClick={() => setSelectedId(s.id)}
                    className={`rounded-lg border px-2.5 py-1 text-xs font-semibold transition cursor-pointer ${
                      isSel
                        ? "border-amber-400 bg-amber-500/20 text-amber-200"
                        : "border-slate-700 bg-slate-900 text-slate-300 hover:bg-slate-800"
                    }`}
                  >
                    ⚠ {s.username}
                    {hasVip && s.device_label ? ` (${s.device_label})` : ""}
                  </button>
                );
              })}
              {!hasVip && sessions.length > 1 && (
                <button
                  onClick={() => navigate("topup")}
                  className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] font-bold text-amber-300 hover:bg-amber-500/20 cursor-pointer"
                >
                  <Crown className="h-3 w-3" />
                  +{sessions.length - 1} จอที่รออยู่ • เปิด VIP 49฿ เพื่อสลับกดต่อได้ทันที
                </button>
              )}
            </div>
            {hasVip && sessions.length > 1 && (
              <button
                onClick={() => {
                  const idx = sessions.findIndex((s) => s.id === activeSession.id);
                  const next = sessions[(idx + 1) % sessions.length];
                  if (next) setSelectedId(next.id);
                }}
                className="inline-flex items-center gap-1 rounded-lg bg-amber-500 px-2.5 py-1 text-xs font-extrabold text-slate-950 hover:bg-amber-400 cursor-pointer"
              >
                จอถัดไป ({sessions.length})
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          <div className="overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/90">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-3 py-2 text-xs">
              <div>
                <span className="font-bold text-white">{activeSession.username}</span>
                <span className="ml-2 text-slate-400">
                  {activeSession.device_label || activeSession.device_id.slice(0, 8)}
                  {activeSession.pid ? ` • PID ${activeSession.pid}` : ""}
                </span>
              </div>
              <div className="text-[11px] text-amber-300">
                {hasVip && <span className="mr-1.5 rounded bg-amber-500/20 px-1.5 py-0.5 font-bold">VIP โหมดไว</span>}
                หมดอายุใน ~{remainingMin} นาที • #{activeSession.frame_seq}
              </div>
            </div>

            {/* Interactive cropped Roblox window view */}
            <div className="relative bg-black select-none touch-none">
              {activeSession.frame_b64 ? (
                <>
                  <img
                    ref={imgRef}
                    src={`data:image/jpeg;base64,${activeSession.frame_b64}`}
                    alt={`Roblox Verify ${activeSession.username}`}
                    onPointerDown={handlePointerDown}
                    onPointerUp={handlePointerUp}
                    onPointerCancel={handlePointerCancel}
                    onContextMenu={(ev) => ev.preventDefault()}
                    draggable={false}
                    className="block w-full h-auto cursor-crosshair select-none touch-none"
                  />
                  {marker && (
                    <div
                      className="pointer-events-none absolute -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-amber-300 bg-amber-400/30 h-7 w-7 animate-ping"
                      style={{
                        left: `${(marker.x2 ?? marker.x) * 100}%`,
                        top: `${(marker.y2 ?? marker.y) * 100}%`,
                      }}
                    />
                  )}
                </>
              ) : (
                <div className="flex aspect-[4/3] items-center justify-center text-xs text-slate-400">
                  กำลังรอภาพหน้าต่างจาก PC...
                </div>
              )}
            </div>

            {/* Pointer mode controls */}
            <div className="border-t border-slate-800 p-3 space-y-2.5">
              <div className="grid grid-cols-3 gap-1.5">
                <button
                  onClick={() => setMode("hold")}
                  className={`flex items-center justify-center gap-1 rounded-lg border px-2 py-2 text-xs font-semibold cursor-pointer ${
                    mode === "hold"
                      ? "border-amber-500 bg-amber-500/25 text-amber-200"
                      : "border-slate-700 bg-slate-950 text-slate-400"
                  }`}
                >
                  <Hand className="h-3.5 w-3.5" />
                  กดค้าง (Hold)
                </button>
                <button
                  onClick={() => setMode("click")}
                  className={`flex items-center justify-center gap-1 rounded-lg border px-2 py-2 text-xs font-semibold cursor-pointer ${
                    mode === "click"
                      ? "border-blue-500 bg-blue-600/25 text-blue-200"
                      : "border-slate-700 bg-slate-950 text-slate-400"
                  }`}
                >
                  <MousePointerClick className="h-3.5 w-3.5" />
                  แตะ (Click)
                </button>
                <button
                  onClick={() => setMode("drag")}
                  className={`flex items-center justify-center gap-1 rounded-lg border px-2 py-2 text-xs font-semibold cursor-pointer ${
                    mode === "drag"
                      ? "border-cyan-500 bg-cyan-500/25 text-cyan-200"
                      : "border-slate-700 bg-slate-950 text-slate-400"
                  }`}
                >
                  <Move className="h-3.5 w-3.5" />
                  ลาก (Drag)
                </button>
              </div>

              {mode === "hold" && (() => {
                const tries = holdAttemptsBySession[activeSession.id] || 0;
                const hintText =
                  tries === 0
                    ? "แนะนำรอบแรก: แตะค้างประมาณ 2.5–4.0 วิ แล้วปล่อย"
                    : tries === 1
                      ? "ถ้ารอบแรกยังไม่ผ่าน ลองกดค้างนานขึ้นเป็น ~4.5–6.5 วิ (อย่าซ้ำเวลาเดิม)"
                      : "ยังไม่ผ่าน: ลองเว้นจังหวะ 5–10 วิ แล้วกดค้างช่วง ~6.0–9.0 วิ หรือเช็กบนหน้าจอ PC";
                return (
                  <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-100">
                    {holdingMs > 0 ? (
                      <div className="flex items-center justify-between font-semibold">
                        <span>กำลังจับเวลากดค้างจริง… ปล่อยนิ้วเมื่อต้องการ</span>
                        <span className="font-mono text-sm text-amber-300">{(holdingMs / 1000).toFixed(2)}s</span>
                      </div>
                    ) : (
                      <div className="space-y-1">
                        <div className="font-semibold text-amber-200">
                          {hintText}
                        </div>
                        <div className="text-[11px] text-amber-100/80">
                          แตะค้างจริงบนปุ่มในภาพแล้วปล่อยนิ้ว (จับเวลาจริง 0.25–12.0s)
                          {lastHoldMs > 0 && (
                            <>
                              {" • "}รอบที่ {tries} ล่าสุด:{" "}
                              <span className="font-mono font-semibold">{(lastHoldMs / 1000).toFixed(2)}s</span>
                            </>
                          )}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })()}

              <div className="flex items-center justify-between gap-2">
                <button
                  onClick={() => queueCommand("refresh")}
                  disabled={sending}
                  className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-semibold text-slate-100 hover:bg-slate-700 disabled:opacity-50 cursor-pointer"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${sending ? "animate-spin" : ""}`} />
                  รีเฟรชภาพ
                </button>
                <button
                  onClick={handleCloseSession}
                  disabled={sending}
                  className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-2 text-xs font-semibold text-rose-200 hover:bg-rose-500/25 disabled:opacity-50 cursor-pointer"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  ปิด Session (ลบภาพ)
                </button>
              </div>
              <p className="text-[11px] text-slate-500">
                ปลอดภัย: พิกัดการแตะถูกล็อกให้อยู่เฉพาะกรอบหน้าต่าง Roblox ของไอดีนี้เท่านั้น และภาพจะถูกลบทิ้งอัตโนมัติเมื่อปิดหน้าหรือยืนยันผ่าน
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
