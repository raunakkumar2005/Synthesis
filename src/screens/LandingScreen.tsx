import { FormEvent, KeyboardEvent, useState } from "react"
import {
  ArrowRight,
  BookOpen,
  ChevronDown,
  Globe,
  Library,
  Loader,
  Paperclip,
} from "lucide-react"
import DocumentPicker from "../components/DocumentPicker"
import ProjectSelect from "../components/ProjectSelect"
import { createResearch } from "../lib/api"
import { navigate, paths } from "../lib/router"

const EXAMPLES = [
  {
    field: "Education",
    question:
      "How does spaced retrieval practice affect long-term retention in undergraduate courses?",
  },
  {
    field: "Public policy",
    question:
      "What evidence links protected bike lanes to road safety in midsize cities?",
  },
  {
    field: "Climate science",
    question:
      "What limits the adoption of low-carbon cement at commercial scale?",
  },
]
// These match the limits enforced by the server.
const MAX_ITEMS = 20
const MAX_DOCUMENT_CHARS = 200_000
const MAX_QUERY_CHARS = 2000

const fieldClass =
  "w-full rounded-lg border border-border bg-background px-3 py-2.5 text-sm leading-relaxed placeholder:text-muted-foreground"

function parseUrls(text: string): string[] {
  const urls = [...new Set(text.split(/\s+/).filter(Boolean))]
  const invalid = urls.find(
    (url) => !/^https?:\/\/[^/]/i.test(url) || !URL.canParse(url),
  )
  if (invalid)
    throw new Error(
      `"${invalid}" isn't a full link. Links start with http:// or https://.`,
    )
  if (urls.length > MAX_ITEMS)
    throw new Error(`Add at most ${MAX_ITEMS} links.`)
  return urls
}

