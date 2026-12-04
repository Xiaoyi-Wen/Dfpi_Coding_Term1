// 新闻小镇 · 剧院 News Ball（尽头的剧院，项目 5 改版）
//
// 进剧院（按 E）：袋子里的 2–8 篇新闻交给后端 → 每篇一个舞者。
//   1. 幕布后面准备（Blender 排队 / 出亮相图，屏幕上显示进度）
//   2. 一排亮相：舞者静止排成一排（姿势 = 和这篇新闻笔迹最像的那一帧），每人头上一张标签（话题 · 音高、舞种、日期、标题、笔迹）
//   3. 点「Start the show」（或按 Enter）：先在右边弹出舞者简历（resume.js：照片、新闻原文、数值）。视频还没做好就边等边看，
//      做好后底栏提示演出就绪；已经做好就直接提示就绪。用户接着看，或者点 × / 再按一次 → 开演：
//      Blender 渲染好的整场视频在台口里播放（约 15 秒，带声音）；
//      报童小人走进观众席，和 NPC 观众一起跟着节拍蹦蹦跳跳；镜头退到观众席后面
//   4. 演完可以再看一次；按 W A S D / Esc 离开，小人回到剧院门口
//
// 用法（街道 town.js / town.html）：
//   import { Theatre } from "./theatre/theatre.js";
//   const theatre = new Theatre({ scene, player });     // 剧院内部建在剧院外壳里面（外壳由街道的 makeTheatre 建，放在 z = -31）
//   stations.push(theatre.station);                    // 站点格式 { id, point(), radius, prompt, shot(camera), start(bag), stop(), done() }
//   每帧：theatre.update(dt)
// 测试（不开后端）：new Theatre({ scene, player, staticKey: "<raw/theatre 里已做好的 key>" })
//
// 后端：POST /api/theatre/start {ids} → key；GET /api/theatre/status/<key> → {state, progress, position, files}
//   files 里先后出现 show.json（剧本）、lineup.png + layout.json（Blender 第 1 帧 = 亮相）、show.mp4（整场）
// 颜色、材质、字体只从 lib/town_style.js 取。

import * as THREE from "three";
import * as S from "../lib/town_style.js";
import { Player } from "../street/player.js";
import { Resume } from "./resume.js";

// 剧院外壳（street/buildings.js makeTheatre：宽 15、高 11、门廊进深 2.4、墙身进深 9）放在 (0, 0, -31) 时，
// 里面是 x ∈ [-7.5, 7.5]、z ∈ [-42.4, -33.4]
const ROOM = { x: 7.3, zFront: -33.6, zBack: -42.2, h: 9.5 };
const CURTAIN_SECONDS = 2.2;                                        // 散场时幕布拉上用多久
const SCREEN = { w: 8.8, bottom: 1.0, z: -41.9 };              // 台口里的屏幕（16:9）：Blender 拍的舞台在这里播放
SCREEN.h = SCREEN.w * 9 / 16;
const ROWS = [-39.5, -38.6, -37.7];                            // 观众席三排（离舞台从近到远），越往后越高
const RAKE = 0.3;
const SEATS_X = [-4.5, -3, -1.5, 0, 1.5, 3, 4.5];
const PLAYER_SEAT = { row: 2, x: 0 };                          // 报童小人的位置：最后一排正中（离镜头最近，空着等她）

const tex = (canvas) => { const t = new THREE.CanvasTexture(canvas); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t; };
const flat = (t) => new THREE.MeshBasicMaterial({ map: t, toneMapped: false });   // 不受灯光和色调映射影响：Blender 的画面原样显示

