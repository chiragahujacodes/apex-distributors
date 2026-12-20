"""Generate deterministic simulated bank transactions for APEX DISTRIBUTORS.

Historical receipts represent amounts already included in invoices.amount_paid.
New receipts represent fresh bank activity and must be reconciled separately.
This module never updates invoices or creates payment allocations.
"""

import argparse
import hashlib
import json
import random
import tomllib
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from supabase import create_client


SEED = 73
REFERENCE_DATE = date(2026, 12, 20)
ROOT = Path(__file__).resolve().parents[1]
SECRETS_FILE = ROOT / ".streamlit" / "secrets.toml"
CENT = Decimal("0.01")


def money(value):
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def get_supabase_client():
    if not SECRETS_FILE.exists():
        raise FileNotFoundError("Supabase secrets file was not found.")
    with SECRETS_FILE.open("rb") as file:
        secrets = tomllib.load(file)
    url = secrets.get("SUPABASE_URL")
    key = secrets.get("SUPABASE_KEY")
    if not url or not key:
        raise ValueError("Supabase credentials are missing.")
    return create_client(url, key)


def fetch_source_data(supabase):
    invoices_response = supabase.table("invoices").select(
        "id, invoice_number, customer_id, invoice_date, due_date, "
        "total_amount, amount_paid, status"
    ).execute()
    customers_response = supabase.table("customers").select(
        "id, customer_code, name"
    ).execute()

    invoices = invoices_response.data or []
    customers = customers_response.data or []
    if not invoices:
        raise RuntimeError("No invoices found. Load the sample dataset first.")
    if not customers:
        raise RuntimeError("No customers found. Load the sample dataset first.")

    customer_ids = {customer["id"] for customer in customers}
    for invoice in invoices:
        if invoice["customer_id"] not in customer_ids:
            raise RuntimeError(
                f"Invoice {invoice['invoice_number']} has no valid customer."
            )
        total = money(invoice["total_amount"])
        paid = money(invoice["amount_paid"])
        if total <= 0 or paid < 0:
            raise RuntimeError(
                f"Invalid financial values on {invoice['invoice_number']}."
            )
    return invoices, customers


def stable_id(label):
    digest = hashlib.sha256(label.encode("utf-8")).hexdigest()[:20].upper()
    return f"APX-SIM-{digest}"


def transaction_timestamp(rng, start_date, end_date):
    days = (end_date - start_date).days
    chosen_date = start_date + timedelta(days=rng.randint(0, max(days, 0)))
    chosen_time = time(
        hour=rng.randint(9, 17),
        minute=rng.choice([0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55]),
        second=rng.randint(0, 59),
        tzinfo=timezone(timedelta(hours=5, minutes=30)),
    )
    return datetime.combine(chosen_date, chosen_time).isoformat()


def make_transaction(rng, *, label, amount, txn_date, description,
                     reference_number, scenario, transaction_type="credit",
                     receipt_stage=None):
    amount = money(amount)
    if amount <= 0:
        raise ValueError(f"Transaction {label} must have a positive amount.")
    raw_data = {
        "simulator": "apex_bank_simulator_v1",
        "scenario": scenario,
        "receipt_stage": receipt_stage,
        "generated_for": "hackathon_demo",
    }
    return {
        "external_transaction_id": stable_id(label),
        "transaction_date": txn_date,
        "description": description,
        "reference_number": reference_number,
        "amount": str(amount),
        "transaction_type": transaction_type,
        "source": "simulated_bank",
        "raw_data": raw_data,
    }


