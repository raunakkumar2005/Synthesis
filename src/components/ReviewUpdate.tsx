import { ReactNode } from "react"
import { ClaimVerdict, ReviewUpdateResult } from "../lib/api"
import { byline, plural, readUrl } from "../lib/format"
import EvidenceQuote from "./EvidenceQuote"
import Notice from "./Notice"

const EFFECTS: Partial<Record<ClaimVerdict, { label: string; className: string }>> = {
  contradicted: { label: "May challenge your report", className: "text-danger" },
  partial: { label: "Agrees only in part", className: "text-warning" },
  supported: { label: "Backs your report", className: "text-success" },
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mb-9">
      <h2 className="mb-3 text-xl font-bold tracking-tight">{title}</h2>
      {children}
    </section>
  )
}

/** What one check of a living review found. */
export default function ReviewUpdate({
  result,
  onRunAgain,
}: {
  result: ReviewUpdateResult
  onRunAgain: (question: string) => void
}) {
  const { sources, retractions, effects } = result
  const byId = new Map(sources.map((source) => [source.id, source]))
  const nothing = sources.length === 0 && retractions.length === 0
  return (
    <>
      {(result.failed.length > 0 || !result.retractionsChecked) && (
        <div className="mb-6">
          <Notice title="This check was incomplete">
            {result.failed.length > 0 && <p>No answer from {result.failed.join(", ")}. The next check covers this period again.</p>}
            {!result.retractionsChecked && <p>Retractions couldn't be checked this time.</p>}
          </Notice>
        </div>
      )}
      {nothing && (
        <Notice title={result.retractionsChecked ? "No relevant new papers or retractions" : "No relevant new papers"}>
          {result.considered > 0
            ? `${plural(result.considered, "paper")} turned up, but none had strong enough evidence on your question.`
            : `Nothing new was published on your question since ${result.since} in ${result.searched.join(", ")}.`}
        </Notice>
      )}

      {retractions.length > 0 && (
        <Section title="Retracted since your report">
          <ul className="flex flex-col gap-3">
            {retractions.map((item) => (
              <li key={item.id} className="rounded-xl border border-danger bg-card p-4 text-sm leading-relaxed">
                <a href={item.url} target="_blank" rel="noreferrer" className="font-bold break-words hover:underline">
                  {item.title}
                </a>
                {item.claims.length > 0 && (
                  <>
                    <p className="mt-2 font-bold">Your report relies on it here:</p>
                    <ul className="list-disc pl-5">
                      {item.claims.map((text, index) => (
                        <li key={index}>{text.replace(/\s*\[s\d[^\]]*\]/gi, "")}</li>
                      ))}
                    </ul>
                  </>
                )}
              </li>
            ))}
          </ul>
        </Section>
      )}

      {effects && effects.length > 0 && (
        <Section title="What this means for your report">
          <ul className="flex flex-col gap-3">
            {effects.map((effect, index) => (
              <li key={index} className="surface grid gap-4 p-4 text-sm leading-relaxed md:grid-cols-2 sm:p-5">
                <div className="min-w-0">
                  <p className="mb-1.5 text-xs text-muted-foreground">Your report</p>
                  <p className="break-words">{effect.text}</p>
                </div>
                <div className="min-w-0 md:border-l md:border-border md:pl-4">
                  <p className={`font-bold ${EFFECTS[effect.verdict]?.className}`}>{EFFECTS[effect.verdict]?.label}</p>
                  {effect.reason && <p className="mt-1 text-xs">{effect.reason}</p>}
                  <EvidenceQuote className="mt-3" evidence={effect} source={byId.get(effect.source_id ?? "")} />
                </div>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-muted-foreground">
            An AI model makes these judgements and can be wrong. One new study rarely settles a question, so read it before you change your conclusions.
          </p>
        </Section>
      )}
      {sources.length > 0 && effects?.length === 0 && (
        <p className="mb-6 text-sm text-muted-foreground">
          None of the new papers directly tests the {result.claimsCompared} claims compared.
        </p>
      )}
      {sources.length > 0 && effects === null && (
        <p className="mb-6 text-sm text-warning">The new papers couldn't be compared with your report this time.</p>
      )}

      {sources.length > 0 && (
        <Section title={`New papers (${sources.length})`}>
          <ul className="surface divide-y divide-border">
            {sources.map((source) => (
              <li key={source.id} className="p-4 text-sm leading-relaxed">
                <a href={readUrl(source)} target="_blank" rel="noreferrer" className="font-bold break-words hover:underline">
                  {source.title}
                </a>
                <p className="text-xs text-muted-foreground">
                  {[byline(source), source.preprint && "Preprint", source.access === "full_text" ? "Full text read" : "Abstract only"]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                {source.critic_verdict !== "not_assessed" && source.critic_rationale && <p className="mt-1">{source.critic_rationale}</p>}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {!nothing && (
        <button type="button" onClick={() => onRunAgain(result.question)} className="action-secondary">
          Write a new report on this question
        </button>
      )}
    </>
  )
}
