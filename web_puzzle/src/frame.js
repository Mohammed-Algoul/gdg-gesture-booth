/**
 * The GDG frame (port of face_puzzle/frame_style.py + FrameOverlay in render.py).
 *
 *  - Rounded border with a conic gradient through the Google colours:
 *    blue top, red right, yellow bottom, green left (corners blend).
 *  - White rounded "pill" header: the official logo (assets/gdg_logo.png,
 *    drawn as-is, transparent margins trimmed) + "Google Developer Group"
 *    (bold) / "On Campus · Al-Aqsa University" (grey). No logo file -> text centred.
 *  - Everything else transparent.
 *
 * Pure helpers (headerMetrics, findWindow, freeSpot, coverRect) have no DOM
 * dependency and are unit-tested in Node.
 */
import { GOOGLE, FRAME_TEXT } from './config.js';

export const FRAME_FONT = 'GDGPuzzleInter';
const TEXT_DARK = '#202124';
const TEXT_GREY = '#5F6368';

export function headerMetrics(width, height) {
  const m = Math.min(width, height);
  const border = Math.max(6, Math.round(m * 0.022));
  const pillH = Math.max(36, Math.round(m * 0.115));
  const pillTop = Math.round(border * 1.6);
  return {
    border,
    radius: Math.max(border + 4, Math.round(m * 0.05)),
    pillH,
    pillTop,
    pillBottom: pillTop + pillH,
  };
}

export function makeCanvas(w, h) {
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(w));
  c.height = Math.max(1, Math.round(h));
  return c;
}

/** Load the Inter font (for the frame text) and the logo. Missing files are fine. */
export async function loadFrameAssets(paths) {
  const fonts = [
    new FontFace(FRAME_FONT, `url(${paths.fontBold})`, { weight: '700' }),
    new FontFace(FRAME_FONT, `url(${paths.fontRegular})`, { weight: '400' }),
  ];
  await Promise.all(fonts.map((f) => f.load().then((ff) => document.fonts.add(ff)).catch(() => null)));
  const logo = await loadImage(paths.logo).catch(() => null);
  return { logo: logo ? trimTransparent(logo) : null };
}

export function loadImage(src) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`cannot load ${src}`));
    img.src = src;
  });
}

/** Crop away fully transparent margins (so any logo file sits evenly in the pill). */
export function trimTransparent(img) {
  const c = makeCanvas(img.naturalWidth || img.width, img.naturalHeight || img.height);
  const ctx = c.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(img, 0, 0);
  const { data, width, height } = ctx.getImageData(0, 0, c.width, c.height);
  let x0 = width, y0 = height, x1 = -1, y1 = -1;
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (data[(y * width + x) * 4 + 3] > 10) {
        if (x < x0) x0 = x;
        if (x > x1) x1 = x;
        if (y < y0) y0 = y;
        if (y > y1) y1 = y;
      }
    }
  }
  if (x1 < 0) return c;
  const out = makeCanvas(x1 - x0 + 1, y1 - y0 + 1);
  out.getContext('2d').drawImage(c, x0, y0, out.width, out.height, 0, 0, out.width, out.height);
  return out;
}

/** Conic gradient computed on a square, then stretched: blue stays exactly on the top edge. */
function gradientCanvas(w, h) {
  const S = 512;
  const sq = makeCanvas(S, S);
  const g = sq.getContext('2d');
  const grad = g.createConicGradient(-Math.PI, S / 2, S / 2);   // starts at the left, clockwise
  grad.addColorStop(0, GOOGLE.green);
  grad.addColorStop(0.25, GOOGLE.blue);
  grad.addColorStop(0.5, GOOGLE.red);
  grad.addColorStop(0.75, GOOGLE.yellow);
  grad.addColorStop(1, GOOGLE.green);
  g.fillStyle = grad;
  g.fillRect(0, 0, S, S);
  const out = makeCanvas(w, h);
  out.getContext('2d').drawImage(sq, 0, 0, w, h);
  return out;
}

