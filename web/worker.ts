import * as adminLicenses from "./functions/api/admin/licenses";
import * as adminOverview from "./functions/api/admin/overview";
import * as adminPayments from "./functions/api/admin/payments";
import * as adminPlans from "./functions/api/admin/plans";
import * as adminReleases from "./functions/api/admin/releases";
import * as authCheckAvailability from "./functions/api/auth/check-availability";
import * as authRegister from "./functions/api/auth/register";
import * as licenseClaimTrial from "./functions/api/license/claim-trial";
import * as licenseMe from "./functions/api/license/me";
import * as licenseResetHwid from "./functions/api/license/reset-hwid";
import * as licenseVerify from "./functions/api/license/verify";
import * as paymentCreate from "./functions/api/payment/create";
import * as paymentVerifySlip from "./functions/api/payment/verify-slip";
import * as releasesLatest from "./functions/api/releases/latest";
import { errorResponse, type Env } from "./functions/api/_shared/types";

interface WorkerEnv extends Env {
  ASSETS: Fetcher;
}

interface RouteModule {
  onRequestGet?: PagesFunction<Env>;
  onRequestPost?: PagesFunction<Env>;
  onRequestPatch?: PagesFunction<Env>;
  onRequestDelete?: PagesFunction<Env>;
}

const ROUTES: Record<string, RouteModule> = {
  "/api/auth/check-availability": authCheckAvailability,
  "/api/auth/register": authRegister,
  "/api/license/verify": licenseVerify,
  "/api/license/me": licenseMe,
  "/api/license/claim-trial": licenseClaimTrial,
  "/api/license/reset-hwid": licenseResetHwid,
  "/api/payment/create": paymentCreate,
  "/api/payment/verify-slip": paymentVerifySlip,
  "/api/releases/latest": releasesLatest,
  "/api/admin/overview": adminOverview,
  "/api/admin/licenses": adminLicenses,
  "/api/admin/plans": adminPlans,
  "/api/admin/payments": adminPayments,
  "/api/admin/releases": adminReleases,
};

export default {
  async fetch(request: Request, env: WorkerEnv, ctx: ExecutionContext): Promise<Response> {
    const url = new URL(request.url);
    const pathname = url.pathname.replace(/\/+$/, "") || "/";

    if (pathname === "/api/config" && request.method.toUpperCase() === "GET") {
      const supabaseUrl = (env.VITE_SB_URL || env.VITE_SUPABASE_URL || env.SB_URL || "").trim();
      const supabaseKey = (env.VITE_SB_KEY || env.VITE_SUPABASE_ANON_KEY || "").trim();
      return new Response(
        JSON.stringify({ ok: true, supabaseUrl, supabaseKey }),
        {
          headers: {
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "no-store",
          },
        }
      );
    }

    if (pathname.startsWith("/api/")) {
      const mod = ROUTES[pathname];
      if (!mod) {
        return errorResponse(`API route not found: ${pathname}`, 404);
      }

      const method = request.method.toUpperCase();
      const handler =
        method === "GET"
          ? mod.onRequestGet
          : method === "POST"
            ? mod.onRequestPost
            : method === "PATCH"
              ? mod.onRequestPatch
              : method === "DELETE"
                ? mod.onRequestDelete
                : undefined;

      if (!handler) {
        return errorResponse(`Method ${method} not allowed`, 405);
      }

      // Invoke PagesFunction-compatible handler cleanly inside Workers runtime
      return handler({
        request,
        env,
        params: {},
        data: {},
        functionPath: pathname,
        waitUntil: (p: Promise<unknown>) => ctx.waitUntil(p),
        passThroughOnException: () => ctx.passThroughOnException(),
        next: () => env.ASSETS.fetch(request),
      } as unknown as EventContext<Env, string, Record<string, unknown>>);
    }

    return env.ASSETS.fetch(request);
  },
};
