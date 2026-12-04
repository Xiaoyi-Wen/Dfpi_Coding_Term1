// 餐厅 · The Daily Plate（网页站点模块）
// ------------------------------------------------------------
// 进店分三步（镜头跟着走）：
//   1. 玻璃柜：后墙前一个奶白底座的玻璃展示柜，摆着"今日食材"——袋里每篇新闻配到的那一块真实食物
//      （真实大小，事先导出的单件模型 raw/restaurant/ingredients/<模型>.glb），每件前面一张小牌：食物 · 重量 · 新闻标题。
//      进店时后端已经开始排队做菜（Blender），食材清单不用等 Blender，马上就有。按 E（或点玻璃柜）点菜。
//   2. 餐桌：镜头移到左边的餐桌，桌上一本芥末黄封面的薄菜单书自己翻开：目录 + 每道菜一章（新闻原文），
//      ← / →（或 A / D、点左右页）翻页。书上方一张小单子显示厨房进度。
//   3. 上菜：Blender 做好了，一盘菜（dish.glb）盖着铜罩子放到书旁边，但不自动跳走——书上方的进度单变成按钮
//      "Your plate is ready · E · close the menu"。顾客自己决定什么时候按 E（或点这张单子）：书合上、镜头移到盘子、揭开罩子。
//      看菜时再按 E（或点书 / 单子）回到菜单，翻回原来那一页。
// 颜色、字体、材质都从 ../lib/town_style.js 拿；左右对称：两张餐桌、两幅装饰、两盏壁灯。
//
// 用法（小镇网页里）：
//   import { makeRestaurant } from "./restaurant/restaurant.js";
//   const restaurant = makeRestaurant({ getBag: () => bag.ids });
//   facade.group.add(restaurant.group);          // 原点 = 店面正面底边正中，正面朝 +z，店内在 z < 0 一侧
//   restaurant.bind(renderer.domElement, camera); // 可选：能用鼠标点玻璃柜点菜、点书翻页
//   stations.push(restaurant);                   // 它本身就是一个站点对象（字段名按 street/third_person.js）
//   每一帧：restaurant.update(秒数)
//
// 站点对象：{ id, label, prompt, radius, needsBag, stayOnMove, group, point(), shot(camera), start(bag), stop(), done(),
//            update(dt), status(), help(), bind(dom, camera) }
//   shot() 返回的机位对象会随步骤改变（第三人称每帧往它缓动）。stayOnMove：方向键用来翻页，Esc 离开。
//   start(bag)：POST /api/restaurant/start → 每秒 GET /api/restaurant/status/<key>。
//               返回的 files 里一开始就有 matches.json（摆玻璃柜）、menu.json（菜单书），做好后多了 dish.glb。
//
// 载入 glb 用 three.js 的 GLTFLoader（import "three/addons/loaders/GLTFLoader.js"，页面 importmap 负责映射）。
// 尺寸（米）：店内 6.4 宽 × 5.6 深 × 3.6 高（放进街道 7 × 6 的店面盒子里）。

import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import * as S from "../lib/town_style.js";
import { makeMenuBook, PAGE } from "./menu_book.js";

const ROOM = { w: 6.4, d: 5.6, h: 3.6, z0: -0.25 };          // 店内：x ∈ ±w/2，z ∈ [z0 - d, z0]
const CASE = { z: -5.0, w: 1.3, d: 0.62, base: 0.85, glass: 0.5, riser: 0.14 };   // 玻璃柜
const TABLE = { x: -1.5, z: -2.7, w: 1.1, d: 0.7, h: 0.76 };  // 顾客的餐桌（另一张在 +x 对称位置）
const BOOK_AT = new THREE.Vector3(-0.24, 0, 0.05);           // 桌面上的位置（桌子局部坐标）
const SLIP_AT = new THREE.Vector3(-0.24, 0, -0.2);           // 书上方的厨房进度单
const DISH_AT = new THREE.Vector3(0.3, 0, 0.04);
const C = { cream: S.css(S.PALETTE.cream), ink: S.css(S.PALETTE.ink), mustard: S.css(S.SHOP.restaurant), faint: "#8A8FA3" };

