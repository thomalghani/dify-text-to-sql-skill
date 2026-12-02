# Dify Workflow / Chatflow Patterns

Reusable graph shapes. Combine with [dify-nodes-and-variables.md](dify-nodes-and-variables.md).

## 1. RAG Chatflow (grounded Q&A)

```text
Start → (optional) Query Rewrite → Knowledge Retrieval → LLM (grounded) → Answer
```

Rules:

- Rewrite follow-ups into standalone questions before retrieval.
- Pass retrieved passages as the only evidence; instruct "say you don't know" on empty hits.
- Cap context size (top-K, chunk size); prefer hybrid search + rerank.
- Stream the Answer node.

## 2. Intent routing

```text
Start → Question Classifier → IF/ELSE (or multi-class edges)
          ├─ faq → Knowledge Retrieval → LLM → Answer
          ├─ analytics → Text-to-SQL subgraph → Answer
          └─ other → clarifying Answer
```

Use a cheap model. Keep class list short and include `other`. Log the chosen class for eval.

## 3. Query rewrite with memory (Chatflow)

Problem: "now split by region" needs prior turn context.

```text
Start → LLM Rewrite (reads sys.query + conversation summary / last_user_goal)
      → Variable Assigner (standalone_query)
      → downstream retrieval / SQL
```

Prompt the rewriter to emit one standalone question; store `standalone_query` and optionally `user_goal` as conversation variables.

## 4. Bounded self-correction Loop

```text
… → Generate → Validate/Execute → IF ok → continue
                              └─ fail → Loop body (max 2–3):
                                         LLM fix(failed, error) → Validate/Execute
```

Rules:

- Set Loop **maximum iterations** explicitly (2–3 for SQL).
- Feed `failed_output` + `error_message` only — not the entire chat history.
- On exhaustion → Answer with a safe apology + ask to rephrase (no partial unsafe side effects).

## 5. Parallel retrieve + aggregate

```text
           ┌→ Knowledge Retrieval (schemas) ─┐
Rewrite ───┤                                  ├→ Variable Aggregator → LLM
           └→ Knowledge Retrieval (examples) ─┘
```

Use when schema linking and few-shots are independent. Aggregator must preserve both payloads for the prompt.

## 6. Human-in-the-loop clarification

```text
Classifier / LLM status = NEED_CLARIFICATION
  → Answer (ask clarification_question)
  → (next turn) Start reads reply → resume pipeline
```

In Chatflow, set conversation flag `awaiting_clarification=true` and branch at Start/Classifier until cleared. Do not generate SQL while the flag is set.

## 7. HTTP tool call with Fail Branch

```text
LLM/Code prep → HTTP Request ─┬─ success → parse (Code) → …
                              └─ Fail Branch → (retry Loop or Answer error)
```

Always set timeout, map auth header from `env`, and never echo secrets in Answer.

## 8. Result shaping before LLM summary

```text
DB/API JSON → Code (table markdown, row_cap, is_truncated) → LLM SQL-to-Text → Answer
```

Prevents dumping huge JSON into the context window and enables accurate truncation notices.

## Anti-patterns

- Agent node with DB tool and no guardrail for production analytics.
- Unbounded Loop on HTTP 500s without backoff/max.
- Storing full DB result sets in conversation variables.
- Using Workflow when the product requirement is multi-turn clarification.
