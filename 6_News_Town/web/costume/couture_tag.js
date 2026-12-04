// 服装店 · 衣服吊牌（网页上的一张"硬纸吊牌"，不是海报）
// ------------------------------------------------------------
// 像真衣服上挂的吊牌：窄长的奶白卡纸，上端两角斜切、打一个孔（铜扣眼 + 一根挂绳往上）、细墨线内框；
// 正面：品牌 · 款式名和年代 · 款号（= 新闻编号）· "成分"（这篇新闻的模糊/强化词排名 → 衣服膨胀度）· 颜色 · 洗涤符号 · 条形码；
// 背面：新闻原文（在吊牌里滚动着读），这篇的模糊/强化词用粉色下划线标出——它们决定了这件衣服有多蓬。
// 吊牌下面用一条虚线连着一张可以撕下的小存根：衣服现在的状态 + 两个按钮（不随吊牌翻面）。
//
//   const tag = makeCoutureTag({ onFitting, onBack });
//   tag.open(item, story, k, n)   // item = garments.json 的一项，story = story.json 的同一篇
//   tag.setStatus("pressing" | "steaming" | "ready" | "error", { progress, error })
//   tag.flip() / tag.scroll(±1) / tag.close() / tag.isOpen
// 颜色、字体从 ../lib/town_style.js 拿。

import * as S from "../lib/town_style.js";

const C = { cream: S.css(S.PALETTE.cream), ink: S.css(S.PALETTE.ink), pink: S.css(S.SHOP.boutique), faint: "#7D8296" };

const CSS = `
.ct-wrap { position: fixed; right: max(16px, 5vw); top: 50%; transform: translateY(-46%); z-index: 20;
  width: min(330px, 42vw); display: none; flex-direction: column; align-items: center;
  font-family: ${S.FONT.text}; color: ${C.ink}; perspective: 1400px; }
.ct-wrap.on { display: flex; animation: ct-swing 0.9s cubic-bezier(.3,1.4,.5,1); transform-origin: 50% -40px; }
@keyframes ct-swing { 0% { opacity: 0; transform: translateY(-60%) rotate(-7deg); } 60% { opacity: 1; transform: translateY(-46%) rotate(2deg); } 100% { transform: translateY(-46%) rotate(0); } }
.ct-string { width: 2px; height: 46px; background: ${C.ink}; opacity: .7; margin-bottom: -14px; }
.ct-card { position: relative; width: 100%; height: min(62vh, 520px); transition: transform .7s cubic-bezier(.4,.1,.2,1); transform-style: preserve-3d; }
.ct-card.back { transform: rotateY(180deg); }
.ct-face { position: absolute; inset: 0; backface-visibility: hidden; -webkit-backface-visibility: hidden;
  background: ${C.cream}; border: 1px solid rgba(46,58,89,.35);
  clip-path: polygon(16% 0, 84% 0, 100% 9%, 100% 100%, 0 100%, 0 9%);
  box-shadow: 0 10px 24px rgba(46,58,89,.18); display: flex; flex-direction: column; padding: 46px 24px 16px; box-sizing: border-box;
  background-image: radial-gradient(rgba(46,58,89,.035) 1px, transparent 1px); background-size: 5px 5px; }
.ct-face::before { content: ""; position: absolute; inset: 8px; border: 1px solid ${C.ink}; opacity: .55; pointer-events: none;
  clip-path: polygon(15% 0, 85% 0, 100% 8.5%, 100% 100%, 0 100%, 0 8.5%); }
.ct-back { transform: rotateY(180deg); }
.ct-hole { position: absolute; top: 14px; left: 50%; width: 16px; height: 16px; margin-left: -8px; border-radius: 50%;
  background: #F6E7DC; box-shadow: 0 0 0 4px #C8A464, inset 0 1px 2px rgba(0,0,0,.25); }
.ct-brand { text-align: center; font-family: ${S.FONT.display}; font-size: 20px; letter-spacing: .14em; }
.ct-small { text-align: center; font-size: 9.5px; letter-spacing: .32em; text-transform: uppercase; color: ${C.faint}; margin-top: 2px; }
.ct-name { text-align: center; font-family: ${S.FONT.display}; font-size: 25px; line-height: 1.1; margin: 16px 0 2px; }
.ct-date { text-align: center; font-style: italic; font-size: 12px; color: ${C.faint}; }
.ct-rule { border: 0; border-top: 1px dashed rgba(46,58,89,.45); margin: 12px 0; }
.ct-row { display: flex; justify-content: space-between; font-size: 10.5px; letter-spacing: .12em; text-transform: uppercase; margin: 3px 0; }
.ct-row b { font-weight: normal; letter-spacing: .04em; text-transform: none; font-size: 12px; }
.ct-head { font-size: 9.5px; letter-spacing: .3em; text-transform: uppercase; color: ${C.faint}; margin: 8px 0 3px; }
.ct-sw { display: inline-block; width: 13px; height: 13px; border: 1px solid ${C.ink}; vertical-align: -2px; margin-right: 4px; }
.ct-care { display: flex; justify-content: center; gap: 12px; margin: 6px 0 2px; }
.ct-care svg { width: 22px; height: 22px; stroke: ${C.ink}; fill: none; stroke-width: 1.4; }
.ct-note { text-align: center; font-style: italic; font-size: 11px; margin-top: 2px; }
.ct-bar { margin: auto auto 0; height: 30px; width: 70%; display: flex; gap: 1px; align-items: stretch; }
.ct-bar i { background: ${C.ink}; }
.ct-code { text-align: center; font-size: 9px; letter-spacing: .4em; margin-top: 3px; }
.ct-story-h { font-family: ${S.FONT.display}; font-size: 16px; line-height: 1.2; margin: 6px 0 2px; }
.ct-text { flex: 1; overflow-y: auto; font-size: 12.5px; line-height: 1.55; padding-right: 6px; margin-top: 6px;
  scrollbar-width: thin; scrollbar-color: ${C.pink} transparent; }
.ct-text p { margin: 0 0 .7em; text-align: justify; hyphens: auto; }
.ct-text u { text-decoration: none; background: linear-gradient(transparent 62%, rgba(232,165,165,.75) 62%); }
.ct-key { font-size: 10px; color: ${C.faint}; font-style: italic; }
.ct-src { font-size: 10px; color: ${C.faint}; margin-top: 6px; word-break: break-all; }
.ct-src a { color: inherit; }
.ct-perf { width: 100%; border-top: 2px dashed rgba(46,58,89,.5); margin: 0; }
.ct-stub { width: 100%; box-sizing: border-box; background: ${C.cream}; border: 1px solid rgba(46,58,89,.35); border-top: 0;
  padding: 10px 16px 12px; box-shadow: 0 10px 24px rgba(46,58,89,.14); }
.ct-st { font-family: ${S.FONT.display}; font-size: 16px; text-align: center; }
.ct-st small { display: block; font-family: ${S.FONT.text}; font-style: italic; font-size: 11px; color: ${C.faint}; margin-top: 1px; }
.ct-prog { height: 5px; border: 1px solid ${C.ink}; margin: 7px 10px 2px; }
.ct-prog i { display: block; height: 100%; background: ${C.pink}; width: 0; transition: width .5s; }
.ct-btns { display: flex; gap: 8px; margin-top: 9px; }
.ct-btns button { flex: 1; font: 12.5px ${S.FONT.text}; padding: 6px 4px; cursor: pointer; color: ${C.ink};
  background: ${C.cream}; border: 1.5px solid ${C.ink}; }
.ct-btns button.go { background: ${C.pink}; }
.ct-btns button:disabled { opacity: .4; cursor: default; }
.ct-btns button.go.ready { animation: ct-pulse 1.6s ease-in-out infinite; }
@keyframes ct-pulse { 50% { box-shadow: 0 0 0 4px rgba(232,165,165,.5); } }
`;

