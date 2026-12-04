// 餐厅 · The Daily Plate（网页站点模块）
// ------------------------------------------------------------
// 店里像一个正面剖开的玩具屋：芥末黄的墙、奶白和芥末黄相间的方格地面，正中一个奶白展台，
// 展台上是这袋新闻做成的一盘菜（Blender 现场做好的 dish.glb，真实大小，慢慢转），
// 盘子后面立一张奶白菜单卡：每篇新闻一行（配到的食物 · 重量 + 新闻标题）；还在做的时候卡上显示排队 / 进度。
// 左右对称：两边墙上各一盏壁灯、各一幅芥末黄的竖条装饰。颜色、字体、材质都从 ../lib/town_style.js 拿。
//
// 用法（小镇网页里）：
//   import { makeRestaurant } from "./restaurant/restaurant.js";
//   const restaurant = makeRestaurant({ getBag: () => bag.ids });   // getBag：start() 没给 bag 时从这里拿
//   facade.group.add(restaurant.group);          // 原点 = 店面正面底边正中，正面朝 +z，店内在 z < 0 一侧
//   stations.push(restaurant);                   // 它本身就是一个站点对象（字段名按 street/third_person.js）
//   每一帧：restaurant.update(秒数)
//
// 站点对象：{ id, label, prompt, radius, point(), shot(camera), start(bag), stop(), done(), group, update(dt), status() }
//   start(bag)：bag = 新闻 id 数组（2–8 篇）→ POST /api/restaurant/start → 每秒 GET /api/restaurant/status/<key>
//               → 做好后载入 dish.glb 摆上展台，读 matches.json 写菜单卡。同一袋再进店不重做。
//   stop()：离开时停止查询（下次进店接着查，后端做过的直接返回）。
//
// 载入 glb 用 three.js 的 GLTFLoader，按 import "three/addons/loaders/GLTFLoader.js" 引用：
// 用这个模块的页面要在 importmap 里把 "three/addons/" 指到 r170 的 examples/jsm/ 文件夹。
//
// 尺寸（米）：店内 6.4 宽 × 5.6 深 × 3.6 高（放进街道 7 × 6 的店面盒子里）；展台高 0.9 m，盘子 26–31 cm（真实大小）。

import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import * as S from "../lib/town_style.js";

const ROOM = { w: 6.4, d: 5.6, h: 3.6, z0: -0.25 };          // 店内：x ∈ ±w/2，z ∈ [z0 - d, z0]
const PED = { z: -3.9, r: 0.5, h: 0.9 };                     // 展台位置
const CARD = { w: 0.74, h: 0.46, z: PED.z - 0.36 };          // 菜单卡：立在展台后沿
const PX = 1400;                                              // 菜单卡每米多少像素
const C = { cream: S.css(S.PALETTE.cream), ink: S.css(S.PALETTE.ink), mustard: S.css(S.SHOP.restaurant) };

