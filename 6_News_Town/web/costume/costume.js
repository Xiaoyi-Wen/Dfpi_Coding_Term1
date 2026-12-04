// 服装店 · Headline Couture（网页站点模块）
// ------------------------------------------------------------
// 袋里每篇新闻 → 一件 Met 服装部的真实古董裙（按"模糊/强化词密度"排名配膨胀度排名同样位置的那件），
// 按新闻配图的颜色重新染色、印上句子的笔迹，做成照片浮雕（后端 costume_backend.py + Blender 导出 costume.glb）。
//
// 店里：后墙前一条奶白展台轨道，每件衣服一个人台 + 一张说明牌（Met 名字和年代 · 新闻标题 · 排名 → 膨胀度 · 两种颜色）。
//   - 一袋最多 8 件，店里排不下 8 个真人大小的人台，所以做成"轨道"：正中那件正对镜头，← → 整排平移换下一件，
//     移到两边的慢慢淡出。镜头永远正对衣服（浮雕斜着看会露出薄边，偏角要 ≤ 15°）。
//   - 进店马上有人台和说明牌（后端 start() 先写 garments.json，不用等 Blender）；后墙上一块进度牌；
//     Blender 做好后衣服从上面轻轻落到人台上。
//   - 选好一件按 E（或点正中那件）= 试穿：镜头拉近这件，右边弹出衣服吊牌（couture_tag.js：正面款式 / 成分 / 洗涤符号，
//     背面是新闻原文）。吊牌下的存根写着这件衣服现在的状态：还要等 Blender →「裁缝正在熨烫」+ 进度；
//     不用等 →「已挂进你的试衣间」。**不会自动跳到试衣间**：读不读吊牌由用户决定，自己按「Fitting room ›」（或 E）才进去。
//   - 试衣间：其他衣服淡出，正中粉色帘子拉开，报童女孩（street/player.js 的小人，藏起她"画"上去的外套、裤子、报童包，
//     只留头、头发、鞋）穿着这件衣服站在小圆台上，轻轻左右转（不转到侧面：浮雕侧面很薄）。E 回到展台轨道。
//   - 点旁边那件 = 把它移到正中。
// 颜色、字体、材质都从 ../lib/town_style.js 拿（服装店主色：粉 S.SHOP.boutique）；左右对称。
//
// 用法（小镇网页里）：
//   import { makeCostumeShop } from "./costume/costume.js";
//   const boutique = makeCostumeShop({ getBag: () => bag.ids });
//   facade.group.add(boutique.group);           // 原点 = 店面正面底边正中，正面朝 +z，店内在 z < 0 一侧
//   boutique.bind(renderer.domElement, camera);  // 可选：能用鼠标点衣服
//   stations.push(boutique);                     // 它本身就是一个站点对象（字段名按 street/third_person.js）
//   每一帧：boutique.update(秒数)
//
// 站点对象：{ id: "boutique", label, prompt, radius, needsBag, stayOnMove, group, point(), shot(camera), start(bag),
//            stop(), done(), update(dt), status(), help(), bind(dom, camera) }
//   start(bag)：POST /api/costume/start → 每秒 GET /api/costume/status/<key>；
//               files 一开始就有 garments.json（人台和说明牌）、story.json（吊牌背面的原文），做好后多了 costume.glb、shop.png。
// costume.glb 里每件衣服是一个网格（名字 garment_<k>，userData 有 news_id、garment_id），顺序和 garments.json 一样；
//   单位米，y 朝上，正面朝 +z。导出时排成一排，这里把每件挪回自己的原点再摆到人台上。
// 尺寸（米）：店内 6.4 宽 × 5.6 深 × 3.6 高（放进街道 7 × 6 的店面盒子里）。

import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import * as S from "../lib/town_style.js";
import { Player } from "../street/player.js";
import { makeCoutureTag } from "./couture_tag.js";

const ROOM = { w: 6.4, d: 5.6, h: 3.6, z0: -0.25 };          // 店内：x ∈ ±w/2，z ∈ [z0 - d, z0]
const RAIL = { z: -3.9, step: 1.6, fade: [2.1, 3.0] };       // 展台轨道：人台间距；|x| 超过 fade[0] 开始淡出，到 fade[1] 看不见
const PLINTH = { w: 1.05, h: 0.3, d: 0.8 };                  // 每件衣服的奶白展台
const GAP = 0.12, GARMENT_H = 1.35;                          // 下摆离展台面 / 衣服从肩到下摆（和 Blender 一样）
const FIT = { z: RAIL.z + 0.35, podium: 0.16, shoulder: 1.13, hem: 0.03 };   // 试衣间：小圆台高；小人穿上后领口高（下巴）、下摆线高（盖住鞋）
const C = { cream: S.css(S.PALETTE.cream), ink: S.css(S.PALETTE.ink), pink: S.css(S.SHOP.boutique), faint: "#8A8FA3" };

