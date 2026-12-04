// 餐厅 · 菜单书（一本可以翻页的薄书，平放在餐桌上）
// ------------------------------------------------------------
// 点菜以后、等厨师做菜时给顾客看：每篇新闻是一道菜，书里先是目录（Tonight's Menu），
// 然后每道菜一章：菜名 + 重量、新闻标题、日期，再接新闻原文，最后一页写"厨房怎么读新闻"。
//
// 用法：
//   const book = makeMenuBook();            // book.group 放到桌面上（y = 0 是桌面），书脊沿 z 方向，读者在 +z 一侧
//   book.setContent(menu)                    // menu = 后端 menu.json：[{food, weight_g, title, date, words, paragraphs}, ...]
//   book.setImages(urls)                     // 每道菜一张食材小图（和 menu 同顺序；透明 PNG），载入后画在目录和每章开头
//   book.open() / book.next() / book.prev()  // 翻页（翻页中再按会排队一页）
//   book.hitSide(worldPoint) → -1 / 1        // 点到左页还是右页
//   每帧 book.update(dt)
//
// 页面是画在 canvas 上的贴图（每页 768 × 1044 像素），只保留最近用到的几页，其余释放。
// 翻页的那一张纸由 24 小段组成，每段转的角度不同，所以纸边先翻起来、像真的纸一样弯。

import * as THREE from "three";
import * as S from "../lib/town_style.js";

export const PAGE = { w: 0.25, h: 0.34 };              // 一页的大小（米）
const PX = { w: 768, h: 1044 };                        // 一页的像素
const SEG = 24;                                        // 翻页纸分几段
const FLIP_TIME = 0.9;                                 // 翻一页几秒
const CACHE = 10;                                      // 最多留几页贴图
const C = { cream: S.css(S.PALETTE.cream), ink: S.css(S.PALETTE.ink), mustard: S.css(S.SHOP.restaurant),
            paper: "#FBF6EC", faint: "#8A8FA3" };
const ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"];
const M = 64;                                          // 页边距（像素）