// 洗涤符号（小线稿）：洗衣盆、熨斗、不可漂白、平铺晾干
const CARE = [
  '<svg viewBox="0 0 24 24"><path d="M3 7l2 12h14l2-12"/><path d="M3 7q3 2 4.5 0t4.5 0 4.5 0 4.5 0"/></svg>',
  '<svg viewBox="0 0 24 24"><path d="M4 18h16l-1.5-6a5 5 0 00-5-4H8"/><path d="M8 8v3"/><circle cx="12" cy="14.5" r=".8"/></svg>',
  '<svg viewBox="0 0 24 24"><path d="M12 4l9 16H3z"/><path d="M5 6l14 14M19 6L5 20"/></svg>',
  '<svg viewBox="0 0 24 24"><rect x="4" y="4" width="16" height="16"/><path d="M8 12h8"/></svg>',
];

const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

function highlight(text, words) {                            // 模糊/强化词：整词匹配，粉色下划线
  let h = esc(text);
  if (!words || !words.length) return h;
  const re = new RegExp(`\\b(${words.map(w => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})\\b`, "gi");
  return h.replace(re, "<u>$1</u>");
}

function barcode(id) {                                       // 用新闻编号画一条条形码（只是装饰）
  const s = String(id).padEnd(8, "0");
  let bars = "";
  for (let i = 0; i < s.length * 4; i++) {
    const d = (s.charCodeAt(i % s.length) * (i + 3)) % 7;
    bars += `<i style="flex:${1 + (d % 3)};opacity:${d % 2 ? 1 : 0}"></i>`;
  }
  return bars;
}

function niceDate(d) {
  const t = new Date(d + "T12:00:00");
  return isNaN(t) ? d : t.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}

