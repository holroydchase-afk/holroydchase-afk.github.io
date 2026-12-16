"""Offline checks for the built site. Run: python3 tools/check_site.py

Runs in site-checks.yml after build.py. Each check prints what it found and the
script exits 1 if any check fails, so a page can't ship without a title,
description, canonical URL, one h1, image alt text, a sitemap entry, or with an
email address or phone number in it.
"""
import pathlib
import re
import shutil
import subprocess
import tempfile
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = "https://chaseholroyd.com/"
# 404 is served for missing paths and is not a page to index.
# studio.html and pm-tools.html are hidden "moved" stubs (Chase, Nov 18); they stay out of the sitemap.
NOT_INDEXED = {"404.html", "studio.html", "pm-tools.html", "about.html", "energy-scanner.html", "charlie.html", "crew-clock.html", "role-radar.html"}
# Root-absolute links that point at another repo's Pages site, not a file here.
OTHER_REPO_SITES = ("/ccwatts/", "/energy-scanner/", "/role-radar/", "/pm-tools/", "/crew-clock/", "/charlie/", "/websites/", "/Hearth/", "/hearth/", "/building-blocks/")

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}")
# The one public address (Chase, Nov 4 and Nov 13): it may appear on pages; no others.
ALLOWED_EMAILS = {"hello@chaseholroyd.com"}
PHONE = re.compile(r"(?<![\d.])\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?!\d)")


def pages():
    return sorted(p for p in ROOT.glob("*.html"))


def check_head(failures):
    for page in pages():
        html = page.read_text()
        name = page.name
        if not re.search(r"<title>[^<]+</title>", html):
            failures.append(f"{name}: no <title>")
        if not re.search(r'<meta name="description" content="[^"]+"', html):
            failures.append(f"{name}: no meta description")
        if len(re.findall(r"<h1[\s>]", html)) != 1:
            failures.append(f"{name}: needs exactly one <h1>")
        if name in NOT_INDEXED:
            if '<meta name="robots" content="noindex">' not in html:
                failures.append(f"{name}: should carry noindex so search engines skip it")
            continue
        canon = re.search(r'<link rel="canonical" href="([^"]+)"', html)
        want = SITE if name == "index.html" else SITE + name
        if not canon or canon.group(1) != want:
            failures.append(f"{name}: canonical should be {want}")


def check_images(failures):
    for page in pages():
        for tag in re.findall(r"<img\b[^>]*>", page.read_text()):
            if "alt=" not in tag:
                failures.append(f"{page.name}: <img> without alt: {tag[:80]}")
            if "width=" not in tag or "height=" not in tag:
                failures.append(f"{page.name}: <img> without width and height (layout shift): {tag[:80]}")


def check_root_links(failures):
    for page in pages():
        for href in re.findall(r'(?:href|src)="(/[^"#?]*)', page.read_text()):
            if href == "/" or href.startswith(OTHER_REPO_SITES):
                continue
            target = ROOT / href.lstrip("/")
            if href.endswith("/"):
                target = target / "index.html"
            if not target.exists():
                failures.append(f"{page.name}: root link to missing file {href}")


def check_sitemap(failures):
    sitemap = (ROOT / "sitemap.xml").read_text()
    for page in pages():
        if page.name in NOT_INDEXED:
            continue
        want = SITE if page.name == "index.html" else SITE + page.name
        if f"<loc>{want}</loc>" not in sitemap:
            failures.append(f"sitemap.xml: missing {want}")


def check_no_contact_details(failures):
    files = pages() + [ROOT / "sitemap.xml", ROOT / "robots.txt"]
    for f in files:
        text = f.read_text()
        for m in EMAIL.findall(text):
            # Image and font filenames like name@2x.png aren't addresses.
            if m not in ALLOWED_EMAILS and not re.search(r"\.(png|webp|jpg|svg|woff2?)$", m):
                failures.append(f"{f.name}: email address on a public page: {m}")
        for m in PHONE.findall(text):
            failures.append(f"{f.name}: phone number on a public page: {m}")


