import { useState } from 'react';
import { toErrorInfo, type ErrorInfo } from './errors';

// Runs one request at a time and keeps its error for inline display.
export function useRequest() {
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<ErrorInfo | null>(null);
  const run = async (key: string, fn: () => Promise<void>): Promise<boolean> => {
    setPending(key);
    setError(null);
    try {
      await fn();
      return true;
    } catch (e) {
      setError(toErrorInfo(e));
      return false;
    } finally {
      setPending(null);
    }
  };
  return { pending, error, run };
}
