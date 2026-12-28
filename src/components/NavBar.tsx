import { ArrowUpRight, Clock, Folder, LogOut, Moon, Plus, SearchCheck, Sun } from "lucide-react"
import { useEffect, useState } from "react"
import { getNews, NEWS_EVENT } from "../lib/api"
import { paths, Route } from "../lib/router"

interface NavBarProps {
  screen: Route["screen"]
  theme: "dark" | "light"
  onToggleTheme: () => void
  email?: string
  onSignOut: () => void
}

export default function NavBar({
  screen,
  theme,
  onToggleTheme,
  email,
  onSignOut,
}: NavBarProps) {
  const [news, setNews] = useState(0)

  // Checked on every page change, and when another part of the page reports a change.
  useEffect(() => {
    if (!email) return
    let latest = 0
    const load = () => {
      const request = ++latest
      getNews().then(
        (items) => {
          if (request === latest) setNews(items.length)
        },
        () => undefined,
      )
    }
    load()
    window.addEventListener(NEWS_EVENT, load)
    return () => {
      latest = -1
      window.removeEventListener(NEWS_EVENT, load)
    }
  }, [email, screen])

  const links = [
    { path: paths.landing, label: "New research", Icon: Plus, screens: ["landing"] },
    { path: paths.drafts, label: "Check a draft", Icon: SearchCheck, screens: ["drafts", "draft"] },
    { path: paths.projects, label: "Projects", Icon: Folder, screens: ["projects", "project"] },
    { path: paths.history, label: "History", Icon: Clock, screens: ["history"] },
  ]
  const navLink =
    "flex min-h-10 items-center gap-2 rounded-lg px-2.5 text-sm font-semibold text-muted-foreground hover:bg-secondary hover:text-foreground aria-[current=page]:bg-secondary aria-[current=page]:text-foreground sm:px-3"
  return (
    <header className="sticky inset-x-0 top-0 z-50 border-b border-border bg-background">
      <div className="site-width flex min-h-16 flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2.5">
        <a
          href={paths.landing}
          className="flex items-center gap-2.5"
          aria-label="Synthesis home"
        >
          <img
            src={`${import.meta.env.BASE_URL}brand-mark.png`}
            alt=""
            width="35"
            height="35"
          />
          <span
            className={`text-xl font-bold tracking-[-.055em] ${
              email ? "max-[480px]:hidden" : ""
            }`}
          >
            Synthesis
          </span>
        </a>
        <nav className="flex items-center gap-1 sm:gap-2" aria-label="Main">
          {email ? (
            links.map(({ path, label, Icon, screens }) => (
              <a
                key={path}
                href={path}
                className={navLink}
                aria-label={label === "History" && news > 0 ? `${label}, ${news} new` : label}
                title={label}
                aria-current={screens.includes(screen) ? "page" : undefined}
              >
                <Icon size={16} aria-hidden="true" />
                <span className="hidden md:inline">{label}</span>
                {label === "History" && news > 0 && (
                  <span className="grid min-w-5 place-items-center rounded-full bg-primary px-1.5 text-xs leading-5 text-primary-foreground">
                    {news}
                  </span>
                )}
              </a>
            ))
          ) : (
            screen !== "signin" && (
              <a href={paths.signin} className={navLink}>
                Sign in <ArrowUpRight size={15} aria-hidden="true" />
              </a>
            )
          )}
          <button
            type="button"
            onClick={onToggleTheme}
            aria-label={`Switch to ${
              theme === "dark" ? "light" : "dark"
            } theme`}
            className="grid size-10 place-items-center rounded-lg border border-border text-muted-foreground hover:bg-secondary hover:text-foreground"
          >
            {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
          </button>
          {email && (
            <button
              type="button"
              onClick={onSignOut}
              title={`Sign out ${email}`}
              aria-label={`Sign out ${email}`}
              className="grid size-10 place-items-center rounded-lg border border-border text-muted-foreground hover:bg-secondary hover:text-foreground"
            >
              <LogOut size={16} />
            </button>
          )}
        </nav>
      </div>
    </header>
  )
}
