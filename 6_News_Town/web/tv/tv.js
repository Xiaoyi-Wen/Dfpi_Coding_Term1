// 广场电视 · News Town Tonight
// 一块立在广场上的大屏幕：屏幕画面用 <canvas> 画好，再当作贴图贴到 3D 屏幕上；
// 声音用浏览器自带的朗读功能（Web Speech API），念到哪个词，字幕就亮到哪个词。
//
// 用法（小镇网页里）：
//   import { NewsTV } from "./tv/tv.js";
//   const tv = new NewsTV();  scene.add(tv.group);
//   await tv.load("../raw/tv/");          // 放 latest.json 和各期播报的文件夹
//   tv.play();                             // 必须在一次按键 / 点击之后调用（浏览器的规定）
//   每一帧：tv.update(秒数)
//
// 播报数据来自 scripts/tv_broadcast.py 生成的 broadcast.json。

import * as THREE from "three";

const W = 1280, H = 720;                     // 屏幕画面的像素大小（16:9）
const RED = "#d7263d", INK = "#0b1020";

export class NewsTV {
  constructor({ width = 4.2 } = {}) {
    this.group = new THREE.Group();
    this.group.name = "NewsTV";
    this.state = "idle";                     // idle 待机 / playing 播报中 / done 播完
    this.data = null;
    this.images = {};
    this.sentence = -1;                      // 正在念第几句
    this.wordIndex = -1;                     // 这一句念到第几个词
    this.story = null;                       // 画面右边正在显示的新闻
    this.mouth = 0;                          // 主持人嘴张开的程度 0–1
    this.t = 0;
    this.voiceName = "";
    this._build(width);
  }

  // ---------- 3D 模型：两根立柱 + 屏幕框 + 屏幕 + 顶上的招牌 + ON AIR 灯 ----------
  _build(width) {
    const s = width / 4.2;
    const metal = new THREE.MeshStandardMaterial({ color: 0x2b2f3a, metalness: 0.6, roughness: 0.45 });
    const frameMat = new THREE.MeshStandardMaterial({ color: 0x15171d, metalness: 0.3, roughness: 0.6 });

    for (const x of [-1.75, 1.75]) {
      const post = new THREE.Mesh(new THREE.CylinderGeometry(0.08 * s, 0.1 * s, 3.2 * s, 16), metal);
      post.position.set(x * s, 1.6 * s, -0.05 * s);
      this.group.add(post);
      const foot = new THREE.Mesh(new THREE.CylinderGeometry(0.28 * s, 0.32 * s, 0.12 * s, 24), metal);
      foot.position.set(x * s, 0.06 * s, -0.05 * s);
      this.group.add(foot);
    }
    const frame = new THREE.Mesh(new THREE.BoxGeometry(4.2 * s, 2.5 * s, 0.22 * s), frameMat);
    frame.position.set(0, 3.0 * s, 0);
    this.group.add(frame);

    this.canvas = document.createElement("canvas");
    this.canvas.width = W; this.canvas.height = H;
    this.ctx = this.canvas.getContext("2d");
    this.texture = new THREE.CanvasTexture(this.canvas);
    this.texture.colorSpace = THREE.SRGBColorSpace;
    this.texture.anisotropy = 8;
    const screen = new THREE.Mesh(new THREE.PlaneGeometry(3.9 * s, 3.9 * s * 9 / 16),
                                  new THREE.MeshBasicMaterial({ map: this.texture, toneMapped: false }));
    screen.position.set(0, 3.0 * s, 0.115 * s);
    screen.name = "NewsTVScreen";
    this.group.add(screen);
    this.screen = screen;

    // 顶上的招牌
    const sign = document.createElement("canvas");
    sign.width = 1024; sign.height = 128;
    const g = sign.getContext("2d");
    g.fillStyle = RED; g.fillRect(0, 0, 1024, 128);
    g.fillStyle = "#fff"; g.font = "bold 74px 'Helvetica Neue', Arial, sans-serif";
    g.textAlign = "center"; g.textBaseline = "middle";
    g.fillText("NEWS TOWN TONIGHT", 512, 68);
    const signTex = new THREE.CanvasTexture(sign);
    signTex.colorSpace = THREE.SRGBColorSpace;
    const signMesh = new THREE.Mesh(new THREE.BoxGeometry(2.6 * s, 0.32 * s, 0.14 * s), [
      frameMat, frameMat, frameMat, frameMat,
      new THREE.MeshBasicMaterial({ map: signTex, toneMapped: false }), frameMat]);
    signMesh.position.set(0, 4.47 * s, 0);
    this.group.add(signMesh);

    // ON AIR 灯：播报时亮起、闪烁
    this.lamp = new THREE.Mesh(new THREE.SphereGeometry(0.07 * s, 16, 12),
                               new THREE.MeshBasicMaterial({ color: 0x441015 }));
    this.lamp.position.set(1.85 * s, 4.47 * s, 0.05 * s);
    this.group.add(this.lamp);

    // 屏幕的光照到地面上
    this.glow = new THREE.PointLight(0x88aaff, 0.0, 9 * s, 2);
    this.glow.position.set(0, 2.6 * s, 1.2 * s);
    this.group.add(this.glow);

    this._draw();
  }

