# GDG Face Puzzle — Web version

<div dir="rtl">

**تشغيل سريع:** افتح الرابط في Chrome أو Edge واسمح بالكاميرا:
<code dir="ltr">https://mohammed-algoul.github.io/gdg-gesture-booth/web_puzzle/</code>
افتحه **مرة واحدة مع إنترنت** على لابتوب الفعالية، وبعدها يعمل **بدون إنترنت** من نفس المتصفح.
اختر حجم اللغز (<code dir="ltr">2×2</code>–<code dir="ltr">5×5</code>) ثم اضغط «ابدأ» (نقرة، أو <code dir="ltr">Space</code>، أو اقرص مع التثبيت على الزر ثانية) ← عدّ تنازلي ← التقاط الوجه ← حلّ اللغز بقرص الإبهام والسبابة ← «نعم» لتنزيل الصورة بالإطار. لا شيء يبدأ تلقائيًا، وبعد كل جولة تعود شاشة البداية.
المفاتيح: <code dir="ltr">M</code> وضع الماوس · <code dir="ltr">Space</code> ابدأ · <code dir="ltr">2</code>–<code dir="ltr">5</code> حجم اللغز · <code dir="ltr">F</code> ملء الشاشة · <code dir="ltr">Q</code> إيقاف.

</div>

Browser port of [`face_puzzle/`](../face_puzzle/) (the Python/OpenCV version). It uses the same
game logic, gestures, thresholds and frame, but needs no install. It's a plain static page: no
build step, no CDN, no analytics, no uploads.

## What's the same as the Python version

| Python (`face_puzzle/`) | Web (`web_puzzle/src/`) |
|---|---|
| `puzzle.py` | `puzzle.js` (shuffle never solved, swap, point→tile) |
| `gestures.py` | `gestures.js` (pinch ratio, EMA, hysteresis 0.28 / 0.42, debounce, grace period) |
| `game.py` | `game.js` (start screen → COUNTDOWN → PLAY → WIN → CONSENT → start screen, mouse fallback, pinch-hold buttons) |
| `render.py` | `render.js` (Canvas 2D: board, 21 landmarks, cursor, buttons, confetti) |
| `frame_style.py` + `FrameOverlay` | `frame.js` (rounded 4-colour gradient border + white pill with `assets/gdg_logo.png`) |
| `vision.py` | `vision.js` (MediaPipe Tasks Vision for JS: FaceDetector + HandLandmarker) |
| `config.py` | `config.js` (all thresholds, plus the Arabic UI strings) |

Differences:
- The UI text is Arabic and the layout is mirrored for RTL: stats on the right, tips on the left,
  and on the consent screen the photo on the right with the buttons on the left.
- Saving downloads `GDG_FacePuzzle_YYYYMMDD_HHMMSS.png` through the browser, **only after YES**.
- The last grid size is remembered in `localStorage`, so it survives page reloads. Python keeps it in memory.
- `Q` stops the game and turns the camera off (a page can't close itself). A button restarts it.

## Files that are shared, not copied

The page loads the MediaPipe WASM runtime from `../vendor/mediapipe/tasks-vision/` and the hand
model from `../models/hand_landmarker.task`. These are the same files the photo booth uses, so the
deploy doesn't duplicate ~22 MB. Only the face model (`models/blaze_face_short_range.tflite`), the
logo and the Inter font live in this folder.

## Offline (service worker)

`sw.js` precaches every file the game needs on the first visit (~23 files, ~23 MB):
- Big, rarely-changing files (WASM, models, fonts) are served **cache-first**.
- Page and code are served **network-first with a 3 s timeout**. Updates show up when online, and
  a slow venue network can't stall the page.

It only manages its own `gdg-puzzle-*` caches. The photo booth's service worker was changed to
delete only its own `gdg-booth-*` caches, so the two apps don't wipe each other.

**Event checklist:** open the URL once with internet on the event laptop and wait for the game to
start. Then it works offline in that same browser profile. Don't use a private/incognito window:
its cache is deleted when it closes.

## Frame

- **Live screen:** the frame is drawn at the canvas size.
- **Saved photo:** the frame is drawn at 1080×1080.
- **Official artwork:** add a transparent PNG as `web_puzzle/assets/gdg_frame.png`, in any aspect
  ratio. It is used for the saved photo instead of the generated frame. The transparent "photo
  window" is detected automatically, and the face is fitted into it without stretching. Until
  that file exists, the browser console shows one harmless 404 for it.

## Run locally

```bash
python serve.py          # from the repo root, then open http://localhost:8000/web_puzzle/
```

The camera works only over HTTPS or `http://localhost`, not by opening `file://` directly.

## Tests

`node --test` from the repo root runs the unit tests in `web_puzzle/tests/` (puzzle, gestures,
frame window detection, crop, file name), along with the photo booth's tests. `game_flow.test.js` runs
the real `Game` class with a no-op canvas to test the start screen:
- it never auto-starts
- START works by click, Space, and pinch-hold (the hand must be seen open first)
- the grid picker works by key, click and pinch-hold, and the choice is remembered
- with no face at capture time it returns to the start screen
- after YES / NO / timeout it returns to the start screen and waits there
The game was also tested end-to-end in headless Chromium:
- A fake camera streamed a real portrait photo, so the real FaceDetector, countdown and capture ran.
  START and the grid size were chosen by simulated pinch-hold and by real mouse clicks. The grid
  size survived a reload.
- A second fake camera with no face checked the "لم يتم اكتشاف وجه، حاول مرة أخرى" path.
- The real HandLandmarker ran on a hand photo (21 landmarks).
- Simulated pinches solved the puzzle, and pinch-hold YES triggered the download.
- Real mouse events checked the mouse fallback, and NO produced no download.
- An offline reload, served from the service worker cache, loaded both models.
