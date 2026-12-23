import type { ThreeElements } from "@react-three/fiber";

// The library declares this itself, but with pnpm's shared store it cannot see our copy of React's types.
declare module "react" {
  namespace JSX {
    interface IntrinsicElements extends ThreeElements {}
  }
}