export function makeCoutureTag({ onFitting = () => {}, onBack = () => {} } = {}) {
  if (!document.getElementById("couture-tag-css")) {
    const st = document.createElement("style"); st.id = "couture-tag-css"; st.textContent = CSS;
    document.head.appendChild(st);
  }
  const wrap = document.createElement("div");
  wrap.className = "ct-wrap";
  wrap.innerHTML = `
    <div class="ct-string"></div>
    <div class="ct-card">
      <div class="ct-face ct-front"><span class="ct-hole"></span></div>
      <div class="ct-face ct-back"><span class="ct-hole"></span></div>
    </div>
    <hr class="ct-perf">
    <div class="ct-stub">
      <div class="ct-st"></div>
      <div class="ct-prog"><i></i></div>
      <div class="ct-btns"><button class="flip">Turn the tag ↻</button><button class="go" disabled>Fitting room ›</button></div>
      <div class="ct-btns"><button class="bk">× Back to the rail</button></div>
    </div>`;
  document.body.appendChild(wrap);
  const $ = (s) => wrap.querySelector(s);
  const card = $(".ct-card"), text = () => $(".ct-text");
  let isOpen = false, ready = false;
  $(".flip").onclick = () => tag.flip();
  $(".go").onclick = () => { if (ready) onFitting(); };
  $(".bk").onclick = () => onBack();
  // 吊牌上的滚轮、点击不要传给 3D 画面
  for (const ev of ["click", "mousedown", "wheel", "pointerdown"]) wrap.addEventListener(ev, (e) => e.stopPropagation());

  const tag = {
    get isOpen() { return isOpen; },
    get ready() { return ready; },
    open(it, story, k, n) {
      story = story || { paragraphs: [], hedge_words: [] };
      const rank = Math.round(it.hedge_rank * 100);
      $(".ct-front").innerHTML = `<span class="ct-hole"></span>
        <div class="ct-brand">HEADLINE COUTURE</div>
        <div class="ct-small">News Town · atelier</div>
        <div class="ct-name">${esc(it.garment_name)}</div>
        <div class="ct-date">${esc(it.garment_date)} · cut from The Met's Costume Institute</div>
        <hr class="ct-rule">
        <div class="ct-row">Style no.<b>${esc(it.news_id)}</b></div>
        <div class="ct-row">Piece<b>${k + 1} of ${n}</b></div>
        <div class="ct-row">Size<b>${story.words || "—"} words</b></div>
        <div class="ct-head">Composition</div>
        <div class="ct-row">Hedging<b>more than ${rank}% of stories</b></div>
        <div class="ct-row">Fullness<b>${it.bulge.toFixed(2)} · hem ÷ height</b></div>
        <div class="ct-row">Colours<b>${(it.colors || []).slice(0, 2).map((c, i) => `<span class="ct-sw" style="background:${esc(c)}"></span>${i ? "print" : "fabric"}`).join(" &nbsp;")}</b></div>
        <div class="ct-head">Care</div>
        <div class="ct-care">${CARE.join("")}</div>
        <div class="ct-note">Read the story on the back before wearing.</div>
        <div class="ct-bar">${barcode(it.news_id)}</div>
        <div class="ct-code">${esc(String(it.news_id).split("").join(" "))}</div>`;
      $(".ct-back").innerHTML = `<span class="ct-hole"></span>
        <div class="ct-small">The story woven in · ${esc(niceDate(story.date || ""))}</div>
        <div class="ct-story-h">${esc(it.title)}</div>
        <div class="ct-key"><u style="text-decoration:none;background:linear-gradient(transparent 62%,rgba(232,165,165,.75) 62%)">underlined</u> = the hedging words that set the fullness</div>
        <div class="ct-text">${(story.paragraphs || []).map(p => `<p>${highlight(p, story.hedge_words)}</p>`).join("")}</div>
        <div class="ct-src">${story.link ? `Source: <a href="${esc(story.link)}" target="_blank" rel="noopener">${esc(story.link.replace(/^https?:\/\//, ""))}</a>` : ""}</div>`;
      card.classList.remove("back");
      wrap.classList.remove("on"); void wrap.offsetWidth; wrap.classList.add("on");   // 每次打开都重新晃一下
      isOpen = true;
    },
    // 状态存根：pressing 裁缝正在熨烫（要等 Blender）/ steaming 正在挂起来（载入模型）/ ready 已挂进试衣间 / error
    setStatus(kind, { progress = 0, error = "" } = {}) {
      ready = kind === "ready";
      const t = {
        pressing: ["The tailor is pressing your piece…", "It goes to your fitting room once it's ready — read the tag meanwhile."],
        steaming: ["Steaming out the last creases…", "Almost on its hanger."],
        ready: ["Hung in your fitting room", "Read the tag, or step in whenever you like."],
        error: ["The tailor ran into trouble", error],
      }[kind] || ["", ""];
      $(".ct-st").innerHTML = `${esc(t[0])}<small>${esc(t[1])}</small>`;
      $(".ct-prog").style.display = kind === "pressing" || kind === "steaming" ? "block" : "none";
      $(".ct-prog i").style.width = `${Math.round((kind === "steaming" ? 1 : Math.max(0.04, progress)) * 100)}%`;
      const go = $(".go");
      go.disabled = !ready; go.classList.toggle("ready", ready);
    },
    flip() { card.classList.toggle("back"); },
    get side() { return card.classList.contains("back") ? "back" : "front"; },
    scroll(dir) {
      if (!card.classList.contains("back")) { if (dir > 0) card.classList.add("back"); return; }
      const t = text(); if (t) t.scrollBy({ top: dir * 120, behavior: "smooth" });
    },
    close() { wrap.classList.remove("on"); isOpen = false; },
  };
  return tag;
}
