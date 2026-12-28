import { useCallback, useEffect, useState } from "react"
import { addComment, Comment, deleteComment, listComments, newsChanged, resolveComment } from "./api"

/** Claims that still have unresolved comments, in order. */
export const openAnchors = (comments: Comment[]) =>
  [
    ...new Set(
      comments.flatMap(({ anchor, resolved }) => (anchor !== null && !resolved ? [anchor] : [])),
    ),
  ].sort((a, b) => a - b)

/** The owner's comments on a report ("job:…") or draft ("audit:…"). */
export function useComments(target: string) {
  const [comments, setComments] = useState<Comment[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    listComments(target).then(
      (result) => {
        if (active) setComments(result)
        newsChanged() // loading them marks them as read
      },
      () => {
        if (active) setError("Comments couldn't be loaded. Reload the page to try again.")
      },
    )
    return () => {
      active = false
    }
  }, [target])

  const add = useCallback(
    async (body: string, anchor: number | null) => setComments(await addComment(target, body, anchor)),
    [target],
  )
  const resolve = useCallback(async (id: string, resolved: boolean) => {
    await resolveComment(id, resolved)
    setComments((current) => current.map((item) => (item.id === id ? { ...item, resolved } : item)))
  }, [])
  const remove = useCallback(async (id: string) => {
    await deleteComment(id)
    setComments((current) => current.filter((item) => item.id !== id))
  }, [])
  return { comments, error, add, resolve, remove }
}
