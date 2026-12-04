// 新闻小镇 · 剧院 · 舞者简历
//
// 用户按 "Start the show" 时，屏幕正中浮起一摞"舞者简历"（进剧院时不弹；用户 12-04 定）：
//   每位舞者一张纸，像一份真的简历：顶上姓名栏 + 照片，下面用分割线分成几段
//   （Personal details / Training / Signature & wardrobe / Statement = 新闻原文 / References），最底下一行显示 Blender 正在做什么。
//   3D 纸张（用户 12-04 要求）：用浏览器的 CSS 3D 变换，纸叠成一摞，后面几张错开、略歪，看得到纸边；
//   翻页像换纸：下一页 → 最上面那张被抽走（往左上方飞出、翻起），再滑到整摞最底下；上一页 → 最底下那张从左边飞回来盖在最上面。
//   鼠标在屏幕上移动时整摞纸跟着微微倾斜。左右两边的箭头、下面的小圆点翻页，右上角 × 关掉
//   （等待中关掉后右上角留一个 "Read the dancers' résumés" 按钮，可以再打开）。
// 视频做好后：按钮不再出现；简历如果开着就留着，底栏醒目地提示演出就绪，用户接着看或者点 × 直接看表演。
// 照片：Blender 第 1 帧亮相图（lineup.png）按 layout.json 里每人的位置裁出来；亮相图出来前先显示"正在拍照"。
// 数据：show.json 的 dancers（theatre_backend.py 写进去的 text = 新闻原文逐句、link、lean_per100、hedge_density）。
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

const FLY = 420;                 // 一张纸飞出 / 飞回的时间（毫秒）
const BACK = 4;                  // 后面最多露出几张纸边
// 纸的颗粒：SVG 噪点，叠在奶白底色上（很淡）
const GRAIN = `url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 .18  0 0 0 0 .2  0 0 0 0 .3  0 0 0 .07 0'/></filter><rect width='100%' height='100%' filter='url(%23n)'/></svg>")`;

