import { startFallingBricks } from './utils/fallingBricks';

const canvas = document.querySelector<HTMLCanvasElement>('#maintenance-bricks');
if (canvas && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
  startFallingBricks(canvas, { christmas: true });
}
