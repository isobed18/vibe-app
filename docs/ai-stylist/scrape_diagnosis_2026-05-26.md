# Scrape Diagnosis - 2026-05-26

## Segmentation Throughput

Current production segmentation batch:

```text
python -m pipeline.segmentation.batch_sam2_masks --root data\raw --output-dir data\item_pipeline\segmentation_v1 --num-shards 3 --no-preview --mask-format npz
```

Measured from generated `_sam2_masks.json` file mtimes:

- last 10 minutes: 216 images
- throughput: 0.36 images/sec
- latency: 2.78 sec/image

GPU was saturated during the measurement.

## Scrape Diagnosis

Measured DB insert rate before focused workers:

- last 5 minutes: 3 images, 0.6 img/min
- last 15 minutes: 22 images, 1.47 img/min
- last 60 minutes: 90 images, 1.5 img/min
- last 180 minutes: 439 images, 2.44 img/min

Main reasons:

1. Existing broad workers cycle through long vibe lists.
2. Each worker sleeps after every vibe.
3. Duplicate rate is high after ~40k images.
4. Several low-count labels were alias labels, not natural search phrases.
5. Some query strings were bad for `_men` / `_women`, e.g. `old money men women outfit`.

## Query Fix

`pipeline.scraper.pinterest_gallerydl_scraper.build_pinterest_queries` now handles:

- `mens_*`
- `*_men`
- `*_women`
- `quiet_streetwear`
- `clean_minimal`
- `academia`

Examples:

```text
old_money_men -> men's old money outfit, menswear old money outfit, old money outfit men
old_money_women -> women's old money outfit, womenswear old money outfit, old money outfit women
quiet_streetwear -> minimal streetwear outfit, quiet luxury streetwear outfit, understated streetwear outfit
clean_minimal -> clean minimalist outfit, minimal clean outfit, clean neutral outfit
academia -> academia aesthetic outfit, academic style outfit, dark academia outfit, light academia outfit
```

## Focused Aggressive Workers

Additional focused workers were started for low-count classes:

```text
streetwear_women, mens_streetwear, quiet_streetwear, clean_minimal, academia
old_money_women, mens_normcore, streetwear_men, mens_minimalist, casual_chic
mens_gorpcore, classic_menswear, mens_classic_menswear, mens_japanese_minimal, mens_scandi_minimal
mens_techwear, old_money_men, business_casual, soft_grunge, smart_casual
```

Settings:

```text
--per-vibe-limit 700
--sleep-minutes 0.05
--jitter-seconds 5
--max-cycles 0
```

Logs:

```text
logs/scrape_focused/focused_scrape_0.out.log
logs/scrape_focused/focused_scrape_1.out.log
logs/scrape_focused/focused_scrape_2.out.log
logs/scrape_focused/focused_scrape_3.out.log
```

## Low-Count Label Notes

Likely real but under-collected:

- `mens_streetwear`
- `mens_normcore`
- `mens_minimalist`
- `mens_gorpcore`
- `mens_japanese_minimal`
- `mens_scandi_minimal`
- `mens_techwear`
- `business_casual`
- `smart_casual`
- `classic_menswear`

Alias / artificial split labels that may stay lower or should be merged later:

- `streetwear_women`
- `streetwear_men`
- `old_money_women`
- `old_money_men`

Specific/less common phrases that may need query expansion or merge:

- `quiet_streetwear`
- `clean_minimal`
- `academia`
- `soft_grunge`

Recommendation:

Keep scraping them for balance now, but during training consider merging alias labels back into canonical styles or using them as gender/query metadata rather than separate class labels.
