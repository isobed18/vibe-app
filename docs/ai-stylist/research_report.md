# Vibe AI - Research Report

> Updated: 2026-05-26

## Executive Decision

Use **Marqo FashionCLIP** as the first embedding backbone, with **Marqo FashionSigLIP** as the main challenger.

Both are fashion-domain embedding models. Marqo's model card says FashionCLIP was trained with Generalised Contrastive Learning using not only descriptions, but also categories, style, colors, materials, keywords, and fine details. That is very close to Vibe's need: learn style/vibe compatibility from visual and semantic cues.

## Backbone Candidates

| Model | Role | Recommendation |
|---|---|---|
| `Marqo/marqo-fashionCLIP` | Default v1 embedding backbone | Use first. Strong fashion-specific retrieval/classification baseline, Apache-2.0, OpenCLIP/Transformers support. |
| `Marqo/marqo-fashionSigLIP` | Challenger backbone | Test after v1. Marqo reports stronger search/recommendation performance than FashionCLIP, especially text-to-image. |
| `google/siglip2-*` | General strong VLM encoder | Good fallback/challenger if fashion-specific models plateau. Better semantic encoder than older CLIP families. |
| OpenCLIP DFN models | General embedding fallback | Strong general CLIP alternative, not fashion-specific. Useful if Marqo custom code complicates training. |
| EVA-CLIP | Larger general backbone | Later only. Better capacity, more compute and integration cost. |
| DINOv2 | Image-only visual baseline | Useful for visual clustering, not enough for semantic vibe matching by itself. |

## Dataset Candidates

| Dataset | Use |
|---|---|
| Human-reviewed Vibe dataset | Primary source of truth. Must be built. |
| FashionIQ | Strong semantic supervision through fashion modification captions. |
| Fashion200K | Image-text retrieval pretraining/evaluation support. |
| FashionGen | Product descriptions and image-text alignment. |
| GLAMI-1M | Large-scale fashion image-text data if license/access fits. |
| Fashionpedia | Segmentation/category/attribute support, not vibe labels. |
| iMaterialist | Attribute/category support. |
| DeepFashion / DeepFashion Multimodal | Category/attribute grounding, not style labels. |
| Polyvore Outfits | Compatibility baseline/regression only. |

## Scraping Finding

No-key generic image search is not reliable enough for training. A local Bing probe for `old_money` produced mostly non-fashion images: historical scene, landscape, crypto graphic, map, and building photos. This confirms the architecture decision:

- use paid/structured providers for broad web image search when available,
- use local/no-key scraping only as a probe,
- require VLM + human review before training export,
- prefer curated fashion/editorial/lookbook sources when building high-quality data.

## VLM Recommendation

If descriptions are required, a VLM is mandatory. Humans should not write descriptions manually.

| Model | Role |
|---|---|
| `qwen2.5vl:7b` | Default local VLM for descriptions/prelabels through Ollama. |
| `qwen2.5vl:3b` | Cheap high-throughput junk filter and short descriptions. |
| `gemma3:12b` or `gemma3:27b` | Alternative local vision model if Qwen is unavailable. |
| `InternVL3-8B` | Second-opinion evaluator on sampled batches. |

Current local status: Ollama is installed, but no completed vision model is available yet. Pulling `qwen2.5vl:7b` did not finish within the 10-minute test window.

## Segmentation / Mask Research

For this project, "segmentation" has two different jobs:

1. **Cut items out cleanly** so item-level embeddings and item-set compatibility can be trained.
2. **Map items into fashion taxonomy** so the model knows top/bottom/shoes/bag/accessory instead of generic blobs.

These should not be solved by one model only. The practical local stack should be:

| Model / Dataset | Type | Use | Notes |
|---|---|---|---|
| OWLv2 + SAM2.1 | Open-vocabulary boxes + promptable masks | Best local cutter for scraped outfit images. | Works on Windows through Ultralytics. Official SAM2 is cleaner on Linux/WSL; native Windows can hit extension/config issues. |
| `fashn-ai/fashn-human-parser` | Fashion human parsing | Taxonomy-facing semantic masks. | Tested locally with CUDA; returned `top`, `skirt`, `glasses` on a scraped Y2K flat-lay. Good domain fit, but class set is fixed. |
| `pirocheto/schp-lip-20` / SCHP | Human parsing | Strong backup for person outfit photos. | LIP has 20 labels: upper-clothes, pants, dress, skirt, shoes, etc. Good for worn-outfit photos, weaker for flat-lay/product collages. |
| Fashionpedia | Dataset + ontology | Training/fine-tune/eval source for apparel masks and attributes. | 48,825 images, exhaustive clothing segmentation, 46 apparel objects/parts, 294 attributes. Best public fashion ontology anchor. |
| iMaterialist-Fashion | Dataset/challenge | Supplemental category/attribute segmentation. | Useful for taxonomy, not vibe labels. |
| DeepFashion2 | Detection/landmarks/segmentation-ish fashion structure | Supplemental item localization and category mapping. | Better for garment categories than vibe compatibility. |

Decision: use **OWLv2 -> SAM2** when we need sharp crops/masks, then run a **fashion parser** for class cleanup. Later, if mask quality becomes a bottleneck, fine-tune Mask R-CNN/Mask2Former on Fashionpedia/iMaterialist-style labels instead of relying only on generic SAM.

## Sources

- Marqo FashionCLIP model card: https://huggingface.co/Marqo/marqo-fashionCLIP
- Marqo FashionCLIP GitHub: https://github.com/marqo-ai/marqo-FashionCLIP
- Marqo fashion model blog: https://marqo.ai/blog/search-model-for-fashion
- SigLIP 2 paper page: https://huggingface.co/papers/2502.14786
- Ollama Qwen2.5-VL listing: https://registry.ollama.ai/library/qwen2.5vl
- Ollama Gemma 3 listing: https://ollama.com/library/gemma3
- Ultralytics SAM2 docs: https://docs.ultralytics.com/models/sam-2
- FASHN Human Parser: https://github.com/fashn-AI/fashn-human-parser
- SCHP LIP checkpoint: https://huggingface.co/pirocheto/schp-lip-20
- Fashionpedia dataset: https://fashionpedia.github.io/home/index.html
- Fashionpedia paper: https://arxiv.org/abs/2004.12276
