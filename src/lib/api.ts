// The API must share the page's hostname, or the browser withholds the session cookie.
export const API_BASE = (import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? "" : `${location.protocol}//${location.hostname}:8000`)).replace(/\/$/, "");

export type AgentName = "Planner" | "Researcher" | "Critic" | "Writer" | "Verifier";
export type JobStatus = "queued" | "running" | "done" | "error";
export type Stage = "planning" | "researching" | "critiquing" | "writing" | "verifying" | "done";
export type ClaimVerdict = "supported" | "partial" | "contradicted" | "not_found" | "not_checked";
export type Verdict = "supported" | "unverified" | "contradicted" | "not_assessed";

export interface AgentEvent {
  type: "agent";
  agent: AgentName;
  status: "done" | "flagged";
  summary: string;
  reasoning: string;
  timestamp: string;
  model?: string;
}

export interface Passage {
  text: string;
  page: number | null;
  section: string | null;
}

export interface Source {
  id: string;
  title: string;
  url: string;
  source_type: string;
  access: "full_text" | "abstract" | "extract";
  passages: Passage[];
  authors: string[];
  year: number | null;
  venue: string | null;
  doi: string | null;
  cited_by: number | null;
  preprint: boolean;
  retracted: boolean;
  pdf_url: string | null;
  document_id: string | null;
  critic_verdict: Verdict;
  critic_rationale: string;
}

/** One cited sentence and what its source says about it. */
export interface Claim {
  field: string; // "abstract", or "sections.0" for a finding
  text: string;
  source_ids: string[];
  verdict: ClaimVerdict;
  reason: string;
  source_id: string | null;
  quote: string | null;
  page: number | null;
  section: string | null;
}

export interface UploadedDocument {
  id: string;
  name: string;
  pages: number | null;
  project_id: string | null;
}

export interface Metrics {
  sourcesTotal: number;
  sourcesUsed: number;
  sourcesSupported: number;
  sourcesRejected: number;
  sourcesNotAssessed: number;
  inlineCitations: number;
  invalidCitations: number;
  sourcesFullText: number;
  uncitedSentences?: number;
  claims?: { total: number; supported: number; partial: number; contradicted: number; notFound: number; notChecked: number };
  latencyMs: number;
}

export interface Report {
  title: string;
  abstract: string;
  introduction?: string;
  background?: string;
  evidence_overview?: string;
  sections: { heading: string; body: string; citation: string }[];
  agreement?: string;
  contradictions?: string;
  critical_analysis?: string;
  implications?: string;
  discussion?: string;
  conclusion?: string;
  limitations?: string;
  synthesis_notes?: string;
  references: { id: string }[];
  claims?: Claim[];
  metrics: Metrics;
}

export interface ResearchJob {
  id: string;
  query: string;
  status: JobStatus;
  stage: Stage;
  events: AgentEvent[];
  sources: Source[];
  report: Report | null;
  error: string | null;
  model: string;
  llm: string[];
  created_at: number;
  project_id: string | null;
}

export interface RunSummary {
  id: string;
  query: string;
  status: JobStatus;
  error: string | null;
  created_at: number;
  metrics: Metrics | null;
  project_id: string | null;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status?: number,
  ) {
    super(message);
  }
}

