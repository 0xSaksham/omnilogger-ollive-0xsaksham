import sys
import os
import streamlit as st
import requests
import uuid
import time
from openai import OpenAI
import pandas as pd

# Append path reference to detect SDK module package locally
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sdk.logger import LLMTracker

INGESTION_SERVICE_URL = os.getenv("INGESTION_SERVICE_URL", "http://ingestion-api:8000")
tracker = LLMTracker(ingestion_url=f"{INGESTION_SERVICE_URL}/v1/logs")

st.set_page_config(page_title="LLM Assistant Dashboard", layout="wide")

page = st.sidebar.radio("Console Navigation", ["Chat Assistant", "Observability Dashboard"])

def mock_llm_stream(prompt: str):
    words = f"This is a mocked response to your prompt: '{prompt}'. Logging and telemetry tracking are active!".split()
    for word in words:
        yield word + " "
        time.sleep(0.08)

if page == "Chat Assistant":
    st.title("💬 Chat Assistant Portal")

    # Retrieve active and archived conversations
    try:
        conversations = requests.get(f"{INGESTION_SERVICE_URL}/v1/conversations").json()
    except Exception:
        conversations = []

    st.sidebar.subheader("Conversations")
    if st.sidebar.button("➕ Start New Conversation"):
        st.session_state["conv_id"] = str(uuid.uuid4())
        st.session_state["messages"] = []
        st.session_state["conv_status"] = "active"
        st.rerun()

    if conversations:
        st.sidebar.write("History list:")
        for conv in conversations:
            status_indicator = "🟢" if conv["status"] == "active" else "🔴"
            btn_label = f"{status_indicator} {conv['title']}"
            if st.sidebar.button(btn_label, key=f"btn_{conv['id']}"):
                st.session_state["conv_id"] = conv["id"]
                st.session_state["conv_status"] = conv["status"]
                # Fetch messages
                msg_resp = requests.get(f"{INGESTION_SERVICE_URL}/v1/conversations/{conv['id']}/messages").json()
                st.session_state["messages"] = [{"role": m["role"], "content": m["content"]} for m in msg_resp]
                st.rerun()

    # Fallback to session initializer
    if "conv_id" not in st.session_state:
        st.session_state["conv_id"] = str(uuid.uuid4())
        st.session_state["messages"] = []
        st.session_state["conv_status"] = "active"

    provider = st.sidebar.selectbox("Model Provider", ["Mock Provider", "OpenAI"])
    model = "mock-gpt-4" if provider == "Mock Provider" else "gpt-4o"

    api_key = ""
    if provider == "OpenAI":
        api_key = st.sidebar.text_input("OpenAI API Key", type="password")

    st.write(f"**Session Key:** `{st.session_state['conv_id']}` | **Session Status:** `{st.session_state['conv_status'].upper()}`")

    # Display Chat Log
    for msg in st.session_state["messages"]:
        with st.chat_message(msg["role"]):
            st.write(msg["content"])

    if st.session_state["conv_status"] == "active":
        if st.button("🚫 Cancel Conversation"):
            try:
                requests.post(f"{INGESTION_SERVICE_URL}/v1/conversations/{st.session_state['conv_id']}/cancel")
                st.session_state["conv_status"] = "cancelled"
                st.success("Conversation cancelled and locked.")
                st.rerun()
            except Exception as e:
                st.error(f"Failed to process cancellation: {e}")

        if prompt := st.chat_input("Enter your message..."):
            st.session_state["messages"].append({"role": "user", "content": prompt})
            with st.chat_message("user"):
                st.write(prompt)

            with st.chat_message("assistant"):
                response_placeholder = st.empty()
                full_response = ""

                if provider == "Mock Provider":
                    # Use SDK to wrap stream
                    stream = tracker.track_stream(
                        provider="mock",
                        model=model,
                        conversation_id=st.session_state["conv_id"],
                        prompt=prompt,
                        stream_generator=mock_llm_stream(prompt)
                    )
                    for chunk in stream:
                        full_response += chunk
                        response_placeholder.write(full_response)

                elif provider == "OpenAI":
                    if not api_key:
                        st.error("Please supply a valid OpenAI token key in the sidebar configuration.")
                    else:
                        try:
                            client = OpenAI(api_key=api_key)
                            raw_stream = client.chat.completions.create(
                                model=model,
                                messages=[{"role": "user", "content": prompt}],
                                stream=True
                            )
                            stream = tracker.track_stream(
                                provider="openai",
                                model=model,
                                conversation_id=st.session_state["conv_id"],
                                prompt=prompt,
                                stream_generator=raw_stream
                            )
                            for chunk in stream:
                                token = chunk.choices[0].delta.content or ""
                                full_response += token
                                response_placeholder.write(full_response)
                        except Exception as e:
                            st.error(f"Inference error during API call: {e}")

                if full_response:
                    st.session_state["messages"].append({"role": "assistant", "content": full_response})
    else:
        st.warning("This chat conversation is locked. Select a different chat session or click '+' above to start a new one.")

elif page == "Observability Dashboard":
    st.title("📊 Observability & Performance Metrics")

    try:
        analytics = requests.get(f"{INGESTION_SERVICE_URL}/v1/analytics/dashboard").json()
    except Exception as e:
        st.error(f"Error requesting tracking metrics: {e}")
        analytics = {}

    if analytics:
        error_data = analytics.get("error_rate") or {}
        total = error_data.get("total", 0)
        errors = error_data.get("errors", 0)
        rate = error_data.get("error_rate", 0.0) or 0.0

        col1, col2, col3 = st.columns(3)
        col1.metric("Total API Requests", total)
        col2.metric("Failed API Runs", errors)
        col3.metric("Aggregated Error Rate", f"{rate:.2f}%")

        st.subheader("System Throughput (Last 24 Hours)")
        throughput_data = analytics.get("throughput", [])
        if throughput_data:
            df = pd.DataFrame(throughput_data)
            df["hour"] = pd.to_datetime(df["hour"])
            df.set_index("hour", inplace=True)
            st.line_chart(df)
        else:
            st.info("No recorded throughput statistics exist in PostgreSQL logs.")

        st.subheader("Telemetry Statistics by Model Model")
        lat_data = analytics.get("latencies", [])
        if lat_data:
            df_lat = pd.DataFrame(lat_data)
            st.dataframe(df_lat, use_container_width=True)
        else:
            st.info("No records match metadata latency tables.")
