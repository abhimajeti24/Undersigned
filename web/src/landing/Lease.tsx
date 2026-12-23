/** The real sample lease in 3D: a stack to sign, then two pages with the lines that matter marked, then one line. */
import { Canvas, useFrame, useLoader, useThree } from "@react-three/fiber";
import { Suspense, useEffect, useMemo, useRef } from "react";
import { createRoot } from "react-dom/client";
import * as THREE from "three";
import pageOne from "./page-one.webp";

/** How far each part of the story has been scrolled, from 0 to 1. */
export type Story = { spread: number; mark: number; dive: number; changed: () => void };
type Box = [page: number, left: number, top: number, right: number, bottom: number];
type Props = { story: Story; clauses: Box[][]; ready: () => void };

const [W, H] = [2.1, 2.97]; // A4, in decimetres
const MOST = 14; // lines marked on one page
const { smoothstep, lerp, damp, clamp } = THREE.MathUtils;

/** When the clause with this number is marked. The list next to the pages uses the same times. */
export const lands = (clause: number) => 0.05 + clause * 0.1;

/** A sheet of paper. Its second shape has a lifted corner and a slight wave. */
function sheet() {
  const flat = new THREE.PlaneGeometry(W, H, 28, 40);
  const bent = flat.clone();
  const at = bent.attributes.position!;
  for (let i = 0; i < at.count; i++) {
    const [x, y] = [at.getX(i) / W + 0.5, 0.5 - at.getY(i) / H];
    const corner = Math.max(0, x * 0.75 + y - 1.18);
    at.setZ(i, corner * corner * 2.1 + 0.018 * Math.sin(y * 5 + x * 2) * y);
  }
  bent.computeVertexNormals();
  flat.morphAttributes.position = [at];
  flat.morphAttributes.normal = [bent.attributes.normal!];
  return flat;
}

/** Paper that a highlighter can draw on. `focus` lets everything but the first marked line go pale. */
function paper(print: THREE.Texture, boxes: Box[]) {
  print.colorSpace = THREE.SRGBColorSpace;
  print.anisotropy = 16;
  const marks = {
    uBox: { value: Array.from({ length: MOST }, (_, i) => new THREE.Vector4(...(boxes[i]?.slice(1) ?? [0, 0, 0, 0]))) },
    uOn: { value: new Array<number>(MOST).fill(0) },
    uFocus: { value: 0 },
    uYellow: { value: new THREE.Color("#ffdc4e") },
    uKeep: { value: new THREE.Vector2(0, 1) },
  };
  const material = new THREE.MeshStandardMaterial({ map: print, roughness: 0.92, side: THREE.DoubleSide });
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, marks);
    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        `#include <common>
        uniform vec4 uBox[${MOST}]; uniform float uOn[${MOST}]; uniform float uFocus; uniform vec3 uYellow; uniform vec2 uKeep;`,
      )
      .replace(
        "#include <map_fragment>",
        `#include <map_fragment>
        vec2 at = vec2(vMapUv.x, 1.0 - vMapUv.y);
        float kept = smoothstep(uKeep.x - 0.004, uKeep.x, at.y) * smoothstep(uKeep.y + 0.004, uKeep.y, at.y);
        diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.97), uFocus * 0.8 * (1.0 - kept));
        float ink = 0.0;
        for (int i = 0; i < ${MOST}; i++) {
          vec4 b = uBox[i];
          float wave = 0.0005 * sin(at.x * 9.0 + float(i) * 2.0);
          float tip = mix(b.x - 0.012, b.z + 0.008, uOn[i]) + 0.002 * sin(at.y * 520.0);
          float here = smoothstep(b.x - 0.0055, b.x - 0.0045, at.x) * smoothstep(tip, tip - 0.003, at.x)
            * smoothstep(b.y - 0.0035 + wave, b.y - 0.0025 + wave, at.y) * smoothstep(b.w + 0.0045 + wave, b.w + 0.0035 + wave, at.y);
          ink = max(ink, here * step(0.001, uOn[i]) * mix(1.0, kept, uFocus));
        }
        diffuseColor.rgb *= mix(vec3(1.0), uYellow, ink);`,
      );
  };
  return { material, marks };
}

/** The flag that every contract does arrive with. */
function signFlag() {
  const canvas = document.createElement("canvas");
  [canvas.width, canvas.height] = [720, 176];
  const pen = canvas.getContext("2d")!;
  pen.fillStyle = "#c22a1a";
  pen.beginPath();
  for (const [x, y] of [[0, 88], [84, 4], [716, 4], [716, 172], [84, 172]] as const) pen.lineTo(x, y);
  pen.fill();
  pen.fillStyle = "#fcfdfe";
  pen.font = '124px "Special Gothic Condensed One"';
  pen.textBaseline = "middle";
  pen.fillText("SIGN HERE", 246, 94);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 16;
  return texture;
}

