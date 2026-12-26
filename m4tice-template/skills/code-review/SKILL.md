---
name: code-review
description: Perform a structured code review using the bundled checklist and style helper script.
---

# Code Review

Follow this workflow when asked to review code changes:

1. Read `references/checklist.md` for the review criteria.
2. Optionally run `scripts/check_style.py <file>` to flag common formatting or TODO issues.
3. Report findings grouped by severity (**Blocker**, **Suggestion**, **Nit**) with file paths and concrete fixes.
