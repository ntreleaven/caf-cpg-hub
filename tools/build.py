#!/usr/bin/env python3
"""Build the CPG study hub: static site + Anki decks + podcast RSS feed.

Inputs:  content/<cluster>.json, scripts/<cluster>/*.md, site/audio/<slug>.mp3 (optional)
Outputs: site/index.html, site/<cluster>/index.html, site/<cluster>/<slug>.html,
         site/anki/<cluster>.apkg, site/scripts/<cluster>/*.md, site/feed.xml
Run:     python3 tools/build.py [--base-url https://.../]
"""
import argparse, hashlib, html, json, re, shutil, sys
from email.utils import formatdate
from pathlib import Path

import genanki

ROOT = Path(__file__).resolve().parent.parent
CONTENT, SCRIPTS, SITE = ROOT / "content", ROOT / "scripts", ROOT / "site"
DECK_ROOT = "JTS CPGs"
PRIORITY = {
    "core": ("Core", "Learn cold"),
    "high": ("High yield", "Know the details"),
    "medium": ("Medium", "Know the rules"),
    "low": ("Low", "Know it exists"),
    "awareness": ("Awareness", "Skim"),
}


def stable_id(*parts):
    return int(hashlib.sha1("|".join(parts).encode()).hexdigest()[:9], 16)


CLOZE_MODEL = genanki.Model(
    stable_id("jts-cpg-cloze-model-v2"),
    "JTS CPG Cloze",
    model_type=genanki.Model.CLOZE,
    fields=[{"name": "Text"}, {"name": "Extra"}, {"name": "Source"}],
    templates=[{
        "name": "Cloze",
        "qfmt": "{{cloze:Text}}",
        "afmt": "{{cloze:Text}}<br><div class=extra>{{Extra}}</div><div class=src>{{Source}}</div>",
    }],
    css=(".card{font-family:arial;font-size:20px;text-align:center;color:black;background-color:white}"
         ".cloze{font-weight:bold;color:blue}.nightMode .cloze{color:lightblue}"
         ".extra{margin-top:12px}.src{margin-top:12px;font-size:13px;color:#888}"),
)


def cloze_preview(text):
    """Render {{c1::answer::hint}} as a tap-to-reveal blank."""
    def rep(m):
        ans = m.group(2).split("::")[0]
        return f'<button class="blank" aria-label="Reveal answer">{ans}</button>'
    return re.sub(r"\{\{c(\d+)::(.+?)\}\}", rep, text)


ASSET_V = hashlib.md5((SITE / "style.css").read_bytes() + (SITE / "app.js").read_bytes()).hexdigest()[:8]


