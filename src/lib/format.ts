import { getDocumentUrl, LinkedSource, Source } from "./api";

export const formatDate = (seconds: number) =>
  new Date(seconds * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

export const formatDay = (seconds: number) => new Date(seconds * 1000).toLocaleDateString(undefined, { dateStyle: "medium" });

export const formatDuration = (ms: number) =>
  ms < 60_000 ? `${(ms / 1000).toFixed(1)}s` : `${Math.floor(ms / 60_000)}m ${Math.floor((ms % 60_000) / 1000)}s`;

export const plural = (count: number, noun: string) => `${count} ${noun}${count === 1 ? "" : "s"}`;

/** Only http(s) links are safe to open; submitted text has no public address. */
export const webUrl = (url: string) => (/^https?:\/\//i.test(url) ? url : undefined);

/** Where to read a source, opened at the right page when it is a PDF. */
export function readUrl(source: LinkedSource, page?: number | null): string | undefined {
  const pdf = source.document_id ? getDocumentUrl(source.document_id) : source.pdf_url && webUrl(source.pdf_url);
  return pdf && page ? `${pdf}#page=${page}` : webUrl(source.url) || pdf || undefined;
}

export const placeName = (place: { page: number | null; section: string | null }) =>
  place.page ? `Page ${place.page}` : place.section;

export function byline({ authors, year, venue }: Pick<Source, "authors" | "year" | "venue">): string {
  const names = authors.length > 3 ? `${authors[0]} et al.` : authors.join(", ");
  return [names, year, venue].filter(Boolean).join(" · ");
}