export default function LandingScreen({
  initialQuestion,
  initialProject,
  onStarted,
}: {
  initialQuestion: string
  initialProject: string | null
  onStarted: () => void
}) {
  const [query, setQuery] = useState(initialQuestion)
  const [urls, setUrls] = useState("")
  const [notes, setNotes] = useState("")
  const [documentIds, setDocumentIds] = useState<string[]>([])
  const [includeWeb, setIncludeWeb] = useState(false)
  const [project, setProject] = useState(initialProject)
  const [filesBusy, setFilesBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const canSubmit = query.trim().length >= 3 && !submitting && !filesBusy

  const submit = async (event?: FormEvent) => {
    event?.preventDefault()
    if (!canSubmit) return
    setError(null)
    setSubmitting(true)
    try {
      if (documentIds.length > MAX_ITEMS)
        throw new Error(`Choose at most ${MAX_ITEMS} files.`)
      const jobId = await createResearch({
        query: query.trim(),
        urls: parseUrls(urls),
        documents: notes.trim() ? [notes.trim()] : [],
        document_ids: documentIds,
        include_web: includeWeb,
        project_id: project,
      })
      onStarted()
      navigate(paths.run(jobId))
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "Couldn't start the research run.",
      )
      setSubmitting(false)
    }
  }

  const submitOnShortcut = (event: KeyboardEvent) => {
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault()
      void submit()
    }
  }

  return (
    <main
      id="main-content"
      tabIndex={-1}
      className="workspace-width outline-none"
    >
      <header className="mb-8 border-b border-border pb-7">
        <p className="eyebrow mb-3">Research workspace</p>
        <h1 className="display-heading">Start a literature review.</h1>
        <p className="mt-3 max-w-xl text-base leading-relaxed text-muted-foreground">
          Ask a focused question, bring your own sources, or start with a search
          of scholarly databases.
        </p>
      </header>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_19rem]">
        <form
          onSubmit={submit}
          className="surface flex min-w-0 flex-col gap-4 p-4 sm:p-6"
        >
          <label htmlFor="research-question" className="text-lg font-bold">
            Research question
          </label>
          <textarea
            id="research-question"
            rows={4}
            maxLength={MAX_QUERY_CHARS}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={submitOnShortcut}
            placeholder="What are you trying to find out?"
            className={`${fieldClass} resize-y text-base`}
          />

          <details className="group rounded-lg border border-border">
            <summary className="flex cursor-pointer list-none items-center gap-2.5 p-3 text-sm font-bold marker:content-none">
              <Paperclip size={16} aria-hidden="true" className="text-link" />
              Add your own sources
              {documentIds.length > 0 && ` (${documentIds.length} selected)`}
              <ChevronDown
                size={16}
                aria-hidden="true"
                className="ml-auto text-muted-foreground group-open:rotate-180"
              />
            </summary>
            <div className="flex flex-col gap-4 border-t border-border p-4">
              <DocumentPicker
                selected={documentIds}
                maxSelected={MAX_ITEMS}
                onChange={setDocumentIds}
                onBusy={setFilesBusy}
                projectId={project}
              />
              <label className="flex flex-col gap-1.5 text-sm">
                Links
                <textarea
                  rows={2}
                  value={urls}
                  onChange={(event) => setUrls(event.target.value)}
                  placeholder="One per line. Web pages or PDFs"
                  className={fieldClass}
                />
              </label>
              <label className="flex flex-col gap-1.5 text-sm">
                Text
                <textarea
                  rows={4}
                  maxLength={MAX_DOCUMENT_CHARS}
                  value={notes}
                  onChange={(event) => setNotes(event.target.value)}
                  placeholder="Paste an abstract, notes or a passage"
                  className={`${fieldClass} resize-y`}
                />
              </label>
              <p className="text-xs leading-relaxed text-muted-foreground">
                Passages from anything you add are sent to the configured AI
                provider. Don't include confidential or unpublished work unless
                that's acceptable.
              </p>
            </div>
          </details>

          <label className="flex cursor-pointer items-center gap-2.5 rounded-lg border border-border p-3 text-sm">
            <Globe
              size={16}
              aria-hidden="true"
              className="shrink-0 text-link"
            />
            <span className="flex-1">
              <span className="block font-bold">Also search the web</span>
              <span className="block text-xs text-muted-foreground">
                Useful for recent topics and research beyond journals.
              </span>
            </span>
            <input
              type="checkbox"
              checked={includeWeb}
              onChange={(event) => setIncludeWeb(event.target.checked)}
              className="size-4 shrink-0 accent-primary"
            />
          </label>

          <ProjectSelect
            value={project}
            onChange={setProject}
            label="Save in project"
          />

          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
            <span className="text-xs text-muted-foreground">
              Ctrl or ⌘ + Enter to start
            </span>
            <button
              type="submit"
              disabled={!canSubmit}
              className="action-primary"
            >
              {submitting ? "Starting" : "Start research"}
              {submitting ? (
                <Loader size={14} className="animate-spin" />
              ) : (
                <ArrowRight size={14} />
              )}
            </button>
          </div>
        </form>

        <aside className="surface min-w-0 overflow-hidden">
          <div className="flex items-center gap-2 border-b border-border p-4">
            <Library size={18} aria-hidden="true" className="text-link" />
            <h2 className="font-bold">Example questions</h2>
          </div>
          <ul>
            {EXAMPLES.map(({ field, question }) => (
              <li key={field} className="border-b border-border last:border-0">
                <button
                  type="button"
                  onClick={() => {
                    setQuery(question)
                    document.getElementById("research-question")?.focus()
                  }}
                  className="group w-full p-4 text-left hover:bg-secondary"
                >
                  <span className="block text-xs font-bold text-link">
                    {field}
                  </span>
                  <span className="mt-1 flex items-center gap-3 text-sm leading-snug">
                    {question}{" "}
                    <ArrowRight
                      aria-hidden="true"
                      size={14}
                      className="ml-auto shrink-0 text-muted-foreground group-hover:text-link"
                    />
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <a
            href={paths.history}
            className="flex items-center gap-2 border-t border-border bg-secondary p-4 text-sm font-bold text-link hover:underline"
          >
            <BookOpen size={16} aria-hidden="true" /> Open research history
          </a>
        </aside>
      </div>
    </main>
  )
}