def page(title, body, depth, extra_head=""):
    up = "../" * depth
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} · CPG Study Hub</title>
<link rel="stylesheet" href="{up}style.css?v={ASSET_V}">{extra_head}
</head><body>
<header class="top"><a class="brand" href="{up}index.html">CPG Study Hub</a>
<span class="sub">JTS Clinical Practice Guidelines · listen · read · recall</span></header>
<main>{body}</main>
<footer>Unofficial study aid built from publicly posted <a href="https://jts.health.mil/index.cfm/CPGs/cpgs">Joint Trauma System CPGs</a>.
Summaries, cards and audio are AI-assisted and may contain errors. Always check the current CPG before acting on it.</footer>
<script src="{up}app.js?v={ASSET_V}"></script>
</body></html>"""


def cases_html(cases, heading_tag="h3", link=None):
    out = []
    for n, k in enumerate(cases, 1):
        qa = "".join(f'<details><summary>{q}</summary><p>{a}</p></details>' for q, a in k["qa"])
        src = f' <a class="muted" href="{link}">({link[:-5].replace("-", " ")})</a>' if link else ""
        out.append(f'<div class="case"><{heading_tag}>{k["title"]}{src}</{heading_tag}><p class="stem">{k["stem"]}</p>{qa}</div>')
    return "".join(out)


def quiz_html(items, seed):
    out = []
    for n, m in enumerate(items):
        opts = [(m["a"], 1)] + [(o, 0) for o in m["d"]]
        opts.sort(key=lambda o: hashlib.md5(f"{seed}{n}{o[0]}".encode()).hexdigest())
        btns = "".join(f'<button class="opt" data-ok="{ok}">{t}</button>' for t, ok in opts)
        x = f'<p class="why-ans">{m["x"]}</p>' if m.get("x") else ""
        out.append(f'<li class="mcq"><p class="q">{m["q"]}</p><div class="opts">{btns}</div>{x}</li>')
    return "".join(out)


MARKMAP = ('<script>window.markmap={autoLoader:{toolbar:true}};</script>'
           '<script defer src="https://cdn.jsdelivr.net/npm/markmap-autoloader@0.18"></script>')


def mindmap_html(c):
    mm = c.get("mindmap")
    if not mm:
        return ""
    md = "---\nmarkmap:\n  initialExpandLevel: 2\n  maxWidth: 260\n  colorFreezeLevel: 2\n---\n" + "\n".join(mm)
    return (f'<section class="mm"><h2>🧠 Mind map <span class="muted">(click a circle to fold or unfold; drag to move, pinch or scroll to zoom)</span></h2>'
            f'<div class="markmap"><script type="text/template">{md}</script></div></section>')


def compare_html(cl):
    """cluster.compare is one table {cols, rows, note, title?} or a list of them."""
    cmp_ = cl.get("compare")
    if not cmp_:
        return ""
    out = ""
    for t in (cmp_ if isinstance(cmp_, list) else [cmp_]):
        head = "".join(f"<th>{h}</th>" for h in [""] + t["cols"])
        rows = "".join("<tr><th>" + r[0] + "</th>" + "".join(f"<td>{x}</td>" for x in r[1:]) + "</tr>" for r in t["rows"])
        note = f'<p class="muted">{t["note"]}</p>' if t.get("note") else ""
        out += (f'<section><h2>📋 {t.get("title", "Side-by-side summary")}</h2><div class="tblwrap"><table class="cmp">'
                f'<thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>{note}</section>')
    return out


def cpg_page(cl, c, idx, total, audio_rel):
    pr, pr_hint = PRIORITY[c["priority"]]
    li = lambda xs: "".join(f"<li>{x}</li>" for x in xs)
    rows = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in c["key_numbers"])
    audio = (f'<audio controls preload="none" src="{audio_rel}"></audio>' if audio_rel
             else '<p class="muted">Episode not generated yet. The script is ready (link below).</p>')
    if audio_rel and c.get("audio_note"):
        audio += f'<p class="muted">{c["audio_note"]}</p>'
    caf = (f'<section class="caf"><h2>🍁 Canadian context <span class="flag">not from the CPG, verify locally</span></h2>'
           f'<ul>{li(c["caf_notes"])}</ul></section>') if c.get("caf_notes") else ""
    script_name = next((p.name for p in sorted((SCRIPTS / cl["slug"]).glob(f"{idx:02d}-*.md"))), None)
    script_link = (f'<a href="../scripts/{cl["slug"]}/{script_name}">Podcast script (Markdown)</a> · '
                   if script_name else "")
    prev_next = ""
    body = f"""
