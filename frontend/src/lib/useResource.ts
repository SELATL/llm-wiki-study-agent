import { useEffect, useState } from 'react';
import { absoluteUrl, fetchText } from '../api';
import { toErrorInfo, type ErrorInfo } from './errors';

export interface Resource<T> {
  loading: boolean;
  data: T | null;
  error: ErrorInfo | null;
}

interface Loaded<T> extends Resource<T> {
  key: string | null;
}

/**
 * Loads `load()` whenever `key` changes; a null key loads nothing. A new key drops the old data,
 * while a new `version` refetches the same key and keeps showing the current data until it lands.
 */
export function useResource<T>(key: string | null, load: () => Promise<T>, version: unknown = 0): Resource<T> {
  const [state, setState] = useState<Loaded<T>>({ key: null, loading: false, data: null, error: null });

  useEffect(() => {
    if (key === null) {
      setState({ key, loading: false, data: null, error: null });
      return;
    }
    let alive = true;
    const kept = (s: Loaded<T>) => (s.key === key ? s.data : null);
    setState((s) => ({ key, loading: true, data: kept(s), error: null }));
    load().then(
      (data) => {
        if (alive) setState({ key, loading: false, data, error: null });
      },
      (e: unknown) => {
        if (alive) setState((s) => ({ key, loading: false, data: kept(s), error: toErrorInfo(e) }));
      },
    );
    return () => {
      alive = false;
    };
    // `load` is a fresh closure every render; `key` and `version` say when it means something new.
  }, [key, version]);

  return state.key === key ? state : { loading: key !== null, data: null, error: null };
}

/** Loads a served course file (path relative to the API base) as text. */
export function useText(path: string | null): Resource<string> {
  return useResource(path, () => fetchText(absoluteUrl(path!)));
}