/** Draw the frame at w x h. Returns a canvas (transparent where the photo goes). */
export function buildFrame(w, h, { logo = null } = {}) {
  const hm = headerMetrics(w, h);
  const { border, radius, pillH, pillTop } = hm;
  const c = makeCanvas(w, h);
  const ctx = c.getContext('2d');

  // 1) gradient ring = gradient masked by (outer rounded rect - inner rounded rect)
  ctx.drawImage(gradientCanvas(w, h), 0, 0);
  ctx.globalCompositeOperation = 'destination-in';
  ctx.beginPath();
  ctx.roundRect(0, 0, w, h, radius);
  ctx.roundRect(border, border, w - 2 * border, h - 2 * border, Math.max(2, radius - border));
  ctx.fill('evenodd');
  ctx.globalCompositeOperation = 'source-over';

  // 2) measure text (+ logo) so the pill fits its content
  const titlePx = Math.round(pillH * 0.30);
  const subPx = Math.round(pillH * 0.205);
  const titleFont = `700 ${titlePx}px ${FRAME_FONT}, "Segoe UI", Arial, sans-serif`;
  const subFont = `400 ${subPx}px ${FRAME_FONT}, "Segoe UI", Arial, sans-serif`;
  ctx.direction = 'ltr';
  ctx.font = titleFont;
  const tm = ctx.measureText(FRAME_TEXT.title);
  ctx.font = subFont;
  const sm = ctx.measureText(FRAME_TEXT.subtitle);
  const titleW = tm.width;
  const subW = sm.width;
  const titleAsc = tm.actualBoundingBoxAscent;
  const titleH = titleAsc + tm.actualBoundingBoxDescent;
  const subAsc = sm.actualBoundingBoxAscent;
  const subH = subAsc + sm.actualBoundingBoxDescent;
  const textW = Math.max(titleW, subW);

  let logoW = 0;
  let logoH = 0;
  if (logo) {
    logoH = Math.round(pillH * 0.58);
    logoW = Math.min(Math.round(logo.width * logoH / logo.height), Math.round(pillH * 2.6));
    logoH = Math.round(logo.height * logoW / logo.width);
  }
  const pad = Math.round(pillH * 0.42);
  const gap = Math.round(pillH * 0.22);
  const pillW = Math.min(w - 4 * border, logo ? pad + logoW + gap + textW + pad : pad + textW + pad);
  const px0 = Math.round((w - pillW) / 2);

  // white pill with a soft shadow
  ctx.save();
  ctx.shadowColor = 'rgba(0,0,0,0.28)';
  ctx.shadowBlur = Math.max(4, pillH / 4.5);
  ctx.shadowOffsetY = Math.max(2, pillH / 16);
  ctx.fillStyle = '#ffffff';
  ctx.beginPath();
  ctx.roundRect(px0, pillTop, pillW, pillH, pillH / 2);
  ctx.fill();
  ctx.restore();

  // 3) logo + text
  const lineGap = Math.round(pillH * 0.09);
  const ty = pillTop + (pillH - (titleH + lineGap + subH)) / 2;
  let txTitle;
  let txSub;
  if (logo) {
    const lx = px0 + pad;
    ctx.drawImage(logo, lx, pillTop + (pillH - logoH) / 2, logoW, logoH);
    txTitle = txSub = lx + logoW + gap;
  } else {
    const cx = px0 + pillW / 2;
    txTitle = cx - titleW / 2;
    txSub = cx - subW / 2;
  }
  ctx.textAlign = 'left';
  ctx.textBaseline = 'alphabetic';
  ctx.font = titleFont;
  ctx.fillStyle = TEXT_DARK;
  ctx.fillText(FRAME_TEXT.title, txTitle, ty + titleAsc);
  ctx.font = subFont;
  ctx.fillStyle = TEXT_GREY;
  ctx.fillText(FRAME_TEXT.subtitle, txSub, ty + titleH + lineGap + subAsc);
  return c;
}

// ---------------------------------------------------------------------------
// Pure helpers (unit-tested in Node)
// ---------------------------------------------------------------------------

/**
 * Bounding box {x, y, w, h} of the frame's transparent "photo window".
 * alpha: Uint8 array (one byte per pixel). The window is the transparent
 * region (alpha < threshold) containing the centre, else the largest one.
 */
export function findWindow(alpha, width, height, { threshold = 128, minAreaFrac = 0.02 } = {}) {
  const N = width * height;
  const label = new Int32Array(N);       // 0 = unvisited, -1 = opaque, k > 0 = component id
  const stack = new Int32Array(N);
  const boxes = [null];
  for (let i = 0; i < N; i++) if (alpha[i] >= threshold) label[i] = -1;

  const flood = (start, id) => {
    let sp = 0;
    stack[sp++] = start;
    label[start] = id;
    let x0 = width, y0 = height, x1 = -1, y1 = -1, area = 0;
    while (sp) {
      const i = stack[--sp];
      const x = i % width;
      const y = (i - x) / width;
      area++;
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (y < y0) y0 = y;
      if (y > y1) y1 = y;
      for (let dy = -1; dy <= 1; dy++) {       // 8-connectivity
        const yy = y + dy;
        if (yy < 0 || yy >= height) continue;
        for (let dx = -1; dx <= 1; dx++) {
          const xx = x + dx;
          if ((dx || dy) && xx >= 0 && xx < width) {
            const j = yy * width + xx;
            if (label[j] === 0) { label[j] = id; stack[sp++] = j; }
          }
        }
      }
    }
    return { x: x0, y: y0, w: x1 - x0 + 1, h: y1 - y0 + 1, area };
  };

  const centre = Math.floor(height / 2) * width + Math.floor(width / 2);
  let best = null;
  if (label[centre] === 0) best = flood(centre, 1);
  else {
    let id = 1;
    for (let i = 0; i < N; i++) {
      if (label[i] === 0) {
        const b = flood(i, ++id);
        if (!best || b.area > best.area) best = b;
      }
    }
  }
  if (!best || best.area < minAreaFrac * N) return null;
  return { x: best.x, y: best.y, w: best.w, h: best.h };
}

