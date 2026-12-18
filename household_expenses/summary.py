from __future__ import annotations

import pandas as pd


SUMMARY_COLUMNS = ["Type", "Category", "Subcategory", "Total"]


def empty_summary() -> pd.DataFrame:
    return pd.DataFrame(columns=SUMMARY_COLUMNS)


def summarize(transactions: pd.DataFrame) -> pd.DataFrame:
    summary_source = transactions.loc[transactions["Type"] != "Ignore"].copy()
    summary_source["Summary Amount"] = summary_source["Amount"]
    summary_source.loc[summary_source["Type"] == "Expense", "Summary Amount"] *= -1
    return (
        summary_source.groupby(["Type", "Category", "Subcategory"], as_index=False)["Summary Amount"]
        .sum()
        .rename(columns={"Summary Amount": "Total"})
        .sort_values(["Type", "Category", "Subcategory"])
        .reset_index(drop=True)
    )


def type_totals(summary: pd.DataFrame) -> tuple[float, float, float]:
    totals = summary.groupby("Type")["Total"].sum()
    income = float(totals.get("Income", 0.0))
    expense = float(totals.get("Expense", 0.0))
    return income, expense, income - expense
