# HANDOFF.md

## Current State
- **Branch**: `feature/wardrobe-composer-ux`
- **Base**: current `main` after PR #43 was squash-merged.
- **Focus**: Wardrobe product/UX fixes around item display, item detail/editing, own-wardrobe AI completion, outfit composer flow, and later virtual try-on repair.
- **Scope**: Wardrobe frontend + user-service wardrobe metadata + ai-service wardrobe source behavior. No battle/auth/feed/social changes should be mixed into this branch.

## Completed Before This Branch
1. PR #42 merged:
   - `scripts/eval_wardrobe_compat.py`
   - Polyvore compatibility and fill-in-the-blank evaluation tooling.
2. PR #43 merged:
   - Ranking v2 breakdown for `/ai/wardrobe/score`, `/ai/wardrobe/recommend`, `/ai/wardrobe/fill-slot`, and `/ai/wardrobe/recommend/polyvore`.
   - New debug fields: `ot_score`, `slot_score`, `style_score`, `gender_score`, `color_score`, `confidence`, `ranking_version`.
   - Local regression: `79 passed`.
   - GitHub Actions: lint, security, gitleaks, and docker-compose integration all passed.

## Yusuf's Manual Findings
1. Wardrobe cards show the segmented/processed image. This looks bad for users; the user-facing wardrobe should show the original upload or a cleaner display image.
2. Tapping an item and requesting outfits sometimes shows suggestions where the tapped product is missing from some cards.
3. AI metadata such as category, style tags, colors, and confidence should be visible from item detail UI.
4. Users should be able to give or edit their own item names.
5. `Dolaptan AI` can say "no suitable piece" while catalog flows still show options. Own-wardrobe and catalog source behavior needs clearer, consistent contracts.
6. `Kombin Olustur` should allow manual slot selection, AI fill for missing slots, compatibility score, and save. The current flow is technically present but not clear or reliable enough.
7. Virtual try-on currently errors with wardrobe item not found. Defer until wardrobe media identity is stable.

## Code Observations
- `services/ai-service/ai_svc/routers/wardrobe.py` overwrites the uploaded MinIO object with the processed/segmented image during async processing. That is why the mobile wardrobe card can show the cutout instead of the original.
- `vibe-app/app/(tabs)/wardrobe.tsx` uses `thumbnail_url` for wardrobe cards and try-on selector, so any backend thumbnail/image overwrite is immediately user-visible.
- The item tap flow opens `OutfitModal`; there is no dedicated item detail/edit modal.
- `OutfitModal` style chips call `suggestForStyle`, which does not preserve the tapped `completeItemId`. This explains why the seed item can disappear after choosing a style preset.
- `create-outfit.tsx` has manual selection, but it is hidden behind tapping the slot box. The primary visible controls are `Dolaptan AI` and `Katalog AI`, so the UX feels AI-only.
- `fill-slot` sends all non-seed candidates to the helper, then filters by slot afterward. With low `top_k`, valid own-wardrobe candidates can be filtered out after the helper returns unrelated slots.
- `try-on` in `ai-service` still queries the old local `WardrobeItem` table and local `/app/data/wardrobe_uploads` path. Wardrobe items now live in `user-service` and media lives in MinIO/user media routes.

## Proposed Implementation Order
1. **Display image separation**
   - Preserve original upload for user-facing `image_url`/`thumbnail_url`.
   - Store processed image separately for AI embedding/model input, for example `processed_object_key` or `ai_image_url`.
   - For existing items, keep graceful fallback to the current image.
2. **Item detail and rename**
   - Add item detail modal/screen in wardrobe.
   - Show original image, AI category, style tags, colors, AI status, and embedding readiness.
   - Add user-editable display name.
   - Add `PATCH /users/wardrobe/items/{item_id}` for name and possibly label correction.
3. **Tapped item recommendation consistency**
   - Ensure all "this item" outfit recommendations include the tapped item.
   - Style preset recommendations should either pass the fixed item to the backend or be disabled from seed-specific context.
   - Backend should enforce `item_id` after helper response, not only trust the helper.
4. **Own-wardrobe fill-slot contract**
   - Filter own-wardrobe candidates by target slot before calling the helper.
   - Request several candidates and return up to 3 alternatives.
   - Expand slot aliases for bottom slots (`pants`, `skirt`, `shorts`) so user intent matches app taxonomy.
   - Improve empty/error messages: distinguish "not enough completed items", "no item in this category", and "model unavailable".
5. **Composer UX**
   - Make manual slot selection explicit.
   - Show selected pieces at the top.
   - Offer per-slot actions: choose from wardrobe, AI fill from wardrobe, AI fill from catalog.
   - Show score breakdown after scoring, then save.
6. **Virtual try-on repair**
   - Replace ai-service local DB lookup with user-service wardrobe lookup.
   - Read garment bytes through the same media helper path used by Outfit Transformer payloads.
   - Only fix after item media/original-vs-processed handling is stable.

## Test Plan For This Branch
- Backend:
  - `ruff check ... --select E,F,W --ignore E501`
  - `pytest tests/test_gateway_routes.py tests/test_auth_flow.py tests/test_battle_flow.py tests/test_production.py tests/test_wardrobe_ranking.py -v --tb=short`
  - Add focused tests for wardrobe item update and fill-slot candidate filtering.
- Mobile/manual:
  - Upload 5-8 real wardrobe items.
  - Confirm cards show original image, not cutout.
  - Open item detail, rename item, verify name persists after refresh.
  - Tap an item, request recommendations, confirm the tapped item appears in every "this item" card.
  - In `Kombin Olustur`, manually select pieces, run `Dolaptan AI`, run `Katalog AI`, get score, save.
  - Defer virtual try-on manual pass until step 6.

## Notes
- Do not add ML runtime containerization to this branch; keep that as a later infrastructure branch.
- Do not change ranking v2 weights unless manual UX tests show a scoring-specific problem.
- Host ML helper remains external for now: `scripts/ml_backend.py` on `localhost:8010`.
- `tc-session.json` is local-only and ignored by git; update/export it if handing this branch to another LLM.
