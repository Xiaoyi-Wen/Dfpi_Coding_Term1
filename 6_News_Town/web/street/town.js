// 新闻小镇 · 整条街的布局
//
//            [ 剧 院 ]            ← 所有新闻一起上台（尽头广场，z ≈ -32）
//                │   广场（树、长椅）
//   [餐厅]  ─────┼─────  [服装店]   ← 新闻被翻译（z ≈ -12）
//                │   配楼 + 树 + 花箱
//  [报刊亭] ─────┼───── [电器行橱窗] ← 新闻进来（z ≈ 4）
//                │
//             [牌坊]  入口（z ≈ 13），小人从 z = 16 出发
//
// 街道沿 z 轴，往 -z 方向走进去；两边店面的正面在 x = ±8，人行道上每隔一段立电线杆、路灯、盆栽树。
// 返回：stations（走近按 E 的地方）、walkable(x, z)（小人能不能站在这里）、cameraFree(p)（镜头能不能放在这里）

import * as THREE from "three";
import * as S from "../lib/town_style.js";
import { makeFacade, makeTheatre, makeKiosk, makeArch } from "./buildings.js";
import { makeNewsstand } from "./newsstand_model.js";
import { makeTree, makeLamp, makePole, makeWires, makeBench, makePlanter } from "./props.js";

export const LAYOUT = {
  spawn: new THREE.Vector3(0, 0, 16),
  street: { x: 6.6, zMin: -20, zMax: 17.5 },           // 小人可走的街面
  plaza: { x: 11.8, zMin: -29.6, zMax: -20 },          // 剧院前的广场
};

// 把一个建筑放到街边：side = -1 左边（正面朝 +x）/ +1 右边（正面朝 -x）
function placeSide(obj, side, z, x = 8) {
  obj.group.position.set(side * x, 0, z);
  obj.group.rotation.y = side < 0 ? Math.PI / 2 : -Math.PI / 2;
  return obj;
}
const worldOf = (obj, local) => { obj.group.updateWorldMatrix(true, false); return local.clone().applyMatrix4(obj.group.matrixWorld); };

