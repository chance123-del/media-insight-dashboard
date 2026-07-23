#!/usr/bin/env python3
"""Create a static four-view media-analysis dashboard from analysis JSON."""
import argparse
import json
from pathlib import Path


PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>视频内容洞察</title>
<style>
:root { --panel:#ffffff; --ink:#13202a; --muted:#5e6b73; --line:#d8dcd6; --accent:#0f8a6a; --accent-soft:#e5f4ef; --warn:#b7772d; }
* { box-sizing:border-box; }
body { margin:0; font:15px "Microsoft YaHei", "PingFang SC", sans-serif; color:var(--ink); background:linear-gradient(180deg,#eef3ef 0%,#f7f7f3 100%); }
header { padding:28px max(20px,calc((100% - 1120px)/2)); background:#17252f; color:#fff; }
header h1 { margin:0 0 8px; font-size:28px; }
header p { margin:0; color:#c7d1d7; line-height:1.6; }
nav { display:flex; gap:8px; padding:14px max(20px,calc((100% - 1120px)/2)); background:rgba(255,255,255,.88); backdrop-filter:blur(6px); border-bottom:1px solid var(--line); position:sticky; top:0; z-index:10; overflow:auto; }
button { border:1px solid transparent; background:transparent; color:var(--ink); padding:10px 14px; border-radius:8px; cursor:pointer; white-space:nowrap; font:inherit; }
button.active { background:var(--accent-soft); color:var(--accent); border-color:#c7e9dc; font-weight:700; }
main { max-width:1120px; margin:0 auto; padding:24px 20px 40px; }
section { display:none; }
section.active { display:block; }
.grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:16px; }
.card { background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:18px; box-shadow:0 8px 24px rgba(19,32,42,.04); }
.meta { color:var(--muted); font-size:13px; }
video, audio { width:100%; margin-top:12px; border-radius:6px; background:#111; max-height:240px; }
blockquote { margin:12px 0 0; padding-left:12px; border-left:3px solid var(--accent); color:#33434d; }
.timeline { border-left:2px solid var(--accent); margin-left:8px; padding-left:22px; }
.event { position:relative; padding:0 0 22px; }
.event::before { content:""; position:absolute; left:-29px; top:4px; width:10px; height:10px; border-radius:999px; background:var(--accent); }
.branch { border-left:4px solid var(--warn); }
ul { margin:10px 0 0; padding-left:18px; }
li { margin:6px 0; }
.small { font-size:13px; color:var(--muted); }
.empty { color:var(--muted); }
@media (max-width:640px) { header h1 { font-size:22px; } main { padding:18px 14px 30px; } nav { padding:12px 14px; } }
</style>
</head>
<body>
<header>
  <h1 id="title"></h1>
  <p id="source"></p>
</header>
<nav>
  <button class="active" data-view="clips">重点发言人片段</button>
  <button data-view="summary">总结</button>
  <button data-view="timeline">时间线纪要</button>
  <button data-view="mindmap">思维导图</button>
</nav>
<main>
  <section id="clips" class="active">
    <div class="grid" id="highlights"></div>
  </section>
  <section id="summary">
    <article class="card">
      <h2 id="headline"></h2>
      <p id="overview"></p>
      <div class="grid">
        <div><h3>关键决策/判断</h3><ul id="decisions"></ul></div>
        <div><h3>关键动作</h3><ul id="actions"></ul></div>
        <div><h3>发言人重点</h3><ul id="speakers"></ul></div>
      </div>
      <p class="small" id="notes"></p>
    </article>
  </section>
  <section id="timeline">
    <div class="card timeline" id="events"></div>
  </section>
  <section id="mindmap">
    <div id="mindmap-items"></div>
  </section>
</main>
<script>
const d = __DATA__;
const el = (selector) => document.querySelector(selector);
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c]));
const listHtml = (items) => (items || []).map((item) => `<li>${esc(item)}</li>`).join("") || '<li class="empty">暂无内容</li>';
const clipPlayer = (clip) => {
  if (!clip) return "";
  const lower = String(clip).toLowerCase();
  const tag = lower.endsWith(".mp3") || lower.endsWith(".wav") || lower.endsWith(".m4a") ? "audio" : "video";
  return `<${tag} controls preload="metadata" src="${esc(clip)}"></${tag}>`;
};

el("#title").textContent = d.title || "视频内容洞察";
el("#source").textContent = [d.source?.name, d.source?.duration, d.source?.language, d.source?.method].filter(Boolean).join(" · ");
el("#headline").textContent = d.summary?.headline || "暂无总结";
el("#overview").textContent = d.summary?.overview || "暂无概述。";
el("#decisions").innerHTML = listHtml(d.summary?.decisions);
el("#actions").innerHTML = listHtml(d.summary?.actions);
el("#notes").textContent = (d.notes || []).join(" ");
el("#speakers").innerHTML = (d.speakers || []).map((speaker) => `<li><strong>${esc(speaker.name)}</strong>：${esc(speaker.focus || speaker.role || "")}</li>`).join("") || '<li class="empty">暂无发言人信息</li>';
el("#highlights").innerHTML = (d.highlights || []).map((item) => `
  <article class="card">
    <h3>${esc(item.title)}</h3>
    <div class="meta">${esc(item.speaker)} · ${esc(item.start)} - ${esc(item.end)}</div>
    ${clipPlayer(item.clip)}
    <blockquote>${esc(item.quote)}</blockquote>
    <p>${esc(item.why)}</p>
  </article>
`).join("") || '<article class="card empty">暂无重点片段</article>';
el("#events").innerHTML = (d.timeline || []).map((event) => `
  <div class="event">
    <div class="meta">${esc(event.time)} · ${esc(event.speaker)}</div>
    <h3>${esc(event.title)}</h3>
    <div>${esc(event.detail)}</div>
  </div>
`).join("") || '<p class="empty">暂无时间线内容</p>';
el("#mindmap-items").innerHTML = (d.mindmap || []).map((branch) => `
  <article class="card branch">
    <h3>${esc(branch.topic)}</h3>
    <ul>${(branch.items || []).map((item) => `<li>${esc(item)}</li>`).join("")}</ul>
  </article>
`).join("") || '<article class="card empty">暂无思维导图内容</article>';
document.querySelectorAll("nav button").forEach((button) => button.addEventListener("click", () => {
  document.querySelectorAll("nav button").forEach((item) => item.classList.remove("active"));
  document.querySelectorAll("main section").forEach((item) => item.classList.remove("active"));
  button.classList.add("active");
  el("#" + button.dataset.view).classList.add("active");
}));
</script>
</body>
</html>
"""


def render_dashboard(data):
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return PAGE.replace("__DATA__", payload)


def write_dashboard(data, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / "index.html"
    target.write_text(render_dashboard(data), encoding="utf-8")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("analysis", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--media-relative", default="", help="Retained for command compatibility")
    args = parser.parse_args()

    data = json.loads(args.analysis.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("analysis JSON must be an object")
    target = write_dashboard(data, args.output)
    print(f"Created {target}")


if __name__ == "__main__":
    main()
