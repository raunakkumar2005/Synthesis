import { useEffect, useState } from "react"
import { DraftReference, listDocuments, UploadedDocument } from "../lib/api"
import { readUrl } from "../lib/format"

const STATUS: Record<DraftReference["status"], { label: string; className: string }> = {
  pending: { label: "Not looked up yet", className: "text-muted-foreground" },
  skipped: { label: "No paper added", className: "text-muted-foreground" },
  uploaded: { label: "Your file", className: "text-success" },
  full_text: { label: "Full text read", className: "text-success" },
  abstract: { label: "Abstract only", className: "text-warning" },
  extract: { label: "Extract only", className: "text-warning" },
  none: { label: "Found, but no text available", className: "text-warning" },
  not_found: { label: "Not found", className: "text-warning" },
  failed: { label: "Lookup failed", className: "text-danger" },
}

/** The draft's reference list, and which text each entry is checked against. */
export default function DraftReferences({
  references,
  chosen,
  disabled,
  onChoose,
}: {
  references: DraftReference[]
  chosen: Record<string, string>
  disabled: boolean
  onChoose: (referenceId: string, documentId: string) => void
}) {
  const [files, setFiles] = useState<UploadedDocument[] | null>(null)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    if (!open) return
    let active = true
    listDocuments().then(
      (result) => {
        if (active) setFiles(result)
      },
      () => undefined, // the list itself is still useful without the choices
    )
    return () => {
      active = false
    }
  }, [open, references])

  return (
    <details className="surface p-4" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer text-sm font-bold">References ({references.length})</summary>
      <ul className="mt-3 flex max-h-[32rem] flex-col gap-4 overflow-y-auto text-xs leading-relaxed">
        {references.map((reference) => {
          const url = reference.source ? readUrl(reference.source) : undefined
          const status = STATUS[reference.status]
          return (
            <li key={reference.id}>
              <p className="break-words">{reference.text}</p>
              <p className={status.className}>
                {reference.source?.retracted && <strong className="text-danger">Retracted · </strong>}
                {url ? (
                  <a href={url} target="_blank" rel="noreferrer" className="underline">
                    {status.label}
                  </a>
                ) : (
                  status.label
                )}
              </p>
              {files && files.length > 0 && (
                <select
                  aria-label={`File for ${reference.text.slice(0, 60)}`}
                  disabled={disabled}
                  value={chosen[reference.id] ?? reference.document ?? ""}
                  onChange={(event) => onChoose(reference.id, event.target.value)}
                  className="mt-1 h-8 w-full rounded border border-border bg-card px-1.5"
                >
                  <option value="">Match automatically</option>
                  {files.map(({ id, name }) => (
                    <option key={id} value={id}>
                      {name}
                    </option>
                  ))}
                </select>
              )}
            </li>
          )
        })}
      </ul>
    </details>
  )
}
