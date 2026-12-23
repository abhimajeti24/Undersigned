/** The landing page is plain HTML that reads fine without this file. This adds the movement. */
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import { year } from "./year";

const find = <T extends HTMLElement>(selector: string) => document.querySelector<T>(selector)!;

/* The old and new drafts: a native slider moves the edge between them. */
const wipe = find<HTMLInputElement>("#wipe");
wipe.addEventListener("input", () => wipe.parentElement!.style.setProperty("--at", `${wipe.value}%`));

year(find(".year"));

/* What a pocket holds is already written further down the page, so it is read from there. */
function show(pocket: number) {
  const source = find(`[data-pocket="${pocket}"]`);
  const name = document.createElement("b");
  name.textContent = source.querySelector("h3, h4")!.textContent;
  const box = find(".popped");
  box.replaceChildren(name, source.querySelector("p")!.textContent!);
  box.style.animation = "none"; // restart the entrance
  void box.offsetWidth;
  box.style.animation = "";
}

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
  const root = document.documentElement;
  const lenis = new Lenis({ anchors: true });
  const frame = (seconds: number) => lenis.raf(seconds * 1000);
  lenis.on("scroll", ScrollTrigger.update);
  gsap.ticker.add(frame);
  gsap.ticker.lagSmoothing(0);

  /* Hero: the pack turns over, and what was sealed inside falls out. */
  const scroll = { progress: 0, changed: () => {} };
  let unmount = () => {};
  let gone = false;
  if (hasWebGL()) {
    root.classList.add("turning");
    gsap
      .timeline({
        defaults: { ease: "none" },
        scrollTrigger: {
          trigger: ".hero",
          start: "top top",
          end: "bottom bottom",
          scrub: true,
          onUpdate: (self) => {
            scroll.progress = self.progress;
            scroll.changed();
          },
        },
      })
      .to(".pitch", { autoAlpha: 0, y: -60, duration: 0.14 }, 0.2)
      .fromTo(".tally b", { autoAlpha: 0, y: 40 }, { autoAlpha: 1, y: 0, duration: 0.1 }, 0.38)
      .fromTo(".tally span", { autoAlpha: 0, y: 40 }, { autoAlpha: 1, y: 0, duration: 0.1 }, 0.72)
      .to({}, { duration: 0.18 }, 0.82);
    import("./Pack").then(({ mount }) => {
      if (!gone) unmount = mount(find(".pack"), scroll, show);
    });
  }

  /* Leaflet: unfold it, go to the line, then say what the line means. */
  root.classList.add("unfolding");
  gsap
    .timeline({ scrollTrigger: { trigger: ".desk", start: "top top", end: "+=170%", pin: true, scrub: 0.4 } })
    .fromTo(".paper", { "--fold": 1, yPercent: 32 }, { "--fold": 0, yPercent: 0, ease: "power2.inOut", duration: 1 })
    .to(".paper", { scale: 1.42, ease: "power2.inOut", duration: 0.6 }, 0.95)
    .fromTo(".paper mark", { scaleX: 0 }, { scaleX: 1, ease: "none", duration: 0.45 }, 1.3)
    .fromTo(".desk .quoted", { opacity: 0.25 }, { opacity: 1, duration: 0.3 }, 1.3)
    .fromTo(".desk .plain", { autoAlpha: 0, y: 24 }, { autoAlpha: 1, y: 0, duration: 0.3 }, 1.7)
    .to({}, { duration: 0.3 });

  /* Dates: the year runs until the day you must give notice. */
  gsap.from(".year i:not(.key)", {
    scale: 0,
    ease: "none",
    duration: 0.2,
    stagger: { amount: 1 },
    scrollTrigger: { trigger: ".year", start: "top 85%", end: "bottom 65%", scrub: true },
  });
  gsap.from(".year .notice", {
    scale: 0,
    ease: "back.out(2)",
    duration: 0.6,
    scrollTrigger: { trigger: ".year", start: "bottom 70%" },
  });

  /* The box: flat card opening out from its front panel. */
  const net = gsap.timeline({
    defaults: { ease: "power1.out", duration: 1 },
    scrollTrigger: { trigger: ".net", start: "top 80%", end: "center 60%", scrub: true },
  });
  net.from(".top", { rotateX: 88 }, 0).from(".foot", { rotateX: -88 }, 0.35).from(".spine", { rotateY: 88 }, 0.1);
  net.from(".panel.back", { rotateY: 88 }, 0.3);

  document.fonts.ready.then(() => ScrollTrigger.refresh());

  return () => {
    gone = true;
    unmount();
    gsap.ticker.remove(frame);
    lenis.destroy();
    root.classList.remove("turning", "unfolding");
  };
});
