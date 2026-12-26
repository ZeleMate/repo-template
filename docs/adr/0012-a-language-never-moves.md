---
status: accepted
---

# A language never moves

A new answer, `root_language`, records which managed language sits at the repo root. Every other one has its own folder. `copier update` works the answer out from the repo's previous answers, so a language that is added or removed never moves the ones that stay.

Until v3.0.1 the layout followed from the number of languages: one was at the root, several had a folder each. So adding Rust to a TypeScript repo moved TypeScript to `typescript/`. Copier can't move files. It wrote the template's own `package.json` in the new folder and deleted the one at the root, with the repo's dependencies in it and without a conflict. The repo's own source stayed at the root, where CI no longer looked. No lockfile was written either, so CI's frozen install would have failed.

This stood in the way of starting before the stack is settled. Of the nine generated repos, one was generated from scratch and eight were adopted later. The two newest projects on the account don't use the template, and both say they will once their TypeScript and Rust stack is decided.

## Considered options

- **Move the files in a migration.** Rejected: the template can't know which of a repo's own files belong to the language, or fix the paths inside them.
- **Give every language a folder, also a single one.** Rejected: a one-language repo is the common case and should look like any other repo in that language, and the existing ones would all have to move.
- **Refuse the update and ask for the answer.** Rejected as the normal route, because the previous answers already say where each language is. Only an explicit answer that would move one is refused.
- **Check in a `before` migration.** Doesn't work: Copier runs those before it has the new answers.
- **Write lockfiles in the copy tasks.** Rejected: on an update Copier runs tasks in its temporary renders too, so every lockfile change would show up in the merge.

## Consequences

- **A repo can start with no language** and add each one when it's known. The first goes at the root.
- **The root language keeps plain `v1.2.3` tags.** The others get `rust-v1.2.3`, or `go/v1.2.3` for Go. A commit that only touches another language's folder doesn't release the root language.
- **An update writes the lockfile of a language that has none,** and never touches one that exists. When the toolchain is missing it prints the command instead.
- **Repos with one language, or with a folder for each, render as before,** apart from the new line in `.copier-answers.yml` and `go/` in the TypeScript project's `.prettierignore`.
- **`.release-please-manifest.json` conflicts when a repo that has released adds a language.** The version bump and the new entry are on neighbouring lines. The `repo-template-update` skill says how to resolve it.
- **Templates ask where a language is, not how many there are.** `multi_lang` is gone.
- **Moving a language on purpose is manual work.** The template offers no answer for it.
