// 新闻小镇 · 建筑
//   makeFacade  左右对称的粉彩店面（底座、壁柱、两扇拱窗、正中门、两侧橱窗、条纹遮篷、招牌、山花）
//               plain: true   → 配楼：没有招牌和遮篷，门换成窗（用来把街道两边补满）
//               vitrine: {…}  → 电器行：底层正中是一个凹进去的大橱窗（不进店，电视放在里面）
//               shopfront: {display, label} → 能进的店（试行）：两侧是凹进去、看得到陈列的橱窗，店名是一楼门上方的立体字，
//                              二楼不再挂招牌（见 shopfront.js）
//   makeTheatre 尽头的剧院：更高更宽，四根柱子的门廊、台阶、三角山花、招牌
//   makeKiosk   入口左边的报刊亭：小亭子、柜台、四角尖顶、条纹遮篷、报纸
//   makeArch    街口的牌坊
// 所有建筑的局部坐标：正面朝 +z，原点在正面底边正中。door = 门口中心（局部坐标）。

import * as THREE from "three";
import * as S from "../lib/town_style.js";
import { RD, makeShopWindow, DISPLAYS } from "./shopfront.js";

function adder(g) {
  return (geo, m, x, y, z, { shadow = true } = {}) => {
    const mesh = new THREE.Mesh(geo, m);
    mesh.position.set(x, y, z);
    mesh.castShadow = shadow; mesh.receiveShadow = true;
    g.add(mesh); return mesh;
  };
}

