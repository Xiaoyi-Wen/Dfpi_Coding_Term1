// 电器行橱窗 · News Town Tonight
// 入口右侧"电器行"的橱窗里摆着一组复古电视（中间一台主机 + 左右各一台小机，左右对称），
// 三台同时播同一段今日播报。店面外壳（墙、招牌、遮篷、橱窗框、玻璃）由街道会话做，这里只做橱窗里面的东西。
// 屏幕画面用 <canvas> 画好，当作贴图贴到三台电视的屏幕上（共用一张贴图，所以一定同步）；
// 声音用浏览器自带的朗读功能（Web Speech API），念到哪个词，字幕就亮到哪个词。
// 颜色、字体、材质都从共用风格模块 ../lib/town_style.js 拿（粉彩对称小镇）。
//
// 用法（小镇网页里）：
//   import { NewsTV } from "./tv/tv.js";
//   const tv = new NewsTV();                   // 原点 = 橱窗底边正中，正面朝 +z，东西都在 z < 0 一侧（玻璃后面）
//   tv.group.position.set(橱窗底边中点);  scene.add(tv.group);
//   await tv.load("../raw/tv/");               // 放 latest.json 和各期播报的文件夹
//   tv.refresh();                              // 不用 await：请后端（server.py）看新闻有没有重新抓过，重写了稿子就换上新稿
//   tv.play();                                 // 开始播报。必须在一次按键 / 点击之后调用（浏览器的规定）
//   tv.watchShot(camera) → {position, lookAt}  // 看电视机位：按 E 后把镜头缓动到这里（第三人称看不清字幕）
//   tv.triggerPoint() / tv.triggerRadius        // 小人离这个点 2 m 以内时提示"按 E"
//   每一帧：tv.update(秒数)
// 尺寸：按橱窗约 2.2 m 宽 × 1.9 m 高做，实际占 2.1 m 宽 × 约 1.6 m 高（含天线）× 0.9 m 深。
//
// 播报数据来自 scripts/tv_broadcast.py 生成的 broadcast.json。

import * as THREE from "three";
import * as S from "../lib/town_style.js";

const W = 1280, H = 720;                     // 屏幕画面的像素大小（16:9）

// 画屏幕用的颜色（canvas 要 "#rrggbb" 字符串）
const P = {
  sky: S.css(S.SHOP.plaza), cream: S.css(S.PALETTE.cream), ink: S.css(S.PALETTE.ink), wine: S.css(S.SHOP.theatre),
};
const SKY_LIGHT = "#BFD8E3", INK_SOFT = "#8E9BB5";   // 天蓝、深藏青调淡一点，只用在屏幕画面里
const font = (px) => `${px}px ${S.FONT.display}`;

export class NewsTV {
  constructor() {
    this.group = new THREE.Group();
    this.group.name = "NewsTV";
    this.state = "idle";                     // idle 待机 / playing 播报中 / done 播完
    this.waiting = false;                    // playing 里的"等声音"阶段：屏幕转加载圈，声音真正响起才开播
    // 浏览器的声音列表是慢慢载入的（第一次 getVoices() 常常是空的），先叫它开始载
    if (window.speechSynthesis) { speechSynthesis.getVoices(); speechSynthesis.addEventListener?.("voiceschanged", () => {}); }
    this.data = null;
    this.images = {};
    this.sentence = -1;                      // 正在念第几句
    this.wordIndex = -1;                     // 这一句念到第几个词
    this.story = null;                       // 画面右边正在显示的新闻
    this.mouth = 0;                          // 主持人嘴张开的程度 0–1
    this.t = 0;
    this.voiceName = "";
    this._build();
  }

