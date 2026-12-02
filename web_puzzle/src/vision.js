/**
 * MediaPipe Tasks Vision wrappers (FaceDetector + HandLandmarker).
 * Everything is loaded from files inside this repo (no CDN). The rest of the
 * game only sees plain data:
 *   face.detect(source, ts) -> [{x, y, w, h, score}]  (normalized 0..1, un-mirrored)
 *   hand.detect(source, ts) -> [{x, y} x 21] | null    (normalized 0..1, un-mirrored)
 * VIDEO running mode tracks between frames; it needs strictly increasing
 * timestamps, which `monotonic` guarantees.
 */
import { FaceDetector, FilesetResolver, HandLandmarker } from '../../vendor/mediapipe/tasks-vision/vision_bundle.mjs';
import { sizeOf, squareCrop } from './util.js';

const abs = (p) => new URL(p, document.baseURI).href;

async function fetchModel(path, minBytes) {
  const res = await fetch(abs(path));
  if (!res.ok) throw new Error(`model not found: ${path} (HTTP ${res.status})`);
  const buf = new Uint8Array(await res.arrayBuffer());
  if (buf.byteLength < minBytes) {
    throw new Error(`invalid model file ${path} (${buf.byteLength} bytes) - Git LFS pointer or error page?`);
  }
  return buf;
}

function monotonic() {
  let last = -1;
  return (t) => {
    const ts = Math.round(t) > last ? Math.round(t) : last + 1;
    last = ts;
    return ts;
  };
}

/** Try the GPU delegate first, fall back to CPU (e.g. no WebGL2). */
async function createWithFallback(Task, fileset, makeOptions) {
  try {
    return { task: await Task.createFromOptions(fileset, makeOptions('GPU')), delegate: 'GPU' };
  } catch (err) {
    console.warn(`${Task.name}: GPU delegate unavailable, using CPU`, err);
    return { task: await Task.createFromOptions(fileset, makeOptions('CPU')), delegate: 'CPU' };
  }
}

/**
 * Loads both detectors. A failing one is returned as null plus an error
 * message, so the game can fall back (mouse mode / Space to start).
 */
export async function createDetectors(paths, cfg) {
  const fileset = await FilesetResolver.forVisionTasks(abs(paths.wasm));
  const out = { face: null, hand: null, errors: [] };

  try {
    const buffer = await fetchModel(paths.faceModel, 100_000);
    const { task, delegate } = await createWithFallback(FaceDetector, fileset, (d) => ({
      baseOptions: { modelAssetBuffer: buffer, delegate: d },
      runningMode: 'VIDEO',
      minDetectionConfidence: cfg.faceMinConfidence,
    }));
    const ts = monotonic();
    const sq = document.createElement('canvas');
    sq.width = sq.height = 384;
    const sqCtx = sq.getContext('2d', { willReadFrequently: true });
    out.face = {
      delegate,
      /**
       * BlazeFace (short range) squeezes the whole image into 128x128. On a 16:9
       * frame a person standing back from the laptop becomes too small to detect,
       * so we look at a SQUARE crop (centred; top-aligned for portrait frames).
       */
      detect(source, t) {
        const { width: W, height: H } = sizeOf(source);
        const c = squareCrop(W, H);
        sqCtx.drawImage(source, c.x, c.y, c.side, c.side, 0, 0, sq.width, sq.height);
        return task.detectForVideo(sq, ts(t)).detections.map((d) => {
          const k = c.side / sq.width;
          return {
            x: (c.x + d.boundingBox.originX * k) / W,
            y: (c.y + d.boundingBox.originY * k) / H,
            w: (d.boundingBox.width * k) / W,
            h: (d.boundingBox.height * k) / H,
            score: d.categories?.[0]?.score ?? 0,
          };
        });
      },
      close: () => task.close(),
    };
  } catch (err) {
    out.errors.push(`face: ${err.message}`);
  }

  try {
    const buffer = await fetchModel(paths.handModel, 1_000_000);
    const { task, delegate } = await createWithFallback(HandLandmarker, fileset, (d) => ({
      baseOptions: { modelAssetBuffer: buffer, delegate: d },
      runningMode: 'VIDEO',
      numHands: 1,                                  // track ONE hand
      minHandDetectionConfidence: cfg.handMinConfidence,
      minHandPresenceConfidence: cfg.handMinConfidence,
      minTrackingConfidence: cfg.handMinConfidence,
    }));
    const ts = monotonic();
    out.hand = {
      delegate,
      detect(source, t) {
        const r = task.detectForVideo(source, ts(t));
        return r.landmarks?.length ? r.landmarks[0].map((p) => ({ x: p.x, y: p.y })) : null;
      },
      close: () => task.close(),
    };
  } catch (err) {
    out.errors.push(`hand: ${err.message}`);
  }
  return out;
}
