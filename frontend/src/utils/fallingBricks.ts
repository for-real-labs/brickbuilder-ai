import { observeElementSize } from './observeElementSize';

type ChristmasIcon = 'tree' | 'gift' | 'snowflake' | 'santa' | 'bell' | 'snowman';
type ItemKind = 'brick' | ChristmasIcon;

type Brick = {
  kind: ItemKind;
  x: number;
  y: number;
  vx: number;
  vy: number;
  w: number;   // width in px
  h: number;   // height in px
  radius: number; // maximum distance from center, including rotation and shadow
  rot: number; // radians
  omega: number; // angular velocity
  color: string;
  studsX: number; // studs across
  studsY: number; // studs along
};

const COLORS = [
  "#D32F2F", // red
  "#1976D2", // blue
  "#FBC02D", // yellow
  "#2E7D32", // green
  "#6A1B9A", // purple
  "#FF6F00", // orange
  "#455A64", // dark gray
];

// Brick sizes in studs (x by y)
const BRICK_SIZES: Array<[number, number]> = [
  [2, 2],
  [2, 3],
  [2, 4],
  [3, 3],
  [4, 2],
];

const CHRISTMAS_ICONS: Record<ChristmasIcon, string> = {
  tree: '🎄', gift: '🎁', snowflake: '❄️', santa: '🎅', bell: '🔔', snowman: '⛄',
};
const CHRISTMAS_KINDS = Object.keys(CHRISTMAS_ICONS) as ChristmasIcon[];

