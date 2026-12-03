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
//   const stand = new NewsStand({ news, bag });     // 报刊亭的挑选面板（叠在画面上的网页元素）
//   站点：start: () => stand.open(), stop: () => stand.close(), done: () => stand.finished
//
// 各店进店时拿到的 bag = bag.ids（新闻 id 字符串的数组）。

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

// ---------------- 挑选面板 ----------------
const C = {
  sky: S.css(S.PALETTE.sky), cream: S.css(S.PALETTE.cream), ink: S.css(S.PALETTE.ink),
  seam: S.css(S.PALETTE.seam), mint: S.css(S.SHOP.kiosk),
};

const STYLE = `
.ns { position: fixed; top: 14px; right: 16px; bottom: 14px; width: min(560px, calc(100vw - 32px));
      display: none; flex-direction: column; color: ${C.ink}; background: ${C.cream};
      border: 1px solid ${C.ink}; box-shadow: 6px 6px 0 ${C.mint}; font: 14px/1.4 ${S.FONT.text}; z-index: 10; }
.ns.open { display: flex; }
.ns header { padding: 14px 18px 10px; border-bottom: 1px solid ${C.ink}; background: ${C.mint}; }
.ns h2 { margin: 0; font: 28px/1.1 ${S.FONT.display}; letter-spacing: .01em; }
.ns .dek { font-size: 12.5px; opacity: .8; margin-top: 3px; }
.ns .bar { display: flex; gap: 8px; align-items: center; padding: 10px 18px; border-bottom: 1px solid ${C.seam}; }
.ns .tab { font: 15px ${S.FONT.display}; color: ${C.ink}; background: transparent; border: 1px solid ${C.ink};
           padding: 4px 12px; cursor: pointer; }
.ns .tab.on { background: ${C.ink}; color: ${C.cream}; }
.ns input { flex: 1; min-width: 0; font: 14px ${S.FONT.text}; color: ${C.ink}; background: ${C.sky};
            border: 1px solid ${C.ink}; padding: 5px 9px; outline: none; }
.ns input::placeholder { color: ${C.ink}; opacity: .5; }
.ns .list { flex: 1; overflow-y: auto; padding: 8px 18px; }
.ns .empty { padding: 24px 0; text-align: center; opacity: .7; }
.ns .story { display: grid; grid-template-columns: 64px 1fr 26px; gap: 12px; align-items: center; width: 100%;
             text-align: left; color: ${C.ink}; background: transparent; border: 0; border-bottom: 1px dashed ${C.seam};
             padding: 9px 4px; cursor: pointer; font: inherit; }
.ns .story:hover { background: ${C.sky}; }
.ns .story.in { background: ${C.mint}; }
.ns .story.off { opacity: .4; cursor: default; }
.ns .thumb { width: 64px; height: 48px; object-fit: cover; background: ${C.mint}; border: 1px solid ${C.ink}; display: block; }
.ns .t { font: 15.5px/1.25 ${S.FONT.display}; }
.ns .m { font-size: 12px; opacity: .7; margin-top: 2px; }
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

export class NewsStand {
  constructor({ news, bag, parent = document.body }) {
    Object.assign(this, { news, bag });
    this.tab = "today";
    this.query = "";
    this.finished = false;          // 点了 "Take the bag" → 站点结束，回到街上
    if (!document.getElementById("ns-style")) {
      const st = el("style"); st.id = "ns-style"; st.textContent = STYLE; document.head.appendChild(st);
    }
    this._build(parent);
    bag.onChange(() => this._render());
  }

  _build(parent) {
    const n = this.news;
    const root = this.root = el("div", "ns");
    const head = el("header");
    head.append(el("h2", null, "Today's Papers"),
      el("div", "dek", `TechCrunch · AI · ${n.stacks.today.length} stories on ${shortDate(n.today)}, ${n.stacks.earlier.length} from the two days before`));
    const bar = el("div", "bar");
    this.tabs = {
      today: el("button", "tab"),
      earlier: el("button", "tab"),
    };
    for (const [k, b] of Object.entries(this.tabs)) b.onclick = () => { this.tab = k; this._render(); };
    this.search = el("input");
    this.search.type = "search"; this.search.placeholder = "Search headlines…";
    this.search.oninput = () => { this.query = this.search.value.trim().toLowerCase(); this._render(); };
    bar.append(this.tabs.today, this.tabs.earlier, this.search);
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
    foot.append(line, this.chips, actions);
    root.append(head, bar, this.list, foot);
    // 面板里的按键不传给街上的操作（打字时按 W A S D 不会走开）；Esc 照常离开
    root.addEventListener("keydown", e => { if (e.key !== "Escape") e.stopPropagation(); });
    parent.appendChild(root);
  }

  _match(id) {
    if (!this.query) return true;
    const c = this.news.byId.get(id);
    return (c.title + " " + c.excerpt).toLowerCase().includes(this.query);
  }

  _render() {
    const { stacks, byId } = this.news, bag = this.bag;
    const hits = { today: stacks.today.filter(id => this._match(id)), earlier: stacks.earlier.filter(id => this._match(id)) };
    this.tabs.today.textContent = `Today · ${hits.today.length}`;
    this.tabs.earlier.textContent = `Earlier · ${hits.earlier.length}`;
    for (const [k, b] of Object.entries(this.tabs)) b.classList.toggle("on", k === this.tab);

    this.list.replaceChildren();
    const ids = hits[this.tab];
    if (!ids.length) this.list.append(el("div", "empty", this.query ? `No headlines with “${this.query}” here.` : "No stories in this pile."));
    for (const id of ids) {
      const c = byId.get(id), inBag = bag.has(id), off = !inBag && bag.full;
      const row = el("button", "story" + (inBag ? " in" : "") + (off ? " off" : ""));
      row.dataset.id = id;
      const img = el("img", "thumb");
      img.alt = ""; img.loading = "lazy";
      if (c.image) img.src = c.image;
      img.onerror = () => { img.removeAttribute("src"); };
      const txt = el("div");
      txt.append(el("div", "t", c.title), el("div", "m", `${shortDate(c.date)} · ${c.words} words`));
      row.append(img, txt, el("span", "tick", inBag ? "✓" : "+"));
      row.title = c.excerpt;
      row.onclick = () => bag.toggle(id);
      this.list.append(row);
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
  }

  open() {
    this.finished = false;
    this._render();
    this.root.classList.add("open");
  }
  close() {
    this.root.classList.remove("open");
    if (document.activeElement && this.root.contains(document.activeElement)) document.activeElement.blur();
  }
}