/** Fired when the server no longer recognises the session. */
export const SIGNED_OUT = "synthesis:signed-out";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { credentials: "include", ...init });
  } catch (cause) {
    if (init?.signal?.aborted) throw cause;
    throw new ApiError("Can't reach the research server. Check that it is running.");
  }
  if (!response.ok) {
    const detail = await response
      .json()
      .then((body) => (typeof body.detail === "string" ? body.detail : body.detail?.[0]?.msg))
      .catch(() => undefined);
    if (response.status === 401 && !path.startsWith("/api/auth/")) window.dispatchEvent(new Event(SIGNED_OUT));
    throw new ApiError(detail || `The server returned an error (${response.status}).`, response.status);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

const postJson = <T>(path: string, body: unknown) =>
  request<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export interface ResearchInput {
  query: string;
  urls: string[];
  documents: string[];
  document_ids: string[];
  include_web: boolean;
  project_id: string | null;
}

export const createResearch = (input: ResearchInput) =>
  postJson<{ jobId: string }>("/api/research", input).then(({ jobId }) => jobId);

export interface Account {
  email: string;
}

export const getAccount = (signal?: AbortSignal) => request<Account>("/api/auth/me", { signal });
export const getAuthConfig = () => request<{ registration: boolean }>("/api/auth/config");
export const signIn = (email: string, password: string) => postJson<Account>("/api/auth/login", { email, password });
export const signUp = (email: string, password: string) => postJson<Account>("/api/auth/register", { email, password });
export const signOut = () => request<void>("/api/auth/logout", { method: "POST" });

export const listDocuments = () =>
  request<{ documents: UploadedDocument[] }>("/api/documents").then(({ documents }) => documents);
const postFile = <T>(path: string, name: string, file: Blob, projectId?: string | null) =>
  request<T>(`${path}?${new URLSearchParams({ name, ...(projectId ? { project_id: projectId } : {}) })}`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream" },
    body: file,
  });
export const uploadDocument = (file: File, projectId?: string | null) =>
  postFile<UploadedDocument>("/api/documents", file.name, file, projectId);
export const deleteDocument = (id: string) => request<void>(`/api/documents/${id}`, { method: "DELETE" });
export const getDocumentUrl = (id: string) => `${API_BASE}/api/documents/${id}/file`;

const jobPath = (jobId: string) => `/api/research/${encodeURIComponent(jobId)}`;

export const getResearch = (jobId: string, signal?: AbortSignal) => request<ResearchJob>(jobPath(jobId), { signal });

export const listResearch = () => request<{ runs: RunSummary[] }>("/api/research").then(({ runs }) => runs);

export type ReportFormat = "docx" | "tex" | "bib" | "ris";
export const getReportUrl = (jobId: string, format: ReportFormat) => `${API_BASE}${jobPath(jobId)}/report.${format}`;

export function getStreamUrl(jobId: string): string {
  const url = new URL(`${API_BASE}${jobPath(jobId)}/stream`, location.href);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.href;
}

export const isFinished = (job: Pick<ResearchJob, "status">) => job.status === "done" || job.status === "error";

// --- Projects ---------------------------------------------------------------

export interface ProjectSummary {
  id: string;
  name: string;
  created_at: number;
  runs: number;
  documents: number;
  drafts: number;
}

export interface Project {
  id: string;
  name: string;
  notes: string;
  created_at: number;
  runs: RunSummary[];
  documents: UploadedDocument[];
  analyses: AnalysisSummary[];
}

