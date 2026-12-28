import { ReactNode, useState } from "react"
import { MessageSquare } from "lucide-react"
import { AuditResult, Claim } from "../lib/api"
import { plural } from "../lib/format"
import ClaimVerdictLabel from "./ClaimVerdictLabel"
import EvidenceQuote from "./EvidenceQuote"

const ISSUES: Record<AuditResult["issues"][number]["kind"], { label: string; className: string }> = {
  retracted: { label: "Retracted paper", className: "text-danger" },
  doi: { label: "Wrong DOI", className: "text-danger" },
  not_found: { label: "Reference not found", className: "text-warning" },
  citation: { label: "Citation not linked", className: "text-warning" },
  unused: { label: "Never cited", className: "text-muted-foreground" },
}

type Filter = "attention" | "supported" | "not_checked" | "all" | "commented"
const isWeak = ({ verdict }: Claim) =>
  verdict === "partial" || verdict === "contradicted" || verdict === "not_found"
const FILTERS: [Filter, string, (claim: Claim) => boolean][] = [
  ["attention", "Need attention", isWeak],
  ["supported", "Supported", ({ verdict }) => verdict === "supported"],
  ["not_checked", "Not checked", ({ verdict }) => verdict === "not_checked"],
  ["all", "All", () => true],
]

interface DraftResultsProps {
  result: AuditResult
  running: boolean
  /** Shown below the summary. */
  children?: ReactNode
  /** Comments on one sentence, or on the whole draft for null. */
  comments: (anchor: number | null) => ReactNode
  /** Positions of sentences that have open comments. */
  commented: number[]
}

