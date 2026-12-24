import { validatedApiBase } from "./apiOrigin.mjs";

const API_BASE = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000";

export type JsonPrimitive = string | number | boolean | null;
export type JsonValue = JsonPrimitive | JsonValue[] | { [key: string]: JsonValue };
export type JsonObject = { [key: string]: JsonValue };

export type Action = {
  id: string;
  kind: string;
  args: JsonObject;
  description: string;
  ordinal?: number;
  rationale?: string;
  attempt_count?: number;
  max_attempts?: number;
  checkpoint?: JsonValue | null;
  verification?: JsonValue | null;
  status: string;
  result: JsonValue;
  approval: { status: string; expires_at: string; decided_at: string | null } | null;
};

export type Task = {
  id: string;
  request: string;
  summary: string;
  workspace_id?: string | null;
  status: string;
  created_at: string;
  actions: Action[];
  clarification?: string | null;
  checkpoint?: JsonValue | null;
};

export type Reminder = {
  id: string;
  title: string;
  due_at: string;
  status: string;
  created_at: string;
  fired_at: string | null;
  acknowledged_at: string | null;
};

export type Approval = Action & { task_id: string };

export type SystemStatus = {
  platform: string;
  cpu_percent: number;
  memory_percent: number;
  disk_percent: number;
  disk_free_bytes: number;
  process_count: number;
  boot_time_utc: string;
  browser_foundation?: unknown;
  [key: string]: unknown;
};

export type OllamaModel = string | { name?: string; model?: string; size?: number; [key: string]: unknown };
export type OllamaStatus = {
  connected?: boolean;
  available?: boolean;
  status?: string;
  url?: string;
  base_url?: string;
  model?: string;
  model_available?: boolean;
  models?: OllamaModel[];
  model_count?: number;
  error?: string;
  [key: string]: unknown;
};

export type ActivityItem = {
  id?: string;
  type?: string;
  title?: string;
  message?: string;
  description?: string;
  status?: string;
  created_at?: string;
  timestamp?: string;
  task_id?: string;
  [key: string]: unknown;
};

export type Memory = {
  id: string;
  key: string;
  value: string;
  scope: string;
  workspace_id: string | null;
  source: string;
  created_at: string;
  updated_at: string;
  expires_at: string | null;
};

export type Workspace = {
  id: string;
  name: string;
  tagline: string;
  focus: string[];
  available_now: string[];
  not_yet_available: string[];
};

export type WorkspaceProgress = {
  id: string;
  workspace_id: string;
  title: string;
  notes: string;
  status: "planned" | "active" | "completed" | "paused";
  target_date: string | null;
  created_at: string;
  updated_at: string;
};

export type FileEntry = {
  path?: string;
  name?: string;
  size?: number;
  modified_at?: string;
  [key: string]: unknown;
};

export type DuplicateGroup = {
  files?: FileEntry[];
  paths?: string[];
  hash?: string;
  size?: number;
  [key: string]: unknown;
};

export type FileScanResult = {
  path?: string;
  root_name?: "workspace" | "downloads";
  scanned_at?: string;
  files?: FileEntry[];
  duplicates?: DuplicateGroup[];
  total_files?: number;
  duplicate_count?: number;
  [key: string]: unknown;
};

export type OrganizationMove = {
  from?: string;
  to?: string;
  reason?: string;
  [key: string]: unknown;
};

export type OrganizationPreview = {
  path?: string;
  root_name?: "workspace" | "downloads";
  moves?: OrganizationMove[];
  proposed_moves?: OrganizationMove[];
  [key: string]: unknown;
};

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function api<T>(path: string, token: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${validatedApiBase(API_BASE)}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      ...init.headers,
    },
  });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body: unknown = await response.json();
      if (typeof body === "object" && body !== null) {
        const record = body as Record<string, unknown>;
        if (typeof record.detail === "string") message = record.detail;
        else if (typeof record.message === "string") message = record.message;
      }
    } catch {
      // Preserve the status message if the server did not return JSON.
    }
    throw new ApiError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  const text = await response.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

