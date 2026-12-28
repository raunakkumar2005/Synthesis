import { ReactNode, useCallback, useEffect, useState } from "react"
import { ArrowLeft, Download, Pencil, Plus, SearchCheck, Trash2, X } from "lucide-react"
import AnalysisLauncher from "../components/AnalysisLauncher"
import Notice from "../components/Notice"
import {
  AnalysisKind,
  deleteProject,
  getDocumentUrl,
  getProject,
  getProjectReferencesUrl,
  moveToProject,
  Project,
  updateProject,
} from "../lib/api"
import { formatDate, plural } from "../lib/format"
import { navigate, paths } from "../lib/router"

const KINDS: Record<AnalysisKind, string> = {
  audit: "Draft",
  table: "Evidence table",
  map: "Disagreement map",
  viva: "Viva practice",
  update: "Review update",
}

function Group({ title, empty, children }: { title: string; empty: string; children: ReactNode[] }) {
  return (
    <section aria-label={title}>
      <h2 className="mb-3 text-lg font-bold">{title}</h2>
      {children.length > 0 ? (
        <ul className="surface divide-y divide-border overflow-hidden">{children}</ul>
      ) : (
        <p className="text-sm text-muted-foreground">{empty}</p>
      )}
    </section>
  )
}

export default function ProjectScreen({
  id,
  onNew,
}: {
  id: string
  onNew: (projectId: string, path: string) => void
}) {
  const [project, setProject] = useState<Project | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [notes, setNotes] = useState<string | null>(null) // null until edited

  const load = useCallback(
    () =>
      getProject(id).then(
        (result) => {
          setProject(result)
          setError(null)
        },
        (cause: Error) => setError(cause.message),
      ),
    [id],
  )
  useEffect(() => void load(), [load])

  const act = async (action: () => Promise<unknown>) => {
    setActionError(null)
    try {
      await action()
      await load()
      return true
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "That didn't work.")
      return false
    }
  }

  if (!project) {
    return (
      <main id="main-content" tabIndex={-1} className="workspace-width max-w-2xl outline-none">
        {error ? (
          <Notice tone="danger" title="This project can't be loaded">
            <p>{error}</p>
            <button type="button" onClick={load} className="mt-2 text-link underline">
              Try again
            </button>
          </Notice>
        ) : (
          <p role="status" className="text-sm text-muted-foreground">
            Loading project
          </p>
        )}
      </main>
    )
  }

  const rename = () => {
    const name = window.prompt("Project name", project.name)?.trim()
    if (name && name !== project.name) void act(() => updateProject(id, { name }))
  }
  const remove = async () => {
    if (!window.confirm(`Delete "${project.name}" and its notes? Its runs, files and drafts stay in your account.`)) return
    setActionError(null)
    try {
      await deleteProject(id)
      navigate(paths.projects)
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "Couldn't delete the project.")
    }
  }
  const takeOut = (kind: "research" | "documents" | "analyses", item: string, name: string) => (
    <button
      type="button"
      aria-label={`Remove ${name} from this project`}
      title="Remove from this project"
      onClick={() => act(() => moveToProject(kind, item, null))}
      className="shrink-0 rounded p-3 text-muted-foreground hover:text-foreground"
    >
      <X size={14} aria-hidden="true" />
    </button>
  )
  const row = "min-w-0 flex-1 p-4 text-sm break-words"
  const hasPapers = project.documents.length > 0 || project.runs.some((run) => run.status === "done")
  const drafts = project.analyses.filter(({ kind }) => kind === "audit")
  const others = project.analyses.filter(({ kind }) => kind !== "audit")
  return (
    <main id="main-content" tabIndex={-1} className="workspace-width outline-none">
      <header className="mb-7 border-b border-border pb-6">
        <a href={paths.projects} className="mb-5 inline-flex items-center gap-2 text-sm font-bold text-muted-foreground hover:text-link">
          <ArrowLeft size={15} aria-hidden="true" /> All projects
        </a>
        <h1 className="display-heading !text-4xl sm:!text-6xl">{project.name}</h1>
        <div className="mt-5 flex flex-wrap items-center gap-3 text-sm">
          <button type="button" onClick={() => onNew(id, paths.landing)} className="action-primary">
            <Plus size={16} aria-hidden="true" /> New research
          </button>
          <button type="button" onClick={() => onNew(id, paths.drafts)} className="action-secondary">
            <SearchCheck size={16} aria-hidden="true" /> Check a draft
          </button>
          {project.runs.some((run) => run.metrics) && (
            <>
              <a href={getProjectReferencesUrl(id, "bib")} className="action-secondary">
                <Download size={15} aria-hidden="true" /> BibTeX
              </a>
              <a href={getProjectReferencesUrl(id, "ris")} className="action-secondary">
                <Download size={15} aria-hidden="true" /> RIS
              </a>
            </>
          )}
          <button type="button" onClick={rename} className="inline-flex items-center gap-1.5 p-2 text-muted-foreground hover:text-foreground">
            <Pencil size={14} aria-hidden="true" /> Rename
          </button>
          <button type="button" onClick={remove} className="inline-flex items-center gap-1.5 p-2 text-muted-foreground hover:text-danger">
            <Trash2 size={14} aria-hidden="true" /> Delete
          </button>
        </div>
        {(actionError || error) && (
          <p role="alert" className="mt-3 text-sm text-danger">
            {actionError ?? error}
          </p>
        )}
      </header>

      {hasPapers && <AnalysisLauncher target={`project:${id}`} kinds={["table", "map"]} />}

      <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="flex min-w-0 flex-col gap-8">
          <Group title="Research" empty="No runs yet. New research started from here is filed here.">
            {project.runs.map((run) => (
              <li key={run.id} className="flex items-center hover:bg-secondary">
                <a href={run.status === "done" ? paths.report(run.id) : paths.run(run.id)} className={row}>
                  <span className="block font-bold">{run.query}</span>
                  <span className="text-xs text-muted-foreground">
                    {formatDate(run.created_at)}
                    {run.metrics?.claims && ` · ${run.metrics.claims.supported} of ${plural(run.metrics.claims.total, "claim")} supported`}
                    {run.status === "error" && " · Failed"}
                    {(run.status === "queued" || run.status === "running") && " · In progress"}
                  </span>
                </a>
                {takeOut("research", run.id, run.query)}
              </li>
            ))}
          </Group>
          <Group title="Drafts" empty="No drafts yet.">
            {drafts.map((draft) => (
              <li key={draft.id} className="flex items-center hover:bg-secondary">
                <a href={paths.draft(draft.id)} className={row}>
                  <span className="block font-bold">{draft.title}</span>
                  <span className="text-xs text-muted-foreground">{formatDate(draft.created_at)}</span>
                </a>
                {takeOut("analyses", draft.id, draft.title)}
              </li>
            ))}
          </Group>
          {others.length > 0 && (
            <Group title="Tables, maps and practice" empty="">
              {others.map((item) => (
                <li key={item.id} className="flex items-center hover:bg-secondary">
                  <a href={paths.analysis(item.id)} className={row}>
                    <span className="block font-bold">{KINDS[item.kind]}</span>
                    <span className="text-xs text-muted-foreground">{formatDate(item.created_at)}</span>
                  </a>
                  {takeOut("analyses", item.id, KINDS[item.kind])}
                </li>
              ))}
            </Group>
          )}
        </div>
        <aside className="flex min-w-0 flex-col gap-8">
          <section aria-label="Notes">
            <label htmlFor="project-notes" className="mb-3 block text-lg font-bold">
              Notes
            </label>
            <textarea
              id="project-notes"
              rows={8}
              maxLength={50_000}
              value={notes ?? project.notes}
              onChange={(event) => setNotes(event.target.value)}
              className="w-full resize-y rounded-lg border border-border bg-card px-3 py-2.5 text-sm leading-relaxed"
            />
            {notes !== null && notes !== project.notes && (
              <button
                type="button"
                className="action-secondary mt-2"
                onClick={async () => {
                  if (await act(() => updateProject(id, { notes }))) setNotes((current) => (current === notes ? null : current))
                }}
              >
                Save notes
              </button>
            )}
          </section>
          <Group title="Files" empty="Files you upload while working in this project appear here.">
            {project.documents.map((file) => (
              <li key={file.id} className="flex items-center">
                {file.pages ? (
                  <a href={getDocumentUrl(file.id)} target="_blank" rel="noreferrer" className={`${row} hover:underline`}>
                    {file.name}
                  </a>
                ) : (
                  <span className={row}>{file.name}</span>
                )}
                {takeOut("documents", file.id, file.name)}
              </li>
            ))}
          </Group>
        </aside>
      </div>
    </main>
  )
}
