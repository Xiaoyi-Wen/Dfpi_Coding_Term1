// 新闻小镇 · 玩家小人：木头报童女孩（用户 12-03 选定）
// 像一个上了漆的木头玩偶：车出来的圆柱身体、没有分开的手脚，衣服是"画"上去的色块；
// 酒红棕齐刘海波波头 + 左后上方的短半扎马尾（系薄荷绿蝴蝶结）；斜挎芥末黄报童包，包盖上印新闻篇数。
// 只用简单几何体拼，哑光，颜色只用调色板（lib/town_style.js）。不用骨骼动画：走路时左右摇 + 一蹦一蹦，马尾跟着甩。
//
//   import { Player } from "./street/player.js";
//   const p = new Player();   scene.add(p.group);
//   p.setBag(4);            // 报童包上的数字 = 购物袋里的新闻篇数
//   p.walking = true;       // 走 / 停
//   每帧：p.update(dt)
// 原点在两脚中间的地面上，正面朝 +z，总高 1.7 m。

import * as THREE from "three";
import * as S from "../lib/town_style.js";

const H = 1.7;

// 本模块自己的材质：用 clone，避免改动共用缓存里的材质
const M = {
  coat:  () => S.mat.wall(S.PALETTE.ink).clone(),
  cream: () => S.mat.trim().clone(),
  cap:   () => S.mat.wall(S.SHOP.kiosk).clone(),
  hair:  () => { const m = S.mat.wall(S.SHOP.theatre).clone(); m.side = THREE.DoubleSide; return m; },   // 酒红棕色头发
  bag:   () => S.mat.wall(S.SHOP.restaurant).clone(),
  shoe:  () => S.mat.wall(S.SHOP.theatre).clone(),
  cheek: () => new THREE.MeshStandardMaterial({ color: S.SHOP.boutique, roughness: 0.9, transparent: true, opacity: 0.75 }),
  eye:   () => S.mat.ink(),
  brass: () => S.mat.brass(),
};

export class Player {
  constructor() {
    this.group = new THREE.Group();
    this.group.name = "player";
    this.body = new THREE.Group();          // 摇摆、起伏都作用在这一层，group 只管位置和朝向
    this.group.add(this.body);
    this.walking = false;
    this.phase = 0;
    this.blend = 0;                          // 0 = 站定，1 = 全速走；在两者之间平滑过渡
    this.parts = {};
    this._buildWood();
    this.setBag(0);
    this.group.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
  }

  // ---------- 木头玩偶身体 ----------
  _buildWood() {
    const b = this.body;
    // 身体：一根车出来的木头（旋转体轮廓），下面奶白裤子、上面深藏青外套
    const lathe = (pts, mat, y0) => {
      const m = new THREE.Mesh(new THREE.LatheGeometry(pts.map(([r, y]) => new THREE.Vector2(r, y)), 40), mat);
      m.position.y = y0; b.add(m); return m;
    };
    lathe([[0, 0], [0.25, 0], [0.27, 0.06], [0.27, 0.40], [0, 0.40]], M.cream(), 0.10);           // 裤子
    lathe([[0, 0], [0.275, 0], [0.275, 0.42], [0.25, 0.55], [0.17, 0.66], [0, 0.68]], M.coat(), 0.48); // 外套 + 圆肩
    // 外套下摆一圈细边、两颗铜扣、奶白领子
    const hem = new THREE.Mesh(new THREE.TorusGeometry(0.276, 0.018, 8, 40), M.coat());
    hem.rotation.x = Math.PI / 2; hem.position.y = 0.49; b.add(hem);
    for (const y of [0.74, 0.88]) {
      const btn = new THREE.Mesh(new THREE.SphereGeometry(0.025, 12, 8), M.brass());
      btn.position.set(0, y, 0.272); b.add(btn);
    }
    const collar = new THREE.Mesh(new THREE.TorusGeometry(0.13, 0.035, 10, 32), M.cream());
    collar.rotation.x = Math.PI / 2; collar.position.y = 1.15; b.add(collar);
    // 鞋：两个压扁的半球
    for (const sx of [-1, 1]) {
      const s = new THREE.Mesh(new THREE.SphereGeometry(0.11, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2), M.shoe());
      s.scale.set(1, 0.9, 1.35); s.position.set(sx * 0.12, 0, 0.05); b.add(s);
    }
    this._head(b, 1.39, 0.27, { hat: false });     // 女孩造型：头发 + 蝴蝶结，不戴帽子
    this._satchel(b, { hipY: 0.62, bodyR: 0.29, strapTop: 1.12 });
  }

