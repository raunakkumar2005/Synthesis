import { FormEvent, useState } from "react"
import {
  ArrowDownRight,
  ArrowRight,
  BookOpen,
  FileCheck,
  Search,
} from "lucide-react"

const WORKFLOW = [
  {
    icon: Search,
    title: "Find relevant literature",
    body: "Search scholarly databases from a focused question. Add papers, links, or notes from your own reading.",
  },
  {
    icon: FileCheck,
    title: "Check the evidence",
    body: "Read cited passages alongside each finding and see which claims are supported, disputed, or still unchecked. Check your own chapter the same way.",
  },
  {
    icon: BookOpen,
    title: "Take the report with you",
    body: "Group your work into projects, compare papers, practise your viva, and export to Word, LaTeX, Zotero or Mendeley.",
  },
]

export default function OverviewScreen({
  draft,
  onBegin,
}: {
  draft: string
  onBegin: (question: string) => void
}) {
  const [question, setQuestion] = useState(draft)
  const begin = (event: FormEvent) => {
    event.preventDefault()
    onBegin(question.trim())
  }

  return (
    <main
      id="main-content"
      tabIndex={-1}
      className="site-width pb-12 outline-none"
    >
      <section className="grid items-stretch gap-8 pt-8 pb-10 md:grid-cols-[1.05fr_1fr] lg:gap-14 lg:pt-12 lg:pb-14">
        <div className="self-center py-2 lg:py-9">
          <p className="eyebrow mb-5">Literature review workspace</p>
          <h1 className="display-heading max-w-[14ch]">
            Research with the <em className="text-link">evidence</em> in view.
          </h1>
          <p className="mt-5 max-w-[44ch] text-base leading-relaxed text-muted-foreground lg:text-lg">
            Synthesis helps students and research professionals find scholarly
            papers, trace claims to their sources, and build cited reports.
          </p>
          <form onSubmit={begin} className="surface mt-7 max-w-xl p-3 sm:p-4">
            <label
              htmlFor="public-question"
              className="mb-1.5 block px-1 text-sm font-bold"
            >
              Start with a research question
            </label>
            <textarea
              id="public-question"
              rows={2}
              maxLength={2000}
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder="What does the evidence say about…"
              className="w-full resize-y rounded-md bg-transparent px-1 py-1 text-base placeholder:text-muted-foreground"
            />
            <div className="mt-2 flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
              <a
                href="#workflow"
                className="inline-flex items-center gap-1 px-1 text-xs font-bold text-muted-foreground hover:text-foreground"
              >
                How it works <ArrowDownRight size={14} aria-hidden="true" />
              </a>
              <button type="submit" className="action-primary">
                Open workspace <ArrowRight size={16} aria-hidden="true" />
              </button>
            </div>
          </form>
        </div>
        <div className="editorial-art relative aspect-[5/4] overflow-hidden rounded-2xl border border-border md:aspect-auto md:min-h-112">
          <img
            src={`${import.meta.env.BASE_URL}research-cover.webp`}
            alt=""
            fetchPriority="high"
            width="1086"
            height="1448"
            className="absolute inset-0 h-full w-full object-cover object-[50%_25%]"
          />
        </div>
      </section>

      <section
        id="workflow"
        aria-label="How Synthesis works"
        className="grid gap-px overflow-hidden rounded-2xl border border-border bg-border md:grid-cols-3"
      >
        {WORKFLOW.map(({ icon: Icon, title, body }) => (
          <article key={title} className="bg-card p-5 sm:p-7">
            <Icon size={21} className="mb-4 text-link" aria-hidden="true" />
            <h2 className="text-lg font-bold tracking-tight">{title}</h2>
            <p className="mt-1.5 max-w-[36ch] text-sm leading-relaxed text-muted-foreground">
              {body}
            </p>
          </article>
        ))}
      </section>
    </main>
  )
}
