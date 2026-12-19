import * as adminLicenses from "./functions/api/admin/licenses";
import * as adminOverview from "./functions/api/admin/overview";
import * as adminPayments from "./functions/api/admin/payments";
import * as adminPlans from "./functions/api/admin/plans";
import * as adminReleases from "./functions/api/admin/releases";
import * as adminVip from "./functions/api/admin/vip";
import * as authCheckAvailability from "./functions/api/auth/check-availability";
import * as authForgotPassword from "./functions/api/auth/forgot-password";
import * as authRegister from "./functions/api/auth/register";
import * as apiConfig from "./functions/api/config";
import * as cloudSyncDelete from "./functions/api/cloud-sync/delete";
import * as cloudSyncList from "./functions/api/cloud-sync/list";
import * as cloudSyncPush from "./functions/api/cloud-sync/push";
import * as discordInteractions from "./functions/api/discord/interactions";
import * as discordLinkCode from "./functions/api/discord/link-code";
import * as discordNotify from "./functions/api/discord/notify";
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
  "/api/config": apiConfig,
  "/api/auth/check-availability": authCheckAvailability,
  "/api/auth/forgot-password": authForgotPassword,
  "/api/auth/register": authRegister,
  "/api/cloud-sync/push": cloudSyncPush,
  "/api/cloud-sync/list": cloudSyncList,
  "/api/cloud-sync/delete": cloudSyncDelete,
  "/api/discord/interactions": discordInteractions,
  "/api/discord/link-code": discordLinkCode,
  "/api/discord/notify": discordNotify,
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
  "/api/admin/vip": adminVip,
};

export default {
  async fetch(request: Request, env: WorkerEnv, ctx: ExecutionContext): Promise<Response> {
    const url = new URL(request.url);
    const pathname = url.pathname.replace(/\/+$/, "") || "/";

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
