"use client";

import { useEffect, useState } from "react";
import { ApiError, api, post, type SessionDetail, type Step, type Task, type ToolEvent, type WorkflowEvent } from "@/lib/api";

export function useSession(sessionId: string, refreshIndex: () => void, forgetSession: (id: string) => void) {
  const [detail, setDetail] = useState<SessionDetail>();
  const [error, setError] = useState("");
  const [disconnected, setDisconnected] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const current = detail?.session_id === sessionId ? detail : undefined;
  const running = current?.tasks.find((task) => task.task_status === "running")?.task_id;

  useEffect(() => {
    if (!sessionId) return;
    const abort = new AbortController();
    setError("");
    api<SessionDetail>("/sessions/" + sessionId, { signal: abort.signal })
      .then((loaded) => {
        if (abort.signal.aborted) return;
        setDetail((current) => {
          if (current?.session_id !== loaded.session_id) return loaded;
          const unseen = current.tasks.filter((task) => !loaded.tasks.some((it) => it.task_id === task.task_id));
          return { ...loaded, tasks: [...loaded.tasks, ...unseen] };
        });
      }).catch((reason: Error) => {
        if (abort.signal.aborted) return;
        if (reason instanceof ApiError && reason.status === 404) {
          forgetSession(sessionId);
          return;
        }
        setError(reason.message);
      });
    return () => abort.abort();
  }, [sessionId, forgetSession]);

  useEffect(() => {
    if (!running) return;
    const source = new EventSource("/api/tasks/" + running + "/events");
    let alive = true;
    const abort = new AbortController();
    let hydration: Promise<void> | undefined;
    const update = (change: (task: Task) => Task) => setDetail((value) => value && ({
      ...value, tasks: value.tasks.map((task) => task.task_id === running ? change(task) : task),
    }));
    source.onopen = () => setDisconnected(false);
    source.addEventListener("step", (event: MessageEvent<string>) => {
      const step = JSON.parse(event.data) as Step;
      update((task) => {
        if (task.agent_steps.some((old) => old.agent === step.agent && old.status === step.status))
          return task;
        return { ...task, agent_steps: [...task.agent_steps, step] };
      });
    });
    source.addEventListener("delta", (event: MessageEvent<string>) =>
      update((task) => ({ ...task, reply: (task.reply || "") + (JSON.parse(event.data) as { text: string }).text })));
    source.addEventListener("agent_progress", (event: MessageEvent<string>) => {
      const activity = JSON.parse(event.data) as WorkflowEvent;
      update((task) => ({
        ...task,
        agent_steps: task.agent_steps.map((step) => step.agent === activity.agent_name && step.status === "running"
          ? { ...step, detail: activity.detail } : step),
      }));
    });
    function receiveTool(event: MessageEvent<string>) {
      const activity = JSON.parse(event.data) as ToolEvent;
      update((task) => {
        const records = task.tool_events ?? [];
        if (records.some((item) => item.timestamp === activity.timestamp && item.event === activity.event &&
          item.agent_name === activity.agent_name && item.tool === activity.tool)) return task;
        return { ...task, tool_events: [...records, activity] };
      });
    }
    for (const name of ["tool_started", "tool_completed", "tool_failed"]) source.addEventListener(name, receiveTool);
    source.addEventListener("model_fallback", (event: MessageEvent<string>) => {
      const activity = JSON.parse(event.data) as WorkflowEvent;
      update((task) => {
        const items = task.model_fallbacks ?? [];
        if (items.some((item) => item.timestamp === activity.timestamp && item.agent_name === activity.agent_name)) return task;
        return { ...task, model_fallbacks: [...items, activity] };
      });
    });
    source.addEventListener("clarification_required", (event: MessageEvent<string>) => {
      const activity = JSON.parse(event.data) as WorkflowEvent;
      update((task) => ({ ...task, clarification_prompt: activity.detail }));
    });
    function hydrate() {
      hydration ??= api<Task>("/tasks/" + running, { signal: abort.signal }).then((task) => {
        if (alive && task.task_status !== "running") {
          source.close();
          update(() => task);
          refreshIndex();
          setDisconnected(false);
        }
      }).finally(() => { hydration = undefined; });
      return hydration;
    }
    source.addEventListener("terminal", () => {
      hydrate().catch((reason: Error) => { if (alive) setError(reason.message); });
    });
    source.onerror = () => {
      if (!alive) return;
      setDisconnected(true);
      hydrate().catch(() => {});
    };
    return () => { alive = false; abort.abort(); source.close(); };
  }, [running, refreshIndex]);

  async function submit(text: string, sourceTask?: string, focus?: string, create?: () => Promise<string>) {
    setSubmitting(true);
    setError("");
    try {
      const id = sessionId || await create?.();
      if (!id) return false;
      const task = await api<Task>("/sessions/" + id + "/tasks", post({
        user_requirement: text, source_task_id: sourceTask, focus_community_id: focus,
      }));
      setDetail((old) => {
        if (!old || old.session_id !== id) {
          return { session_id: id, title: text, created_at: task.created_at, tasks: [task] };
        }
        if (old.tasks.some((item) => item.task_id === task.task_id)) return old;
        return { ...old, tasks: [...old.tasks, task] };
      });
      refreshIndex();
      return true;
    } catch (reason) {
      setError((reason as Error).message);
      return false;
    } finally {
      setSubmitting(false);
    }
  }

  async function cancel() {
    if (!running) return;
    try {
      const task = await api<Task>("/tasks/" + running + "/cancel", post());
      setDetail((value) => value && ({ ...value, tasks: value.tasks.map((it) => it.task_id === running ? task : it) }));
      refreshIndex();
    } catch (reason) {
      setError((reason as Error).message);
    }
  }
  return { detail: current, running, submitting, error, disconnected: Boolean(running && disconnected), submit, cancel };
}
