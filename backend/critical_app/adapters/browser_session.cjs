// One headed, ephemeral context and one reviewed listing. The private pipe
// accepts only a startup descriptor and explicit confirmation. It never returns
// URLs, links, scripts, form contents, cookies, screenshots or request headers.
"use strict";
const readline = require("node:readline");
const https = require("node:https");
const tls = require("node:tls");
const { Transform, Writable } = require("node:stream");
const { pipeline } = require("node:stream/promises");
const { createGunzip, createInflate } = require("node:zlib");
const { performance } = require("node:perf_hooks");
const REQUEST_INTERVAL = 2000;
const FETCH_TIMEOUT = 12000;
const CERTIFICATE_ERRORS = new Set(["CERT_HAS_EXPIRED", "CERT_NOT_YET_VALID", "DEPTH_ZERO_SELF_SIGNED_CERT",
  "ERR_TLS_CERT_ALTNAME_INVALID", "SELF_SIGNED_CERT_IN_CHAIN", "UNABLE_TO_GET_ISSUER_CERT",
  "UNABLE_TO_GET_ISSUER_CERT_LOCALLY", "UNABLE_TO_VERIFY_LEAF_SIGNATURE"]);
let input;
let browser;
let ended = false;
let timer;
let activeFetch;

async function finish(message) {
  if (ended) return;
  ended = true;
  clearTimeout(timer);
  activeFetch?.abort();
  input.close();
  await browser?.close().catch(() => {});
  process.stdout.write(JSON.stringify(message) + "\n", () => process.exit(0));
}

class ResponseLimit extends Error {}

async function boundedBody(response, limit) {
  const length = Number(response.headers["content-length"]);
  if (length > limit) throw new ResponseLimit();
  const encoding = (response.headers["content-encoding"] || "identity").trim().toLowerCase();
  const decoders = [];
  if (encoding === "gzip") decoders.push(createGunzip());
  else if (encoding === "deflate") decoders.push(createInflate());
  else if (encoding !== "identity") throw new Error("Unsupported encoding");

  let received = 0;
  let decoded = 0;
  const chunks = [];
  await pipeline(response, new Transform({
    transform(chunk, _encoding, next) {
      received += chunk.length;
      if (received > limit) return next(new ResponseLimit());
      next(null, chunk);
    },
  }), ...decoders, new Writable({
    write(chunk, _encoding, next) {
      decoded += chunk.length;
      if (decoded > limit) return next(new ResponseLimit());
      chunks.push(chunk);
      next();
    },
  }));
  return Buffer.concat(chunks, decoded);
}

function publisherTrust(target, bundle) {
  if (!bundle) return {};
  if (target.hostname !== bundle.host || !bundle.pem || !tls.getCACertificates) {
    throw new Error("Publisher CA configuration unavailable");
  }
  return {ca: [...tls.getCACertificates("default"), bundle.pem]};
}

async function boundedFetch(url, options, postData, limit, main) {
  // Node's verified HTTPS client doesn't follow redirects. Keep its connection
  // and both representations of the response bounded before fulfilling Chrome.
  const response = await new Promise((resolve, reject) => {
    const request = https.request(url, { ...options, agent: false, rejectUnauthorized: true,
      maxHeaderSize: 32768 }, resolve);
    request.on("error", reject);
    request.end(postData);
  });
  const { headers, statusCode: status } = response;
  try {
    const readable = (status === 200 || main && status === 403) && !headers["retry-after"];
    const body = readable ? await boundedBody(response, limit) : undefined;
    for (const name of ["connection", "content-encoding", "content-length", "keep-alive", "transfer-encoding"]) {
      delete headers[name];
    }
    if (headers["set-cookie"]) headers["set-cookie"] = headers["set-cookie"].join("\n");
    return {status, headers, body};
  } finally {
    response.destroy();
  }
}

function responseRestriction(status, headers) {
  const wait = headers["retry-after"];
  const raw = typeof wait === "string" ? wait.trim() : "";
  const parsed = /^\d{1,10}$/.test(raw) ? Number(raw) : Math.ceil((Date.parse(raw) - Date.now()) / 1000);
  const delay = wait !== undefined || status === 429 ?
    (Number.isFinite(parsed) && parsed >= 0 ? parsed : 1800) : undefined;
  // A requested pause does not remove an authentication or legal restriction.
  if ([401, 407].includes(status)) return {error: "auth", status, delay};
  if (headers["cf-mitigated"]?.trim().toLowerCase() === "challenge") {
    return {error: "denied", status, delay, challenge: true};
  }
  if (status === 451 || status === 403 && delay !== undefined) return {error: "denied", status, delay};
  if (status === 429 || delay !== undefined) return {error: "rate", status, delay};
  return null;
}

