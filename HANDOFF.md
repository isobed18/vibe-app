# HANDOFF.md

## Current State
- **Branch**: `feature/ui-foundation-refresh`
- **Base**: current `origin/main` at `afd40db`.
- **Focus**: frontend UI foundation refresh after feed UX PR.
- **Scope**: light-first/dark-ready theme tokens, shared toast feedback, small shared RN UI primitives, and auth/upload/settings feedback cleanup.
- **Related PR**: feed discovery/rating UX work was pushed separately as PR #61 from `feature/feed-discovery-ux`. This branch is separate and does not include feed PR changes.
- **Current status**: implementation completed locally; ready to commit, push, and open PR after final status check.

## Completed In Current Session
1. Feed discovery/rating UX branch completed and opened as PR #61:
   - refresh reshuffles feed via `shuffle_seed`;
   - discover feed has follow CTA/status;
   - vertical feed media sizing and right-side rating picker were improved;
   - regression passed with `77 passed`.
2. New branch `feature/ui-foundation-refresh` created from latest `main`.
3. Added light/dark color tokens in `vibe-app/src/constants/config.ts`.
4. Updated `SettingsContext` to default to light theme and serve palettes from one place.
5. Added global `ToastProvider` and `useToast`.
6. Added shared RN UI primitives under `vibe-app/src/components/ui/`:
   - `Button`
   - `Card`
   - `SegmentedControl`
7. Replaced simple auth/upload `Alert.alert` feedback with toast messages.
8. Updated auth layout, index, tabs layout, settings screen, and touched upload styles to use active theme colors.

## Verification For Current Session
- `npx tsc --noEmit` in `vibe-app/` -> passed.
- `ruff check services/user-service/user_svc/ services/content-service/content_svc/ services/league-service/league_svc/ services/ai-service/ai_svc/ services/user-service/main.py services/content-service/main.py services/league-service/main.py services/ai-service/main.py --select E,F,W --ignore E501` -> passed.

## Next Steps
- Commit/push `feature/ui-foundation-refresh`.
- Open PR for UI foundation refresh.
- Manual Expo smoke:
  - open login/register and confirm light theme + toast behavior;
  - try upload without selecting video and confirm toast;
  - open settings and toggle dark/light to confirm colors switch.

## Notes For Current Session
- Lottie was not added in this branch. Expo/RN should use `lottie-react-native`; `airbnb/lottie-web` is web-focused and should be a later visual-polish branch.
- Many older screens still have legacy hardcoded purple rgba values. This branch adds the foundation and migrates touched surfaces only; full app-wide theme migration should be a follow-up branch.
- Shared components are intentionally small and React Native-native; they follow shadcn-style consistency without importing web shadcn.

## Dependabot Cleanup 2026-06-11
- Merged clean Dependabot PRs:
  - #44 `gitleaks/gitleaks-action@v2 -> v3`
  - #45 league-service `uvicorn[standard] 0.30.6 -> 0.48.0`
  - #46 content-service `starlette 1.0.1 -> 1.2.1`
  - #47 ai-service `numpy >=1.24.0 -> >=2.4.6`
- Applied remaining bumps manually on `fix/dependabot-remaining-bumps`:
  - ai-service `python-multipart 0.0.29 -> 0.0.30`
  - ai-service `boto3 1.34.11 -> 1.43.20`
  - content-service `uvicorn[standard] 0.30.6 -> 0.48.0`
  - content-service `python-multipart 0.0.29 -> 0.0.30`
  - league-service `starlette 1.0.1 -> 1.2.1`
  - league-service `httpx 0.27.2 -> 0.28.1`
  - user-service `starlette 1.0.1 -> 1.2.1`
  - user-service `bcrypt 4.2.0 -> 5.0.0`
  - user-service `python-multipart 0.0.29 -> 0.0.30`
- Local verification:
  - `ruff check services/user-service/user_svc/ services/content-service/content_svc/ services/league-service/league_svc/ services/ai-service/ai_svc/ services/user-service/main.py services/content-service/main.py services/league-service/main.py services/ai-service/main.py --select E,F,W --ignore E501` -> passed.
  - `docker compose up -d --build` -> passed; services healthy.
  - `pytest tests/test_gateway_routes.py tests/test_auth_flow.py tests/test_battle_flow.py tests/test_production.py tests/test_wardrobe_ranking.py -v --tb=short` -> `80 passed`.
  - `python -m pip_audit -r ...` for all four service requirements files -> no known vulnerabilities.
- Catch-up branch `fix/dependabot-catch-up-bumps`:
  - ai-service `python-multipart 0.0.30 -> 0.0.32`
  - ai-service `boto3 1.43.20 -> 1.43.27`
  - content-service `uvicorn[standard] 0.48.0 -> 0.49.0`
  - content-service `python-multipart 0.0.30 -> 0.0.32`
  - Verification: ruff passed, `python -m pip_audit -r` for ai/content requirements passed, `docker compose up -d --build` passed, and the same pytest regression suite returned `80 passed`.

