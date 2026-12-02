/**
 * The game state machine (port of face_puzzle/game.py):
 *   ATTRACT -> COUNTDOWN -> PLAY -> WIN -> CONSENT -> ATTRACT
 *
 * The Game never opens the camera or touches the page: main.js feeds it a
 * video frame + a timestamp (`step`) and keyboard/pointer events. Detectors,
 * clock, RNG and the "save" function are injected, so the same class runs in
 * the browser tests with simulated input.
 */
import { CONFIG, T } from './config.js';
import { EventType, PinchTracker } from './gestures.js';
import { Puzzle, makeRng, tileIndexFromPoint } from './puzzle.js';
import { makeCanvas } from './frame.js';
import { sizeOf } from './util.js';
import * as R from './render.js';
import { GOOGLE } from './config.js';

export const State = Object.freeze({
  ATTRACT: 'ATTRACT', COUNTDOWN: 'COUNTDOWN', PLAY: 'PLAY', WIN: 'WIN', CONSENT: 'CONSENT',
});

/**
 * Square crop around a face box (pixels) with `margin` on every side
 * (0.4 -> side = 1.8x face size, brings in hair and chin). Shifted, never
 * squashed, to stay inside the W x H frame.
 */
export function cropSquare(W, H, box, margin) {
  let side = Math.round(Math.max(box.w, box.h) * (1 + 2 * margin));
  side = Math.max(16, Math.min(side, W, H));
  const cx = box.x + box.w / 2;
  const cy = box.y + box.h / 2 - 0.08 * box.h;            // slightly up: more hair, less neck
  const x = Math.round(Math.min(Math.max(cx - side / 2, 0), W - side));
  const y = Math.round(Math.min(Math.max(cy - side / 2, 0), H - side));
  return { x, y, side };
}

export function fileStamp(d) {
  const p = (v) => String(v).padStart(2, '0');
  return `GDG_FacePuzzle_${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}_` +
    `${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}.png`;
}

/** Grab/drag/drop logic shared by hand AND mouse (both produce the same events). */
export class DragController {
  constructor() { this.dragFrom = null; }

  reset() { this.dragFrom = null; }

  /** Returns true if this event produced a swap. */
  update(puzzle, board, type, pos) {
    const idx = pos ? tileIndexFromPoint(pos.x, pos.y, board.x, board.y, board.w, puzzle.n) : null;
    if (type === EventType.GRAB) this.dragFrom = idx;
    else if (type === EventType.RELEASE) {
      const src = this.dragFrom;
      this.dragFrom = null;
      if (src !== null && idx !== null) return puzzle.swapPositions(src, idx);
    }
    return false;
  }
}

