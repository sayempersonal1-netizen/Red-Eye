import unittest
from unittest.mock import Mock

from redeye_storage import _PostgresConnection


class PostgresAdapterTests(unittest.TestCase):
    def test_question_mark_parameters_are_converted(self):
        raw = Mock()
        adapter = _PostgresConnection(raw)
        adapter.execute("SELECT * FROM assets WHERE id=? AND latitude>?", ("id", 1))
        raw.execute.assert_called_once_with(
            "SELECT * FROM assets WHERE id=%s AND latitude>%s", ("id", 1))

    def test_script_splitter_preserves_dollar_quoted_function_bodies(self):
        script = """CREATE TABLE a (id TEXT);
        CREATE FUNCTION f() RETURNS trigger AS $$
        BEGIN
          PERFORM 1;
          RETURN NEW;
        END; $$ LANGUAGE plpgsql;
        CREATE INDEX idx_a ON a(id);"""
        statements = _PostgresConnection._split_script(script)
        self.assertEqual(len(statements), 3)
        self.assertIn("PERFORM 1;", statements[1])

    def test_insert_or_ignore_is_converted(self):
        raw = Mock()
        adapter = _PostgresConnection(raw)
        adapter.execute("INSERT OR IGNORE INTO alerts (id) VALUES (?)", ("x",))
        raw.execute.assert_called_once_with(
            "INSERT INTO alerts (id) VALUES (%s) ON CONFLICT DO NOTHING", ("x",))


if __name__ == "__main__":
    unittest.main()