  // ---------- 头（两点眼睛 + 粉脸颊）+ 头发（hat = true 时改戴报童帽，留作备用） ----------
  _head(b, y, r, { hat = true } = {}) {
    const head = new THREE.Mesh(new THREE.SphereGeometry(r, 32, 24), M.cream());
    head.position.y = y; b.add(head);
    for (const sx of [-1, 1]) {
      const eye = new THREE.Mesh(new THREE.SphereGeometry(r * 0.085, 12, 8), M.eye());
      eye.scale.set(1, 1.25, 0.5);
      eye.position.set(sx * r * 0.33, y + r * 0.05, r * 0.95); b.add(eye);
      const cheek = new THREE.Mesh(new THREE.CircleGeometry(r * 0.15, 20), M.cheek());
      cheek.position.set(sx * r * 0.55, y - r * 0.22, r * 0.86);
      cheek.lookAt(cheek.position.clone().multiplyScalar(2).setY(y - r * 0.22));
      b.add(cheek);
    }
    if (!hat) { this._hair(b, y, r); return; }
    // 报童帽：压扁的半球帽身 + 前面的帽檐 + 顶上的小纽扣
    const crown = new THREE.Mesh(new THREE.SphereGeometry(r * 1.08, 32, 16, 0, Math.PI * 2, 0, Math.PI / 2), M.cap());
    crown.scale.set(1.05, 0.62, 1.1); crown.position.set(0, y + r * 0.42, -r * 0.05); crown.rotation.x = -0.12; b.add(crown);
    const band = new THREE.Mesh(new THREE.CylinderGeometry(r * 1.06, r * 1.06, r * 0.14, 32, 1, true), M.cap());
    band.position.set(0, y + r * 0.42, -r * 0.03); band.rotation.x = -0.12; b.add(band);
    const brim = new THREE.Mesh(new THREE.CylinderGeometry(r * 0.72, r * 0.72, r * 0.06, 32, 1, false, -Math.PI / 2, Math.PI), M.cap());
    brim.scale.set(1.2, 1, 0.75); brim.position.set(0, y + r * 0.38, r * 0.78); brim.rotation.x = 0.18; b.add(brim);
    const top = new THREE.Mesh(new THREE.SphereGeometry(r * 0.1, 12, 8), M.cap());
    top.position.set(0, y + r * 1.08, -r * 0.08); b.add(top);
  }

