import streamlit as st
from services.database import get_supabase_client

st.set_page_config(
    page_title="APEX DISTRIBUTORS",
    page_icon="📊",
    layout="wide"
)

st.title("APEX DISTRIBUTORS")
st.subheader("Intelligent Receivables Management Platform")

st.warning(
    "SIMULATED BANK INTEGRATION — "
    "NOT CONNECTED TO A REAL BANK"
)

st.divider()

st.header("System Status")

try:
    supabase = get_supabase_client()

    supabase.table("customers").select("id").limit(1).execute()

    st.success("Database: Connected")
    st.success("Backend: Operational")

except Exception as e:
    st.error("Database connection failed.")
    st.exception(e)

st.divider()

st.caption("APEX DISTRIBUTORS | Hackathon Prototype")