export class Game {
  /**
   * @param {object} o
   * @param {HTMLCanvasElement} o.canvas  where everything is drawn (W x H)
   * @param {object|null} o.face          face detector (vision.js) or null
   * @param {object|null} o.hand          hand tracker (vision.js) or null
   * @param {import('./frame.js').FrameOverlay} o.overlay  frame for the saved photo
   * @param {HTMLCanvasElement|null} o.liveFrame  frame drawn around the live screen
   * @param {(blob: Blob, name: string) => void} o.save
   */
  constructor({ canvas, cfg = CONFIG, face = null, hand = null, overlay, liveFrame = null,
    header = { pillBottom: 0, border: 0 }, rng = makeRng(), nowDate = () => new Date(), save }) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.cfg = cfg;
    this.face = face;
    this.hand = hand;
    this.overlay = overlay;
    this.liveFrame = liveFrame;
    this.rng = rng;
    this.nowDate = nowDate;
    this.save = save;
    this.W = canvas.width;
    this.H = canvas.height;
    this.mouseMode = !hand;
    this.gridSize = cfg.gridSize;
    this.tracker = new PinchTracker({
      grabThreshold: cfg.pinchGrabThreshold, releaseThreshold: cfg.pinchReleaseThreshold,
      grabFrames: cfg.pinchGrabFrames, releaseFrames: cfg.pinchReleaseFrames,
      lostGraceFrames: cfg.handLostGraceFrames, smoothingAlpha: cfg.smoothingAlpha,
    });
    this.drag = new DragController();
    this.inset = header.border + 14;
    this.top = header.pillBottom + 12;
    const side = Math.floor(Math.min(this.H - this.top - this.inset - 10, this.W - 2 * this.inset));
    this.board = { x: Math.floor((this.W - side) / 2), y: this.top + 6, w: side, h: side };
    this.mouse = { pos: null, down: false, events: [] };
    this.toast = null;
    this.fps = 0;
    this.lastT = null;
    this.cooldownUntil = 0;
    this.lastSavedName = null;
    /** Tests can set this to hand landmarks in canvas pixels (or null) instead of running MediaPipe. */
    this.handOverridePx = undefined;
    this.resetRound();
    this.state = State.ATTRACT;
  }

  // ------------------------------------------------------------------ lifecycle
  resetRound() {
    this.puzzle = null;
    this.image = null;           // the captured face (square canvas)
    this.finalImage = null;      // framed result
    this.faceBox = null;         // last face box (normalized, already mirrored)
    this.prevFace = null;
    this.steadySince = null;
    this.lastFaceSeen = 0;
    this.manualStart = false;
    this.playStart = this.winStart = this.consentStart = 0;
    this.elapsedFinal = 0;
    this.flashUntil = 0;
    this.holdButton = null;
    this.holdStart = 0;
    this.armed = false;
    this.lastRatio = null;
    this.drag.reset();
    this.tracker.reset();
    this.confetti = null;
  }

  restart() {
    this.resetRound();
    this.state = State.ATTRACT;
  }

  showToast(text, seconds, color = R.WHITE) {
    this.toast = { text, until: this.now + seconds, color };
  }

  // ------------------------------------------------------------------ input
  /** Returns 'quit' | 'fullscreen' | null for main.js to act on. */
  handleKey(key) {
    const k = key.length === 1 ? key.toLowerCase() : key;
    if (k === 'q') return 'quit';
    if (k === 'f') return 'fullscreen';
    if (k === 'r') {
      this.restart();
      this.showToast(T.restarted, 1.2);
    } else if (k === 'm') {
      if (!this.hand) {
        this.mouseMode = true;
        this.showToast(T.noHandModel, 2.5, GOOGLE.yellow);
      } else {
        this.mouseMode = !this.mouseMode;
        this.showToast(this.mouseMode ? T.mouseOn : T.handOn, 1.5);
      }
      this.drag.reset();
      this.tracker.reset();
      this.mouse.events = [];
    } else if (k === ' ' && this.state === State.ATTRACT) {
      this.startCountdown(true);
    } else if ('23456'.includes(k) && k.length === 1) {
      this.gridSize = Number(k);
      this.showToast(T.gridNext(k), 1.5);
    } else if (this.state === State.CONSENT && (k === 'y' || k === 'n')) {
      this.answerConsent(k === 'y');
    }
    return null;
  }

  /** Pointer in canvas pixels. type: 'down' | 'move' | 'up'. */
  onPointer(type, x, y) {
    this.mouse.pos = { x, y };
    if (type === 'down') { this.mouse.down = true; this.mouse.events.push(EventType.GRAB); }
    if (type === 'up') { this.mouse.down = false; this.mouse.events.push(EventType.RELEASE); }
  }

  /** Mouse and hand unified: { events, cursor, pressed }. */
  pointerEvents(handPx) {
    if (this.mouseMode) {
      const events = this.mouse.events.length ? this.mouse.events
        : [this.mouse.down ? EventType.DRAG : EventType.NONE];
      this.mouse.events = [];
      return { events, cursor: this.mouse.pos, pressed: this.mouse.down };
    }
    const ev = this.tracker.update(handPx);
    this.lastRatio = ev.ratio;
    return { events: [ev.type], cursor: ev.cursor, pressed: this.tracker.isGrabbing };
  }

  // ------------------------------------------------------------------ main step
  /** One frame. `source` = <video> (or any drawable), `tMs` = monotonic milliseconds. */
  step(source, tMs) {
    const now = tMs / 1000;
    this.now = now;
    if (this.lastT !== null && now > this.lastT) {
      const inst = 1 / (now - this.lastT);
      this.fps = this.fps ? 0.9 * this.fps + 0.1 * inst : inst;
    }
    this.lastT = now;
    this.source = source;
    const { ctx, W, H } = this;
    this.lastRatio = null;

    ctx.save();                                       // camera image (mirrored = selfie view)
    if (this.cfg.mirror) { ctx.translate(W, 0); ctx.scale(-1, 1); }
    ctx.drawImage(source, 0, 0, W, H);
    ctx.restore();

    let handPx = null;
    if ([State.PLAY, State.WIN, State.CONSENT].includes(this.state) && !this.mouseMode) {
      if (this.handOverridePx !== undefined) handPx = this.handOverridePx;
      else if (this.hand) {
        const pts = this.hand.detect(source, tMs);
        if (pts) handPx = pts.map((p) => ({ x: (this.cfg.mirror ? 1 - p.x : p.x) * W, y: p.y * H }));
      }
    }

    ({
      [State.ATTRACT]: () => this.attract(handPx, now, tMs),
      [State.COUNTDOWN]: () => this.countdown(handPx, now, tMs),
      [State.PLAY]: () => this.play(handPx, now),
      [State.WIN]: () => this.win(handPx, now),
      [State.CONSENT]: () => this.consent(handPx, now),
    })[this.state]();
    this.drawOverlay(now);
  }

  // ------------------------------------------------------------------ face
  detectOneFace(tMs) {
    if (!this.face) return { faces: [], box: null };
    const faces = this.face.detect(this.source, tMs)
      .filter((f) => f.h >= this.cfg.faceMinSize && f.score >= this.cfg.faceMinConfidence)
      .map((f) => (this.cfg.mirror ? { ...f, x: 1 - f.x - f.w } : f));
    return { faces, box: faces.length === 1 ? faces[0] : null };
  }

  drawFaceBox(box, color, progress = null, minRingY = 0) {
    const { ctx, W, H } = this;
    const x = box.x * W, y = box.y * H, w = box.w * W, h = box.h * H;
    ctx.strokeStyle = color; ctx.lineWidth = 3;
    ctx.strokeRect(x, y, w, h);
    if (progress !== null) R.drawRing(ctx, x + w / 2, Math.max(minRingY, y - 30), 18, progress);
  }

  attract(handPx, now, tMs) {
    const { ctx, W, H } = this;
    const { faces, box } = this.detectOneFace(tMs);
    const cooling = now < this.cooldownUntil;
    let progress = 0;
    if (box && !cooling) {
      const c = { x: box.x + box.w / 2, y: (box.y + box.h / 2) * (H / W) };   // same units on both axes
      const size = Math.max(box.w, box.h * (H / W));
      if (this.prevFace) {
        const jump = Math.hypot(c.x - this.prevFace.x, c.y - this.prevFace.y) / size;
        if (jump > this.cfg.faceSteadyTolerance) this.steadySince = now;
      }
      if (this.steadySince === null) this.steadySince = now;
      this.prevFace = c;
      this.faceBox = box;
      progress = (now - this.steadySince) / this.cfg.faceSteadySeconds;
    } else {
      this.prevFace = null;
      this.steadySince = null;
    }

    const bandBottom = this.top + Math.round(H * 0.13);
    R.fillRect(ctx, 0, 0, W, bandBottom, R.DARK, 0.55);
    if (box) this.drawFaceBox(box, cooling ? R.GRAY : GOOGLE.green, cooling ? null : Math.min(1, progress), bandBottom + 26);
    R.drawText(ctx, 'GDG Face Puzzle', W / 2, this.top + H * 0.05, { size: 54 });
    const bw = Math.round(W * 0.06);
    R.COLORS.forEach((c, i) => R.fillRect(ctx, W / 2 - 2 * bw + i * bw, this.top + Math.round(H * 0.095), bw, 7, c));

    let msg;
    if (cooling) msg = T.nextPlayer(Math.ceil(this.cooldownUntil - now));
    else if (!this.face) msg = T.pressSpace;
    else if (faces.length > 1) msg = T.oneFace;
    else if (box) msg = T.holdStill;
    else msg = T.showFace;
    R.drawText(ctx, msg, W / 2, H * 0.74, { size: 40, color: GOOGLE.yellow });
    R.drawText(ctx, T.gridLabel(this.gridSize), W / 2, H * 0.80, { size: 22, weight: 600 });
    if (box && progress >= 1) this.startCountdown(false);
  }

  startCountdown(manual) {
    this.state = State.COUNTDOWN;
    this.manualStart = manual || !this.face;
    this.countdownStart = this.now ?? 0;
    this.lastFaceSeen = this.countdownStart;
  }

  countdown(handPx, now, tMs) {
    const { ctx, W, H } = this;
    if (!this.manualStart) {
      const { box } = this.detectOneFace(tMs);
      if (box) {
        this.faceBox = box;
        this.lastFaceSeen = now;
        this.drawFaceBox(box, GOOGLE.yellow);
      } else if (now - this.lastFaceSeen > 1.0) {             // walked away: start over
        this.restart();
        this.showToast(T.faceLost, 1.5, GOOGLE.yellow);
        return;
      }
    }
    const remaining = this.cfg.countdownSeconds - (now - this.countdownStart);
    if (remaining <= 0) {
      this.capture(now);
      this.play(null, now);
      return;
    }
    const n = Math.ceil(remaining);
    const frac = remaining - Math.floor(remaining) || 1;
    R.drawText(ctx, String(n), W / 2, H / 2, { size: Math.round(130 + 80 * frac), weight: 800 });
    R.drawText(ctx, T.getReady, W / 2, H * 0.85, { size: 44, color: GOOGLE.yellow });
  }

  capture(now) {
    const { width: vw, height: vh } = sizeOf(this.source);
    const clean = makeCanvas(vw, vh);                  // un-annotated, mirrored camera frame
    const c = clean.getContext('2d');
    if (this.cfg.mirror) { c.translate(vw, 0); c.scale(-1, 1); }
    c.drawImage(this.source, 0, 0, vw, vh);
    let crop;
    if (this.faceBox && !this.manualStart) {
      crop = cropSquare(vw, vh, { x: this.faceBox.x * vw, y: this.faceBox.y * vh,
        w: this.faceBox.w * vw, h: this.faceBox.h * vh }, this.cfg.faceMargin);
    } else {                                           // manual start: centre crop
      const side = Math.round(Math.min(vw, vh) * 0.85);
      crop = { x: Math.round((vw - side) / 2), y: Math.round((vh - side) / 2), side };
    }
    const n = this.gridSize;
    const size = Math.floor(this.cfg.puzzleSize / n) * n;   // divisible by n -> equal tiles
    this.image = makeCanvas(size, size);
    const ic = this.image.getContext('2d');
    ic.imageSmoothingQuality = 'high';
    ic.drawImage(clean, crop.x, crop.y, crop.side, crop.side, 0, 0, size, size);
    this.puzzle = new Puzzle(n, this.rng);
    this.state = State.PLAY;
    this.playStart = now;
    this.flashUntil = now + 0.3;
    this.drag.reset();
    this.tracker.reset();
  }

  play(handPx, now) {
    const { ctx, W, H } = this;
    const { events, cursor, pressed } = this.pointerEvents(handPx);
    let swapped = false;
    for (const ev of events) swapped = this.drag.update(this.puzzle, this.board, ev, cursor) || swapped;
    const hover = cursor ? tileIndexFromPoint(cursor.x, cursor.y, this.board.x, this.board.y, this.board.w, this.puzzle.n) : null;

    R.dim(ctx, W, H, 0.35);
    R.drawBoard(ctx, this.puzzle, this.image, this.board, {
      hover, dragFrom: this.drag.dragFrom, dragCursor: this.drag.dragFrom !== null ? cursor : null,
    });
    this.drawPlayHud(now - this.playStart);
    this.drawHandAndCursor(handPx, cursor, pressed);
    if (now < this.flashUntil) R.fillRect(ctx, 0, 0, W, H, R.WHITE, (this.flashUntil - now) / 0.3);

    if (swapped && this.puzzle.isSolved()) {
      this.state = State.WIN;
      this.winStart = now;
      this.elapsedFinal = now - this.playStart;
      this.drag.reset();
      this.confetti = new R.Confetti(W, H, this.rng);
    }
  }

  drawPlayHud(elapsed) {
    const { ctx, W } = this;
    const b = this.board;
    // RTL layout: target + stats on the RIGHT, tips on the LEFT
    const colX = b.x + b.w + 18;
    const colW = W - this.inset - colX;
    if (colW > 80) {
      const thumb = Math.max(60, Math.min(colW, Math.round(this.H * 0.24)));
      const x0 = W - this.inset - thumb;
      const y0 = b.y + 30;
      R.fillRect(ctx, x0 - 6, y0 - 30, thumb + 12, thumb + 36, R.DARK, 0.8, 8);
      R.drawText(ctx, T.target, x0 + thumb / 2, y0 - 15, { size: 16, weight: 600, outline: false });
      ctx.drawImage(this.image, x0, y0, thumb, thumb);
      let y = y0 + thumb + 40;
      for (const [label, value] of [[T.moves, String(this.puzzle.moves)], [T.time, R.formatTime(elapsed)],
        [T.inPlace, `${this.puzzle.correctCount()}/${this.puzzle.n ** 2}`]]) {
        R.drawText(ctx, label, W - this.inset, y, { size: 18, color: R.GRAY, weight: 600, align: 'right' });
        R.drawText(ctx, value, W - this.inset, y + 32, { size: 34, align: 'right' });
        y += 76;
      }
    }
    const tipsW = b.x - 18 - this.inset;
    if (tipsW > 100) {
      const tips = [...(this.mouseMode ? T.tipsMouse : T.tipsHand), '', ...T.tipsKeys];
      tips.forEach((t, i) => {
        if (t) R.drawText(ctx, t, b.x - 18, b.y + 30 + i * 32, { size: 17, weight: 600, align: 'right' });
      });
    }
  }

  drawHandAndCursor(handPx, cursor, pressed) {
    if (handPx) R.drawHand(this.ctx, handPx);
    if (cursor && (handPx || this.mouseMode || pressed)) {
      let prog = null;
      if (this.lastRatio !== null && !pressed) {         // how close we are to a pinch
        const g = this.cfg.pinchGrabThreshold;
        const rl = this.cfg.pinchReleaseThreshold * 2;
        prog = Math.max(0, Math.min(1, (rl - this.lastRatio) / (rl - g)));
      }
      R.drawCursor(this.ctx, cursor, pressed, prog);
    }
  }

  win(handPx, now) {
    const { ctx, W, H } = this;
    const t = now - this.winStart;
    this.pointerEvents(handPx);                          // keep the tracker in sync
    R.dim(ctx, W, H, 0.55);
    R.drawBoard(ctx, this.puzzle, this.image, this.board, { solvedGlow: 0.5 + 0.5 * Math.sin(t * 6) });
    this.confetti.draw(ctx, t);
    const pop = Math.min(1, t / 0.35);
    const scale = 1 + 1.6 * (1 - (1 - pop) ** 3) + 0.08 * Math.sin(t * 8);
    R.drawText(ctx, T.completed, W / 2, H / 2, { size: Math.round(40 * scale), color: GOOGLE.yellow, weight: 800 });
    R.drawText(ctx, T.winStats(R.formatTime(this.elapsedFinal), this.puzzle.moves), W / 2, H / 2 + 90, { size: 34 });
    if (handPx) R.drawHand(ctx, handPx);
    if (t >= this.cfg.winAnimationSeconds) {
      this.finalImage = this.overlay.compose(this.image,
        T.photoStats(R.formatTime(this.elapsedFinal), this.puzzle.moves), R.UI_FONT);
      this.state = State.CONSENT;
      this.consentStart = now;
      this.armed = false;
      this.holdButton = null;
      this.mouse.events = [];
    }
  }

  consentButtons() {
    const bw = Math.round(this.W * 0.2);
    const bh = Math.round(this.H * 0.14);
    const x = Math.round(this.W * 0.26) - Math.round(bw / 2);   // RTL: buttons on the left
    return {
      yes: { x, y: Math.round(this.H * 0.42), w: bw, h: bh },
      no: { x, y: Math.round(this.H * 0.61), w: bw, h: bh },
    };
  }

  consent(handPx, now) {
    const { ctx, W, H } = this;
    const { events, cursor, pressed } = this.pointerEvents(handPx);
    const buttons = this.consentButtons();
    const inside = (r) => cursor && cursor.x >= r.x && cursor.x < r.x + r.w && cursor.y >= r.y && cursor.y < r.y + r.h;
    const hovered = inside(buttons.yes) ? 'yes' : inside(buttons.no) ? 'no' : null;

    if (this.mouseMode) {
      if (events.includes(EventType.GRAB) && hovered) { this.answerConsent(hovered === 'yes'); return; }
    } else {
      if (!pressed) this.armed = true;                  // must OPEN the hand first
      if (this.armed && pressed && hovered) {
        if (this.holdButton !== hovered) {
          this.holdButton = hovered;
          this.holdStart = now;
        } else if (now - this.holdStart >= this.cfg.consentHoldSeconds) {
          this.answerConsent(hovered === 'yes');
          return;
        }
      } else this.holdButton = null;
    }

    R.dim(ctx, W, H, 0.65);
    const fw = this.finalImage.width;
    const fh = this.finalImage.height;
    const boxH = H - this.top - this.inset;
    const boxW = Math.round(W * 0.52);
    const s = Math.min(boxW / fw, boxH / fh);
    const pw = Math.round(fw * s);
    const ph = Math.round(fh * s);
    const px = W - this.inset - boxW + Math.round((boxW - pw) / 2);   // RTL: photo on the right
    const py = this.top + Math.round((boxH - ph) / 2);
    ctx.drawImage(this.finalImage, px, py, pw, ph);
    ctx.strokeStyle = R.WHITE; ctx.lineWidth = 2;
    ctx.strokeRect(px - 1, py - 1, pw + 2, ph + 2);

    const rx = Math.round(W * 0.26);
    R.drawText(ctx, T.savePhoto, rx, this.top + H * 0.05, { size: 46 });
    R.drawText(ctx, this.mouseMode ? T.hintMouse : T.hintHand, rx, this.top + H * 0.12, { size: 22, color: GOOGLE.yellow, weight: 600 });
    R.drawText(ctx, T.hintKeys, rx, this.top + H * 0.17, { size: 18, weight: 600 });
    for (const [key, r] of Object.entries(buttons)) {
      const prog = this.holdButton === key ? (now - this.holdStart) / this.cfg.consentHoldSeconds : 0;
      R.drawButton(ctx, r, key === 'yes' ? T.yes : T.no, key === 'yes' ? GOOGLE.green : GOOGLE.red, prog, hovered === key);
    }
    const left = this.cfg.consentTimeoutSeconds - (now - this.consentStart);
    R.drawText(ctx, T.nothingSaved, rx, H * 0.83, { size: 17, weight: 600 });
    R.drawText(ctx, T.skipping(Math.max(0, Math.ceil(left))), rx, H * 0.88, { size: 16, color: R.GRAY, weight: 600 });
    this.drawHandAndCursor(handPx, cursor, pressed);
    if (left <= 0) this.answerConsent(false, true);
  }

  answerConsent(yes, timedOut = false) {
    if (this.state !== State.CONSENT) return;
    if (yes && this.finalImage) {
      const name = fileStamp(this.nowDate());
      const image = this.finalImage;
      this.lastSavedName = name;
      // Saving happens ONLY here, after an explicit YES.
      image.toBlob((blob) => this.save(blob, name), 'image/png');
      this.showToast(T.saved(name), this.cfg.toastSeconds, GOOGLE.green);
    } else {
      this.showToast(timedOut ? T.noAnswer : T.notSaved, this.cfg.toastSeconds);
    }
    this.restart();
    this.cooldownUntil = this.now + this.cfg.nextPlayerCooldown;
  }

  // ------------------------------------------------------------------ overlay
  drawOverlay(now) {
    const { ctx, W, H } = this;
    if (this.toast && now < this.toast.until) {
      const y = H - this.inset - 60;
      R.fillRect(ctx, this.inset, y, W - 2 * this.inset, 50, R.DARK, 0.85, 10);
      R.drawText(ctx, this.toast.text, W / 2, y + 26, { size: 22, color: this.toast.color, weight: 600 });
    }
    if (this.liveFrame) ctx.drawImage(this.liveFrame, 0, 0, W, H);
    R.drawText(ctx, this.mouseMode ? T.modeMouse : T.modeHand, W - this.inset, this.inset + 12,
      { size: 15, color: this.mouseMode ? GOOGLE.yellow : R.WHITE, align: 'right' });
    if (this.cfg.showFps && this.fps) {
      R.drawText(ctx, `${this.fps.toFixed(1)} FPS`, this.inset, this.inset + 12, { size: 15, align: 'left' });
    }
  }
}
