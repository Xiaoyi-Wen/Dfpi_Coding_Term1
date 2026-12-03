// 新闻小镇 · 天空：一个大球罩住整个小镇，地平线淡杏色、往上渐渐变成天蓝；几朵慢慢飘的奶白云
// 颜色只用调色板里的淡杏（PALETTE.sky）和天蓝（SHOP.plaza，调淡一点），不用蓝紫渐变。
//
//   import { makeSky } from "./street/sky.js";
//   const sky = makeSky();  scene.add(sky.group);  每帧 sky.update(dt)

import * as THREE from "three";
import * as S from "../lib/town_style.js";

export function makeSky({ radius = 260 } = {}) {
  const group = new THREE.Group();
  group.name = "sky";
  const horizon = new THREE.Color(S.PALETTE.sky);
  const top = new THREE.Color(S.SHOP.plaza).lerp(new THREE.Color(0xffffff), 0.25);   // 天蓝调淡一点
  const dome = new THREE.Mesh(
    new THREE.SphereGeometry(radius, 48, 24),
    new THREE.ShaderMaterial({
      side: THREE.BackSide, depthWrite: false, fog: false,
      uniforms: { horizon: { value: horizon }, top: { value: top } },
      vertexShader: `varying vec3 vDir; void main(){ vDir = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
      // 地平线以下保持淡杏；往上用平滑曲线过渡到天蓝
      fragmentShader: `uniform vec3 horizon; uniform vec3 top; varying vec3 vDir;
        void main(){ float h = clamp(vDir.y, 0.0, 1.0); float t = smoothstep(0.02, 0.55, h);
          gl_FragColor = vec4(mix(horizon, top, t), 1.0);
          #include <colorspace_fragment>
        }`,
    }));
  dome.renderOrder = -1;
  group.add(dome);

  // 云：几个奶白球挤成一朵，扁一点；平平地漂在远处
  const cloudMat = new THREE.MeshStandardMaterial({ color: S.PALETTE.cream, roughness: 1, fog: false,
    emissive: S.PALETTE.cream, emissiveIntensity: 0.35 });
  const clouds = [];
  let seed = 3;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 9; i++) {
    const c = new THREE.Group();
    const n = 4 + Math.floor(rnd() * 3);
    for (let k = 0; k < n; k++) {
      const r = 4 + rnd() * 4;
      const p = new THREE.Mesh(new THREE.SphereGeometry(r, 20, 14), cloudMat);
      p.position.set((k - n / 2) * 5 + rnd() * 2, rnd() * 2.5, rnd() * 3);
      c.add(p);
    }
    c.scale.set(1, 0.55, 0.7);
    const a = (i / 9) * Math.PI * 2 + rnd() * 0.4, d = 120 + rnd() * 70;
    c.position.set(Math.cos(a) * d, 45 + rnd() * 35, Math.sin(a) * d);
    c.lookAt(0, c.position.y, 0);
    c.userData.speed = 0.6 + rnd() * 0.8;
    group.add(c); clouds.push(c);
  }
  return {
    group,
    update(dt) {               // 云绕着小镇很慢地转
      for (const c of clouds) {
        const a = Math.atan2(c.position.z, c.position.x) + dt * c.userData.speed * 0.004;
        const d = Math.hypot(c.position.x, c.position.z);
        c.position.x = Math.cos(a) * d; c.position.z = Math.sin(a) * d;
        c.lookAt(0, c.position.y, 0);
      }
    },
  };
}
