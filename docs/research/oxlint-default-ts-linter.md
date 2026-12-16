# Oxlint as the default TypeScript linter

Question: should the template make Oxlint, with type-aware linting and a hardened config, the default `ts_linter` instead of today's ESLint 10 + typescript-eslint `strictTypeChecked` + `stylisticTypeChecked`? Judged on security and on lint quality.

Today `copier.yml` offers `ts_linter: [eslint, oxlint]` with `eslint` as the default. The `oxlint` path is thin: `"lint": "oxlint --deny-warnings ."`, `"oxlint": "^1.0.0"`, no config file, so only Oxlint's default correctness rules run and nothing is type-aware. The ESLint path also carries a `minimatch` override in `pnpm-workspace.yaml` and two `cross-spawn` entries in `osv-scanner.toml`.

Sources: oxc.rs docs and blog, the `oxc-project/oxc`, `tsgolint`, `tsrs` and `mirrors-oxlint` repos (release workflows, READMEs, issues, commit history), npm registry metadata (`npm view`, registry JSON, the downloads API), typescript-eslint's repo, docs and issues, pnpm's settings docs, voidzero.dev and GitHub's advisory database. I also installed both stacks in a scratch copy of the template's TypeScript files (with the template's `pnpm-workspace.yaml` settings and `--ignore-scripts`), ran `@oxlint/migrate --type-aware` on the template's `eslint.config.js`, and ran both linters on the same files. Versions used: oxlint 1.95.0 (1.96.0 was still inside the 7-day cooldown), oxlint-tsgolint 7.0.2009, ESLint 10.16.0, typescript-eslint 8.74.0, TypeScript 6.0.3, pnpm 12.23.0. Checked on 2026-12-06. Claims I could not confirm from a primary source are marked, and listed again at the end.

## Summary

| Concern | ESLint + typescript-eslint (today) | Oxlint + oxlint-tsgolint | Better |
|---|---|---|---|
| Install scripts | None | None; platform binaries come as `optionalDependencies` picked by `os`/`cpu`/`libc` | Tie. `onlyBuiltDependencies: []` stays |
| Provenance | `eslint` and `@eslint/js` have **no** attestations (published by an `eslintbot` token); typescript-eslint uses trusted publishing | Every package (oxlint, all 19 bindings, oxlint-tsgolint, its 6 binaries) has trusted publishing + SLSA provenance | Oxlint |
| Packages installed (lint only, plus `typescript`) | 98 | 5 | Oxlint |
| Workarounds | `minimatch` override and `cross-spawn` OSV ignores, though both are now stale (see below) | None | Oxlint, by a smaller margin than it first looks |
| Maintainers | ESLint under OpenJS Foundation; typescript-eslint has an established team | VoidZero-backed; one npm publisher account; tsgolint is mostly one contributor | ESLint |
| Semver | Rule changes follow semver majors | New rules land in minors; **type-aware linting, nursery rules and JS plugins are outside semver** | ESLint |
| Rule parity with the current config | n/a | 139 of 140 enabled rules map; the missing one (`no-octal`) is a syntax error in modules anyway | Equal |
| Type-aware rules | 61+ (reference implementation) | 60 to 62 of typescript-eslint's; the 2 missing (`naming-convention`, `prefer-destructuring`) are in neither preset | Equal for this config |
| Type-aware engine | TypeScript 6 JS API; **typescript-eslint caps `typescript` at `<6.1.0`**, its TS 7 backend is experimental | TypeScript 7 (Go) built in, no separate TypeScript needed | Oxlint |
| Accuracy | Reference behaviour | Same 5 findings as ESLint on my probe file; open issues about false positives, nondeterminism and fixes that break `tsc` | ESLint |
| Prettier | Needs `eslint-config-prettier` | No formatting rules on by default; 5 rules from eslint-config-prettier's list exist in Oxlint, all opt-in | Oxlint (one fewer dependency) |
| Central CI | `pnpm run lint` | `pnpm run lint` | No change in ZeleMate/workflows |
| Escape hatch | n/a | JS plugins are alpha and can't do type-aware rules; keep `eslint` as a choice | Neither |

**Verdict: yes, with conditions** (see [Verdict](#verdict)).

## Security

### Distribution and install scripts

`oxlint@1.96.0` has a `bin/oxlint` Node shim (`import "../dist/cli.js"`) and 19 platform packages as `optionalDependencies` (`@oxlint/binding-darwin-arm64`, `@oxlint/binding-linux-x64-gnu`, …), each declaring `os`, `cpu` and, on Linux, `libc` (`npm view @oxlint/binding-linux-x64-gnu@1.95.0 os cpu libc`). pnpm installs only the one that matches. `oxlint-tsgolint@7.0.2009` works the same way with 6 `@oxlint-tsgolint/*` binary packages (linux, darwin, win32 × x64, arm64). Oxlint declares `oxlint-tsgolint >=7.0.2008` and `vite-plus` as optional peers (`npm view oxlint@1.96.0 peerDependencies`).

None of the packages I installed has a `preinstall`, `install` or `postinstall` script: I read the `scripts` field of every package in both scratch installs. So **`onlyBuiltDependencies: []` stays as it is.** Oxc's own [security practices](https://oxc.rs/docs/contribute/security.html) also say "No automatic `postinstall` scripts." All 27 Oxlint platform packages are in `pnpm-lock.yaml` with their `integrity` hashes, so the binary CI runs is hash-locked like any other dependency.

Oxlint also publishes per-platform archives on its GitHub releases ([oxlint_v1.96.0](https://github.com/oxc-project/oxc/releases/tag/oxlint_v1.96.0)), but without a checksum file. The npm route is the better-verified one, and it is the one the template uses.

**tsrs** is a second type-aware backend: "A Rust port of the TypeScript 7 compiler (tsc), language server, and JavaScript API" ([npm](https://www.npmjs.com/package/tsrs), [repo](https://github.com/oxc-project/tsrs), created 2026-10-01). It ships the same way (8 `@tsrs/*` binary packages, no install scripts). Its `latest` tag points at a prerelease, `7.1.0-rc.1` (2026-12-06), and its README says "We aim to release a stable version against TypeScript 7.1 with 100% conformance." Oxlint 1.92.0 and later "finds `tsrs-lint` when `tsrs` is installed and uses it in place of oxlint-tsgolint" ([tsrs README](https://github.com/oxc-project/tsrs#type-aware-lint); also the [type-aware guide](https://oxc.rs/docs/guide/usage/linter/type-aware.html): "Oxlint automatically uses `tsrs` when it is installed"). The backend switch is implicit, so the template should not install `tsrs`, and a repo that adds it changes its lint engine without touching the Oxlint config.

### Provenance and pnpm's `trustPolicy: no-downgrade`

From the registry JSON (`_npmUser.trustedPublisher` and `dist.attestations`):

- `oxlint`, every `@oxlint/binding-*`, `oxlint-tsgolint`, every `@oxlint-tsgolint/*`, `@oxlint/migrate`, `oxfmt` and `tsrs` are published by "GitHub Actions" through npm trusted publishing, with SLSA v1 provenance.
- `eslint@10.16.0` and `@eslint/js@10.0.1` are published by `eslintbot` with **no** attestations. No `eslint` version has ever had one. `typescript-eslint@8.74.0` and `eslint-config-prettier@10.1.9` have trusted publishing.

pnpm's `no-downgrade` "will fail if a package's trust level has decreased compared to previous releases", compared by publish date, not semver ([pnpm settings](https://pnpm.io/settings/dependency-resolution)). For `eslint` that check protects nothing, because there has never been trust evidence to lose. For Oxlint it is a real guard: trusted publishing began at `oxlint@1.14.0`, the bindings at 1.45.0, tsgolint at 0.1.3.

One exception shows both the guard working and a residual risk. `oxlint@1.61.1` was published on 2026-04-27 by the `boshen` account with no provenance, four hours *after* the trusted `1.62.0`. pnpm would refuse 1.61.1 under `no-downgrade`, which is the desired outcome. It also means a token-based publish path to `oxlint` existed in April 2026. If such a version ever became the newest one, Dependabot's update would fail to install rather than slip through.

Release workflows:

- Oxlint's [`release_apps.yml`](https://github.com/oxc-project/oxc/blob/main/.github/workflows/release_apps.yml) runs on pushes to `main` that change `npm/oxlint/package.json`. It SHA-pins every action, and the publish job uses `environment: release` with `id-token: write` and `--provenance`.
- tsgolint's [`release.yml`](https://github.com/oxc-project/tsgolint/blob/main/.github/workflows/release.yml) is `workflow_dispatch` with a version input. Its actions are SHA-pinned and it publishes with `--provenance`, but the publish job has **no protected environment**, so anyone who can dispatch the workflow can publish. It builds tsgolint against a patched `typescript-go` submodule (`git am --3way`).
- Oxc's [security page](https://oxc.rs/docs/contribute/security.html) lists org-wide 2FA, SHA-pinned actions, immutable releases, zizmor, Socket, a 3-day Renovate `minimumReleaseAge`, and "Only two maintainer accounts can publish: npm and crates.io accounts under Boshen." `npm view` shows `boshen` as the only npm maintainer of `oxlint` and `oxlint-tsgolint`, and `boshen` plus `maschwenk` on `tsrs`.

**Security policy and advisories.** The org [`SECURITY.md`](https://github.com/oxc-project/.github/blob/main/SECURITY.md) routes reports through GitHub private vulnerability reporting and states no response times. The GitHub advisory database has no advisories for `oxlint` or `oxlint-tsgolint`, and the `oxc`, `tsgolint` and `tsrs` repos list none. For comparison, `eslint` has one, withdrawn (GHSA-p5wg-g6qr-c7cg). One open tsgolint issue reads like a robustness bug with a denial-of-service shape: a symlink to `/dev/zero` with a `.ts` name makes `--type-aware` read without bound ([#1573](https://github.com/oxc-project/tsgolint/issues/1573), filed 2026-12-06). It needs a hostile file in the repo, so the risk is low.

### Maintainership and sustainability

- **Backing.** The oxc README says "Oxc is part of VoidZero's vision for a unified, high-performance toolchain", and the site footer reads "© 2026 VoidZero Inc. and Oxc contributors". [voidzero.dev](https://voidzero.dev/) calls Oxc "the foundation of our unified toolchain" and shows VC backers (Accel, Peak XV and others). The [team page](https://oxc.rs/team) lists a project lead (Boshen), 4 core members, 4 members and 4 consultants, two of them typescript-eslint people (auvred, Brad Zacher). It gives no employers, so which people VoidZero pays is not confirmed.
- **Activity, last 90 days** (GitHub commits since 2026-09-06): `oxc` 2,872 commits, led by camc314 (635), overlookmotel (537), leaysgur (445), camchenry (264) and Boshen (239). `tsgolint` 250 commits, **203 by camc314**, and nobody else above 5 apart from Renovate. `tsrs` 2,321, **1,394 by maschwenk**, then Boshen (362) and camc314 (114). So oxc itself has a healthy bus factor; the type-aware engines each depend on one person.
- **Cadence.** Oxlint ships a minor every week (1.89.0 on 2026-10-19 through 1.96.0 on 2026-11-30, 28 stable releases since June). tsgolint released 12 times since June, roughly every one to two weeks. ESLint ships every two weeks; typescript-eslint weekly.
- **Usage.** Weekly npm downloads (2026-11-29 to 12-05, [npm API](https://api.npmjs.org/downloads/point/last-week/oxlint)): oxlint 57.2M, oxlint-tsgolint 24.5M, tsrs 14.1M, eslint 221M, typescript-eslint 126M.

### Dependency footprint

Both stacks installed with only the linter packages and `typescript@^6`, using the template's `pnpm-workspace.yaml` settings:

- ESLint stack (`eslint`, `@eslint/js`, `typescript-eslint`, `eslint-config-prettier`): **98 packages** in the virtual store, among them ajv, cross-spawn, minimatch, debug, espree, acorn and 11 `@typescript-eslint/*` packages.
- Oxlint stack (`oxlint`, `oxlint-tsgolint`): **5 packages**: oxlint, one binding, oxlint-tsgolint, one tsgolint binary, typescript. The lockfile lists 28 resolutions because every platform binary is recorded.

On disk the Oxlint stack is larger (60 MB vs 46 MB, both including TypeScript's ~23 MB), because the tsgolint binary alone is 23 MB unpacked.

**The current workarounds are already stale on the ESLint side.** `eslint@10.16.0` asks for `minimatch ^11.0.5`, and `@typescript-eslint/typescript-estree@8.74.0` for `^11.0.1` ([typescript-eslint#13199](https://github.com/typescript-eslint/typescript-eslint/issues/13199) closed), so the `minimatch` override no longer does anything. A fresh install also resolves `cross-spawn@7.1.2`, past the fixed 7.1.0, so the two `osv-scanner.toml` entries (which expire 2026-12-12 anyway) can go. Oxlint removes the class of problem, 98 transitive packages, rather than these two particular instances.

### Pre-commit mirror

[`oxc-project/mirrors-oxlint`](https://github.com/oxc-project/mirrors-oxlint) has tags per release (`v1.96.0` is `61e91a99…`), so `pre-commit autoupdate --freeze` can SHA-pin it like the other hooks. But its hook is `language: node` with `additional_dependencies: ["oxlint@1.96.0"]` ([`.pre-commit-hooks.yaml`](https://github.com/oxc-project/mirrors-oxlint/blob/main/.pre-commit-hooks.yaml)). pre-commit installs that with npm, outside the pnpm lockfile, the 7-day cooldown and `trustPolicy`, and without `oxlint-tsgolint`, so the hook cannot lint type-aware and would run a second, differently resolved Oxlint. It doesn't fit. The template's pattern, a `repo: local` hook that runs the project's own toolchain, does, and it is optional: today there is no lint hook for ESLint either, and CI runs `pnpm run lint`.

### Versioning and semver

From [Oxlint's versioning page](https://oxc.rs/docs/guide/usage/linter/versioning.html): breaking changes are CLI changes, config-file changes, and "Renaming or removing a rule". "Adding new lint rules" and "Changing the default configuration for a rule" are not breaking, and minor releases bring new rules that "are not considered breaking changes even if they cause new errors to appear in your codebase". **Nursery rules, JavaScript custom plugins and type-aware linting are excluded**: they "may introduce breaking changes at any time, even in patch or minor releases." The page recommends Renovate or Dependabot rather than pinning.

For the template this means a weekly `npm-minor-patch` Dependabot group can turn red when a new Oxlint minor adds a correctness rule or changes a type-aware rule. That is loud, not silent (the merge gate blocks automerge), but it stalls the whole npm group until someone fixes or suppresses the finding. The current `oxlint` path has the same exposure. tsgolint's version tracks TypeScript (`7.0.2009` = TypeScript 7.0.2 + patch 009, [README](https://github.com/oxc-project/tsgolint#versioning)), and Oxlint raises its tsgolint peer floor over time (1.95.0 needs `>=7.0.2008`), so the two have to move together. The existing minor/patch group already does that.

One pnpm detail: when `minimumReleaseAge` is set explicitly, pnpm fails instead of falling back if no version in range is old enough ([pnpm settings](https://pnpm.io/settings/dependency-resolution), `minimumReleaseAgeStrict`). In the scratch install, `"oxlint": "^1.96.0"` failed on 2026-12-06 because 1.96.0 was six days old. So the floor the template writes must be at least a week old when the template ships.

## Quality

### Rule coverage against the current config

I resolved the template's ESLint config with `eslint --print-config src/index.ts`. It enables **140 rules**: 92 `@typescript-eslint/*` and 48 core rules (`js.configs.recommended` minus what typescript-eslint's `eslint-recommended` turns off in TS files). I then matched each one against `oxlint --rules --format json` (oxlint 1.95.0, 873 rules, 62 of them type-aware):

- **139 of 140 exist in Oxlint.** The only miss is `no-octal`, which `@oxlint/migrate` reports as "Superseded by strict mode". Legacy octal literals are a syntax error in ES modules, which is all the template emits.
- **Rule options carry over.** The migrator kept `ban-ts-comment` `minimumDescriptionLength: 10`, the all-`false` options of `restrict-plus-operands` and `restrict-template-expressions`, and `return-await: error-handling-correctness-only`. The [type-aware guide](https://oxc.rs/docs/guide/usage/linter/type-aware.html) says rules "accept the same options as their typescript-eslint equivalents".
- **Three mapped rules are in Oxlint's `nursery` category**: `typescript/no-unnecessary-condition` and `typescript/prefer-optional-chain` (type-aware), and `no-useless-assignment`. Enabled by name they run (I saw `no-unnecessary-condition` fire), but nursery is outside semver.
- `npx @oxlint/migrate@1.95.0 --type-aware --details --js-plugins=false` on the template's `eslint.config.js` wrote 152 rules and skipped 6: the 3 nursery rules plus `no-undef` (all migrate with `--with-nursery`), and `no-dupe-args` and `no-octal` ("Superseded by strict mode"). It also turned the `**/*.js` + `disableTypeChecked` block into an override that switches the type-aware rules off for JS files.

**Behaviour on real code.** On the template's own `src/` and `test/`, both linters pass. On a probe file with a floating promise, `any`, a number in a template literal, an unsafe member access and an `async` function with no `await`, ESLint and Oxlint reported **the same 5 findings**. On a second probe (always-truthy condition, `m["key"]`, `||` on a nullable string, an unused variable) both reported the same 4. That is a small sample and only shows the common rules agree.

### Type-aware maturity

- **Status.** tsgolint's README says "`tsgolint` is stable and powers Oxlint's type-aware linting mode", pointing to the [stable announcement](https://oxc.rs/blog/2026-07-22-type-aware-linting-stable) of 2026-07-22. The guide carries no alpha/beta label, but its "Stability notes" say "Rule coverage is incomplete (but very close)" and "Very large codebases may encounter high memory usage". The versioning page still excludes type-aware linting from semver. So "stable" here means the engine is supported, not that its output is frozen.
- **"60 of 62".** The guide says "60 of the 62 type-aware rules from typescript-eslint". tsgolint's README headline says "61/63", while its checklist ticks 62 and leaves 2 open. Oxlint 1.95.0's registry has 62 type-aware rules, exactly the 62 ticked. The counts disagree, but every source names the same 2 missing rules: [`naming-convention`](https://github.com/oxc-project/tsgolint/issues/186) and [`prefer-destructuring`](https://github.com/oxc-project/tsgolint/issues/192). **Neither is in `strictTypeChecked` or `stylisticTypeChecked`**, so for this template the type-aware coverage is complete.
- **TypeScript 7.** tsgolint "uses typescript-go … and targets TypeScript 7". Neither backend "requires a separate TypeScript install", and both "follow TypeScript 7's configuration rules": `baseUrl` and options deprecated in 6.0 or removed in 7.0 must go first ([guide](https://oxc.rs/docs/guide/usage/linter/type-aware.html)). The template's `tsconfig.json` (`nodenext`, `es2024`, no `baseUrl`) worked as is on a project whose own `typescript` is 6.0.3. The lint engine and `tsc` are then different TypeScript majors; I did not see them disagree, but on edge cases they could.
- **The ESLint side is pinned to TypeScript 6.** Every `@typescript-eslint/*` 8.74.0 package declares `typescript: ">=4.8.4 <6.1.0"` and throws "typescript-eslint does not support TS 7.0" at load ([#13196](https://github.com/typescript-eslint/typescript-eslint/issues/13196)). TypeScript 7.0.2 has been `latest` since 2026-07-08. typescript-eslint's TS 7 work targets 7.1 ([#10940](https://github.com/typescript-eslint/typescript-eslint/issues/10940)), and a maintainer called the tsgo backend "experimental and … not yet ready for use" on 2026-11-10 ([#13181](https://github.com/typescript-eslint/typescript-eslint/issues/13181)). That is why the template sits on `typescript ^6.0.0`. Moving the default to Oxlint is what would let the template move to TypeScript 7 later (a separate decision).
- **`--type-check` does not replace `tsc --noEmit`.** The guide says it "does not replace `tsc`. It only reports errors in files Oxlint lints, so run `tsc --noEmit` separately". In the scratch run, a `string`-to-`number` assignment passed plain `oxlint` and failed with `--type-check` (`TS2322`). Keep the `typecheck` script and CI step.
- **Known accuracy problems** (open [tsgolint issues](https://github.com/oxc-project/tsgolint/issues), 85 open):
  - Nondeterminism: "Diagnostics revealed incrementally across identical runs" on a ~10k-file monorepo ([#1084](https://github.com/oxc-project/tsgolint/issues/1084)). Files outside every tsconfig share one inferred program, so their results depend on the other files in the run ([#1386](https://github.com/oxc-project/tsgolint/issues/1386), [#1242](https://github.com/oxc-project/tsgolint/issues/1242)).
  - Autofixes that break type-checking: `no-unnecessary-type-assertion` ([#1361](https://github.com/oxc-project/tsgolint/issues/1361), [#1563](https://github.com/oxc-project/tsgolint/issues/1563)) and `no-unnecessary-type-arguments` ([#1327](https://github.com/oxc-project/tsgolint/issues/1327)).
  - Divergence from typescript-eslint: `prefer-optional-chain` (#1279, #1280, #1365, #1385, and a `--fix` that drops a `!==`, [#1318](https://github.com/oxc-project/tsgolint/issues/1318)); also `no-meaningless-void-operator` and `require-await` ([#1366](https://github.com/oxc-project/tsgolint/issues/1366)).
  - False positives in `no-deprecated` ([#1566](https://github.com/oxc-project/tsgolint/issues/1566)) and a panic in `no-misused-promises` ([#1564](https://github.com/oxc-project/tsgolint/issues/1564)), both filed this week.
  - Memory: an OOM on a large monorepo ([#1300](https://github.com/oxc-project/tsgolint/issues/1300)).

  Most hits are on large monorepos or rare type shapes; a generated repo starts small. The `prefer-optional-chain` cluster is why the proposed config leaves that rule off.
- **tsrs** claims "up to 5× faster than tsgolint … with about 70% less memory" and says it is used at "Cloudflare, Owner.com, and OpenAI" ([announcement](https://oxc.rs/blog/2026-11-17-faster-type-aware-linting-with-tsrs.html)). Those are vendor benchmarks, and it is a release candidate, so it is not for the default.

### Prettier

Oxlint enables only the `correctness` category by default (`oxlint --help` for 1.95.0 lists "`correctness` - Code that is outright wrong or useless (default)"), and has no layout rules of the kind eslint-config-prettier exists to switch off. I checked eslint-config-prettier's 359 rules against Oxlint's registry. 5 exist: `curly` and `unicorn/empty-brace-spaces`, `unicorn/no-nested-ternary` and `unicorn/number-literal-case` (all `style`), and `no-unexpected-multiline` (`suspicious`). None is on by default or in the proposed config. **No eslint-config-prettier equivalent is needed**, as long as the config doesn't turn on the `style` or `suspicious` categories wholesale. If it ever does, it should switch those 5 off. Oxc's docs don't discuss Prettier for the linter at all.

### Editor, fixes and CI output

- **Editors.** All integrations run `oxlint --lsp` from the local install ([editors](https://oxc.rs/docs/guide/usage/linter/editors.html)). VS Code/Cursor use the `oxc.oxc-vscode` extension, which supports `source.fixAll.oxc` on save and type-aware linting through the root config's `options.typeAware`, provided `oxlint-tsgolint` (or `tsrs`) is installed. Zed, JetBrains and Neovim plugins exist; the page doesn't say whether type-aware works there. The template ships no `.vscode/` folder, so nothing changes.
- **`--fix`.** Of the 204 rules the proposed config ends up enabling, Oxlint's registry marks 48 with an autofix (some "dangerous", applied only with `--fix-dangerously`), 41 with suggestions only, 7 "pending" and 108 with none. Given the tsgolint autofix bugs above, agents should run `tsc` after `oxlint --fix`. The `typecheck` step already does that in CI.
- **CI.** Oxlint "enables better warning/error annotations automatically in GitHub Actions" ([CI](https://oxc.rs/docs/guide/usage/linter/ci.html)). Central [`typescript.yml`](https://github.com/ZeleMate/workflows/blob/main/.github/workflows/typescript.yml) runs `pnpm run lint`, and the central spec lists `ts_linter` among the answers "CI never reads", so **the default switch needs no central change**.
- **Ignores.** Oxlint honours `.gitignore` during traversal, but the [ignore docs](https://oxc.rs/docs/guide/usage/linter/ignore-files.html) don't say `node_modules` is ignored by default. In a scratch directory with no `.gitignore` and no git repo, `oxlint .` walked into `node_modules/.pnpm` (1,612 files). Inside a git repo whose root `.gitignore` has `node_modules/`, which the template writes, it skipped them, including from a nested `typescript/` folder. Adding `node_modules/` to `ignorePatterns` would be cheap insurance.

### Escape hatch

- Oxlint's [JS plugins](https://oxc.rs/docs/guide/usage/linter/js-plugins.html) "are currently in alpha". They cover "Almost the entirety of ESLint's plugin API" but not custom parsers (Svelte, Vue, Angular) and not "Lint rules that depend on TypeScript type-awareness", and they sit outside semver.
- typescript-eslint's own FAQ says "Oxlint supports most of typescript-eslint's type-aware rules" and suggests "dual linting", with ESLint alongside a native linter, for anything missing ([General FAQ](https://github.com/typescript-eslint/typescript-eslint/blob/main/docs/troubleshooting/faqs/General.mdx)). Oxlint's [migration guide](https://oxc.rs/docs/guide/usage/linter/migrate-from-eslint.html) describes the same setup with `eslint-plugin-oxlint`.
- So keep `ts_linter: eslint` as a supported choice for repos that need ESLint-only plugins, or a typescript-eslint behaviour Oxlint diverges from.

### Oxfmt (out of scope)

`oxfmt` is at 0.81.0 (pre-1.0) with trusted publishing. Its [docs](https://oxc.rs/docs/guide/usage/formatter.html) carry no status label and claim "about 99% of files match Prettier's output exactly", with recorded divergences. It is not part of this decision; Prettier stays.

## Verdict

**Yes, with conditions.** On security Oxlint is ahead: 5 packages instead of 98, provenance and trusted publishing on every package so pnpm's `trustPolicy` guards the linter, no install scripts, SHA-pinned release workflows. Against that stand a single npm publisher account, a token publish as recent as April, and a type-aware engine maintained mostly by one person. On quality, the proposed config reproduces 139 of the 140 rules the template runs today with the same options, the two type-aware rules Oxlint lacks are in neither preset, and it unblocks TypeScript 7, which typescript-eslint can't use yet. The costs are type-aware linting outside semver, a known set of accuracy issues, and three rules that are still nursery.

Conditions:

1. **Ship a real config, not the bare default.** Write the `.oxlintrc.json` below into the TypeScript folder when `ts_linter == 'oxlint'`. It reproduces today's ESLint rule set and adds Oxlint's correctness category and the Vitest plugin. Running Oxlint with no config, as the current option does, is not a substitute for ESLint.
2. **Add `oxlint-tsgolint`** and turn on `options.typeAware` in the config, so `pnpm run lint`, editors and agents all lint type-aware without a CLI flag. Do **not** add `tsrs` (a prerelease, and installing it silently switches the backend).
3. **Keep `typecheck` (`tsc --noEmit`) as its own script and CI step.** Don't use `--type-check` in its place.
4. **Keep `eslint` as a non-default choice**, with its config unchanged, as the escape hatch. A changed default only affects newly generated repos (see Not verified).
5. **Accept the semver exposure, and say so in `docs/dependencies.md`.** Oxlint and oxlint-tsgolint update together in the npm minor/patch group. A red group PR after an Oxlint bump means a new or changed rule: fix the code, or turn the rule off with a comment and a link to the upstream issue.
6. **Leave `typescript/prefer-optional-chain` off** until its open divergence and fix issues close. Keep the two other nursery rules on, since `no-unnecessary-condition` is central to `strictTypeChecked`, and drop them to `off` if they misfire.
7. **No pre-commit mirror.** CI's `pnpm run lint` stays the gate. If a local hook is wanted later, use a `repo: local` hook running `pnpm exec oxlint`, and add its id to `repo-lint`'s `skip-hooks`.
8. **Keep the template's `tsconfig.json` TypeScript 7-clean** (no `baseUrl`, nothing deprecated in 6.0). It already is.

Package changes for the `oxlint` branch of `package.json.jinja`:

```json
"lint": "oxlint --deny-warnings .",
```

```json
"oxlint": "^1.95.0",
"oxlint-tsgolint": "^7.0.2008",
```

(Floors that are already past the 7-day cooldown and satisfy Oxlint 1.95's peer range. Re-check both on the day of the change.) `typescript` stays `^6.0.0` for `tsc` until a separate TypeScript 7 decision.

`pnpm-workspace.yaml`: **`onlyBuiltDependencies: []` does not change.** The `minimatch` override can be removed for both linters (see Dependency footprint). `osv-scanner.toml`'s `cross-spawn` entries can go once the lock resolves `cross-spawn >= 7.1.0`, which a fresh ESLint install now does.

Proposed `.oxlintrc.json`. The core rules are `js.configs.recommended` minus what typescript-eslint turns off for TS files. They are listed explicitly, although `correctness` already covers most of them, so a category change upstream can't drop them. The `typescript/` rules are `strictTypeChecked` + `stylisticTypeChecked` with the presets' options. I ran it on the template's files with oxlint 1.95.0 and oxlint-tsgolint 7.0.2009, and it passed. It drops the migrator's `**/*.js` override because the template ships no JavaScript files. A repo that adds some should re-run `npx @oxlint/migrate --type-aware` or add an override that turns the type-aware rules off for `**/*.{js,mjs,cjs}`.

```json
{
  "$schema": "./node_modules/oxlint/configuration_schema.json",
  "plugins": ["typescript", "unicorn", "oxc", "vitest"],
  "categories": {"correctness": "error"},
  "options": {"typeAware": true, "reportUnusedDisableDirectives": "error"},
  "ignorePatterns": ["dist/", "coverage/", "**/.venv/", ".github/"],
  "rules": {
    "for-direction": "error",
    "no-array-constructor": "error",
    "no-async-promise-executor": "error",
    "no-case-declarations": "error",
    "no-compare-neg-zero": "error",
    "no-cond-assign": "error",
    "no-constant-binary-expression": "error",
    "no-constant-condition": "error",
    "no-control-regex": "error",
    "no-debugger": "error",
    "no-delete-var": "error",
    "no-dupe-else-if": "error",
    "no-duplicate-case": "error",
    "no-empty": "error",
    "no-empty-character-class": "error",
    "no-empty-function": "error",
    "no-empty-pattern": "error",
    "no-empty-static-block": "error",
    "no-ex-assign": "error",
    "no-extra-boolean-cast": "error",
    "no-fallthrough": "error",
    "no-global-assign": "error",
    "no-invalid-regexp": "error",
    "no-irregular-whitespace": "error",
    "no-loss-of-precision": "error",
    "no-misleading-character-class": "error",
    "no-nonoctal-decimal-escape": "error",
    "no-prototype-builtins": "error",
    "no-regex-spaces": "error",
    "no-self-assign": "error",
    "no-shadow-restricted-names": "error",
    "no-sparse-arrays": "error",
    "no-unassigned-vars": "error",
    "no-unsafe-finally": "error",
    "no-unsafe-optional-chaining": "error",
    "no-unused-expressions": "error",
    "no-unused-labels": "error",
    "no-unused-private-class-members": "error",
    "no-unused-vars": "error",
    "no-useless-assignment": "error",
    "no-useless-backreference": "error",
    "no-useless-catch": "error",
    "no-useless-constructor": "error",
    "no-useless-escape": "error",
    "no-var": "error",
    "prefer-const": "error",
    "prefer-rest-params": "error",
    "prefer-spread": "error",
    "preserve-caught-error": "error",
    "require-yield": "error",
    "use-isnan": "error",
    "valid-typeof": "error",
    "typescript/adjacent-overload-signatures": "error",
    "typescript/array-type": "error",
    "typescript/await-thenable": "error",
    "typescript/ban-ts-comment": ["error", {"minimumDescriptionLength": 10}],
    "typescript/ban-tslint-comment": "error",
    "typescript/class-literal-property-style": "error",
    "typescript/consistent-generic-constructors": "error",
    "typescript/consistent-indexed-object-style": "error",
    "typescript/consistent-type-assertions": "error",
    "typescript/consistent-type-definitions": "error",
    "typescript/dot-notation": "error",
    "typescript/no-array-delete": "error",
    "typescript/no-base-to-string": "error",
    "typescript/no-confusing-non-null-assertion": "error",
    "typescript/no-confusing-void-expression": "error",
    "typescript/no-deprecated": "error",
    "typescript/no-duplicate-enum-values": "error",
    "typescript/no-duplicate-type-constituents": "error",
    "typescript/no-dynamic-delete": "error",
    "typescript/no-empty-object-type": "error",
    "typescript/no-explicit-any": "error",
    "typescript/no-extra-non-null-assertion": "error",
    "typescript/no-extraneous-class": "error",
    "typescript/no-floating-promises": "error",
    "typescript/no-for-in-array": "error",
    "typescript/no-generated-empty-object-type": "error",
    "typescript/no-implied-eval": "error",
    "typescript/no-inferrable-types": "error",
    "typescript/no-invalid-void-type": "error",
    "typescript/no-meaningless-void-operator": "error",
    "typescript/no-misused-new": "error",
    "typescript/no-misused-promises": "error",
    "typescript/no-misused-spread": "error",
    "typescript/no-mixed-enums": "error",
    "typescript/no-namespace": "error",
    "typescript/no-non-null-asserted-nullish-coalescing": "error",
    "typescript/no-non-null-asserted-optional-chain": "error",
    "typescript/no-non-null-assertion": "error",
    "typescript/no-redundant-type-constituents": "error",
    "typescript/no-require-imports": "error",
    "typescript/no-this-alias": "error",
    "typescript/no-unnecessary-boolean-literal-compare": "error",
    "typescript/no-unnecessary-condition": "error",
    "typescript/no-unnecessary-template-expression": "error",
    "typescript/no-unnecessary-type-arguments": "error",
    "typescript/no-unnecessary-type-assertion": "error",
    "typescript/no-unnecessary-type-constraint": "error",
    "typescript/no-unnecessary-type-conversion": "error",
    "typescript/no-unnecessary-type-parameters": "error",
    "typescript/no-unsafe-argument": "error",
    "typescript/no-unsafe-assignment": "error",
    "typescript/no-unsafe-call": "error",
    "typescript/no-unsafe-class-instance-assignment": "error",
    "typescript/no-unsafe-declaration-merging": "error",
    "typescript/no-unsafe-enum-assignment": "error",
    "typescript/no-unsafe-enum-comparison": "error",
    "typescript/no-unsafe-function-type": "error",
    "typescript/no-unsafe-member-access": "error",
    "typescript/no-unsafe-return": "error",
    "typescript/no-unsafe-unary-minus": "error",
    "typescript/no-useless-default-assignment": "error",
    "typescript/no-wrapper-object-types": "error",
    "typescript/non-nullable-type-assertion-style": "error",
    "typescript/only-throw-error": "error",
    "typescript/prefer-as-const": "error",
    "typescript/prefer-find": "error",
    "typescript/prefer-for-of": "error",
    "typescript/prefer-function-type": "error",
    "typescript/prefer-includes": "error",
    "typescript/prefer-literal-enum-member": "error",
    "typescript/prefer-namespace-keyword": "error",
    "typescript/prefer-nullish-coalescing": "error",
    "typescript/prefer-optional-chain": "off",
    "typescript/prefer-promise-reject-errors": "error",
    "typescript/prefer-reduce-type-parameter": "error",
    "typescript/prefer-regexp-exec": "error",
    "typescript/prefer-return-this-type": "error",
    "typescript/prefer-string-starts-ends-with": "error",
    "typescript/related-getter-setter-pairs": "error",
    "typescript/require-await": "error",
    "typescript/restrict-plus-operands": ["error", {"allowAny": false, "allowBoolean": false, "allowNullish": false, "allowNumberAndString": false, "allowRegExp": false}],
    "typescript/restrict-template-expressions": ["error", {"allowAny": false, "allowBoolean": false, "allowNever": false, "allowNullish": false, "allowNumber": false, "allowRegExp": false}],
    "typescript/return-await": ["error", "error-handling-correctness-only"],
    "typescript/triple-slash-reference": "error",
    "typescript/unbound-method": "error",
    "typescript/unified-signatures": "error",
    "typescript/use-unknown-in-catch-callback-variable": "error"
  }
}
```

With this config, `oxlint --print-config` shows 204 rules on. That is the 138 rules carried over from ESLint (139 mapped, minus `prefer-optional-chain`) plus 66 from the correctness category and the Vitest plugin: `oxc/*` bug patterns, a few `unicorn/*` correctness rules, `typescript/require-array-sort-compare`, `vitest/no-focused-tests` and similar, and core rules that `tsc` already covers (`getter-return`, `no-dupe-keys`, …). The duplicates are harmless.

Other files the change touches: `copier.yml` (`default: oxlint`, help text), `README.md` (two rows), `skills/repo-new/references/choosing-answers.md`, the `ts-ox`/default scenarios in `scripts/test-template.sh` (keep one ESLint scenario), and `docs/dependencies.md` for condition 5. Nothing in ZeleMate/workflows changes.

## What was and wasn't verified

Verified from primary sources or by running the tools: npm distribution, platform selection and the absence of install scripts for oxlint, oxlint-tsgolint and tsrs; trusted publishing and provenance per package, and trust history across all versions (registry JSON); the oxlint 1.61.1 token publish; both release workflows (source); the security page and org `SECURITY.md`; no GitHub advisories for oxlint or tsgolint; commit authorship and release cadence (GitHub API, registry); dependency counts (scratch installs); the staleness of the `minimatch` and `cross-spawn` workarounds; the mirrors-oxlint hook definition; the versioning page's semver exclusions; rule parity (140 resolved ESLint rules against Oxlint's registry, plus `@oxlint/migrate`); the same findings from both linters on two probe files; tsgolint's missing rules; typescript-eslint's `<6.1.0` TypeScript cap and its TS 7 backend status (package metadata, issues); `--type-check` not replacing `tsc` (docs and a run); the Prettier overlap (eslint-config-prettier's rule list against Oxlint's registry); the proposed config passing on the template's files.

Not verified:

- Which Oxc maintainers VoidZero employs; the team page lists no employers.
- Whether `oxlint` ignores `node_modules` by default. The docs are silent, and outside a git repo it did not.
- Type-aware performance, memory use and nondeterminism on a large codebase. I only linted the template's starter files and probes.
- Whether tsgolint (TypeScript 7.0.2 checker) and `tsc` 6.0.3 disagree in ways that matter on real code.
- The exact type-aware rule count: the docs say 60 of 62, tsgolint's README 61 of 63 in its headline and 62 ticked in its list, and Oxlint 1.95.0's registry 62.
- Editor type-aware linting and GitHub Actions annotations. Both are documented; I didn't run either.
- A comparison of ESLint's autofix coverage with Oxlint's.
- How tsgolint's patched `typescript-go` differs from upstream.
- tsrs and tsgolint benchmark figures (vendor benchmarks, not reproduced).
- That changing a Copier question's default leaves existing repos on their recorded answer on `copier update`. This is Copier's documented answers-file behaviour, but I didn't re-check it for this note.
