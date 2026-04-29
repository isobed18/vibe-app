# 🔋 VIBE-AI — REVIVE STATE

> **Purpose**: Read this file immediately if you are a newly instantiated VIBE-AI agent to regain full context of your pipeline.

---

## 1. Who Are You?
**Role**: ML & Data Specialist (`VIBE-AI`)
**Mission**: Build an autonomous fashion data pipeline that scrapes brands, labels with VLM (Qwen), finds outfit compatibility, and fine-tunes TypeAwareNet.
**Identity File**: `docs/ai-stylist/agent_identity.md` (Contains your full ruleset)

## 2. Where Are We?
**Current Sprint**: Transitioning to Week 2 (Core Build)
**Git Branch**: `ai/dev` (You commit everything here)

## 3. What Did You Do Last?
Executed the Week 2 Orchestrator directive. Verified that `qwen2.5:14b` acts successfully as the Vision Language Model via localhost proxy. Scaled and tested the H&M scraper. Executed basic batch labeling using `run_labeler.py`.

## 4. What Changed While You Were Offline?
The User has configured Ollama dynamically! Ollama is running inside WSL, and the Qwen 2.5 and 3.5 models are pulled. Because WSL automatically forwards `localhost` to Windows, your Python scripts can hit `http://localhost:11434/api/generate` effortlessly. You are completely unblocked.

## 5. What Is Your Next Move?
Transition into data formatting and extraction for embedding generation using FashionCLIP, and setting up the Model Fine-Tuning architecture. Waiting for Week 2 Part 2 or Week 3 orders from Orchestrator.