// ---------------- 店面 ----------------
export function makeFacade({ name = "", sub = "", color, width = 7, height = 7.5, depth = 6,
                             plain = false, pediment = !plain, vitrine = null, shopfront = null } = {}) {
  const g = new THREE.Group();
  g.name = `facade:${name || "plain"}`;
  const wall = S.mat.wall(color), trim = S.mat.trim();
  const add = adder(g);
  const front = shopfront && !plain && !vitrine;
  const lowSign = (front || vitrine) && !plain;           // 店名放在一楼门 / 橱窗上方（店面版、电器行）
  const floorY = height * (lowSign ? 0.56 : 0.52);        // 这时一楼高一点：遮篷上面要放一行立体字店名
  // 店面版的两扇橱窗（洞口）：中心 x、下沿、宽、高
  const SW = { x: width * 0.3, y0: 0.75, w: width * 0.26, h: 1.9 };

  if (front) {
    // 墙身往后退 RD，前面 RD 厚的一层墙在两扇橱窗处开洞（下、上、左中右五块围出洞口）。
    // 墙身的正面不画：店内机位就在前面这层墙里（z ≈ -0.26），画了会正好挡在镜头前；从街上看它被前面那层墙和橱窗后墙盖住
    const noFace = new THREE.MeshBasicMaterial({ visible: false });
    add(new THREE.BoxGeometry(width, height, depth - RD), [wall, wall, wall, wall, noFace, wall], 0, height / 2, -RD - (depth - RD) / 2);
    const top = SW.y0 + SW.h;
    add(new THREE.BoxGeometry(width, SW.y0, RD), wall, 0, SW.y0 / 2, -RD / 2);
    add(new THREE.BoxGeometry(width, height - top, RD), wall, 0, top + (height - top) / 2, -RD / 2);
    const xs = [-width / 2, -SW.x - SW.w / 2, -SW.x + SW.w / 2, SW.x - SW.w / 2, SW.x + SW.w / 2, width / 2];
    for (let i = 0; i < 6; i += 2) {
      const a = xs[i], b = xs[i + 1];
      add(new THREE.BoxGeometry(b - a, SW.h, RD), wall, (a + b) / 2, SW.y0 + SW.h / 2, -RD / 2);
    }
  } else if (vitrine) {
    // 底层正中挖一个大橱窗：墙身往后退 rd，前面用四块墙围出洞口
    const { width: ow, height: oh, bottom: ob, depth: rd = 1.15, lining = S.PALETTE.cream } = vitrine;
    add(new THREE.BoxGeometry(width, height, depth - rd), wall, 0, height / 2, -rd - (depth - rd) / 2);
    const side = (width - ow) / 2;
    add(new THREE.BoxGeometry(side, height, rd), wall, -(ow / 2 + side / 2), height / 2, -rd / 2);
    add(new THREE.BoxGeometry(side, height, rd), wall, (ow / 2 + side / 2), height / 2, -rd / 2);
    add(new THREE.BoxGeometry(ow, ob, rd), wall, 0, ob / 2, -rd / 2);
    add(new THREE.BoxGeometry(ow, height - ob - oh, rd), wall, 0, ob + oh + (height - ob - oh) / 2, -rd / 2);
    // 橱窗里面：奶白衬里（地台、后墙、两侧）
    const lin = S.mat.wall(lining);
    add(new THREE.BoxGeometry(ow, 0.04, rd), lin, 0, ob + 0.02, -rd / 2);
    add(new THREE.BoxGeometry(ow, oh, 0.04), lin, 0, ob + oh / 2, -rd + 0.02);
    for (const sx of [-1, 1]) add(new THREE.BoxGeometry(0.04, oh, rd), lin, sx * (ow / 2 - 0.02), ob + oh / 2, -rd / 2);
    // 窗框和一层很淡的玻璃
    const fr = 0.12;
    add(new THREE.BoxGeometry(ow + 2 * fr, fr, 0.1), trim, 0, ob - fr / 2, 0.03);
    add(new THREE.BoxGeometry(ow + 2 * fr, fr, 0.1), trim, 0, ob + oh + fr / 2, 0.03);
    for (const sx of [-1, 1]) add(new THREE.BoxGeometry(fr, oh, 0.1), trim, sx * (ow / 2 + fr / 2), ob + oh / 2, 0.03);
    const glass = new THREE.Mesh(new THREE.PlaneGeometry(ow, oh),
      new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.1, transparent: true, opacity: 0.08, depthWrite: false }));
    glass.position.set(0, ob + oh / 2, 0.02);
    g.add(glass);
  } else {
    add(new THREE.BoxGeometry(width, height, depth), wall, 0, height / 2, -depth / 2);
  }

  // 底座、层间线脚、檐口、壁柱
  add(new THREE.BoxGeometry(width + 0.12, 0.45, 0.2), trim, 0, 0.225, 0.02);
  add(new THREE.BoxGeometry(width + 0.1, 0.16, 0.18), trim, 0, floorY, 0.05);
  add(new THREE.BoxGeometry(width + 0.2, 0.22, 0.3), trim, 0, height - 0.11, 0.08);
  add(new THREE.BoxGeometry(width + 0.4, 0.14, 0.42), trim, 0, height + 0.07, 0.12);
  if (pediment) {
    const ped = new THREE.Shape();
    ped.moveTo(-width * 0.22, 0); ped.lineTo(width * 0.22, 0); ped.lineTo(0, 0.9); ped.lineTo(-width * 0.22, 0);
    add(new THREE.ExtrudeGeometry(ped, { depth: 0.25, bevelEnabled: false }), trim, 0, height + 0.14, -0.05);
  }
  for (const sx of [-1, 1]) add(new THREE.BoxGeometry(0.32, height - 0.4, 0.14), trim, sx * (width / 2 - 0.16), (height - 0.4) / 2 + 0.2, 0.06);

  // 楼上两扇拱窗
  const winW = 1.1, winH = 1.7, winY = floorY + 0.35 + winH / 2;
  for (const sx of [-1, 1]) archWindow(g, sx * width * 0.24, winY, winW, winH, trim);

  if (front) {
    // 楼下：正中一扇门 + 两侧凹进去的橱窗（看得到里面的陈列）
    const doorW = 1.3, doorH = 2.5;
    archWindow(g, 0, doorH / 2 + 0.45, doorW, doorH, trim, { door: true });
    add(new THREE.SphereGeometry(0.05, 16, 12), S.mat.brass(), 0.38, 1.5, 0.12);
    const display = typeof shopfront.display === "function" ? shopfront.display : DISPLAYS[shopfront.display];
    for (const sx of [-1, 1]) g.add(makeShopWindow({ x: sx * SW.x, y0: SW.y0, w: SW.w, h: SW.h, color,
                                                      label: shopfront.label ?? sub, display }));
  } else if (!vitrine) {
    // 楼下：正中一扇门（配楼换成窗），两侧橱窗
    const doorW = 1.3, doorH = 2.5;
    archWindow(g, 0, doorH / 2 + 0.45, doorW, doorH, trim, { door: !plain });
    for (const sx of [-1, 1]) {
      const x = sx * width * 0.3, sw = width * 0.26, sh = 1.9;
      add(new THREE.BoxGeometry(sw + 0.24, sh + 0.24, 0.06), trim, x, 0.45 + 0.3 + sh / 2, 0.03);
      add(new THREE.BoxGeometry(sw, sh, 0.05), S.mat.glass(), x, 0.45 + 0.3 + sh / 2, 0.065, { shadow: false });
    }
    if (!plain) add(new THREE.SphereGeometry(0.05, 16, 12), S.mat.brass(), 0.38, 1.5, 0.12);
  }

  let sign = null;
  if (lowSign) {
    // 遮篷压低一点、短一点；店名做成立体字，钉在遮篷上方、一楼顶上那段墙上（正对门，街上抬头就看得到）
    const aw = S.makeAwning(width - 0.6, { color, depth: 1.0, slope: 0.42, drop: 0.3 });
    aw.position.set(0, 3.42, 0.05);
    g.add(aw);
    sign = S.makeText3D(name, { size: 0.34, depth: 0.07, maxWidth: width - 1.3 });
    sign.position.set(0, 3.6, 0.0);
    g.add(sign);
  } else if (!plain) {
    const aw = S.makeAwning(width - 0.6, { color });
    aw.position.set(0, floorY - 0.25, 0.05);
    g.add(aw);
    sign = S.makeSign3D(name, { width: width * 0.62, height: 0.85, sub, color: S.PALETTE.cream });
    sign.position.set(0, height - 0.75, 0.16);
    g.add(sign);
  } else {
    // 配楼：窗台花箱，让立面不至于太空
    for (const sx of [-1, 1]) {
      add(new THREE.BoxGeometry(1.2, 0.22, 0.3), S.mat.wall(S.SHOP.kiosk), sx * width * 0.24, floorY + 0.42, 0.2);
    }
  }
  return { group: g, door: new THREE.Vector3(0, 0, 1.2), width, height, depth, sign };
}

