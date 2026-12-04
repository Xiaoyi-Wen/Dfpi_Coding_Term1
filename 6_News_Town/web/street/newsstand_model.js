// 新闻小镇 · 老式报刊亭（报纸立在架子上，按话题分区）
//
//   const stand = makeNewsstand({ news });          // news = loadNews() 的结果（每篇有 topic）
//   scene.add(stand.group);
//   stand.zones → [{ topic, ids, center(局部坐标), size, hit, highlight(on) }]
//   stand.hits  → 每格一个看不见的方块，给鼠标点选（Raycaster）用；hit.userData.zone 指回分区
//   stand.markBag(ids) → 袋子里的报纸往上抬一点，表示"已经拿起来了"
//
// 局部坐标：正面朝 +z，原点在正面底边正中（和 buildings.js 里其他建筑一样）。
// 结构：薄荷绿小亭子 + 四角尖顶 + 条纹遮篷；正面是三层阶梯报架，每层 4 格 = 12 个话题分区；
//       每格前沿一块奶白标签（话题 · 篇数），格子里的报纸一份份立着、往后斜靠，像摆开的扇面；
//       每份报纸的头版用真实标题 + 配图（转成深藏青单色印刷），今天的报纸右上角有薄荷绿 "TODAY" 角标。

import * as THREE from "three";
import * as S from "../lib/town_style.js";

const COLS = 4, TIERS = 3;
const SLOT_W = 1.0;                          // 每格宽
const TIER = [                               // 三层台阶：前沿离墙多远、台面多高
  { z: 1.05, y: 0.55 },                      // 最下层（最靠前）
  { z: 0.70, y: 1.15 },
  { z: 0.35, y: 1.75 },                      // 最上层
];
const PAPER = { w: 0.34, h: 0.48, lean: 0.2, step: 0.12 };

function adder(g) {
  return (geo, m, x, y, z, { shadow = true } = {}) => {
    const mesh = new THREE.Mesh(geo, m);
    mesh.position.set(x, y, z);
    mesh.castShadow = shadow; mesh.receiveShadow = true;
    g.add(mesh); return mesh;
  };
}

function canvasTex(w, h, draw) {
  const cv = document.createElement("canvas");
  cv.width = w; cv.height = h;
  const g = cv.getContext("2d");
  draw(g, w, h);
  const t = new THREE.CanvasTexture(cv);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return { tex: t, g, cv };
}

// 文字按宽度折行，最多 maxLines 行（多了加省略号）
function wrap(g, text, maxW, maxLines) {
  const words = text.split(/\s+/), lines = [];
  let cur = "";
  for (const w of words) {
    const t = cur ? cur + " " + w : w;
    if (g.measureText(t).width <= maxW) cur = t;
    else { if (cur) lines.push(cur); cur = w; }
    if (lines.length === maxLines) break;
  }
  if (lines.length < maxLines && cur) lines.push(cur);
  if (lines.length === maxLines && words.join(" ") !== lines.join(" ")) {
    let last = lines[maxLines - 1];
    while (g.measureText(last + "…").width > maxW && last.length) last = last.slice(0, -1);
    lines[maxLines - 1] = last.replace(/\s+\S*$/, "") + "…";
  }
  return lines;
}

const ink = S.css(S.PALETTE.ink), cream = S.css(S.PALETTE.cream), mint = S.css(S.SHOP.kiosk), seam = S.css(S.PALETTE.seam);

