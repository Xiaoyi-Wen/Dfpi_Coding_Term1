// 新闻小镇 · 剧院 · 舞者简历
//
// 用户按 "Start the show" 时，屏幕右边自动摊开一份份"舞者简历"（进剧院时不弹；用户 12-04 定）：
//   每位舞者一页，像一份真的简历：顶上姓名栏 + 照片，下面用分割线分成几段
//   （Personal details / Training / Signature & wardrobe / Statement = 新闻原文 / References），
//   左右箭头或下面的小圆点翻页，右上角 × 关掉（等待中关掉后右上角留一个 "Read the dancers' résumés" 按钮，可以再打开），
//   最底下一行显示 Blender 正在做什么。
// 视频做好后：按钮不再出现；简历如果开着就留着，底栏醒目地提示演出就绪，用户接着看或者点 × 直接看表演。
// 照片：Blender 第 1 帧亮相图（lineup.png）按 layout.json 里每人的位置裁出来；亮相图出来前先显示"正在拍照"。
// 数据：show.json 的 dancers（theatre_backend.py 写进去的 text = 新闻原文逐句、link、entity_share、hedge_density）。
//
// 用法（theatre.js）：
//   const r = new Resume();
//   r.offer(show.dancers);         // 按开演时：自动打开简历（等待中关掉后留一个按钮）
//   r.onHide = () => {…};          // 用户点 × 关掉时
//   r.setPhoto(img, layout);       // 亮相图出来后
//   r.setStatus("Filming · 42%");  // Blender 进度
//   r.ready();                     // 视频做好：按钮收起，开着的简历留着并提示可以开演
//   r.close();                     // 离开剧院时
// 颜色、字体只从 lib/town_style.js 取。

import * as S from "../lib/town_style.js";

const INK = S.css(S.PALETTE.ink), CREAM = S.css(S.PALETTE.cream), WINE = S.css(S.SHOP.theatre), SEAM = S.css(S.PALETTE.seam);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const nice = (iso) => { const [y, m, d] = String(iso).split("-").map(Number); return y ? `${d} ${MONTHS[m - 1]} ${y}` : iso; };

