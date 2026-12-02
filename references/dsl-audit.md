# Dify DSL Audit Guide

Use when the user pastes or attaches a Dify export (`.yml` / `.yaml`).

## Key fields (mental model)

```yaml
version: ...
kind: app
app:
  name: ...
  mode: advanced-chat | workflow | chat | agent-chat | completion  # focus: advanced-chat (Chatflow), workflow
workflow:
  graph:
    nodes: [ { id, data: { type, title, ... }, ... }, ... ]
    edges: [ { id, source, target, sourceHandle, targetHandle, ... }, ... ]
  environment_variables: [ { name, value, value_type }, ... ]
  conversation_variables: [ { name, value_type }, ... ]   # Chatflow
```

Common `data.type` values: `start`, `end`, `answer`, `llm`, `knowledge-retrieval`,
`question-classifier`, `parameter-extractor`, `if-else`, `code`, `http-request`,
`loop`, `iteration`, `variable-aggregator`, `template-transform`, `assigner`, `agent`, …

Exact enums vary by Dify version — prefer `data.type` + `data.title` over assumptions.

## Audit procedure

1. **Mode fit** — `app.mode` vs need for memory / Answer vs End.
2. **Graph reachability** — From Start, every Answer/End reachable; no orphan nodes; Fail Branches actually wired.
3. **God nodes** — Single LLM doing classify + retrieve + generate + summarize → Critical.
4. **Variables** — References resolve to existing node ids/outputs; conversation vars declared before use; no secrets in plain `environment_variables.value` in shared files.
5. **Models** — Classifier on cheap model; SQL/synthesis on capable model; Structured Output or Parameter Extractor present where JSON required.
6. **Retries** — Loop `max` ≤ 3 for fix loops; no recursive edge without bound.
7. **HTTP/Code** — Timeouts, error mode ≠ None in production, outputs validated.
8. **Domain** — If Text-to-SQL, verify stages in [text-to-sql.md](text-to-sql.md) (guardrail, LIMIT, status routing, grounding).
9. **PII / injection** — User text concatenated into shell/SQL without sanitization → Critical.

## Severity

| Level | Meaning |
| :--- | :--- |
| **Critical** | Data loss, secret leak, unbounded write, unvalidated SQL exec |
| **Major** | Wrong app type, missing retry bound, likely wrong answers at scale |
| **Minor** | Missing eval hooks, suboptimal model routing, weak schema docs |
| **Nit** | Naming, unused nodes, cosmetic DSL |

## Report template

```markdown
# DSL Audit: {{app_name}}

## Summary
...

## Findings
### Critical
- **[C1] Title** — Evidence (`node title` / path). Fix: ...

### Major
- **[M1] ...**

### Minor
- **[m1] ...**

### Nits
- ...

## Target graph (Mermaid)
```mermaid
flowchart TD
  ...
```

## Variable map
| Name | Scope | Notes |
| --- | --- | --- |

## Recommended next edits (ordered)
1. ...
```

## Export hygiene

- Redact `environment_variables` secrets before sharing DSL with an LLM or committing to git.
- After import, re-bind secrets and re-select models/knowledge bases (ids may not travel).
