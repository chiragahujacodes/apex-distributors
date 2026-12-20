
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def to_money(value):
    """
    Convert a numeric value into a two-decimal Decimal.
    Avoid floating-point arithmetic for financial calculations.
    """
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f"Invalid monetary value: {value}")

    if not amount.is_finite():
        raise ValueError("Monetary value must be finite.")

    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def calculate_outstanding(total_amount, amount_paid):
    """Calculate the remaining invoice balance."""
    total = to_money(total_amount)
    paid = to_money(amount_paid)

    if total <= ZERO:
        raise ValueError("Invoice total must be positive.")

    if paid < ZERO:
        raise ValueError("Amount paid cannot be negative.")

    return max(total - paid, ZERO)


def calculate_invoice_status(total_amount, amount_paid):
    """Determine invoice status from its financial values."""
    total = to_money(total_amount)
    paid = to_money(amount_paid)

    if total <= ZERO:
        raise ValueError("Invoice total must be positive.")

    if paid < ZERO:
        raise ValueError("Amount paid cannot be negative.")

    if paid > total:
        return "overpaid"

    if paid == total:
        return "paid"

    if paid > ZERO:
        return "partially_paid"

    return "unpaid"


def calculate_allocatable_amount(
    transaction_amount,
    invoice_total,
    invoice_amount_paid
):
    """
    Calculate the maximum amount that can be allocated
    from one transaction to one invoice.

    Excess transaction money remains unallocated.
    """
    transaction = to_money(transaction_amount)

    if transaction <= ZERO:
        raise ValueError("Transaction amount must be positive.")

    outstanding = calculate_outstanding(
        invoice_total,
        invoice_amount_paid
    )

    return min(transaction, outstanding)


def validate_allocation(
    allocation_amount,
    transaction_amount,
    invoice_total,
    invoice_amount_paid
):
    """Validate an individual payment allocation."""
    allocation = to_money(allocation_amount)
    transaction = to_money(transaction_amount)

    if allocation <= ZERO:
        raise ValueError("Allocation must be positive.")

    if transaction <= ZERO:
        raise ValueError("Transaction amount must be positive.")

    outstanding = calculate_outstanding(
        invoice_total,
        invoice_amount_paid
    )

    if allocation > transaction:
        raise ValueError("Allocation exceeds transaction amount.")

    if allocation > outstanding:
        raise ValueError("Allocation exceeds invoice outstanding balance.")

    return True


def calculate_unallocated_amount(transaction_amount, total_allocated):
    """Calculate transaction money not yet allocated."""
    transaction = to_money(transaction_amount)
    allocated = to_money(total_allocated)

    if transaction < ZERO or allocated < ZERO:
        raise ValueError("Amounts cannot be negative.")

    if allocated > transaction:
        raise ValueError("Total allocations exceed transaction amount.")

    return transaction - allocated
