// 新闻小镇 · 共用风格模块（粉彩对称小镇）
// ------------------------------------------------------------
// 所有 3D 页面（街道、各家店、电视）的颜色、灯光、材质、字体都从这里拿，不各自定。
// 规范见总规划的「3D 风格统一」一节。
//
// 用法：
//   import * as THREE from "three";
//   import * as S from "../lib/town_style.js";
//   const renderer = S.makeRenderer();             // 已设好色调、颜色空间、柔和阴影
//   const scene = new THREE.Scene();
//   S.setupScene(scene);                            // 淡杏色天空 + 雾 + 天光 + 柔和太阳
//   const camera = S.makeCamera();                  // 眼高 1.6 m、视角 50°
//   const wall = S.mat.wall(S.SHOP.restaurant);     // 哑光墙面（带很淡的灰泥颗粒）
//   const sign = S.makeSign("Restaurant", { width: 3, color: S.SHOP.restaurant });
//   await S.fontsReady();                           // 招牌文字要等字体加载完再画
//
// 单位：米；y 轴朝上；人眼高 1.6 m。
// 注意：mat.wall / trim / ink 等按颜色缓存，同色的物体共用同一份材质。要单独变色、淡出或高亮，先 .clone() 再改。

import * as THREE from "three";

// ---------- 调色板（只用这些） ----------
export const PALETTE = {
  sky:     0xF6E7DC,   // 天空 / 雾：淡杏
  ground:  0xCFC4B8,   // 地面石板：暖灰
  seam:    0xB8AC9F,   // 石板缝
  cream:   0xF4EBDD,   // 线脚、窗框、展台：奶白
  ink:     0x2E3A59,   // 文字、细线：深藏青
};
export const SHOP = {
  kiosk:      0xA8D5BA,  // 报刊亭：薄荷绿
  restaurant: 0xE3B448,  // 餐厅：芥末黄
  boutique:   0xE8A5A5,  // 服装店：粉
  theatre:    0x8C3B4A,  // 剧院：酒红
  plaza:      0x9CC3D5,  // 电视 / 广场点缀：天蓝
};
export const css = (hex) => "#" + hex.toString(16).padStart(6, "0");

// ---------- 字体 ----------
// 复古衬线展示字体 DM Serif Display（开源 OFL 许可，文件在 web/lib/fonts/，不联网也能用）。
// 小字暂时也用系统衬线字 Georgia。
export const FONT = {
  display: '"DM Serif Display", Georgia, serif',
  text:    'Georgia, "Times New Roman", serif',
};
const FONT_FILES = { "DM Serif Display": "fonts/DMSerifDisplay-Regular.ttf" };   // 相对本文件
// canvas 画字前必须等字体加载完，否则会先用后备字体画上去
export async function fontsReady() {
  try {
    await Promise.all(Object.entries(FONT_FILES).map(async ([family, file]) => {
      const f = new FontFace(family, `url(${new URL(file, import.meta.url)})`);
      document.fonts.add(await f.load());
    }));
    await document.fonts.ready;
  } catch (e) {
    console.warn("字体没加载成功，先用 Georgia：", e);
  }
}

// ---------- 渲染器、场景、相机 ----------
export function makeRenderer(container = document.body) {
  const r = new THREE.WebGLRenderer({ antialias: true });
  r.setPixelRatio(Math.min(devicePixelRatio, 2));
  r.setSize(innerWidth, innerHeight);
  r.outputColorSpace = THREE.SRGBColorSpace;
  r.toneMapping = THREE.NeutralToneMapping;     // 中性色调：颜色接近调色板，不加高对比
  r.toneMappingExposure = 1.0;
  r.shadowMap.enabled = true;
  r.shadowMap.type = THREE.PCFSoftShadowMap;
  container.appendChild(r.domElement);
  return r;
}

