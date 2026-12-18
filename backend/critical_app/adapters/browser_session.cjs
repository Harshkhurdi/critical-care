// One headed, ephemeral context and one reviewed listing. The private pipe
// accepts only a startup descriptor and explicit confirmation. It never returns
// URLs, links, scripts, form contents, cookies, screenshots or request headers.
"use strict";
const readline = require("node:readline");
const { chromium } = require("../../../web/node_modules/playwright");
const input = readline.createInterface({input: process.stdin});
let browser;
let ended = false;
let timer;

async function finish(message) {
  if (ended) return;
  ended = true;
  clearTimeout(timer);
  input.close();
  await browser?.close().catch(() => {});
  process.stdout.write(JSON.stringify(message) + "\n", () => process.exit(0));
}

function captureTables(home) {
  const visible = (el) => el.getClientRects().length && getComputedStyle(el).visibility !== "hidden";
  const challenge = [...document.querySelectorAll('input[name*="captcha" i],input[id*="captcha" i],textarea[name*="captcha" i]')];
  if (challenge.some(visible)) return {error: "captcha"};
  const ids = home ? ["activeTenders", "activeCorrigendums"] : ["table"];
  let tables = "";
  for (const id of ids) {
    const matches = document.querySelectorAll("table#" + id);
    if (matches.length !== 1 || !visible(matches[0]) || matches[0].rows.length > 15) return {error: "layout"};
    const table = document.createElement("table");
    table.id = id;
    for (const row of matches[0].rows) {
      if (row.cells.length > 10) return {error: "layout"};
      const result = table.insertRow();
      for (const cell of row.cells) {
        const copy = result.insertCell();
        if (cell.querySelector("input,textarea,select,form,iframe") || cell.innerText.length > 8192) return {error: "layout"};
        copy.textContent = cell.innerText;
        // Preserve only the count of links the reviewed parser expects.
        const anchors = cell.querySelectorAll("a[href]");
        if (anchors.length > 100) return {error: "layout"};
        for (const _ of anchors) {
          const marker = document.createElement("a");
          marker.setAttribute("href", "#");
          copy.append(marker);
        }
      }
    }
    tables += table.outerHTML;
  }
  return {state: "listing", tables};
}

async function run(config) {
  const target = new URL(config.url);
  if (target.protocol !== "https:" || target.username || target.password || target.hash) throw Error();
  timer = setTimeout(() => void finish({error: "expired"}), config.seconds * 1000);
  browser = await chromium.launch({channel: "chrome", headless: false, chromiumSandbox: true, timeout: 15000});
  const context = await browser.newContext({
    acceptDownloads: false, serviceWorkers: "block", ignoreHTTPSErrors: false, userAgent: config.userAgent,
  });
  const page = await context.newPage();
  page.on("close", () => void finish({error: "closed"}));
  context.on("page", other => { if (other !== page) void other.close().catch(() => {}); });
  await context.routeWebSocket("**/*", socket => socket.close());
  // Allow a person to submit a challenge, but never an account or purchase form.
  await context.addInitScript(() => {
    document.addEventListener("beforeinput", event => {
      if (event.target.matches("input[type=password],input[autocomplete=username]")) event.preventDefault();
    }, true);
    document.addEventListener("submit", event => {
      const form = event.target;
      if (!event.isTrusted || form.querySelector("input[type=password],input[autocomplete=username]") ||
          !form.querySelector('input[name*="captcha" i],input[id*="captcha" i],textarea[name*="captcha" i]')) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }, true);
  });

  let mainReady = false;
  let requests = 0;
  let documents = 0;
  let submitted = false;
  let lastNavigation = 0;
  await context.route("**/*", async route => {
    let response;
    try {
      const request = route.request();
      const url = new URL(request.url());
      if (ended || ++requests > 80 || request.frame() !== page.mainFrame() ||
          url.origin !== target.origin || url.username || url.password) return await route.abort();
      const main = request.isNavigationRequest();
      if (main) {
        const manual = await request.headerValue("sec-fetch-user") === "?1";
        if (url.href !== target.href || !["GET", "POST"].includes(request.method()) ||
            (documents > 0 && (!manual || Date.now() - lastNavigation < 2000)) ||
            (request.method() === "POST" && (!manual || submitted)) || ++documents > 4) return await route.abort();
        if (request.method() === "POST") submitted = true;
        mainReady = false;
        lastNavigation = Date.now();
      } else if (!config.staticAssets || request.method() !== "GET" ||
                 !["image", "stylesheet", "font", "script"].includes(request.resourceType()) ||
                 !(/\.(?:png|jpe?g|gif|svg|ico|webp|css|js|woff2?|ttf)$/i.test(url.pathname) ||
                   (request.resourceType() === "image" && /captcha/i.test(url.pathname + url.search)))) {
        return await route.abort();
      }
      // route.continue() follows redirects outside Playwright's route handler.
      // Fetch one response in this same context and reject redirects before a second request.
      response = await route.fetch({maxRedirects: 0, maxRetries: 0, timeout: 12000});
      const status = response.status();
      if (status === 429 || response.headers()["retry-after"]) {
        const wait = response.headers()["retry-after"] || "";
        const delay = /^\d{1,10}$/.test(wait) ? Number(wait) : Math.ceil((Date.parse(wait) - Date.now()) / 1000);
        return await finish({error: "rate", delay: Number.isFinite(delay) && delay >= 0 ? delay : 1800});
      }
      if ([401, 407, 451].includes(status)) return await finish({error: "auth"});
      if ((status >= 300 && status < 400) || Number(response.headers()["content-length"]) > config.limit) {
        if (main) return await finish({error: status < 300 ? "size" : "redirect"});
        return await route.abort();
      }
      if (main && ![200, 403].includes(status)) return await finish({error: "http"});
      if (main && !/^text\/html\b/i.test(response.headers()["content-type"] || "")) {
        return await finish({error: status === 403 ? "denied" : "layout"});
      }
      // Content-Length can be missing or describe a compressed representation.
      // Enforce the decoded size before the browser receives the response.
      // Playwright buffers route.fetch internally, so this is not a streaming
      // download cap; dispose that buffer as soon as each request is handled.
      if ((await response.body()).byteLength > config.limit) {
        if (main) return await finish({error: "size"});
        return await route.abort();
      }
      if (main) mainReady = status === 200;
      await route.fulfill({response});
    } catch {
      await route.abort().catch(() => {});
    } finally {
      await response?.dispose().catch(() => {});
    }
  });
  await page.goto(target.href, {timeout: 20000, waitUntil: "domcontentloaded"});
  if (page.url() !== target.href || ended) throw Error();
  input.once("line", async line => {
    try {
      if (JSON.parse(line).confirm !== true || page.url() !== target.href || !mainReady) {
        return await finish({error: "denied"});
      }
      const listing = await page.evaluate(captureTables, config.home);
      if (page.url() !== target.href || !mainReady || Buffer.byteLength(listing.tables || "") > config.limit) {
        return await finish({error: "layout"});
      }
      await finish(listing);
    } catch {
      await finish({error: "closed"});
    }
  });
  process.stdout.write('{"state":"waiting"}\n');
}

input.once("line", line => {
  try { run(JSON.parse(line)).catch(() => finish({error: "closed"})); }
  catch { void finish({error: "closed"}); }
});
input.once("close", () => void finish({error: "closed"}));
