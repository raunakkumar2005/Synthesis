import { useSyncExternalStore } from "react"

const PLAIN = ["landing", "signin", "history", "drafts", "projects"] as const
const WITH_ID = ["draft", "project", "analysis", "shared"] as const

export type Route =
  | { screen: (typeof PLAIN)[number] }
  | { screen: "run" | "report"; jobId: string }
  | { screen: (typeof WITH_ID)[number]; id: string }

/** Hash routes, so runs can be bookmarked and refreshed on any static host. */
export const paths = {
  landing: "#/",
  signin: "#/signin",
  history: "#/history",
  drafts: "#/drafts",
  projects: "#/projects",
  draft: (id: string) => `#/draft/${encodeURIComponent(id)}`,
  project: (id: string) => `#/project/${encodeURIComponent(id)}`,
  shared: (token: string) => `#/shared/${encodeURIComponent(token)}`,
  analysis: (id: string) => `#/analysis/${encodeURIComponent(id)}`,
  run: (jobId: string) => `#/run/${encodeURIComponent(jobId)}`,
  report: (jobId: string) => `#/report/${encodeURIComponent(jobId)}`,
}

function parse(hash: string): Route {
  const [screen, id] = hash.replace(/^#\/?/, "").split("/")
  const withId = WITH_ID.find((name) => name === screen)
  if ((screen === "run" || screen === "report" || withId) && id) {
    try {
      const value = decodeURIComponent(id)
      return withId
        ? { screen: withId, id: value }
        : { screen: screen as "run" | "report", jobId: value }
    } catch {
      return { screen: "landing" }
    }
  }
  return { screen: PLAIN.find((name) => name === screen) ?? "landing" }
}

function subscribe(onChange: () => void) {
  window.addEventListener("hashchange", onChange)
  return () => window.removeEventListener("hashchange", onChange)
}

export const useRoute = (): Route =>
  parse(useSyncExternalStore(subscribe, () => window.location.hash))

export function navigate(path: string) {
  window.location.hash = path
}
