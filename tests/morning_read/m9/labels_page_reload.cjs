// Reloads a rater page where the browser gives back an empty store, as Chromium now and then does on a
// busy machine while the grades are still on the disk. Usage: node labels_page_reload.cjs PAGE
const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 390, height: 800 } });
  const grade = async (key) => {
    await page.evaluate(() => document.getElementById("end").scrollIntoView());
    await page.keyboard.press(key);
  };
  const progress = () => page.locator("#progress").innerText();
  const out = {};
  await page.goto("file://" + process.argv[2]);
  await page.check("#agree");
  await page.click("#start");
  await page.click("#to-pairs");
  await grade("2");
  out.before = await progress();
  await page.addInitScript(() => {
    if (sessionStorage.getItem("blank") === "no") return;
    Storage.prototype.getItem = () => null;
    Storage.prototype.setItem = () => {};
  });
  await page.reload();
  out.blank = [await page.locator("#work").isVisible(), await progress()];
  await page.keyboard.press("n");
  await grade("c");
  out.graded_there = await progress();
  // The store is back, with what it held before the blank reload: the later grade still counts.
  await page.evaluate(() => {
    const frame = document.body.appendChild(document.createElement("iframe"));
    frame.contentWindow.Storage.prototype.setItem.call(sessionStorage, "blank", "no");
  });
  await page.reload();
  out.store_back = [await page.locator("#work").isVisible(), await progress()];
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((error) => { console.error(error); process.exit(1); });
