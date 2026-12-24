import { useCallback, useEffect, useMemo, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { ApiError, jarvisApi } from "./api";
import type {
  Action, ActivityItem, Approval, DuplicateGroup, FileEntry, FileScanResult, JsonValue,
  Memory, OllamaModel, OllamaStatus, OrganizationMove, OrganizationPreview, Reminder, SystemStatus, Task,
} from "./api";
import WorkspacesPage from "./WorkspacesPage";

type View = "overview" | "workspaces" | "tasks" | "approvals" | "reminders" | "files" | "memory" | "settings";
type Operation = "approve" | "reject" | "execute";

const viewLabels: Record<View, string> = {
  overview: "Overview", workspaces: "Workspaces", tasks: "Tasks", approvals: "Approvals", reminders: "Reminders", files: "Files", memory: "Memory", settings: "Settings",
};
const viewIcons: Record<View, string> = {
  overview: "grid", workspaces: "grid", tasks: "tasks", approvals: "shield", reminders: "activity", files: "folder", memory: "memory", settings: "settings",
};

const workspaceNames: Record<string, string> = {
  developer: "Developer",
  placement_trainer: "Placement Trainer",
  higher_studies: "Higher Studies",
  hackathon_builder: "Hackathon Builder",
};

function Icon({ name, size = 18 }: { name: string; size?: number }) {
  const common = { width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.7, strokeLinecap: "round" as const, strokeLinejoin: "round" as const, "aria-hidden": true as const };
  const paths: Record<string, ReactNode> = {
    grid: <><rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/></>,
    tasks: <><path d="M8 6h12M8 12h12M8 18h12"/><path d="m3.5 6 .8.8L5.8 5M3.5 12l.8.8 1.5-1.6M3.5 18l.8.8 1.5-1.6"/></>,
    shield: <><path d="M12 3 20 6v5c0 5-3.5 8.2-8 10-4.5-1.8-8-5-8-10V6l8-3Z"/><path d="m9 12 2 2 4-4"/></>,
    folder: <><path d="M3.5 7.5h6l2 2h9v9a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-11Z"/><path d="M3.5 9.5v-3a2 2 0 0 1 2-2h4l2 2h6"/></>,
    memory: <><rect x="5" y="5" width="14" height="14" rx="3"/><path d="M9 9h6v6H9zM9 2.5v2M15 2.5v2M9 19v2.5M15 19v2.5M2.5 9h2M2.5 15h2M19 9h2.5M19 15h2.5"/></>,
    settings: <><circle cx="12" cy="12" r="3"/><path d="m19.4 15 .1.1 1.2 1-1.2 2-1.5-.6a8 8 0 0 1-1.7 1l-.3 1.6h-2.4l-.3-1.6a8 8 0 0 1-1.8-1l-1.5.6-1.2-2 1.2-1a7.5 7.5 0 0 1 0-2l-1.2-1 1.2-2 1.5.6a8 8 0 0 1 1.8-1l.3-1.6h2.4l.3 1.6a8 8 0 0 1 1.7 1l1.5-.6 1.2 2-1.2 1a7.5 7.5 0 0 1 0 2Z" transform="translate(-1 -1) scale(.96)"/></>,
    activity: <><path d="M3 12h4l2.2-6 4 12 2.2-6H21"/></>,
    plus: <><path d="M12 5v14M5 12h14"/></>,
    refresh: <><path d="M20 7v5h-5M4 17v-5h5"/><path d="M6.2 9A6.5 6.5 0 0 1 17 6l3 6M4 12l3 6a6.5 6.5 0 0 0 10.8-3"/></>,
    arrow: <><path d="M5 12h14M13 6l6 6-6 6"/></>,
    check: <path d="m5 12 4 4L19 6"/>,
    lock: <><rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 1 1 8 0v3M12 14v3"/></>,
  };
  return <svg {...common}>{paths[name] ?? paths.grid}</svg>;
}

function text(value: unknown, fallback = "—"): string {
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return fallback;
}
function pretty(value: unknown): string {
  if (value === undefined) return "{}";
  try { return JSON.stringify(value, null, 2) ?? String(value); } catch { return String(value); }
}
function statusKey(value: string): string { return value.toLowerCase().replaceAll(" ", "_"); }
function isActiveStatus(status: string): boolean {
  return ["planning", "planned", "planning_failed", "planning_interrupted", "queued", "running", "in_progress", "processing", "pending", "pending_approval", "approved", "awaiting_approval", "needs_review", "needs_input", "retry_wait"].includes(statusKey(status));
}
function isDoneStatus(status: string): boolean {
  return ["completed", "succeeded", "failed", "cancelled", "rejected", "expired", "blocked"].includes(statusKey(status));
}
function isCompletedTask(task: Task): boolean { return statusKey(task.status) === "completed"; }
function dateLabel(value?: string) {
  if (!value) return "Time unavailable";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}
function bytesLabel(value?: number) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  if (value < 1024) return `${value} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let size = value / 1024; let unit = 0;
  while (size >= 1024 && unit < units.length - 1) { size /= 1024; unit += 1; }
  return `${size.toFixed(size < 10 ? 1 : 0)} ${units[unit]}`;
}
function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function displayStatus(value: unknown): { label: string; tone: "good" | "warn" | "bad" | "neutral" } {
  if (typeof value === "boolean") return value ? { label: "Available", tone: "good" } : { label: "Unavailable", tone: "bad" };
  const label = text(value, "Unknown");
  const normalized = statusKey(label);
  if (["connected", "available", "ready", "healthy", "online", "ok", "true"].includes(normalized)) return { label, tone: "good" };
  if (["degraded", "starting", "warning", "unknown", "not_configured"].includes(normalized)) return { label, tone: "warn" };
  if (["offline", "disconnected", "unavailable", "error", "false", "failed"].includes(normalized)) return { label, tone: "bad" };
  return { label, tone: "neutral" };
}
function Badge({ value, className = "" }: { value: string; className?: string }) {
  return <span className={`badge badge-${statusKey(value)} ${className}`}>{value.replaceAll("_", " ")}</span>;
}
function MetricCard({ label, value, note, icon, tone = "cyan" }: { label: string; value: string; note: string; icon: string; tone?: string }) {
  return <div className="panel metric-card">
    <div className="metric-top"><span className={`metric-icon ${tone}`}><Icon name={icon} size={17}/></span><span className="metric-label">{label}</span><span className="metric-indicator"/></div>
    <strong>{value}</strong><small>{note}</small>
  </div>;
}
function SectionTitle({ eyebrow, title, action }: { eyebrow?: string; title: string; action?: ReactNode }) {
  return <div className="section-title"><div>{eyebrow && <p className="eyebrow">{eyebrow}</p>}<h2>{title}</h2></div>{action}</div>;
}
function EmptyState({ title, detail }: { title: string; detail: string }) {
  return <div className="empty-state"><span className="empty-orb"><Icon name="activity" size={20}/></span><strong>{title}</strong><p>{detail}</p></div>;
}

function ActionCard({ action, busy, onOperation, compact = false }: {
  action: Action; busy: string | null; onOperation: (action: Action, operation: Operation) => void; compact?: boolean;
}) {
  const current = statusKey(action.status);
  const needsApproval = current === "pending_approval" || (action.approval?.status === "pending" && current !== "approved");
  const approvedAction = current === "approved" || action.approval?.status === "approved";
  return <div className={`action-card ${compact ? "compact" : ""}`}>
    <div className="action-head"><div className="action-name"><span className="step-number">{action.ordinal === undefined ? "•" : action.ordinal + 1}</span><span className="action-symbol"><Icon name="lock" size={14}/></span><span>{action.kind}</span></div><Badge value={action.status}/></div>
    <p className="action-description">{action.description}</p>
    {action.rationale && <p className="action-rationale"><strong>Why this tool:</strong> {action.rationale}</p>}
    <div className="step-meta"><span>Attempt {action.attempt_count ?? 0}{action.max_attempts ? ` / ${action.max_attempts}` : ""}</span></div>
    {action.checkpoint !== null && action.checkpoint !== undefined && <details className="exact-details"><summary>Checkpoint</summary><pre>{pretty(action.checkpoint)}</pre></details>}
    {action.verification !== null && action.verification !== undefined && <details className="exact-details" open={isDoneStatus(action.status)}><summary>Verification</summary><pre>{pretty(action.verification)}</pre></details>}
    <details className="exact-details" open={needsApproval}><summary>Exact action arguments</summary><pre>{pretty(action.args)}</pre></details>
    {action.result !== null && action.result !== undefined && <div className="action-outcome"><strong>Result / error</strong><pre>{pretty(action.result)}</pre></div>}
    {action.approval?.status === "pending" && action.approval.expires_at && <div className="approval-expiry">Request expires {dateLabel(action.approval.expires_at)}</div>}
    <div className="action-controls">
      {needsApproval && <>
        <button className="button-primary small" disabled={busy === action.id} onClick={() => onOperation(action, "approve")}><Icon name="check" size={14}/>Approve</button>
        <button className="button-secondary small danger-button" disabled={busy === action.id} onClick={() => onOperation(action, "reject")}>Reject</button>
      </>}
      {approvedAction && <button className="button-primary small" disabled={busy === action.id} onClick={() => onOperation(action, "execute")}><Icon name="arrow" size={14}/>Execute approved action</button>}
      {busy === action.id && <span className="button-working">Updating…</span>}
    </div>
  </div>;
}

function TaskThread({ task, busy, onOperation, onResumePlanning }: { task: Task; busy: string | null; onOperation: (action: Action, operation: Operation) => void; onResumePlanning: (task: Task) => void }) {
  return <article className="panel thread-card">
    <div className="thread-meta"><span className="avatar jarvis-avatar">J</span><div><strong>JARVIS</strong><time>{dateLabel(task.created_at)}</time></div><Badge value={task.status}/></div>
    <div className="thread-bubble user-bubble"><span className="bubble-label">YOUR REQUEST</span><p>{task.request}</p></div>
    <div className="thread-bubble assistant-bubble"><span className="bubble-label">PLAN SUMMARY</span><p>{task.summary || "Task received. Review the actions below."}</p></div>
    {task.clarification && <div className="clarification-note"><strong>Clarification needed</strong><p>{task.clarification}</p></div>}
    {["planning_failed", "planning_interrupted"].includes(statusKey(task.status)) && <button className="button-secondary small" disabled={busy === `resume-${task.id}`} onClick={() => onResumePlanning(task)}>{busy === `resume-${task.id}` ? "Resuming…" : "Resume planning"}</button>}
    {task.actions.length > 0 ? <div className="action-list">{[...task.actions].sort((a,b) => (a.ordinal ?? 0) - (b.ordinal ?? 0)).map((action, index) => <ActionCard key={action.id} action={{...action, ordinal: action.ordinal ?? index + 1}} busy={busy} onOperation={onOperation} compact/> )}</div> : <p className="no-actions">No actions are attached to this task.</p>}
  </article>;
}

function ActivityFeed({ items, compact = false }: { items: ActivityItem[]; compact?: boolean }) {
  const list = compact ? items.slice(0, 5) : items;
  if (!list.length) return <EmptyState title="No recent activity" detail="New task and system events will appear here."/>;
  return <div className="activity-list">{list.map((item, index) => {
    const heading = item.title || item.message || item.description || item.type || "Activity";
    const status = item.status;
    return <div className="activity-row" key={item.id ?? `${heading}-${index}`}>
      <span className={`activity-mark ${status ? statusKey(status) : ""}`}><Icon name={status && ["succeeded", "completed", "approved"].includes(statusKey(status)) ? "check" : "activity"} size={14}/></span>
      <div className="activity-copy"><strong>{heading}</strong>{item.description && item.title && <p>{item.description}</p>}<small>{item.type && <span>{item.type.replaceAll("_", " ")} · </span>}{dateLabel(item.created_at || item.timestamp)}</small></div>
      {status && <Badge value={status}/>}</div>;
  })}</div>;
}

function DataCards({ value, emptyText }: { value: JsonValue | null; emptyText: string }) {
  if (value === null || value === undefined) return <EmptyState title="No data returned" detail={emptyText}/>;
  const entries: [string, JsonValue][] = Array.isArray(value)
    ? value.map((item, i) => [`Item ${i + 1}`, item])
    : isRecord(value) ? Object.entries(value).map(([key, item]) => [key, item as JsonValue]) : [["Value", value]];
  if (!entries.length) return <EmptyState title="Nothing configured" detail={emptyText}/>;
  return <div className="data-grid">{entries.map(([key, item]) => <div className="panel data-card" key={key}>
    <div className="data-card-head"><span className="data-dot"/><h3>{key.replaceAll("_", " ")}</h3>{typeof item === "boolean" && <Badge value={item ? "available" : "unavailable"}/>}</div>
    {typeof item === "object" && item !== null ? <pre>{pretty(item)}</pre> : <p>{String(item)}</p>}
  </div>)}</div>;
}

export default function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem("jarvis-token") ?? "");
  const [tokenInput, setTokenInput] = useState("");
  const [view, setView] = useState<View>("overview");
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [ollama, setOllama] = useState<OllamaStatus | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [remindersLoading, setRemindersLoading] = useState(false);
  const [remindersError, setRemindersError] = useState("");
  const [activity, setActivity] = useState<ActivityItem[]>([]);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [settings, setSettings] = useState<JsonValue | null>(null);
  const [integrations, setIntegrations] = useState<JsonValue | null>(null);
  const [request, setRequest] = useState("");
  const [memoryKey, setMemoryKey] = useState("");
  const [memoryValue, setMemoryValue] = useState("");
  const [memoryScope, setMemoryScope] = useState("user");
  const [memoryWorkspace, setMemoryWorkspace] = useState("");
  const [editingMemoryId, setEditingMemoryId] = useState<string | null>(null);
  const [memoryDraft, setMemoryDraft] = useState({ key: "", value: "", scope: "user", workspace_id: "" });
  const [memoryFilter, setMemoryFilter] = useState("all");
  const [filePath, setFilePath] = useState(".");
  const [fileRoot, setFileRoot] = useState<"workspace" | "downloads">("workspace");
  const [scan, setScan] = useState<FileScanResult | null>(null);
  const [organization, setOrganization] = useState<OrganizationPreview | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [taskFilter, setTaskFilter] = useState<"all" | "active" | "completed">("all");

  const refresh = useCallback(async (activeToken: string, quiet = false) => {
    if (!quiet) setLoading(true);
    setRemindersLoading(!quiet);
    setError("");
    const results = await Promise.allSettled([
      jarvisApi.status(activeToken), jarvisApi.ollama(activeToken), jarvisApi.tasks(activeToken),
      jarvisApi.approvals(activeToken), jarvisApi.activity(activeToken), jarvisApi.memories(activeToken), jarvisApi.reminders(activeToken),
      jarvisApi.settings(activeToken), jarvisApi.integrations(activeToken),
    ]);
    const labels = ["System status", "Ollama status", "Tasks", "Approvals", "Activity", "Memories", "Reminders", "Settings", "Integrations"];
    const failures: string[] = [];
    results.forEach((result, index) => {
      if (result.status === "rejected") {
        const reason: unknown = result.reason;
        failures.push(`${labels[index]}: ${reason instanceof Error ? reason.message : "Request failed"}`);
        if (reason instanceof ApiError && reason.status === 401) {
          sessionStorage.removeItem("jarvis-token"); setToken("");
        }
      }
    });
    const [system, ollamaResult, taskResult, approvalResult, activityResult, memoryResult, reminderResult, settingsResult, integrationResult] = results;
    if (system.status === "fulfilled") setStatus(system.value);
    if (ollamaResult.status === "fulfilled") setOllama(ollamaResult.value);
    if (taskResult.status === "fulfilled") setTasks(taskResult.value);
    if (approvalResult.status === "fulfilled") setApprovals(approvalResult.value);
    if (activityResult.status === "fulfilled") setActivity(activityResult.value);
    if (memoryResult.status === "fulfilled") setMemories(memoryResult.value);
    if (reminderResult.status === "fulfilled") { setReminders(reminderResult.value); setRemindersError(""); }
    else setRemindersError(reminderResult.reason instanceof Error ? reminderResult.reason.message : "Could not load reminders.");
    if (settingsResult.status === "fulfilled") setSettings(settingsResult.value);
    if (integrationResult.status === "fulfilled") setIntegrations(integrationResult.value);
    if (failures.length) setError(failures.join(" · "));
    setRemindersLoading(false);
    if (!quiet) setLoading(false);
  }, []);

  useEffect(() => { if (token) void refresh(token); }, [token, refresh]);

  const hasActiveWork = useMemo(() => tasks.some(task => isActiveStatus(task.status) || (!isDoneStatus(task.status) && task.actions.some(action => isActiveStatus(action.status)))), [tasks]);
  useEffect(() => {
    if (!token || !hasActiveWork) return;
    const timer = window.setInterval(() => { void refresh(token, true); }, 3500);
    return () => window.clearInterval(timer);
  }, [token, hasActiveWork, refresh]);

  function connect(event: FormEvent) {
    event.preventDefault();
    const next = tokenInput.trim();
    if (!next) return;
    sessionStorage.setItem("jarvis-token", next);
    setToken(next); setTokenInput(""); setError("");
  }

  async function submitTask(event: FormEvent) {
    event.preventDefault();
    const prompt = request.trim();
    if (!prompt || !token) return;
    setBusy("new-task"); setError(""); setNotice("");
    try {
      const created = await jarvisApi.createTask(token, prompt);
      setTasks(current => [created, ...current.filter(task => task.id !== created.id)].slice(0, 20));
      setRequest(""); setView("tasks");
      await refresh(token, true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not submit the task.");
    } finally { setBusy(null); }
  }

  async function resumePlanning(task: Task) {
    if (!token) return;
    setBusy(`resume-${task.id}`); setError(""); setNotice("");
    try {
      await jarvisApi.resumePlanning(token, task.id);
      await refresh(token, true);
      setNotice("Planning resumed. JARVIS will continue through the normal permission gates.");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not resume planning."); }
    finally { setBusy(null); }
  }

  async function actionOperation(action: Action, operation: Operation) {
    if (!token) return;
    setBusy(action.id); setError(""); setNotice("");
    try {
      if (operation === "execute" && statusKey(action.status) === "planned") await jarvisApi.run(token, action.id);
      else await jarvisApi[operation](token, action.id);
      await refresh(token, true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The action request failed.");
    } finally { setBusy(null); }
  }

  async function acknowledgeReminder(reminder: Reminder) {
    if (!token) return; setBusy(`reminder-${reminder.id}`); setRemindersError("");
    try { await jarvisApi.acknowledgeReminder(token, reminder.id); setReminders(await jarvisApi.reminders(token)); }
    catch (err) { setRemindersError(err instanceof Error ? err.message : "Could not acknowledge reminder."); }
    finally { setBusy(null); }
  }

  async function saveMemory(event: FormEvent) {
    event.preventDefault();
    if (!token || !memoryKey.trim() || !memoryValue.trim()) return;
    setBusy("memory"); setError(""); setNotice("");
    try {
      await jarvisApi.createMemory(token, memoryKey.trim(), memoryValue.trim(), memoryScope.trim() || undefined, memoryWorkspace || undefined);
      setMemoryKey(""); setMemoryValue("");
      setMemories(await jarvisApi.memories(token));
      setNotice("Memory saved.");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not save memory."); }
    finally { setBusy(null); }
  }

  function beginEditMemory(memory: Memory) {
    setEditingMemoryId(memory.id);
    setMemoryDraft({ key: memory.key, value: memory.value, scope: memory.scope, workspace_id: memory.workspace_id ?? "" });
  }

  async function saveMemoryEdit(event: FormEvent) {
    event.preventDefault();
    if (!token || !editingMemoryId || !memoryDraft.key.trim() || !memoryDraft.value.trim()) return;
    const id = editingMemoryId;
    setBusy(`memory-edit-${id}`); setError(""); setNotice("");
    try {
      const updated = await jarvisApi.updateMemory(token, id, {
        key: memoryDraft.key.trim(), value: memoryDraft.value.trim(), scope: memoryDraft.scope.trim() || "user", workspace_id: memoryDraft.workspace_id || null,
      });
      setMemories(current => current.map(memory => memory.id === updated.id ? updated : memory));
      setEditingMemoryId(null);
      setNotice("Memory updated.");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not update memory."); }
    finally { setBusy(null); }
  }

  async function deleteMemory(memory: Memory) {
    if (!token || !window.confirm(`Delete the saved memory “${memory.key}”? This cannot be undone.`)) return;
    setBusy(`memory-${memory.id}`); setError(""); setNotice("");
    try {
      await jarvisApi.deleteMemory(token, memory.id);
      setMemories(current => current.filter(item => item.id !== memory.id));
      setNotice("Memory deleted.");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not delete memory."); }
    finally { setBusy(null); }
  }

  async function runFileOperation(kind: "scan" | "organize") {
    if (!token) return;
    setBusy(`files-${kind}`); setError(""); setNotice("");
    try {
      if (kind === "scan") setScan(await jarvisApi.scanFiles(token, filePath.trim() || ".", fileRoot));
      else setOrganization(await jarvisApi.organizePreview(token, filePath.trim() || ".", fileRoot));
    } catch (err) { setError(err instanceof Error ? err.message : `Could not ${kind} files.`); }
    finally { setBusy(null); }
  }

  function disconnect() {
    sessionStorage.removeItem("jarvis-token"); setToken(""); setTokenInput(""); setStatus(null); setOllama(null);
    setTasks([]); setApprovals([]); setReminders([]); setActivity([]); setMemories([]); setSettings(null); setIntegrations(null);
  }

  if (!token) return <main className="connect-screen">
    <div className="connect-glow"/>
    <div className="connect-card panel">
      <div className="connect-brand"><div className="brand-mark">J</div><span>JARVIS <small>LOCAL INTELLIGENCE</small></span></div>
      <div className="connect-orb"><span/><span/><span/></div>
      <p className="eyebrow">PRIVATE BY DESIGN</p><h1>Your local AI,<br/><span>within reach.</span></h1>
      <p className="connect-copy">Connect your workspace using the bearer token provided by the local JARVIS service. The token is kept in this browser session only.</p>
      <form onSubmit={connect} className="connect-form"><label htmlFor="token">API bearer token</label><input id="token" type="password" autoComplete="off" value={tokenInput} onChange={event => setTokenInput(event.target.value)} placeholder="Paste your local API token" required/><button className="button-primary connect-submit" type="submit">Connect securely <Icon name="arrow" size={16}/></button></form>
      {error && <div className="notice error-notice">{error}</div>}
      <div className="connect-foot"><Icon name="lock" size={14}/> Token stored in sessionStorage · Never sent outside your local API</div>
    </div>
  </main>;

  const onlineOllama = ollama?.connected ?? ollama?.available ?? ["connected", "available", "ready", "ok"].includes(statusKey(ollama?.status ?? ""));
  const modelList: OllamaModel[] = Array.isArray(ollama?.models) ? ollama.models : [];
  const browserStatus = status?.browser_foundation ?? status?.browser_status ?? status?.browser_available;
  const browserValue = typeof browserStatus === "object" && browserStatus !== null && !Array.isArray(browserStatus)
    ? (browserStatus as Record<string, unknown>).status ?? (browserStatus as Record<string, unknown>).available ?? browserStatus
    : browserStatus;
  const browserTone = displayStatus(browserValue);
  const completedCount = tasks.filter(isCompletedTask).length;
  const filteredTasks = tasks.filter(task => taskFilter === "all" || (taskFilter === "active" ? isActiveStatus(task.status) : isCompletedTask(task)));
  const visibleMemories = memories.filter(memory => memoryFilter === "all" || (memoryFilter === "global" ? !memory.workspace_id : !memory.workspace_id || memory.workspace_id === memoryFilter));
  const taskQueueCount = tasks.filter(task => statusKey(task.status) === "queued").length;
  const taskRunningCount = tasks.filter(task => ["running", "in_progress", "processing"].includes(statusKey(task.status))).length;

  return <div className="app-shell min-h-screen">
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark">J</div><div><b>JARVIS</b><small>Personal AI workspace</small></div></div>
      <div className="workspace-label">WORKSPACE</div>
      <nav className="side-nav" aria-label="Main navigation">
        {(["overview", "workspaces", "tasks", "approvals", "reminders", "files", "memory", "settings"] as View[]).map(item => <button key={item} className={`nav-item ${view === item ? "active" : ""}`} onClick={() => setView(item)}>
          <Icon name={viewIcons[item]}/><span>{viewLabels[item]}</span>
          {item === "approvals" && approvals.length > 0 && <span className="nav-count">{approvals.length}</span>}{item === "reminders" && reminders.filter(r => r.status === "due").length > 0 && <span className="nav-count">{reminders.filter(r => r.status === "due").length}</span>}
        </button>)}
      </nav>
      <div className="sidebar-bottom">
        <div className="local-status"><span className="online-dot"/><div><strong>Local API</strong><small>Session connected</small></div><span className="lock-glyph"><Icon name="lock" size={13}/></span></div>
        <button className="disconnect-button" onClick={disconnect}>Disconnect session <Icon name="arrow" size={13}/></button>
        <div className="sidebar-version">JARVIS · PRIVATE WORKSPACE</div>
      </div>
    </aside>

    <main className="main-content">
      <header className="topbar">
        <div className="breadcrumb"><span>Workspace</span><span className="crumb-slash">/</span><strong>{viewLabels[view]}</strong></div>
        <div className="top-actions"><div className="secure-chip"><span className="online-dot"/>Local &amp; secure</div><button className="refresh-button" onClick={() => void refresh(token)} disabled={loading}><Icon name="refresh" size={15}/>{loading ? "Refreshing" : "Refresh"}</button><div className="user-avatar">J</div></div>
      </header>
      {error && <div className="notice error-notice" role="alert"><strong>Request issue</strong><span>{error}</span><button onClick={() => setError("")} aria-label="Dismiss error">×</button></div>}
      {notice && <div className="notice success-notice" role="status"><Icon name="check" size={15}/>{notice}<button onClick={() => setNotice("")} aria-label="Dismiss message">×</button></div>}

      {view === "overview" && <>
        <div className="page-heading"><div><p className="eyebrow">YOUR LOCAL COMMAND CENTER</p><h1>Good to see you.</h1><p className="page-subtitle">A clear view of your system, assistant, and current work.</p></div><div className="heading-date"><span className="heading-date-dot"/>SYSTEM OVERVIEW</div></div>
        {status ? <div className="metrics-grid">
          <MetricCard label="CPU utilization" value={`${status.cpu_percent.toFixed(0)}%`} note="Current system load" icon="activity" tone="cyan"/>
          <MetricCard label="Memory in use" value={`${status.memory_percent.toFixed(0)}%`} note="System memory" icon="memory" tone="violet"/>
          <MetricCard label="Disk utilization" value={`${status.disk_percent.toFixed(0)}%`} note={`${bytesLabel(status.disk_free_bytes)} available`} icon="folder" tone="teal"/>
          <MetricCard label="Processes" value={String(status.process_count)} note={status.platform || "Local system"} icon="grid" tone="blue"/>
        </div> : <div className="panel loading-card">System metrics are unavailable until the API responds.</div>}

        <div className="service-grid">
          <section className="panel service-card ollama-card">
            <div className="service-heading"><span className="service-icon ollama-icon"><span>O</span></span><div><p className="eyebrow">LOCAL INFERENCE</p><h2>Ollama</h2></div><span className={`state-pill ${onlineOllama ? "is-good" : ollama ? "is-bad" : "is-unknown"}`}><i/>{onlineOllama ? "Connected" : ollama ? "Unavailable" : "Checking"}</span></div>
            <p className="service-detail">{text(ollama?.url ?? ollama?.base_url, "Local model runtime status")}</p>
            {ollama && <div className="model-availability"><span>CONFIGURED MODEL</span><strong>{text(ollama.model, "Not configured")}</strong><em className={ollama.model_available ? "model-ready" : "model-missing"}>{ollama.model_available ? "Available" : "Not installed"}</em></div>}
            <div className="model-row"><span>AVAILABLE MODELS</span>{modelList.length > 0 ? <div className="model-chips">{modelList.slice(0, 4).map((model, index) => {
              const name = typeof model === "string" ? model : model.name ?? model.model ?? `Model ${index + 1}`;
              return <span className="model-chip" key={`${name}-${index}`}>{name}</span>;
            })}{modelList.length > 4 && <span className="model-chip extra-models">+{modelList.length - 4}</span>}</div> : <span className="muted-small">{ollama ? "No models reported" : "Waiting for status"}</span>}</div>
            {ollama?.error && <p className="service-error">{ollama.error}</p>}
          </section>
          <section className="panel service-card browser-card">
            <div className="service-heading"><span className="service-icon browser-icon"><Icon name="grid" size={18}/></span><div><p className="eyebrow">BROWSER FOUNDATION</p><h2>Browser runtime</h2></div><span className={`state-pill ${browserTone.tone === "good" ? "is-good" : browserTone.tone === "bad" ? "is-bad" : "is-unknown"}`}><i/>{browserStatus === undefined ? "Not reported" : browserTone.label}</span></div>
            <p className="service-detail">{browserStatus === undefined ? "Browser foundation status has not been returned by the system endpoint." : typeof browserValue === "string" ? browserValue : "Status supplied by the local system service."}</p>
            <div className="foundation-note"><span className="note-dot"/>Public-page reading is disabled until browser connections can be pinned to validated public IPs and tested. Installing Chromium does not enable it.</div>
          </section>
        </div>

        <section className="panel composer-panel">
          <div className="composer-intro"><div className="composer-spark"><Icon name="plus" size={17}/></div><div><p className="eyebrow">TASK COMPOSER</p><h2>What can I help with?</h2><p>Describe a task. JARVIS will prepare a plan for your review.</p></div></div>
          <form className="task-composer" onSubmit={submitTask}><textarea aria-label="Task request" value={request} onChange={event => setRequest(event.target.value)} maxLength={4000} placeholder="Ask JARVIS to inspect, organize, or help with something…"/><div className="composer-bottom"><span><Icon name="lock" size={13}/> Actions are reviewed before execution</span><button className="button-primary" disabled={busy === "new-task" || !request.trim()}>{busy === "new-task" ? "Submitting…" : <>Create task <Icon name="arrow" size={15}/></>}</button></div></form>
        </section>

        <div className="overview-lower">
          <section className="overview-tasks"><SectionTitle eyebrow="WORK QUEUE" title="Recent tasks" action={<button className="text-link" onClick={() => setView("tasks")}>View all <Icon name="arrow" size={14}/></button>}/>
            <div className="queue-strip"><div><strong>{taskQueueCount}</strong><span>Queued</span></div><div><strong>{taskRunningCount}</strong><span>Running</span></div><div><strong>{completedCount}</strong><span>Completed</span></div><div><strong>{approvals.length}</strong><span>Needs approval</span></div></div>
            {tasks.length ? <div className="recent-task-list">{tasks.slice(0, 3).map(task => <button className="recent-task-row" key={task.id} onClick={() => setView("tasks")}><span className="recent-task-icon"><Icon name="tasks" size={16}/></span><span className="recent-task-text"><strong>{task.summary || task.request}</strong><small>{dateLabel(task.created_at)}</small></span><Badge value={task.status}/><Icon name="arrow" size={15}/></button>)}</div> : <div className="compact-empty">Your submitted tasks will appear here.</div>}
          </section>
          <section className="overview-activity panel"><SectionTitle eyebrow="LIVE FEED" title="Recent activity" action={<button className="icon-only" onClick={() => void refresh(token, true)} aria-label="Refresh activity"><Icon name="refresh" size={15}/></button>}/><ActivityFeed items={activity} compact/></section>
        </div>
        <footer className="page-footer"><span>JARVIS local workspace</span><span>System metrics · Local model · Explicit permissions</span></footer>
      </>}

      {view === "tasks" && <>
        <div className="page-heading compact-heading"><div><p className="eyebrow">TASK HISTORY</p><h1>Tasks &amp; conversations</h1><p className="page-subtitle">Your requests, plans, and action status in one place.</p></div><button className="button-secondary" onClick={() => setView("overview")}><Icon name="plus" size={15}/> New task</button></div>
        <div className="queue-strip full-queue"><div><strong>{taskQueueCount}</strong><span>Queued</span></div><div><strong>{taskRunningCount}</strong><span>Running</span></div><div><strong>{completedCount}</strong><span>Completed</span></div><div><strong>{approvals.length}</strong><span>Pending approvals</span></div></div>
        <div className="filter-row" role="group" aria-label="Filter tasks">{(["all", "active", "completed"] as const).map(filter => <button key={filter} className={taskFilter === filter ? "filter-button selected" : "filter-button"} onClick={() => setTaskFilter(filter)}>{filter === "all" ? "All tasks" : filter === "active" ? "Active & waiting" : "Completed"}</button>)}<span>{filteredTasks.length} shown</span></div>
        {filteredTasks.length ? <div className="thread-list">{filteredTasks.map(task => <TaskThread key={task.id} task={task} busy={busy} onOperation={(action, operation) => void actionOperation(action, operation)} onResumePlanning={resumePlanning}/>)}</div> : <div className="panel"><EmptyState title="No tasks in this view" detail="Submit a task from the overview and it will show up here."/></div>}
      </>}

      {view === "workspaces" && <WorkspacesPage token={token} onTaskCreated={created => {
        setTasks(current => [created, ...current.filter(task => task.id !== created.id)].slice(0, 20));
        setView("tasks");
        void refresh(token, true);
      }}/>}

      {view === "reminders" && <><div className="page-heading compact-heading"><div><p className="eyebrow">LOCAL REMINDERS</p><h1>Reminders</h1><p className="page-subtitle">Due notices and upcoming reminders stored locally. Create reminders through a task and its approval flow.</p></div><span className="read-only-chip">Local only</span></div>{remindersError && <div className="notice error-notice" role="alert">{remindersError}</div>}{remindersLoading && !reminders.length ? <div className="panel loading-card">Loading reminders…</div> : reminders.length ? <div className="reminder-list">{[...reminders].sort((a,b) => new Date(a.due_at).getTime()-new Date(b.due_at).getTime()).map(reminder => { const due = reminder.status === "due"; const overdue = due && new Date(reminder.due_at).getTime() < Date.now(); return <article className={`panel reminder-card ${due ? "reminder-due" : ""}`} key={reminder.id}><div><span className="eyebrow">{due ? overdue ? "OVERDUE" : "DUE NOW" : statusKey(reminder.status) === "acknowledged" ? "ACKNOWLEDGED" : "UPCOMING"}</span><h2>{reminder.title}</h2><p>{dateLabel(reminder.due_at)}</p></div><Badge value={reminder.status}/>{due && <button className="button-primary small" disabled={busy === `reminder-${reminder.id}`} onClick={() => void acknowledgeReminder(reminder)}>{busy === `reminder-${reminder.id}` ? "Saving…" : "Acknowledge"}</button>}</article>; })}</div> : <div className="panel"><EmptyState title="No reminders yet" detail="Ask JARVIS to create a reminder in a task; it will follow the usual plan and approval process."/></div>}</>}

      {view === "approvals" && <>
        <div className="page-heading compact-heading"><div><p className="eyebrow">PERMISSION GATE</p><h1>Review permissions</h1><p className="page-subtitle">Inspect every proposed action before deciding what JARVIS may do.</p></div><div className="pending-count"><strong>{approvals.length}</strong><span>pending</span></div></div>
        <div className="permission-note"><span className="permission-note-icon"><Icon name="shield" size={18}/></span><p><strong>Approval is not execution.</strong> Approving records your permission. Local writes and public-page network reads remain idle until you separately choose <b>Execute approved action</b>.</p></div>
        {approvals.length ? <div className="approval-list">{approvals.map(approval => <section className="panel approval-card" key={approval.id}>
          <div className="approval-card-heading"><div><span className="approval-kicker">TASK {approval.task_id}</span><h2>{approval.kind}</h2></div><Badge value={approval.status}/></div>
          <ActionCard action={approval} busy={busy} onOperation={(action, operation) => void actionOperation(action, operation)}/>
        </section>)}</div> : <div className="panel"><EmptyState title="No pending permissions" detail="When a task proposes an action that needs approval, its exact description and arguments will appear here."/></div>}
      </>}

      {view === "files" && <>
        <div className="page-heading compact-heading"><div><p className="eyebrow">WORKSPACE DISCOVERY</p><h1>File tools</h1><p className="page-subtitle">Inspect files and review possible organization without changing anything.</p></div><span className="read-only-chip"><Icon name="lock" size={14}/> Read-only previews</span></div>
        <section className="panel file-control-panel"><div className="file-control-copy"><span className="file-big-icon"><Icon name="folder" size={22}/></span><div><h2>Choose an allowed file root</h2><p>Only the configured JARVIS workspace or Downloads folder is available; previews never modify files.</p></div></div><div className="file-controls"><label htmlFor="file-root">Root</label><select id="file-root" className="file-root-select" value={fileRoot} onChange={event => setFileRoot(event.target.value as "workspace" | "downloads")}><option value="workspace">Workspace</option><option value="downloads">Downloads</option></select><label htmlFor="file-path">Path</label><input id="file-path" value={filePath} onChange={event => setFilePath(event.target.value)} placeholder="."/><button className="button-secondary" disabled={busy === "files-scan"} onClick={() => void runFileOperation("scan")}><Icon name="refresh" size={14}/>{busy === "files-scan" ? "Scanning…" : "Discover files"}</button><button className="button-primary" disabled={busy === "files-organize"} onClick={() => void runFileOperation("organize")}><Icon name="activity" size={14}/>{busy === "files-organize" ? "Preparing…" : "Preview organization"}</button></div></section>
        <div className="file-results-grid">
          <section className="panel file-result-card"><SectionTitle eyebrow="DISCOVERY SCAN" title="Files & duplicates" action={scan && <span className="result-time">{dateLabel(scan.scanned_at)}</span>}/>
            {scan ? <>
              <div className="scan-summary"><div><strong>{scan.total_files ?? scan.files?.length ?? "—"}</strong><span>Files found</span></div><div><strong>{scan.duplicate_count ?? scan.duplicates?.length ?? "—"}</strong><span>Duplicate groups</span></div><small>Root: <code>{scan.root_name || fileRoot}</code> · Path: <code>{scan.path || filePath}</code></small></div>
              {scan.duplicates?.length ? <><h3 className="subsection-title">Duplicate groups</h3><div className="duplicate-list">{scan.duplicates.map((group: DuplicateGroup, index: number) => <DuplicateRow key={group.hash ?? `duplicate-${index}`} group={group} index={index}/>)}</div></> : <div className="inline-empty">No duplicate groups were reported by this scan.</div>}
              {scan.files?.length ? <><h3 className="subsection-title">Discovered files <span>{scan.files.length}</span></h3><div className="file-table">{scan.files.slice(0, 30).map((file: FileEntry, index: number) => <div className="file-row" key={file.path ?? file.name ?? index}><span className="file-row-icon"><Icon name="folder" size={14}/></span><span className="file-row-name">{file.path ?? file.name ?? `File ${index + 1}`}</span><small>{bytesLabel(file.size)}</small></div>)}</div>{scan.files.length > 30 && <p className="muted-small">Showing first 30 files.</p>}</> : null}
            </> : <EmptyState title="No scan yet" detail="Choose a path and run a discovery scan to review file and duplicate findings."/>}
          </section>
          <section className="panel file-result-card organization-card"><SectionTitle eyebrow="ORGANIZATION PREVIEW" title="Proposed moves"/>
            <div className="preview-banner"><Icon name="lock" size={14}/><span>Preview only — no files are moved or changed.</span></div>
            {organization ? <>
              <div className="preview-path">Root <code>{organization.root_name || fileRoot}</code> · Path <code>{organization.path || filePath}</code></div>
              {(organization.proposed_moves ?? organization.moves ?? []).length ? <div className="move-list">{(organization.proposed_moves ?? organization.moves ?? []).map((move: OrganizationMove, index: number) => <div className="move-row" key={`${move.from}-${index}`}><span className="move-from">{move.from ?? "Source path"}</span><span className="move-arrow"><Icon name="arrow" size={14}/></span><span className="move-to">{move.to ?? "Destination path"}</span>{move.reason && <small>{move.reason}</small>}</div>)}</div> : <div className="inline-empty">The API returned no proposed moves.</div>}
            </> : <EmptyState title="No preview generated" detail="Review a proposal first. This tool does not apply changes."/>}
          </section>
        </div>
      </>}

      {view === "memory" && <>
        <div className="page-heading compact-heading"><div><p className="eyebrow">EXPLICIT MEMORY</p><h1>Memory</h1><p className="page-subtitle">Information you choose to keep available to your local assistant.</p></div><span className="read-only-chip"><Icon name="lock" size={14}/> User-controlled</span></div>
        <div className="memory-layout">
          <section className="panel memory-form"><div className="form-icon"><Icon name="plus" size={18}/></div><h2>Add a memory</h2><p>Only items submitted here are saved. Workspace memories are sent only with matching workspace tasks; global memories can be used everywhere.</p><form className="stack" onSubmit={saveMemory}><label htmlFor="memory-key">Memory key</label><input id="memory-key" value={memoryKey} onChange={event => setMemoryKey(event.target.value)} placeholder="e.g. preferred_editor" maxLength={120} required/><label htmlFor="memory-value">Value</label><textarea id="memory-value" value={memoryValue} onChange={event => setMemoryValue(event.target.value)} placeholder="e.g. VS Code" maxLength={4000} required/><label htmlFor="memory-scope">Label</label><input id="memory-scope" value={memoryScope} onChange={event => setMemoryScope(event.target.value)} maxLength={60}/><label htmlFor="memory-workspace">Memory area</label><select id="memory-workspace" value={memoryWorkspace} onChange={event => setMemoryWorkspace(event.target.value)}><option value="">Global — available to any workspace</option>{Object.entries(workspaceNames).map(([id, name]) => <option key={id} value={id}>{name} only</option>)}</select><button className="button-primary" disabled={busy === "memory"}>{busy === "memory" ? "Saving…" : <>Save memory <Icon name="arrow" size={15}/></>}</button></form></section>
          <section className="memory-list"><SectionTitle eyebrow="SAVED LOCALLY" title="Your memories" action={<span className="item-count">{visibleMemories.length} items</span>}/>
            <label className="memory-filter-label" htmlFor="memory-filter">Show <select id="memory-filter" value={memoryFilter} onChange={event => setMemoryFilter(event.target.value)}><option value="all">All memories</option><option value="global">Global only</option>{Object.entries(workspaceNames).map(([id, name]) => <option key={id} value={id}>{name} + global</option>)}</select></label>
            {visibleMemories.length ? visibleMemories.map(memory => <article className="panel memory-item" key={memory.id}><div className="memory-item-head"><span className="memory-key-mark"><Icon name="memory" size={15}/></span><span className="memory-scope">{memory.workspace_id ? workspaceNames[memory.workspace_id] ?? memory.workspace_id : "Global"}</span><span className="memory-scope">{memory.scope}</span>{editingMemoryId !== memory.id && <button className="button-secondary small" disabled={busy === `memory-edit-${memory.id}`} onClick={() => beginEditMemory(memory)}>Edit</button>}<button className="button-secondary small danger-button memory-delete" disabled={busy === `memory-${memory.id}`} onClick={() => void deleteMemory(memory)}>{busy === `memory-${memory.id}` ? "Deleting…" : "Delete"}</button></div>{editingMemoryId === memory.id ? <form className="stack memory-edit-form" onSubmit={saveMemoryEdit}><label htmlFor={`memory-edit-key-${memory.id}`}>Memory key</label><input id={`memory-edit-key-${memory.id}`} value={memoryDraft.key} onChange={event => setMemoryDraft(current => ({ ...current, key: event.target.value }))} maxLength={120} required/><label htmlFor={`memory-edit-value-${memory.id}`}>Value</label><textarea id={`memory-edit-value-${memory.id}`} value={memoryDraft.value} onChange={event => setMemoryDraft(current => ({ ...current, value: event.target.value }))} maxLength={4000} required/><label htmlFor={`memory-edit-scope-${memory.id}`}>Label</label><input id={`memory-edit-scope-${memory.id}`} value={memoryDraft.scope} onChange={event => setMemoryDraft(current => ({ ...current, scope: event.target.value }))} maxLength={60}/><label htmlFor={`memory-edit-workspace-${memory.id}`}>Memory area</label><select id={`memory-edit-workspace-${memory.id}`} value={memoryDraft.workspace_id} onChange={event => setMemoryDraft(current => ({ ...current, workspace_id: event.target.value }))}><option value="">Global — available to any workspace</option>{Object.entries(workspaceNames).map(([id, name]) => <option key={id} value={id}>{name} only</option>)}</select><div className="workspace-progress-actions"><button className="button-primary small" disabled={busy === `memory-edit-${memory.id}`}>{busy === `memory-edit-${memory.id}` ? "Saving…" : "Save changes"}</button><button type="button" className="button-secondary small" onClick={() => setEditingMemoryId(null)}>Cancel</button></div></form> : <><h3>{memory.key}</h3><p>{memory.value}</p><div className="memory-meta"><span>Created {dateLabel(memory.created_at)}</span>{memory.expires_at && <span>Expires {dateLabel(memory.expires_at)}</span>}</div></>}</article>) : <div className="panel"><EmptyState title="Memory is empty" detail="Add a key and value to create a persistent, explicit memory."/></div>}
          </section>
        </div>
      </>}

      {view === "settings" && <>
        <div className="page-heading compact-heading"><div><p className="eyebrow">CONFIGURATION</p><h1>Settings &amp; integrations</h1><p className="page-subtitle">A read-only view of local configuration and connected services.</p></div><span className="read-only-chip"><Icon name="lock" size={14}/> Read only</span></div>
        <div className="settings-section"><SectionTitle eyebrow="LOCAL CONFIGURATION" title="Settings"/><DataCards value={settings} emptyText="The settings endpoint returned no configuration."/></div>
        <div className="settings-section integrations-section"><SectionTitle eyebrow="CONNECTED SERVICES" title="Integrations"/><DataCards value={integrations} emptyText="The integrations endpoint returned no services."/></div>
        <div className="settings-footnote"><Icon name="lock" size={14}/> This screen does not change settings or connect external services.</div>
      </>}
    </main>
  </div>;
}

function DuplicateRow({ group, index }: { group: DuplicateGroup; index: number }) {
  const files = group.files?.map(file => file.path ?? file.name ?? "File") ?? group.paths ?? [];
  return <details className="duplicate-row"><summary><span className="duplicate-index">{String(index + 1).padStart(2, "0")}</span><span>Duplicate set {index + 1}</span><span className="duplicate-file-count">{files.length} items</span></summary><div className="duplicate-paths">{files.map((path, fileIndex) => <code key={`${path}-${fileIndex}`}>{path}</code>)}{group.size !== undefined && <small>Group size {bytesLabel(group.size)}</small>}</div></details>;
}
