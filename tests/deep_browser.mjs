import assert from "node:assert/strict";
import {chromium} from "playwright-core";
import {fetchDeepGroup} from "../mmu_agent/ego_deep_fetch.mjs";

const browser = await chromium.launch({executablePath:process.argv[2], headless:true});
try {
  const page = await browser.newPage();
  const origin = "https://example.invalid";
  const paths = [];
  await page.route("**/*", async route => {
    const path = new URL(route.request().url()).pathname;
    paths.push(path);
    if (path === "/") return route.fulfill({contentType:"text/html", body:"<body>test</body>"});
    if (path !== "/lib/ajax/service.php") return route.fulfill({status:404});
    await route.fulfill({json:[{error:false, data:{posts:[{
      subject:"Hello", message:'<p>Test <b>body</b></p><script>bad()</script><i hidden>secret</i>',
      attachments:[{filename:"brief", urls:{view:origin + "/pluginfile.php/42/brief.pdf?forcedownload=1"}},
                   {filename:"external", urls:{view:"https://other.invalid/pluginfile.php/42/bad"}}],
      timecreated:100, timemodified:150, parentid:0,
    }]}}]});
  });
  await page.goto(origin);
  await page.evaluate(() => {
    globalThis.M = {cfg:{sesskey:"fake"}};
    globalThis[Symbol.for("guard")] = () => true;
  });
  const batch = [1,2,3].map(discussionId => ({op:"discussion_post", discussionId}));
  const result = await fetchDeepGroup(page, {batch}, origin, "guard", async () => {}, "cdp");
  console.log(paths, result.error || result.data.items.map(row => row.source));
  assert.deepEqual(paths, ["/", ...batch.map(() => "/lib/ajax/service.php")]);
  assert.deepEqual(result.data.items.map(x => x.discussion_id), [1,2,3]);
  for (const item of result.data.items) {
    assert.equal(item.body_html, "<p>Test <b>body</b></p>");
    assert.equal(item.modified_at, 150);
    assert.deepEqual(item.attachments, [{label:"brief", source_url:origin + "/pluginfile.php/42/brief.pdf"}]);
  }
} finally {
  await browser.close();
}
