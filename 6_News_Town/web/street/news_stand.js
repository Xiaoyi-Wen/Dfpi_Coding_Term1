// 新闻小镇 · 报刊亭挑新闻 + 购物袋
//
// 数据（都在 6_News_Town/raw/，不进仓库）：
//   raw/today/index.json          { today, stacks: { today: [id...], earlier: [id...] } }   ← 今日报纸（today_news.py 抓的）
//   raw/cards/<id>.json           每篇的新闻卡片（标题、摘要、日期、字数……）
//   raw/today/images/<文件名>      配图（缺图时显示一块薄荷绿）
//
//   const news = await loadNews("../raw/");        // 路径相对于网页
//   const bag  = new Bag();                         // 购物袋：2–8 篇新闻的 id
//   bag.onChange(ids => player.setBag(ids.length));
//   const model = makeNewsstand({ news });          // 老式报刊亭模型（newsstand_model.js），报纸按话题立在 12 格报架上
//   const stand = new NewsStand({ news, bag, model, camera, dom: renderer.domElement });   // 点选报架 + 右边的挑选面板
//   站点：start: () => stand.open(), stop: () => stand.close(), done: () => stand.finished, shot: () => stand.shot
//   （stand.shot 会随选中的格子变化，第三人称每帧往它缓动，所以点一格镜头就拉近那一格）
//
// 各店进店时拿到的 bag = bag.ids（新闻 id 字符串的数组）。

import * as THREE from "three";
import * as S from "../lib/town_style.js";

export const BAG_MIN = 2, BAG_MAX = 8;

// ---------------- 读今日报纸 ----------------
export async function loadNews(base = "../raw/") {
  const index = await (await fetch(base + "today/index.json", { cache: "no-store" })).json();
  const ids = [...index.stacks.today, ...index.stacks.earlier].map(String);
  const cards = await Promise.all(ids.map(async id => {
    try {
      const c = await (await fetch(`${base}cards/${id}.json`, { cache: "no-store" })).json();
      return {
        id, date: c.date, title: c.title, excerpt: c.excerpt || "", words: +c.words || 0,
        image: c.image_file ? `${base}today/images/${c.image_file}` : null,
        topic: (c.topic && c.topic.main) || "Other",      // 话题（暂定分类器，主话题）
      };
    } catch (e) {
      console.warn("新闻卡片读不到，跳过：", id, e);
      return null;
    }
  }));
  const byId = new Map(cards.filter(Boolean).map(c => [c.id, c]));
  const keep = list => list.map(String).filter(id => byId.has(id));
  return {
    today: index.today,
    stacks: { today: keep(index.stacks.today), earlier: keep(index.stacks.earlier) },
    byId,
  };
}

// "2026-12-02" → "2 Dec"
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export function shortDate(iso) {
  const [, m, d] = iso.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]}`;
}

// ---------------- 购物袋 ----------------
export class Bag {
  constructor() { this.ids = []; this._fns = []; }
  has(id) { return this.ids.includes(id); }
  get full() { return this.ids.length >= BAG_MAX; }
  get ready() { return this.ids.length >= BAG_MIN; }
  toggle(id) {
    if (this.has(id)) this.ids = this.ids.filter(x => x !== id);
    else if (!this.full) this.ids = [...this.ids, id];
    else return false;
    this._emit();
    return true;
  }
  clear() { this.ids = []; this._emit(); }
  onChange(fn) { this._fns.push(fn); fn(this.ids); }
  _emit() { for (const fn of this._fns) fn(this.ids); }
}

// ---------------- 挑选面板 + 点选报架 ----------------
// 进报刊亭后：镜头对着整排报架，右边不放话题列表，只在右下角留一张小卡片（袋子 + Take the bag）；
// 按住鼠标拖动画面平移、滚轮拉近拉远（放大后看不全的格子拖过去看）；鼠标指到哪一格，那一格的话题牌变成深色；
// 点一格 → 镜头拉近这一格，右边弹出面板列出这个话题的全部新闻，点一篇放进袋子 / 拿出来；"← All shelves" 回到整排报架。
// 没有报刊亭模型时（读不到模型），右边面板照旧列出话题。
const C = {
  sky: S.css(S.PALETTE.sky), cream: S.css(S.PALETTE.cream), ink: S.css(S.PALETTE.ink),
  seam: S.css(S.PALETTE.seam), mint: S.css(S.SHOP.kiosk),
};

const STYLE = `
.ns { position: fixed; top: 14px; right: 16px; bottom: 14px; width: min(500px, calc(100vw - 32px));
      display: none; flex-direction: column; color: ${C.ink}; background: ${C.cream};
      border: 1px solid ${C.ink}; box-shadow: 6px 6px 0 ${C.mint}; font: 14px/1.4 ${S.FONT.text}; z-index: 10; }
