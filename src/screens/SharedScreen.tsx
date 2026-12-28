import { useEffect, useState } from "react"
import CommentThread from "../components/CommentThread"
import DraftResults from "../components/DraftResults"
import Notice from "../components/Notice"
import ReportView from "../components/ReportView"
import { ApiError, Comment, commentOnShared, getShared, SharedItem } from "../lib/api"
import { formatDate, formatDay } from "../lib/format"
import { openAnchors } from "../lib/useComments"

const NAME_KEY = "synthesis-visitor-name"

function savedName(): string {
  try {
    return localStorage.getItem(NAME_KEY) ?? ""
  } catch {
    return ""
  }
}

/** What a supervisor sees: one report or draft check, read-only apart from comments. */
export default function SharedScreen({ token }: { token: string }) {
  const [item, setItem] = useState<SharedItem | null>(null)
  const [comments, setComments] = useState<Comment[]>([])
  const [error, setError] = useState<{ message: string; canRetry: boolean } | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [name, setName] = useState(savedName)

  useEffect(() => {
    const controller = new AbortController()
    getShared(token, controller.signal).then(
      (result) => {
        if (controller.signal.aborted) return
        setItem(result)
        setComments(result.comments)
      },
      (cause: Error) => {
        if (controller.signal.aborted) return
        setError({
          message: cause.message,
          canRetry: !(cause instanceof ApiError && cause.status === 404),
        })
      },
    )
    return () => controller.abort()
  }, [token, attempt])

  if (!item) {
    return (
      <main id="main-content" tabIndex={-1} className="workspace-width max-w-2xl outline-none">
        {error ? (
          <Notice tone="danger" title="This link can't be opened">
            <p>{error.message}</p>
            {error.canRetry && (
              <button
                type="button"
                onClick={() => {
                  setError(null)
                  setAttempt((current) => current + 1)
                }}
                className="mt-2 text-link underline"
              >
                Try again
              </button>
            )}
          </Notice>
        ) : (
          <p role="status" className="text-sm text-muted-foreground">
            Opening
          </p>
        )}
      </main>
    )
  }

  const thread = (anchor: number | null) => (
    <CommentThread
      key={anchor}
      comments={comments}
      anchor={anchor}
      ownerName="Student"
      onAdd={async (body) => {
        if (!name.trim()) {
          document.getElementById("visitor-name")?.focus()
          throw new Error("Add your name at the top of the page first.")
        }
        setComments(await commentOnShared(token, name.trim(), body, anchor))
      }}
    />
  )
  const intro = (
    <>
      <div className="surface mb-7 flex flex-wrap items-end justify-between gap-4 p-4 text-sm leading-relaxed">
        <p className="max-w-xl flex-1 basis-72">
          <strong>Shared with you to read and comment on.</strong>{" "}
          <span className="text-muted-foreground">
            AI wrote or checked this, and each quotation comes from the cited source. Anyone with the link can see your comments. The link works until {formatDay(item.expires_at)}.
          </span>
        </p>
        <label className="flex flex-col gap-1 text-xs font-bold">
          Your name, shown with your comments
          <input
            id="visitor-name"
            maxLength={80}
            autoComplete="name"
            value={name}
            onChange={(event) => {
              setName(event.target.value)
              try {
                localStorage.setItem(NAME_KEY, event.target.value)
              } catch {
                // The name still applies for this visit.
              }
            }}
            className="h-10 w-60 max-w-full rounded-lg border border-border bg-background px-3 text-sm font-normal"
          />
        </label>
      </div>
      <p className="eyebrow mb-3">{item.kind === "report" ? "Research report" : "Draft check"}</p>
    </>
  )
  if (item.kind === "report")
    return <ReportView job={item.job} eyebrow={intro} comments={thread} commented={openAnchors(comments)} />
  return (
    <main id="main-content" tabIndex={-1} className="workspace-width outline-none">
      <header className="mb-7 border-b border-border pb-6">
        {intro}
        <h1 className="display-heading max-w-[24ch] !text-4xl sm:!text-6xl">{item.title}</h1>
        <p className="mt-4 text-sm text-muted-foreground">{formatDate(item.created_at)}</p>
      </header>
      <DraftResults result={item.result} running={false} comments={thread} commented={openAnchors(comments)} />
    </main>
  )
}