def check_deploy_allowlist(failures):
    """Every top-level file a page links to must be copied by pages.yml."""
    cp = re.search(r"cp -r ([^\n]+) _site/", (ROOT / ".github/workflows/pages.yml").read_text())
    shipped = cp.group(1).split() if cp else []
    for page in pages():
        for href in re.findall(r'(?:href|src)="([^"#?]+)', page.read_text()):
            if href.startswith(("/", "..", "'")) or re.match(r"[a-z]+:", href):
                continue  # a leading ' is a link built in page script, not a file
            top = href.split("/")[0]
            if top.endswith(".html") and "*.html" in shipped:
                continue
            if top and top not in shipped:
                failures.append(f"{page.name}: links {href}, but pages.yml doesn't deploy {top}")


def check_no_third_party_loads(failures):
    """Nothing loads from another host (Chase, Nov 19: Safari showed "Reduce Protections"). Fonts are self-hosted in
    assets/fonts; links to LinkedIn and GitHub are ordinary <a> links and fine."""
    from html.parser import HTMLParser

    own = ("https://chaseholroyd.com", "http://localhost")
    loaders = {"link", "script", "img", "iframe", "source", "video", "audio", "embed", "object", "track"}

    class Loads(HTMLParser):
        def __init__(self):
            super().__init__()
            self.urls = []

        def handle_starttag(self, tag, attrs):
            for name, value in attrs:
                value = (value or "").strip()
                if tag in loaders and name in ("href", "src", "srcset", "data") and value.startswith(("http://", "https://", "//")):
                    self.urls.append(value)
                if tag == "link" and name == "rel" and value.lower() in ("preconnect", "dns-prefetch"):
                    self.urls.append("preconnect")

    for path in list(pages()) + sorted((ROOT / "assets").glob("*.css")):
        text = re.sub(r"base64,[A-Za-z0-9+/=]+", "", path.read_text())
        if path.suffix == ".html":
            parser = Loads()
            parser.feed(text)
            for url in parser.urls:
                if url == "preconnect":
                    failures.append(f"{path.name}: preconnect to another host")
                elif not url.startswith(own):
                    failures.append(f"{path.name}: loads {url[:60]} from another host (self-host it or remove it)")
        for url in re.findall(r"url\(\s*[\"']?((?:https?:)?//[^)\"']+)", text, flags=re.I):
            if not url.startswith(own):
                failures.append(f"{path.name}: CSS loads {url[:60]} from another host")


PRODUCT_PAGES = {"family-photos.html": "/hearth/",
                 "ccwatts.html": "/ccwatts/"}
PHONE_PRODUCTS = {"family-photos.html"}
HEADER_LINKS = ["Case studies", "Building", "Agents", "Resume", "Contact"]