const patchJson = (path: string, body: unknown) =>
  request<void>(path, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const listProjects = () => request<{ projects: ProjectSummary[] }>("/api/projects").then(({ projects }) => projects);
export const getProject = (id: string) => request<Project>(`/api/projects/${encodeURIComponent(id)}`);
export const createProject = (name: string) => postJson<{ id: string }>("/api/projects", { name });
export const updateProject = (id: string, changes: { name?: string; notes?: string }) =>
  patchJson(`/api/projects/${encodeURIComponent(id)}`, changes);
export const deleteProject = (id: string) => request<void>(`/api/projects/${encodeURIComponent(id)}`, { method: "DELETE" });
export const getProjectReferencesUrl = (id: string, format: "bib" | "ris") =>
  `${API_BASE}/api/projects/${encodeURIComponent(id)}/references.${format}`;

/** Puts a run, file or analysis into a project, or takes it out of one. */
export const moveToProject = (kind: "research" | "documents" | "analyses", id: string, projectId: string | null) =>
  patchJson(`/api/${kind}/${encodeURIComponent(id)}`, { project_id: projectId });

// --- Analyses ---------------------------------------------------------------

export type AnalysisKind = "audit" | "table" | "map" | "viva" | "update";

export interface AnalysisSummary {
  id: string;
  kind: AnalysisKind;
  target: string;
  title: string;
  project_id: string | null;
  status: "ready" | "running" | "done" | "error";
  progress: string;
  error: string | null;
  created_at: number;
}

/** Where a quotation is in a source. */
export interface Evidence {
  source_id: string | null;
  quote: string | null;
  page: number | null;
  section: string | null;
}

export type LinkedSource = Pick<Source, "title" | "url" | "document_id" | "pdf_url">;
export type AnalysisSource = LinkedSource &
  Pick<Source, "id" | "authors" | "year" | "venue" | "access" | "preprint" | "source_type" | "doi">;

export interface DraftReference {
  id: string;
  number: number;
  text: string;
  cited: number;
  status: "pending" | "skipped" | "uploaded" | "full_text" | "abstract" | "extract" | "none" | "not_found" | "failed";
  note: string;
  document: string | null;
  source: (LinkedSource & { year: number | null; doi: string | null; retracted: boolean }) | null;
}

export interface AuditResult {
  words: number;
  style: "numbered" | "author-year" | "none";
  citedSentences: number;
  checked: boolean;
  claims: Claim[];
  references: DraftReference[];
  issues: { kind: "retracted" | "doi" | "not_found" | "citation" | "unused"; text: string; detail: string; place: string }[];
  uncited: { text: string; place: string }[];
  summary?: NonNullable<Metrics["claims"]>;
  remaining?: number;
  lookupFailed?: number;
}

export type TableColumn = "method" | "sample" | "finding" | "limitations";
export type TableCell = { value: string; quote: string; page: number | null; section: string | null } | { value: null; note: string };

export interface TableResult {
  question: string;
  sources: AnalysisSource[];
  rows: Record<string, Record<TableColumn, TableCell>>;
  failed: number;
  leftOut: number;
}

export type MapEvidence = Evidence & { source_id: string; verdict: ClaimVerdict; reason: string };

export interface MapResult {
  question: string;
  sources: AnalysisSource[];
  issues: {
    question: string;
    positions: { stance: string; evidence: MapEvidence[] }[];
    reasons: { factor: string; explanation: string }[];
  }[];
  agreements: { statement: string; evidence: MapEvidence[] }[];
  dropped: number;
  leftOut: number;
}

export interface VivaAttempt {
  answer: string;
  rating: "strong" | "developing" | "weak";
  strengths: string[];
  gaps: string[];
  follow_up: string;
  evidence: Evidence | null;
}

export interface VivaResult {
  questions: { question: string; why: string; focus: string; claim: Claim | null; attempts: VivaAttempt[] }[];
  sources: (LinkedSource & { id: string })[];
}

export interface ReviewUpdateResult {
  question: string;
  since: string;
  sources: (AnalysisSource & Pick<Source, "critic_verdict" | "critic_rationale">)[];
  retractions: { id: string; title: string; url: string; doi: string; claims: string[] }[];
  retractionsChecked: boolean;
  /** Null when no comparison was made. */
  effects: (Evidence & { text: string; verdict: ClaimVerdict; reason: string })[] | null;
  claimsCompared: number;
  considered: number;
  searched: string[];
  failed: string[];
}

interface Results {
  audit: AuditResult;
  table: TableResult;
  map: MapResult;
  viva: VivaResult;
  update: ReviewUpdateResult;
}
/** Until an analysis has made progress its result is empty. */
export type Analysis = { [K in AnalysisKind]: Omit<AnalysisSummary, "kind"> & { kind: K; result: Partial<Results[K]> } }[AnalysisKind];

const analysisPath = (id: string) => `/api/analyses/${encodeURIComponent(id)}`;

export const getAnalysis = (id: string, signal?: AbortSignal) => request<Analysis>(analysisPath(id), { signal });
export const listAnalyses = (filter: { target?: string; kind?: AnalysisKind }) =>
  request<{ analyses: AnalysisSummary[] }>(`/api/analyses?${new URLSearchParams(filter)}`).then(({ analyses }) => analyses);
export const createAnalysis = (kind: Exclude<AnalysisKind, "audit" | "update">, target: string) =>
  postJson<Analysis>("/api/analyses", { kind, target });
export const deleteAnalysis = (id: string) => request<void>(analysisPath(id), { method: "DELETE" });
export const getTableUrl = (id: string) => `${API_BASE}${analysisPath(id)}/table.csv`;
export const answerQuestion = (id: string, question: number, answer: string) =>
  postJson<Analysis>(`${analysisPath(id)}/answers`, { question, answer });

export const uploadDraft = (name: string, draft: Blob, projectId: string | null) => postFile<Analysis>("/api/audits", name, draft, projectId);
export const startAudit = (id: string, options: { document_ids: string[]; chosen: Record<string, string>; online: boolean }) =>
  postJson<Analysis>(`/api/audits/${encodeURIComponent(id)}/start`, options);

// --- Living reviews -----------------------------------------------------------

export type ReviewInterval = 7 | 30 | 90;
export interface ReviewState {
  watch: { days: ReviewInterval; next_run: number; last_checked: number | null; unread: string | null } | null;
  updates: (AnalysisSummary & { papers: number; retractions: number; challenges: number })[];
}

const reviewPath = (jobId: string) => `/api/reviews/${encodeURIComponent(jobId)}`;
export const getReview = (jobId: string) => request<ReviewState>(reviewPath(jobId));
export const watchReport = (jobId: string, days: ReviewInterval) =>
  request<ReviewState>(reviewPath(jobId), { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ days }) });