const CSS = `
.nb-cv { position: fixed; inset: 0; z-index: 19; display: none; align-items: center; justify-content: center;
  pointer-events: none; perspective: 1500px; background: radial-gradient(ellipse at center, rgba(46,58,89,.10), rgba(46,58,89,.28)); }
.nb-cv * { box-sizing: border-box; }
.nb-cv .stage { position: relative; width: min(500px, 78vw); height: min(calc(100vh - 240px), 740px); margin-bottom: 60px; pointer-events: auto;
  transform-style: preserve-3d; transition: transform .25s ease-out; }
.nb-cv .stage.enter { animation: nb-cv-in .55s cubic-bezier(.2,.8,.2,1) both; }
@keyframes nb-cv-in { from { opacity: 0; transform: translateY(60px) rotateX(28deg) scale(.92); } to { opacity: 1; } }
.nb-cv .sheet { position: absolute; inset: 0; display: flex; flex-direction: column; color: ${INK};
  background-color: ${CREAM}; background-image: ${GRAIN}, linear-gradient(135deg, rgba(255,255,255,.55), rgba(255,255,255,0) 45%, rgba(46,58,89,.05));
  border: 1px solid rgba(46,58,89,.25); border-radius: 2px; font: 13.5px/1.5 ${S.FONT.text};
  box-shadow: 0 1px 2px rgba(46,58,89,.18), 0 18px 40px rgba(46,58,89,.28), 0 40px 80px rgba(46,58,89,.16);
  transition: transform ${FLY}ms cubic-bezier(.3,.7,.2,1), opacity ${FLY}ms; backface-visibility: hidden; }
.nb-cv .sheet::after { content: ""; position: absolute; left: 6%; right: 6%; bottom: -10px; height: 18px; z-index: -1;
  background: radial-gradient(ellipse at center, rgba(46,58,89,.35), transparent 70%); filter: blur(4px); }   /* 纸底下的影子 */
.nb-cv .sheet.back .page, .nb-cv .sheet.back .foot { pointer-events: none; }
.nb-cv .bar { padding: 12px 22px 8px; border-bottom: 3px double ${INK}; display: flex; justify-content: space-between; align-items: baseline;
  font: 11.5px/1 ${S.FONT.text}; letter-spacing: .16em; text-transform: uppercase; }
.nb-cv .bar b { font-weight: normal; color: ${WINE}; }
.nb-cv .page { flex: 1; overflow-y: auto; padding: 16px 24px 10px; }
.nb-cv .head { display: grid; grid-template-columns: 116px 1fr; gap: 16px; align-items: start; }
.nb-cv .photo { width: 116px; height: 150px; border: 1px solid ${INK}; padding: 4px; background: #fff; transform: rotate(-1.2deg);
  box-shadow: 1px 2px 4px rgba(46,58,89,.25); }
.nb-cv .photo canvas { width: 100%; height: 100%; display: block; }
.nb-cv .kicker { font-size: 11px; letter-spacing: .16em; text-transform: uppercase; color: ${WINE}; }
.nb-cv h2 { font: 19px/1.2 ${S.FONT.display}; margin: 4px 0 8px; }
.nb-cv .role { font-style: italic; }
.nb-cv hr { border: 0; border-top: 1px solid ${INK}; margin: 14px 0 10px; }
.nb-cv hr.thin { border-top: 1px dashed ${SEAM}; margin: 10px 0; }
.nb-cv h3 { font: 11.5px/1 ${S.FONT.text}; letter-spacing: .18em; text-transform: uppercase; margin: 0 0 8px; }
.nb-cv dl { display: grid; grid-template-columns: auto 1fr; margin: 0; }
.nb-cv dt { white-space: nowrap; padding-right: 6px; overflow: hidden; max-width: 150px; }
.nb-cv dt::after { content: " ……………………………………………"; color: ${SEAM}; }
.nb-cv dd { margin: 0; text-align: right; }
.nb-cv .two { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.nb-cv .sw { display: flex; gap: 6px; margin-top: 2px; }
.nb-cv .sw i { width: 26px; height: 26px; border: 1px solid ${INK}; display: block; }
.nb-cv .sw + small { display: block; margin-top: 6px; font-size: 11px; color: ${SEAM}; }
.nb-cv ol { margin: 0; padding-left: 1.6em; }
.nb-cv ol li { margin-bottom: 6px; text-align: justify; hyphens: auto; }
.nb-cv ol li::marker { font-size: 11px; color: ${WINE}; }
.nb-cv .ref { font-size: 11.5px; word-break: break-all; }
.nb-cv .ref a { color: ${INK}; }
.nb-cv .foot { border-top: 3px double ${INK}; padding: 8px 22px; font-size: 12px; display: flex; justify-content: space-between; gap: 8px; }
.nb-cv .foot span:last-child { color: ${WINE}; white-space: nowrap; }
.nb-cv .foot.ready { background: ${WINE}; color: ${CREAM}; font: 15px/1.3 ${S.FONT.display}; padding: 11px 22px; }   /* 做好了：醒目提示 */
.nb-cv .foot.ready span:first-child { display: none; }
.nb-cv .foot.ready span:last-child { color: ${CREAM}; white-space: normal; }
.nb-cv .x { position: absolute; top: -16px; right: -16px; width: 34px; height: 34px; border-radius: 50%; transform: translateZ(40px);
  border: 1px solid ${INK}; background: ${CREAM}; color: ${INK}; font: 20px/1 ${S.FONT.display}; cursor: pointer; z-index: 999;
  box-shadow: 0 3px 8px rgba(46,58,89,.3); }
.nb-cv .nav { position: absolute; top: 50%; width: 46px; height: 46px; margin-top: -23px; border-radius: 50%; cursor: pointer;
  border: 1px solid ${INK}; background: ${CREAM}; color: ${INK}; font: 26px/1 ${S.FONT.display}; z-index: 999;
  box-shadow: 0 4px 10px rgba(46,58,89,.3); transform: translateZ(40px); }
.nb-cv .nav.prev { left: -70px; } .nb-cv .nav.next { right: -70px; }
.nb-cv .nav:disabled { opacity: .3; cursor: default; }
.nb-cv .dots { position: absolute; left: 0; right: 0; bottom: -30px; display: flex; gap: 8px; justify-content: center; }
.nb-cv .dots b { width: 9px; height: 9px; border-radius: 50%; border: 1px solid ${INK}; background: ${CREAM}; cursor: pointer; }
.nb-cv .dots b.on { background: ${INK}; }
.nb-resume-tab { position: fixed; right: 20px; top: 64px; z-index: 19; cursor: pointer; padding: 9px 16px;
  background: ${CREAM}; color: ${INK}; border: 1px solid ${INK}; box-shadow: 4px 4px 0 rgba(46,58,89,.18);
  font: 15px/1 ${S.FONT.display}; letter-spacing: .02em; }
.nb-resume-tab small { display: block; margin-top: 5px; font: 11px/1 ${S.FONT.text}; color: ${WINE}; letter-spacing: .1em; text-transform: uppercase; }
`;