def check_uniform(failures):
    """WEB-M14: one page system. Every page carries the standard header; every product page is the one template."""
    for page in pages():
        if page.name == "404.html":
            continue
        t = page.read_text()
        if 'http-equiv="refresh"' in t:
            continue  # a moved-page stub
        nav = re.search(r'<nav aria-label="Main">(.*?)</nav>', t, re.S)
        labels = re.findall(r">([^<]+)</a>", nav.group(1)) if nav else []
        if labels != HEADER_LINKS:
            failures.append(f"{page.name}: header nav must be {HEADER_LINKS}, found {labels} (UNI-1)")
        if 'id="tog"' not in t:
            failures.append(f"{page.name}: the standard header's theme button is missing (UNI-1)")
    for name, demo in PRODUCT_PAGES.items():
        t = (ROOT / name).read_text()
        if f'data-demo="{demo}"' not in t or "<iframe" not in t:
            failures.append(f"{name}: product page must embed its demo at {demo} (UNI-2)")
        for control in ("data-reload", f'href="/try/{demo.strip("/")}.html">Open full page', ">Code &#8599;</a>"):
            if control not in t:
                failures.append(f"{name}: demo control missing: {control} (UNI-2)")
        want = "is-phone" if name in PHONE_PRODUCTS else "is-browser"
        if want not in t:
            failures.append(f"{name}: demo must sit in a {'phone' if name in PHONE_PRODUCTS else 'browser'} frame (UNI-3)")
        if 'href="/building.html"' not in t:
            failures.append(f"{name}: needs the one back link to Building (UNI-4)")
    for name, demo in PRODUCT_PAGES.items():
        f = ROOT / "try" / f"{demo.strip('/')}.html"
        t = f.read_text() if f.exists() else ""
        if f'data-demo="{demo}"' not in t or 'id="tog"' not in t or "noindex" not in t:
            failures.append(f"try/{demo.strip('/')}.html: full-screen page needs the header, the demo at {demo} and noindex (UNI-7)")
    # No page sends a visitor past the product page to a raw demo address (the demo opens inside the product page).
    raw = re.compile(r'href="(?:https://chaseholroyd\.com)?/(hearth|energy-scanner|crew-clock|charlie|role-radar|ccwatts)/"')
    for page in pages():
        if page.name in PRODUCT_PAGES:
            continue
        if raw.search(page.read_text()):
            failures.append(f"{page.name}: links straight to a raw demo; link the product page instead (UNI-5)")
    # The demo header script draws the same links as the page header.
    js = (ROOT / "assets/demo-bar.js").read_text()
    for label in HEADER_LINKS:
        if f">{label}</a>" not in js:
            failures.append(f"assets/demo-bar.js: standard header link missing: {label} (UNI-6)")
    if 'window.top !== window.self' not in js:
        failures.append("assets/demo-bar.js: must stay out of the way inside the product page frame (UNI-6)")
    # Hearth demo chip (Hearth PR 229): Hearth path only, accessible, talks to the demo by the agreed events.
    for needle in ('/^\\/hearth(\\/|$)/', 'aria-label", "Demo info"', 'aria-haspopup", "dialog"', 'aria-expanded',
                   'Event("hearth-demo-drawer")', '"hearth-demo-drawer-state"', 'e.detail.open'):
        if needle not in js:
            failures.append(f"assets/demo-bar.js: Hearth demo chip contract missing {needle} (UNI-14)")


def check_scoreboard(failures):
    """The Studio page's agent scoreboard shows every row of tools/scoreboard.json, with a source and date."""
    import json
    data = json.loads((ROOT / "tools/scoreboard.json").read_text())
    page = (ROOT / "studio.html").read_text()
    if "http-equiv=\"refresh\"" in page:
        return  # the Studio page is hidden for now; the scoreboard data stays in tools/scoreboard.json
    if 'class="scoreboard"' not in page:
        failures.append("studio.html: no agent scoreboard table")
    for row in data["evals"]:
        cells = re.search(rf"<tr><th scope=\"row\">{re.escape(row['agent'])}</th><td>{re.escape(row['task'])}</td>(.*?)</tr>", page)
        if not cells:
            failures.append(f"studio.html: scoreboard is missing {row['agent']}: {row['task']}")
        elif f"{row['with']}/{row['runs']}" not in cells.group(1) or f"{row['without']}/{row['runs']}" not in cells.group(1):
            failures.append(f"studio.html: {row['agent']} scores don't match tools/scoreboard.json")
    if data["as_of"] not in page or not data.get("source"):
        failures.append("studio.html: scoreboard needs its date and a source")


def _section(html, sid):
    """The HTML of the element carrying id=sid, up to its matching close tag."""
    m = re.search(rf'<(\w+)\b[^>]*\bid="{re.escape(sid)}"[^>]*>', html)
    if not m:
        return None
    tag, depth, pos = m.group(1), 1, m.end()
    for t in re.finditer(rf"<(/?){tag}\b[^>]*>", html[pos:]):
        depth += -1 if t.group(1) else 1
        if depth == 0:
            return html[m.start():pos + t.end()]
    return html[m.start():]


