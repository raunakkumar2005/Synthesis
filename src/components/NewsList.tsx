import { useEffect, useState } from "react"
import { ArrowRight, MessageSquare, RefreshCw } from "lucide-react"
import { getNews, NewsItem } from "../lib/api"
import { plural } from "../lib/format"
import { paths } from "../lib/router"

function describe(item: NewsItem): { path: string; text: string } {
  if (item.kind === "update") {
    const found = [
      item.papers > 0 && plural(item.papers, "new paper"),
      item.retractions > 0 && plural(item.retractions, "retraction"),
    ]
    return { path: paths.analysis(item.id), text: found.filter(Boolean).join(", ") }
  }
  return {
    path: item.kind === "report_comments" ? paths.report(item.id) : paths.draft(item.id),
    text: plural(item.count, "new comment"),
  }
}

/** Unopened review updates and comments. Shows nothing when there are none. */
export default function NewsList() {
  const [items, setItems] = useState<NewsItem[]>([])

  useEffect(() => {
    let active = true
    // History itself still works without this.
    getNews().then(
      (result) => {
        if (active) setItems(result)
      },
      () => undefined,
    )
    return () => {
      active = false
    }
  }, [])

  if (items.length === 0) return null
  return (
    <section aria-labelledby="news-heading" className="mb-8">
      <h2 id="news-heading" className="mb-3 text-lg font-bold">
        New since you last looked
      </h2>
      <ul className="surface divide-y divide-border overflow-hidden">
        {items.map((item) => {
          const { path, text } = describe(item)
          const Icon = item.kind === "update" ? RefreshCw : MessageSquare
          return (
            <li key={`${item.kind}-${item.id}`}>
              <a href={path} className="flex items-center gap-4 p-4 text-sm hover:bg-secondary sm:px-5">
                <Icon size={16} aria-hidden="true" className="shrink-0 text-link" />
                <span className="min-w-0 flex-1">
                  <span className="block font-bold">{text}</span>
                  <span className="block break-words text-muted-foreground">{item.title}</span>
                </span>
                <ArrowRight size={15} aria-hidden="true" className="shrink-0 text-muted-foreground" />
              </a>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
