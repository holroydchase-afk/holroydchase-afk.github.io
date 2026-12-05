// Polish checks (WEB-R2, R3, R5, R6, R7, R8, R10, WEB-CX1): what a visitor sees in a real browser, phone and laptop, light and dark.
// Plain node + playwright, same shape as test_product_pages.mjs: its own static server, a made-up stand-in for the
// product demos (they live in other repos), external hosts blocked.
// Run: node tools/test_polish.mjs   (exit 1 on any failure)
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const MIME = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp", ".woff2": "font/woff2", ".jpg": "image/jpeg" };
const DEMOS = ["/hearth/", "/ccwatts/"];
const STUB = `<!doctype html><meta name=viewport content="width=device-width,initial-scale=1"><body style="margin:0"><main id="app">stub app</main>`;
const server = http.createServer((req, res) => {
  const p = decodeURIComponent(new URL(req.url, "http://x").pathname);
  if (DEMOS.some(d => p === d || p === d + "index.html")) { res.writeHead(200, { "content-type": "text/html" }); return res.end(STUB); }
  let f = path.join(ROOT, p);
  if (!f.startsWith(ROOT)) { res.writeHead(403); return res.end(); }
  if (fs.existsSync(f) && fs.statSync(f).isDirectory()) f = path.join(f, "index.html");
  if (!fs.existsSync(f)) { res.writeHead(404); return res.end("nf"); }
  res.writeHead(200, { "content-type": MIME[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});
await new Promise(r => server.listen(0, "127.0.0.1", r));
const BASE = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch();
const results = [];
async function check(name, fn) {
  try { const note = await fn(); results.push([name, true]); console.log("PASS " + name + (note ? "\n     note: " + note : "")); }
  catch (e) { results.push([name, false]); console.log("FAIL " + name + "\n     " + e.message.replace(/https?:\S+/g, "").split("\n").join("\n     ")); }
}
const ok = (c, m) => { if (!c) throw new Error(m); };

async function open(url, width, theme) {
  const ctx = await browser.newContext({ viewport: { width, height: width < 600 ? 812 : 800 }, colorScheme: theme === "dark" ? "dark" : "light" });
  await ctx.route("**/*", r => (new URL(r.request().url()).hostname === "127.0.0.1" ? r.continue() : r.abort()));
  const page = await ctx.newPage();
  await page.goto(BASE + url + (theme ? "?theme=" + theme : ""), { waitUntil: "load" });
  await page.waitForTimeout(400);
  if (theme) ok(await page.evaluate(() => document.documentElement.dataset.theme) === theme, `${url}: ${theme} theme not applied`);
  return { ctx, page };
}
const WIDTHS = [375, 1280], THEMES = ["light", "dark"];

// WEB-R2: opening "What I built" on the Hearth page must not push a screenshot past the edge of the window.
for (const width of WIDTHS) {
  await check(`WEB-R2 family-photos.html at ${width}: with "What I built" open, no gallery image runs past the window and the page has no sideways scroll`, async () => {
    const { ctx, page } = await open("/family-photos.html", width);
    const opened = await page.evaluate(() => {
      const d = [...document.querySelectorAll("details")].find(x => x.querySelector("summary")?.textContent.trim() === "What I built");
      if (!d) return false;
      d.open = true; return true;
    });
    ok(opened, 'no "What I built" section on the page');
    await page.waitForTimeout(300);
    const m = await page.evaluate(() => {
      const vw = document.documentElement.clientWidth;
      const imgs = [...document.querySelectorAll(".gallery img, .gallery-wide img")].map(i => ({ src: i.getAttribute("src"), right: Math.round(i.getBoundingClientRect().right * 10) / 10 }));
      return { vw, imgs, over: document.documentElement.scrollWidth - document.documentElement.clientWidth };
    });
    ok(m.imgs.length > 0, "no .gallery or .gallery-wide images found");
    const past = m.imgs.filter(i => i.right > m.vw);
    ok(past.length === 0, `${past.length} of ${m.imgs.length} images end past the ${m.vw}px window: ` + past.map(i => `${i.src} right=${i.right}`).join(", "));
    ok(m.over === 0, `page scrolls sideways by ${m.over}px (scrollWidth - clientWidth)`);
    await ctx.close();
  });
}

// The hero background ("constellation"): hero-bg.js draws on a canvas (#fx) inside .topfx / #hero. FX_STATE runs in
// the page and says what a visitor gets: which of those canvases can be seen, and how many of their pixels are painted.
const FX_STATE = `(() => {
  const seen = e => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 && (e.checkVisibility ? e.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }) : getComputedStyle(e).display !== "none"); };
  const painted = cv => {
    if (!cv.width || !cv.height) return 0;
    const g = cv.getContext("2d"); if (!g) return -1; // not a 2D canvas: can't be read, counted as painted
    const d = g.getImageData(0, 0, cv.width, cv.height).data; let n = 0;
    for (let i = 3; i < d.length; i += 4) if (d[i]) n++;
    return n;
  };
  const cvs = [...new Set(document.querySelectorAll(".topfx canvas, #hero canvas, .fxpage canvas, canvas#fx"))];
  return cvs.map(cv => ({ id: cv.id || "(no id)", seen: seen(cv), w: cv.width, h: cv.height, painted: painted(cv), display: getComputedStyle(cv).display }));
})()`;

// WEB-R3 (Chase, Dec 4): a soft fade behind the hero text, so the constellation sits behind it. A gradient, never a blur.
// Changed on purpose for WEB-CX1 (Chase, Dec 4: "Remove constellation for now"): the fade exists to cover the
// constellation, so it is required only while the constellation is on. When a constellation canvas can be seen on the
// page, .topfx::after must paint the radial-gradient fade. When none can be seen, the fade may be there or not.
// A backdrop-filter is never allowed, on or off.
for (const file of ["index.html", "agents.html"]) for (const theme of THEMES) for (const width of WIDTHS) {
  await check(`WEB-R3 ${file} ${theme} at ${width}: when the constellation is on, .topfx::after paints a radial-gradient fade; never a backdrop-filter`, async () => {
    const { ctx, page } = await open("/" + file, width, theme);
    await page.waitForTimeout(600);
    const fxOn = (await page.evaluate(FX_STATE)).some(c => c.seen);
    const has = await page.locator(".topfx").count() >= 1;
    const s = has ? await page.$eval(".topfx", e => { const c = getComputedStyle(e, "::after"); return { content: c.content, bg: c.backgroundImage, bf: c.backdropFilter || c.webkitBackdropFilter || "none" }; }) : null;
    if (s) ok(s.bf === "none", `.topfx::after has backdrop-filter ${s.bf}`);
    if (fxOn) {
      ok(has, "the constellation is on but there is no .topfx block on the page");
      ok(s.content !== "none" && s.content !== "normal", `the constellation is on but .topfx::after is not drawn (content: ${s.content})`);
      ok(s.bg.includes("radial-gradient"), `the constellation is on but .topfx::after background-image is "${s.bg}", want a radial-gradient`);
    }
    await ctx.close();
    return fxOn ? "constellation on: fade required and present" : "constellation off: fade not required";
  });
}

// WEB-CX1 (Chase, Dec 4: "Remove constellation for now"): the hero background is off on the two pages that draw it,
// phone and laptop, light and dark. Checked 1.5s after load: no constellation canvas can be seen, none has a painted
// pixel, and nothing keeps asking for animation frames. The frame count is taken from 2.6s to 3.6s after load, once the
// home page's one-time number count-up (0.9s to 2.1s) is over; an idle page asks for none, the constellation about 60.
// Not covered: ?fx=<mode> in the address, reduced motion, a canvas that is not 2D (counted as painted).
for (const file of ["index.html", "agents.html"]) for (const theme of THEMES) for (const width of WIDTHS) {
  await check(`WEB-CX1 ${file} ${theme} at ${width}: no constellation canvas is visible or painted, and no animation loop is running`, async () => {
    const ctx = await browser.newContext({ viewport: { width, height: width < 600 ? 812 : 800 }, colorScheme: theme });
    await ctx.route("**/*", r => (new URL(r.request().url()).hostname === "127.0.0.1" ? r.continue() : r.abort()));
    await ctx.addInitScript(() => {
      const raf = window.requestAnimationFrame.bind(window);
      window.__raf = [];
      window.requestAnimationFrame = cb => { window.__raf.push(performance.now()); return raf(cb); };
    });
    const page = await ctx.newPage();
    await page.goto(BASE + "/" + file + "?theme=" + theme, { waitUntil: "load" });
    ok(await page.evaluate(() => document.documentElement.dataset.theme) === theme, `${file}: ${theme} theme not applied`);
    await page.waitForTimeout(1500);
    const cvs = await page.evaluate(FX_STATE);
    await page.waitForTimeout(1100);
    const from = await page.evaluate(() => performance.now());
    await page.waitForTimeout(1000);
    const frames = await page.evaluate(t => window.__raf.filter(x => x >= t).length, from);
    const problems = [];
    for (const c of cvs) {
      if (c.seen) problems.push(`canvas#${c.id} is visible (${c.w}x${c.h}, display ${c.display}); it must be gone, display:none or zero-size`);
      if (c.painted) problems.push(`canvas#${c.id} has ${c.painted < 0 ? "a non-2D context that cannot be read" : c.painted + " painted pixels"}; want none`);
    }
    if (frames > 2) problems.push(`the page asked for ${frames} animation frames in one idle second (2.6s to 3.6s after load); an animation loop is still running`);
    ok(problems.length === 0, problems.join("\n"));
    await ctx.close();
  });
}

// WEB-CX1 guard: switching the constellation off changes nothing else a visitor reads. Passes before and after.
for (const theme of THEMES) for (const width of WIDTHS) {
  await check(`WEB-CX1 guard, ${theme} at ${width}: the home h1, both timeline items and the "Currently building" sentence are visible, and the agents h1 is visible; no sideways scroll`, async () => {
    for (const file of ["index.html", "agents.html"]) {
      const { ctx, page } = await open("/" + file, width, theme);
      await page.waitForTimeout(1100);
      const m = await page.evaluate(() => {
        const seen = e => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 && e.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }); };
        const h1 = [...document.querySelectorAll("h1")];
        const items = [...document.querySelectorAll("#impact ol.jr > li")];
        return { h1: h1.length, h1Seen: h1.length === 1 && seen(h1[0]) && h1[0].textContent.trim().length > 0, items: items.length, itemsSeen: items.filter(seen).length,
          second: items[1] ? items[1].textContent.replace(/\s+/g, " ") : "", over: document.documentElement.scrollWidth - document.documentElement.clientWidth };
      });
      ok(m.h1 === 1 && m.h1Seen, `${file}: the h1 is not visible (found ${m.h1})`);
      ok(m.over === 0, `${file}: page scrolls sideways by ${m.over}px`);
      if (file === "index.html") {
        ok(m.items === 2 && m.itemsSeen === 2, `index.html: want 2 visible timeline items, found ${m.items} (${m.itemsSeen} visible)`);
        ok(m.second.includes("Currently building: Building Blocks"), 'index.html: the second timeline item lost its "Currently building" sentence');
      }
      await ctx.close();
    }
  });
}

