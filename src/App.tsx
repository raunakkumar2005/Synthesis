import { useEffect, useState } from "react"
import Notice from "./components/Notice"
import NavBar from "./components/NavBar"
import { Account } from "./lib/api"
import { useAccount } from "./lib/useAccount"
import { navigate, paths, useRoute } from "./lib/router"
import AnalysisScreen from "./screens/AnalysisScreen"
import DraftScreen from "./screens/DraftScreen"
import DraftsScreen from "./screens/DraftsScreen"
import HistoryScreen from "./screens/HistoryScreen"
import LoginScreen from "./screens/LoginScreen"
import LandingScreen from "./screens/LandingScreen"
import OverviewScreen from "./screens/OverviewScreen"
import ProjectScreen from "./screens/ProjectScreen"
import ProjectsScreen from "./screens/ProjectsScreen"
import ReportScreen from "./screens/ReportScreen"
import ResearchScreen from "./screens/ResearchScreen"
import SharedScreen from "./screens/SharedScreen"

type Theme = "dark" | "light"
const THEME_KEY = "synthesis-theme"

function savedTheme(): Theme {
  try {
    return localStorage.getItem(THEME_KEY) === "light" ? "light" : "dark"
  } catch {
    return "dark" // storage can be blocked, for example inside a preview frame
  }
}

export default function App() {
  const route = useRoute()
  const [theme, setTheme] = useState<Theme>(savedTheme)
  const [draft, setDraft] = useState("")
  // Set when new work is started from a project page.
  const [project, setProject] = useState<string | null>(null)
  const { account, setAccount, error, leave, retry } = useAccount()
  const itemId =
    "jobId" in route ? route.jobId : "id" in route ? route.id : undefined
  const publicOverview = route.screen === "landing" && !account
  // A supervisor needs no account, only the link.
  const open = publicOverview || route.screen === "shared"

  useEffect(() => {
    document.documentElement.classList.toggle("light", theme === "light")
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute("content", theme === "light" ? "#faf3eb" : "#151216")
    try {
      localStorage.setItem(THEME_KEY, theme)
    } catch {
      // The theme still applies for this visit.
    }
  }, [theme])

  // Keep the braces: newer browsers return a promise from scrollTo, and React
  // would treat a returned value as the effect's cleanup function.
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [route.screen, itemId])

  useEffect(() => {
    const label = {
      landing: account ? "New research" : "",
      signin: "Sign in",
      history: "Research history",
      run: "Research progress",
      report: "Research report",
      drafts: "Check a draft",
      draft: "Draft check",
      projects: "Projects",
      project: "Project",
      analysis: "Analysis",
      shared: "Shared with you",
    }[route.screen]
    document.title = label
      ? `${label} | Synthesis`
      : "Synthesis | Literature Review & Research Workspace"
  }, [route.screen, account])

  const begin = (question: string) => {
    setDraft(question)
    navigate(paths.signin)
  }
  const signedIn = (user: Account) => {
    setAccount(user)
    if (route.screen === "signin") navigate(paths.landing)
  }

  return (
    <>
      <button
        type="button"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-60 focus:rounded focus:bg-card focus:p-3"
        onClick={() => document.getElementById("main-content")?.focus()}
      >
        Skip to content
      </button>
      <NavBar
        screen={route.screen}
        theme={theme}
        onToggleTheme={() => setTheme(theme === "dark" ? "light" : "dark")}
        email={account?.email}
        onSignOut={leave}
      />
      {publicOverview && <OverviewScreen draft={draft} onBegin={begin} />}
      {route.screen === "shared" && (
        <SharedScreen key={route.id} token={route.id} />
      )}
      {!open && error && (
        <main
          id="main-content"
          tabIndex={-1}
          className="workspace-width max-w-md"
        >
          <Notice tone="danger" title="Synthesis can't start">
            <p>{error}</p>
            <button
              type="button"
              onClick={retry}
              className="mt-2 text-link underline"
            >
              Try again
            </button>
          </Notice>
        </main>
      )}
      {!open && account === undefined && !error && (
        <main
          id="main-content"
          tabIndex={-1}
          className="workspace-width max-w-md"
        >
          <p role="status" className="text-sm text-muted-foreground">
            Checking your session
          </p>
        </main>
      )}
      {!open && account === null && (
        <LoginScreen onSignedIn={signedIn} pendingQuestion={draft} />
      )}
      {account && (
        <>
          {(route.screen === "landing" || route.screen === "signin") && (
            <LandingScreen
              initialQuestion={draft}
              initialProject={project}
              onStarted={() => {
                setDraft("")
                setProject(null)
              }}
            />
          )}
          {route.screen === "drafts" && (
            <DraftsScreen initialProject={project} />
          )}
          {route.screen === "draft" && (
            <DraftScreen key={route.id} id={route.id} />
          )}
          {route.screen === "projects" && <ProjectsScreen />}
          {route.screen === "project" && (
            <ProjectScreen
              key={route.id}
              id={route.id}
              onNew={(projectId, path) => {
                setProject(projectId)
                navigate(path)
              }}
            />
          )}
          {route.screen === "analysis" && (
            <AnalysisScreen
              key={route.id}
              id={route.id}
              onRunAgain={(question) => {
                setDraft(question)
                navigate(paths.landing)
              }}
            />
          )}
          {route.screen === "history" && <HistoryScreen />}
          {route.screen === "run" && (
            <ResearchScreen key={route.jobId} jobId={route.jobId} />
          )}
          {route.screen === "report" && (
            <ReportScreen key={route.jobId} jobId={route.jobId} />
          )}
        </>
      )}
    </>
  )
}
