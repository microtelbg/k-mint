from __future__ import annotations

import pandas as pd


SUMMARY_COLUMNS = ["Type", "Category", "Subcategory", "Total"]


def empty_summary() -> pd.DataFrame:
    return pd.DataFrame(columns=SUMMARY_COLUMNS)


def summarize(transactions: pd.DataFrame) -> pd.DataFrame:
    summary_source = transactions.loc[transactions["Type"] != "Ignore"].copy()
    # Imported amounts are rounded to cents. Sum integer cents so offsetting
    # debits and credits cancel exactly across transactions and categories.
    summary_source["Summary Amount"] = (summary_source["Amount"] * 100).round().astype("int64")
    summary_source.loc[summary_source["Type"] == "Expense", "Summary Amount"] *= -1
    summary = (
        summary_source.groupby(["Type", "Category", "Subcategory"], as_index=False)["Summary Amount"]
        .sum()
        .rename(columns={"Summary Amount": "Total"})
        .sort_values(["Type", "Category", "Subcategory"])
        .reset_index(drop=True)
    )
    summary["Total"] = summary["Total"] / 100
    return summary


def type_totals(summary: pd.DataFrame) -> tuple[float, float, float]:
    cents = (summary["Total"] * 100).round().astype("int64")
    totals = cents.groupby(summary["Type"]).sum()
    income = int(totals.get("Income", 0))
    expense = int(totals.get("Expense", 0))
    return income / 100, expense / 100, (income - expense) / 100
