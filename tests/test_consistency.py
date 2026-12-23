"""Run after `python -m src.pipeline`: README, reports and data must agree."""
import ast, unittest
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


class Consistency(unittest.TestCase):
    def test_readme_counts_match_outputs(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        final = pd.read_csv(ROOT / "data/final/egyptian_cities_climate_history.csv", low_memory=False)
        recon = pd.read_csv(ROOT / "reports/row_reconciliation.csv")
        self.assertIn(f"**{len(final):,} rows and {len(final.columns)} columns**", readme)
        for count in final.source.value_counts():
            self.assertIn(f"{count:,}", readme)
        self.assertTrue(recon.reconciles.all())
        for r in recon.itertuples():
            self.assertIn(f"| {r.unit} | {r.raw:,} | {r.rejected:,} | {r.kept:,} |", readme)

    def test_six_figures_use_pandas_plotting(self):
        tree = ast.parse((ROOT / "src/visualization/plots.py").read_text(encoding="utf-8"))
        fn = next(f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == "plots")
        source = ast.unparse(fn)
        self.assertEqual(source.count("save_figure("), 6)
        self.assertEqual(source.count(".plot("), 6)
        self.assertNotIn("plt.plot", source)
        self.assertNotIn("plt.bar", source)
        self.assertNotIn("plt.hist", source)


if __name__ == "__main__":
    unittest.main()