// WEB-R5: the Contact section's Resume link must be readable (4.5:1) in both themes, coloured by the stylesheet.
// Colours are resolved by painting them on a canvas, so any CSS colour format and see-through layers are handled.
// Not covered: a background image or gradient behind the link (only background colours are composited).
for (const theme of THEMES) {
  await check(`WEB-R5 index.html ${theme}: Contact "Resume" link text is 4.5:1 or better against its background, with no inline colour`, async () => {
    const { ctx, page } = await open("/index.html", 1280, theme);
    const link = page.locator("#contact a", { hasText: /^\s*Resume\s*$/ });
    ok(await link.count() === 1, `expected one Resume link in #contact, found ${await link.count()}`);
    const m = await link.evaluate(a => {
      const cv = document.createElement("canvas"); cv.width = cv.height = 1;
      const g = cv.getContext("2d", { willReadFrequently: true });
      const px = () => [...g.getImageData(0, 0, 1, 1).data].slice(0, 3);
      const paint = c => { g.fillStyle = "#000"; g.fillStyle = c; g.fillRect(0, 0, 1, 1); };
      const chain = []; for (let e = a; e; e = e.parentElement) chain.unshift(e);
      paint("#fff"); for (const e of chain) paint(getComputedStyle(e).backgroundColor);
      const bg = px(); paint(getComputedStyle(a).color); const fg = px();
      const lum = c => { const [r, gg, b] = c.map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * gg + 0.0722 * b; };
      const [hi, lo] = [lum(fg), lum(bg)].sort((x, y) => y - x);
      return { fg, bg, ratio: (hi + 0.05) / (lo + 0.05), style: a.getAttribute("style") || "" };
    });
    ok(!/(^|;)\s*(color|background(-color)?)\s*:/i.test(m.style), `inline style sets a colour: style="${m.style}"`);
    ok(m.ratio >= 4.5, `contrast ${m.ratio.toFixed(2)}:1 (text rgb(${m.fg}) on rgb(${m.bg})), want 4.5:1`);
    await ctx.close();
  });
}

