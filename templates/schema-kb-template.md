# Schema Documentation Template for Dify Knowledge Base

Store each table or SQL View as a **separate document/chunk** in Dify's Knowledge Base
so Knowledge Retrieval can perform accurate Schema Linking.

Copy one document per table/view. Keep each document focused; do not bundle an entire
warehouse into one file.

---

## Table / View Name: `vw_sales_summary`
**Type:** SQL View (Preferred for AI queries)  
**Grain / Primary Key:** one row per `order_id`  
**Primary time column:** `order_date`  
**Business Purpose:** Consolidated daily sales transactions with net revenue pre-calculated. Use this view for all revenue, order volume, and customer purchasing questions.  
**Synonyms / User phrasing:** sales, revenue, GMV, orders, transaksi, omzet  
**Do not use for:** inventory on-hand, marketing attribution, customer PII lookups beyond segment

### Columns
| Column Name | Data Type | Description & Business Meaning | Allowed Values / Format | PII |
| :--- | :--- | :--- | :--- | :--- |
| `order_id` | VARCHAR | Unique order identifier | e.g., `ORD-2026-0001` | No |
| `customer_id` | VARCHAR | Customer key (joins to `dim_customers`) | e.g., `CUS-10042` | Yes (quasi-id) |
| `order_date` | DATE | Transaction date in the business timezone | `YYYY-MM-DD` | No |
| `status` | VARCHAR | Final order status | `PAID`, `PENDING`, `CANCELLED`, `REFUNDED` | No |
| `net_revenue` | NUMERIC | `gross_amount - discount_amount` (IDR) | Positive decimal | No |
| `customer_segment` | VARCHAR | Customer tier | `RETAIL`, `WHOLESALE`, `VIP` | No |

### Join Relationships
- Joins to `dim_customers` on `vw_sales_summary.customer_id = dim_customers.id`.

### Sample Rows (`LIMIT 3`)
Use synthetic or anonymized values only — never paste real PII into the Knowledge Base.

```json
[
  {"order_id": "ORD-2026-0001", "customer_id": "CUS-10042", "order_date": "2026-01-15", "status": "PAID", "net_revenue": 450000, "customer_segment": "RETAIL"},
  {"order_id": "ORD-2026-0002", "customer_id": "CUS-10099", "order_date": "2026-01-15", "status": "CANCELLED", "net_revenue": 0, "customer_segment": "VIP"},
  {"order_id": "ORD-2026-0003", "customer_id": "CUS-10007", "order_date": "2026-01-16", "status": "PAID", "net_revenue": 1250000, "customer_segment": "WHOLESALE"}
]
```

---

## Dify Knowledge Base settings (recommended)

1. **One document per table/view** — upload separately or split with a clear separator.
2. **Chunking** — prefer **custom separator** between documents so a single table is never
   split mid-columns. If using automatic chunking, raise chunk size enough to hold one
   full table doc and disable oversplitting when possible.
3. **Indexing** — High Quality / embedding model suited to your language (ID+EN mixed OK).
4. **Retrieval** — **Hybrid** search + **rerank** when available; Top-K **3–5** for schema linking.
5. **Metadata** (if supported) — `object_type=view|table`, `domain=sales`, `has_pii=true|false`
   for filtered retrieval.
6. **Few-shot KB** — keep a **separate** Knowledge Base for `(question, sql)` pairs so schema
   hits are not diluted by examples (or use metadata filters).
7. **Refresh process** — when Views change, update the doc and re-index; treat schema drift
   as a release checklist item.
