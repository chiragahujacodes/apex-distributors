import argparse
import random
import tomllib
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from supabase import create_client


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

SEED = 42
REFERENCE_DATE = date(2026, 12, 20)

ROOT = Path(__file__).resolve().parents[1]
SECRETS_FILE = ROOT / ".streamlit" / "secrets.toml"

CUSTOMER_NAMES = [
    ("Aarav Retail Distributors", "Pune", "Maharashtra"),
    ("BluePeak Mart", "Bengaluru", "Karnataka"),
    ("Crestline Traders", "Hyderabad", "Telangana"),
    ("Delta Wholesale House", "Chennai", "Tamil Nadu"),
    ("Evergreen Retail Supply", "Kochi", "Kerala"),
    ("Frontier Consumer Goods", "Jaipur", "Rajasthan"),
    ("Greenfield Stores", "Ahmedabad", "Gujarat"),
    ("Horizon Trading Company", "Indore", "Madhya Pradesh"),
    ("Indus Market Supplies", "Delhi", "Delhi"),
    ("Jupiter Retail Network", "Lucknow", "Uttar Pradesh"),
    ("Keystone Distributors", "Nagpur", "Maharashtra"),
    ("Lakeview Wholesale", "Coimbatore", "Tamil Nadu"),
    ("Meridian General Traders", "Patna", "Bihar"),
    ("Northstar Retail Supply", "Chandigarh", "Chandigarh"),
    ("Orchid Commercial Stores", "Mysuru", "Karnataka"),
]

CONTACT_NAMES = [
    "Aarav Mehta", "Riya Sharma", "Kabir Rao",
    "Ananya Nair", "Ishaan Patel", "Meera Iyer",
    "Arjun Verma", "Diya Kapoor", "Vivaan Joshi",
    "Sara Menon", "Reyansh Gupta", "Aditi Das",
    "Advait Kulkarni", "Kavya Reddy", "Neil Thomas",
]


# --------------------------------------------------
# SAMPLE CUSTOMER GENERATION
# --------------------------------------------------

def generate_customers():
    customers = []

    for i, (name, city, state) in enumerate(CUSTOMER_NAMES, start=1):
        customers.append({
            "customer_code": f"APX-C{i:03d}",
            "name": name,
            "contact_person": CONTACT_NAMES[i - 1],
            "email": f"contact{i:03d}@example.com",
            "phone": f"+91-00000-{i:00000}",
            "address": (
                f"Industrial Area, {city}, {state}, India"
            ),
        })

    return customers


# --------------------------------------------------
# DATE AND AMOUNT HELPERS
# --------------------------------------------------

def random_date(rng, start, end):
    days = (end - start).days
    return start + timedelta(days=rng.randint(0, days))


def random_amount(rng):
    amount = rng.randrange(10000, 500001, 500)
    return Decimal(amount).quantize(Decimal("0.01"))


def money(value):
    return value.quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP
    )


# --------------------------------------------------
# INVOICE GENERATION
# --------------------------------------------------

def generate_invoices(customers):
    rng = random.Random(SEED)

    categories = (
        ["paid"] * 25
        + ["partially_paid"] * 25
        + ["unpaid"] * 40
        + ["overpaid"] * 10
    )

    rng.shuffle(categories)

    invoices = []

    for i, status in enumerate(categories, start=1):

        customer = rng.choice(customers)

        if status == "partially_paid":
            # 15 overdue, 10 not yet overdue.
            if sum(
                x.get("_category") == "partial_overdue"
                for x in invoices
            ) < 15:
                category = "partial_overdue"
            else:
                category = "partial_current"

        elif status == "unpaid":
            # 20 overdue, 20 not yet overdue.
            if sum(
                x.get("_category") == "unpaid_overdue"
                for x in invoices
            ) < 20:
                category = "unpaid_overdue"
            else:
                category = "unpaid_current"

        else:
            category = status

        if category in ("partial_overdue", "unpaid_overdue"):
            invoice_date = random_date(
                rng,
                date(2026, 6, 1),
                date(2026, 11, 19),
            )

        elif category in ("partial_current", "unpaid_current"):
            invoice_date = random_date(
                rng,
                date(2026, 11, 21),
                date(2026, 12, 10),
            )

        else:
            invoice_date = random_date(
                rng,
                date(2026, 6, 1),
                date(2026, 12, 10),
            )

        due_date = invoice_date + timedelta(days=30)
        total_amount = random_amount(rng)

        if status == "paid":
            amount_paid = total_amount

        elif status == "partially_paid":
            ratio = Decimal(str(rng.uniform(0.20, 0.85)))
            amount_paid = money(total_amount * ratio)

        elif status == "overpaid":
            extra_ratio = Decimal(str(rng.uniform(0.02, 0.10)))
            amount_paid = money(
                total_amount * (Decimal("1") + extra_ratio)
            )

        else:
            amount_paid = Decimal("0.00")

        invoices.append({
            "invoice_number": f"APX-2026-{i:04d}",
            "customer_code": customer["customer_code"],
            "invoice_date": invoice_date.isoformat(),
            "due_date": due_date.isoformat(),
            "total_amount": str(total_amount),
            "amount_paid": str(amount_paid),
            "status": status,
            "description": "Wholesale goods supply",
            "_category": category,
        })

    return invoices


# --------------------------------------------------
# DATA GENERATION AND VALIDATION
# --------------------------------------------------

def generate_dataset():
    customers = generate_customers()
    invoices = generate_invoices(customers)

    for invoice in invoices:
        invoice.pop("_category")

    return customers, invoices


