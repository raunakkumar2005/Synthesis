import { AnalysisSource, MapEvidence, MapResult } from "../lib/api"
import { byline } from "../lib/format"
import ClaimVerdictLabel from "./ClaimVerdictLabel"
import EvidenceQuote from "./EvidenceQuote"
import Notice from "./Notice"

const letter = (index: number) => String.fromCharCode(65 + index)
const shortName = (source: AnalysisSource) =>
  source.authors.length > 0 ? byline({ ...source, venue: null }) : source.title

function Papers({ evidence, sources }: { evidence: MapEvidence[]; sources: Map<string, AnalysisSource> }) {
  return (
    <ul className="mt-3 flex flex-col gap-4">
      {evidence.map((item) => (
        <li key={item.source_id}>
          <EvidenceQuote evidence={item} source={sources.get(item.source_id)} />
          {item.verdict !== "supported" && (
            <p className="mt-1 text-xs">
              <ClaimVerdictLabel verdict={item.verdict} /> {item.reason}
            </p>
          )}
        </li>
      ))}
    </ul>
  )
}

export default function DisagreementMap({ result }: { result: MapResult }) {
  const sources = new Map(result.sources.map((source) => [source.id, source]))
  const { issues, agreements } = result
  const involved = result.sources.filter((source) =>
    issues.some((issue) => issue.positions.some((position) => position.evidence.some((item) => item.source_id === source.id))),
  )
  return (
    <>
      {issues.length === 0 && (
        <Notice title="No clear disagreement was found">
          This covers only the {result.sources.length} papers here, and only the text that could be read. It doesn't mean the field agrees.
        </Notice>
      )}
      {issues.length > 0 && (
        <section aria-labelledby="overview-heading" className="mb-9">
          <h2 id="overview-heading" className="mb-3 text-xl font-bold tracking-tight">
            Who takes which position
          </h2>
          <div tabIndex={0} role="region" aria-label="Positions by paper" className="surface overflow-x-auto">
            <table className="w-full min-w-[36rem] border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-border bg-secondary align-bottom">
                  <th scope="col" className="p-3">
                    Paper
                  </th>
                  {issues.map((issue, index) => (
                    <th key={index} scope="col" className="p-3 text-xs">
                      {index + 1}. {issue.question}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {involved.map((source) => (
                  <tr key={source.id} className="border-b border-border last:border-0">
                    <th scope="row" className="p-3 font-normal" title={source.title}>
                      {shortName(source)}
                    </th>
                    {issues.map((issue, index) => {
                      const held = issue.positions.flatMap((position, place) =>
                        position.evidence.some((item) => item.source_id === source.id) ? [place] : [],
                      )
                      return (
                        <td key={index} className="p-3">
                          {held.length === 0 ? (
                            <span className="text-muted-foreground" aria-label="Takes no position">
                              –
                            </span>
                          ) : (
                            held.map((place) => (
                              <span
                                key={place}
                                title={issue.positions[place].stance}
                                className="mr-1 inline-grid size-7 place-items-center rounded-md bg-secondary font-mono text-xs font-bold text-link"
                              >
                                {letter(place)}
                              </span>
                            ))
                          )}
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {issues.map((issue, index) => (
        <section key={index} aria-labelledby={`issue-${index}`} className="mb-9">
          <h2 id={`issue-${index}`} className="mb-3 text-xl font-bold tracking-tight">
            {index + 1}. {issue.question}
          </h2>
          <div className="grid gap-3 md:grid-cols-[repeat(auto-fit,minmax(17rem,1fr))]">
            {issue.positions.map((position, place) => (
              <article key={place} className="surface min-w-0 p-4 sm:p-5">
                <h3 className="font-bold leading-snug">
                  <span className="mr-2 font-mono text-link">{letter(place)}</span>
                  {position.stance}
                </h3>
                <Papers evidence={position.evidence} sources={sources} />
              </article>
            ))}
          </div>
          {issue.reasons.length > 0 && (
            <div className="mt-3 rounded-xl border border-dashed border-border p-4 text-sm leading-relaxed">
              <h3 className="font-bold">Possible reasons</h3>
              <ul className="mt-1">
                {issue.reasons.map((reason, place) => (
                  <li key={place}>
                    <span className="text-muted-foreground">{reason.factor}:</span> {reason.explanation}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      ))}
      {agreements.length > 0 && (
        <section aria-labelledby="agreement-heading">
          <h2 id="agreement-heading" className="mb-3 text-xl font-bold tracking-tight">
            Where they agree
          </h2>
          <ul className="flex flex-col gap-3">
            {agreements.map((agreement, index) => (
              <li key={index} className="surface p-4">
                <details>
                  <summary className="cursor-pointer text-sm font-bold">
                    {agreement.statement}{" "}
                    <span className="font-normal text-muted-foreground">({agreement.evidence.length} papers)</span>
                  </summary>
                  <Papers evidence={agreement.evidence} sources={sources} />
                </details>
              </li>
            ))}
          </ul>
        </section>
      )}
      {result.dropped > 0 && (
        <p className="mt-5 text-xs text-muted-foreground">
          {result.dropped} suggested {result.dropped === 1 ? "disagreement was" : "disagreements were"} left out because the papers' own words didn't back both sides.
        </p>
      )}
    </>
  )
}