.ns.open { display: flex; }
.ns.compact { top: auto; width: min(380px, calc(100vw - 32px)); }
.ns.compact header, .ns.compact .bar, .ns.compact .list { display: none; }
.ns.compact footer { border-top: 0; }
.ns .tip { font-size: 12.5px; opacity: .8; margin-bottom: 6px; }
.ns:not(.compact) .tip { display: none; }
.ns header { padding: 14px 18px 10px; border-bottom: 1px solid ${C.ink}; background: ${C.mint}; }
.ns h2 { margin: 0; font: 28px/1.1 ${S.FONT.display}; letter-spacing: .01em; }
.ns .dek { font-size: 12.5px; opacity: .8; margin-top: 3px; }
.ns .bar { display: flex; gap: 10px; align-items: center; padding: 10px 18px; border-bottom: 1px solid ${C.seam}; min-height: 30px; }
.ns .bar h3 { margin: 0; font: 21px/1.1 ${S.FONT.display}; flex: 1; }
.ns .bar .note { flex: 1; font-size: 13px; opacity: .75; }
.ns .back { font: 14px ${S.FONT.display}; color: ${C.ink}; background: transparent; border: 1px solid ${C.ink};
            padding: 4px 10px; cursor: pointer; }
.ns .list { flex: 1; overflow-y: auto; padding: 8px 18px; }
.ns .shelf { display: flex; justify-content: space-between; align-items: baseline; width: 100%; text-align: left;
             color: ${C.ink}; background: transparent; border: 0; border-bottom: 1px dashed ${C.seam};
             padding: 9px 4px; cursor: pointer; font: inherit; }
.ns .shelf:hover, .ns .shelf.hot { background: ${C.sky}; }
.ns .shelf .name { font: 18px ${S.FONT.display}; }
.ns .shelf .cnt { font-size: 12.5px; opacity: .75; }
.ns .shelf .cnt b { font-weight: normal; background: ${C.mint}; padding: 0 5px; margin-left: 6px; }
.ns .story { display: grid; grid-template-columns: 64px 1fr 26px; gap: 12px; align-items: center; width: 100%;
             text-align: left; color: ${C.ink}; background: transparent; border: 0; border-bottom: 1px dashed ${C.seam};
             padding: 9px 4px; cursor: pointer; font: inherit; }
.ns .story:hover { background: ${C.sky}; }
.ns .story.in { background: ${C.mint}; }
.ns .story.off { opacity: .4; cursor: default; }
.ns .thumb { width: 64px; height: 48px; object-fit: cover; background: ${C.mint}; border: 1px solid ${C.ink}; display: block; }
.ns .t { font: 15.5px/1.25 ${S.FONT.display}; }
.ns .m { font-size: 12px; opacity: .7; margin-top: 2px; }
.ns .m .today { background: ${C.mint}; padding: 0 5px; margin-right: 4px; opacity: 1; }
.ns .story.in .m .today { background: ${C.cream}; }
.ns .tick { width: 22px; height: 22px; border: 1px solid ${C.ink}; display: grid; place-items: center;
            font: 15px ${S.FONT.display}; background: ${C.cream}; }