## Completed In This Branch
1. Original vs processed image split:
   - Added `processed_s3_object_key` to user-service wardrobe items and SQLite lightweight migration.
   - User-facing `image_url` / `thumbnail_url` keep the original uploaded MinIO object.
   - AI processing writes segmented/model-ready images to a separate processed key.
   - Internal wardrobe endpoint now prefers processed media for AI model input and also returns `display_image_url`.
2. Item detail and rename:
   - Added `PATCH /users/wardrobe/items/{item_id}` for owner-only name/category edits.
   - Wardrobe card tap now opens an item detail modal instead of immediately opening recommendations.
   - Detail modal shows original image, name, category, AI status, embedding readiness, style tags, and colors.
   - User-edited names are not overwritten by later AI callbacks.
3. Seed-safe recommendations:
   - `/ai/wardrobe/recommend` accepts optional `target_style`.
   - Backend filters helper results so `item_id` recommendations always include the tapped item.
   - Style preset actions in the modal now preserve the tapped item by using `recommendOutfits(..., item_id, target_style)`.
4. Own-wardrobe vs catalog fill-slot:
   - Own-wardrobe candidates are filtered by target slot before calling the helper.
   - Bottom slot aliases include `pants`, `skirt`, and `shorts`.
   - `Dolaptan AI` returns wardrobe alternatives only; `Katalog AI` returns catalog alternatives only.
5. Composer UX:
   - Composer shows selected pieces summary.
   - Slot actions are explicit: `Seç`, `Dolaptan AI`, `Katalog AI`.
   - AI fill returns alternatives instead of auto-selecting the first result.
   - Catalog picks can be selected visually but score/save warns that catalog items must be added to wardrobe first.
   - Uyum Skoru displays a short OT/slot/style/confidence breakdown.

6. Wardrobe category metadata fix:
   - Removed the filename/name-hint idea; upload filenames are not used for category decisions.
   - Added host helper endpoint `POST /wardrobe/classify-category` backed by FashionCLIP zero-shot image/text similarity.
   - ai-service now calls that endpoint for photo-only uploads, trusts the classifier category when confident, then asks Gemma only for item naming/style/color metadata.
   - The original image is used for category/VLM metadata; segmented/processed media stays for embeddings and internal recommendation image input.
7. Manual-test UX fixes after Yusuf feedback:
   - Wardrobe cards now show a small per-card AI analysis row and progress bar while `ai_status === "pending"`.
   - Pending wardrobe polling now refreshes silently without flipping the whole page back to the large loading state every 3 seconds.
   - ai-service carries `display_image_url` through recommendation/fill-slot/saved-outfit responses so user-facing outfit cards can show the original uploaded photo while model inference still uses processed images.
   - Wardrobe recommendation modal and Create Outfit now prefer `display_image_url` / `thumbnail_url` over model `image_url`.
   - Create Outfit's Katalog AI error now surfaces backend detail instead of a generic failure.
   - Polyvore helper was restarted with `POLYVORE_DIR=C:\Users\Yusuf\Desktop\projects\WardrobeAware\data\polyvore_outfits` and `POLYVORE_OT_INDEX=C:\Users\Yusuf\Desktop\projects\WardrobeAware\data\polyvore_outfits\precomputed_ot`; without those env vars the repo-local default index is missing.
   - Gemma wardrobe naming prompt is now conservative: no invented fit/material/cut claims, no stock names like "fitted knit top" unless clearly visible, and simple visible-fact names are preferred.
8. Latest manual-test fixes on 2026-06-10:
   - Wardrobe polling now merges incoming items with stable object references instead of replacing the whole list every poll, reducing visible grid/image flicker while pending AI analysis runs.
   - Upload success refresh no longer triggers the full-page loading spinner; it refreshes silently.
   - Dominant color extraction no longer runs on the synthetic black/white display canvas. It uses the segmented/original garment pixels and filters the corner background color before quantizing colors.
   - Gemma prompt was tightened again so `suggested_name` avoids color unless it is obvious; color display should come from the deterministic dominant-color extractor instead.
   - `gemma4:12b` was pulled into Ollama and the host ML helper was restarted with `VLM_MODEL=gemma4:12b`.