export function setupScene(scene, { fogNear = 30, fogFar = 110 } = {}) {
  scene.background = new THREE.Color(PALETTE.sky);
  scene.fog = new THREE.Fog(PALETTE.sky, fogNear, fogFar);
  // 天光为主：上淡杏、下暖灰，照得平均
  const hemi = new THREE.HemisphereLight(0xFFF3E8, PALETTE.ground, 2.2);
  scene.add(hemi);
  // 一盏很柔的斜射太阳：只给一点方向感和浅阴影
  const sun = new THREE.DirectionalLight(0xFFF1E0, 1.1);
  sun.position.set(-18, 30, 14);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  const c = sun.shadow.camera;
  c.left = -40; c.right = 40; c.top = 40; c.bottom = -40; c.near = 1; c.far = 120;
  sun.shadow.bias = -0.0004;
  sun.shadow.normalBias = 0.02;
  sun.shadow.radius = 4;
  if ("intensity" in sun.shadow) sun.shadow.intensity = 0.55;   // 阴影浅
  scene.add(sun, sun.target);
  return { hemi, sun };
}

export function makeCamera() {
  const cam = new THREE.PerspectiveCamera(50, innerWidth / innerHeight, 0.05, 300);
  cam.position.set(0, 1.6, 0);
  return cam;
}

export function onResize(renderer, camera) {
  addEventListener("resize", () => {
    camera.aspect = innerWidth / innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(innerWidth, innerHeight);
  });
}

// ---------- 贴图：都在浏览器里用 canvas 画，不需要外部图片 ----------
function canvasTexture(w, h, draw, { repeat = null, srgb = true } = {}) {
  const cv = document.createElement("canvas");
  cv.width = w; cv.height = h;
  draw(cv.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(cv);
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  if (repeat) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(repeat[0], repeat[1]); }
  return t;
}

// 很淡的灰泥 / 纸张颗粒：接近白色的噪点，乘在材质颜色上，避免"默认塑料"感
let _grain = null;
export function grainTexture() {
  if (_grain) return _grain;
  _grain = canvasTexture(256, 256, (g, w, h) => {
    const img = g.createImageData(w, h);
    let seed = 7;
    const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    for (let i = 0; i < w * h; i++) {
      const v = 232 + rnd() * 23;                 // 232–255：很淡
      img.data[i * 4] = img.data[i * 4 + 1] = img.data[i * 4 + 2] = v;
      img.data[i * 4 + 3] = 255;
    }
    g.putImageData(img, 0, 0);
    g.globalAlpha = 0.05;                          // 再加几道极淡的刷痕
    g.strokeStyle = "#000";
    for (let k = 0; k < 40; k++) {
      g.beginPath();
      const y = rnd() * h;
      g.moveTo(0, y); g.bezierCurveTo(w * .3, y + rnd() * 6 - 3, w * .7, y + rnd() * 6 - 3, w, y + rnd() * 4 - 2);
      g.stroke();
    }
  }, { repeat: [1, 1], srgb: false });
  return _grain;
}

// 地面石板：暖灰方砖 + 浅缝
export function pavingTexture(tilesX = 1, tilesZ = 1) {
  return canvasTexture(512, 512, (g, w, h) => {
    g.fillStyle = css(PALETTE.ground); g.fillRect(0, 0, w, h);
    let seed = 11;
    const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const n = 4, s = w / n;
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {   // 每块石板颜色有一点点差别
      const d = (rnd() - 0.5) * 10;
      g.fillStyle = `rgb(${207 + d},${196 + d},${184 + d})`;
      g.fillRect(i * s + 2, j * s + 2, s - 4, s - 4);
    }
    g.strokeStyle = css(PALETTE.seam); g.lineWidth = 4;
    for (let k = 0; k <= n; k++) {
      g.beginPath(); g.moveTo(k * s, 0); g.lineTo(k * s, h); g.stroke();
      g.beginPath(); g.moveTo(0, k * s); g.lineTo(w, k * s); g.stroke();
    }
  }, { repeat: [tilesX, tilesZ] });
}

// ---------- 材质预设（全部哑光） ----------
const _matCache = new Map();
function matte(color, { rough = 0.85, grain = true, metal = 0 } = {}) {
  const key = `${color}|${rough}|${grain}|${metal}`;
  if (!_matCache.has(key)) {
    _matCache.set(key, new THREE.MeshStandardMaterial({
      color, roughness: rough, metalness: metal, map: grain ? grainTexture() : null,
    }));
  }
  return _matCache.get(key);
}
export const mat = {
  wall:     (color) => matte(color),
  trim:     () => matte(PALETTE.cream),
  ink:      () => matte(PALETTE.ink, { grain: false, rough: 0.7 }),
  pedestal: () => matte(PALETTE.cream, { rough: 0.9 }),
  glass:    () => new THREE.MeshStandardMaterial({ color: 0x3D4A66, roughness: 0.25, metalness: 0, transparent: true, opacity: 0.55 }),
  brass:    () => matte(0xC8A464, { rough: 0.45, metal: 0.5, grain: false }),   // 只给门把手、招牌边框用
  ground:   (tilesX, tilesZ) => new THREE.MeshStandardMaterial({ map: pavingTexture(tilesX, tilesZ), roughness: 0.95 }),
};