def _text(html):
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def check_make_your_own(failures):
    """Make your own (Nov 21): every Tools card's copy button carries the exact prompt stored in prompts/<slug>.txt;
    prompts stay under 120 words and end with 'or something'; one button per card."""
    import html as H
    files = sorted((ROOT / "prompts").glob("*.txt"))
    for f in files:
        text = f.read_text().strip()
        if len(text.split()) > 120:
            failures.append(f"{f.name} is over 120 words")
        if not text.rstrip(".").endswith("or something"):
            failures.append(f"{f.name} should end with 'or something'")
    for page in ("index.html", "building.html"):
        h = (ROOT / page).read_text()
        found = re.findall(r'data-mk="([a-z-]+)" data-prompt="([^"]*)"', h)
        slugs = [s for s, _ in found]
        if len(set(slugs)) != len(slugs):
            failures.append(f"{page}: a Make your own button appears twice")
        for slug, prompt in found:
            f = ROOT / "prompts" / f"{slug}.txt"
            if not f.exists():
                failures.append(f"{page}: {slug} has no prompts/{slug}.txt")
            elif H.unescape(prompt) != f.read_text().strip():
                failures.append(f"{page}: {slug} differs from prompts/{slug}.txt (run tools/sync_prompts.py)")
        # Hidden cards have no button on the page (Chase, Nov 25); their prompt files stay in the repo, which is not served.
        missing = {f.stem for f in files} - set(slugs) - {"build-slate-roadmap", "job-board-readers"}
        if missing:
            failures.append(f"{page}: no button for {sorted(missing)}")
        cards = len(re.findall(r'class="kc"', h.split("Small tools with code on GitHub", 1)[-1].split("</section>", 1)[0]))
        if cards != len(slugs):
            failures.append(f"{page}: {cards} Tools cards but {len(slugs)} Make your own buttons")


def check_home(failures):
    """Home page v60 (Chase, Nov 16): photo, greeting, one headline, two journey lines, case studies, building, career."""
    html = (ROOT / "index.html").read_text()
    # HOME-1 Sections in order: hero, impact (journey lines), cases, ai (building), career, about, contact.
    order = [html.find(f'id="{sid}"') for sid in ("hero", "impact", "cases", "ai", "career", "about", "contact")]
    if -1 in order or order != sorted(order):
        failures.append("index.html: sections must run hero, impact, cases, ai, career, about, contact (HOME-1)")
    # HOME-2 The journey lines open the case studies (a #cases link, or a button that opens a case-study dialog,
    # Dec 3: the proof links land on the proof) and link to the building section or page.
    impact = _section(html, "impact") or ""
    if 'href="#cases"' not in impact and 'class="jl csx"' not in impact:
        failures.append('index.html: the journey lines must open the case studies (HOME-2)')
    if 'href="#ai"' not in impact and 'href="building.html"' not in impact:
        failures.append('index.html: the journey lines must link to href="#ai" or href="building.html" (HOME-2)')
    # HOME-3 At most one primary button in the hero (v60 has none: green marks links and results only).
    hero = _section(html, "hero") or ""
    if len(re.findall(r'class="btn p"', hero)) > 1:
        failures.append("index.html: the hero has more than one primary button (HOME-3)")
    # HOME-4 The single h1 is at most 25 words (Chase wants the staff PM title and the AI/ML claim in it).
    h1s = re.findall(r"<h1[^>]*>(.*?)</h1>", html, re.S)
    if len(h1s) == 1:
        words = len(_text(h1s[0]).split())
        if words > 25:
            failures.append(f"index.html: h1 is {words} words, keep it to 25 or fewer (HOME-4)")
    else:
        failures.append("index.html: expected exactly one h1 (HOME-4)")
    # HOME-5 No banned claims (Chase, Nov 6).
    for bad in ("$6M", "3–5 points", "3-5 points"):
        if bad in html:
            failures.append(f"index.html: remove {bad!r} (HOME-5)")
    # HOME-6 Every image on disk, and no inlined photos.
    for src in re.findall(r'<img[^>]*src="([^"]+)"', html):
        if src.startswith("data:"):
            failures.append("index.html: photos must be files in assets/, not inlined (HOME-6)")
        elif not src.startswith("http") and not (ROOT / src).exists():
            failures.append(f"index.html: image {src} doesn't exist (HOME-6)")
    # HOME-7 The greeting and headline never loop an animation (Chase, Nov 19: "Hey there" kept bobbing, a recurring
    # bug). They may fade in once; no rule that targets them may use an infinite animation.
    from html.parser import HTMLParser

    class Styles(HTMLParser):
        def __init__(self):
            super().__init__()
            self.css, self.inside = [], False

        def handle_starttag(self, tag, attrs):
            self.inside = tag == "style"

        def handle_endtag(self, tag):
            self.inside = False

        def handle_data(self, data):
            if self.inside:
                self.css.append(data)

    styles = Styles()
    styles.feed(html)
    for selector, block in re.findall(r"([^{}]+)\{([^{}]*)\}", "\n".join(styles.css)):
        if re.search(r"\.pw\b|\.hey\b|\.hero\s+h1|\.l1\b|\.l2\b", selector) and re.search(r"animation[^;}]*\binfinite\b", block, flags=re.I):
            failures.append(f"index.html: {' '.join(selector.split())[-60:]} loops an animation; the greeting must stay still (HOME-7)")