export class Theatre {
  constructor({ scene, player, origin = new THREE.Vector3(0, 0, -31), api = "/api/theatre", staticKey = null, doorPoint = null }) {
    Object.assign(this, { scene, player, origin, api, staticKey });
    this.group = new THREE.Group(); this.group.name = "theatre-inside";
    scene.add(this.group);
    this.state = "idle";           // idle / waiting / lineup / ready / playing / closing（散场拉幕） / ended / error
    this.key = null; this.files = []; this.show = null; this.layout = null;
    this.audience = []; this.labels = [];
    this.t = 0; this._poll = 0;
    this.video = null;
    this.resume = new Resume();      // 进剧院时右边自动摊开的舞者简历（resume.js）
    // 已经按过开演、演出也就绪时，用户点 × 关掉简历 = 直接看表演
    this.resume.onHide = () => { if (this.state === "ready" && this.wantPlay) { this.resume.close(); this._play(); } };
    this._buildRoom();
    this._buildAudience();
    this._shot = { position: new THREE.Vector3(), lookAt: new THREE.Vector3() };
    const door = doorPoint || new THREE.Vector3(0, 0, -28.6);
    const self = this;
    this.station = {
      id: "theatre", label: "News Ball", prompt: "Press E · enter the theatre", needsBag: true,
      point: () => door.clone(), radius: 2.2,
      shot: (camera) => { self.camera = camera; self._setShot("lineup"); return self._shot; },
      start: (bag) => self.start(bag),
      stop: () => self.stop(),
      done: () => false,
    };
  }

  // ---------------------------------------------------------------- 房间：墙、台口、屏幕、观众席
  _buildRoom() {
    const g = this.group, add = (geo, m, x, y, z) => { const o = new THREE.Mesh(geo, m); o.position.set(x, y, z); o.receiveShadow = true; g.add(o); return o; };
    const wine = S.mat.wall(S.SHOP.theatre), cream = S.mat.trim();
    const zc = (ROOM.zFront + ROOM.zBack) / 2, depth = ROOM.zFront - ROOM.zBack;
    // 里墙：一个从里面看的盒子（BackSide），淡杏墙面
    const walls = S.mat.wall(S.PALETTE.sky).clone(); walls.side = THREE.BackSide;
    add(new THREE.BoxGeometry(ROOM.x * 2, ROOM.h, depth), walls, 0, ROOM.h / 2, zc);
    add(new THREE.PlaneGeometry(ROOM.x * 2, depth).rotateX(-Math.PI / 2), S.mat.wall(S.PALETTE.ground), 0, 0.01, zc);   // 地面
    // 墙裙：酒红，奶白压条
    for (const sx of [-1, 1]) {
      add(new THREE.BoxGeometry(0.06, 1.2, depth), wine, sx * (ROOM.x - 0.03), 0.6, zc);
      add(new THREE.BoxGeometry(0.08, 0.06, depth), cream, sx * (ROOM.x - 0.04), 1.22, zc);
    }
    // 台口：屏幕四周的酒红拱框 + 奶白线脚；屏幕下面是奶白的台唇
    const sw = SCREEN.w, sh = SCREEN.h, sb = SCREEN.bottom, sz = SCREEN.z, cy = sb + sh / 2, fw = 0.9;
    add(new THREE.BoxGeometry(fw, sh + fw, 0.5), wine, -(sw + fw) / 2, cy + fw / 2, sz + 0.2);
    add(new THREE.BoxGeometry(fw, sh + fw, 0.5), wine, (sw + fw) / 2, cy + fw / 2, sz + 0.2);
    add(new THREE.BoxGeometry(sw + 2 * fw, fw, 0.5), wine, 0, sb + sh + fw / 2, sz + 0.2);
    // 奶白线脚比酒红框往台口里多伸 2 厘米、往前多凸 3 厘米：两块的面不能在同一个平面上，
    // 不然显卡分不清谁在前面，镜头一动就红白交替地闪（用户 12-04 发现台口边框一直闪）
    for (const [w, h, x, y] of [[0.10, sh, -sw / 2 - 0.03, cy], [0.10, sh, sw / 2 + 0.03, cy], [sw + 0.2, 0.10, 0, sb + sh + 0.03]])
      add(new THREE.BoxGeometry(w, h, 0.56), cream, x, y, sz + 0.2);
    add(new THREE.BoxGeometry(sw + 2 * fw, sb, 1.0), cream, 0, sb / 2, sz + 0.45);
    add(new THREE.BoxGeometry(sw + 2 * fw + 0.04, 0.06, 1.04), wine, 0, sb - 0.04, sz + 0.45);   // 台唇上的酒红腰线：顶面比台面低 1 厘米，两头各多出 2 厘米
    // 台口上方的招牌
    const sign = S.makeSign("News Ball", { width: 3.2, height: 0.6, color: S.PALETTE.cream });
    (sign.group || sign).position.set(0, sb + sh + fw + 0.45, sz + 0.5); g.add(sign.group || sign);
    // 屏幕
    this.screenCanvas = document.createElement("canvas"); this.screenCanvas.width = 1280; this.screenCanvas.height = 720;
    this.screenTex = tex(this.screenCanvas);
    this.screen = add(new THREE.PlaneGeometry(sw, sh), flat(this.screenTex), 0, cy, sz);
    this._drawCurtain("News Ball", "");
    // 观众席：三级奶白台阶
    ROWS.forEach((z, r) => { if (r > 0) add(new THREE.BoxGeometry(SEATS_X.length * 1.5 + 1, RAKE * r, 1.0), cream, 0, RAKE * r / 2, z); });
    // 屋里的灯：两盏柔和的点光（不投影子，只照亮剧院里面）
    for (const [x, y, z, i] of [[0, 7.5, -36, 22], [0, 6, -40.5, 14]]) {
      const l = new THREE.PointLight(0xFFF1E0, i, 14, 1.6); l.position.set(x, y, z); g.add(l);
    }
  }

