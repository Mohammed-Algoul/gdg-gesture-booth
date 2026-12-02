/** Canvas 2D drawing helpers (port of the drawing parts of face_puzzle/render.py). */
import { GOOGLE } from './config.js';
import { HAND_CONNECTIONS } from './util.js';

export const UI_FONT = '"Segoe UI", Tahoma, "Noto Sans Arabic", "Noto Kufi Arabic", "Geeza Pro", Roboto, Arial, sans-serif';
export const DARK = '#202124';
export const GRAY = '#a0a0a0';
export const WHITE = '#ffffff';
export const COLORS = [GOOGLE.blue, GOOGLE.red, GOOGLE.yellow, GOOGLE.green];
const ARABIC = /[؀-ۿ]/;

export function formatTime(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

/**
 * Text with an outline (readable on any background). Arabic strings are
 * drawn right-to-left; align is absolute ('left' | 'center' | 'right').
 */
export function drawText(ctx, text, x, y, { size = 24, color = WHITE, weight = 700, align = 'center',
  outline = true, font = UI_FONT, baseline = 'middle' } = {}) {
  ctx.save();
  ctx.font = `${weight} ${size}px ${font}`;
  ctx.direction = ARABIC.test(text) ? 'rtl' : 'ltr';
  ctx.textAlign = align;
  ctx.textBaseline = baseline;
  if (outline) {
    ctx.lineJoin = 'round';
    ctx.lineWidth = Math.max(3, Math.min(size / 6, 9));
    ctx.strokeStyle = 'rgba(0,0,0,0.85)';
    ctx.strokeText(text, x, y);
  }
  ctx.fillStyle = color;
  ctx.fillText(text, x, y);
  ctx.restore();
}

export function fillRect(ctx, x, y, w, h, color, alpha = 1, radius = 0) {
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.fillStyle = color;
  if (radius) {
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, radius);
    ctx.fill();
  } else ctx.fillRect(x, y, w, h);
  ctx.restore();
}

export function dim(ctx, w, h, amount) {
  fillRect(ctx, 0, 0, w, h, '#000', amount);
}

