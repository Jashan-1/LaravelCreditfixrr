# # streamlit_app.py
# # POC – now calls Django REST endpoint instead of local engine
# # ------------------------------------------------------------------
# import json, datetime
# import streamlit as st
# import requests

# API_URL = "http://localhost:8000/api/generate-letters/"  # <-- Django endpoint

# st.set_page_config(page_title="Credit-Dispute Letter POC", layout="wide")
# st.title("🧾 Credit-Dispute Letter Generator (POC)")

# # ------------------------------------------------------------------
# # SIDEBAR – META CONTROLS
# # ------------------------------------------------------------------
# with st.sidebar:
#     st.header("📬 Letter Controls")
#     letter_round = st.selectbox("Letter Round", ["1","2","3","4","5","6","7+"])
#     letter_type = st.selectbox("Letter Type", ["Creditor", "Credit-Bureau"])
#     account_type_filter = st.selectbox(
#         "Account Type Filter",
#         ["Personal-Info","Derogatory","Inquiries","Public-Record","Late-Payments"]
#     )
#     tone = st.selectbox("Tone", ["default","professional","legal","witty"], index=0)
#     style = st.selectbox("Style", ["standard","metro-2","consumer law"], index=0)

# # ------------------------------------------------------------------
# # MAIN – JSON UPLOAD + PROMPT
# # ------------------------------------------------------------------
# uploaded = st.file_uploader("📤 Upload JSON payload (final-round-2.json style)", type=["json"])
# if uploaded:
#     try:
#         payload = json.load(uploaded)
#         st.success("JSON loaded – preview below")
#         with st.expander("Raw JSON"):
#             st.json(payload)
#     except Exception as e:
#         st.error(f"Invalid JSON → {e}")
#         st.stop()
# else:
#     st.info("Upload a JSON payload to continue")
#     st.stop()

# prompt = st.text_area(
#     "✍️ Dispute prompt (free text – why you are disputing)",
#     value="I am disputing the following accounts for inaccuracies and FCRA violations."
# )

# # ------------------------------------------------------------------
# # BUILD THE PAYLOAD THE ENGINE EXPECTS
# # ------------------------------------------------------------------
# def build_mock_payload(raw_json, prompt, rnd, ltype, acct_filter, tone, style):
#     p = json.loads(json.dumps(raw_json))
#     p["round"] = 1 if rnd == "1" else (7 if rnd == "7+" else int(rnd))
#     RECIPIENT = {"Creditor": 1, "Credit-Bureau": 0}
#     p["recipient"] = RECIPIENT.get(ltype, 0)

#     DISPUTE_MAP = {
#         "Personal-Info": "mixed file",
#         "Derogatory": "derogatory",
#         "Inquiries": "inquiry",
#         "Public-Record": "public record",
#         "Late-Payments": "late payment",
#     }
#     forced_dispute_type = DISPUTE_MAP.get(acct_filter, "default")

#     for bucket in ["accounts", "inquiries", "publicRecordAccounts"]:
#         for item in p.get(bucket, []):
#             item["dispute_type"] = forced_dispute_type

#     p["_user_prompt"] = prompt
#     p["tone"] = tone
#     p["style"] = style

#     if p["round"] >= 2:
#         p["previous_letter_summary"] = (
#             f"## Summary of Previous Dispute (Round {p['round']-1})\n\n"
#             f"**Date Sent:** {datetime.date.today().strftime('%B %d, %Y')}\n\n"
#             "Initial dispute letter sent requesting validation under FCRA."
#         )
#     return p

# # ------------------------------------------------------------------
# # CALL DJANGO ENDPOINT + STREAM BACK
# # ------------------------------------------------------------------
# if st.button("🚀 Generate Letter(s)", type="primary"):
#     built = build_mock_payload(payload, prompt, letter_round, letter_type,
#                                account_type_filter, tone, style)
#     with st.spinner("Contacting API …"):
#         try:
#             resp = requests.post(API_URL, json=built, timeout=120)
#             resp.raise_for_status()
#             result = resp.json()
#         except requests.exceptions.RequestException as e:
#             st.error(f"API call failed → {e}")
#             st.stop()

#     if result.get("status") != "success":
#         st.error(result.get("message", "Unknown engine error"))
#         st.stop()

#     letters = result.get("dispute_letters", {})
#     if not letters:
#         st.warning("No letters returned – check JSON structure / selections")
#         st.stop()

#     # ----------------------------------------------------------
#     # DISPLAY – STREAMING STYLE
#     # ----------------------------------------------------------
#     st.subheader("📄 Generated Letters")
#     for key, letter_dict in letters.items():
#         md = letter_dict.get("letter_content", "")
#         container = st.container()
#         with container:
#             st.markdown(f"**Letter key:** `{key}`")
#             placeholder = st.empty()
#             # simple char-by-char animation
#             streamed = ""
#             for ch in md:
#                 streamed += ch
#                 placeholder.markdown(streamed)
#             placeholder.markdown(md)

#     # ----------------------------------------------------------
#     # SIDEBAR – USAGE + COST
#     # ----------------------------------------------------------
#     with st.sidebar:
#         st.markdown("---")
#         st.header("💰 Token Usage")
#         usage = result.get("token_usage", {})
#         st.json(usage)

# # ------------------------------------------------------------------
# # FOOTER
# # ------------------------------------------------------------------
# st.markdown("---")
# st.caption("POC – replace JSON upload with real account-selection UI later")

from letter_api.utils.letters import process_accounts_with_crewai