  _buildAudience() {
    // NPC 观众：和报童小人同一个木头玩偶，外套和头发换成调色板里的别的颜色；第一排正中空着给小人
    // 不用小人自己的深藏青外套 + 酒红头发，一眼就能认出哪个是她
    const coats = [S.SHOP.kiosk, S.SHOP.boutique, S.SHOP.plaza, S.SHOP.restaurant, S.SHOP.theatre];
    const hairs = [S.PALETTE.ink, S.PALETTE.seam, S.SHOP.restaurant];
    let k = 0;
    ROWS.forEach((z, r) => SEATS_X.forEach((x, c) => {
      if (r === PLAYER_SEAT.row && x === PLAYER_SEAT.x) return;
      if ((r + c) % 3 === 2 && r > 0) return;                     // 留几个空位，不要像方阵
      const p = new Player();
      const coat = coats[(k * 5 + r) % coats.length], hair = hairs[(k * 3 + c) % hairs.length];
      p.group.traverse(o => {
        if (!o.isMesh || !o.material || !o.material.color) return;
        const hex = o.material.color.getHex();
        if (hex === S.PALETTE.ink && o.material !== S.mat.ink()) { o.material = o.material.clone(); o.material.color.setHex(coat); }
        else if (hex === S.SHOP.theatre && o.material.side === THREE.DoubleSide) { o.material = o.material.clone(); o.material.color.setHex(hair); }
      });
      p.setBag(2 + (k * 7) % 7);
      p.group.position.set(x + ((k * 37) % 7 - 3) * 0.04, RAKE * r, z);
      p.group.rotation.y = Math.PI + ((k * 13) % 5 - 2) * 0.05;   // 面向舞台（-z），略有不齐
      p.phase0 = ((k * 7) % 5 - 2) * 0.12;                       // 和拍子只差一点点（±0.24），不会整齐得像机器人
      this.group.add(p.group); this.audience.push(p); k++;
    }));
  }

  // ---------------------------------------------------------------- 屏幕上的画：幕布 + 进度
  _drawCurtain(title, line) {
    const c = this.screenCanvas, g = c.getContext("2d"), W = c.width, H = c.height;
    this._curtainHalves(g, W, H, 1);
    g.fillStyle = S.css(S.PALETTE.cream); g.textAlign = "center"; g.textBaseline = "middle";
    g.font = `92px ${S.FONT.display}`; g.fillText(title, W / 2, H * 0.42);
    g.font = `38px ${S.FONT.display}`; g.fillText(line, W / 2, H * 0.58);
    this.screenTex.needsUpdate = true;
  }

