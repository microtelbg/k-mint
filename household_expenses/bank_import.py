import csv
import re
from datetime import datetime
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path


# In the order used by the household's manual monthly merge.
SLOTS = {
    "US Bank Credit Card · 2879": "Credit Card - 2879",
    "US Bank Checking · 6062": "Checking - 6062",
    "Chase Checking · 5252": "Chase5252",
    "US Bank Credit Card · 1582": "Credit Card - 1582",
}
US_HEADERS = {"Date", "Transaction", "Name", "Memo", "Amount"}
CHASE_HEADERS = {"Details", "Posting Date", "Description", "Amount", "Type", "Balance", "Check or Slip #"}


def read_bank_file(slot, upload):
    prefix = SLOTS[slot]
    name = Path(upload.name).name
    if not re.match(re.escape(prefix) + r"(?=[_. -])", name, re.I) or not name.lower().endswith(".csv"):
        raise ValueError(f"Expected {slot}: choose a CSV starting with {prefix}.")
    chase = prefix.startswith("Chase")
    raw = upload.getvalue()
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw.decode("cp1252")
    reader = csv.DictReader(StringIO(content, newline=""), strict=True)
    required = CHASE_HEADERS if chase else US_HEADERS
    headers = reader.fieldnames or []
    if not required.issubset(headers) or len(headers) != len(set(headers)):
        raise ValueError(f"Unexpected column headers for {slot}.")
    rows = []
    for record in reader:
        # Chase exports may have an extra empty field after the last column.
        if any(record.get(None, [])) or any(record[key] is None for key in required):
            raise ValueError(f"Unexpected number of fields on row {reader.line_num}.")
        try:
            date = datetime.strptime(record["Posting Date" if chase else "Date"].strip(),
                                     "%m/%d/%Y" if chase else "%Y-%m-%d").date()
            kind = record["Details" if chase else "Transaction"].strip().upper()
            if chase and kind == "CHECK":
                kind = "DEBIT"
            amount = record["Amount"].strip()
            if not re.fullmatch(r"[+-]?\d+(?:\.\d{1,2})?", amount):
                raise ValueError("Expected a signed dollar amount with at most two decimal places.")
            value = Decimal(amount)
            if kind not in ("CREDIT", "DEBIT") or (kind == "DEBIT" and value > 0) or (kind == "CREDIT" and value < 0):
                raise ValueError("Transaction type and signed amount must agree.")
        except ValueError as exc:
            raise ValueError(f"Invalid {slot} row {reader.line_num}: {exc}") from exc
        rows.append((kind, date.isoformat(), record["Description" if chase else "Name"], amount))
    if not rows:
        raise ValueError(f"No transactions found for {slot}.")
    return rows


def merge_files(sources):
    if sources.keys() != SLOTS.keys():
        raise ValueError("Supply all four account exports.")
    months = {row[1][:7] for rows in sources.values() for row in rows}
    if len(months) != 1:
        raise ValueError("All four files must contain transactions from the same calendar month.")
    month = months.pop()
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["transaction_type", "date", "description", "amount"])
    for slot in SLOTS:
        writer.writerows(sources[slot])
    file = BytesIO(output.getvalue().encode("utf-8"))
    file.size = len(file.getvalue())
    file.name = f"{month}_transactions.csv"
    return month, file
