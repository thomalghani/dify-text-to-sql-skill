#!/usr/bin/env python3
"""stdlib unittest for sql_guardrail.py — run: python3 scripts/test_sql_guardrail.py"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sql_guardrail import main  # noqa: E402


class TestValidQueries(unittest.TestCase):
    def test_simple_select(self):
        r = main("SELECT 1")
        self.assertTrue(r["is_valid"])
        self.assertIn("LIMIT", r["safe_sql"].upper())
        self.assertEqual(r["applied_limit"], 101)  # max_limit+1

    def test_replace_function_allowed(self):
        r = main("SELECT REPLACE(name, '-', '') FROM t")
        self.assertTrue(r["is_valid"], r["error"])
        self.assertIn("REPLACE", r["safe_sql"])

    def test_semicolon_inside_string_literal(self):
        r = main("SELECT * FROM t WHERE note = 'a;b'")
        self.assertTrue(r["is_valid"], r["error"])

    def test_update_inside_string_literal(self):
        r = main("SELECT * FROM t WHERE status = 'UPDATE'")
        self.assertTrue(r["is_valid"], r["error"])

    def test_delete_inside_string_literal(self):
        r = main("SELECT * FROM t WHERE action = 'DELETE'")
        self.assertTrue(r["is_valid"], r["error"])

    def test_keyword_inside_comment(self):
        r = main("SELECT id FROM t /* DROP TABLE t */ WHERE id = 1")
        self.assertTrue(r["is_valid"], r["error"])

    def test_cte(self):
        r = main("WITH c AS (SELECT 1 AS x) SELECT x FROM c")
        self.assertTrue(r["is_valid"], r["error"])
        self.assertTrue(r["safe_sql"].upper().startswith("WITH"))

    def test_prose_before_fence(self):
        r = main("Here is the query:\n```sql\nSELECT 1\n```")
        self.assertTrue(r["is_valid"], r["error"])
        self.assertIn("SELECT 1", r["safe_sql"])

    def test_trailing_line_comment_limit_not_swallowed(self):
        r = main("SELECT * FROM t -- all rows")
        self.assertTrue(r["is_valid"], r["error"])
        # LIMIT must not sit inside the comment
        self.assertNotIn("-- all rows LIMIT", r["safe_sql"])
        self.assertRegex(r["safe_sql"], r"(?i)LIMIT\s+\d+")

    def test_existing_limit_under_cap_preserved(self):
        r = main("SELECT * FROM t LIMIT 10", max_limit=100)
        self.assertTrue(r["is_valid"])
        self.assertEqual(r["applied_limit"], 10)
        self.assertRegex(r["safe_sql"], r"(?i)LIMIT\s+10\b")

    def test_limit_in_subquery_still_adds_outer_limit(self):
        r = main("SELECT * FROM t WHERE id IN (SELECT id FROM u LIMIT 5)", max_limit=100)
        self.assertTrue(r["is_valid"], r["error"])
        # Outer query should get LIMIT 101; subquery LIMIT 5 remains
        self.assertRegex(r["safe_sql"], r"(?i)LIMIT\s+5")
        self.assertRegex(r["safe_sql"], r"(?i)LIMIT\s+101")

    def test_huge_limit_capped(self):
        r = main("SELECT * FROM t LIMIT 1000000", max_limit=100)
        self.assertTrue(r["is_valid"])
        self.assertEqual(r["applied_limit"], 101)
        self.assertRegex(r["safe_sql"], r"(?i)LIMIT\s+101\b")
        self.assertNotRegex(r["safe_sql"], r"(?i)LIMIT\s+1000000\b")


class TestRejectedUnsafe(unittest.TestCase):
    def test_empty(self):
        r = main("")
        self.assertFalse(r["is_valid"])

    def test_drop(self):
        r = main("DROP TABLE t")
        self.assertFalse(r["is_valid"])

    def test_delete(self):
        r = main("DELETE FROM t")
        self.assertFalse(r["is_valid"])

    def test_multiple_statements(self):
        r = main("SELECT 1; SELECT 2")
        self.assertFalse(r["is_valid"])
        self.assertIn("Multiple", r["error"])

    def test_select_into(self):
        r = main("SELECT * INTO new_t FROM t")
        self.assertFalse(r["is_valid"])
        self.assertIn("INTO", r["error"])

    def test_into_outfile(self):
        r = main("SELECT * FROM t INTO OUTFILE '/tmp/x'")
        self.assertFalse(r["is_valid"])

    def test_pg_sleep(self):
        r = main("SELECT pg_sleep(1000)")
        self.assertFalse(r["is_valid"])
        self.assertIn("pg_sleep", r["error"].lower())

    def test_pg_read_file(self):
        r = main("SELECT pg_read_file('/etc/passwd')")
        self.assertFalse(r["is_valid"])

    def test_dblink(self):
        r = main("SELECT * FROM dblink('dbname=other', 'SELECT 1') AS t(x int)")
        self.assertFalse(r["is_valid"])

    def test_for_update(self):
        r = main("SELECT * FROM t FOR UPDATE")
        self.assertFalse(r["is_valid"])

    def test_replace_into_blocked(self):
        r = main("REPLACE INTO t VALUES (1)", dialect="mysql")
        self.assertFalse(r["is_valid"])

    def test_copy_blocked(self):
        r = main("COPY t FROM '/tmp/x'")
        self.assertFalse(r["is_valid"])

    def test_error_message_human_readable(self):
        # Non-SELECT gets a clear start-of-statement message
        r = main("DELETE FROM t")
        self.assertFalse(r["is_valid"])
        self.assertNotIn(r"\b", r["error"])
        self.assertTrue(len(r["error"]) > 0)
        # Forbidden keyword inside an otherwise SELECT-shaped query names the keyword
        r2 = main("SELECT * FROM t; DELETE FROM t")
        self.assertFalse(r2["is_valid"])
        self.assertNotIn(r"\b", r2["error"])
        r3 = main("WITH x AS (DELETE FROM t RETURNING *) SELECT * FROM x")
        self.assertFalse(r3["is_valid"])
        self.assertIn("DELETE", r3["error"])
        self.assertNotIn(r"\b", r3["error"])

    def test_load_file_mysql(self):
        r = main("SELECT LOAD_FILE('/etc/passwd')", dialect="mysql")
        self.assertFalse(r["is_valid"])

    def test_xp_cmdshell_mssql(self):
        r = main("SELECT xp_cmdshell('whoami')", dialect="mssql")
        self.assertFalse(r["is_valid"])


class TestDialectLimits(unittest.TestCase):
    def test_postgres_limit(self):
        r = main("SELECT * FROM t", dialect="postgres", max_limit=50)
        self.assertTrue(r["is_valid"])
        self.assertRegex(r["safe_sql"], r"(?i)LIMIT\s+51\b")

    def test_mysql_limit(self):
        r = main("SELECT * FROM t", dialect="mysql", max_limit=50)
        self.assertTrue(r["is_valid"])
        self.assertRegex(r["safe_sql"], r"(?i)LIMIT\s+51\b")

    def test_clickhouse_limit(self):
        r = main("SELECT * FROM t", dialect="clickhouse", max_limit=50)
        self.assertTrue(r["is_valid"])
        self.assertRegex(r["safe_sql"], r"(?i)LIMIT\s+51\b")

    def test_bigquery_limit(self):
        r = main("SELECT * FROM `proj.ds.t`", dialect="bigquery", max_limit=50)
        self.assertTrue(r["is_valid"])
        self.assertRegex(r["safe_sql"], r"(?i)LIMIT\s+51\b")

    def test_snowflake_limit(self):
        r = main("SELECT * FROM t", dialect="snowflake", max_limit=50)
        self.assertTrue(r["is_valid"])
        self.assertRegex(r["safe_sql"], r"(?i)LIMIT\s+51\b")

    def test_mssql_inserts_top(self):
        r = main("SELECT * FROM t", dialect="mssql", max_limit=50)
        self.assertTrue(r["is_valid"], r["error"])
        self.assertRegex(r["safe_sql"], r"(?i)SELECT\s+TOP\s+51\b")
        self.assertNotRegex(r["safe_sql"], r"(?i)\bLIMIT\b")

    def test_mssql_caps_existing_top(self):
        r = main("SELECT TOP 1000000 * FROM t", dialect="mssql", max_limit=50)
        self.assertTrue(r["is_valid"], r["error"])
        self.assertRegex(r["safe_sql"], r"(?i)TOP\s+51\b")

    def test_mssql_preserves_small_top(self):
        r = main("SELECT TOP 10 * FROM t", dialect="mssql", max_limit=50)
        self.assertTrue(r["is_valid"], r["error"])
        self.assertEqual(r["applied_limit"], 10)
        self.assertRegex(r["safe_sql"], r"(?i)TOP\s+10\b")

    def test_oracle_fetch_first(self):
        r = main("SELECT * FROM t", dialect="oracle", max_limit=50)
        self.assertTrue(r["is_valid"], r["error"])
        self.assertRegex(r["safe_sql"], r"(?i)FETCH\s+FIRST\s+51\s+ROWS\s+ONLY")
        self.assertNotRegex(r["safe_sql"], r"(?i)\bLIMIT\b")

    def test_oracle_caps_fetch_first(self):
        r = main("SELECT * FROM t FETCH FIRST 9999 ROWS ONLY", dialect="oracle", max_limit=50)
        self.assertTrue(r["is_valid"], r["error"])
        self.assertRegex(r["safe_sql"], r"(?i)FETCH\s+FIRST\s+51\s+ROWS")

    def test_unsupported_dialect(self):
        r = main("SELECT 1", dialect="db2")
        self.assertFalse(r["is_valid"])


class TestEdgeCases(unittest.TestCase):
    def test_whitespace_only(self):
        r = main("   \n\t  ")
        self.assertFalse(r["is_valid"])

    def test_insert_rejected(self):
        r = main("INSERT INTO t VALUES (1)")
        self.assertFalse(r["is_valid"])

    def test_merged_error_no_regex(self):
        r = main("ALTER TABLE t ADD COLUMN x INT")
        self.assertFalse(r["is_valid"])
        self.assertTrue(len(r["error"]) > 0)
        self.assertNotIn(r"\b", r["error"])
        # Keyword named when buried inside a CTE/SELECT shape
        r2 = main("WITH x AS (SELECT 1) ALTER TABLE t ADD COLUMN x INT")
        # fails either as multi-statement-ish or not starting cleanly — still human-readable
        self.assertFalse(r2["is_valid"])
        r3 = main("SELECT * FROM t WHERE 1=1 UNION ALL SELECT * FROM (ALTER TABLE t) x")
        # May fail parse-shape; ensure at least one path names ALTER when present as a word after WITH/SELECT
        r4 = main("WITH x AS (SELECT ALTER FROM t) SELECT * FROM x")
        # ALTER used as column name — actually that's a word token ALTER; should block
        self.assertFalse(r4["is_valid"])
        self.assertIn("ALTER", r4["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
