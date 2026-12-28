import { FormEvent, useState } from "react"
import { ArrowRight, Loader } from "lucide-react"
import { Analysis, answerQuestion, VivaAttempt, VivaResult } from "../lib/api"
import ClaimVerdictLabel from "./ClaimVerdictLabel"
import EvidenceQuote from "./EvidenceQuote"

const RATINGS: Record<VivaAttempt["rating"], { label: string; className: string }> = {
  strong: { label: "Strong answer", className: "text-success" },
  developing: { label: "Getting there", className: "text-warning" },
  weak: { label: "Needs work", className: "text-danger" },
}
const MIN_ANSWER = 10

export default function VivaPractice({
  id,
  result,
  onUpdate,
}: {
  id: string
  result: VivaResult
  onUpdate: (analysis: Analysis) => void
}) {
  const [index, setIndex] = useState(0)
  // Kept per question, so moving between questions loses nothing.
  const [answers, setAnswers] = useState<Record<number, string>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const sources = new Map(result.sources.map((source) => [source.id, source]))
  const question = result.questions[index]
  const answer = answers[index] ?? ""
  const claim = question.claim

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    setBusy(true)
    try {
      onUpdate(await answerQuestion(id, index, answer.trim()))
      setAnswers((current) => ({ ...current, [index]: "" }))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Couldn't get feedback. Your answer is still here.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[17rem_minmax(0,1fr)]">
      <nav aria-label="Questions">
        <ol className="flex flex-col gap-2">
          {result.questions.map((item, place) => {
            const last = item.attempts.at(-1)
            return (
              <li key={place}>
                <button
                  type="button"
                  disabled={busy}
                  aria-current={place === index ? "step" : undefined}
                  onClick={() => {
                    setIndex(place)
                    setError(null)
                  }}
                  className="w-full rounded-lg border border-border bg-card p-3 text-left text-sm hover:bg-secondary aria-[current=step]:border-primary"
                >
                  <span className="block font-bold">
                    {place + 1}. {item.focus}
                  </span>
                  <span className={`text-xs ${last ? RATINGS[last.rating].className : "text-muted-foreground"}`}>
                    {last ? RATINGS[last.rating].label : "Not answered"}
                  </span>
                </button>
              </li>
            )
          })}
        </ol>
      </nav>
      <section aria-label={`Question ${index + 1}`} className="surface min-w-0 p-4 sm:p-6">
        <h2 className="text-xl leading-snug font-bold">{question.question}</h2>
        {question.why && <p className="mt-2 text-sm text-muted-foreground">{question.why}</p>}
        {claim && (
          <details className="mt-4 rounded-lg border border-border p-3 text-sm">
            <summary className="cursor-pointer">
              The sentence in question: <ClaimVerdictLabel verdict={claim.verdict} />
            </summary>
            <p className="mt-2 break-words">{claim.text.replace(/\s*\[s\d[^\]]*\]/gi, "")}</p>
            {claim.reason && <p className="mt-1 text-xs text-muted-foreground">{claim.reason}</p>}
            {claim.quote && <EvidenceQuote className="mt-3" evidence={claim} source={sources.get(claim.source_id ?? "")} />}
          </details>
        )}
        {question.attempts.map((attempt, place) => (
          <article key={place} className="mt-5 border-t border-border pt-5 text-sm leading-relaxed">
            <p className="text-xs font-bold text-muted-foreground">Your answer {place + 1}</p>
            <p className="break-words whitespace-pre-line">{attempt.answer}</p>
            <p className={`mt-3 font-bold ${RATINGS[attempt.rating].className}`}>{RATINGS[attempt.rating].label}</p>
            {attempt.strengths.length > 0 && (
              <>
                <h3 className="mt-2 font-bold">What worked</h3>
                <ul className="list-disc pl-5">
                  {attempt.strengths.map((text, item) => (
                    <li key={item}>{text}</li>
                  ))}
                </ul>
              </>
            )}
            {attempt.gaps.length > 0 && (
              <>
                <h3 className="mt-2 font-bold">What to fix</h3>
                <ul className="list-disc pl-5">
                  {attempt.gaps.map((text, item) => (
                    <li key={item}>{text}</li>
                  ))}
                </ul>
              </>
            )}
            {attempt.evidence && (
              <>
                <h3 className="mt-3 mb-1.5 font-bold">Know this passage</h3>
                <EvidenceQuote evidence={attempt.evidence} source={sources.get(attempt.evidence.source_id ?? "")} />
              </>
            )}
            {attempt.follow_up && (
              <p className="mt-3 rounded-lg bg-secondary p-3">
                <strong>They might then ask:</strong> {attempt.follow_up}
              </p>
            )}
          </article>
        ))}
        <form onSubmit={submit} className="mt-5 flex flex-col gap-3 border-t border-border pt-5">
          <label htmlFor="viva-answer" className="text-sm font-bold">
            {question.attempts.length > 0 ? "Try again, or answer the follow-up" : "Your answer"}
          </label>
          <textarea
            id="viva-answer"
            rows={6}
            maxLength={6000}
            value={answer}
            disabled={busy}
            onChange={(event) => setAnswers((current) => ({ ...current, [index]: event.target.value }))}
            className="w-full resize-y rounded-lg border border-border bg-background px-3 py-2.5 text-sm leading-relaxed"
          />
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
          <button type="submit" disabled={busy || answer.trim().length < MIN_ANSWER} className="action-primary">
            {busy ? "Reading your answer" : "Get feedback"}
            {busy ? <Loader size={15} aria-hidden="true" className="animate-spin" /> : <ArrowRight size={15} aria-hidden="true" />}
          </button>
        </form>
      </section>
    </div>
  )
}