export function makeRestaurant({ api = "/api/restaurant", getBag = null, fetchJSON = defaultFetch } = {}) {
  const group = new THREE.Group();
  group.name = "Restaurant";
  buildRoom(group);
  const vitrine = buildCase(group);
  const table = buildTables(group);
  const book = makeMenuBook();
  book.group.position.copy(BOOK_AT).setY(TABLE.h);
  table.add(book.group);
  const slip = makeSlip();
  slip.mesh.position.copy(SLIP_AT).setY(TABLE.h + 0.03);
  slip.mesh.rotation.x = -1.1;                                 // 斜靠着，从上面看得清
  table.add(slip.mesh);
  const dishHolder = new THREE.Group();
  dishHolder.position.copy(DISH_AT).setY(TABLE.h);
  table.add(dishHolder);
  const cloche = makeCloche();
  cloche.visible = false;
  dishHolder.add(cloche);

  // 状态
  let state = "idle";            // 后端：idle / queued / running / loading / done / error
  let info = {};                 // 后端最近一次返回的内容
  let phase = "case";            // 镜头：case 玻璃柜 / table 看菜单 / served 上菜了
  let key = null, bagKey = "", poll = null;
  let matches = [], menuReady = false, earlyLoading = false;
  let dishModel = null;
  let placed = false, lidOpen = false;          // 盖着罩子放上桌了 / 罩子揭开过了
  let placeT = -1, liftAt = -1, liftT = -1;     // 放下来、揭罩子的动画计时
  let savedSpread = 1, openTo = 1;              // 合上菜单时翻到第几页，回来时翻回去
  let active = false, startedAt = 0, openAt = -1, clock = 0;
  let camRef = null;
  const shotObj = { position: new THREE.Vector3(), lookAt: new THREE.Vector3() };
  const loader = new GLTFLoader();

  const slipStage = () => !placed ? "cooking" : !lidOpen ? "ready" : phase === "served" ? "served" : "reread";
  const redraw = () => { vitrine.sign(phase, state, info, menuReady); slip.draw(state, info, slipStage(), matches); };
  redraw();

  async function check() {
    try { await apply(await fetchJSON(`${api}/status/${key}`)); } catch (e) { fail(e); }
  }

  async function apply(r) {
    info = r;
    const files = r.files || [];
    if (!menuReady && !earlyLoading && files.some(f => f.endsWith("matches.json"))) loadEarly(files);
    if (r.state === "done") {
      stopPolling();
      if (!dishModel && state !== "loading") await loadDish(files);
      return;
    }
    if (r.state === "error") { stopPolling(); state = "error"; redraw(); return; }
    state = r.state === "running" ? "running" : "queued";
    redraw();
  }

  // 玻璃柜的食材 + 菜单书：不用等 Blender
  async function loadEarly(files) {
    earlyLoading = true;
    const mj = files.find(f => f.endsWith("matches.json")), nj = files.find(f => f.endsWith("menu.json"));
    try {
      const [m, menu] = await Promise.all([fetchJSON(mj), nj ? fetchJSON(nj) : Promise.resolve(null)]);
      matches = m;
      book.setContent(menu || m.map(x => ({ ...x, paragraphs: [] })));
      menuReady = true; redraw();
      const base = new URL(mj, location.href);
      book.setImages(m.map(x => new URL(`../ingredients/${x.model.split("/")[0]}.png`, base).href));   // 菜单书配图
      await vitrine.fill(m, (x) => loader.loadAsync(new URL(`../ingredients/${x.model.split("/")[0]}.glb`, base).href));
    } catch (e) { fail(e); }
    earlyLoading = false;
  }

  async function loadDish(files) {
    state = "loading"; redraw();
    const glb = files.find(f => f.endsWith("dish.glb"));
    try {
      const gltf = await loader.loadAsync(glb);
      gltf.scene.traverse(o => { if (o.isMesh) { o.castShadow = o.receiveShadow = true; } });
      dishModel = gltf.scene;
      state = "done"; redraw();
    } catch (e) { fail(e); }
  }

  function fail(e) {
    console.error("[餐厅]", e);
    stopPolling();
    state = "error"; info = { error: String(e && e.message || e) };
    redraw();
  }
  function stopPolling() { if (poll) { clearInterval(poll); poll = null; } }

  // ---------- 步骤和镜头 ----------
  function setPhase(p) {
    phase = p;
    updateShot();
    redraw();
  }
  function order() {
    if (phase !== "case") return;
    if (!menuReady) { vitrine.flash(); return; }
    if (lidOpen) { setPhase("served"); return; }               // 再进店：菜已经揭开过，直接看菜
    book.close();
    openTo = savedSpread; openAt = clock + 1.0;                 // 镜头到了桌边再翻开
    setPhase("table");
  }
  // 菜做好了：盖着罩子从上面放到书旁边（不换镜头，顾客接着看菜单）
  function placeCovered() {
    placed = true;
    dishHolder.add(dishModel);
    const box = new THREE.Box3().setFromObject(dishModel), size = box.getSize(new THREE.Vector3());
    cloche.scale.setScalar(Math.max(size.x, size.z) / 2 + 0.015);
    cloche.visible = true; cloche.position.y = 0;
    cloche.traverse(o => { if (o.material) o.material.opacity = 1; });
    placeT = 0;
    redraw();
  }
  // 顾客选择合上菜单：书合上，镜头移到盘子，第一次就揭开罩子
  function closeMenu() {
    if (!placed || phase !== "table") return;
    savedSpread = Math.max(1, book.status().spread);
    openAt = -1;
    book.close();
    setPhase("served");
    if (!lidOpen && liftT < 0) liftAt = clock + 0.9;            // 镜头到了再揭开
  }
  // 看菜时回到菜单：翻回原来那一页
  function backToMenu() {
    if (phase !== "served") return;
    openTo = savedSpread; openAt = clock + 0.8;
    setPhase("table");
  }

  function frame(targetLocal, w, h, dir) {                      // 按镜头视角，框住 w × h 米
    const cam = camRef;
    const vf = THREE.MathUtils.degToRad(cam ? cam.fov : 50), aspect = cam ? cam.aspect : 16 / 9;
    const hf = 2 * Math.atan(Math.tan(vf / 2) * aspect);
    const dist = Math.max(w / 2 / Math.tan(hf / 2), h / 2 / Math.tan(vf / 2));
    group.updateWorldMatrix(true, true);
    shotObj.position.copy(targetLocal).addScaledVector(dir.clone().normalize(), dist).applyMatrix4(group.matrixWorld);
    shotObj.lookAt.copy(targetLocal).applyMatrix4(group.matrixWorld);
  }
  function updateShot() {
    const T = new THREE.Vector3(TABLE.x, TABLE.h, TABLE.z);
    if (phase === "case") frame(new THREE.Vector3(0, CASE.base + 0.26, CASE.z + 0.05), 1.75, 1.1, new THREE.Vector3(0, 0.4, 1));
    else if (phase === "table") frame(T.clone().add(BOOK_AT).add(new THREE.Vector3(0, 0, -0.03)), 0.58, 0.5, new THREE.Vector3(0, 2.6, 1));
    else frame(T.clone().add(new THREE.Vector3(-0.03, 0.03, 0.0)), 1.22, 0.7, new THREE.Vector3(0, 1.3, 1));
  }

  // ---------- 键盘、鼠标 ----------
  addEventListener("keydown", (e) => {
    if (!active) return;
    if (e.target && e.target.closest && e.target.closest("input, textarea")) return;
    const k = e.key.toLowerCase();
    if ((k === "e" || k === "enter") && !e.repeat && performance.now() - startedAt > 300) {   // 进店那一下 E 不算点菜
      if (phase === "case") order();
      else if (phase === "table") closeMenu();                  // 菜放上桌了：合上菜单、揭开罩子
      else if (phase === "served") backToMenu();                // 看菜时：回到菜单
    }
    if (phase === "table") {
      if (k === "arrowright" || k === "d") book.next();
      if (k === "arrowleft" || k === "a") book.prev();
    }
  });
  const ray = new THREE.Raycaster();
  function bind(dom, camera) {
    camRef = camRef || camera;
    dom.addEventListener("click", (e) => {
      if (!active) return;
      const r = dom.getBoundingClientRect();
      ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), camera);
      if (phase === "case") {
        if (ray.intersectObjects(vitrine.pickables(), true).length) order();
      } else if (phase === "table") {
        if (ray.intersectObject(slip.mesh, false).length) { closeMenu(); return; }
        const hit = ray.intersectObjects(book.pickables(), false)[0];
        if (hit) (book.hitSide(hit.point) < 0 ? book.prev : book.next)();
      } else if (ray.intersectObjects([slip.mesh, ...book.pickables()], false).length) backToMenu();
    });
  }

  const station = {
    id: "restaurant", label: "The Daily Plate", prompt: "Press E · enter the restaurant",
    radius: 1.8, group, needsBag: true, stayOnMove: true,
    // 店门口的地面（店面正前方 1.4 m），小人走进这个半径就提示按 E
    point() { group.updateWorldMatrix(true, false); return new THREE.Vector3(0, 0, 1.4).applyMatrix4(group.matrixWorld).setY(0); },
    shot(camera) { if (camera) camRef = camera; updateShot(); return shotObj; },
    async start(bag) {
      active = true; startedAt = performance.now();
      setPhase("case");
      const ids = (bag || (getBag && getBag()) || []).map(String);
      const k = [...ids].sort().join(",");
      if (k === bagKey && (state === "done" || poll || state === "loading")) return;   // 同一袋：做好了就不重做，正在查就接着查
      stopPolling();
      bagKey = k; key = null; matches = []; menuReady = false; dishModel = null;
      placed = lidOpen = false; placeT = liftAt = liftT = -1; savedSpread = openTo = 1; openAt = -1;
      dishHolder.clear(); dishHolder.add(cloche); cloche.visible = false;
      vitrine.clear(); book.setContent([]); book.close();
      if (ids.length < 1) { state = "error"; info = { error: "Your bag is empty — pick some papers at the kiosk first." }; redraw(); return; }
      state = "queued"; info = { n: ids.length }; redraw();
      try {
        const r = await fetchJSON(`${api}/start`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids }) });
        if (r.ok === false) throw new Error(r.error || "start failed");
        key = r.key;
        await apply(r);
        if (!dishModel && state !== "loading" && state !== "error") poll = setInterval(check, 1000);
      } catch (e) { fail(e); }
    },
    stop() { active = false; stopPolling(); },                   // 离开：停止查询（下次进店接着查）
    done() { return false; },                                    // 不自动离开：看够了按 Esc
    update(dt) {
      clock += dt;
      vitrine.update(dt);
      book.update(dt);
      if (openAt >= 0 && clock >= openAt) {                     // 翻开菜单：先停在前一页，再翻一页到原来那页
        openAt = -1;
        if (openTo <= 1) book.open(); else { book.goto(openTo - 1); book.next(); }
      }
      if (phase === "table" && dishModel && !placed && openAt < 0) placeCovered();
      if (placeT >= 0) {                                         // 盖着罩子放下来
        placeT = Math.min(1, placeT + dt / 0.7);
        dishHolder.position.y = TABLE.h + Math.pow(1 - placeT, 3) * 0.25;
        if (placeT >= 1) placeT = -1;
      }
      if (liftAt >= 0 && clock >= liftAt) { liftAt = -1; liftT = 0; }
      if (liftT >= 0) {                                          // 揭开罩子：往上提、慢慢变透明
        liftT = Math.min(1, liftT + dt / 0.9);
        cloche.position.y = liftT * liftT * 0.4;
        cloche.traverse(o => { if (o.material) o.material.opacity = 1 - liftT; });
        if (liftT >= 1) { cloche.visible = false; liftT = -1; lidOpen = true; redraw(); }
      }
    },
    status() { return { state, phase, key, info, matches: matches.length, placed, lidOpen, book: book.status() }; },
    help() {                                                     // 几条提示用 " | " 分开（网页会把连续空格并成一个）
      if (phase === "case") return menuReady ? "E: order | Esc: leave" : "Picking your ingredients… | Esc: leave";
      if (phase === "served") return "E: read the menu again | Esc: leave";
      return "← →: turn the page" + (placed ? ` | E: ${lidOpen ? "back to your plate" : "close the menu"}` : "") + " | Esc: leave";
    },
    bind,
  };
  return station;
}

