# 🚧 VIBE-SOCIAL — Active Blockers

> **Agent**: VIBE-SOCIAL (Social Side Architect)  
> **Last Updated**: 2026-04-08  
> **Statuses**: `🔴 BLOCKING` → `🟡 WORKAROUND FOUND` → `🟢 RESOLVED`  

---

## Active Blockers

### BLK-001: Local Docker Pipeline Unavailable

| Field | Value |
|---|---|
| **Status** | 🟡 WORKAROUND FOUND |
| **Severity** | P1 (major delay) |
| **Blocking Task** | S1.1 (PostgreSQL Local), S1.3 (Redis Local) |
| **Since** | 2026-04-08 |
| **Resolved** | — |

**Description**: The local Docker Desktop Linux Engine is unreachable/not running on the Windows host.

**Root Cause**: User's Docker service is not started or installed natively.

**Attempted Solutions**:
1. Tried `docker run` → Failed because `failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine`.

**Needs from Orchestrator**:
- Determine if we should mock DB logic or wait for user to boot Docker to verify migrations and endpoints.

**Workaround (if any)**: Bypassing local runtime verifications (`alembic upgrade head`, celery worker ping, Fastapi reload). Proceeding to write all logic blind and rely on pure structure.

## Blocker Template

```markdown
### BLK-XXX: [Short Title]

| Field | Value |
|---|---|
| **Status** | 🔴 BLOCKING |
| **Severity** | P0 (showstopper) / P1 (major delay) / P2 (minor delay) |
| **Blocking Task** | S2.3 (Battle lifecycle) |
| **Since** | 2026-04-XX |
| **Resolved** | — |

**Description**: What is the problem?

**Root Cause**: Why is it happening?

**Attempted Solutions**:
1. Tried X → Failed because Y
2. Tried Z → Partially worked but...

**Needs from Orchestrator**:
- Decision on [specific question]
- Data from VIBE-AI: [what exactly]
- External resource: [what]

**Workaround (if any)**: Temporary solution being used to unblock progress.
```

---

## Resolved Blockers

*None yet.*