function drawChristmasIcon(ctx: CanvasRenderingContext2D, item: Brick) {
  ctx.save();
  ctx.translate(item.x, item.y);
  ctx.rotate(item.rot);
  ctx.font = `${item.h}px "Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji", sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(CHRISTMAS_ICONS[item.kind as ChristmasIcon], 0, 0);
  ctx.restore();
}

function rand(min: number, max: number) {
  return Math.random() * (max - min) + min;
}

function pick<T>(arr: T[]): T {
  return arr[(Math.random() * arr.length) | 0];
}

function drawBrick(ctx: CanvasRenderingContext2D, b: Brick) {
  ctx.save();
  ctx.translate(b.x, b.y);
  ctx.rotate(b.rot);

  // brick body
  const r = Math.min(b.w, b.h) * 0.12; // corner radius
  const bw = b.w;
  const bh = b.h;

  // body shadow
  ctx.fillStyle = "rgba(0,0,0,0.05)";
  roundRect(ctx, -bw / 2 + 3, -bh / 2 + 5, bw, bh, r);
  ctx.fill();

  // body
  ctx.fillStyle = b.color;
  roundRect(ctx, -bw / 2, -bh / 2, bw, bh, r);
  ctx.fill();

  // top studs (simple circles)
  const studR = Math.min(bw / (b.studsX * 3.2), bh / (b.studsY * 3.2));
  const padX = bw / (b.studsX + 1);
  const padY = bh / (b.studsY + 1);
  for (let iy = 1; iy <= b.studsY; iy++) {
    for (let ix = 1; ix <= b.studsX; ix++) {
      const sx = -bw / 2 + padX * ix;
      const sy = -bh / 2 + padY * iy;
      // stud shading
      ctx.beginPath();
      ctx.arc(sx + 1, sy + 1, studR, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(0,0,0,0.12)";
      ctx.fill();
      ctx.beginPath();
      ctx.arc(sx, sy, studR, 0, Math.PI * 2);
      // slightly lighter than body for perceived top light
      ctx.fillStyle = lighten(b.color, 0.08);
      ctx.fill();
    }
  }

  ctx.restore();
}

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  const rr = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.arcTo(x + w, y, x + w, y + h, rr);
  ctx.arcTo(x + w, y + h, x, y + h, rr);
  ctx.arcTo(x, y + h, x, y, rr);
  ctx.arcTo(x, y, x + w, y, rr);
  ctx.closePath();
}

function lighten(hex: string, amt: number): string {
  const c = parseInt(hex.slice(1), 16);
  let r = (c >> 16) & 255;
  let g = (c >> 8) & 255;
  let b = c & 255;
  r = Math.min(255, Math.round(r + (255 - r) * amt));
  g = Math.min(255, Math.round(g + (255 - g) * amt));
  b = Math.min(255, Math.round(b + (255 - b) * amt));
  return "#" + ((1 << 24) + (r << 16) + (g << 8) + b).toString(16).slice(1);
}

export function startFallingBricks(
  canvas: HTMLCanvasElement,
  { density = 22, christmas = false }: { density?: number; christmas?: boolean } = {},
): (() => void) | undefined {
  const context = canvas.getContext("2d", { alpha: true });
  if (!context) return;
  const ctx = context;
  const bricks: Brick[] = [];
  let frame = 0;
  const dpr = Math.max(1, Math.min(window.devicePixelRatio || 1, 2));
  let width = 0;
  let height = 0;
  let previousTime: number | undefined;

  const isMobile = () => window.matchMedia("(max-width: 640px)").matches;
  const targetCount = () => Math.max(8, Math.round((isMobile() ? density * 0.6 : density)));

  function resize(nextWidth: number, nextHeight: number) {
    if (width === nextWidth && height === nextHeight) return;
    width = nextWidth;
    height = nextHeight;
    canvas.width = Math.ceil(width * dpr);
    canvas.height = Math.ceil(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    seedBricks();
  }

  function makeBrick(kind: ItemKind): Brick {
    const size = pick(BRICK_SIZES);
    const studsX = size[0];
    const studsY = size[1];
    const pxPerStud = rand(12, 20); // scale bricks
    const w = kind === 'brick' ? studsX * pxPerStud + rand(2, 4) : rand(32, 58);
    const h = kind === 'brick' ? studsY * pxPerStud + rand(2, 4) : w;
    const radius = Math.hypot(w / 2, h / 2) + 6;
    const x = rand(-w, width + w);
    const y = -radius - rand(0, 100);
    const vy = rand(30, 70); // px/s
    const vx = rand(-10, 10); // slight drift
    const rot = rand(0, Math.PI * 2);
    const omega = rand(-0.6, 0.6); // rad/s
    const color = pick(COLORS);
    return { kind, x, y, vx, vy, w, h, radius, rot, omega, color, studsX, studsY };
  }

  function seedBricks() {
    const want = targetCount();
    const arr = bricks;
    if (arr.length > want) {
      arr.length = want;
    } else {
      while (arr.length < want) {
        const index = arr.length;
        // Round cumulative decoration counts for the closest whole-item 70/30 split.
        const iconCount = Math.round((index + 1) * .3);
        const kind = christmas && iconCount > Math.round(index * .3)
          ? CHRISTMAS_KINDS[(iconCount - 1) % CHRISTMAS_KINDS.length] : 'brick';
        const brick = makeBrick(kind);
        // Start throughout the viewport, with one random position per vertical
        // band so the background is populated from its very first frame.
        brick.x = rand(0, width);
        brick.y = ((arr.length + Math.random()) / want) * height;
        arr.push(brick);
      }
    }
  }

  function step(now: number) {
    const dt = Math.min(50, now - (previousTime ?? now)) / 1000;
    previousTime = now;

    // clear
    ctx.clearRect(0, 0, canvas.width / dpr, canvas.height / dpr);

    // draw/update
    for (let i = 0; i < bricks.length; i++) {
      let b = bricks[i];
      b.x += b.vx * dt;
      b.y += b.vy * dt;
      b.rot += b.omega * dt;

      // Drop the old particle as soon as its entire footprint leaves the canvas.
      if (b.y - b.radius >= height) {
        b = makeBrick(b.kind);
        bricks[i] = b;
      }

      if (b.kind === 'brick') drawBrick(ctx, b);
      else drawChristmasIcon(ctx, b);
    }

    frame = requestAnimationFrame(step);
  }

  function onVisibility() {
    cancelAnimationFrame(frame);
    previousTime = undefined;
    if (!document.hidden) frame = requestAnimationFrame(step);
  }

  const stopObserving = observeElementSize(canvas, resize);
  document.addEventListener("visibilitychange", onVisibility);
  onVisibility();

  return () => {
    cancelAnimationFrame(frame);
    stopObserving();
    document.removeEventListener("visibilitychange", onVisibility);
  };
}
