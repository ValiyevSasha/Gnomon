import * as THREE from "three";
import { OrbitControls } from "/static/vendor/OrbitControls.js";
import { CSS2DRenderer, CSS2DObject } from "/static/vendor/CSS2DRenderer.js";

const C = {
  bg: 0xf1f5f9, ground: 0xe2e8f0, slab: 0xcbd5e1, core: 0x94a3b8, room: 0xf8fafc,
  edge: 0x334155, sel: 0x2563eb, hover: 0x1d4ed8, glass: 0x93c5fd,
};

class Viewer {
  constructor(el, cb = {}) {
    this.el = el; this.cb = cb;
    this.scene = new THREE.Scene();
    this.scene.background = null;
    this.scene.fog = new THREE.Fog(C.bg, 320, 760);
    this.camera = new THREE.PerspectiveCamera(38, 1, 0.5, 3000);
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    el.appendChild(this.renderer.domElement);
    this.labels = new CSS2DRenderer();
    this.labels.domElement.className = "b3d-labels";
    el.appendChild(this.labels.domElement);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.maxPolarAngle = Math.PI * 0.495;
    this.controls.minDistance = 8;
    this.controls.maxDistance = 900;

    el.addEventListener("wheel", (e) => {
      const zoomKey = e.ctrlKey || e.metaKey;
      this.controls.enableZoom = zoomKey;
      if (!zoomKey && this.cb.wheelHint) this.cb.wheelHint();
    }, { capture: true, passive: true });
    el.addEventListener("pointerdown", () => { this.controls.enableZoom = true; }, { capture: true });

    this.scene.add(new THREE.HemisphereLight(0xffffff, 0xcbd5e1, 1.15));
    const sun = new THREE.DirectionalLight(0xffffff, 1.55);
    sun.position.set(-120, 200, 140);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    sun.shadow.bias = -0.0004;
    sun.shadow.normalBias = 0.02;
    this.sun = sun;
    this.scene.add(sun, sun.target);
    const fill = new THREE.DirectionalLight(0xdbeafe, 0.45);
    fill.position.set(160, 90, -120);
    this.scene.add(fill);

    const ground = new THREE.Mesh(new THREE.CircleGeometry(700, 64), new THREE.ShadowMaterial({ color: 0x0f172a, opacity: 0.12 }));
    ground.rotation.x = -Math.PI / 2; ground.position.y = -0.02; ground.receiveShadow = true;
    this.scene.add(ground);
    this.grid = new THREE.GridHelper(400, 80, 0xcbd5e1, 0xe2e8f0);
    this.grid.material.transparent = true;
    this.grid.material.opacity = 0.7;
    this.grid.position.y = 0.0;
    this.scene.add(this.grid);

    this.root = new THREE.Group();
    this.scene.add(this.root);
    this.ray = new THREE.Raycaster();
    this.ptr = new THREE.Vector2();
    this.explode = 0; this.iso = null; this.showLabels = true; this.facadeOn = true;
    this.selected = null; this.hovered = null; this.tween = null; this.running = true;

    const dom = this.renderer.domElement;
    dom.addEventListener("pointermove", (e) => this._hover(e));
    dom.addEventListener("pointerleave", () => this._setHover(null));
    let down = null;
    dom.addEventListener("pointerdown", (e) => (down = [e.clientX, e.clientY]));
    dom.addEventListener("pointerup", (e) => {
      if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 5) this._click(e);
      down = null;
    });
    new ResizeObserver(() => this.resize()).observe(el);
    this.resize();
    const loop = () => {
      requestAnimationFrame(loop);
      if (!this.running) return;
      this._step();
      this.controls.update();
      this.renderer.render(this.scene, this.camera);
      this.labels.render(this.scene, this.camera);
    };
    loop();
  }

  resize() {
    const w = this.el.clientWidth, h = this.el.clientHeight;
    if (!w || !h) return;
    this.camera.aspect = w / h; this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h); this.labels.setSize(w, h);
  }
  pause() { this.running = false; }
  resume() { this.running = true; this.resize(); }

  setModel(m) {
    this.model = m;
    const materials = new Set();
    this.root.traverse((o) => {
      if (o.geometry) o.geometry.dispose();
      if (o.material) materials.add(o.material);
    });
    materials.forEach((material) => material.dispose());
    this.facadeTexture?.dispose();
    this.lobbyTexture?.dispose();
    while (this.labels.domElement.firstChild) this.labels.domElement.firstChild.remove();
    this.root.clear();
    this.rooms = new Map(); this.floors = [];
    const fp = m.footprint;
    const xs = fp.map((p) => p[0]), ys = fp.map((p) => p[1]);
    this.cx = (Math.min(...xs) + Math.max(...xs)) / 2;
    this.cy = (Math.min(...ys) + Math.max(...ys)) / 2;
    this.span = Math.max(m.size.w, m.size.d, m.size.h);
    const shape = (poly, inset = 0) => {
      let pts = poly;
      if (inset) {
        const c = poly.reduce((a, p) => [a[0] + p[0] / poly.length, a[1] + p[1] / poly.length], [0, 0]);
        pts = poly.map(([x, y]) => {
          const dx = x - c[0], dy = y - c[1], L = Math.hypot(dx, dy) || 1;
          const k = Math.min(inset, L * 0.3) / L;
          return [x - dx * k, y - dy * k];
        });
      }
      return new THREE.Shape(pts.map(([x, y]) => new THREE.Vector2(x - this.cx, y - this.cy)));
    };
    const extrude = (poly, depth, inset = 0) => {
      const g = new THREE.ExtrudeGeometry(shape(poly, inset), { depth, bevelEnabled: false });
      g.rotateX(-Math.PI / 2);
      return g;
    };
    const slabMat = new THREE.MeshStandardMaterial({ color: C.slab, roughness: 0.9 });
    const coreMat = new THREE.MeshStandardMaterial({ color: C.core, roughness: 0.8 });
    const edgeMat = new THREE.LineBasicMaterial({ color: C.edge, transparent: true, opacity: 0.32 });
    const slabGeo = extrude(fp, 0.24);
    m.floors.forEach((f, fi) => {
      const g = new THREE.Group();
      g.userData = { floor: f, fi, base: f.elevation };
      g.position.y = f.elevation;
      const slab = new THREE.Mesh(slabGeo, slabMat.clone());
      slab.castShadow = slab.receiveShadow = true;
      slab.userData = { kind: "slab", floor: f };
      g.add(slab);
      for (const core of m.cores || []) {
        const cm = new THREE.Mesh(extrude(core, f.height * 0.9), coreMat.clone());
        cm.position.y = 0.24; cm.castShadow = true; cm.userData = { kind: "core" };
        g.add(cm);
      }
      const roomH = f.height * 0.8;
      for (const r of f.rooms) {
        const geo = extrude(r.poly, roomH, 0.14);
        const mat = new THREE.MeshStandardMaterial({ color: C.room, roughness: 0.75, metalness: 0.0 });
        const mesh = new THREE.Mesh(geo, mat);
        mesh.position.y = 0.24; mesh.castShadow = mesh.receiveShadow = true;
        mesh.userData = { kind: "room", room: r, floor: f, color: new THREE.Color(C.room) };
        const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geo, 30), edgeMat);
        mesh.add(edges);
        g.add(mesh);
        this.rooms.set(r.id, mesh);
        const c = r.poly.reduce((a, p) => [a[0] + p[0] / r.poly.length, a[1] + p[1] / r.poly.length], [0, 0]);
        const div = document.createElement("div");
        div.className = "b3d-room-label"; div.textContent = r.name.replace(/^Otaq\s+/, "");
        const lab = new CSS2DObject(div);
        lab.position.set(c[0] - this.cx, roomH + 0.6, -(c[1] - this.cy));
        lab.visible = false;
        mesh.userData.label = lab;
        g.add(lab);
      }
      const fdiv = document.createElement("div");
      fdiv.className = "b3d-floor-label"; fdiv.textContent = f.index;
      const fl = new CSS2DObject(fdiv);
      fl.position.set(Math.max(...xs) - this.cx + 3.2, f.height * 0.45, -(Math.min(...ys) - this.cy));
      g.add(fl);
      g.userData.label = fl;
      this.root.add(g);
      this.floors.push(g);
    });

    const makeCurtainTexture = (isLobby) => {
      const tile = document.createElement("canvas");
      tile.width = 256; tile.height = 256;
      const ctx = tile.getContext("2d");
      if (isLobby) {

        ctx.fillStyle = "#1e293b"; ctx.fillRect(0, 0, 256, 256);
        ctx.fillStyle = "#334155"; ctx.fillRect(0, 0, 256, 26);
        const g = ctx.createLinearGradient(0, 26, 180, 232);
        g.addColorStop(0, "#bfdbfe"); g.addColorStop(0.5, "#60a5fa"); g.addColorStop(1, "#1e3a5f");
        ctx.fillStyle = g;
        ctx.fillRect(14, 28, 106, 204);
        ctx.fillRect(136, 28, 106, 204);
        ctx.fillStyle = "rgba(255,255,255,0.16)";
        ctx.fillRect(22, 34, 26, 188);
        ctx.fillRect(144, 34, 26, 188);
        ctx.fillStyle = "#0f172a";
        ctx.fillRect(0, 232, 256, 24);
      } else {

        ctx.fillStyle = "#e2e8f0"; ctx.fillRect(0, 0, 256, 256);
        ctx.fillStyle = "#1e293b"; ctx.fillRect(10, 22, 236, 168);
        const g = ctx.createLinearGradient(0, 26, 160, 184);
        g.addColorStop(0, "#dbeafe"); g.addColorStop(0.45, "#60a5fa"); g.addColorStop(1, "#1e3a8a");
        ctx.fillStyle = g; ctx.fillRect(16, 28, 224, 156);

        ctx.fillStyle = "rgba(255,255,255,0.14)";
        ctx.fillRect(24, 32, 42, 146);
        ctx.fillRect(138, 32, 30, 146);

        ctx.fillStyle = "#1e293b";
        ctx.fillRect(126, 28, 4, 156);
        ctx.fillRect(16, 82, 224, 4);

        ctx.fillStyle = "#cbd5e1"; ctx.fillRect(0, 0, 8, 256); ctx.fillRect(248, 0, 8, 256);
        ctx.fillStyle = "#94a3b8"; ctx.fillRect(0, 194, 256, 4);
        ctx.fillStyle = "#475569"; ctx.fillRect(0, 242, 256, 14);
      }
      const tex = new THREE.CanvasTexture(tile);
      tex.wrapS = THREE.RepeatWrapping;
      tex.colorSpace = THREE.SRGBColorSpace;
      return tex;
    };

    this.lobbyTexture = makeCurtainTexture(true);
    this.facadeTexture = makeCurtainTexture(false);
    const lobbyMat = new THREE.MeshStandardMaterial({ map: this.lobbyTexture, side: THREE.DoubleSide, roughness: 0.45, metalness: 0.15 });
    const wallMat = new THREE.MeshStandardMaterial({ map: this.facadeTexture, side: THREE.DoubleSide, roughness: 0.52, metalness: 0.12 });

    const shell = new THREE.Group();
    const buildWallGeom = (floorList) => {
      const positions = [], uvs = [];
      for (const floor of floorList) {
        for (let i = 0; i < fp.length; i++) {
          const [ax, ay] = fp[i], [bx, by] = fp[(i + 1) % fp.length];
          const bays = Math.max(1, Math.round(Math.hypot(ax - bx, ay - by) / floor.height));
          const lo = floor.elevation, hi = lo + floor.height;
          const a = [ax - this.cx, lo, this.cy - ay], b = [bx - this.cx, lo, this.cy - by];
          const c = [b[0], hi, b[2]], d = [a[0], hi, a[2]];
          positions.push(...a, ...b, ...c, ...a, ...c, ...d);
          uvs.push(0, 0, bays, 0, bays, 1, 0, 0, bays, 1, 0, 1);
        }
      }
      const geo = new THREE.BufferGeometry();
      geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
      geo.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
      geo.computeVertexNormals();
      return geo;
    };

    if (m.floors.length) {
      const groundMesh = new THREE.Mesh(buildWallGeom([m.floors[0]]), lobbyMat);
      groundMesh.castShadow = true; groundMesh.receiveShadow = true;
      shell.add(groundMesh);
    }
    if (m.floors.length > 1) {
      const upperMesh = new THREE.Mesh(buildWallGeom(m.floors.slice(1)), wallMat);
      upperMesh.castShadow = true; upperMesh.receiveShadow = true;
      shell.add(upperMesh);
    }

    const plinth = new THREE.Mesh(extrude(fp, 0.36, -0.35), new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.85 }));
    plinth.position.y = -0.18; plinth.receiveShadow = true;
    shell.add(plinth);
    let bestLen = -1, bestEdge = null;
    for (let i = 0; i < fp.length; i++) {
      const [ax, ay] = fp[i], [bx, by] = fp[(i + 1) % fp.length];
      const len = Math.hypot(bx - ax, by - ay);
      if (len > bestLen) { bestLen = len; bestEdge = [[ax, ay], [bx, by]]; }
    }
    if (bestEdge && m.floors.length) {
      const [[ax, ay], [bx, by]] = bestEdge;
      const mx = (ax + bx) / 2 - this.cx, mz = this.cy - (ay + by) / 2;
      const angle = Math.atan2(-(by - ay), bx - ax);
      const cw = Math.min(8.4, bestLen * 0.28), cd = 2.6;
      const canopy = new THREE.Group();
      canopy.position.set(mx, m.floors[0].height * 0.88, mz);
      canopy.rotation.y = angle;
      const frame = new THREE.Mesh(new THREE.BoxGeometry(cw, 0.2, cd), new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.5, metalness: 0.3 }));
      const glassPane = new THREE.Mesh(new THREE.BoxGeometry(cw - 0.3, 0.08, cd - 0.3), new THREE.MeshStandardMaterial({ color: 0x93c5fd, transparent: true, opacity: 0.55, roughness: 0.2 }));
      glassPane.position.y = 0.08;
      canopy.add(frame, glassPane);
      shell.add(canopy);
    }

    const roof = new THREE.Mesh(extrude(fp, 0.2), new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.88 }));
    roof.position.y = m.size.h; roof.receiveShadow = true;
    shell.add(roof);
    const parapetH = 0.72;
    const paraPos = [];
    for (let i = 0; i < fp.length; i++) {
      const [ax, ay] = fp[i], [bx, by] = fp[(i + 1) % fp.length];
      const lo = m.size.h, hi = lo + parapetH;
      const a = [ax - this.cx, lo, this.cy - ay], b = [bx - this.cx, lo, this.cy - by];
      const c = [b[0], hi, b[2]], d = [a[0], hi, a[2]];
      paraPos.push(...a, ...b, ...c, ...a, ...c, ...d);
    }
    const paraGeo = new THREE.BufferGeometry();
    paraGeo.setAttribute("position", new THREE.Float32BufferAttribute(paraPos, 3));
    paraGeo.computeVertexNormals();
    shell.add(new THREE.Mesh(paraGeo, new THREE.MeshStandardMaterial({ color: 0x475569, side: THREE.DoubleSide, roughness: 0.7 })));
    for (const core of m.cores || []) {
      const ph = new THREE.Mesh(extrude(core, 2.2), new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.75 }));
      ph.position.y = m.size.h + 0.2; ph.castShadow = true;
      shell.add(ph);
    }

    this.trim = new THREE.LineBasicMaterial({ color: C.edge });
    for (const floor of m.floors) {
      const points = fp.map(([x, y]) => new THREE.Vector3(x - this.cx, floor.elevation + floor.height + 0.02, this.cy - y));
      shell.add(new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(points), this.trim));
    }
    shell.userData = { kind: "shell" };
    shell.visible = this.facadeOn;
    this.shell = shell;
    this.root.add(shell);

    const s = this.span * 0.9 + 20;
    Object.assign(this.sun.shadow.camera, { left: -s, right: s, top: s, bottom: -s, near: 1, far: 800 });
    this.sun.shadow.camera.updateProjectionMatrix();
    this.selected = null; this.hovered = null; this.iso = null;
    this._layout(true);
    this.view("3d", true);
  }

  zoom(f) {
    const t = this.controls.target.clone();
    const v = this.camera.position.clone().sub(t);
    const d = THREE.MathUtils.clamp(v.length() * f, this.controls.minDistance, this.controls.maxDistance);
    this.tween = { pos: t.clone().add(v.setLength(d)), target: t };
  }
  resetView() { this.view(this.curView || "3d"); }
  setExplode(v) { this.explode = v; this._layout(); this.view(this.curView || "3d"); }
  setFacade(on) { this.facadeOn = on; this.updateShell(); }
  updateShell() {
    if (this.shell) this.shell.visible = this.facadeOn && !this.telemetryMode && this.curView !== "plan" && this.iso === null && this.explode === 0;
  }
  setMeterColor(color, telemetryMode) {
    this.trim?.color.set(color || C.edge);
    this.floors?.forEach(g => g.children[0].material.color.set(color || C.slab));
    this.telemetryMode = telemetryMode;
    this.updateShell();
  }
  setLabels(on) { this.showLabels = on; this._labels(); }
  isolate(fi) { this.iso = fi; this._layout(); this._labels(); this.setFacade(this.facadeOn); if (fi !== null) this.view("plan"); else this.view("3d"); }

  _layout(instant) {
    if (!this.floors) return;
    this.floors.forEach((g, i) => {
      const lift = this.iso !== null && i > this.iso ? 14 + this.span * 0.15 : 0;
      g.userData.target = g.userData.base + i * this.explode + lift;
      if (instant) g.position.y = g.userData.target;
      const ghost = this.iso !== null && i !== this.iso;
      g.traverse((o) => {
        if (!o.material || o.isLineSegments) return;
        o.material.transparent = ghost;
        o.material.opacity = ghost ? (i > this.iso ? 0.0 : 0.25) : 1;
        o.material.depthWrite = !ghost;
        o.visible = !(ghost && i > this.iso);
      });
      g.children.forEach((o) => o.children.forEach((e) => { if (e.isLineSegments) e.visible = !ghost; }));
      if (g.userData.label) g.userData.label.visible = this.iso === null || i === this.iso;
    });
    this.updateShell();
  }

  _labels() {
    if (!this.floors) return;
    this.floors.forEach((g, i) => g.children.forEach((o) => {
      if (o.userData && o.userData.label && o.userData.kind === "room") o.userData.label.visible = this.showLabels && this.iso === i;
    }));
  }

  view(kind, instant) {
    if (!this.model) return;
    this.curView = kind;
    this.updateShell();
    const { w, d } = this.model.size;
    const h = this.model.size.h + this.explode * (this.floors.length - 1);
    const f = this.iso !== null ? this.floors[this.iso] : null;
    const fov = THREE.MathUtils.degToRad(this.camera.fov), asp = Math.max(this.camera.aspect, 0.5);
    const ty = f ? f.userData.target + 1.5 : h * 0.45;
    const target = new THREE.Vector3(0, ty, 0);
    let pos;
    if (kind === "plan") {

      const need = Math.max(d, w / asp) * 0.5 * 1.32;
      const up = need / Math.tan(fov / 2);
      pos = new THREE.Vector3(0, ty + up, up * 0.035);
    } else {
      const R = 0.5 * Math.sqrt(w * w + d * d + (f ? 16 : h * h));
      const dist = (R / Math.sin(Math.min(fov, fov * asp) / 2)) * 1.08;
      const dir = kind === "front" ? new THREE.Vector3(0, 0.08, 1) : new THREE.Vector3(0.62, 0.48, 0.78);
      pos = target.clone().add(dir.normalize().multiplyScalar(dist));
    }
    if (instant) { this.camera.position.copy(pos); this.controls.target.copy(target); this.tween = null; }
    else this.tween = { pos, target };
  }

  _step() {
    const now = performance.now(), dt = Math.min(0.1, ((now - (this._t || now)) / 1000) || 0.016);
    this._t = now;
    const k = 1 - Math.exp(-dt * 7);
    if (this.floors) this.floors.forEach((g) => {
      const t = g.userData.target;
      if (t !== undefined && Math.abs(g.position.y - t) > 0.01) g.position.y += (t - g.position.y) * k;
    });
    if (this.tween) {
      this.camera.position.lerp(this.tween.pos, k);
      this.controls.target.lerp(this.tween.target, k);
      if (this.camera.position.distanceTo(this.tween.pos) < 0.05) {
        this.camera.position.copy(this.tween.pos); this.controls.target.copy(this.tween.target); this.tween = null;
      }
    }
  }

  colorRooms(fn) {
    if (!this.rooms) return;
    for (const [id, mesh] of this.rooms) {
      const hex = fn(id, mesh.userData.room, mesh.userData.floor);
      mesh.userData.color.set(hex ?? C.room);
      if (mesh !== this.selected && mesh !== this.hovered) mesh.material.color.copy(mesh.userData.color);
    }
  }

  _pick(e) {
    const r = this.renderer.domElement.getBoundingClientRect();
    this.ptr.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    this.ray.setFromCamera(this.ptr, this.camera);
    const objs = [...this.rooms.values()].filter((m) => m.visible && m.material.opacity > 0.5);
    const hit = this.ray.intersectObjects(objs, false)[0];
    return hit ? hit.object : null;
  }
  _hover(e) {
    if (!this.rooms) return;
    const m = this._pick(e);
    this._setHover(m);
    if (this.cb.hover) this.cb.hover(m ? m.userData : null, e);
  }
  _setHover(m) {
    if (this.hovered === m) return;
    if (this.hovered && this.hovered !== this.selected) this.hovered.material.color.copy(this.hovered.userData.color);
    this.hovered = m;
    if (m && m !== this.selected) m.material.color.copy(m.userData.color).lerp(new THREE.Color(C.hover), 0.45);
    this.renderer.domElement.style.cursor = m ? "pointer" : "";
    if (!m && this.cb.hover) this.cb.hover(null);
  }
  _click(e) {
    const m = this._pick(e);
    this.select(m ? m.userData.room.id : null, true);
  }
  select(id, fromUser) {
    if (this.selected) { this.selected.material.color.copy(this.selected.userData.color); this.selected.material.emissive.set(0); }
    this.selected = id ? this.rooms.get(id) || null : null;
    if (this.selected) { this.selected.material.color.set(C.sel); this.selected.material.emissive.set(0x0b1f4a); }
    if (this.cb.select) this.cb.select(this.selected ? this.selected.userData : null, fromUser);
  }
  snapshot() { return this.renderer.domElement.toDataURL("image/png"); }
}

window.B3D = { Viewer };
window.dispatchEvent(new Event("b3d-ready"));
