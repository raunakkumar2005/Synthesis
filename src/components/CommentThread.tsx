import { FormEvent, useId, useState } from "react"
import { Comment } from "../lib/api"
import { formatDate } from "../lib/format"

interface CommentThreadProps {
  comments: Comment[]
  /** Which claim this thread is about, or null for the whole thing. */
  anchor: number | null
  error?: string | null
  onAdd: (body: string) => Promise<void>
  /** Only the owner can resolve and delete. */
  onResolve?: (id: string, resolved: boolean) => Promise<void>
  onDelete?: (id: string) => Promise<void>
  /** What to call the owner's comments. */
  ownerName?: string
}

export default function CommentThread({
  comments,
  anchor,
  error,
  onAdd,
  onResolve,
  onDelete,
  ownerName = "You",
}: CommentThreadProps) {
  const field = useId()
  const [body, setBody] = useState("")
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const thread = comments.filter((comment) => comment.anchor === anchor)

  const act = async (action: () => Promise<void>) => {
    setFailure(null)
    setBusy(true)
    try {
      await action()
    } catch (cause) {
      setFailure(cause instanceof Error ? cause.message : "That didn't work.")
    }
    setBusy(false)
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    void act(async () => {
      await onAdd(body.trim())
      setBody("")
    })
  }

  return (
    <div className="text-sm">
      {thread.length > 0 && (
        <ul aria-label="Comments" className="mb-4 flex flex-col gap-3">
          {thread.map((comment) => (
            <li
              key={comment.id}
              className={`rounded-lg bg-secondary p-3 ${comment.resolved ? "opacity-70" : ""}`}
            >
              <p className="text-xs text-muted-foreground">
                <strong className="text-foreground">
                  {comment.from_owner ? ownerName : comment.author}
                </strong>{" "}
                · {formatDate(comment.created_at)}
                {comment.resolved && " · Resolved"}
              </p>
              <p className="mt-1 leading-relaxed break-words whitespace-pre-line">{comment.body}</p>
              {onResolve && onDelete && (
                <p className="mt-2 flex gap-4 text-xs">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => act(() => onResolve(comment.id, !comment.resolved))}
                    className="text-link hover:underline"
                  >
                    {comment.resolved ? "Reopen" : "Resolve"}
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      if (window.confirm("Delete this comment?")) void act(() => onDelete(comment.id))
                    }}
                    className="text-muted-foreground hover:text-danger"
                  >
                    Delete
                  </button>
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={submit} className="flex flex-col gap-2">
        <label htmlFor={field} className="text-xs font-bold">
          {thread.length > 0 ? "Reply" : "Add a comment"}
        </label>
        <textarea
          id={field}
          rows={2}
          maxLength={4000}
          value={body}
          onChange={(event) => setBody(event.target.value)}
          className="w-full resize-y rounded-lg border border-border bg-background px-3 py-2 leading-relaxed"
        />
        {(failure || error) && (
          <p role="alert" className="text-xs text-danger">
            {failure ?? error}
          </p>
        )}
        <button
          type="submit"
          disabled={busy || !body.trim()}
          className="w-fit rounded-lg border border-border px-3 py-1.5 text-xs font-bold hover:bg-secondary disabled:opacity-55"
        >
          Post comment
        </button>
      </form>
    </div>
  )
}
