import * as T from "three";
import gsap from "gsap";
import { products } from "./products";

// Position, pitch, yaw, roll, inspection scale.
const layout = [
  [0.49, -0.29, 0, 0.036, -0.25, 0, 1.18],
  [-0.12, 2.14, -0.54, 0.15, -0.28, -0.18, 3.18],
  [4.07, -1.44, 0.55, 0.18, -0.42, 0.02, 2.46],
  [2.56, 2.21, -1.1, 0.11, -0.27, -0.14, 2.18],
  [-4.03, -0.9, 0.69, -0.14, 0.42, 0.19, 2.55],
  [-1.97, -1.91, 2.12, -0.68, 0.23, -0.12, 3.09],
  [-3.7, -2.08, 1.68, 0.27, 0.27, 0.21, 3.25],
  [1.74, -1.94, 2.02, 0.22, -0.21, -0.12, 3.11],
  [-3.96, 1.37, -0.61, 0.09, 0.42, 0.22, 2.14],
  [-1.93, 2.54, -1.04, -0.12, -0.23, -0.25, 3.23],
  [-3.08, 2.89, -1.68, 0.14, -0.17, 0.17, 3.3],
];
export async function scene(
  host: HTMLElement,
  reduced: boolean,
  select: (i: number) => void,
) {
  const canvas = document.createElement("canvas");
  if (!canvas.getContext("webgl2", { alpha: true, antialias: true }))
    throw Error("WebGL unavailable");
  const assets = await products();
  const { objects, hdr, ink } = assets;
  const renderer = new T.WebGLRenderer({
    canvas,
    alpha: true,
    antialias: true,
  });
  host.appendChild(canvas);
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.65));
  renderer.toneMapping = T.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.03;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFShadowMap;
  const world = new T.Scene(),
    camera = new T.PerspectiveCamera(34, 1, 0.1, 80);
  world.environment = hdr;
  world.environmentIntensity = 0.86;
  world.environmentRotation.y = 0.73;
  const key = new T.DirectionalLight(0xfff6eb, 1.85);
  key.position.set(-4, 9, 5);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  Object.assign(key.shadow.camera, {
    left: -7,
    right: 7,
    top: 6,
    bottom: -6,
    near: 0.1,
    far: 26,
  });
  key.shadow.camera.updateProjectionMatrix();
  key.shadow.normalBias = 0.014;
  key.shadow.bias = -0.00035;
  key.shadow.radius = 4;
  const rim = new T.DirectionalLight(0xc4baff, 2.3);
  rim.position.set(3, 4, -5);
  const floor = new T.Mesh(
    new T.PlaneGeometry(30, 30),
    new T.ShadowMaterial({ opacity: 0.27, color: 0x110622 }),
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -2.67;
  floor.receiveShadow = true;
  world.add(key, rim, floor, ...objects);
  const state = objects.map(() => ({ turn: 0, tilt: 0, focus: 0, lift: 0 }));
  let index = 0,
    paused = reduced,
    visible = true,
    printing = true,
    hover = -1,
    frame = 0,
    time = 0,
    last = 0,
    distance = 14;
  const active = () => (index === objects.length ? 0 : index);
  const pointer = new T.Vector2(),
    look = new T.Vector2(),
    ray = new T.Raycaster();
  function draw() {
    const total = state.reduce((s, o) => s + o.focus, 0);
    objects.forEach((obj, j) => {
      const [x, y, z, rx, ry, rz, k] = layout[j],
        o = state[j],
        w = o.focus;
      const away = Math.min(1, total - w),
        home = 1 - w;
      obj.visible = away < 0.998;
      if (!obj.visible) return;
      const drift = Math.sin(time * 0.79 + j * 1.43);
      obj.position.set(
        x * home + Math.sign(x) * away * 5,
        y * home +
          0.48 * w * (j === 0 ? 1 : 0) +
          drift * (j ? 0.055 : 0.012) +
          o.lift * 0.12,
        z * home - away * 4,
      );
      obj.rotation.set(
        rx * home + o.tilt,
        ry + o.turn + drift * 0.034,
        rz * home,
      );
      obj.scale.setScalar(
        (home + w * k) * (1 - away * 0.97) * (1 + o.lift * 0.04),
      );
    });
    floor.material.opacity = 0.27 - 0.21 * total;
    camera.position.set(look.x * 0.85, 3.55 + look.y * 0.55, distance);
    camera.lookAt(0, -0.1, 0.18);
    renderer.render(world, camera);
  }
  function resize() {
    const w = host.clientWidth,
      h = host.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    distance = Math.max(13.55, 19.2 / camera.aspect);
    draw();
  }
  function tick(ms: number) {
    if (!visible || paused) return;
    if (ms - last >= 30) {
      const dt = Math.min(0.06, (ms - last) / 1000);
      last = ms;
      time += dt;
      if (printing && !active()) ink.offset.y = (ink.offset.y + dt * 0.063) % 2;
      look.lerp(pointer, 0.08);
      draw();
    }
    frame = requestAnimationFrame(tick);
  }
  function run() {
    cancelAnimationFrame(frame);
    if (visible && !paused) frame = requestAnimationFrame(tick);
    else draw();
  }
  function choose(i: number) {
    index = i;
    state.forEach((o, j) => {
      gsap.killTweensOf(o);
      const focus = i && j === active() ? 1 : 0;
      o.lift = 0;
      if (paused) o.focus = focus;
      else gsap.to(o, { focus, duration: 0.66, ease: "power3.inOut" });
    });
    select(i);
    draw();
  }
  function turn(a: number) {
    state[active()].turn += a;
    draw();
  }
  function activate() {
    if (!index) choose(objects.length);
    else if (!active()) printing = !printing;
    else turn(Math.PI / 2);
  }
  // Keep the narrow open slot between the plotter rollers tappable too.
  const pressBody = new T.Box3();
  for (const part of objects[0].children) {
    if (part instanceof T.Mesh) pressBody.expandByObject(part, true);
  }
  const localRay = new T.Ray(), inverse = new T.Matrix4();
  function pick(e: PointerEvent) {
    const rect = canvas.getBoundingClientRect();
    pointer.set(
      (2 * (e.clientX - rect.left)) / rect.width - 1,
      1 - (2 * (e.clientY - rect.top)) / rect.height,
    );
    if (index) return active();
    ray.setFromCamera(pointer, camera);
    let hit: T.Object3D | undefined = ray.intersectObjects(
      objects.filter((g) => g.visible),
      true,
    )[0]?.object;
    while (hit?.parent && hit.parent !== world) hit = hit.parent;
    if (!hit && objects[0].visible) {
      inverse.copy(objects[0].matrixWorld).invert();
      if (localRay.copy(ray.ray).applyMatrix4(inverse).intersectsBox(pressBody))
        return 0;
    }
    return objects.findIndex((o) => o === hit);
  }
  let drag = -1,
    x = 0,
    y = 0,
    moved = 0;
  function highlight(next: number) {
    if (next === hover) return;
    hover = next;
    canvas.style.cursor = next < 0 ? "default" : "grab";
    if (!paused && !index)
      state.forEach((o, i) =>
        gsap.to(o, {
          lift: i === next ? 1 : 0,
          duration: 0.24,
          overwrite: "auto",
        }),
      );
  }
  canvas.onpointerdown = (e) => {
    if (!e.isPrimary) return;
    drag = pick(e);
    if (drag < 0) return;
    canvas.setPointerCapture(e.pointerId);
    x = e.clientX;
    y = e.clientY;
    moved = 0;
  };
  canvas.onpointermove = (e) => {
    if (!e.isPrimary) return;
    if (drag < 0) {
      highlight(pick(e));
      return;
    }
    const o = state[drag];
    moved += Math.abs(e.clientX - x) + Math.abs(e.clientY - y);
    o.turn += (e.clientX - x) * 0.012;
    o.tilt = T.MathUtils.clamp(o.tilt + (e.clientY - y) * 0.007, -1.3, 1.3);
    x = e.clientX;
    y = e.clientY;
    draw();
  };
  canvas.onpointerup = (e) => {
    if (!e.isPrimary) return;
    if (drag >= 0 && moved < 5) {
      if (index) activate();
      else choose(drag || objects.length);
    }
    drag = -1;
  };
  canvas.onpointercancel = () => {
    drag = -1;
  };
  canvas.onpointerleave = () => {
    pointer.set(0, 0);
    highlight(-1);
  };
  const observer = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    run();
  });
  const size = new ResizeObserver(resize);
  observer.observe(host);
  size.observe(host);
  resize();
  run();
  return {
    choose,
    turn,
    activate,
    pause() {
      paused = !paused;
      if (paused) choose(index);
      run();
    },
    reset() {
      for (const o of state) o.turn = o.tilt = 0;
      look.set(0, 0);
      pointer.set(0, 0);
      printing = true;
      draw();
    },
    dispose() {
      observer.disconnect();
      size.disconnect();
      cancelAnimationFrame(frame);
      state.forEach((o) => gsap.killTweensOf(o));
      assets.dispose();
      floor.material.dispose();
      floor.geometry.dispose();
      key.shadow.dispose();
      renderer.dispose();
      canvas.remove();
    },
  };
}