export const stopWatching = (jobId: string) => request<void>(reviewPath(jobId), { method: "DELETE" });
export const checkReview = (jobId: string) => request<ReviewState>(`${reviewPath(jobId)}/check`, { method: "POST" });
export const markReviewRead = (jobId: string) => request<void>(`${reviewPath(jobId)}/read`, { method: "POST" });

export type NewsItem =
  | { kind: "update"; id: string; title: string; papers: number; retractions: number }
  | { kind: "report_comments" | "draft_comments"; id: string; title: string; count: number };
/** Sent when news may have arrived or been read, so that the badge can update. */
export const NEWS_EVENT = "synthesis-news";
export const newsChanged = () => window.dispatchEvent(new Event(NEWS_EVENT));
export const getNews = () => request<{ items: NewsItem[] }>("/api/news").then(({ items }) => items);

// --- Supervisor links -----------------------------------------------------------

export interface Comment {
  id: string;
  author: string;
  from_owner: boolean;
  /** Position in the list of claims, or null for a comment on the whole thing. */
  anchor: number | null;
  excerpt: string;
  body: string;
  created_at: number;
  resolved: boolean;
}

export interface Share {
  token: string;
  expires_at: number;
}

const targetQuery = (target: string) => new URLSearchParams({ target });
export const getShare = (target: string) => request<{ share: Share | null }>(`/api/shares?${targetQuery(target)}`).then(({ share }) => share);
export const createShare = (target: string, days: number) =>
  postJson<{ share: Share }>("/api/shares", { target, days }).then(({ share }) => share);
export const revokeShare = (target: string) => request<void>(`/api/shares?${targetQuery(target)}`, { method: "DELETE" });

type Comments = { comments: Comment[] };
export const listComments = (target: string) => request<Comments>(`/api/comments?${targetQuery(target)}`).then(({ comments }) => comments);
export const addComment = (target: string, body: string, anchor: number | null) =>
  postJson<Comments>("/api/comments", { target, body, anchor }).then(({ comments }) => comments);
export const resolveComment = (id: string, resolved: boolean) => patchJson(`/api/comments/${encodeURIComponent(id)}`, { resolved });
export const deleteComment = (id: string) => request<void>(`/api/comments/${encodeURIComponent(id)}`, { method: "DELETE" });

/** The parts of a run that a report page needs. */
export type ReportJob = Pick<ResearchJob, "id" | "query" | "status" | "stage" | "sources" | "report" | "created_at">;
export type SharedItem = { title: string; created_at: number; expires_at: number; comments: Comment[] } & (
  | { kind: "report"; job: ReportJob }
  | { kind: "draft"; result: AuditResult }
);

// The token is sent in a header, so that it stays out of server logs.
export const getShared = (token: string, signal?: AbortSignal) =>
  request<SharedItem>("/api/shared", { signal, headers: { "X-Share-Token": token } });
export const commentOnShared = (token: string, name: string, body: string, anchor: number | null) =>
  request<Comments>("/api/shared/comments", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Share-Token": token },
    body: JSON.stringify({ name, body, anchor }),
  }).then(({ comments }) => comments);