const CSS = `
.nb-resume { position: fixed; right: 20px; top: 64px; bottom: 96px; width: min(440px, calc(100vw - 32px)); z-index: 19;
  display: flex; flex-direction: column; background: ${CREAM}; color: ${INK}; border: 1px solid ${INK};
  box-shadow: 6px 6px 0 rgba(46,58,89,.18); font: 13.5px/1.5 ${S.FONT.text}; }
.nb-resume * { box-sizing: border-box; }
.nb-resume .bar { display: flex; align-items: center; justify-content: space-between; padding: 8px 16px;
  border-bottom: 3px double ${INK}; font: 12px/1 ${S.FONT.text}; letter-spacing: .14em; text-transform: uppercase; }
.nb-resume .bar button { font: 18px/1 ${S.FONT.display}; background: none; border: 1px solid ${INK}; color: ${INK};
  width: 30px; height: 26px; cursor: pointer; padding: 0; }
.nb-resume .bar button:disabled { opacity: .3; cursor: default; }
.nb-resume .bar .x { margin-left: 8px; }
.nb-resume .bar span { flex: 1; text-align: center; }
.nb-resume-tab { position: fixed; right: 20px; top: 64px; z-index: 19; cursor: pointer; padding: 9px 16px;
  background: ${CREAM}; color: ${INK}; border: 1px solid ${INK}; box-shadow: 4px 4px 0 rgba(46,58,89,.18);
  font: 15px/1 ${S.FONT.display}; letter-spacing: .02em; }
.nb-resume-tab small { display: block; margin-top: 5px; font: 11px/1 ${S.FONT.text}; color: ${WINE}; letter-spacing: .1em; text-transform: uppercase; }
.nb-resume .page { flex: 1; overflow-y: auto; padding: 16px 20px 8px; }
.nb-resume .head { display: grid; grid-template-columns: 116px 1fr; gap: 16px; align-items: start; }
.nb-resume .photo { width: 116px; height: 150px; border: 1px solid ${INK}; padding: 4px; background: #fff; }
.nb-resume .photo canvas { width: 100%; height: 100%; display: block; }
.nb-resume .kicker { font-size: 11px; letter-spacing: .16em; text-transform: uppercase; color: ${WINE}; }
.nb-resume h2 { font: 19px/1.2 ${S.FONT.display}; margin: 4px 0 8px; }
.nb-resume .role { font-style: italic; }
.nb-resume hr { border: 0; border-top: 1px solid ${INK}; margin: 14px 0 10px; }
.nb-resume hr.thin { border-top: 1px dashed ${SEAM}; margin: 10px 0; }
.nb-resume h3 { font: 11.5px/1 ${S.FONT.text}; letter-spacing: .18em; text-transform: uppercase; margin: 0 0 8px; }
.nb-resume dl { display: grid; grid-template-columns: auto 1fr; margin: 0; }
.nb-resume dt { white-space: nowrap; padding-right: 6px; }
.nb-resume dt::after { content: " ……………………………………………"; color: ${SEAM}; }
.nb-resume dt { overflow: hidden; max-width: 150px; }
.nb-resume dd { margin: 0; text-align: right; }
.nb-resume .two { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.nb-resume .sw { display: flex; gap: 6px; margin-top: 2px; }
.nb-resume .sw i { width: 26px; height: 26px; border: 1px solid ${INK}; display: block; }
.nb-resume .sw + small { display: block; margin-top: 6px; font-size: 11px; color: ${SEAM}; }
.nb-resume ol { margin: 0; padding-left: 1.6em; }
.nb-resume ol li { margin-bottom: 6px; text-align: justify; hyphens: auto; }
.nb-resume ol li::marker { font-size: 11px; color: ${WINE}; }
.nb-resume .ref { font-size: 11.5px; word-break: break-all; }
.nb-resume .ref a { color: ${INK}; }
.nb-resume .dots { display: flex; gap: 6px; justify-content: center; padding: 8px 0 0; }
.nb-resume .dots b { width: 7px; height: 7px; border-radius: 50%; border: 1px solid ${INK}; cursor: pointer; }
.nb-resume .dots b.on { background: ${INK}; }
.nb-resume .foot { border-top: 3px double ${INK}; padding: 7px 16px; font-size: 12px; display: flex; justify-content: space-between; gap: 8px; }
.nb-resume .foot span:last-child { color: ${WINE}; white-space: nowrap; }
.nb-resume .foot.ready { background: ${WINE}; color: ${CREAM}; font: 15px/1.3 ${S.FONT.display}; padding: 10px 16px; }   /* 做好了：醒目提示 */
.nb-resume .foot.ready span:first-child { display: none; }
.nb-resume .foot.ready span:last-child { color: ${CREAM}; white-space: normal; }
`;

export class Resume {
  constructor() {
    this.el = null; this.tab = null; this.dancers = []; this.i = 0; this.photos = new Map(); this.status = ""; this.offering = false;
  }

  _build() {
    if (this.el) return;
    if (!document.getElementById("nb-resume-css")) {
      const st = document.createElement("style"); st.id = "nb-resume-css"; st.textContent = CSS; document.head.appendChild(st);
    }
    const el = document.createElement("div"); el.className = "nb-resume"; el.style.display = "none";
    el.innerHTML = `<div class="bar"><button data-k="-1" aria-label="Previous">‹</button><span></span><button data-k="1" aria-label="Next">›</button><button class="x" aria-label="Close">×</button></div>
      <div class="page"></div><div class="dots"></div>
      <div class="foot"><span>News Ball · casting file</span><span></span></div>`;
    // 简历上的点击、滚轮不要传给街道（不然会锁鼠标 / 转镜头）
    for (const ev of ["mousedown", "pointerdown", "click", "wheel"]) el.addEventListener(ev, e => e.stopPropagation());
    el.addEventListener("click", e => { if (e.target.closest("button")) e.target.closest("button").blur(); });   // 点完松开焦点：Enter 还是"开演"
    el.querySelectorAll(".bar button[data-k]").forEach(b => b.addEventListener("click", () => this.go(this.i + Number(b.dataset.k))));
    el.querySelector(".bar .x").addEventListener("click", () => this.hide());
    document.body.appendChild(el);
    this.el = el;
    // 打开简历的按钮（只在等 Blender 时出现）
    const tab = document.createElement("button"); tab.className = "nb-resume-tab"; tab.style.display = "none";
    tab.innerHTML = `Read the dancers’ résumés<small>while Blender is filming</small>`;
    for (const ev of ["mousedown", "pointerdown", "click", "wheel"]) tab.addEventListener(ev, e => e.stopPropagation());
    tab.addEventListener("click", () => { tab.blur(); this.show(); });
    document.body.appendChild(tab);
    this.tab = tab;
  }

