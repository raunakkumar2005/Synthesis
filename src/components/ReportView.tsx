import { ReactNode, useCallback, useEffect, useMemo, useState } from "react"
import { List, Loader, MessageSquare, ShieldCheck } from "lucide-react"
import ClaimPanel from "./ClaimPanel"
import ClaimVerdictLabel from "./ClaimVerdictLabel"
import CitedText from "./CitedText"
import SourceCard from "./SourceCard"
import { Claim, isFinished, Report, ReportJob } from "../lib/api"
import { formatDate, formatDuration, plural } from "../lib/format"

type TextField = Exclude<keyof Report, "title" | "sections" | "references" | "claims" | "metrics">
const BEFORE_FINDINGS: [string, TextField][] = [
  ["Abstract", "abstract"],
  ["Introduction", "introduction"],
  ["Background", "background"],
  ["Evidence overview", "evidence_overview"],
]
const AFTER_FINDINGS: [string, TextField][] = [
  ["Where sources agree", "agreement"],
  ["Contradictions and tensions", "contradictions"],
  ["Critical analysis", "critical_analysis"],
  ["Implications", "implications"],
  ["Discussion", "discussion"],
  ["Conclusion", "conclusion"],
  ["Limitations", "limitations"],
  ["How the evidence was weighed", "synthesis_notes"],
]