// ---------- 招牌：衬线字 + 奶白底 + 细边框 ----------
// 文字用 canvas 画成贴图；宽高按米给，像素按比例
export function makeSign(text, { width = 3, height = 0.7, color = PALETTE.cream, ink = PALETTE.ink,
                                 font = FONT.display, sub = "", depth = 0.08 } = {}) {
  const pxPerM = 256;
  const W = Math.round(width * pxPerM), H = Math.round(height * pxPerM);
  const tex = canvasTexture(W, H, (g, w, h) => {
    g.fillStyle = css(color); g.fillRect(0, 0, w, h);
    g.strokeStyle = css(ink); g.lineWidth = h * 0.035;
    const m = h * 0.09;
    g.strokeRect(m, m, w - 2 * m, h - 2 * m);                      // 内框线
    g.fillStyle = css(ink); g.textAlign = "center"; g.textBaseline = "middle";
    const big = sub ? h * 0.46 : h * 0.56;
    g.font = `${big}px ${font}`;
    let size = big;
    while (g.measureText(text).width > w * 0.84 && size > 8) { size -= 2; g.font = `${size}px ${font}`; }
    g.fillText(text, w / 2, sub ? h * 0.42 : h * 0.53);
    if (sub) {
      g.font = `${h * 0.16}px ${FONT.text}`;
      g.fillText(sub.toUpperCase().split("").join(" "), w / 2, h * 0.76);   // 小字加字距
    }
  });
  const front = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.8 });
  const side = matte(ink, { grain: false });
  const box = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), [side, side, side, side, front, side]);
  box.castShadow = true;
  return box;
}

