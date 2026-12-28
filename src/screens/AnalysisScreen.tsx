import { useEffect, useState } from "react"
import { ArrowLeft, Download, Loader, RefreshCw, Trash2 } from "lucide-react"
import DisagreementMap from "../components/DisagreementMap"
import EvidenceTable from "../components/EvidenceTable"
import Notice from "../components/Notice"
import ReviewUpdate from "../components/ReviewUpdate"
import VivaPractice from "../components/VivaPractice"
import { AnalysisKind, createAnalysis, deleteAnalysis, getTableUrl, MapResult, markReviewRead, newsChanged, ReviewUpdateResult, TableResult, VivaResult } from "../lib/api"
import { formatDate } from "../lib/format"
import { navigate, paths } from "../lib/router"
import { useAnalysis } from "../lib/useAnalysis"

const HEADINGS: Record<AnalysisKind, { title: string; body: string }> = {
  audit: { title: "Draft check.", body: "" },
  table: {
    title: "Evidence table.",
    body: "Open a cell to see the sentence it comes from. Cells that couldn't be tied to a sentence in the paper are left out.",
  },
  map: {
    title: "Where papers disagree.",
    body: "Each position is tied to a sentence in the paper and checked a second time. The possible reasons are an AI model's suggestions, so confirm them in the papers.",
  },
  viva: {
    title: "Viva practice.",
    body: "Answer as you would aloud. This is AI feedback for practice, not a prediction of your result.",
  },
  update: {
    title: "What's new.",
    body: "Papers and retractions since your report. Your report itself is not changed.",
  },
}

function origin(target: string): { path: string; label: string } {
  const [place, id] = target.split(":")
  if (place === "project") return { path: paths.project(id), label: "Back to project" }
  if (place === "audit") return { path: paths.draft(id), label: "Back to draft" }
  return { path: paths.report(id), label: "Back to report" }
}

export default function AnalysisScreen({
  id,
  onRunAgain,
}: {
  id: string
  onRunAgain: (question: string) => void
}) {
  const { analysis, setAnalysis, error, retry } = useAnalysis(id)
  const [actionError, setActionError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const updatedJob =
    analysis?.kind === "update" && analysis.status === "done" ? analysis.target.split(":")[1] : null

  useEffect(() => {
    // Opening an update clears its notification. If this fails, it is only shown again.
    if (updatedJob) markReviewRead(updatedJob).then(newsChanged, () => undefined)
  }, [updatedJob])

  if (!analysis || analysis.kind === "audit") {
    return (
      <main id="main-content" tabIndex={-1} className="workspace-width max-w-2xl outline-none">
        {error || analysis ? (
          <Notice tone="danger" title="This can't be loaded">
            <p>{error ?? "Open this from your drafts instead."}</p>
            <button type="button" onClick={retry} className="mt-2 text-link underline">
              Try again
            </button>
          </Notice>
        ) : (
          <p role="status" className="text-sm text-muted-foreground">
            Loading
          </p>
        )}
      </main>
    )
  }

  const { kind, target, status } = analysis
  const back = origin(target)
  const { title, body } = HEADINGS[kind]
  const running = status === "running"
  const run = async (action: () => Promise<void>) => {
    setActionError(null)
    setBusy(true)
    try {
      await action()
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "That didn't work.")
    }
    setBusy(false)
  }
  const again = () =>
    run(async () => {
      if (kind !== "update") navigate(paths.analysis((await createAnalysis(kind, target)).id))
    })
  const remove = () => {
    if (!window.confirm("Delete this? This can't be undone.")) return
    void run(async () => {
      await deleteAnalysis(id)
      window.location.hash = back.path
    })
  }
  const result = analysis.result as Partial<TableResult & MapResult & VivaResult>
  return (
    <main id="main-content" tabIndex={-1} className="workspace-width outline-none">
      <header className="mb-7 border-b border-border pb-6">
        <a href={back.path} className="mb-5 inline-flex items-center gap-2 text-sm font-bold text-muted-foreground hover:text-link">
          <ArrowLeft size={15} aria-hidden="true" /> {back.label}
        </a>
        <h1 className="display-heading">{title}</h1>
        {result.question && <p className="mt-3 max-w-3xl text-base font-semibold break-words">{result.question}</p>}
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-muted-foreground">{body}</p>
        <div className="mt-4 flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
          <span>{formatDate(analysis.created_at)}</span>
          {kind === "table" && result.rows && (
            <a href={getTableUrl(id)} className="action-secondary">
              <Download size={15} aria-hidden="true" /> CSV for Excel
            </a>
          )}
          {!running && kind !== "update" && (
            <button type="button" disabled={busy} onClick={again} className="action-secondary disabled:opacity-55">
              <RefreshCw size={14} aria-hidden="true" /> {kind === "viva" ? "New questions" : "Make a new one"}
            </button>
          )}
          <button type="button" disabled={busy} onClick={remove} className="inline-flex items-center gap-1.5 p-2 hover:text-danger">
            <Trash2 size={14} aria-hidden="true" /> Delete
          </button>
        </div>
        {actionError && (
          <p role="alert" className="mt-3 text-sm text-danger">
            {actionError}
          </p>
        )}
      </header>
      {running && (
        <p role="status" className="mb-5 text-sm">
          <Loader size={14} aria-hidden="true" className="mr-2 inline animate-spin" />
          {analysis.progress || "Starting"}
        </p>
      )}
      {(status === "error" || error) && (
        <div className="mb-5">
          <Notice tone="danger" title={status === "error" ? "This didn't finish" : "Updates stopped"}>
            {status === "error" ? analysis.error : error}
          </Notice>
        </div>
      )}
      {!!result.leftOut && (
        <p className="mb-4 text-sm text-warning">
          Only the first {result.sources?.length} papers are included; {result.leftOut} more were left out.
        </p>
      )}
      {kind === "table" && result.rows && <EvidenceTable result={result as TableResult} running={running} />}
      {kind === "map" && result.issues && status === "done" && <DisagreementMap result={result as MapResult} />}
      {analysis.kind === "update" && status === "done" && (
        <ReviewUpdate result={analysis.result as ReviewUpdateResult} onRunAgain={onRunAgain} />
      )}
      {kind === "viva" && result.questions && (
        <VivaPractice id={id} result={result as VivaResult} onUpdate={setAnalysis} />
      )}
    </main>
  )
}
