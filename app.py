import streamlit as st
import pandas as pd
import anthropic
import re
import io

# ===============================
# PAGE CONFIG
# ===============================
st.set_page_config(layout="wide", page_title="Excel Automation Assistant")

# ===============================
# API KEY
# ===============================
api_key = st.secrets.get("ANTHROPIC_API_KEY")

if not api_key:
    st.error("❌ Missing ANTHROPIC_API_KEY in secrets.toml")
    st.stop()

client = anthropic.Anthropic(api_key=api_key)

MODEL = "claude-haiku-4-5-20251001"

# ===============================
# SYSTEM PROMPT
# ===============================
system_prompt = """
You are a Python Automation Assistant.

When modifying dataframe:
Wrap pandas code inside <pandascode> tags.

Rules:
- dataframe name = df
- output dataframe name = result_df
- pandas already imported as pd
"""

# ===============================
# HELPERS
# ===============================
def extract_code(reply):
    match = re.search(r'<pandascode>(.*?)</pandascode>', reply, re.DOTALL)
    return match.group(1).strip() if match else None


def clean_reply(reply):
    return re.sub(r'<pandascode>.*?</pandascode>', '', reply, flags=re.DOTALL).strip()


# ✅ FIXED EXECUTION ENGINE
def run_pandas_code(code, df):

    try:
        local_vars = {"df": df.copy(), "pd": pd}

        exec(code, {}, local_vars)

        # Preferred output
        if "result_df" in local_vars:
            return local_vars["result_df"], None

        # Fallback if AI modifies df directly
        elif "df" in local_vars:
            return local_vars["df"], None

        return None, "No dataframe returned"

    except KeyError as e:
        return None, f"Column not found: {str(e)}"

    except Exception as e:
        return None, str(e)


# ===============================
# SESSION STATE
# ===============================
if "messages" not in st.session_state:
    st.session_state.messages = []

if "df" not in st.session_state:
    st.session_state.df = None

if "file_info" not in st.session_state:
    st.session_state.file_info = None

if "result_df" not in st.session_state:
    st.session_state.result_df = None


# ===============================
# LAYOUT
# ===============================
col1, col2 = st.columns([4, 1])


# ===============================
# LEFT PANEL (DATA)
# ===============================
with col1:

    uploaded_file = st.file_uploader(
        "Upload Excel / CSV",
        type=["csv", "xlsx"]
    )

    if uploaded_file:

        if (
            st.session_state.file_info is None
            or st.session_state.file_info["name"] != uploaded_file.name
        ):

            if uploaded_file.name.endswith(".csv"):
                st.session_state.df = pd.read_csv(uploaded_file)
            else:
                st.session_state.df = pd.read_excel(uploaded_file)

            st.session_state.file_info = {
                "name": uploaded_file.name
            }

            st.session_state.result_df = None
            st.session_state.messages = []

    if st.session_state.df is not None:

        st.subheader("Data Preview")

        display_df = (
            st.session_state.result_df
            if st.session_state.result_df is not None
            else st.session_state.df
        )

        # Handle styling dataframe safely
        if hasattr(display_df, "data"):
            st.dataframe(display_df)
        else:
            st.dataframe(display_df.head(100), use_container_width=True)

    else:
        st.info("Upload a dataset to begin.")


# ===============================
# RIGHT PANEL (AI CHAT)
# ===============================
with col2:

    st.subheader("AI Assistant")

    user_input = st.chat_input("Ask something about your dataset...")

    if user_input:

        st.session_state.messages.append(
            {"role": "user", "content": user_input}
        )

        with st.spinner("Processing request..."):

            try:

                api_messages = [
                    {
                        "role": m["role"],
                        "content": m["content"]
                    }
                    for m in st.session_state.messages
                ]

                response = client.messages.create(
                    model=MODEL,
                    max_tokens=2048,
                    system=system_prompt,
                    messages=api_messages
                )

                raw_reply = response.content[0].text

                code = extract_code(raw_reply)

                if code and st.session_state.df is not None:

                    result, err = run_pandas_code(
                        code,
                        st.session_state.df
                    )

                    if result is not None:

                        st.session_state.result_df = result

                        # persist dataframe update
                        if isinstance(result, pd.DataFrame):
                            st.session_state.df = result

                        clean_text = clean_reply(raw_reply)

                        st.session_state.messages.append(
                            {
                                "role": "assistant",
                                "content": clean_text
                            }
                        )

                    else:

                        st.session_state.messages.append(
                            {
                                "role": "assistant",
                                "content": f"⚠️ Execution Error: {err}"
                            }
                        )

                else:

                    st.session_state.messages.append(
                        {
                            "role": "assistant",
                            "content": raw_reply
                        }
                    )

            except Exception as e:

                st.session_state.messages.append(
                    {
                        "role": "assistant",
                        "content": f"❌ API Error: {str(e)}"
                    }
                )

        st.rerun()


    chat_container = st.container(height=400)

    with chat_container:

        for msg in reversed(st.session_state.messages):

            with st.chat_message(msg["role"]):

                st.write(msg["content"])


# ===============================
# SIDEBAR
# ===============================
st.sidebar.title("Settings")

if st.sidebar.button("Clear Chat"):

    st.session_state.messages = []
    st.rerun()


if st.sidebar.button("Reset Data"):

    st.session_state.result_df = None
    st.rerun()


# Safe Excel export
if st.session_state.result_df is not None:

    buffer = io.BytesIO()

    export_df = (
        st.session_state.result_df.data
        if hasattr(st.session_state.result_df, "data")
        else st.session_state.result_df
    )

    export_df.to_excel(buffer, index=False)

    st.sidebar.download_button(
        "Download Result Excel",
        buffer.getvalue(),
        "transformed_data.xlsx",
        "application/vnd.ms-excel"
    )