// WEB-R6: on a 375px phone the theme button stays inside the window.
await check("WEB-R6 index.html at 375: the theme button's right edge is inside the window", async () => {
  const { ctx, page } = await open("/index.html", 375);
  ok(await page.isVisible("#tog"), "theme button not visible");
  const r = await page.$eval("#tog", e => { const b = e.getBoundingClientRect(); return { left: b.left, right: b.right }; });
  ok(r.right <= 375, `theme button runs from ${r.left} to ${r.right}, window is 375 wide`);
  ok(r.left >= 0, `theme button starts at ${r.left}`);
  await ctx.close();
});

// The three small demos served from this repo. demo-bar.js draws the standard header (#site-bar) on each.
const DEMO_PAGES = ["/demo/font-tester/", "/demo/fruit-palettes/", "/demo/share-start-tester/"];
// Contrast helpers run in the page: colours are painted on a canvas, so any CSS colour format works.
const COLOUR_TOOLS = `(() => {
  const cv = document.createElement("canvas"); cv.width = cv.height = 1;
  const g = cv.getContext("2d", { willReadFrequently: true });
  const px = () => [...g.getImageData(0, 0, 1, 1).data].slice(0, 3);
  const paint = c => { g.fillStyle = "#000"; g.fillStyle = c; g.fillRect(0, 0, 1, 1); };
  const rgb = c => { paint("#fff"); paint(c); return px(); };
  const lum = c => { const [r, gg, b] = c.map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * gg + 0.0722 * b; };
  const onWhite = c => 1.05 / (lum(c) + 0.05);
  return { rgb, onWhite };
})()`;