export function makeMenuBook() {
  const { w: W, h: H } = PAGE;
  const group = new THREE.Group();
  group.name = "MenuBook";

  // 封面板（芥末黄布面），左右各一块；页块（几毫米厚的纸）
  const board = new THREE.MeshStandardMaterial({ color: S.SHOP.restaurant, roughness: 0.8 });
  const paperSide = new THREE.MeshStandardMaterial({ color: 0xEFE6D6, roughness: 0.95 });
  const mk = (geo, m, x, y, z) => { const o = new THREE.Mesh(geo, m); o.position.set(x, y, z); o.castShadow = o.receiveShadow = true; group.add(o); return o; };
  const rightBoard = mk(new THREE.BoxGeometry(W + 0.008, 0.003, H + 0.012), board, (W + 0.008) / 2, 0.0015, 0);
  const leftBoard = mk(new THREE.BoxGeometry(W + 0.008, 0.003, H + 0.012), board, -(W + 0.008) / 2, 0.0015, 0);
  const rightBlock = mk(new THREE.BoxGeometry(W, 0.004, H), paperSide, W / 2, 0.005, 0);
  const leftBlock = mk(new THREE.BoxGeometry(W, 0.004, H), paperSide, -W / 2, 0.005, 0);
  const TOP = 0.0072;                                  // 纸面高度

  // 静止的左右两页
  const mkPage = (x0) => {
    const g = pageGeometry(); flatten(g, x0);
    const m = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.92 }));
    m.position.y = TOP; m.receiveShadow = true; group.add(m); return m;
  };
  const leftPage = mkPage(-W), rightPage = mkPage(0);

  // 翻页的那张纸：正面、背面两个网格共用一份会弯的几何体
  const leafGeo = pageGeometry();
  const leafFront = new THREE.Mesh(leafGeo, new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.92, side: THREE.FrontSide }));
  const leafBack = new THREE.Mesh(leafGeo, new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.92, side: THREE.BackSide }));
  const leaf = new THREE.Group(); leaf.add(leafFront, leafBack); leaf.position.y = TOP + 0.0005; leaf.visible = false;
  leafFront.castShadow = true;
  group.add(leaf);

  // ---------- 页面内容 ----------
  let pages = [drawCover(null)];                       // 每页一个绘制函数 (ctx) => void
  const pics = [];                                     // 食材小图（Image），排版时按序号取，没载入就不画
  const cache = new Map();                             // 页码 → CanvasTexture
  function tex(i, mirror = false) {
    const k = `${i}${mirror ? "m" : ""}`;
    if (cache.has(k)) { const t = cache.get(k); cache.delete(k); cache.set(k, t); return t; }
    const cv = document.createElement("canvas"); cv.width = PX.w; cv.height = PX.h;
    const g = cv.getContext("2d");
    (pages[i] || drawBlank)(g, i);
    const t = new THREE.CanvasTexture(cv);
    t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
    if (mirror) { t.repeat.x = -1; t.offset.x = 1; }   // 纸的背面：左右镜像
    cache.set(k, t);
    while (cache.size > CACHE) { const [k0, t0] = cache.entries().next().value; cache.delete(k0); t0.dispose(); }
    return t;
  }
  const setMap = (mesh, t) => { mesh.material.map = t; mesh.material.needsUpdate = true; };

  // 第 s 个对开：左页 = pages[2s - 1]，右页 = pages[2s]；s = 0 时书还合着（只有封面在右边）
  let spread = 0, flip = null;                         // flip: {dir: 1 / -1, t}
  let queued = 0;
  const spreads = () => Math.floor(pages.length / 2) + 1;

  function show() {                                    // 不在翻页时：按当前对开摆好左右两页
    const closed = spread === 0;
    leftPage.visible = leftBoard.visible = leftBlock.visible = !closed;
    if (!closed) setMap(leftPage, tex(spread * 2 - 1));
    rightPage.visible = spread * 2 < pages.length;
    if (rightPage.visible) setMap(rightPage, tex(spread * 2));
  }

  function startFlip(dir) {
    if (dir === 1 && spread >= spreads() - 1) return false;
    if (dir === -1 && spread <= 0) return false;
    const from = spread;
    if (dir === 1) {
      setMap(leafFront, tex(from * 2)); setMap(leafBack, tex(from * 2 + 1, true));
      spread = from + 1;                                // 右页马上换成下一页（被翻起的纸盖着）
      // 左页等纸落下再换：先保持原来的
      leftPage.visible = leftBoard.visible = leftBlock.visible = from > 0;
      if (from > 0) setMap(leftPage, tex(from * 2 - 1));
      rightPage.visible = spread * 2 < pages.length;
      if (rightPage.visible) setMap(rightPage, tex(spread * 2));
      leftBoard.visible = true;                         // 一翻开封面，左边的封底板就要出现（被纸盖着）
    } else {
      setMap(leafFront, tex(from * 2 - 2)); setMap(leafBack, tex(from * 2 - 1, true));
      spread = from - 1;
      leftPage.visible = leftBlock.visible = spread > 0;
      leftBoard.visible = true;
      if (spread > 0) setMap(leftPage, tex(spread * 2 - 1));
      rightPage.visible = from * 2 < pages.length;      // 右页保持原来的，等纸落下再换
      if (rightPage.visible) setMap(rightPage, tex(from * 2));
    }
    flip = { dir, from, t: 0 };
    leaf.visible = true;
    bend(leafGeo, dir === 1 ? 0 : 1);
    return true;
  }

  let dirty = false;
  function redrawPages() {                             // 图片载入后：丢掉旧贴图重画（翻页中就等落下再画）
    if (flip) { dirty = true; return; }
    for (const t of cache.values()) t.dispose();
    cache.clear();
    show();
  }

  function turn(dir) {
    if (flip) { queued = dir; return; }
    startFlip(dir);
  }

  const book = {
    group,
    setContent(menu) {
      pages = paginate(menu || [], pics);
      for (const t of cache.values()) t.dispose();
      cache.clear();
      spread = Math.min(spread, spreads() - 1);
      flip = null; leaf.visible = false; queued = 0;
      show();
    },
    setImages(urls) {
      pics.length = 0;
      (urls || []).forEach((u, i) => {
        if (!u) return;
        const im = new Image();
        im.onload = () => { pics[i] = im; redrawPages(); };
        im.src = u;
      });
    },
    open() { if (spread === 0) turn(1); },
    goto(s) { flip = null; leaf.visible = false; queued = 0; spread = Math.max(0, Math.min(s, spreads() - 1)); show(); },   // 直接翻到第 s 个对开（不播动画）
    close() { flip = null; leaf.visible = false; queued = 0; spread = 0; show(); },
    next() { turn(1); },
    prev() { turn(-1); },
    // 点到的世界坐标 → 左页（-1）还是右页（1）
    hitSide(p) { const q = group.worldToLocal(p.clone()); return q.x < 0 ? -1 : 1; },
    pickables() { return [leftPage, rightPage, leafFront, rightBoard, leftBoard]; },
    status() { return { spread, spreads: spreads(), pages: pages.length }; },
    update(dt) {
      if (!flip) return;
      flip.t = Math.min(1, flip.t + dt / FLIP_TIME);
      const e = flip.t < 0.5 ? 2 * flip.t * flip.t : 1 - Math.pow(-2 * flip.t + 2, 2) / 2;   // 先慢后快再慢
      bend(leafGeo, flip.dir === 1 ? e : 1 - e);
      if (flip.t >= 1) {
        flip = null; leaf.visible = false;
        if (dirty) { dirty = false; redrawPages(); } else show();
        if (queued) { const d = queued; queued = 0; startFlip(d); }
      }
    },
  };
  show();
  return book;
}

