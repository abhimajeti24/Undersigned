/** The blister pack in the hero. Shapes come from Blender (web/art/pack.py); print and light are added here. */
import { Environment, Lightformer, useGLTF, useTexture } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Suspense, useEffect, useMemo, useRef } from "react";
import { createRoot } from "react-dom/client";
import * as THREE from "three";
import backUrl from "./back.webp";
import frontUrl from "./front.webp";
import packUrl from "./pack.glb?url";

const GAP = 7; // the clause that is not in the lease
const FINE = 9; // nothing wrong here, so it stays sealed
const pocketAt = (i: number) => new THREE.Vector3(i % 2 ? 2.25 : -2.25, 5.24 - Math.floor(i / 2) * 2.75, 0);
const POCKETS = Array.from({ length: 10 }, (_, i) => pocketAt(i));
const GRAVITY = 46;

export type Scroll = { progress: number; changed: () => void };
type Props = { scroll: Scroll; show: (pocket: number) => void; ready: () => void };

const { smoothstep, lerp, damp } = THREE.MathUtils;

/** A small repeating bump: the pressed grid you feel on real foil. */
function grid() {
  const size = 32;
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++)
    for (let x = 0; x < size; x++) {
      const wave = Math.abs(Math.sin(((x + y) / size) * Math.PI) * Math.sin(((x - y) / size) * Math.PI));
      data.fill(wave * 255, (y * size + x) * 4, (y * size + x) * 4 + 4);
    }
  const texture = new THREE.DataTexture(data, size, size);
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.magFilter = THREE.LinearFilter;
  texture.minFilter = THREE.LinearMipmapLinearFilter;
  texture.generateMipmaps = true;
  texture.anisotropy = 8;
  texture.repeat.set(40, 64);
  texture.needsUpdate = true;
  return texture;
}

/**
 * What a pocket does to the foil under it: a dark line where the plastic bends the light, and the soft shadow of the
 * capsule. Metal shows no ordinary shadows, so both are painted.
 */
function shade(full: boolean) {
  const [w, h] = [192, 112];
  const data = new Uint8Array(w * h * 4);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      // distance from the line down the middle of the capsule
      const far = Math.hypot(Math.max(Math.abs(x - w / 2) - 40, 0), y - h / 2);
      const rim = Math.exp(-(((far - 45) / 5) ** 2)) * (0.62 - 0.3 * ((x + y) / (w + h)));
      data.fill(255 * Math.max(rim, (full ? 0.8 : 0.42) * (1 - smoothstep(far, 12, full ? 50 : 62))), (y * w + x) * 4, (y * w + x) * 4 + 4);
    }
  const texture = new THREE.DataTexture(data, w, h);
  texture.magFilter = texture.minFilter = THREE.LinearFilter;
  texture.needsUpdate = true;
  return texture;
}

function foil(print: THREE.Texture, side: THREE.Side) {
  print.colorSpace = THREE.SRGBColorSpace;
  print.anisotropy = 8;
  print.flipY = false; // glTF counts from the top
  // The foil is pale and the ink is dark, so the same picture also says which parts are metal.
  const ink = print.clone();
  ink.colorSpace = THREE.NoColorSpace;
  if (side === THREE.BackSide)
    for (const texture of [print, ink]) {
      texture.wrapS = THREE.RepeatWrapping;
      texture.repeat.x = -1;
      texture.offset.x = 1;
      texture.needsUpdate = true;
    }
  return new THREE.MeshStandardMaterial({
    map: print,
    metalnessMap: ink,
    metalness: 1,
    roughness: 0.36,
    envMapIntensity: side === THREE.BackSide ? 1.25 : 0.68, // the front already faces the lights
    bumpMap: grid(),
    bumpScale: 0.55,
    side,
  });
}