async function defaultFetch(url, opts) {
  const r = await fetch(url, opts);
  if (!r.ok) throw new Error(`${url} → HTTP ${r.status}`);
  return r.json();
}

// ---------------- 店内：墙、地面、灯 ----------------
function addMesh(g, geo, m, x, y, z, { shadow = true } = {}) {
  const mesh = new THREE.Mesh(geo, m); mesh.position.set(x, y, z);
  mesh.castShadow = shadow; mesh.receiveShadow = true; g.add(mesh); return mesh;
}

function buildRoom(g) {
  const wall = S.mat.wall(S.SHOP.restaurant), trim = S.mat.trim();
  const add = (...a) => addMesh(g, ...a);
  const { w, d, h, z0 } = ROOM, zc = z0 - d / 2, zb = z0 - d;

  // 地面：奶白 + 芥末黄方格（60 cm 一格）
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(w, d), new THREE.MeshStandardMaterial({ map: checker(w / 0.6, d / 0.6), roughness: 0.9 }));
  floor.rotation.x = -Math.PI / 2; floor.position.set(0, 0.005, zc); floor.receiveShadow = true; g.add(floor);
  // 后墙、两侧墙、天花板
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
    const x = sx * 1.75;
    add(new THREE.BoxGeometry(0.9, 1.5, 0.05), trim, x, 1.95, zb + 0.03);
    add(new THREE.BoxGeometry(0.78, 1.38, 0.06), S.mat.wall(S.SHOP.restaurant), x, 1.95, zb + 0.04);
    for (const k of [-1, 0, 1]) add(new THREE.BoxGeometry(0.1, 1.38, 0.07), trim, x + k * 0.24, 1.95, zb + 0.045);
    add(new THREE.SphereGeometry(0.11, 24, 16), new THREE.MeshStandardMaterial({ color: S.PALETTE.cream, emissive: S.PALETTE.cream, emissiveIntensity: 0.35, roughness: 0.6 }), sx * 0.95, 2.25, zb + 0.16, { shadow: false });
    add(new THREE.CylinderGeometry(0.02, 0.02, 0.14, 8), S.mat.brass(), sx * 0.95, 2.25, zb + 0.07).rotation.x = Math.PI / 2;
  }
  // 店内的柔光：天花板正中一盏不投影子的点光（街上的太阳照不进来）
  const room = new THREE.PointLight(0xFFF1E0, 6, 9, 1.5); room.position.set(0, h - 0.4, zc); g.add(room);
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