// 拱窗 / 拱门：奶白框 + 深色玻璃（门是深藏青）
function archWindow(g, x, y, w, h, trim, { door = false } = {}) {
  const r = w / 2;
  const frame = new THREE.Mesh(new THREE.ExtrudeGeometry(archShape(w + 0.24, h + 0.12), { depth: 0.08, bevelEnabled: false }), trim);
  frame.position.set(x, y - (h + 0.12) / 2, 0);
  frame.castShadow = true;
  g.add(frame);
  const pane = new THREE.Mesh(new THREE.ExtrudeGeometry(archShape(w, h), { depth: 0.06, bevelEnabled: false }),
    door ? S.mat.ink() : S.mat.glass());
  pane.position.set(x, y - h / 2, 0.06);
  g.add(pane);
  const bar = (bw, bh, bx, by) => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(bw, bh, 0.04), trim);
    m.position.set(x + bx, by, 0.13); g.add(m);
  };
  bar(0.05, h - r * 0.2, 0, y - r * 0.1);
  if (!door) bar(w, 0.05, 0, y - h * 0.12);
}

function archShape(w, h) {
  const r = w / 2, s = new THREE.Shape();
  s.moveTo(-r, 0); s.lineTo(r, 0); s.lineTo(r, h - r);
  s.absarc(0, h - r, r, 0, Math.PI, false);
  s.lineTo(-r, 0);
  return s;
}