export function makeRestaurant({ api = "/api/restaurant", getBag = null, fetchJSON = defaultFetch } = {}) {
  const group = new THREE.Group();
  group.name = "Restaurant";
  const dishHolder = new THREE.Group();                       // 盘子放在这里，慢慢转
  const card = makeCard();
  buildRoom(group, dishHolder, card.mesh);

  let state = "idle";            // idle / queued / running / loading / done / error
  let info = {};                 // 后端最近一次返回的内容
  let key = null, bagKey = "", poll = null, matches = [];
  const loader = new GLTFLoader();

  function drawCard() {
    if (state === "done") card.menu(matches);
    else card.waiting(state, info);
  }
  drawCard();

  async function check() {
    try {
      const r = await fetchJSON(`${api}/status/${key}`);
      apply(r);
    } catch (e) { fail(e); }
  }

  async function apply(r) {
    info = r;
    if (r.state === "done") {
      stopPolling();
      if (state !== "loading" && state !== "done") await loadDish(r.files || []);
      return;
    }
    if (r.state === "error") { stopPolling(); state = "error"; drawCard(); return; }
    state = r.state === "running" ? "running" : "queued";
    drawCard();
  }

  async function loadDish(files) {
    state = "loading"; drawCard();
    const glb = files.find(f => f.endsWith("dish.glb"));
    const mj = files.find(f => f.endsWith("matches.json"));
    try {
      const [gltf, m] = await Promise.all([loader.loadAsync(glb), mj ? fetchJSON(mj) : Promise.resolve([])]);
      dishHolder.clear();
      gltf.scene.traverse(o => { if (o.isMesh) { o.castShadow = o.receiveShadow = true; } });
      dishHolder.add(gltf.scene);
      matches = m;
      state = "done";
      drawCard();
    } catch (e) { fail(e); }
  }

  function fail(e) {
    console.error("[餐厅]", e);
    stopPolling();
    state = "error"; info = { error: String(e && e.message || e) };
    drawCard();
  }
  function stopPolling() { if (poll) { clearInterval(poll); poll = null; } }

  const station = {
    id: "restaurant", label: "The Daily Plate", prompt: "Press E · enter the restaurant",
    radius: 1.8, group,
    // 店门口的地面（店面正前方 1.4 m），小人走进这个半径就提示按 E
    point() { group.updateWorldMatrix(true, false); return new THREE.Vector3(0, 0, 1.4).applyMatrix4(group.matrixWorld).setY(0); },
    // 进店机位：店内正中、正对展台，框住盘子和后面的菜单卡（按镜头视角算远近）
    shot(camera) {
      const vf = THREE.MathUtils.degToRad(camera ? camera.fov : 50), aspect = camera ? camera.aspect : 16 / 9;
      const hf = 2 * Math.atan(Math.tan(vf / 2) * aspect);
      const target = new THREE.Vector3(0, PED.h + 0.21, PED.z - 0.14);
      const dist = Math.max(1.05 / 2 / Math.tan(hf / 2), 0.74 / 2 / Math.tan(vf / 2));  // 框住 1.05 m 宽 × 0.74 m 高
      const dir = new THREE.Vector3(0, 0.42, 1).normalize();                            // 从斜上方看下来一点
      group.updateWorldMatrix(true, false);
      return { position: target.clone().addScaledVector(dir, dist).applyMatrix4(group.matrixWorld),
               lookAt: target.applyMatrix4(group.matrixWorld) };
    },
    async start(bag) {
      const ids = (bag || (getBag && getBag()) || []).map(String);
      const k = [...ids].sort().join(",");
      if (k === bagKey && (state === "done" || poll)) return;      // 同一袋：做好了就不重做，正在查就接着查
      stopPolling();
      bagKey = k; key = null; matches = []; dishHolder.clear();
      if (ids.length < 1) { state = "error"; info = { error: "Your bag is empty — pick some papers at the kiosk first." }; drawCard(); return; }
      state = "queued"; info = { n: ids.length }; drawCard();
      try {
        const r = await fetchJSON(`${api}/start`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids }) });
        if (r.ok === false) throw new Error(r.error || "start failed");
        key = r.key;
        await apply(r);
        if (state !== "done" && state !== "loading" && state !== "error") poll = setInterval(check, 1000);
      } catch (e) { fail(e); }
    },
    stop() { stopPolling(); },
    done() { return false; },                                    // 不自动离开：看够了按 W/A/S/D 或 Esc
    update(dt) { dishHolder.rotation.y += dt * 0.25; },          // 盘子慢慢转，看得到各个面
    status() { return { state, key, info, matches: matches.length }; },
  };
  return station;
}

async function defaultFetch(url, opts) {
  const r = await fetch(url, opts);
  if (!r.ok) throw new Error(`${url} → HTTP ${r.status}`);
  return r.json();
}

