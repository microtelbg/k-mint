from __future__ import annotations

import unittest

import pandas as pd

from household_expenses.summary import summarize, type_totals


class SummaryTests(unittest.TestCase):
    def test_expense_refunds_reduce_exported_total(self) -> None:
        transactions = pd.DataFrame(
            [
                {
                    "Amount": -100.00,
                    "Type": "Expense",
                    "Category": "Shopping",
                    "Subcategory": "Groceries",
                },
                {
                    "Amount": 20.00,
                    "Type": "Expense",
                    "Category": "Shopping",
                    "Subcategory": "Groceries",
                },
                {
                    "Amount": 500.00,
                    "Type": "Income",
                    "Category": "Income",
                    "Subcategory": "Salary",
                },
                {
                    "Amount": -10.00,
                    "Type": "Ignore",
                    "Category": "Transfers",
                    "Subcategory": "Credit Card Payment",
                },
            ]
        )

        summary = summarize(transactions)
        expense_total = summary.loc[
            (summary["Type"] == "Expense")
            & (summary["Category"] == "Shopping")
            & (summary["Subcategory"] == "Groceries"),
            "Total",
        ].item()
        income, expense, budget = type_totals(summary)

        self.assertEqual(expense_total, 80.00)
        self.assertEqual(income, 500.00)
        self.assertEqual(expense, 80.00)
        self.assertEqual(budget, 420.00)
        self.assertEqual(
            list(summary.columns),
            ["Type", "Category", "Subcategory", "Total"],
        )


if __name__ == "__main__":
    unittest.main()