// ---------- 立体字：DM Serif Display 的字形轮廓挤出成实心字（招牌、门牌用） ----------
// 轮廓文件 fonts/DMSerifDisplay.outlines.json 由 scripts/make_font_outlines.py 从 TTF 转出（OFL 许可）。
//   const t = makeText3D("The Daily Plate", { size: 0.32, depth: 0.06 });   // size = 大写字母高度（米）
//   t.position.set(0, 3.2, 0.02); facade.add(t);
// 原点在文字底线正中，字面朝 +z，从 z = 0 往前凸出 depth。轮廓文件是异步读的：先返回空的 Group，读到后再把字放进去，
// 调用方不用等；t.ready 是一个 Promise，t.userData.width 在读到后才有。
// face / side：字面和侧面颜色（默认深藏青字面、略浅的侧面，侧面受光不同，看起来就有厚度）。
let _outlines = null;
function loadOutlines() {
  if (!_outlines) _outlines = fetch(new URL("fonts/DMSerifDisplay.outlines.json", import.meta.url)).then(r => r.json());
  return _outlines;
}
// SVG 路径（只有绝对坐标 M L H V Q C Z，SVGPathPen 输出的就是这些）→ ShapePath，同时平移、缩放、翻正 y
function pathInto(sp, d, ox, k) {
  const tok = d.match(/[MLHVQCZ]|-?[\d.]+(?:e-?\d+)?/gi) || [];
  let i = 0, x = 0, y = 0;
  const num = () => +tok[i++];
  const P = (px, py) => [ox + px * k, py * k];
  while (i < tok.length) {
    const c = tok[i++];
    if (c === "M") { x = num(); y = num(); sp.moveTo(...P(x, y)); }
    else if (c === "L") { x = num(); y = num(); sp.lineTo(...P(x, y)); }
    else if (c === "H") { x = num(); sp.lineTo(...P(x, y)); }
    else if (c === "V") { y = num(); sp.lineTo(...P(x, y)); }
    else if (c === "Q") { const cx = num(), cy = num(); x = num(); y = num(); sp.quadraticCurveTo(...P(cx, cy), ...P(x, y)); }
    else if (c === "C") { const a = num(), b = num(), cx = num(), cy = num(); x = num(); y = num(); sp.bezierCurveTo(...P(a, b), ...P(cx, cy), ...P(x, y)); }
    else if (c === "Z" || c === "z") { /* 子路径结束：ShapePath 遇到下一个 moveTo 自己分开 */ }
  }
}
export function makeText3D(text, { size = 0.3, depth = 0.05, face = PALETTE.ink, side = null, bevel = true,
                                   letterSpacing = 0, maxWidth = Infinity } = {}) {
  const g = new THREE.Group();
  g.name = `text3d:${text}`;
  g.ready = loadOutlines().then(font => {
    const k0 = size / (font.capHeight || font.unitsPerEm * 0.7);       // 字体单位 → 米
    let adv = 0;
    for (const ch of text) adv += ((font.glyphs[ch] || font.glyphs[" "]).adv) + letterSpacing * font.unitsPerEm;
    const k = Math.min(k0, maxWidth / adv);                                // 太长就整体缩小，不超过 maxWidth
    const sp = new THREE.ShapePath();
    let x = -adv * k / 2;
    for (const ch of text) {
      const gl = font.glyphs[ch] || font.glyphs[" "];
      if (gl.d) pathInto(sp, gl.d, x, k);
      x += (gl.adv + letterSpacing * font.unitsPerEm) * k;
    }
    const shapes = sp.toShapes(false);
    const geo = new THREE.ExtrudeGeometry(shapes, {
      depth, curveSegments: 5, bevelEnabled: bevel,
      bevelThickness: Math.min(depth * 0.25, size * 0.03), bevelSize: size * 0.018, bevelSegments: 2,
    });
    const faceM = matte(face, { grain: false, rough: 0.6 });
    const sideM = side != null ? matte(side, { grain: false, rough: 0.7 })
                               : matte(new THREE.Color(face).lerp(new THREE.Color(PALETTE.cream), 0.18).getHex(), { grain: false, rough: 0.7 });
    const mesh = new THREE.Mesh(geo, [faceM, sideM]);
    mesh.castShadow = true;
    g.add(mesh);
    g.userData.width = adv * k;
    return g;
  }).catch(e => { console.warn("立体字的字形轮廓没读到：", e); return g; });
  return g;
}

// ---------- 立体字招牌：底板 + 凸起的边框条 + 凸起的立体字（参数和 makeSign 一样，可以直接替换） ----------
// 原点在底板正中，底板正面在 z = depth / 2，字从这里往前凸出。返回 Group（.ready 等字放好）。
export function makeSign3D(text, { width = 3, height = 0.7, color = PALETTE.cream, ink = PALETTE.ink,
                                   sub = "", depth = 0.08, textScale = 1 } = {}) {
  const g = new THREE.Group();
  g.name = `sign3d:${text}`;
  const board = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth),
    [matte(ink, { grain: false }), matte(ink, { grain: false }), matte(ink, { grain: false }),
     matte(ink, { grain: false }), matte(color), matte(ink, { grain: false })]);
  board.castShadow = true; board.receiveShadow = true;
  g.add(board);
  // 内框：四根凸起的细条（不是画上去的线）
  const zf = depth / 2, m = height * 0.09, t = height * 0.03, fd = 0.014;
  const bar = (w, h, x, y) => {
    const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, fd), matte(ink, { grain: false, rough: 0.6 }));
    b.position.set(x, y, zf + fd / 2); b.castShadow = true; g.add(b);
  };
  bar(width - 2 * m, t, 0, height / 2 - m); bar(width - 2 * m, t, 0, -height / 2 + m);
  bar(t, height - 2 * m, -width / 2 + m, 0); bar(t, height - 2 * m, width / 2 - m, 0);
  // 字：有小字时大字偏上
  const size = height * (sub ? 0.34 : 0.44) * textScale;          // textScale：底板又宽又扁时把字放大
  const tDepth = Math.min(0.06, Math.max(0.02, height * 0.07));
  const main = makeText3D(text, { size, depth: tDepth, face: ink, maxWidth: width * 0.84 });
  main.position.set(0, sub ? -height * 0.02 - (textScale - 1) * size * 0.3 : -size / 2, zf);
  g.add(main);
  const parts = [main.ready];
  if (sub) {
    const s = makeText3D(sub.toUpperCase(), { size: height * 0.085, depth: tDepth * 0.4, face: ink, bevel: false,
                                              letterSpacing: 0.18, maxWidth: width * 0.8 });
    s.position.set(0, -height * 0.3, zf);
    g.add(s); parts.push(s.ready);
  }
  g.ready = Promise.all(parts).then(() => g);
  return g;
}