  // ---------- 3D 模型：橱窗陈列（单位米；原点 = 橱窗底边正中；左右对称） ----------
  //   奶白两级展台 → 中间台子上一台主机（带 V 形天线和 ON AIR 小灯）
  //                → 左右各一台带细腿的小机，微微朝中间转
  //   展台前沿一张奶白小卡片：当天播报的真实信息（节目名、几条新闻、日期）
  _build() {
    const cream = S.mat.trim(), sky = S.mat.wall(S.SHOP.plaza), ink = S.mat.ink();
    const add = (parent, geo, mat, x, y, z) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); parent.add(m); return m; };
    const g = this.group;

    // 共用的屏幕贴图
    this.canvas = document.createElement("canvas");
    this.canvas.width = W; this.canvas.height = H;
    this.ctx = this.canvas.getContext("2d");
    this.texture = new THREE.CanvasTexture(this.canvas);
    this.texture.colorSpace = THREE.SRGBColorSpace;
    this.texture.anisotropy = 8;
    this.screenMat = new THREE.MeshBasicMaterial({ map: this.texture, toneMapped: false });

    // 展台：下层通长，上层只在中间垫高主机
    add(g, new THREE.BoxGeometry(2.1, 0.12, 0.85), cream, 0, 0.06, -0.47);
    add(g, new THREE.BoxGeometry(1.1, 0.22, 0.7), cream, 0, 0.23, -0.5);
    add(g, new THREE.BoxGeometry(1.14, 0.03, 0.74), sky, 0, 0.355, -0.5);                 // 台面一圈天蓝压边

    // 中间主机：坐在 0.37 m 高的台子上
    const main = this._makeSet({ w: 0.9, h: 0.74, d: 0.52, antenna: true, legs: false });
    main.position.set(0, 0.37, -0.52);
    this.mainScreenY = 0.37 + 0.74 * 0.58;                                                 // 主机屏幕中心离橱窗底边的高度（看电视机位用）
    g.add(main);

    // 左右小机：细腿，微微朝中间转
    for (const side of [-1, 1]) {
      const small = this._makeSet({ w: 0.56, h: 0.47, d: 0.4, antenna: false, legs: true });
      small.position.set(side * 0.8, 0.12, -0.45);
      small.rotation.y = -side * 0.28;
      g.add(small);
    }

    // 展台前沿的小卡片（数据读进来后再写字）
    this.cardCanvas = document.createElement("canvas");
    this.cardCanvas.width = 640; this.cardCanvas.height = 200;
    this.cardTex = new THREE.CanvasTexture(this.cardCanvas);
    this.cardTex.colorSpace = THREE.SRGBColorSpace;
    const card = add(g, new THREE.PlaneGeometry(0.48, 0.15), new THREE.MeshStandardMaterial({ map: this.cardTex, roughness: 0.9 }),
                     0, 0.19, -0.12);
    card.rotation.x = -0.35;                                                                 // 斜靠着，像价签
    add(g, new THREE.BoxGeometry(0.5, 0.012, 0.06), ink, 0, 0.125, -0.1);                   // 卡片的小托条
    this._drawCard();

    g.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
    this._draw();
  }

  // 一台复古电视：圆角天蓝机身 + 奶白屏幕框 + 两个旋钮（+ 天线 / 细腿）；原点在底面正中
  _makeSet({ w, h, d, antenna, legs }) {
    const set = new THREE.Group();
    const cream = S.mat.trim(), sky = S.mat.wall(S.SHOP.plaza), ink = S.mat.ink();
    const add = (geo, mat, x, y, z) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); set.add(m); return m; };
    const lift = legs ? h * 0.42 : 0;                                                         // 有腿的话机身抬高

    const r = Math.min(w, h) * 0.14;
    add(new THREE.ExtrudeGeometry(roundRect(w, h, r), { depth: d, bevelEnabled: true, bevelThickness: 0.012,
        bevelSize: 0.012, bevelSegments: 3 }), sky, 0, lift + h / 2, -d / 2);

    // 屏幕：占机身宽 78%，偏上；下面留一条放旋钮
    const sw = w * 0.78, sh = sw * 9 / 16, sy = lift + h * 0.58, front = d / 2 + 0.012;
    const frame = roundRect(sw + w * 0.08, sh + w * 0.08, w * 0.05);
    frame.holes.push(roundRect(sw, sh, w * 0.02));
    add(new THREE.ExtrudeGeometry(frame, { depth: 0.015, bevelEnabled: false }), cream, 0, sy, front);
    add(new THREE.PlaneGeometry(sw, sh), this.screenMat, 0, sy, front + 0.005);

    const ky = lift + h * 0.12;
    for (const x of [-w * 0.32, w * 0.32]) {
      const knob = add(new THREE.CylinderGeometry(w * 0.045, w * 0.05, 0.03, 24), cream, x, ky, front + 0.015);
      knob.rotation.x = Math.PI / 2;
      add(new THREE.BoxGeometry(w * 0.01, w * 0.045, 0.006), ink, x, ky + w * 0.006, front + 0.032);
    }
    // 中间一条深藏青横线当作喇叭格栅
    for (let k = -1; k <= 1; k++) add(new THREE.BoxGeometry(w * 0.3, h * 0.012, 0.006), ink, 0, ky + k * h * 0.035, front + 0.003);

    if (legs) {
      for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
        const leg = add(new THREE.CylinderGeometry(0.012, 0.018, lift, 10), cream, sx * w * 0.36, lift / 2, sz * d * 0.32);
        leg.rotation.z = sx * 0.12; leg.rotation.x = -sz * 0.12;                              // 50 年代式外撇细腿
      }
    }
    if (antenna) {
      const top = lift + h;
      add(new THREE.SphereGeometry(0.05, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2), cream, 0, top, 0);
      for (const side of [-1, 1]) {
        const rod = add(new THREE.CylinderGeometry(0.008, 0.008, 0.42, 8), cream, side * 0.1, top + 0.19, 0);
        rod.rotation.z = -side * 0.5;
        add(new THREE.SphereGeometry(0.018, 12, 10), cream, side * 0.2, top + 0.37, 0);
      }
      // ON AIR 小灯：播报时慢慢变成酒红（不闪、不发光）
      // town_style 的材质是共用的（同一种颜色只有一份），小灯要变色，所以复制一份自己用
      this.lamp = add(new THREE.SphereGeometry(0.03, 16, 12), S.mat.trim().clone(), 0, top + 0.06, 0);
    }
    return set;
  }

  // 展台前沿小卡片：节目名 + 当天真实信息
  _drawCard() {
    const c = this.cardCanvas.getContext("2d"), w = 640, h = 200;
    c.fillStyle = P.cream; c.fillRect(0, 0, w, h);
    c.strokeStyle = P.ink; c.lineWidth = 4; c.strokeRect(8, 8, w - 16, h - 16);
    c.fillStyle = P.ink; c.textAlign = "center"; c.textBaseline = "middle";
    c.font = font(52); c.fillText("News Town Tonight", w / 2, 72);
    c.font = font(30);
    const d = this.data;
    c.fillText(d ? `${d.news_count} AI stories · up to ${fmtDate(d.news_until)}` : "Today's AI news", w / 2, 140);
    this.cardTex.needsUpdate = true;
  }

  // ---------- 读数据 ----------
  async load(baseUrl) {
    this.base = baseUrl.endsWith("/") ? baseUrl : baseUrl + "/";
    const { day } = await (await fetch(this.base + "latest.json", { cache: "no-store" })).json();
    this.folder = this.base + day + "/";
    this.data = await (await fetch(this.folder + "broadcast.json", { cache: "no-store" })).json();
    await Promise.all([
      S.fontsReady(),
      ...this.data.stories.filter(s => s.image).map(s => new Promise(ok => {
        const im = new Image();
        im.onload = () => { this.images[s.id] = im; ok(); };
        im.onerror = ok;
        im.src = this.folder + s.image;
      }))]);
    this.sentenceStory = this.data.sentences.map(t => this._matchStory(t));
    this.ticker = this.data.headlines.map(h => h.title).join("   ·   ");
    this._drawCard();
    this._draw();
    return this.data;
  }

  // ---------- 打开网页时更新稿子 ----------
  // 先播现有的稿子，同时请后端 POST /api/tv/refresh：新闻重新抓过就让 Ollama 重写（约几秒）。
  // 写好后重新读 latest.json；正在播报就等这一段播完再换。没有后端（比如用 http.server 打开）就什么都不做。
  async refresh(api = "/api/tv") {
    const sleep = ms => new Promise(ok => setTimeout(ok, ms));
    try {
      let st = await (await fetch(api + "/refresh", { method: "POST" })).json();
      for (let i = 0; st.state === "running" && i < 120; i++) {           // 最多等约 3 分钟
        await sleep(1500);
        st = await (await fetch(api + "/status", { cache: "no-store" })).json();
      }
      if (st.state !== "done") { if (st.error) console.warn("电视稿没更新成功，先播旧稿：", st.error); return false; }
      if (!st.changed && this.data && st.day === this.data.day) return false;   // 没变，不用重读
      while (this.state === "playing") await sleep(1000);
      this.images = {};
      await this.load(this.base);
      console.info(`电视换上新稿：${this.data.day}（${this.data.generated_at}）`);
      return true;
    } catch (e) {
      return false;                                                       // 没有后端：照旧播现有的稿子
    }
  }

  // 这一句讲的是哪条新闻：和每条新闻标题比，相同的词最多的那条（开头、结尾两句不配新闻）
  _matchStory(sentence) {
    const words = t => new Set((t.toLowerCase().match(/[a-z0-9]+/g) || []).filter(w => w.length > 3));
    const a = words(sentence);
    let best = null, bestN = 0;
    for (const s of this.data.stories) {
      let n = 0;
      for (const w of words(s.title)) if (a.has(w)) n++;
      if (n > bestN) { best = s; bestN = n; }
    }
    return best;
  }

  // ---------- 播放 ----------
  // 第一次播时浏览器的朗读引擎要先启动、声音列表可能还没载好，画面会比声音先走。
  // 所以先进"等声音"阶段（屏幕画加载圈）：等到声音列表载好、第一句真正响起（onstart）才开始画播报画面。
  async play() {
    if (!this.data) return;
    this.stop();
    const token = this._token;
    this.state = "playing";
    this.waiting = true;
    this._waitStart = performance.now();
    this.sentence = -1;
    await this._voicesReady(3000);
    if (token !== this._token) return;          // 等的时候被停掉了
    this._next();
  }

  // 声音列表载好了吗：已经有就马上返回；否则等 voiceschanged，最多等 ms 毫秒
  _voicesReady(ms) {
    if (!window.speechSynthesis || speechSynthesis.getVoices().length) return Promise.resolve();
    return new Promise(ok => {
      const done = () => { speechSynthesis.removeEventListener?.("voiceschanged", done); clearTimeout(t); ok(); };
      const t = setTimeout(done, ms);
      speechSynthesis.addEventListener?.("voiceschanged", done);
    });
  }

  stop() {
    this._token = (this._token || 0) + 1;    // 让还没念完的那一句的回调失效
    if (window.speechSynthesis) speechSynthesis.cancel();
    clearTimeout(this._startTimer);
    this.waiting = false;
    this.state = this.data ? "idle" : this.state;
    this.wordIndex = -1;
  }

  _pickVoice() {
    const want = this.data.voice || {};
    const vs = window.speechSynthesis ? speechSynthesis.getVoices() : [];
    return vs.find(v => v.name === want.name) || vs.find(v => v.lang === want.lang) ||
           vs.find(v => v.lang && v.lang.startsWith("en")) || null;
  }

  _next() {
    const token = this._token;
    this.sentence++;
    this.wordIndex = -1;
    if (this.sentence >= this.data.sentences.length) { this.state = "done"; this.story = null; return; }
    const text = this.data.sentences[this.sentence];
    this.story = this.sentenceStory[this.sentence] || null;
    this.words = text.split(/\s+/);
    this.wordStarts = [];
    let pos = 0;
    for (const w of this.words) { pos = text.indexOf(w, pos); this.wordStarts.push(pos); pos += w.length; }

    const done = () => { if (token === this._token) setTimeout(() => token === this._token && this._next(), 250); };
    const voice = window.speechSynthesis && this._pickVoice();
    if (!voice) { this._fakeSpeak(token, done); return; }      // 没有朗读功能：按时间假装念

    const u = new SpeechSynthesisUtterance(text);
    u.voice = voice; u.lang = voice.lang;
    u.rate = (this.data.voice && this.data.voice.rate) || 1;
    this.voiceName = voice.name;
    this._gotBoundary = false;
    u.onboundary = e => {
      if (token !== this._token || e.name !== "word") return;
      this._gotBoundary = true;
      let k = 0;
      while (k + 1 < this.wordStarts.length && this.wordStarts[k + 1] <= e.charIndex) k++;
      this.wordIndex = k;
      this.mouth = 1;
    };
    u.onend = () => { this.wordIndex = this.words.length - 1; done(); };
    u.onerror = () => done();
    // 有的声音不发"念到哪个词"的通知：这时按时间估算字幕进度
    this._wordTimer = null;                                    // 声音真正开始后才开始计时
    this._wordRate = 165 * u.rate / 60;                        // 每秒大约几个词
    u.onstart = () => {
      if (token !== this._token) return;
      clearTimeout(this._startTimer);
      this.waiting = false;                                    // 声音响了：加载圈换成播报画面
      this._wordTimer = performance.now();
    };
    // 等了 8 秒声音还没响（引擎卡住）：不再等，改成按时间假装念，画面照样往下走
    if (this.waiting) this._startTimer = setTimeout(() => {
      if (token !== this._token || !this.waiting) return;
      speechSynthesis.cancel();
      this._token++;
      this._fakeSpeak(this._token, () => { const t2 = this._token; setTimeout(() => t2 === this._token && this._next(), 250); });
    }, 8000);
    speechSynthesis.speak(u);
  }

  _fakeSpeak(token, done) {
    this.voiceName = "(no speech)";
    this.waiting = false;
    this._gotBoundary = false;
    this._wordTimer = performance.now();
    this._wordRate = 2.6;
    setTimeout(() => { this.wordIndex = this.words.length - 1; done(); }, this.words.length / this._wordRate * 1000 + 300);
  }

  // ---------- 每一帧 ----------
  update(dt) {
    this.t += dt;
    if (this.state === "playing" && !this._gotBoundary && this.words && this._wordTimer != null) {
      const k = Math.floor((performance.now() - this._wordTimer) / 1000 * this._wordRate);
      if (k !== this.wordIndex && k < this.words.length) { this.wordIndex = k; this.mouth = 1; }
    }
    this.mouth = Math.max(0, this.mouth - dt * 6);
    // 小灯：播报时在 1 秒里慢慢变成酒红，停了慢慢变回奶白
    this._lampMix = THREE.MathUtils.clamp((this._lampMix || 0) + (this.state === "playing" ? dt : -dt), 0, 1);
    if (this.lamp) this.lamp.material.color.set(P.cream).lerp(new THREE.Color(P.wine), this._lampMix);
    this._draw();
  }

  // ---------- 画屏幕 ----------
  _draw() {
    const c = this.ctx;
    // 演播室背景：奶白底 + 天蓝竖条（像遮篷的条纹）
    c.fillStyle = P.cream; c.fillRect(0, 0, W, H);
    c.fillStyle = SKY_LIGHT;
    for (let x = 0; x < W; x += 80) c.fillRect(x, 0, 40, H - 56);
    c.fillStyle = "rgba(244,235,221,0.55)"; c.fillRect(0, 0, W, H);

    if (this.state === "playing" && this.waiting) this._drawLoading(c);
    else if (this.state === "playing") this._drawShow(c); else this._drawIdle(c);
    this._drawBar(c);
    this._drawTicker(c);
    this.texture.needsUpdate = true;
  }

  _drawIdle(c) {
    c.textAlign = "center"; c.textBaseline = "middle";
    // 中间一块奶白牌子，深藏青双线框
    const bw = 900, bh = 380, bx = (W - bw) / 2, by = 130;
    c.fillStyle = P.cream; c.fillRect(bx, by, bw, bh);
    c.strokeStyle = P.ink; c.lineWidth = 4; c.strokeRect(bx + 10, by + 10, bw - 20, bh - 20);
    c.lineWidth = 1.5; c.strokeRect(bx + 20, by + 20, bw - 40, bh - 40);
    c.fillStyle = P.ink; c.font = font(84);
    c.fillText("News Town Tonight", W / 2, by + 130);
    c.font = font(30);
    const d = this.data;
    c.fillText(d ? `AI news · ${d.news_count} stories up to ${fmtDate(d.news_until)}` : "loading…", W / 2, by + 205);
    c.fillStyle = P.sky; c.fillRect(W / 2 - 160, by + 240, 320, 3);
    if (d) {
      c.globalAlpha = 0.6 + 0.4 * Math.sin(this.t * 2.2);
      c.fillStyle = P.ink; c.font = font(40);
      c.fillText(this.state === "done" ? "Press E to watch again" : "Press E to watch", W / 2, by + 300);
      c.globalAlpha = 1;
    }
  }

  // 等声音时的画面：节目牌子 + 转圈的小点 + "Tuning in…"
  _drawLoading(c) {
    c.textAlign = "center"; c.textBaseline = "middle";
    const bw = 900, bh = 380, bx = (W - bw) / 2, by = 130;
    c.fillStyle = P.cream; c.fillRect(bx, by, bw, bh);
    c.strokeStyle = P.ink; c.lineWidth = 4; c.strokeRect(bx + 10, by + 10, bw - 20, bh - 20);
    c.lineWidth = 1.5; c.strokeRect(bx + 20, by + 20, bw - 40, bh - 40);
    c.fillStyle = P.ink; c.font = font(60);
    c.fillText("News Town Tonight", W / 2, by + 95);
    // 加载圈：12 个小圆点围一圈，亮的那颗顺时针转，后面拖着渐淡的尾巴
    const cx = W / 2, cy = by + 215, r = 50, n = 12;
    const head = Math.floor((performance.now() - (this._waitStart || 0)) / 90) % n;
    for (let i = 0; i < n; i++) {
      const a = i / n * Math.PI * 2 - Math.PI / 2;
      const age = (head - i + n) % n;                                                    // 0 = 最亮的那颗
      c.globalAlpha = Math.max(0.15, 1 - age / 8);
      c.fillStyle = age === 0 ? P.wine : P.ink;
      c.beginPath(); c.arc(cx + Math.cos(a) * r, cy + Math.sin(a) * r, 8, 0, Math.PI * 2); c.fill();
    }
    c.globalAlpha = 1;
    c.fillStyle = P.ink; c.font = font(30);
    c.fillText("Tuning in…", W / 2, by + 320);
  }

  _drawShow(c) {
    // 左边：主持人剪影（深藏青）+ 天蓝播音台
    const ax = 300, ay = 225;
    const spot = c.createRadialGradient(ax, ay + 60, 20, ax, ay + 60, 250);
    spot.addColorStop(0, "rgba(255,250,240,0.95)"); spot.addColorStop(1, "rgba(255,250,240,0)");
    c.fillStyle = spot; c.fillRect(ax - 280, ay - 200, 560, 520);
    c.fillStyle = P.ink;
    c.beginPath(); c.ellipse(ax, ay + 175, 150, 105, 0, Math.PI, 0); c.fill();          // 肩膀
    c.fillRect(ax - 22, ay + 50, 44, 40);                                                // 脖子
    c.beginPath(); c.arc(ax, ay, 66, 0, Math.PI * 2); c.fill();                          // 头
    c.fillStyle = INK_SOFT;                                                              // 嘴：念到词时张开
    c.beginPath(); c.ellipse(ax, ay + 30, 15, 2 + 11 * this.mouth, 0, 0, Math.PI * 2); c.fill();
    c.fillStyle = P.cream; c.fillRect(ax - 215, ay + 172, 430, 16);                      // 播音台：奶白台面
    c.fillStyle = P.sky; c.fillRect(ax - 205, ay + 188, 410, 58);                        //        天蓝台身
    c.strokeStyle = P.ink; c.lineWidth = 2; c.strokeRect(ax - 195, ay + 196, 390, 42);
    c.fillStyle = P.ink; c.font = font(26);
    c.textAlign = "center"; c.textBaseline = "middle";
    c.fillText("N · T · T", ax, ay + 218);

    // 右边：这一句讲的新闻的配图（奶白卡纸框）+ 标题；开头结尾放节目名
    const bx = 600, by = 100, bw = 600, bh = 338;
    c.fillStyle = P.cream; c.fillRect(bx - 14, by - 14, bw + 28, bh + 28);
    c.strokeStyle = P.ink; c.lineWidth = 2; c.strokeRect(bx - 8, by - 8, bw + 16, bh + 16);
    const im = this.story && this.images[this.story.id];
    if (im) {
      const r = Math.max(bw / im.width, bh / im.height);
      const sw = bw / r, sh = bh / r;
      c.drawImage(im, (im.width - sw) / 2, (im.height - sh) / 2, sw, sh, bx, by, bw, bh);
    } else {
      c.fillStyle = P.sky; c.fillRect(bx, by, bw, bh);
      c.fillStyle = P.ink; c.font = font(64);
      c.fillText("News Town", bx + bw / 2, by + bh / 2 - 34);
      c.fillText("Tonight", bx + bw / 2, by + bh / 2 + 40);
    }
    if (this.story) {
      c.fillStyle = "rgba(46,58,89,0.85)"; c.fillRect(bx, by + bh - 56, bw, 56);
      c.fillStyle = P.cream; c.font = font(24); c.textAlign = "left";
      c.fillText(clip(c, this.story.title, bw - 28), bx + 14, by + bh - 28);
    }

    this._drawSubtitle(c);
  }

  // 下方字幕：已经念到的词是奶白，还没念的是浅藏青
  _drawSubtitle(c) {
    const words = this.words || [];
    c.font = font(50);                                                                   // 字幕要从几米外看清：大字号
    c.textAlign = "left"; c.textBaseline = "alphabetic";
    const maxW = W - 160, lineH = 62, lines = [[]];
    let lw = 0;
    words.forEach((w, i) => {
      const ww = c.measureText(w + " ").width;
      if (lw + ww > maxW && lines[lines.length - 1].length) { lines.push([]); lw = 0; }
      lines[lines.length - 1].push([w, i, ww]); lw += ww;
    });
    const top = H - 70 - (lines.length * lineH + 30);                                  // 贴在跑马灯上面
    c.fillStyle = "rgba(46,58,89,0.9)";
    c.fillRect(60, top, W - 120, lines.length * lineH + 30);
    lines.forEach((ln, r) => {
      let x = 80;
      for (const [w, i, ww] of ln) {
        c.fillStyle = i <= this.wordIndex ? P.cream : INK_SOFT;
        c.fillText(w, x, top + 62 + r * lineH);
        x += ww;
      }
    });
  }

  _drawBar(c) {
    // 左上角台标（深藏青底奶白字）+ 右上角 LIVE（酒红小圆点，不闪）
    c.fillStyle = P.ink; c.fillRect(0, 22, 360, 52);
    c.fillStyle = P.cream; c.font = font(28);
    c.textAlign = "left"; c.textBaseline = "middle";
    c.fillText("News Town Tonight", 22, 49);
    if (this.state === "playing" && !this.waiting) {
      c.fillStyle = P.wine;
      c.beginPath(); c.arc(W - 140, 48, 9, 0, Math.PI * 2); c.fill();
      c.fillStyle = P.ink; c.font = font(28); c.fillText("Live", W - 122, 49);
    }
  }

  _drawTicker(c) {
    c.fillStyle = P.cream; c.fillRect(0, H - 56, W, 56);
    c.fillStyle = P.ink; c.fillRect(0, H - 58, W, 2);
    c.fillRect(0, H - 56, 170, 56);
    c.fillStyle = P.cream; c.font = font(24);
    c.textAlign = "center"; c.textBaseline = "middle";
    c.fillText("Headlines", 85, H - 28);
    if (!this.ticker) return;
    c.save();
    c.beginPath(); c.rect(170, H - 56, W - 170, 56); c.clip();
    c.font = font(26); c.textAlign = "left"; c.fillStyle = P.ink;
    const text = this.ticker + "   ·   ";
    const tw = c.measureText(text).width;
    const x = 180 - ((this.t * 80) % tw);
    c.fillText(text, x, H - 28);
    c.fillText(text, x + tw, H - 28);
    c.restore();
  }

  // 看电视的机位（世界坐标）：正对主机屏幕、和屏幕同高，远近按镜头的视角和画面比例自动算，
  // 框住 1.8 m 宽 × 1.4 m 高：主机（0.9 m 宽）整台在画面里、占大半，两边小电视露出一部分（12-03 用户要求画面再大一点；
  // 原来框 2.6 × 1.5 m 放下三台，主机显得小）。从第三人称的距离（约 6 m）看，屏幕字幕太小读不清，
  // 所以小镇里按 E 开始播报时，请把镜头缓动到这里；播完（tv.state === "done"）或玩家走开再回到第三人称。
  watchShot(camera) {
    const vf = THREE.MathUtils.degToRad(camera ? camera.fov : 50), aspect = camera ? camera.aspect : 16 / 9;
    const hf = 2 * Math.atan(Math.tan(vf / 2) * aspect);
    const distance = Math.max(1.8 / 2 / Math.tan(hf / 2), 1.4 / 2 / Math.tan(vf / 2));   // 1.8 m 宽、1.4 m 高
    this.group.updateWorldMatrix(true, false);
    const target = new THREE.Vector3(0, this.mainScreenY, -0.5).applyMatrix4(this.group.matrixWorld);
    const position = new THREE.Vector3(0, this.mainScreenY, -0.5 + distance).applyMatrix4(this.group.matrixWorld);
    return { position, lookAt: target };
  }

  // 触发点（世界坐标）：橱窗正前方 1.5 m 的地面。玩家小人离这里不到 radius 米时，显示"按 E 看今日播报"
  triggerPoint() {
    this.group.updateWorldMatrix(true, false);
    return new THREE.Vector3(0, 0, 1.5).applyMatrix4(this.group.matrixWorld).setY(0);
  }
  get triggerRadius() { return 2.0; }

  // 给测试页看的状态
  status() {
    return { state: this.state, voice: this.voiceName, sentence: this.sentence,
             of: this.data ? this.data.sentences.length : 0, word: this.wordIndex,
             story: this.story ? this.story.title : "", boundary: !!this._gotBoundary, waiting: this.waiting };
  }
}

// 以中心为原点的圆角矩形
function roundRect(w, h, r) {
  const s = new THREE.Shape(), x = -w / 2, y = -h / 2;
  s.moveTo(x + r, y);
  s.lineTo(x + w - r, y); s.quadraticCurveTo(x + w, y, x + w, y + r);
  s.lineTo(x + w, y + h - r); s.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  s.lineTo(x + r, y + h); s.quadraticCurveTo(x, y + h, x, y + h - r);
  s.lineTo(x, y + r); s.quadraticCurveTo(x, y, x + r, y);
  return s;
}

function clip(c, text, maxW) {
  if (c.measureText(text).width <= maxW) return text;
  while (text.length > 3 && c.measureText(text + "…").width > maxW) text = text.slice(0, -1);
  return text + "…";
}

function fmtDate(iso) {
  const d = new Date(iso + "T12:00:00");
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}