/**
 * Centre of a bw x bh box inside `win` that no frame artwork covers, scanning
 * upward from the bottom (so stats text never sits on a logo/header/footer).
 */
export function freeSpot(alpha, width, win, bw, bh) {
  const cx = Math.round(win.x + win.w / 2);
  const x0 = Math.max(0, cx - Math.floor(bw / 2));
  const x1 = Math.min(width, cx + Math.ceil(bw / 2));
  const margin = Math.max(10, Math.floor(win.h / 30));
  const lowest = win.y + win.h - margin - bh;
  const step = Math.max(2, Math.floor(bh / 8));
  for (let top = lowest; top >= win.y + margin; top -= step) {
    let clear = true;
    for (let y = top; y < top + bh && clear; y++) {
      for (let x = x0; x < x1; x++) {
        if (alpha[y * width + x] >= 16) { clear = false; break; }
      }
    }
    if (clear) return { x: cx, y: top + bh / 2 };
  }
  return { x: cx, y: lowest + bh / 2 };
}

/** Source rect so an sw x sh image COVERS a dw x dh box (aspect kept, centre-crop). */
export function coverRect(sw, sh, dw, dh) {
  const s = Math.max(dw / sw, dh / sh);
  const cw = dw / s;
  const ch = dh / s;
  return { sx: (sw - cw) / 2, sy: (sh - ch) / 2, sw: cw, sh: ch };
}

function alphaOf(canvas) {
  const { data } = canvas.getContext('2d', { willReadFrequently: true })
    .getImageData(0, 0, canvas.width, canvas.height);
  const a = new Uint8Array(canvas.width * canvas.height);
  for (let i = 0; i < a.length; i++) a[i] = data[i * 4 + 3];
  return a;
}

/** The frame scaled to the output size, plus where the photo goes. */
export class FrameOverlay {
  constructor(canvas, win, isGenerated) {
    this.canvas = canvas;
    this.window = win;
    this.isGenerated = isGenerated;
    this.alpha = alphaOf(canvas);
  }

  /** Any image/canvas with alpha; scaled uniformly so its longest side = maxSide (never stretched). */
  static fromImage(img, maxSide, isGenerated = false) {
    const iw = img.naturalWidth || img.width;
    const ih = img.naturalHeight || img.height;
    const s = maxSide / Math.max(iw, ih);
    const c = makeCanvas(iw * s, ih * s);
    const ctx = c.getContext('2d', { willReadFrequently: true });
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(img, 0, 0, c.width, c.height);
    const a = alphaOf(c);
    let win = findWindow(a, c.width, c.height);
    if (!win) {
      console.warn('[frame] no transparent window found; photo placed in the centre');
      win = { x: c.width / 10, y: c.height / 10, w: c.width * 0.8, h: c.height * 0.8 };
    }
    return new FrameOverlay(c, win, isGenerated);
  }

  /** Official assets/gdg_frame.png if present, else the generated GDG style. */
  static async load(paths, maxSide, assets) {
    try {
      const img = await loadImage(paths.framePng);
      console.info(`[frame] using ${paths.framePng} (${img.naturalWidth}x${img.naturalHeight})`);
      return FrameOverlay.fromImage(img, maxSide, false);
    } catch {
      return FrameOverlay.fromImage(buildFrame(maxSide, maxSide, assets), maxSide, true);
    }
  }

  /** face fitted into the window, frame on top, then small stats text in a free spot. */
  compose(face, statsText, uiFont) {
    const { width: W, height: H } = this.canvas;
    const out = makeCanvas(W, H);
    const ctx = out.getContext('2d');
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, W, H);
    const { x, y, w, h } = this.window;
    const r = coverRect(face.width, face.height, w, h);
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(face, r.sx, r.sy, r.sw, r.sh, x, y, w, h);
    ctx.drawImage(this.canvas, 0, 0);
    if (statsText) {
      const px = Math.max(16, Math.round(w / 34));
      ctx.font = `700 ${px}px ${uiFont}`;
      ctx.direction = 'rtl';
      const tw = ctx.measureText(statsText).width;
      const pad = Math.round(px * 0.6);
      const bw = Math.ceil(tw + 2 * pad);
      const bh = Math.ceil(px * 1.2 + 2 * pad);
      const p = freeSpot(this.alpha, W, this.window, bw, bh);
      ctx.fillStyle = 'rgba(32,33,36,0.6)';
      ctx.beginPath();
      ctx.roundRect(p.x - bw / 2, p.y - bh / 2, bw, bh, bh / 2);
      ctx.fill();
      ctx.fillStyle = '#ffffff';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(statsText, p.x, p.y + 1);
    }
    return out;
  }
}