// ---------------- 店内 ----------------
function buildRoom(g, dishHolder, cardMesh) {
  const wall = S.mat.wall(S.SHOP.restaurant), trim = S.mat.trim();
  const add = (geo, m, x, y, z, { shadow = true } = {}) => {
    const mesh = new THREE.Mesh(geo, m); mesh.position.set(x, y, z);
    mesh.castShadow = shadow; mesh.receiveShadow = true; g.add(mesh); return mesh;
  };
  const { w, d, h, z0 } = ROOM, zc = z0 - d / 2, zb = z0 - d;

  // 地面：奶白 + 芥末黄方格（60 cm 一格）
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(w, d), new THREE.MeshStandardMaterial({ map: checker(w / 0.6, d / 0.6), roughness: 0.9 }));
  floor.rotation.x = -Math.PI / 2; floor.position.set(0, 0.005, zc); floor.receiveShadow = true; g.add(floor);
  // 后墙、两侧墙、天花板（都朝里，单面）
  add(new THREE.BoxGeometry(w, h, 0.1), wall, 0, h / 2, zb - 0.05);
  for (const sx of [-1, 1]) add(new THREE.BoxGeometry(0.1, h, d), wall, sx * (w / 2 + 0.05), h / 2, zc);
  add(new THREE.BoxGeometry(w, 0.1, d), trim, 0, h + 0.05, zc, { shadow: false });
  // 墙裙（奶白，0.9 m 高）+ 顶上一圈线脚
  add(new THREE.BoxGeometry(w, 0.9, 0.04), trim, 0, 0.45, zb + 0.02);
  add(new THREE.BoxGeometry(w, 0.12, 0.1), trim, 0, h - 0.06, zb + 0.05);
  for (const sx of [-1, 1]) {
    add(new THREE.BoxGeometry(0.04, 0.9, d), trim, sx * (w / 2 - 0.02), 0.45, zc);
    add(new THREE.BoxGeometry(0.1, 0.12, d), trim, sx * (w / 2 - 0.05), h - 0.06, zc);
  }
  // 后墙左右对称：两幅奶白框的芥末黄竖条装饰 + 两盏壁灯
  for (const sx of [-1, 1]) {
    const x = sx * 1.65;
    add(new THREE.BoxGeometry(0.9, 1.5, 0.05), trim, x, 1.95, zb + 0.03);
    add(new THREE.BoxGeometry(0.78, 1.38, 0.06), S.mat.wall(S.SHOP.restaurant), x, 1.95, zb + 0.04);
    for (const k of [-1, 0, 1]) add(new THREE.BoxGeometry(0.1, 1.38, 0.07), trim, x + k * 0.24, 1.95, zb + 0.045);
    const sconce = add(new THREE.SphereGeometry(0.11, 24, 16), new THREE.MeshStandardMaterial({ color: S.PALETTE.cream, emissive: S.PALETTE.cream, emissiveIntensity: 0.35, roughness: 0.6 }), sx * 0.8, 2.2, zb + 0.16, { shadow: false });
    add(new THREE.CylinderGeometry(0.02, 0.02, 0.14, 8), S.mat.brass(), sx * 0.8, 2.2, zb + 0.07).rotation.x = Math.PI / 2;
    sconce.userData.sconce = true;
  }
  // 店内的柔光：天花板正中一盏不投影子的点光 + 对着展台的一盏很淡的聚光（街上的太阳照不进来）
  const room = new THREE.PointLight(0xFFF1E0, 6, 9, 1.5); room.position.set(0, h - 0.4, zc); g.add(room);
  const spot = new THREE.SpotLight(0xFFF1E0, 10, 6, Math.PI / 7, 0.8, 1.5);
  spot.position.set(0, h - 0.2, PED.z + 1.6); spot.target.position.set(0, PED.h, PED.z);
  spot.castShadow = true; spot.shadow.mapSize.set(1024, 1024); spot.shadow.bias = -0.0005; spot.shadow.radius = 4;
  if ("intensity" in spot.shadow) spot.shadow.intensity = 0.5;
  g.add(spot, spot.target);

  // 正中展台 + 盘子 + 菜单卡
  const ped = S.makePedestal({ radius: PED.r, height: PED.h });
  ped.position.set(0, 0, PED.z); g.add(ped);
  dishHolder.position.set(0, PED.h, PED.z); g.add(dishHolder);
  cardMesh.position.set(0, PED.h + CARD.h / 2 + 0.03, CARD.z);
  cardMesh.rotation.x = -0.12;                                  // 稍微往后靠
  g.add(cardMesh);
  const foot = add(new THREE.BoxGeometry(CARD.w * 0.5, 0.03, 0.12), S.mat.ink(), 0, PED.h + 0.015, CARD.z + 0.02);
  foot.castShadow = false;
}

function checker(nx, nz) {
  const cv = document.createElement("canvas"); cv.width = cv.height = 128;
  const g = cv.getContext("2d");
  for (let i = 0; i < 2; i++) for (let j = 0; j < 2; j++) {
    g.fillStyle = (i + j) % 2 ? C.mustard : C.cream; g.fillRect(i * 64, j * 64, 64, 64);
  }
  const t = new THREE.CanvasTexture(cv);
  t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(nx / 2, nz / 2);
  t.magFilter = THREE.NearestFilter; t.anisotropy = 8;
  return t;
}

