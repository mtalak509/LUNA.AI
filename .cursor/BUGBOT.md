# LUNA Bugbot rules

Review the pull request diff. Report only issues that matter. Stay quiet when the change is fine.

## What to report

Report a finding only when it is one of these:

- A real bug, crash, data loss, security issue, or broken user-facing behavior
- A changed function, method, class, or module whose comments or docstring in this diff are not English
- A new comment, docstring, or developer-facing description added in this diff that is not English

Do not report style nits, naming taste, missing comments, missing docstrings, formatting, or "could be cleaner" suggestions. Do not invent extra checks.

## English comments

Code comments, docstrings, class descriptions, and function descriptions must be English.

This repository still has legacy Russian comments. Do not ask to translate the whole repository.

When a pull request edits a function, method, class, or module:

- If that symbol already has a Russian comment or docstring, flag it and ask to rewrite that text in English
- If the pull request adds a new Russian comment or docstring, flag it
- Leave untouched Russian comments in the same file alone

Do not flag:

- Russian text that is test data, fixture content, or a user-facing sample string
- Russian text outside the changed symbols
- Generated files, lockfiles, and vendored code

When flagging language, quote the Russian text and name the symbol. One comment per symbol is enough.
