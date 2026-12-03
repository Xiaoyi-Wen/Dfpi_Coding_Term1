// 新闻小镇 · 街道小物件：用来把空地方填满（全部左右对称地摆）
//   makeTree      盆栽造型树（奶白花盆 + 修剪成球 / 圆锥的薄荷绿树冠）
//   makeLamp      复古路灯（深藏青灯杆 + 奶白灯罩）
//   makePole      木电线杆（横担 + 奶白瓷瓶），makeWires 在两根电线杆之间拉下垂的电线
//   makeBench     长椅
//   makePlanter   长条花箱
// 局部坐标：原点在底部中心。

import * as THREE from "three";
import * as S from "../lib/town_style.js";

const shadowAll = (g) => { g.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } }); return g; };
const leaf = () => S.mat.wall(S.SHOP.kiosk);     // 树冠：薄荷绿（调色板）
const wood = () => S.mat.wall(S.PALETTE.seam);   // 树干、电线杆、长椅：石板缝的暖灰（调色板），像刷了漆的木头

export function makeTree({ shape = "ball", height = 3.2 } = {}) {
  const g = new THREE.Group();
  const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.34, 0.6, 24), S.mat.trim());
  pot.position.y = 0.3; g.add(pot);
  const rim = new THREE.Mesh(new THREE.TorusGeometry(0.42, 0.05, 8, 24), S.mat.trim());
  rim.rotation.x = Math.PI / 2; rim.position.y = 0.6; g.add(rim);
  const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.08, height * 0.55, 10), wood());
  trunk.position.y = 0.6 + height * 0.275; g.add(trunk);
  if (shape === "ball") {
    const c = new THREE.Mesh(new THREE.SphereGeometry(height * 0.26, 28, 20), leaf());
    c.position.y = 0.6 + height * 0.62; g.add(c);
  } else if (shape === "double") {
    for (const [y, r] of [[0.48, 0.17], [0.8, 0.13]]) {
      const c = new THREE.Mesh(new THREE.SphereGeometry(height * r, 24, 16), leaf());
      c.position.y = 0.6 + height * y; g.add(c);
    }
  } else {
    const c = new THREE.Mesh(new THREE.ConeGeometry(height * 0.2, height * 0.7, 24), leaf());
    c.position.y = 0.6 + height * 0.55; g.add(c);
  }
  return shadowAll(g);
}

export function makeLamp({ height = 3.6 } = {}) {
  const g = new THREE.Group();
  const ink = S.mat.ink();
  const base = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.22, 0.4, 16), ink); base.position.y = 0.2; g.add(base);
  const post = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.07, height, 12), ink); post.position.y = height / 2; g.add(post);
  const cap = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.1, 0.12, 12), ink); cap.position.y = height + 0.02; g.add(cap);
  const globe = new THREE.Mesh(new THREE.SphereGeometry(0.24, 24, 16),
    new THREE.MeshStandardMaterial({ color: S.PALETTE.cream, roughness: 0.6, emissive: 0xFFE9C8, emissiveIntensity: 0.25 }));
  globe.position.y = height + 0.3; g.add(globe);
  const hat = new THREE.Mesh(new THREE.ConeGeometry(0.2, 0.18, 16), ink); hat.position.y = height + 0.6; g.add(hat);
  return shadowAll(g);
}

// 电线杆：顶端一根横担，横担两头各一个瓷瓶；wireTops = 电线挂点（局部坐标）
export function makePole({ height = 7.2, arm = 1.3 } = {}) {
  const g = new THREE.Group();
  const w = wood();
  const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.13, height, 12), w); pole.position.y = height / 2; g.add(pole);
  const cross = new THREE.Mesh(new THREE.BoxGeometry(arm, 0.1, 0.12), w); cross.position.y = height - 0.45; g.add(cross);
  const tops = [];
  for (const sx of [-1, 1]) {
    const ins = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.07, 0.16, 10), S.mat.trim());
    ins.position.set(sx * (arm / 2 - 0.08), height - 0.32, 0); g.add(ins);
    tops.push(new THREE.Vector3(sx * (arm / 2 - 0.08), height - 0.24, 0));
  }
  g.userData.wireTops = tops;
  return shadowAll(g);
}

// 两根电线杆之间拉电线（世界坐标的挂点 a、b），中间往下垂 sag 米
export function makeWires(pairs, { sag = 0.55 } = {}) {
  const g = new THREE.Group();
  const m = S.mat.ink();
  for (const [a, b] of pairs) {
    const pts = [];
    for (let i = 0; i <= 20; i++) {
      const t = i / 20;
      const p = a.clone().lerp(b, t);
      p.y -= Math.sin(t * Math.PI) * sag;
      pts.push(p);
    }
    g.add(new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 40, 0.012, 5, false), m));
  }
  return g;
}

export function makeBench() {
  const g = new THREE.Group();
  const w = wood(), ink = S.mat.ink();
  for (let i = 0; i < 3; i++) {
    const s = new THREE.Mesh(new THREE.BoxGeometry(1.7, 0.05, 0.13), w); s.position.set(0, 0.45, -0.17 + i * 0.16); g.add(s);
  }
  for (let i = 0; i < 2; i++) {
    const s = new THREE.Mesh(new THREE.BoxGeometry(1.7, 0.13, 0.05), w); s.position.set(0, 0.68 + i * 0.18, -0.26); g.add(s);
  }
  for (const sx of [-1, 1]) {
    const leg = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.45, 0.42), ink); leg.position.set(sx * 0.72, 0.225, -0.02); g.add(leg);
    const back = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.5, 0.06), ink); back.position.set(sx * 0.72, 0.7, -0.26); g.add(back);
  }
  return shadowAll(g);
}

export function makePlanter({ length = 2.4, color = S.SHOP.kiosk } = {}) {
  const g = new THREE.Group();
  const box = new THREE.Mesh(new THREE.BoxGeometry(length, 0.55, 0.6), S.mat.trim()); box.position.y = 0.275; g.add(box);
  const n = Math.round(length / 0.32);
  for (let i = 0; i < n; i++) {                              // 一排圆圆的小灌木 + 几朵店色小花
    const x = -length / 2 + (i + 0.5) * length / n;
    const b = new THREE.Mesh(new THREE.SphereGeometry(0.2, 16, 12), leaf()); b.position.set(x, 0.62, 0); g.add(b);
    if (i % 2 === 0) {
      const f = new THREE.Mesh(new THREE.SphereGeometry(0.06, 10, 8), S.mat.wall(color)); f.position.set(x, 0.82, 0.08); g.add(f);
    }
  }
  return shadowAll(g);
}