// ---------- 条纹遮篷：店色 + 奶白竖条，下沿波浪边 ----------
export function makeAwning(width, { color, depth = 1.2, drop = 0.35, stripes = null, slope = 0.55 } = {}) {
  const n = stripes ?? Math.max(6, Math.round(width / 0.32)) | 1;    // 单数条，两边对称
  const tex = canvasTexture(512, 64, (g, w, h) => {
    for (let i = 0; i < n; i++) {
      g.fillStyle = css(i % 2 ? PALETTE.cream : color);
      g.fillRect(Math.floor(i * w / n), 0, Math.ceil(w / n) + 1, h);
    }
  });
  const m = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.9, side: THREE.DoubleSide });
  const g = new THREE.Group();
  // 斜面：从墙上往外、往下倾斜
  const len = Math.hypot(depth, slope);
  const top = new THREE.Mesh(new THREE.PlaneGeometry(width, len), m);
  top.rotation.x = -Math.PI / 2 + Math.atan2(slope, depth);
  top.position.set(0, -slope / 2, depth / 2);
  top.castShadow = true;
  g.add(top);
  // 垂边：每条一个半圆波浪（ShapeGeometry）
  const shape = new THREE.Shape();
  const w2 = width / 2, step = width / n;
  shape.moveTo(-w2, 0); shape.lineTo(w2, 0); shape.lineTo(w2, -drop * 0.6);
  for (let i = n - 1; i >= 0; i--) {
    const x0 = -w2 + (i + 1) * step, x1 = -w2 + i * step;
    shape.quadraticCurveTo((x0 + x1) / 2, -drop * 1.25, x1, -drop * 0.6);
  }
  shape.lineTo(-w2, 0);
  const valGeo = new THREE.ShapeGeometry(shape, 6);
  // 垂边的 UV 按 x 对齐条纹
  const uv = valGeo.attributes.uv, pos = valGeo.attributes.position;
  for (let i = 0; i < uv.count; i++) uv.setXY(i, (pos.getX(i) + w2) / width, 0.5);
  const valance = new THREE.Mesh(valGeo, m);
  valance.position.set(0, -slope, depth);
  valance.castShadow = true;
  g.add(valance);
  return g;
}

// ---------- 展台：奶白圆台，店色衬底板 ----------
export function makePedestal({ radius = 0.6, height = 0.9, backdrop = null, backdropSize = [2.6, 2.8] } = {}) {
  const g = new THREE.Group();
  const base = new THREE.Mesh(new THREE.CylinderGeometry(radius * 1.08, radius * 1.12, 0.08, 48), mat.trim());
  base.position.y = 0.04;
  const body = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, height - 0.16, 48), mat.pedestal());
  body.position.y = 0.08 + (height - 0.16) / 2;
  const top = new THREE.Mesh(new THREE.CylinderGeometry(radius * 1.1, radius * 1.06, 0.08, 48), mat.trim());
  top.position.y = height - 0.04;
  for (const m of [base, body, top]) { m.castShadow = m.receiveShadow = true; g.add(m); }
  if (backdrop != null) {
    const bd = new THREE.Mesh(new THREE.BoxGeometry(backdropSize[0], backdropSize[1], 0.06), mat.wall(backdrop));
    bd.position.set(0, backdropSize[1] / 2, -radius - 0.5);
    bd.receiveShadow = true;
    g.add(bd);
  }
  g.userData.topY = height;            // 展品放在这个高度上
  return g;
}

// ---------- 进店机位：正中、正对展品 ----------
// target：展品中心（世界坐标）；distance：离展品多远；返回 {position, lookAt}
export function frontalShot(target, { distance = 4.2, height = 1.45 } = {}) {
  const t = target.clone();
  return { position: new THREE.Vector3(t.x, height, t.z + distance), lookAt: new THREE.Vector3(t.x, Math.max(1.0, t.y), t.z) };
}
