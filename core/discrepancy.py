
"""
APEX DISTRIBUTORS
Discrepancy Detection Engine

Pure logic only. Does not allocate payments or write to the database.
"""

from core.calculations import to_money
from core.reconciliation import classify_transaction


def create_discrepancy(
    discrepancy_type,
    transaction,
    explanation,
    invoice_id=None,
    expected_amount=None,
    actual_amount=None,
):
    difference_amount = None

    if expected_amount is not None and actual_amount is not None:
        difference_amount = (
            to_money(actual_amount) - to_money(expected_amount)
        )

    return {
        "transaction_id": transaction.get("id"),
        "invoice_id": invoice_id,
        "discrepancy_type": discrepancy_type,
        "expected_amount": expected_amount,
        "actual_amount": actual_amount,
        "difference_amount": difference_amount,
        "explanation": explanation,
        "status": "open",
    }


def detect_duplicate_receipt(transaction, previous_transactions):
    """Identify an earlier credit with the same reference and amount."""

    reference = transaction.get("reference_number")

    if not isinstance(reference, str) or not reference.strip():
        return None

    try:
        current_amount = to_money(transaction.get("amount"))
    except (ValueError, TypeError, ArithmeticError):
        return None

    current_id = transaction.get("id")

    for previous in previous_transactions:
        if previous.get("id") == current_id:
            continue

        if classify_transaction(previous) != "eligible_credit":
            continue

        if previous.get("reference_number") != reference:
            continue

        try:
            previous_amount = to_money(previous.get("amount"))
        except (ValueError, TypeError, ArithmeticError):
            continue

        if previous_amount == current_amount:
            return previous

    return None


def detect_discrepancies(
    transaction,
    exact_match_result=None,
    consolidated_result=None,
    previous_transactions=None,
):
    """Return discrepancy candidates without modifying financial records."""

    if classify_transaction(transaction) != "eligible_credit":
        return []

    exact_match_result = exact_match_result or {}
    consolidated_result = consolidated_result or {}
    previous_transactions = previous_transactions or []

    discrepancies = []
    recorded_types = set()

    def add_discrepancy(**kwargs):
        discrepancy = create_discrepancy(
            transaction=transaction,
            **kwargs,
        )

        if discrepancy["discrepancy_type"] not in recorded_types:
            discrepancies.append(discrepancy)
            recorded_types.add(discrepancy["discrepancy_type"])

    # 1. Possible duplicate receipt
    previous = detect_duplicate_receipt(
        transaction,
        previous_transactions,
    )

    if previous is not None:
        add_discrepancy(
            discrepancy_type="possible_duplicate",
            explanation=(
                "A previous incoming credit has the same reference "
                "and amount. Verify whether this receipt is duplicated."
            ),
            invoice_id=exact_match_result.get("invoice_id"),
            expected_amount=previous.get("amount"),
            actual_amount=transaction.get("amount"),
        )

    # 2. Overpayment
    if exact_match_result.get("status") == "overpayment_candidate":
        add_discrepancy(
            discrepancy_type="overpayment",
            explanation=(
                "The incoming payment exceeds the invoice's "
                "recorded outstanding balance. Review the excess."
            ),
            invoice_id=exact_match_result.get("invoice_id"),
            expected_amount=exact_match_result.get("outstanding_amount"),
            actual_amount=exact_match_result.get("transaction_amount"),
        )

    # 3. Already-settled invoice
    elif exact_match_result.get("status") == "already_settled":
        add_discrepancy(
            discrepancy_type="possible_duplicate",
            explanation=(
                "The referenced invoice is already settled. Verify "
                "whether this is an additional payment, a duplicate "
                "receipt, or an unrecorded adjustment."
            ),
            invoice_id=exact_match_result.get("invoice_id"),
            expected_amount=0,
            actual_amount=exact_match_result.get("transaction_amount"),
        )

    # 4. Consolidated payment requiring allocation review
    if consolidated_result.get("status") == "consolidated_payment_review":
        outstanding = consolidated_result.get(
            "total_customer_outstanding"
        )

        explanation = (
            "The customer and outstanding invoices were identified, "
            "but individual invoice allocation amounts are unknown. "
            "Manual allocation review is required."
        )

        if outstanding is not None:
            explanation += (
                f" Total customer outstanding balance: {outstanding}."
            )

        add_discrepancy(
            discrepancy_type="consolidated_payment_review",
            explanation=explanation,
            expected_amount=None,
            actual_amount=consolidated_result.get("transaction_amount"),
        )

    reference = transaction.get("reference_number")

    # 5. Unidentified incoming credit
    if not reference:
        add_discrepancy(
            discrepancy_type="unidentified_credit",
            explanation=(
                "Incoming credit has no usable payment reference. "
                "Customer and invoice identification require investigation."
            ),
            actual_amount=transaction.get("amount"),
        )

    # 6. Unsupported or unmatched reference
    elif (
        exact_match_result.get("status") == "manual_review"
        and consolidated_result.get("status")
        != "consolidated_payment_review"
    ):
        add_discrepancy(
            discrepancy_type="unmatched_payment",
            explanation=(
                "The incoming credit contains a reference that could "
                "not be safely matched to an invoice or consolidated "
                "payment. Manual investigation is required."
            ),
            actual_amount=transaction.get("amount"),
        )

    return discrepancies