// WEB-R7: on the demo pages the injected header fits the window: theme button inside it, name not against the edge.
for (const url of DEMO_PAGES) for (const width of WIDTHS) {
  await check(`WEB-R7 ${url} at ${width}: the header's theme button ends inside the window and its first item starts 16px or more from the left`, async () => {
    const { ctx, page } = await open(url, width);
    await page.waitForSelector("#site-bar", { state: "attached", timeout: 5000 }).catch(() => {});
    ok(await page.locator("#site-bar").count() === 1, "no injected header (#site-bar) on the page");
    await page.waitForTimeout(300);
    const m = await page.evaluate(() => {
      const bar = document.querySelector("#site-bar");
      const seen = e => { const b = e.getBoundingClientRect(), c = getComputedStyle(e); return b.width > 0 && b.height > 0 && c.visibility !== "hidden" && c.display !== "none"; };
      const box = e => { const b = e.getBoundingClientRect(); return { left: Math.round(b.left * 10) / 10, right: Math.round(b.right * 10) / 10 }; };
      const tog = bar.querySelector("button.thm");
      const first = [...bar.querySelectorAll("a,button")].find(seen);
      return { vw: window.innerWidth, tog: tog && seen(tog) ? box(tog) : null, first: first ? { ...box(first), what: (first.getAttribute("aria-label") || first.textContent).trim().slice(0, 40) } : null };
    });
    ok(m.tog, "theme button not visible in the header");
    ok(m.first, "no visible link or button in the header");
    const problems = [];
    if (m.tog.right > m.vw) problems.push(`theme button runs from ${m.tog.left} to ${m.tog.right}, window is ${m.vw} wide`);
    if (m.first.left < 16) problems.push(`first header item ("${m.first.what}") starts at ${m.first.left}px, want 16 or more`);
    ok(problems.length === 0, problems.join("\n"));
    await ctx.close();
  });
}

