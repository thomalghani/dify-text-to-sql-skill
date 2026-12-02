"""
Dify Code Node: SQL read-only guardrail (stdlib only).

Defense-in-depth only. Always also use a read-only DB role, statement timeout,
and (where available) a restricted connection that cannot write or call
dangerous functions. This script is NOT a substitute for DB-level permissions.
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

SUPPORTED_DIALECTS = (
    "postgres",
    "mysql",
    "mssql",
    "clickhouse",
    "bigquery",
    "snowflake",
    "oracle",
)

# Statement-level keywords that must never appear as top-level tokens.
# REPLACE is intentionally omitted: REPLACE() is a valid string function;
# MySQL REPLACE INTO is blocked via INTO after the keyword scan below.
FORBIDDEN_KEYWORDS = {
    "DROP",
    "DELETE",
    "UPDATE",
    "INSERT",
    "ALTER",
    "TRUNCATE",
    "CREATE",
    "GRANT",
    "REVOKE",
    "EXEC",
    "EXECUTE",
    "MERGE",
    "CALL",
    "COPY",
    "LOAD",
    "REPLACE",  # MySQL REPLACE INTO; function form REPLACE( is allowed separately
    "UPSERT",
    "PRAGMA",
    "ATTACH",
    "DETACH",
    "VACUUM",
    "ANALYZE",
    "REINDEX",
    "CLUSTER",
    "LOCK",
    "UNLOCK",
    "SET",  # session mutation; SELECT ... SET is rare; block for safety
    "DO",  # PG anonymous blocks
    "DECLARE",
    "CURSOR",
    "FETCH",  # FETCH alone (cursor); FETCH FIRST is handled as row-limit syntax
    "CLOSE",
    "PREPARE",
    "DEALLOCATE",
    "LISTEN",
    "NOTIFY",
    "UNLISTEN",
    "DISCARD",
    "REASSIGN",
    "SECURITY",
    "HANDLER",
    "INSTALL",
    "UNINSTALL",
    "SYSTEM",
    "OPTIMIZE",
    "REPAIR",
    "CHECK",
    "BACKUP",
    "RESTORE",
    "BULK",
    "SHUTDOWN",
    "KILL",
    "USE",  # database switch
    "SHOW",  # often information leak; allow only if you intentionally relax
}

# Keywords allowed when they are part of known safe constructs (checked later).
# We remove FETCH from the hard block when it is "FETCH FIRST|NEXT ... ROWS".
# SHOW is blocked by default; remove from FORBIDDEN_KEYWORDS if you need SHOW.

DANGEROUS_FUNCTIONS = {
    "postgres": {
        "pg_sleep",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_write_file",
        "pg_execute_server_program",
        "dblink",
        "dblink_exec",
        "dblink_connect",
        "lo_import",
        "lo_export",
        "lo_from_bytea",
        "set_config",
        "pg_terminate_backend",
        "pg_cancel_backend",
    },
    "mysql": {
        "sleep",
        "benchmark",
        "load_file",
        "sys_exec",
        "sys_eval",
        "updatexml",
        "extractvalue",
    },
    "mssql": {
        "xp_cmdshell",
        "xp_dirtree",
        "xp_fileexist",
        "xp_regread",
        "openrowset",
        "opendatasource",
        "sp_oacreate",
        "sp_oamethod",
        "sp_makesweeper",
        "waitfor",
    },
    "clickhouse": {
        "file",
        "url",
        "s3",
        "hdfs",
        "mysql",
        "postgresql",
        "remote",
        "remoteSecure",
        "input",
        "executable",
    },
    "bigquery": {
        "session_user",
    },
    "snowflake": {
        "system$abort_session",
        "system$cancel_all_queries",
        "system$execute_python_code",
    },
    "oracle": {
        "dbms_java",
        "utl_http",
        "utl_file",
        "utl_tcp",
        "utl_smtp",
        "dbms_scheduler",
    },
}

# Tokens that look like keywords but are OK when used as SQL function names.
ALLOWED_FUNCTION_KEYWORDS = {"REPLACE", "CHECK", "UPDATE"}  # e.g. REPLACE(col, ...)


def _extract_sql_from_fence(text: str) -> str:
    """Pull SQL out of a markdown fence even when prose surrounds it."""
    fenced = re.search(r"```(?:sql)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
    if fenced:
        return fenced.group(1).strip()
    return text.strip()


def _tokenize(sql: str) -> List[Tuple[str, str]]:
    """
    Tokenize SQL into (kind, value) pairs.
    kind: 'word' | 'number' | 'string' | 'ident' | 'punct' | 'comment' | 'other'
    Comments and string contents are preserved as single tokens so keyword
    scans never match inside them.
    """
    tokens: List[Tuple[str, str]] = []
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]

        # Line comment
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            j = i + 2
            while j < n and sql[j] != "\n":
                j += 1
            tokens.append(("comment", sql[i:j]))
            i = j
            continue

        # Block comment
        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            j = i + 2
            while j + 1 < n and not (sql[j] == "*" and sql[j + 1] == "/"):
                j += 1
            j = min(j + 2, n)
            tokens.append(("comment", sql[i:j]))
            i = j
            continue

        # Single-quoted string (SQL standard); handle '' escape
        if ch == "'":
            j = i + 1
            while j < n:
                if sql[j] == "'" and j + 1 < n and sql[j + 1] == "'":
                    j += 2
                    continue
                if sql[j] == "'":
                    j += 1
                    break
                j += 1
            tokens.append(("string", sql[i:j]))
            i = j
            continue

        # Double-quoted identifier
        if ch == '"':
            j = i + 1
            while j < n:
                if sql[j] == '"' and j + 1 < n and sql[j + 1] == '"':
                    j += 2
                    continue
                if sql[j] == '"':
                    j += 1
                    break
                j += 1
            tokens.append(("ident", sql[i:j]))
            i = j
            continue

        # Backtick identifier (MySQL / BigQuery)
        if ch == "`":
            j = i + 1
            while j < n and sql[j] != "`":
                j += 1
            j = min(j + 1, n)
            tokens.append(("ident", sql[i:j]))
            i = j
            continue

        # Bracket identifier (MSSQL)
        if ch == "[":
            j = i + 1
            while j < n and sql[j] != "]":
                j += 1
            j = min(j + 1, n)
            tokens.append(("ident", sql[i:j]))
            i = j
            continue

        # Whitespace
        if ch.isspace():
            j = i + 1
            while j < n and sql[j].isspace():
                j += 1
            tokens.append(("other", sql[i:j]))
            i = j
            continue

        # Number
        if ch.isdigit() or (ch == "." and i + 1 < n and sql[i + 1].isdigit()):
            j = i + 1
            while j < n and (sql[j].isdigit() or sql[j] in "._"):
                j += 1
            tokens.append(("number", sql[i:j]))
            i = j
            continue

        # Word / identifier
        if ch.isalpha() or ch == "_" or ch == "$":
            j = i + 1
            while j < n and (sql[j].isalnum() or sql[j] in "_$."):
                j += 1
            tokens.append(("word", sql[i:j]))
            i = j
            continue

        # Punctuation (single char; multi-char ops treated as single chars is fine)
        tokens.append(("punct", ch))
        i += 1

    return tokens


def _significant(tokens: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    """Drop whitespace and comments for structural analysis."""
    return [(k, v) for k, v in tokens if k not in ("other", "comment")]


def _is_function_call(sig: List[Tuple[str, str]], idx: int) -> bool:
    """True if token at idx is immediately followed by '(' (ignoring nothing — sig has no ws)."""
    if idx + 1 < len(sig) and sig[idx + 1][0] == "punct" and sig[idx + 1][1] == "(":
        return True
    return False


def _is_fetch_first_clause(sig: List[Tuple[str, str]], idx: int) -> bool:
    """FETCH FIRST|NEXT n ROWS ONLY — Oracle/standard row limiting, not a cursor FETCH."""
    if sig[idx][1].upper() != "FETCH":
        return False
    if idx + 1 >= len(sig) or sig[idx + 1][0] != "word":
        return False
    nxt = sig[idx + 1][1].upper()
    return nxt in ("FIRST", "NEXT")


def _is_for_update(sig: List[Tuple[str, str]], idx: int) -> bool:
    if sig[idx][1].upper() != "FOR":
        return False
    if idx + 1 < len(sig) and sig[idx + 1][0] == "word" and sig[idx + 1][1].upper() == "UPDATE":
        return True
    return False


def _outer_paren_depth_scan(sig: List[Tuple[str, str]]):
    """Yield (index, token, depth) where depth is paren nesting before this token."""
    depth = 0
    for i, tok in enumerate(sig):
        yield i, tok, depth
        if tok[0] == "punct" and tok[1] == "(":
            depth += 1
        elif tok[0] == "punct" and tok[1] == ")":
            depth = max(0, depth - 1)


def _find_outer_limit(sig: List[Tuple[str, str]]) -> Optional[Tuple[int, int, int]]:
    """
    Find outer-query LIMIT n. Returns (limit_keyword_idx, number_idx, value) or None.
    Handles LIMIT n and LIMIT n OFFSET m (number right after LIMIT).
    """
    for i, tok, depth in _outer_paren_depth_scan(sig):
        if depth != 0:
            continue
        if tok[0] == "word" and tok[1].upper() == "LIMIT":
            if i + 1 < len(sig) and sig[i + 1][0] == "number":
                try:
                    return i, i + 1, int(float(sig[i + 1][1]))
                except ValueError:
                    return i, i + 1, -1
    return None


def _find_outer_top(sig: List[Tuple[str, str]]) -> Optional[Tuple[int, int, int]]:
    """Find SELECT TOP n at depth 0. Returns (top_idx, number_idx, value)."""
    for i, tok, depth in _outer_paren_depth_scan(sig):
        if depth != 0:
            continue
        if tok[0] == "word" and tok[1].upper() == "TOP":
            if i + 1 < len(sig) and sig[i + 1][0] == "number":
                try:
                    return i, i + 1, int(float(sig[i + 1][1]))
                except ValueError:
                    return i, i + 1, -1
    return None


def _find_outer_fetch_first(sig: List[Tuple[str, str]]) -> Optional[Tuple[int, int, int]]:
    """Find FETCH FIRST|NEXT n at depth 0. Returns (fetch_idx, number_idx, value)."""
    for i, tok, depth in _outer_paren_depth_scan(sig):
        if depth != 0:
            continue
        if _is_fetch_first_clause(sig, i):
            # FETCH FIRST <n> ROWS ...
            j = i + 2
            if j < len(sig) and sig[j][0] == "number":
                try:
                    return i, j, int(float(sig[j][1]))
                except ValueError:
                    return i, j, -1
    return None


def _has_into_clause(sig: List[Tuple[str, str]]) -> bool:
    """Detect SELECT ... INTO (table / OUTFILE / DUMPFILE) at any depth."""
    for i, (k, v) in enumerate(sig):
        if k == "word" and v.upper() == "INTO":
            # INSERT INTO already blocked via INSERT; still flag INTO anywhere in SELECT
            return True
    return False


def _rebuild_sql(tokens: List[Tuple[str, str]]) -> str:
    return "".join(v for _, v in tokens)


def _strip_trailing_semicolons_and_comments(sql: str) -> str:
    cleaned = sql.rstrip()
    # Remove trailing semicolons (and spaces between them)
    while True:
        cleaned = cleaned.rstrip()
        if cleaned.endswith(";"):
            cleaned = cleaned[:-1]
            continue
        break
    return cleaned.strip()


def _apply_row_limit(
    sql: str,
    tokens: List[Tuple[str, str]],
    dialect: str,
    max_limit: int,
    fetch_limit: int,
) -> Tuple[str, int]:
    """
    Enforce outer row limit. Returns (new_sql, applied_limit).
    fetch_limit is typically max_limit + 1 for truncation detection.
    """
    sig = _significant(tokens)
    dialect = dialect.lower()

    if dialect == "mssql":
        found = _find_outer_top(sig)
        if found:
            _ti, ni, val = found
            if val < 0 or val > fetch_limit:
                # Cap the number in the original token stream
                return _cap_number_in_tokens(tokens, "TOP", fetch_limit, style="top"), fetch_limit
            return sql, val
        # Insert TOP after first outer SELECT
        return _insert_top(tokens, fetch_limit), fetch_limit

    if dialect == "oracle":
        found = _find_outer_fetch_first(sig)
        if found:
            _fi, ni, val = found
            if val < 0 or val > fetch_limit:
                return _cap_fetch_first(tokens, fetch_limit), fetch_limit
            return sql, val
        # Also accept LIMIT if somehow present
        lim = _find_outer_limit(sig)
        if lim:
            _li, ni, val = lim
            if val < 0 or val > fetch_limit:
                return _cap_number_in_tokens(tokens, "LIMIT", fetch_limit, style="limit"), fetch_limit
            return sql, val
        return sql.rstrip() + f" FETCH FIRST {fetch_limit} ROWS ONLY", fetch_limit

    # postgres, mysql, clickhouse, bigquery, snowflake, default → LIMIT
    lim = _find_outer_limit(sig)
    if lim:
        _li, ni, val = lim
        if val < 0 or val > fetch_limit:
            return _cap_number_in_tokens(tokens, "LIMIT", fetch_limit, style="limit"), fetch_limit
        return sql, val

    # Append LIMIT; strip trailing comments so LIMIT is not swallowed
    base = _strip_trailing_line_comment_for_append(sql)
    return f"{base} LIMIT {fetch_limit}", fetch_limit


def _strip_trailing_line_comment_for_append(sql: str) -> str:
    """
    If the SQL ends with a -- comment (with no newline after), move that comment
    before we append LIMIT, by truncating the trailing comment.
    Better: remove only a trailing line-comment that would swallow LIMIT.
    """
    # Find last newline; if after it we have code then -- comment, drop the comment.
    # Simpler approach: tokenize and drop trailing comment tokens, then rebuild.
    tokens = _tokenize(sql)
    while tokens and tokens[-1][0] == "comment":
        tokens.pop()
    while tokens and tokens[-1][0] == "other" and tokens[-1][1].isspace():
        tokens.pop()
    return _rebuild_sql(tokens).rstrip()


def _cap_number_in_tokens(
    tokens: List[Tuple[str, str]], keyword: str, new_val: int, style: str
) -> str:
    """Replace the number after the first outer-depth KEYWORD with new_val."""
    depth = 0
    i = 0
    while i < len(tokens):
        k, v = tokens[i]
        if k == "punct" and v == "(":
            depth += 1
        elif k == "punct" and v == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and k == "word" and v.upper() == keyword.upper():
            # Find next non-ws/comment token
            j = i + 1
            while j < len(tokens) and tokens[j][0] in ("other", "comment"):
                j += 1
            if j < len(tokens) and tokens[j][0] == "number":
                tokens[j] = ("number", str(new_val))
                return _rebuild_sql(tokens)
        i += 1
    # Fallback append
    if style == "top":
        return _insert_top(tokens, new_val)
    base = _strip_trailing_line_comment_for_append(_rebuild_sql(tokens))
    return f"{base} LIMIT {new_val}"


def _cap_fetch_first(tokens: List[Tuple[str, str]], new_val: int) -> str:
    depth = 0
    i = 0
    while i < len(tokens):
        k, v = tokens[i]
        if k == "punct" and v == "(":
            depth += 1
        elif k == "punct" and v == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and k == "word" and v.upper() == "FETCH":
            # Walk to the number after FIRST|NEXT
            j = i + 1
            while j < len(tokens) and tokens[j][0] in ("other", "comment"):
                j += 1
            if j < len(tokens) and tokens[j][0] == "word" and tokens[j][1].upper() in ("FIRST", "NEXT"):
                j += 1
                while j < len(tokens) and tokens[j][0] in ("other", "comment"):
                    j += 1
                if j < len(tokens) and tokens[j][0] == "number":
                    tokens[j] = ("number", str(new_val))
                    return _rebuild_sql(tokens)
        i += 1
    base = _strip_trailing_line_comment_for_append(_rebuild_sql(tokens))
    return f"{base} FETCH FIRST {new_val} ROWS ONLY"


def _insert_top(tokens: List[Tuple[str, str]], n: int) -> str:
    """Insert TOP n after the first outer SELECT."""
    depth = 0
    i = 0
    while i < len(tokens):
        k, v = tokens[i]
        if k == "punct" and v == "(":
            depth += 1
        elif k == "punct" and v == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and k == "word" and v.upper() == "SELECT":
            # Insert after SELECT (and optional DISTINCT)
            j = i + 1
            while j < len(tokens) and tokens[j][0] in ("other", "comment"):
                j += 1
            if j < len(tokens) and tokens[j][0] == "word" and tokens[j][1].upper() == "DISTINCT":
                j += 1
                while j < len(tokens) and tokens[j][0] in ("other", "comment"):
                    j += 1
            insert_at = j
            tokens[insert_at:insert_at] = [("other", " "), ("word", "TOP"), ("other", " "), ("number", str(n)), ("other", " ")]
            return _rebuild_sql(tokens)
        i += 1
    return _rebuild_sql(tokens)


def main(sql_query: str, dialect: str = "postgres", max_limit: int = 100) -> dict:
    """
    Dify Code Node entrypoint.

    Args:
        sql_query: Raw LLM output (may include markdown fences or prose).
        dialect: One of postgres, mysql, mssql, clickhouse, bigquery, snowflake, oracle.
        max_limit: Maximum rows the caller intends to show. The returned SQL uses
                   max_limit + 1 so the caller can set is_truncated when len(rows) > max_limit.

    Returns:
        {
          "is_valid": bool,
          "safe_sql": str,
          "error": str,           # human-readable; safe to feed into self-correction
          "applied_limit": int,   # 0 when invalid
        }

    Security note: This is defense-in-depth. Always use a read-only DB role and
    statement timeout. Do not rely on this regex/tokenizer alone.
    """
    empty = {"is_valid": False, "safe_sql": "", "error": "", "applied_limit": 0}

    if not sql_query or not str(sql_query).strip():
        return {**empty, "error": "Empty SQL query."}

    dialect_key = (dialect or "postgres").lower().strip()
    if dialect_key not in SUPPORTED_DIALECTS:
        return {
            **empty,
            "error": f"Unsupported dialect '{dialect}'. Use one of: {', '.join(SUPPORTED_DIALECTS)}.",
        }

    try:
        max_limit = int(max_limit)
    except (TypeError, ValueError):
        max_limit = 100
    if max_limit < 1:
        max_limit = 1
    if max_limit > 10000:
        max_limit = 10000

    # Fetch one extra row so the execution layer can detect truncation.
    fetch_limit = max_limit + 1

    cleaned = _extract_sql_from_fence(str(sql_query))
    cleaned = _strip_trailing_semicolons_and_comments(cleaned)
    if not cleaned:
        return {**empty, "error": "Empty SQL query after stripping markdown fences."}

    tokens = _tokenize(cleaned)
    sig = _significant(tokens)

    if not sig:
        return {**empty, "error": "Empty SQL query after removing comments."}

    # Multiple statements: any ';' among significant tokens
    if any(k == "punct" and v == ";" for k, v in sig):
        return {
            **empty,
            "error": "Multiple SQL statements are not allowed. Submit a single SELECT or WITH query.",
        }

    # Must start with SELECT or WITH
    first_word = None
    for k, v in sig:
        if k == "word":
            first_word = v.upper()
            break
    if first_word not in ("SELECT", "WITH"):
        return {
            **empty,
            "error": "Only read-only SELECT or WITH (CTE) queries are permitted.",
        }

    # Forbidden keywords (token-based; skip string/ident/comment already via sig)
    for i, (k, v) in enumerate(sig):
        if k != "word":
            continue
        upper = v.upper()
        # Split on '.' for schema.func names — check last segment for functions later
        bare = upper.split(".")[-1]

        if bare == "INTO" or upper == "INTO":
            return {
                **empty,
                "error": "INTO clauses are not allowed (SELECT INTO / OUTFILE / DUMPFILE).",
            }

        if bare == "FOR" and _is_for_update(sig, i):
            return {
                **empty,
                "error": "FOR UPDATE is not allowed on read-only queries.",
            }

        if bare == "FETCH" and _is_fetch_first_clause(sig, i):
            continue  # allowed row-limit syntax

        if bare in FORBIDDEN_KEYWORDS:
            # Allow certain keywords when used as function names: REPLACE(
            if bare in ALLOWED_FUNCTION_KEYWORDS and _is_function_call(sig, i):
                continue
            # MySQL REPLACE INTO: REPLACE followed by INTO (not a function call)
            if bare == "REPLACE" and not _is_function_call(sig, i):
                return {
                    **empty,
                    "error": "Forbidden SQL keyword detected: REPLACE (use REPLACE() function only; REPLACE INTO is blocked).",
                }
            if bare == "REPLACE":
                continue
            return {
                **empty,
                "error": f"Forbidden SQL keyword detected: {bare}.",
            }

    # Dangerous functions per dialect
    dangerous = set()
    dangerous |= DANGEROUS_FUNCTIONS.get(dialect_key, set())
    # Always block a few cross-dialect names
    dangerous |= {"pg_sleep", "pg_read_file", "load_file", "xp_cmdshell", "dblink"}

    for i, (k, v) in enumerate(sig):
        if k != "word":
            continue
        name = v.lower().split(".")[-1]
        if name in {d.lower() for d in dangerous} and _is_function_call(sig, i):
            return {
                **empty,
                "error": f"Dangerous function is not allowed: {v}().",
            }
        # MSSQL WAITFOR DELAY — WAITFOR may appear without '('
        if name == "waitfor" and dialect_key == "mssql":
            return {**empty, "error": "Dangerous construct is not allowed: WAITFOR."}

    # INTO already checked; double-check clause
    if _has_into_clause(sig):
        return {
            **empty,
            "error": "INTO clauses are not allowed (SELECT INTO / OUTFILE / DUMPFILE).",
        }

    # Rebuild SQL from tokens (preserves formatting) then apply limit
    sql_body = _rebuild_sql(tokens).rstrip().rstrip(";").strip()
    # Re-tokenize after semicolon strip edge cases
    tokens = _tokenize(sql_body)

    safe_sql, applied = _apply_row_limit(sql_body, tokens, dialect_key, max_limit, fetch_limit)

    return {
        "is_valid": True,
        "safe_sql": safe_sql.strip(),
        "error": "",
        "applied_limit": applied,
    }