def _served_html():
    """Every HTML file pages.yml deploys: the top-level pages plus anything under the folders it copies."""
    cp = re.search(r"cp -r ([^\n]+) _site/", (ROOT / ".github/workflows/pages.yml").read_text())
    shipped = cp.group(1).split() if cp else ["*.html", "try", "demo"]
    files = list(pages()) if "*.html" in shipped else []
    for name in shipped:
        if (ROOT / name).is_dir():
            files += sorted((ROOT / name).rglob("*.html"))
    return files


def check_banned_headline(failures):
    """WEB-R1: the old headline "A private photo app for split families" is banned. No served page may say "split
    families" (text, alt, any attribute; any case or spacing), and the Hearth page must not show the laptop
    screenshot that still carries it."""
    import html as H
    shot = "assets/family/laptop-01-demo.webp"
    if shot in (ROOT / "family-photos.html").read_text():
        failures.append(f"family-photos.html: still shows {shot}, a screenshot of the banned headline (WEB-R1)")
    files = _served_html()
    if not files:
        failures.append("WEB-R1: found no served HTML to check")
    for f in files:
        text = re.sub(r"[\s -]+", " ", H.unescape(f.read_text(errors="replace"))).lower()
        if "split families" in text or "split family" in text:
            failures.append(f'{f.relative_to(ROOT)}: says "split families" (WEB-R1)')


def check_building_counts(failures):
    """WEB-R4: on building.html each filter chip's number is the number of cards drawn in its group, and All is the
    total. Counted from the HTML (cards inside comments are not drawn and don't count)."""
    from html.parser import HTMLParser

    class Cards(HTMLParser):
        def __init__(self):
            super().__init__()
            self.group, self.depth, self.counts = None, 0, {}
            self.chip, self.chips = None, {}

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag == "section":
                if self.group:
                    self.depth += 1
                elif a.get("data-g"):
                    self.group, self.depth = a["data-g"], 1
                    self.counts.setdefault(self.group, 0)
            if self.group and "kc" in (a.get("class") or "").split():
                self.counts[self.group] += 1
            if tag == "button" and a.get("data-f"):
                self.chip = a["data-f"]
                self.chips[self.chip] = ""

        def handle_endtag(self, tag):
            if tag == "section" and self.group:
                self.depth -= 1
                if self.depth == 0:
                    self.group = None
            if tag == "button":
                self.chip = None

        def handle_data(self, data):
            if self.chip:
                self.chips[self.chip] += data

    p = Cards()
    p.feed((ROOT / "building.html").read_text())
    if not p.counts or not p.chips:
        failures.append("building.html: found no card groups or no filter chips (WEB-R4)")
        return
    want = dict(p.counts, all=sum(p.counts.values()))
    for key in sorted(set(want) | set(p.chips)):
        label = " ".join(p.chips.get(key, "").split())
        m = re.search(r"(\d+)\s*$", label)
        if key not in p.chips:
            failures.append(f"building.html: group {key} has {want[key]} cards but no filter chip (WEB-R4)")
        elif key not in want:
            failures.append(f'building.html: chip "{label}" has no group of cards (WEB-R4)')
        elif not m:
            failures.append(f'building.html: chip "{label}" shows no number; {want[key]} cards are drawn (WEB-R4)')
        elif int(m.group(1)) != want[key]:
            failures.append(f'building.html: chip "{label}" but {want[key]} cards are drawn in {key} (WEB-R4)')


def _pills(html):
    """The words in each status pill (class "stg") in a piece of HTML."""
    return [_text(x) for x in re.findall(r'<span class="stg\b[^"]*"[^>]*>(.*?)</span>', html, re.S)]


