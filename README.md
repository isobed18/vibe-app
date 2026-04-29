# Vibe — Fashion Social Media & AI Stylist

Vibe is a next-generation social media platform focused on fashion, outfit ratings, and league-based competitions. It features a fully integrated AI stylist pipeline that learns from user preferences and brand data to evaluate outfit compatibility.

## 🌟 Features

### 📱 Social Platform (Vibe App)
- **Video Feed**: Scroll through outfit videos, rate them, and discover new styles.
- **Leagues**: Compete in fashion leagues (like fantasy leagues) based on weekly themes/vibes.
- **Style Swipe Minigame**: A Tinder-like swipe interface to rate individual fashion items (Fire, Nope, Superlike, Save). This feeds directly into the AI's learning pipeline.
- **Profile & Wardrobe**: Manage your uploaded items and track your stats.

### 🧠 AI Infrastructure
- **Continuous Learning Pipeline**: Fully automated deterministic pipeline (`scrape` → `label` → `mine` → `train` → `evaluate`).
- **Brand Scrapers**: Playwright-based scrapers to collect catalog data from brands like Zara and H&M.
- **VLM Labeler**: Uses local Ollama (Qwen) models to automatically extract structured labels (category, style, color, pattern, season) from raw images.
- **Compatibility Miner**: Automatically generates training pairs using "Complete the Look" data, outfit co-occurrences, and implicit user swipe signals.
- **TypeAwareNet Recommender**: A triplet-loss based neural network (ResNet-18 backbone + FashionCLIP) that learns category-conditioned embeddings for outfit compatibility scoring.

---

## 📂 Project Structure

```
.
├── vibe-app/               # React Native (Expo) Frontend
│   ├── app/                # Expo Router screens (Feed, Leagues, Swipe, Profile)
│   ├── src/                # Shared components, API services, config
│   └── package.json
│
├── vibe_api/               # FastAPI Backend (Port 8001)
│   ├── routers/            # Auth, Posts, Leagues, Ratings, Swipe, AI
│   ├── models/             # SQLAlchemy DB models
│   ├── core/               # Security, points system
│   └── database.py         # SQLite setup
│
├── pipeline/               # AI Data & Training Pipeline
│   ├── orchestrator.py     # Main pipeline runner
│   ├── scraper/            # Playwright scrapers for Zara, H&M
│   ├── labeler/            # VLM labeling integration with Ollama
│   ├── trainer/            # TypeAwareNet training loop and dataset
│   └── compatibility_miner.py # Outfit pair extraction
│
├── recommender/            # AI Model Inference
│   ├── model.py            # TypeAwareNet architecture
│   └── inference.py        # Model loading and prediction logic
│
├── docs/                   # Documentation
│   └── ai-stylist/         # System architecture, training logs
│
└── run_vibe.py             # Script to start the FastAPI backend
```

---

## 🚀 Installation & Setup

### 1. Prerequisites
- **Node.js** (v18+) & **npm/yarn**
- **Python 3.10+**
- **Ollama** (for AI labeling)

### 2. Backend Setup (`vibe_api`)
```bash
# Create and activate virtual environment
python -m venv fastapienv
fastapienv\Scripts\activate  # Windows
# source fastapienv/bin/activate  # Mac/Linux

# Install dependencies
pip install -r vibe_api/requirements.txt

# Start the backend server (runs on http://localhost:8001)
python run_vibe.py
```

### 3. Frontend Setup (`vibe-app`)
```bash
cd vibe-app
npm install

# Start Expo server
npx expo start
```

### 4. AI Pipeline Setup (Optional)
If you want to train the AI model yourself:
```bash
# Ensure Ollama is running with qwen2.5vl model
# Run the pipeline orchestrator
python -m pipeline.orchestrator --config pipeline/configs/run_config.yaml
```

---

## 📜 Git & Development Workflow
- All AI workspace files and environments (like `.claude/`, `fastapienv/`) are ignored by default.
- Configuration JSONs in `pipeline/` and `vibe_api/` are tracked, but large datasets (`data/`) and model weights (`*.pth`) are safely excluded.
