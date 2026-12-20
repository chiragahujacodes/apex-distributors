
from types import SimpleNamespace

from services.reconciliation_service import run_reconciliation


class FakeQuery:
    def __init__(self, database, table_name):
        self.database = database
        self.table_name = table_name
        self.start = 0
        self.end = None
        self.insert_payload = None

    def select(self, columns="*"):
        return self

    def range(self, start, end):
        self.start = start
        self.end = end
        return self

    def insert(self, payload):
        self.insert_payload = payload
        return self

    def execute(self):
        if self.insert_payload is not None:
            self.database.tables[self.table_name].extend(
                self.insert_payload
            )
            return SimpleNamespace(data=self.insert_payload)

        rows = self.database.tables[self.table_name]

        if self.end is None:
            selected = rows[self.start:]
        else:
            selected = rows[self.start:self.end + 1]

        return SimpleNamespace(data=selected)


class FakeTable:
    def __init__(self, database, table_name):
        self.database = database
        self.table_name = table_name

    def select(self, columns="*"):
        return FakeQuery(self.database, self.table_name)

    def insert(self, payload):
        return FakeQuery(
            self.database,
            self.table_name,
        ).insert(payload)


class FakeSupabase:
    def __init__(self, tables):
        self.tables = tables

    def table(self, table_name):
        return FakeTable(self, table_name)


def create_database():
    return FakeSupabase({
        "customers": [],
        "invoices": [],
        "discrepancies": [],
        "bank_transactions": [
            {
                "id": "T1",
                "transaction_date": "2026-12-20T10:00:00Z",
                "is_opening_balance": False,
                "transaction_type": "credit",
                "reference_number": None,
                "description": "UNKNOWN REMITTER",
                "amount": "15000.00",
            },
            {
                "id": "T2",
                "transaction_date": "2026-12-20T11:00:00Z",
                "is_opening_balance": False,
                "transaction_type": "credit",
                "reference_number": "UNKNOWN-REF-123",
                "description": "UNMATCHED PAYMENT",
                "amount": "20000.00",
            },
            {
                "id": "T3",
                "transaction_date": "2026-12-20T12:00:00Z",
                "is_opening_balance": True,
                "transaction_type": "credit",
                "reference_number": None,
                "description": "OPENING BALANCE",
                "amount": "5000.00",
            },
            {
                "id": "T4",
                "transaction_date": "2026-12-20T13:00:00Z",
                "is_opening_balance": False,
                "transaction_type": "debit",
                "reference_number": None,
                "description": "BANK CHARGE",
                "amount": "500.00",
            },
        ],
    })


# TEST 1: DRY RUN DOES NOT INSERT

database = create_database()

result = run_reconciliation(
    database,
    dry_run=True,
    page_size=2,
)

assert result["dry_run"] is True
assert result["total_transactions"] == 4
assert result["processed_credits"] == 2
assert result["skipped_transactions"] == 2
assert result["new_discrepancy_candidates"] == 2
assert result["inserted_discrepancies"] == 0

assert len(database.tables["discrepancies"]) == 0

print("TEST 1 PASSED: Dry run does not write to database.")


# TEST 2: MISSING AND UNSUPPORTED REFERENCES ARE DETECTED

types = {
    item["discrepancy_type"]
    for item in result["discrepancies"]
}

assert "unidentified_credit" in types
assert "unmatched_payment" in types

print("TEST 2 PASSED: Unidentified and unmatched credits detected.")


# TEST 3: WRITE MODE INSERTS NEW DISCREPANCIES

write_result = run_reconciliation(
    database,
    dry_run=False,
    page_size=2,
)

assert write_result["inserted_discrepancies"] == 2
assert len(database.tables["discrepancies"]) == 2

print("TEST 3 PASSED: Discrepancies inserted.")


# TEST 4: REPEATED RUN DOES NOT INSERT DUPLICATES

repeat_result = run_reconciliation(
    database,
    dry_run=False,
    page_size=2,
)

assert repeat_result["new_discrepancy_candidates"] == 0
assert repeat_result["inserted_discrepancies"] == 0
assert len(database.tables["discrepancies"]) == 2

print("TEST 4 PASSED: Repeated run does not duplicate records.")


# TEST 5: OPENING BALANCES AND DEBITS ARE NEVER PROCESSED

assert all(
    item["transaction_id"] not in ("T3", "T4")
    for item in database.tables["discrepancies"]
)

print("TEST 5 PASSED: Opening balances and debits excluded.")

print("\nALL RECONCILIATION SERVICE TESTS PASSED")
