import { useEffect, useState } from "react"
import { GitCompareArrows, Loader, MessagesSquare, Table2 } from "lucide-react"
import { AnalysisKind, AnalysisSummary, createAnalysis, listAnalyses } from "../lib/api"
import { navigate, paths } from "../lib/router"

type Kind = Exclude<AnalysisKind, "audit" | "update">
const KINDS = {
  table: {
    label: "Evidence table",
    body: "Method, sample, findings and limitations of each paper",
    Icon: Table2,
  },
  map: {
    label: "Disagreement map",
    body: "Where the papers part ways, and possible reasons",
    Icon: GitCompareArrows,
  },
  viva: {
    label: "Viva practice",
    body: "Questions an examiner might ask, with feedback",
    Icon: MessagesSquare,
  },
} satisfies Record<Kind, unknown>

/** Opens the latest analysis of each kind, or starts the first one. */
export default function AnalysisLauncher({
  target,
  kinds,
}: {
  target: string
  kinds: Kind[]
}) {
  const [existing, setExisting] = useState<AnalysisSummary[]>([])
  const [starting, setStarting] = useState<Kind | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    // If this fails, the buttons still start new analyses.
    listAnalyses({ target }).then(
      (result) => {
        if (active) setExisting(result)
      },
      () => undefined,
    )
    return () => {
      active = false
    }
  }, [target])

  const open = async (kind: Kind) => {
    const latest = existing.find((item) => item.kind === kind)
    if (latest) return navigate(paths.analysis(latest.id))
    setError(null)
    setStarting(kind)
    try {
      navigate(paths.analysis((await createAnalysis(kind, target)).id))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Couldn't start this.")
      setStarting(null)
    }
  }

  return (
    <section aria-label="Go further" className="mb-7">
      <div className="grid gap-3 sm:grid-cols-[repeat(auto-fit,minmax(13rem,1fr))]">
        {kinds.map((kind) => {
          const { label, body, Icon } = KINDS[kind]
          return (
            <button
              key={kind}
              type="button"
              disabled={starting !== null}
              onClick={() => open(kind)}
              className="surface flex items-start gap-3 p-4 text-left hover:bg-secondary disabled:opacity-60"
            >
              {starting === kind ? (
                <Loader size={18} aria-hidden="true" className="mt-0.5 shrink-0 animate-spin text-link" />
              ) : (
                <Icon size={18} aria-hidden="true" className="mt-0.5 shrink-0 text-link" />
              )}
              <span>
                <span className="block text-sm font-bold">{label}</span>
                <span className="block text-xs leading-relaxed text-muted-foreground">
                  {existing.some((item) => item.kind === kind) ? "Open your latest one" : body}
                </span>
              </span>
            </button>
          )
        })}
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-danger">
          {error}
        </p>
      )}
    </section>
  )
}