// ---------------- 剧院 ----------------
export function makeTheatre({ name = "News Ball", sub = "the theatre", color = S.SHOP.theatre,
                              width = 15, height = 11, depth = 9 } = {}) {
  const g = new THREE.Group();
  g.name = "theatre";
  const add = adder(g);
  const wall = S.mat.wall(color), trim = S.mat.trim();
  const porch = 2.4;                                         // 门廊进深：柱子在前，墙在后
  add(new THREE.BoxGeometry(width, height, depth), wall, 0, height / 2, -porch - depth / 2);
  // 台阶（三级）
  for (let i = 0; i < 3; i++) add(new THREE.BoxGeometry(width * 0.72 - i * 0.5, 0.18, porch + 1.2 - i * 0.45), trim,
    0, 0.09 + i * 0.18, -porch / 2 + 0.6 - i * 0.22);
  const top = 0.54;
  // 四根柱子 + 柱头柱础
  const colH = height * 0.62;
  for (const x of [-4.2, -1.4, 1.4, 4.2]) {
    add(new THREE.CylinderGeometry(0.32, 0.36, colH, 28), trim, x, top + colH / 2, 0);
    add(new THREE.BoxGeometry(0.95, 0.22, 0.95), trim, x, top + 0.11, 0);
    add(new THREE.BoxGeometry(0.95, 0.24, 0.95), trim, x, top + colH - 0.12, 0);
  }
  // 门廊顶（横梁）+ 三角山花
  const beamY = top + colH;
  add(new THREE.BoxGeometry(width * 0.72, 0.7, porch + 0.6), trim, 0, beamY + 0.35, -porch / 2 + 0.3);
  const ped = new THREE.Shape();
  const pw = width * 0.38;
  ped.moveTo(-pw, 0); ped.lineTo(pw, 0); ped.lineTo(0, 2.1); ped.lineTo(-pw, 0);
  add(new THREE.ExtrudeGeometry(ped, { depth: porch + 0.6, bevelEnabled: false }), wall, 0, beamY + 0.7, -porch - 0.3 + 0.0);
  const pedEdge = new THREE.Shape();
  pedEdge.moveTo(-pw - 0.25, 0); pedEdge.lineTo(pw + 0.25, 0); pedEdge.lineTo(0, 2.35); pedEdge.lineTo(-pw - 0.25, 0);
  const inner = new THREE.Path();
  inner.moveTo(-pw + 0.3, 0.18); inner.lineTo(0, 1.85); inner.lineTo(pw - 0.3, 0.18); inner.lineTo(-pw + 0.3, 0.18);
  pedEdge.holes.push(inner);
  add(new THREE.ExtrudeGeometry(pedEdge, { depth: 0.2, bevelEnabled: false }), trim, 0, beamY + 0.7, 0.32);
  // 正面墙上：三扇拱门（中间最大）
  for (const [x, w, h] of [[0, 1.8, 3.4], [-2.8, 1.2, 2.6], [2.8, 1.2, 2.6]]) {
    const d = new THREE.Group(); d.position.set(0, 0, -porch + 0.01); g.add(d);
    archWindow(d, x, top + h / 2, w, h, trim, { door: true });
  }
  // 两侧墙上的海报框（奶白框 + 店色）
  for (const sx of [-1, 1]) {
    add(new THREE.BoxGeometry(1.5, 2.2, 0.08), trim, sx * (width / 2 - 1.3), 2.2, 0.03 - porch);
    add(new THREE.BoxGeometry(1.25, 1.95, 0.05), S.mat.wall(S.PALETTE.cream), sx * (width / 2 - 1.3), 2.2, 0.08 - porch);
  }
  // 店名：大号立体字立在山花（酒红三角墙）正中、横梁上面，奶白字面 + 金色侧边，从街口就看得清；
  // 横梁正面只留一行小字 THE THEATRE
  const sign = new THREE.Group();
  sign.position.set(0, beamY, 0.6);
  const big = S.makeText3D(name, { size: 0.62, depth: 0.16, face: S.PALETTE.cream, side: 0xC9A45C, maxWidth: pw * 1.15 });
  big.position.set(0, 0.86, -0.04); sign.add(big);
  if (sub) {
    const small = S.makeText3D(sub.toUpperCase(), { size: 0.2, depth: 0.05, face: S.PALETTE.ink, bevel: false, letterSpacing: 0.25 });
    small.position.y = 0.25; sign.add(small);
  }
  g.add(sign);
  // 檐口
  add(new THREE.BoxGeometry(width + 0.4, 0.3, 0.5), trim, 0, height - 0.15, -porch + 0.1);
  return { group: g, door: new THREE.Vector3(0, 0, 1.6), width, height, depth: depth + porch };
}

