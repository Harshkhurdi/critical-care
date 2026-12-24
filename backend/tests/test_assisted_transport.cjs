"use strict";

const assert = require("node:assert/strict");
const https = require("node:https");
const { EventEmitter } = require("node:events");
const { Readable } = require("node:stream");
const { test } = require("node:test");
const { deflateSync, gzipSync } = require("node:zlib");
const { boundedBody, boundedFetch, explicitCaptcha, reviewedOrganisationLink, responseRestriction, ResponseLimit } =
  require("../critical_app/adapters/browser_session.cjs");

function response(chunks, headers = {}) {
  return Object.assign(Readable.from(chunks), { headers });
}

test("caps encoded, decoded, and advertised response lengths", async () => {
  await assert.rejects(boundedBody(response([Buffer.alloc(10), Buffer.alloc(8)]), 16), ResponseLimit);
  const compressed = gzipSync(Buffer.alloc(8192));
  assert.ok(compressed.length < 128);
  await assert.rejects(boundedBody(response([compressed], {"content-encoding": "gzip"}), 128), ResponseLimit);
  await assert.rejects(boundedBody(response([], {"content-length": "129"}), 128), ResponseLimit);
});

test("accepts complete, bounded bodies and rejects an unreviewed encoding", async () => {
  const html = Buffer.from("<table>Public listing</table>");
  for (const [encoding, body] of [["identity", html], ["gzip", gzipSync(html)], ["deflate", deflateSync(html)]]) {
    assert.deepEqual(await boundedBody(response([body], {"content-encoding": encoding}), 128), html);
  }
  await assert.rejects(boundedBody(response([html], {"content-encoding": "br"}), 128));
  await assert.rejects(boundedBody(response([gzipSync(html).subarray(0, -4)], {"content-encoding": "gzip"}), 128));
});

test("makes one verified HTTPS request and leaves redirects unread", async t => {
  const url = new URL("https://hptenders.gov.in/nicgep/app");
  const stub = t.mock.method(https, "request", (target, options, opened) => {
    assert.equal(target, url);
    assert.equal(options.rejectUnauthorized, true);
    assert.equal(options.agent, false);
    const incoming = response([], { location: "https://example.invalid/" });
    const request = new EventEmitter();
    request.end = () => opened(Object.assign(incoming, {statusCode: 302}));
    return request;
  });
  const redirect = await boundedFetch(url, {method: "GET"}, undefined, 128, true);
  assert.equal(redirect.status, 302);
  assert.equal(redirect.body, undefined);
  assert.equal(stub.mock.callCount(), 1);
});

test("denied pages need an explicit CAPTCHA field and cannot rely on a generic challenge", () => {
  assert.ok(explicitCaptcha(Buffer.from('<input id="captchaText" maxlength="6">')));
  assert.ok(explicitCaptcha(Buffer.from("<textarea name='CaptchaAnswer'></textarea>")));
  assert.equal(explicitCaptcha(Buffer.from('<div>Access denied</div><script src="/challenge.js"></script>')), false);
});

test("organisation follow-up requires the exact reviewed origin and query shape", () => {
  const portal = new URL("https://hptenders.gov.in/nicgep/app?page=FrontEndTendersByOrganisation&service=page");
  const url = new URL("?component=%24DirectLink_6&page=FrontEndTendersByOrganisation&service=direct&session=T&sp=SFreshToken%3D", portal);
  assert.ok(reviewedOrganisationLink(portal, url));
  for (const value of [url.href + "&session=T", url.href + "#member", url.href.replace("hptenders.gov.in", "example.invalid"),
    url.href.replace("/nicgep/app", "/other"), url.href.replace("&session=T", ""),
    url.href.replace("FrontEndTendersByOrganisation", "WebCancelledTenderLists")]) {
    assert.equal(reviewedOrganisationLink(portal, new URL(value)), false);
  }
});


test("publisher access restrictions take precedence over Retry-After", () => {
  for (const [status, error] of [[401, "auth"], [407, "auth"], [451, "denied"], [403, "denied"], [429, "rate"]]) {
    assert.deepEqual(responseRestriction(status, {"retry-after": "180"}), {error, status, delay: 180});
  }
  assert.equal(responseRestriction(200, {}), null);
  assert.equal(responseRestriction(403, {}), null); // exact CAPTCHA inspection follows
  assert.equal(responseRestriction(429, {}).delay, 1800);
});

test("only the reviewed origin gets the pinned CA alongside the platform defaults", () => {
  const tls = require("node:tls");
  const { publisherTrust } = require("../critical_app/adapters/browser_session.cjs");
  const target = new URL("https://hptenders.gov.in/nicgep/app");
  const bundle = {host: target.hostname, pem: tls.rootCertificates[0]};
  assert.deepEqual(publisherTrust(target, null), {});
  assert.deepEqual(publisherTrust(target, bundle).ca, [...tls.getCACertificates("default"), bundle.pem]);
  assert.throws(() => publisherTrust(new URL("https://other.invalid/"), bundle));
});

test("a protected challenge is never treated as a manually solvable listing", () => {
  for (const status of [200, 403, 503]) {
    assert.deepEqual(responseRestriction(status, {"cf-mitigated": "Challenge", "retry-after": "120"}),
      {error: "denied", status, delay: 120, challenge: true});
  }
});

test("reviewed optional session count links reject blank, foreign and repeated parameters", () => {
  const portal = new URL("https://hptenders.gov.in/nicgep/app?page=FrontEndTendersByOrganisation&service=page");
  const link = new URL("?component=%24DirectLink&page=FrontEndTendersByOrganisation&service=direct&sp=SCurrent", portal);
  assert.ok(reviewedOrganisationLink(portal, link, true));
  for (const extra of ["&session=", "&session=X", "&session=T&session=T", "&other=T"]) {
    assert.equal(reviewedOrganisationLink(portal, new URL(link.href + extra), true), false);
  }
  assert.equal(reviewedOrganisationLink(portal, new URL(link.href.replace("hptenders", "other")), true), false);
});
