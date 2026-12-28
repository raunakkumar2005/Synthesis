import { useEffect, useState } from "react"
import { listProjects, ProjectSummary } from "../lib/api"

/** Chooses a project. Shows nothing until the account has one. */
export default function ProjectSelect({
  value,
  onChange,
  label = "Project",
}: {
  value: string | null
  onChange: (projectId: string | null) => void | Promise<void>
  label?: string
}) {
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    // Without the list, the page still works; only filing is unavailable.
    listProjects().then(
      (result) => {
        if (active) setProjects(result)
      },
      () => undefined,
    )
    return () => {
      active = false
    }
  }, [])

  if (projects.length === 0) return null
  return (
    <span className="inline-flex flex-wrap items-center gap-2 text-sm">
      <label className="inline-flex items-center gap-2">
        <span className="text-muted-foreground">{label}</span>
        <select
          value={value ?? ""}
          onChange={async (event) => {
            setError(null)
            try {
              await onChange(event.target.value || null)
            } catch (cause) {
              setError(cause instanceof Error ? cause.message : "Couldn't move this.")
            }
          }}
          className="h-10 max-w-56 rounded-lg border border-border bg-card px-2 text-foreground"
        >
          <option value="">None</option>
          {projects.map(({ id, name }) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
      </label>
      {error && (
        <span role="alert" className="text-xs text-danger">
          {error}
        </span>
      )}
    </span>
  )
}
