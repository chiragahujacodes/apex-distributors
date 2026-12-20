
import re
import streamlit as st
import pandas as pd

from datetime import date
from decimal import Decimal, InvalidOperation

from services.database import get_supabase_client
from services.ai_service import (
    analyze_discrepancy,
    generate_customer_message
)


# --------------------------------------------------
# PAGE CONFIGURATION
# --------------------------------------------------

st.set_page_config(
    page_title="APEX DISTRIBUTORS",
    page_icon="📊",
    layout="wide"
)



# APEX_VISUAL_POLISH_V1
st.markdown("""
<style>
    .stApp {
        background: #10141c;
    }

    .block-container,
[data-testid="stMainBlockContainer"] {
    max-width: none !important;
    width: 100% !important;
    box-sizing: border-box !important;
    margin: 0 auto !important;
    padding: 2rem clamp(1rem, 2.5vw, 3rem) 3rem !important;
}

    h1 {
        font-weight: 750 !important;
        letter-spacing: -1px;
    }

    h2 {
        font-weight: 680 !important;
        letter-spacing: -0.4px;
        padding-left: 10px;
        border-left: 3px solid #55a6ff;
    }

    h3 {
        font-weight: 650 !important;
    }

    [data-testid="stMetric"] {
        background: linear-gradient(145deg, #202b3a, #18212d);
        border: 1px solid #304155;
        border-radius: 13px;
        padding: 18px 20px;
        box-shadow: 0 4px 14px rgba(0, 0, 0, 0.16);
    }

    [data-testid="stMetricLabel"] {
        color: #aebed0 !important;
        font-size: 0.88rem !important;
    }

    [data-testid="stMetricValue"] {
        color: #f3f7fc !important;
        font-weight: 700 !important;
    }

    [data-testid="stDataFrame"] {
        border: 1px solid #303c4c;
        border-radius: 10px;
        overflow: hidden;
    }

    [data-testid="stAlert"] {
        border-radius: 10px;
        border: 1px solid #35475c;
    }

    .stButton > button {
        border-radius: 9px;
        font-weight: 600;
        min-height: 40px;
        transition: all 0.2s ease;
    }

    .stButton > button:hover {
        border-color: #55a6ff;
        color: #8dc5ff;
    }

    div[data-baseweb="select"] > div {
        border-radius: 9px;
    }

    .stTextArea textarea {
        border-radius: 9px;
        border: 1px solid #35475c;
        line-height: 1.6;
    }

    hr {
        border-color: #303b49 !important;
        margin-top: 1rem;
        margin-bottom: 1rem;
    }

    [data-testid="stCaptionContainer"] {
        color: #91a0b2;
    }
</style>
""", unsafe_allow_html=True)



# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def to_decimal(value):
    try:
        return Decimal(str(value if value is not None else 0))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0")


def format_inr(value):
    amount = to_decimal(value)
    negative = amount < 0
    amount = abs(amount)

    formatted = f"{amount:.2f}"
    integer_part, decimal_part = formatted.split(".")

    if len(integer_part) > 3:
        last_three = integer_part[-3:]
        remaining = integer_part[:-3]
        groups = []

        while remaining:
            groups.insert(0, remaining[-2:])
            remaining = remaining[:-2]

        integer_part = ",".join(groups) + "," + last_three

    sign = "-" if negative else ""
    return f"{sign}₹{integer_part}.{decimal_part}"


def load_dashboard_data(supabase):
    invoices = (
        supabase.table("invoices")
        .select(
            "id, invoice_number, customer_id, invoice_date, "
            "due_date, total_amount, amount_paid, status"
        )
        .execute()
        .data or []
    )

    discrepancies = (
        supabase.table("discrepancies")
        .select("*")
        .execute()
        .data or []
    )

    transactions = (
        supabase.table("bank_transactions")
        .select(
            "id, external_transaction_id, transaction_date, "
            "description, reference_number, amount, "
            "transaction_type, source"
        )
        .execute()
        .data or []
    )

    customers = (
        supabase.table("customers")
        .select(
            "id, customer_code, name, contact_person, "
            "email, phone"
        )
        .execute()
        .data or []
    )

    return invoices, discrepancies, transactions, customers


def normalize_name(value):
    """Normalize names for cautious description matching."""
    return " ".join(
        re.sub(r"[^A-Z0-9 ]", " ", str(value).upper()).split()
    )


