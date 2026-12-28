import { Check, Minus, X } from "lucide-react"
import { AgentName, Stage } from "../lib/api"

const STAGES: { key: Stage; label: string; agent: AgentName }[] = [
  { key: "planning", label: "Plan", agent: "Planner" },
  { key: "researching", label: "Search", agent: "Researcher" },
  { key: "critiquing", label: "Evaluate", agent: "Critic" },
  { key: "writing", label: "Write", agent: "Writer" },
  { key: "verifying", label: "Verify", agent: "Verifier" },
]

interface ProgressStepperProps {
  stage: Stage
  failed: boolean
  completed: AgentName[]
}

export default function ProgressStepper({
  stage,
  failed,
  completed,
}: ProgressStepperProps) {
  const current =
    stage === "done"
      ? STAGES.length
      : STAGES.findIndex(({ key }) => key === stage)
  return (
    <ol
      className="grid flex-1 grid-cols-3 gap-2 text-xs sm:grid-cols-5"
      aria-label="Progress"
    >
      {STAGES.map(({ key, label, agent }, index) => {
        const active = index === current
        const done = completed.includes(agent)
        const skipped = index < current && !done
        const state = active
          ? failed
            ? "Failed"
            : "In progress"
          : done
            ? "Complete"
            : skipped
              ? "Skipped"
              : "Pending"
        const color = active
          ? failed
            ? "text-danger border-danger"
            : "text-link border-primary"
          : "text-muted-foreground border-border"
        return (
          <li
            key={key}
            aria-current={active ? "step" : undefined}
            className={`flex min-h-10 items-center gap-1.5 rounded-lg border px-2 font-bold sm:px-3 ${color}`}
          >
            {active && failed ? (
              <X size={13} aria-hidden="true" />
            ) : done ? (
              <Check size={13} className="text-success" aria-hidden="true" />
            ) : skipped ? (
              <Minus size={13} aria-hidden="true" />
            ) : (
              <span
                aria-hidden="true"
                className="size-2 rounded-full bg-current"
              />
            )}
            {label}
            <span className="sr-only"> {state}</span>
          </li>
        )
      })}
    </ol>
  )
}