// 一摞纸里第 p 张（0 = 最上面）停的位置：越往后越往右下错开、越远、歪一点
const rest = (p, k) => p === 0 ? "translate3d(0,0,0) rotateZ(0deg)"
  : `translate3d(${p * 12}px, ${p * 9}px, ${-p * 26}px) rotateZ(${((k * 37) % 5 - 2) * 0.6 + (p % 2 ? 1.6 : -1.2)}deg)`;
const OUT = "translate3d(-118%, -8%, 140px) rotateZ(-13deg) rotateY(28deg)";   // 被抽走时飞到的地方（左上方、翻起）

export class Resume {
  constructor() {
    this.el = null; this.tab = null; this.dancers = []; this.sheets = []; this.i = 0; this.photos = new Map();
    this.status = ""; this.offering = false; this.isReady = false; this.busy = false;
  }

  _build() {
    if (this.el) return;
    if (!document.getElementById("nb-resume-css")) {
      const st = document.createElement("style"); st.id = "nb-resume-css"; st.textContent = CSS; document.head.appendChild(st);
    }
    const el = document.createElement("div"); el.className = "nb-cv";
    el.innerHTML = `<div class="stage"><button class="nav prev" aria-label="Previous">‹</button><button class="nav next" aria-label="Next">›</button>
      <button class="x" aria-label="Close">×</button><div class="dots"></div></div>`;
    const stage = el.querySelector(".stage");
    // 简历上的点击、滚轮不要传给街道（不然会锁鼠标 / 转镜头）；点完按钮松开焦点：Enter 还是"开演"
    for (const ev of ["mousedown", "pointerdown", "click", "wheel"]) stage.addEventListener(ev, e => e.stopPropagation());
    stage.addEventListener("click", e => { const b = e.target.closest("button"); if (b) b.blur(); });
    stage.querySelector(".prev").addEventListener("click", () => this.go(this.i - 1));
    stage.querySelector(".next").addEventListener("click", () => this.go(this.i + 1));
    stage.querySelector(".x").addEventListener("click", () => this.hide());
    // 鼠标在屏幕上移动：整摞纸微微倾斜（3D 感）
    addEventListener("mousemove", e => {
      if (!this.isOpen) return;
      const dx = e.clientX / innerWidth - 0.5, dy = e.clientY / innerHeight - 0.5;
      stage.style.transform = `rotateY(${(dx * 9).toFixed(2)}deg) rotateX(${(-dy * 7).toFixed(2)}deg)`;
    });
    document.body.appendChild(el);
    this.el = el; this.stage = stage;
    // 重新打开简历的按钮（只在等 Blender 时、用户关掉简历后出现）
    const tab = document.createElement("button"); tab.className = "nb-resume-tab"; tab.style.display = "none";
    tab.innerHTML = `Read the dancers’ résumés<small>while Blender is filming</small>`;
    for (const ev of ["mousedown", "pointerdown", "click", "wheel"]) tab.addEventListener(ev, e => e.stopPropagation());
    tab.addEventListener("click", () => { tab.blur(); this.show(); });
    document.body.appendChild(tab);
    this.tab = tab;
  }

  // 按开演：自动打开简历；等待中关掉后留一个按钮可以再打开
  offer(dancers) {
    this._build();
    this.dancers = dancers; this.i = 0; this.offering = true; this.isReady = false;
    this._makeSheets();
    this.show();
  }
  show() {
    if (!this.dancers.length) return;
    this.tab.style.display = "none";
    this.el.style.display = "flex";
    this.stage.classList.remove("enter"); void this.stage.offsetWidth; this.stage.classList.add("enter");   // 从下面浮上来
    this._place();
  }
  // 用户点 × 关掉：等待中按钮回来，可以再打开
  hide() {
    if (this.el) this.el.style.display = "none";
    if (this.tab) this.tab.style.display = this.offering ? "block" : "none";
    if (this.onHide) this.onHide();
  }
  // 视频做好：按钮不再出现；简历如果开着就留着，底栏醒目提示可以开演
  ready() {
    this.offering = false; this.isReady = true;
    if (this.tab) this.tab.style.display = "none";
    this.setStatus("The show is ready · keep reading, or close this file (×) to watch");
  }
  // 离开剧院：全部收掉
  close() {
    this.offering = false; this.isReady = false;
    if (this.el) this.el.style.display = "none";
    if (this.tab) this.tab.style.display = "none";
    for (const s of this.sheets) s.remove();
    this.sheets = []; this.photos.clear(); this.i = 0; this.dancers = [];
  }
  get isOpen() { return !!this.el && this.el.style.display !== "none"; }

