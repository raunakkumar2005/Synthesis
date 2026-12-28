import { useEffect, useState } from "react";
import { ApiError, getResearch, getStreamUrl, isFinished, ResearchJob } from "./api";

const MAX_RETRIES = 6;
const POLL_INTERVAL = 2000;

/** Follows one job, using HTTP updates if the live stream is unavailable. */
export function useResearchJob(jobId: string) {
  const [job, setJob] = useState<ResearchJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let finished = false;
    let retries = 0;
    let socket: WebSocket | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let mode: "connecting" | "streaming" | "polling" = "connecting";
    let refreshing = false;
    let refreshQueued = false;
    const active = () => !controller.signal.aborted && !finished;

    const accept = (next: ResearchJob) => {
      if (!active()) return;
      finished = isFinished(next);
      retries = 0;
      setError(null);
      setJob(next);
    };

    const closeSocket = () => {
      if (socket) {
        socket.onclose = null;
        socket.onmessage = null;
        socket.close();
      }
    };

    async function refresh() {
      if (!active()) return;
      if (refreshing) {
        refreshQueued = true;
        return;
      }
      refreshing = true;
      clearTimeout(timer);
      try {
        accept(await getResearch(jobId, controller.signal));
        if (active() && mode === "connecting") connect();
      } catch (cause) {
        if (active()) {
          if (mode === "streaming") {
            mode = "polling";
            closeSocket();
          }
          const fatal = cause instanceof ApiError && (cause.status === 404 || cause.status === 401);
          if (fatal || retries >= MAX_RETRIES) {
            setError(cause instanceof Error ? cause.message : "Lost the connection to this run.");
          } else {
            timer = setTimeout(refresh, Math.min(500 * 2 ** retries++, 8000));
          }
        }
        return;
      } finally {
        refreshing = false;
      }
      if (!active()) return;
      if (refreshQueued) {
        refreshQueued = false;
        void refresh();
      } else if (mode === "polling") {
        timer = setTimeout(refresh, POLL_INTERVAL);
      }
    }

    function connect() {
      const poll = () => {
        mode = "polling";
        closeSocket();
        void refresh();
      };
      try {
        socket = new WebSocket(getStreamUrl(jobId));
        mode = "streaming";
        socket.onmessage = ({ data }) => {
          try {
            const event = JSON.parse(data);
            if (event.type === "snapshot" || event.type === "complete") accept(event.job);
            else void refresh();
          } catch {
            poll();
          }
        };
        socket.onclose = poll;
      } catch {
        poll();
      }
    }

    void refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
      closeSocket();
    };
  }, [jobId, attempt]);

  const retry = () => {
    setError(null);
    setAttempt((current) => current + 1);
  };
  return { job, error, retry };
}
