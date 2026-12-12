import os
import json
import tempfile
import streamlit as st

from backend import (
    get_customer, get_customers, save_customer, add_chat, get_chat_history,
    start_interaction, finish_interaction, process_customer_message
)

st.set_page_config(page_title="AI Conversational Workflow Engine", page_icon="🤖", layout="wide")

if "customer_id" not in st.session_state:
    st.session_state.customer_id = None
if "last_reply" not in st.session_state:
    st.session_state.last_reply = ""
if "last_error" not in st.session_state:
    st.session_state.last_error = ""
if "language" not in st.session_state:
    st.session_state.language = "Auto"

st.title("🤖 AI-Powered WhatsApp Automation & Conversational Workflow Engine")
st.caption("Streamlit • SQLite • Gemini • FastAPI | MVP prototype")

with st.sidebar:
    st.header("Customer Workspace")
    if st.button("➕ New Customer", use_container_width=True):
        st.session_state.customer_id = None
        st.session_state.last_reply = ""
        st.rerun()

    customers_for_select = get_customers()
    labels = ["New Customer"] + [
        f'{c.get("name") or "Unnamed Customer"} (ID: {c["id"]})' for c in customers_for_select
    ]
    ids = [None] + [c["id"] for c in customers_for_select]
    current = st.session_state.customer_id
    idx = ids.index(current) if current in ids else 0
    chosen = st.selectbox("Select saved customer", labels, index=idx)
    chosen_id = ids[labels.index(chosen)]
    if chosen_id != st.session_state.customer_id:
        st.session_state.customer_id = chosen_id
        st.session_state.last_reply = ""
        st.rerun()

    st.session_state.language = st.selectbox(
        "Response language", ["Auto", "English", "Tamil"],
        index=["Auto", "English", "Tamil"].index(st.session_state.language)
    )

    if st.session_state.customer_id:
        rec = get_customer(st.session_state.customer_id)
        if rec:
            st.divider()
            st.subheader("Customer Details")
            for label, key in [
                ("Name","name"),("Date of birth","dob"),("Requirement","requirement"),
                ("Budget","budget"),("Interest","interest"),("Callback","callback_time"),
                ("Language","preferred_language"),("Lead status","qualification")
            ]:
                st.write(f"**{label}:** {rec.get(key) or 'Not collected'}")

left, right = st.columns([2, 1])
with left:
    st.subheader("💬 Conversation")
    cid = st.session_state.customer_id
    if cid:
        for item in get_chat_history(cid):
            role = item["role"] if item["role"] in ("user", "assistant") else "assistant"
            with st.chat_message(role):
                st.write(item["message"])
    else:
        st.info("First message send pannunga. Customer record automatically create aagum.")

    typed = st.chat_input("Type in English or Tamil...")
    if typed:
        cid = st.session_state.customer_id
        if not cid:
            cid = save_customer(None, {})
            st.session_state.customer_id = cid
        iid = start_interaction(cid)
        try:
            with st.spinner("Alex is thinking..."):
                reply, summary = process_customer_message(cid, typed, st.session_state.language)
            finish_interaction(iid, cid, summary)
            st.session_state.last_reply = reply
            st.session_state.last_error = ""
            st.rerun()
        except Exception as exc:
            finish_interaction(iid, cid, "", "Failed", str(exc))
            st.session_state.last_error = str(exc)
            add_chat(cid, "system", f"Processing failed: {exc}")
            st.error(f"Message could not be processed: {exc}")