def check_building_pills(failures):
    """WEB-R9: on building.html the Built section's status pills say "Live demo", the words the home page uses, never
    a bare "Live". Only the pill wording is checked (not the kickers, and not the Tools section)."""
    built = _section((ROOT / "building.html").read_text(), "built")
    if built is None:
        failures.append("building.html: no Built section (id=built) to check (WEB-R9)")
        return
    pills = _pills(built)
    bare = [p for p in pills if p.lower() == "live"]
    if bare:
        failures.append(f'building.html: {len(bare)} Built pill(s) read "Live"; they must read "Live demo" like the home page (WEB-R9)')
    if "Live demo" not in pills:
        failures.append(f'building.html: no Built pill reads "Live demo" (pills found: {pills}) (WEB-R9)')


def _outline(html):
    """What WEB-R10 needs from a page: its heading levels in order, the first focusable element in the body, and the
    ids on or inside <main>. Comments and <template> content are not on the page and don't count."""
    from html.parser import HTMLParser
    void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    class Outline(HTMLParser):
        def __init__(self):
            super().__init__()
            self.levels, self.first, self.main_ids = [], None, set()
            self.body, self.main, self.template = False, 0, 0

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag == "template":
                self.template += 1
            if self.template:
                return
            if tag == "body":
                self.body = True
            if tag == "main" or (self.main and tag not in void):
                self.main += 1
            if self.main and a.get("id"):
                self.main_ids.add(a["id"])
            if re.fullmatch(r"h[1-6]", tag):
                self.levels.append(int(tag[1]))
            if self.body and self.first is None and "hidden" not in a and "disabled" not in a:
                tab = a.get("tabindex")
                natural = (tag == "a" and "href" in a) or tag in ("button", "select", "textarea", "summary", "iframe") \
                    or (tag == "input" and a.get("type") != "hidden")
                if (natural and not (tab or "").startswith("-")) or (tab is not None and not tab.startswith("-")):
                    self.first = (tag, a)

        def handle_endtag(self, tag):
            if tag == "template" and self.template:
                self.template -= 1
            elif self.main and not self.template and tag not in void:
                self.main -= 1

    o = Outline()
    o.feed(html)
    return o


# The three small demos served from this repo; demo-bar.js draws their header in the browser.
DEMO_PAGES = ("demo/font-tester/index.html", "demo/fruit-palettes/index.html", "demo/share-start-tester/index.html")


def check_headings_and_skip_link(failures):
    """WEB-R10: every served page with the standard site header (all but the home page, which this PR leaves alone)
    has exactly one h1 (it may be visually hidden, as on try/*), never skips a heading level going down (h2 then h4),
    and its first focusable element is a skip link to something on or inside <main>.
    Hidden "moved" stubs: one h1 and no skipped level; the skip link is not required there (they redirect at once).
    Demo pages: one h1 and no skipped level here; their header is drawn by demo-bar.js, so their skip link is checked
    in the browser (tools/test_polish.mjs), not in this file."""
    files = [p for p in pages() if p.name != "index.html"] + sorted((ROOT / "try").glob("*.html")) + [ROOT / d for d in DEMO_PAGES]
    for f in files:
        name = str(f.relative_to(ROOT))
        if not f.exists():
            failures.append(f"{name}: page is missing (WEB-R10)")
            continue
        html = f.read_text(errors="replace")
        o = _outline(html)
        h1s = o.levels.count(1)
        if h1s != 1:
            failures.append(f"{name}: has {h1s} <h1>, needs exactly one (WEB-R10)")
        last = 0
        for level in o.levels:
            if last and level > last + 1:
                failures.append(f"{name}: heading jumps from h{last} to h{level} (WEB-R10)")
                break
            last = level
        if 'http-equiv="refresh"' in html or name in DEMO_PAGES:
            continue
        tag, a = o.first or ("nothing", {})
        href = a.get("href", "")
        if tag != "a" or not href.startswith("#") or len(href) < 2:
            what = f'<{tag} href="{href}">' if href else f"<{tag}>"
            failures.append(f"{name}: first focusable element is {what}, not a skip link to the main content (WEB-R10)")
        elif href[1:] not in o.main_ids:
            failures.append(f"{name}: skip link points at {href}, which is not on or inside <main> (WEB-R10)")