// news：今日报纸（news_stand.js 的 loadNews）；makeStand(model)：拿报刊亭模型做点选面板（NewsStand），返回它
// 读不到新闻时退回旧的小报刊亭，只显示一句说明
// shopModules：各店交来的站点对象（如 { restaurant }），有 group 的放进本店店面；没给的店用占位站点
export function buildTown(scene, { tv = null, news = null, makeStand = null, shopModules = {} } = {}) {
  const root = new THREE.Group();
  root.name = "town";
  scene.add(root);
  const stations = [];
  const obstacles = [];                                 // 圆形障碍：{x, z, r}
  const boxes = [];                                     // 方形障碍：{x0, x1, z0, z1}

  // ---------- 地面：街面石板 + 两边奶白路缘 + 外面一大片地 ----------
  const outer = new THREE.Mesh(new THREE.PlaneGeometry(200, 200), new THREE.MeshStandardMaterial({ color: S.PALETTE.ground, roughness: 1 }));
  outer.rotation.x = -Math.PI / 2; outer.position.y = -0.01; outer.receiveShadow = true; root.add(outer);
  const street = new THREE.Mesh(new THREE.PlaneGeometry(16, 40), S.mat.ground(4, 10));
  street.rotation.x = -Math.PI / 2; street.position.set(0, 0, -1); street.receiveShadow = true; root.add(street);
  const plaza = new THREE.Mesh(new THREE.PlaneGeometry(27, 14), S.mat.ground(7, 3.5));
  plaza.rotation.x = -Math.PI / 2; plaza.position.set(0, 0.002, -26); plaza.receiveShadow = true; root.add(plaza);
  for (const sx of [-1, 1]) {                            // 路缘：人行道和车道的分界线（只是装饰）
    const curb = new THREE.Mesh(new THREE.BoxGeometry(0.25, 0.08, 34), S.mat.trim());
    curb.position.set(sx * 5.4, 0.04, -2.5); curb.receiveShadow = true; root.add(curb);
  }

  // ---------- 入口：牌坊 ----------
  const arch = makeArch({ span: 12 });
  arch.group.position.set(0, 0, 13); root.add(arch.group);
  for (const sx of [-1, 1]) obstacles.push({ x: sx * 6, z: 13, r: 0.6 });

  // ---------- 第一对：报刊亭（左）+ 电器行橱窗（右）----------
  const kioskBack = placeSide(makeFacade({ color: S.PALETTE.cream, plain: true, height: 6.2 }), -1, 4);
  root.add(kioskBack.group);
  // 老式报刊亭：报纸按话题立在 12 格报架上（newsstand_model.js）
  const kiosk = news ? makeNewsstand({ news, sub: `news kiosk · ${news.stacks.today.length} stories today` }) : makeKiosk({});
  kiosk.group.position.set(-6.2, 0, 4); kiosk.group.rotation.y = Math.PI / 2; root.add(kiosk.group);
  boxes.push({ x0: -8, x1: -4.85, z0: 1.6, z1: 6.4 });
  const stand = news && makeStand ? makeStand(kiosk) : null;
  stations.push({
    id: "kiosk", label: "Today's Papers", prompt: "Press E · pick today's papers",
    point: () => worldOf(kiosk, new THREE.Vector3(0, 0, 2.2)).setY(0), radius: 1.8,
    // 机位由 NewsStand 算：整排报架，点一格就拉近那一格（报架在画面左边，右边留给面板）
    shot: () => stand ? stand.shot : ({ position: worldOf(kiosk, new THREE.Vector3(0, 2.2, 6.2)), lookAt: worldOf(kiosk, new THREE.Vector3(0, 1.6, 0)) }),
    ...(stand ? { start: () => stand.open(), stop: () => stand.close(), done: () => stand.finished, stayOnMove: true }
              : { message: "The news kiosk — today's papers could not be loaded." }),
  });

  const elec = placeSide(makeFacade({ name: "Radio & Television", sub: "electrical shop", color: S.SHOP.plaza,
    vitrine: { width: 2.2, height: 1.9, bottom: 0.75, depth: 1.15 } }), 1, 4);
  root.add(elec.group);
  if (tv) {
    tv.group.position.set(0, 0.77, 0);                  // 橱窗底边正中（局部坐标），正面朝外
    elec.group.add(tv.group);
    stations.push({
      id: "tv", label: "News Town Tonight", prompt: "Press E · watch tonight's news",
      point: () => tv.triggerPoint(), radius: tv.triggerRadius,
      shot: (camera) => tv.watchShot(camera),
      start: () => tv.play(), stop: () => tv.stop(), done: () => tv.state === "done",
    });
  }

  // ---------- 中间：配楼 ----------
  for (const sx of [-1, 1]) {
    root.add(placeSide(makeFacade({ color: S.PALETTE.cream, plain: true, height: 5.6, width: 7 }), sx, -4).group);
    root.add(placeSide(makeFacade({ color: S.PALETTE.cream, plain: true, height: 5.2, width: 5, pediment: false }), sx, 10).group);
    root.add(placeSide(makeFacade({ color: S.PALETTE.cream, plain: true, height: 6.4, width: 4.6, pediment: false }), sx, -17.8).group);
  }

  // ---------- 第二对：餐厅（左）+ 服装店（右）----------
  const shops = [
    { id: "restaurant", side: -1, name: "The Daily Plate", sub: "restaurant", color: S.SHOP.restaurant,
      prompt: "Press E · enter the restaurant", message: "The Daily Plate — tonight's menu is being cooked (restaurant team)." },
    { id: "boutique", side: 1, name: "Headline Couture", sub: "boutique", color: S.SHOP.boutique,
      prompt: "Press E · enter the boutique", message: "Headline Couture — the collection is on its way (boutique team)." },
  ];
  for (const s of shops) {
    // 能进的店：凹进去的橱窗（看得到陈列）+ 一楼门上方的立体字店名（shopfront.js）
    const f = placeSide(makeFacade({ name: s.name, sub: s.sub, color: s.color, shopfront: { display: s.id } }), s.side, -12);
    root.add(f.group);
    const mod = shopModules[s.id];
    if (mod) {                                           // 店交来的站点模块：原点 = 店面正面底边正中，正面朝 +z
      if (mod.group) f.group.add(mod.group);
      mod.needsBag = true;
      stations.push(mod);
      continue;
    }
    const st = {
      id: s.id, label: s.name, prompt: s.prompt, message: s.message, needsBag: true,
      start: (bag) => { st.message = `${s.message} Your bag: ${bag.length} stories.`; },   // 占位：等各店交站点模块
      point: () => worldOf(f, new THREE.Vector3(0, 0, 1.4)).setY(0), radius: 1.8,
      shot: () => ({ position: worldOf(f, new THREE.Vector3(0, 2.4, 7.5)), lookAt: worldOf(f, new THREE.Vector3(0, 2.6, 0)) }),
    };
    stations.push(st);
  }

  // ---------- 尽头：剧院 + 广场两边的配楼 ----------
  const theatre = makeTheatre({});
  theatre.group.position.set(0, 0, -31); root.add(theatre.group);
  const theatreMsg = "News Ball — tonight's dancers are rehearsing (theatre team).";
  const theatreSt = {
    id: "theatre", label: "News Ball", prompt: "Press E · enter the theatre", message: theatreMsg, needsBag: true,
    start: (bag) => { theatreSt.message = `${theatreMsg} Your bag: ${bag.length} stories.`; },   // 占位
    point: () => new THREE.Vector3(0, 0, -28.6), radius: 2.2,
    shot: () => ({ position: new THREE.Vector3(0, 3.2, -17), lookAt: new THREE.Vector3(0, 4.6, -31) }),
  };
  stations.push(theatreSt);
  boxes.push({ x0: -5.6, x1: 5.6, z0: -31.5, z1: -29.9 });     // 台阶前沿
  for (const sx of [-1, 1]) {
    const f = makeFacade({ color: S.PALETTE.cream, plain: true, height: 7, width: 9, pediment: true });
    f.group.position.set(sx * 13, 0, -25.5); f.group.rotation.y = sx < 0 ? Math.PI / 2 : -Math.PI / 2;
    root.add(f.group);
    const g2 = makeFacade({ color: S.SHOP.theatre, plain: true, height: 8.5, width: 5, pediment: false });
    g2.group.position.set(sx * 10.5, 0, -31.5);
    root.add(g2.group);
  }

  // ---------- 填空：电线杆 + 电线、路灯、盆栽树、花箱、长椅（左右对称） ----------
  const wireSides = { "-1": [], "1": [] };
  for (const sx of [-1, 1]) {
    for (const z of [9.5, 0.5, -7.5, -16.5]) {
      const p = makePole();
      p.position.set(sx * 6.35, 0, z); p.rotation.y = Math.PI / 2;
      root.add(p);
      obstacles.push({ x: sx * 6.35, z, r: 0.35 });
      p.updateWorldMatrix(true, false);
      wireSides[sx].push(p.userData.wireTops.map(t => t.clone().applyMatrix4(p.matrixWorld)));
    }
    for (const z of [-1.8, -9.2]) {
      const l = makeLamp(); l.position.set(sx * 6.1, 0, z); root.add(l);
      obstacles.push({ x: sx * 6.1, z, r: 0.3 });
    }
    // 人行道上的盆栽树
    for (const [z, shape] of [[11.6, "cone"], [-4, "double"], [-14.6, "cone"]]) {
      const t = makeTree({ shape, height: shape === "cone" ? 3.4 : 3.0 });
      t.position.set(sx * 6.2, 0, z); root.add(t);
      obstacles.push({ x: sx * 6.2, z, r: 0.55 });
    }
    // 配楼前的花箱
    const pl = makePlanter({ length: 2.6, color: sx < 0 ? S.SHOP.restaurant : S.SHOP.boutique });
    pl.position.set(sx * 7.45, 0, -4); pl.rotation.y = Math.PI / 2; root.add(pl);
    // 广场：四棵球形树 + 两张长椅 + 两盏路灯
    for (const z of [-22, -28]) {
      const t = makeTree({ shape: "ball", height: 3.6 }); t.position.set(sx * 9.6, 0, z); root.add(t);
      obstacles.push({ x: sx * 9.6, z, r: 0.6 });
    }
    const b = makeBench(); b.position.set(sx * 9.9, 0, -25); b.rotation.y = sx < 0 ? Math.PI / 2 : -Math.PI / 2; root.add(b);
    boxes.push({ x0: sx * 9.9 - 0.45, x1: sx * 9.9 + 0.45, z0: -25.95, z1: -24.05 });
    const l2 = makeLamp({ height: 4 }); l2.position.set(sx * 6.8, 0, -29); root.add(l2);
    obstacles.push({ x: sx * 6.8, z: -29, r: 0.3 });
  }
  // 电线：同一边相邻两根电线杆之间各拉两根，再在牌坊附近横跨街道拉一根
  const pairs = [];
  for (const sx of ["-1", "1"]) {
    const tops = wireSides[sx];
    for (let i = 0; i + 1 < tops.length; i++) for (let k = 0; k < 2; k++) pairs.push([tops[i][k], tops[i + 1][k]]);
  }
  pairs.push([wireSides["-1"][1][1], wireSides["1"][1][0]]);
  pairs.push([wireSides["-1"][3][1], wireSides["1"][3][0]]);
  root.add(makeWires(pairs));

  // ---------- 能不能走 / 镜头能不能放 ----------
  const { street: st, plaza: pz } = LAYOUT;
  function walkable(x, z) {
    const inStreet = Math.abs(x) <= st.x && z >= st.zMin && z <= st.zMax;
    const inPlaza = Math.abs(x) <= pz.x && z >= pz.zMin && z <= pz.zMax;
    if (!inStreet && !inPlaza) return false;
    for (const o of obstacles) if ((x - o.x) ** 2 + (z - o.z) ** 2 < (o.r + 0.32) ** 2) return false;
    for (const b of boxes) if (x > b.x0 - 0.3 && x < b.x1 + 0.3 && z > b.z0 - 0.3 && z < b.z1 + 0.3) return false;
    return true;
  }
  function cameraFree(p) {
    if (p.y > 9.5) return true;                                  // 比房子都高
    if (p.z > 13.6) return Math.abs(p.x) < 40;                   // 镇子外面（牌坊以南）
    if (p.z >= -20.5) return Math.abs(p.x) < 7.6;                // 街道两排房子之间
    if (p.z >= -30.2) return Math.abs(p.x) < 12.4;               // 广场
    return false;
  }
  return { root, stations, walkable, cameraFree, stand };
}
