
"""
APEX DISTRIBUTORS
Database Reconciliation Service

Fetches bank transactions, evaluates payment candidates,
detects discrepancies, and optionally persists new discrepancies.

Dry-run is enabled by default.
This service does not allocate payments or update invoice balances.
"""

from decimal import Decimal

from core.discrepancy import detect_discrepancies
from core.reconciliation import (
    classify_transaction,
    find_exact_invoice_match,
    evaluate_exact_match,
    evaluate_consolidated_payment,
)


DEFAULT_PAGE_SIZE = 500
INSERT_BATCH_SIZE = 100


def _fetch_all(supabase, table_name, page_size=DEFAULT_PAGE_SIZE):
    """Fetch every row from a Supabase table using pagination."""

    rows = []
    offset = 0

    while True:
        response = (
            supabase.table(table_name)
            .select("*")
            .range(offset, offset + page_size - 1)
            .execute()
        )

        batch = response.data or []
        rows.extend(batch)

        if len(batch) < page_size:
            break

        offset += page_size

    return rows


def _json_safe(value):
    """Convert Decimal values into JSON-safe strings."""

    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, dict):
        return {
            key: _json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [_json_safe(item) for item in value]

    return value


def _transaction_sort_key(transaction):
    """Provide stable chronological ordering."""

    return (
        str(transaction.get("transaction_date") or ""),
        str(transaction.get("id") or ""),
    )


def _existing_discrepancy_keys(supabase, page_size=DEFAULT_PAGE_SIZE):
    """
    Return existing (transaction_id, discrepancy_type) pairs.
    Used to avoid inserting the same discrepancy again.
    """

    rows = []
    offset = 0

    while True:
        response = (
            supabase.table("discrepancies")
            .select("transaction_id,discrepancy_type")
            .range(offset, offset + page_size - 1)
            .execute()
        )

        batch = response.data or []
        rows.extend(batch)

        if len(batch) < page_size:
            break

        offset += page_size

    return {
        (row.get("transaction_id"), row.get("discrepancy_type"))
        for row in rows
        if row.get("transaction_id") is not None
    }


def _persist_discrepancies(supabase, discrepancies):
    """Insert discrepancy records in batches."""

    inserted = 0

    for start in range(0, len(discrepancies), INSERT_BATCH_SIZE):
        batch = discrepancies[start:start + INSERT_BATCH_SIZE]

        payload = [
            _json_safe(discrepancy)
            for discrepancy in batch
        ]

        supabase.table("discrepancies").insert(payload).execute()
        inserted += len(payload)

    return inserted


def run_reconciliation(
    supabase,
    dry_run=True,
    page_size=DEFAULT_PAGE_SIZE,
):
    """
    Run reconciliation and discrepancy detection.

    Args:
        supabase:
            Connected Supabase client.

        dry_run:
            True: calculate candidates without inserting.
            False: insert newly identified discrepancies.

        page_size:
            Supabase pagination size.

    Returns:
        Summary dictionary containing processing results.
    """

    if page_size <= 0:
        raise ValueError("page_size must be positive.")

    # Fetch required source data
    transactions = _fetch_all(
        supabase,
        "bank_transactions",
        page_size,
    )

    invoices = _fetch_all(
        supabase,
        "invoices",
        page_size,
    )

    customers = _fetch_all(
        supabase,
        "customers",
        page_size,
    )

    existing_keys = _existing_discrepancy_keys(
        supabase,
        page_size,
    )

    transactions.sort(key=_transaction_sort_key)

    previous_transactions = []
    candidate_discrepancies = []
    candidate_keys = set()

    processed_credits = 0
    skipped_transactions = 0

    for transaction in transactions:

        classification = classify_transaction(transaction)

        # Opening balances, debits and invalid records are excluded.
        if classification != "eligible_credit":
            skipped_transactions += 1

            # Keep only eligible credits in duplicate detection history.
            continue

        processed_credits += 1

        exact_result = {
            "status": "manual_review",
            "invoice_id": None,
            "reason": "No unique invoice match was established.",
        }

        matched_invoice = find_exact_invoice_match(
            transaction,
            invoices,
        )

        if matched_invoice is not None:
            exact_result = evaluate_exact_match(
                transaction,
                matched_invoice,
                customers,
            )

        consolidated_result = evaluate_consolidated_payment(
            transaction,
            invoices,
            customers,
        )

        detected = detect_discrepancies(
            transaction,
            exact_match_result=exact_result,
            consolidated_result=consolidated_result,
            previous_transactions=previous_transactions,
        )

        for discrepancy in detected:
            key = (
                discrepancy.get("transaction_id"),
                discrepancy.get("discrepancy_type"),
            )

            if key in existing_keys or key in candidate_keys:
                continue

            candidate_discrepancies.append(discrepancy)
            candidate_keys.add(key)

        # Only earlier eligible credits are used for duplicate detection.
        previous_transactions.append(transaction)

    inserted_count = 0

    if not dry_run and candidate_discrepancies:
        inserted_count = _persist_discrepancies(
            supabase,
            candidate_discrepancies,
        )

    return {
        "dry_run": dry_run,
        "total_transactions": len(transactions),
        "processed_credits": processed_credits,
        "skipped_transactions": skipped_transactions,
        "new_discrepancy_candidates": len(candidate_discrepancies),
        "inserted_discrepancies": inserted_count,
        "discrepancies": candidate_discrepancies,
    }
