import { FormEvent, useEffect, useState } from "react"
import { ArrowRight, Folder, Plus } from "lucide-react"
import Notice from "../components/Notice"
import { createProject, listProjects, ProjectSummary } from "../lib/api"
import { plural } from "../lib/format"
import { navigate, paths } from "../lib/router"

export default function ProjectsScreen() {
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [name, setName] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    listProjects().then(
      (result) => {
        if (active) setProjects(result)
      },
      (cause: Error) => {
        if (active) setLoadError(cause.message)
      },
    )
    return () => {
      active = false
    }
  }, [attempt])

  const create = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    setBusy(true)
    try {
      navigate(paths.project((await createProject(name)).id))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Couldn't create the project.")
      setBusy(false)
    }
  }

  return (
    <main id="main-content" tabIndex={-1} className="workspace-width outline-none">
      <header className="mb-7 border-b border-border pb-6">
        <p className="eyebrow mb-3">Research workspace</p>
        <h1 className="display-heading">Projects.</h1>
        <p className="mt-3 max-w-xl text-sm text-muted-foreground">
          Keep the questions, papers, drafts and notes for a thesis or chapter together.
        </p>
      </header>
      <form onSubmit={create} className="mb-6 flex flex-wrap gap-3">
        <input
          aria-label="Project name"
          required
          maxLength={200}
          value={name}
          onChange={(event) => setName(event.target.value)}
          placeholder="Chapter 2: Literature review"
          className="h-11 w-full rounded-lg border border-border bg-card px-3 text-sm placeholder:text-muted-foreground sm:max-w-md"
        />
        <button type="submit" disabled={busy || !name.trim()} className="action-primary">
          <Plus size={16} aria-hidden="true" /> Create project
        </button>
      </form>
      {error && (
        <p role="alert" className="mb-4 text-sm text-danger">
          {error}
        </p>
      )}
      {loadError && (
        <Notice tone="danger" title="Projects can't be loaded">
          <p>{loadError}</p>
          <button
            type="button"
            className="mt-2 font-bold text-link underline"
            onClick={() => {
              setLoadError(null)
              setAttempt((current) => current + 1)
            }}
          >
            Try again
          </button>
        </Notice>
      )}
      {!projects && !loadError && (
        <p role="status" className="text-sm text-muted-foreground">
          Loading projects
        </p>
      )}
      {projects && projects.length > 0 && (
        <ul className="surface divide-y divide-border overflow-hidden">
          {projects.map((project) => (
            <li key={project.id}>
              <a href={paths.project(project.id)} className="flex items-center gap-4 p-4 hover:bg-secondary sm:px-5">
                <Folder size={18} aria-hidden="true" className="shrink-0 text-link" />
                <span className="min-w-0 flex-1">
                  <span className="block font-bold break-words">{project.name}</span>
                  <span className="text-xs text-muted-foreground">
                    {plural(project.runs, "run")} · {plural(project.documents, "file")} · {plural(project.drafts, "draft")}
                  </span>
                </span>
                <ArrowRight size={15} aria-hidden="true" className="shrink-0 text-muted-foreground" />
              </a>
            </li>
          ))}
        </ul>
      )}
    </main>
  )
}
