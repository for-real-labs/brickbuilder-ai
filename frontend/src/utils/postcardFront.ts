import QRCode from 'qrcode';

export const POSTCARD_PIP = '/pets/pip-postcard-v1.webp';
const WIDTH = 1748;
const HEIGHT = 1240;
const ART_WIDTH = 950;

type PostcardPalette = { paper: string; ink: string; art: string };

export function postcardModelBounds(pixels: ImageData) {
  const { data, width, height } = pixels;
  let left = width, top = height, right = -1, bottom = -1;
  let hasTransparency = false;
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const alpha = data[(y * width + x) * 4 + 3];
      if (alpha === 0) hasTransparency = true;
      if (alpha < 8) continue;
      left = Math.min(left, x);
      top = Math.min(top, y);
      right = Math.max(right, x);
      bottom = Math.max(bottom, y);
    }
  }
  if (!hasTransparency || right < left) return null;
  return { left, top, width: right - left + 1, height: bottom - top + 1 };
}

export function postcardTitleLayout(ctx: Pick<CanvasRenderingContext2D, 'font' | 'measureText'>, title: string) {
  const words = title.trim().split(/\s+/);
  let lines: string[] = [];
  let titleSize = 95;
  for (; titleSize > 30; titleSize--) {
    ctx.font = `700 ${titleSize}px Arial, sans-serif`;
    lines = [''];
    for (const word of words) {
      const last = lines.length - 1;
      const next = lines[last] ? `${lines[last]} ${word}` : word;
      if (lines[last] && ctx.measureText(next).width > 680) lines.push(word);
      else lines[last] = next;
    }
    if (lines.length * titleSize <= 252 && lines.every(line => ctx.measureText(line).width <= 680)) break;
  }
  titleSize = Math.min(titleSize, 252 / lines.length);
  ctx.font = `700 ${titleSize}px Arial, sans-serif`;
  const spacing = Math.min(titleSize * 1.08, 270 / lines.length);
  return { lines, spacing, titleSize };
}

export async function renderPostcardFront(modelPng: string, title: string, instructionsUrl: string, palette: PostcardPalette): Promise<Blob> {
  const model = new Image();
  model.src = modelPng;
  const pip = new Image();
  pip.src = POSTCARD_PIP;
  await Promise.all([model.decode(), pip.decode()]);

  const source = document.createElement('canvas');
  source.width = model.naturalWidth;
  source.height = model.naturalHeight;
  const sourceContext = source.getContext('2d', { willReadFrequently: true });
  if (!sourceContext) throw new Error('Could not read the model render.');
  sourceContext.drawImage(model, 0, 0);
  const bounds = postcardModelBounds(sourceContext.getImageData(0, 0, source.width, source.height));
  if (!bounds) throw new Error('The model render needs a transparent background.');

  const canvas = document.createElement('canvas');
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Could not create the postcard artwork.');

  ctx.fillStyle = palette.paper;
  ctx.fillRect(0, 0, WIDTH, HEIGHT);
  ctx.fillStyle = palette.art;
  ctx.beginPath();
  ctx.roundRect(0, 0, ART_WIDTH, HEIGHT, [0, 96, 96, 0]);
  ctx.fill();

  const scale = Math.min(818 / bounds.width, 960 / bounds.height);
  const width = bounds.width * scale;
  const height = bounds.height * scale;
  ctx.save();
  ctx.shadowColor = '#0f172a38';
  ctx.shadowBlur = 44;
  ctx.shadowOffsetY = 22;
  ctx.drawImage(model, bounds.left, bounds.top, bounds.width, bounds.height,
    (ART_WIDTH - width) / 2, (HEIGHT - height) / 2, width, height);
  ctx.restore();

  const center = (ART_WIDTH + WIDTH) / 2;
  ctx.fillStyle = palette.ink;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.letterSpacing = '-0.04em';
  const { lines, spacing } = postcardTitleLayout(ctx, title);
  lines.forEach((line, index) => ctx.fillText(line, center, 224 + (index - (lines.length - 1) / 2) * spacing, 680));

  const qr = await QRCode.toCanvas(instructionsUrl, {
    errorCorrectionLevel: 'M',
    width: 428,
    margin: 4,
    color: { dark: '#17202a', light: palette.paper },
  });
  ctx.drawImage(qr, Math.round(center - qr.width / 2), 388);
  ctx.letterSpacing = '-1.35px';
  ctx.font = '700 54px Arial, sans-serif';
  ctx.fillText('Scan to start building', center, 928);

  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(pip, ART_WIDTH + 26, HEIGHT - 276, 248, 248);

  ctx.font = '800 46px Arial, sans-serif';
  ctx.letterSpacing = '-1.75px';
  ctx.textAlign = 'right';
  let right = WIDTH - 72;
  for (const part of [' AI', 'BUILDER', 'BRICK']) {
    ctx.fillStyle = part === 'BUILDER' ? palette.ink : '#ff4b4b';
    ctx.fillText(part, right, HEIGHT - 94);
    right -= ctx.measureText(part).width;
  }

  return new Promise((resolve, reject) => {
    canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('Could not save the postcard artwork.')), 'image/png');
  });
}