// ---------- 一份报纸的头版 ----------
function frontPage(story, dateLabel) {
  const W = 300, H = 420;
  const { tex, g } = canvasTex(W, H, (g, w, h) => {
    g.fillStyle = cream; g.fillRect(0, 0, w, h);
    // 报头
    g.fillStyle = ink; g.textAlign = "center"; g.textBaseline = "alphabetic";
    g.font = `38px ${S.FONT.display}`;
    g.fillText("The Town Crier", w / 2, 46);
    g.fillRect(16, 56, w - 32, 2); g.fillRect(16, 76, w - 32, 1);
    g.font = `11px ${S.FONT.text}`;
    g.fillText(`${dateLabel(story.date).toUpperCase()}  ·  ${story.topic.toUpperCase()}  ·  ${story.words} WORDS`, w / 2, 71);
    // 标题
    g.textAlign = "left";
    g.font = `25px ${S.FONT.display}`;
    const lines = wrap(g, story.title, w - 36, 4);
    lines.forEach((l, i) => g.fillText(l, 18, 108 + i * 27));
    // 图片框（图片载入后画进去）
    const top = 108 + lines.length * 27 - 8, boxH = 150;
    g.fillStyle = mint; g.fillRect(18, top, w - 36, boxH);
    // 正文：几行灰线（不放正文，有版权）
    g.fillStyle = seam;
    for (let col = 0; col < 2; col++) for (let y = top + boxH + 16; y < h - 16; y += 9) {
      const x0 = 18 + col * (w - 36) / 2 + (col ? 6 : 0);
      g.fillRect(x0, y, (w - 36) / 2 - 6 - ((y * 7 + col * 13) % 23), 3);
    }
    if (story.today) {                       // 今天的报纸：右上角薄荷绿角标
      g.fillStyle = mint; g.beginPath(); g.moveTo(w - 70, 0); g.lineTo(w, 0); g.lineTo(w, 70); g.closePath(); g.fill();
      g.save(); g.translate(w - 22, 22); g.rotate(Math.PI / 4);
      g.fillStyle = ink; g.textAlign = "center"; g.font = `12px ${S.FONT.text}`; g.fillText("TODAY", 0, 4); g.restore();
    }
    g.__photo = { x: 18, y: top, w: w - 36, h: boxH };
  });
  // 配图：转成单色（深藏青油墨印在奶白纸上），和调色板一致
  if (story.image) {
    const img = new Image();
    img.onload = () => {
      const p = g.__photo;
      const r = Math.max(p.w / img.width, p.h / img.height);
      const sw = p.w / r, sh = p.h / r;
      g.save();
      g.filter = "grayscale(1) contrast(1.1)";
      g.drawImage(img, (img.width - sw) / 2, (img.height - sh) / 2, sw, sh, p.x, p.y, p.w, p.h);
      g.filter = "none";
      g.globalCompositeOperation = "screen";            // 黑 → 深藏青
      g.fillStyle = ink; g.fillRect(p.x, p.y, p.w, p.h);
      g.globalCompositeOperation = "multiply";          // 白 → 奶白
      g.fillStyle = cream; g.fillRect(p.x, p.y, p.w, p.h);
      g.restore();
      tex.needsUpdate = true;
    };
    img.src = story.image;
  }
  return tex;
}

// ---------- 分区标签（格子前沿） ----------
// invert = true：深藏青底 + 奶白字（鼠标指着 / 选中这一格时）
function zoneLabel(topic, n, invert = false) {
  const { tex } = canvasTex(512, 64, (g, w, h) => {
    g.fillStyle = invert ? ink : cream; g.fillRect(0, 0, w, h);
    g.strokeStyle = invert ? cream : ink; g.lineWidth = 3; g.strokeRect(6, 6, w - 12, h - 12);
    g.fillStyle = invert ? cream : ink; g.textAlign = "center"; g.textBaseline = "middle";
    const text = topic ? topic.toUpperCase().split("").join(" ") : "";
    let size = 30;
    g.font = `${size}px ${S.FONT.display}`;
    while (g.measureText(text + "   " + n).width > w - 60 && size > 12) { size -= 2; g.font = `${size}px ${S.FONT.display}`; }
    g.fillText(topic ? `${text}  ·  ${n}` : "", w / 2, h / 2 + 2);
  });
  return new THREE.MeshStandardMaterial({ map: tex, roughness: 0.85 });
}

// 话题按篇数排进 12 格：最多的放中间一层（眼睛高度）正中，再往两边、往上下层
function slotOrder() {
  const order = [];
  const colOrder = [1, 2, 0, 3];             // 中间两格先，再两边
  for (const t of [1, 2, 0]) for (const c of colOrder) order.push({ tier: t, col: c });
  return order;
}