function EvidenceCheck({
  report,
  checking,
  onSelect,
}: {
  report: Report
  checking: boolean
  onSelect: (claim: Claim) => void
}) {
  const { metrics, claims = [] } = report
  const counts = metrics.claims
  const weak = claims.filter(
    ({ verdict }) =>
      verdict === "partial" ||
      verdict === "contradicted" ||
      verdict === "not_found",
  )
  const sources = [
    `${metrics.sourcesUsed} of ${plural(metrics.sourcesTotal, "source")} used`,
    `${metrics.sourcesFullText} read in full`,
    metrics.sourcesRejected > 0 && `${metrics.sourcesRejected} rejected`,
    metrics.sourcesNotAssessed > 0 &&
      `${metrics.sourcesNotAssessed} not assessed`,
    metrics.invalidCitations > 0 &&
      `${plural(metrics.invalidCitations, "citation")} to unknown sources`,
    !!metrics.uncitedSentences &&
      `${plural(metrics.uncitedSentences, "sentence")} in the findings without a citation`,
  ].filter(Boolean)
  return (
    <aside
      aria-label="Evidence check"
      className="surface mb-7 p-4 text-sm leading-relaxed sm:p-5"
    >
      <h2 className="mb-2 flex items-center gap-2 font-bold">
        <ShieldCheck size={18} aria-hidden="true" className="text-link" />{" "}
        Evidence check
      </h2>
      {counts && counts.total > 0 ? (
        <>
          <p className="font-semibold">
            {counts.supported} of {plural(counts.total, "cited claim")}{" "}
            supported by {counts.total === 1 ? "its source" : "their sources"}
          </p>
          <p className="text-muted-foreground">
            {[
              counts.partial > 0 && `${counts.partial} partly supported`,
              counts.contradicted > 0 && `${counts.contradicted} contradicted`,
              counts.notFound > 0 &&
                `${counts.notFound} not found in the source`,
              counts.notChecked > 0 &&
                `${counts.notChecked} ${
                  checking ? "still to check" : "not checked"
                }`,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </>
      ) : (
        <p className="text-warning">
          Claims haven't been checked against their sources.
        </p>
      )}
      <p className="mt-1.5 text-muted-foreground">{sources.join(" · ")}</p>
      {checking && (
        <p role="status" className="mt-1.5">
          <Loader size={12} className="mr-1.5 inline animate-spin" />
          Checking claims
        </p>
      )}
      {weak.length > 0 && (
        <details className="mt-3">
          <summary className="cursor-pointer font-medium text-warning">
            Review {plural(weak.length, "claim")} before you rely on this report
          </summary>
          <ul className="mt-2 flex flex-col gap-2">
            {weak.map((claim, index) => (
              <li key={index}>
                <button
                  type="button"
                  onClick={() => onSelect(claim)}
                  className="text-left hover:underline"
                >
                  <span className="mr-2 text-xs">
                    <ClaimVerdictLabel verdict={claim.verdict} />
                  </span>
                  {claim.text.replace(/\s*\[[^\]]*\]/g, "")}
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
      <p className="mt-3 text-xs text-muted-foreground">
        Automated checks can be wrong. Read the original before you cite it.
      </p>
    </aside>
  )
}

function reveal(id: string) {
  const element = document.getElementById(id)
  element?.scrollIntoView({ block: "nearest" })
  element?.focus({ preventScroll: true })
}

interface ReportViewProps {
  job: ReportJob
  /** Shown above the title. */
  eyebrow: ReactNode
  /** Shown beside the date, such as export and sharing. */
  actions?: ReactNode
  /** Shown above the report text. */
  notice?: ReactNode
  /** Shown between the evidence check and the report text. */
  extras?: ReactNode
  /** False once live updates have stopped. */
  live?: boolean
  /** Comments on one claim, or on the whole report for null. */
  comments: (anchor: number | null) => ReactNode
  /** Positions of claims that have open comments. */
  commented: number[]
}

/** A report with its evidence. Used by its owner and, read-only, by people they share it with. */
export default function ReportView({
  job,
  eyebrow,
  actions,
  notice,
  extras,
  live = true,
  comments,
  commented,
}: ReportViewProps) {
  const [selected, setSelected] = useState<{ id: string } | null>(null)
  // Kept as a position, because verdict updates replace the claim objects.
  const [claimIndex, setClaimIndex] = useState<{ value: number } | null>(null)
  const sources = useMemo(
    () => new Map(job.sources.map((source) => [source.id, source])),
    [job],
  )

  // `selected` is a new object on every click, so repeat clicks scroll again.
  useEffect(() => {
    if (!selected) return
    reveal(`source-${selected.id}`)
  }, [selected])

  useEffect(() => {
    if (claimIndex) reveal("claim-panel")
  }, [claimIndex])

  const claims = job.report?.claims
  const selectClaim = useCallback(
    (claim: Claim) => setClaimIndex({ value: claims?.indexOf(claim) ?? -1 }),
    [claims],
  )

  const report = job.report
  if (!report) return null

  const usedIds = new Set(report.references.map((reference) => reference.id))
  const used = job.sources.filter((source) => usedIds.has(source.id))
  const unused = job.sources.filter((source) => !usedIds.has(source.id))
  const cite = (id: string) => setSelected({ id })
  const claim = (claimIndex && claims?.[claimIndex.value]) || null
  const cited = (field: string, text: string, fallbackCitation?: string) => (
    <CitedText
      text={text}
      sources={sources}
      claims={claims?.filter((item) => item.field === field) ?? []}
      selected={claim}
      onCite={cite}
      onSelect={selectClaim}
      fallbackCitation={fallbackCitation}
    />
  )
  const textSection = ([heading, field]: [string, TextField]) => {
    const body = report[field]
    return body ? (
      <section key={field} className="border-t border-border pt-5">
        <h2
          id={`report-${field}`}
          tabIndex={-1}
          className="mb-3 text-xl font-bold tracking-tight"
        >
          {heading}
        </h2>
        {cited(field, body)}
      </section>
    ) : null
  }

  const contents: [string, string][] = [
    ...BEFORE_FINDINGS.filter(([, field]) => report[field]),
    ...(report.sections.length > 0
      ? [["Findings", "findings"] as [string, string]]
      : []),
    ...AFTER_FINDINGS.filter(([, field]) => report[field]),
  ]
  return (
    <main
      id="main-content"
      tabIndex={-1}
      className="workspace-width outline-none"
    >
      <header className="mb-7 border-b border-border pb-6">
        {eyebrow}
        <h1 className="display-heading max-w-[24ch] !text-4xl sm:!text-6xl">
          {report.title}
        </h1>
        <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-muted-foreground">
          <span>{formatDate(job.created_at)}</span>
          {isFinished(job) && (
            <span>Took {formatDuration(report.metrics.latencyMs)}</span>
          )}
          {actions}
          {(used.length > 0 || unused.length > 0) && (
            <button
              type="button"
              onClick={() => reveal("report-sources")}
              className="font-bold text-link hover:underline lg:hidden"
            >
              Jump to sources
            </button>
          )}
        </div>
      </header>
      <div className="grid items-start gap-7 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <article className="min-w-0" aria-label="Report text">
          {notice}
          <EvidenceCheck
            report={report}
            checking={live && job.stage === "verifying" && !isFinished(job)}
            onSelect={selectClaim}
          />
          {commented.length > 0 && claims && (
            <section aria-label="Claims with comments" className="surface mb-7 p-4 text-sm">
              <h2 className="mb-2 flex items-center gap-2 font-bold">
                <MessageSquare size={16} aria-hidden="true" className="text-link" />{" "}
                Claims with open comments
              </h2>
              <ul className="flex flex-col gap-1.5">
                {commented.map((index) => (
                  <li key={index}>
                    <button
                      type="button"
                      onClick={() => setClaimIndex({ value: index })}
                      className="text-left text-link hover:underline"
                    >
                      {claims[index]?.text.replace(/\s*\[[^\]]*\]/g, "")}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {extras}
          <div className="flex max-w-[74ch] flex-col gap-6 text-base leading-7 break-words">
            {BEFORE_FINDINGS.map(textSection)}
            {report.sections.length > 0 && (
              <h2
                id="report-findings"
                tabIndex={-1}
                className="border-t border-border pt-5 text-xl font-bold"
              >
                Findings
              </h2>
            )}
            {report.sections.map((section, index) => (
              <section key={index}>
                <h3 className="mb-2 font-bold">{section.heading}</h3>
                {cited(`sections.${index}`, section.body, section.citation)}
              </section>
            ))}
            {AFTER_FINDINGS.map(textSection)}
          </div>
          {isFinished(job) && (
            <section aria-labelledby="comments-heading" className="mt-9 border-t border-border pt-6">
              <h2 id="comments-heading" className="mb-1 text-xl font-bold">
                Comments
              </h2>
              <p className="mb-4 text-sm text-muted-foreground">
                These are about the whole report. To comment on one claim, choose the mark beside it.
              </p>
              {comments(null)}
            </section>
          )}
        </article>

        <aside
          aria-label="Report navigation and sources"
          className="min-w-0 lg:sticky lg:top-20 lg:max-h-[calc(100vh-6rem)] lg:overflow-y-auto"
        >
          {contents.length > 0 && (
            <details className="surface mb-4 p-4">
              <summary className="cursor-pointer text-sm font-bold">
                <List
                  size={16}
                  aria-hidden="true"
                  className="mr-2 inline text-link"
                />{" "}
                Report contents
              </summary>
              <ul className="mt-3 space-y-1 text-sm">
                {contents.map(([label, field]) => (
                  <li key={field}>
                    <button
                      type="button"
                      onClick={() => reveal(`report-${field}`)}
                      className="w-full rounded px-2 py-1.5 text-left text-muted-foreground hover:bg-secondary hover:text-foreground"
                    >
                      {label}
                    </button>
                  </li>
                ))}
              </ul>
            </details>
          )}
          {claim && claimIndex && (
            <ClaimPanel
              claim={claim}
              source={sources.get(claim.source_id ?? "")}
              onClose={() => setClaimIndex(null)}
            >
              {isFinished(job) && comments(claimIndex.value)}
            </ClaimPanel>
          )}
          <h2
            id="report-sources"
            tabIndex={-1}
            className="mb-3 text-base font-bold"
          >
            Sources used ({used.length})
          </h2>
          <div className="flex flex-col gap-2">
            {used.map((source) => (
              <SourceCard
                key={source.id}
                source={source}
                active={selected?.id === source.id}
              />
            ))}
          </div>
          {unused.length > 0 && (
            <>
              <h2 className="mt-6 mb-3 text-sm font-semibold">
                Rejected ({unused.length})
              </h2>
              <div className="flex flex-col gap-2">
                {unused.map((source) => (
                  <SourceCard key={source.id} source={source} />
                ))}
              </div>
            </>
          )}
        </aside>
      </div>
    </main>
  )
}