def validate_dataset(customers, invoices):
    assert len(customers) == 15
    assert len(invoices) == 100

    customer_codes = [x["customer_code"] for x in customers]
    invoice_numbers = [x["invoice_number"] for x in invoices]

    assert len(set(customer_codes)) == 15
    assert len(set(invoice_numbers)) == 100

    valid_codes = set(customer_codes)

    for invoice in invoices:
        assert invoice["customer_code"] in valid_codes

        total = Decimal(invoice["total_amount"])
        paid = Decimal(invoice["amount_paid"])

        assert total > 0
        assert paid >= 0

        if invoice["status"] == "paid":
            assert paid == total

        elif invoice["status"] == "partially_paid":
            assert Decimal("0") < paid < total

        elif invoice["status"] == "unpaid":
            assert paid == 0

        elif invoice["status"] == "overpaid":
            assert paid > total

        assert (
            date.fromisoformat(invoice["due_date"])
            == date.fromisoformat(invoice["invoice_date"])
            + timedelta(days=30)
        )

    assert sum(
        1 for x in invoices
        if Decimal(x["amount_paid"]) > Decimal(x["total_amount"])
    ) == 10

    return True


def print_summary(customers, invoices):
    statuses = Counter(x["status"] for x in invoices)

    overdue = sum(
        1 for x in invoices
        if date.fromisoformat(x["due_date"]) < REFERENCE_DATE
        and Decimal(x["amount_paid"]) < Decimal(x["total_amount"])
    )

    total_value = sum(
        (Decimal(x["total_amount"]) for x in invoices),
        Decimal("0")
    )

    total_paid = sum(
        (Decimal(x["amount_paid"]) for x in invoices),
        Decimal("0")
    )

    print("\n========== SAMPLE DATA SUMMARY ==========")
    print(f"Customers: {len(customers)}")
    print(f"Invoices: {len(invoices)}")

    print("\nInvoice statuses:")
    for status, count in sorted(statuses.items()):
        print(f"  {status}: {count}")

    print(f"\nOverdue invoices: {overdue}")
    print(f"Total invoice value: INR {total_value:,.2f}")
    print(f"Total amount paid: INR {total_paid:,.2f}")
    print(f"Outstanding balance: INR {total_value - total_paid:,.2f}")

    print("\nDataset validation: PASSED")


# --------------------------------------------------
# SUPABASE CONNECTION
# --------------------------------------------------

def get_supabase_client():
    if not SECRETS_FILE.exists():
        raise FileNotFoundError(
            "Supabase secrets file was not found."
        )

    with open(SECRETS_FILE, "rb") as file:
        secrets = tomllib.load(file)

    url = secrets.get("SUPABASE_URL")
    key = secrets.get("SUPABASE_KEY")

    if not url or not key:
        raise ValueError("Supabase credentials are missing.")

    return create_client(url, key)


# --------------------------------------------------
# DATABASE INSERTION AND VERIFICATION
# --------------------------------------------------

def insert_dataset(customers, invoices):
    supabase = get_supabase_client()

    print("\nUpserting customers...")

    supabase.table("customers").upsert(
        customers,
        on_conflict="customer_code"
    ).execute()

    codes = [x["customer_code"] for x in customers]

    customer_response = (
        supabase.table("customers")
        .select("id, customer_code")
        .in_("customer_code", codes)
        .execute()
    )

    customer_map = {
        row["customer_code"]: row["id"]
        for row in customer_response.data
    }

    if len(customer_map) != 15:
        raise RuntimeError("Customer verification failed.")

    invoice_rows = []

    for invoice in invoices:
        row = {
            key: value
            for key, value in invoice.items()
            if key != "customer_code"
        }

        row["customer_id"] = customer_map[
            invoice["customer_code"]
        ]

        invoice_rows.append(row)

    print("Upserting invoices...")

    supabase.table("invoices").upsert(
        invoice_rows,
        on_conflict="invoice_number"
    ).execute()

    invoice_numbers = [
        x["invoice_number"] for x in invoice_rows
    ]

    response = (
        supabase.table("invoices")
        .select(
            "id, invoice_number, customer_id, "
            "total_amount, amount_paid, status"
        )
        .in_("invoice_number", invoice_numbers)
        .execute()
    )

    saved = response.data

    if len(saved) != 100:
        raise RuntimeError(
            f"Expected 100 invoices, found {len(saved)}."
        )

    if len({x["invoice_number"] for x in saved}) != 100:
        raise RuntimeError("Duplicate invoice numbers detected.")

    if any(x["customer_id"] not in set(customer_map.values()) for x in saved):
        raise RuntimeError("Invalid customer relationship detected.")

    print("\n========== DATABASE VERIFICATION ==========")
    print("Customers verified: 15")
    print(f"Invoices verified: {len(saved)}")
    print("Unique invoice numbers: 100")
    print("Customer relationships: VALID")
    print("Database insertion: SUCCESS")


# --------------------------------------------------
# MAIN
# --------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Generate APEX sample financial data."
    )

    parser.add_argument(
        "--insert",
        action="store_true",
        help="Insert generated data into Supabase."
    )

    args = parser.parse_args()

    customers, invoices = generate_dataset()

    validate_dataset(customers, invoices)
    print_summary(customers, invoices)

    if args.insert:
        print("\nDatabase insertion requested.")
        insert_dataset(customers, invoices)
    else:
        print("\nDRY RUN: No database records were changed.")
        print("Use --insert to insert the dataset.")


if __name__ == "__main__":
    main()
