export const API_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

export const IMAGE_EXTENSIONS = ["png", "jpg", "jpeg", "webp", "bmp", "tiff", "tif"] as const;
export const SUPPORTED_EXTENSIONS = ["pdf", "txt", ...IMAGE_EXTENSIONS] as const;
export const ACCEPT_FILE_ATTR = SUPPORTED_EXTENSIONS.map((ext) => `.${ext}`).join(",");
export const WRITE_ROLES = new Set(["manager", "devops", "admin"]);

export interface AuthSession {
  access_token: string;
  token_type: string;
  username: string;
  roles: string[];
  full_name: string;
}

export interface CitationItem {
  source_file: string;
  page_number?: number | null;
}

export interface AskResponse {
  answer: string;
  sources: string[];
  citations: CitationItem[];
}

export interface IngestResponse {
  status: string;
  filename: string;
  file_type: string;
  chunks_created: number;
  replaced_chunks: number;
  extracted_chars: number;
  pages_processed: number;
  content_hash: string;
  assigned_roles: string[];
  uploaded_by: string;
}

export interface DocumentItem {
  source_file: string;
  chunk_count: number;
  allowed_roles: string[];
  pages: number[];
  content_hash?: string | null;
  uploaded_at?: string | null;
}

export interface DocumentsResponse {
  documents: DocumentItem[];
  total_documents: number;
  total_chunks: number;
}

export interface HealthResponse {
  status: string;
  service: string;
  vector_store_backend?: string;
}

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

async function parseResponse<T>(res: Response): Promise<T> {
  const isJson = res.headers.get("content-type")?.includes("application/json");
  const data = isJson ? await res.json().catch(() => null) : null;

  if (!res.ok) {
    const detail =
      (data && typeof data.detail === "string" && data.detail) ||
      `Request failed with status ${res.status}`;
    throw new ApiError(res.status, detail);
  }
  return data as T;
}

export function isImageFilename(filename: string): boolean {
  const lower = filename.toLowerCase();
  return IMAGE_EXTENSIONS.some((ext) => lower.endsWith(`.${ext}`));
}

export async function checkHealth(): Promise<HealthResponse> {
  const res = await fetch(`${API_URL}/health`, { cache: "no-store" });
  return parseResponse<HealthResponse>(res);
}

export async function loginUser(username: string, password: string): Promise<AuthSession> {
  const res = await fetch(`${API_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  return parseResponse<AuthSession>(res);
}

export async function fetchDocuments(token: string): Promise<DocumentsResponse> {
  const res = await fetch(`${API_URL}/documents`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  return parseResponse<DocumentsResponse>(res);
}

export async function ingestFile(
  token: string,
  file: File,
  allowedRoles: string,
  replaceExisting = false
): Promise<IngestResponse> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("allowed_roles", allowedRoles);
  formData.append("replace_existing", String(replaceExisting));

  const res = await fetch(`${API_URL}/ingest`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: formData,
  });
  return parseResponse<IngestResponse>(res);
}

export async function deleteDocument(token: string, filename: string): Promise<void> {
  const res = await fetch(`${API_URL}/documents/${encodeURIComponent(filename)}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });
  await parseResponse<unknown>(res);
}

export async function askQuestion(
  token: string,
  query: string,
  options?: { userRoles?: string[]; topK?: number }
): Promise<AskResponse> {
  const payload: { query: string; top_k: number; user_roles?: string[] } = {
    query,
    top_k: options?.topK ?? 3,
  };
  if (options?.userRoles && options.userRoles.length > 0) {
    payload.user_roles = options.userRoles;
  }

  const res = await fetch(`${API_URL}/ask`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(payload),
  });
  return parseResponse<AskResponse>(res);
}