def find_customer_from_description(description, customers):
    """
    Identify a customer only when exactly one complete
    normalized customer name occurs in the description.
    """
    normalized_description = normalize_name(description)

    matches = []

    for customer in customers:
        customer_name = normalize_name(customer.get("name", ""))

        if not customer_name:
            continue

        padded_description = f" {normalized_description} "
        padded_name = f" {customer_name} "

        if padded_name in padded_description:
            matches.append(customer)

    if len(matches) == 1:
        return matches[0], None

    if len(matches) > 1:
        return None, "Multiple customer names matched the bank description."

    return None, "No customer could be identified from the bank description."


def get_customer_invoices(customer_id, invoices):
    candidates = []

    for invoice in invoices:
        if invoice.get("customer_id") != customer_id:
            continue

        total = to_decimal(invoice.get("total_amount"))
        paid = to_decimal(invoice.get("amount_paid"))
        outstanding = total - paid

        if outstanding > 0:
            item = invoice.copy()
            item["outstanding"] = outstanding
            candidates.append(item)

    return sorted(
        candidates,
        key=lambda item: str(item.get("due_date") or "")
    )


def save_investigation_note(
    supabase,
    discrepancy,
    customer_id,
    note
):
    payload = {
        "discrepancy_id": discrepancy["id"],
        "customer_id": customer_id,
        "action_type": "investigation_note",
        "description": note.strip(),
        "status": "draft"
    }

    supabase.table("resolution_actions").insert(payload).execute()


# --------------------------------------------------
# HEADER
# --------------------------------------------------

st.title("APEX DISTRIBUTORS")
st.subheader("Intelligent Receivables Management Platform")

st.warning(
    "SIMULATED BANK INTEGRATION — "
    "NOT CONNECTED TO A REAL BANK"
)

st.caption(
    "Intelligent receivables monitoring, "
    "payment reconciliation and discrepancy management."
)

st.divider()


# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

try:
    supabase = get_supabase_client()

    (
        invoices_data,
        discrepancies_data,
        transactions_data,
        customers_data
    ) = load_dashboard_data(supabase)

    st.success("Database connected | Live data loaded")

except Exception as error:
    st.error(
        "Unable to load dashboard data. "
        "Check your Supabase connection and database tables."
    )
    st.exception(error)
    st.stop()


# --------------------------------------------------
# DATA PREPARATION
# --------------------------------------------------

invoices = pd.DataFrame(invoices_data)
discrepancies = pd.DataFrame(discrepancies_data)

if invoices.empty:
    st.warning("No invoice records found.")
    st.stop()

invoices["total_amount"] = pd.to_numeric(
    invoices["total_amount"], errors="coerce"
).fillna(0)

invoices["amount_paid"] = pd.to_numeric(
    invoices["amount_paid"], errors="coerce"
).fillna(0)

invoices["due_date"] = pd.to_datetime(
    invoices["due_date"], errors="coerce"
)

invoices["outstanding"] = (
    invoices["total_amount"] - invoices["amount_paid"]
)

today = pd.Timestamp(date.today())

overdue_mask = (
    (invoices["due_date"] < today)
    & (invoices["amount_paid"] < invoices["total_amount"])
)

overdue_invoices = invoices[overdue_mask]

net_outstanding = sum(
    (
        to_decimal(total) - to_decimal(paid)
        for total, paid in zip(
            invoices["total_amount"],
            invoices["amount_paid"]
        )
    ),
    Decimal("0")
)

overpayment_credits = sum(
    (
        to_decimal(paid) - to_decimal(total)
        for total, paid in zip(
            invoices["total_amount"],
            invoices["amount_paid"]
        )
        if to_decimal(paid) > to_decimal(total)
    ),
    Decimal("0")
)

gross_outstanding = sum(
    (
        max(
            Decimal("0"),
            to_decimal(total) - to_decimal(paid)
        )
        for total, paid in zip(
            invoices["total_amount"],
            invoices["amount_paid"]
        )
    ),
    Decimal("0")
)

open_discrepancies = (
    discrepancies[discrepancies["status"] == "open"]
    if not discrepancies.empty
    else pd.DataFrame()
)


# --------------------------------------------------
# RECEIVABLES OVERVIEW
# --------------------------------------------------

st.header("Receivables Overview")

col1, col2, col3, col4 = st.columns(4)

with col1:
    st.metric("Net Outstanding", format_inr(net_outstanding))

with col2:
    st.metric("Open Discrepancies", len(open_discrepancies))

with col3:
    st.metric("Total Invoices", len(invoices))

with col4:
    st.metric("Overdue Invoices", len(overdue_invoices))


# --------------------------------------------------
# FINANCIAL SUMMARY
# --------------------------------------------------

st.divider()
st.subheader("Financial Summary")

col1, col2, col3 = st.columns(3)

