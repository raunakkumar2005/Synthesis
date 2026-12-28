import { FormEvent, useEffect, useState } from "react"
import { ArrowRight, FileText, Loader, Upload } from "lucide-react"
import ProjectSelect from "../components/ProjectSelect"
import { AnalysisSummary, listAnalyses, uploadDraft } from "../lib/api"
import { formatDate } from "../lib/format"
import { navigate, paths } from "../lib/router"

const STATUS: Record<AnalysisSummary["status"], string> = {
  ready: "Not checked yet",
  running: "Checking",
  done: "Checked",
  error: "Stopped early",
}

export default function DraftsScreen({
  initialProject,
}: {
  initialProject: string | null
}) {
  const [text, setText] = useState("")
  const [project, setProject] = useState(initialProject)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [drafts, setDrafts] = useState<AnalysisSummary[]>([])
  const [listError, setListError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    listAnalyses({ kind: "audit" }).then(
      (result) => {
        if (active) setDrafts(result)
      },
      (cause: Error) => {
        if (active) setListError(cause.message)
      },
    )
    return () => {
      active = false
    }
  }, [])

  const add = async (name: string, draft: Blob) => {
    setError(null)
    setBusy(true)
    try {
      navigate(paths.draft((await uploadDraft(name, draft, project)).id))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Couldn't read this draft.")
      setBusy(false)
    }
  }

  const submitText = (event: FormEvent) => {
    event.preventDefault()
    const words = text.trim().split(/\s+/).slice(0, 7).join(" ")
    void add(words.slice(0, 80), new Blob([text], { type: "text/plain" }))
  }

  return (
    <main id="main-content" tabIndex={-1} className="workspace-width outline-none">
      <header className="mb-8 border-b border-border pb-7">
        <p className="eyebrow mb-3">Draft check</p>
        <h1 className="display-heading">Do your sources say that?</h1>
        <p className="mt-3 max-w-2xl text-base leading-relaxed text-muted-foreground">
          Add a chapter with its reference list. Each cited sentence is compared
          with the paper it cites, so you find weak citations before your
          examiner does.
        </p>
      </header>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_19rem]">
        <section aria-label="Add a draft" className="surface flex min-w-0 flex-col gap-5 p-4 sm:p-6">
          <ProjectSelect value={project} onChange={setProject} label="Save in project" />
          <div>
            <label className="action-primary cursor-pointer focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-ring">
              {busy ? (
                <Loader size={16} aria-hidden="true" className="animate-spin" />
              ) : (
                <Upload size={16} aria-hidden="true" />
              )}
              {busy ? "Reading draft" : "Upload Word or PDF draft"}
              <input
                type="file"
                accept=".docx,.pdf,.txt,.md"
                disabled={busy}
                className="sr-only"
                onChange={(event) => {
                  const file = event.target.files?.[0]
                  event.target.value = ""
                  if (file) void add(file.name, file)
                }}
              />
            </label>
            <p className="mt-2 text-xs leading-relaxed text-muted-foreground">
              Works with author-year citations, such as (Smith, 2020), and
              numbers, such as [1]. Footnote citations aren't supported. For
              LaTeX, upload the compiled PDF.
            </p>
          </div>
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
          <form onSubmit={submitText} className="flex flex-col gap-2 border-t border-border pt-5">
            <label htmlFor="draft-text" className="text-sm font-bold">
              Or paste the text
            </label>
            <textarea
              id="draft-text"
              rows={8}
              value={text}
              onChange={(event) => setText(event.target.value)}
              placeholder={"Your paragraphs…\n\nReferences\nSmith, J. (2020). …"}
              className="w-full resize-y rounded-lg border border-border bg-background px-3 py-2.5 text-sm leading-relaxed placeholder:text-muted-foreground"
            />
            <button type="submit" disabled={busy || text.trim().length < 20} className="action-secondary disabled:opacity-55">
              Read this text <ArrowRight size={15} aria-hidden="true" />
            </button>
          </form>
        </section>
        <aside className="surface min-w-0 overflow-hidden">
          <h2 className="border-b border-border p-4 font-bold">Your drafts</h2>
          {listError && (
            <p role="alert" className="p-4 text-sm text-danger">
              {listError}
            </p>
          )}
          {drafts.length === 0 && !listError && (
            <p className="p-4 text-sm text-muted-foreground">
              Drafts you check are listed here.
            </p>
          )}
          <ul className="divide-y divide-border">
            {drafts.map((draft) => (
              <li key={draft.id}>
                <a href={paths.draft(draft.id)} className="flex gap-3 p-4 text-sm hover:bg-secondary">
                  <FileText size={16} aria-hidden="true" className="mt-0.5 shrink-0 text-link" />
                  <span className="min-w-0">
                    <span className="block font-bold break-words">{draft.title}</span>
                    <span className="text-xs text-muted-foreground">
                      {STATUS[draft.status]} · {formatDate(draft.created_at)}
                    </span>
                  </span>
                </a>
              </li>
            ))}
          </ul>
        </aside>
      </div>
    </main>
  )
}
