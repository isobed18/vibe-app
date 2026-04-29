"""Start the Vibe API server.

Usage:
  python run_vibe.py
  set DATABASE_URL=postgresql://user:pass@localhost/vibe && python run_vibe.py
"""
import sys
from pathlib import Path

# Ensure the repo root is on sys.path so 'vibe_api' package is found
sys.path.insert(0, str(Path(__file__).parent))

import uvicorn

if __name__ == "__main__":
    uvicorn.run("vibe_api.main:app", host="0.0.0.0", port=8001, reload=True)