  // ---------- 读数据 ----------
  async load(baseUrl) {
    this.base = baseUrl.endsWith("/") ? baseUrl : baseUrl + "/";
    const { day } = await (await fetch(this.base + "latest.json", { cache: "no-store" })).json();
    this.folder = this.base + day + "/";
    this.data = await (await fetch(this.folder + "broadcast.json", { cache: "no-store" })).json();
    await Promise.all(this.data.stories.filter(s => s.image).map(s => new Promise(ok => {
      const im = new Image();
      im.onload = () => { this.images[s.id] = im; ok(); };
      im.onerror = ok;
      im.src = this.folder + s.image;
    })));
    this.sentenceStory = this.data.sentences.map(t => this._matchStory(t));
    this.ticker = this.data.headlines.map(h => h.title).join("   •   ");
    this._draw();
    return this.data;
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
  play() {
    if (!this.data) return;
    this.stop();
    this.state = "playing";
    this.sentence = -1;
    this._next();
  }

  stop() {
    this._token = (this._token || 0) + 1;    // 让还没念完的那一句的回调失效
    if (window.speechSynthesis) speechSynthesis.cancel();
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
    u.onstart = () => { if (token === this._token) this._wordTimer = performance.now(); };
    speechSynthesis.speak(u);
  }

  _fakeSpeak(token, done) {
    this.voiceName = "(no speech)";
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
    const on = this.state === "playing";
    this.lamp.material.color.setHex(on && Math.sin(this.t * 6) > -0.3 ? 0xff2a3d : 0x441015);
    this.glow.intensity = on ? 2.2 + 0.4 * Math.sin(this.t * 3) : 1.0;
    this._draw();
  }

  // ---------- 画屏幕 ----------
  _draw() {
    const c = this.ctx;
    const bg = c.createLinearGradient(0, 0, 0, H);
    bg.addColorStop(0, "#14234a"); bg.addColorStop(1, "#070b18");
    c.fillStyle = bg; c.fillRect(0, 0, W, H);
    // 演播室背景的竖条
    c.globalAlpha = 0.08; c.fillStyle = "#8fb4ff";
    for (let x = 40; x < W; x += 90) c.fillRect(x, 0, 30, H);
    c.globalAlpha = 1;

    if (this.state === "playing") this._drawShow(c); else this._drawIdle(c);
    this._drawBar(c);
    this._drawTicker(c);
    this.texture.needsUpdate = true;
  }

  _drawIdle(c) {
    c.textAlign = "center"; c.textBaseline = "middle";
    c.fillStyle = "#fff"; c.font = "bold 92px 'Helvetica Neue', Arial, sans-serif";
    c.fillText("NEWS TOWN TONIGHT", W / 2, 230);
    c.font = "32px 'Helvetica Neue', Arial, sans-serif"; c.fillStyle = "#9fb3dd";
    const d = this.data;
    c.fillText(d ? `AI news · ${d.news_count} stories up to ${fmtDate(d.news_until)}` : "loading…", W / 2, 315);
    if (d) {
      c.globalAlpha = 0.55 + 0.45 * Math.sin(this.t * 3);
      c.fillStyle = "#ffd166"; c.font = "bold 44px 'Helvetica Neue', Arial, sans-serif";
      c.fillText(this.state === "done" ? "Press E to watch again" : "Press E to watch", W / 2, 430);
      c.globalAlpha = 1;
    }
  }

  _drawShow(c) {
    // 左边：主持人剪影 + 播音台（背后一圈聚光，让剪影看得清）
    const ax = 300, ay = 225;
    const spot = c.createRadialGradient(ax, ay + 60, 20, ax, ay + 60, 260);
    spot.addColorStop(0, "rgba(120,160,255,0.55)"); spot.addColorStop(1, "rgba(120,160,255,0)");
    c.fillStyle = spot; c.fillRect(ax - 280, ay - 200, 560, 520);
    c.fillStyle = "#101a33";
    c.beginPath(); c.ellipse(ax, ay + 175, 150, 105, 0, Math.PI, 0); c.fill();          // 肩膀
    c.fillRect(ax - 22, ay + 50, 44, 40);                                                // 脖子
    c.beginPath(); c.arc(ax, ay, 66, 0, Math.PI * 2); c.fill();                          // 头
    c.strokeStyle = "rgba(170,200,255,0.55)"; c.lineWidth = 3;                           // 轮廓光
    c.beginPath(); c.arc(ax, ay, 66, Math.PI * 1.05, Math.PI * 1.95); c.stroke();
    c.fillStyle = "#4a5f92";                                                             // 嘴：念到词时张开
    c.beginPath(); c.ellipse(ax, ay + 30, 15, 2 + 11 * this.mouth, 0, 0, Math.PI * 2); c.fill();
    c.fillStyle = RED; c.fillRect(ax - 210, ay + 175, 420, 22);                          // 播音台
    c.fillStyle = "#1a2440"; c.fillRect(ax - 210, ay + 197, 420, 48);
    c.fillStyle = "#fff"; c.font = "bold 22px 'Helvetica Neue', Arial, sans-serif";
    c.textAlign = "center"; c.textBaseline = "middle";
    c.fillText("NTT", ax, ay + 221);

    // 右边：这一句讲的新闻的配图 + 标题；开头结尾放节目名
    const bx = 600, by = 100, bw = 600, bh = 338;
    c.fillStyle = "#000"; c.fillRect(bx - 6, by - 6, bw + 12, bh + 12);
    const im = this.story && this.images[this.story.id];
    if (im) {
      const r = Math.max(bw / im.width, bh / im.height);
      const sw = bw / r, sh = bh / r;
      c.drawImage(im, (im.width - sw) / 2, (im.height - sh) / 2, sw, sh, bx, by, bw, bh);
    } else {
      c.fillStyle = "#1b2a52"; c.fillRect(bx, by, bw, bh);
      c.fillStyle = "#fff"; c.font = "bold 56px 'Helvetica Neue', Arial, sans-serif";
      c.fillText("NEWS TOWN", bx + bw / 2, by + bh / 2 - 30);
      c.fillText("TONIGHT", bx + bw / 2, by + bh / 2 + 34);
    }
    if (this.story) {
      c.fillStyle = "rgba(0,0,0,0.72)"; c.fillRect(bx, by + bh - 58, bw, 58);
      c.fillStyle = "#fff"; c.font = "24px 'Helvetica Neue', Arial, sans-serif"; c.textAlign = "left";
      c.fillText(clip(c, this.story.title, bw - 28), bx + 14, by + bh - 29);
    }

    // 下方字幕：已经念到的词是白色，还没念的是灰色
    this._drawSubtitle(c);
  }

  _drawSubtitle(c) {
    const words = this.words || [];
    c.font = "bold 38px 'Helvetica Neue', Arial, sans-serif";
    c.textAlign = "left"; c.textBaseline = "alphabetic";
    const maxW = W - 160, lineH = 50, lines = [[]];
    let lw = 0;
    words.forEach((w, i) => {
      const ww = c.measureText(w + " ").width;
      if (lw + ww > maxW && lines[lines.length - 1].length) { lines.push([]); lw = 0; }
      lines[lines.length - 1].push([w, i, ww]); lw += ww;
    });
    const top = H - 70 - (lines.length * lineH + 30);                                  // 贴在跑马灯上面
    c.fillStyle = "rgba(0,0,0,0.6)";
    c.fillRect(60, top, W - 120, lines.length * lineH + 30);
    lines.forEach((ln, r) => {
      let x = 80;
      for (const [w, i, ww] of ln) {
        c.fillStyle = i <= this.wordIndex ? "#ffffff" : "#6f7a94";
        c.fillText(w, x, top + 52 + r * lineH);
        x += ww;
      }
    });
  }

  _drawBar(c) {
    // 左上角台标 + 右上角 LIVE
    c.fillStyle = RED; c.fillRect(0, 20, 330, 54);
    c.fillStyle = "#fff"; c.font = "bold 30px 'Helvetica Neue', Arial, sans-serif";
    c.textAlign = "left"; c.textBaseline = "middle";
    c.fillText("NEWS TOWN TONIGHT", 18, 48);
    if (this.state === "playing") {
      c.fillStyle = Math.sin(this.t * 4) > 0 ? RED : "#7a1020";
      c.beginPath(); c.arc(W - 150, 47, 10, 0, Math.PI * 2); c.fill();
      c.fillStyle = "#fff"; c.fillText("LIVE", W - 130, 48);
    }
  }

  _drawTicker(c) {
    c.fillStyle = "#f4f4f4"; c.fillRect(0, H - 56, W, 56);
    c.fillStyle = RED; c.fillRect(0, H - 56, 150, 56);
    c.fillStyle = "#fff"; c.font = "bold 24px 'Helvetica Neue', Arial, sans-serif";
    c.textAlign = "center"; c.textBaseline = "middle";
    c.fillText("HEADLINES", 75, H - 28);
    if (!this.ticker) return;
    c.save();
    c.beginPath(); c.rect(150, H - 56, W - 150, 56); c.clip();
    c.font = "26px 'Helvetica Neue', Arial, sans-serif"; c.textAlign = "left"; c.fillStyle = INK;
    const text = this.ticker + "   •   ";
    const tw = c.measureText(text).width;
    const x = 160 - ((this.t * 90) % tw);
    c.fillText(text, x, H - 28);
    c.fillText(text, x + tw, H - 28);
    c.restore();
  }

  // 给测试页看的状态
  status() {
    return { state: this.state, voice: this.voiceName, sentence: this.sentence,
             of: this.data ? this.data.sentences.length : 0, word: this.wordIndex,
             story: this.story ? this.story.title : "", boundary: !!this._gotBoundary };
  }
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
