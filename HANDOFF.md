# AI Handoff State

## Current State
- Active branch: `feature/wardrobe-style-ai`
- Current focus: wardrobe AI, VLM item annotation, style-based outfit recommendation, Polyvore catalog completion, and phone-testable wardrobe UX.
- Technical Change Tracker initialized: `tc-session.json` tracks the wardrobe AI work as `TC-20260530-001-wardrobe-ai-polyvore-baseline`.
- Backend stack is rebuilt and healthy through Docker Compose.
- Host ML helper is running on `http://127.0.0.1:8010`.
- Important local model: Ollama `gemma4:e4b` is installed and works for wardrobe image annotation.
- Important local dataset: `C:\Users\Yusuf\Desktop\projects\WardrobeAware\data\polyvore_outfits`.
- Smoke Polyvore index: `C:\Users\Yusuf\Desktop\projects\WardrobeAware\data\polyvore_outfits\precomputed_ot_smoke`.
- Root `outfit-transformer/` still does not exist in this repo; real checkpoints/runtime are not connected yet.
- Do not commit or push until Yusuf explicitly asks.

## Completed
- Added host ML helper endpoint `POST /wardrobe/annotate`.
- Wardrobe upload calls VLM annotation best-effort and stores `style_tags`.
- Upload now accepts missing `label`; when the app sends no label, backend uses VLM `suggested_label`.
- Wardrobe upload UI no longer asks category/name in the normal flow.
- Upload UI shows an AI loading state, then shows generated name/category/style tags.
- Wardrobe item cards show the first AI style tag.
- Added `GET /ai/wardrobe/suggest/style?target_style=...&top_k=...`.
- Added frontend `wardrobeApi.suggestForStyle(...)`.
- Style suggestions fall back to VLM `style_tags` + clothing slot templates when FashionSigLIP embeddings are missing.
- Outfit recommendation, wardrobe fill-slot, and outfit score endpoints have VLM-tag fallback behavior so the UI stays testable if OT/helper scoring fails.
- Create Outfit UI now distinguishes `Dolaptan AI` from `Katalog AI`.
- Polyvore catalog candidates are visibly marked as catalog suggestions.
- Added `X-Request-ID` headers to wardrobe helper HTTP calls.
- Built a small Polyvore smoke index with `--per-gender 50`.
- Seeded demo wardrobe account:
  - `wardrobe_ai_demo@example.com`
  - password `Test1234!`
  - gender `female`
  - 7 Polyvore items: top, pants, feet, bag, jacket, dress, jewelry.

## Verified
- `ruff check services/ai-service/ai_svc/routers/wardrobe.py --select E,F,W --ignore E501` passed.
- `python -m compileall -q services/ai-service/ai_svc/routers/wardrobe.py` passed.
- `npx tsc --noEmit --pretty false` passed.
- `docker compose up -d --build ai-service gateway` passed.
- Full service lint passed:
  `ruff check services/user-service/user_svc/ services/content-service/content_svc/ services/league-service/league_svc/ services/ai-service/ai_svc/ services/user-service/main.py services/content-service/main.py services/league-service/main.py services/ai-service/main.py --select E,F,W --ignore E501`.
- CI-equivalent local tests passed:
  `pytest tests/test_gateway_routes.py tests/test_auth_flow.py tests/test_battle_flow.py tests/test_production.py -v --tb=short`
  Result: `76 passed`.
- Gateway smoke with demo account passed:
  - style endpoint returned 5 `clean_minimalist` suggestions via `vlm_tag_fallback`, first score `0.89`;
  - `/ai/wardrobe/recommend?top_k=3` returned helper-scored outfit recommendations;
  - `/ai/wardrobe/score` returned an OT score for top+pants+feet;
  - wardrobe fill-slot returned a feet candidate;
  - Polyvore fill-slot returned 3 shoe candidates.
- `git diff --check` passed with CRLF warnings only.

## Next Steps
1. Manual phone test with `wardrobe_ai_demo@example.com / Test1234!`:
   - open Wardrobe and confirm seeded Polyvore items appear;
   - tap the sparkle/combine action and try Clean/Street/Classy style buttons;
   - open Create Outfit, pick one seeded item, test `Dolaptan AI`, `Katalog AI`, and `Uyum Skoru`.
2. Manual phone test with a real uploaded item:
   - upload a clothing photo;
   - confirm there is no category/name prompt;
   - confirm loading waits for AI;
   - confirm final AI name/category/style tags are shown.
3. Test a realistic wardrobe set:
   - upload 4-6 items: top, pants/shorts/skirt, feet, optional jacket/bag;
   - try own-wardrobe recommendation, wardrobe fill-slot, Polyvore fill-slot, and style presets.
4. If smoke flow feels correct, connect the real Outfit Transformer runtime/checkpoints and rebuild a real Polyvore index without the lightweight backend.
5. Training/fine-tuning should wait until baseline failure cases are collected from manual testing.

## Notes
- The current Polyvore smoke index uses `backend=lightweight` and `embedding_dim=14`; it validates API/product flow, not final recommendation quality.
- Demo account reseeding clears only that account's wardrobe.
- Branch scope remains wardrobe AI only. Do not mix battle/auth/feed/social fixes into this PR.
- New helper/inter-service HTTP calls must keep `X-Request-ID`.
- For future AI sessions, read `READ_THIS_FIRST.md`, `AGENTS.md`, `HANDOFF.md`, and `tc-session.json` before continuing.
