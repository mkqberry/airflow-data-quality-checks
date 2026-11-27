"""Airflow is not installed here, so only check the DAG file statically."""
import ast
import unittest
from pathlib import Path

DAG_FILE = Path(__file__).resolve().parents[1] / "dags" / "daily_data_quality.py"


class DagFileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = DAG_FILE.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source)

    def _dag_kwargs(self) -> dict:
        for node in ast.walk(self.tree):
            if isinstance(node, ast.FunctionDef) and node.name == "daily_data_quality":
                call = node.decorator_list[0]
                return {kw.arg: kw.value for kw in call.keywords}
        self.fail("DAG function not found")

    def test_backfill_settings(self):
        kwargs = self._dag_kwargs()
        self.assertTrue(ast.literal_eval(kwargs["catchup"]))
        self.assertEqual(ast.literal_eval(kwargs["schedule"]), "0 6 * * *")
        self.assertIn("start_date", kwargs)

    def test_tasks_are_mapped_per_table(self):
        self.assertIn("check_table.expand(table_name=", self.source)
        self.assertIn("alert.notify(results)", self.source)


if __name__ == "__main__":
    unittest.main()