// ---------------- 菜单卡：奶白底 + 深藏青双线框 + 衬线字 ----------------
function makeCard() {
  const W = Math.round(CARD.w * PX), H = Math.round(CARD.h * PX);
  const cv = document.createElement("canvas"); cv.width = W; cv.height = H;
  const g = cv.getContext("2d");
  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
  const front = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.85 });
  const edge = S.mat.ink();
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(CARD.w, CARD.h, 0.012), [edge, edge, edge, edge, front, edge]);
  mesh.castShadow = true;

  const frame = (title, sub) => {
    g.fillStyle = C.cream; g.fillRect(0, 0, W, H);
    g.strokeStyle = C.ink; g.lineWidth = 6; g.strokeRect(18, 18, W - 36, H - 36);
    g.lineWidth = 2; g.strokeRect(30, 30, W - 60, H - 60);
    g.fillStyle = C.ink; g.textAlign = "center"; g.textBaseline = "alphabetic";
    g.font = `64px ${S.FONT.display}`; g.fillText(title, W / 2, 112);
    g.font = `22px ${S.FONT.text}`; g.fillStyle = C.mustard;
    g.fillText(sub.toUpperCase().split("").join(" "), W / 2, 150);
    g.fillStyle = C.ink; g.fillRect(W / 2 - 60, 168, 120, 2);
  };
  const done = () => { tex.needsUpdate = true; };

  return {
    mesh,
    waiting(state, info) {
      const n = info.n || "";
      const sub = { idle: "the daily plate", queued: "in the queue", running: "in the kitchen", loading: "plating up", error: "kitchen trouble" }[state] || "";
      frame("Tonight's Menu", sub);
      g.textAlign = "center"; g.fillStyle = C.ink;
      let line1 = "Bring a bag of today's papers.", line2 = "Each story is cooked into one real dish.";
      if (state === "queued") {
        line1 = info.position ? `Your order is number ${info.position} in line.` : "Your order is in.";
        line2 = n ? `${n} stories are waiting for the chef.` : "Waiting for the chef.";
      } else if (state === "running") {
        line1 = "The chef is plating your stories…"; line2 = info.seconds ? `${Math.round(info.seconds)} s so far` : "";
      } else if (state === "loading") {
        line1 = "Bringing your plate to the table…"; line2 = "";
      } else if (state === "error") {
        line1 = "Sorry — the kitchen could not finish this plate."; line2 = (info.error || "").slice(0, 70);
      }
      g.font = `38px ${S.FONT.display}`; g.fillText(line1, W / 2, 300);
      g.font = `28px ${S.FONT.text}`; g.fillText(line2, W / 2, 350);
      if (state === "queued" || state === "running") {                // 进度条
        const p = state === "running" ? Math.max(0.04, Math.min(1, info.progress || 0)) : 0.02;
        const bw = W * 0.6, bx = (W - bw) / 2, by = 420;
        g.strokeStyle = C.ink; g.lineWidth = 3; g.strokeRect(bx, by, bw, 26);
        g.fillStyle = C.mustard; g.fillRect(bx + 5, by + 5, (bw - 10) * p, 16);
      }
      done();
    },
    menu(matches) {
      frame("Tonight's Menu", `${matches.length} stories · one plate`);
      const n = Math.max(1, matches.length);
      const top = 205, rowH = Math.min(104, (H - top - 50) / n);
      const big = Math.min(34, rowH * 0.42), small = Math.min(24, rowH * 0.3);
      matches.forEach((m, i) => {
        const y = top + i * rowH + big;
        g.textAlign = "left"; g.fillStyle = C.ink;
        g.font = `${big}px ${S.FONT.display}`;
        const food = cap(m.food.replace(/-/g, " "));
        g.fillText(food, 70, y);
        g.textAlign = "right"; g.fillText(`${fmtG(m.weight_g)} g`, W - 70, y);
        const fw = (g.font = `${big}px ${S.FONT.display}`, g.measureText(food).width);
        const gw = g.measureText(`${fmtG(m.weight_g)} g`).width;
        g.fillStyle = C.mustard;                                       // 点线连到重量（菜单的样子）
        for (let x = 70 + fw + 14; x < W - 70 - gw - 14; x += 14) g.fillRect(x, y - 6, 4, 4);
        g.textAlign = "left"; g.fillStyle = C.ink; g.font = `italic ${small}px ${S.FONT.text}`;
        g.fillText(clip(g, m.title, W - 140), 70, y + small + 8);
      });
      done();
    },
  };
}

const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const fmtG = (w) => (Math.round(w * 10) / 10).toString();
function clip(g, text, maxW) {
  if (g.measureText(text).width <= maxW) return text;
  while (text.length > 3 && g.measureText(text + "…").width > maxW) text = text.slice(0, -1);
  return text + "…";
}
