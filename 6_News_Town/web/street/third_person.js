// 新闻小镇 · 第三人称操作 + "站点"（走近按 E 的地方）
//
// 操作：点一下画面锁定鼠标 → 鼠标左右移动转镜头方向；W/A/S/D（或方向键）走路；走到站点附近出现提示，按 E 进入；
//       在站点里按 W/A/S/D 或 Esc 离开，镜头缓动回小人身后。
// 镜头：在小人身后约 4 m、高 2.2 m，看向小人头部前方，视角 50°；跟随有缓动；离墙太近就往小人身边拉近，不穿墙。
// 站点：每个站点提供 { id, point(), radius, prompt, shot(camera) → {position, lookAt}, start?(bag), stop?(), done?(), message? }
//       这和电视、餐厅、服装店、剧院约定的"机位 + 触发点 + 开始"三件套是同一种形式。
//       另外两个街道自己加的开关：needsBag（袋子里不到 2 篇不让进，提示先去报刊亭）、
//       stayOnMove（在站点里按 W/A/S/D 不离开，比如报刊亭要打字搜索；只能 Esc 或站点自己结束）。
//       start(bag) 的 bag = 购物袋里新闻 id 的数组（复制一份，店里改它不影响袋子）。
//
//   const tp = new ThirdPerson({ camera, player, dom: renderer.domElement, walkable, cameraFree, stations, hud, bag });
//   每帧：tp.update(dt)

import * as THREE from "three";

const UP = new THREE.Vector3(0, 1, 0);

export class ThirdPerson {
  constructor({ camera, player, dom, walkable, cameraFree, stations = [], hud = null, bag = null,
                distance = 4, height = 2.2, speed = 3.2 }) {
    Object.assign(this, { camera, player, dom, walkable, cameraFree, stations, hud, bag, distance, height, speed });
    this.yaw = Math.PI;                    // 镜头朝向（0 = 看向 +z）；出发时看向 -z（往镇子里）
    this.keys = new Set();
    this.mode = "walk";                    // walk 在街上走 / station 在站点里
    this.active = null;                    // 当前站点
    this.near = null;                      // 附近可以按 E 的站点
    this.camPos = new THREE.Vector3();
    this.camLook = new THREE.Vector3();
    this.shot = null;
    this._bind();
    this._snap();
  }

  _bind() {
    // 点一下锁定鼠标（有的环境不允许锁定，比如嵌在别的页面里：那就按住鼠标左右拖来转镜头）
    this.dom.addEventListener("click", () => {
      if (this.mode !== "walk" || !this.dom.requestPointerLock) return;
      if (window.top !== window) return;          // 嵌在别的页面里（比如编辑器的预览窗）不能锁定鼠标，直接用拖动
      try { const r = this.dom.requestPointerLock(); if (r && r.catch) r.catch(() => {}); } catch (e) { /* 不支持就用拖动 */ }
    });
    let dragging = false;
    this.dom.addEventListener("pointerdown", () => { dragging = true; });
    addEventListener("pointerup", () => { dragging = false; });
    addEventListener("mousemove", e => {
      if (this.mode !== "walk") return;
      if (document.pointerLockElement === this.dom || dragging) this.yaw -= e.movementX * 0.0025;   // 只转镜头方向，不转场景
    });
    addEventListener("keydown", e => {
      if (e.target && e.target.closest && e.target.closest("input, textarea") && e.key !== "Escape") return;   // 在输入框里打字
      const k = e.key.toLowerCase();
      if (["w", "a", "s", "d", "arrowup", "arrowdown", "arrowleft", "arrowright"].includes(k)) {
        this.keys.add(k);
        if (this.mode === "station" && !this.active.stayOnMove) this.leave();
        e.preventDefault();
      }
      if (k === "e" && this.mode === "walk" && this.near) this.enter(this.near);   // 在这次按键里调用 start（浏览器才允许出声）
      if (k === "escape" && this.mode === "station") this.leave();
    });
    addEventListener("keyup", e => this.keys.delete(e.key.toLowerCase()));
    addEventListener("blur", () => this.keys.clear());
  }

