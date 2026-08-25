/**
 * Domain vocabulary, served from the backend.
 *
 * Every user-facing noun comes from here. Hardcoding "Ward Pulse" or "Report
 * an issue" would break the urban_ward -> campus switch, which is a demo
 * feature and the whole evidence for the platform claim.
 */

import { useQuery } from "@tanstack/react-query";
import { createContext, use, type ReactNode } from "react";

import { api } from "./api";
import type { DomainProfile } from "./types";

const ProfileContext = createContext<DomainProfile | null>(null);

export function ProfileProvider({ children }: { children: ReactNode }) {
  const { data } = useQuery({
    queryKey: ["profile"],
    queryFn: api.profile.get,
    staleTime: 60_000,
  });

  return <ProfileContext value={data ?? null}>{children}</ProfileContext>;
}

export function useProfile(): DomainProfile | null {
  return use(ProfileContext);
}

/**
 * Look up a term, falling back to a sensible English word rather than showing
 * a raw key while the profile loads.
 */
export function useTerm(): (key: string, fallback?: string) => string {
  const profile = use(ProfileContext);
  return (key, fallback) => profile?.terminology?.[key] ?? fallback ?? key;
}

export function useCategoryLabel(): (key: string | null) => string {
  const profile = use(ProfileContext);
  return (key) => {
    if (!key) return "Uncategorised";
    return profile?.categories.find((c) => c.key === key)?.label ?? key;
  };
}

export function useStatusLabel(): (key: string) => string {
  const profile = use(ProfileContext);
  return (key) =>
    profile?.statuses.find((s) => s.key === key)?.label ??
    key.replace(/_/g, " ").replace(/\b\w/, (c) => c.toUpperCase());
}