function Pack({ scroll, show, ready }: Props) {
  const { nodes } = useGLTF(packUrl, false, false) as unknown as { nodes: Record<string, THREE.Object3D> };
  const [front, back] = useTexture([frontUrl, backUrl]) as [THREE.Texture, THREE.Texture];
  const { invalidate, viewport, gl } = useThree();
  const pack = useRef<THREE.Group>(null!);
  const pointer = useRef({ x: 0, y: 0 });

  const made = useMemo(() => {
    const clear = new THREE.MeshStandardMaterial({
      color: "#000", // black plus added light: only the reflections show
      roughness: 0.07,
      envMapIntensity: 0.75,
      transparent: true,
      blending: THREE.CustomBlending, // adds light, and leaves the see-through canvas see-through
      blendSrc: THREE.OneFactor,
      blendDst: THREE.OneFactor,
      blendSrcAlpha: THREE.ZeroFactor,
      blendDstAlpha: THREE.OneFactor,
      depthWrite: false,
      side: THREE.DoubleSide,
    });
    const shell = (color: string) =>
      new THREE.MeshPhysicalMaterial({ color, roughness: 0.3, envMapIntensity: 0.85, clearcoat: 0.55, clearcoatRoughness: 0.1 });
    const red = shell("#b3154a");
    const pale = shell("#f5c6d4");
    const green = shell("#0e4b36");
    const sides = [foil(front, THREE.FrontSide), foil(back, THREE.BackSide)];
    const [soft, bare] = [shade(true), shade(false)];
    const mesh = (name: string) => nodes[name] as THREE.Mesh;

    const sheet = sides.map((material) => new THREE.Mesh(mesh("sheet").geometry, material));
    const pockets = POCKETS.map((at, i) => {
      const dome = new THREE.Mesh(mesh("dome").geometry, clear);
      dome.position.copy(at).setZ(0.01);
      const seals = sides.map((material) => {
        const seal = new THREE.Mesh(mesh(`patch_front_${i}`).geometry, material);
        seal.position.copy(at);
        return seal;
      });
      const shadow = new THREE.Mesh(
        new THREE.PlaneGeometry(3.3, 1.92),
        new THREE.MeshBasicMaterial({ color: "#3b0f22", alphaMap: i === GAP ? bare : soft, transparent: true, depthWrite: false }),
      );
      shadow.position.set(at.x, at.y, 0.03);
      const pill = i === GAP ? null : (nodes.capsule as THREE.Group).clone();
      pill?.traverse((part) => {
        if (part instanceof THREE.Mesh)
          part.material = part.material.name.endsWith("white") ? pale : i === FINE ? green : red;
      });
      const rest = new THREE.Object3D(); // where the capsule sits inside the pack
      rest.position.copy(at).setZ(0.47);
      rest.rotation.set(i * 1.7, 0, i % 3 === 1 ? Math.PI : 0);
      return { dome, seals, shadow, pill, rest, pressed: 0, out: 0, way: i % 2 ? 1 : -1, i };
    });
    return { sheet, pockets };
  }, [nodes, front, back]);

  /* Draw only when something changes: a scroll, the pointer, or a capsule still falling. */
  useEffect(() => {
    scroll.changed = invalidate;
    const look = (event: PointerEvent) => {
      if (event.pointerType !== "mouse") return;
      pointer.current = { x: event.clientX / innerWidth - 0.5, y: event.clientY / innerHeight - 0.5 };
      invalidate();
    };
    addEventListener("pointermove", look, { passive: true });
    ready();
    return () => removeEventListener("pointermove", look);
  }, [invalidate, ready, scroll]);

  const eased = useRef({ x: 0, y: 0 });
  const scratch = useMemo(() => ({ at: new THREE.Vector3(), turn: new THREE.Quaternion(), size: new THREE.Vector3(), out: new THREE.Vector3(), spin: new THREE.Quaternion(), axis: new THREE.Vector3() }), []);

  useFrame((_, delta) => {
    const step = Math.min(delta, 0.05);
    const p = scroll.progress;
    const wide = viewport.width > viewport.height;
    const look = eased.current;
    look.x = damp(look.x, pointer.current.x, 5, step);
    look.y = damp(look.y, pointer.current.y, 5, step);
    let moving = Math.abs(look.x - pointer.current.x) + Math.abs(look.y - pointer.current.y) > 0.002;

    /* The pack: front to the reader, then turned over so its foil faces them. */
    const over = smoothstep(p, 0.08, 0.52);
    const group = pack.current;
    const size = wide ? (viewport.height * 1.02) / 15.4 : (viewport.width * 0.8) / 9.6;
    group.scale.setScalar(size * lerp(1, 0.86, over));
    group.position.set(wide ? viewport.width * 0.24 : 0, wide ? 0 : -viewport.height * 0.24, 0);
    group.rotation.set(
      lerp(-0.42, -0.12, over) + look.y * 0.22,
      lerp(-0.35, Math.PI + 0.3, over) + look.x * 0.4,
      lerp(-0.24, 0.1, over),
      "ZYX",
    );
    group.updateMatrixWorld();

    for (const pocket of made.pockets) {
      const { dome, seals, shadow, pill, rest, i } = pocket;
      if (pocket.pressed && pocket.out < 2.2) {
        pocket.out += step;
        moving = true;
      }
      const opens = i !== FINE && i !== GAP;
      const time = opens ? Math.max(pocket.out, Math.max(0, p - 0.42 - i * 0.042) * 5) : 0;
      const open = smoothstep(time, 0, 0.16);
      dome.morphTargetInfluences![0] = open;
      for (const seal of seals) seal.morphTargetInfluences![0] = open;
      shadow.material.opacity = 0.8 * (1 - open);
      if (!pill) continue;
      rest.updateMatrix();
      pill.matrix.multiplyMatrices(group.matrixWorld, rest.matrix);
      if (time > 0) {
        /* Out through the foil, then down. The path depends only on time, so scrolling back rewinds it. */
        const { at, turn, size: scale, out, spin, axis } = scratch;
        pill.matrix.decompose(at, turn, scale);
        out.set(0, 0, -1).transformDirection(group.matrixWorld);
        at.addScaledVector(out, 9 * Math.min(time, 0.9));
        at.x += (pocket.pressed ? -9 : pocket.way * 2.4 + (i - 4) * 0.35) * time;
        at.y += (pocket.pressed ? 7 : 5) * time - 0.5 * GRAVITY * time * time * 0.62;
        axis.set(0.5 + i * 0.13, pocket.way, 0.7).normalize();
        turn.premultiply(spin.setFromAxisAngle(axis, time * (2.4 + (i % 4) * 0.7)));
        pill.matrix.compose(at, turn, scale);
      }
      pill.visible = time < 2.1;
      pill.matrixWorldNeedsUpdate = true;
    }
    if (moving) invalidate();
  });

  return (
    <>
      <group ref={pack}>
        {made.sheet.map((part) => (
          <primitive key={part.uuid} object={part} />
        ))}
        {made.pockets.map(({ dome, seals, shadow, i }) => (
          <group key={i}>
            {seals.map((seal) => (
              <primitive key={seal.uuid} object={seal} />
            ))}
            <primitive object={shadow} />
            <primitive
              object={dome}
              renderOrder={2}
              onPointerOver={() => (gl.domElement.style.cursor = "pointer")}
              onPointerOut={() => (gl.domElement.style.cursor = "")}
              onClick={() => {
                made.pockets[i]!.pressed = 1;
                show(i);
                invalidate();
              }}
            />
          </group>
        ))}
      </group>
      {made.pockets.map(({ pill, i }) => pill && <primitive key={i} object={pill} matrixAutoUpdate={false} />)}
    </>
  );
}

