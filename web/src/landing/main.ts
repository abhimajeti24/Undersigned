/** The landing page is plain HTML that reads fine without this file. This adds the movement. */
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import type { Story } from "./Lease";
import { year } from "./year";

const find = <T extends HTMLElement>(selector: string) => document.querySelector<T>(selector)!;

/* The old and new drafts: a native slider moves the edge between them. */
const wipe = find<HTMLInputElement>("#wipe");
wipe.addEventListener("input", () => wipe.parentElement!.style.setProperty("--at", `${wipe.value}%`));

const days = year(find(".year"));
const pass = (share: number) => days.forEach((day, i) => day.classList.toggle("gone", i < share * days.length));
pass(1);

function hasWebGL() {
  try {
    return !!document.createElement("canvas").getContext("webgl2");
  } catch {
    return false;
  }
}

gsap.registerPlugin(ScrollTrigger);
const media = gsap.matchMedia();

media.add("(prefers-reduced-motion: no-preference)", () => {
  const lenis = new Lenis({ anchors: true });
  const frame = (seconds: number) => lenis.raf(seconds * 1000);
  lenis.on("scroll", ScrollTrigger.update);
  gsap.ticker.add(frame);
  gsap.ticker.lagSmoothing(0);

  /* The lease: a stack to sign, then every line worth reading, then one of them up close. */
  let unmount = () => {};
  let gone = false;
  if (hasWebGL()) {
    const story: Story = { spread: 0, mark: 0, dive: 0, changed: () => {} };
    const scene = find(".scene");
    const found = find(".found");
    const names = document.querySelectorAll<HTMLElement>(".found li");
    void import("./Lease").then(async ({ mount, lands }) => {
      const remove = await mount(scene, story);
      if (gone) return remove();
      unmount = remove;
      const follow = (part: "spread" | "mark" | "dive", trigger: string, start: string, end: string) =>
        ScrollTrigger.create({
          trigger,
          start,
          end,
          onUpdate: ({ progress }) => {
            story[part] = progress;
            if (part === "spread") scene.style.setProperty("--calm", `${progress * 100}%`);
            if (part === "dive") found.style.setProperty("--gone", `${progress}`);
            if (part === "mark") {
              names.forEach((name, i) => name.classList.toggle("on", progress >= lands(i) + 0.03));
              found.classList.toggle("all", progress >= lands(names.length - 1) + 0.03);
            }
            story.changed();
          },
        });
      follow("spread", ".found", "top bottom", "top top");
      follow("mark", ".found", "top top", "bottom bottom");
      follow("dive", ".line", "top bottom", "top top");
      ScrollTrigger.refresh();
      ScrollTrigger.update();
    });
  }

  /* The days run out until the one on which notice is due. */
  ScrollTrigger.create({
    trigger: ".year",
    start: "top 80%",
    end: "bottom 60%",
    onUpdate: ({ progress }) => pass(progress),
    onRefresh: ({ progress }) => pass(progress),
  });

  /* Our own terms get the same marker, as each line comes into view. */
  for (const line of document.querySelectorAll("mark"))
    ScrollTrigger.create({
      trigger: line,
      start: "top 75%",
      onToggle: ({ progress }) => line.classList.toggle("waiting", progress === 0),
      onRefresh: ({ progress }) => line.classList.toggle("waiting", progress === 0),
    });

  document.fonts.ready.then(() => ScrollTrigger.refresh());

  return () => {
    gone = true;
    unmount();
    gsap.ticker.remove(frame);
    lenis.destroy();
  };
});
