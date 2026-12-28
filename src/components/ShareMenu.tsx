import { useState } from "react"
import { Check, Copy, Link } from "lucide-react"
import { createShare, getShare, revokeShare, Share } from "../lib/api"
import { formatDay } from "../lib/format"
import { paths } from "../lib/router"

const WHAT = {
  report: "the report, its evidence and all comments on it",
  draft: "your cited sentences, the results, your reference list and all comments. It doesn't show the rest of your draft",
}

/** Creates, copies and turns off the read-only link to one item. */
export default function ShareMenu({ target, kind }: { target: string; kind: keyof typeof WHAT }) {
  const [share, setShare] = useState<Share | null | undefined>(undefined)
  const [days, setDays] = useState(90)
  const [copied, setCopied] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const link = share
    ? `${window.location.origin}${window.location.pathname}${paths.shared(share.token)}`
    : ""

  const act = async (action: () => Promise<Share | null>) => {
    setError(null)
    setCopied(false)
    setBusy(true)
    try {
      setShare(await action())
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "That didn't work.")
    }
    setBusy(false)
  }

  return (
    <details
      className="relative"
      onToggle={(event) => {
        if (event.currentTarget.open && share === undefined) void act(() => getShare(target))
      }}
      onKeyDown={(event) => {
        if (event.key !== "Escape") return
        event.currentTarget.open = false
        event.currentTarget.querySelector("summary")?.focus()
      }}
    >
      <summary className="action-secondary cursor-pointer list-none marker:content-none">
        <Link size={15} aria-hidden="true" /> Share
      </summary>
      <div className="surface absolute z-20 mt-2 w-80 max-w-[85vw] p-4 text-sm leading-relaxed text-foreground shadow-lg max-sm:fixed max-sm:inset-x-4 max-sm:bottom-4 max-sm:w-auto max-sm:max-w-none">
        <p className="font-bold">Link for your supervisor</p>
        <p className="mt-1 text-xs text-muted-foreground">
          Anyone with the link can read {WHAT[kind]}, and can comment. They don't need an account. Your uploaded files aren't shared, but their names and quotes from them are.
        </p>
        {share ? (
          <>
            <input
              readOnly
              aria-label="Share link"
              value={link}
              onFocus={(event) => event.target.select()}
              className="mt-3 h-10 w-full rounded-lg border border-border bg-background px-2 text-xs"
            />
            <div className="mt-2 flex items-center gap-4">
              <button
                type="button"
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(link)
                    setCopied(true)
                  } catch {
                    setError("Select the link above and copy it.")
                  }
                }}
                className="action-primary"
              >
                {copied ? <Check size={15} aria-hidden="true" /> : <Copy size={15} aria-hidden="true" />}
                <span aria-live="polite">{copied ? "Copied" : "Copy link"}</span>
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  act(async () => {
                    await revokeShare(target)
                    return null
                  })
                }
                className="text-xs text-muted-foreground hover:text-danger"
              >
                Turn off link
              </button>
            </div>
            <p className="mt-2 text-xs text-muted-foreground">Works until {formatDay(share.expires_at)}.</p>
          </>
        ) : (
          <div className="mt-3 flex items-center gap-3">
            <select
              aria-label="How long the link works"
              value={days}
              onChange={(event) => setDays(Number(event.target.value))}
              className="h-11 rounded-lg border border-border bg-card px-2"
            >
              <option value={30}>30 days</option>
              <option value={90}>90 days</option>
              <option value={365}>1 year</option>
            </select>
            <button
              type="button"
              disabled={busy || share === undefined}
              onClick={() => act(() => createShare(target, days))}
              className="action-primary"
            >
              Create link
            </button>
          </div>
        )}
        {error && (
          <p role="alert" className="mt-2 text-xs text-danger">
            {error}
          </p>
        )}
      </div>
    </details>
  )
}
