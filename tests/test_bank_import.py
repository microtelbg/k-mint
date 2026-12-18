from io import BytesIO
import unittest

from household_expenses.bank_import import SLOTS, merge_files, read_bank_file


CARD = "US Bank Credit Card · 2879"
OTHER_CARD = "US Bank Credit Card · 1582"
CHECKING = "US Bank Checking · 6062"
CHASE = "Chase Checking · 5252"
US = "Date,Transaction,Name,Memo,Amount\n2026-09-01,DEBIT,Shop,,-1.23\n"
CHECK = ("Details,Posting Date,Description,Amount,Type,Balance,Check or Slip #\n"
         "CHECK,09/02/2026,Service,-5.00,CHECK_PAID,10,,\n")


def upload(slot, data):
    file = BytesIO(data.encode())
    file.name = SLOTS[slot].lower() + "_export_DK.csv"
    return file


class BankImportTests(unittest.TestCase):
    def test_wrong_account(self):
        for target in (OTHER_CARD, CHECKING):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "Expected"):
                read_bank_file(target, upload(CARD, US))

    def test_wrong_headers(self):
        with self.assertRaisesRegex(ValueError, "headers"):
            read_bank_file(CARD, upload(CARD, CHECK))

    def test_complete_month_required(self):
        with self.assertRaisesRegex(ValueError, "four"):
            merge_files({})
        sources = {s: read_bank_file(s, upload(s, CHECK if s == CHASE else US)) for s in SLOTS}
        month, merged = merge_files(sources)
        self.assertEqual(month, "2026-09")
        self.assertEqual(merged.getvalue().decode().splitlines(), [
            "transaction_type,date,description,amount", "DEBIT,2026-09-01,Shop,-1.23",
            "DEBIT,2026-09-01,Shop,-1.23", "DEBIT,2026-09-02,Service,-5.00",
            "DEBIT,2026-09-01,Shop,-1.23",
        ])
        sources[CARD] = read_bank_file(CARD, upload(CARD, US.replace("2026-09", "2026-10")))
        with self.assertRaisesRegex(ValueError, "same calendar month"):
            merge_files(sources)