/** What a draft check found. Used by its owner and by people they share it with. */
export default function DraftResults({ result, running, children, comments, commented }: DraftResultsProps) {
  const [picked, setPicked] = useState<Filter | null>(null)
  const [open, setOpen] = useState<number | null>(null)
  const { claims, summary } = result
  const sources = new Map(result.references.map((reference) => [reference.id, reference]))
  const weak = claims.filter(isWeak).length
  const filter = picked ?? (commented.length > 0 ? "commented" : weak > 0 ? "attention" : "all")
  // Comments refer to a sentence by its position in the full list.
  const numbered = claims.map((claim, position) => ({ claim, position }))
  const filters: [Filter, string, typeof numbered][] = FILTERS.map(([name, label, matches]) => [
    name,
    label,
    numbered.filter(({ claim }) => matches(claim)),
  ])
  if (commented.length > 0)
    filters.push(["commented", "Open comments", numbered.filter(({ position }) => commented.includes(position))])
  const shown = filters.find(([name]) => name === filter)?.[2] ?? numbered

  return (
    <>
      {summary && (
              <section aria-label="Result" className="surface mb-7 p-4 text-sm leading-relaxed sm:p-5">
                <p className="text-base font-bold">
                  {summary.supported} of {plural(summary.total, "cited sentence")} supported
                </p>
                <p className="text-muted-foreground">
                  {[
                    summary.partial > 0 && `${summary.partial} partly supported`,
                    summary.contradicted > 0 && `${summary.contradicted} contradicted`,
                    summary.notFound > 0 && `${summary.notFound} not found in the source`,
                    summary.notChecked > 0 && `${summary.notChecked} not checked`,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                {!!result.remaining && !running && (
                  <p className="mt-1.5">
                    {plural(result.remaining, "sentence")} not reached yet. Check again to continue.
                  </p>
                )}
                {!!result.lookupFailed && !running && (
                  <p className="mt-1.5 text-warning">
                    {plural(result.lookupFailed, "reference")} couldn't be looked up because a database didn't answer. Check again later.
                  </p>
                )}
                <p className="mt-3 text-xs text-muted-foreground">
                  An AI model makes these judgements and can be wrong. Quotations are always the source's own words. Read the original before you change your text.
                </p>
              </section>
            )}
            {children}

            {claims.length > 0 && (
              <section aria-labelledby="claims-heading" className="mb-9">
                <h2 id="claims-heading" className="mb-3 text-xl font-bold tracking-tight">
                  Cited sentences
                </h2>
                <div role="group" aria-label="Filter sentences" className="mb-4 flex flex-wrap gap-2">
                  {filters.map(([name, label, items]) => (
                    <button
                      key={name}
                      type="button"
                      aria-pressed={filter === name}
                      onClick={() => setPicked(name)}
                      className="rounded-lg border border-border px-3 py-1.5 text-sm text-muted-foreground hover:bg-secondary aria-pressed:border-primary aria-pressed:bg-secondary aria-pressed:text-foreground"
                    >
                      {label} ({items.length})
                    </button>
                  ))}
                </div>
                {shown.length === 0 && <p className="text-sm text-muted-foreground">Nothing here.</p>}
                <ul className="flex flex-col gap-3">
                  {shown.map(({ claim, position }) => (
                    <li key={position} className="surface grid gap-4 p-4 md:grid-cols-2 sm:p-5">
                      <div className="min-w-0">
                        <p className="mb-1.5 text-xs text-muted-foreground">
                          {claim.field ? `Draft · ${claim.field}` : "Draft"}
                        </p>
                        <p className="text-sm leading-relaxed break-words">{claim.text}</p>
                      </div>
                      <div className="min-w-0 text-sm md:border-l md:border-border md:pl-4">
                        <p className="font-semibold">
                          <ClaimVerdictLabel verdict={claim.verdict} />
                        </p>
                        {claim.reason && <p className="mt-1 text-xs leading-relaxed">{claim.reason}</p>}
                        {claim.quote && (
                          <EvidenceQuote
                            className="mt-3"
                            evidence={claim}
                            source={sources.get(claim.source_id ?? "")?.source ?? undefined}
                          />
                        )}
                      </div>
                      {result.checked && !running && (
                        <div className="md:col-span-2">
                          {open === position || commented.includes(position) ? (
                            <div className="border-t border-border pt-4">{comments(position)}</div>
                          ) : (
                            <button
                              type="button"
                              onClick={() => setOpen(position)}
                              className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-link"
                            >
                              <MessageSquare size={13} aria-hidden="true" /> Comment
                            </button>
                          )}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {result.issues.length > 0 && (
              <section aria-labelledby="issues-heading" className="mb-9">
                <h2 id="issues-heading" className="mb-3 text-xl font-bold tracking-tight">
                  Citation problems ({result.issues.length})
                </h2>
                <ul className="surface divide-y divide-border">
                  {result.issues.map((issue, index) => (
                    <li key={index} className="p-4 text-sm leading-relaxed">
                      <p className={`text-xs font-bold ${ISSUES[issue.kind].className}`}>
                        {ISSUES[issue.kind].label}
                        {issue.place && <span className="font-normal text-muted-foreground"> · {issue.place}</span>}
                      </p>
                      <p className="break-words">{issue.text}</p>
                      <p className="text-xs text-muted-foreground">{issue.detail}</p>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {result.uncited.length > 0 && (
              <section aria-labelledby="uncited-heading" className="mb-9">
                <h2 id="uncited-heading" className="mb-1 text-xl font-bold tracking-tight">
                  May need a citation ({result.uncited.length})
                </h2>
                <p className="mb-3 text-sm text-muted-foreground">
                  These give a figure or refer to research, with no citation nearby. Ignore any that are your own results.
                </p>
                <ul className="surface divide-y divide-border">
                  {result.uncited.map(({ text, place }, index) => (
                    <li key={index} className="p-4 text-sm leading-relaxed break-words">
                      {text}
                      {place && <span className="block text-xs text-muted-foreground">{place}</span>}
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {result.checked && !running && (
              <section aria-labelledby="comments-heading" className="mb-9">
                <h2 id="comments-heading" className="mb-3 text-xl font-bold tracking-tight">
                  Comments on the whole draft
                </h2>
                {comments(null)}
              </section>
            )}
    </>
  )
}
