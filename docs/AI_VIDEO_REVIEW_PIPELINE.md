# AI Video Review Pipeline

Current status: the app can run a test-stage AI review from an outfit video. The review intentionally keeps the trained visual model and the VLM output separate so we can compare them while the product flow is still changing.

## Goal

For weekly vibe check posts, the user records or uploads a video. AI review should score that same video against the active vibe, not a separately selected still image.

The expected flow is:

```text
video
  -> sample 3 frames from the middle of the video
  -> center crop only if the frame is clearly wide
  -> FASHN human parser foreground mask
  -> Gaussian noise background
  -> FashionSigLIP vibe classifier on processed frames
  -> average / aggregate model result across frames
  -> VLM receives the 3 frames in one request
  -> app shows model result and VLM result separately
```

The visual classifier must see the same style of input used during training: FASHN foreground with Gaussian-noise background. This is why raw video frames are not passed directly to the trained classifier.

## Important Files

- `pipeline/inference/video_vibe_review.py`
  - Local Python pipeline for frame extraction, FASHN preprocessing, classifier aggregation, and VLM review.
- `scripts/run_video_vibe_review_server.py`
  - Local helper server for the heavy PyTorch/FASHN stack.
- `services/ai-service/ai_svc/routers/vibe_check.py`
  - Exposes `/ai/video-vibe-check`.
  - Tries in-container execution first, then proxies to the local helper at `VIDEO_REVIEW_HELPER_URL`.
- `vibe-app/app/(tabs)/upload.tsx`
  - Sends the submitted video to AI review after post creation.
- `vibe-app/src/services/api.ts`
  - Adds `vibeCheckApi.checkVideo`.

## Local Usage

Start Docker services:

```bash
docker compose up -d
```

Start the local GPU helper:

```bash
python scripts/run_video_vibe_review_server.py --host 0.0.0.0 --port 8010
```

Run an endpoint smoke test with any local video:

```bash
curl -X POST http://localhost:8000/ai/video-vibe-check \
  -F "video=@path/to/outfit.mp4;type=video/mp4" \
  -F "requested_vibe=streetwear after dark" \
  -F "include_vlm=true" \
  -F "frame_count=3"
```

For a classifier-only test:

```bash
python -m pipeline.inference.video_vibe_review \
  --video path/to/outfit.mp4 \
  --vibe "streetwear after dark" \
  --frames 3 \
  --no-vlm
```

## Current Model

The active visual classifier path for this review is:

```text
models/vibe_classifier_grouped_fashn_noise_fashionsiglip_v1
data/embeddings/fashionsiglip_fashn_noise_v1
```

This is a FashionSigLIP visual backbone with a trained vibe/group classifier head. It predicts style group labels only. It does not provide natural-language scoring, outfit advice, or a final product judgment by itself.

## VLM Review

The VLM receives 3 frames from the same outfit video and is explicitly prompted to return one overall result, not separate frame-by-frame reviews.

Current default:

```text
OLLAMA_HOST=http://localhost:11434
VLM_MODEL=qwen2.5vl:7b
```

For the product timeline, VLM-only scoring is acceptable in this project. The style-aware classifier remains useful as a fast visual sanity check and as a future distillation target, but the app does not need to block on more training before shipping a first vibe-check loop.

## Sample Raw Fixtures

A few resized raw dataset examples are committed under `assets/` so GitHub users can inspect or try the pipeline without downloading the full local scrape:

- `assets/sample_raw_90s_minimalism.jpg`
- `assets/sample_raw_streetwear.jpg`
- `assets/sample_raw_old_money.jpg`
- `assets/sample_raw_clean_girl.jpg`

These are intentionally small fixtures. The full scrape remains local under `data/raw` and is not committed.

## Known Gaps

- The Docker `ai-service` image is still intentionally light. Heavy FASHN/FashionSigLIP execution is expected to run through the local helper during development.
- The app UI around AI review is still rough and needs a cleaner product experience.
- VLM output should be persisted with the post once the content/AI contract is finalized.
- The model result and VLM result are shown separately for testing; later the product may collapse these into one clear review.
- Frame sampling is deterministic middle sampling with small jitter. We may tune this after testing real user videos.
