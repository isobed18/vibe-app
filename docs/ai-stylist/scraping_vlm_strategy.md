# Vibe AI - Scraping and VLM Strategy

> Updated: 2026-05-25

## Goal

Build a higher-precision candidate collection system for vibe-aware fashion training.

The scraper must not treat generic image search results as training data. It should collect candidates, keep provenance, filter obvious junk, and send everything through human/VLM review before export.

## Scraping Strategy

### Source priority

1. Google Images through a structured provider.
   - Primary: SerpAPI Google Images.
   - Backup: DataForSEO Google Images.
   - Reason: returns structured image URL, source page, title, dimensions/metadata when available.
2. Pinterest-style search/boards through a maintained provider or allowed export path.
   - Use as high-density style discovery.
   - Never directly export to training.
3. Fashion/editorial/lookbook sources.
   - Use allowed domains and domain-specific parsers.
   - Best for high-quality full-outfit examples.
4. Brand/lookbook pages.
   - Use for product/category/attribute support.
   - Less reliable for vibe labels unless lookbook/editorial context is strong.
5. Bing/DuckDuckGo.
   - Probe-only.
   - Do not use as training source without strict review.

### Query rules

Each vibe query should include outfit intent:

```text
{vibe} outfit street style
{vibe} full body outfit
{vibe} fashion editorial outfit
{vibe} lookbook outfit
{vibe} men outfit
{vibe} women outfit
```

Avoid loose queries like only `old money` or `clean girl`, because they often return interiors, memes, quotes, celebrities, makeup-only images, or unrelated lifestyle content.

### Negative query terms

Filter candidate titles/source text when they are clearly not useful:

```text
wallpaper, room decor, interior, quote, meme, drawing, clipart, logo,
makeup tutorial, hair only, perfume, watch only, shoes only, bag only
```

Product-only images are not always bad, but v1 should favor outfit-level images. Product-only examples should be stored separately with `clothing_type`.

### Quality gates

Before a candidate enters review:

- image downloaded successfully
- minimum size 512 px on the short side for training candidates
- obvious duplicates removed by perceptual hash
- source URL retained
- proposed vibe stored from query
- source provider stored
- no candidate marked `approved` automatically

After review:

- approved rows become positives for `final_vibe`
- blind rejects are junk, not strong negatives
- hard negatives require explicit review
- ambiguous rows are excluded from v1 supervised training

## VLM Strategy

The VLM is optional for collection but recommended before Telegram review because the reviewer is not expected to write descriptions manually.

VLM responsibilities:

- reject obvious non-fashion images
- produce a compact outfit description
- identify clothing type
- suggest one or more vibes with confidence
- produce quality flags

The VLM is not the source of truth. Humans approve, relabel, or reject.

## Model choice for RTX 3090 24GB

Recommended default:

```text
Qwen2.5-VL-7B-Instruct
```

Why:

- strong open VLM for image understanding
- Apache-2.0 license
- supports structured output well
- practical on a 24GB card, especially quantized or with controlled image token count

Fast/cheap fallback:

```text
Qwen2.5-VL-3B-Instruct
```

Use for large scrape batches where we only need junk filtering and short descriptions.

Second evaluator:

```text
InternVL3-8B
```

Use periodically on a sample to compare labels and catch systematic Qwen mistakes.

Avoid for v1:

- 32B+ VLMs for routine labeling on one 3090. They may work quantized but reduce throughput and complicate the pipeline.
- VLM-only labels without human approval.

## Minimum v1 flow

```text
source_strategy.yaml
  -> style_image_scraper provider
  -> download + filters + dedup
  -> VLM description/prelabel
  -> Telegram approve/relabel/reject
  -> export approved dataset
  -> train image-to-vibe baseline
```

