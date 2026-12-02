# MediaPipe models (bundled for offline use)

| File | Used for | Source (Apache-2.0) |
|---|---|---|
| `blaze_face_short_range.tflite` | FaceDetector (start trigger + crop) | https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/latest/blaze_face_short_range.tflite |
| `hand_landmarker.task` | HandLandmarker (21 landmarks, pinch) | https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task |

Re-download with `python scripts/download_models.py --force` (needs internet once).