// ---------------- 报刊亭 ----------------
export function makeKiosk({ name = "Today's Papers", sub = "news kiosk", color = S.SHOP.kiosk } = {}) {
  const g = new THREE.Group();
  g.name = "kiosk";
  const add = adder(g);
  const wall = S.mat.wall(color), trim = S.mat.trim(), ink = S.mat.ink();
  const W = 3.4, D = 2.4, H = 2.7;
  add(new THREE.BoxGeometry(W + 0.4, 0.16, D + 0.6), trim, 0, 0.08, -D / 2 + 0.1);          // 底台
  add(new THREE.BoxGeometry(W, H, 0.12), wall, 0, 0.16 + H / 2, -D + 0.06);                  // 后墙
  for (const sx of [-1, 1]) add(new THREE.BoxGeometry(0.12, H, D), wall, sx * (W / 2 - 0.06), 0.16 + H / 2, -D / 2);
  add(new THREE.BoxGeometry(W - 0.24, 0.05, D - 0.12), S.mat.wall(S.PALETTE.cream), 0, 0.18, -D / 2);   // 地板
  add(new THREE.BoxGeometry(W, 1.05, 0.5), wall, 0, 0.16 + 0.525, -0.25);                    // 柜台
  add(new THREE.BoxGeometry(W + 0.1, 0.08, 0.62), trim, 0, 1.25, -0.25);                     // 柜台面
  add(new THREE.BoxGeometry(W + 0.2, 0.2, D + 0.2), trim, 0, 0.16 + H + 0.1, -D / 2);         // 顶边
  // 四角尖顶 + 铜顶珠
  const roof = add(new THREE.ConeGeometry((Math.max(W, D) / 2 + 0.45) * Math.SQRT2, 1.5, 4), wall, 0, 0.16 + H + 0.2 + 0.75, -D / 2);
  roof.rotation.y = Math.PI / 4; roof.scale.set(1, 1, D / W + 0.08);
  add(new THREE.SphereGeometry(0.14, 16, 12), S.mat.brass(), 0, 0.16 + H + 0.2 + 1.55, -D / 2);
  // 前面的条纹遮篷和招牌
  const aw = S.makeAwning(W + 0.1, { color, depth: 0.8, drop: 0.28, slope: 0.35 });
  aw.position.set(0, 0.16 + H - 0.05, 0);
  g.add(aw);
  const sign = S.makeSign3D(name, { width: W * 0.9, height: 0.55, sub, depth: 0.06 });
  sign.position.set(0, 0.16 + H + 0.75, 0.55);           // 招牌立在尖顶前面，不被屋顶挡住
  g.add(sign);
  // 柜台上的报纸：几摞奶白的纸，上面一道深藏青的"标题"
  const paper = S.mat.wall(S.PALETTE.cream);
  for (const [x, n] of [[-1.1, 5], [-0.4, 3], [0.4, 4], [1.1, 6]]) {
    for (let i = 0; i < n; i++) {
      const p = add(new THREE.BoxGeometry(0.46, 0.018, 0.34), paper, x + (i % 2) * 0.01, 1.3 + i * 0.02, -0.25);
      p.rotation.y = (i % 3 - 1) * 0.04;
    }
    add(new THREE.BoxGeometry(0.4, 0.004, 0.05), ink, x, 1.3 + n * 0.02 - 0.005, -0.33);
  }
  // 后墙上挂着的报纸（两排，左右对称）
  for (let row = 0; row < 2; row++) for (let i = -2; i <= 2; i++) {
    const sheet = add(new THREE.BoxGeometry(0.5, 0.66, 0.02), paper, i * 0.62, 1.6 + row * 0.78, -D + 0.14);
    add(new THREE.BoxGeometry(0.4, 0.06, 0.01), ink, i * 0.62, 1.6 + row * 0.78 + 0.22, -D + 0.16);
    add(new THREE.BoxGeometry(0.4, 0.02, 0.01), ink, i * 0.62, 1.6 + row * 0.78 + 0.08, -D + 0.16);
    add(new THREE.BoxGeometry(0.4, 0.02, 0.01), ink, i * 0.62, 1.6 + row * 0.78 - 0.02, -D + 0.16);
    sheet.castShadow = false;
  }
  return { group: g, door: new THREE.Vector3(0, 0, 1.0), width: W, depth: D };
}

