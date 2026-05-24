## Summary

<!-- What does this PR do? 2-3 bullet points. -->

-
-

## Type of change

- [ ] Bug fix
- [ ] New feature
- [ ] Refactor (no behaviour change)
- [ ] Documentation
- [ ] CI / infrastructure

## Related issue / task

<!-- Link to TASKS_SOCIAL.md or TASKS_AI.md item, or GitHub issue -->
Closes #

## Pre-merge checklist

- [ ] `ruff check` passes locally (zero errors)
- [ ] All existing tests pass (`pytest tests/ -v`)
- [ ] New tests added for new behaviour
- [ ] No direct push to `main` — this is a PR from a branch
- [ ] Commit messages follow Conventional Commits (`feat:`, `fix:`, etc.)
- [ ] No secrets or `.env` files committed
- [ ] Inter-service HTTP calls have graceful fallback (empty dict / empty list)
- [ ] SQLAlchemy filters use `.is_(True)` not `== True`
- [ ] Cross-service DB references use plain `String`, not `ForeignKey`

## Screenshots / logs (if applicable)

<!-- Paste relevant test output, curl responses, or screenshots -->

---
> See `AGENTS.md` for full contribution rules.