  // 镜头理想位置：小人身后、偏上，看向小人头部前方
  _followTargets() {
    const p = this.player.group.position;
    const back = new THREE.Vector3(Math.sin(this.yaw), 0, Math.cos(this.yaw)).multiplyScalar(-this.distance);
    const head = new THREE.Vector3(p.x, 1.45, p.z);
    let want = head.clone().add(back).setY(this.height);
    // 不穿墙：从小人头部往理想位置一点点走，走到第一个不能放镜头的地方就停在它前面
    if (!this.cameraFree(want)) {
      const dir = want.clone().sub(head);
      let best = 0.15;
      for (let t = 0.15; t <= 1.0001; t += 0.05) {
        if (this.cameraFree(head.clone().addScaledVector(dir, t))) best = t; else break;
      }
      want = head.clone().addScaledVector(dir, best);
    }
    const look = head.clone().add(new THREE.Vector3(Math.sin(this.yaw), 0, Math.cos(this.yaw)).multiplyScalar(2.2));
    return { want, look };
  }
  _snap() {
    const { want, look } = this._followTargets();
    this.camPos.copy(want); this.camLook.copy(look);
  }

  enter(st) {
    if (st.needsBag && !(this.bag && this.bag.ready)) {          // 袋子不够：不进，提示先去报刊亭
      if (this.hud && this.hud.flash) this.hud.flash("Pick 2–8 stories at the news kiosk first");
      return;
    }
    this.mode = "station";
    this.active = st;
    this.keys.clear();
    if (document.pointerLockElement) document.exitPointerLock();
    if (st.start) st.start(this.bag ? [...this.bag.ids] : []);
    this.shot = st.shot(this.camera);
    this.player.walking = false;
    if (!st.keepPlayer) this._fadePlayer(false);
    if (this.hud) this.hud.station(st);
  }
  leave() {
    const st = this.active;
    if (!st) return;
    if (st.stop) st.stop();
    this.mode = "walk";
    this.active = null;
    this.shot = null;
    this._fadePlayer(true);
    if (this.hud) this.hud.station(null);
  }
  _fadePlayer(show) { this.player.group.visible = show; }

  update(dt) {
    const p = this.player.group.position;
    if (this.mode === "walk") {
      // 方向：W 往镜头前方走，A/D 左右平移，S 后退；小人转身朝走的方向
      const f = (this.keys.has("w") || this.keys.has("arrowup") ? 1 : 0) - (this.keys.has("s") || this.keys.has("arrowdown") ? 1 : 0);
      let r = (this.keys.has("d") ? 1 : 0) - (this.keys.has("a") ? 1 : 0);
      if (this.keys.has("arrowleft")) this.yaw += dt * 1.8;          // 没锁鼠标时，用左右方向键转镜头
      if (this.keys.has("arrowright")) this.yaw -= dt * 1.8;
      const fwd = new THREE.Vector3(Math.sin(this.yaw), 0, Math.cos(this.yaw));
      const right = new THREE.Vector3().crossVectors(fwd, UP);
      const move = fwd.multiplyScalar(f).add(right.multiplyScalar(r));
      const moving = move.lengthSq() > 0;
      this.player.walking = moving;
      if (moving) {
        move.normalize().multiplyScalar(this.speed * dt);
        // 分开试 x、z：撞墙时可以沿着墙滑
        if (this.walkable(p.x + move.x, p.z)) p.x += move.x;
        if (this.walkable(p.x, p.z + move.z)) p.z += move.z;
        const want = Math.atan2(move.x, move.z);
        let d = want - this.player.group.rotation.y;
        d = Math.atan2(Math.sin(d), Math.cos(d));
        this.player.group.rotation.y += d * Math.min(1, dt * 10);
      }
      // 附近的站点
      this.near = null;
      let bestD = Infinity;
      for (const st of this.stations) {
        const q = st.point();
        const dd = Math.hypot(q.x - p.x, q.z - p.z);
        if (dd < st.radius && dd < bestD) { this.near = st; bestD = dd; }
      }
      if (this.hud) this.hud.prompt(this.near ? this.near.prompt : "");
      const { want, look } = this._followTargets();
      this.camPos.lerp(want, Math.min(1, dt * 5));
      this.camLook.lerp(look, Math.min(1, dt * 6));
    } else {
      // 在站点里：镜头缓动到站点给的机位；站点自己说结束了（比如电视播完）就回到街上
      this.camPos.lerp(this.shot.position, Math.min(1, dt * 3));
      this.camLook.lerp(this.shot.lookAt, Math.min(1, dt * 3));
      if (this.active.done && this.active.done()) this.leave();
    }
    this.player.update(dt);
    this.camera.position.copy(this.camPos);
    this.camera.lookAt(this.camLook);
  }
}