def check_currently_building(failures):
    """WEB-CB1 Currently building (Chase, Dec 4, "Ok make the update"): the second item of the home proof timeline says
    what is being built now, with Building Blocks linked to its live docs site (a sibling Pages path, not in this repo)."""
    import html as H

    def norm(fragment):
        # Tags here are inline (a, span), so they are removed without adding a space: "Blocks</a>," reads "Blocks,".
        return " ".join(H.unescape(re.sub(r"<[^>]+>", "", fragment)).replace("\u2019", "'").split())

    impact = _section((ROOT / "index.html").read_text(), "impact") or ""
    ol = re.search(r'<ol class="jr">(.*?)</ol>', impact, re.S)
    items = re.findall(r"<li\b[^>]*>(.*?)</li>", ol.group(1), re.S) if ol else []
    # (a) Still exactly two items.
    if len(items) != 2:
        failures.append(f"index.html: the proof timeline has {len(items)} items, expected exactly 2 (WEB-CB1)")
        return
    first, second = norm(items[0]), norm(items[1])
    links = [(m.group(1), norm(m.group(2))) for m in re.finditer(r'<a\b[^>]*\bhref="([^"]*)"[^>]*>(.*?)</a>', items[1], re.S)]
    before = "I'm a full-time dad on a career break, building with Claude Code every day. Two products are built."
    sentence = ("Currently building: Building Blocks, an open-source component library for my apps, "
                "and an agent pipeline that builds an MVP from it.")
    # (b) The approved sentence, word for word.
    if sentence not in second:
        failures.append(f'index.html: the second timeline item must say "{sentence}" (WEB-CB1)')
    # (c) Building Blocks links to the live docs site.
    if ("/building-blocks/", "Building Blocks") not in links:
        failures.append('index.html: in the second timeline item, "Building Blocks" must link to /building-blocks/ (WEB-CB1)')
    # (d) What was there stays, in order: the two sentences, then the new one, then the link.
    if before not in second:
        failures.append(f'index.html: the second timeline item must keep "{before}" (WEB-CB1)')
    if not any(h == "#ai" and t.startswith("See what I built") for h, t in links):
        failures.append('index.html: the second timeline item must keep its "See what I built" link to #ai (WEB-CB1)')
    if 'href="#cases"' not in items[0] or "See the Patter case study" not in first:
        failures.append('index.html: the first timeline item must keep its "See the Patter case study" link (WEB-CB1)')
    if before in second and sentence in second and "See what I built" in second and not (
            second.find(before) < second.find(sentence) < second.find("See what I built")):
        failures.append("index.html: the new sentence goes after \"Two products are built.\" and before \"See what I built\" (WEB-CB1)")


def check_hero_fx_flag(failures):
    """WEB-CX1 (Chase, Dec 4: "Remove constellation for now"): the hero background is switched off, not deleted.
    tools/build.py carries one flag, HERO_FX, set to False and read by the build, and the hero-bg.js source is still in
    the repo (in tools/build.py, a file under tools/ or assets/, or the two pages), so one flag brings it back.
    What a visitor sees with it off is checked in the browser (tools/test_polish.mjs, WEB-CX1)."""
    build = (ROOT / "tools/build.py").read_text()
    sets = re.findall(r"^HERO_FX\s*=\s*(.+?)\s*(?:#.*)?$", build, flags=re.M)
    if len(sets) != 1:
        failures.append(f"tools/build.py: needs exactly one top-level HERO_FX flag for the hero background, found {len(sets)} (WEB-CX1)")
    elif sets[0] != "False":
        failures.append(f"tools/build.py: HERO_FX is {sets[0]}; the constellation is off for now, so it must be False (WEB-CX1)")
    if len(re.findall(r"\bHERO_FX\b", build)) < 2:
        failures.append("tools/build.py: nothing reads HERO_FX; the build must use it to switch the hero background on and off (WEB-CX1)")
    # The script itself: its header comment, the star seeding and the animation loop.
    marks = ("hero-bg.js: switchable hero background", "requestAnimationFrame(loop)", "stars")
    homes = [ROOT / "tools/build.py", ROOT / "index.html", ROOT / "agents.html"]
    homes += sorted(f for d in ("tools", "assets") for f in (ROOT / d).rglob("*") if f.is_file() and f.suffix in (".js", ".py", ".html", ".txt"))
    this = pathlib.Path(__file__).resolve()
    if not any(all(m in f.read_text(errors="replace") for m in marks) for f in homes if f.resolve() != this):
        failures.append("the hero-bg.js source (the constellation script) is no longer in the repo; keep it so HERO_FX can bring it back (WEB-CX1)")