  // 进剧院：自动打开简历；等待中关掉后留一个按钮可以再打开
  offer(dancers) {
    this._build();
    this.dancers = dancers; this.i = 0; this.offering = true;
    this.el.querySelector(".foot").classList.remove("ready");
    this.show();
  }
  show() {
    if (!this.dancers.length) return;
    this.tab.style.display = "none";
    this.el.style.display = "flex";
    this._render();
  }
  // 用户点 × 关掉：等待中按钮回来，可以再打开
  hide() {
    if (this.el) this.el.style.display = "none";
    if (this.tab) this.tab.style.display = this.offering ? "block" : "none";
    if (this.onHide) this.onHide();
  }
  // 视频做好：按钮不再出现；简历如果开着就留着，底栏醒目提示可以开演
  ready() {
    this.offering = false;
    if (this.tab) this.tab.style.display = "none";
    this.setStatus("The show is ready · keep reading, or close this file (×) to watch");
    if (this.el) this.el.querySelector(".foot").classList.add("ready");
  }
  // 离开剧院：全部收掉
  close() {
    this.offering = false;
    if (this.el) { this.el.style.display = "none"; this.el.querySelector(".foot").classList.remove("ready"); }
    if (this.tab) this.tab.style.display = "none";
    this.photos.clear(); this.i = 0; this.dancers = [];
  }
  get isOpen() { return !!this.el && this.el.style.display !== "none"; }

  go(i) {
    if (!this.dancers.length) return;
    this.i = Math.max(0, Math.min(this.dancers.length - 1, i));
    this._render();
  }

  setStatus(text) {
    this.status = text;
    if (this.el) this.el.querySelector(".foot span:last-child").textContent = text;
  }

  // 亮相图（img）按 layout.json 裁出每人的照片：以脚到头顶的高度为准，上下留边，3:4 竖幅
  setPhoto(img, layout) {
    const W = img.naturalWidth || img.width, H = img.naturalHeight || img.height;
    for (const l of layout.dancers) {
      const foot = (1 - l.foot_v) * H, head = (1 - l.head_v) * H, h = (foot - head) * 1.5, w = h * 116 / 150;    // 留宽一点：伸出去的手臂也拍进来
      const cx = l.u * W, top = head - (foot - head) * 0.3;
      const c = document.createElement("canvas"); c.width = 232; c.height = 300;
      c.getContext("2d").drawImage(img, cx - w / 2, top, w, h, 0, 0, c.width, c.height);
      this.photos.set(String(l.id), c);
    }
    if (this.isOpen) this._render();
  }

  _photo(d) {
    const box = this.el.querySelector(".photo"); box.innerHTML = "";
    const src = this.photos.get(String(d.id));
    const c = document.createElement("canvas"); c.width = 232; c.height = 300;
    const g = c.getContext("2d");
    if (src) g.drawImage(src, 0, 0);
    else {                                                              // 还没拍：浅色底 + 笔迹（就是她要摆的姿势的形状）
      g.fillStyle = S.css(S.PALETTE.sky); g.fillRect(0, 0, 232, 300);
      g.strokeStyle = SEAM; g.lineWidth = 4; g.lineJoin = g.lineCap = "round"; g.beginPath();
      d.glyph.forEach(([x, y], k) => { const px = 116 + x * 80, py = 130 - y * 80; k ? g.lineTo(px, py) : g.moveTo(px, py); }); g.stroke();
      g.fillStyle = INK; g.textAlign = "center"; g.font = `20px ${S.FONT.text}`;
      g.fillText("Photo shoot", 116, 250); g.fillText("in Blender…", 116, 274);
    }
    box.appendChild(c);
  }

