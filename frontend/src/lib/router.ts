import { VALID_PAGE_KEYS, type PageKey } from "./navigation";

export interface RouteState {
  page: PageKey;
  buildingId: string | null;
  jobId: string | null;
  invalidPath: string | null;
}

export function buildRouteUrl(
  page: PageKey,
  options: { buildingId?: string | null; jobId?: string | null } = {}
): string {
  const qs = new URLSearchParams();
  if (options.buildingId) qs.set("building", options.buildingId);
  if (page === "energy-intelligence" && options.jobId) qs.set("job", options.jobId);
  const query = qs.toString();
  return `/app/${page}${query ? `?${query}` : ""}`;
}

export function parseLocationToRoute(pathname: string, search: string): RouteState {
  const trimmed = pathname.replace(/\/+$/, "") || "/";
  const params = new URLSearchParams(search);
  const buildingId = params.get("building")?.trim() || null;
  const jobId = params.get("job")?.trim() || null;

  if (trimmed === "/" || trimmed === "/app" || trimmed === "/index.html") {
    return { page: "overview", buildingId, jobId: null, invalidPath: null };
  }

  let candidate = trimmed;
  if (candidate.startsWith("/app/")) {
    candidate = candidate.slice("/app/".length);
  } else if (candidate.startsWith("/")) {
    candidate = candidate.slice(1);
  }

  if (VALID_PAGE_KEYS.has(candidate as PageKey)) {
    const page = candidate as PageKey;
    return {
      page,
      buildingId,
      jobId: page === "energy-intelligence" ? jobId : null,
      invalidPath: null,
    };
  }

  return {
    page: "overview",
    buildingId,
    jobId: null,
    invalidPath: trimmed,
  };
}

export function readCurrentRoute(): RouteState {
  if (typeof window === "undefined") {
    return { page: "overview", buildingId: null, jobId: null, invalidPath: null };
  }
  return parseLocationToRoute(window.location.pathname, window.location.search);
}

export function pushRoute(
  page: PageKey,
  options: { buildingId?: string | null; jobId?: string | null; replace?: boolean } = {}
): RouteState {
  const url = buildRouteUrl(page, options);
  if (typeof window !== "undefined") {
    const cur = `${window.location.pathname}${window.location.search}`;
    if (cur !== url) {
      if (options.replace) {
        window.history.replaceState({}, "", url);
      } else {
        window.history.pushState({}, "", url);
      }
    }
  }
  return {
    page,
    buildingId: options.buildingId ?? null,
    jobId: page === "energy-intelligence" ? options.jobId ?? null : null,
    invalidPath: null,
  };
}