<nav class="crumbs"><a href="index.html">{cl['title']}</a> · {idx} of {total}</nav>
<h1>{c['title']}</h1>
<p class="meta"><span class="pill p-{c['priority']}">{pr} · {pr_hint}</span>
CPG {c['id'] if c['id'].startswith('ID') else ''} · {c['date']} · {c['pages']} pages ·
<a href="{c['pdf']}">Original PDF ↗</a></p>
<p class="why">{c['why']}</p>
<section class="listen"><h2>🎧 Listen</h2>{audio}</section>
<section><h2>Bottom line</h2><ul class="bl">{li(c['bottom_line'])}</ul></section>
<section><h2>Key numbers</h2><table class="nums">{rows}</table></section>
{mindmap_html(c)}
<section><h2>Decision flow</h2><ol class="flow">{li(c['flow'])}</ol></section>
<section><h2>Traps</h2><ul class="traps">{li(c['pitfalls'])}</ul></section>
{caf}
<section><h2>🩺 Practice cases <span class="muted">(tap a question to reveal)</span></h2>{cases_html(c.get("cases", []))}</section>
<section><h2>Recall check <span class="muted">({len(c.get('quiz', []))} questions)</span></h2>
<ol class="quiz">{quiz_html(c.get('quiz', []), c['id'])}</ol>
<p class="score muted" data-total="{len(c.get('quiz', []))}"></p>
<p class="muted">{script_link}These cards are in the <a href="../anki/{cl['slug']}.apkg">{cl['title']} Anki deck</a>.</p></section>
{prev_next}"""
    return body


def build(base_url):
    if SITE.exists():
        for p in SITE.iterdir():
            if p.name not in ("audio", "style.css", "app.js"):
                shutil.rmtree(p) if p.is_dir() else p.unlink()
    (SITE / "anki").mkdir(parents=True, exist_ok=True)
    clusters, episodes = [], []
    datas = sorted((json.loads(jf.read_text()) for jf in CONTENT.glob("*.json")),
                   key=lambda d: d["cluster"].get("num", 99))
    for data in datas:
        cl, cpgs = data["cluster"], {c["id"]: c for c in data["cpgs"]}
        ordered = [cpgs[i] for i in cl["order"]]
        out = SITE / cl["slug"]
        out.mkdir(parents=True, exist_ok=True)
        # scripts
        sdir = SITE / "scripts" / cl["slug"]
        sdir.mkdir(parents=True, exist_ok=True)
        for s in (SCRIPTS / cl["slug"]).glob("*.md"):
            shutil.copy(s, sdir / s.name)
        # anki
        decks, n_cards = [], 0
        cl_no = cl.get("num", len(clusters) + 1)
        for i, c in enumerate(ordered, 1):
            deck_name = f"{DECK_ROOT}::{cl_no:02d} {cl['title']}::{i:02d} {c['title']}"
            deck = genanki.Deck(stable_id("deck", cl["slug"], c["id"]), deck_name)
            for k, card in enumerate(c["cards"]):
                note = genanki.Note(
                    model=CLOZE_MODEL,
                    fields=[card["t"], card.get("x", ""), f"JTS CPG {c['title']} ({c['date']})"],
                    guid=genanki.guid_for(cl["slug"], c["id"], card["t"]),
                    tags=["JTS_CPG", f"cluster::{cl['slug']}", f"cpg::{c['id']}", f"priority::{c['priority']}"] + card.get("tags", []),
                )
                deck.add_note(note)
                n_cards += len(set(re.findall(r"\{\{c(\d+)::", card["t"])))
            decks.append(deck)
        genanki.Package(decks).write_to_file(str(SITE / "anki" / f"{cl['slug']}.apkg"))
        # pages
        items = []
        for i, c in enumerate(ordered, 1):
            audio_file = next((f for ext in ("mp3", "m4a")
                               if (f := SITE / "audio" / cl["slug"] / f"{c['slug']}.{ext}").exists()), None)
            audio_rel = f"../audio/{cl['slug']}/{audio_file.name}" if audio_file else None
            body = cpg_page(cl, c, i, len(ordered), audio_rel)
            # prev / next
            nav = []
            if i > 1: nav.append(f'<a href="{ordered[i-2]["slug"]}.html">← {ordered[i-2]["title"]}</a>')
            if i < len(ordered): nav.append(f'<a class="next" href="{ordered[i]["slug"]}.html">{ordered[i]["title"]} →</a>')
            body += f'<nav class="pn">{"".join(nav)}</nav>'
            (out / f"{c['slug']}.html").write_text(page(c["title"], body, 1, MARKMAP if c.get("mindmap") else ""))
            pr, _ = PRIORITY[c["priority"]]
            items.append(f"""<li><a href="{c['slug']}.html"><span class="pill p-{c['priority']}">{pr}</span>