  // 左右两片幕布，各从两边往中间拉，k = 合上的比例（0 = 全开，1 = 在正中合上）；褶子跟着幕布一起移动
  _curtainHalves(g, W, H, k) {
    const half = W / 2 * k;
    for (const side of [0, 1]) {
      g.save();
      g.beginPath(); side ? g.rect(W - half, 0, half, H) : g.rect(0, 0, half, H); g.clip();
      g.fillStyle = S.css(S.SHOP.theatre); g.fillRect(0, 0, W, H);
      const x0 = side ? W - half : half - W / 2;                     // 每片幕布的褶子贴着它自己的边走
      for (let x = x0; x < x0 + W / 2 + 40; x += 40) {             // 幕布褶子：明暗竖条
        const gr = g.createLinearGradient(x, 0, x + 40, 0);
        gr.addColorStop(0, "rgba(0,0,0,0.16)"); gr.addColorStop(0.5, "rgba(255,255,255,0.07)"); gr.addColorStop(1, "rgba(0,0,0,0.16)");
        g.fillStyle = gr; g.fillRect(x, 0, 40, H);
      }
      g.restore();
    }
  }

  // ---------------------------------------------------------------- 镜头
  _setShot(kind) {
    const cy = SCREEN.bottom + SCREEN.h / 2;
    const aspect = this.camera ? this.camera.aspect : 16 / 9, vfov = THREE.MathUtils.degToRad(this.camera ? this.camera.fov : 50);
    if (kind === "lineup") {
      // 正对台口，框住一排舞者和他们头上的标签（占屏幕中间约 75% 宽、y 从舞者脚下到标签顶）
      const w = SCREEN.w * 0.78, h = SCREEN.h * 0.72;
      const d = Math.max(h / 2 / Math.tan(vfov / 2), w / 2 / Math.tan(vfov / 2) / aspect) + 0.2;
      const y = SCREEN.bottom + SCREEN.h * 0.48;
      this._shot.position.set(0, y + 0.15, SCREEN.z + d); this._shot.lookAt.set(0, y, SCREEN.z);
    } else {
      // 观众席后面：整个台口 + 前面几排观众的头
      // 镜头贴着剧院前墙、略高于最后一排的头顶，稍微往下看：上面框到台口顶，下面露出观众的头和肩
      this._shot.position.set(0, 3.7, ROOM.zFront - 0.2); this._shot.lookAt.set(0, cy - 0.55, SCREEN.z);
    }
  }

