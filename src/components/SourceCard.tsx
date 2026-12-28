import { ReactNode } from "react"
import {
  AlertTriangle,
  CheckCircle,
  CircleHelp,
  ExternalLink,
  XCircle,
} from "lucide-react"
import { Source, Verdict } from "../lib/api"
import { byline, placeName, readUrl } from "../lib/format"

const VERDICTS: Record<Verdict | "retracted", {
  label: string
  className: string
  icon: ReactNode
}> = {
  supported: {
    label: "Relevant evidence",
    className: "text-success",
    icon: <CheckCircle size={12} />,
  },
  unverified: {
    label: "Too weak to use",
    className: "text-warning",
    icon: <AlertTriangle size={12} />,
  },
  contradicted: {
    label: "Contradicted",
    className: "text-danger",
    icon: <XCircle size={12} />,
  },
  not_assessed: {
    label: "Not assessed",
    className: "text-muted-foreground",
    icon: <CircleHelp size={12} />,
  },
  retracted: {
    label: "Retracted",
    className: "font-semibold text-danger",
    icon: <XCircle size={12} />,
  },
}

const ACCESS: Record<Source["access"], string> = {
  full_text: "Full text read",
  abstract: "Abstract only",
  extract: "Extract only",
}

const TYPES: Record<string, string> = {
  submitted_document: "Your document",
  submitted_url: "Your link",
  web_search: "Web page",
  wikipedia: "Wikipedia",
}

interface SourceCardProps {
  source: Source
  active?: boolean
}

export default function SourceCard({
  source,
  active = false,
}: SourceCardProps) {
  const verdict =
    VERDICTS[source.retracted ? "retracted" : source.critic_verdict] ??
    VERDICTS.not_assessed
  const url = readUrl(source)
  const details = [
    source.preprint ? "Preprint" : TYPES[source.source_type],
    ACCESS[source.access],
    source.cited_by !== null && `Cited by ${source.cited_by.toLocaleString()}`,
  ].filter(Boolean)
  return (
    <article
      id={`source-${source.id}`}
      tabIndex={-1}
      className={`rounded-xl border bg-card p-4 text-xs leading-relaxed ${
        active ? "border-primary" : "border-border"
      }`}
    >
      <div className="flex gap-2">
        <span className="grid min-w-6 shrink-0 place-items-center self-start rounded bg-secondary px-1.5 py-0.5 font-mono text-link">
          {source.id.slice(1)}
        </span>
        <div className="min-w-0 flex-1">
          {url ? (
            <a
              href={url}
              target="_blank"
              rel="noreferrer"
              className="text-sm font-bold break-words hover:underline"
            >
              {source.title}{" "}
              <ExternalLink
                size={10}
                className="inline"
                aria-label="(opens in a new tab)"
              />
            </a>
          ) : (
            <span className="text-sm font-bold break-words">
              {source.title}
            </span>
          )}
          {byline(source) && (
            <p className="mt-0.5 text-muted-foreground">{byline(source)}</p>
          )}
          <p className={`mt-1 flex items-center gap-1 ${verdict.className}`}>
            {verdict.icon}
            {verdict.label}
          </p>
          <p className="text-muted-foreground">{details.join(" · ")}</p>
          {source.critic_rationale && (
            <p className="mt-1.5 text-secondary-foreground">
              {source.critic_rationale}
            </p>
          )}
          {source.passages.length > 0 && <details
            key={String(active)}
            open={active}
            className="mt-1.5 text-muted-foreground"
          >
            <summary className="cursor-pointer">
              Text given to the writer
            </summary>
            <div className="mt-1 max-h-60 overflow-y-auto break-words">
              {source.passages.map((passage, index) => (
                <p key={index} className="mb-2">
                  {placeName(passage) && (
                    <strong className="font-medium">
                      {placeName(passage)}:{" "}
                    </strong>
                  )}
                  {passage.text}
                </p>
              ))}
            </div>
          </details>}
        </div>
      </div>
    </article>
  )
}