type Pose = [x: number, y: number, z: number, turn: number];
const mix = (a: number, b: number, c: number, one: number, two: number) => lerp(lerp(a, b, one), c, two);

function Lease({ story, clauses, ready }: Props) {
  const prints = useLoader(THREE.TextureLoader, [pageOne, "/sample/v1-1.webp", "/sample/v1-2.webp"]);
  const { invalidate, viewport, size: screen } = useThree();
  const desk = useRef<THREE.Group>(null!);
  const pointer = useRef({ x: 0, y: 0, seenX: 0, seenY: 0 });

  const made = useMemo(() => {
    const shape = sheet();
    const yellow = new THREE.MeshStandardMaterial({ color: "#ffdc4e", roughness: 0.6, side: THREE.DoubleSide });
    const red = new THREE.MeshStandardMaterial({ map: signFlag(), alphaTest: 0.5, roughness: 0.6, side: THREE.DoubleSide });
    const pages = prints.map((print, page) => {
      const lines = clauses.flatMap((boxes, clause) =>
        boxes.filter((b) => b[0] === page).map((box, line) => ({ box, clause, line })),
      );
      const { material, marks } = paper(print, lines.map((l) => l.box));
      const mesh = new THREE.Mesh(shape, material);
      mesh.morphTargetInfluences = [1];
      mesh.castShadow = mesh.receiveShadow = true;
      const tabs = lines
        .filter((l) => l.line === 0)
        .map(({ box, clause }) => {
          const tab = new THREE.Mesh(new THREE.PlaneGeometry(0.3, 0.062), yellow);
          tab.position.set(0, H * (0.5 - (box[2] + box[4]) / 2), 0.012);
          tab.castShadow = true;
          mesh.add(tab);
          return { tab, clause };
        });
      return { mesh, lines, marks, tabs };
    });
    const sign = new THREE.Mesh(new THREE.PlaneGeometry(0.98, 0.24), red);
    sign.position.set(W / 2 + 0.3, H * (0.5 - 0.099), 0.004);
    sign.rotation.z = -0.04;
    sign.castShadow = true;
    pages[2]!.mesh.add(sign);
    const rent = clauses.findIndex((boxes) => boxes[0]![0] === 0 && Math.abs(boxes[0]![2] - 0.5053) < 0.002);
    const line = clauses[rent]![0]!;
    pages[0]!.marks.uKeep.value.set(line[2] - 0.004, line[4] + 0.005);
    return { pages, line, rent };
  }, [prints, clauses]);

  /* Draw only when something changes: a scroll or the pointer. */
  useEffect(() => {
    story.changed = invalidate;
    const look = (event: PointerEvent) => {
      if (event.pointerType !== "mouse") return;
      pointer.current.x = event.clientX / innerWidth - 0.5;
      pointer.current.y = event.clientY / innerHeight - 0.5;
      invalidate();
    };
    addEventListener("pointermove", look, { passive: true });
    ready();
    return () => removeEventListener("pointermove", look);
  }, [invalidate, ready, story]);

  useFrame((_, delta) => {
    const [w, h] = [viewport.width, viewport.height];
    const wide = w > h * 0.95;
    const one = smoothstep(story.spread, 0.05, 1);
    const two = smoothstep(story.dive, 0, 1);
    const eye = pointer.current;
    eye.seenX = damp(eye.seenX, eye.x, 5, Math.min(delta, 0.05));
    eye.seenY = damp(eye.seenY, eye.y, 5, Math.min(delta, 0.05));

    /* How big a page is, and where the desk sits, in each of the three scenes. */
    const { line } = made;
    const stack = wide ? Math.min((h * 1.12) / H, (w * 0.46) / W) : (w * 0.74) / W;
    const pair = wide ? Math.min((h * 0.84) / H, (w * 0.27) / W) : Math.min((w * 0.46) / W, (h * 0.42) / H);
    const close = w * (wide ? 0.44 : 0.9) / ((line[3] - line[1]) * W);
    const size = mix(stack, pair, close, one, two);
    // On a phone the words have a fixed height, so the paper goes where they are not.
    const down = (pixels: number) => h * (0.5 - pixels / screen.height);
    const stackY = wide ? -h * 0.06 : down(Math.max(screen.height * 0.77, 580));
    const half = ((pair * H) / h / 2) * screen.height;
    const pairY = wide ? 0 : down(Math.max((screen.height - 394) / 2, half + 12));
    const group = desk.current;
    group.scale.setScalar(size);
    const lineX = (line[1] - 0.5) * W * close;
    const lineY = (0.5 - (line[2] + line[4]) / 2) * H * close;
    group.position.set(
      mix(wide ? w * 0.265 : 0, wide ? w * 0.2 : 0, w * (wide ? 0.015 : -0.45) - lineX, one, two),
      mix(stackY, pairY, h * (wide ? 0.1 : 0.22) - lineY, one, two),
      0,
    );
    group.rotation.set(
      mix(-0.66, -0.06, -0.1, one, two) + eye.seenY * 0.1 * (1 - two * 0.7),
      mix(0.1, 0.05, -0.07, one, two) + eye.seenX * 0.16 * (1 - two * 0.7),
      mix(0.3, 0.015, 0, one, two),
    );

    /* The pages lift off the stack, move apart, and lie down again. */
    const lift = Math.sin(Math.PI * one);
    const apart = (from: Pose, to: Pose, up: number): Pose => [
      lerp(from[0], to[0], one),
      lerp(from[1], to[1], one),
      lerp(from[2], to[2], one) + lift * up,
      lerp(from[3], to[3], one),
    ];
    const poses = [
      apart([0, 0, 0.03, 0], [-W * 0.46, 0.05, 0.03, 0.012], 0.42),
      apart([0.05, -0.04, 0.015, -0.035], [W * 0.46, -0.06, 0.01, -0.02], 0.2),
      apart([0.09, 0.03, 0, 0.015], [W * 2.6, -0.5, 0, -0.4], 0.05),
    ];
    // Page one comes to the middle of the desk for the last scene, so the line can be found again.
    poses[0]![0] = lerp(poses[0]![0], 0, two);
    poses[0]![1] = lerp(poses[0]![1], 0, two);
    poses[0]![3] = lerp(poses[0]![3], 0, two);
    poses[1]![0] = lerp(poses[1]![0], W * 1.5, two);

    made.pages.forEach(({ mesh, lines, marks, tabs }, page) => {
      const [x, y, z, turn] = poses[page]!;
      mesh.position.set(x, y, z);
      mesh.rotation.z = turn;
      mesh.morphTargetInfluences![0] = lerp(page === 0 ? 1 : 0.35, 0.12, one) * (1 - two);
      lines.forEach(({ clause, line: n }, i) => {
        const since = (story.mark - lands(clause)) / 0.085;
        marks.uOn.value[i] = clamp(since * 1.7 - n * 0.7, 0, 1);
      });
      marks.uFocus.value = page === 0 ? smoothstep(story.dive, 0.45, 1) : 0;
      for (const { tab, clause } of tabs) {
        const kept = clause === made.rent ? 1 : 1 - marks.uFocus.value;
        const out = smoothstep((story.mark - lands(clause)) / 0.085, 0.35, 1) * kept;
        tab.visible = out > 0;
        // Page one has its tabs on the left, so that they don't cover page two.
        tab.position.x = (page === 0 ? -1 : 1) * (W / 2 - 0.17 + 0.19 * out);
        tab.scale.x = Math.max(out, 0.001);
      }
    });
    if (Math.abs(eye.seenX - eye.x) + Math.abs(eye.seenY - eye.y) > 0.002) invalidate();
  });

  return (
    <group ref={desk}>
      <mesh receiveShadow position-z={-0.012}>
        <planeGeometry args={[60, 60]} />
        <shadowMaterial color="#3a3410" opacity={0.3} />
      </mesh>
      {made.pages.map(({ mesh }) => (
        <primitive key={mesh.uuid} object={mesh} />
      ))}
    </group>
  );
}