## Verification
- Latest 2026-06-10 verification after polling/color/12B changes:
  - `npx tsc --noEmit` in `vibe-app/` -> passed.
  - `python -m compileall services/ai-service/ai_svc/routers/wardrobe.py scripts/ml_backend.py` -> passed.
  - `ruff check services/user-service/user_svc/ services/content-service/content_svc/ services/league-service/league_svc/ services/ai-service/ai_svc/ services/user-service/main.py services/content-service/main.py services/league-service/main.py services/ai-service/main.py scripts/ml_backend.py --select E,F,W --ignore E501` -> passed.
  - `docker compose up -d --build ai-service user-service gateway` -> passed; services healthy.
  - `pytest tests/test_gateway_routes.py tests/test_auth_flow.py tests/test_battle_flow.py tests/test_production.py -v --tb=short` -> `76 passed`.
  - `pytest tests/test_wardrobe_ranking.py -v --tb=short` -> `4 passed`.
  - `ollama list` now includes `gemma4:12b` and `gemma4:e4b`.
  - Host helper health on `http://localhost:8010/health` -> ok during verification; helper was stopped afterward on request.
  - Small VLM A/B smoke with `gemma4:12b` wrote `logs/wardrobe_vlm_ab/20260610-221226/report.html`. Note: the existing `tmp/wardrobe_smoke_feet.jpg` file is actually a glasses-like placeholder, so it is not a useful shoe-quality sample.
- `ruff check services/user-service/user_svc/ services/ai-service/ai_svc/ services/user-service/main.py services/ai-service/main.py tests/test_wardrobe_ranking.py --select E,F,W --ignore E501` -> passed.
- `python -m compileall services\user-service\user_svc\routers\wardrobe.py services\user-service\user_svc\models\wardrobe.py services\ai-service\ai_svc\routers\wardrobe.py services\ai-service\ai_svc\core\wardrobe_ranking.py` -> passed.
- `npx tsc --noEmit` in `vibe-app/` -> passed.
- `pytest tests/test_wardrobe_ranking.py -v --tb=short` -> `4 passed`.
- `docker compose up -d --build user-service ai-service gateway` -> passed; services healthy.
- Regression: `pytest tests/test_gateway_routes.py tests/test_auth_flow.py tests/test_battle_flow.py tests/test_production.py tests/test_wardrobe_ranking.py -v --tb=short` -> `80 passed`.
- FashionCLIP category endpoint smoke through `http://localhost:8010/wardrobe/classify-category`:
  - shoe -> `feet` score `0.2978`, margin `0.0700`
  - jacket -> `jacket` score `0.2939`, margin `0.0183`
  - top -> `top` score `0.2680`, margin `0.0145`
- Gateway labels/name-free wardrobe upload smoke:
  - shoe image -> completed as `feet | Sneakers or athletic shoes`
  - jacket image -> completed as `jacket | Black leather biker jacket`
  - top image -> completed as `top | Cropped knit sweater top`
- Gateway Polyvore smoke:
  - new user + uploaded top item completed
  - `GET /ai/wardrobe/fill-slot?slot=feet&seed=<item>&source=polyvore&top_k=3` -> 200 with three catalog shoe suggestions.
- VLM naming smoke after prompt tightening:
  - shoe + `feet` hint -> `White sneakers`
  - top + `top` hint -> `Black long sleeve top`
- Gateway smoke:
  - Register user -> 201.
  - Upload wardrobe image -> 201.
  - Rename item with `PATCH /users/wardrobe/items/{id}` -> 200.
  - Public list kept original `image_url`.
  - Callback with `processed_object_key` kept public original image, exposed `processed_image_url`, preserved user-edited name, and internal endpoint preferred processed image.

## Manual Test For Yusuf
1. Start backend and host helper if testing real AI:
   - `docker compose up -d`
   - helper is currently stopped; restart it on `localhost:8010` with `VLM_MODEL=gemma4:12b` before testing AI upload/category/name/tag behavior.
   - Manual helper command if restarting:
     `cd C:\Users\Yusuf\Desktop\vibe-app; $env:POLYVORE_DIR='C:\Users\Yusuf\Desktop\projects\WardrobeAware\data\polyvore_outfits'; $env:POLYVORE_OT_INDEX='C:\Users\Yusuf\Desktop\projects\WardrobeAware\data\polyvore_outfits\precomputed_ot'; $env:VLM_MODEL='gemma4:12b'; C:\Users\Yusuf\anaconda3\envs\fc_clean_env\python.exe scripts\ml_backend.py --host 0.0.0.0 --port 8010`
2. Start Expo from `vibe-app/`.
3. Upload a new real item and confirm the wardrobe card shows the original photo, not cutout/segmented output.
4. Tap an item, edit name/category, save, refresh, and verify it persists.
5. Use `Kombin öner` from item detail; every returned card should include that tapped item.
6. Open `Kombin Oluştur`:
   - manually select pieces,
   - run `Dolaptan AI`,
   - run `Katalog AI`,
   - choose alternatives,
   - run `Uyum Skoru`,
   - save only all-wardrobe combinations.