// WEB-R8: a visitor in dark theme who prints the resume gets dark text on white paper, with readable links.
await check("WEB-R8 resume.html dark theme, printed: white page, dark body text, header links 4.5:1 or better on white", async () => {
  const { ctx, page } = await open("/resume.html", 1280, "dark");
  await page.emulateMedia({ media: "print" });
  await page.waitForTimeout(200);
  const m = await page.evaluate(tools => {
    const { rgb, onWhite } = eval(tools);
    const cs = e => getComputedStyle(e);
    const over = (...layers) => { const cv = document.createElement("canvas"); cv.width = cv.height = 1; const g = cv.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, 1, 1); for (const c of layers) { g.fillStyle = "rgba(0,0,0,0)"; g.fillStyle = c; g.fillRect(0, 0, 1, 1); } return [...g.getImageData(0, 0, 1, 1).data].slice(0, 3); };
    const page = over(cs(document.documentElement).backgroundColor, cs(document.body).backgroundColor);
    const text = ["body", ".resume h1", ".resume p:not(.eyebrow):not(.lede):not(.contact)", ".resume h2", ".resume .job h3"].map(sel => {
      const e = document.querySelector(sel); if (!e) return { sel, missing: true };
      const c = rgb(cs(e).color); return { sel, c, ratio: onWhite(c) };
    });
    const links = [...document.querySelectorAll(".resume .contact a")].map(a => { const c = rgb(cs(a).color); return { text: a.textContent.trim(), c, ratio: onWhite(c) }; });
    return { page, text, links, bgImg: cs(document.body).backgroundImage };
  }, COLOUR_TOOLS);
  const problems = [];
  if (m.page.join() !== "255,255,255") problems.push(`page background prints as rgb(${m.page}), want rgb(255,255,255)`);
  if (m.bgImg !== "none") problems.push(`body has a background image in print: ${m.bgImg.slice(0, 60)}`);
  for (const t of m.text) {
    if (t.missing) problems.push(`nothing matches ${t.sel}`);
    else if (t.ratio < 4.5) problems.push(`${t.sel} text prints as rgb(${t.c}), ${t.ratio.toFixed(2)}:1 on white, want dark text (4.5:1 or better)`);
  }
  if (m.links.length < 2) problems.push(`expected the LinkedIn and site links in the resume's contact line, found ${m.links.length}`);
  for (const l of m.links) if (l.ratio < 4.5) problems.push(`link "${l.text}" prints as rgb(${l.c}), ${l.ratio.toFixed(2)}:1 on white, want 4.5:1`);
  ok(problems.length === 0, problems.join("\n"));
  await ctx.close();
});

// WEB-R10 (browser half): the first focusable thing on the page is a skip link that goes to real content, and it shows
// when it has focus. check_site.py covers the static pages; the demos are here because their header is drawn by script.
// building.html and agents.html are here too, to prove the link can be seen once it is focused.
for (const url of ["/building.html", "/agents.html", ...DEMO_PAGES]) {
  await check(`WEB-R10 ${url}: the first focusable element is a skip link to content on the page, visible when focused`, async () => {
    const { ctx, page } = await open(url, 1280);
    if (url.startsWith("/demo/")) await page.waitForSelector("#site-bar", { state: "attached", timeout: 5000 }).catch(() => {});
    await page.waitForTimeout(300);
    const m = await page.evaluate(() => {
      const el = [...document.body.querySelectorAll("a[href],button,input,select,textarea,summary,iframe,[tabindex]")].find(e =>
        !e.disabled && !e.closest("[hidden]") && e.type !== "hidden" && e.tabIndex >= 0 && getComputedStyle(e).display !== "none" && getComputedStyle(e).visibility !== "hidden");
      if (!el) return null;
      const href = el.getAttribute("href") || "";
      let target = null; try { target = href.startsWith("#") && href.length > 1 ? document.querySelector(href) : null; } catch (e) {}
      el.focus();
      const b = el.getBoundingClientRect();
      return { tag: el.tagName.toLowerCase(), href, text: el.textContent.trim().slice(0, 40), target: !!target, inBar: !!(target && target.closest("#site-bar, header.site")),
        focused: document.activeElement === el, box: { left: b.left, top: b.top, right: b.right, bottom: b.bottom, w: b.width, h: b.height }, vw: window.innerWidth, vh: window.innerHeight };
    });
    ok(m, "nothing focusable on the page");
    ok(m.tag === "a" && m.href.startsWith("#") && m.href.length > 1, `first focusable element is <${m.tag}${m.href ? ` href="${m.href}"` : ""}> "${m.text}", not a skip link`);
    ok(m.target, `skip link points at ${m.href}, which is not on the page`);
    ok(!m.inBar, `skip link points at ${m.href}, which is inside the header`);
    ok(m.focused, "skip link did not take focus");
    ok(m.box.w > 1 && m.box.h > 1 && m.box.left >= 0 && m.box.top >= 0 && m.box.right <= m.vw && m.box.bottom <= m.vh, `focused skip link is not on screen: ${JSON.stringify(m.box)}`);
    await ctx.close();
  });
}

await browser.close();
server.close();
const failed = results.filter(r => !r[1]);
console.log(`\n${results.length - failed.length}/${results.length} passed`);
process.exit(failed.length ? 1 : 0);