export function makeNewsstand({ news, name = "Today's Papers", sub = null, color = S.SHOP.kiosk } = {}) {
  const g = new THREE.Group();
  g.name = "newsstand";
  const add = adder(g);
  const wall = S.mat.wall(color), trim = S.mat.trim();
  const W = COLS * SLOT_W + 0.24, D = 2.2, H = 3.5;

  // ---------- 亭子本体 ----------
  add(new THREE.BoxGeometry(W + 0.5, 0.14, D + 1.5), trim, 0, 0.07, -D / 2 + 0.6);             // 底台
  add(new THREE.BoxGeometry(W, H, D), wall, 0, 0.14 + H / 2, -D / 2);                           // 亭身
  for (const sx of [-1, 1]) add(new THREE.BoxGeometry(0.16, H, 0.16), trim, sx * (W / 2), 0.14 + H / 2, 0.02);   // 两角立柱
  add(new THREE.BoxGeometry(W + 0.24, 0.22, D + 0.24), trim, 0, 0.14 + H + 0.11, -D / 2);       // 顶边
  // 四角尖顶：先把几何体转 45°（四条边对齐前后左右），再按进深压扁——直接转网格再缩放会歪成斜菱形
  const roof = add(new THREE.ConeGeometry((W / 2 + 0.25) * Math.SQRT2, 1.7, 4).rotateY(Math.PI / 4), wall, 0, 0.14 + H + 0.22 + 0.85, -D / 2);
  roof.scale.set(1, 1, (D + 0.5) / (W + 0.5));
  add(new THREE.SphereGeometry(0.14, 16, 12), S.mat.brass(), 0, 0.14 + H + 0.22 + 1.75, -D / 2);
  // 遮篷（盖在报架上方）+ 招牌（贴在遮篷上面的墙上）
  const aw = S.makeAwning(W + 0.1, { color, depth: 1.15, drop: 0.28, slope: 0.4 });
  aw.position.set(0, 2.85, 0.02);
  g.add(aw);
  const sign = S.makeSign3D(name, { width: W * 0.86, height: 0.6, sub: sub ?? "news kiosk", depth: 0.06 });
  sign.position.set(0, 3.25, 0.05);
  g.add(sign);
  // 侧墙上贴两张大海报（奶白纸 + 深藏青标题线），和正面对称
  for (const sx of [-1, 1]) {
    add(new THREE.BoxGeometry(0.02, 1.0, 0.72), trim, sx * (W / 2 + 0.01), 1.7, -D / 2);
    for (const [dy, hh] of [[0.32, 0.08], [0.18, 0.03], [0.1, 0.03]])
      add(new THREE.BoxGeometry(0.01, hh, 0.56), S.mat.ink(), sx * (W / 2 + 0.025), 1.7 + dy, -D / 2);
  }

  // ---------- 正面：三层阶梯报架 ----------
  for (let i = 0; i < TIERS; i++) {
    const { z, y } = TIER[i];
    const y0 = i ? TIER[i - 1].y : 0.14;
    add(new THREE.BoxGeometry(W - 0.2, y - y0, z), wall, 0, y0 + (y - y0) / 2, z / 2);          // 台阶
    add(new THREE.BoxGeometry(W - 0.16, 0.035, z + 0.02), trim, 0, y + 0.017, z / 2 + 0.01);    // 台面
    add(new THREE.BoxGeometry(W - 0.16, 0.03, 0.03), trim, 0, y + 0.34, z - 0.26);               // 报纸靠着的横杆
    for (const sx of [-1, 1]) add(new THREE.BoxGeometry(0.03, 0.34, 0.03), trim, sx * (W / 2 - 0.12), y + 0.17, z - 0.26);
    for (let c = 1; c < COLS; c++) {                                                            // 格子之间的隔板
      const x = -COLS * SLOT_W / 2 + c * SLOT_W;
      add(new THREE.BoxGeometry(0.025, 0.2, 0.3), trim, x, y + 0.1, z - 0.15);
    }
  }

  // ---------- 按话题分区，摆报纸 ----------
  const byTopic = new Map();
  for (const id of [...news.stacks.today, ...news.stacks.earlier]) {
    const s = news.byId.get(id);
    const story = { ...s, today: news.stacks.today.includes(id) };
    if (!byTopic.has(s.topic)) byTopic.set(s.topic, []);
    byTopic.get(s.topic).push(story);
  }
  const topics = [...byTopic.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
  if (topics.length > COLS * TIERS) {        // 话题太多：小话题并成 "More"
    const keep = topics.slice(0, COLS * TIERS - 1);
    const more = topics.slice(COLS * TIERS - 1).flatMap(t => t[1]);
    topics.length = 0; topics.push(...keep, ["More", more]);
  }
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const dateLabel = iso => { const [, m, d] = iso.split("-").map(Number); return `${d} ${MONTHS[m - 1]}`; };
  const paperGeo = new THREE.BoxGeometry(PAPER.w, PAPER.h, 0.006);
  const edge = S.mat.trim();

  const zones = [], papers = new Map();
  const hitMat = new THREE.MeshBasicMaterial({ visible: false });       // 点选用的方块：不画出来，但能被射线碰到
  slotOrder().forEach(({ tier, col }, k) => {
    const { z, y } = TIER[tier];
    const cx = -COLS * SLOT_W / 2 + (col + 0.5) * SLOT_W;
    const entry = topics[k];
    if (!entry) return;
    // 分区牌：立在本层台面最前面、报纸前头（像价签），一看就知道管的是身后这一格
    const labMats = [zoneLabel(entry[0], entry[1].length), zoneLabel(entry[0], entry[1].length, true)];
    const lab = new THREE.Mesh(new THREE.BoxGeometry(SLOT_W - 0.14, 0.12, 0.02),
      [edge, edge, edge, edge, labMats[0], edge]);
    lab.position.set(cx, y + 0.035 + 0.06, z - 0.04);
    lab.rotation.x = -0.12;
    lab.castShadow = true;
    g.add(lab);
    const [topic, stories] = entry;
    // 新的在最前、最左；最多立 6 份
    stories.sort((a, b) => b.date.localeCompare(a.date));
    const shown = stories.slice(0, 6), n = shown.length;
    shown.forEach((s, i) => {
      const p = new THREE.Mesh(paperGeo, [edge, edge, edge, edge,
        new THREE.MeshStandardMaterial({ map: frontPage(s, dateLabel), roughness: 0.9 }), edge]);
      const x = cx + (i - (n - 1) / 2) * PAPER.step;
      const zz = z - 0.2 + (n - 1 - i) * 0.012;     // 越靠前的报纸离观众越近，不互相穿插
      p.position.set(x, y + 0.035 + Math.cos(PAPER.lean) * PAPER.h / 2, zz - Math.sin(PAPER.lean) * PAPER.h / 2 + 0.06);
      p.rotation.x = -PAPER.lean;
      p.rotation.z = (i - (n - 1) / 2) * 0.025;     // 稍微扇开
      p.castShadow = true; p.receiveShadow = true;
      p.userData.storyId = s.id;
      p.userData.baseY = p.position.y;
      papers.set(s.id, p);
      g.add(p);
    });
    const center = new THREE.Vector3(cx, y + 0.25, z - 0.12), size = new THREE.Vector3(SLOT_W - 0.04, 0.6, 0.36);
    const hit = new THREE.Mesh(new THREE.BoxGeometry(size.x, size.y, size.z), hitMat);
    hit.position.copy(center);
    g.add(hit);
    const zone = { topic, ids: stories.map(s => s.id), tier, col, center, size, hit,
                   highlight(on) { lab.material[4] = labMats[on ? 1 : 0]; lab.position.y = labY + (on ? 0.02 : 0); } };
    const labY = lab.position.y;
    hit.userData.zone = zone;
    zones.push(zone);
  });

  // 袋子里的报纸往上抬 5 cm（只有立在架子上的前 6 份才有模型）
  function markBag(ids) {
    for (const [id, p] of papers) p.position.y = p.userData.baseY + (ids.includes(id) ? 0.05 : 0);
  }
  return { group: g, zones, hits: zones.map(z => z.hit), markBag, width: W, depth: D, door: new THREE.Vector3(0, 0, 1.6) };
}
