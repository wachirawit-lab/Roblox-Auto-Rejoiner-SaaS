import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Ban,
  CheckCircle2,
  Clock,
  Cpu,
  Crown,
  Gamepad2,
  Laptop,
  Radio,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  TrendingUp,
  WifiOff,
} from "lucide-react";
import { supabase } from "../lib/supabase";
import type { RouteName } from "../components/Navbar";

interface FarmAccountRow {
  username: string;
  userid?: string;
  status: string;
  detail?: string;
  pid?: number | null;
  rejoin_count?: number;
  verify_count?: number;
  online_since_ts?: number | null;
  mem_mb?: number;
  gem_value?: number | null;
  gem_text?: string;
  gem_updated_at?: number | null;
}

interface FarmNodeRow {
  id: string;
  device_id: string;
  device_label: string;
  app_version: string;
  run_mode: string;
  game_name: string;
  place_id: string;
  ram_used_gb: number;
  ram_total_gb: number;
  total_accounts: number;
  online_count: number;
  verify_count: number;
  disconnected_count: number;
  banned_count: number;
  total_rejoins: number;
  session_started_at: string | null;
  accounts: FarmAccountRow[];
  last_heartbeat_at: string;
}

const FARM_NODE_COLUMNS =
  "id,device_id,device_label,app_version,run_mode,game_name,place_id,ram_used_gb,ram_total_gb,total_accounts,online_count,verify_count,disconnected_count,banned_count,total_rejoins,session_started_at,accounts,last_heartbeat_at";

type Lang = "th" | "en";
type StatusFilter = "all" | "online" | "verify" | "disconnected" | "banned";

const PAGE_SIZE = 25;
const STALE_NODE_MS = 45 * 60_000; // 45 min (> 30m desktop steady heartbeat + jitter)
const SMART_POLL_MS = 120_000; // Poll every 120s only while tab is visible & user is active
const IDLE_PAUSE_MS = 5 * 60_000; // Auto-pause polling after 5 min of inactivity

function formatDuration(sec: number): string {
  if (!Number.isFinite(sec) || sec <= 0) return "-";
  const s = Math.floor(sec);
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  if (d > 0) return `${d}d ${String(h).padStart(2, "0")}h ${String(m).padStart(2, "0")}m`;
  return `${String(h).padStart(2, "0")}h ${String(m).padStart(2, "0")}m ${String(r).padStart(2, "0")}s`;
}

function formatAgo(msDiff: number, lang: Lang): string {
  const s = Math.max(0, Math.floor(msDiff / 1000));
  if (s < 5) return lang === "th" ? "เมื่อสักครู่" : "Just now";
  if (s < 60) return lang === "th" ? `${s} วิที่แล้ว` : `${s}s ago`;
  const m = Math.floor(s / 60);
  if (m < 60) return lang === "th" ? `${m} นาทีที่แล้ว` : `${m}m ago`;
  const h = Math.floor(m / 60);
  return lang === "th" ? `${h} ชม. ที่แล้ว` : `${h}h ago`;
}

function formatGemCompact(val: number): string {
  const abs = Math.abs(val);
  if (abs >= 1_000_000_000) return `${(val / 1_000_000_000).toFixed(2).replace(/\.?0+$/, "")}B`;
  if (abs >= 1_000_000) return `${(val / 1_000_000).toFixed(2).replace(/\.?0+$/, "")}M`;
  if (abs >= 10_000) return `${(val / 1_000).toFixed(1).replace(/\.?0+$/, "")}K`;
  return val.toLocaleString();
}

interface GemHistoryPoint {
  id: string;
  device_id: string;
  device_label: string;
  total_gems: number;
  account_count: number;
  verify_total: number;
  recorded_at: string;
}