/** 21 landmarks + bones (pixel coordinates). Thumb tip + index tip (the pinch pair) in yellow. */
export function drawHand(ctx, pts) {
  ctx.save();
  ctx.lineCap = 'round';
  for (const [color, width] of [['#000', 6], [WHITE, 3]]) {
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.beginPath();
    for (const [a, b] of HAND_CONNECTIONS) {
      ctx.moveTo(pts[a].x, pts[a].y);
      ctx.lineTo(pts[b].x, pts[b].y);
    }
    ctx.stroke();
  }
  pts.forEach((p, i) => {
    const tip = i === 4 || i === 8;
    const color = tip ? GOOGLE.yellow : i === 0 ? WHITE : COLORS[Math.floor((i - 1) / 4) % 4];
    ctx.fillStyle = '#000';
    ctx.beginPath();
    ctx.arc(p.x, p.y, tip ? 7 : 5, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(p.x, p.y, tip ? 5 : 3.6, 0, Math.PI * 2);
    ctx.fill();
  });
  ctx.restore();
}

/** Cursor dot between thumb and index. `progress` = how close to a pinch (arc). */
export function drawCursor(ctx, p, pinching, progress = null) {
  ctx.save();
  if (pinching) {
    ctx.fillStyle = '#000';
    ctx.beginPath(); ctx.arc(p.x, p.y, 15, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = GOOGLE.green;
    ctx.beginPath(); ctx.arc(p.x, p.y, 12, 0, Math.PI * 2); ctx.fill();
  } else {
    ctx.lineWidth = 4; ctx.strokeStyle = '#000';
    ctx.beginPath(); ctx.arc(p.x, p.y, 14, 0, Math.PI * 2); ctx.stroke();
    ctx.lineWidth = 2; ctx.strokeStyle = WHITE;
    ctx.beginPath(); ctx.arc(p.x, p.y, 14, 0, Math.PI * 2); ctx.stroke();
    ctx.fillStyle = WHITE;
    ctx.beginPath(); ctx.arc(p.x, p.y, 4, 0, Math.PI * 2); ctx.fill();
    if (progress > 0) {
      ctx.lineWidth = 3; ctx.strokeStyle = GOOGLE.yellow;
      ctx.beginPath(); ctx.arc(p.x, p.y, 20, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * Math.min(1, progress));
      ctx.stroke();
    }
  }
  ctx.restore();
}

export function cellRect(board, n, pos) {
  const cell = board.w / n;
  const r = Math.floor(pos / n);
  const c = pos % n;
  const x0 = board.x + Math.round(c * cell);
  const y0 = board.y + Math.round(r * cell);
  return { x: x0, y: y0, w: board.x + Math.round((c + 1) * cell) - x0, h: board.y + Math.round((r + 1) * cell) - y0 };
}

/** The board: tiles from `image` (square canvas) placed by puzzle.order. */
export function drawBoard(ctx, puzzle, image, board, { hover = null, dragFrom = null, dragCursor = null,
  solvedGlow = 0 } = {}) {
  const n = puzzle.n;
  const ts = image.width / n;
  fillRect(ctx, board.x - 8, board.y - 8, board.w + 16, board.h + 16, DARK, 0.85, 6);
  const drawTile = (tile, x, y, w, h) => {
    const tr = Math.floor(tile / n);
    const tc = tile % n;
    ctx.drawImage(image, tc * ts, tr * ts, ts, ts, x, y, w, h);
  };
  for (let pos = 0; pos < n * n; pos++) {
    const cr = cellRect(board, n, pos);
    if (pos === dragFrom) {                                   // empty slot
      fillRect(ctx, cr.x, cr.y, cr.w, cr.h, '#464646');
      ctx.strokeStyle = GRAY; ctx.lineWidth = 2;
      ctx.strokeRect(cr.x + 5, cr.y + 5, cr.w - 10, cr.h - 10);
      continue;
    }
    drawTile(puzzle.order[pos], cr.x, cr.y, cr.w, cr.h);
  }
  if (solvedGlow <= 0) {                                      // grid lines (hidden once solved)
    ctx.strokeStyle = DARK; ctx.lineWidth = 2;
    ctx.beginPath();
    for (let i = 1; i < n; i++) {
      const off = Math.round(i * board.w / n);
      ctx.moveTo(board.x + off, board.y); ctx.lineTo(board.x + off, board.y + board.h);
      ctx.moveTo(board.x, board.y + off); ctx.lineTo(board.x + board.w, board.y + off);
    }
    ctx.stroke();
  }
  if (hover !== null) {
    const cr = cellRect(board, n, hover);
    ctx.strokeStyle = dragFrom !== null ? GOOGLE.green : GOOGLE.yellow;
    ctx.lineWidth = 4;
    ctx.strokeRect(cr.x + 2, cr.y + 2, cr.w - 4, cr.h - 4);
  }
  if (dragFrom !== null && dragCursor) {                      // the tile follows the finger
    const cr = cellRect(board, n, dragFrom);
    const s = Math.round(cr.w * 1.1);
    const tx = dragCursor.x - s / 2;
    const ty = dragCursor.y - s / 2;
    ctx.save();
    ctx.shadowColor = 'rgba(0,0,0,0.5)'; ctx.shadowBlur = 18; ctx.shadowOffsetX = 8; ctx.shadowOffsetY = 10;
    drawTile(puzzle.order[dragFrom], tx, ty, s, s);
    ctx.restore();
    ctx.strokeStyle = WHITE; ctx.lineWidth = 3;
    ctx.strokeRect(tx, ty, s, s);
  }
  if (solvedGlow > 0) {
    const g = 6 + 10 * solvedGlow;
    ctx.strokeStyle = GOOGLE.green; ctx.lineWidth = g;
    ctx.strokeRect(board.x - g / 2, board.y - g / 2, board.w + g, board.h + g);
  }
}

export function drawButton(ctx, r, label, color, progress = 0, hovered = false, size = 40) {
  fillRect(ctx, r.x, r.y, r.w, r.h, color, hovered ? 0.95 : 0.7, 14);
  if (progress > 0) {
    ctx.save();
    ctx.beginPath(); ctx.roundRect(r.x, r.y, r.w, r.h, 14); ctx.clip();
    // RTL: the hold progress fills from right to left
    const pw = r.w * Math.min(1, progress);
    fillRect(ctx, r.x + r.w - pw, r.y, pw, r.h, WHITE, 0.45);
    ctx.restore();
  }
  ctx.strokeStyle = WHITE; ctx.lineWidth = hovered ? 4 : 2;
  ctx.beginPath(); ctx.roundRect(r.x, r.y, r.w, r.h, 14); ctx.stroke();
  drawText(ctx, label, r.x + r.w / 2, r.y + r.h / 2 + 2, { size });
}

/** Grid-size choice: the selected one is solid GDG blue with a thick white border. */
export function drawChoice(ctx, r, label, selected, progress = 0, hovered = false) {
  fillRect(ctx, r.x, r.y, r.w, r.h, selected ? GOOGLE.blue : DARK, selected ? 0.95 : (hovered ? 0.85 : 0.65), 12);
  if (progress > 0) {
    ctx.save();
    ctx.beginPath(); ctx.roundRect(r.x, r.y, r.w, r.h, 12); ctx.clip();
    const pw = r.w * Math.min(1, progress);
    fillRect(ctx, r.x + r.w - pw, r.y, pw, r.h, WHITE, 0.4);       // RTL: fills right -> left
    ctx.restore();
  }
  ctx.strokeStyle = selected ? WHITE : (hovered ? GOOGLE.yellow : 'rgba(255,255,255,0.5)');
  ctx.lineWidth = selected ? 4 : (hovered ? 3 : 2);
  ctx.beginPath(); ctx.roundRect(r.x, r.y, r.w, r.h, 12); ctx.stroke();
  drawText(ctx, label, r.x + r.w / 2, r.y + r.h / 2 + 1, { size: 28, weight: selected ? 800 : 600 });
}

export function drawRing(ctx, cx, cy, radius, progress, color = GOOGLE.green) {
  ctx.save();
  ctx.lineWidth = 10; ctx.strokeStyle = '#000';
  ctx.beginPath(); ctx.arc(cx, cy, radius, 0, Math.PI * 2); ctx.stroke();
  if (progress > 0) {
    ctx.lineWidth = 7; ctx.strokeStyle = color; ctx.lineCap = 'round';
    ctx.beginPath(); ctx.arc(cx, cy, radius, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * Math.min(1, progress));
    ctx.stroke();
  }
  ctx.restore();
}

export class Confetti {
  constructor(w, h, rng, count = 90) {
    this.w = w;
    this.h = h;
    const u = (a, b) => a + (b - a) * rng();
    this.parts = Array.from({ length: count }, () => ({
      x0: u(0, w), y0: u(-h, 0), vy: u(140, 320), vx: u(-40, 40),
      color: COLORS[Math.floor(rng() * 4)], size: Math.round(u(6, 12)), phase: u(0, Math.PI * 2),
    }));
  }

  draw(ctx, t) {
    for (const p of this.parts) {
      const x = (((p.x0 + p.vx * t + 15 * Math.sin(p.phase + 4 * t)) % this.w) + this.w) % this.w;
      const y = p.y0 + p.vy * t;
      if (y >= 0 && y < this.h) {
        ctx.fillStyle = p.color;
        ctx.fillRect(x, y, p.size, p.size / 2 + 2);
      }
    }
  }
}