  setStatus(text) {
    this.status = text;
    for (const s of this.sheets) {
      s.querySelector(".foot span:last-child").textContent = text;
      s.querySelector(".foot").classList.toggle("ready", this.isReady);
    }
  }

  // ---------------------------------------------------------------- 一摞纸
  _makeSheets() {
    for (const s of this.sheets) s.remove();
    const n = this.dancers.length;
    this.sheets = this.dancers.map((d, k) => {
      const s = document.createElement("div"); s.className = "sheet";
      s.innerHTML = `<div class="bar"><span>News Ball · casting file</span><b>Nº ${k + 1} / ${n}</b></div>
        <div class="page">${this._pageHTML(d)}</div>
        <div class="foot"><span>Dancer Nº ${k + 1} of ${n}</span><span></span></div>`;
      this.stage.insertBefore(s, this.stage.firstChild);
      this._photo(s, d);
      return s;
    });
    this.setStatus(this.status);
    this.stage.querySelector(".dots").innerHTML = this.dancers.map((_, k) => `<b data-k="${k}"></b>`).join("");
    this.stage.querySelectorAll(".dots b").forEach(b => b.addEventListener("click", () => this.go(Number(b.dataset.k))));
  }

  // 每张纸摆到自己在这摞里的位置（第 i 张在最上面，后面按顺序往下排）
  _place() {
    const n = this.sheets.length;
    this.sheets.forEach((s, k) => {
      const p = (k - this.i + n) % n;
      s.style.zIndex = String(100 - p);
      s.style.transform = rest(p, k);
      s.style.opacity = p > BACK ? "0" : "1";
      s.classList.toggle("back", p > 0);
    });
    this.stage.querySelector(".prev").disabled = this.i === 0;
    this.stage.querySelector(".next").disabled = this.i === n - 1;
    this.stage.querySelectorAll(".dots b").forEach((b, k) => b.classList.toggle("on", k === this.i));
  }

  // 翻到第 t 张：往后翻 = 最上面那张被抽走、滑到最底下；往前翻 = 第 t 张从左边飞回来盖在最上面
  go(t) {
    const n = this.sheets.length;
    if (this.busy || t < 0 || t >= n || t === this.i) return;
    this.busy = true;
    const cur = this.sheets[this.i];
    if (t > this.i) {
      cur.style.transform = OUT; cur.style.opacity = "1";               // 抽走：先飞出去（还在最上面）
      this.i = t;
      // 其他纸往前补位；飞出去的那张等飞到外面后，再沉到最底下、滑回这摞的后面
      this.sheets.forEach((s, k) => { if (s !== cur) { const p = (k - t + n) % n; s.style.transform = rest(p, k); s.style.opacity = p > BACK ? "0" : "1"; s.classList.toggle("back", p > 0); } });
      setTimeout(() => { this._place(); setTimeout(() => { this.busy = false; }, FLY); }, FLY * 0.85);
    } else {
      const inc = this.sheets[t];
      inc.style.transition = "none"; inc.style.zIndex = "200"; inc.style.opacity = "1"; inc.style.transform = OUT;   // 先放到左上方外面
      void inc.offsetWidth; inc.style.transition = "";
      this.i = t; this._place(); inc.style.zIndex = "200";                // 飞回来盖在最上面
      setTimeout(() => { inc.style.zIndex = "100"; this.busy = false; }, FLY);
    }
    const page = this.sheets[t].querySelector(".page"); if (page) page.scrollTop = 0;
    this.stage.querySelector(".prev").disabled = t === 0;
    this.stage.querySelector(".next").disabled = t === n - 1;
    this.stage.querySelectorAll(".dots b").forEach((b, k) => b.classList.toggle("on", k === t));
  }

  // ---------------------------------------------------------------- 照片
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
    this.sheets.forEach((s, k) => this._photo(s, this.dancers[k]));
  }

  _photo(sheet, d) {
    const box = sheet.querySelector(".photo"); if (!box || !d) return;
    box.innerHTML = "";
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

  // ---------------------------------------------------------------- 一张简历的内容（分割线排版）
  _pageHTML(d) {
    const text = (d.text && d.text.length) ? d.text : [];
    return `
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
        ${d.lean_per100 != null
          ? "<dt>Named things / 100 words</dt><dd>" + Number(d.lean_per100).toFixed(2) + "</dd>"
          : "<dt>Named things</dt><dd>" + (d.entity_share == null ? "—" : Math.round(d.entity_share * 100) + "%") + "</dd>"}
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
  }
}
