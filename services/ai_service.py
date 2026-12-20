
from decimal import Decimal, InvalidOperation


def money(value):
    try:
        return Decimal(str(value if value is not None else 0))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0")


def analyze_discrepancy(discrepancy, transaction=None,
                        invoice=None, customer=None,
                        candidates=None):
    """
    Generate evidence-based discrepancy analysis.
    This service never allocates payments or changes database records.
    """

    kind = discrepancy.get("discrepancy_type")
    amount = money(
        transaction.get("amount") if transaction
        else discrepancy.get("actual_amount")
    )

    reference = (
        transaction.get("reference_number")
        if transaction else None
    )

    description = (
        transaction.get("description")
        if transaction else None
    )

    customer_name = customer.get("name") if customer else None

    result = {
        "title": "Discrepancy Analysis",
        "assessment": "",
        "actions": [],
        "risk": "Manual review required"
    }

    if kind == "overpayment":
        expected = money(discrepancy.get("expected_amount"))
        excess = amount - expected

        result["assessment"] = (
            f"The payment exceeds the recorded outstanding amount "
            f"by ₹{excess:,.2f}. "
            "The excess may represent an additional payment, "
            "an incorrect reference, or an adjustment."
        )
        result["actions"] = [
            "Verify the payment with the customer.",
            "Check whether the excess belongs to another invoice.",
            "Review the bank statement before recording any adjustment."
        ]

    elif kind == "possible_duplicate":
        result["assessment"] = (
            f"The referenced invoice appears to be already settled, "
            f"while an additional credit of ₹{amount:,.2f} "
            "has been received. This is a possible duplicate, "
            "not a confirmed duplicate."
        )
        result["actions"] = [
            "Compare this receipt with earlier bank transactions.",
            "Confirm whether the customer made an additional payment.",
            "Check for an unrecorded adjustment or refund."
        ]

    elif kind == "consolidated_payment_review":
        count = len(candidates or [])
        outstanding = sum(
            (money(item.get("outstanding")) for item in (candidates or [])),
            Decimal("0")
        )

        result["assessment"] = (
            f"A consolidated payment of ₹{amount:,.2f} "
            f"has been identified for {customer_name or 'an identified customer'}. "
            f"{count} outstanding invoice candidates were found, "
            f"with combined outstanding of ₹{outstanding:,.2f}. "
            "The individual payment allocation is not established."
        )
        result["actions"] = [
            "Request the customer's remittance advice.",
            "Verify which invoices the payment covers.",
            "Obtain human approval before allocating the payment."
        ]

    elif kind == "unidentified_credit":
        result["assessment"] = (
            f"An incoming credit of ₹{amount:,.2f} "
            "has no usable payment reference. "
            "No customer or invoice association has been established."
        )
        result["actions"] = [
            "Review the original bank statement narration.",
            "Check remittance emails and payment notifications.",
            "Contact the bank or relevant parties if necessary."
        ]

    elif kind == "unmatched_payment":
        result["assessment"] = (
            f"The incoming credit of ₹{amount:,.2f} "
            f"with reference {reference or 'unavailable'} "
            "could not be safely matched to an invoice. "
            f"Transaction description: {description or 'Unavailable'}."
        )
        result["actions"] = [
            "Verify the reference against the bank statement.",
            "Determine whether the credit is a refund or customer receipt.",
            "Do not allocate until its purpose is established."
        ]

    else:
        result["assessment"] = (
            discrepancy.get("explanation")
            or "Insufficient evidence for a detailed assessment."
        )
        result["actions"] = [
            "Review the original transaction.",
            "Verify supporting documents.",
            "Escalate for manual review."
        ]

    return result


def generate_customer_message(discrepancy, customer, transaction):
    """Generate a reviewable message draft, never send it."""

    if not customer or not transaction:
        return None

    name = customer.get("contact_person") or customer.get("name")
    reference = (
        transaction.get("reference_number") or "Not available"
    )
    amount = money(transaction.get("amount"))

    kind = discrepancy.get("discrepancy_type")

    if kind == "overpayment":
        purpose = (
            "We noticed that the payment received exceeds "
            "the outstanding invoice amount. "
            "Could you please confirm the payment details "
            "and any additional invoices covered?"
        )
    elif kind == "possible_duplicate":
        purpose = (
            "We noticed a payment against an invoice that "
            "appears to have already been settled. "
            "Could you please confirm whether this was "
            "an additional payment?"
        )
    elif kind == "consolidated_payment_review":
        purpose = (
            "We have received your consolidated payment. "
            "Could you please share the remittance advice "
            "or invoice-wise payment breakdown?"
        )
    else:
        purpose = (
            "We received a payment but could not confidently "
            "identify its invoice reference. "
            "Could you please share the relevant remittance details?"
        )

    return (
        f"Dear {name},\n\n"
        f"We are reviewing a payment of ₹{amount:,.2f} "
        f"with reference {reference}.\n\n"
        f"{purpose}\n\n"
        "Thank you,\n"
        "Accounts Receivable Team"
    )
