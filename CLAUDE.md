## Keep the repository in step with its kinds

When a kind, a field, a role or an output format is added, removed or changed, the
same pull request updates everything that describes it — never a follow-up:

- `README.md` (the status list and the kind count), `docs/format.md`, `docs/guide.md`
- generated files: `make docs` (`docs/cli.md`, reference docs), `make schema`
- `AGENTS.md` (its kind table and guidance), `llms.txt`, `CHANGELOG.md` (Unreleased)
- the gallery (`make gallery`, commit the result) and `docs/proposals/README.md`'s row

Before opening the PR, run `python3 .claude/skills/add-kind/scripts/audit_kind.py <kind>`
(exit 0 means every registration point and document names it), then grep the docs for
any other number or list the change made stale. The `add-kind` skill holds the procedure.

## Reviewing and merging

Every PR needs a review before it merges. CodeRabbit does not review this repo on its
own (fewer than 10 stars), so comment `@coderabbitai review` on each PR; the plan allows
about one review an hour. If it will not review, review the diff yourself. Merge only
when CI is green and one of those reviews is done.

Branch protection also requires a "CodeRabbit" status check, which posts only when
CodeRabbit reviews. When our own review stands in for it, that check stays missing and
blocks the merge: ask the owner to merge.

<!-- claude-arsenal: auto-managed -->
## Automatic session protocol

**Spawned by another session with a task assigned?** Skip to it: implement, run the
gate, and let `claude-arsenal/bin/open_task_pr.sh` push. If it prints `branch:<name>`,
return that line and stop. Never claim or release.

Otherwise, every session, without waiting to be asked, run the session-start protocol
below (`session_start.sh`, then `task_select.py`). Handover: `arsenal/session/handover.md`.
Specs and plans: `status/specification.md`, `status/plan.md` (a workspace's at
`arsenal/project/<ws>/`), also for another plugin's brainstorming or planning skill.

@claude-arsenal/AGENTS.md
<!-- /claude-arsenal: auto-managed -->
