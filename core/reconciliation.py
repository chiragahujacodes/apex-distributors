
"""
APEX DISTRIBUTORS
Receivables Reconciliation Engine

Phase 1: Transaction classification and exact matching.
Phase 2: Customer and outstanding balance validation.
Phase 3: Consolidated payment candidate detection.

Pure logic only. No database writes or financial updates.
"""

import re

from core.calculations import (
    to_money,
    calculate_outstanding,
)


def classify_transaction(transaction):
    if transaction.get("is_opening_balance") is True:
        return "opening_balance"

    transaction_type = transaction.get("transaction_type")

    if transaction_type == "debit":
        return "debit"

    if transaction_type == "credit":
        return "eligible_credit"

    return "invalid_transaction"


def extract_invoice_reference(reference_number):
    if not isinstance(reference_number, str):
        return None

    reference = reference_number.strip().upper()

    match = re.fullmatch(
        r"(?:PAY|OVER)-(APX-\d{4}-\d{4})",
        reference
    )

    return match.group(1) if match else None


def find_exact_invoice_match(transaction, invoices):
    if classify_transaction(transaction) != "eligible_credit":
        return None

    invoice_number = extract_invoice_reference(
        transaction.get("reference_number")
    )

    if invoice_number is None:
        return None

    matches = [
        invoice for invoice in invoices
        if isinstance(invoice.get("invoice_number"), str)
        and invoice["invoice_number"].strip().upper()
        == invoice_number
    ]

    return matches[0] if len(matches) == 1 else None


def normalize_name(value):
    if not isinstance(value, str):
        return ""

    value = value.upper()
    value = re.sub(r"[^A-Z0-9 ]", " ", value)

    return " ".join(value.split())


def evaluate_exact_match(transaction, invoice, customers):
    result = {
        "status": "manual_review",
        "invoice_id": invoice.get("id"),
        "invoice_number": invoice.get("invoice_number"),
        "transaction_amount": None,
        "outstanding_amount": None,
        "reason": None,
    }

    if classify_transaction(transaction) != "eligible_credit":
        result["reason"] = "Transaction is not eligible."
        return result

    reference = extract_invoice_reference(
        transaction.get("reference_number")
    )

    invoice_number = invoice.get("invoice_number")

    if not isinstance(invoice_number, str):
        result["reason"] = "Invalid invoice number."
        return result

    if reference != invoice_number.strip().upper():
        result["reason"] = "Invoice reference mismatch."
        return result

    customer_matches = [
        customer for customer in customers
        if customer.get("id") == invoice.get("customer_id")
    ]

    if len(customer_matches) != 1:
        result["reason"] = "Customer not uniquely identified."
        return result

    customer_name = normalize_name(
        customer_matches[0].get("name")
    )

    description = normalize_name(
        transaction.get("description")
    )

    if not customer_name:
        result["reason"] = "Customer name unavailable."
        return result

    if f" {customer_name} " not in f" {description} ":
        result["reason"] = "Customer identity not confirmed."
        return result

    try:
        amount = to_money(transaction.get("amount"))

        outstanding = calculate_outstanding(
            invoice.get("total_amount"),
            invoice.get("amount_paid")
        )

    except (ValueError, TypeError, ArithmeticError):
        result["reason"] = "Invalid financial data."
        return result

    result["transaction_amount"] = amount
    result["outstanding_amount"] = outstanding

    if amount <= 0:
        result["reason"] = "Transaction amount must be positive."
        return result

    if outstanding == 0:
        result["status"] = "already_settled"
        result["reason"] = "Invoice has no outstanding balance."
        return result

    if amount > outstanding:
        result["status"] = "overpayment_candidate"
        result["reason"] = "Transaction exceeds outstanding balance."
        return result

    if amount == outstanding:
        result["status"] = "exact_payment_candidate"
        result["reason"] = "Exact outstanding amount received."
        return result

    result["status"] = "partial_payment_candidate"
    result["reason"] = "Partial payment candidate identified."

    return result


def evaluate_consolidated_payment(transaction, invoices, customers):
    """
    Identify outstanding invoices for a consolidated receipt.

    Does not guess the invoice allocation split.
    Returns candidate invoices for manual review.
    """

    result = {
        "status": "manual_review",
        "customer_id": None,
        "customer_name": None,
        "transaction_amount": None,
        "candidate_invoices": [],
        "total_customer_outstanding": None,
        "reason": None,
    }

    if classify_transaction(transaction) != "eligible_credit":
        result["reason"] = "Transaction is not eligible."
        return result

    reference = transaction.get("reference_number")

    if not isinstance(reference, str) or not re.fullmatch(
        r"CONSOL-\d{3}", reference.strip().upper()
    ):
        result["reason"] = "Not a supported consolidated reference."
        return result

    try:
        amount = to_money(transaction.get("amount"))
    except (ValueError, TypeError, ArithmeticError):
        result["reason"] = "Invalid transaction amount."
        return result

    if amount <= 0:
        result["reason"] = "Transaction amount must be positive."
        return result

    result["transaction_amount"] = amount

    description = normalize_name(
        transaction.get("description")
    )

    matched_customers = []

    for customer in customers:
        name = normalize_name(customer.get("name"))

        if name and f" {name} " in f" {description} ":
            matched_customers.append(customer)

    if len(matched_customers) != 1:
        result["reason"] = (
            "Customer could not be identified uniquely from description."
        )
        return result

    customer = matched_customers[0]
    customer_id = customer.get("id")

    if customer_id is None:
        result["reason"] = "Customer ID is unavailable."
        return result

    result["customer_id"] = customer_id
    result["customer_name"] = customer.get("name")

    candidates = []
    total_outstanding = to_money(0)

    for invoice in invoices:
        if invoice.get("customer_id") != customer_id:
            continue

        try:
            outstanding = calculate_outstanding(
                invoice.get("total_amount"),
                invoice.get("amount_paid")
            )
        except (ValueError, TypeError, ArithmeticError):
            result["reason"] = "Invalid invoice financial data."
            return result

        if outstanding <= 0:
            continue

        candidates.append({
            "invoice_id": invoice.get("id"),
            "invoice_number": invoice.get("invoice_number"),
            "outstanding_amount": outstanding,
        })

        total_outstanding += outstanding

    result["candidate_invoices"] = candidates
    result["total_customer_outstanding"] = total_outstanding

    if not candidates:
        result["reason"] = "Customer has no outstanding invoices."
        return result

    if amount > total_outstanding:
        result["reason"] = (
            "Payment exceeds the customer's total outstanding balance."
        )
        return result

    result["status"] = "consolidated_payment_review"
    result["reason"] = (
        "Customer identified and outstanding invoices found. "
        "Individual allocation amounts require confirmation."
    )

    return result
