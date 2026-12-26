"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest, setActiveOrgId } from "@/lib/api";

export interface OrgSummary {
  id: string;
  name: string;
  slug: string;
  role?: string;
  default_timezone: string;
  default_currency: string;
}

export interface UserSession {
  id: string;
  email: string;
  full_name: string;
  phone: string | null;
  preferred_language: "en" | "am";
  is_platform_admin: boolean;
  role: string | null;
  active_organization: OrgSummary | null;
  organizations?: OrgSummary[];
}

export function useSession() {
  const queryClient = useQueryClient();
  const query = useQuery<UserSession | null>({
    queryKey: ["auth", "me"],
    queryFn: async () => {
      try {
        const me = await apiRequest<UserSession>("/auth/me");
        if (me.active_organization) {
          setActiveOrgId(me.active_organization.id);
        }
        return me;
      } catch {
        return null;
      }
    },
    retry: false,
    staleTime: 60_000,
  });

  const logout = async () => {
    try {
      await apiRequest("/auth/logout", { method: "POST" });
    } finally {
      setActiveOrgId(null);
      queryClient.setQueryData(["auth", "me"], null);
      queryClient.clear();
    }
  };

  return {
    user: query.data ?? null,
    isLoading: query.isLoading,
    refetch: query.refetch,
    logout,
  };
}
