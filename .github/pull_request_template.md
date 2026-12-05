## Summary

<!-- Concise summary of what changed -->

## Why

<!-- Architectural or user-facing motivation (not a line-by-line diff restatement) -->

## Verification

- [ ] Unit / integration tests added or updated (`pytest` / `node --test`)
- [ ] Scanner byte-parity preserved if `scanner/` changed (`apps/api/driftguard/services/scanner` == `apps/cli/driftguard_cli/scanner`)
- [ ] 6-locale i18n parity verified if `apps/web/messages/` changed (`pnpm validate-i18n`)
- [ ] Multi-tenant ownership & RBAC invariants preserved (`node --test apps/web/scripts/test-*.mjs`)
- [ ] No secrets, tokens, or ungrounded LLM claims introduced
