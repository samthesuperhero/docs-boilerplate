# Git permissions

## Allowed without additional approval

- Modify files within this repository.
- Stage project changes.
- Create commits on the branch checked out
  at the beginning of the session.
- Push that branch to its corresponding
  upstream branch.

## Prohibited

- Switch or create branches.
- Modify any other branch.
- Push to any other branch or remote.
- Force-push.
- Delete branches or tags.
- Rewrite Git history.
- Modify Git configuration.

# Requirements for every boilerplate commit

## Bump the version

Every commit must update the repository-root `VERSION`, including commits that change only documentation, tests, configuration or maintenance files. Review the staged diff and apply the largest applicable bump once relative to the previous commit.

- **Major** for incompatible changes. Reset minor and patch to zero.
- **Minor** for new features or substantial compatible changes. Reset patch to zero.
- **Patch** for fixes and other small changes.

## Write a detailed commit message

Every commit must have a specific subject and a detailed multi-paragraph body.

- Explain the goal and describe each change by file or component, including its impact on the boilerplate and projects that use it.
- State the new version, justify the bump and describe any migration or deployment steps.
- Report checks performed and actual results, skipped checks and their reasons, and known limitations.
- Before committing, compare the message with the staged diff. Cover all staged changes and exclude unstaged work, secrets and sensitive output.