// ---------------- 玻璃柜 ----------------
// 柜子局部坐标：原点在柜子底面正中，正面朝 +z。下层台面 y = base（前排），后排放在一级台阶上（y = base + riser）。
function buildCase(room) {
  const { w, d, base, glass, riser } = CASE;
  const g = new THREE.Group(); g.position.set(0, 0, CASE.z); room.add(g);
  const add = (...a) => addMesh(g, ...a);
  const trim = S.mat.trim(), ink = S.mat.ink(), brass = S.mat.brass();
  // 底座：奶白柜体 + 正面芥末黄嵌板 + 深藏青踢脚
  add(new THREE.BoxGeometry(w, base, d), trim, 0, base / 2, 0);
  add(new THREE.BoxGeometry(w - 0.12, base - 0.26, 0.02), S.mat.wall(S.SHOP.restaurant), 0, base / 2 + 0.04, d / 2 + 0.005);
  for (const k of [-1, 0, 1]) add(new THREE.BoxGeometry(0.035, base - 0.26, 0.03), trim, k * (w - 0.12) / 4, base / 2 + 0.04, d / 2 + 0.012);   // 嵌板分成四格
  add(new THREE.BoxGeometry(w, 0.08, d + 0.02), ink, 0, 0.04, 0.005);
  // 台面上的台阶（后排）
  add(new THREE.BoxGeometry(w - 0.04, riser, 0.27), trim, 0, base + riser / 2, -d / 2 + 0.02 + 0.135);
  // 玻璃：背面、两侧、顶面、斜着的正面
  const gm = new THREE.MeshPhysicalMaterial({ color: 0xffffff, roughness: 0.05, metalness: 0, transparent: true, opacity: 0.12,
                                              side: THREE.DoubleSide, depthWrite: false, clearcoat: 1 });
  const top = base + glass, slant = 0.12;
  const pane = (geo, x, y, z, rx = 0, ry = 0) => { const m = new THREE.Mesh(geo, gm); m.position.set(x, y, z); m.rotation.set(rx, ry, 0); m.renderOrder = 2; g.add(m); return m; };
  pane(new THREE.PlaneGeometry(w, glass), 0, base + glass / 2, -d / 2 + 0.005);
  pane(new THREE.PlaneGeometry(w, d - slant), 0, top, -slant / 2, -Math.PI / 2);
  const fl = Math.hypot(glass, slant);
  pane(new THREE.PlaneGeometry(w, fl), 0, base + glass / 2, d / 2 - slant / 2, -Math.atan2(slant, glass));
  const sideShape = new THREE.Shape([new THREE.Vector2(-d / 2, 0), new THREE.Vector2(d / 2, 0), new THREE.Vector2(d / 2 - slant, glass), new THREE.Vector2(-d / 2, glass)]);
  for (const sx of [-1, 1]) {
    pane(new THREE.ShapeGeometry(sideShape), sx * w / 2, base, 0, 0, -Math.PI / 2);   // 形状的 x → 柜子的 z
  }
  // 铜色细框：竖着的四根 + 顶上一圈
  const bar = (len, x, y, z, rx = 0, rz = 0) => { const m = add(new THREE.CylinderGeometry(0.008, 0.008, len, 8), brass, x, y, z, { shadow: false }); m.rotation.set(rx, 0, rz); return m; };
  for (const sx of [-1, 1]) {
    bar(glass, sx * w / 2, base + glass / 2, -d / 2);
    bar(fl, sx * w / 2, base + glass / 2, d / 2 - slant / 2, -Math.atan2(slant, glass));
    bar(d - slant, sx * w / 2, top, -slant / 2, Math.PI / 2);
  }
  bar(w, 0, top, -d / 2, 0, Math.PI / 2); bar(w, 0, top, d / 2 - slant, 0, Math.PI / 2); bar(w, 0, base + 0.004, d / 2, 0, Math.PI / 2);
  // 柜里的灯：顶上一条发光灯管 + 一盏不投影子的小点光
  add(new THREE.BoxGeometry(w - 0.1, 0.012, 0.02), new THREE.MeshStandardMaterial({ color: 0xffffff, emissive: 0xFFF4E2, emissiveIntensity: 1.2 }), 0, top - 0.012, d / 2 - slant - 0.03, { shadow: false });
  const lamp = new THREE.PointLight(0xFFF1E0, 1.4, 1.6, 1.2); lamp.position.set(0, top - 0.06, 0.05); g.add(lamp);
  const lamp2 = new THREE.SpotLight(0xFFF1E0, 3, 4, Math.PI / 6, 0.7, 1.5);   // 从店中间斜照柜子正面
  lamp2.position.set(0, 2.6, 1.6); lamp2.target.position.set(0, base + 0.1, 0); g.add(lamp2, lamp2.target);

  // 柜顶的招牌：Today's Ingredients + 提示
  const sign = makeCanvasCard(1.2, 0.2, 1100);
  sign.mesh.position.set(0, top + 0.115, -d / 2 + 0.06);
  g.add(sign.mesh);
  add(new THREE.BoxGeometry(0.5, 0.015, 0.05), ink, 0, top + 0.008, -d / 2 + 0.06, { shadow: false });

  const items = new THREE.Group(); g.add(items);
  let flashT = 0, last = null;

  function slots(n) {                                          // 每件的位置：≤ 4 件一排在前；多了后排放一半
    const back = n > 4 ? Math.ceil(n / 2) : 0, front = n - back;
    const xs = (k) => Array.from({ length: k }, (_, i) => (i - (k - 1) / 2) * 0.3);
    return [...xs(back).map(x => ({ x, y: base + riser, z: -d / 2 + 0.155, back: true })),
            ...xs(front).map(x => ({ x, y: base, z: 0.08, back: false }))];
  }

  return {
    pickables: () => [g],
    async fill(matches, load) {
      items.clear();
      const ss = slots(matches.length);
      await Promise.all(matches.map(async (m, i) => {
        const s = ss[i], slot = new THREE.Group();
        slot.position.set(s.x, s.y, s.z); items.add(slot);
        const doily = new THREE.Mesh(new THREE.CylinderGeometry(0.095, 0.1, 0.008, 40), S.mat.pedestal());
        doily.position.y = 0.004; doily.receiveShadow = true; slot.add(doily);
        const tag = makeTag(m);
        if (s.back) { tag.position.set(0, -riser / 2 + 0.001, 0.136); }   // 后排：牌子贴在台阶正面
        else { tag.position.set(0, 0.03, 0.17); tag.rotation.x = -0.75; }    // 前排：斜放在食物前面
        slot.add(tag);
        try {
          const gltf = await load(m);
          const food = gltf.scene;
          food.traverse(o => { if (o.isMesh) { o.castShadow = o.receiveShadow = true; } });
          food.position.y = 0.008;
          food.rotation.y = i * 1.3;                            // 每件转个不同的角度
          food.userData.spin = true;
          slot.add(food);
        } catch (e) { console.warn("[餐厅] 食材模型载入失败", m.model, e); }
      }));
    },
    clear() { items.clear(); },
    flash() { flashT = 1.2; if (last) this.sign(...last); },
    sign(phase, state, info, ready) {
      last = [phase, state, info, ready];
      sign.draw((g2, W, H) => {
        g2.fillStyle = C.cream; g2.fillRect(0, 0, W, H);
        g2.strokeStyle = C.ink; g2.lineWidth = 5; g2.strokeRect(10, 10, W - 20, H - 20);
        g2.fillStyle = C.ink; g2.textAlign = "center";
        g2.font = `64px ${S.FONT.display}`; g2.fillText("Today's Ingredients", W / 2, 92);
        let sub = "one real food for every story in your bag";
        if (state === "error") sub = "Sorry — " + String(info.error || "the kitchen is closed").slice(0, 60);
        else if (!ready) sub = flashT > 0 ? "One moment — still picking your ingredients…" : "Picking your ingredients…";
        else if (phase === "case") sub = "Press E to order";
        else sub = "Ordered — enjoy the menu at your table";
        g2.font = `italic 34px ${S.FONT.text}`; g2.fillStyle = state === "error" ? "#9C3B3B" : C.mustard;
        g2.fillText(sub, W / 2, 150);
      });
    },
    update(dt) {
      if (flashT > 0) { flashT -= dt; if (flashT <= 0 && last) this.sign(...last); }
      items.traverse(o => { if (o.userData.spin) o.rotation.y += dt * 0.3; });
    },
  };
}

