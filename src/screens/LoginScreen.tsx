import { FormEvent, useEffect, useState } from "react"
import { ArrowLeft, ArrowRight, LockKeyhole } from "lucide-react"
import { Account, getAuthConfig, signIn, signUp } from "../lib/api"
import { paths } from "../lib/router"

const fieldClass =
  "h-12 w-full rounded-lg border border-border bg-background px-3 text-base"
const MIN_PASSWORD = 10 // matches the server

export default function LoginScreen({
  onSignedIn,
  pendingQuestion,
}: {
  onSignedIn: (account: Account) => void
  pendingQuestion: string
}) {
  const [creating, setCreating] = useState(false)
  const [canRegister, setCanRegister] = useState(false)
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    getAuthConfig().then(
      (config) => setCanRegister(config.registration),
      () => undefined,
    )
  }, [])

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    setBusy(true)
    try {
      onSignedIn(await (creating ? signUp : signIn)(email, password))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Couldn't sign in.")
      setBusy(false)
    }
  }

  return (
    <main
      id="main-content"
      tabIndex={-1}
      className="workspace-width outline-none"
    >
      <div className="surface mx-auto grid max-w-5xl overflow-hidden md:grid-cols-[1fr_.9fr]">
        <div className="p-5 sm:p-9 lg:p-12">
          <a
            href={paths.landing}
            className="mb-6 inline-flex items-center gap-1.5 text-sm font-bold text-muted-foreground hover:text-link"
          >
            <ArrowLeft size={15} aria-hidden="true" /> Back to Synthesis
          </a>
          <h1 className="display-heading !text-5xl sm:!text-6xl">
            {creating ? "Create your account" : "Sign in to Synthesis"}
          </h1>
          <p className="mt-3 mb-6 flex items-start gap-2 text-sm leading-relaxed text-muted-foreground">
            <LockKeyhole
              size={15}
              aria-hidden="true"
              className="mt-0.5 shrink-0 text-link"
            />
            Your reports and uploaded papers are private to your account.
          </p>
          {pendingQuestion && (
            <div className="mb-5 rounded-lg border border-border bg-secondary p-3 text-sm">
              <p className="font-bold">Your draft question</p>
              <p className="mt-1 line-clamp-3 break-words text-muted-foreground">
                {pendingQuestion}
              </p>
            </div>
          )}
          <form onSubmit={submit} className="flex flex-col gap-4">
            <label className="flex flex-col gap-1.5 text-sm">
              Email
              <input
                type="email"
                required
                maxLength={254}
                autoComplete="username"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                className={fieldClass}
              />
            </label>
            <label className="flex flex-col gap-1.5 text-sm">
              Password
              <input
                type="password"
                required
                maxLength={200}
                minLength={creating ? MIN_PASSWORD : undefined}
                autoComplete={creating ? "new-password" : "current-password"}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                className={fieldClass}
              />
              {creating && (
                <span className="text-xs text-muted-foreground">
                  At least {MIN_PASSWORD} characters
                </span>
              )}
            </label>
            {error && (
              <p role="alert" className="text-sm text-danger">
                {error}
              </p>
            )}
            <button
              type="submit"
              disabled={busy}
              className="action-primary w-full"
            >
              {busy
                ? creating
                  ? "Creating account…"
                  : "Signing in…"
                : creating
                  ? "Create account"
                  : "Sign in"}
              <ArrowRight size={16} aria-hidden="true" />
            </button>
          </form>
          {canRegister && (
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setCreating(!creating)
                setError(null)
              }}
              className="mt-5 text-sm font-bold text-link hover:underline"
            >
              {creating ? "I already have an account" : "Create an account"}
            </button>
          )}
        </div>
        <div className="editorial-art relative hidden md:block">
          <img
            src={`${import.meta.env.BASE_URL}research-cover.webp`}
            alt=""
            width="1086"
            height="1448"
            className="absolute inset-0 h-full w-full object-cover object-[50%_25%]"
          />
        </div>
      </div>
    </main>
  )
}
