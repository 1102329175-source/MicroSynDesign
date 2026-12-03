"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api, post, type Message, type Runtime, type SessionDetail, type Task } from "@/lib/api";
import { useRuntime } from "./use-runtime";

export function useSession(sessionId: string, refreshIndex: () => void, forgetSession: (id: string) => void) {
  const [detail, setDetail] = useState<SessionDetail>();
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const selection = useRef(sessionId);
  selection.current = sessionId;
  const current = detail?.session_id === sessionId ? detail : undefined;
  const running = current?.tasks.find((task) => task.task_status === "running")?.task_id;
  const latestRead = useRef(0);

  const load = useCallback(async (id: string, signal?: AbortSignal) => {
    const seq = ++latestRead.current;
    const next = await api<SessionDetail>("/sessions/" + id, { signal });
    if (!signal?.aborted && seq === latestRead.current && selection.current === id) setDetail(next);
  }, []);
  useEffect(() => {
    setError("");
    if (!sessionId) return;
    const abort = new AbortController();
    load(sessionId, abort.signal).catch((reason) => {
      if (abort.signal.aborted) return;
      if (reason instanceof ApiError && reason.status === 404) forgetSession(sessionId);
      else setError("会话读取失败。" + reason.message);
    });
    return () => abort.abort();
  }, [sessionId, load, forgetSession]);

  const adopt = useCallback((next: Runtime) => {
    setDetail((old) => {
      if (!old || old.session_id !== next.task.session_id) return old;
      const messages = new Map(next.messages.map((message) => [message.message_id, message]));
      return { ...old, tasks: old.tasks.map((t) => t.task_id === next.task.task_id ? next.task : t),
        messages: old.messages.map((m) => messages.get(m.message_id) ?? m) };
    });
    if (next.task.task_status !== "running") refreshIndex();
  }, [refreshIndex]);
  const stream = useRuntime(running, true, adopt);

  async function submit(text: string, source?: string, focus?: string, create?: () => Promise<string>, note = false,
    research: "standard" | "literature_review" | "strain_research" = "standard") {
    setSubmitting(true);
    setError("");
    try {
      const id = sessionId || await create?.();
      if (!id) return false;
      if (note) await api<Message>("/sessions/" + id + "/messages", post({ content: text }));
      else await api<Task>("/sessions/" + id + "/tasks", post({
        user_requirement: text, source_task_id: source, focus_community_id: focus,
        task_kind: research,
      }));
      await load(id);
      refreshIndex();
      return true;
    } catch (reason) {
      setError((reason as Error).message);
      return false;
    } finally { setSubmitting(false); }
  }

  async function cancel() {
    if (!running) return;
    try {
      await api<Task>("/tasks/" + running + "/cancel", post());
      await load(sessionId);
      refreshIndex();
    } catch (reason) { setError((reason as Error).message); }
  }
  return { detail: current, running, submitting, error, issue: stream.issue, runtime: stream.runtime, submit, cancel,
    reload: () => load(sessionId).then(() => setError("")).catch((reason) => setError(reason.message)) };
}
