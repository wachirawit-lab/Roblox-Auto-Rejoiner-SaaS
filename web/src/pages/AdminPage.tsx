import { useEffect, useState } from "react";
import { Activity, CreditCard, Crown, KeyRound, Package, Plus, RefreshCw, Rocket, Users } from "lucide-react";
import { apiFetch } from "../lib/api";

type AdminTab = "licenses" | "payments" | "plans" | "releases";

export function AdminPage() {
  const [tab, setTab] = useState<AdminTab>("licenses");
  const [stats, setStats] = useState<any>(null);
  const [licenses, setLicenses] = useState<any[]>([]);
  const [payments, setPayments] = useState<any[]>([]);
  const [plans, setPlans] = useState<any[]>([]);
  const [releases, setReleases] = useState<any[]>([]);
  const [search, setSearch] = useState("");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  // Create license form
  const [newEmail, setNewEmail] = useState("");
  const [newDays, setNewDays] = useState("30");
  const [newNote, setNewNote] = useState("");

  // Grant VIP Add-on form
  const [vipEmail, setVipEmail] = useState("");
  const [vipDays, setVipDays] = useState("30");

  async function grantVip(daysOverride?: number) {
    const targetEmail = vipEmail.trim().toLowerCase();
    if (!targetEmail) {
      setError("กรุณากรอกอีเมลสมาชิกที่ต้องการให้/ยกเลิก VIP");
      return;
    }
    setError("");
    setMsg("");
    try {
      const addDays = daysOverride !== undefined ? daysOverride : Math.max(0, Number(vipDays || 30));
      const res = await apiFetch<{ message: string }>("/api/admin/vip", {
        method: "POST",
        body: JSON.stringify({ email: targetEmail, add_days: addDays }),
      });
      setMsg(res.message);
      if (daysOverride === undefined) setVipEmail("");
    } catch (err) {
      setError((err as Error).message);
    }
  }

  // Create plan form
  const [planName, setPlanName] = useState("");
  const [planDays, setPlanDays] = useState("30");
  const [planPrice, setPlanPrice] = useState("149");
  const [planDesc, setPlanDesc] = useState("");

  // Create release form
  const [relVersion, setRelVersion] = useState("");
  const [relUrl, setRelUrl] = useState("");
  const [relSha, setRelSha] = useState("");
  const [relLog, setRelLog] = useState("");
  const [relMandatory, setRelMandatory] = useState(false);

  async function loadAll() {
    setError("");
    try {
      const [ov, lic, pay, pl, rel] = await Promise.all([
        apiFetch("/api/admin/overview"),
        apiFetch("/api/admin/licenses"),
        apiFetch("/api/admin/payments"),
        apiFetch("/api/admin/plans"),
        apiFetch("/api/admin/releases"),
      ]);
      setStats(ov.stats);
      setLicenses(lic.licenses || []);
      setPayments(pay.payments || []);
      setPlans(pl.plans || []);
      setReleases(rel.releases || []);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  async function createLicense(e: React.FormEvent) {
    e.preventDefault();
    setMsg("");
    setError("");
    try {
      const res = await apiFetch("/api/admin/licenses", {
        method: "POST",
        body: JSON.stringify({ email: newEmail, duration_days: Number(newDays), note: newNote }),
      });
      setMsg(`สร้าง Key สำเร็จ: ${res.license.license_key}`);
      setNewEmail("");
      setNewNote("");
      await loadAll();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function patchLicense(id: string, action: string, add_days?: number) {
    setMsg("");
    setError("");
    try {
      await apiFetch("/api/admin/licenses", {
        method: "PATCH",
        body: JSON.stringify({ id, action, add_days }),
      });
      setMsg(`อัปเดต License (${action}) เรียบร้อย`);
      await loadAll();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function patchPayment(id: string, action: "approve" | "reject") {
    setMsg("");
    setError("");
    try {
      const res = await apiFetch("/api/admin/payments", {
        method: "PATCH",
        body: JSON.stringify({ id, action }),
      });
      setMsg(res.message);
      await loadAll();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function createPlan(e: React.FormEvent) {
    e.preventDefault();
    setMsg("");
    setError("");
    try {
      await apiFetch("/api/admin/plans", {
        method: "POST",
        body: JSON.stringify({
          name: planName,
          duration_days: Number(planDays),
          price_thb: Number(planPrice),
          description: planDesc,
        }),
      });
      setMsg("เพิ่มแพ็กเกจใหม่แล้ว");
      setPlanName("");
      setPlanDesc("");
      await loadAll();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function togglePlan(id: string, is_active: boolean) {
    await apiFetch("/api/admin/plans", {
      method: "PATCH",
      body: JSON.stringify({ id, is_active: !is_active }),
    });
    await loadAll();
  }

  async function publishRelease(e: React.FormEvent) {
    e.preventDefault();
    setMsg("");
    setError("");
    try {
      await apiFetch("/api/admin/releases", {
        method: "POST",
        body: JSON.stringify({
          version: relVersion,
          download_url: relUrl,
          sha256: relSha,
          changelog: relLog,
          is_mandatory: relMandatory,
        }),
      });
      setMsg(`เผยแพร่เวอร์ชัน v${relVersion} สำเร็จ!`);
      setRelVersion("");
      setRelUrl("");
      setRelSha("");
      setRelLog("");
      await loadAll();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const filteredLicenses = licenses.filter((l) => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      (l.license_key || "").toLowerCase().includes(q) ||
      (l.profiles?.email || "").toLowerCase().includes(q) ||
      (l.hwid || "").toLowerCase().includes(q) ||
      (l.note || "").toLowerCase().includes(q)
    );
  });

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-8">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white">ระบบจัดการหลังบ้าน (Admin Panel)</h1>
          <p className="text-sm text-slate-400">จัดการสมาชิก, License Key, สลิปโอนเงิน, แพ็กเกจ และเวอร์ชันโปรแกรม</p>
        </div>
        <button
          onClick={loadAll}
          className="flex items-center gap-1.5 rounded-xl bg-slate-800 px-3.5 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-700 cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" /> รีเฟรช
        </button>
      </div>

      {error && <div className="rounded-xl border border-red-500/40 bg-red-500/10 p-3 text-sm text-red-300">{error}</div>}
      {msg && <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-3 text-sm text-emerald-300">{msg}</div>}

      {/* KPI Cards */}
      {stats && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-2xl border border-slate-800 bg-[#151922] p-5">
            <div className="flex items-center justify-between text-xs text-slate-400">
              รายได้เดือนนี้ <CreditCard className="h-4 w-4 text-emerald-400" />
            </div>
            <div className="mt-2 text-2xl font-extrabold text-emerald-400">
              {stats.month_revenue_thb.toLocaleString()} ฿
            </div>
            <div className="mt-1 text-xs text-slate-500">
              สะสมทั้งหมด {stats.total_revenue_thb.toLocaleString()} ฿ ({stats.total_paid_orders} บิล)
            </div>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-[#151922] p-5">
            <div className="flex items-center justify-between text-xs text-slate-400">
              License ที่ใช้งานได้ <KeyRound className="h-4 w-4 text-blue-400" />
            </div>
            <div className="mt-2 text-2xl font-extrabold text-white">{stats.active_licenses}</div>
            <div className="mt-1 text-xs text-slate-500">ทั้งหมด {stats.total_licenses} คีย์</div>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-[#151922] p-5">
            <div className="flex items-center justify-between text-xs text-slate-400">
              ออนไลน์ล่าสุด (1 ชม.) <Activity className="h-4 w-4 text-cyan-400" />
            </div>
            <div className="mt-2 text-2xl font-extrabold text-cyan-300">{stats.online_last_hour}</div>
            <div className="mt-1 text-xs text-slate-500">เครื่องที่ส่ง Heartbeat ล่าสุด</div>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-[#151922] p-5">
            <div className="flex items-center justify-between text-xs text-slate-400">
              สมาชิกทั้งหมด <Users className="h-4 w-4 text-amber-400" />
            </div>
            <div className="mt-2 text-2xl font-extrabold text-white">{stats.total_users}</div>
            <div className="mt-1 text-xs text-slate-500">บัญชีที่สมัครผ่านเว็บ</div>
          </div>
        </div>
      )}

      {/* Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-3">
        {[
          { id: "licenses", label: "License Keys", icon: <KeyRound className="h-4 w-4" /> },
          { id: "payments", label: "สลิป & การชำระเงิน", icon: <CreditCard className="h-4 w-4" /> },
          { id: "plans", label: "จัดการแพ็กเกจ", icon: <Package className="h-4 w-4" /> },
          { id: "releases", label: "อัปเดตเวอร์ชัน (GitHub)", icon: <Rocket className="h-4 w-4" /> },
        ].map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id as AdminTab)}
            className={`flex items-center gap-1.5 rounded-xl px-4 py-2 text-sm font-semibold transition cursor-pointer ${
              tab === t.id
                ? "bg-blue-600 text-white"
                : "bg-[#151922] text-slate-300 hover:bg-slate-800"
            }`}
          >
            {t.icon} {t.label}
          </button>
        ))}
      </div>

      {/* TAB 1: Licenses */}
      {tab === "licenses" && (
        <div className="space-y-5">
          {/* Quick VIP Add-on manager */}
          <div className="rounded-2xl border border-amber-500/35 bg-amber-950/20 p-4">
            <div className="mb-2.5 flex items-center gap-2 text-sm font-bold text-amber-300">
              <Crown className="h-4 w-4" />
              จัดการสิทธิ์ VIP Add-on รายบัญชี (แยกจาก Serial Key • Admin ได้สิทธิ์ฟรีอัตโนมัติ)
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <input
                value={vipEmail}
                onChange={(e) => setVipEmail(e.target.value)}
                placeholder="อีเมลสมาชิก..."
                className="min-w-[220px] flex-1 rounded-xl border border-slate-700 bg-[#0f1219] px-3 py-2 text-sm text-white outline-none"
              />
              <input
                type="number"
                min={0}
                value={vipDays}
                onChange={(e) => setVipDays(e.target.value)}
                className="w-20 rounded-xl border border-slate-700 bg-[#0f1219] px-3 py-2 text-sm text-white outline-none"
                title="จำนวนวัน"
              />
              <button
                type="button"
                onClick={() => grantVip()}
                className="rounded-xl bg-amber-500 px-3.5 py-2 text-xs font-extrabold text-slate-950 hover:bg-amber-400 cursor-pointer"
              >
                + เพิ่มวัน VIP
              </button>
              <button
                type="button"
                onClick={() => grantVip(30)}
                className="rounded-xl border border-amber-500/40 bg-amber-500/15 px-3 py-2 text-xs font-bold text-amber-200 hover:bg-amber-500/25 cursor-pointer"
              >
                +30 วัน
              </button>
              <button
                type="button"
                onClick={() => grantVip(0)}
                className="rounded-xl border border-rose-500/40 bg-rose-500/15 px-3 py-2 text-xs font-bold text-rose-200 hover:bg-rose-500/25 cursor-pointer"
              >
                ล้าง VIP
              </button>
            </div>
          </div>

          <form onSubmit={createLicense} className="grid gap-3 rounded-2xl border border-slate-800 bg-[#151922] p-5 sm:grid-cols-4">
            <input
              value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)}
              placeholder="อีเมลสมาชิก (เว้นว่าง = Key ลอย)"
              className="rounded-xl border border-slate-700 bg-[#0f1219] px-3 py-2 text-sm text-white outline-none"
            />
            <input
              type="number"
              min={1}
              value={newDays}
              onChange={(e) => setNewDays(e.target.value)}
              placeholder="จำนวนวัน"
              className="rounded-xl border border-slate-700 bg-[#0f1219] px-3 py-2 text-sm text-white outline-none"
            />
            <input
              value={newNote}
              onChange={(e) => setNewNote(e.target.value)}
              placeholder="หมายเหตุ (เช่น แจก Trial)"
              className="rounded-xl border border-slate-700 bg-[#0f1219] px-3 py-2 text-sm text-white outline-none"
            />
            <button
              type="submit"
              className="flex items-center justify-center gap-1.5 rounded-xl bg-emerald-600 py-2 text-sm font-bold text-white hover:bg-emerald-500 cursor-pointer"
            >
              <Plus className="h-4 w-4" /> สร้าง Key ใหม่
            </button>
          </form>

          <div className="rounded-2xl border border-slate-800 bg-[#151922] p-5">
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="ค้นหา Key / อีเมล / HWID / หมายเหตุ..."
              className="mb-4 w-full max-w-sm rounded-xl border border-slate-700 bg-[#0f1219] px-3.5 py-2 text-sm text-white outline-none"
            />
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-2 pr-3">Key</th>
                    <th className="py-2 pr-3">อีเมล</th>
                    <th className="py-2 pr-3">หมดอายุ</th>
                    <th className="py-2 pr-3">HWID</th>
                    <th className="py-2 pr-3">สถานะ</th>
                    <th className="py-2">จัดการ</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70 text-slate-200">
                  {filteredLicenses.map((l) => (
                    <tr key={l.id}>
                      <td className="py-2.5 pr-3 font-mono font-bold text-cyan-300">{l.license_key}</td>
                      <td className="py-2.5 pr-3">{l.profiles?.email || <span className="text-slate-500">(Key ลอย)</span>}</td>
                      <td className="py-2.5 pr-3">{new Date(l.expires_at).toLocaleDateString("th-TH")}</td>
                      <td className="py-2.5 pr-3 font-mono text-slate-400">
                        {l.hwid ? `${l.hwid.slice(0, 8)}...` : "-"}
                      </td>
                      <td className="py-2.5 pr-3">
                        <span
                          className={`rounded-full px-2 py-0.5 font-semibold ${
                            l.status === "active"
                              ? "bg-emerald-500/15 text-emerald-400"
                              : "bg-red-500/15 text-red-400"
                          }`}
                        >
                          {l.status}
                        </span>
                      </td>
                      <td className="flex flex-wrap gap-1.5 py-2">
                        <button
                          onClick={() => patchLicense(l.id, "extend", 30)}
                          className="rounded bg-blue-600/80 px-2 py-1 font-semibold hover:bg-blue-500 cursor-pointer"
                        >
                          +30 วัน
                        </button>
                        <button
                          onClick={() => patchLicense(l.id, "reset_hwid")}
                          className="rounded bg-slate-700 px-2 py-1 hover:bg-slate-600 cursor-pointer"
                        >
                          Reset HWID
                        </button>
                        <button
                          onClick={() => patchLicense(l.id, l.status === "active" ? "suspend" : "activate")}
                          className="rounded bg-amber-600/80 px-2 py-1 hover:bg-amber-500 cursor-pointer"
                        >
                          {l.status === "active" ? "ระงับ" : "เปิดใช้"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: Payments */}
      {tab === "payments" && (
        <div className="rounded-2xl border border-slate-800 bg-[#151922] p-5 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 text-slate-400">
              <tr>
                <th className="py-2 pr-3">เวลา</th>
                <th className="py-2 pr-3">สมาชิก</th>
                <th className="py-2 pr-3">แพ็กเกจ / เป้าหมาย</th>
                <th className="py-2 pr-3">ยอด</th>
                <th className="py-2 pr-3">TransRef</th>
                <th className="py-2 pr-3">สถานะ</th>
                <th className="py-2">จัดการ</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70 text-slate-200">
              {payments.map((p) => (
                <tr key={p.id}>
                  <td className="py-2.5 pr-3">{new Date(p.created_at).toLocaleString("th-TH")}</td>
                  <td className="py-2.5 pr-3">{p.profiles?.email || "-"}</td>
                  <td className="py-2.5 pr-3">
                    <div>{p.plans?.name || "-"}</div>
                    <div className="text-[11px] text-slate-400">
                      {p.license_id
                        ? `คีย์: ${p.licenses?.license_key || p.license_id}`
                        : "ซื้อคีย์ใหม่"}
                    </div>
                  </td>
                  <td className="py-2.5 pr-3 font-bold">{p.amount_thb} ฿</td>
                  <td className="py-2.5 pr-3 font-mono text-slate-400">{p.slip_trans_ref || "-"}</td>
                  <td className="py-2.5 pr-3">{p.status}</td>
                  <td className="flex gap-1.5 py-2">
                    {p.status !== "paid" && (
                      <>
                        <button
                          onClick={() => patchPayment(p.id, "approve")}
                          className="rounded bg-emerald-600 px-2 py-1 font-semibold hover:bg-emerald-500 cursor-pointer"
                        >
                          อนุมัติมือ
                        </button>
                        <button
                          onClick={() => patchPayment(p.id, "reject")}
                          className="rounded bg-red-600/80 px-2 py-1 hover:bg-red-500 cursor-pointer"
                        >
                          ปฏิเสธ
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* TAB 3: Plans */}
      {tab === "plans" && (
        <div className="space-y-5">
          <form onSubmit={createPlan} className="grid gap-3 rounded-2xl border border-slate-800 bg-[#151922] p-5 sm:grid-cols-5">
            <input
              required
              value={planName}
              onChange={(e) => setPlanName(e.target.value)}
              placeholder="ชื่อแพ็กเกจ"
              className="rounded-xl border border-slate-700 bg-[#0f1219] px-3 py-2 text-sm text-white outline-none"
            />
            <input
              required
              type="number"
              value={planDays}
              onChange={(e) => setPlanDays(e.target.value)}
              placeholder="จำนวนวัน"
              className="rounded-xl border border-slate-700 bg-[#0f1219] px-3 py-2 text-sm text-white outline-none"
            />
            <input
              required
              type="number"
              value={planPrice}
              onChange={(e) => setPlanPrice(e.target.value)}
              placeholder="ราคา (บาท)"
              className="rounded-xl border border-slate-700 bg-[#0f1219] px-3 py-2 text-sm text-white outline-none"
            />
            <input
              value={planDesc}
              onChange={(e) => setPlanDesc(e.target.value)}
              placeholder="คำอธิบายสั้นๆ"
              className="rounded-xl border border-slate-700 bg-[#0f1219] px-3 py-2 text-sm text-white outline-none"
            />
            <button
              type="submit"
              className="rounded-xl bg-blue-600 py-2 text-sm font-bold text-white hover:bg-blue-500 cursor-pointer"
            >
              + เพิ่มแพ็กเกจ
            </button>
          </form>

          <div className="grid gap-4 md:grid-cols-3">
            {plans.map((p) => (
              <div key={p.id} className="rounded-2xl border border-slate-800 bg-[#151922] p-5">
                <div className="flex items-center justify-between">
                  <div className="font-bold text-white">{p.name}</div>
                  <button
                    onClick={() => togglePlan(p.id, p.is_active)}
                    className={`rounded-full px-2.5 py-0.5 text-xs font-bold cursor-pointer ${
                      p.is_active ? "bg-emerald-500/20 text-emerald-300" : "bg-slate-700 text-slate-400"
                    }`}
                  >
                    {p.is_active ? "เปิดขาย" : "ปิดอยู่"}
                  </button>
                </div>
                <div className="mt-2 text-xl font-extrabold text-cyan-300">
                  {p.price_thb} ฿ / {p.duration_days} วัน
                </div>
                <p className="mt-1 text-xs text-slate-400">{p.description}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* TAB 4: Releases */}
      {tab === "releases" && (
        <div className="space-y-5">
          <form onSubmit={publishRelease} className="space-y-3 rounded-2xl border border-slate-800 bg-[#151922] p-5">
            <div className="grid gap-3 sm:grid-cols-3">
              <input
                required
                value={relVersion}
                onChange={(e) => setRelVersion(e.target.value)}
                placeholder="เลขเวอร์ชัน (เช่น 1.0.1)"
                className="rounded-xl border border-slate-700 bg-[#0f1219] px-3 py-2 text-sm text-white outline-none"
              />
              <input
                required
                value={relUrl}
                onChange={(e) => setRelUrl(e.target.value)}
                placeholder="GitHub Release Setup.exe URL"
                className="rounded-xl border border-slate-700 bg-[#0f1219] px-3 py-2 text-sm text-white outline-none sm:col-span-2"
              />
            </div>
            <input
              value={relSha}
              onChange={(e) => setRelSha(e.target.value)}
              placeholder="SHA-256 Checksum (จาก SHA256SUMS.txt - ไม่บังคับ)"
              className="w-full rounded-xl border border-slate-700 bg-[#0f1219] px-3 py-2 text-sm text-white outline-none"
            />
            <textarea
              rows={3}
              value={relLog}
              onChange={(e) => setRelLog(e.target.value)}
              placeholder="รายละเอียดการอัปเดต (Changelog)"
              className="w-full rounded-xl border border-slate-700 bg-[#0f1219] px-3 py-2 text-sm text-white outline-none"
            />
            <div className="flex items-center justify-between">
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={relMandatory}
                  onChange={(e) => setRelMandatory(e.target.checked)}
                />
                บังคับอัปเดต (Mandatory Update)
              </label>
              <button
                type="submit"
                className="rounded-xl bg-emerald-600 px-5 py-2 text-sm font-bold text-white hover:bg-emerald-500 cursor-pointer"
              >
                เผยแพร่เวอร์ชันใหม่
              </button>
            </div>
          </form>

          <div className="space-y-3">
            {releases.map((r) => (
              <div key={r.id} className="rounded-xl border border-slate-800 bg-[#151922] p-4">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-emerald-300">v{r.version}</span>
                  <span className="text-xs text-slate-500">
                    {new Date(r.published_at).toLocaleString("th-TH")}
                  </span>
                </div>
                <div className="mt-1 truncate text-xs text-blue-400">{r.download_url}</div>
                <p className="mt-1 text-xs text-slate-400 whitespace-pre-line">{r.changelog}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
