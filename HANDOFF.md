# HANDOFF.md

## Current State
- **Branch**: `feature/wardrobe-compat-eval`
- **Base**: updated `main` after PR #41 squash merge (`cecda2b feat: async wardrobe AI processing with MinIO`).
- **Focus**: Wardrobe compatibility quality evaluation. No user-facing endpoint, frontend, battle, auth, feed, or social behavior was changed.
- **Runtime**:
  - Docker services are healthy through compose: gateway, user-service, content-service, league-service, ai-service, MinIO.
  - Real Outfit Transformer runs from `C:\Users\Yusuf\anaconda3\envs\fc_clean_env\python.exe`.
  - `OUTFIT_TRANSFORMER_DIR=C:\Users\Yusuf\Desktop\vibe-app\outfit-transformer`.
  - Polyvore data path: `C:\Users\Yusuf\Desktop\projects\WardrobeAware\data\polyvore_outfits`.
  - Real Polyvore index exists at `precomputed_ot` with backend `outfit_transformer`, embedding dim `128`.

## Completed (This Session)
1. Created `feature/wardrobe-compat-eval` from fresh `main`.
2. Added `scripts/eval_wardrobe_compat.py`, a local evaluation tool for:
   - Polyvore real outfit vs same-slot/gender mismatched outfit compatibility.
   - Polyvore fill-in-the-blank complementary retrieval ranking.
   - CSV/JSON/HTML artifacts under ignored `logs/wardrobe_eval/`.
3. Verified the script in lightweight smoke mode for parser/report generation only.
4. Ran real Outfit Transformer baseline evaluations with `fc_clean_env`.
5. Left existing wardrobe API/frontend behavior untouched.

## Evaluation Results
- `disjoint/valid`, compatibility, `limit=300`:
  - positive mean: `0.90532`
  - negative mean: `0.086284`
  - mean margin: `0.819035`
  - pairwise accuracy: `0.976667`
  - artifacts: `logs/wardrobe_eval/20260531-015255_compatibility_disjoint_valid_outfit_transformer/`
- `nondisjoint/valid`, compatibility, `limit=300`:
  - positive mean: `0.80477`
  - negative mean: `0.117443`
  - mean margin: `0.687327`
  - pairwise accuracy: `0.916667`
  - artifacts: `logs/wardrobe_eval/20260531-015529_compatibility_nondisjoint_valid_outfit_transformer/`
- `disjoint/valid`, fill-in-the-blank, `limit=300`:
  - top-1 accuracy: `0.626667`
  - top-2 accuracy: `0.836667`
  - MRR: `0.781944`
  - gender leak rate: `0.0`
  - artifacts: `logs/wardrobe_eval/20260531-015810_fill_blank_disjoint_valid_outfit_transformer/`

## Verification
- `python -m compileall scripts\eval_wardrobe_compat.py` -> passed.
- `ruff check services/user-service/user_svc/ services/content-service/content_svc/ services/league-service/league_svc/ services/ai-service/ai_svc/ services/user-service/main.py services/content-service/main.py services/league-service/main.py services/ai-service/main.py scripts/eval_wardrobe_compat.py --select E,F,W --ignore E501` -> passed.
- Lightweight smoke:
  - `python scripts\eval_wardrobe_compat.py --polyvore-dir C:\Users\Yusuf\Desktop\projects\WardrobeAware\data\polyvore_outfits --split disjoint --subset valid --limit 5 --backend lightweight --allow-lightweight-smoke --html-samples 2` -> passed.
  - `python scripts\eval_wardrobe_compat.py --polyvore-dir C:\Users\Yusuf\Desktop\projects\WardrobeAware\data\polyvore_outfits --fill-blank --split disjoint --subset valid --limit 5 --backend lightweight --allow-lightweight-smoke --html-samples 2` -> passed.
- Real OT baseline:
  - `C:\Users\Yusuf\anaconda3\envs\fc_clean_env\python.exe scripts\eval_wardrobe_compat.py --polyvore-dir C:\Users\Yusuf\Desktop\projects\WardrobeAware\data\polyvore_outfits --split disjoint --subset valid --limit 300 --backend outfit_transformer --html-samples 20` -> passed.
  - `C:\Users\Yusuf\anaconda3\envs\fc_clean_env\python.exe scripts\eval_wardrobe_compat.py --polyvore-dir C:\Users\Yusuf\Desktop\projects\WardrobeAware\data\polyvore_outfits --split nondisjoint --subset valid --limit 300 --backend outfit_transformer --html-samples 20` -> passed.
  - `C:\Users\Yusuf\anaconda3\envs\fc_clean_env\python.exe scripts\eval_wardrobe_compat.py --polyvore-dir C:\Users\Yusuf\Desktop\projects\WardrobeAware\data\polyvore_outfits --fill-blank --split disjoint --subset valid --limit 300 --backend outfit_transformer --html-samples 20` -> passed.
- Regression:
  - `pytest tests/test_gateway_routes.py tests/test_auth_flow.py tests/test_battle_flow.py tests/test_production.py -v --tb=short` -> `76 passed`.

## Next Steps
1. Yusuf should open the three `failures.html` files and visually inspect hard failures/high scores:
   - `logs/wardrobe_eval/20260531-015255_compatibility_disjoint_valid_outfit_transformer/failures.html`
   - `logs/wardrobe_eval/20260531-015529_compatibility_nondisjoint_valid_outfit_transformer/failures.html`
   - `logs/wardrobe_eval/20260531-015810_fill_blank_disjoint_valid_outfit_transformer/failures.html`
2. If the report format is useful, commit and push this branch, then open a small PR for the eval tool.
3. Next branch should improve runtime recommendation ranking in the app by combining:
   - OT compatibility score
   - slot completeness
   - gender filter
   - VLM style tag fit
   - color harmony as a weak signal
4. If fill-in-the-blank top-1 is not enough for product UX, prefer showing top-2/top-3 alternatives rather than pretending the first answer is always certain.

## Notes
- Base Python does not have the real Outfit Transformer dependencies; real quality eval must use `fc_clean_env`.
- Lightweight mode is only a smoke test. Its numbers should not be used as fashion-quality evidence.
- `logs/wardrobe_eval/` is ignored by git, so generated HTML/CSV/JSON artifacts are local only.
- `tc-session.json` is local-only and ignored by git; it was updated for LLM handoff continuity.
