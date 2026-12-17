const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const {chromium} = require("playwright");

async function exercise(page, origin, scenario, workspace) {
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const item = id => page.locator("#" + id);
  const visible = id => item(id).waitFor({state: "visible"});
  const hidden = id => item(id).waitFor({state: "hidden"});
  const tab = name => page.getByRole("tab", {name, exact: true}).click();
  async function capture(name) {
    const directory = process.env.AGENTNEXUS_UI_SCREENSHOTS;
    if (directory) {
      await fs.mkdir(directory, {recursive: true});
      await page.screenshot({path: path.join(directory, name + ".png")});
    }
  }
  await page.goto(origin);
  await item("new-task").click();
  await hidden("approve");
  await item("workflow").selectOption("task-priority");
  await item("provider").selectOption(scenario === "taskflow" ? "fake" : "local");
  await item("goal").fill("Add task priority");
  await item("start").click();
  if (scenario === "pause-resume") {
    await item("pause").click();
    await page.waitForFunction(() => document.getElementById("run-status").textContent === "Paused");
    await hidden("approve");
    await hidden("resume-provider");
    await visible("reuse-note");
    await item("resume").click();
  }
  if (scenario === "provider-switch") {
    await visible("resume");
    await hidden("approve");
    await item("resume-provider").selectOption("fake");
    await item("resume").click();
  }
  await visible("approve");
  assert.equal(await item("run-status").innerText(), "Awaiting approval");
  assert.equal(await page.locator("#attempts .transfer").count(), scenario === "provider-switch" ? 1 : 0);
  assert.deepEqual(await page.locator("#steps .role").allTextContents(), ["Backend", "QA", "Harness", "Reviewer"]);
  assert.match(await item("model-summary").innerText(), scenario === "pause-resume"
    ? /Verified provider assessment/ : /Demo analysis recorded the goal/);
  assert.match(await item("dirty-paths").innerText(), /tests\/test_priority\.py/);
  assert.match(await item("git-diff").innerText(), /taskflow\/api.py/);
  assert.ok((await item("budget").innerText()).replace(/[^0-9/]/g, "").endsWith("/8000"));
  if (scenario === "provider-switch") {
    assert.match(await item("budget").innerText(), /^≥/);
    await capture("context-handoff");
  }
  if (scenario === "taskflow") {
    const composer = await item("task-form").boundingBox();
    assert.ok(composer.y + composer.height > 850);
    await capture("taskflow-changes");
    await item("close-history").click();
    await hidden("sidebar");
    await item("open-history").click();
    await visible("sidebar");
    await item("close-evidence").click();
    await hidden("evidence");
    await item("toggle-evidence").click();
    await tab("Tests");
    assert.match(await item("test-stdout").innerText(), /5 passed/);
    assert.equal(await item("test-status").innerText(), "Exit code 0");
    await page.getByText("Test command", {exact: true}).click();
    assert.match(await item("test-command").innerText(), /pytest/);
    await capture("taskflow-tests");
    await page.getByRole("tab", {name: "Tests"}).focus();
    await page.keyboard.press("ArrowRight");
    await visible("pane-handoff");
    await item("handoff").click();
    await visible("copy-handoff");
    const prompt = await item("handoff-prompt").inputValue();
    assert.match(prompt, /checkpoint/);
    await item("copy-handoff").click();
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), prompt);
    await page.reload();
    await visible("approve");
    await tab("Handoff");
    await visible("copy-handoff");
    assert.equal(await item("handoff-prompt").inputValue(), prompt);
    assert.match(await item("saved-handoff").innerText(), /fake/);
    await capture("taskflow-handoff");

    // Edit only the disposable demo to exercise stale proof through the UI.
    await fs.appendFile(path.join(workspace, "taskflow", "api.py"), "\n# Browser revalidation\n");
    await tab("Changes");
    await visible("revalidate");
    await hidden("approve");
    await item("revalidate").click();
    await visible("approve");
  }
  await item("approve").click();
  await page.waitForFunction(() => document.getElementById("run-status").textContent === "Completed");
  await hidden("approve");
  await hidden("revalidate");
  await visible("git-meta");
  if (scenario === "taskflow") await capture("taskflow-completed");
  if (scenario === "taskflow") {
    await page.setViewportSize({width: 390, height: 844});
    await page.reload();
    await visible("run-goal");
    await hidden("sidebar");
    await hidden("evidence");
    await item("open-history").click();
    await page.locator("#history button").first().click();
    await hidden("sidebar");
    await item("toggle-evidence").click();
    await tab("Tests");
    await visible("test-stdout");
    await item("close-evidence").click();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await capture("taskflow-mobile");
    await item("open-history").click();
    await item("new-task").click();
    await visible("empty");
    await hidden("run");
    assert.equal(await item("goal").evaluate(el => el === document.activeElement), true);
  }
  assert.deepEqual(errors, []);
}

async function main() {
  const [origin, executablePath, scenario, workspace] = process.argv.slice(2);
  const browser = await chromium.launch({executablePath, headless: true});
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 900},
      permissions: ["clipboard-read", "clipboard-write"]});
    page.setDefaultTimeout(20000);
    try {
      await exercise(page, origin, scenario, workspace);
    } catch (error) {
      console.error(await page.locator("#notice, #run-error, #run-status").allTextContents());
      throw error;
    }
  } finally {
    await browser.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });

