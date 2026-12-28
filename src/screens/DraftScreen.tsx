import { useState } from "react"
import { ArrowLeft, Loader, SearchCheck, Trash2 } from "lucide-react"
import AnalysisLauncher from "../components/AnalysisLauncher"
import CommentThread from "../components/CommentThread"
import DocumentPicker from "../components/DocumentPicker"
import DraftReferences from "../components/DraftReferences"
import DraftResults from "../components/DraftResults"
import Notice from "../components/Notice"
import ProjectSelect from "../components/ProjectSelect"
import ShareMenu from "../components/ShareMenu"
import { AuditResult, deleteAnalysis, moveToProject, startAudit } from "../lib/api"
import { plural } from "../lib/format"
import { navigate, paths } from "../lib/router"
import { openAnchors, useComments } from "../lib/useComments"
import { useAnalysis } from "../lib/useAnalysis"

const MAX_PAPERS = 100
export default function DraftScreen({ id }: { id: string }) {
  const { analysis, setAnalysis, error, retry } = useAnalysis(id)
  const [papers, setPapers] = useState<string[]>([])
  const [chosen, setChosen] = useState<Record<string, string>>({})
  const [online, setOnline] = useState(true)
  const [filesBusy, setFilesBusy] = useState(false)
  const [starting, setStarting] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const thread = useComments(`audit:${id}`)

  if (!analysis || analysis.kind !== "audit") {
    return (
      <main id="main-content" tabIndex={-1} className="workspace-width max-w-2xl outline-none">
        {error || analysis ? (
          <Notice tone="danger" title="This draft can't be loaded">
            <p>{error ?? "This isn't a draft."}</p>
            <button type="button" onClick={retry} className="mt-2 text-link underline">
              Try again
            </button>
          </Notice>
        ) : (
          <p role="status" className="text-sm text-muted-foreground">
            Loading draft
          </p>
        )}
      </main>
    )
  }

  // A draft's result is complete from the moment it is uploaded.
  const result = analysis.result as AuditResult
  const running = analysis.status === "running"

  const check = async () => {
    setActionError(null)
    setStarting(true)
    try {
      // Keep last time's pairings, including any set by hand, unless changed since.
      const earlier = result.references.flatMap(({ id: reference, document }): [string, string][] =>
        document ? [[reference, document]] : [],
      )
      const pairs = Object.fromEntries(
        Object.entries({ ...Object.fromEntries(earlier), ...chosen }).filter(([, value]) => value),
      )
      setAnalysis(
        await startAudit(id, {
          document_ids: papers,
          chosen: pairs,
          online,
        }),
      )
      setChosen({})
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "Couldn't start the check.")
    } finally {
      setStarting(false)
    }
  }

  const remove = async () => {
    if (!window.confirm("Delete this draft and its results? This can't be undone.")) return
    try {
      await deleteAnalysis(id)
      navigate(paths.drafts)
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "Couldn't delete this draft.")
    }
  }

  const nothingToCheck = result.citedSentences === 0
  return (
    <main id="main-content" tabIndex={-1} className="workspace-width outline-none">
      <header className="mb-7 border-b border-border pb-6">
        <a href={paths.drafts} className="mb-5 inline-flex items-center gap-2 text-sm font-bold text-muted-foreground hover:text-link">
          <ArrowLeft size={15} aria-hidden="true" /> All drafts
        </a>
        <p className="eyebrow mb-3">Draft check</p>
        <h1 className="display-heading max-w-[24ch] !text-4xl sm:!text-6xl">{analysis.title}</h1>
        <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-muted-foreground">
          <span>{plural(result.words, "word")}</span>
          <span>{plural(result.citedSentences, "cited sentence")}</span>
          <span>{plural(result.references.length, "reference")}</span>
          <ProjectSelect
            value={analysis.project_id}
            onChange={async (projectId) => {
              await moveToProject("analyses", id, projectId)
              setAnalysis({ ...analysis, project_id: projectId })
            }}
          />
          {result.checked && <ShareMenu target={`audit:${id}`} kind="draft" />}
          <button type="button" onClick={remove} className="inline-flex items-center gap-1.5 hover:text-danger">
            <Trash2 size={14} aria-hidden="true" /> Delete
          </button>
        </div>
      </header>

      {analysis.status === "error" && (
        <div className="mb-5">
          <Notice tone="danger" title="The check stopped early">
            {analysis.error} Anything already checked is kept.
          </Notice>
        </div>
      )}
      {error && (
        <div className="mb-5">
          <Notice tone="danger" title="Updates stopped">
            <p>{error}</p>
            <button type="button" onClick={retry} className="mt-2 text-link underline">
              Try again
            </button>
          </Notice>
        </div>
      )}
      {nothingToCheck && (
        <Notice title="No citations could be linked to a reference list">
          {result.references.length === 0
            ? "No reference list was found. Include it in the same file, under a heading such as “References” or “Bibliography”."
            : "The reference list was found, but no citations matching it. Footnote citations aren't supported."}
        </Notice>
      )}

      {!nothingToCheck && (
        <div className="grid items-start gap-7 lg:grid-cols-[minmax(0,1fr)_20rem]">
          <div className="min-w-0">
            {running && (
              <p role="status" className="surface mb-5 p-4 text-sm">
                <Loader size={14} aria-hidden="true" className="mr-2 inline animate-spin" />
                {analysis.progress || "Starting"}
                <span className="block text-xs text-muted-foreground">
                  A long chapter can take several minutes. You can leave this page.
                </span>
              </p>
            )}
            <DraftResults
              result={result}
              running={running}
              comments={(anchor) => (
                <CommentThread
                  key={anchor}
                  comments={thread.comments}
                  anchor={anchor}
                  error={thread.error}
                  onAdd={(body) => thread.add(body, anchor)}
                  onResolve={thread.resolve}
                  onDelete={thread.remove}
                />
              )}
              commented={openAnchors(thread.comments)}
            >
              {result.checked && !running && <AnalysisLauncher target={`audit:${id}`} kinds={["viva"]} />}
            </DraftResults>
          </div>

          <aside aria-label="Papers and references" className="flex min-w-0 flex-col gap-5">
            <section className="surface flex flex-col gap-4 p-4" aria-label="Check settings">
              <DocumentPicker
                selected={papers}
                maxSelected={MAX_PAPERS}
                onChange={setPapers}
                onBusy={setFilesBusy}
                projectId={analysis.project_id}
              />
              <label className="flex cursor-pointer items-start gap-2.5 text-sm">
                <input
                  type="checkbox"
                  checked={online}
                  onChange={(event) => setOnline(event.target.checked)}
                  className="mt-1 size-4 shrink-0 accent-primary"
                />
                <span>
                  Look up the other references online
                  <span className="block text-xs text-muted-foreground">
                    Sends your reference list, not your draft, to OpenAlex and Europe PMC.
                  </span>
                </span>
              </label>
              <p className="text-xs leading-relaxed text-muted-foreground">
                Your cited sentences are sent to the configured AI provider. Viva practice also sends longer extracts of the draft. Check that your university allows this for unpublished work.
              </p>
              {actionError && (
                <p role="alert" className="text-sm text-danger">
                  {actionError}
                </p>
              )}
              <button type="button" onClick={check} disabled={running || starting || filesBusy} className="action-primary w-full">
                {running || starting ? (
                  <Loader size={16} aria-hidden="true" className="animate-spin" />
                ) : (
                  <SearchCheck size={16} aria-hidden="true" />
                )}
                {running ? "Checking" : result.checked ? "Check again" : "Check citations"}
              </button>
            </section>
            <DraftReferences references={result.references} chosen={chosen} disabled={running} onChoose={(reference, document) =>
              setChosen((current) => ({ ...current, [reference]: document }))
            } />
          </aside>
        </div>
      )}
    </main>
  )
}
