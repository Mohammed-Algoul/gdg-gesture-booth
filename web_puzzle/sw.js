/*
 * Offline support for GDG Face Puzzle.
 * Open the page ONCE with internet; every file below is cached and the game
 * then works offline on that browser/laptop.
 *
 * - Big, rarely-changing files (MediaPipe WASM, models, fonts): cache-first.
 * - Code and page (html/js/css/png): network-first with a short timeout, so
 *   updates arrive when online but a slow/captive venue network never blocks.
 * Cross-origin requests are never touched (the page's CSP blocks them anyway).
 */
const VERSION = 'v2';
const CACHE = `gdg-puzzle-${VERSION}`;
const PRECACHE = [
  './',
  'index.html',
  'styles.css',
  'src/main.js',
  'src/config.js',
  'src/camera.js',
  'src/vision.js',
  'src/frame.js',
  'src/render.js',
  'src/game.js',
  'src/puzzle.js',
  'src/gestures.js',
  'src/util.js',
  'assets/gdg_logo.png',
  'assets/fonts/Inter-Bold.otf',
  'assets/fonts/Inter-Regular.otf',
  'models/blaze_face_short_range.tflite',
  '../models/hand_landmarker.task',
  '../vendor/mediapipe/tasks-vision/vision_bundle.mjs',
  '../vendor/mediapipe/tasks-vision/wasm/vision_wasm_internal.js',
  '../vendor/mediapipe/tasks-vision/wasm/vision_wasm_internal.wasm',
  '../assets/icon.svg',
];
const OPTIONAL = ['assets/gdg_frame.png'];      // official frame, if someone adds it
const CACHE_FIRST = /\.(wasm|task|tflite|otf|woff2?)$|vision_bundle\.mjs$|vision_wasm_internal\.js$/;
const NETWORK_TIMEOUT_MS = 3000;

self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    // Required files: if one fails the install fails and is retried on the next visit.
    await cache.addAll(PRECACHE);
    await Promise.all(OPTIONAL.map((u) => cache.add(u).catch(() => undefined)));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    // Only delete OUR old versions; the photo booth's caches are left alone.
    await Promise.all(keys.filter((k) => k.startsWith('gdg-puzzle-') && k !== CACHE).map((k) => caches.delete(k)));
    await self.clients.claim();
  })());
});

async function cacheFirst(req) {
  const hit = await caches.match(req, { ignoreSearch: true });
  if (hit) return hit;
  const res = await fetch(req);
  if (res.ok) (await caches.open(CACHE)).put(req, res.clone());
  return res;
}

async function networkFirst(req) {
  const cache = await caches.open(CACHE);
  try {
    const res = await Promise.race([
      fetch(req),
      new Promise((_, reject) => setTimeout(() => reject(new Error('timeout')), NETWORK_TIMEOUT_MS)),
    ]);
    if (res.ok) cache.put(req, res.clone());
    return res;
  } catch {
    const hit = await cache.match(req, { ignoreSearch: true });
    if (hit) return hit;
    if (req.mode === 'navigate') {
      const page = await cache.match('index.html');
      if (page) return page;
    }
    return Response.error();
  }
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET' || new URL(req.url).origin !== self.location.origin) return;
  event.respondWith(CACHE_FIRST.test(new URL(req.url).pathname) ? cacheFirst(req) : networkFirst(req));
});