// 每件食材前面的小牌：食物名 · 重量 / 新闻标题
function makeTag(m) {
  const card = makeCanvasCard(0.22, 0.066, 600 / 0.22);
  card.draw((g, W, H) => {
    g.fillStyle = C.cream; g.fillRect(0, 0, W, H);
    g.strokeStyle = C.mustard; g.lineWidth = 6; g.strokeRect(5, 5, W - 10, H - 10);
    g.fillStyle = C.ink; g.textAlign = "left"; g.font = `52px ${S.FONT.display}`;
    const name = cap(m.food.replace(/-/g, " "));
    g.fillText(clip(g, name, W - 190), 26, 74);
    g.textAlign = "right"; g.fillText(`${fmtG(m.weight_g)} g`, W - 26, 74);
    g.textAlign = "left"; g.font = `italic 30px ${S.FONT.text}`; g.fillStyle = C.ink;
    g.fillText(clip(g, m.title, W - 52), 26, 132);
  });
  return card.mesh;
}

// ---------------- 餐桌、椅子、吊灯 ----------------
function buildTables(room) {
  let mine = null;
  for (const sx of [-1, 1]) {
    const t = new THREE.Group(); t.position.set(sx * Math.abs(TABLE.x), 0, TABLE.z); room.add(t);
    const add = (...a) => addMesh(t, ...a);
    const { w, d, h } = TABLE;
    add(new THREE.BoxGeometry(w, 0.04, d), S.mat.trim(), 0, h - 0.02, 0);
    add(new THREE.BoxGeometry(w + 0.02, 0.025, d + 0.02), S.mat.wall(S.SHOP.restaurant), 0, h - 0.05, 0);
    for (const [lx, lz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) add(new THREE.CylinderGeometry(0.022, 0.018, h - 0.06, 12), S.mat.ink(), lx * (w / 2 - 0.08), (h - 0.06) / 2, lz * (d / 2 - 0.08));
    for (const cx of [-1, 1]) {                                 // 桌子两头各一把椅子
      const c = makeChair(); c.position.set(cx * (w / 2 + 0.28), 0, 0); c.rotation.y = cx * -Math.PI / 2; t.add(c);
    }
    // 吊灯：细线 + 奶白灯罩 + 一盏暖光
    add(new THREE.CylinderGeometry(0.004, 0.004, ROOM.h - 2.2, 6), S.mat.ink(), 0, 2.2 + (ROOM.h - 2.2) / 2, 0, { shadow: false });
    const shade = add(new THREE.CylinderGeometry(0.06, 0.2, 0.16, 32, 1, true), new THREE.MeshStandardMaterial({ color: S.PALETTE.cream, emissive: S.PALETTE.cream, emissiveIntensity: 0.25, roughness: 0.7, side: THREE.DoubleSide }), 0, 2.2, 0, { shadow: false });
    shade.castShadow = false;
    add(new THREE.SphereGeometry(0.035, 16, 12), new THREE.MeshStandardMaterial({ color: 0xffffff, emissive: 0xFFF1DC, emissiveIntensity: 2 }), 0, 2.15, 0, { shadow: false });
    if (sx < 0) {
      const spot = new THREE.SpotLight(0xFFF1E0, 9, 4, Math.PI / 5, 0.75, 1.4);
      spot.position.set(0.1, 2.12, 0.15); spot.target.position.set(0, h, 0);
      spot.castShadow = true; spot.shadow.mapSize.set(1024, 1024); spot.shadow.bias = -0.0004; spot.shadow.radius = 4;
      if ("intensity" in spot.shadow) spot.shadow.intensity = 0.45;
      t.add(spot, spot.target);
      mine = t;
    } else {
      // 另一张桌子：一只小花瓶和一块折好的餐巾
      add(new THREE.CylinderGeometry(0.035, 0.045, 0.16, 24), S.mat.ink(), 0, h + 0.08, -0.05);
      add(new THREE.SphereGeometry(0.06, 20, 14), S.mat.wall(S.SHOP.restaurant), 0, h + 0.2, -0.05);
      add(new THREE.BoxGeometry(0.16, 0.01, 0.16), S.mat.trim(), 0.3, h + 0.005, 0.1).rotation.y = 0.6;
    }
    const pl = new THREE.PointLight(0xFFF1E0, 1.2, 2.4, 1.5); pl.position.set(0, 2.0, 0); t.add(pl);
  }
  return mine;
}

function makeChair() {
  const c = new THREE.Group();
  const add = (...a) => addMesh(c, ...a);
  add(new THREE.BoxGeometry(0.42, 0.04, 0.42), S.mat.trim(), 0, 0.46, 0);
  add(new THREE.BoxGeometry(0.42, 0.42, 0.035), S.mat.wall(S.SHOP.restaurant), 0, 0.7, -0.2);
  for (const [x, z] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) add(new THREE.CylinderGeometry(0.016, 0.014, 0.44, 8), S.mat.ink(), x * 0.18, 0.22, z * 0.18);
  return c;
}

// 铜罩子（上菜时盖着，然后揭开）：半球 + 顶上的小把手；整体按盘子半径缩放（半径 1）
function makeCloche() {
  const g = new THREE.Group();
  const m = new THREE.MeshStandardMaterial({ color: 0xC8A464, roughness: 0.3, metalness: 0.7, transparent: true });
  const dome = new THREE.Mesh(new THREE.SphereGeometry(1, 48, 16, 0, Math.PI * 2, 0, Math.PI / 2), m);
  dome.scale.y = 0.75; dome.castShadow = true; g.add(dome);
  const knob = new THREE.Mesh(new THREE.SphereGeometry(0.09, 16, 12), m); knob.position.y = 0.8; g.add(knob);
  const rim = new THREE.Mesh(new THREE.TorusGeometry(1, 0.02, 8, 64), m); rim.rotation.x = Math.PI / 2; g.add(rim);
  return g;
}

// ---------------- 厨房进度单（书上方斜靠着的小条） ----------------
function makeSlip() {
  const card = makeCanvasCard(0.36, 0.07, 1000 / 0.36);
  return {
    mesh: card.mesh,
    draw(state, info, stage, matches) {          // stage：cooking 在做 / ready 放上桌了 / reread 回来看菜单 / served 在看菜
      card.draw((g, W, H) => {
        if (stage !== "cooking") {                                // 菜上桌后：这张单子是按钮（芥末黄底）
          const t = { ready: ["Your plate is ready", "E · close the menu  ›"],
                      reread: ["Bon appétit", "E · back to your plate  ›"],
                      served: ["Bon appétit", "E · read the menu again  ›"] }[stage];
          g.fillStyle = C.mustard; g.fillRect(0, 0, W, H);
          g.strokeStyle = C.ink; g.lineWidth = 6; g.strokeRect(8, 8, W - 16, H - 16);
          g.fillStyle = C.ink; g.textAlign = "center";
          g.font = `50px ${S.FONT.display}`; g.fillText(t[0], W / 2, 86);
          g.font = `italic 36px ${S.FONT.text}`; g.fillText(t[1], W / 2, 146);
          return;
        }
        g.fillStyle = C.cream; g.fillRect(0, 0, W, H);
        g.strokeStyle = C.ink; g.lineWidth = 4; g.strokeRect(8, 8, W - 16, H - 16);
        g.fillStyle = C.ink; g.textAlign = "left"; g.font = `44px ${S.FONT.display}`;
        let line = "Your order", right = "";
        if (state === "queued") { line = "Waiting for the chef"; right = info.position ? `number ${info.position} in line` : ""; }
        else if (state === "running") { line = "The chef is plating…"; right = info.seconds ? `${Math.round(info.seconds)} s` : ""; }
        else if (state === "loading" || state === "done") { line = "Your plate is ready"; right = "coming to the table"; }
        else if (state === "error") { line = "Kitchen trouble"; right = String(info.error || "").slice(0, 40); }
        g.fillText(line, 34, 82);
        g.textAlign = "right"; g.font = `italic 30px ${S.FONT.text}`; g.fillStyle = C.mustard; g.fillText(right, W - 34, 80);
        const p = state === "done" || state === "loading" ? 1 : state === "running" ? Math.max(0.05, Math.min(1, info.progress || 0)) : 0.02;
        const bx = 34, bw = W - 68, by = 116;                      // 进度条
        g.strokeStyle = C.ink; g.lineWidth = 3; g.strokeRect(bx, by, bw, 34);
        g.fillStyle = C.mustard; g.fillRect(bx + 5, by + 5, (bw - 10) * p, 24);
      });
    },
  };
}

// 一张画在 canvas 上的卡片：w × h 米，pxPerM 像素 / 米；draw((ctx, W, H) => ...) 重画
function makeCanvasCard(w, h, pxPerM) {
  const W = Math.round(w * pxPerM), H = Math.round(h * pxPerM);
  const cv = document.createElement("canvas"); cv.width = W; cv.height = H;
  const g = cv.getContext("2d");
  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
  const edge = S.mat.ink();
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, 0.004), [edge, edge, edge, edge, new THREE.MeshStandardMaterial({ map: tex, roughness: 0.85 }), edge]);
  mesh.castShadow = true;
  return { mesh, draw(fn) { fn(g, W, H); tex.needsUpdate = true; } };
}

const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const fmtG = (w) => (Math.round(w * 10) / 10).toString();
function clip(g, text, maxW) {
  text = String(text || "");
  if (g.measureText(text).width <= maxW) return text;
  while (text.length > 3 && g.measureText(text + "…").width > maxW) text = text.slice(0, -1);
  return text + "…";
}
export { PAGE };
