# HANDOFF.md

## Current State
- **Branch**: `feature/wardrobe-style-ai`
- **Focus**: Wardrobe AI async MinIO + webhook upload flow is working end-to-end and pushed. Next focus is outfit compatibility quality/evaluation.
- **Latest pushed commit**: `2baadd1 feat(wardrobe): add async MinIO AI processing flow`
- **Runtime**:
  - Docker services are healthy through compose: gateway, user-service, content-service, league-service, ai-service, MinIO.
  - Host ML helper is running on `http://localhost:8010` via `fc_clean_env`.
  - ML helper env used:
    - `VLM_MODEL=gemma4:e4b`
    - `POLYVORE_DIR=C:\Users\Yusuf\Desktop\projects\WardrobeAware\data\polyvore_outfits`
    - `POLYVORE_OT_INDEX=C:\Users\Yusuf\Desktop\projects\WardrobeAware\data\polyvore_outfits\precomputed_ot_smoke`

## Completed (This Session)
1. **TC resume**: Continued from `TC-SESSION-20260530-WARDROBE-AI` and verified Antigravity's async MinIO/webhook architecture.
2. **Frontend API repair**: Fixed corrupted duplicated `vibe-app/src/services/api.ts`; wardrobe CRUD now calls `user-service` (`/users/wardrobe/items`) while recommendation endpoints remain on `ai-service`.
3. **Webhook path fix**: Changed user-service background call from the wrong AI path to `POST /ai/wardrobe/internal/process`.
4. **Inter-service hygiene**: Added `X-Request-ID` to new user-service -> ai-service and ai-service -> user-service calls.
5. **Mobile media fix**: Added `GET /users/wardrobe/media/{object_key}` so phone clients receive gateway-accessible image URLs instead of Docker-only `http://minio:9000/...`.
6. **Async UI refresh**: Wardrobe screen now polls while any item has `ai_status=pending`.
7. **Recommendation migration repair**: AI recommendation endpoints now fetch wardrobe items from user-service instead of the old ai-service wardrobe table where needed.
8. **VLM callback fix**: Internal processing now reads helper fields `suggested_label`, `suggested_name`, and `style_tags`.
9. **MinIO persistence fix**: Bucket init no longer deletes the bucket on every compose up.
10. **Smoke verified**:
    - Uploaded test item through gateway -> stored pending in user-service -> AI processed via webhook -> item became completed.
    - VLM returned `Solid Crewneck T-Shirt`, label `top`, tags `clean_minimalist`, `athleisure`.
    - Added pants and feet smoke items; `/ai/wardrobe/recommend` and `/ai/wardrobe/suggest/style` returned recommendations.
    - Media route returned `HTTP 200 image/jpeg` through gateway.

## Verification
- `ruff check services/user-service/user_svc/ services/content-service/content_svc/ services/league-service/league_svc/ services/ai-service/ai_svc/ services/user-service/main.py services/content-service/main.py services/league-service/main.py services/ai-service/main.py --select E,F,W --ignore E501` -> passed.
- `cd vibe-app && npx tsc --noEmit --pretty false` -> passed.
- `python -m compileall -q` on touched wardrobe Python files -> passed.
- `docker compose up -d --build` -> services healthy after fix.
- `pytest tests/test_gateway_routes.py tests/test_auth_flow.py tests/test_battle_flow.py tests/test_production.py -v --tb=short` -> `76 passed`.
- `git diff --check` -> passed; only CRLF warnings.

## Next Steps
1. Open/continue PR from `feature/wardrobe-style-ai` and wait for GitHub Actions.
2. Start the next focused phase: evaluate and improve outfit compatibility quality.
   - Build a small labeled test set from Polyvore/real wardrobe items.
   - Compare good vs bad outfit scores.
   - Measure whether `Uyum Skoru`, `Kombin AI`, and `Katalog AI` rank sensible combinations above mismatched ones.
3. Rebuild Polyvore index using real OT embeddings instead of `precomputed_ot_smoke`.
4. Improve async upload UX copy so the modal says "AI analysis started" rather than implying metadata should return instantly.
5. Patch try-on wardrobe garment lookup later: it still reads old ai-service wardrobe DB/local upload path when `garment_id` is used.

## Notes
- Test account created by this session:
  - `wardrobe_async_010906@example.com`
  - password: `Test1234!`
  - contains smoke top/pants/feet items.
- The items in that account are synthetic smoke-test images drawn by code, not real fashion-quality samples. They only prove storage, callbacks, VLM metadata, media serving, and endpoint wiring.
- GitHub CLI (`gh`) was not available locally, so PR creation was not done from terminal.
- `logs/ml_backend.log` is local runtime output and should not be committed.
- `tc-session.json` is local-only and ignored by git; update it for LLM handoff continuity.
