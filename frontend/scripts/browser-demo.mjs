import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const baseURL = process.env.MICRO_DEMO_URL || "http://127.0.0.1:3020";
const live = process.argv.includes("--live");
const output = path.join(fileURLToPath(new URL("../../workspace/phase5-preview/", import.meta.url)), live ? "deepseek" : "demo");
await mkdir(output, { recursive: true });
const browser = await chromium.launch({
  channel: process.env.PLAYWRIGHT_CHANNEL || (process.platform === "win32" ? "msedge" : undefined),
});
try {
  const page = await browser.newPage({ baseURL, viewport: { width: 1440, height: 940 } });
  const get = async url => {
    const response = await page.request.get(url);
    assert.equal(response.status(), 200);
    return response.json();
  };
  const health = await get("/api/health");
  assert.equal(health.mode, live ? "model" : "demo");
  if (live) assert.equal(health.provider, "deepseek");
  const received = [];
  page.on("response", r => { if (r.url().includes("/events?")) received.push(r.url()); });
  await page.goto("/");
  await page.getByRole("button", { name: "新建研究项目" }).click();
  await page.getByLabel("项目名称").fill("科研工作台验收");
  await page.getByRole("button", { name: "创建项目" }).click();
  await page.waitForFunction(() => document.querySelector("#project option:checked")?.textContent === "科研工作台验收");
  const session = page.waitForResponse(r => r.url().endsWith("/api/sessions") && r.request().method() === "POST");
  await page.getByRole("button", { name: "新建研究会话" }).click();
  const { session_id } = await (await session).json();
  const requirement = "设计一个土壤养分转化的模拟群落，包含三个成员，希望兼顾功能互补和稳定性。";
  await page.locator("#requirement").fill(requirement);
  const accepted = page.waitForResponse(r => r.url().endsWith("/tasks") && r.status() === 202);
  await page.getByRole("button", { name: "发送", exact: true }).click();
  const { task_id } = await (await accepted).json();
  const taskURL = "/api/tasks/" + task_id;
  console.log("Task", task_id, "session", session_id, "provider", health.provider || health.mode);
  const results = page.getByRole("region", { name: "研究结果" });
  await results.getByRole("button", { name: "设计报告", exact: true }).waitFor({ timeout: 240000 });
  const rt = await get(taskURL + "/runtime");
  const data = rt.task.intermediate_results;
  const runs = Object.fromEntries(rt.runs.map(run => [run.agent_name, run]));
  assert.equal(rt.task.task_status, "completed");
  assert.equal(data.execution_plan.route, "design");
  assert.equal(rt.runs.filter(r => r.status === "completed").length, 7);
  assert.ok(runs.literature.started_at <= runs.strain.finished_at && runs.strain.started_at <= runs.literature.finished_at);
  assert.equal(rt.artifacts.length, 8);
  assert.equal(rt.messages[1].content, rt.task.reply);
  assert.equal((await get("/api/sessions/"+session_id)).messages.length, 2);
  await page.reload();
  await results.getByRole("button", { name: "方案比较", exact: true }).waitFor();
  assert.equal(await page.locator("[data-role=user]").innerText().then(s => s.includes(requirement)), true);
  await page.locator('[data-agent="review"][data-status="completed"]').waitFor();
  const score = data.plans[0].predicted_function.overall.toFixed(2);
  await results.getByText(score, { exact: true }).first().waitFor();
  await results.getByRole("button", { name: "互作网络", exact: true }).click();
  await results.locator("canvas").first().waitFor();
  await results.locator("canvas").first().evaluate(el => el.scrollIntoView({block:"center"}));
  await page.screenshot({ path: path.join(output,"network.png") });
  await results.getByRole("button", { name: "方案比较", exact: true }).click();
  await results.locator("table").evaluate(el => el.scrollIntoView({block:"center"}));
  await page.screenshot({ path: path.join(output,"workbench.png") });
  await results.getByRole("button", { name: "设计报告", exact: true }).click();
  const download = await results.getByRole("link", { name: "下载 Markdown" }).getAttribute("href");
  assert.equal(await (await page.request.get(download)).text(), rt.task.final_report);
  const stream = await (await page.request.get(taskURL + "/events")).text();
  const responses = stream.split("\n").filter(line => line.startsWith("data: ")).map(line => JSON.parse(line.slice(6)))
    .filter(e => e.event === "agent_progress" && e.detail === "已接收到模型响应");
  assert.ok(received.length, "Expected the browser to subscribe to the event stream");
  console.log("Model responses", responses.length, "| decision", data.decision_source, "| model fallbacks", rt.task.model_fallbacks.length);
  console.log("Tools", rt.runs.flatMap(r => r.tool_calls).length, "| plans", data.plans.length, "| evaluations", data.evaluations,
    "| artifacts", rt.artifacts.length, "| literature", data.literature.retrieval, data.literature.retrieval_issue || "");
  console.log("Screenshots", output);
  if (live) {
    assert.equal(data.decision_source, "model");
    assert.equal(rt.task.model_fallbacks.length, 0);
    assert.deepEqual(new Set(responses.map(e => e.agent_name)), new Set(["master","literature","strain","interaction","review"]));
  }
} finally {
  await browser.close();
}