  _glyphSVG(d) {
    const pts = d.glyph.map(([x, y]) => `${(60 + x * 50).toFixed(1)},${(60 - y * 50).toFixed(1)}`).join(" ");
    return `<svg viewBox="0 0 120 120" width="84" height="84" aria-label="handwriting"><polyline points="${pts}" fill="none"
      stroke="${WINE}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  }

  _render() {
    const d = this.dancers[this.i]; if (!d) return;
    const n = this.dancers.length, el = this.el;
    el.querySelector(".bar span").textContent = `Dancer Nº ${this.i + 1} of ${n}`;
    el.querySelector('.bar button[data-k="-1"]').disabled = this.i === 0;
    el.querySelector('.bar button[data-k="1"]').disabled = this.i === n - 1;
    const pct = (v) => v == null ? "—" : `${Math.round(v * 100)}%`;
    const text = (d.text && d.text.length) ? d.text : [];
    el.querySelector(".page").innerHTML = `
      <div class="head">
        <div class="photo"></div>
        <div>
          <div class="kicker">${esc(d.topic)} · voice ${esc(d.note)}</div>
          <h2>${esc(d.title)}</h2>
          <div class="role">${esc(d.genre || "Dancer")}</div>
        </div>
      </div>
      <hr>
      <h3>Personal details</h3>
      <dl>
        <dt>Born</dt><dd>${esc(nice(d.date))}</dd>
        <dt>Length</dt><dd>${esc(d.words)} words · ${esc(d.sentences)} sentences</dd>
        <dt>Topic</dt><dd>${esc(d.topic)}${d.topic_p != null ? ` (p ${Number(d.topic_p).toFixed(2)})` : ""}</dd>
        <dt>Voice</dt><dd>${esc(d.note)} · ${Number(d.freq).toFixed(1)} Hz</dd>
        <dt>Named things</dt><dd>${pct(d.entity_share)}</dd>
        <dt>Hedges / 100 words</dt><dd>${d.hedge_density == null ? "—" : Number(d.hedge_density).toFixed(2)}</dd>
      </dl>
      <hr>
      <h3>Training</h3>
      <dl>
        <dt>School</dt><dd>AIST++ · ${esc(d.genre)}</dd>
        <dt>Routine</dt><dd>${esc(d.seq)}</dd>
        <dt>Signature pose</dt><dd>frame ${esc(d.match_frame)} · ${esc(d.angle)}°</dd>
        <dt>Stage walk</dt><dd>${esc(d.walk || "—")}</dd>
      </dl>
      <hr>
      <div class="two">
        <div><h3>Signature</h3>${this._glyphSVG(d)}</div>
        <div><h3>Wardrobe</h3><div class="sw">${d.palette.map(h => `<i style="background:${esc(h)}"></i>`).join("")}</div>
          <small>colours from the news photo</small></div>
      </div>
      <hr>
      <h3>Personal statement</h3>
      ${text.length ? `<ol>${text.map(s => `<li>${esc(s)}</li>`).join("")}</ol>` : `<p><i>(the full text is not in this script yet)</i></p>`}
      <hr class="thin">
      <h3>References</h3>
      <div class="ref">${d.link ? `<a href="${esc(d.link)}" target="_blank" rel="noopener">${esc(d.link)}</a>` : "—"}</div>`;
    el.querySelector(".page").scrollTop = 0;
    el.querySelector(".dots").innerHTML = this.dancers.map((_, k) => `<b class="${k === this.i ? "on" : ""}" data-k="${k}"></b>`).join("");
    el.querySelectorAll(".dots b").forEach(b => b.addEventListener("click", () => this.go(Number(b.dataset.k))));
    el.querySelector(".foot span:last-child").textContent = this.status;
    this._photo(d);
  }
}
