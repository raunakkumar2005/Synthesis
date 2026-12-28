import { useState } from "react"
import { ArrowLeft } from "lucide-react"
import AnalysisLauncher from "../components/AnalysisLauncher"
import CommentThread from "../components/CommentThread"
import ExportMenu from "../components/ExportMenu"
import LivingReview from "../components/LivingReview"
import Notice from "../components/Notice"
import ProjectSelect from "../components/ProjectSelect"
import ReportView from "../components/ReportView"
import ShareMenu from "../components/ShareMenu"
import { isFinished, moveToProject } from "../lib/api"
import { paths } from "../lib/router"
import { openAnchors, useComments } from "../lib/useComments"
import { useResearchJob } from "../lib/useResearchJob"

export default function ReportScreen({ jobId }: { jobId: string }) {
  const { job, error, retry } = useResearchJob(jobId)
  // Undefined until the user moves the report.
  const [project, setProject] = useState<string | null | undefined>()
  const target = `job:${jobId}`
  const thread = useComments(target)
  const retryButton = (
    <button type="button" onClick={retry} className="mt-2 text-link underline">
      Try again
    </button>
  )

  if (!job?.report) {
    return (
      <main
        id="main-content"
        tabIndex={-1}
        className="workspace-width max-w-2xl outline-none"
      >
        {error ? (
          <Notice tone="danger" title="This report can't be loaded">
            <p>{error}</p>
            {retryButton}
          </Notice>
        ) : job ? (
          <Notice
            title={
              isFinished(job)
                ? "This run didn't produce a report"
                : "This report isn't ready yet"
            }
          >
            <a href={paths.run(job.id)} className="text-link underline">
              Open the run
            </a>
          </Notice>
        ) : (
          <p role="status" className="text-sm text-muted-foreground">
            Loading report
          </p>
        )}
      </main>
    )
  }

  const finished = isFinished(job)
  return (
    <ReportView
      job={job}
      live={!error}
      commented={openAnchors(thread.comments)}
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
      eyebrow={
        <>
          <a
            href={paths.run(job.id)}
            className="mb-5 inline-flex items-center gap-2 text-sm font-bold text-muted-foreground hover:text-link"
          >
            <ArrowLeft size={15} aria-hidden="true" /> Run activity
          </a>
          <p className="eyebrow mb-3">Research report</p>
        </>
      }
      actions={
        <>
          <ExportMenu jobId={job.id} />
          {finished && <ShareMenu target={target} kind="report" />}
          <ProjectSelect
            value={project === undefined ? job.project_id : project}
            onChange={async (projectId) => {
              await moveToProject("research", job.id, projectId)
              setProject(projectId)
            }}
          />
        </>
      }
      notice={
        error && (
          <div className="mb-4">
            <Notice tone="danger" title="Report updates stopped">
              <p>{error}</p>
              {retryButton}
            </Notice>
          </div>
        )
      }
      extras={
        finished && (
          <>
            {job.report.references.length > 0 && (
              <AnalysisLauncher target={target} kinds={["table", "map", "viva"]} />
            )}
            <LivingReview jobId={job.id} />
          </>
        )
      }
    />
  )
}
