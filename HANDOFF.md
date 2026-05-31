# HANDOFF.md

## Current State
- **Branch**: `feature/wardrobe-ranking-v2`
- **Base**: rebasing onto current `origin/main`, which already includes eval PR #42 (`feat(ai-svc): add wardrobe compatibility eval tool`).
- **Focus**: Runtime wardrobe ranking v2 for `Uyum Skoru`, `Kombin AI`, `Dolaptan AI`, and `Katalog AI`.
- **Scope**: AI wardrobe ranking only. No battle/auth/feed/social behavior changed in this PR.

## Completed
1. Eval tool is already on `main` via PR #42:
   - `scripts/eval_wardrobe_compat.py`
   - Polyvore compatibility and fill-in-the-blank metrics.
2. Ranking v2 branch adds:
   - `services/ai-service/ai_svc/core/wardrobe_ranking.py`
   - `tests/test_wardrobe_ranking.py`
3. Runtime wardrobe endpoints now include ranking v2 breakdown:
   - `/ai/wardrobe/score`
   - `/ai/wardrobe/recommend`
   - `/ai/wardrobe/fill-slot`
   - `/ai/wardrobe/recommend/polyvore`
4. Existing clients can still read `score`; new debug fields are additive:
   - `ot_score`
   - `slot_score`
   - `style_score`
   - `gender_score`
   - `color_score`
   - `confidence`
   - `ranking_version`

## Ranking v2 Behavior
- Final `score` combines:
  - `55%` Outfit Transformer score.
  - `20%` slot completeness.
  - `15%` VLM style tag fit.
  - `5%` gender consistency.
  - `5%` color harmony.
- `ot_score` preserves the raw model score for debugging.
- `Kombin AI` and catalog completion return at most 3 ranked alternatives.
- Catalog suggestions keep the existing gender-filtered flow; ranking v2 adds breakdown and confidence.

## Verification
- `python -m compileall services\ai-service\ai_svc\routers\wardrobe.py services\ai-service\ai_svc\core\wardrobe_ranking.py tests\test_wardrobe_ranking.py` -> passed.
- `ruff check services\ai-service\ai_svc\routers\wardrobe.py services\ai-service\ai_svc\core\wardrobe_ranking.py tests\test_wardrobe_ranking.py --select E,F,W --ignore E501` -> passed.
- `pytest tests\test_wardrobe_ranking.py -v --tb=short` -> `3 passed`.
- Full service ruff command -> passed.
- `git diff --check` -> passed, only CRLF warnings.
- `docker compose up -d --build ai-service gateway` -> passed; services healthy.
- `pytest tests/test_gateway_routes.py tests/test_auth_flow.py tests/test_battle_flow.py tests/test_production.py tests/test_wardrobe_ranking.py -v --tb=short` -> `79 passed`.
- Gateway fallback smoke with synthetic top/pants/feet:
  - `/users/wardrobe/items` upload -> 201 for all 3 items.
  - async callbacks completed all 3 items.
  - `/ai/wardrobe/score` -> 200 with ranking v2 breakdown.
  - `/ai/wardrobe/recommend` -> 200 with ranking v2 breakdown.
  - `/ai/wardrobe/fill-slot?source=wardrobe` -> 200 with ranking v2 breakdown.
  - Host ML helper was not running, so smoke verified `vlm_tag_fallback` path rather than real OT path.
- Real host ML helper smoke:
  - Started `scripts/ml_backend.py` from `fc_clean_env` on `localhost:8010`.
  - Helper `/health` -> 200.
  - Direct helper `/wardrobe/ot/score` -> 200, score `0.9900`.
  - Direct helper `/wardrobe/ot/recommend` -> 200.
  - Direct helper `/wardrobe/ot/complete` -> 200.
  - Gateway `/ai/wardrobe/score` -> 200 with `backend=ranking_v2`, `ot_score=0.996`, `confidence=high`.
  - Gateway `/ai/wardrobe/recommend` -> 200 with suggestion `backend=outfit_transformer`.
  - Gateway `/ai/wardrobe/fill-slot?source=wardrobe` -> 200 with `backend=ranking_v2`.
  - Gateway `/ai/wardrobe/fill-slot?source=polyvore` -> 200, returned 3 catalog shoe alternatives.
  - Gateway `/ai/wardrobe/recommend/polyvore` -> 200, returned 3 catalog shoe alternatives.
  - First async upload pass took longer than 20s because embedding/VLM models were warming up; after callbacks completed, endpoints worked normally.
- GitHub Actions on PR #43 were green before `main` advanced with PR #42. Rebase is being used to clear the PR conflict.

## Manual UX Issues Reported By Yusuf
1. Wardrobe cards show segmented/cutout images; user should see the original uploaded image or a cleaner display fallback.
2. Tapping an item and asking for outfit suggestions sometimes returns cards where some selected/required products do not visually appear.
3. AI-generated item metadata should be visible from the item detail UI, not only hidden in backend fields.
4. Users should be able to set/rename their own item names.
5. `Dolaptan AI` can say item not found or no suitable piece, while `Katalog AI` may still show wardrobe-related results; behavior needs a clearer source contract.
6. `Kombin Olustur` needs a stronger product flow: user should select pieces manually, ask AI to fill missing slots, see compatibility score, then save.
7. Virtual try-on currently errors with "product not found in wardrobe"; defer after the recommendation/wardrobe UX pass.

## Next Steps
1. Finish rebase of PR #43 onto current `origin/main`, rerun lint/tests, push with lease, and let CI turn green again.
2. If CI is green, merge PR #43.
3. Open a new branch for wardrobe UX/product fixes instead of adding them to #43:
   - Suggested branch: `feature/wardrobe-composer-ux`
4. Prioritize the next branch in this order:
   - Original image display and item detail/editing.
   - Fix source contract for `Dolaptan AI` vs `Katalog AI`.
   - Redesign `Kombin Olustur` as manual selection + AI fill + score + save.
   - Defer virtual try-on until wardrobe item identity/media handling is stable.

## Notes
- This branch does not train or fine-tune any model.
- Raw model quality looked good in eval; ranking v2 improves product ranking and interpretability.
- Smoke test account:
  - `ranking_smoke_p9tc7v@example.com`
  - `Test1234!`
- Real OT smoke account:
  - `ot_smoke_w3yy44@example.com`
  - `Test1234!`
- Host ML helper log:
  - `logs/ml_backend_ranking_v2.log`
- `tc-session.json` is local-only and ignored by git; update it when continuing long wardrobe-AI work across LLMs.
