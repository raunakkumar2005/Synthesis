import { useEffect, useState } from "react"
import { ArrowRight, FileText, Plus, Search } from "lucide-react"
import NewsList from "../components/NewsList"
import Notice from "../components/Notice"
import { JobStatus, listResearch, RunSummary } from "../lib/api"
import { formatDate, formatDuration } from "../lib/format"
import { paths } from "../lib/router"

const STATUS: Record<JobStatus, { label: string; className: string }> = {
  queued: { label: "Queued", className: "text-info" },
  running: { label: "Running", className: "text-info" },
  done: { label: "Complete", className: "text-success" },
  error: { label: "Failed", className: "text-danger" },
}

export default function HistoryScreen() {
  const [runs, setRuns] = useState<RunSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState("")
  const [status, setStatus] = useState<JobStatus | "all">("all")
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    listResearch().then(
      (result) => active && setRuns(result),
      (cause: Error) => active && setError(cause.message),
    )
    return () => {
      active = false
    }
  }, [attempt])

  const search = filter.trim().toLowerCase()
  const shown =
    runs?.filter(
      (run) =>
        (status === "all" || run.status === status) &&
        run.query.toLowerCase().includes(search),
    ) ?? []
  return (
    <main
      id="main-content"
      tabIndex={-1}
      className="workspace-width outline-none"
    >
      <header className="mb-7 flex flex-wrap items-end justify-between gap-4 border-b border-border pb-6">
        <div>
          <p className="eyebrow mb-3">Research workspace</p>
          <h1 className="display-heading">Research history.</h1>
          <p className="mt-3 text-sm text-muted-foreground">
            Your 100 most recent runs, saved to your account.
          </p>
        </div>
        <a href={paths.landing} className="action-primary">
          <Plus size={16} aria-hidden="true" /> New research
        </a>
      </header>

      <NewsList />

      {error && (
        <Notice tone="danger" title="History can't be loaded">
          <p>{error}</p>
          <button
            type="button"
            onClick={() => {
              setError(null)
              setAttempt((current) => current + 1)
            }}
            className="mt-2 font-bold text-link underline"
          >
            Try again
          </button>
        </Notice>
      )}
      {!runs && !error && (
        <p role="status" className="text-sm text-muted-foreground">
          Loading history
        </p>
      )}
      {runs?.length === 0 && (
        <Notice title="No runs yet">
          <a href={paths.landing} className="text-link underline">
            Ask your first research question
          </a>
        </Notice>
      )}

      {runs && runs.length > 0 && (
        <>
          <div className="mb-4 flex flex-wrap gap-3">
            <div className="relative w-full sm:max-w-md">
              <Search
                size={16}
                aria-hidden="true"
                className="pointer-events-none absolute top-3.5 left-3 text-muted-foreground"
              />
              <input
                type="search"
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
                aria-label="Filter runs by question"
                placeholder="Search research questions"
                className="h-11 w-full rounded-lg border border-border bg-card pr-3 pl-9 text-sm placeholder:text-muted-foreground"
              />
            </div>
            <select
              aria-label="Filter runs by status"
              value={status}
              onChange={(event) =>
                setStatus(event.target.value as JobStatus | "all")
              }
              className="h-11 rounded-lg border border-border bg-card px-3 text-sm"
            >
              <option value="all">All statuses</option>
              {Object.entries(STATUS).map(([value, { label }]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          {shown.length === 0 ? (
            <Notice title="No matching runs">
              Try a different question or status.
            </Notice>
          ) : (
            <ul className="surface divide-y divide-border overflow-hidden">
              {shown.map(({ id, query, status, created_at, metrics }) => (
                <li key={id}>
                  <a
                    href={status === "done" ? paths.report(id) : paths.run(id)}
                    className="flex items-center gap-3 p-4 hover:bg-secondary focus-visible:outline-offset-[-3px] sm:gap-4 sm:px-5"
                  >
                    <FileText
                      aria-hidden="true"
                      size={18}
                      className="shrink-0 text-link"
                    />
                    <span className="min-w-0 flex-1">
                      <span className="text-sm font-bold break-words sm:text-base">
                        {query}
                      </span>
                      <span className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                        <span className={STATUS[status].className}>
                          {STATUS[status].label}
                        </span>
                        <span>{formatDate(created_at)}</span>
                        {metrics && (
                          <>
                            <span>
                              {metrics.sourcesUsed} of {metrics.sourcesTotal}{" "}
                              sources used
                            </span>
                            <span>{formatDuration(metrics.latencyMs)}</span>
                            {metrics.claims && (
                              <span>
                                {metrics.claims.supported} of{" "}
                                {metrics.claims.total} claims supported
                              </span>
                            )}
                          </>
                        )}
                      </span>
                    </span>
                    <ArrowRight
                      aria-hidden="true"
                      size={15}
                      className="shrink-0 text-muted-foreground"
                    />
                  </a>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </main>
  )
}
