# Dify Nodes & Variables Cheat Sheet

Load when designing graphs, wiring variables, or debugging "variable not found" issues.

## App types

| | Workflow | Chatflow |
| :--- | :--- | :--- |
| Purpose | Stateless automation | Multi-turn chat |
| Entry | Start (user inputs) | Start + user message |
| Exit | **End** node(s) | **Answer** node(s) |
| Memory | None (pass everything via edges) | **Conversation Variables** |
| Typical trigger | API / schedule / webhook | Web app / API chat |

## Variable syntax

Dify prompt/template references use:

```text
{{#node_id.variable_name#}}
```

Examples:

- User query (Chatflow): `{{#sys.query#}}`
- Conversation id: `{{#sys.conversation_id#}}`
- Env secret: `{{#env.DB_PASSWORD#}}`
- Upstream LLM text: `{{#llm_sql.text#}}` (exact output key depends on node)
- Conversation variable: `{{#conversation.last_sql#}}`

Notes:

- Plain `{{var}}` works only where Jinja2 templating is explicitly enabled (Template node / some Code contexts). Prefer `{{#...#}}` in LLM prompts.
- Node ids in the UI are often human labels; in DSL they are UUIDs. When writing DSL, use the UUID from `workflow.graph.nodes[].id`.
- Always confirm the output key in the node’s output panel (`text`, `json`, `result`, `output`, etc.).

## System variables

| Variable | Workflow | Chatflow | Meaning |
| :--- | :---: | :---: | :--- |
| `sys.query` | | yes | Latest user message |
| `sys.files` | yes* | yes | Uploaded files (*if Start accepts files) |
| `sys.user_id` | yes | yes | End-user id |
| `sys.app_id` | yes | yes | App id |
| `sys.workflow_id` | yes | yes | Workflow id |
| `sys.workflow_run_id` | yes | yes | Run id |
| `sys.conversation_id` | | yes | Conversation id |
| `sys.dialogue_count` | | yes | Turn count |

Start-node custom inputs appear as `{{#start.input_name#}}` (name varies).

## Conversation Variables (Chatflow only)

Use for cross-turn state:

- `last_sql`, `last_result_summary`, `user_timezone`, `clarification_pending`
- Types: string, number, object, array — match what you write from Code / Variable Assigner
- Update via **Variable Assigner** (or nodes that support conversation writes in your Dify version)
- Do not store secrets in conversation variables (they are user-session scoped and may appear in logs)

## Environment Variables

- Store API keys, DB DSNs, model base URLs
- Mark sensitive values as **secret**
- Reference: `{{#env.MY_KEY#}}`
- Never commit secret values in DSL exports; re-bind after import

## Node cheat sheet

| Node | Use for | Tips |
| :--- | :--- | :--- |
| **LLM** | Generation, rewrite, SQL synthesis | Enable **Structured Output** when schema-stable; set temp `0` for SQL if model honors it |
| **Knowledge Retrieval** | Schema docs, few-shots, RAG passages | Top-K small (3–5 schemas); prefer hybrid + rerank |
| **Question Classifier** | Intent / ambiguity routing | Cheap model; classes must be exhaustive (`other`) |
| **Parameter Extractor** | Typed fields from free text | Fallback when Structured Output unsupported |
| **IF / ELSE** | Branch on status, scores, flags | Compare JSON fields via Code prep if needed |
| **Code** | Guardrails, date/time, result shaping | **stdlib only** in default sandbox — no `psycopg2`/`sqlalchemy` |
| **HTTP Request** | Call query APIs / webhooks | Fail Branch + timeout; auth via env vars |
| **Loop** | Bounded self-correction | Set **max iterations** (2–3 for SQL fix); use loop variables |
| **Iteration** | Map over arrays | Not a substitute for Loop retry |
| **Variable Aggregator** | Merge parallel branch outputs | Align types |
| **Template** | Format markdown / Jinja2 strings | Good for SQL-to-text context packing |
| **Agent** | Tool-using reasoner | Prefer explicit graphs for production Text-to-SQL |
| **Answer** / **End** | User-visible output / workflow return | Stream from Answer when possible |
| **Variable Assigner** | Write conversation vars | Chatflow memory |

## Error-handling modes

On HTTP / Code / LLM (version-dependent):

| Mode | Behavior | Use when |
| :--- | :--- | :--- |
| **None** | Fail the run | Dev only |
| **Default Value** | Continue with fallback | Soft-optional steps |
| **Fail Branch** | Dedicated edge | Retries, user messaging, compensation |

Always bound retries: Loop max 2–3, or IF + counter conversation/loop variable.

## Structured Output fallback

Order of preference:

1. LLM **Structured Output** / JSON schema (strict if provider supports it)
2. **Parameter Extractor** node on the LLM text
3. Code node: `json.loads` after stripping fences; on failure → Fail Branch

Reasoning models may ignore temperature; still enforce schema via (1) or (2).

## Code node sandbox limits

- Python: standard library only (default Dify sandbox)
- No outbound DB drivers unless the deployment explicitly allows them
- For SQL execution prefer: **HTTP Request → internal query API**, or a **Dify plugin** / external tool with credentials in env
- Entry pattern:

```python
def main(arg1: str, arg2: int = 100) -> dict:
    return {"result": arg1, "ok": True}
```

Return JSON-serializable dicts only. Keep functions pure and side-effect free when possible.
