// Works one rater page with real keys. Usage: node labels_page.cjs PAGE WIDTH OUTPUT_FOLDER
const { readFileSync } = require("fs");
const { chromium } = require("playwright");

(async () => {
  const [page_, width, folder] = process.argv.slice(2);
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: Number(width), height: 800 }, acceptDownloads: true });
  const page = await context.newPage();
  const out = { requests: [], errors: [] };
  page.on("request", (r) => out.requests.push(r.url().split(":")[0]));
  page.on("pageerror", (e) => out.errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") out.errors.push(m.text()); });
  const visible = (id) => page.locator("#" + id).isVisible();
  const text = (id) => page.locator("#" + id).innerText();
  const fits = () => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);

  // A browser may drop a scroll key that comes right after a jump to the top, so press as a person would.
  const toTheEnd = async () => {
    for (let n = 0; n < 40; n++) {
      await page.keyboard.press("End");
      await page.waitForTimeout(250);
      if (await page.evaluate(() => document.getElementById("end").getBoundingClientRect().top <= innerHeight - 50)) return;
    }
    throw new Error("the End key never reached the end of the posting");
  };

  await page.goto("file://" + page_);
  out.opens_with_consent = (await visible("consent")) && !(await visible("work")) && !(await visible("bar"));
  await page.screenshot({ path: folder + "/consent.png", fullPage: true });
  await page.focus("#start");
  await page.keyboard.press("Enter");
  out.stopped_without_consent = await visible("consent");
  await page.focus("#agree");
  await page.keyboard.press("Space");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  out.then_the_policy = await visible("guide");
  await page.screenshot({ path: folder + "/guide.png", fullPage: true });
  out.fits = [await fits()];
  await page.focus("#to-pairs");
  await page.keyboard.press("Enter");
  out.fits.push(await fits());
  await page.keyboard.press("2");
  out.too_early = [await text("progress"), await text("message")];
  await page.screenshot({ path: folder + "/pair.png" });
  await page.evaluate(() => document.querySelector("h1").focus());
  await toTheEnd();
  await page.keyboard.press("2");
  await page.screenshot({ path: folder + "/graded.png" });
  await page.keyboard.press("n");
  await toTheEnd();
  await page.keyboard.press("c");
  await page.keyboard.press("p");
  out.pressed = await page.locator('[aria-pressed="true"]').innerText();
  out.title = await text("pair-title");
  await page.reload();
  out.after_reload = await text("progress");
  const waiting = page.waitForEvent("download");
  await page.focus("#save");
  await page.keyboard.press("Enter");
  const file = await waiting;
  await file.saveAs(folder + "/saved.jsonl");
  out.name = file.suggestedFilename();
  out.file = readFileSync(folder + "/saved.jsonl", "utf-8");

  const other = await (await browser.newContext({ viewport: { width: Number(width), height: 800 } })).newPage();
  await other.goto("file://" + page_);
  await other.check("#agree");
  await other.click("#start");
  await other.setInputFiles("#load", folder + "/saved.jsonl");
  await other.waitForFunction(() => document.getElementById("message").textContent.startsWith("Loaded"));
  out.loaded = await other.locator("#progress").innerText();
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((error) => { console.error(error); process.exit(1); });