export async function mount(into: HTMLElement, story: Story) {
  const [sample] = await Promise.all([
    fetch("/sample/sample.json").then((answer) => answer.json()),
    document.fonts.load('124px "Special Gothic Condensed One"'),
  ]);
  type Found = { outcome: string; evidence: { boxes: Box[] } | null };
  const clauses = (sample.contract.review.findings as Found[])
    .filter((f) => f.outcome === "risk" && f.evidence)
    .map((f) => f.evidence!.boxes)
    .sort(([a], [b]) => a![0] - b![0] || a![2] - b![2]);

  const holder = document.createElement("div");
  into.append(holder);
  const root = createRoot(holder);
  await new Promise<void>((ready) =>
    root.render(
      <Canvas flat shadows="percentage" frameloop="demand" dpr={[1, 1.75]} camera={{ fov: 24, position: [0, 0, 24], near: 6, far: 60 }}>
        <ambientLight intensity={2.25} color="#f6f8ff" />
        <directionalLight
          castShadow
          position={[-7, 9, 14]}
          intensity={1.35}
          shadow-mapSize={[2048, 2048]}
          shadow-camera-left={-13}
          shadow-camera-right={13}
          shadow-camera-top={11}
          shadow-camera-bottom={-11}
          shadow-camera-far={40}
          shadow-radius={7}
          shadow-bias={-0.0006}
        />
        <Suspense fallback={null}>
          <Lease story={story} clauses={clauses} ready={ready} />
        </Suspense>
      </Canvas>,
    ),
  );
  document.documentElement.classList.add("live");
  return () => {
    root.unmount();
    holder.remove();
    document.documentElement.classList.remove("live");
  };
}
