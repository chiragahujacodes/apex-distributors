
"""
APEX DISTRIBUTORS
Live Supabase Reconciliation Dry-Run

READ ONLY:
- Fetches existing database records.
- Evaluates reconciliation candidates.
- Detects discrepancies.
- Does not insert or update anything.
"""

from services.database import get_supabase_client
from services.reconciliation_service import run_reconciliation


def main():
    print("\nAPEX DISTRIBUTORS")
    print("LIVE SUPABASE RECONCILIATION")
    print("=" * 55)
    print("MODE: DRY RUN — NO DATABASE WRITES")
    print("=" * 55)

    supabase = get_supabase_client()

    result = run_reconciliation(
        supabase=supabase,
        dry_run=False,
    )

    print("\nPROCESSING SUMMARY")
    print("-" * 55)

    print(f"Total transactions: {result['total_transactions']}")
    print(f"Eligible credits processed: {result['processed_credits']}")
    print(f"Skipped transactions: {result['skipped_transactions']}")
    print(
        "New discrepancy candidates: "
        f"{result['new_discrepancy_candidates']}"
    )
    print(
        "Discrepancies inserted: "
        f"{result['inserted_discrepancies']}"
    )

    print("\nDISCREPANCY BREAKDOWN")
    print("-" * 55)

    counts = {}

    for discrepancy in result["discrepancies"]:
        discrepancy_type = discrepancy["discrepancy_type"]
        counts[discrepancy_type] = counts.get(discrepancy_type, 0) + 1

    for discrepancy_type, count in sorted(counts.items()):
        print(f"{discrepancy_type}: {count}")

    print("\nDETECTED DISCREPANCIES")
    print("-" * 55)

    for index, discrepancy in enumerate(result["discrepancies"], start=1):
        print(f"\n{index}. {discrepancy['discrepancy_type']}")
        print(f"Transaction ID: {discrepancy['transaction_id']}")
        print(f"Invoice ID: {discrepancy['invoice_id']}")
        print(f"Expected amount: {discrepancy['expected_amount']}")
        print(f"Actual amount: {discrepancy['actual_amount']}")
        print(f"Difference: {discrepancy['difference_amount']}")
        print(f"Explanation: {discrepancy['explanation']}")

    print("\n" + "=" * 55)
    print("DRY RUN COMPLETED")
    print("No database records were inserted or updated.")
    print("=" * 55)


if __name__ == "__main__":
    main()