function captureTables({home, count}) {
  const visible = (el) => el.getClientRects().length && getComputedStyle(el).visibility !== "hidden";
  const challenge = [...document.querySelectorAll('input[name*="captcha" i],input[id*="captcha" i],textarea[name*="captcha" i]')];
  if (challenge.some(visible)) return {error: "captcha"};
  const ids = home ? ["activeTenders", "activeCorrigendums"] : ["table"];
  let tables = "";
  for (const id of ids) {
    const matches = document.querySelectorAll("table#" + id);
    if (matches.length !== 1 || !visible(matches[0]) || matches[0].rows.length > (count ? 52 : 15)) return {error: "layout"};
    const table = document.createElement("table");
    table.id = id;
    if (count) table.setAttribute("data-published-count", String(count));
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

// Read only the exact public organisation count link selected by the operator.
// The session-derived URL never leaves this ephemeral helper.
function organisationSelection(organisation) {
  const table = document.querySelectorAll("table#table");
  if (table.length !== 1 || !table[0].getClientRects().length) return null;
  const text = cell => cell.innerText.replace(/\s+/g, " ").trim();
  const rows = Array.from(table[0].rows);
  if (JSON.stringify(Array.from(rows[0]?.cells || [], text)) !==
      JSON.stringify(["S.No", "Organisation Name", "Tender Count"])) return null;
  const matches = rows.slice(1).filter(row => row.cells.length === 3 && text(row.cells[1]) === organisation &&
    row.getClientRects().length && getComputedStyle(row).visibility === "visible");
  if (matches.length !== 1) return null;
  const cell = matches[0].cells[2];
  const anchors = cell.querySelectorAll("a[href]");
  if (anchors.length !== 1 || !anchors[0].getClientRects().length ||
      !/^[1-9][0-9]?$/.test(text(cell))) return null;
  const count = Number(text(cell));
  return count <= 50 ? {url: anchors[0].href, count} : null;
}

function reviewedOrganisationLink(entry, candidate, optionalSession = entry.hostname === "eprocure.gov.in") {
  if (candidate.origin !== entry.origin || candidate.pathname !== entry.pathname ||
      candidate.hash || candidate.username || candidate.password) return false;
  const q = candidate.searchParams;
  const keys = Array.from(q.keys());
  const expected = ["component", "page", "service", "sp"];
  if (!optionalSession || q.has("session")) expected.push("session");
  return keys.length === expected.length && expected.every(key => keys.filter(k => k === key).length === 1) &&
    /^\$DirectLink(?:_[0-9]{1,5})?$/.test(q.get("component") || "") &&
    q.get("page") === "FrontEndTendersByOrganisation" && q.get("service") === "direct" &&
    (!q.has("session") || q.get("session") === "T") && /^S[A-Za-z0-9+/=]{1,512}$/.test(q.get("sp") || "");
}

function explicitCaptcha(body) {
  return /<(?:input|textarea)\b[^>]*\s(?:id|name)\s*=\s*(?:"[^"]*captcha[^"]*"|'[^']*captcha[^']*'|[^\s>]*captcha[^\s>]*)/i
    .test(body.toString("utf8"));
}

async function run(config) {
  const { chromium } = require("../../../web/node_modules/playwright");
  const target = new URL(config.url);
  if (target.protocol !== "https:" || target.port || target.username || target.password || target.hash) throw Error();
  let trust;
  try { trust = publisherTrust(target, config.publisherCA); }
  catch { return finish({error: "tls"}); }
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
  let mainStatus = 0;
  let selected = null;
  let result = null;
  let fetchGate = Promise.resolve();
  // The robots preflight is made by the parent under this host's lease.
  let lastFetchFinished = performance.now();
  const updateSelection = async () => {
    if (!config.organisation || !mainReady || page.url() !== target.href) return;
    const navigation = documents;
    const choice = await page.evaluate(organisationSelection, config.organisation).catch(() => null);
    if (choice && documents === navigation && page.url() === target.href &&
        reviewedOrganisationLink(target, new URL(choice.url), config.optionalSession)) {
      selected = choice;
    }
  };
  page.on("domcontentloaded", () => { void updateSelection().catch(() => {}); });
  await context.route("**/*", async route => {
    let unlock;
    let main = false;
    try {
      const request = route.request();
      const url = new URL(request.url());
      if (ended || ++requests > 80 || request.frame() !== page.mainFrame() ||
          url.origin !== target.origin || url.username || url.password) return await route.abort();
      main = request.isNavigationRequest();
      const method = request.method();
      const headers = await request.allHeaders();
      let postData;
      if (main) {
        const manual = headers["sec-fetch-user"] === "?1";
        const followsCount = manual && !result && mainReady && page.url() === target.href &&
          method === "GET" && selected?.url === url.href;
        if (!(url.href === (result?.url || target.href) || followsCount) || documents >= 4 ||
            (documents > 0 && !manual) || !["GET", "POST"].includes(method)) return await route.abort();
        if (method === "POST") {
          postData = request.postDataBuffer();
          if (!manual || submitted || page.url() !== url.href || !postData || postData.length > 32768 ||
              headers.origin !== target.origin ||
              !/^application\/x-www-form-urlencoded(?:\s*;|$)/i.test(headers["content-type"] || "")) {
            return await route.abort();
          }
          submitted = true;
        }
        if (followsCount) result = selected;
        selected = null;
        documents++;
        mainReady = false;
      } else if (!config.staticAssets || method !== "GET" ||
                 !["image", "stylesheet", "font", "script"].includes(request.resourceType()) ||
                 !(/\.(?:png|jpe?g|gif|svg|ico|webp|css|js|woff2?|ttf)$/i.test(url.pathname) ||
                   (request.resourceType() === "image" && /captcha/i.test(url.pathname + url.search)))) {
        return await route.abort();
      }
      // The browser owns one host lease. Serialize even its static resources so
      // that no two publisher requests overlap inside that lease.
      const prior = fetchGate;
      fetchGate = new Promise(resolve => { unlock = resolve; });
      await prior;
      const remaining = REQUEST_INTERVAL - (performance.now() - lastFetchFinished);
      if (remaining > 0) await new Promise(resolve => setTimeout(resolve, Math.ceil(remaining)));
      if (ended) return await route.abort();
      const forwarded = { "user-agent": config.userAgent, "accept-encoding": "gzip, deflate" };
      for (const name of ["accept", "accept-language", "cookie", "sec-fetch-site", "sec-fetch-mode",
        "sec-fetch-user", "sec-fetch-dest"]) {
        if (headers[name]) forwarded[name] = headers[name];
      }
      if (postData) {
        forwarded["content-type"] = headers["content-type"];
        forwarded["content-length"] = postData.length;
        forwarded.origin = target.origin;
      }
      if (headers.referer) {
        const referer = new URL(headers.referer);
        if (referer.origin === target.origin) forwarded.referer = referer.origin + referer.pathname;
      }
      activeFetch = new AbortController();
      const response = await boundedFetch(url, {...trust, method, headers: forwarded,
        signal: AbortSignal.any([activeFetch.signal, AbortSignal.timeout(FETCH_TIMEOUT)])},
      postData, main ? config.limit : Math.min(config.limit, 512000), main);
      const { status, headers: responseHeaders, body } = response;
      const restriction = responseRestriction(status, responseHeaders);
      if (restriction) return await finish(restriction);
      if (main && status >= 300 && status < 400) return await finish({error: "redirect"});
      if (main && ![200, 403].includes(status)) return await finish({error: "http"});
      if (main && !/^text\/html\b/i.test(responseHeaders["content-type"] || "")) {
        return await finish(status === 403 ? {error: "denied", status} : {error: "layout"});
      }
      if (main && status === 403 && !explicitCaptcha(body)) return await finish({error: "denied", status});
      if (main) {
        mainReady = status === 200;
        mainStatus = status;
      }
      if (!body) return await route.abort();
      await route.fulfill({status, headers: responseHeaders, body});
    } catch (error) {
      if (main && error instanceof ResponseLimit) return await finish({error: "size"});
      if (main && CERTIFICATE_ERRORS.has(error.code)) return await finish({error: "tls"});
      await route.abort().catch(() => {});
    } finally {
      if (unlock) { activeFetch = undefined; lastFetchFinished = performance.now(); unlock(); }
    }
  });
  await page.goto(target.href, {timeout: 20000, waitUntil: "commit"});
  if (page.url() !== target.href || ended) throw Error();
  input.once("line", async line => {
    try {
      const expected = config.organisation ? result?.url : target.href;
      if (JSON.parse(line).confirm !== true) return await finish({error: "layout"});
      if (mainStatus === 403) return await finish({error: "captcha"});
      if (!expected || page.url() !== expected || !mainReady) return await finish({error: "layout"});
      const navigation = documents;
      const listing = await page.evaluate(captureTables, { home: config.home, count: result?.count });
      if (documents !== navigation || page.url() !== expected || !mainReady ||
          Buffer.byteLength(listing.tables || "") > config.limit) {
        return await finish({error: "layout"});
      }
      await finish(listing);
    } catch {
      await finish({error: "closed"});
    }
  });
  process.stdout.write('{"state":"waiting"}\n');
}

if (require.main === module) {
  input = readline.createInterface({input: process.stdin});
  input.once("line", line => {
    try { run(JSON.parse(line)).catch(() => finish({error: "closed"})); }
    catch { void finish({error: "closed"}); }
  });
  input.once("close", () => void finish({error: "closed"}));
}

module.exports = { boundedBody, boundedFetch, explicitCaptcha, publisherTrust, reviewedOrganisationLink, responseRestriction, ResponseLimit };
