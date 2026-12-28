import { ChevronDown, Download } from "lucide-react"
import { getReportUrl, ReportFormat } from "../lib/api"

const FORMATS: [ReportFormat, string, string][] = [
  ["docx", "Word", "The full report"],
  ["tex", "LaTeX", "The full report"],
  ["bib", "BibTeX", "References for LaTeX or Zotero"],
  ["ris", "RIS", "References for Zotero, Mendeley or EndNote"],
]

export default function ExportMenu({ jobId }: { jobId: string }) {
  return (
    <details
      className="group relative"
      onBlur={(event) => {
        // Close when focus or a click moves elsewhere.
        if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false
      }}
      onKeyDown={(event) => {
        if (event.key !== "Escape") return
        event.currentTarget.open = false
        event.currentTarget.querySelector("summary")?.focus()
      }}
    >
      <summary className="action-secondary cursor-pointer list-none marker:content-none">
        <Download size={15} aria-hidden="true" /> Export{" "}
        <ChevronDown size={14} aria-hidden="true" className="group-open:rotate-180" />
      </summary>
      <ul className="surface absolute z-20 mt-2 w-72 max-w-[80vw] overflow-hidden py-1 text-foreground shadow-lg">
        {FORMATS.map(([format, label, body]) => (
          <li key={format}>
            <a href={getReportUrl(jobId, format)} className="block px-4 py-2.5 hover:bg-secondary">
              <span className="block text-sm font-bold">{label}</span>
              <span className="block text-xs text-muted-foreground">{body}</span>
            </a>
          </li>
        ))}
      </ul>
    </details>
  )
}