  // ---------- 头发：像木头玩偶上"漆"出来的齐刘海波波头 + 一个蝴蝶结 ----------
  // three.js 球面的角度：phi 绕竖轴（正面 +z 在 phi = 90°），theta 从头顶往下量
  _hair(b, y, r) {
    const R = r * 1.06, hair = M.hair();
    // 头顶一圈：从头顶到眉毛上方（齐刘海的下沿）
    const crown = new THREE.Mesh(new THREE.SphereGeometry(R, 48, 24, 0, Math.PI * 2, 0, Math.PI * 0.40), hair);
    crown.position.y = y; b.add(crown);
    // 刘海：沿下沿排 7 个圆弧，让它看起来是"一缕一缕"的头发，不是头盔边。
    // 两头各多一缕（±46°）接到两侧波波头的切口（±52°），否则正面看眼睛外侧、刘海和侧发之间会露出一条头皮
    for (let i = -3; i <= 3; i++) {
      const a = Math.PI / 2 + i * 0.27;                                   // 正面左右各三缕
      const lobe = new THREE.Mesh(new THREE.SphereGeometry(r * 0.17, 16, 12), hair);
      lobe.scale.set(1.25, 0.75, 0.55);
      const rr = R * Math.sin(Math.PI * 0.40) * 0.99;
      lobe.position.set(Math.cos(a) * rr * -1, y + R * Math.cos(Math.PI * 0.40) - r * 0.04, Math.sin(a) * rr);
      lobe.lookAt(new THREE.Vector3(lobe.position.x * 2, lobe.position.y, lobe.position.z * 2));
      b.add(lobe);
    }
    // 两侧和后脑：旋转体（LatheGeometry）做的波波头，垂到下巴以下、发尾往外翘；正面留出脸（±52°）
    const gap = THREE.MathUtils.degToRad(52);   // 比最外一缕刘海的外沿（约 58°）再往前一点，两者叠住，交界处不露头皮
    const prof = [
      [0.95, 0.31], [0.99, 0.12], [1.01, -0.15], [1.04, -0.45], [1.10, -0.72], [1.17, -0.90],   // 外侧：接住头顶那圈，往下慢慢张开
      [1.15, -0.98], [1.05, -0.96], [0.97, -0.78], [0.93, -0.40], [0.91, 0.31],                // 发尾圆边 → 里侧往回
    ].map(([k, h]) => new THREE.Vector2(R * k, R * h));
    const bob = new THREE.Mesh(new THREE.LatheGeometry(prof, 48, gap, Math.PI * 2 - 2 * gap), hair);
    bob.position.y = y; b.add(bob);
    // 封口：旋转体在脸两侧切开的两个断面本来是空的（材质只画外面），从正面看眼睛旁边会露出一条缝。
    // 用和发型剖面同形状的平片把两个断面封上（挂在 bob 下面，不改 body 的直接子物体，服装店的 undress() 不受影响）
    const capGeo = new THREE.ShapeGeometry(new THREE.Shape(prof));
    const capMat = hair.clone(); capMat.side = THREE.DoubleSide;
    for (const phi of [gap, Math.PI * 2 - gap]) {
      const cap = new THREE.Mesh(capGeo, capMat);
      cap.rotation.y = phi - Math.PI / 2;                        // 平片的 x 轴转到旋转体在 phi 处的半径方向
      bob.add(cap);
    }
    // 半扎马尾（日式甜美）：把上面一层头发在左后方、靠近头顶处扎成一小撮，
    // 短短的、先往外翘再轻轻下垂；扎头发的地方系薄荷绿蝴蝶结。下面的波波头照样披着。
    const k = r / 0.27;                                          // 按头的大小缩放
    const dir = new THREE.Vector3(-0.45, 0.85, -0.38).normalize();  // 左后上方，靠近头顶
    const tail = new THREE.Group();                              // 摆动用：走路时绕这里轻轻甩
    tail.position.set(0, y, 0).addScaledVector(dir, R * 0.97);
    b.add(tail);
    const out = dir.clone().add(new THREE.Vector3(0, -0.1, 0)).normalize();        // 第一段：朝外翘出来
    const root = new THREE.Group();
    root.quaternion.setFromUnitVectors(new THREE.Vector3(0, -1, 0), out);
    tail.add(root);
    const seg1 = [[0, 0.01], [0.045, 0], [0.06, -0.05], [0.062, -0.12], [0, -0.12]]
      .map(([rr, h]) => new THREE.Vector2(rr * k, h * k));
    root.add(new THREE.Mesh(new THREE.LatheGeometry(seg1, 24), hair));
    const hang = new THREE.Vector3(dir.x * 1.2, -1, dir.z * 1.2).normalize();       // 第二段：斜着往外下方垂，垂在波波头外面
    const drop = new THREE.Group();
    drop.position.set(0, -0.115 * k, 0);
    drop.quaternion.copy(root.quaternion.clone().invert())
      .multiply(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, -1, 0), hang));
    root.add(drop);
    const seg2 = [[0, 0.02], [0.055, 0], [0.078, -0.06], [0.08, -0.13], [0.06, -0.2], [0.03, -0.25], [0, -0.26]]
      .map(([rr, h]) => new THREE.Vector2(rr * k, h * k));
    drop.add(new THREE.Mesh(new THREE.LatheGeometry(seg2, 28), hair));
    // 蝴蝶结系在扎头发的地方，朝外
    const bow = new THREE.Group();
    const wing = (sx) => {
      const w = new THREE.Mesh(new THREE.SphereGeometry(r * 0.3, 18, 12), M.cap());
      w.scale.set(1.05, 0.7, 0.42); w.position.x = sx * r * 0.26; w.rotation.z = sx * 0.4; return w;
    };
    const knot = new THREE.Mesh(new THREE.SphereGeometry(r * 0.12, 12, 8), M.cap());
    knot.scale.z = 0.7;
    bow.add(wing(-1), wing(1), knot);
    bow.position.copy(tail.position).addScaledVector(dir, r * 0.1);
    bow.lookAt(bow.position.clone().add(dir));
    b.add(bow);
    this.parts.tail = tail;
  }

  // ---------- 斜挎报童包：包身在右胯，带子斜过胸口；包盖上印新闻篇数 ----------
  _satchel(b, { hipY, bodyR, strapTop, zScale = 1 }) {
    // 包身贴在右胯、斜朝前外侧（绕身体转 55°），包盖朝外
    const ang = THREE.MathUtils.degToRad(55);
    const bag = new THREE.Group();
    bag.position.set(Math.sin(ang) * (bodyR + 0.05), hipY, Math.cos(ang) * (bodyR + 0.05) * zScale);
    bag.rotation.y = ang;
    bag.add(new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.27, 0.09), M.bag()));
    // 包盖：带数字的贴图
    this.bagCanvas = document.createElement("canvas");
    this.bagCanvas.width = 128; this.bagCanvas.height = 128;
    this.bagTex = new THREE.CanvasTexture(this.bagCanvas);
    this.bagTex.colorSpace = THREE.SRGBColorSpace;
    const flap = new THREE.Mesh(new THREE.PlaneGeometry(0.28, 0.25), new THREE.MeshStandardMaterial({ map: this.bagTex, roughness: 0.9 }));
    flap.position.z = 0.047; bag.add(flap);
    b.add(bag);
    // 带子：贴着身体表面，从右胯包口斜过胸前到左肩，再从背后绕回来
    const strap = (front) => {
      const pts = [];
      for (let i = 0; i <= 16; i++) {
        const t = i / 16;
        const y = hipY + 0.12 + (strapTop - hipY - 0.12) * t;
        const a = front ? ang - t * THREE.MathUtils.degToRad(115) : ang + t * THREE.MathUtils.degToRad(245);
        const r = (bodyR + 0.03) * (1 - 0.3 * Math.max(0, (t - 0.75) / 0.25));   // 快到肩膀时收窄
        pts.push(new THREE.Vector3(Math.sin(a) * r, y, Math.cos(a) * r * zScale));   // 身体前后扁时，带子跟着扁
      }
      return new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 48, 0.024, 8, false), M.bag());
    };
    b.add(strap(true), strap(false));
  }

  setBag(n) {
    this.bagCount = n;
    const g = this.bagCanvas.getContext("2d"), w = 128;
    g.fillStyle = S.css(S.SHOP.restaurant); g.fillRect(0, 0, w, w);
    g.strokeStyle = S.css(S.PALETTE.ink); g.lineWidth = 5; g.strokeRect(10, 10, w - 20, w - 20);
    g.fillStyle = S.css(S.PALETTE.ink); g.textAlign = "center"; g.textBaseline = "middle";
    g.font = `76px ${S.FONT.display}`;
    g.fillText(String(n), w / 2, w / 2 + 6);
    this.bagTex.needsUpdate = true;
  }

  // 每帧调用：dt = 距上一帧的秒数
  update(dt) {
    this.blend += ((this.walking ? 1 : 0) - this.blend) * Math.min(1, dt * 8);
    const k = this.blend;
    if (k < 0.001 && !this.walking) { this.phase = 0; }
    this.phase += dt * 9 * k;
    const s = Math.sin(this.phase);
    // 玩具式：左右摇摆 ±8°，每摇一下蹦一下
    this.body.rotation.z = s * 0.14 * k;
    this.body.position.y = Math.abs(s) * 0.07 * k;
    this.body.rotation.x = 0.05 * k;       // 微微前倾
    if (this.parts.tail) {                  // 马尾：比身体慢半拍地左右甩，蹦起来时往后飘一点
      this.parts.tail.rotation.z = -Math.sin(this.phase - 0.8) * 0.3 * k;
      this.parts.tail.rotation.x = Math.abs(Math.sin(this.phase - 0.5)) * 0.15 * k;
    }
  }
}

export const PLAYER_HEIGHT = H;
