import { AnalysisSource, TableCell, TableColumn, TableResult } from "../lib/api"
import { byline, readUrl } from "../lib/format"
import EvidenceQuote from "./EvidenceQuote"

const COLUMNS: [TableColumn, string][] = [
  ["method", "Method"],
  ["sample", "Sample or material"],
  ["finding", "Main finding"],
  ["limitations", "Limitations"],
]
const ACCESS: Record<string, string> = { full_text: "Full text", abstract: "Abstract only", extract: "Extract only" }

function Cell({ cell, source }: { cell?: TableCell; source: AnalysisSource }) {
  if (!cell) return <span className="text-muted-foreground">Not extracted</span>
  if (cell.value === null) return <span className="text-muted-foreground">{cell.note}</span>
  return (
    <details>
      <summary className="cursor-pointer leading-relaxed">{cell.value}</summary>
      <EvidenceQuote className="mt-2" evidence={{ ...cell, source_id: source.id }} source={source} />
    </details>
  )
}

/** One row per paper. Scrolls sideways inside its own frame on small screens. */
export default function EvidenceTable({ result, running }: { result: TableResult; running: boolean }) {
  return (
    <>
      <div tabIndex={0} role="region" aria-label="Evidence table" className="surface overflow-x-auto">
        <table className="w-full min-w-[60rem] border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-border bg-secondary">
              <th scope="col" className="w-1/5 p-3 font-bold">
                Paper
              </th>
              {COLUMNS.map(([name, label]) => (
                <th key={name} scope="col" className="w-1/5 p-3 font-bold">
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {result.sources.map((source) => {
              const row = result.rows[source.id]
              const url = readUrl(source)
              return (
                <tr key={source.id} className="border-b border-border align-top last:border-0">
                  <th scope="row" className="p-3 font-normal break-words">
                    {url ? (
                      <a href={url} target="_blank" rel="noreferrer" className="font-bold hover:underline">
                        {source.title}
                      </a>
                    ) : (
                      <span className="font-bold">{source.title}</span>
                    )}
                    <span className="mt-1 block text-xs text-muted-foreground">
                      {[byline(source), ACCESS[source.access]].filter(Boolean).join(" · ")}
                    </span>
                  </th>
                  {COLUMNS.map(([name]) => (
                    <td key={name} className="p-3 break-words">
                      {!row && running ? (
                        <span className="text-muted-foreground">Waiting</span>
                      ) : (
                        <Cell cell={row?.[name]} source={source} />
                      )}
                    </td>
                  ))}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {result.failed > 0 && !running && (
        <p className="mt-3 text-sm text-warning">
          {result.failed} of {result.sources.length} papers couldn't be read this time. Making a new table may fill them in.
        </p>
      )}
    </>
  )
}
