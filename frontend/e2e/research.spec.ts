import { expect, test } from "@playwright/test";
import type { Runtime } from "../lib/api";

test("科学目录与文献调研工作区支持审核、预览和刷新", async ({ page }, info) => {
  await page.goto("/");
  await page.getByRole("button", { name: "科学资源", exact: true }).click();
  await page.getByRole("button", { name: "科学数据与数据集" }).click();
  await expect(page.getByRole("heading", { name: "BacDive 食品发酵相关菌株身份样本" })).toBeVisible();
  await page.getByLabel("记录类型").selectOption("strain_records");
  await expect(page.getByText(/DSM 20174 · ATCC 14917/)).toBeVisible();
  await page.screenshot({ path: info.outputPath("phase6-science.png") });

  await page.getByRole("button", { name: "新建研究项目" }).click();
  await page.getByLabel("项目名称").fill("公开方法核验");
  await page.getByRole("button", { name: "创建项目" }).click();
  await expect(page.locator("#project option:checked")).toHaveText("公开方法核验");
  await page.getByRole("button", { name: "新建研究会话" }).click();
  await expect(page.getByRole("heading", { name: "新建研究会话", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "文献调研", exact: true }).click();
  await page.locator("#requirement").fill("核对合成微生物群落的公开研究方法、证据来源和适用范围。");
  const [taskPosted] = await Promise.all([
    page.waitForResponse(r => r.url().endsWith("/tasks") && r.request().method() === "POST"),
    page.getByRole("button", { name: "发送", exact: true }).click(),
  ]);
  const { task_id } = await taskPosted.json();
  await expect(page.getByText(/已审核 4 篇方法文献和 5 条证据/)).toBeVisible();
  const inspector = page.getByRole("complementary", { name: "任务检查器" });
  await inspector.locator('[data-agent="literature"] > summary').click();
  await expect(inspector.getByText(/literature-review · 1\.0/)).toBeVisible();
  await expect(inspector.getByText(/query_scientific_database · 已完成/)).toBeVisible();
  const files = page.getByRole("region", { name: "科研文件" });
  await files.getByRole("button", { name: "evidence.csv · v1" }).click();
  await expect(files.getByText("Figure 1b,d", { exact: true })).toBeVisible();
  await files.getByRole("button", { name: "evidence-levels.png · v1" }).click();
  const chart = files.getByRole("img", { name: "figures/evidence-levels.png" });
  await expect(chart).toBeVisible();
  await chart.scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("phase6-research.png") });
  await files.getByLabel("上传科研文件").setInputFiles({
    name: "review-notes.txt", mimeType: "text/plain", buffer: Buffer.from("Review notes"),
  });
  await expect(files.getByText("Review notes", { exact: true })).toBeVisible();
  const url = await files.getByRole("link", { name: "下载 inputs/review-notes.txt" }).getAttribute("href");
  expect(await (await page.request.get(url!)).text()).toBe("Review notes");
  await page.reload();
  await expect(files.getByRole("button", { name: "review-notes.txt · v1" })).toBeVisible();
  const runtime: Runtime = await (await page.request.get("/api/tasks/" + task_id + "/runtime")).json();
  expect(runtime.artifacts.filter(a => a.kind === "research_file")).toHaveLength(6);
  expect(runtime.task.task_status).toBe("completed");
});
