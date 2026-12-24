import { useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { jarvisApi } from "./api";
import type { Task, Workspace, WorkspaceProgress } from "./api";

type ProgressDraft = Pick<WorkspaceProgress, "title" | "notes" | "status"> & { target_date: string };

export default function WorkspacesPage({ token, onTaskCreated }: { token: string; onTaskCreated: (task: Task) => void }) {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("developer");
  const [progress, setProgress] = useState<WorkspaceProgress[]>([]);
  const [drafts, setDrafts] = useState<Record<string, ProgressDraft>>({});
  const [title, setTitle] = useState("");
  const [notes, setNotes] = useState("");
  const [targetDate, setTargetDate] = useState("");
  const [taskRequest, setTaskRequest] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let cancelled = false;
    jarvisApi.workspaces(token).then(items => {
      if (!cancelled) {
        setWorkspaces(items);
        if (!items.some(item => item.id === workspaceId) && items[0]) setWorkspaceId(items[0].id);
      }
    }).catch(reason => {
      if (!cancelled) setError(reason instanceof Error ? reason.message : "Could not load workspaces.");
    });
    return () => { cancelled = true; };
  }, [token]);

  useEffect(() => {
    let cancelled = false;
    setError("");
    jarvisApi.workspaceProgress(token, workspaceId).then(items => {
      if (cancelled) return;
      setProgress(items);
      setDrafts(Object.fromEntries(items.map(item => [item.id, {
        title: item.title,
        notes: item.notes,
        status: item.status,
        target_date: item.target_date ?? "",
      }])));
    }).catch(reason => {
      if (!cancelled) setError(reason instanceof Error ? reason.message : "Could not load workspace progress.");
    });
    return () => { cancelled = true; };
  }, [token, workspaceId]);

  const selected = workspaces.find(item => item.id === workspaceId);
  const completed = useMemo(() => progress.filter(item => item.status === "completed").length, [progress]);
  const completion = progress.length ? Math.round((completed / progress.length) * 100) : 0;

  async function addProgress(event: FormEvent) {
    event.preventDefault();
    if (!title.trim()) return;
    setBusy("add-progress"); setError(""); setNotice("");
    try {
      await jarvisApi.createWorkspaceProgress(token, workspaceId, {
        title: title.trim(), notes: notes.trim(), status: "planned", target_date: targetDate || null,
      });
      setTitle(""); setNotes(""); setTargetDate("");
      const items = await jarvisApi.workspaceProgress(token, workspaceId);
      setProgress(items);
      setDrafts(Object.fromEntries(items.map(item => [item.id, { title: item.title, notes: item.notes, status: item.status, target_date: item.target_date ?? "" }])));
      setNotice("Progress item saved locally.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save progress.");
    } finally { setBusy(""); }
  }

  function changeDraft(id: string, field: keyof ProgressDraft, value: string) {
    setDrafts(current => ({ ...current, [id]: { ...current[id], [field]: value } as ProgressDraft }));
  }

  async function saveProgress(item: WorkspaceProgress) {
    const draft = drafts[item.id];
    if (!draft || !draft.title.trim()) return;
    setBusy(`save-${item.id}`); setError(""); setNotice("");
    try {
      const updated = await jarvisApi.updateWorkspaceProgress(token, workspaceId, item.id, {
        title: draft.title.trim(), notes: draft.notes.trim(), status: draft.status, target_date: draft.target_date || null,
      });
      setProgress(current => current.map(entry => entry.id === updated.id ? updated : entry));
      setNotice("Progress item updated.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update progress.");
    } finally { setBusy(""); }
  }

  async function deleteProgress(item: WorkspaceProgress) {
    if (!window.confirm(`Delete “${item.title}” from this workspace? This cannot be undone.`)) return;
    setBusy(`delete-${item.id}`); setError(""); setNotice("");
    try {
      await jarvisApi.deleteWorkspaceProgress(token, workspaceId, item.id);
      setProgress(current => current.filter(entry => entry.id !== item.id));
      setDrafts(current => { const next = { ...current }; delete next[item.id]; return next; });
      setNotice("Progress item deleted.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not delete progress.");
    } finally { setBusy(""); }
  }

  async function submitWorkspaceTask(event: FormEvent) {
    event.preventDefault();
    if (!taskRequest.trim()) return;
    setBusy("create-task"); setError(""); setNotice("");
    try {
      const task = await jarvisApi.createTask(token, taskRequest.trim(), workspaceId);
      setTaskRequest("");
      onTaskCreated(task);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create the task.");
    } finally { setBusy(""); }
  }

  return <>
    <div className="page-heading compact-heading"><div><p className="eyebrow">PERSONAL DEVELOPMENT</p><h1>Workspaces</h1><p className="page-subtitle">Four local tracks for engineering, learning, placements, and prototypes.</p></div><span className="read-only-chip">Local progress</span></div>
    {error && <div className="notice error-notice" role="alert"><strong>Workspace issue</strong><span>{error}</span></div>}
    {notice && <div className="notice success-notice" role="status">{notice}</div>}

    <div className="workspace-grid" role="list" aria-label="Choose a workspace">
      {workspaces.map(item => <button type="button" role="listitem" key={item.id} className={`panel workspace-choice ${workspaceId === item.id ? "selected" : ""}`} onClick={() => setWorkspaceId(item.id)}>
        <span className="eyebrow">PERSONAL WORKSPACE</span><strong>{item.name}</strong><span>{item.tagline}</span>
      </button>)}
    </div>

    {selected && <>
      <section className="panel workspace-summary">
        <div><p className="eyebrow">{selected.name.toUpperCase()}</p><h2>{selected.tagline}</h2><p className="page-subtitle">Selecting this workspace adds its fixed planning guidance and shares only global memories plus memories tagged to this workspace.</p></div>
        <div className="workspace-progress-stat"><strong>{completion}%</strong><span>{completed} of {progress.length} goals complete</span></div>
        <div className="workspace-detail-columns">
          <div><h3>Focus areas</h3><ul>{selected.focus.map(item => <li key={item}>{item}</li>)}</ul></div>
          <div><h3>Available now</h3><ul>{selected.available_now.map(item => <li key={item}>{item}</li>)}</ul></div>
          <div><h3>Not implemented yet</h3><ul>{selected.not_yet_available.map(item => <li key={item}>{item}</li>)}</ul></div>
        </div>
      </section>

      <section className="panel workspace-task-panel">
        <div><p className="eyebrow">LOCAL TASK PLANNING</p><h2>Work on this workspace</h2><p>JARVIS tags the task with <code>{selected.id}</code> and sends only its fixed workspace guidance and matching memories to local Ollama. This does not add integrations or tools.</p></div>
        <form className="workspace-task-form" onSubmit={submitWorkspaceTask}><label htmlFor="workspace-task">Describe what you want to work on</label><textarea id="workspace-task" value={taskRequest} onChange={event => setTaskRequest(event.target.value)} maxLength={4000} placeholder={`Ask for help with ${selected.name.toLowerCase()}…`} required/><button className="button-primary" disabled={busy === "create-task" || !taskRequest.trim()}>{busy === "create-task" ? "Planning…" : "Create workspace task"}</button></form>
      </section>

      <div className="workspace-progress-layout">
        <section className="panel workspace-progress-form"><p className="eyebrow">TRACK YOUR WORK</p><h2>Add a goal or milestone</h2><p>These notes are saved locally. They do not imply automatic grading or integration.</p><form className="stack" onSubmit={addProgress}><label htmlFor="progress-title">Goal or milestone</label><input id="progress-title" value={title} onChange={event => setTitle(event.target.value)} maxLength={160} placeholder="e.g. Finish arrays and hashing practice" required/><label htmlFor="progress-notes">Notes</label><textarea id="progress-notes" value={notes} onChange={event => setNotes(event.target.value)} maxLength={2000} placeholder="Optional next step or evidence of progress"/><label htmlFor="progress-target">Target date (optional)</label><input id="progress-target" type="date" value={targetDate} onChange={event => setTargetDate(event.target.value)}/><button className="button-primary" disabled={busy === "add-progress" || !title.trim()}>{busy === "add-progress" ? "Saving…" : "Add progress item"}</button></form></section>

        <section className="workspace-progress-list"><div className="section-title"><div><p className="eyebrow">LOCAL SQLITE</p><h2>Goals and milestones</h2></div><span className="item-count">{progress.length} items</span></div>
          {progress.length ? progress.map(item => {
            const draft = drafts[item.id] ?? { title: item.title, notes: item.notes, status: item.status, target_date: item.target_date ?? "" };
            return <article className="panel workspace-progress-item" key={item.id}>
              <div className="workspace-progress-fields"><label>Title<input value={draft.title} onChange={event => changeDraft(item.id, "title", event.target.value)} maxLength={160}/></label><label>Status<select value={draft.status} onChange={event => changeDraft(item.id, "status", event.target.value)}><option value="planned">Planned</option><option value="active">In progress</option><option value="paused">Paused</option><option value="completed">Completed</option></select></label><label>Target date<input type="date" value={draft.target_date} onChange={event => changeDraft(item.id, "target_date", event.target.value)}/></label></div>
              <label className="workspace-notes-label">Notes<textarea value={draft.notes} onChange={event => changeDraft(item.id, "notes", event.target.value)} maxLength={2000}/></label>
              <div className="workspace-progress-actions"><button className="button-primary small" disabled={busy === `save-${item.id}`} onClick={() => void saveProgress(item)}>{busy === `save-${item.id}` ? "Saving…" : "Save changes"}</button><button className="button-secondary small danger-button" disabled={busy === `delete-${item.id}`} onClick={() => void deleteProgress(item)}>Delete</button></div>
            </article>;
          }) : <div className="panel"><div className="empty-state"><strong>No goals recorded</strong><p>Add a milestone to start tracking progress in this workspace.</p></div></div>}
        </section>
      </div>
    </>}
  </>;
}