export function makeCostumeShop({ api = "/api/costume", getBag = null, fetchJSON = defaultFetch } = {}) {
  const group = new THREE.Group();
  group.name = "Boutique";
  buildRoom(group);
  const board = makeBoard();
  board.mesh.position.set(0, 2.78, ROOM.z0 - ROOM.d + 0.06);
  group.add(board.mesh);
  const rail = new THREE.Group();                                // 整排人台（左右平移）
  rail.position.z = RAIL.z;
  group.add(rail);

  // 状态
  let state = "idle";            // 后端：idle / queued / running / loading / done / error
  let info = {};
  let key = null, bagKey = "", poll = null;
  let items = [];                // garments.json：每篇新闻配到的衣服
  let itemsURL = "";             // garments.json 的网址：同一个文件夹里还有 arm_<k>.png（人台手臂的位置）
  let slots = [];                // 每件一个：{ group, tag, garment, dropT }
  let cur = 0, railX = 0;        // 正中是第几件；轨道当前位置（缓动）
  let phase = "rail";            // rail 展台轨道 / tag 看吊牌 / fitting 试衣间
  let pick = -1;                 // 试穿的是第几件
  let stories = [];              // story.json：吊牌背面的原文
  let railAlpha = 1, fitT = 0;   // 试衣间时整排淡出；帘子拉开的进度
  let active = false, startedAt = 0, earlyLoading = false, model = null;
  let camRef = null;
  const shotObj = { position: new THREE.Vector3(), lookAt: new THREE.Vector3() };
  const loader = new GLTFLoader();
  const booth = makeBooth();
  booth.group.position.set(0, 0, FIT.z);
  group.add(booth.group);
  const tag = makeCoutureTag({ onFitting: () => toFitting(), onBack: () => toRail() });
  const redraw = () => { board.draw(state, info, items.length); tagStatus(); };
  redraw();

  async function check() {
    try { await apply(await fetchJSON(`${api}/status/${key}`)); } catch (e) { fail(e); }
  }
  async function apply(r) {
    info = r;
    const files = r.files || [];
    if (!items.length && !earlyLoading && files.some(f => f.endsWith("garments.json"))) await loadEarly(files);
    if (r.state === "done") {
      stopPolling();
      if (!model && state !== "loading") await loadGarments(files);
      return;
    }
    if (r.state === "error") { stopPolling(); state = "error"; redraw(); return; }
    state = r.state === "running" ? "running" : "queued";
    redraw();
  }

  // 人台 + 说明牌：不用等 Blender
  async function loadEarly(files) {
    earlyLoading = true;
    try {
      const sj = files.find(f => f.endsWith("story.json"));
      itemsURL = files.find(f => f.endsWith("garments.json"));
      [items, stories] = await Promise.all([fetchJSON(itemsURL),
                                           sj ? fetchJSON(sj).catch(() => []) : Promise.resolve([])]);
      buildSlots();
      redraw();
    } catch (e) { fail(e); }
    earlyLoading = false;
  }

  async function loadGarments(files) {
    state = "loading"; redraw();
    try {
      const gltf = await loader.loadAsync(files.find(f => f.endsWith("costume.glb")));
      model = gltf.scene;
      const meshes = [];
      model.traverse(o => { if (o.isMesh) meshes.push(o); });
      // 同一件衣服的正面、背面两个材质会被拆成同一个节点下的两个网格：按 garment_<k> 节点分组
      const byK = new Map();
      for (const m of meshes) {
        let n = m; while (n && !/^garment_\d+/.test(n.name)) n = n.parent;
        const k = n ? +n.name.match(/^garment_(\d+)/)[1] : 0;
        if (!byK.has(k)) byK.set(k, []);
        byK.get(k).push(m);
      }
      for (const [k, parts] of byK) {
        const slot = slots[k];
        if (!slot) continue;
        const g = new THREE.Group();
        for (const m of parts) {
          m.updateWorldMatrix(true, false);
          const geo = m.geometry.clone().applyMatrix4(m.matrixWorld);
          const mats = (Array.isArray(m.material) ? m.material : [m.material]).map(x => {
            const c = x.clone(); c.roughness = 0.92; c.metalness = 0; return c;   // 哑光布料
          });
          const mesh = new THREE.Mesh(geo, mats.length > 1 ? mats : mats[0]);
          mesh.castShadow = mesh.receiveShadow = true;
          g.add(mesh);
        }
        // 挪回自己的原点：领口中心在 x = z = 0（对准人台的头），最低点在 y = 0
        const { neck, hem, height } = measure(g);
        for (const mesh of g.children) mesh.geometry.translate(-neck.x, -neck.y, -neck.z);
        g.userData.hem = hem - neck.y;
        slot.setGarment(g, height);
        // 人台手臂的位置（12-04 以后做的衣服才有）：试衣间里报童穿上后，把衣服里的人台手臂改成布料色
        if (items[k] && items[k].arm) {
          new THREE.TextureLoader().loadAsync(itemsURL.replace(/garments\.json$/, `arm_${k}.png`))
            .then(t => { t.flipY = false; slot.armMap = t; }).catch(() => {});      // 和 glb 里的贴图一样不翻转
        }
      }
      state = "done"; redraw();
    } catch (e) { fail(e); }
  }

  // 量一件衣服（世界坐标的网格）：
  //   neck   领口中心：最上面 5% 高度里那些顶点的左右 / 前后中点（不用整件的包围盒中心——侧面照片、后撑、拖尾会把它拉偏）；y = 最低点
  //   hem    下摆线：从下往上，第一层宽度到最宽处 35% 的高度（拖尾、裙角那几个低点不算），
  //          小人试穿时用它对准鞋面，裙子盖住鞋、不留空档
  function measure(g) {
    const box = new THREE.Box3().setFromObject(g), h = box.max.y - box.min.y;
    const N = 40, lo = new Float32Array(N).fill(Infinity), hi = new Float32Array(N).fill(-Infinity);
    let nx0 = Infinity, nx1 = -Infinity, nz0 = Infinity, nz1 = -Infinity;
    const v = new THREE.Vector3();
    for (const mesh of g.children) {
      const pos = mesh.geometry.attributes.position;
      for (let i = 0; i < pos.count; i++) {
        v.fromBufferAttribute(pos, i);
        const t = (v.y - box.min.y) / h;
        const b = Math.min(N - 1, Math.floor(t * N));
        lo[b] = Math.min(lo[b], v.x); hi[b] = Math.max(hi[b], v.x);
        if (t > 0.95) { nx0 = Math.min(nx0, v.x); nx1 = Math.max(nx1, v.x); nz0 = Math.min(nz0, v.z); nz1 = Math.max(nz1, v.z); }
      }
    }
    let wmax = 0;
    for (let b = 0; b < N; b++) wmax = Math.max(wmax, hi[b] - lo[b]);
    let hb = 0;
    while (hb < N - 1 && !(hi[hb] - lo[hb] >= 0.35 * wmax)) hb++;
    return { neck: new THREE.Vector3((nx0 + nx1) / 2, box.min.y, (nz0 + nz1) / 2), hem: box.min.y + (hb + 0.5) / N * h, height: h };
  }

  function buildSlots() {
    rail.clear();
    slots = items.map((it, k) => {
      const s = makeSlot(it, k, items.length);
      s.group.position.x = k * RAIL.step;
      rail.add(s.group);
      return s;
    });
    cur = Math.min(cur, Math.max(0, slots.length - 1));
    if (!slots.length) cur = 0;
  }

  function fail(e) {
    console.error("[服装店]", e);
    stopPolling();
    state = "error"; info = { error: String(e && e.message || e) };
    redraw();
  }
  function stopPolling() { if (poll) { clearInterval(poll); poll = null; } }

  // ---------- 镜头 ----------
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
    const top = PLINTH.h + GAP + GARMENT_H;
    const aspect = camRef ? camRef.aspect : 16 / 9;
    // 看吊牌：衣服在画面左半边，右边留给吊牌（窄屏时吊牌几乎占满右半，衣服再往左挪一点）
    const side = Math.min(1.25, 0.45 + 0.3 * aspect);
    if (phase === "tag") frame(new THREE.Vector3(side, 1.08, RAIL.z + 0.2), 1.5 + 2 * side, 2.5, new THREE.Vector3(0, 0.12, 1));
    else if (phase === "fitting") frame(new THREE.Vector3(0, 0.95, FIT.z), 1.7, 2.35, new THREE.Vector3(0, 0.1, 1));
    else frame(new THREE.Vector3(0, top / 2 + 0.25, RAIL.z), 4.6, 2.9, new THREE.Vector3(0, 0.18, 1));
  }
  function go(k) {
    if (!slots.length || phase !== "rail") return;
    cur = Math.max(0, Math.min(slots.length - 1, k));
  }
  // 试穿：选这件 → 弹出吊牌（不管衣服做没做好，都先停在这里，让用户自己决定读不读）
  function tryOn() {
    if (phase !== "rail" || !slots.length) return;
    pick = cur; phase = "tag";
    const it = items[pick];
    tag.open(it, stories.find(x => String(x.news_id) === String(it.news_id)), pick, items.length);
    tagStatus(); updateShot();
  }
  function tagStatus() {
    if (!tag.isOpen && phase !== "tag") return;
    const ready = pick >= 0 && slots[pick] && slots[pick].garment;
    if (ready) tag.setStatus("ready");
    else if (state === "error") tag.setStatus("error", { error: info.error || "" });
    else if (state === "loading" || state === "done") tag.setStatus("steaming");
    else tag.setStatus("pressing", { progress: state === "running" ? info.progress || 0 : 0 });
  }
  function toFitting() {                                         // 只有用户按了按钮（或 E）才进试衣间
    if (phase !== "tag" || !tag.ready) return;
    tag.close();
    booth.dress(slots[pick]);
    phase = "fitting"; fitT = 0; updateShot();
  }
  function toRail() {
    tag.close();
    phase = "rail"; updateShot();
  }

  // ---------- 键盘、鼠标 ----------
  addEventListener("keydown", (e) => {
    if (!active) return;
    if (e.target && e.target.closest && e.target.closest("input, textarea")) return;
    const k = e.key.toLowerCase();
    const fresh = !e.repeat && performance.now() - startedAt > 300;                  // 进店那一下 E 不算
    if (phase === "rail") {
      if ((k === "e" || k === "enter") && fresh) tryOn();
      if (k === "arrowright" || k === "d") go(cur + 1);
      if (k === "arrowleft" || k === "a") go(cur - 1);
    } else if (phase === "tag") {
      if ((k === "e" || k === "enter") && fresh) toFitting();                        // 没做好时不动（存根上写着在熨烫）
      if (k === "arrowright" || k === "arrowleft" || k === "a" || k === "d" || k === "t") tag.flip();
      if (k === "arrowdown" || k === "s") { tag.scroll(1); e.preventDefault(); }
      if (k === "arrowup" || k === "w") { tag.scroll(-1); e.preventDefault(); }
      if (k === "x" || k === "backspace") toRail();
    } else if (phase === "fitting") {
      if ((k === "e" || k === "enter" || k === "x" || k === "backspace") && fresh) toRail();
      if (k === "arrowright" || k === "d") booth.turn(0.4);                         // 每按一下转约 23°
      if (k === "arrowleft" || k === "a") booth.turn(-0.4);
    }
  });
  const ray = new THREE.Raycaster();
  function bind(dom, camera) {
    camRef = camRef || camera;
    dom.addEventListener("click", (e) => {
      if (!active || !slots.length || phase !== "rail") return;
      const r = dom.getBoundingClientRect();
      ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), camera);
      const hit = ray.intersectObjects(slots.map(s => s.group), true)[0];
      if (!hit) return;
      const k = slots.findIndex(s => { let o = hit.object; while (o) { if (o === s.group) return true; o = o.parent; } return false; });
      if (k === cur) tryOn(); else go(k);
    });
    // 试衣间：按住鼠标左右拖，小人在小圆台上跟着转（看衣服的侧面、背面）
    let drag = null;
    dom.addEventListener("pointerdown", (e) => {
      if (!active || phase !== "fitting" || e.button !== 0) return;
      drag = e.clientX; dom.style.cursor = "grabbing";
    });
    addEventListener("pointermove", (e) => {
      if (drag === null) return;
      booth.turn((e.clientX - drag) * 0.012); drag = e.clientX;
    });
    addEventListener("pointerup", () => { if (drag !== null) { drag = null; dom.style.cursor = ""; } });
  }

  const station = {
    id: "boutique", label: "Headline Couture", prompt: "Press E · enter the boutique",
    radius: 1.8, group, needsBag: true, stayOnMove: true,
    // 店门口的地面（店面正前方 1.4 m），小人走进这个半径就提示按 E
    point() { group.updateWorldMatrix(true, false); return new THREE.Vector3(0, 0, 1.4).applyMatrix4(group.matrixWorld).setY(0); },
    shot(camera) { if (camera) camRef = camera; updateShot(); return shotObj; },
    async start(bag) {
      active = true; startedAt = performance.now();
      phase = "rail"; tag.close(); booth.reset(); updateShot();
      const ids = (bag || (getBag && getBag()) || []).map(String);
      const k = [...ids].sort().join(",");
      if (k === bagKey && (state === "done" || poll || state === "loading")) return;   // 同一袋：做好了就不重做，正在查就接着查
      stopPolling();
      bagKey = k; key = null; items = []; stories = []; model = null; cur = 0; railX = 0; pick = -1;
      rail.clear(); slots = [];
      if (ids.length < 1) { state = "error"; info = { error: "Your bag is empty — pick some papers at the kiosk first." }; redraw(); return; }
      state = "queued"; info = { n: ids.length }; redraw();
      try {
        const r = await fetchJSON(`${api}/start`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids }) });
        if (r.ok === false) throw new Error(r.error || "start failed");
        key = r.key;
        await apply(r);
        if (!model && state !== "loading" && state !== "error") poll = setInterval(check, 1000);
      } catch (e) { fail(e); }
    },
    stop() { active = false; stopPolling(); tag.close(); phase = "rail"; booth.reset(); },   // 离开：停止查询（下次进店接着查）
    done() { return false; },                                    // 不自动离开：看够了按 Esc
    update(dt) {
      railX += (cur * RAIL.step - railX) * Math.min(1, dt * 5);
      rail.position.x = -railX;
      railAlpha += ((phase === "fitting" ? 0 : 1) - railAlpha) * Math.min(1, dt * 4);
      slots.forEach((s, k) => s.update(dt, s.group.position.x - railX, phase === "tag" && k !== pick ? 0 : railAlpha));   // 看吊牌时只留这一件
      if (phase === "fitting") fitT += dt;
      booth.update(dt, phase === "fitting", fitT);
    },
    status() { return { state, key, info, items: items.length, cur, phase, pick, tagReady: tag.ready, tagSide: tag.side,
                        garments: slots.filter(s => s.garment).length }; },
    help() {                                                     // 几条提示用 " | " 分开（网页会把连续空格并成一个）
      if (!slots.length) return state === "error" ? "Esc: leave" : "Opening the atelier… | Esc: leave";
      if (phase === "tag") return (tag.ready ? "E: fitting room | " : "") + "← →: turn the tag | X: back";   // 短一点：吊牌下面已经有按钮，窄窗口也不折行
      if (phase === "fitting") return "Drag or ← →: turn her around | E: back to the rail | Esc: leave";
      const nav = slots.length > 1 ? `← →: ${cur + 1} of ${slots.length} | ` : "";
      return nav + "E: try this on | Esc: leave";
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

// ---------------- 一件衣服的位置：展台 + 人台 + 说明牌 ----------------
function makeSlot(it, k, n) {
  const group = new THREE.Group();
  const mats = [];                                               // 这件的所有材质（淡出时一起改透明度）
  const own = (m) => { const c = m.clone(); mats.push(c); return c; };
  const add = (geo, m, x, y, z) => {
    const mesh = new THREE.Mesh(geo, m); mesh.position.set(x, y, z);
    mesh.castShadow = mesh.receiveShadow = true; group.add(mesh); return mesh;
  };
  const cream = own(S.mat.pedestal()), trim = own(S.mat.trim()), navy = own(S.mat.ink());
  add(new THREE.BoxGeometry(PLINTH.w, PLINTH.h - 0.04, PLINTH.d), cream, 0, (PLINTH.h - 0.04) / 2, 0);
  add(new THREE.BoxGeometry(PLINTH.w + 0.06, 0.04, PLINTH.d + 0.06), trim, 0, PLINTH.h - 0.02, 0);
  // 人台：细支架 + 脖子 + 头（和 Blender 渲染图一样；衣服还没到时先空着站在那里）
  const top = PLINTH.h + GAP + GARMENT_H;
  const pole = add(new THREE.CylinderGeometry(0.012, 0.012, 1, 12), navy, 0, 0, 0);
  const neck = add(new THREE.CylinderGeometry(0.055, 0.055, 0.16, 24), cream, 0, 0, 0);
  const head = add(new THREE.SphereGeometry(0.1, 32, 16), cream, 0, 0, 0);
  head.scale.set(0.85, 1.15, 0.95);
  const form = add(new THREE.CylinderGeometry(0.13, 0.17, 0.5, 24), trim, 0, 0, 0);   // 没衣服时的人台身子
  function setTop(t) {                                           // 衣服的肩膀高度 → 摆好支架、脖子、头
    pole.scale.y = t - PLINTH.h - 0.25; pole.position.y = PLINTH.h + pole.scale.y / 2;
    neck.position.y = t + 0.05; head.position.y = t + 0.2;
    form.position.y = t - 0.25;
  }
  setTop(top);

  // 说明牌：贴在展台正面
  const tag = makeCanvasCard(0.96, 0.24, 1100);
  tag.mesh.position.set(0, PLINTH.h / 2 - 0.02, PLINTH.d / 2 + 0.004);
  tag.mesh.rotation.x = -0.05;
  group.add(tag.mesh);
  mats.push(...tag.mesh.material);
  tag.draw((g, W, H) => {
    g.fillStyle = C.cream; g.fillRect(0, 0, W, H);
    g.strokeStyle = C.ink; g.lineWidth = 4; g.strokeRect(8, 8, W - 16, H - 16);
    g.fillStyle = C.ink; g.textAlign = "left";
    g.font = `46px ${S.FONT.display}`;
    g.fillText(clip(g, `${it.garment_name}, ${it.garment_date}`, W - 250), 30, 66);
    g.textAlign = "right"; g.font = `italic 28px ${S.FONT.text}`; g.fillStyle = C.faint;
    g.fillText(`No. ${k + 1} of ${n}`, W - 30, 62);
    g.textAlign = "left"; g.fillStyle = C.ink; g.font = `italic 30px ${S.FONT.text}`;
    g.fillText(clip(g, `“${it.title}”`, W - 60), 30, 128);
    g.font = `28px ${S.FONT.text}`;
    const line = `hedging ${Math.round(it.hedge_rank * 100)}% of stories  →  fullness ${it.bulge.toFixed(2)} (hem ÷ height)`;
    g.fillText(clip(g, line, W - 200), 30, 200);
    (it.colors || []).slice(0, 2).forEach((c, i) => {             // 两种颜色：布料、印花
      g.fillStyle = c; g.fillRect(W - 150 + i * 62, 168, 48, 40);
      g.strokeStyle = C.ink; g.lineWidth = 2; g.strokeRect(W - 150 + i * 62, 168, 48, 40);
    });
  });

  let garment = null, dropT = -1, alpha = 1, fade = 1;
  return {
    group, tag, item: it, armMap: null,
    get garment() { return garment; },
    setGarment(g, height) {
      garment = g;
      g.userData.height = height;
      for (const m of g.children) for (const x of [].concat(m.material)) mats.push(x);
      g.position.y = PLINTH.h + GAP;
      group.add(g);
      setTop(PLINTH.h + GAP + height);
      form.visible = false;
      dropT = 0;
      setAlpha(alpha, true);
    },
    get height() { return garment ? garment.userData.height : GARMENT_H; },
    update(dt, x, railAlpha = 1) {
      // 移到两边慢慢淡出；进试衣间时整排一起淡出
      const ax = Math.abs(x), [f0, f1] = RAIL.fade;
      const want = railAlpha * (ax <= f0 ? 1 : Math.max(0, 1 - (ax - f0) / (f1 - f0)));
      // 淡入淡出的进度 fade 单独记着、每帧都走（不能拿已经设到材质上的 alpha 来算：120 帧 / 秒时每帧变化小于 0.003，
      // 被 setAlpha 挡住就永远卡在 5% 左右，试衣间里留个虚影）；很近了就直接到位
      fade += (want - fade) * Math.min(1, dt * 6);
      if (Math.abs(want - fade) < 0.01) fade = want;
      setAlpha(fade);
      if (dropT >= 0 && garment) {                               // 做好了：从上面轻轻落到人台上
        dropT = Math.min(1, dropT + dt / 0.9);
        garment.position.y = PLINTH.h + GAP + Math.pow(1 - dropT, 3) * 0.6;
        if (dropT >= 1) dropT = -1;
      }
    },
  };
  function setAlpha(a, force = false) {
    if (!force && Math.abs(a - alpha) < 0.003 && a !== 0 && a !== 1) return;   // 到 0 / 1 时一定设上
    if (a === alpha && !force) return;
    alpha = a;
    group.visible = a > 0.01;
    for (const m of mats) {
      m.transparent = a < 0.999; m.opacity = a; m.depthWrite = a > 0.5;
      m.needsUpdate = true;
    }
  }
}

// ---------------- 店内：墙、地面、灯 ----------------
function addMesh(g, geo, m, x, y, z, { shadow = true } = {}) {
  const mesh = new THREE.Mesh(geo, m); mesh.position.set(x, y, z);
  mesh.castShadow = shadow; mesh.receiveShadow = true; g.add(mesh); return mesh;
}

function buildRoom(g) {
  const wall = S.mat.wall(S.SHOP.boutique), trim = S.mat.trim();
  const add = (...a) => addMesh(g, ...a);
  const { w, d, h, z0 } = ROOM, zc = z0 - d / 2, zb = z0 - d;

  // 地面：奶白 + 粉色人字纹木地板的感觉（canvas 画的斜条）
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(w, d), new THREE.MeshStandardMaterial({ map: herringbone(w, d), roughness: 0.9 }));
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
  // 后墙：一条贯穿的奶白展台轨道（人台站在上面的小展台沿着它平移）
  add(new THREE.BoxGeometry(w - 0.2, 0.1, PLINTH.d + 0.5), trim, 0, 0.05, RAIL.z);
  // 后墙左右对称：两面拱顶镜子（奶白框）+ 两盏壁灯
  for (const sx of [-1, 1]) {
    const x = sx * 2.35;
    const arch = new THREE.Shape();
    arch.moveTo(-0.42, 0); arch.lineTo(0.42, 0); arch.lineTo(0.42, 1.3);
    arch.absarc(0, 1.3, 0.42, 0, Math.PI, false); arch.lineTo(-0.42, 0);
    const frame = new THREE.Mesh(new THREE.ExtrudeGeometry(arch, { depth: 0.05, bevelEnabled: false }), trim);
    frame.position.set(x, 1.0, zb + 0.01); frame.castShadow = frame.receiveShadow = true; g.add(frame);
    const glassShape = new THREE.Shape();
    glassShape.moveTo(-0.34, 0.08); glassShape.lineTo(0.34, 0.08); glassShape.lineTo(0.34, 1.3);
    glassShape.absarc(0, 1.3, 0.34, 0, Math.PI, false); glassShape.lineTo(-0.34, 0.08);
    const mirror = new THREE.Mesh(new THREE.ShapeGeometry(glassShape, 24),
      new THREE.MeshStandardMaterial({ color: 0xD9CFC9, roughness: 0.2, metalness: 0.35 }));
    mirror.position.set(x, 1.0, zb + 0.065); g.add(mirror);
    add(new THREE.SphereGeometry(0.1, 24, 16), new THREE.MeshStandardMaterial({ color: S.PALETTE.cream, emissive: S.PALETTE.cream, emissiveIntensity: 0.35, roughness: 0.6 }), sx * 1.45, 2.3, zb + 0.16, { shadow: false });
    add(new THREE.CylinderGeometry(0.02, 0.02, 0.14, 8), S.mat.brass(), sx * 1.45, 2.3, zb + 0.07).rotation.x = Math.PI / 2;
  }
  // 店内的柔光：天花板正中一盏不投影子的点光 + 一盏照展台的柔和聚光
  const room = new THREE.PointLight(0xFFF1E0, 6, 9, 1.5); room.position.set(0, h - 0.4, zc); g.add(room);
  const spot = new THREE.SpotLight(0xFFF4EA, 10, 9, THREE.MathUtils.degToRad(42), 0.8, 1.5);
  spot.position.set(0, h - 0.2, RAIL.z + 2.4); spot.target.position.set(0, 1.0, RAIL.z);
  g.add(spot, spot.target);
}

