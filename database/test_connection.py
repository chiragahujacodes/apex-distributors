import streamlit as st
from supabase import create_client

try:
    supabase = create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_KEY"]
    )

    response = supabase.table("customers").select("id").limit(1).execute()

    print("SUCCESS: Connected to Supabase!")
    print("Database query executed successfully.")

except Exception as e:
    print("CONNECTION FAILED:")
    print(str(e))
