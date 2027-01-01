import * as T from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { HDRLoader } from "three/examples/jsm/loaders/HDRLoader.js";

// Bake author transforms before sizing. The source files use different units and pivots.
function prepare(source: T.Group, size: number, pitch = 0, yaw = 0) {
  const model = new T.Group();
  source.updateMatrixWorld(true);
  source.traverse((node) => {
    if (!(node instanceof T.Mesh)) return;
    const geo = node.geometry.clone().applyMatrix4(node.matrixWorld);
    geo.rotateX(pitch).rotateY(yaw);
    const part = new T.Mesh(geo, node.material);
    part.castShadow = part.receiveShadow = true;
    model.add(part);
  });
  const bounds = new T.Box3().setFromObject(model, true);
  const center = bounds.getCenter(new T.Vector3());
  const dims = bounds.getSize(new T.Vector3());
  const k = size / Math.max(dims.x, dims.y, dims.z);
  model.children.forEach((child) => {
    if (child instanceof T.Mesh)
      child.geometry.translate(-center.x, -center.y, -center.z).scale(k, k, k);
  });
  return model;
}

export async function products() {
  const loader = new GLTFLoader().setPath("/studio/");
  const images = new T.TextureLoader().setPath("/prints/");
  const [models, prints, hdr] = await Promise.all([
    Promise.all(
      [
        "plotter",
        "mug",
        "carton",
        "shirt",
        "book",
        "cards",
        "pen",
        "bands",
        "paper",
      ].map(async (n) => (await loader.loadAsync(n + ".glb")).scene),
    ),
    Promise.all(
      ["astro", "dream", "photo"].map(async (n) => {
        const tex = await images.loadAsync(n + ".webp");
        tex.colorSpace = T.SRGBColorSpace;
        tex.anisotropy = 4;
        return tex;
      }),
    ),
    new HDRLoader().loadAsync("/studio/studio.hdr"),
  ]);
  hdr.mapping = T.EquirectangularReflectionMapping;
  const upright = Math.PI / 2;
  const press = prepare(models[0], 6.95);
  const mug = prepare(models[1], 1.82, 0, -upright);
  const box = prepare(models[2], 2.12, 0, upright);
  const shirt = prepare(models[3], 2.52);
  const book = prepare(models[4], 2.14, upright);
  const cards = prepare(models[5], 1.8, upright);
  cards.children.forEach((child) => {
    if (child instanceof T.Mesh) child.geometry.rotateZ(upright);
  });
  const pen = prepare(models[6], 2.05);
  const band = prepare(models[7], 1.78);
  // Retain the imported surface geometry, including the edges of the page.
  const page = (i: number, width: number, height: number, feed = false) => {
    const group = prepare(models[8], 1, upright);
    const surface = group.children[0] as T.Mesh<
      T.BufferGeometry,
      T.MeshStandardMaterial
    >;
    const geo = surface.geometry;
    geo.computeBoundingBox();
    const dims = geo.boundingBox!.getSize(new T.Vector3());
    const pos = geo.getAttribute("position");
    const uv = geo.getAttribute("uv");
    for (let j = 0; j < pos.count; j++) {
      const x = pos.getX(j) / dims.x,
        y = pos.getY(j) / dims.y;
      uv.setXY(j, x + 0.5, y + 0.5);
      const v = 0.5 - y;
      if (feed)
        pos.setXYZ(
          j,
          x * width,
          -0.18 - height * v,
          0.1 + 1.42 * (1 - Math.exp(-v * 4)) + 0.28 * v * v,
        );
      else
        pos.setXYZ(
          j,
          x * width,
          y * height,
          width * (x * x * 0.21 + 0.03 * Math.sin(4 * y)),
        );
    }
    geo.computeVertexNormals();
    geo.computeBoundingBox();
    geo.computeBoundingSphere();
    surface.material = new T.MeshStandardMaterial({
      map: prints[i],
      side: T.DoubleSide,
      roughness: 0.47,
    });
    return group;
  };
  const feed = page(1, 4.32, 1.63, true);
  press.add(feed);
  const film = feed.children[0] as T.Mesh<
    T.BufferGeometry,
    T.MeshStandardMaterial
  >;
  const ink = prints[1].clone();
  ink.wrapT = T.MirroredRepeatWrapping;
  ink.repeat.y = 0.65;
  film.material.map = ink;
  for (const child of press.children) {
    if (!(child instanceof T.Mesh)) continue;
    const m = child.material;
    if (m.name === "cater_1") {
      m.color.set(0xf6f4ef);
      m.roughness = 0.32;
    }
    if (m.name === "cater_2") {
      m.metalness = 0.54;
      m.roughness = 0.28;
    }
    if (m.name === "Plastica_nera") m.color.set(0x202127);
    if (m.name === "Metallo") {
      m.metalness = 0.92;
      m.roughness = 0.21;
    }
  }
  for (const child of mug.children) {
    if (!(child instanceof T.Mesh)) continue;
    const m = child.material;
    m.metalness = 0;
    m.roughness = 0.18;
    m.color.set(0xfffaf6);
    if (m.name === "Body") {
      const pos = child.geometry.getAttribute("position");
      const uv = new T.BufferAttribute(new Float32Array(pos.count * 2), 2);
      for (let i = 0; i < pos.count; i++)
        uv.setXY(
          i,
          0.5 + Math.atan2(pos.getX(i) + 0.26, pos.getZ(i)) / Math.PI,
          0.5 + pos.getY(i) / 1.5,
        );
      child.geometry.setAttribute("uv", uv);
      m.map = prints[1];
    }
  }
  for (const child of band.children)
    if (child instanceof T.Mesh) {
      child.material.metalness = 0;
      child.material.roughness = 0.61;
    }
  const stack = cards.children[0] as T.Mesh<
    T.BufferGeometry,
    T.MeshStandardMaterial
  >;
  const pos = stack.geometry.getAttribute("position");
  const uv = new T.BufferAttribute(new Float32Array(pos.count * 2), 2);
  for (let i = 0; i < pos.count; i++)
    uv.setXY(i, 0.5 + pos.getX(i) / 1.8, 0.5 + pos.getY(i) / 1.2);
  stack.geometry.setAttribute("uv", uv);
  stack.material.map = prints[0];
  stack.material.color.set(0xffffff);
  const objects = [
    press,
    mug,
    box,
    shirt,
    book,
    cards,
    pen,
    band,
    page(0, 2.18, 2.56),
    page(1, 1.43, 1.67),
    page(2, 1.36, 1.62),
  ];
  return {
    objects,
    hdr,
    ink,
    dispose() {
      const maps = new Set<T.Texture>([...prints, ink, hdr]);
      for (const group of [...models, ...objects])
        group.traverse((o) => {
          if (!(o instanceof T.Mesh)) return;
          o.geometry.dispose();
          for (const value of Object.values(o.material))
            if (value instanceof T.Texture) maps.add(value);
          o.material.dispose();
        });
      maps.forEach((m) => {
        m.dispose();
        if (m.image instanceof ImageBitmap) m.image.close();
      });
    },
  };
}