function herringbone(w, d) {
  const px = 128, W = Math.round(w * px), H = Math.round(d * px);
  const cv = document.createElement("canvas"); cv.width = W; cv.height = H;
  const g = cv.getContext("2d");
  g.fillStyle = C.cream; g.fillRect(0, 0, W, H);
  const L = 0.45 * px, T = 0.11 * px;                           // 一块板 45 × 11 cm
  g.strokeStyle = "rgba(46,58,89,0.10)"; g.lineWidth = 2;
  for (let y = -L; y < H + L; y += T * 2) {
    for (let x = -L; x < W + L; x += L) {
      for (const [dx, a] of [[0, 1], [L / 2, -1]]) {
        g.save(); g.translate(x + dx, y); g.rotate(a * Math.PI / 4);
        g.fillStyle = (Math.round(x / L + y / T) & 1) ? "rgba(232,165,165,0.16)" : "rgba(232,165,165,0.06)";
        g.fillRect(0, 0, L, T); g.strokeRect(0, 0, L, T);
        g.restore();
      }
    }
  }
  const t = new THREE.CanvasTexture(cv);
  t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  return t;
}

// 后墙上的进度牌："Headline Couture · atelier" + 状态 + 进度条
function makeBoard() {
  const card = makeCanvasCard(1.7, 0.42, 600);
  return {
    mesh: card.mesh,
    draw(state, info, n) {
      card.draw((g, W, H) => {
        g.fillStyle = C.cream; g.fillRect(0, 0, W, H);
        g.strokeStyle = C.ink; g.lineWidth = 6; g.strokeRect(10, 10, W - 20, H - 20);
        g.lineWidth = 2; g.strokeRect(20, 20, W - 40, H - 40);
        g.fillStyle = C.ink; g.textAlign = "center";
        g.font = `66px ${S.FONT.display}`; g.fillText("Headline Couture", W / 2, 92);
        g.font = `italic 30px ${S.FONT.text}`;
        let line = "Today's news, cut from the Met's costume archive";
        if (state === "queued") line = info.position ? `Waiting for the tailor · number ${info.position} in line` : "Waiting for the tailor…";
        else if (state === "running") line = `Sewing your ${n || ""} garments · ${Math.round((info.progress || 0) * 100)}%`;   // Blender 写的步骤名是中文，店里只显示百分比
        else if (state === "loading") line = "Dressing the mannequins…";
        else if (state === "done") line = `Your collection · ${n} garments`;
        else if (state === "error") line = clip(g, `Atelier trouble: ${info.error || ""}`, W - 80);
        g.fillText(line, W / 2, 150);
        if (state === "queued" || state === "running" || state === "loading") {
          const p = state === "loading" ? 1 : state === "running" ? Math.max(0.05, Math.min(1, info.progress || 0)) : 0.02;
          const bx = 160, bw = W - 320, by = 186;
          g.strokeStyle = C.ink; g.lineWidth = 3; g.strokeRect(bx, by, bw, 26);
          g.fillStyle = C.pink; g.fillRect(bx + 4, by + 4, (bw - 8) * p, 18);
        }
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
  const edge = S.mat.ink().clone();
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, 0.006), [edge, edge, edge, edge, new THREE.MeshStandardMaterial({ map: tex, roughness: 0.85 }), edge]);
  mesh.castShadow = true;
  return { mesh, draw(fn) { fn(g, W, H); tex.needsUpdate = true; } };
}

function clip(g, text, maxW) {
  text = String(text || "");
  if (g.measureText(text).width <= maxW) return text;
  while (text.length > 3 && g.measureText(text + "…").width > maxW) text = text.slice(0, -1);
  return text + "…";
}

// ---------------- 试衣间：小圆台 + 铜杆 + 两幅粉色帘子 + 穿上衣服的报童女孩 ----------------
// 原点 = 小圆台中心的地面。平时看不见；进试衣间时淡入、帘子往两边拉开。
function makeBooth() {
  const group = new THREE.Group();
  group.name = "FittingRoom";
  group.visible = false;
  const mats = [];
  const own = (m) => { const c = m.clone(); mats.push(c); return c; };
  const podium = S.makePedestal({ radius: 0.5, height: FIT.podium });
  podium.traverse(o => { if (o.isMesh) o.material = own(o.material); });
  group.add(podium);
  // 铜杆：两根立柱 + 横杆，帘子挂在上面
  const brass = own(S.mat.brass()), W = 1.9, Hr = 2.55;
  for (const sx of [-1, 1]) {
    const post = new THREE.Mesh(new THREE.CylinderGeometry(0.022, 0.022, Hr, 12), brass);
    post.position.set(sx * W / 2, Hr / 2, -0.15); post.castShadow = true; group.add(post);
    const knob = new THREE.Mesh(new THREE.SphereGeometry(0.04, 16, 10), brass);
    knob.position.set(sx * W / 2, Hr + 0.03, -0.15); group.add(knob);
  }
  const bar = new THREE.Mesh(new THREE.CylinderGeometry(0.018, 0.018, W, 12), brass);
  bar.rotation.z = Math.PI / 2; bar.position.set(0, Hr, -0.15); group.add(bar);
  // 帘子：竖褶（一排起伏的薄片），每幅盖住一半；拉开时往两边收窄
  const curtainMat = own(S.mat.wall(S.SHOP.boutique));
  curtainMat.side = THREE.DoubleSide;
  const curtains = [-1, 1].map(sx => {
    const geo = new THREE.PlaneGeometry(W / 2, Hr - 0.08, 36, 1);
    const pos = geo.attributes.position;
    for (let i = 0; i < pos.count; i++) pos.setZ(i, Math.sin((pos.getX(i) / (W / 2)) * Math.PI * 9) * 0.035);
    geo.translate(-sx * W / 4, 0, 0);                         // 每幅的固定边在外侧立柱上
    geo.computeVertexNormals();
    const m = new THREE.Mesh(geo, curtainMat);
    m.position.set(sx * W / 2, (Hr - 0.08) / 2 + 0.02, 0.05);
    m.castShadow = true;
    group.add(m);
    return m;
  });
  // 后面一块奶白衬板，让小人和衣服从粉墙上"跳"出来
  const back = new THREE.Mesh(new THREE.BoxGeometry(W, Hr - 0.05, 0.04), own(S.mat.trim()));
  back.position.set(0, (Hr - 0.05) / 2, -0.3); back.receiveShadow = true; group.add(back);

  let doll = null, worn = null, alpha = 0, spin = 0, spun = false;   // spin：用户把她转到的角度
  function setAlpha(a) {
    alpha = a;
    group.visible = a > 0.01;
    for (const m of mats) { m.transparent = a < 0.999; m.opacity = a; m.depthWrite = a > 0.5; }
    if (doll) doll.group.traverse(o => { if (o.isMesh) for (const m of [].concat(o.material)) { m.transparent = a < 0.999 || m.userData.wasTransparent; m.opacity = (m.userData.baseOpacity ?? 1) * a; } });
  }
  return {
    group,
    // 给小人穿上第 k 件：藏起她"画"上去的外套、裤子、报童包，衣服按肩高等比缩小套上去，代替身体
    dress(slot) {
      if (!doll) {
        doll = new Player();
        undress(doll);
        doll.group.position.y = FIT.podium;
        doll.group.traverse(o => {                               // 材质各自一份（淡入淡出时不影响街上的小人）
          if (!o.isMesh) return;
          o.material = [].concat(o.material).map(m => { const c = m.clone(); c.userData.baseOpacity = m.opacity; c.userData.wasTransparent = m.transparent; return c; });
          if (o.material.length === 1) o.material = o.material[0];
        });
        group.add(doll.group);
      }
      spin = 0; spun = false;                                    // 换一件：先回到正面
      if (worn) { doll.body.remove(worn); worn = null; }
      if (!slot || !slot.garment) return;
      worn = slot.garment.clone();
      const fabric = new THREE.Color((slot.item.colors || ["#2E3A59"])[0]);
      worn.traverse(o => {
        if (!o.isMesh) return;
        o.material = [].concat(o.material).map(m => {
          const c = m.clone(); c.transparent = false; c.opacity = 1; c.depthWrite = true;
          if (slot.armMap) armsToFabric(c, slot.armMap, fabric);
          return c;
        });
        if (o.material.length === 1) o.material = o.material[0];
      });
      // 领口对准下巴（FIT.shoulder），下摆线对准鞋面下一点（FIT.hem）：等比缩放，裙子盖住鞋、不留空档
      const hem = slot.garment.userData.hem || 0;
      const s = (FIT.shoulder - FIT.hem) / (slot.height - hem);
      worn.scale.setScalar(s);
      worn.position.set(0, FIT.hem - hem * s, 0);
      doll.body.add(worn);
      setAlpha(alpha);
    },
    reset() { setAlpha(0); for (const c of curtains) c.scale.x = 1; spin = 0; spun = false; },
    turn(da) { spin += da; spun = true; },                       // 用户拖动 / 按 ← → 转她：之后不再自己左右摆
    update(dt, on, t) {
      const a = alpha + ((on ? 1 : 0) - alpha) * Math.min(1, dt * 4);
      if (Math.abs(a - alpha) > 0.002 || (on && alpha < 1) || (!on && alpha > 0)) setAlpha(a < 0.005 ? 0 : a > 0.995 ? 1 : a);
      // 帘子：淡入后 0.5 秒开始往两边拉开，1.2 秒拉到只剩 18%
      const open = on ? Math.min(1, Math.max(0, (t - 0.5) / 1.2)) : 0;
      const e = open * open * (3 - 2 * open);
      for (const c of curtains) c.scale.x = 1 - 0.82 * e;
      // 小人：没人动她时轻轻左右摆（±10°）；用户拖过以后停在拖到的角度（缓动过去，不是一下跳过去）
      if (doll) {
        const want = !on ? 0 : spun ? spin : Math.sin(t * 0.7) * 0.17 * e;
        doll.group.rotation.y += (want - doll.group.rotation.y) * (spun ? Math.min(1, dt * 12) : 1);
      }
    },
  };
}

// 藏起小人身上"画"出来的衣服（外套、裤子、下摆边、领子、铜扣、报童包和带子），只留头、头发、蝴蝶结、鞋
// 衣服照片里的人台手臂（贴图上是奶白 × 明暗）→ 布料色 × 同样的明暗：报童自己没有手，
// 穿上后不该露出一双白色的人台手，看起来像衣服的袖子。只改试衣间这一份材质，展台上的人台照旧是奶白手臂
const CREAM_LUM = (() => { const c = new THREE.Color("#F4EBDD"); return 0.299 * c.r + 0.587 * c.g + 0.114 * c.b; })();
function armsToFabric(mat, armMap, fabric) {
  mat.onBeforeCompile = sh => {
    sh.uniforms.armMap = { value: armMap };
    sh.uniforms.armFabric = { value: fabric };
    sh.fragmentShader = sh.fragmentShader
      .replace("#include <common>", "#include <common>\nuniform sampler2D armMap;\nuniform vec3 armFabric;")
      .replace("#include <map_fragment>", `#include <map_fragment>
        float armM = texture2D(armMap, vMapUv).r;
        float armShade = dot(diffuseColor.rgb, vec3(0.299, 0.587, 0.114)) / ${CREAM_LUM.toFixed(4)};
        diffuseColor.rgb = mix(diffuseColor.rgb, armFabric * armShade, armM);`);
  };
  mat.customProgramCacheKey = () => "armsToFabric";
}

function undress(p) {
  for (const o of p.body.children) {
    const t = o.geometry && o.geometry.type;
    const y = o.position.y;
    if (o.isMesh && (t === "LatheGeometry" || t === "LatheBufferGeometry") && y < 1.0) o.visible = false;   // 裤子、外套
    else if (o.isMesh && (t === "TorusGeometry" || t === "TubeGeometry")) o.visible = false;              // 下摆边、领子、包带
    else if (o.isMesh && t === "SphereGeometry" && o.geometry.parameters.radius < 0.03 && y > 0.5 && y < 1.1) o.visible = false;  // 铜扣
    else if (o.isGroup && y > 0.4 && y < 0.8 && o.children.some(c => c.geometry && c.geometry.type === "BoxGeometry")) o.visible = false;  // 报童包
  }
}
