import { ExternalLink } from "lucide-react"
import { Evidence, LinkedSource } from "../lib/api"
import { placeName, readUrl } from "../lib/format"

/** A source's own words, with a link to where they are. */
export default function EvidenceQuote({
  evidence,
  source,
  className = "",
}: {
  evidence: Evidence
  source?: LinkedSource
  className?: string
}) {
  const url = source && readUrl(source, evidence.page)
  return (
    <div className={`text-xs leading-relaxed ${className}`}>
      <blockquote className="border-l-2 border-primary pl-3 text-sm break-words">
        {evidence.quote}
      </blockquote>
      {source && (
        <p className="mt-2 break-words text-muted-foreground">
          {source.title}
          {placeName(evidence) && ` · ${placeName(evidence)}`}
        </p>
      )}
      {url && (
        <a
          href={url}
          target="_blank"
          rel="noreferrer"
          className="mt-1 inline-flex items-center gap-1 text-link hover:underline"
        >
          {evidence.page && (source.document_id || source.pdf_url)
            ? `Open at page ${evidence.page}`
            : "Open source"}{" "}
          <ExternalLink size={11} aria-hidden="true" />
        </a>
      )}
    </div>
  )
}