with col1:
    st.metric(
        "Total Invoice Value",
        format_inr(invoices["total_amount"].sum())
    )

with col2:
    st.metric(
        "Total Payments Recorded",
        format_inr(invoices["amount_paid"].sum())
    )

with col3:
    st.metric(
        "Overpayment Credits",
        format_inr(overpayment_credits)
    )

st.caption(
    "Net outstanding = total invoice value − total payments recorded. "
    "Overpayment credits are shown separately. "
    f"Positive invoice-level outstanding: "
    f"{format_inr(gross_outstanding)}."
)


# --------------------------------------------------
# PORTFOLIO ANALYSIS
# --------------------------------------------------

st.divider()
st.header("Portfolio Analysis")

chart_col1, chart_col2 = st.columns(2)

with chart_col1:
    st.subheader("Invoice Status Distribution")

    status_counts = (
        invoices["status"]
        .fillna("unknown")
        .value_counts()
    )

    st.bar_chart(status_counts)

with chart_col2:
    st.subheader("Discrepancy Categories")

    if not discrepancies.empty:
        discrepancy_counts = (
            discrepancies["discrepancy_type"]
            .fillna("unknown")
            .value_counts()
        )

        st.bar_chart(discrepancy_counts)
    else:
        st.info("No discrepancies recorded yet.")


# --------------------------------------------------
# DISCREPANCY MANAGEMENT
# --------------------------------------------------

st.divider()
st.header("Discrepancy Management")

if discrepancies.empty:
    st.info("No discrepancy records found.")

else:
    filter_col, count_col = st.columns([2, 1])

    with filter_col:
        selected_status = st.selectbox(
            "Filter by status",
            ["All", "open", "investigating", "resolved", "ignored"]
        )

    with count_col:
        st.metric(
            "Total Discrepancy Records",
            len(discrepancies)
        )

    filtered_discrepancies = discrepancies.copy()

    if selected_status != "All":
        filtered_discrepancies = filtered_discrepancies[
            filtered_discrepancies["status"] == selected_status
        ]

    st.subheader("Recent Discrepancies")

    if filtered_discrepancies.empty:
        st.info("No records match the selected filter.")

    else:
        filtered_discrepancies["created_at"] = pd.to_datetime(
            filtered_discrepancies["created_at"],
            errors="coerce"
        )

        filtered_discrepancies = (
            filtered_discrepancies
            .sort_values("created_at", ascending=False)
            .head(15)
        )

        display_columns = [
            "discrepancy_type",
            "status",
            "expected_amount",
            "actual_amount",
            "difference_amount",
            "explanation",
            "created_at"
        ]

        display_columns = [
            column
            for column in display_columns
            if column in filtered_discrepancies.columns
        ]

        display_data = filtered_discrepancies[
            display_columns
        ].copy()

        display_data = display_data.rename(
            columns={
                "discrepancy_type": "Discrepancy Type",
                "status": "Status",
                "expected_amount": "Expected Amount",
                "actual_amount": "Actual Amount",
                "difference_amount": "Difference",
                "explanation": "Explanation",
                "created_at": "Detected At"
            }
        )

        st.dataframe(
            display_data,
            use_container_width=True,
            hide_index=True
        )


# --------------------------------------------------
# DISCREPANCY INVESTIGATION
# --------------------------------------------------

st.divider()
st.header("Discrepancy Investigation")

if discrepancies.empty:
    st.info("There are no discrepancies to investigate.")

