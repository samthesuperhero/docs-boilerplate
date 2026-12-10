# Start a project from this docset

## Human quick start

Clone or pull this repository **outside** the product, in a checkout named `docs-boilerplate/`. Review and commit the intended kit revision before export. Use Bash on Linux with Git, tar and GNU diff. Set the two absolute paths below. The product directory must be a Git repository; the destination inside it must be new.

```bash
set -eu -o pipefail
master_checkout=/absolute/path/to/docs-boilerplate
product=/absolute/path/to/new-project
master_commit="$(git -C "$master_checkout" rev-parse --verify 'HEAD^{commit}')"
tree="$(git -C "$master_checkout" rev-parse "$master_commit:docs-boilerplate")"
test "$(git -C "$product" rev-parse --show-toplevel)" = "$(cd "$product" && pwd -P)"
mkdir "$product/docs-boilerplate"
git -C "$master_checkout" archive --format=tar "$tree" |
  tar -xf - -C "$product/docs-boilerplate"
printf 'Reviewed boilerplate commit: %s\n' "$master_commit"
```

Pass the printed full commit to the agent for `docs/DECISIONS.md` and the typed selection file. Then give it this directive:

```text
Boilerplate the project based on the docs-boilerplate/ docset. Start from the directives in `docs-boilerplate/README.md`, follow its workflow one step at a time without loading or applying the whole docset up front, and ask me to select project name, settings and optional features whenever you need my decisions.
```

Before the product commit, verify the snapshot in the same shell. Tree identity checks the entire staged inventory, blob contents and Git modes against the reviewed subtree. The reference export also detects extra ignored working files.

```bash
scratch="$(mktemp -d)"
mkdir "$scratch/reference"
git -C "$master_checkout" archive "$tree" | tar -xf - -C "$scratch/reference"
test -z "$(find "$product/docs-boilerplate" -name .git -print -quit)"
diff -qr --no-dereference "$scratch/reference" "$product/docs-boilerplate"
git -C "$product" add -- docs-boilerplate/
staged="$(git -C "$product" write-tree)"
test "$(git -C "$product" rev-parse "$staged:docs-boilerplate")" = "$tree"
```

After the product snapshot is committed, verify what a new user actually receives:

```bash
git clone --quiet --no-local "$product" "$scratch/product-clone"
test "$(git -C "$scratch/product-clone" rev-parse HEAD:docs-boilerplate)" = "$tree"
diff -qr --no-dereference "$scratch/reference" "$scratch/product-clone/docs-boilerplate"
test -z "$(find "$scratch/product-clone/docs-boilerplate" -name .git -print -quit)"
```

## Agent entry point

Follow these stages in order. Read a linked guide when its decision or task comes up. The exported master stays intact, including its templates, examples and optional guides.

1. **Understand the product.** Inspect the target repo and brief. Ask for the product name, stable service identifier, deliverable, first operation with an observable success condition, intended process layout, supported RHEL-family release(s), and settings relevant to that operation. Explain that one long-running backend deployment and lifecycle are fixed. Distinguish confirmed facts, proposed work and open questions.
2. **Select capabilities with the human.** Use the [selection guide](SELECTION.md) and [registry](boilerplate.toml). Present related decisions together with their tradeoffs. Obtain explicit answers before implementation. Ask follow-ups only for selected branches. If the harness cannot obtain a blocking answer, present the question and stop there.
3. **Instantiate product documentation.** Write `docs/selected.toml` and validate it. Derive `docs/PROFILE.md` using the profile template rules. Write a new root `README.md` for this product from scratch. Document its purpose, current implementation status and genuine setup, use and test commands. For a new repository label planned operations until they work. Write `docs/ARCHITECTURE.md`, `docs/OPERATIONS.md`, `docs/DECISIONS.md`, and only the optional product documents enabled by the registry. Give every open decision an owner or next question. Include the full reviewed master commit, selection rationale, and any deviations in the decision log.
4. **Build the first operation.** Follow [backend conventions](BACKEND.md), [lifecycle](LIFECYCLE.md), and the applicable capability guides linked from the selection guide. Wire the operation through its real entry point. Update product docs as behavior becomes verified.
5. **Verify and maintain.** Apply [acceptance checks](ACCEPTANCE.md). Create a short root `AGENTS.md` directing future agents to inspect product docs and selected values, consult relevant master guides during design, implementation, review and deployment, and propagate later feature changes into code, tests and docs. Revisit affected decisions with the human. Record deviations with scope and reason. A newer master snapshot is a deliberate reviewed upgrade: compare revisions, reconcile product selections and docs, then record the new commit.

The product owns its README, agent instructions, selected values, code and `docs/`. Examples in this kit describe contracts for implementation. Verify product behavior before claiming it in a product README or release report.
