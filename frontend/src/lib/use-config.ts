"use client";

import { useQuery } from "@tanstack/react-query";
import { apiRequest } from "./api";
import { useLocale } from "@/components/providers";

export interface BusinessConfigBundle {
  organization_id: string;
  organization_slug: string;
  business_type: {
    slug: string;
    name: string;
    name_am: string | null;
    icon: string;
    category: string;
    is_builtin: boolean;
  };
  safety_notice: string;
  modules: Record<string, boolean>;
  module_catalog: Record<string, { name: string; description: string }>;
  terminology: { en: Record<string, string>; am: Record<string, string> };
  theme: {
    preset: string;
    primary_color: string;
    accent_color: string;
    background_style: string;
    logo_url: string | null;
    cover_image_url: string | null;
    map_url: string | null;
  };
  custom_fields: Array<{
    id: string;
    entity_type: string;
    field_key: string;
    label: string;
    field_type: string;
    options: string[];
    is_required: boolean;
  }>;
  default_staff_roles: string[];
}

export function useBusinessConfig(enabled = true) {
  const { locale } = useLocale();
  const query = useQuery<BusinessConfigBundle>({
    queryKey: ["business-config"],
    enabled,
    queryFn: () => apiRequest<BusinessConfigBundle>("/config/current"),
    staleTime: 30_000,
  });

  const config = query.data;

  const term = (key: string, fallback: string): string => {
    if (!config) return fallback;
    return config.terminology?.[locale]?.[key] || config.terminology?.en?.[key] || fallback;
  };

  const isModuleEnabled = (moduleKey: string): boolean => {
    if (!config) return true;
    return config.modules?.[moduleKey] !== false;
  };

  return {
    config,
    isLoading: query.isLoading,
    refetch: query.refetch,
    term,
    isModuleEnabled,
  };
}