else:
    discrepancy_options = sorted(
        discrepancies_data,
        key=lambda item: str(item.get("created_at") or ""),
        reverse=True
    )

    def discrepancy_label(item):
        return (
            f"{item.get('discrepancy_type', 'Unknown')} | "
            f"{item.get('status', 'Unknown')} | "
            f"{item.get('actual_amount') or 0} | "
            f"{item.get('id', '')[:8]}"
        )

    selected_discrepancy = st.selectbox(
        "Select a discrepancy to investigate",
        discrepancy_options,
        format_func=discrepancy_label,
        key="investigation_discrepancy"
    )

    if selected_discrepancy:

        discrepancy_id = selected_discrepancy["id"]

        transaction = next(
            (
                item for item in transactions_data
                if item.get("id") == selected_discrepancy.get("transaction_id")
            ),
            None
        )

        linked_invoice = next(
            (
                item for item in invoices_data
                if item.get("id") == selected_discrepancy.get("invoice_id")
            ),
            None
        )

        st.subheader("Discrepancy Details")

        detail_col1, detail_col2, detail_col3 = st.columns(3)

        with detail_col1:
            st.metric(
                "Discrepancy Type",
                selected_discrepancy.get("discrepancy_type", "Unknown")
            )

        with detail_col2:
            st.metric(
                "Status",
                selected_discrepancy.get("status", "Unknown")
            )

        with detail_col3:
            st.metric(
                "Actual Amount",
                format_inr(selected_discrepancy.get("actual_amount"))
            )

        st.write("**Why was this flagged?**")
        st.info(
            selected_discrepancy.get("explanation")
            or "No explanation available."
        )

        expected_amount = selected_discrepancy.get("expected_amount")
        difference_amount = selected_discrepancy.get("difference_amount")

        amount_col1, amount_col2 = st.columns(2, gap="small")

        with amount_col1:
            st.metric(
                "Expected Amount",
                format_inr(expected_amount)
                if expected_amount is not None
                else "Not established"
            )

        with amount_col2:
            st.metric(
                "Difference Amount",
                format_inr(difference_amount)
                if difference_amount is not None
                else "Not applicable / not established"
            )

        # ------------------------------------------
        # BANK TRANSACTION
        # ------------------------------------------

        st.divider()
        st.subheader("Original Bank Transaction")

        if transaction:

            transaction_col1, transaction_col2 = st.columns(2, gap="small")

            with transaction_col1:
                st.markdown(
                    f"**Transaction ID:** {transaction.get('external_transaction_id')}  \n"
                    f"**Reference:** {transaction.get('reference_number') or 'Not provided'}  \n"
                    f"**Transaction Date:** {transaction.get('transaction_date')}"
                )

            with transaction_col2:
                st.markdown(
                    f"**Description:** {transaction.get('description') or 'Unavailable'}  \n"
                    f"**Transaction Type:** {transaction.get('transaction_type')}  \n"
                    f"**Source:** {transaction.get('source')}"
                )

            st.metric(
                "Bank Transaction Amount",
                format_inr(transaction.get("amount"))
            )

        else:
            st.warning("Original bank transaction could not be located.")

        # ------------------------------------------
        # CUSTOMER IDENTIFICATION
        # ------------------------------------------

        st.divider()
        st.subheader("Customer and Invoice Context")

        matched_customer = None
        customer_match_message = None

        if linked_invoice:
            matched_customer = next(
                (
                    customer for customer in customers_data
                    if customer.get("id") == linked_invoice.get("customer_id")
                ),
                None
            )

            if not matched_customer:
                customer_match_message = (
                    "The linked invoice exists, but its customer "
                    "could not be retrieved."
                )

        elif (
            selected_discrepancy.get("discrepancy_type")
            == "consolidated_payment_review"
            and transaction
        ):
            matched_customer, customer_match_message = (
                find_customer_from_description(
                    transaction.get("description") or "",
                    customers_data
                )
            )

        if matched_customer:

            st.write(f"**Customer:** {matched_customer.get('name')}")
            st.write(
                f"**Customer Code:** "
                f"{matched_customer.get('customer_code')}"
            )

            st.write(
                f"**Contact Person:** "
                f"{matched_customer.get('contact_person') or 'Not available'}"
            )

            st.write(
                f"**Email:** "
                f"{matched_customer.get('email') or 'Not available'}"
            )

            st.write(
                f"**Phone:** "
                f"{matched_customer.get('phone') or 'Not available'}"
            )

        elif customer_match_message:
            st.warning(customer_match_message)

        else:
            st.info(
                "Customer not identified. "
                "The system will not invent a customer association."
            )

        # ------------------------------------------
        # LINKED INVOICE
        # ------------------------------------------

        if linked_invoice:

            st.divider()
            st.subheader("Linked Invoice")

            st.write(
                f"**Invoice Number:** "
                f"{linked_invoice.get('invoice_number')}"
            )

            st.write(
                f"**Invoice Value:** "
                f"{format_inr(linked_invoice.get('total_amount'))}"
            )

            st.write(
                f"**Amount Paid:** "
                f"{format_inr(linked_invoice.get('amount_paid'))}"
            )

        # ------------------------------------------
        # CONSOLIDATED PAYMENT CANDIDATES
        # ------------------------------------------

        candidates = []



        if (
            selected_discrepancy.get("discrepancy_type")
            == "consolidated_payment_review"
        ):

            st.divider()
            st.subheader("Outstanding Invoice Candidates")

            if matched_customer:

                candidates = get_customer_invoices(
                    matched_customer["id"],
                    invoices_data
                )

                if candidates:

                    candidate_rows = []

                    for candidate in candidates:
                        candidate_rows.append({
                            "Invoice Number": candidate.get("invoice_number"),
                            "Invoice Date": candidate.get("invoice_date"),
                            "Due Date": candidate.get("due_date"),
                            "Invoice Value": float(
                                to_decimal(candidate.get("total_amount"))
                            ),
                            "Amount Paid": float(
                                to_decimal(candidate.get("amount_paid"))
                            ),
                            "Outstanding": float(
                                candidate["outstanding"]
                            )
                        })

                    candidate_df = pd.DataFrame(candidate_rows)

                    st.dataframe(
                        candidate_df,
                        use_container_width=True,
                        hide_index=True
                    )

                    total_customer_outstanding = sum(
                        (
                            item["outstanding"]
                            for item in candidates
                        ),
                        Decimal("0")
                    )

                    payment_amount = to_decimal(
                        transaction.get("amount") if transaction else 0
                    )

                    summary_col1, summary_col2, summary_col3 = (
                        st.columns(3)
                    )

                    with summary_col1:
                        st.metric(
                            "Customer Outstanding",
                            format_inr(total_customer_outstanding)
                        )

                    with summary_col2:
                        st.metric(
                            "Payment Received",
                            format_inr(payment_amount)
                        )

                    with summary_col3:
                        st.metric(
                            "Unallocated Payment",
                            format_inr(payment_amount)
                        )

                    st.warning(
                        "These are candidate invoices, not confirmed "
                        "payment allocations. Manual allocation is required."
                    )

                else:
                    st.info(
                        "No outstanding invoices were found for this customer."
                    )

        # ------------------------------------------
        # INTELLIGENT DISCREPANCY ANALYSIS
        # ------------------------------------------

        st.divider()
        analysis = analyze_discrepancy(
            selected_discrepancy,
            transaction=transaction,
            invoice=linked_invoice,
            customer=matched_customer,
            candidates=candidates
        )

        st.subheader("Intelligent Discrepancy Analysis")
        st.info(analysis["assessment"])

        st.write("**Recommended Actions**")

        for action in analysis["actions"]:
            st.write(f"- {action}")

        st.caption(
            "Rule-based assistance using recorded data. "
            "Human review required. No automatic allocations "
            "or financial database changes are performed."
        )

        # ------------------------------------------
        # CUSTOMER FOLLOW-UP MESSAGE DRAFT
        # ------------------------------------------

        if matched_customer and transaction:
            draft = generate_customer_message(
                selected_discrepancy,
                matched_customer,
                transaction
            )

            if draft:
                st.subheader("Customer Follow-up Draft")

                st.text_area(
                    "Review and copy this message",
                    value=draft,
                    height=200,
                    key=f"message_draft_{discrepancy_id}"
                )

                st.caption(
                    "Draft only. This message has not been sent."
                )

        # ------------------------------------------
        # INVESTIGATION NOTES
        # ------------------------------------------

        st.divider()
        st.subheader("Investigation Notes")

        note = st.text_area(
            "Record your investigation findings",
            placeholder=(
                "Example: Contact the customer to confirm "
                "which invoices this payment should settle."
            ),
            key=f"note_{discrepancy_id}"
        )

        if st.button(
            "Save Investigation Note",
            key=f"save_note_{discrepancy_id}"
        ):

            if not note.strip():
                st.warning("Enter an investigation note first.")

            else:
                try:
                    save_investigation_note(
                        supabase,
                        selected_discrepancy,
                        (
                            matched_customer.get("id")
                            if matched_customer
                            else None
                        ),
                        note
                    )

                    st.success(
                        "Investigation note saved successfully."
                    )

                except Exception as error:
                    st.error("Could not save the investigation note.")
                    st.exception(error)


# --------------------------------------------------
# OVERDUE INVOICES
# --------------------------------------------------

st.divider()
st.header("Overdue Invoices")

if overdue_invoices.empty:
    st.success("No overdue invoices.")

else:
    overdue_display = overdue_invoices[
        [
            "invoice_number",
            "due_date",
            "total_amount",
            "amount_paid",
            "outstanding"
        ]
    ].copy()

    overdue_display["due_date"] = (
        overdue_display["due_date"].dt.strftime("%d %b %Y")
    )

    overdue_display = overdue_display.rename(
        columns={
            "invoice_number": "Invoice Number",
            "due_date": "Due Date",
            "total_amount": "Invoice Value",
            "amount_paid": "Amount Paid",
            "outstanding": "Outstanding"
        }
    )

    st.dataframe(
        overdue_display,
        use_container_width=True,
        hide_index=True
    )


# --------------------------------------------------
# FOOTER
# --------------------------------------------------

st.divider()

st.caption(
    "APEX DISTRIBUTORS | Hackathon Prototype | "
    "Financial calculations handled by the backend."
)
