import { useCallback, useEffect, useState } from "react";
import { Account, ApiError, getAccount, SIGNED_OUT, signOut } from "./api";

/** The signed-in account: undefined while loading, null when signed out. */
export function useAccount() {
  const [account, setAccount] = useState<Account | null | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    getAccount(controller.signal).then((result) => {
      if (!controller.signal.aborted) setAccount(result);
    }, (cause) => {
      if (controller.signal.aborted) return;
      if (cause instanceof ApiError && cause.status === 401) setAccount(null);
      else setError(cause instanceof Error ? cause.message : "Something went wrong.");
    });
    const onSignedOut = () => setAccount(null);
    window.addEventListener(SIGNED_OUT, onSignedOut);
    return () => {
      controller.abort();
      window.removeEventListener(SIGNED_OUT, onSignedOut);
    };
  }, [attempt]);

  const leave = useCallback(async () => {
    try {
      await signOut();
      setAccount(null);
    } catch (cause) {
      // Staying signed in silently would be unsafe on a shared computer.
      window.alert(`You are still signed in. ${cause instanceof Error ? cause.message : ""}`);
    }
  }, []);

  const retry = () => {
    setError(null);
    setAttempt((current) => current + 1);
  };
  return { account, setAccount, error, leave, retry };
}
