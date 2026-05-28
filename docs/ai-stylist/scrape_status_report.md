# Scrape Status Report

> Updated: 2026-05-26

## Current State

The local Pinterest scrape path is working well enough for dataset building.

At the latest check:

```text
source: pinterest_gallerydl
styles: 51
candidate rows: 24,628+
status: pending
```

The rows are stored in:

```text
data/scraper.db
```

Images are stored in:

```text
data/raw/{style}/
```

These files are local dataset artifacts and are intentionally not committed to git.

## Why Scrapers Seem To Stop

There are two scraper modes:

### One-shot batch mode

```text
python -m pipeline.scraper.pinterest_gallerydl_scraper --vibe old_money --limit 1000 --db data/scraper.db --data-dir data/raw
```

This mode stops normally when one of these happens:

- it inserts up to `--limit`,
- Pinterest/gallery-dl returns no more useful URLs for the generated queries,
- URLs are already in the DB,
- near-duplicate pHash filtering skips too much,
- gallery-dl times out for a query.

So a stopped one-shot process is not automatically a failure. It usually means that style/query batch is exhausted.

### Continuous mode

```text
python -m pipeline.scraper.continuous_scrape --vibes old_money preppy quiet_luxury dark_academia clean_girl streetwear techwear gorpcore y2k cottagecore --per-vibe-limit 600 --db data/scraper.db --data-dir data/raw --sleep-minutes 2 --jitter-seconds 60
```

This mode keeps looping. It sleeps between styles, so it can look idle for a few minutes.

At the latest check, the continuous process was still alive:

```text
python.exe -m pipeline.scraper.continuous_scrape ...
```

For overnight collection, use several continuous shards instead of only one giant
style list. A single loop over 80+ styles is slow because each style sleeps after
its batch. Shards keep coverage broad while avoiding a huge burst against one
source.

Current overnight pattern:

```text
1 broad continuous process
4 shard continuous processes
per-vibe-limit: 350-500
sleep: 45-75 seconds plus jitter
```

This means the scraper may look quiet in logs for a minute, but it should keep
cycling until manually stopped.

## Current Style Coverage

The current scrape includes core styles plus expansion labels:

```text
90s_minimalism
athleisure
avant_garde
balletcore
biker
blokecore
bohemian
clean_girl
coastal_grandmother
coconut_girl
coquette
cottagecore
cyberpunk
dark_academia
downtown_girl
emo
euro_summer
fairycore
gorpcore
grunge
indie_sleaze
japanese_minimal
korean_street
light_academia
mcbling
mermaidcore
minimalist
mob_wife
monochrome
normcore
office_siren
old_hollywood
old_money
parisian_chic
pilates_princess
preppy
punk
quiet_luxury
romantic_academia
rugby_prep
scandi_minimal
soft_girl
street_goth
streetwear
techwear
tenniscore
utilitarian
vintage_americana
western
workwear
y2k
```

## Useful Commands

Stats:

```text
python -m pipeline.scraper.db --db data/scraper.db --stats
```

Active scraper processes:

```powershell
Get-CimInstance Win32_Process |
  Where-Object { $_.CommandLine -like '*pinterest_gallerydl_scraper*' -or $_.CommandLine -like '*continuous_scrape*' } |
  Select-Object ProcessId,CommandLine
```

Active continuous processes only:

```powershell
Get-CimInstance Win32_Process |
  Where-Object { $_.CommandLine -like '*continuous_scrape*' } |
  Select-Object ProcessId,CommandLine
```

Start another parallel wave:

```powershell
$styles = @('parisian_chic','scandi_minimal','office_siren','rugby_prep')
foreach ($style in $styles) {
  Start-Process -FilePath powershell.exe -ArgumentList @(
    '-NoProfile',
    '-ExecutionPolicy',
    'Bypass',
    '-Command',
    "python -m pipeline.scraper.pinterest_gallerydl_scraper --vibe $style --limit 1000 --db data/scraper.db --data-dir data/raw --min-short-side 300"
  ) -WindowStyle Hidden
}
```

## Next Data Step

Do not train on all pending rows blindly.

Recommended next step:

1. Sample 50-100 images per high-priority style.
2. Review them visually or with Telegram approval.
3. Use VLM for descriptions and junk flags if time allows.
4. Export only approved rows.
5. Train the first style head and compare against zero-shot FashionCLIP/FashionSigLIP.
