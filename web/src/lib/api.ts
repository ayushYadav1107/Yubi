"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

/** Turn FastAPI's error bodies (a string, or a list of validation errors) into one readable line. */
export function describeError(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((e: { loc?: (string | number)[]; msg?: string }) => {
        const where = (e.loc ?? []).filter((p) => p !== "body").join(".");
        return where ? `${where}: ${e.msg}` : (e.msg ?? "invalid");
      })
      .join("; ");
  }
  return `request failed (HTTP ${status})`;
}

export interface Timed<T> {
  data: T;
  /** server-side time from the Server-Timing header, in ms */
  serverMs: number | null;
  /** browser round trip, in ms */
  roundTripMs: number;
}

export async function request<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<Timed<T>> {
  const t0 = performance.now();
  let res: Response;
  try {
    res = await fetch(path, {
      method: body === undefined ? "GET" : "POST",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError("Cannot reach the pricing API. Is `python -m bondengine serve` running?", 0);
  }
  const text = await res.text();
  let parsed: unknown = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    // a proxy error page; fall through to the status message
  }
  if (!res.ok) {
    const msg = res.status >= 500 && parsed === null
      ? "The pricing API is unavailable (proxy error). Is it running on port 8000?"
      : describeError(res.status, parsed);
    throw new ApiError(msg, res.status);
  }
  const timing = res.headers.get("server-timing")?.match(/dur=([\d.]+)/);
  return { data: parsed as T, serverMs: timing ? Number(timing[1]) : null, roundTripMs: performance.now() - t0 };
}

export interface Resource<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  serverMs: number | null;
  roundTripMs: number | null;
}

/**
 * Run `fetcher` whenever `key` changes (pass null to skip); the latest call
 * wins, earlier in-flight requests are aborted.
 */
export function useResource<T>(key: string | null, fetcher: (signal: AbortSignal) => Promise<Timed<T>>) {
  const [state, setState] = useState<Resource<T>>({
    data: null, error: null, loading: key !== null, serverMs: null, roundTripMs: null,
  });
  const fetcherRef = useRef(fetcher);
  useEffect(() => {
    fetcherRef.current = fetcher;
  });

  const [tick, setTick] = useState(0);
  const reload = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    if (key === null) return;
    const ctl = new AbortController();
    // eslint-disable-next-line react-hooks/set-state-in-effect -- start of an async load
    setState((s) => ({ ...s, loading: true, error: null }));
    fetcherRef.current(ctl.signal).then(
      (r) => setState({ data: r.data, error: null, loading: false, serverMs: r.serverMs, roundTripMs: r.roundTripMs }),
      (e: Error) => {
        // Drop the previous result: numbers for another input must never sit under an error.
        if (e.name !== "AbortError") setState({ data: null, error: e.message, loading: false, serverMs: null, roundTripMs: null });
      },
    );
    return () => ctl.abort();
  }, [key, tick]);

  return { ...state, reload };
}

/** `value`, but only after it has stopped changing for `ms` (keeps typing from firing a request per key). */
export function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setV(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return v;
}

/** GET helper: `useGet<Meta>("/api/v1/meta")`. */
export function useGet<T>(path: string | null) {
  return useResource<T>(path, (signal) => request<T>(path as string, undefined, signal));
}

/** POST helper keyed by the JSON body, so identical bodies are not re-sent. */
export function usePost<T>(path: string, body: unknown | null) {
  const key = body === null ? null : `${path}|${JSON.stringify(body)}`;
  return useResource<T>(key, (signal) => request<T>(path, body, signal));
}