export function FarmMonitorPage({
  navigate,
  isVip = false,
  isAdmin = false,
  vipExpiresAt = null,
}: {
  navigate: (r: RouteName, search?: string) => void;
  isVip?: boolean;
  isAdmin?: boolean;
  vipExpiresAt?: string | null;
}) {
  const hasVip = isVip || isAdmin;
  const maxNodes = hasVip ? 10 : 2;
  const pollMs = hasVip ? 30_000 : SMART_POLL_MS;
  const [gemHistory, setGemHistory] = useState<GemHistoryPoint[]>([]);
  const [nodes, setNodes] = useState<FarmNodeRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [tableMissing, setTableMissing] = useState(false);
  const [error, setError] = useState("");
  const [lang, setLang] = useState<Lang>("th");
  const [selectedDevice, setSelectedDevice] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [syncPaused, setSyncPaused] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const lastActivityRef = useRef<number>(Date.now());
  const lastFetchAtRef = useRef<number>(0);
  const isVisibleRef = useRef<boolean>(typeof document !== "undefined" ? !document.hidden : true);
  const syncPausedRef = useRef<boolean>(false);
  const nodesRef = useRef<FarmNodeRow[]>([]);

  const isMissingTableErr = (sbErr: { code?: string; message?: string }) => {
    const msg = `${sbErr.code || ""} ${sbErr.message || ""}`;
    return (
      sbErr.code === "PGRST205" ||
      sbErr.code === "42P01" ||
      msg.includes("Could not find the table") ||
      msg.includes("farm_nodes")
    );
  };

  const fetchNodes = useCallback(async (silent = false) => {
    if (!silent) {
      setLoading(true);
      lastActivityRef.current = Date.now();
      syncPausedRef.current = false;
      setSyncPaused(false);
    }
    setError("");
    try {
      // Delta check on silent polls: fetch only tiny (id, last_heartbeat_at) headers first (~50B/PC)
      // and download the heavier accounts JSONB only for machines that actually changed.
      if (silent && nodesRef.current.length > 0) {
        const { data: metaRows, error: metaErr } = await supabase
          .from("farm_nodes")
          .select("id,last_heartbeat_at")
          .order("last_heartbeat_at", { ascending: false });

        if (metaErr) {
          if (isMissingTableErr(metaErr)) {
            setTableMissing(true);
            nodesRef.current = [];
            setNodes([]);
            return;
          }
          throw new Error(metaErr.message);
        }

        const metaList = (metaRows || []) as Array<{ id: string; last_heartbeat_at: string }>;
        const existingMap = new Map(nodesRef.current.map((n) => [n.id, n]));
        const metaIds = new Set(metaList.map((m) => m.id));
        const changedIds: string[] = [];

        for (const m of metaList) {
          const cur = existingMap.get(m.id);
          if (!cur || cur.last_heartbeat_at !== m.last_heartbeat_at) {
            changedIds.push(m.id);
          }
        }

        const removedAny = nodesRef.current.some((n) => !metaIds.has(n.id));
        if (changedIds.length === 0) {
          if (removedAny) {
            const kept = nodesRef.current.filter((n) => metaIds.has(n.id));
            nodesRef.current = kept;
            setNodes(kept);
          }
          setTableMissing(false);
          lastFetchAtRef.current = Date.now();
          return;
        }

        const { data: updatedRows, error: updErr } = await supabase
          .from("farm_nodes")
          .select(FARM_NODE_COLUMNS)
          .in("id", changedIds);

        if (updErr) {
          throw new Error(updErr.message);
        }

        const updatedMap = new Map(((updatedRows || []) as FarmNodeRow[]).map((r) => [r.id, r]));
        const merged: FarmNodeRow[] = [];
        for (const m of metaList) {
          const fresh = updatedMap.get(m.id) || existingMap.get(m.id);
          if (fresh) merged.push(fresh);
        }
        setTableMissing(false);
        nodesRef.current = merged;
        setNodes(merged);
        lastFetchAtRef.current = Date.now();
        return;
      }

      const { data, error: sbErr } = await supabase
        .from("farm_nodes")
        .select(FARM_NODE_COLUMNS)
        .order("last_heartbeat_at", { ascending: false });

      if (sbErr) {
        if (isMissingTableErr(sbErr)) {
          setTableMissing(true);
          nodesRef.current = [];
          setNodes([]);
          return;
        }
        throw new Error(sbErr.message);
      }

      const nextNodes = (data || []) as FarmNodeRow[];
      setTableMissing(false);
      nodesRef.current = nextNodes;
      setNodes(nextNodes);
      lastFetchAtRef.current = Date.now();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchNodes(false);

    let lastMouseMark = 0;
    const markActive = () => {
      const now = Date.now();
      lastActivityRef.current = now;
      if (syncPausedRef.current) {
        syncPausedRef.current = false;
        setSyncPaused(false);
        if (now - lastFetchAtRef.current >= 20_000) {
          fetchNodes(true);
        }
      }
    };

    const onMouseMove = () => {
      const now = Date.now();
      if (now - lastMouseMark >= 15_000) {
        lastMouseMark = now;
        markActive();
      }
    };

    const onVisibilityChange = () => {
      const visible = !document.hidden;
      isVisibleRef.current = visible;
      if (visible) {
        setNowMs(Date.now());
        lastActivityRef.current = Date.now();
        if (syncPausedRef.current) {
          syncPausedRef.current = false;
          setSyncPaused(false);
        }
        if (Date.now() - lastFetchAtRef.current >= 20_000) {
          fetchNodes(true);
        }
      }
    };

    window.addEventListener("pointerdown", markActive, { passive: true });
    window.addEventListener("keydown", markActive, { passive: true });
    window.addEventListener("scroll", markActive, { passive: true });
    window.addEventListener("mousemove", onMouseMove, { passive: true });
    document.addEventListener("visibilitychange", onVisibilityChange);

    // Smart 60s direct-to-Supabase polling (0 Realtime connections, 0 Cloudflare Worker requests)
    // Automatically pauses when the browser tab is hidden or idle for 5 minutes.
    const pollId = window.setInterval(() => {
      if (!isVisibleRef.current) return;
      const now = Date.now();
      if (now - lastActivityRef.current >= IDLE_PAUSE_MS) {
        if (!syncPausedRef.current) {
          syncPausedRef.current = true;
          setSyncPaused(true);
        }
        return;
      }
      fetchNodes(true);
    }, pollMs);

    // 1-second local clock tick for live Uptime counters (only while tab is visible)
    const tickId = window.setInterval(() => {
      if (isVisibleRef.current) {
        setNowMs(Date.now());
      }
    }, 1000);

    return () => {
      window.clearInterval(pollId);
      window.clearInterval(tickId);
      window.removeEventListener("pointerdown", markActive);
      window.removeEventListener("keydown", markActive);
      window.removeEventListener("scroll", markActive);
      window.removeEventListener("mousemove", onMouseMove);
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [fetchNodes, pollMs]);

  // Phase 2 (VIP / Admin): Load 30-day Gem OCR history for trend chart & Gem/hr calculation
  useEffect(() => {
    if (!hasVip) {
      setGemHistory([]);
      return;
    }
    let cancelled = false;
    const sinceIso = new Date(Date.now() - 30 * 24 * 60 * 60 * 1000).toISOString();
    supabase
      .from("gem_history")
      .select("id,device_id,device_label,total_gems,account_count,verify_total,recorded_at")
      .gte("recorded_at", sinceIso)
      .order("recorded_at", { ascending: true })
      .limit(200)
      .then(({ data, error: sbErr }) => {
        if (cancelled || sbErr || !data) return;
        setGemHistory(data as GemHistoryPoint[]);
      });
    return () => {
      cancelled = true;
    };
  }, [hasVip, nodes.length]);

  const gemTrend = useMemo(() => {
    if (!hasVip || gemHistory.length < 2) {
      return { points: [] as Array<{ ts: number; total: number }>, perHour: 0, delta: 0, spanHours: 0 };
    }
    // Aggregate points by ~15-min bucket across nodes
    const buckets = new Map<number, Map<string, number>>();
    for (const row of gemHistory) {
      const ts = Date.parse(row.recorded_at);
      if (!Number.isFinite(ts)) continue;
      const bKey = Math.floor(ts / (15 * 60_000)) * (15 * 60_000);
      if (!buckets.has(bKey)) buckets.set(bKey, new Map());
      buckets.get(bKey)!.set(row.device_id, Number(row.total_gems || 0));
    }
    const pts = Array.from(buckets.entries())
      .sort((a, b) => a[0] - b[0])
      .map(([ts, m]) => ({
        ts,
        total: Array.from(m.values()).reduce((s, v) => s + v, 0),
      }));
    if (pts.length < 2) return { points: pts, perHour: 0, delta: 0, spanHours: 0 };
    const first = pts[0];
    const last = pts[pts.length - 1];
    const spanHours = Math.max(0.25, (last.ts - first.ts) / 3_600_000);
    const delta = last.total - first.total;
    return { points: pts, perHour: Math.round(delta / spanHours), delta, spanHours };
  }, [hasVip, gemHistory]);

  async function handleDeleteNode(node: FarmNodeRow) {
    const ok = confirm(
      lang === "th"
        ? `ลบการ์ดเครื่อง "${node.device_label || node.device_id}" ออกจากหน้ามอนิเตอร์ใช่หรือไม่?`
        : `Remove machine "${node.device_label || node.device_id}" from monitor?`
    );
    if (!ok) return;
    setDeletingId(node.id);
    try {
      const { error: delErr } = await supabase.from("farm_nodes").delete().eq("id", node.id);
      if (delErr) throw new Error(delErr.message);
      setNodes((prev) => {
        const next = prev.filter((n) => n.id !== node.id);
        nodesRef.current = next;
        return next;
      });
      if (selectedDevice === node.device_id) setSelectedDevice("all");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setDeletingId(null);
    }
  }

  const enrichedNodes = useMemo(() => {
    return nodes.map((n) => {
      const hbMs = new Date(n.last_heartbeat_at).getTime();
      const ageMs = Number.isNaN(hbMs) ? STALE_NODE_MS + 1 : Math.max(0, nowMs - hbMs);
      const isOnlineNode = n.run_mode !== "offline" && ageMs <= STALE_NODE_MS;
      const sessMs = n.session_started_at ? new Date(n.session_started_at).getTime() : NaN;
      const sessionSec = isOnlineNode && !Number.isNaN(sessMs) ? Math.max(0, (nowMs - sessMs) / 1000) : 0;
      const accList = Array.isArray(n.accounts) ? n.accounts : [];
      const totalGems = accList.reduce(
        (sum, a) => sum + (typeof a.gem_value === "number" && Number.isFinite(a.gem_value) ? a.gem_value : 0),
        0
      );
      return {
        ...n,
        ageMs,
        isOnlineNode,
        sessionSec,
        totalGems,
      };
    });
  }, [nodes, nowMs]);

  const kpis = useMemo(() => {
    let onlineNodes = 0;
    let totalAcc = 0;
    let onlineAcc = 0;
    let verifyAcc = 0;
    let discAcc = 0;
    let banAcc = 0;
    let rejoins = 0;
    for (const n of enrichedNodes) {
      if (n.isOnlineNode) onlineNodes += 1;
      const list = Array.isArray(n.accounts) ? n.accounts : [];
      totalAcc += list.length || n.total_accounts || 0;
      rejoins += n.total_rejoins || 0;
      if (n.isOnlineNode) {
        onlineAcc += n.online_count || 0;
        verifyAcc += n.verify_count || 0;
        discAcc += n.disconnected_count || 0;
        banAcc += n.banned_count || 0;
      } else {
        discAcc += list.filter((a) => a.status !== "banned").length;
        banAcc += n.banned_count || 0;
      }
    }
    const onlinePct = totalAcc > 0 ? Math.round((onlineAcc / totalAcc) * 100) : 0;
    return {
      totalNodes: enrichedNodes.length,
      onlineNodes,
      totalAcc,
      onlineAcc,
      verifyAcc,
      discAcc,
      banAcc,
      rejoins,
      onlinePct,
    };
  }, [enrichedNodes]);

  const flattenedAccounts = useMemo(() => {
    const out: Array<
      FarmAccountRow & {
        device_id: string;
        device_label: string;
        game_name: string;
        node_online: boolean;
        eff_status: string;
      }
    > = [];

    for (const n of enrichedNodes) {
      if (selectedDevice !== "all" && n.device_id !== selectedDevice) continue;
      const list = Array.isArray(n.accounts) ? n.accounts : [];
      for (const acc of list) {
        const rawSt = (acc.status || "idle").toLowerCase();
        const effSt =
          !n.isOnlineNode && rawSt !== "banned"
            ? "disconnected"
            : rawSt;
        out.push({
          ...acc,
          device_id: n.device_id,
          device_label: n.device_label || n.device_id.slice(0, 8),
          game_name: n.game_name || (n.place_id ? `Place ${n.place_id}` : "-"),
          node_online: n.isOnlineNode,
          eff_status: effSt,
        });
      }
    }

    const q = search.trim().toLowerCase();
    return out
      .filter((r) => {
        if (statusFilter !== "all" && r.eff_status !== statusFilter) return false;
        if (!q) return true;
        return (
          r.username.toLowerCase().includes(q) ||
          r.device_label.toLowerCase().includes(q) ||
          r.game_name.toLowerCase().includes(q) ||
          (r.userid || "").includes(q)
        );
      })
      .sort((a, b) => {
        const rank: Record<string, number> = {
          verify: 0,
          disconnected: 1,
          joining: 2,
          online: 3,
          idle: 4,
          banned: 5,
        };
        const da = rank[a.eff_status] ?? 9;
        const db = rank[b.eff_status] ?? 9;
        if (da !== db) return da - db;
        return a.username.localeCompare(b.username);
      });
  }, [enrichedNodes, selectedDevice, statusFilter, search]);

  const totalPages = Math.max(1, Math.ceil(flattenedAccounts.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pageItems = flattenedAccounts.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  useEffect(() => {
    setPage(1);
  }, [selectedDevice, statusFilter, search]);

  const t = {
    title: lang === "th" ? "Live Farm Monitor — สถานะฟาร์มทุกเครื่อง" : "Live Farm Monitor — Multi-PC Status",
    sub:
      lang === "th"
        ? "ติดตามไอดีออนไลน์, หลุด, ติด Verify, โดนแบน และ Uptime แบบเรียลไทม์ (0% Executor • ปลอดภัย 100%)"
        : "Track online accounts, disconnects, Human Verification, bans & live uptime without any Executor",
    machines: lang === "th" ? "เครื่องออนไลน์" : "Active Machines",
    online: lang === "th" ? "ออนไลน์อยู่" : "Online Accounts",
    verify: lang === "th" ? "ติด Security Verify" : "Security Verify",
    disc: lang === "th" ? "หลุด / ออฟไลน์" : "Disconnected",
    banned: lang === "th" ? "โดนแบน" : "Banned",
    allPc: lang === "th" ? "ทุกเครื่อง" : "All Machines",
    searchPh: lang === "th" ? "ค้นหา Username, UserID, เกม หรือชื่อเครื่อง..." : "Search username, UserID, game, or PC...",
    colUser: lang === "th" ? "ไอดี (Username)" : "Account",
    colDevice: lang === "th" ? "เครื่อง / เกม" : "Machine / Game",
    colStatus: lang === "th" ? "สถานะสด" : "Live Status",
    colUptime: lang === "th" ? "Uptime รอบนี้" : "Session Uptime",
    colRejoin: lang === "th" ? "Rejoin" : "Rejoins",
    colProc: lang === "th" ? "PID / RAM" : "PID / RAM",
  };

  function statusBadge(st: string) {
    if (st === "online") {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-0.5 text-xs font-bold text-emerald-300">
          <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
          {lang === "th" ? "ออนไลน์" : "Online"}
        </span>
      );
    }
    if (st === "verify") {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-400/50 bg-amber-500/20 px-2.5 py-0.5 text-xs font-bold text-amber-200 animate-pulse">
          <ShieldAlert className="h-3.5 w-3.5 text-amber-300" />
          {lang === "th" ? "ติด Verify" : "Verify"}
        </span>
      );
    }
    if (st === "disconnected") {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full border border-red-500/40 bg-red-500/15 px-2.5 py-0.5 text-xs font-bold text-red-300">
          <WifiOff className="h-3.5 w-3.5" />
          {lang === "th" ? "หลุดจากเกม" : "Disconnected"}
        </span>
      );
    }
    if (st === "banned") {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-500/50 bg-rose-950/60 px-2.5 py-0.5 text-xs font-bold text-rose-300">
          <Ban className="h-3.5 w-3.5" />
          {lang === "th" ? "โดนแบน" : "Banned"}
        </span>
      );
    }
    if (st === "joining") {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full border border-blue-500/40 bg-blue-500/15 px-2.5 py-0.5 text-xs font-bold text-blue-300">
          <Activity className="h-3.5 w-3.5" />
          {lang === "th" ? "กำลังเข้าเกม" : "Joining"}
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-800 px-2.5 py-0.5 text-xs font-semibold text-slate-300">
        {lang === "th" ? "พร้อม" : "Idle"}
      </span>
    );
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-7">
      {/* Header Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="flex items-center gap-2 text-2xl font-bold text-white">
              <Radio className={`h-6 w-6 ${syncPaused ? "text-amber-400" : "text-emerald-400 animate-pulse"}`} />
              {t.title}
            </h1>
            {syncPaused ? (
              <button
                onClick={() => fetchNodes(false)}
                className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-bold text-amber-300 transition hover:bg-amber-500/25 cursor-pointer"
              >
                <RefreshCw className="h-3 w-3" />
                {lang === "th" ? "พักซิงก์ (คลิกเพื่ออัปเดต)" : "Auto-sync paused (click to refresh)"}
              </button>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-bold text-emerald-300">
                <ShieldCheck className="h-3.5 w-3.5" />
                {hasVip
                  ? lang === "th" ? "VIP Sync (30 วิ)" : "VIP Sync (30s)"
                  : lang === "th" ? "Smart Sync (2 นาที)" : "Smart Sync (2m)"}
              </span>
            )}
            {hasVip ? (
              <span className="inline-flex items-center gap-1 rounded-full border border-amber-400/40 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-bold text-amber-300">
                <Crown className="h-3 w-3" />
                {!isAdmin && vipExpiresAt
                  ? `VIP ใช้ได้ทุกฟีเจอร์ • ถึง ${new Date(vipExpiresAt).toLocaleDateString("th-TH")}`
                  : "VIP ใช้ได้ทุกฟีเจอร์"}
                {` • สูงสุด ${maxNodes} เครื่อง`}
              </span>
            ) : (
              <button
                onClick={() => navigate("topup")}
                className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/10 px-2.5 py-0.5 text-[11px] font-bold text-amber-300 hover:bg-amber-500/20 cursor-pointer"
              >
                <Crown className="h-3 w-3" />
                {lang === "th" ? "เปิด VIP ใช้ได้ทุกฟีเจอร์ (+49฿/เดือน)" : "Unlock VIP (+49฿/mo)"}
              </button>
            )}
          </div>
          <p className="mt-1 text-sm text-slate-400">{t.sub}</p>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-xl border border-slate-800 bg-[#151922] p-1 text-xs font-bold">
            <button
              onClick={() => setLang("en")}
              className={`rounded-lg px-2.5 py-1 cursor-pointer ${
                lang === "en" ? "bg-blue-600 text-white" : "text-slate-400 hover:text-white"
              }`}
            >
              EN
            </button>
            <button
              onClick={() => setLang("th")}
              className={`rounded-lg px-2.5 py-1 cursor-pointer ${
                lang === "th" ? "bg-blue-600 text-white" : "text-slate-400 hover:text-white"
              }`}
            >
              TH
            </button>
          </div>
          <button
            onClick={() => fetchNodes(false)}
            className="flex items-center gap-1.5 rounded-xl border border-slate-700 bg-[#151922] px-3.5 py-2 text-xs font-bold text-slate-200 transition hover:bg-slate-800 cursor-pointer"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            {lang === "th" ? "รีเฟรช" : "Refresh"}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-500/40 bg-red-500/10 p-3.5 text-sm text-red-300">
          {error}
        </div>
      )}

      {!hasVip && nodes.length > maxNodes && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
          <span>
            บัญชีปกติแสดงเด่นสูงสุด <strong>{maxNodes}</strong> เครื่อง (พบ {nodes.length} เครื่อง) — เพิ่ม{" "}
            <strong>VIP ใช้ได้ทุกฟีเจอร์ (+49฿/เดือน)</strong> เพื่อดูได้ถึง 10 เครื่อง อัปเดตไวทุก 30 วิ และดูกราฟเพชรย้อนหลัง 30 วัน
          </span>
          <button
            onClick={() => navigate("topup")}
            className="rounded-lg bg-amber-500 px-3 py-1 font-extrabold text-slate-950 hover:bg-amber-400 cursor-pointer"
          >
            เปิด VIP 49฿
          </button>
        </div>
      )}

      {/* Phase 2 (VIP / Admin): 30-day Gem History Chart & Gem/hr */}
      {hasVip && (
        <div className="rounded-2xl border border-cyan-500/30 bg-[#151922] p-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-bold text-cyan-300">
              <TrendingUp className="h-4 w-4" />
              {lang === "th" ? "กราฟประวัติยอด Gem 30 วัน (VIP)" : "30-Day Gem History (VIP)"}
            </div>
            {gemTrend.points.length >= 2 && (
              <div className="flex flex-wrap items-center gap-3 text-xs font-mono">
                <span className={gemTrend.delta >= 0 ? "text-emerald-300 font-bold" : "text-rose-300 font-bold"}>
                  {gemTrend.delta >= 0 ? "+" : ""}
                  {formatGemCompact(gemTrend.delta)} Gem
                </span>
                <span className="rounded bg-cyan-500/15 px-2 py-0.5 font-bold text-cyan-200">
                  {gemTrend.perHour >= 0 ? "+" : ""}
                  {formatGemCompact(gemTrend.perHour)}/ชม.
                </span>
              </div>
            )}
          </div>
          {gemTrend.points.length >= 2 ? (() => {
            const vals = gemTrend.points.map((p) => p.total);
            const minV = Math.min(...vals);
            const maxV = Math.max(...vals);
            const span = Math.max(1, maxV - minV);
            const w = 640;
            const h = 88;
            const d = gemTrend.points
              .map((p, i) => {
                const x = (i / Math.max(1, gemTrend.points.length - 1)) * w;
                const y = h - 8 - ((p.total - minV) / span) * (h - 18);
                return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
              })
              .join(" ");
            return (
              <div className="space-y-1">
                <svg viewBox={`0 0 ${w} ${h}`} className="h-24 w-full overflow-visible">
                  <path d={d} fill="none" stroke="#22d3ee" strokeWidth="2.5" strokeLinejoin="round" />
                </svg>
                <div className="flex justify-between text-[10px] text-slate-500 font-mono">
                  <span>{new Date(gemTrend.points[0].ts).toLocaleString("th-TH")} ({formatGemCompact(minV)})</span>
                  <span>{new Date(gemTrend.points[gemTrend.points.length - 1].ts).toLocaleString("th-TH")} ({formatGemCompact(maxV)})</span>
                </div>
              </div>
            );
          })() : (
            <p className="text-xs text-slate-400">
              {lang === "th"
                ? "กำลังสะสมข้อมูล Gem จากโปรแกรม Desktop (เมื่อสแกนครบ 2 รอบขึ้นไป กราฟและอัตรา Gem/ชม. จะขึ้นอัตโนมัติ)"
                : "Collecting Gem OCR history points (chart appears after 2+ scans)."}
            </p>
          )}
        </div>
      )}

      {tableMissing && (
        <div className="rounded-2xl border border-amber-500/40 bg-amber-500/10 p-5 text-sm text-amber-200">
          <div className="flex items-center gap-2 font-bold text-amber-300">
            <AlertTriangle className="h-5 w-5" />
            รออัปเดตตาราง farm_nodes ใน Supabase SQL Editor
          </div>
          <p className="mt-1.5 text-xs text-amber-100/80">
            กรุณารันไฟล์ SQL migration <code className="rounded bg-black/40 px-1.5 py-0.5">supabase/migrations/20261218_farm_nodes.sql</code> ใน Supabase SQL Editor 1 ครั้ง ระบบจะเริ่มรับสถานะจากทุกเครื่องทันที (ใช้ RLS เชื่อมต่อตรง Supabase ไม่เปลืองโควตา Cloudflare 100k req/วัน)
          </p>
        </div>
      )}

      {/* Top KPI Cards */}
      <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-5">
        <div className="rounded-2xl border border-slate-800 bg-[#151922] p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>{t.machines}</span>
            <Laptop className="h-4 w-4 text-cyan-400" />
          </div>
          <div className="mt-2 text-2xl font-extrabold text-white">
            {kpis.onlineNodes} <span className="text-sm font-medium text-slate-400">/ {kpis.totalNodes} PC</span>
          </div>
        </div>

        <div className="rounded-2xl border border-emerald-500/30 bg-[#13221c] p-4">
          <div className="flex items-center justify-between text-xs text-emerald-300/80">
            <span>{t.online}</span>
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="mt-2 text-2xl font-extrabold text-emerald-300">
            {kpis.onlineAcc} <span className="text-sm font-semibold text-emerald-200/70">/ {kpis.totalAcc} ({kpis.onlinePct}%)</span>
          </div>
        </div>

        <div
          className={`rounded-2xl border p-4 ${
            kpis.verifyAcc > 0
              ? "border-amber-400/60 bg-amber-500/15"
              : "border-slate-800 bg-[#151922]"
          }`}
        >
          <div className="flex items-center justify-between text-xs text-amber-300/80">
            <span>{t.verify}</span>
            <ShieldAlert className={`h-4 w-4 ${kpis.verifyAcc > 0 ? "text-amber-300 animate-bounce" : "text-slate-500"}`} />
          </div>
          <div className={`mt-2 text-2xl font-extrabold ${kpis.verifyAcc > 0 ? "text-amber-300" : "text-white"}`}>
            {kpis.verifyAcc}
          </div>
        </div>

        <div className="rounded-2xl border border-red-500/30 bg-[#221418] p-4">
          <div className="flex items-center justify-between text-xs text-red-300/80">
            <span>{t.disc}</span>
            <WifiOff className="h-4 w-4 text-red-400" />
          </div>
          <div className="mt-2 text-2xl font-extrabold text-red-300">
            {kpis.discAcc}{" "}
            <span className="text-xs font-medium text-slate-400">
              (Rejoin {kpis.rejoins})
            </span>
          </div>
        </div>

        <div className="rounded-2xl border border-rose-500/30 bg-[#1d1218] p-4 col-span-2 lg:col-span-1">
          <div className="flex items-center justify-between text-xs text-rose-300/80">
            <span>{t.banned}</span>
            <Ban className="h-4 w-4 text-rose-400" />
          </div>
          <div className="mt-2 text-2xl font-extrabold text-rose-300">{kpis.banAcc}</div>
        </div>
      </div>

      {/* Per-Machine Cards */}
      {enrichedNodes.length > 0 && (
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-slate-200">
              {lang === "th" ? "เครื่องที่เชื่อมต่ออยู่ทั้งหมด" : "Connected Farming Machines"} ({enrichedNodes.length})
            </h2>
            {selectedDevice !== "all" && (
              <button
                onClick={() => setSelectedDevice("all")}
                className="text-xs font-semibold text-blue-400 hover:underline cursor-pointer"
              >
                {lang === "th" ? "แสดงทุกเครื่อง" : "Show all machines"}
              </button>
            )}
          </div>

          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            {enrichedNodes.map((n) => {
              const active = selectedDevice === n.device_id;
              return (
                <div
                  key={n.id}
                  onClick={() => setSelectedDevice(active ? "all" : n.device_id)}
                  className={`rounded-2xl border p-4 transition cursor-pointer ${
                    active
                      ? "border-blue-500 bg-blue-950/25 shadow-lg shadow-blue-500/10"
                      : "border-slate-800 bg-[#151922] hover:border-slate-700"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span
                          className={`h-2.5 w-2.5 shrink-0 rounded-full ${
                            n.isOnlineNode ? "bg-emerald-400 animate-pulse" : "bg-slate-500"
                          }`}
                        />
                        <span className="truncate font-bold text-white">
                          {n.device_label || n.device_id.slice(0, 10)}
                        </span>
                        {n.app_version && (
                          <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                            v{n.app_version}
                          </span>
                        )}
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-400">
                        <span className="inline-flex items-center gap-1 text-cyan-300">
                          <Gamepad2 className="h-3.5 w-3.5" />
                          {n.game_name || (n.place_id ? `Place ${n.place_id}` : "-")}
                        </span>
                        <span>•</span>
                        <span>{n.isOnlineNode ? n.run_mode.toUpperCase() : "OFFLINE"}</span>
                      </div>
                    </div>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handleDeleteNode(n);
                      }}
                      disabled={deletingId === n.id}
                      title="ลบเครื่องนี้"
                      className="rounded-lg p-1 text-slate-500 transition hover:bg-red-500/15 hover:text-red-300 cursor-pointer"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>

                  <div className="mt-3 grid grid-cols-3 gap-2 rounded-xl border border-slate-800/80 bg-[#0f1219] px-3 py-2 text-xs">
                    <div>
                      <div className="text-[10px] text-slate-500">{lang === "th" ? "ออนไลน์" : "Online"}</div>
                      <div className="font-bold text-emerald-300">
                        {n.isOnlineNode ? n.online_count : 0}/{n.total_accounts}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-500 flex items-center gap-1">
                        <Cpu className="h-3 w-3" /> RAM
                      </div>
                      <div className="font-semibold text-slate-200">
                        {Number(n.ram_used_gb || 0).toFixed(1)}/{Number(n.ram_total_gb || 0).toFixed(0)}G
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-500 flex items-center gap-1">
                        <Clock className="h-3 w-3" /> Uptime
                      </div>
                      <div className="font-mono font-semibold text-blue-300">
                        {n.sessionSec > 0 ? formatDuration(n.sessionSec) : "-"}
                      </div>
                    </div>
                  </div>

                  <div className="mt-2 flex items-center justify-between text-[11px] text-slate-500">
                    <span>
                      {n.verify_count > 0 && (
                        <span className="font-bold text-amber-300">⚠ Verify: {n.verify_count}  •  </span>
                      )}
                      {n.totalGems > 0 && (
                        <span className="font-bold text-cyan-300">
                          💎 {formatGemCompact(n.totalGems)}  •{" "}
                        </span>
                      )}
                      Rejoin: {n.total_rejoins || 0}
                    </span>
                    <span>{formatAgo(n.ageMs, lang)}</span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Search & Filter Toolbar + Live Account Table */}
      <div className="rounded-2xl border border-slate-800 bg-[#151922] p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                ["all", lang === "th" ? "ทั้งหมด" : "All"],
                ["online", lang === "th" ? "ออนไลน์" : "Online"],
                ["verify", lang === "th" ? "ติด Verify" : "Verify"],
                ["disconnected", lang === "th" ? "หลุด" : "Disconnected"],
                ["banned", lang === "th" ? "โดนแบน" : "Banned"],
              ] as Array<[StatusFilter, string]>
            ).map(([fid, flabel]) => (
              <button
                key={fid}
                onClick={() => setStatusFilter(fid)}
                className={`rounded-lg px-3 py-1.5 text-xs font-bold transition cursor-pointer ${
                  statusFilter === fid
                    ? "bg-blue-600 text-white"
                    : "bg-slate-800/80 text-slate-300 hover:bg-slate-700"
                }`}
              >
                {flabel}
              </button>
            ))}
          </div>

          <div className="relative w-full sm:w-72">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t.searchPh}
              className="w-full rounded-xl border border-slate-700 bg-[#0e1118] py-2 pl-9 pr-3 text-xs text-white outline-none focus:border-blue-500"
            />
          </div>
        </div>

        {loading && enrichedNodes.length === 0 ? (
          <div className="py-12 text-center text-sm text-slate-400">
            {lang === "th" ? "กำลังโหลดสถานะฟาร์ม..." : "Loading farm status..."}
          </div>
        ) : pageItems.length === 0 ? (
          <div className="py-12 text-center">
            <p className="text-sm font-semibold text-slate-300">
              {enrichedNodes.length === 0
                ? lang === "th"
                  ? "ยังไม่มีเครื่องที่ส่งข้อมูลสถานะเข้ามา"
                  : "No machines reporting live telemetry yet"
                : lang === "th"
                  ? "ไม่พบไอดีที่ตรงกับเงื่อนไขการค้นหา"
                  : "No accounts match your filter"}
            </p>
            <p className="mt-1.5 text-xs text-slate-500">
              {lang === "th"
                ? "เปิดโปรแกรม SAAS - Roblox Smart Auto-rejoin & Account System แล้วกด '👤 เข้าสู่ระบบ' ด้วยอีเมลเดียวกัน จากนั้นติ๊กถูก '📡 ส่งสถานะฟาร์มขึ้นหน้าเว็บ Dashboard' (อัปเดตเมื่อสถานะเปลี่ยน + เช็กทุก 30 นาที • ไม่ใช้ Executor ปลอดภัย 100%)"
                : "Sign into the same account in SAAS - Roblox Smart Auto-rejoin & Account System desktop app and enable 'Send farm status to Web Dashboard' (event-driven + 30m heartbeat, 0% Executor)."}
            </p>
            {enrichedNodes.length === 0 && (
              <button
                onClick={() => navigate("dashboard")}
                className="mt-4 rounded-xl bg-blue-600 px-4 py-2 text-xs font-bold text-white hover:bg-blue-500 cursor-pointer"
              >
                {lang === "th" ? "ไปที่แดชบอร์ด / ดาวน์โหลดโปรแกรม" : "Go to Dashboard"}
              </button>
            )}
          </div>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="pb-2.5 pr-3 font-semibold">{t.colUser}</th>
                  <th className="pb-2.5 pr-3 font-semibold">{t.colDevice}</th>
                  <th className="pb-2.5 pr-3 font-semibold">{t.colStatus}</th>
                  <th className="pb-2.5 pr-3 font-semibold">{t.colUptime}</th>
                  <th className="pb-2.5 pr-3 font-semibold">{lang === "th" ? "เพชร (Gem)" : "Gems"}</th>
                  <th className="pb-2.5 pr-3 font-semibold">{t.colRejoin}</th>
                  <th className="pb-2.5 pr-3 font-semibold">{lang === "th" ? "Verify" : "Verify"}</th>
                  <th className="pb-2.5 font-semibold">{t.colProc}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {pageItems.map((acc) => {
                  const upSec =
                    acc.eff_status === "online" && acc.online_since_ts
                      ? Math.max(0, nowMs / 1000 - acc.online_since_ts)
                      : 0;
                  return (
                    <tr key={`${acc.device_id}-${acc.username}`} className="hover:bg-slate-800/35">
                      <td className="py-2.5 pr-3">
                        <div className="font-bold text-white">{acc.username}</div>
                        {acc.userid && <div className="font-mono text-[11px] text-slate-500">ID: {acc.userid}</div>}
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="font-semibold text-slate-200">{acc.device_label}</div>
                        <div className="max-w-[200px] truncate text-[11px] text-cyan-300/90">{acc.game_name}</div>
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          {statusBadge(acc.eff_status)}
                          {acc.eff_status === "verify" && (
                            <button
                              onClick={() =>
                                navigate(
                                  "verify",
                                  `?device=${encodeURIComponent(acc.device_id)}&user=${encodeURIComponent(acc.username)}`
                                )
                              }
                              className="inline-flex items-center rounded-md border border-amber-400/60 bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-bold text-amber-200 hover:bg-amber-500/35 cursor-pointer"
                            >
                              {lang === "th" ? "เปิดกด Verify" : "Open Verify"}
                            </button>
                          )}
                          {typeof acc.verify_count === "number" && acc.verify_count > 0 && (
                            <span className="inline-flex items-center rounded-md border border-amber-500/40 bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-bold text-amber-300">
                              {lang === "th"
                                ? `Verify ${acc.verify_count} ครั้ง`
                                : `Verify ×${acc.verify_count}`}
                            </span>
                          )}
                        </div>
                        {acc.detail && (
                          <div className="mt-1 max-w-[240px] truncate text-[11px] text-slate-400">{acc.detail}</div>
                        )}
                      </td>
                      <td className="py-2.5 pr-3 font-mono font-semibold text-emerald-300">
                        {upSec > 0 ? formatDuration(upSec) : <span className="text-slate-600">-</span>}
                      </td>
                      <td className="py-2.5 pr-3 font-mono font-semibold text-cyan-300">
                        {typeof acc.gem_value === "number" && Number.isFinite(acc.gem_value) ? (
                          <span title={acc.gem_value.toLocaleString()}>
                            💎 {acc.gem_text || acc.gem_value.toLocaleString()}
                          </span>
                        ) : (
                          <span className="text-slate-600">-</span>
                        )}
                      </td>
                      <td className="py-2.5 pr-3 text-slate-300">{acc.rejoin_count || 0}</td>
                      <td className="py-2.5 pr-3">
                        {typeof acc.verify_count === "number" && acc.verify_count > 0 ? (
                          <span className="inline-flex items-center rounded-md border border-amber-500/40 bg-amber-500/15 px-1.5 py-0.5 text-[11px] font-bold text-amber-300">
                            {acc.verify_count}
                          </span>
                        ) : (
                          <span className="text-slate-500">0</span>
                        )}
                      </td>
                      <td className="py-2.5 font-mono text-[11px] text-slate-400">
                        {acc.pid ? `PID ${acc.pid}` : "-"}
                        {acc.mem_mb ? ` • ${Math.round(acc.mem_mb)} MB` : ""}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination */}
        {flattenedAccounts.length > PAGE_SIZE && (
          <div className="mt-4 flex items-center justify-between border-t border-slate-800 pt-3 text-xs text-slate-400">
            <span>
              {lang === "th"
                ? `แสดง ${(safePage - 1) * PAGE_SIZE + 1}–${Math.min(safePage * PAGE_SIZE, flattenedAccounts.length)} จาก ${flattenedAccounts.length} ไอดี`
                : `Showing ${(safePage - 1) * PAGE_SIZE + 1}–${Math.min(safePage * PAGE_SIZE, flattenedAccounts.length)} of ${flattenedAccounts.length}`}
            </span>
            <div className="flex items-center gap-2">
              <button
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={safePage <= 1}
                className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1 font-semibold text-white disabled:opacity-40 cursor-pointer"
              >
                {lang === "th" ? "ก่อนหน้า" : "Prev"}
              </button>
              <span className="font-mono font-bold text-slate-200">
                {safePage}/{totalPages}
              </span>
              <button
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={safePage >= totalPages}
                className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1 font-semibold text-white disabled:opacity-40 cursor-pointer"
              >
                {lang === "th" ? "ถัดไป" : "Next"}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
