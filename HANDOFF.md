# HANDOFF.md

## Current State
- **Branch**: `feature/wardrobe-composer-ux`
- **Base**: current `main` after PR #43.
- **Focus**: Wardrobe UX/product fixes are implemented locally: original image display, item detail/rename, seed-safe recommendations, own-vs-catalog fill-slot behavior, and clearer outfit composer.
- **Scope**: Wardrobe frontend, user-service wardrobe metadata, and ai-service wardrobe source behavior only. Virtual try-on is still deferred.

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

## Verification
- `ruff check services/user-service/user_svc/ services/ai-service/ai_svc/ services/user-service/main.py services/ai-service/main.py tests/test_wardrobe_ranking.py --select E,F,W --ignore E501` -> passed.
- `python -m compileall services\user-service\user_svc\routers\wardrobe.py services\user-service\user_svc\models\wardrobe.py services\ai-service\ai_svc\routers\wardrobe.py services\ai-service\ai_svc\core\wardrobe_ranking.py` -> passed.
- `npx tsc --noEmit` in `vibe-app/` -> passed.
- `pytest tests/test_wardrobe_ranking.py -v --tb=short` -> `4 passed`.
- `docker compose up -d --build user-service ai-service gateway` -> passed; services healthy.
- Regression: `pytest tests/test_gateway_routes.py tests/test_auth_flow.py tests/test_battle_flow.py tests/test_production.py tests/test_wardrobe_ranking.py -v --tb=short` -> `80 passed`.
- Gateway smoke:
  - Register user -> 201.
  - Upload wardrobe image -> 201.
  - Rename item with `PATCH /users/wardrobe/items/{id}` -> 200.
  - Public list kept original `image_url`.
  - Callback with `processed_object_key` kept public original image, exposed `processed_image_url`, preserved user-edited name, and internal endpoint preferred processed image.

## Manual Test For Yusuf
1. Start backend and host helper if testing real AI:
   - `docker compose up -d`
   - `scripts/ml_backend.py` on `localhost:8010`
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
- Existing old items whose original image was already overwritten cannot be restored automatically.
- Host ML helper remains external; containerizing it is a later infrastructure branch.
- Virtual try-on is intentionally not fixed here. Next branch should be `fix/wardrobe-tryon-media`.
- `tc-session.json` is local-only and ignored by git; update/export it if handing off to another LLM.
