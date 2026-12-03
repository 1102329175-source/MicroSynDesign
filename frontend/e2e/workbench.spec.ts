import { expect, test, type Page } from "@playwright/test";
import type { Runtime, SessionDetail } from "../lib/api";

const requirement = "设计一个土壤养分转化的模拟群落，包含三个成员，希望兼顾功能互补和稳定性。";

async function newSession(page: Page) {
  const saved = page.waitForResponse(r => r.url().endsWith("/api/sessions") && r.request().method() === "POST");
  await page.getByRole("button", { name: "新建研究会话" }).click();
  const { session_id } = await (await saved).json();
  await expect(page.locator("#requirement")).toBeEnabled();
  return session_id as string;
}

async function send(page: Page, text: string) {
  await page.locator("#requirement").fill(text);
  const saved = page.waitForResponse(r => r.url().endsWith("/tasks") && r.request().method() === "POST");
  await page.getByRole("button", { name: "发送", exact: true }).click();
  return (await (await saved).json()).task_id as string;
}

test("五成员设计、库存解释和简短回复可以在同一会话完成", async ({ page }) => {
  await page.goto("/");
  await newSession(page);
  await send(page, requirement.replace("三个", "五个"));
  const results = page.getByRole("region", { name: "研究结果" });
  await expect(results.locator(".composition li")).toHaveCount(5);
  await results.getByRole("button", { name: "互作网络", exact: true }).click();
  await expect(results.getByText(/5 个节点/)).toBeVisible();
  await send(page, "改成七个");
  const lastAnswer = page.locator("[data-role=assistant]").last();
  await expect(lastAnswer.getByText(/6 个可用 SIM 成员/)).toBeVisible();
  await expect(lastAnswer.getByRole("region", { name: "研究结果" })).toHaveCount(0);
  await page.reload();
  await send(page, "那就六个");
  await expect(results.locator(".composition li")).toHaveCount(6);
});

test("项目、会话、并行状态、增量回复、科研产物、历史追问与刷新", async ({ page }, info) => {
  await page.goto("/");
  await page.getByRole("button", { name: "新建研究项目" }).click();
  await page.getByLabel("项目名称").fill("模拟群落研究");
  await page.getByRole("button", { name: "创建项目" }).click();
  await expect(page.locator("#project option:checked")).toHaveText("模拟群落研究");
  const sid = await newSession(page);
  await page.getByRole("button", { name: "记笔记" }).click();
  await page.locator("#requirement").fill("记录两种偏好的比较");
  await page.getByRole("button", { name: "保存笔记" }).click();
  await expect(page.getByText("记录两种偏好的比较", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "笔记模式" }).click();
  const tid = await send(page, requirement);
  const inspector = page.getByRole("complementary", { name: "任务检查器" });
  const active = inspector.locator('[data-agent="literature"][data-status="running"], [data-agent="strain"][data-status="running"]');
  await expect(active).toHaveCount(2);
  await page.reload();
  await expect(page.locator("[data-role=assistant] .markdown").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "中断任务" })).toBeVisible();
  const partial = await page.locator("[data-role=assistant] .markdown").first().innerText();
  await expect(inspector.locator('[data-status="completed"]')).toHaveCount(7);
  const rt: Runtime = await (await page.request.get("/api/tasks/"+tid+"/runtime")).json();
  expect(rt.task.task_status).toBe("completed");
  expect(partial.length).toBeGreaterThan(0);
  expect(rt.task.reply!.length).toBeGreaterThan(partial.length);
  const plan = rt.task.intermediate_results.plans![0];
  const results = page.getByRole("region", { name: "研究结果" });
  await expect(results.getByText(plan.predicted_function.overall.toFixed(2), { exact: true }).first()).toBeVisible();
  await inspector.locator('[data-agent="review"] > summary').click();
  await expect(inspector.getByText(/generate_design_report/)).toBeVisible();
  await results.getByRole("button", { name: "互作网络", exact: true }).click();
  await expect(results.locator("canvas").first()).toBeVisible();
  await page.screenshot({path: info.outputPath("workbench-network.png")});
  await results.getByRole("button", { name: "设计报告", exact: true }).click();
  const download = results.getByRole("link", { name: "下载 Markdown" });
  expect(await (await page.request.get((await download.getAttribute("href"))!)).text()).toEqual(rt.task.final_report);
  await results.getByRole("button", { name: "方案比较", exact: true }).click();
  const secondPlan = rt.task.intermediate_results.plans![1].name;
  await results.getByRole("button", { name: secondPlan }).click();
  await page.reload();
  await expect(page.locator(".sidebar-history .active")).toHaveText(requirement);
  await expect(page.locator("[data-role=user]")).toHaveCount(2);
  await expect(inspector.locator('[data-status="completed"]')).toHaveCount(7);
  await expect(results).toBeVisible();
  await expect(results.getByRole("button", { name: secondPlan })).toHaveAttribute("aria-pressed","true");
  await newSession(page);
  await page.locator(".sidebar-history").getByRole("button", { name: requirement }).click();
  await expect(results).toBeVisible();
  await send(page, "为什么选这几个成员？");
  await expect(page.locator("[data-role=assistant]")).toHaveCount(2);
  await expect(page.getByRole("button", { name: "中断任务" })).toHaveCount(0);
  await page.getByRole("button", { name: "从此消息继续研究" }).first().click();
  await expect(page.getByRole("button", { name: "回到最新任务" })).toBeVisible();
  const alt = await send(page, "推荐另一个组合");
  await expect(page.locator("[data-role=assistant]")).toHaveCount(3);
  await expect(page.getByRole("button", { name: "中断任务" })).toHaveCount(0);
  const third = await (await page.request.get("/api/tasks/"+alt)).json();
  expect(third.source_task_id).toBe(tid);
  const detail: SessionDetail = await (await page.request.get("/api/sessions/"+sid)).json();
  expect(detail.messages).toHaveLength(7);
  expect(rt.artifacts).toHaveLength(8);
});