<b>{c['title']}</b><span class="muted"> · {c['date']} · {len(c['cards'])} cards{' · 🎧' if audio_rel else ''}</span></a></li>""")
            if audio_rel:
                episodes.append((cl, c, audio_file))
        n_notes = sum(len(c["cards"]) for c in ordered)
        cbody = f"""<nav class="crumbs"><a href="../index.html">All topics</a></nav>
<h1>{cl['title']}</h1><p class="why">{cl['blurb']}</p>
<p><a class="btn" href="../anki/{cl['slug']}.apkg">⬇ Anki deck ({n_notes} notes · {n_cards} cards)</a></p>
<p><a class="btn" href="cases.html">🩺 All practice cases ({sum(len(c.get("cases", [])) for c in ordered)})</a></p>
<ol class="cpglist">{''.join(items)}</ol>
{compare_html(cl)}"""
        (out / "index.html").write_text(page(cl["title"], cbody, 1))
        cases_body = f"""<nav class="crumbs"><a href="index.html">{cl['title']}</a></nav>
<h1>Practice cases</h1>""" + "".join(
            f'<section><h2><a href="{c["slug"]}.html">{c["title"]}</a></h2>{cases_html(c["cases"])}</section>'
            for c in ordered if c.get("cases"))
        (out / "cases.html").write_text(page(f"Practice cases · {cl['title']}", cases_body, 1))
        clusters.append((cl, ordered, n_cards))
    # home
    tiles = "".join(
        f'<a class="tile" href="{cl["slug"]}/index.html"><b>{cl["title"]}</b>'
        f'<span class="muted">{len(o)} CPG{'s' if len(o) != 1 else ''} · {n} cards · 🎧 {(k := sum(1 for e in episodes if e[0] is cl))} episode{'s' if k != 1 else ''}</span></a>'
        for cl, o, n in clusters)
    home = f"""<h1>JTS CPG Study Hub</h1>
<p class="why">Podcast, summary, practice cases and Anki cards for each guideline.</p>
<div class="tiles">{tiles}<div class="tile soon"><b>Coming next</b><span class="muted">Heat Injury, Hemorrhage Control, Hyperkalemia</span></div></div>
<p class="muted">🎧 <a href="feed.xml">Podcast feed</a></p>"""
    (SITE / "index.html").write_text(page("Home", home, 0))
    # rss
    base = base_url.rstrip("/") + "/" if base_url else ""
    rss_items = "".join(f"""<item><title>{html.escape(c['title'])}</title>
<description>{html.escape(cl['title'])}: JTS CPG {html.escape(c['date'])}</description>
<enclosure url="{base}audio/{cl['slug']}/{f.name}" length="{f.stat().st_size}" type="{'audio/mpeg' if f.suffix == '.mp3' else 'audio/mp4'}"/>
<guid isPermaLink="false">{cl['slug']}-{c['id']}</guid><pubDate>{formatdate(f.stat().st_mtime)}</pubDate>
<link>{base}{cl['slug']}/{c['slug']}.html</link></item>""" for cl, c, f in episodes)
    (SITE / "feed.xml").write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>
<title>JTS CPG Study Hub</title><link>{base}index.html</link><language>en</language>
<description>One episode per Joint Trauma System clinical practice guideline. Unofficial study aid.</description>
<itunes:block>Yes</itunes:block>{rss_items}</channel></rss>""")
    print(f"built {len(clusters)} cluster(s), {sum(len(o) for _, o, _ in clusters)} CPG pages, {len(episodes)} episodes")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="")
    build(ap.parse_args().base_url)
