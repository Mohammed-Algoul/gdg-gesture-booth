/**
 * Page wiring: camera -> Game.step() each camera frame -> <canvas>.
 * Also keyboard, mouse/touch, downloads, fullscreen and the service worker.
 */
import { CONFIG, PATHS } from './config.js';
import { startCamera, stopCamera } from './camera.js';
import { createDetectors } from './vision.js';
import { FrameOverlay, buildFrame, headerMetrics, loadFrameAssets } from './frame.js';
import { Game } from './game.js';

const $ = (id) => document.getElementById(id);
const canvas = $('game');
const video = $('video');
const overlay = $('overlay');
const TEST = new URLSearchParams(location.search).has('test');

let game = null;
const GRID_KEY = 'gdgFacePuzzle.gridSize';
const storage = {                                         // localStorage can throw (privacy modes)
  get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* ignore */ } },
};
let stream = null;
let running = false;

function showOverlay(title, sub = '', { button = null, error = false } = {}) {
  overlay.hidden = false;
  overlay.dataset.error = error ? '1' : '';
  $('ovTitle').textContent = title;
  $('ovSub').textContent = sub;
  const btn = $('ovButton');
  btn.hidden = !button;
  if (button) {
    btn.textContent = button.label;
    btn.onclick = button.onClick;
  }
}

const hideOverlay = () => { overlay.hidden = true; };

/** Download a Blob (only ever called after the player chose YES). */
function download(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

function loop() {
  if (!running) return;
  if (video.readyState >= 2) game.step(video, performance.now());
  // One step per NEW camera frame (no wasted MediaPipe runs); rAF as fallback.
  if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(loop);
  else requestAnimationFrame(loop);
}

async function startLoop() {
  if (!stream) stream = await startCamera(video);
  running = true;
  hideOverlay();
  if (!TEST) loop();
}

function stopAll() {
  running = false;
  if (document.fullscreenElement) document.exitFullscreen?.();
  stopCamera(stream);
  stream = null;
  video.srcObject = null;
  showOverlay('توقفت اللعبة', 'الكاميرا مطفأة الآن.', {
    button: { label: 'تشغيل مجددًا', onClick: () => startLoop().catch(fail) },
  });
}

function toggleFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen?.();
  else document.documentElement.requestFullscreen?.().catch(() => {});
}

function fail(err) {
  console.error(err);
  showOverlay('تعذّر التشغيل', err?.message || String(err), {
    error: true,
    button: { label: 'إعادة المحاولة', onClick: () => location.reload() },
  });
}

function canvasPoint(e) {
  // the canvas is letterboxed with object-fit: contain -> undo that mapping
  const r = canvas.getBoundingClientRect();
  const s = Math.min(r.width / canvas.width, r.height / canvas.height);
  const ox = r.left + (r.width - canvas.width * s) / 2;
  const oy = r.top + (r.height - canvas.height * s) / 2;
  return { x: (e.clientX - ox) / s, y: (e.clientY - oy) / s };
}

async function boot() {
  showOverlay('جاري التحميل…', 'تشغيل الكاميرا');
  stream = await startCamera(video);
  const H = CONFIG.displayHeight;
  const W = Math.round(H * video.videoWidth / video.videoHeight);
  canvas.width = W;
  canvas.height = H;

  showOverlay('جاري التحميل…', 'تحميل النماذج (أول مرة فقط تحتاج إنترنت)');
  const [assets, detectors] = await Promise.all([loadFrameAssets(PATHS), createDetectors(PATHS, CONFIG)]);
  detectors.errors.forEach((e) => console.warn('[vision]', e));
  const photoFrame = await FrameOverlay.load(PATHS, CONFIG.outputSize, assets);
  const liveFrame = buildFrame(W, H, assets);

  game = new Game({
    canvas, cfg: CONFIG, face: detectors.face, hand: detectors.hand,
    overlay: photoFrame, liveFrame, header: headerMetrics(W, H), save: download,
    // the grid size chosen by the last player is remembered (also across reloads)
    initialGrid: Number(storage.get(GRID_KEY)), onGridChange: (n) => storage.set(GRID_KEY, String(n)),
  });
  if (detectors.errors.length) {
    $('banner').hidden = false;
    $('banner').textContent = detectors.hand
      ? 'تعذّر تحميل نموذج الوجه — سيتم التقاط وسط الصورة بدل الوجه.'
      : 'تعذّر تحميل نموذج اليد — اللعب بالماوس فقط (M).';
  }

  window.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || !game) return;
    if (e.key === ' ') e.preventDefault();               // no page scroll
    if (!running && (e.key === 'q' || e.key === 'Q')) return;
    const action = game.handleKey(e.key);
    if (action === 'fullscreen') toggleFullscreen();
    if (action === 'quit') stopAll();
  });
  canvas.addEventListener('pointerdown', (e) => {
    canvas.setPointerCapture(e.pointerId);
    const p = canvasPoint(e);
    game.onPointer('down', p.x, p.y);
  });
  canvas.addEventListener('pointermove', (e) => { const p = canvasPoint(e); game.onPointer('move', p.x, p.y); });
  canvas.addEventListener('pointerup', (e) => { const p = canvasPoint(e); game.onPointer('up', p.x, p.y); });
  canvas.addEventListener('dblclick', toggleFullscreen);

  if (TEST) {                                           // browser tests drive the game step by step
    window.__puzzle = { game, video, detectors, step: (tMs) => game.step(video, tMs) };
  }
  await startLoop();
  document.body.dataset.ready = '1';
}

if ('serviceWorker' in navigator && location.protocol !== 'file:') {
  navigator.serviceWorker.register('sw.js').catch((err) => console.warn('SW registration failed', err));
}

boot().catch(fail);
