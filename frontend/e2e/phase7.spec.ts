import { expect, test } from "@playwright/test";

test("真实菌株调查、项目树、交付文件和私有数据集", async ({ page }, info) => {
  await page.goto("/");
  await page.getByRole("button", { name: "科学资源", exact: true }).click();
  await page.getByLabel("研究领域").selectOption("agriculture");
  await page.getByLabel("检索记录").fill("DSM 23778");
  await page.getByRole("button", { name: "Bacillus subtilis · DSM 23778" }).click();
  const detail = page.getByRole("complementary", { name: "菌株详情" });
  await expect(detail.getByRole("link", { name: /Bacillus subtilis subsp\. subtilis str\. 168/ })).toBeVisible();
  await page.screenshot({ path: info.outputPath("phase7-science.png") });
  await detail.getByRole("button", { name: "关闭详情" }).click();

  await page.getByRole("button", { name: "新建研究项目" }).click();
  await page.getByLabel("项目名称").fill("植物研究身份核验");
  await page.getByRole("button", { name: "创建项目" }).click();
  await expect(page.locator("#project option:checked")).toHaveText("植物研究身份核验");
  await page.getByRole("button", { name: "新建研究会话", exact: true }).click();
  await expect(page.getByRole("heading", { name: "新建研究会话", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "菌株调查", exact: true }).click();
  await page.locator("#requirement").fill("请核对农业与植物研究相关的公开菌株身份、保藏编号和证据出处。");
  await page.getByRole("button", { name: "发送", exact: true }).click();
  await expect(page.getByText(/已核对 16 条菌株身份档案/)).toBeVisible({ timeout: 25000 });
  await page.getByRole("button", { name: "打开任务工作区" }).click();
  await expect(page.getByRole("heading", { name: "任务详情" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "任务工作区" })).toBeVisible();
  const deliverables = page.getByRole("region", { name: "交付产物" });
  await expect(deliverables.getByText("candidates.csv", { exact: true })).toBeVisible();
  await expect(deliverables.getByText("strain-discovery.json", { exact: true })).toHaveCount(0);

  await deliverables.getByLabel(/产物类型/).selectOption("report");
  await deliverables.getByRole("button", { name: "预览", exact: true }).click();
  await expect(deliverables.getByRole("heading", { name: "菌株身份与证据调研" })).toBeVisible();
  await deliverables.scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("phase7-deliverables.png") });
  const researchFiles = page.getByRole("region", { name: "科研文件" });
  await researchFiles.getByText(/交付 · results\//).click();
  await researchFiles.getByRole("button", { name: "candidates.csv · v1" }).click();
  await expect(researchFiles.getByText("record_id", { exact: true })).toBeVisible();
  await researchFiles.scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("phase7-workspace.png") });
  const [zip] = await Promise.all([
    page.waitForEvent("download"), researchFiles.getByRole("link", { name: "下载任务 ZIP" }).click(),
  ]);
  expect(zip.suggestedFilename()).toMatch(/\.zip$/);
  await page.reload();
  await expect(page.getByRole("heading", { name: "任务详情" })).toBeVisible();
  await page.getByRole("button", { name: "返回项目", exact: false }).click();
  await page.getByRole("button", { name: "项目数据集", exact: true }).click();
  await page.getByLabel("导入项目数据集").setInputFiles({
    name: "field-notes.tsv", mimeType: "text/tab-separated-values", buffer: Buffer.from("id\tcomment\n1\tfirst\n"),
  });
  await expect(page.getByText(/field-notes\.tsv · v1 · 1 行/)).toBeVisible();
});
