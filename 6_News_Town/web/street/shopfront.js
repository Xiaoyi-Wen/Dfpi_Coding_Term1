// 新闻小镇 · 能进的店的"店面"：凹进去的橱窗（看得到里面的陈列）+ 有质感的玻璃 + 一楼的立体字店名
//
// 由 buildings.js 的 makeFacade({ shopfront: { display: "restaurant" } }) 调用，不单独用。
// 局部坐标和店面一样：正面朝 +z，原点在正面底边正中。
//
//   橱窗：墙上开洞，往里凹 RD 米；里面奶白衬里 + 店色后墙（微微自发光，像里面开着灯）+ 陈列台 + 陈列品；
//         洞口奶白窗框 + 铜色细边 + 窗台；玻璃是一层带斜向反光条纹的薄片，上面有金色手写体小字（店的类别）。
//   陈列品：DISPLAYS[名字](group, w, h) 在橱窗里摆东西（w、h = 橱窗内宽、内高，原点在陈列台面正中，朝 +z）。

import * as THREE from "three";
import * as S from "../lib/town_style.js";

export const RD = 0.6;                // 橱窗凹进去的深度（米）

// ---------- 玻璃：淡淡的青灰 + 几道斜向反光 + 金色小字 ----------
const _glassTex = new Map();
function glassTexture(label, w, h) {
  const key = `${label}|${w}|${h}`;
  if (_glassTex.has(key)) return _glassTex.get(key);
  const px = 256, W = Math.round(w * px), H = Math.round(h * px);
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  const g = c.getContext("2d");
  g.fillStyle = "rgba(214, 228, 236, 0.10)"; g.fillRect(0, 0, W, H);
  // 上面一点点亮（天空映在玻璃上）
  const top = g.createLinearGradient(0, 0, 0, H);
  top.addColorStop(0, "rgba(255,255,255,0.16)"); top.addColorStop(0.45, "rgba(255,255,255,0)"); g.fillStyle = top; g.fillRect(0, 0, W, H);
  // 斜向反光：一宽一窄两道
  g.save(); g.translate(W / 2, H / 2); g.rotate(-0.55);
  for (const [x, bw, a] of [[-W * 0.18, W * 0.16, 0.22], [W * 0.05, W * 0.05, 0.28], [W * 0.32, W * 0.03, 0.18]]) {
    const gr = g.createLinearGradient(x - bw / 2, 0, x + bw / 2, 0);
    gr.addColorStop(0, "rgba(255,255,255,0)"); gr.addColorStop(0.5, `rgba(255,255,255,${a})`); gr.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = gr; g.fillRect(x - bw / 2, -H * 2, bw, H * 4);
  }
  g.restore();
  // 金色小字（像老店玻璃上贴的金箔字），写在顶上的气窗那一格里，不挡下面的陈列
  if (label) {
    const size = H * 0.095, ty = H * 0.105;
    g.font = `italic ${size}px ${S.FONT.display}`;
    g.textAlign = "center"; g.textBaseline = "middle";
    const text = label;
    g.lineWidth = size * 0.08; g.strokeStyle = "rgba(90, 64, 20, 0.55)";
    g.strokeText(text, W / 2, ty);
    const gold = g.createLinearGradient(0, ty - size / 2, 0, ty + size / 2);
    gold.addColorStop(0, "#F1D78E"); gold.addColorStop(0.5, "#C8A04E"); gold.addColorStop(1, "#E7C877");
    g.fillStyle = gold; g.fillText(text, W / 2, ty);
    // 两边各一小段细金线
    const tw = g.measureText(text).width;
    for (const sx of [-1, 1]) g.fillRect(W / 2 + sx * (tw / 2 + size * 0.4) - (sx < 0 ? size * 1.6 : 0), ty, size * 1.6, Math.max(1, size * 0.06));
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
  _glassTex.set(key, tex);
  return tex;
}

// ---------- 一扇凹进去的橱窗 ----------
// x：橱窗中心；y0：洞口下沿；w、h：洞口宽高；color：店色；label：玻璃上的金字；display：陈列品函数
export function makeShopWindow({ x, y0, w, h, color, label = "", display = null }) {
  const g = new THREE.Group();
  g.position.set(x, 0, 0);
  const trim = S.mat.trim();
  const add = (geo, m, px, py, pz, shadow = true) => {
    const mesh = new THREE.Mesh(geo, m); mesh.position.set(px, py, pz);
    mesh.castShadow = shadow; mesh.receiveShadow = true; g.add(mesh); return mesh;
  };
  // 衬里：地台（陈列台面）、顶、两侧奶白；后墙是浅一点的店色，微微自发光（里面亮着灯）
  const back = new THREE.MeshStandardMaterial({ color: new THREE.Color(color).lerp(new THREE.Color(S.PALETTE.cream), 0.45),
    roughness: 0.9, emissive: new THREE.Color(0xFFE6B8), emissiveIntensity: 0.22 });
  const lining = new THREE.MeshStandardMaterial({ color: S.PALETTE.cream, roughness: 0.9, emissive: new THREE.Color(0xFFE6B8), emissiveIntensity: 0.12 });
  const plinthH = 0.14;
  add(new THREE.BoxGeometry(w, plinthH, RD), lining, 0, y0 + plinthH / 2, -RD / 2);            // 陈列台
  add(new THREE.BoxGeometry(w, 0.03, RD), lining, 0, y0 + h - 0.015, -RD / 2, false);           // 顶
  add(new THREE.BoxGeometry(w, h, 0.03), back, 0, y0 + h / 2, -RD + 0.015, false);              // 后墙
  for (const sx of [-1, 1]) add(new THREE.BoxGeometry(0.03, h, RD), lining, sx * (w / 2 - 0.015), y0 + h / 2, -RD / 2, false);
  // 顶上一条暖色灯带（像藏在窗楣里的灯）
  const strip = new THREE.MeshBasicMaterial({ color: 0xFFF1D6 });
  add(new THREE.BoxGeometry(w - 0.1, 0.025, 0.04), strip, 0, y0 + h - 0.045, -0.12, false);

  // 陈列品
  if (display) {
    const d = new THREE.Group();
    d.position.set(0, y0 + plinthH, -RD * 0.5);
    const k = 1.45;                                          // 陈列品放大一点，街上看得清
    d.scale.setScalar(k);
    display(d, (w - 0.12) / k, (h * 0.8 - plinthH) / k);   // 只用气窗横档以下的高度
    d.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
    g.add(d);
  }

  // 窗框：奶白厚框 + 里面一圈铜色细边 + 突出的窗台；上面一条横档分出气窗
  const fr = 0.13, fd = 0.12;
  add(new THREE.BoxGeometry(w + 2 * fr, fr, fd), trim, 0, y0 + h + fr / 2, fd / 2 - 0.02);
  for (const sx of [-1, 1]) add(new THREE.BoxGeometry(fr, h, fd), trim, sx * (w / 2 + fr / 2), y0 + h / 2, fd / 2 - 0.02);
  add(new THREE.BoxGeometry(w + 2 * fr + 0.16, 0.09, 0.26), trim, 0, y0 - 0.045, 0.1);           // 窗台
  add(new THREE.BoxGeometry(w + 2 * fr, 0.12, fd), trim, 0, y0 - 0.15, fd / 2 - 0.02);          // 窗台下的线脚
  const brass = S.mat.brass(), bd = 0.02;
  add(new THREE.BoxGeometry(w, bd, bd), brass, 0, y0 + h - bd / 2, -0.03, false);
  add(new THREE.BoxGeometry(w, bd, bd), brass, 0, y0 + bd / 2 + 0.002, -0.03, false);
  for (const sx of [-1, 1]) add(new THREE.BoxGeometry(bd, h, bd), brass, sx * (w / 2 - bd / 2), y0 + h / 2, -0.03, false);
  const transomY = y0 + h * 0.8;
  add(new THREE.BoxGeometry(w, 0.05, 0.05), trim, 0, transomY, -0.04);                          // 气窗横档（上面一格写金字）

  // 玻璃：贴着铜边往里一点
  const glass = new THREE.Mesh(new THREE.PlaneGeometry(w, h),
    new THREE.MeshStandardMaterial({ map: glassTexture(label, w, h), transparent: true, roughness: 0.05, metalness: 0,
                                     depthWrite: false }));
  glass.position.set(0, y0 + h / 2, -0.045);
  glass.renderOrder = 2;
  g.add(glass);
  return g;
}

// ---------- 陈列品（按店） ----------
const M = (color, rough = 0.7, extra = {}) => new THREE.MeshStandardMaterial({ color, roughness: rough, ...extra });

// 餐厅：正中一座两层蛋糕架（上面一个奶油蛋糕），两边一摞盘子和一篮面包，后面立一块小黑板
function restaurant(d, w, h) {
  const cream = M(S.PALETTE.cream, 0.6), china = M(0xFBF7F0, 0.35), mustard = M(S.SHOP.restaurant, 0.7);
  const add = (geo, m, x, y, z) => { const o = new THREE.Mesh(geo, m); o.position.set(x, y, z); d.add(o); return o; };
  // 蛋糕架：两层碟 + 细柱
  add(new THREE.CylinderGeometry(0.012, 0.012, 0.5, 12), M(0xC8A464, 0.4, { metalness: 0.5 }), 0, 0.25, 0);
  add(new THREE.CylinderGeometry(0.22, 0.2, 0.02, 40), china, 0, 0.12, 0);
  add(new THREE.CylinderGeometry(0.15, 0.13, 0.02, 40), china, 0, 0.36, 0);
  // 下层：一圈小点心（芥末黄 + 粉）
  for (let i = 0; i < 7; i++) {
    const a = (i / 7) * Math.PI * 2;
    add(new THREE.SphereGeometry(0.035, 16, 10), i % 2 ? mustard : M(S.SHOP.boutique, 0.7), Math.cos(a) * 0.14, 0.15, Math.sin(a) * 0.14).scale.set(1, 0.7, 1);
  }
  // 上层：奶油蛋糕（两层 + 顶上一颗樱桃）
  add(new THREE.CylinderGeometry(0.1, 0.1, 0.08, 36), cream, 0, 0.41, 0);
  add(new THREE.CylinderGeometry(0.075, 0.075, 0.06, 36), M(0xF6E3C6, 0.6), 0, 0.48, 0);
  add(new THREE.SphereGeometry(0.018, 12, 8), M(S.SHOP.theatre, 0.4), 0, 0.53, 0);
  // 两边：左边一摞盘子，右边一篮面包（左右对称地放）
  for (let i = 0; i < 5; i++) add(new THREE.CylinderGeometry(0.13, 0.11, 0.016, 32), china, -w * 0.32, 0.01 + i * 0.02, 0.03);
  add(new THREE.CylinderGeometry(0.15, 0.11, 0.09, 24, 1, true), M(0xB88A52, 0.9, { side: THREE.DoubleSide }), w * 0.32, 0.045, 0.03);
  for (const [bx, bz, ry] of [[-0.05, 0, 0.3], [0.05, 0.02, -0.4], [0, -0.05, 1.2]]) {
    const loaf = add(new THREE.CapsuleGeometry(0.035, 0.12, 6, 12), M(0xD39A55, 0.8), w * 0.32 + bx, 0.1, 0.03 + bz);
    loaf.rotation.set(Math.PI / 2, 0, ry);
  }
  // 后面：一块小黑板（深藏青）+ 木框，用立体字写 "Today"
  const board = add(new THREE.BoxGeometry(0.46, 0.34, 0.02), M(S.PALETTE.ink, 0.85), 0, h * 0.84, -0.12);
  board.rotation.x = -0.08;
  const frame = add(new THREE.BoxGeometry(0.5, 0.38, 0.015), M(0xB88A52, 0.8), 0, h * 0.84, -0.132);
  frame.rotation.x = -0.08;
  const t = S.makeText3D("Today", { size: 0.06, depth: 0.006, face: S.PALETTE.cream, bevel: false });
  t.position.set(0, h * 0.84 + 0.04, -0.108); t.rotation.x = -0.08; d.add(t);
  const t2 = S.makeText3D("from the news", { size: 0.032, depth: 0.004, face: S.SHOP.restaurant, bevel: false });
  t2.position.set(0, h * 0.84 - 0.06, -0.108); t2.rotation.x = -0.08; d.add(t2);
}

// 服装店：正中一个人台穿着粉色小礼服（旋转体裙子 + 收腰上身），左边一摞布卷，右边一个系缎带的圆帽盒，后面一块小牌子
function boutique(d, w, h) {
  const pink = M(S.SHOP.boutique, 0.75), cream = M(S.PALETTE.cream, 0.7), ink = M(S.PALETTE.ink, 0.6);
  const brass = M(0xC8A464, 0.4, { metalness: 0.5 });
  const add = (geo, m, x, y, z) => { const o = new THREE.Mesh(geo, m); o.position.set(x, y, z); d.add(o); return o; };
  // 人台：圆底座 + 铜杆 + 躯干（奶白）
  add(new THREE.CylinderGeometry(0.1, 0.12, 0.02, 32), brass, 0, 0.01, 0);
  add(new THREE.CylinderGeometry(0.008, 0.008, 0.3, 10), brass, 0, 0.16, 0);
  const torso = [[0.0, 0.0], [0.07, 0.0], [0.09, 0.05], [0.075, 0.13], [0.06, 0.18], [0.075, 0.25], [0.085, 0.3],
                 [0.07, 0.34], [0.03, 0.36], [0.022, 0.4], [0.0, 0.41]].map(([r, y]) => new THREE.Vector2(r, y));
  add(new THREE.LatheGeometry(torso, 32), cream, 0, 0.3, 0).scale.set(1, 1, 0.72);
  add(new THREE.SphereGeometry(0.02, 12, 8), brass, 0, 0.72, 0);
  // 礼服：裙摆从腰往下张开（略带褶，按角度起伏）+ 上身贴身
  const skirtPts = [[0.062, 0.48], [0.09, 0.42], [0.14, 0.32], [0.19, 0.2], [0.215, 0.12], [0.22, 0.1]]
    .map(([r, y]) => new THREE.Vector2(r, y));
  const skirt = new THREE.LatheGeometry(skirtPts, 48);
  const pos = skirt.attributes.position;
  for (let i = 0; i < pos.count; i++) {                              // 褶：半径随角度轻轻起伏，越往下越明显
    const x = pos.getX(i), z = pos.getZ(i), y = pos.getY(i), a = Math.atan2(z, x);
    const k = 1 + 0.06 * Math.sin(a * 10) * (0.48 - y) / 0.38;
    pos.setX(i, x * k); pos.setZ(i, z * k * 0.8);
  }
  skirt.computeVertexNormals();
  const sk = add(skirt, M(S.SHOP.boutique, 0.75, { side: THREE.DoubleSide }), 0, 0.12, 0);
  add(new THREE.CylinderGeometry(0.068, 0.062, 0.14, 32, 1, true), pink, 0, 0.67, 0).scale.set(1, 1, 0.74);   // 上身
  add(new THREE.TorusGeometry(0.064, 0.008, 8, 32), ink, 0, 0.6, 0).rotation.x = Math.PI / 2;                     // 腰带
  sk.castShadow = true;
  // 左边：三卷布（横放，粉 / 天蓝 / 芥末黄），每卷两头奶白纸芯
  const cols = [S.SHOP.boutique, S.SHOP.plaza, S.SHOP.restaurant];
  [[-0.04, 0.045], [0.06, 0.045], [0.01, 0.13]].forEach(([dx, y], i) => {
    const bolt = add(new THREE.CylinderGeometry(0.045, 0.045, 0.3, 24), M(cols[i], 0.85), -w * 0.33 + dx, y, 0.02);
    bolt.rotation.set(0, 0.35, Math.PI / 2);
  });
  // 右边：圆帽盒 + 盖子 + 一圈深藏青缎带
  add(new THREE.CylinderGeometry(0.11, 0.11, 0.14, 32), cream, w * 0.33, 0.07, 0.02);
  add(new THREE.CylinderGeometry(0.118, 0.118, 0.03, 32), pink, w * 0.33, 0.155, 0.02);
  add(new THREE.TorusGeometry(0.112, 0.008, 8, 32), ink, w * 0.33, 0.08, 0.02).rotation.x = Math.PI / 2;
  // 后面：一块奶白小牌子，立体字 "New in"
  const plate = add(new THREE.BoxGeometry(0.4, 0.2, 0.02), M(S.PALETTE.cream, 0.8), 0, h * 0.86, -0.12);
  plate.rotation.x = -0.06;
  add(new THREE.BoxGeometry(0.43, 0.23, 0.015), brass, 0, h * 0.86, -0.132).rotation.x = -0.06;
  const t = S.makeText3D("New in", { size: 0.05, depth: 0.006, face: S.PALETTE.ink, bevel: false });
  t.position.set(0, h * 0.86 - 0.025, -0.108); t.rotation.x = -0.06; d.add(t);
}

export const DISPLAYS = { restaurant, boutique };
