import { useEffect, useState } from "react";
import { keepPreviousData, useQuery, type UseQueryOptions } from "@tanstack/react-query";
import { apiFetch, type QueryParams } from "./client";
import type { Paginated } from "./types";

export function cleanParams(params: Record<string, string | number | boolean | null | undefined>): QueryParams {
  const out: QueryParams = {};
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === "") return;
    out[key] = value;
  });
  return out;
}

/** Fetch a standard DRF paginated list. */
export function usePaginated<T>(
  key: unknown[],
  path: string,
  params: Record<string, string | number | boolean | null | undefined>,
  options?: { enabled?: boolean; staleTime?: number; auth?: "session" | "none" },
) {
  const cleaned = cleanParams(params);
  const auth = options?.auth ?? "session";
  return useQuery<Paginated<T>>({
    queryKey: [...key, path, cleaned, auth],
    queryFn: () => apiFetch<Paginated<T>>(path, { query: cleaned, auth }),
    placeholderData: keepPreviousData,
    enabled: options?.enabled ?? true,
    staleTime: options?.staleTime ?? 15_000,
  });
}

/** Fetch a resource that may be either a plain array or a paginated envelope. */
export function useListResult<T>(
  key: unknown[],
  path: string,
  params: Record<string, string | number | boolean | null | undefined> = {},
  options?: { enabled?: boolean; auth?: "session" | "none"; staleTime?: number },
) {
  const cleaned = cleanParams(params);
  const auth = options?.auth ?? "session";
  return useQuery<Paginated<T> | T[]>({
    queryKey: [...key, path, cleaned, auth],
    queryFn: () => apiFetch<Paginated<T> | T[]>(path, { query: cleaned, auth }),
    enabled: options?.enabled ?? true,
    staleTime: options?.staleTime ?? 0,
  });
}

export function useApiQuery<T>(
  key: unknown[],
  path: string | null,
  options?: Omit<UseQueryOptions<T>, "queryKey" | "queryFn"> & { auth?: "session" | "none" },
) {
  const { auth, ...rest } = options ?? {};
  return useQuery<T>({
    queryKey: [...key, path, auth ?? "session"],
    queryFn: () => apiFetch<T>(path as string, { auth: auth ?? "session" }),
    enabled: Boolean(path) && (rest.enabled ?? true),
    ...rest,
  });
}

export function useDebouncedValue<T>(value: T, delay = 350): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}

export function extractItems<T>(data: Paginated<T> | T[] | undefined | null): T[] {
  if (!data) return [];
  if (Array.isArray(data)) return data;
  return Array.isArray(data.results) ? data.results : [];
}

export function totalCount<T>(data: Paginated<T> | T[] | undefined | null): number {
  if (!data) return 0;
  if (Array.isArray(data)) return data.length;
  return typeof data.count === "number" ? data.count : extractItems(data).length;
}
