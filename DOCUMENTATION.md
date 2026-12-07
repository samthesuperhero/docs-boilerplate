# Public developer-facing API documentation standard

> Binding for {{PROJECT_NAME}}, all code examples in this docset, and projects derived from it. The goal is useful human documentation, not docstring-shaped noise.

## 1. Public surface

Document every interface a developer can reasonably consume now or later:

- public modules and package exports;
- module-level functions;
- classes, constructors, public instance methods, `staticmethod`, and `classmethod`;
- properties, dataclasses and their fields, protocols, typed aliases, enums, and public constants;
- public exceptions and error codes;
- async functions, generators, iterators, context managers, and task/resource ownership APIs;
- HTTP/WebSocket/broker endpoints and messages, schemas, database repositories, and operator CLIs.

A name without a leading underscore is public unless the package deliberately defines a narrower public export surface. Anything re-exported through `__all__` or documented for consumers is public regardless of where implemented. Use private names for implementation details. Promoting a helper to public requires complete documentation in the same change.

Private helpers need documentation for non-obvious invariants, algorithms, safety, or recovery, but do not require mechanical Args/Returns sections.

## 2. Style and enforcement

Use complete type hints and PEP 257-compatible Google-style docstrings. This is the docset's sole authoritative Ruff lint configuration; `BACKEND.md` and instantiated projects copy this exact block rather than maintaining another policy:

```toml
[tool.ruff]
target-version = "py313"

[tool.ruff.lint]
extend-select = ["D"]
extend-ignore = ["E501", "W505"]

[tool.ruff.lint.pydocstyle]
convention = "google"
```

Missing/malformed public docs within Ruff's static Python coverage are lint failures, not casual suppressions. A narrow exception requires a recorded rationale. A deliberately undocumented public function must fail the lint regression test.

Ruff's `D` rules do not prove complete public-export coverage or semantic quality, and they do not document every dataclass field, schema property, repository consistency rule, or CLI behavior. Those categories require the explicit semantic review/test checklist below; a field with a docstring but an unexplained unit fails that review even when Ruff passes. Reviewers also reject vacuous docstrings and examples that contradict real behavior.

## 3. No line-length rule

There is no required, preferred, target, minimum, or maximum line length for Python code, strings, comments, docstrings, or documentation.

- Do not configure Ruff `line-length` or an equivalent formatter/editor width.
- Ruff E501 and W505 remain disabled. Disable equivalent rules in every additional linter.
- Do not request wrapping in review because a line is “too long.”
- Long SQL, JSON, URLs, regexes, prompts, protocol examples, text, and ordinary code lines need no `# noqa`, implicit concatenation, backslash continuation, or artificial helper variables for width.
- Split code/strings only when it improves readability or semantics. A formatter must not change string contents or intended newlines.
- Do not reintroduce a width rule through another tool, editor setting, formatter profile, or style-guide sentence.

Other correctness, import, async, bug-risk, and documentation lint rules remain enforceable.

## 4. Required semantic content

For every public API, explain applicable items rather than repeating names:

### Purpose and contract

- What responsibility it fulfills and when a caller should use it.
- Important invariants, prerequisites, and relationships to other APIs.
- Whether it is idempotent, deterministic, pure, stateful, or destructive.
- References to the human-readable protocol/architecture contract where relevant.

### Inputs

Use `Args:` to explain each parameter’s meaning, accepted values/ranges/units, encoding, timezone, ownership, defaults, validation, and null/empty behavior. Type annotations describe types; the docstring describes semantics. State whether mutable inputs are retained or modified.

### Outputs

Use `Returns:` or `Yields:` for shape/meaning, ordering, units, null/empty behavior, ownership/lifetime, and whether the result is a snapshot/live object. For a discriminator/result union, explain every branch and how success is determined.

### Errors and partial failure

Use `Raises:` for public exceptions and when callers should catch them. Document validation versus dependency versus conflict failures, retry safety, timeout/cancellation effects, partial results, cleanup, and recovery. Do not list impossible implementation-only exceptions mechanically.

### Side effects and lifecycle

