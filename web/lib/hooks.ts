"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { AroApiError } from "./api";

export interface FetchState<T> {
  data?: T;
  error?: AroApiError | Error;
  loading: boolean;
  refresh: () => void;
}

export function useFetch<T>(fn: () => Promise<T>, deps: ReadonlyArray<unknown> = []): FetchState<T> {
  const [data, setData] = useState<T | undefined>(undefined);
  const [error, setError] = useState<AroApiError | Error | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  const cancelled = useRef(false);

  useEffect(() => {
    cancelled.current = false;
    setLoading(true);
    setError(undefined);
    fn()
      .then((d) => { if (!cancelled.current) setData(d); })
      .catch((e) => { if (!cancelled.current) setError(e); })
      .finally(() => { if (!cancelled.current) setLoading(false); });
    return () => { cancelled.current = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);

  const refresh = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, refresh };
}
