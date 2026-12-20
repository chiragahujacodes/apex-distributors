
from core.discrepancy import (
    detect_discrepancies,
    detect_duplicate_receipt,
)


# --------------------------------------------------
# TEST DATA
# --------------------------------------------------

transaction = {
    "id": "T1",
    "is_opening_balance": False,
    "transaction_type": "credit",
    "reference_number": "PAY-APX-2026-0001",
    "description": "NEFT CREDIT FROM ABC DISTRIBUTORS",
    "amount": 40000.00,
}


# --------------------------------------------------
# TEST 1: OVERPAYMENT
# --------------------------------------------------

exact_result = {
    "status": "overpayment_candidate",
    "invoice_id": "I1",
    "outstanding_amount": 30000.00,
    "transaction_amount": 40000.00,
}

results = detect_discrepancies(
    transaction,
    exact_match_result=exact_result,
)

assert len(results) == 1
assert results[0]["discrepancy_type"] == "overpayment"
assert results[0]["difference_amount"] == 10000.00


# --------------------------------------------------
# TEST 2: ALREADY SETTLED INVOICE
# --------------------------------------------------

exact_result = {
    "status": "already_settled",
    "invoice_id": "I1",
    "transaction_amount": 40000.00,
}

results = detect_discrepancies(
    transaction,
    exact_match_result=exact_result,
)

assert len(results) == 1
assert results[0]["discrepancy_type"] == "possible_duplicate"


# --------------------------------------------------
# TEST 3: IDENTICAL PREVIOUS RECEIPT
# --------------------------------------------------

previous_transactions = [
    {
        "id": "T0",
        "is_opening_balance": False,
        "transaction_type": "credit",
        "reference_number": "PAY-APX-2026-0001",
        "amount": 40000.00,
    }
]

previous = detect_duplicate_receipt(
    transaction,
    previous_transactions,
)

assert previous is not None
assert previous["id"] == "T0"

results = detect_discrepancies(
    transaction,
    previous_transactions=previous_transactions,
)

assert any(
    item["discrepancy_type"] == "possible_duplicate"
    for item in results
)


# --------------------------------------------------
# TEST 4: UNIDENTIFIED CREDIT
# --------------------------------------------------

unidentified_transaction = {
    "id": "T2",
    "is_opening_balance": False,
    "transaction_type": "credit",
    "reference_number": None,
    "description": "UNKNOWN REMITTER",
    "amount": 15000.00,
}

results = detect_discrepancies(unidentified_transaction)

assert len(results) == 1
assert results[0]["discrepancy_type"] == "unidentified_credit"


# --------------------------------------------------
# TEST 5: CONSOLIDATED PAYMENT
# --------------------------------------------------

consolidated_transaction = {
    "id": "T3",
    "is_opening_balance": False,
    "transaction_type": "credit",
    "reference_number": "CONSOL-001",
    "description": "NEFT CREDIT - ABC DISTRIBUTORS / CONSOLIDATED",
    "amount": 40000.00,
}

consolidated_result = {
    "status": "consolidated_payment_review",
    "transaction_amount": 40000.00,
    "total_customer_outstanding": 60000.00,
}

results = detect_discrepancies(
    consolidated_transaction,
    consolidated_result=consolidated_result,
)

assert len(results) == 1
assert results[0]["discrepancy_type"] == "consolidated_payment_review"


# --------------------------------------------------
# TEST 6: UNMATCHED PAYMENT
# --------------------------------------------------

unmatched_result = {
    "status": "manual_review",
    "invoice_id": None,
}

results = detect_discrepancies(
    transaction,
    exact_match_result=unmatched_result,
)

assert len(results) == 1
assert results[0]["discrepancy_type"] == "unmatched_payment"


# --------------------------------------------------
# TEST 7: DEBITS MUST BE IGNORED
# --------------------------------------------------

debit_transaction = {
    "id": "T4",
    "is_opening_balance": False,
    "transaction_type": "debit",
    "reference_number": None,
    "amount": 500.00,
}

results = detect_discrepancies(debit_transaction)

assert results == []


# --------------------------------------------------
# TEST 8: OPENING BALANCES MUST BE IGNORED
# --------------------------------------------------

opening_transaction = {
    "id": "T5",
    "is_opening_balance": True,
    "transaction_type": "credit",
    "reference_number": None,
    "amount": 500.00,
}

results = detect_discrepancies(opening_transaction)

assert results == []


print("ALL DISCREPANCY DETECTION TESTS PASSED")

# TEST 9: CONSOLIDATED PAYMENT MUST NOT SHOW A MISLEADING DIFFERENCE

results = detect_discrepancies(
    consolidated_transaction,
    consolidated_result=consolidated_result,
)

consolidated_discrepancy = next(
    item for item in results
    if item["discrepancy_type"] == "consolidated_payment_review"
)

assert consolidated_discrepancy["expected_amount"] is None
assert consolidated_discrepancy["difference_amount"] is None
assert consolidated_discrepancy["actual_amount"] == 40000.00
assert "60000" in consolidated_discrepancy["explanation"]

print("TEST 9 PASSED: Consolidated payment difference is not misleading.")