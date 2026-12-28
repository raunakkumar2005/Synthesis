import { useEffect, useState } from "react"
import { ArrowRight, Loader, RefreshCw } from "lucide-react"
import { checkReview, getReview, newsChanged, ReviewInterval, ReviewState, stopWatching, watchReport } from "../lib/api"
import { formatDay, plural } from "../lib/format"
import { paths } from "../lib/router"

const INTERVALS: [ReviewInterval, string][] = [
  [7, "Every week"],
  [30, "Every month"],
  [90, "Every 3 months"],
]
const POLL_INTERVAL = 2000

function outcome(update: ReviewState["updates"][number]): string {
  if (update.status === "running") return update.progress || "Starting"
  if (update.status === "error") return update.error ?? "This check failed."
  const parts = [
    update.papers > 0 && plural(update.papers, "new paper"),
    update.retractions > 0 && plural(update.retractions, "retraction"),
    update.challenges > 0 && `${plural(update.challenges, "claim")} challenged`,
  ].filter(Boolean)
  return parts.join(" · ") || "Nothing new"
}

/** Keeps one report up to date, and lists what each check found. */
export default function LivingReview({ jobId }: { jobId: string }) {
  const [state, setState] = useState<ReviewState | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const running = state?.updates[0]?.status === "running"

  useEffect(() => {
    let active = true
    let timer: ReturnType<typeof setTimeout> | undefined
    const load = () =>
      getReview(jobId).then(
        (next) => {
          if (!active) return
          setState(next)
          if (next.updates[0]?.status === "running") timer = setTimeout(load, POLL_INTERVAL)
          else if (running) newsChanged()
        },
        (cause: Error) => {
          if (active) setError(cause.message)
        },
      )
    void load()
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [jobId, running])

  const act = async (action: () => Promise<ReviewState>) => {
    setError(null)
    setBusy(true)
    try {
      setState(await action())
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "That didn't work.")
    }
    setBusy(false)
  }

  const watch = state?.watch
  return (
    <section aria-labelledby="living-heading" className="surface mb-7 p-4 text-sm leading-relaxed sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-60">
          <h2 id="living-heading" className="flex items-center gap-2 font-bold">
            <RefreshCw size={16} aria-hidden="true" className="text-link" /> Keep this up to date
          </h2>
          <p className="text-muted-foreground">
            {watch
              ? watch.last_checked
                ? `Last checked ${formatDay(watch.last_checked)}. Next check ${formatDay(watch.next_run)}.`
                : "The first check starts within a minute."
              : "Look for new papers on this question, and for retractions among those it cites."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <select
            aria-label="How often to check"
            disabled={!state || busy}
            value={watch?.days ?? ""}
            onChange={(event) => {
              const days = Number(event.target.value) as ReviewInterval | 0
              void act(async () => {
                if (days) return watchReport(jobId, days)
                await stopWatching(jobId)
                return getReview(jobId)
              })
            }}
            className="h-10 rounded-lg border border-border bg-card px-2"
          >
            <option value="">Off</option>
            {INTERVALS.map(([days, label]) => (
              <option key={days} value={days}>
                {label}
              </option>
            ))}
          </select>
          {watch && (
            <button
              type="button"
              disabled={busy || running}
              onClick={() => act(() => checkReview(jobId))}
              className="text-sm font-bold text-link hover:underline disabled:opacity-55"
            >
              Check now
            </button>
          )}
        </div>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-danger">
          {error}
        </p>
      )}
      {!!state?.updates.length && (
        <ul className="mt-4 divide-y divide-border border-t border-border">
          {state.updates.map((update) => (
            <li key={update.id} className="py-2.5 last:pb-0">
              {update.status === "running" ? (
                <p role="status" className="flex items-center gap-2">
                  <Loader size={13} aria-hidden="true" className="animate-spin" /> {outcome(update)}
                </p>
              ) : (
                <a href={paths.analysis(update.id)} className="flex items-center gap-3 hover:text-link">
                  <span className="min-w-0 flex-1">
                    <span className={update.papers || update.retractions ? "font-bold" : ""}>{outcome(update)}</span>
                    <span className="text-muted-foreground"> · {formatDay(update.created_at)}</span>
                  </span>
                  {watch?.unread === update.id && (
                    <span className="rounded-full bg-primary px-2 text-xs leading-5 text-primary-foreground">New</span>
                  )}
                  <ArrowRight size={14} aria-hidden="true" />
                </a>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
