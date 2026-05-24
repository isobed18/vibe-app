# Vibe - Fashion Social Media & AI Stylist

Vibe is a fashion social app for outfit posts, ratings, league competitions, and style/vibe discovery.

The AI direction is **vibe-aware style understanding**: learn whether an image or outfit fits a requested app vibe such as `old_money`, `streetwear`, `dark_academia`, `techwear`, or `clean_girl`.

The AI system is not trying to learn one universal fashion compatibility rule. Fashion is subjective, so the model should learn vibe-conditioned fit and later adapt to user taste.

## Features

### Social Platform

- Video feed for outfit posts and ratings.
- Leagues based on weekly vibes/themes.
- Swipe interface for collecting user taste signals.
- Profile and wardrobe surfaces.

### AI Infrastructure

- Vibe taxonomy with explicit positive/negative style cues.
- Candidate image collection from Pinterest-style sources, Google Images providers, fashion/editorial sites, and brand lookbooks where allowed.
- Telegram human review for approve/reject/relabel/ambiguous decisions.
- Optional local VLM prelabeling and description generation.
- Vibe-conditioned model target: `image/outfit + vibe -> compatible | non-compatible | uncertain`.
- Prior Polyvore/FashionCLIP work is retained as a baseline, not the final objective.

## Project Structure

```text
.
├── services/                  # Microservices: user, content, league, ai, gateway
├── tests/                     # Integration tests
├── pipeline/                  # AI data and training pipeline target
│   ├── taxonomy/              # Vibe definitions
│   ├── scraper/               # Candidate image scrapers and dataset discovery
│   ├── telegram/              # Human approval bot
│   ├── vlm/                   # Optional local VLM prelabel/description
│   └── train/                 # Vibe-conditioned training/evaluation
├── recommender/               # Existing model experiments/baselines
├── docs/                      # Architecture and project docs
└── docker-compose.yml
```

## Development

```bash
docker compose up --build -d
pytest tests/ -v --tb=short
```

Before committing, run the ruff command documented in `AGENTS.md`.

## AI Starting Point

Read:

```text
AI_FEATURES.md
TASKS_AI.md
docs/ai-stylist/_revive.md
```

Start with the vibe taxonomy, dataset discovery, scraper DB/dedup, and Telegram review flow before training any model.