Document I/O, writes, logging of sensitive data, task spawning, retries, state transitions, and external mutations. Classes explain invariants, mutability, thread/task safety, reentrancy, resource ownership, and required start/stop/close/context-manager behavior. Public constants and dataclass fields include units/defaults/compatibility meaning.

### Async behavior

State what is awaited, whether work starts eagerly, cancellation and timeout semantics, task ownership, concurrency/reentrancy, backpressure, blocking/offload behavior, and shutdown expectations. An async function docstring must not leave callers guessing whether cancellation leaves durable work running.

## 5. Concise compliant example

```python
async def load_snapshot(resource_id: str, *, allow_stale: bool = False) -> dict:
    """Load the latest observed snapshot for a permitted resource.

    The function reads only the observed-state store; it never substitutes desired
    state. A missing resource and a resource outside the caller's grant deliberately
    produce the same error to avoid disclosing existence.

    Args:
        resource_id: Stable public resource identifier. It is matched exactly and
            must already have been resolved through the caller's permission set.
        allow_stale: If True, return the last-known snapshot after its freshness
            deadline and include ``stale: true``. If False, raise ``SnapshotStale``.

    Returns:
        A detached dictionary containing the snapshot and its observation metadata.
        Mutating the result does not alter the store. No credential-only fields are
        included.

    Raises:
        UnknownResource: If the identifier is unknown or not permitted.
        SnapshotStale: If only stale data exists and ``allow_stale`` is False.
        StoreUnavailable: If the store cannot complete a bounded read. No deletion
            or empty snapshot is inferred from this failure.
    """
```

The body is intentionally omitted in this documentation example; real implementations must match every statement. Long string literals anywhere in the body require no width wrapping.

## 6. Category-specific expectations

- **Class:** responsibility, invariants, lifecycle, ownership, concurrency, and an `Attributes:` section for public state.
- **Constructor:** either class or `__init__` documents all initialization inputs consistently with Google convention; avoid contradictory duplicates.
- **Method/staticmethod/classmethod:** complete Args/Returns/Yields/Raises as applicable, including side effects and class-state access.
- **Property:** returned state, freshness, computation/I/O cost, mutation, and errors.
- **Dataclass:** purpose plus every field’s meaning/default/unit; do not rely on constructor signature alone.
- **Protocol/abstract interface:** caller/callee guarantees, required invariants, and implementation constraints.
- **Exception:** meaning, safe handling/recovery, and public metadata.
- **Enum/constant/type alias:** semantics, units, wire stability, and compatibility constraints.
- **CLI:** purpose, read/write scope, privileges, flags, input/output, exit codes, disconnect/resume, and examples.

## 7. Protocol and API documentation

Public HTTP, WebSocket, RabbitMQ, and schema APIs require more than code docstrings:

- Endpoint/message purpose, authentication/authorization, version, and lifecycle.
- Inputs/outputs, field semantics, null/absence, defaults, ordering, errors, and examples.
- Retry/idempotency, timeout, cancellation, partial failure, and backward compatibility.
- Links between typed code and canonical human/machine contracts in [CONTRACTS.md](CONTRACTS.md).

Operator CLIs and database repositories are developer APIs too. Document query/transaction assumptions, returned record shape, connection ownership, and consistency guarantees.

## 8. Examples and accuracy

Nontrivial public APIs should include a short realistic example showing normal use and important edge/error behavior. Examples must not contain real credentials. Keep them executable/tested with `doctest` or the project’s existing test mechanism where practical; do not add a documentation framework solely for that purpose.

Update docstrings, contract docs, and examples in the same change as behavior. After refactors, sweep for stale descriptions. Generated API reference is optional, but if enabled it must be built from canonical source and checked for broken references.

## 9. Review test

A reviewer should be able to call the API correctly without reading its private implementation. Reject:

- “Does what it says” or name-restating docstrings;
- undocumented parameters/return branches/errors;
- hidden mutation, retries, task spawning, or resource ownership;
- absence/null/false ambiguity;
- stale examples or behavior contradictions;
- undocumented newly exported names;
- width-driven string/code damage.

The completion gate is semantic documentation plus Ruff pydocstyle/test evidence for every new or changed public API.
