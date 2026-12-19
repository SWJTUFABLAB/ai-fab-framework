# Version Release Checklist & Pre-Flight Gate

Every version bump (`vX.Y.Z`) in `ai-digital-fabrication` must pass this checklist so documentation, bilingual READMEs, knowledge indexes, tests, and Git remotes never drift out of sync.

## 1. Automated Gate (Run Before Every Commit & Push)

```bash
# Pre-commit check (while edits are still uncommitted)
python3 scripts/check_release.py --allow-dirty

# Post-commit / pre-push strict check
python3 scripts/check_release.py
```

`scripts/check_release.py` automatically verifies:
1. **Version Parity**: `VERSION` (`X.Y.Z`) matches the top `## [X.Y.Z] - YYYY-MM-DD` heading in `CHANGELOG.md`, and both the version badge (`version-vX.Y.Z-`) and tagline in `README.md` + `README.en.md`.
2. **Knowledge Index Parity**: the highest `research/RES-XXXX-*.md` and `knowledge/lessons/LSN-XXXX-*.md` are reflected in `knowledge/README.md`, `README.md`, and `README.en.md`.
3. **Adapter Manifest Integrity**: every `tools/adapters/*/adapter.json` passes `tools/adapters/registry.py` schema and license-isolation checks.
4. **Repo & Catalog Validators**: `scripts/validate_repo.py` and `scripts/validate_catalog.py` pass with 0 errors.
5. **Unit Test Suite**: `python3 -m unittest discover -s tools -p "test_*.py"` passes cleanly.
6. **Git Hygiene**: working tree is clean (no stray temp files) and flags if local `main` is ahead of `origin/main`.

## 2. Human / Agent Quick Review (Items Automation Cannot Judge)

- [ ] **Bilingual parity**: any new headline capability, CLI command, or directory added to `README.md` is also added to `README.en.md` (and `docs/START-YOUR-PROJECT*.md` if the beginner flow changed).
- [ ] **Tool READMEs**: if a tool's CLI flags or manifest fields changed (e.g., `tools/fab_pcb/README.md`, `tools/fab_cockpit/manifest-schema.md`), its local README matches the code.
- [ ] **Doctor probe**: run `python3 scripts/doctor.py --profile maker-pro` to confirm new gates/adapters appear with accurate fallback hints.
- [ ] **Clean commit & push**: commit with a clear `feat(vX.Y.Z): ...` message and run `git push origin main` so remote `origin/main` matches local `HEAD`.