// ---------------- 纸的几何体 ----------------
// (SEG + 1) × 2 个顶点；u 从书脊（0）到纸边（1），v = 1 是页面上方（远离读者，z = -H/2）
function pageGeometry() {
  const { h: H } = PAGE;
  const pos = new Float32Array((SEG + 1) * 2 * 3), uv = new Float32Array((SEG + 1) * 2 * 2), idx = [];
  for (let i = 0; i <= SEG; i++) {
    for (let j = 0; j < 2; j++) {
      const k = i * 2 + j;
      pos[k * 3 + 2] = j === 0 ? -H / 2 : H / 2;
      uv[k * 2] = i / SEG; uv[k * 2 + 1] = j === 0 ? 1 : 0;
    }
  }
  for (let i = 0; i < SEG; i++) {
    const a = i * 2, c = i * 2 + 1, b = (i + 1) * 2, d = (i + 1) * 2 + 1;   // a、b 在远端，c、d 在近端
    idx.push(a, c, b, b, c, d);                                              // 法线朝上（+y）
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  g.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  g.setIndex(idx);
  g.computeVertexNormals();
  return g;
}

function flatten(g, x0) {
  const p = g.attributes.position;
  for (let i = 0; i <= SEG; i++) for (let j = 0; j < 2; j++) p.setX(i * 2 + j, x0 + PAGE.w * i / SEG);
  p.needsUpdate = true; g.computeVertexNormals(); g.computeBoundingSphere();
}

// 翻页：p = 0 纸平躺在右边，p = 1 平躺在左边。纸绕书脊转，纸边比书脊转得快一点（弯起来）
function bend(g, p) {
  const p0 = g.attributes.position, ds = PAGE.w / SEG;
  const base = Math.PI * p, curl = 0.85 * Math.sin(Math.PI * p);
  let x = 0, y = 0;
  for (let i = 0; i <= SEG; i++) {
    for (let j = 0; j < 2; j++) { p0.setX(i * 2 + j, x); p0.setY(i * 2 + j, y); }
    const u = (i + 0.5) / SEG;
    const a = Math.min(Math.PI, base + curl * u);
    x += Math.cos(a) * ds; y += Math.sin(a) * ds;
  }
  p0.needsUpdate = true; g.computeVertexNormals(); g.computeBoundingSphere();
}

// ---------------- 排版 ----------------
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const foodName = (f) => cap(String(f || "").replace(/-/g, " "));
const fmtG = (w) => (Math.round(w * 10) / 10).toString();
const spaced = (s) => s.toUpperCase().split("").join(String.fromCharCode(8202));

function paper(g) {
  g.fillStyle = C.paper; g.fillRect(0, 0, PX.w, PX.h);
  g.strokeStyle = C.mustard; g.lineWidth = 2; g.strokeRect(28, 28, PX.w - 56, PX.h - 56);
}
function footer(g, n) {
  g.fillStyle = C.faint; g.font = `20px ${S.FONT.text}`; g.textAlign = "center";
  g.fillText(`— ${n} —`, PX.w / 2, PX.h - 44);
}
function drawBlank(g) { paper(g); }

function drawCover(menu) {
  return (g) => {
    g.fillStyle = C.mustard; g.fillRect(0, 0, PX.w, PX.h);
    g.strokeStyle = C.cream; g.lineWidth = 6; g.strokeRect(40, 40, PX.w - 80, PX.h - 80);
    g.lineWidth = 2; g.strokeRect(56, 56, PX.w - 112, PX.h - 112);
    g.fillStyle = C.ink; g.textAlign = "center";
    g.font = `30px ${S.FONT.text}`; g.fillText(spaced("the daily plate"), PX.w / 2, 330);
    g.font = `120px ${S.FONT.display}`; g.fillText("Menu", PX.w / 2, 500);
    g.fillStyle = C.cream; g.fillRect(PX.w / 2 - 70, 545, 140, 3);
    g.fillStyle = C.ink; g.font = `italic 28px ${S.FONT.text}`;
    g.fillText(menu ? `${menu.length} stories, cooked today` : "today's stories, cooked", PX.w / 2, 610);
  };
}

// 一行放得下就用原字号；放不下先把字号缩到最小 22，再放不下就截断加"…"。用到的字号记在 g._fit
function fitText(g, text, maxW, size, family) {
  let px = size;
  g.font = `${px}px ${family}`;
  while (px > 22 && g.measureText(text).width > maxW) { px -= 1; g.font = `${px}px ${family}`; }
  g._fit = px;
  if (g.measureText(text).width <= maxW) return text;
  while (text.length > 3 && g.measureText(text + "…").width > maxW) text = text.slice(0, -1);
  return text + "…";
}

function wrapLines(g, text, maxW) {
  const words = String(text).split(/\s+/).filter(Boolean), lines = [];
  let cur = "";
  for (const w of words) {
    const t = cur ? cur + " " + w : w;
    if (g.measureText(t).width > maxW && cur) { lines.push(cur); cur = w; } else cur = t;
  }
  if (cur) lines.push(cur);
  return lines;
}

// menu → [绘制函数, ...]：封面、封二、目录、每道菜一章、最后一页"厨房怎么读新闻"
function paginate(menu, pics) {
  const pic = (g, i, x, y, size) => {                               // 食材小图（保持比例，居中放进 size × size）
    const im = pics[i]; if (!im) return;
    const k = size / Math.max(im.width, im.height);
    g.drawImage(im, x + (size - im.width * k) / 2, y + (size - im.height * k) / 2, im.width * k, im.height * k);
  };
  const meas = document.createElement("canvas").getContext("2d");
  const pages = [drawCover(menu)];
  pages.push((g) => {                                               // 封二：素色
    g.fillStyle = C.cream; g.fillRect(0, 0, PX.w, PX.h);
    g.fillStyle = C.mustard; g.font = `italic 24px ${S.FONT.text}`; g.textAlign = "center";
    g.fillText("Read while the chef cooks.", PX.w / 2, PX.h / 2);
  });
  let pageNo = 1;
  // 目录
  {
    const n = pageNo++;
    pages.push((g) => {
      paper(g);
      g.fillStyle = C.ink; g.textAlign = "center";
      g.font = `58px ${S.FONT.display}`; g.fillText("Tonight's Menu", PX.w / 2, 150);
      g.font = `20px ${S.FONT.text}`; g.fillStyle = C.mustard;
      g.fillText(spaced(`${menu.length} stories · one plate`), PX.w / 2, 190);
      g.fillStyle = C.ink; g.fillRect(PX.w / 2 - 50, 210, 100, 2);
      const rowH = Math.min(110, (PX.h - 330) / Math.max(1, menu.length));
      menu.forEach((m, i) => {
        const y = 300 + i * rowH;
        const ps = Math.min(78, rowH - 8), tx = M + 6 + ps + 18;     // 左边一张食材小图
        pic(g, i, M + 4, y - ps / 2 - 4, ps);
        g.textAlign = "left"; g.fillStyle = C.mustard; g.font = `22px ${S.FONT.display}`;
        g.fillText(ROMAN[i] || String(i + 1), tx, y - 30);
        g.fillStyle = C.ink; g.font = `30px ${S.FONT.display}`;
        const wt = `${fmtG(m.weight_g)} g`, wtW = g.measureText(wt).width;
        const name = fitText(g, foodName(m.food), PX.w - M - 6 - wtW - 24 - tx, 30, S.FONT.display);   // 长菜名缩小字号，不压到重量
        g.fillText(name, tx, y);
        g.font = `30px ${S.FONT.display}`; g.textAlign = "right"; g.fillText(wt, PX.w - M - 6, y);
        g.font = `${g._fit || 30}px ${S.FONT.display}`;
        const a = tx + g.measureText(name).width + 12, b = PX.w - M - 6 - wtW - 12;
        g.fillStyle = C.mustard; for (let x = a; x < b; x += 12) g.fillRect(x, y - 6, 3, 3);
        g.textAlign = "left"; g.fillStyle = C.ink; g.font = `italic 20px ${S.FONT.text}`;
        const t = wrapLines(g, m.title, PX.w - M - 6 - tx)[0] || "";
        g.fillText(t + (t.length < m.title.length ? "…" : ""), tx, y + 28);
      });
      footer(g, n);
    });
  }
  // 每道菜一章
  const BODY = 24, LH = 35, TW = PX.w - 2 * M - 20, X = M + 10, BOTTOM = PX.h - 90;
  menu.forEach((m, i) => {
    // 章首排版：先量好菜名占几行，重量、分割线、标题、日期依次往下排，谁都不压谁
    const NAME = 50, NAME_LH = 56, NAME_W = TW - 230;               // 菜名右边留出食材小图的位置
    meas.font = `${NAME}px ${S.FONT.display}`;
    const nameLines = wrapLines(meas, foodName(m.food), NAME_W);
    meas.font = `34px ${S.FONT.display}`;
    const titleLines = wrapLines(meas, m.title, TW);
    meas.font = `${BODY}px ${S.FONT.text}`;
    const paras = (m.paragraphs || []).map(p => wrapLines(meas, p, TW));
    const nameY = 170, lastName = nameY + (nameLines.length - 1) * NAME_LH;
    const weightY = lastName + 46;                                   // 重量在菜名最后一行下面
    const ruleY = Math.max(weightY + 22, 56 + 200 + 12);              // 分割线：低于重量，也低于小图
    const T0 = ruleY + 48;                                           // 标题第一行
    // 先算好每页放哪些行
    let ops = [], y = 0;
    const head = (g) => {
      pic(g, i, PX.w - X - 200, 56, 200);                           // 右上角：这道菜的食材小图
      g.textAlign = "left";
      g.fillStyle = C.mustard; g.font = `20px ${S.FONT.text}`;
      g.fillText(spaced(`course ${ROMAN[i] || i + 1}`), X, 110);
      g.fillStyle = C.ink; g.font = `${NAME}px ${S.FONT.display}`;
      nameLines.forEach((l, k) => g.fillText(l, X, nameY + k * NAME_LH));
      g.fillStyle = C.mustard; g.font = `italic 30px ${S.FONT.display}`;
      g.fillText(`${fmtG(m.weight_g)} g`, X, weightY);
      g.fillRect(X, ruleY, TW, 2);
      g.fillStyle = C.ink; g.font = `34px ${S.FONT.display}`;
      titleLines.forEach((l, k) => g.fillText(l, X, T0 + k * 42));
      g.fillStyle = C.faint; g.font = `italic 20px ${S.FONT.text}`;
      g.fillText(`${m.date || ""}${m.words ? ` · ${m.words} words` : ""} · TechCrunch`, X, T0 + titleLines.length * 42 + 2);
    };
    const flush = (first) => {
      const lines = ops, n = pageNo++, isFirst = first;
      pages.push((g) => {
        paper(g);
        if (isFirst) head(g);
        else {
          g.fillStyle = C.faint; g.font = `italic 18px ${S.FONT.text}`; g.textAlign = "center";
          g.fillText(`${ROMAN[i] || i + 1} · ${foodName(m.food)} (continued)`, PX.w / 2, 76);
        }
        g.fillStyle = C.ink; g.font = `${BODY}px ${S.FONT.text}`; g.textAlign = "left";
        for (const [text, yy] of lines) g.fillText(text, X, yy);
        footer(g, n);
      });
      ops = [];
    };
    let first = true;
    y = T0 + titleLines.length * 42 + 60;
    paras.forEach((lines, pi) => {
      lines.forEach((l) => {
        if (y > BOTTOM) { flush(first); first = false; y = 120; }
        ops.push([l, y]); y += LH;
      });
      if (pi < paras.length - 1) y += LH * 0.5;
    });
    flush(first);
  });
  // 最后一页：厨房怎么读新闻
  {
    const n = pageNo++;
    pages.push((g) => {
      paper(g);
      g.fillStyle = C.ink; g.textAlign = "center";
      g.font = `40px ${S.FONT.display}`; g.fillText("How the kitchen", PX.w / 2, 150);
      g.fillText("reads the news", PX.w / 2, 198);
      g.fillStyle = C.mustard; g.fillRect(PX.w / 2 - 50, 225, 100, 2);
      g.textAlign = "left"; g.fillStyle = C.ink; g.font = `${BODY}px ${S.FONT.text}`;
      const rules = [
        "Every story becomes one real food, scanned in 3D (NutritionVerse-3D), served at its true weight.",
        "Named things — people, companies, places — are the protein: the more of them in every 100 words, the higher the share of calories from protein.",
        "Hedges and boosters (“may”, “very”, “really”) are the empty calories: the more of them, the more calories per gram.",
        "Length picks the piece: a long story gets a heavier piece of its food.",
        "All the stories in your bag are heaped onto one plate.",
      ];
      let y = 300;
      for (const r of rules) {
        for (const l of wrapLines(g, r, PX.w - 2 * M - 40)) { g.fillText(l, M + 20, y); y += LH; }
        y += 18;
      }
      footer(g, n);
    });
  }
  return pages;
}
