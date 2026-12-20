
from core.reconciliation import (
    classify_transaction,
    extract_invoice_reference,
    find_exact_invoice_match,
    evaluate_exact_match,
    evaluate_consolidated_payment,
)


customers = [
    {"id": "C1", "name": "ABC DISTRIBUTORS"}
]

invoices = [
    {
        "id": "I1",
        "invoice_number": "APX-2026-0001",
        "customer_id": "C1",
        "total_amount": "50000.00",
        "amount_paid": "20000.00",
    },
    {
        "id": "I2",
        "invoice_number": "APX-2026-0002",
        "customer_id": "C1",
        "total_amount": "75000.00",
        "amount_paid": "0.00",
    },
]


# PHASE 1: Classification

transaction = {
    "is_opening_balance": True,
    "transaction_type": "credit",
    "reference_number": "PAY-APX-2026-0001",
}

assert classify_transaction(transaction) == "opening_balance"
assert find_exact_invoice_match(transaction, invoices) is None

transaction = {
    "is_opening_balance": False,
    "transaction_type": "debit",
    "reference_number": "PAY-APX-2026-0001",
}

assert classify_transaction(transaction) == "debit"

transaction = {
    "is_opening_balance": False,
    "transaction_type": "credit",
    "reference_number": "PAY-APX-2026-0001",
}

assert classify_transaction(transaction) == "eligible_credit"


# PHASE 1: Exact matching

assert find_exact_invoice_match(
    transaction, invoices
)["invoice_number"] == "APX-2026-0001"

assert extract_invoice_reference(
    "OVER-APX-2026-0002"
) == "APX-2026-0002"

assert extract_invoice_reference("CONSOL-001") is None
assert extract_invoice_reference(None) is None

duplicate_invoices = invoices + [dict(invoices[0])]

assert find_exact_invoice_match(
    transaction, duplicate_invoices
) is None

print("ALL RECONCILIATION PHASE 1 TESTS PASSED")


# PHASE 2: Exact payment validation

transaction = {
    "is_opening_balance": False,
    "transaction_type": "credit",
    "reference_number": "PAY-APX-2026-0001",
    "description": "NEFT CREDIT FROM ABC DISTRIBUTORS",
    "amount": "30000.00",
}

invoice = invoices[0]

assert evaluate_exact_match(
    transaction, invoice, customers
)["status"] == "exact_payment_candidate"

transaction["amount"] = "10000.00"

assert evaluate_exact_match(
    transaction, invoice, customers
)["status"] == "partial_payment_candidate"

transaction["amount"] = "40000.00"

assert evaluate_exact_match(
    transaction, invoice, customers
)["status"] == "overpayment_candidate"

transaction["description"] = "NEFT CREDIT FROM XYZ TRADERS"

assert evaluate_exact_match(
    transaction, invoice, customers
)["status"] == "manual_review"

settled_invoice = dict(invoice, amount_paid="50000.00")
transaction["description"] = "NEFT CREDIT FROM ABC DISTRIBUTORS"
transaction["amount"] = "1000.00"

assert evaluate_exact_match(
    transaction, settled_invoice, customers
)["status"] == "already_settled"

duplicate_customers = customers + [dict(customers[0])]

assert evaluate_exact_match(
    transaction, invoice, duplicate_customers
)["status"] == "manual_review"

print("ALL RECONCILIATION PHASE 2 TESTS PASSED")


# PHASE 3: Consolidated payments

consolidated_transaction = {
    "is_opening_balance": False,
    "transaction_type": "credit",
    "reference_number": "CONSOL-001",
    "description": "NEFT CREDIT - ABC DISTRIBUTORS / CONSOLIDATED",
    "amount": "40000.00",
}

result = evaluate_consolidated_payment(
    consolidated_transaction,
    invoices,
    customers
)

assert result["status"] == "consolidated_payment_review"
assert result["customer_id"] == "C1"
assert len(result["candidate_invoices"]) == 2
assert result["total_customer_outstanding"] == 105000

# No allocation split should be invented.
assert all(
    "allocated_amount" not in candidate
    for candidate in result["candidate_invoices"]
)

# Unknown customer
consolidated_transaction["description"] = (
    "NEFT CREDIT FROM UNKNOWN COMPANY"
)

result = evaluate_consolidated_payment(
    consolidated_transaction,
    invoices,
    customers
)

assert result["status"] == "manual_review"

# Payment exceeds customer outstanding
consolidated_transaction["description"] = (
    "NEFT CREDIT - ABC DISTRIBUTORS / CONSOLIDATED"
)
consolidated_transaction["amount"] = "200000.00"

result = evaluate_consolidated_payment(
    consolidated_transaction,
    invoices,
    customers
)

assert result["status"] == "manual_review"

print("ALL RECONCILIATION PHASE 3 TESTS PASSED")
print("\nALL RECONCILIATION TESTS PASSED SUCCESSFULLY")
