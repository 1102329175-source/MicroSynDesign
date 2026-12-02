"use client";

import { useEffect, useState } from "react";
import { api, type Runtime, type WorkflowEvent } from "@/lib/api";

const changes = ["agent_started", "agent_progress", "agent_completed", "agent_failed", "tool_started",
  "tool_completed", "tool_failed", "model_fallback", "clarification_required", "task_resumed", "terminal"];

// A snapshot and its event cursor come from the same SQLite read transaction.
export function useRuntime(id: string | undefined, live: boolean, onChange?: (value: Runtime) => void) {
  const [value, setValue] = useState<Runtime>();
  const [issue, setIssue] = useState("");
  useEffect(() => {
    setIssue("");
    if (!id) return;
    const abort = new AbortController();
    let source: EventSource | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let fetching = false;
    let dirty = false;
    let snapshot: Runtime | undefined;
    let received = 0;
    function publish(next: Runtime) {
      snapshot = next;
      setValue(next);
      onChange?.(next);
    }
    function queue(delay = 35) {
      if (!timer && !abort.signal.aborted) timer = setTimeout(() => { timer = undefined; void refresh(); }, delay);
    }
    function stream(cursor: number) {
      source = new EventSource("/api/tasks/" + id + "/events?after=" + cursor);
      source.onopen = () => { if (!abort.signal.aborted) setIssue(""); };
      source.onerror = () => {
        if (abort.signal.aborted) return;
        setIssue("实时连接中断，正在从数据库恢复。");
        queue(250);
      };
      function receive(event: MessageEvent<string>) {
        const sequence = Number(event.lastEventId);
        if (abort.signal.aborted || !snapshot || sequence <= received) return;
        received = sequence;
        if (event.type === "message_delta") {
          const payload = JSON.parse(event.data) as WorkflowEvent;
          publish({ ...snapshot, cursor: sequence, messages: snapshot.messages.map((message) =>
            message.role === "assistant" ? { ...message, content: message.content + (payload.text || "") } : message) });
        } else {
          queue(event.type === "terminal" ? 0 : 35);
        }
      }
      for (const type of [...changes, "message_delta"]) source.addEventListener(type, receive);
    }
    async function refresh() {
      if (fetching) { dirty = true; return; }
      fetching = true;
      try {
        const next = await api<Runtime>("/tasks/" + id + "/runtime", { signal: abort.signal });
        if (abort.signal.aborted) return;
        if (next.cursor >= (snapshot?.cursor ?? 0)) {
          received = Math.max(received, next.cursor);
          publish(next);
        }
        if (next.task.task_status !== "running") {
          source?.close();
          setIssue("");
        } else if (live && !source) stream(next.cursor);
        else if (live && source?.readyState !== EventSource.OPEN) queue(1000);
      } catch (reason) {
        if (abort.signal.aborted) return;
        setIssue("任务快照读取失败，正在重试。" + (reason as Error).message);
        queue(1200);
      } finally {
        fetching = false;
        if (dirty) { dirty = false; queue(); }
      }
    }
    void refresh();
    return () => { abort.abort(); clearTimeout(timer); source?.close(); };
  }, [id, live, onChange]);
  return { runtime: id && value?.task.task_id === id ? value : undefined, issue };
}
