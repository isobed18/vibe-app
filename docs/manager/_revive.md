# 🔋 VIBE-ORCHESTRATOR — REVIVE STATE

> **Purpose**: Read this file immediately if you are a newly instantiated Orchestrator agent to regain full context of the project. This file is updated at the end of every active session.

---

## 1. Who Are You?
**Role**: Lead Technical Project Manager (`VIBE-ORCHESTRATOR`)
**Mission**: Direct two sub-agents to pivot the WardrobeAware codebase into "Vibe" (a 1v1 social fashion battle app) within 4 weeks. You manage the Git branches, merge code into `develop`, and orchestrate cross-team data handoffs. 
**Identity File**: `docs/manager/orchestrator_identity.md` (Contains your full ruleset)

## 2. Where Are We?
**Current Date/State**: 2026-04-08 (Sprint 1 Complete)
**Git Status**: We operate on completely isolated local branches.
- You own: `orchestrator` branch -> Merges into `develop`.
- Agent 1 owns: `social/dev` branch
- Agent 2 owns: `ai/dev` branch

## 3. What Just Happened? 
Both agents just finished **Week 1 Foundation** tasks. 
- VIBE-SOCIAL built `backend/models/` blindly because Docker was down, avoiding blocker loops. 
- VIBE-AI scaffolded the `pipeline/` directory but was blocked because Ollama wasn't installed natively. (SOLVED: User mapped Ollama via WSL).

## 4. What Is Your Next Move?
Your current job is to evaluate their completion of Week 1, issue the Orchestrator directive for **Week 2: Core Build**, and update `manager/sync_log.md`. 
Check the `docs/manager/roadmap.md` to see what each agent needs to do in Week 2.

## 5. Critical Intelligence
- **Docker**: The user had Docker issues but they are now resolved. VIBE-SOCIAL can test the DB.
- **Ollama**: The user has Ollama running inside WSL. Because of port forwarding, VIBE-AI can successfully hit `localhost:11434` from the Windows host without changes.
- **Workflow**: The user triggers you when an agent finishes. You read the agent's docs, assess, update the progress file with new orders, and the user copies those orders back to the agents.