def generate_transactions(invoices, customers):
    rng = random.Random(SEED)
    customer_by_id = {customer["id"]: customer for customer in customers}
    transactions = []
    historical_count = 0
    new_single_count = 0
    multi_count = 0
    overpayment_count = 0
    duplicate_count = 0

    # Historical receipts: collectively represent each invoice's opening
    # amount_paid. They are evidence only and must not be added again.
    for invoice in sorted(invoices, key=lambda row: row["invoice_number"]):
        paid = money(invoice["amount_paid"])
        if paid <= 0:
            continue
        customer = customer_by_id[invoice["customer_id"]]
        invoice_date = date.fromisoformat(invoice["invoice_date"])
        txn_date = transaction_timestamp(
            rng, invoice_date, min(REFERENCE_DATE, invoice_date + timedelta(days=30))
        )
        transactions.append(make_transaction(
            rng,
            label=f"historical:{invoice['invoice_number']}",
            amount=paid,
            txn_date=txn_date,
            description=f"NEFT CREDIT FROM {customer['name'].upper()}",
            reference_number=f"HIST-{invoice['invoice_number']}",
            scenario="historical_invoice_receipt",
            receipt_stage="historical_opening_balance",
        ))
        historical_count += 1

    # Partition outstanding invoices into disjoint scenario groups. This avoids
    # accidentally simulating multiple unrelated payments against the same
    # invoice in the single, consolidated, and overpayment scenarios.
    outstanding = []
    for invoice in invoices:
        balance = money(invoice["total_amount"]) - money(invoice["amount_paid"])
        if balance > 0:
            outstanding.append((invoice, balance))

    grouped_outstanding = {}
    for invoice, balance in outstanding:
        grouped_outstanding.setdefault(invoice["customer_id"], []).append((invoice, balance))

    eligible_groups = [items for items in grouped_outstanding.values() if len(items) >= 2]
    rng.shuffle(eligible_groups)
    if len(eligible_groups) < 15:
        raise RuntimeError(
            "The dataset needs at least 15 customers with two outstanding invoices "
            "for consolidated-payment scenarios."
        )

    # Reserve two invoices from each of 15 different customers for 15
    # consolidated receipts (30 invoices total).
    multi_pairs = [items[:2] for items in eligible_groups[:15]]
    multi_invoice_ids = {
        invoice["id"] for pair in multi_pairs for invoice, _ in pair
    }
    remaining_outstanding = [
        item for item in outstanding if item[0]["id"] not in multi_invoice_ids
    ]
    rng.shuffle(remaining_outstanding)

    if len(remaining_outstanding) < 35:
        raise RuntimeError(
            "At least 35 additional outstanding invoices are required for "
            "single-invoice and overpayment scenarios."
        )

    single_invoice_items = remaining_outstanding[:25]
    overpayment_items = remaining_outstanding[25:35]

    # New single-invoice receipts: 20 exact-balance payments and 5 partial
    # payments, each against a different invoice.
    for index, (invoice, balance) in enumerate(single_invoice_items, start=1):
        customer = customer_by_id[invoice["customer_id"]]
        if index % 5 == 0:
            amount = money(balance * Decimal("0.40"))
            scenario = "new_partial_payment"
        else:
            amount = balance
            scenario = "new_exact_outstanding_payment"
        txn_date = transaction_timestamp(
            rng, REFERENCE_DATE - timedelta(days=14), REFERENCE_DATE
        )
        transactions.append(make_transaction(
            rng,
            label=f"new-single:{invoice['invoice_number']}",
            amount=amount,
            txn_date=txn_date,
            description=f"IMPS CREDIT FROM {customer['name'].upper()}",
            reference_number=f"PAY-{invoice['invoice_number']}",
            scenario=scenario,
            receipt_stage="new_receipt",
        ))
        new_single_count += 1

    # Each consolidated receipt represents a payment from one customer that
    # collectively covers 50% of the remaining balance on two distinct
    # invoices. Invoice IDs and allocation details are deliberately omitted.
    for index, pair in enumerate(multi_pairs, start=1):
        amount = money(
            pair[0][1] * Decimal("0.50")
            + pair[1][1] * Decimal("0.50")
        )
        customer_name = customer_by_id[pair[0][0]["customer_id"]]["name"]
        txn_date = transaction_timestamp(
            rng, REFERENCE_DATE - timedelta(days=12), REFERENCE_DATE
        )
        transactions.append(make_transaction(
            rng,
            label=f"new-multi:{index}",
            amount=amount,
            txn_date=txn_date,
            description=f"NEFT CREDIT - {customer_name.upper()} / CONSOLIDATED",
            reference_number=f"CONSOL-{index:03d}",
            scenario="new_consolidated_receipt",
            receipt_stage="new_receipt",
        ))
        multi_count += 1

    # New overpayments: these use a separate set of 10 invoices, each with
    # a receipt greater than its opening outstanding balance.
    for index, (invoice, balance) in enumerate(overpayment_items, start=1):
        customer = customer_by_id[invoice["customer_id"]]
        extra = money(max(Decimal("500"), balance * Decimal("0.08")))
        amount = money(balance + extra)
        txn_date = transaction_timestamp(
            rng, REFERENCE_DATE - timedelta(days=10), REFERENCE_DATE
        )
        transactions.append(make_transaction(
            rng,
            label=f"new-overpay:{invoice['invoice_number']}",
            amount=amount,
            txn_date=txn_date,
            description=f"RTGS CREDIT FROM {customer['name'].upper()}",
            reference_number=f"OVER-{invoice['invoice_number']}",
            scenario="new_overpayment",
            receipt_stage="new_receipt",
        ))
        overpayment_count += 1

    # Duplicate-looking receipts against invoices already fully settled.
    settled = [
        invoice for invoice in invoices
        if money(invoice["amount_paid"]) >= money(invoice["total_amount"])
    ]
    rng.shuffle(settled)
    if len(settled) < 15:
        raise RuntimeError("At least 15 settled invoices are required.")
    for index, invoice in enumerate(settled[:15], start=1):
        customer = customer_by_id[invoice["customer_id"]]
        amount = money(invoice["total_amount"])
        txn_date = transaction_timestamp(
            rng, REFERENCE_DATE - timedelta(days=7), REFERENCE_DATE
        )
        transactions.append(make_transaction(
            rng,
            label=f"duplicate:{invoice['invoice_number']}",
            amount=amount,
            txn_date=txn_date,
            description=f"NEFT CREDIT FROM {customer['name'].upper()}",
            reference_number=f"PAY-{invoice['invoice_number']}",
            scenario="possible_duplicate_receipt",
            receipt_stage="new_receipt",
        ))
        duplicate_count += 1

    # Unidentified incoming credits: no dependable invoice reference.
    for index in range(1, 26):
        amount = money(rng.randrange(5000, 150001, 500))
        txn_date = transaction_timestamp(
            rng, REFERENCE_DATE - timedelta(days=20), REFERENCE_DATE
        )
        transactions.append(make_transaction(
            rng,
            label=f"unidentified:{index}",
            amount=amount,
            txn_date=txn_date,
            description=rng.choice([
                "UPI CREDIT - UNKNOWN REMITTER",
                "NEFT CREDIT - DETAILS UNAVAILABLE",
                "IMPS CREDIT - REF NOT PROVIDED",
            ]),
            reference_number=None,
            scenario="unidentified_incoming_credit",
            receipt_stage="new_receipt",
        ))

    # Unrelated incoming credits, such as refunds or interest.
    for index in range(1, 16):
        amount = money(rng.randrange(500, 25001, 100))
        txn_date = transaction_timestamp(
            rng, REFERENCE_DATE - timedelta(days=20), REFERENCE_DATE
        )
        transactions.append(make_transaction(
            rng,
            label=f"unrelated-credit:{index}",
            amount=amount,
            txn_date=txn_date,
            description=rng.choice([
                "BANK INTEREST CREDIT",
                "VENDOR REFUND CREDIT",
                "CASHBACK CREDIT",
            ]),
            reference_number=f"MISC-CR-{index:03d}",
            scenario="unrelated_incoming_credit",
            receipt_stage=None,
        ))

    # Bank debits are not customer receipts and should be excluded from
    # receivables reconciliation.
    for index in range(1, 16):
        amount = money(rng.randrange(500, 30001, 100))
        txn_date = transaction_timestamp(
            rng, REFERENCE_DATE - timedelta(days=20), REFERENCE_DATE
        )
        transactions.append(make_transaction(
            rng,
            label=f"unrelated-debit:{index}",
            amount=amount,
            txn_date=txn_date,
            description=rng.choice([
                "BANK CHARGES",
                "UTILITY BILL PAYMENT",
                "SUPPLIER PAYMENT",
            ]),
            reference_number=f"MISC-DR-{index:03d}",
            scenario="unrelated_bank_debit",
            transaction_type="debit",
        ))

    ids = [row["external_transaction_id"] for row in transactions]
    if len(ids) != len(set(ids)):
        raise RuntimeError("Generated duplicate external transaction IDs.")
    if len(transactions) != len(ids):
        raise RuntimeError("Transaction generation validation failed.")

    summary = {
        "historical_receipts": historical_count,
        "new_single_invoice_receipts": new_single_count,
        "new_multi_invoice_receipts": multi_count,
        "new_overpayments": overpayment_count,
        "possible_duplicate_receipts": duplicate_count,
        "unidentified_credits": 25,
        "unrelated_credits": 15,
        "unrelated_debits": 15,
        "total": len(transactions),
    }
    return transactions, summary


