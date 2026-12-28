"use client";

import { useQuery } from "@tanstack/react-query";
import { apiRequest, ApiError } from "./api";

export interface PlatformMe {
  user: {
    id: string;
    email: string;
    full_name: string;
  };
  roles: string[];
  permissions: string[];
}

export function usePlatformSession() {
  const query = useQuery({
    queryKey: ["platform-me"],
    queryFn: () => apiRequest<PlatformMe>("/platform/me"),
    retry: false,
    staleTime: 60_000,
  });

  const permissions = new Set(query.data?.permissions ?? []);
  const hasPermission = (perm: string) => permissions.has(perm);
  const error = query.error instanceof ApiError ? query.error : null;

  return {
    me: query.data ?? null,
    roles: query.data?.roles ?? [],
    permissions,
    hasPermission,
    isLoading: query.isLoading,
    error,
    isUnauthorized: error?.status === 401,
    isForbidden: error?.status === 403,
  };
}