// ---------------- 街口牌坊 ----------------
export function makeArch({ name = "News Town", sub = "est. 2026 · all the news that's fit to translate", span = 12 } = {}) {
  const g = new THREE.Group();
  g.name = "arch";
  const add = adder(g);
  const trim = S.mat.trim(), ink = S.mat.ink();
  const H = 5.4;
  for (const sx of [-1, 1]) {
    const x = sx * span / 2;
    add(new THREE.BoxGeometry(0.9, 0.4, 0.9), trim, x, 0.2, 0);
    add(new THREE.BoxGeometry(0.62, H, 0.62), S.mat.wall(S.SHOP.plaza), x, H / 2, 0);
    add(new THREE.BoxGeometry(0.9, 0.3, 0.9), trim, x, H + 0.15, 0);
    add(new THREE.SphereGeometry(0.3, 20, 14), trim, x, H + 0.6, 0);
  }
  add(new THREE.BoxGeometry(span + 0.4, 0.22, 0.4), trim, 0, H - 0.4, 0);
  const sign = S.makeSign3D(name, { width: span * 0.62, height: 1.1, sub, depth: 0.12 });
  sign.position.set(0, H + 0.25, 0);
  g.add(sign);
  // 横梁下挂一串小三角彩旗（店色轮流）
  const cols = [S.SHOP.kiosk, S.SHOP.restaurant, S.SHOP.boutique, S.SHOP.plaza];
  const n = 15;
  for (let i = 0; i < n; i++) {
    const t = (i + 0.5) / n, x = -span / 2 + t * span;
    const sag = Math.sin(t * Math.PI) * 0.45;
    const tri = new THREE.Shape(); tri.moveTo(-0.18, 0); tri.lineTo(0.18, 0); tri.lineTo(0, -0.42); tri.lineTo(-0.18, 0);
    const f = new THREE.Mesh(new THREE.ShapeGeometry(tri), new THREE.MeshStandardMaterial({ color: cols[i % 4], roughness: 0.9, side: THREE.DoubleSide }));
    f.position.set(x, H - 0.55 - sag, 0);
    g.add(f);
  }
  return { group: g };
}
