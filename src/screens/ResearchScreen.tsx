import { useEffect, useState } from "react"
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle,
  Loader,
} from "lucide-react"
import Notice from "../components/Notice"
import ProgressStepper from "../components/ProgressStepper"
import SourceCard from "../components/SourceCard"
import { AgentEvent, Stage } from "../lib/api"
import { formatDuration } from "../lib/format"
import { paths } from "../lib/router"
import { useResearchJob } from "../lib/useResearchJob"

const WORKING: Record<Stage, string> = {
  planning: "Planning search angles",
  researching: "Searching databases and reading papers",
  critiquing: "Critiquing each source",
  writing: "Writing the report",
  verifying: "Checking each cited claim against its source",
  done: "Finishing",
}

function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return (
    <span className="font-mono text-xs text-muted-foreground">
      {formatDuration(Math.max(0, now - since * 1000)).replace(/\.\d/, "")}
    </span>
  )
}

function AgentCard({ event }: { event: AgentEvent }) {
  const flagged = event.status === "flagged"
  return (
    <li className="surface animate-fade-in-up p-4 sm:p-5">
      <div className="mb-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <span className="text-sm font-semibold">{event.agent}</span>
        <span
          className={`flex items-center gap-1 ${
            flagged ? "text-warning" : "text-success"
          }`}
        >
          {flagged ? <AlertTriangle size={12} /> : <CheckCircle size={12} />}
          {flagged ? "Needs attention" : "Done"}
        </span>
        <span className="ml-auto font-mono text-muted-foreground">
          {event.timestamp}
        </span>
      </div>
      <p className="text-sm leading-relaxed">{event.summary}</p>
      <details className="mt-2 text-xs leading-relaxed text-muted-foreground">
        <summary className="cursor-pointer">Details</summary>
        <p className="mt-2 break-words">{event.reasoning}</p>
        {event.model && <p className="mt-2 font-mono">{event.model}</p>}
      </details>
    </li>
  )
}

export default function ResearchScreen({ jobId }: { jobId: string }) {
  const { job, error, retry } = useResearchJob(jobId)
  const running = job?.status === "queued" || job?.status === "running"

  return (
    <main
      id="main-content"
      tabIndex={-1}
      className="workspace-width outline-none"
    >
      <a
        href={paths.history}
        className="mb-5 inline-flex items-center gap-2 text-sm font-bold text-muted-foreground hover:text-link"
      >
        <ArrowLeft size={15} aria-hidden="true" /> Research history
      </a>
      {job && (
        <header className="surface mb-7 p-4 sm:p-6">
          <div className="mb-3 flex items-center justify-between gap-3">
            <p className="eyebrow">Research progress</p>
            {running && <Elapsed since={job.created_at} />}
          </div>
          <h1 className="display-heading !text-4xl sm:!text-5xl">
            {job.query}
          </h1>
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <ProgressStepper
              stage={job.stage}
              failed={job.status === "error"}
              completed={job.events.map(({ agent }) => agent)}
            />
            {job.report && (
              <a href={paths.report(job.id)} className="action-primary">
                {running ? "Read while claims are checked" : "View report"}{" "}
                <ArrowRight size={14} />
              </a>
            )}
          </div>
        </header>
      )}

      {error && (
        <div className="mb-5">
          <Notice
            tone="danger"
            title={job ? "Run updates stopped" : "This run can't be loaded"}
          >
            <p>{error}</p>
            <button
              type="button"
              onClick={retry}
              className="mt-2 text-link underline"
            >
              Try again
            </button>
          </Notice>
        </div>
      )}
      {job?.status === "error" && (
        <div className="mb-5">
          <Notice tone="danger" title="This run failed">
            {job.error}{" "}
            <a href={paths.landing} className="text-link underline">
              Start a new run
            </a>
          </Notice>
        </div>
      )}
      {!job && !error && (
        <p role="status" className="text-sm text-muted-foreground">
          Loading run
        </p>
      )}

      {job && (
        <div className="grid gap-7 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <section aria-label="Agent activity">
            <h2 className="mb-3 text-lg font-bold">Activity</h2>
            <ol className="flex flex-col gap-3">
              {job.events.map((event) => (
                <AgentCard key={event.agent} event={event} />
              ))}
            </ol>
            {running && !error && (
              <div
                role="status"
                className="mt-3 rounded-lg border border-dashed border-border p-4 text-sm"
              >
                <Loader size={13} className="mr-2 inline animate-spin" />
                {WORKING[job.stage]}
                {job.stage === "researching" && (
                  <p className="mt-1.5 text-xs text-muted-foreground">
                    The first run after the server starts can take up to a
                    minute longer while the ranking model loads.
                  </p>
                )}
              </div>
            )}
          </section>
          <section aria-label="Sources">
            <h2 className="mb-3 text-lg font-bold">
              Sources ({job.sources.length})
            </h2>
            <div className="flex flex-col gap-2">
              {job.sources.map((source) => (
                <SourceCard key={source.id} source={source} />
              ))}
              {job.sources.length === 0 && (
                <p className="text-sm text-muted-foreground">
                  {running
                    ? "Sources appear here once the search finishes."
                    : "No sources were found."}
                </p>
              )}
            </div>
          </section>
        </div>
      )}
    </main>
  )
}
