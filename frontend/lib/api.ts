export type Status = "running" | "completed" | "failed" | "cancelled" | "clarification";
export type Scenario = "soil" | "water" | "general";
export type Relation = "exchange" | "complement" | "competition" | "antagonism" | "unknown";
export const scenarios: Record<Scenario, string> = { soil: "土壤养分转化", water: "水环境循环", general: "通用互补" };
export const relations: Record<Relation, string> = {
  exchange: "交叉喂养", complement: "代谢互补", competition: "营养竞争", antagonism: "潜在拮抗", unknown: "未明确",
};
export const relationColors: Record<Relation, string> = {
  exchange: "#0e9e90", complement: "#4d78d5", competition: "#d18947", antagonism: "#b83d66", unknown: "#99a9bb",
};
export const memberColors = ["#16a594", "#5777c4", "#80ba83", "#d6a661", "#b56899",
  "#6e99bc", "#aa7249", "#8d75af", "#537f60", "#b85859"];
export const statuses: Record<Status, string> = {
  running: "运行中", completed: "已完成", failed: "执行失败", cancelled: "已中断", clarification: "待补充",
};

export interface Agent { agent: string; label: string; tool: string; description: string }
export interface Step extends Agent { status: "running" | "completed" | "failed"; detail: string; timestamp?: string }
export interface WorkflowEvent {
  task_id: string; agent_name: string; status: Status; timestamp: string; detail: string; event: string;
  run_id?: string; call_id?: string; text?: string;
}
export interface ToolEvent extends WorkflowEvent { tool: string }
export interface Paper {
  title: string; doi: string; url: string; year: string; source: string; publication?: string;
  verification?: { level: "metadata_and_abstract"; checked_on: string; abstract_url: string } | null;
}
export interface Strain {
  strain_id: string; name: string; taxonomy: string; source: string; role: string; scenario: Scenario;
  activity: number; functions: string[]; metabolic_features: { consumes: string[]; produces: string[] };
  pathways: string[]; literature_refs: string[];
}
export interface Member { strain_id: string; name: string; role: string; weight: number }
export interface Interaction {
  source_strain: string; target_strain: string; interaction_type: Relation; metabolite: string; evidence: string;
  confidence: number | null;
}
export interface Community {
  community_id: string; name: string; target_function: string; application_context: Scenario; members: Member[];
  interaction_network: Interaction[]; predicted_function: { function: number; stability: number; overall: number };
  stability_assessment: string; design_rationale: string;
}
export interface TaskSummary {
  task_id: string; session_id: string; user_requirement: string; task_status: Status; created_at: string;
  source_task_id: string | null;
  mode: "demo" | "model"; error: string | null;
  finished_at?: string | null;
}
export interface Task extends TaskSummary {
  agent_steps: Step[]; final_report: string | null; reply: string | null;
  tool_events?: ToolEvent[];
  model_fallbacks?: WorkflowEvent[];
  clarification_prompt?: string;
  intermediate_results: {
    plans?: Community[]; strains?: Strain[]; evaluations?: number; comparison?: string; scoring_version?: string;
    intent?: { selected_by: "rules" | "model" | "fallback" };
    execution_plan?: { route: string; agents: string[] };
    baseline?: { function: number; stability: number; overall: number };
    audit?: { checks: string[] };
    literature?: { papers: Paper[]; retrieval: "local" | "online" | "fallback"; retrieval_issue?: string | null };
    research?: { retrieval: { retrieval: string; retrieval_issue?: string | null }; skills: {name: string; version: string}[] };
  };
}
export interface Project { project_id: string; name: string; description: string; created_at: string; updated_at: string }
export interface Session { session_id: string; project_id: string; title: string; created_at: string; updated_at?: string }
export interface Message {
  message_id: string; session_id: string; task_id: string | null; role: "user" | "assistant";
  message_type: "note" | "answer" | "request" | "error" | "clarification"; content: string; created_at: string;
}
export interface SessionDetail extends Session { tasks: Task[]; messages: Message[] }
export type RunStatus = "pending" | "running" | "completed" | "failed" | "cancelled" | "skipped";
export interface Call {
  call_id: string; run_id: string; tool_name: string; status: Exclude<RunStatus, "pending" | "skipped">; started_at: string | null;
  finished_at: string | null; duration_ms: number | null; arguments: Record<string, unknown>;
  result_summary: Record<string, unknown>; error: string | null;
}
export interface Run {
  run_id: string; task_id: string; agent_name: string; status: RunStatus; detail: string;
  started_at: string | null; finished_at: string | null; duration_ms: number | null;
  input_snapshot: Record<string, unknown>; output_snapshot: Record<string, unknown>; tool_calls: Call[]; error: string | null;
}
export interface Artifact { artifact_id: string; task_id: string; run_id: string | null; kind: string; name: string; path: string; created_at: string }
export interface Runtime { task: Task; cursor: number; runs: Run[]; messages: Message[]; artifacts: Artifact[] }
export interface Health { mode: "model" | "demo"; provider: string | null; model: string | null; scoring_profile: string }
export interface Overview {
  mode: "demo" | "model"; literature_online: boolean; counts: { strains: number; papers: number; tasks: number; reports: number };
  agents: Agent[]; recent: TaskSummary[];
  recent_plan: { task_id: string; plan: Community } | null;
}
export const timeLabel = (value: string) => new Intl.DateTimeFormat("zh-CN", {
  month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
}).format(new Date(value));

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch("/api" + path, { cache: "no-store", ...options });
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as { detail?: unknown };
    throw new ApiError(typeof body.detail === "string" ? body.detail : "服务请求失败，请检查本地服务并重试。", response.status);
  }
  return response.json() as Promise<T>;
}

export const post = (body?: object): RequestInit => ({
  method: "POST", headers: { "Content-Type": "application/json" }, body: body && JSON.stringify(body),
});

export const examples = [
  "设计一个土壤养分转化的模拟群落，包含三个成员，希望兼顾功能互补和稳定性。",
  "设计一个水环境循环的模拟群落，四个成员，功能优先。",
  "给出一个通用互补的模拟方案，包含两个成员。",
];