def check_debate_unlisted(failures):
    """The debate chat and team channel pages (Chase, Dec 10 and 12) are unlisted: noindex, no key, no outside scripts, not in the sitemap, linked from no page."""
    for name in ("debate", "channel", "desk"):
        page = ROOT / "demo" / name / "index.html"
        if not page.exists():
            continue
        html = page.read_text()
        if '<meta name="robots" content="noindex,nofollow">' not in html:
            failures.append(f"demo/{name}/index.html: must carry noindex,nofollow")
        if re.search(r"<script[^>]+src=", html) or re.search(r"<link[^>]+rel=.stylesheet", html):
            failures.append(f"demo/{name}/index.html: must load nothing from outside (one file)")
        if re.search(r"sk-or-|Bearer [A-Za-z0-9]{20,}", html):
            failures.append(f"demo/{name}/index.html: looks like it holds a key")
        if name in (ROOT / "sitemap.xml").read_text():
            failures.append(f"sitemap.xml: the {name} page must not be listed")
        for other in list(ROOT.glob("*.html")) + list((ROOT / "try").glob("*.html")):
            if f"demo/{name}" in other.read_text():
                failures.append(f"{other.name}: must not link to the unlisted {name} page")


def check_folded_site(failures):
    """Stage the Pages artifact and compare existing routes with the pre-fold allowlist."""
    workflow = (ROOT / ".github/workflows/pages.yml").read_text()
    step = re.search(r"^      - name: Stage site files\n        run: \|\n((?:^          .*\n)+)", workflow, re.M)
    if not step:
        failures.append("pages.yml: no site staging script found")
        return

    with tempfile.TemporaryDirectory() as temp:
        scratch = pathlib.Path(temp)
        for source in ROOT.iterdir():
            if source.name != "_site":
                if source.name == ".git":
                    continue
                target = scratch / source.name
                if source.is_dir():
                    shutil.copytree(source, target, symlinks=True)
                else:
                    shutil.copy2(source, target)

        stage = subprocess.run(
            ["bash", "-ec", step[1]], cwd=scratch, capture_output=True, text=True
        )
        if stage.returncode:
            failures.append(f"Pages staging failed: {stage.stderr.strip()}")
            return

        def snapshot(path):
            return {
                file.relative_to(path).as_posix(): file.read_bytes()
                for file in path.rglob("*") if file.is_file()
            }

        baseline = scratch / "baseline"
        files = "*.html assets demo try testing robots.txt sitemap.xml CNAME LICENSE"
        subprocess.run(
            ["bash", "-ec", f"mkdir baseline; cp -r {files} baseline/; rm -rf baseline/demo/energy-scanner"],
            cwd=scratch, check=True,
        )
        shipped = snapshot(scratch / "_site")
        existing = {path: content for path, content in shipped.items() if not path.startswith("hero-backgrounds/")}
        if existing != snapshot(baseline):
            failures.append("Pages staging changed existing paths or added paths outside /hero-backgrounds/")
        if "hero-backgrounds/index.html" not in shipped:
            failures.append("Pages staging does not serve /hero-backgrounds/")


CHECKS = [check_head, check_images, check_root_links, check_sitemap,
          check_no_contact_details, check_deploy_allowlist, check_no_third_party_loads, check_scoreboard,
          check_home, check_currently_building, check_make_your_own, check_uniform, check_banned_headline, check_building_counts,
          check_building_pills, check_headings_and_skip_link, check_hero_fx_flag, check_debate_unlisted, check_folded_site]


def main():
    failures = []
    for check in CHECKS:
        before = len(failures)
        check(failures)
        print(f"{check.__name__}: {'ok' if len(failures) == before else 'FAIL'}")
    if failures:
        print("\n".join(failures))
        sys.exit(1)


if __name__ == "__main__":
    main()