test("运行取消后刷新保留终态和工具尝试", async ({ page }) => {
  await page.goto("/");
  await newSession(page);
  const tid = await send(page, requirement);
  await expect(page.locator('[data-agent="literature"][data-status="running"]')).toBeVisible();
  await page.getByRole("button", { name: "中断任务" }).click();
  await expect(page.locator("[data-role=assistant] .tag")).toHaveText("已中断");
  await page.reload();
  await expect(page.locator('[data-agent="literature"][data-status="cancelled"]')).toBeVisible();
  const rt: Runtime = await (await page.request.get("/api/tasks/"+tid+"/runtime")).json();
  expect(rt.task.task_status).toBe("cancelled");
  expect(rt.artifacts).toHaveLength(0);
  expect(rt.runs.find(r => r.agent_name === "literature")?.tool_calls[0].status).toBe("cancelled");
});

test("SSE 断线后提示并通过快照恢复已完成报告", async ({ page }) => {
  await page.route("**/events?after=*", route => route.abort("failed"));
  await page.goto("/");
  await newSession(page);
  await send(page, requirement);
  await expect(page.getByText("实时连接中断，正在从数据库恢复。")).toBeVisible();
  await expect(page.getByRole("region", { name: "研究结果" })).toBeVisible();
  await expect(page.getByText("实时连接中断，正在从数据库恢复。")).toHaveCount(0);
  await expect(page.locator('[data-agent="review"][data-status="completed"]')).toBeVisible();
});

test("窄屏导航和服务错误后的重新连接", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/api/overview", route => route.fulfill({status:503, contentType:"application/json", body:'{"detail":"服务暂不可用"}'}));
  await page.goto("/");
  const serviceAlert = page.getByRole("alert").filter({hasText:"服务暂不可用"});
  await expect(serviceAlert).toBeVisible();
  await page.unroute("**/api/overview");
  await page.getByRole("button", {name:"重新连接"}).click();
  await expect(serviceAlert).toHaveCount(0);
  await page.getByRole("button", {name:"打开导航"}).click();
  await page.getByRole("button", {name:"科学资源", exact:true}).click();
  await page.getByRole("button", {name:"模拟菌株", exact:true}).click();
  await expect(page.getByRole("heading",{name:"菌株知识库"})).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