## Notes
- Yusuf manual test update on 2026-06-11: new wardrobe uploads with `gemma4:12b` looked good enough for metadata quality. Category was correct, suggested names were reasonable, and dominant colors were close. Main remaining tradeoff is latency: 12B improves quality but makes upload/analysis slower, so future work should consider hybrid `gemma4:e4b` vs `gemma4:12b` routing or shorter prompts.
- Existing old items whose original image was already overwritten cannot be restored automatically.
- Host ML helper remains external; containerizing it is a later infrastructure branch.
- Virtual try-on is intentionally not fixed here. Next branch should be `fix/wardrobe-tryon-media`.
- `tc-session.json` is local-only and ignored by git; update/export it if handing off to another LLM.
- Open Dependabot PRs #44-#56 are still present and mostly green/mergeable, but they are separate maintenance work.
- Latest scheduled `Security scan` failure on `main` is from gitleaks full-history detection in old `docs/botfather/zara_html_body.txt` commit `6ccf39d`, not from the wardrobe composer branch. Handle separately as a security/CI cleanup task.
- `gemma4:12b` is installed locally as of 2026-06-10. It may improve names/details, but category should still be treated as FashionCLIP-owned because VLM outputs remain heavily influenced by the label hint. 12B is slower than `gemma4:e4b`, so if upload latency becomes annoying, switch the helper back with `VLM_MODEL=gemma4:e4b`. The helper process listening on port `8010` was stopped after the last verification pass.
- Color bugs seen in the UI before this update were likely caused by the synthetic processed image background being counted as a garment color. New uploads should be tested; existing DB color values will not auto-recompute unless the item is reprocessed/reuploaded.
- 2026-06-10 VLM diagnosis update: `ollama show gemma4:e4b` reports `vision`, so the model is not text-only. Rechecked `ae437ef..1c5d940`: photo-only wardrobe upload already existed before the composer UX commit; that commit did **not** newly remove category/name inputs from upload. The meaningful backend change was original-vs-processed media separation: processed images are now stored under `*_processed` while user-facing cards keep the original image, and internal AI/recommendation endpoints prefer processed media. The actual annotation call still uses `processed_raw` with `req.submitted_label or "top"` and `req.name or "Unnamed Item"`, same as before. A local experiment that fed the segmenter's dominant label into the VLM was tested and removed because the segmenter can misclassify some shoe crops as `skirt`, which makes Gemma follow the wrong hint. Next debugging step should be an A/B harness over Yusuf's fixed test images comparing original image, processed image, and VLM output across `ae437ef`, `1c5d940`, and current runtime.
- Runtime shutdown note: after the last verification, requested background processes were stopped. Ports `8010`, `8081`, `19000`, `19001`, and `19002` had no listeners. `docker compose down` could not reach Docker because Docker Desktop/engine was already unavailable, so compose services should not be running locally unless Docker is started again.
- Added `scripts/debug_wardrobe_vlm_ab.py` for VLM A/B diagnosis. It takes fixed test image paths/URLs, calls the host helper for `original` vs `processed` images, tests multiple label hints, and writes `report.html`, `summary.json`, and `results.csv` under `logs/wardrobe_vlm_ab/<timestamp>/`. Smoke run on the existing contact sheet passed and produced `logs/wardrobe_vlm_ab/20260610-162817/report.html`; real diagnosis still needs Yusuf's individual shoe/jacket/top test images, not a contact sheet.
- Yusuf's real A/B run `logs/wardrobe_vlm_ab/20260610-163715/` confirms the issue: Gemma strongly follows the label hint. The same shoe image becomes `feet/sneakers` only when hinted `feet`, but becomes `top`, `skirt`, `jacket`, etc. when those hints are supplied. With `unknown`, both original and processed shoe still default to `top`. The processed shoe also keeps large pant-leg regions, so segment/crop is not a reliable category detector. Jacket is correct when hinted `jacket`, while default/unknown still tends to `top`. Top behaves as expected. Next fix should stop sending default `top` as a semantic hint for photo-only uploads and should add a more reliable category decision step before final VLM metadata.
- Final metadata fix: the filename-hint experiment was rejected and removed. Photo-only uploads now use FashionCLIP zero-shot category classification from image pixels only; ai-service sends the classifier category to Gemma as context and overrides Gemma's final category when the classifier is confident. Text-keyword correction remains only as a fallback for VLM-generated names/notes when the classifier is unavailable.
- Clarification for future agents: `bigohofone/outfit-transformer` is integrated for outfit compatibility, own-wardrobe combination ranking, complementary item retrieval, and Polyvore catalog fill-slot. It was not the old upload-time category classifier; before the FashionCLIP category endpoint, photo-only upload metadata still depended on `submitted_label or "top"` plus Gemma VLM annotation.