.ns footer { border-top: 1px solid ${C.ink}; padding: 10px 18px 14px; background: ${C.sky}; }
.ns .bagline { display: flex; justify-content: space-between; align-items: baseline; }
.ns .bagline b { font: 18px ${S.FONT.display}; }
.ns .chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0 10px; min-height: 26px; max-height: 62px; overflow-y: auto; }
.ns .chip { max-width: calc(50% - 3px); font-size: 12px; color: ${C.ink}; background: ${C.cream}; border: 1px solid ${C.ink};
            padding: 3px 8px; cursor: pointer; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ns .actions { display: flex; gap: 8px; justify-content: flex-end; align-items: center; }
.ns .hint { flex: 1; font-size: 12px; opacity: .75; }
.ns .btn { font: 16px ${S.FONT.display}; color: ${C.ink}; background: ${C.cream}; border: 1px solid ${C.ink};
           padding: 6px 16px; cursor: pointer; }
.ns .btn.main { background: ${C.ink}; color: ${C.cream}; }
.ns .btn:disabled { opacity: .35; cursor: default; }
`;

const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

// 镜头（报刊亭局部坐标，正面朝 +z）：整排报架 / 拉近某一格。
// 按画面大小自动算远近，并往右平移，让目标正好落在面板左边那块空地中间（窄屏、宽屏都框得住）
const OVERVIEW = { center: new THREE.Vector3(0, 1.3, 0.7), w: 4.7, h: 2.3 };
const ZONE_FRAME = { w: 1.4, h: 0.95 };

export class NewsStand {
  // model = makeNewsstand() 的结果；camera / dom 用来点选报架（没有 model 时只用右边面板，也能挑）
  constructor({ news, bag, model = null, camera = null, dom = null, parent = document.body }) {
    Object.assign(this, { news, bag, model, camera, dom });
    this.topic = null;              // null = 整排报架；否则 = 正在看的话题
    this.hover = null;              // 鼠标指着的分区
    this.isOpen = false;
    this.view = { x: 0, y: 0, zoom: 1 };   // 整排报架时：拖动平移（报刊亭局部坐标，米）+ 滚轮远近（1 = 整排都框进来）
    this.finished = false;          // 点了 "Take the bag" → 站点结束，回到街上
    this.shot = { position: new THREE.Vector3(), lookAt: new THREE.Vector3() };   // 站点机位（世界坐标），会随选中的格子变
    this.topics = this._topics();
    if (!document.getElementById("ns-style")) {
      const st = el("style"); st.id = "ns-style"; st.textContent = STYLE; document.head.appendChild(st);
    }
    this._build(parent);
    if (model && camera && dom) this._bindPicking();
    bag.onChange(ids => { if (model) model.markBag(ids); this._render(); });
    this._aim();
  }

  // 话题列表：有模型就按报架上的顺序（篇数多的在前），没有就自己按篇数排
  _topics() {
    if (this.model) return this.model.zones.map(z => ({ topic: z.topic, ids: z.ids, zone: z }));
    const m = new Map();
    for (const id of [...this.news.stacks.today, ...this.news.stacks.earlier]) {
      const t = this.news.byId.get(id).topic;
      if (!m.has(t)) m.set(t, []);
      m.get(t).push(id);
    }
    return [...m.entries()].sort((a, b) => b[1].length - a[1].length).map(([topic, ids]) => ({ topic, ids, zone: null }));
  }

  _build(parent) {
    const n = this.news;
    const root = this.root = el("div", "ns");
    const head = el("header");
    head.append(el("h2", null, "Today's Papers"),
      el("div", "dek", `TechCrunch · AI · ${n.stacks.today.length} stories on ${shortDate(n.today)}, ${n.stacks.earlier.length} from the two days before · ${this.topics.length} shelves`));
    this.bar = el("div", "bar");
    this.list = el("div", "list");
    const foot = el("footer");
    const line = el("div", "bagline");
    this.bagTitle = el("b");
    line.append(this.bagTitle, el("span", null, `${BAG_MIN}–${BAG_MAX} stories`));
    this.chips = el("div", "chips");
    const actions = el("div", "actions");
    this.hint = el("span", "hint");
    this.clearBtn = el("button", "btn", "Empty bag");
    this.clearBtn.onclick = () => this.bag.clear();
    this.takeBtn = el("button", "btn main", "Take the bag");
    this.takeBtn.onclick = () => { if (this.bag.ready) this.finished = true; };
    actions.append(this.hint, this.clearBtn, this.takeBtn);
    this.tip = el("div", "tip", "Click a shelf to open it · drag to look around · scroll to zoom");
    foot.append(this.tip, line, this.chips, actions);
    root.append(head, this.bar, this.list, foot);
    // 面板里的按键不传给街上的操作；Esc 照常离开
    root.addEventListener("keydown", e => { if (e.key !== "Escape") e.stopPropagation(); });
    parent.appendChild(root);
  }

  // ---------- 点选报架 ----------
  _bindPicking() {
    const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
    const pick = e => {
      const r = this.dom.getBoundingClientRect();
      ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      ray.setFromCamera(ndc, this.camera);
      const hit = ray.intersectObjects(this.model.hits, false)[0];
      return hit ? hit.object.userData.zone : null;
    };
    // 拖动：只在整排报架时；移动超过 5 像素算拖动，松手时不当作点击
    let drag = null;
    this.dom.addEventListener("pointerdown", e => {
      if (!this.isOpen || this.topic || e.button !== 0) return;
      drag = { x: e.clientX, y: e.clientY, moved: false };
    });
    addEventListener("pointerup", () => { if (drag && drag.moved) this.dom.style.cursor = ""; setTimeout(() => { drag = null; }, 0); });
    this.dom.addEventListener("pointermove", e => {
      if (!this.isOpen) return;
      if (drag && e.buttons & 1) {
        const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
        if (!drag.moved && Math.hypot(dx, dy) > 5) { drag.moved = true; this._setHover(null); }
        if (drag.moved) {
          const perPx = 2 * Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2)) * this._dist / innerHeight;   // 每像素多少米
          this.view.x -= dx * perPx; this.view.y += dy * perPx;
          drag.x = e.clientX; drag.y = e.clientY;
          this.dom.style.cursor = "grabbing";
          this._aim();
          return;
        }
      }
      this._setHover(pick(e));
      this.dom.style.cursor = this.hover ? "pointer" : this.topic ? "" : "grab";
    });
    this.dom.addEventListener("pointerleave", () => { if (this.isOpen) this._setHover(null); });
    this.dom.addEventListener("click", e => {
      if (!this.isOpen || (drag && drag.moved)) return;
      const z = pick(e);
      if (z) this.select(z.topic);
    });
    this.dom.addEventListener("wheel", e => {
      if (!this.isOpen || this.topic) return;
      e.preventDefault();
      this.view.zoom = THREE.MathUtils.clamp(this.view.zoom * Math.exp(e.deltaY * 0.0015), 0.35, 1);
      this._aim();
    }, { passive: false });
  }
  _setHover(zone) {
    if (zone === this.hover) return;
    this.hover = zone;
    this._highlight();
  }
  _highlight() {
    if (!this.model) return;
    for (const z of this.model.zones) z.highlight(this.isOpen && (z === this.hover || z.topic === this.topic));
    for (const b of this.list.querySelectorAll(".shelf")) b.classList.toggle("hot", !!this.hover && b.dataset.topic === this.hover.topic);
  }

  // 镜头：整排报架，或者拉近选中的那一格
  _aim() {
    if (!this.model) return;
    const zone = this.topic && this.model.zones.find(z => z.topic === this.topic);
    const g = this.model.group;
    g.updateWorldMatrix(true, false);
    const w = zone ? ZONE_FRAME.w : OVERVIEW.w, h = zone ? ZONE_FRAME.h : OVERVIEW.h;
    const cam = this.camera, tanH = Math.tan(THREE.MathUtils.degToRad(cam.fov / 2)), aspect = cam.aspect;
    const side = zone || !this.model;                                     // 右边有没有大面板（整排报架时没有）
    const panelW = side ? Math.min(500, innerWidth - 32) + 16 + 6 : 0;    // 面板宽 + 右边距 + 阴影
    const f = Math.min(0.7, panelW / innerWidth);                         // 面板占画面宽度的比例
    // 整排报架时右下角有小卡片：画面下面留出卡片的高度，报架整个落在卡片上方
    const padPx = !side && this.root.classList.contains("compact") ? this.root.offsetHeight + 24 : 0;
    const padF = Math.min(0.4, padPx / innerHeight);                         // 卡片占画面高度的比例
    let d = Math.min(12, Math.max(h / ((1 - padF) * 2 * tanH), w / ((1 - f) * 2 * tanH * aspect)) * 1.05);   // 最远 12 m：街上不会退到对面房子里
    let c = zone ? zone.center : OVERVIEW.center;
    if (!zone) {
      // 整排报架：滚轮拉近（最近 1.6 m），拖动平移；平移限制在报架范围内（看到的比报架还宽时就不能移）
      d = Math.max(1.6, d * this.view.zoom);
      const halfW = tanH * aspect * d, halfH = tanH * d;
      const mx = Math.max(0, OVERVIEW.w / 2 - halfW + 0.3), my = Math.max(0, OVERVIEW.h / 2 - halfH + 0.2);
      this.view.x = THREE.MathUtils.clamp(this.view.x, -mx, mx);
      this.view.y = THREE.MathUtils.clamp(this.view.y, -my, my);
      c = c.clone().add(new THREE.Vector3(this.view.x, this.view.y - padF * tanH * d, 0));
    }
    this._dist = d;
    const shift = f * tanH * aspect * d;                                  // 往右平移多少，目标才在左边空地正中
    const p = c.clone().add(new THREE.Vector3(shift, 0.12 * d, d));
    const l = c.clone().add(new THREE.Vector3(shift, 0, 0));
    this.shot.position.copy(p.applyMatrix4(g.matrixWorld));
    this.shot.lookAt.copy(l.applyMatrix4(g.matrixWorld));
  }

  select(topic) {
    this.topic = topic;
    this.list.scrollTop = 0;
    this._render();                 // 先换面板（小卡片 / 大面板），再按面板大小取景
    this._aim();
  }

  _render() {
    const { byId, stacks } = this.news, bag = this.bag;
    const isToday = id => stacks.today.includes(id);
    this.bar.replaceChildren();
    this.list.replaceChildren();

    this.root.classList.toggle("compact", !this.topic && !!this.model);   // 整排报架：只留右下角的小卡片
    if (!this.topic) {
      // 没有模型时：右边列出话题（有模型时这部分藏起来，直接点报架）
      this.bar.append(el("span", "note", this.model ? "Click a shelf, or pick a topic below." : "Pick a topic."));
      for (const t of this.topics) {
        const row = el("button", "shelf");
        row.dataset.topic = t.topic;
        const today = t.ids.filter(isToday).length, inBag = t.ids.filter(id => bag.has(id)).length;
        const cnt = el("span", "cnt", `${t.ids.length} ${t.ids.length > 1 ? "stories" : "story"}${today ? ` · ${today} today` : ""}`);
        if (inBag) cnt.append(el("b", null, `${inBag} in bag`));
        row.append(el("span", "name", t.topic), cnt);
        row.onclick = () => this.select(t.topic);
        row.onmouseenter = () => this._setHover(t.zone);
        row.onmouseleave = () => this._setHover(null);
        this.list.append(row);
      }
    } else {
      // 一个话题：这一格的全部新闻（今天的在前）
      const t = this.topics.find(x => x.topic === this.topic);
      const back = el("button", "back", "← All shelves");
      back.onclick = () => this.select(null);
      this.bar.append(back, el("h3", null, `${t.topic} · ${t.ids.length}`));
      const ids = [...t.ids].sort((a, b) => byId.get(b).date.localeCompare(byId.get(a).date));
      for (const id of ids) {
        const c = byId.get(id), inBag = bag.has(id), off = !inBag && bag.full;
        const row = el("button", "story" + (inBag ? " in" : "") + (off ? " off" : ""));
        row.dataset.id = id;
        const img = el("img", "thumb");
        img.alt = ""; img.loading = "lazy";
        if (c.image) img.src = c.image;
        img.onerror = () => { img.removeAttribute("src"); };
        const txt = el("div");
        const meta = el("div", "m");
        if (isToday(id)) meta.append(el("span", "today", "TODAY"));
        meta.append(`${shortDate(c.date)} · ${c.words} words`);
        txt.append(el("div", "t", c.title), meta);
        row.append(img, txt, el("span", "tick", inBag ? "✓" : "+"));
        row.title = c.excerpt;
        row.onclick = () => bag.toggle(id);
        this.list.append(row);
      }
    }

    this.bagTitle.textContent = `Your bag · ${bag.ids.length}`;
    this.chips.replaceChildren(...bag.ids.map(id => {
      const chip = el("button", "chip", "× " + byId.get(id).title);
      chip.title = "Take out of the bag";
      chip.onclick = () => bag.toggle(id);
      return chip;
    }));
    const n = bag.ids.length;
    this.hint.textContent = n < BAG_MIN ? `Pick ${BAG_MIN - n} more to take the bag.` : bag.full ? "The bag is full." : "Esc to step back into the street.";
    this.takeBtn.disabled = !bag.ready;
    this.clearBtn.disabled = n === 0;
    this._highlight();
  }

  open() {
    this.finished = false;
    this.isOpen = true;
    this.topic = null;
    this.view = { x: 0, y: 0, zoom: 1 };
    this._render();
    this.root.classList.add("open");
    this._aim();
  }
  close() {
    this.isOpen = false;
    this.hover = null;
    this._highlight();
    if (this.dom) this.dom.style.cursor = "";
    this.root.classList.remove("open");
    if (document.activeElement && this.root.contains(document.activeElement)) document.activeElement.blur();
  }
}
