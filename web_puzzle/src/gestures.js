/**
 * Hand landmarks -> clean GRAB / DRAG / RELEASE events (port of face_puzzle/gestures.py).
 *
 * Landmarks: 21 {x, y} points in canvas PIXELS (not normalized: normalized x and
 * y are scaled differently on a 4:3/16:9 image, which would distort distances).
 *
 * Why so much machinery for a pinch?
 *  - landmarks jitter -> HYSTERESIS: grab below one threshold, release above a higher one
 *  - a single noisy frame can still cross -> DEBOUNCE: k consecutive frames to change state
 *  - MediaPipe loses the hand for a frame or two -> GRACE PERIOD before dropping a tile
 *  - the cursor shakes -> EMA smoothing: s = a*new + (1-a)*s
 */
export const WRIST = 0, THUMB_TIP = 4, INDEX_MCP = 5, INDEX_TIP = 8, MIDDLE_MCP = 9, PINKY_MCP = 17;

const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);

/** Palm length (wrist -> middle knuckle); palm width * 1.2 when the palm is tilted. */
export function handSize(lm) {
  return Math.max(dist(lm[WRIST], lm[MIDDLE_MCP]), 1.2 * dist(lm[INDEX_MCP], lm[PINKY_MCP]), 1e-6);
}

/** Thumb-tip to index-tip distance / hand size: same value near or far from the camera. */
export function pinchRatio(lm) {
  return dist(lm[THUMB_TIP], lm[INDEX_TIP]) / handSize(lm);
}

/** The cursor: midway between thumb tip and index tip. */
export function pinchPoint(lm) {
  return { x: (lm[THUMB_TIP].x + lm[INDEX_TIP].x) / 2, y: (lm[THUMB_TIP].y + lm[INDEX_TIP].y) / 2 };
}

export class EMA {
  constructor(alpha) {
    if (!(alpha > 0 && alpha <= 1)) throw new RangeError('alpha must be in (0, 1]');
    this.alpha = alpha;
    this.value = null;
  }

  update(p) {
    if (this.value === null) this.value = { x: p.x, y: p.y };   // first sample: no lag
    else {
      const a = this.alpha;
      this.value = { x: a * p.x + (1 - a) * this.value.x, y: a * p.y + (1 - a) * this.value.y };
    }
    return this.value;
  }

  reset() { this.value = null; }
}

export const PinchState = Object.freeze({ IDLE: 'IDLE', GRABBING: 'GRABBING', RELEASED: 'RELEASED' });
export const EventType = Object.freeze({ NONE: 'NONE', GRAB: 'GRAB', DRAG: 'DRAG', RELEASE: 'RELEASE' });

/** IDLE -> GRABBING -> RELEASED (one frame) -> IDLE, with hysteresis + debounce + grace. */
export class PinchTracker {
  constructor({ grabThreshold = 0.28, releaseThreshold = 0.42, grabFrames = 2, releaseFrames = 2,
    lostGraceFrames = 6, smoothingAlpha = 0.45 } = {}) {
    if (grabThreshold >= releaseThreshold) {
      throw new RangeError('grabThreshold must be smaller than releaseThreshold (hysteresis)');
    }
    this.grabThreshold = grabThreshold;
    this.releaseThreshold = releaseThreshold;
    this.grabFrames = Math.max(1, grabFrames);
    this.releaseFrames = Math.max(1, releaseFrames);
    this.lostGraceFrames = Math.max(0, lostGraceFrames);
    this.ema = new EMA(smoothingAlpha);
    this.reset();
  }

  reset() {
    this.state = PinchState.IDLE;
    this.below = 0;   // consecutive frames under the grab threshold
    this.above = 0;   // consecutive frames over the release threshold
    this.lost = 0;    // consecutive frames without a hand
    this.ema.reset();
  }

  get isGrabbing() { return this.state === PinchState.GRABBING; }

  #ev(type, cursor, ratio, handVisible) {
    return { type, state: this.state, cursor: cursor ? { ...cursor } : null, ratio, handVisible };
  }

  /** @param {Array<{x:number,y:number}>|null} landmarks */
  update(landmarks) {
    if (this.state === PinchState.RELEASED) this.state = PinchState.IDLE;

    if (!landmarks) {                                            // ---- no hand this frame
      this.lost += 1;
      this.below = 0;
      this.above = 0;
      if (this.state === PinchState.GRABBING) {
        if (this.lost > this.lostGraceFrames) {
          this.state = PinchState.RELEASED;
          const ev = this.#ev(EventType.RELEASE, this.ema.value, null, false);
          this.ema.reset();
          return ev;
        }
        return this.#ev(EventType.DRAG, this.ema.value, null, false);   // keep holding
      }
      this.ema.reset();                         // so the cursor does not fly in from the old spot
      return this.#ev(EventType.NONE, null, null, false);
    }

    this.lost = 0;                                               // ---- hand visible
    const ratio = pinchRatio(landmarks);
    const cursor = this.ema.update(pinchPoint(landmarks));

    if (this.state === PinchState.IDLE) {
      this.below = ratio < this.grabThreshold ? this.below + 1 : 0;
      if (this.below >= this.grabFrames) {
        this.state = PinchState.GRABBING;
        this.below = 0;
        this.above = 0;
        return this.#ev(EventType.GRAB, cursor, ratio, true);
      }
      return this.#ev(EventType.NONE, cursor, ratio, true);
    }

    this.above = ratio > this.releaseThreshold ? this.above + 1 : 0;    // GRABBING
    if (this.above >= this.releaseFrames) {
      this.state = PinchState.RELEASED;
      this.below = 0;
      this.above = 0;
      return this.#ev(EventType.RELEASE, cursor, ratio, true);
    }
    return this.#ev(EventType.DRAG, cursor, ratio, true);
  }
}
