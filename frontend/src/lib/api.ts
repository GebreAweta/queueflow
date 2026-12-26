/**
 * QueueFlow API client.
 * Security: uses HttpOnly cookies (`credentials: "include"`) and CSRF double-submit
 * header (`X-CSRF-Token`) read from the non-HttpOnly `qf_csrf_token` cookie.
 * Never stores access or refresh tokens in localStorage.
 */

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000/api/v1";

export const WS_BASE =
  process.env.NEXT_PUBLIC_WS_URL || "ws://127.0.0.1:8000/api/v1/ws";

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;

  constructor(message: string, status: number, code = "API_ERROR", details: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

function getCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(new RegExp(`(^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[2]) : null;
}

let activeOrgId: string | null = null;
export function setActiveOrgId(orgId: string | null) {
  activeOrgId = orgId;
}

export async function apiRequest<T = unknown>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (activeOrgId && !headers.has("X-Organization-Id")) {
    headers.set("X-Organization-Id", activeOrgId);
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = getCookie("qf_csrf_token");
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    method,
    headers,
    credentials: "include",
    cache: "no-store",
  });

  if (!res.ok) {
    let payload: { message?: string; code?: string; details?: Record<string, unknown> } = {};
    try {
      payload = await res.json();
    } catch {
      payload = { message: res.statusText };
    }
    throw new ApiError(
      payload.message || `Request failed (${res.status})`,
      res.status,
      payload.code || "API_ERROR",
      payload.details || {}
    );
  }

  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export function buildWsUrl(path: string): string {
  if (WS_BASE.startsWith("ws://") || WS_BASE.startsWith("wss://")) {
    return `${WS_BASE}${path}`;
  }
  if (typeof window !== "undefined") {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${proto}//${window.location.host}${WS_BASE}${path}`;
  }
  return `ws://127.0.0.1:8000/api/v1/ws${path}`;
}
