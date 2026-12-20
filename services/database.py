import streamlit as st
from supabase import create_client


@st.cache_resource
def get_supabase_client():
    """Create and cache the Supabase connection."""
    return create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_KEY"]
    )