def validate_transactions(transactions):
    required = {
        "external_transaction_id", "transaction_date", "description",
        "reference_number", "amount", "transaction_type", "source", "raw_data",
    }
    for row in transactions:
        if set(row) != required:
            raise ValueError("Generated transaction has an unexpected schema.")
        if money(row["amount"]) <= 0:
            raise ValueError("Transaction amounts must be positive.")
        if row["transaction_type"] not in {"credit", "debit"}:
            raise ValueError("Invalid transaction type.")
        if row["source"] != "simulated_bank":
            raise ValueError("Unexpected transaction source.")
        datetime.fromisoformat(row["transaction_date"])
        json.dumps(row["raw_data"])
    return True


def print_summary(transactions, summary):
    print("\n========== BANK SIMULATOR DRY RUN ==========")
    for label, count in summary.items():
        print(f"{label.replace('_', ' ').title():35} {count}")
    credit_total = sum(
        (money(row["amount"]) for row in transactions if row["transaction_type"] == "credit"),
        Decimal("0.00"),
    )
    debit_total = sum(
        (money(row["amount"]) for row in transactions if row["transaction_type"] == "debit"),
        Decimal("0.00"),
    )
    print(f"\nTotal incoming credits: INR {credit_total:,.2f}")
    print(f"Total bank debits:      INR {debit_total:,.2f}")
    print("Transaction validation: PASSED")
    print("Invoice balances changed: NO")
    print("Payment allocations created: NO")
    print("Database records changed: NO (dry run)")


def insert_transactions(supabase, transactions):
    # Upsert makes rerunning the same deterministic dataset safe.
    # Existing transaction IDs are updated, not duplicated.
    batch_size = 100
    for start in range(0, len(transactions), batch_size):
        batch = transactions[start:start + batch_size]
        supabase.table("bank_transactions").upsert(
            batch, on_conflict="external_transaction_id"
        ).execute()
    print(f"\nDatabase insertion: SUCCESS ({len(transactions)} transactions upserted)")


def main():
    parser = argparse.ArgumentParser(
        description="Generate deterministic simulated bank transactions."
    )
    parser.add_argument(
        "--insert", action="store_true",
        help="Upsert generated transactions into Supabase. Default is dry-run.",
    )
    args = parser.parse_args()

    supabase = get_supabase_client()
    invoices, customers = fetch_source_data(supabase)
    transactions, summary = generate_transactions(invoices, customers)
    validate_transactions(transactions)
    print_summary(transactions, summary)

    if args.insert:
        print("\nInsertion requested.")
        insert_transactions(supabase, transactions)
    else:
        print("\nDRY RUN ONLY. No database records were changed.")
        print("Use --insert after reviewing the output to save transactions.")


if __name__ == "__main__":
    main()