  // ---------------------------------------------------------------- 流程
  async start(bag) {
    this.stop(true);
    this.wantPlay = false;           // 用户按过 "Start the show" 没有（按了才弹简历）
    this.state = "waiting"; this.t = 0;
    this._drawCurtain("News Ball", `${bag.length} dancers are warming up…`);
    this._ui();
    try {
      if (this.staticKey) { this.key = this.staticKey; }
      else {
        const r = await fetch(`${this.api}/start`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids: bag }) });
        const j = await r.json();
        if (!j.ok) throw new Error(j.error || r.statusText);
        this.key = j.key; this._status(j);
      }
      await this._refresh();
    } catch (e) { this._fail(e); }
  }

  _url(name) {
    if (this.staticKey) return new URL(`../../raw/theatre/${this.key}/${name}`, import.meta.url).href;   // 6_News_Town/raw/theatre/<key>/
    const f = this.files.find(u => u.endsWith("/" + name));
    return f || null;
  }

  async _refresh() {
    if (this.staticKey) this.files = ["show.json", "lineup.png", "layout.json", "show.mp4"];
    else {
      const r = await fetch(`${this.api}/status/${this.key}`); this._status(await r.json());
    }
    const has = (n) => this.staticKey || this.files.some(u => u.endsWith("/" + n));
    if (!this.show && has("show.json")) this.show = await (await fetch(this._url("show.json"))).json();
    if (this.state === "waiting" && has("lineup.png") && has("layout.json")) await this._lineup();
    if (has("show.mp4") && (this.state === "lineup" || this.state === "waiting")) {
      this.state = "ready"; this._ui();
      if (this.wantPlay) {                                             // 用户已经按过开演、一直在等：
        this.resume.ready();                                           //   简历开着 → 留着，底栏提示演出就绪
        if (!this.resume.isOpen) { this.resume.close(); this._play(); }   //   简历已经被关掉 → 直接开演
      }
    }
  }

  _status(j) {
    this.files = j.files || this.files;
    if (j.state === "error") return this._fail(new Error(j.error || "Blender error"));
    if (!["waiting", "lineup"].includes(this.state)) return;
    const n = this.show ? this.show.dancers.length : "";
    const line = j.state === "queued" ? `Waiting in the wings · ${j.position || 1} show(s) ahead`
      : j.state === "running" ? `Rehearsing · ${Math.round((j.progress || 0) * 100)}%`
      : `${n} dancers are warming up…`;
    // 简历底栏：Blender 正在做什么（排队 / 搭台 / 拍第几帧）
    this.resume.setStatus(j.state === "running" ? `Blender · ${j.step || "working"} · ${Math.round((j.progress || 0) * 100)}%`
      : j.state === "queued" ? `Blender · queue #${j.position || 1}` : "");
    if (this.state === "waiting") this._drawCurtain("News Ball", line);
  }

  _fail(e) {
    console.warn("[theatre]", e);
    this.state = "error"; this.resume.close();
    this._drawCurtain("News Ball", String(e.message || e).slice(0, 70));
    this._ui();
  }

  async _lineup() {
    this.layout = await (await fetch(this._url("layout.json"))).json();
    await new Promise((ok, bad) => new THREE.TextureLoader().load(this._url("lineup.png"), t => {
      t.colorSpace = THREE.SRGBColorSpace; this.lineupTex = t;
      this.resume.setPhoto(t.image, this.layout); ok();
    }, undefined, bad));
    this.screen.material.map = this.lineupTex; this.screen.material.needsUpdate = true;
    await S.fontsReady();
    this._makeLabels();
    this.state = "lineup"; this._ui();
  }

  // 标签：每位舞者头上一张小卡片（只在亮相时显示）
  _makeLabels() {
    this._clearLabels();
    const L = this.layout.dancers, byId = Object.fromEntries(this.show.dancers.map(d => [String(d.id), d]));
    const us = L.map(l => l.u).sort((a, b) => a - b);
    const gap = us.length > 1 ? Math.min(...us.slice(1).map((u, i) => u - us[i])) * SCREEN.w : 2;
    const cw = Math.min(1.5, gap * 0.94), ch = cw * 0.72;
    for (const l of L) {
      const d = byId[String(l.id)]; if (!d) continue;
      const m = new THREE.Mesh(new THREE.PlaneGeometry(cw, ch), flat(tex(this._card(d))));
      const headY = SCREEN.bottom + l.head_v * SCREEN.h;
      m.position.set((l.u - 0.5) * SCREEN.w, Math.min(headY + 0.12 + ch / 2, SCREEN.bottom + SCREEN.h - ch / 2 - 0.05), SCREEN.z + 0.06);
      this.group.add(m); this.labels.push(m);
    }
  }
  _card(d) {
    const c = document.createElement("canvas"); c.width = 600; c.height = 432;
    const g = c.getContext("2d"), ink = S.css(S.PALETTE.ink);
    g.fillStyle = S.css(S.PALETTE.cream); g.fillRect(0, 0, 600, 432);
    g.strokeStyle = S.css(S.SHOP.theatre); g.lineWidth = 8; g.strokeRect(6, 6, 588, 420);
    // 配色：四个小色块（就是舞者的服装颜色）
    d.palette.forEach((h, i) => { g.fillStyle = h; g.fillRect(28 + i * 34, 28, 28, 28); });
    g.fillStyle = ink; g.textBaseline = "top"; g.textAlign = "left";
    g.font = `52px ${S.FONT.display}`; g.fillText(`${d.topic} · ${d.note}`, 26, 70);
    g.font = `30px ${S.FONT.display}`; g.fillText(`${d.genre} · ${d.date}`, 26, 136);
    // 标题：最多三行
    g.font = `27px ${S.FONT.display}`;
    const words = d.title.split(/\s+/); let line = "", y = 186, n = 0;
    for (const w of words) {
      if (g.measureText(line + w).width > 400 && line) { g.fillText(line.trim(), 26, y); y += 34; line = ""; if (++n === 3) break; }
      line += w + " ";
    }
    if (n < 3 && line) g.fillText(line.trim(), 26, y); else if (n === 3) g.fillText("…", 26, y);
    // 笔迹：右上角，和舞者摆的姿势是同一个形状
    const gl = d.glyph, x0 = 500, y0 = 110, r = 72;
    g.strokeStyle = S.css(S.SHOP.theatre); g.lineWidth = 5; g.lineJoin = g.lineCap = "round"; g.beginPath();
    gl.forEach(([x, y], i) => i ? g.lineTo(x0 + x * r, y0 - y * r) : g.moveTo(x0 + x * r, y0 - y * r)); g.stroke();
    g.font = `22px ${S.FONT.display}`; g.textAlign = "right"; g.fillStyle = ink;
    g.fillText(`${d.sentences} sentences`, 574, 392);
    return c;
  }
  _clearLabels() { for (const m of this.labels) { this.group.remove(m); m.material.map.dispose(); m.material.dispose(); m.geometry.dispose(); } this.labels = []; }

  // 按 "Start the show" / Enter（用户 12-04 定）：
  //   第一次按 → 先弹出舞者简历。视频还没做好：边等边看（底栏是 Blender 进度），做好后提示就绪；
  //   视频已经做好：底栏直接提示就绪。就绪后用户可以接着看，或者点 × / 再按一次开演 → 开始表演
  play() {
    if (this.state === "ended") return this._play();                   // Watch again：直接重看，不再弹简历
    if (!["lineup", "ready"].includes(this.state) || !this.show) return;
    if (!this.wantPlay) {
      this.wantPlay = true;
      this.resume.offer(this.show.dancers);
      if (this.state === "ready") this.resume.ready();
      this._ui(); return;
    }
    if (this.state === "ready") { this.resume.close(); this._play(); }
  }

  _play() {
    if (!["ready", "ended"].includes(this.state)) return;
    if (!this.video) {
      const v = document.createElement("video");
      v.src = this._url("show.mp4"); v.playsInline = true; v.crossOrigin = "anonymous"; v.preload = "auto";
      v.addEventListener("ended", () => this._ended());
      this.video = v; this.videoTex = new THREE.VideoTexture(v); this.videoTex.colorSpace = THREE.SRGBColorSpace;
    }
    this.video.currentTime = 0;
    this.video.play().catch(e => this._fail(e));
    this.screen.material.map = this.videoTex; this.screen.material.needsUpdate = true;
    for (const m of this.labels) m.visible = false;
    // 报童小人走进观众席第一排正中
    const p = this.player;
    if (p && !this._saved) this._saved = { pos: p.group.position.clone(), rot: p.group.rotation.y, vis: p.group.visible };
    if (p) {
      p.group.position.set(PLAYER_SEAT.x, RAKE * PLAYER_SEAT.row, ROWS[PLAYER_SEAT.row]);
      p.group.rotation.y = Math.PI; p.group.visible = true; p.walking = true;
    }
    for (const a of this.audience) a.walking = true;
    this._setShot("show");
    this.state = "playing"; this._ui();
  }

  // 视频播完（舞者已经走完自己的动线、谢完幕）：幕布从两边拉上，盖住最后一帧；合上后才出 "Watch again"（用户 12-04 要求，原来视频停住就结束，太突然）
  _ended() {
    this.state = "closing"; this._close = 0;
    for (const a of this.audience) a.walking = false;
    if (this.player) this.player.walking = false;
    this.screen.material.map = this.screenTex; this.screen.material.needsUpdate = true;
    this._ui();
  }
  _closingFrame(dt) {
    this._close = Math.min(1, this._close + dt / CURTAIN_SECONDS);
    const c = this.screenCanvas, g = c.getContext("2d"), W = c.width, H = c.height;
    if (this.video) g.drawImage(this.video, 0, 0, W, H);             // 最后一帧还在后面
    const k = this._close, e = k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2;   // 慢慢起步、慢慢合上
    this._curtainHalves(g, W, H, e);
    this.screenTex.needsUpdate = true;
    if (this._close >= 1) { this.state = "ended"; this._ui(); }
  }

  stop(silent = false) {
    if (this.video) { this.video.pause(); this.video.removeAttribute("src"); this.video.load(); this.video = null; }
    if (this.videoTex) { this.videoTex.dispose(); this.videoTex = null; }
    for (const a of this.audience) { a.walking = false; a.body.position.y = 0; }
    if (this.player && this._saved) {                                 // 小人回到剧院门口（离开站点时街道会让她重新出现）
      const p = this.player; p.group.position.copy(this._saved.pos); p.group.rotation.y = this._saved.rot; p.walking = false;
      p.group.visible = this._saved.vis; this._saved = null;
    }
    this._clearLabels(); this.resume.close();
    this.screen.material.map = this.screenTex; this.screen.material.needsUpdate = true;
    this._drawCurtain("News Ball", "");
    this.state = "idle"; this.key = null; this.show = null; this.layout = null; this.files = [];
    if (!silent) this._setShot("lineup");
    this._ui(true);
  }

  // ---------------------------------------------------------------- 按钮（只在剧院里出现）
  _ui(remove = false) {
    if (!this.ui) {
      const d = document.createElement("div");
      d.style.cssText = `position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:20;display:none;
        font-family:${S.FONT.display};text-align:center;color:${S.css(S.PALETTE.ink)}`;
      d.innerHTML = `<button style="font:inherit;font-size:22px;padding:10px 28px;border:2px solid ${S.css(S.SHOP.theatre)};
        border-radius:999px;background:${S.css(S.PALETTE.cream)};color:${S.css(S.SHOP.theatre)};cursor:pointer"></button>
        <div style="margin-top:8px;font-size:14px;background:rgba(244,235,221,.85);padding:3px 10px;border-radius:8px;display:inline-block"></div>`;
      document.body.appendChild(d);
      this.ui = d; this.btn = d.querySelector("button"); this.hint = d.querySelector("div");
      this.btn.addEventListener("click", e => { e.stopPropagation(); this.play(); this.btn.blur(); });
      addEventListener("keydown", e => { if (e.key === "Enter" && this.state !== "idle") this.play(); });
    }
    if (remove || this.state === "idle") { this.ui.style.display = "none"; return; }
    this.ui.style.display = "block";
    const top = ["playing", "closing", "ended"].includes(this.state);               // 开演后按钮挪到上方，别挡住第一排正中的小人
    this.ui.style.top = top ? "18px" : ""; this.ui.style.bottom = top ? "" : "28px";
    const can = ["ready", "ended"].includes(this.state) || (this.state === "lineup" && !this.wantPlay);   // 亮相时就能按开演
    this.btn.disabled = !can; this.btn.style.opacity = can ? 1 : 0.5;
    this.btn.textContent = { waiting: "Preparing the stage…", lineup: this.wantPlay ? "Filming the show…" : "Start the show ▶",
      ready: this.wantPlay ? "Watch now ▶" : "Start the show ▶",
      playing: "♪ Now dancing", closing: "Curtain falls…", ended: "Watch again ▶", error: "The show is cancelled" }[this.state];
    this.hint.textContent = this.state === "error" ? "Is Blender open? · Esc to leave"
      : can ? "Enter / click to start · W A S D or Esc to leave" : "W A S D or Esc to leave";
  }

  // ---------------------------------------------------------------- 每帧
  update(dt) {
    this.t += dt;
    if ((this.state === "waiting" || this.state === "lineup") && this.key) {
      this._poll -= dt;
      if (this._poll <= 0) { this._poll = 1; this._refresh().catch(e => this._fail(e)); }
    }
    // 观众：开演后一直连续地左右摇、每拍蹦一下（用小人自带的摇摆动作），相位跟着视频时间走，所以和音乐对拍；
    // 每人只差一点点相位。原来每敲一下猛跳再落下，一小节只敲一下时像每小节被刷新一次（用户 12-04 要求改成连续的）
    const playing = this.state === "playing" && this.video;
    if (playing && this.show) {
      const beat = this.show.bar_seconds / 4;                          // 一拍 0.375 秒：每拍蹦一下（|sin| 半个周期），两拍摇一个来回
      const ph = Math.PI * this.video.currentTime / beat;
      for (const a of this.audience) a.phase = ph + a.phase0;
      if (this.player) this.player.phase = ph;
    }
    if (this.state === "closing") this._closingFrame(dt);
    for (const a of this.audience) a.update(dt);
    // 小人的 update 由第三人称（街道）每帧调用；测试页也一样
  }
}
