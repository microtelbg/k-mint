import unittest
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from household_expenses.categorization import apply_keyword_rules, load_category_map, load_keyword_rules
from household_expenses.normalization import normalize_csv
from household_expenses.summary import summarize, type_totals


ROOT = Path(__file__).resolve().parents[1]


def statement(*rows):
    content = "\n".join(("transaction_type,date,description,amount", *rows))
    upload = BytesIO(content.encode())
    upload.name = "monthly.csv"
    upload.size = len(upload.getvalue())
    return upload


def imported(*rows):
    return normalize_csv(statement(*rows), "Bank", "Account", "2026-05-31")


class ImportTests(unittest.TestCase):
    def test_invalid_fields_report_source_row(self):
        for field, row in [
            ("amount", "DEBIT,2026-05-02,Store,oops"),
            ("amount", "DEBIT,2026-05-02,Store,"),
            ("amount", "DEBIT,2026-05-02,Store,12oops34"),
            ("transaction_type", ",2026-05-02,Store,50"),
            ("date", "CREDIT,2026-02-30,Store,50"),
        ]:
            with self.subTest(row=row):
                with self.assertRaises(ValueError) as caught:
                    imported("DEBIT,2026-05-01,Store,1", row)
                self.assertIn("row 3", str(caught.exception).lower())
                self.assertIn(field, str(caught.exception))

    def test_zero_amount_is_valid(self):
        self.assertEqual(imported("DEBIT,2026-05-01,Store,0.00").Amount.tolist(), [0])

    def test_single_month_required(self):
        with self.assertRaisesRegex(ValueError, "month"):
            imported("DEBIT,2026-05-31,Store,1", "DEBIT,2026-06-01,Store,2")

    def test_header_only_statement(self):
        with self.assertRaisesRegex(ValueError, "No transaction"):
            imported()


class RuleTests(unittest.TestCase):
    def test_first_eligible_rule_and_unmatched_merchant(self):
        rows = imported("DEBIT,2026-05-01,Corner Shop,5", "DEBIT,2026-05-01,Unknown,1")
        rules = pd.DataFrame([
            dict(Keyword="corner", Type=kind, Category=category, Subcategory="Other")
            for kind, category in [("Income", "A"), ("Expense", "B"), ("Expense", "C")]
        ])
        mapped = apply_keyword_rules(rows, rules)
        self.assertEqual(mapped.Category.tolist(), ["B", "Other"])
        self.assertEqual(mapped["Needs Review"].tolist(), [False, True])
        self.assertEqual(mapped.Subcategory.iloc[1], "Uncategorized")

    def test_configured_rules_point_to_valid_choices(self):
        categories = load_category_map(ROOT / "config/categories.json")
        rules = load_keyword_rules(ROOT / "config/keyword_rules.json")
        self.assertFalse(rules.empty)
        for rule in rules.itertuples():
            with self.subTest(keyword=rule.Keyword):
                self.assertIn(rule.Subcategory, categories.get(rule.Category, []))


class ReversalTests(unittest.TestCase):
    def test_reversals(self):
        for kind, amounts, expected in [
            ("Expense", [-50, 50], (0, 0, 0)),
            ("Expense", [-10, 50], (0, -40, 40)),
            ("Income", [500, -100], (400, 0, 400)),
        ]:
            with self.subTest(kind=kind, amounts=amounts):
                rows = pd.DataFrame(dict(Type=kind, Category="A", Subcategory="B", Amount=amounts))
                summary = summarize(rows)
                self.assertEqual(summary.Total.tolist(), [expected[0 if kind == "Income" else 1]])
                self.assertEqual(type_totals(summary), expected)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        # AppTest does not drive native uploads/downloads. Supply the file and
        # capture the bytes passed to the download widget at those boundaries.
        self.upload = self.start_patch("streamlit.file_uploader")
        self.download = self.start_patch("streamlit.download_button")
        self.app = AppTest.from_file(str(ROOT / "app.py"))

    def start_patch(self, target):
        patcher = patch(target)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def start(self, *rows):
        self.upload.return_value = statement(*rows)
        self.app.run()
        self.click("Next")

    def click(self, label):
        next(button for button in self.app.button if button.label == label).click().run()
        self.assertFalse(self.app.exception)

    def select(self, label, index, value):
        [widget for widget in self.app.selectbox if widget.label == label][index].select(value).run()

    def metrics(self):
        return {metric.label: metric.value for metric in self.app.metric}

    def export(self):
        return pd.read_csv(BytesIO(self.download.call_args.kwargs["data"]), dtype=str)

    def test_monthly_reconciliation(self):
        self.start("CREDIT,2026-05-01,Payroll,1000", "DEBIT,2026-05-02,Publix,42.35",
                   "DEBIT,2026-05-03,Publix,7.65", "CREDIT,2026-05-04,Store refund,10",
                   "DEBIT,2026-05-05,Payment,150")
        self.select("Type", 3, "Expense")
        self.select("Category", 3, "Shopping")
        self.select("Subcategory", 3, "Groceries")
        self.select("Type", 4, "Ignore")
        self.click("Done")
        self.assertEqual(self.metrics(), {"Income": "$1,000.00", "Expense": "$40.00",
                                          "Budget (Income - Expense)": "$960.00"})
        exported = self.export()
        self.assertEqual(exported.columns.tolist(), ["Type", "Category", "Subcategory", "Total"])
        self.assertEqual(list(exported.itertuples(index=False, name=None)), [
            ("Expense", "Shopping", "Groceries", "40.00"),
            ("Income", "Income", "Salary", "1000.00"),
        ])

    def test_duplicates_edit_independently_and_start_over(self):
        row = "DEBIT,2026-05-01,Publix,5"
        self.start(row, row)
        self.select("Category", 0, "Other")
        self.click("Done")
        self.assertEqual(self.metrics()["Expense"], "$10.00")
        self.assertEqual(dict(zip(self.export().Category, self.export().Total.map(Decimal))),
                         {"Shopping": Decimal(5), "Other": Decimal(5)})
        # Refresh AppTest's widget tree after the app's internal page rerun.
        self.app._run()
        self.click("Start over")
        self.start(row, "DEBIT,2026-05-02,Publix,2")
        self.click("Done")
        self.assertEqual(self.export().Category.tolist(), ["Shopping"])
        self.assertEqual(self.metrics()["Expense"], "$7.00")

    def test_display_and_export_agree_to_the_cent(self):
        self.start("DEBIT,2026-05-01,Store,0.10", "DEBIT,2026-05-02,Store,0.20",
                   "CREDIT,2026-05-03,Payroll,0.30")
        self.click("Done")
        self.assertEqual(self.metrics()["Expense"], "$0.30")
        self.assertEqual(self.metrics()["Budget (Income - Expense)"], "$0.00")
        self.assertEqual(self.export().Total.tolist(), ["0.30", "0.30"])

    def test_all_ignored(self):
        self.start("DEBIT,2026-05-01,ATM,90")
        self.click("Done")
        self.assertEqual(list(self.metrics().values()), ["$0.00"] * 3)
        self.assertEqual(self.export().to_dict("split"),
                         {"columns": ["Type", "Category", "Subcategory", "Total"], "index": [], "data": []})