/** Studio lights that only exist as reflections. Nothing is downloaded. */
function Studio() {
  return (
    <Environment resolution={256} frames={1}>
      <color attach="background" args={["#c3a0ac"]} />
      <Lightformer intensity={1.35} position={[-10, 6, 9]} scale={[2.5, 16, 1]} target={[0, 0, 0]} />
      <Lightformer intensity={1.5} position={[8, 3, 9]} scale={[1.6, 18, 1]} target={[0, 0, 0]} />
      <Lightformer intensity={2.2} position={[-6.5, 4, 8]} scale={[1.2, 9, 1]} target={[0, 0, 0]} />
      <Lightformer intensity={1.1} position={[1, 11, 5]} scale={[12, 2, 1]} target={[0, 0, 0]} />
      <Lightformer intensity={0.9} color="#ffd9e4" position={[0, -10, 6]} scale={[16, 3, 1]} target={[0, 0, 0]} />
    </Environment>
  );
}

export function mount(into: HTMLElement, scroll: Scroll, show: (pocket: number) => void) {
  const holder = document.createElement("div");
  holder.setAttribute("aria-hidden", "true"); // the same findings are written out further down
  into.append(holder);
  const root = createRoot(holder);
  root.render(
    <Canvas flat frameloop="demand" dpr={[1, 1.75]} camera={{ fov: 26, position: [0, 0, 42], near: 5, far: 90 }}>
      <ambientLight intensity={0.55} />
      <directionalLight position={[-8, 12, 16]} intensity={0.3} />
      <Studio />
      <Suspense fallback={null}>
        <Pack scroll={scroll} show={show} ready={() => into.classList.add("live")} />
      </Suspense>
    </Canvas>,
  );
  return () => {
    root.unmount();
    holder.remove();
    into.classList.remove("live");
  };
}
