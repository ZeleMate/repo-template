---
status: accepted
---

# Oxlint, type-aware, is the default TypeScript linter

`ts_linter` defaults to `oxlint` instead of `eslint`. The Oxlint choice now ships a `.oxlintrc.json` and `oxlint-tsgolint`, so it lints with type information. The config lists the rules the ESLint config resolves to (`js.configs.recommended`, `strictTypeChecked` and `stylisticTypeChecked`) with the same options, except `typescript/prefer-optional-chain`, which is off. It adds Oxlint's correctness category and its Vitest plugin. ESLint stays as the other choice, with its config unchanged, for repos that need ESLint-only plugins.

Three things decided it. Oxlint has 139 of the 140 rules the ESLint config enables, and the missing one, `no-octal`, is a syntax error in ES modules. It installs 5 packages instead of 98, all published with provenance, so pnpm's `trustPolicy: no-downgrade` protects the linter; `eslint` itself has never had provenance to lose. And typescript-eslint doesn't support TypeScript 7, while Oxlint's type-aware engine is built on it. The evidence is in the [research note](../research/oxlint-default-ts-linter.md).

## Considered Options

- **Keep ESLint as the default.** It is the reference implementation, follows semver and has more maintainers. Rejected for the dependency footprint, the missing provenance and the TypeScript 7 block.
- **Oxlint without a config, as the `oxlint` choice was before.** Rejected: only the default correctness rules run, and none are type-aware.
- **Offer only Oxlint.** Rejected: its JavaScript plugins are alpha and can't use type information, so some repos still need ESLint.
- **`tsrs` as the type-aware engine.** Rejected: it is a release candidate. Oxlint switches to it whenever it is installed, so the template must not add it.
- **`oxlint --type-check` in place of `tsc --noEmit`.** Rejected: it only reports errors in the files Oxlint lints. `typecheck` stays its own check.
- **The `mirrors-oxlint` pre-commit hook.** Rejected: it installs Oxlint with npm, outside the lockfile, the cooldown and the trust policy, and without `oxlint-tsgolint`. CI's `pnpm run lint` stays the gate.

## Consequences

- **An Oxlint update can turn the npm Dependabot group red.** Type-aware and nursery rules are outside Oxlint's semver promise, and new rules land in minor releases. The generated `docs/dependencies.md` says what to do.
- **The type-aware engine is mostly one person's work**, and Oxlint's releases go through a single npm account. The ESLint choice is the way back.
- **`typescript/prefer-optional-chain` is off**, because it still differs from typescript-eslint and its fix can change behaviour. Turn it on once the upstream issues close.
- **Existing repos keep their linter.** `copier update` keeps the recorded answer. To switch, run `copier update -d ts_linter=oxlint`, then `pnpm install`, and fix any new findings.
- **Every existing TypeScript repo has to re-lock after the update**, whichever linter it uses. The same release drops the `minimatch` override, which older lockfiles record, so `pnpm install --frozen-lockfile` fails until then. The `repo-template-update` skill has the commands.
- **The lowest Oxlint versions `package.json` allows must be at least 7 days old when the template ships**, or pnpm's `minimumReleaseAge` fails the install.
- **Moving the template to TypeScript 7 is now possible** for the Oxlint choice. That is a separate decision.
