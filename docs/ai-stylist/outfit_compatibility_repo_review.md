# Outfit Compatibility Repo Review

> README snapshots saved under `docs/ai-stylist/repo_readmes/`.

## Repos Reviewed

### CRIPAC-DIG/NGNN

Paper/code: "Dressing as a Whole: Outfit Compatibility Learning Based on Node-wise Graph Neural Networks."

What it does:
- Treats an outfit as a graph of items.
- Learns outfit compatibility on Polyvore-style item sets.
- Uses Node-wise Graph Neural Network.

Fit for us:
- Good conceptual fit for **Wardrobe item compatibility**.
- Old stack: Python 2.7 and TensorFlow 1.5.
- Not ideal to directly integrate.

### essalim/outfit-transformer

Implementation of OutfitTransformer.

What it does:
- Compatibility prediction: how well outfit items go together.
- Complementary item retrieval: fill missing item type in a partial outfit.

Fit for us:
- Strong candidate for wardrobe/recommender side.
- It expects item-level outfit data, not raw full-body user photos.
- Better as reference architecture than direct drop-in.

### YiyanXu/DiFashion

SIGIR 2024 diffusion model for generative outfit recommendation.

What it does:
- Uses diffusion for outfit generation/recommendation.
- Works on iFashion and Polyvore-U.
- Includes category prompt, mutual condition, user history condition.

Fit for us:
- More useful later for wardrobe generation/retrieval.
- Heavy and more complex than needed for first scorer.
- Not the first choice for simple compatibility score.

### open-mmlab/mmfashion

OpenMMLab fashion analysis toolbox.

What it does:
- Attribute prediction.
- Recognition/retrieval.
- Landmark detection.
- Fashion parsing/segmentation.
- Compatibility/recommendation.
- Virtual try-on.

Fit for us:
- Very relevant for segmentation/parsing ideas.
- Older OpenMMLab stack, likely integration friction.
- Good source for segmentation/model-zoo references.

### WangXin93/fashion_compatibility_mcn

Multi-Layered Comparison Network for outfit compatibility prediction and diagnosis.

What it does:
- Predicts outfit compatibility.
- Diagnoses problematic items.
- Uses Polyvore-T.
- Reports strong compatibility/FITB numbers in README.

Fit for us:
- Strong match for **Wardrobe compatibility**.
- Diagnosis idea is valuable: "which item breaks the outfit?"
- Old PyTorch stack, direct integration may require porting.

### stevejpapad/Visual-InCompatibility-Transformer

VICTOR: Visual Incompatibility Detection with Transformers and fashion-specific contrastive pre-training.

What it does:
- Predicts overall compatibility as regression.
- Detects mismatching items.
- Builds Polyvore-MISFITs with partially mismatching outfits.
- Uses fashion-specific contrastive pretraining.

Fit for us:
- Best conceptual match for "score outfit and find bad item."
- More useful for wardrobe / item-set compatibility than raw full-photo vibe check.
- The mismatch detection task is very relevant for future explanations.

## Recommendation

For Vibe App:

1. **Vibe Check**
   - Use our style-aware full-image model.
   - VLM can judge/explain.
   - Segmentation/item-set score can be added later.

2. **Wardrobe**
   - Use item-level compatibility architecture.
   - Best candidates to adapt:
     - VICTOR for mismatch detection/regression.
     - MCN for compatibility diagnosis.
     - OutfitTransformer for CP + complementary item retrieval.

3. **Segmentation**
   - Use mmfashion as reference.
   - Current practical path: OWLv2 boxes/crops, later SAM/SAM2 masks.

## Sources

- NGNN README: `docs/ai-stylist/repo_readmes/NGNN.md`
- OutfitTransformer README: `docs/ai-stylist/repo_readmes/outfit-transformer.md`
- DiFashion README: `docs/ai-stylist/repo_readmes/DiFashion.md`
- MMFashion README: `docs/ai-stylist/repo_readmes/mmfashion.md`
- MCN README: `docs/ai-stylist/repo_readmes/fashion_compatibility_mcn.md`
- VICTOR README: `docs/ai-stylist/repo_readmes/Visual-InCompatibility-Transformer.md`

