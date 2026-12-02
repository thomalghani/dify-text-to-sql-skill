# dify-workflow-architect

Cursor / agent **skill** for designing, auditing, and fixing [Dify](https://dify.ai) Chatflows and Workflows — including production Text-to-SQL / SQL-to-Text pipelines.

## Install

Copy or clone this repo into your skills directory under the skill name:

```bash
# Personal (Cursor)
mkdir -p ~/.cursor/skills
cp -R /path/to/dify-text-to-sql ~/.cursor/skills/dify-workflow-architect

# Or Claude-style path if you use it
mkdir -p ~/.claude/skills
cp -R /path/to/dify-text-to-sql ~/.claude/skills/dify-workflow-architect
```

Project-scoped alternative: `.cursor/skills/dify-workflow-architect/` inside a repo.

The agent loads [`SKILL.md`](SKILL.md) when you mention Dify, Chatflow, Workflow, DSL, or Text-to-SQL.

## Layout

```text
SKILL.md                          # Core architect instructions
references/
  dify-nodes-and-variables.md     # Nodes, {{#...#}} vars, errors, sandbox
  workflow-patterns.md            # RAG, routing, loops, clarification
  dsl-audit.md                    # DSL field map + audit report template
  text-to-sql.md                  # 6-stage pipeline, security, eval
  prompting-patterns.md           # SQL / summary prompt templates
templates/
  schema-kb-template.md           # Per-table KB document shape
scripts/
  sql_guardrail.py                # Dify Code-node read-only SQL guardrail
  test_sql_guardrail.py           # stdlib unittest
```

## Guardrail tests

stdlib only — no extra deps:

```bash
python3 scripts/test_sql_guardrail.py
```

Paste `scripts/sql_guardrail.py` into a Dify **Code** node. Call:

```python
main(sql_query=..., dialect="postgres", max_limit=100)
```

Supported dialects: `postgres`, `mysql`, `mssql`, `clickhouse`, `bigquery`, `snowflake`, `oracle`.

**Important:** the guardrail is defense-in-depth. Always use a **read-only DB role**, statement timeout, and server-side tenant filters.

## What this skill expects from the agent

Designs and audits should return: summary, node table, Mermaid graph, variable map, error-handling plan, and open questions (see `SKILL.md`).