export const jarvisApi = {
  status: (token: string) => api<SystemStatus>("/api/v1/system/status", token),
  ollama: (token: string) => api<OllamaStatus>("/api/v1/ollama/status", token),
  tasks: (token: string) => api<Task[]>("/api/v1/tasks?limit=20", token),
  reminders: (token: string) => api<Reminder[]>("/api/v1/reminders", token),
  acknowledgeReminder: (token: string, id: string) => api<Reminder>(`/api/v1/reminders/${encodeURIComponent(id)}/acknowledge`, token, { method: "POST" }),
  createTask: (token: string, request: string, workspaceId?: string) =>
    api<Task>("/api/v1/tasks", token, { method: "POST", body: JSON.stringify({ request, ...(workspaceId ? { workspace_id: workspaceId } : {}) }) }),
  resumePlanning: (token: string, id: string) =>
    api<Task>(`/api/v1/tasks/${encodeURIComponent(id)}/resume-planning`, token, { method: "POST" }),
  approvals: (token: string) => api<Approval[]>("/api/v1/approvals", token),
  approve: (token: string, id: string) => api(`/api/v1/actions/${encodeURIComponent(id)}/approve`, token, { method: "POST" }),
  reject: (token: string, id: string) => api(`/api/v1/actions/${encodeURIComponent(id)}/reject`, token, { method: "POST" }),
  run: (token: string, id: string) => api(`/api/v1/actions/${encodeURIComponent(id)}/run`, token, { method: "POST" }),
  execute: (token: string, id: string) => api(`/api/v1/actions/${encodeURIComponent(id)}/execute`, token, { method: "POST" }),
  activity: (token: string) => api<ActivityItem[]>("/api/v1/activity?limit=50", token),
  memories: (token: string, workspaceId?: string) => api<Memory[]>(`/api/v1/memories${workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : ""}`, token),
  createMemory: (token: string, key: string, value: string, scope?: string, workspaceId?: string) =>
    api<Memory>("/api/v1/memories", token, { method: "POST", body: JSON.stringify({ key, value, ...(scope ? { scope } : {}), ...(workspaceId ? { workspace_id: workspaceId } : {}) }) }),
  updateMemory: (token: string, id: string, item: Partial<Pick<Memory, "key" | "value" | "scope" | "workspace_id">>) =>
    api<Memory>(`/api/v1/memories/${encodeURIComponent(id)}`, token, { method: "PATCH", body: JSON.stringify(item) }),
  deleteMemory: (token: string, id: string) => api<void>(`/api/v1/memories/${encodeURIComponent(id)}`, token, { method: "DELETE" }),
  workspaces: (token: string) => api<Workspace[]>("/api/v1/workspaces", token),
  workspaceProgress: (token: string, workspaceId: string) => api<WorkspaceProgress[]>(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}/progress`, token),
  createWorkspaceProgress: (token: string, workspaceId: string, item: { title: string; notes: string; status: WorkspaceProgress["status"]; target_date?: string | null }) =>
    api<WorkspaceProgress>(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}/progress`, token, { method: "POST", body: JSON.stringify(item) }),
  updateWorkspaceProgress: (token: string, workspaceId: string, id: string, item: Partial<Pick<WorkspaceProgress, "title" | "notes" | "status" | "target_date">>) =>
    api<WorkspaceProgress>(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}/progress/${encodeURIComponent(id)}`, token, { method: "PATCH", body: JSON.stringify(item) }),
  deleteWorkspaceProgress: (token: string, workspaceId: string, id: string) =>
    api<void>(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}/progress/${encodeURIComponent(id)}`, token, { method: "DELETE" }),
  settings: (token: string) => api<JsonValue>("/api/v1/settings", token),
  integrations: (token: string) => api<JsonValue>("/api/v1/integrations", token),
  scanFiles: (token: string, path: string, root: "workspace" | "downloads" = "workspace") =>
    api<FileScanResult>("/api/v1/files/scan", token, { method: "POST", body: JSON.stringify({ path, root }) }),
  organizePreview: (token: string, path: string, root: "workspace" | "downloads" = "workspace") =>
    api<OrganizationPreview>("/api/v1/files/organize-preview", token, { method: "POST", body: JSON.stringify({ path, root }) }),
};