with right:
    st.subheader("🎙️ Voice")
    st.caption("Record a message; transcription requires internet.")
    try:
        audio = st.audio_input("Record your message")
    except Exception:
        audio = None

    if audio is not None and st.button("Transcribe and send voice message"):
        temp_path = None
        iid = None
        cid = st.session_state.customer_id
        try:
            import speech_recognition as sr
            if not cid:
                cid = save_customer(None, {})
                st.session_state.customer_id = cid
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                f.write(audio.getvalue())
                temp_path = f.name
            recognizer = sr.Recognizer()
            with sr.AudioFile(temp_path) as source:
                audio_data = recognizer.record(source)
            code = "ta-IN" if st.session_state.language == "Tamil" else "en-IN"
            transcript = recognizer.recognize_google(audio_data, language=code)
            st.success(f"Transcribed: {transcript}")
            iid = start_interaction(cid)
            reply, summary = process_customer_message(cid, transcript, st.session_state.language)
            finish_interaction(iid, cid, summary)
            st.session_state.last_reply = reply
            st.session_state.last_error = ""
            st.rerun()
        except Exception as exc:
            if iid:
                finish_interaction(iid, cid, "", "Failed", str(exc))
            st.session_state.last_error = str(exc)
            st.error(f"Voice failed: {exc}")
        finally:
            if temp_path and os.path.exists(temp_path):
                os.remove(temp_path)

    if st.session_state.last_reply:
        st.markdown("**Latest AI reply**")
        st.write(st.session_state.last_reply)
        safe = json.dumps(st.session_state.last_reply, ensure_ascii=False)
        st.components.v1.html(f"""
        <button onclick='speakReply()' style='padding:9px 14px;border-radius:8px;cursor:pointer;'>
        🔊 Speak response</button>
        <script>
        function speakReply(){{
          const t={safe};
          if(!('speechSynthesis' in window)){{alert('Speech not supported');return;}}
          window.speechSynthesis.cancel();
          const u=new SpeechSynthesisUtterance(t);
          u.lang=/[\\u0B80-\\u0BFF]/.test(t)?'ta-IN':'en-IN';
          window.speechSynthesis.speak(u);
        }}
        </script>""", height=55)

if st.session_state.last_error:
    st.warning(st.session_state.last_error)

st.divider()
st.header("📊 Analytics Dashboard")
all_customers = get_customers()
import sqlite3
from backend import get_connection
conn = get_connection()
interactions = conn.execute("SELECT * FROM interactions ORDER BY started_at DESC").fetchall()
conn.close()

completed = sum(1 for r in interactions if r["status"] == "Completed")
failed = sum(1 for r in interactions if r["status"] == "Failed")
a,b,c,d = st.columns(4)
a.metric("Customers", len(all_customers))
b.metric("Interactions", len(interactions))
c.metric("Completed", completed)
d.metric("Failed", failed)

st.subheader("Saved Customers")
if all_customers:
    st.dataframe([{
        "ID":x["id"],"Name":x.get("name") or "Not collected",
        "DOB":x.get("dob") or "","Requirement":x.get("requirement") or "",
        "Budget":x.get("budget") or "","Interest":x.get("interest") or "",
        "Callback":x.get("callback_time") or "",
        "Lead status":x.get("qualification") or "Pending"
    } for x in all_customers], use_container_width=True, hide_index=True)
else:
    st.info("No customer records yet.")

st.subheader("Interaction History")
if interactions:
    st.dataframe([{
        "Customer ID":r["customer_id"],"Status":r["status"],
        "Started":r["started_at"],"Ended":r["ended_at"],
        "Duration (sec)":r["duration"],"Summary":r["summary"],
        "Failure reason":r["failure_reason"],"Qualification":r["qualification"]
    } for r in interactions], use_container_width=True, hide_index=True)
else:
    st.info("No interactions recorded yet.")

st.divider()
st.header("🧪 15 Project Test Scenarios")
scenarios = [
"Create customer from first message","Extract customer name","Extract volunteered date of birth",
"Identify requirement","Capture budget","Identify interest","Capture callback time",
"Respond in English","Respond in Tamil","Allow language switching",
"Handle changed requirement","Update corrected details without erasing other fields",
"Ask clarification for unclear details","Recall earlier messages for same customer",
"Show saved customers and interaction outcomes"
]
for n, scenario in enumerate(scenarios, 1):
    st.checkbox(f"Test {n}: {scenario}", key=f"test_{n}")

with st.expander("Backend API / integration notes"):
    st.code("Start API in another terminal:\npython -m uvicorn api:api --reload\n\nHealth:\nhttp://127.0.0.1:8000/api/health\n\nSwagger:\nhttp://127.0.0.1:8000/docs", language="text")
    st.warning("WhatsApp webhook is not connected. Real WhatsApp requires Meta Business Platform credentials and webhook setup. Voice transcription uses Google's recognition service and needs internet. Text-to-speech uses browser speech synthesis. This is an MVP prototype, not a production deployment.")
