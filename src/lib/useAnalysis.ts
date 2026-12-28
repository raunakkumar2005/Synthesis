import { useCallback, useEffect, useState } from "react"
import { Analysis, ApiError, getAnalysis } from "./api"

const POLL_INTERVAL = 1500
const MAX_RETRIES = 6

/** Loads an analysis and follows it while it is running. */
export function useAnalysis(id: string) {
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const running = analysis?.status === "running"

  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout> | undefined
    let failures = 0
    const load = async () => {
      try {
        const next = await getAnalysis(id, controller.signal)
        if (controller.signal.aborted) return
        failures = 0
        setError(null)
        setAnalysis(next)
        if (next.status === "running") timer = setTimeout(load, POLL_INTERVAL)
      } catch (cause) {
        if (controller.signal.aborted) return
        const fatal =
          cause instanceof ApiError &&
          (cause.status === 404 || cause.status === 401)
        if (fatal || failures >= MAX_RETRIES)
          setError(cause instanceof Error ? cause.message : "Couldn't load this.")
        else timer = setTimeout(load, POLL_INTERVAL * ++failures)
      }
    }
    void load()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
    // Restarts when a finished analysis is started again.
  }, [id, attempt, running])

  const retry = useCallback(() => {
    setError(null)
    setAttempt((current) => current + 1)
  }, [])
  return { analysis, setAnalysis, error, retry }
}
