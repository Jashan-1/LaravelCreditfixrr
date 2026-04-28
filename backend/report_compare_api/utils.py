# # report_compare_api/utils.py

# import os
# import json
# import logging
# from decimal import Decimal, InvalidOperation
# from datetime import datetime, date
# from django.db import connection, ProgrammingError

# # --- Imports for Groq (from email.py) ---
# from langchain_groq import ChatGroq
# from itertools import cycle
# from threading import Lock

# # Configure logging
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)

# # --- Schema Definition ---
# def get_database_schema():
#     """
#     Returns the hardcoded, whitelisted database schema.
#     Focus on tables relevant to credit reports and history.
#     """
#     HARDCODED_SCHEMA = {
#         "identity_i_q_s": {
#             "user_identifier": "user_id",
#             "columns": [
#                 {"name": "id", "type": "bigint", "nullable": False},
#                 {"name": "user_id", "type": "bigint", "nullable": False},
#                 {"name": "identity_i_q_id", "type": "bigint", "nullable": True}, # Self-referencing ID for comparison
#                 {"name": "pull_date", "type": "timestamp"},
#                 {"name": "report_date", "type": "timestamp"},
#                 {"name": "created_at", "type": "timestamp"}, # Used for finding the latest
#                 {"name": "personal_information", "type": "json"},
#                 {"name": "credit_summary", "type": "json"},
#                 {"name": "credit_score", "type": "json"},
#                 {"name": "account_history", "type": "json"},
#                 {"name": "inquiry", "type": "json"},
#                 {"name": "public_record", "type": "json"},
#             ]
#         },
#         "account_histories": {
#             "user_identifier": "user_id",
#             "columns": [
#                 {"name": "id", "type": "bigint", "nullable": False},
#                 {"name": "user_id", "type": "bigint", "nullable": False},
#                 {"name": "report_id", "type": "bigint", "nullable": True}, # Links to identity_i_q_s.id
#                 {"name": "furnisher_name", "type": "character varying(191)"},
#                 {"name": "account_number", "type": "character varying(191)"},
#                 {"name": "account_type", "type": "character varying(191)"},
#                 {"name": "balance", "type": "character varying(191)"}, # Note: Varchar, needs casting
#                 {"name": "credit_limit", "type": "character varying(191)"}, # Note: Varchar, needs casting
#                 {"name": "payment_status", "type": "character varying(191)"},
#                 {"name": "account_status", "type": "character varying(191)"},
#                 {"name": "bureau_dispute_status", "type": "smallint"},
#                 {"name": "creditor_dispute_status", "type": "smallint"},
#             ],
#         },
#     }
#     return HARDCODED_SCHEMA

# # --- Groq Key Manager (Copied from email.py) ---
# class GroqKeyManager:
#     _instance = None
#     _lock = Lock()

#     def __new__(cls):
#         with cls._lock:
#             if cls._instance is None:
#                 cls._instance = super(GroqKeyManager, cls).__new__(cls)
#                 cls._instance._initialized = False
#         return cls._instance

#     def __init__(self):
#         if self._initialized:
#             return
#         with self._lock:
#             if self._initialized:
#                 return
#             self.keys = self._load_keys()
#             if not self.keys:
#                 raise ValueError("No Groq API keys found. Set them as GROQ_API_KEY_1, GROQ_API_KEY_2, etc.")
            
#             logger.info(f"Loaded {len(self.keys)} Groq API keys for rotation.")
#             self.key_cycler = cycle(self.keys)
#             self._initialized = True

#     def _load_keys(self) -> list[str]:
#         keys = []
#         i = 1
#         while True:
#             key = os.getenv(f"GROQ_API_KEY_{i}")
#             if key:
#                 keys.append(key)
#                 i += 1
#             else:
#                 break
#         return list(dict.fromkeys(keys))

#     def get_key(self) -> str:
#         with self._lock:
#             return next(self.key_cycler)

# key_manager = GroqKeyManager()


# # --- AGENT 1: The Guardian (Data Fetcher) ---
# def run_guardian_fetcher(user_id: int):
#     """
#     Agent 1: Fetches the latest report and the specific previous report
#     it's meant to be compared against.
#     """
#     try:
#         with connection.cursor() as cursor:
#             # 1. Get the single most recent report (New Report)
#             cursor.execute(
#                 "SELECT * FROM identity_i_q_s WHERE user_id = %s ORDER BY created_at DESC LIMIT 1;",
#                 [user_id]
#             )
            
#             new_report_row = cursor.fetchone()
#             if not new_report_row:
#                 return {"status": "error", "reason": "No reports found for this user.", "data": None}
            
#             report_columns = [col[0] for col in cursor.description]
#             new_report = dict(zip(report_columns, new_report_row))
            
#             # 2. Get the ID of the report to compare against (Old Report ID)
#             old_report_id = new_report.get("identity_i_q_id")
            
#             if not old_report_id:
#                 # This is the first report, or no comparison report is linked
#                 return {"status": "first_report", "reason": "This is the user's first report, nothing to compare.", "data": {"new_report": new_report}}

#             # 3. Get the specific Old Report
#             cursor.execute(
#                 "SELECT * FROM identity_i_q_s WHERE id = %s AND user_id = %s;",
#                 [old_report_id, user_id]
#             )
#             old_report_row = cursor.fetchone()
            
#             if not old_report_row:
#                  return {"status": "error", "reason": f"Could not find the previous report (ID: {old_report_id}) to compare against.", "data": None}
            
#             old_report = dict(zip(report_columns, old_report_row))
            
#             # 4. Get all account histories for BOTH reports in one go
#             new_report_id = new_report['id']
#             report_ids_to_fetch = [new_report_id, old_report_id]
            
#             account_query = "SELECT * FROM account_histories WHERE user_id = %s AND report_id = ANY(%s::bigint[]);"
#             cursor.execute(account_query, [user_id, report_ids_to_fetch])
            
#             account_columns = [col[0] for col in cursor.description]
#             accounts = [dict(zip(account_columns, row)) for row in cursor.fetchall()]

#             # 5. Organize the data for the comparator
#             data = {
#                 "new_report": new_report,
#                 "old_report": old_report,
#                 "new_accounts": [a for a in accounts if a['report_id'] == new_report_id],
#                 "old_accounts": [a for a in accounts if a['report_id'] == old_report_id]
#             }
            
#             return {"status": "success", "reason": None, "data": data}

#     except ProgrammingError as e:
#         logger.error(f"Guardian SQL Error: {e}", exc_info=True)
#         return {"status": "error", "reason": f"SQL Error: {e}", "data": None}
#     except Exception as e:
#         logger.error(f"Guardian Unexpected Error: {e}", exc_info=True)
#         return {"status": "error", "reason": f"An unexpected error occurred: {e}", "data": None}


# # --- AGENT 2: The Comparator (Python Logic) ---

# def run_comparator_agent(data: dict):
#     """
#     Agent 2: Performs a 'diff' on the fetched data in Python.
#     """
#     new_report = data["new_report"]
#     old_report = data["old_report"]
#     new_accounts = data["new_accounts"]
#     old_accounts = data["old_accounts"]

#     comparison_summary = {
#         "score_change": None,
#         "credit_utilization": None,           # NEW
#         "accounts_new": [],
#         "accounts_deleted": [],
#         "accounts_still_negative": [],
#         "accounts_newly_negative": [],
#         "accounts_updated_positive": [],      # NEW
#         "accounts_in_dispute": [],
#         "public_records_new": [],
#         "inquiries_new": [],
#     }

#     # --- 1. Credit Score Comparison ---
#     if old_report:
#         try:
#             new_score = int(new_report["credit_score"].get("vantageScore", 0))
#             old_score = int(old_report["credit_score"].get("vantageScore", 0))
#             if new_score > 0 and old_score > 0:
#                 comparison_summary["score_change"] = {
#                     "new_score": new_score,
#                     "old_score": old_score,
#                     "change": new_score - old_score
#                 }
#         except Exception:
#             pass # Scores might not exist or be valid

#     # --- 2. NEW: Credit Utilization Comparison ---
#     def calculate_utilization(accounts):
#         total_balance = Decimal(0)
#         total_limit = Decimal(0)
#         for acct in accounts:
#             acct_type = (acct.get("account_type") or "").lower()
#             # Only calculate for revolving accounts
#             if 'revolving' in acct_type or 'credit card' in acct_type:
#                 try:
#                     # Handle varchar fields that might be None or empty
#                     balance_str = acct.get("balance")
#                     limit_str = acct.get("credit_limit")
                    
#                     balance = Decimal(balance_str) if balance_str else Decimal(0)
#                     limit = Decimal(limit_str) if limit_str else Decimal(0)
                    
#                     if limit > 0:
#                         total_balance += balance
#                         total_limit += limit
#                 except (InvalidOperation, TypeError, ValueError):
#                     pass # Ignore accounts with non-numeric balance/limit
        
#         if total_limit == 0:
#             return {"total_balance": 0, "total_limit": 0, "utilization_percent": 0}
        
#         util_percent = (total_balance / total_limit) * 100
#         return {
#             "total_balance": float(total_balance), 
#             "total_limit": float(total_limit), 
#             "utilization_percent": round(float(util_percent), 2)
#         }

#     comparison_summary["credit_utilization"] = {
#         "new": calculate_utilization(new_accounts),
#         "old": calculate_utilization(old_accounts)
#     }

#     # --- 3. Account-Level Comparison ---
    
#     # Helper to check if an account is negative
#     def is_negative(account):
#         # Handle status being None
#         status = (account.get("payment_status") or "").lower()
#         return "collection" in status or "late" in status or "charge off" in status

#     # Use dictionaries to de-duplicate accounts by account number
#     unique_new_accounts = {}
#     unique_in_dispute = {}
#     unique_still_negative = {}
#     unique_newly_negative = {}
#     unique_updated_positive = {} # NEW
#     unique_deleted_accounts = {}
    
#     new_account_map = {a["account_number"]: a for a in new_accounts if a.get("account_number")}
#     old_account_map = {a["account_number"]: a for a in old_accounts if a.get("account_number")}
    
#     new_acct_ids = set(new_account_map.keys())
#     old_acct_ids = set(old_account_map.keys())

#     added_acct_ids = new_acct_ids - old_acct_ids
#     deleted_acct_ids = old_acct_ids - new_acct_ids
#     common_acct_ids = new_acct_ids.intersection(old_acct_ids)

#     for acct_num in added_acct_ids:
#         acct = new_account_map[acct_num]
#         unique_new_accounts[acct_num] = acct.get('furnisher_name', 'Unknown')
#         if is_negative(acct):
#             unique_newly_negative[acct_num] = acct.get('furnisher_name', 'Unknown')

#     for acct_num in deleted_acct_ids:
#         acct = old_account_map[acct_num]
#         unique_deleted_accounts[acct_num] = acct.get('furnisher_name', 'Unknown')

#     for acct_num in common_acct_ids:
#         new_acct = new_account_map[acct_num]
#         old_acct = old_account_map[acct_num]
#         furnisher = new_acct.get('furnisher_name', 'Unknown')
        
#         # Check dispute status on *new* report
#         if (new_acct.get("bureau_dispute_status") or 0) > 0 or (new_acct.get("creditor_dispute_status") or 0) > 0:
#             unique_in_dispute[acct_num] = furnisher
        
#         # Check negative status changes
#         was_negative = is_negative(old_acct)
#         now_negative = is_negative(new_acct)
        
#         if was_negative and not now_negative:
#             unique_updated_positive[acct_num] = furnisher
#         elif was_negative and now_negative:
#             unique_still_negative[acct_num] = furnisher
#         elif not was_negative and now_negative:
#             unique_newly_negative[acct_num] = furnisher

#     # --- 4. Populate Summary from unique dictionaries ---
#     comparison_summary["accounts_new"]          = [f"{v}: {k}" for k, v in unique_new_accounts.items()]
#     comparison_summary["accounts_in_dispute"]   = [f"{v}: {k}" for k, v in unique_in_dispute.items()]
#     comparison_summary["accounts_still_negative"] = [f"{v}: {k}" for k, v in unique_still_negative.items()]
#     comparison_summary["accounts_newly_negative"] = [f"{v}: {k}" for k, v in unique_newly_negative.items()]
#     comparison_summary["accounts_updated_positive"] = [f"{v}: {k}" for k, v in unique_updated_positive.items()]
#     comparison_summary["accounts_deleted"]      = [f"{v}: {k}" for k, v in unique_deleted_accounts.items()]


#     # --- 5. JSON Blob Comparison (Example: Public Records) ---
#     try:
#         new_records = new_report.get("public_record", []) or []
#         old_records = (old_report.get("public_record", []) or []) if old_report else []
        
#         old_record_identifiers = {json.dumps(r, sort_keys=True) for r in old_records}
#         for record in new_records:
#             if json.dumps(record, sort_keys=True) not in old_record_identifiers:
#                 comparison_summary["public_records_new"].append(record.get("type", "New record"))
#     except Exception:
#         pass # Handle JSON comparison errors

#     # (Add similar logic for Inquiries)

#     return comparison_summary


# # --- AGENT 3: The Communicator (Natural Language Presenter) ---
# def run_communicator_agent(summary: dict):
#     """
#     Agent 3: Generates a friendly, branded natural language answer 
#     from the structured comparison summary. (Uses GROQ)
#     """
    
#     # This is the generic "question" since one is no longer provided
#     question = "Summarize the month-over-month changes in my credit report."

#     # Helper function to smartly format lists (prevents prompt from being too large)
#     def format_list_summary(name: str, items: list, max_examples=3):
#         if not items:
#             return ""
        
#         # De-duplicate the list
#         unique_items = sorted(list(set(items)))
#         count = len(unique_items)

#         if count > max_examples:
#             examples = ", ".join(unique_items[:max_examples]) + ", etc."
#             return f"\n- {name}: {count} found (e.g., {examples})"
#         else:
#             examples = ", ".join(unique_items)
#             return f"\n- {name}: {count} found ({examples})"

#     # --- Convert the structured summary into a concise text block for the LLM ---
#     summary_text = ""
#     if summary["score_change"]:
#         sc = summary["score_change"]
#         summary_text += f"\n- Credit Score Change: Your score went from {sc['old_score']} to {sc['new_score']} (Change: {sc['change']:+})."
    
#     # NEW: Add Credit Utilization to summary
#     if summary.get("credit_utilization"):
#         try:
#             new_util_pct = summary["credit_utilization"].get("new", {}).get("utilization_percent", 0)
#             old_util_pct = summary["credit_utilization"].get("old", {}).get("utilization_percent", 0)
#             summary_text += f"\n- Credit Utilization: Your utilization is now {new_util_pct}%."
#             if old_util_pct is not None:
#                 summary_text += f" (Previously: {old_util_pct}%)"
#         except Exception as e:
#             logger.warning(f"Could not format utilization for communicator: {e}")

#     # Use the helper function to summarize lists
#     summary_text += format_list_summary("New Accounts Added", summary["accounts_new"])
#     summary_text += format_list_summary("Accounts Removed", summary["accounts_deleted"])
#     summary_text += format_list_summary("Accounts with Positive Updates", summary["accounts_updated_positive"]) # NEW
#     summary_text += format_list_summary("Accounts Still Negative", summary["accounts_still_negative"])
#     summary_text += format_list_summary("New Negative Accounts", summary["accounts_newly_negative"])
#     summary_text += format_list_summary("Accounts in Dispute", summary["accounts_in_dispute"])
#     summary_text += format_list_summary("New Public Records", summary["public_records_new"])
#     summary_text += format_list_summary("New Inquiries", summary["inquiries_new"])

#     if not summary_text.strip():
#         summary_text = "I've analyzed your reports, but I did not find any significant changes in the categories you asked about."

#     prompt = f"""
# You are the AI assistant for "Creditfixrr", an AI-powered credit repair software. Your tone is helpful, professional, and empowering.

# The user asked: "{question}"

# Here is the month-over-month comparison summary:
# {summary_text}

# Provide a clear and concise natural language answer based on this summary.
# Start with "As your Creditfixrr AI assistant, here's your month-over-month analysis:"
# """
#     try:
#         llm = ChatGroq(
#             model="openai/gpt-oss-20b",
#             groq_api_key=key_manager.get_key()
#         )
#         response = llm.invoke(prompt)
#         return response.content.strip()

#     except Exception as e:
#         logger.error(f"Error in Groq communicator agent: {e}", exc_info=True)
#         return "I found the comparison data, but had trouble summarizing the changes."


# # --- Main Orchestrator ---
# def handle_comparison_query(user_id: int):
#     """
#     Orchestrates the new "Fetch-then-Compare" workflow.
#     """
#     # 1. Fetch data
#     fetch_result = run_guardian_fetcher(user_id)
    
#     if fetch_result["status"] == "error":
#         return {
#             "status": "error", 
#             "natural_answer": f"I'm sorry, I couldn't retrieve your reports. Reason: {fetch_result['reason']}",
#             "comparison_summary": {"error": fetch_result['reason']}
#         }

#     # 2. Handle the "First Report" case
#     if fetch_result["status"] == "first_report":
#         return {
#             "status": "success", 
#             "natural_answer": "As your Creditfixrr AI assistant, I've loaded your latest report. I don't have a previous report on file to compare it against.",
#             "comparison_summary": { "new_report_only": True, "report_data": fetch_result["data"]["new_report"] }
#         }

#     # 3. Compare data in Python
#     fetched_data = fetch_result["data"]
#     comparison_summary = run_comparator_agent(fetched_data)
    
#     # 4. Generate natural language answer (no longer needs 'question')
#     natural_answer = run_communicator_agent(comparison_summary)
    
#     return {
#         "status": "success", 
#         "natural_answer": natural_answer,
#         "comparison_summary": comparison_summary 
#     }






# report_compare_api/utils.py

# import os
# import json
# import logging
# from decimal import Decimal, InvalidOperation
# from datetime import datetime, date
# from django.db import connection, ProgrammingError

# # --- Imports for Groq (from email.py) ---
# from langchain_groq import ChatGroq
# from itertools import cycle
# from threading import Lock

# # Configure logging
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)

# # --- Groq Key Manager (Assuming implementation is present) ---
# class GroqKeyManager:
#     _instance = None
#     _lock = Lock()

#     def __new__(cls):
#         with cls._lock:
#             if cls._instance is None:
#                 cls._instance = super(GroqKeyManager, cls).__new__(cls)
#                 cls._instance._initialized = False
#         return cls._instance

#     def __init__(self):
#         if self._initialized:
#             return
#         with self._lock:
#             if self._initialized:
#                 return
#             self.keys = self._load_keys()
#             if not self.keys:
#                 self.keys = ["dummy_key"] # Placeholder if environment variables not set
            
#             logger.info(f"Loaded {len(self.keys)} Groq API keys for rotation.")
#             self.key_cycler = cycle(self.keys)
#             self._initialized = True

#     def _load_keys(self) -> list[str]:
#         keys = []
#         i = 1
#         while True:
#             key = os.getenv(f"GROQ_API_KEY_{i}")
#             if key:
#                 keys.append(key)
#                 i += 1
#             else:
#                 break
#         return list(dict.fromkeys(keys))

#     def get_key(self) -> str:
#         with self._lock:
#             return next(self.key_cycler)

# key_manager = GroqKeyManager()


# # --- Custom Legend for Comparison States ---
# STATE_NOT_REPORTED = 0
# STATE_NEW = 1
# STATE_DELETED = 2
# STATE_IN_DISPUTE = 3
# STATE_NOT_DISPUTED = 4
# STATE_UPDATED_TO_POSITIVE = 5


# # Helper to fetch specific account details from account_histories
# def fetch_account_details(account_id: int):
#     """Fetches bureau_dispute_status, creditor_dispute_status, and type from account_histories."""
#     if not account_id:
#         return {}
    
#     query = """
#         SELECT 
#             bureau_dispute_status, 
#             creditor_dispute_status,
#             type, -- The report source type (1: Identity IQ, 2: Smartcredit)
#             furnisher_name,
#             account_number,
#             payment_status,
#             balance,
#             credit_limit
#         FROM account_histories 
#         WHERE id = %s;
#     """
#     try:
#         with connection.cursor() as cursor:
#             cursor.execute(query, [account_id])
#             row = cursor.fetchone()
#             if row:
#                 columns = [col[0] for col in cursor.description]
#                 return dict(zip(columns, row))
#     except ProgrammingError as e:
#         logger.error(f"Error fetching account_histories for ID {account_id}: {e}")
#     except Exception as e:
#         logger.error(f"Unexpected error in fetch_account_details: {e}")
        
#     return {}


# # --- Helper to map report type integers to strings for the error message ---
# def map_report_type(type_int):
#     type_map = {1: 'Identity IQ', 2: 'Smartcredit', 3: 'MyScoreIQ'}
#     return type_map.get(type_int, 'Unknown Source')


# # --- AGENT 1: The Guardian (Data Fetcher) ---
# def run_guardian_fetcher(user_id: int, user_type: str   ):
#     """
#     Agent 1: Fetches the latest report and the specific previous report.
#     Includes validation to ensure both reports have the same source type.
#     """
#     report_data = {"new_report": None, "old_report": None}
    
#     try:
#         with connection.cursor() as cursor:
#             # 1. Get the single most recent report (New Report)
#             cursor.execute(
#                 "SELECT * FROM identity_i_q_s WHERE user_id = %s AND user_type = %s ORDER BY created_at DESC LIMIT 1;",
#                 [user_id, user_type]
#             )
            
#             new_report_row = cursor.fetchone()
#             if not new_report_row:
#                 return {"status": "error", "reason": "No reports found for this user.", "data": None}
            
#             report_columns = [col[0] for col in cursor.description]
#             new_report = dict(zip(report_columns, new_report_row))
#             report_data["new_report"] = new_report
            
#             # 2. Get the ID of the report to compare against (Old Report ID)
#             old_report_id = new_report.get("identity_i_q_id")
            
#             if not old_report_id:
#                 return {"status": "first_report", "reason": "This is the user's first report, nothing to compare.", "data": report_data}

#             # 3. Get the specific Old Report
#             cursor.execute(
#                 "SELECT * FROM identity_i_q_s WHERE id = %s AND user_id = %s AND user_type = %s;",
#                 [old_report_id, user_id, user_type]
#             )
#             old_report_row = cursor.fetchone()
            
#             if not old_report_row:
#                  return {"status": "error", "reason": f"Could not find the previous report (ID: {old_report_id}) to compare against.", "data": None}
            
#             old_report = dict(zip(report_columns, old_report_row))
#             report_data["old_report"] = old_report

#             # --- 🔑 NEW VALIDATION STEP: Check Report Type Consistency ---
#             new_report_type = new_report.get("type")
#             old_report_type = old_report.get("type")
            
#             if new_report_type != old_report_type:
#                 new_type_name = map_report_type(new_report_type)
#                 old_type_name = map_report_type(old_report_type)
                
#                 reason = (f"Report source mismatch. The new report source is '{new_type_name}' "
#                           f"(Type ID: {new_report_type}), but the previous report source is '{old_type_name}' "
#                           f"(Type ID: {old_report_type}). Comparison cannot proceed.")
                          
#                 logger.warning(reason)
#                 return {"status": "error", "reason": reason, "data": None}
#             # --- END VALIDATION ---


#             # 4. Extract and enrich account history 
#             # ... (The enrich_account_data helper and its logic remains here, unchanged) ...
#             def enrich_account_data(report):
#                 # ... (The robust implementation of enrich_account_data, including flatten_list, goes here) ...
#                 accounts = []
#                 account_history_blob = report.get("account_history") 
#                 if not account_history_blob: return accounts
                
#                 def flatten_list(nested_list_or_dict):
#                     """Yields dictionaries from potentially deep nested lists/dicts."""
#                     if isinstance(nested_list_or_dict, dict):
#                         list_keys = ['accounts', 'items', 'data']
#                         for key in list_keys:
#                             if key in nested_list_or_dict:
#                                 yield from flatten_list(nested_list_or_dict[key])
#                         if 'id' in nested_list_or_dict:
#                             yield nested_list_or_dict
#                         return
#                     if isinstance(nested_list_or_dict, list):
#                         for item in nested_list_or_dict:
#                             yield from flatten_list(item)
#                         return
#                     return

#                 if isinstance(account_history_blob, str):
#                      try:
#                         account_history_blob = json.loads(account_history_blob)
#                      except json.JSONDecodeError:
#                         logger.error("Failed to decode account_history JSON string.")
#                         return accounts
                
#                 for account in flatten_list(account_history_blob):
#                     if not isinstance(account, dict):
#                         logger.warning(f"Skipping unexpected non-dictionary item: {type(account)}")
#                         continue 
                    
#                     account_id = account.get("id") 
#                     if account_id:
#                         details = fetch_account_details(account_id)
#                         if details:
#                             canonical_account = {
#                                 "furnisher_name": details.get('furnisher_name', 'Unknown'),
#                                 "account_number": details.get('account_number', 'Unknown'),
#                                 "bureau_dispute_status": details.get('bureau_dispute_status', 0),
#                                 "creditor_dispute_status": details.get('creditor_dispute_status', 0),
#                                 "report_type": details.get('type'),
#                                 "payment_status": details.get('payment_status'),
#                                 "balance": details.get('balance'),
#                                 "credit_limit": details.get('credit_limit'),
#                                 "account_id": account_id 
#                             }
#                             accounts.append(canonical_account)
#                 return accounts

#             report_data["new_accounts"] = enrich_account_data(new_report)
#             report_data["old_accounts"] = enrich_account_data(old_report)

#             # 5. Return the final data structure
#             return {"status": "success", "reason": None, "data": report_data}

#     except ProgrammingError as e:
#         logger.error(f"Guardian SQL Error: {e}", exc_info=True)
#         return {"status": "error", "reason": f"SQL Error: {e}", "data": None}
#     except Exception as e:
#         logger.error(f"Guardian Unexpected Error: {e}", exc_info=True)
#         return {"status": "error", "reason": f"An unexpected error occurred: {e}", "data": None}


# # --- AGENT 2: The Comparator (Python Logic) ---
# def run_comparator_agent(data: dict):
#     """
#     Agent 2: Performs a 'diff' on the fetched data and formats it 
#     into the desired creditfixrr.code.json structure.
#     """
#     new_accounts = data.get("new_accounts", [])
#     old_accounts = data.get("old_accounts", [])
    
#     # Use a combined key for comparison
#     def get_key(acct):
#         # Using account_number and furnisher_name for robust matching
#         return f"{acct['furnisher_name']}:{acct['account_number']}"

#     new_map = {get_key(a): a for a in new_accounts}
#     old_map = {get_key(a): a for a in old_accounts}
    
#     new_keys = set(new_map.keys())
#     old_keys = set(old_map.keys())

#     # Initialize the custom output structure
#     comparison_output = {
#         "error": False,
#         "message": "Account comparison successful",
#         "data": {
#             "update_positive": [], # STATE_UPDATED_TO_POSITIVE
#             "new_accounts": [],    # STATE_NEW
#             "accounts_in_dispute": [], # STATE_IN_DISPUTE
#             "inquiries_in_dispute": [], 
#             "accounts_deleted": [],    # STATE_DELETED
#             "inquiries_deleted": [],   
#             "negative_data": [],       # New/Still Negative Accounts
#             "all_data": []             
#         }
#     }
    
#     # Helper to check if an account is negative
#     def is_negative(account):
#         status = (account.get("payment_status") or "").lower()
#         return "collection" in status or "late" in status or "charge off" in status

#     # Helper function to populate bureau fields based on report type for generic accounts
#     def map_report_type_to_bureaus(item, acct):
#         # Use the report_type from account_histories (1 or 2) for generic fields
#         report_source_type = acct["report_type"] if acct["report_type"] in [1, 2] else None
#         item["transunion"] = report_source_type
#         item["experian"] = report_source_type
#         item["equifax"] = report_source_type
#         item["direct"] = report_source_type
#         return item

#     # --- Process New Accounts (STATE_NEW) ---
#     for key in new_keys - old_keys:
#         acct = new_map[key]
#         item = {
#             "furnisher_name": acct["furnisher_name"],
#             "type": "Account",
#             "detail": acct["account_number"],
#             "transunion": None, "experian": None, "equifax": None, "direct": None,
#             # REMOVED: "status_code": STATE_NEW
#         }
#         item = map_report_type_to_bureaus(item, acct) # Set default bureau mapping
        
#         comparison_output["data"]["new_accounts"].append(item)
#         comparison_output["data"]["all_data"].append(item)
        
#         if is_negative(acct):
#             # For new negative, we use a copy of the item and add it to negative_data
#             item_negative = item.copy()
#             # REMOVED: item_negative["status_code"] = STATE_NEW 
#             comparison_output["data"]["negative_data"].append(item_negative)

#     # --- Process Deleted Accounts (STATE_DELETED) ---
#     for key in old_keys - new_keys:
#         acct = old_map[key]
#         item = {
#             "furnisher_name": acct["furnisher_name"],
#             "type": "Account",
#             "detail": acct["account_number"],
#             "transunion": None, "experian": None, "equifax": None, "direct": None,
#             # REMOVED: "status_code": STATE_DELETED
#         }
#         item = map_report_type_to_bureaus(item, acct) # Set default bureau mapping
        
#         comparison_output["data"]["accounts_deleted"].append(item)
#         comparison_output["data"]["all_data"].append(item)

#     # --- Process Common Accounts (Status Changes and Disputes) ---
#     for key in new_keys.intersection(old_keys):
#         new_acct = new_map[key]
#         old_acct = old_map[key]
        
#         # Base item for all common account statuses
#         base_item = {
#             "furnisher_name": new_acct["furnisher_name"],
#             "type": "Account",
#             "detail": new_acct["account_number"],
#             "transunion": None, "experian": None, "equifax": None, "direct": None,
#         }
        
#         # --- 1. Check Dispute Status (STATE_IN_DISPUTE) ---
#         bureau_status = new_acct.get("bureau_dispute_status") or 0
#         creditor_status = new_acct.get("creditor_dispute_status") or 0
        
#         if bureau_status == 3 or creditor_status == 3:
#             item_dispute = base_item.copy()
#             # REMOVED: item_dispute["status_code"] = STATE_IN_DISPUTE
            
#             # Map single bureau status to all three fields
#             item_dispute["transunion"] = bureau_status
#             item_dispute["experian"] = bureau_status
#             item_dispute["equifax"] = bureau_status
#             item_dispute["direct"] = creditor_status # Confirmed: direct is for creditor status
            
#             comparison_output["data"]["accounts_in_dispute"].append(item_dispute)
#             comparison_output["data"]["all_data"].append(item_dispute)
            
#             # NOTE: We DO NOT use 'continue' here, to allow it to be flagged as negative too.

#         # --- 2. Check Negative Status Changes ---
#         was_negative = is_negative(old_acct)
#         now_negative = is_negative(new_acct)
        
#         if was_negative and not now_negative:
#             # Positive Update (Successful deletion or update to non-negative status)
#             item_positive = base_item.copy()
#             # REMOVED: item_positive["status_code"] = STATE_UPDATED_TO_POSITIVE
            
#             # Map default report type to fields for consistency
#             item_positive = map_report_type_to_bureaus(item_positive, new_acct)
            
#             comparison_output["data"]["update_positive"].append(item_positive)
#             comparison_output["data"]["all_data"].append(item_positive)

#         elif now_negative:
#             # Newly Negative OR Still Negative
#             item_negative = base_item.copy()
#             # REMOVED: item_negative["status_code"] = STATE_NOT_REPORTED/STATE_NEW
            
#             # Map default report type (1, 2, etc.) to fields for consistency
#             # Note: For negative accounts, we still map the dispute/creditor status if it's there
#             if bureau_status or creditor_status:
#                 item_negative["transunion"] = bureau_status
#                 item_negative["experian"] = bureau_status
#                 item_negative["equifax"] = bureau_status
#                 item_negative["direct"] = creditor_status
#             else:
#                 item_negative = map_report_type_to_bureaus(item_negative, new_acct)
            
            
#             comparison_output["data"]["negative_data"].append(item_negative)
            
#             # IMPORTANT: If the account was not marked as disputed, we must add the negative item 
#             # to all_data as the primary change. If it was disputed, the disputed item is already there.
#             if bureau_status != 3 and creditor_status != 3:
#                 comparison_output["data"]["all_data"].append(item_negative)
                
#     return comparison_output

# # --- AGENT 3: The Communicator (Natural Language Presenter) ---
# def run_communicator_agent(comparison_output: dict):
#     """
#     Agent 3: Generates a friendly, branded natural language answer 
#     from the structured comparison output. (Uses GROQ)
#     """
#     # Use the custom output structure to generate a summary text for the LLM
#     data = comparison_output["data"]

#     summary_text = ""
    
#     if data["update_positive"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["update_positive"]]))
#         summary_text += f"\n- Accounts with Positive Updates (STATE_UPDATED_TO_POSITIVE): {len(data['update_positive'])} found. Items resolved include: {names}"
    
#     if data["new_accounts"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["new_accounts"]]))
#         summary_text += f"\n- New Accounts Added (STATE_NEW): {len(data['new_accounts'])} found. New creditors: {names}"

#     if data["accounts_deleted"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["accounts_deleted"]]))
#         summary_text += f"\n- Accounts Deleted (STATE_DELETED): {len(data['accounts_deleted'])} found. Items removed include: {names}"
        
#     if data["accounts_in_dispute"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["accounts_in_dispute"]]))
#         summary_text += f"\n- Accounts Currently In Dispute (STATE_IN_DISPUTE): {len(data['accounts_in_dispute'])} found. Disputed items: {names}"

#     if data["negative_data"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["negative_data"]]))
#         summary_text += f"\n- Accounts with Negative Status: {len(data['negative_data'])} accounts are still reporting or newly reporting negative information. Creditors: {names}"

#     if not summary_text.strip():
#         summary_text = "I've analyzed your reports, but I did not find any significant changes in the accounts being monitored."

#     prompt = f"""You are the AI assistant for "Creditfixrr", an AI-powered credit repair software.

# Generate a clear, professional summary of month-over-month credit report changes based on the data below. This summary will be displayed directly in the user's dashboard.

# REQUIREMENTS:
# - Use a helpful, professional, and empowering tone with FIRST PERSON perspective (e.g., "Your new credit utilization is...", "You have...", "Your account...")
# - Present information in bullet points (no tables)
# - Focus purely on factual changes - this is a report summary, not a conversation
# - Organize changes by category (New Accounts, Removed Accounts, Status Changes, Balance/Payment Updates, etc.)
# - Highlight positive changes to encourage the user
# - Be specific: mention account names, types, and relevant details
# - Keep it concise but comprehensive
# - Do NOT include conversational phrases like "let me know if...", "feel free to...", or questions
# - Do NOT offer next steps or call-to-action statements
# - Mention **Summary for [Month Year]** at the beginning of the summary.
# - Start the summary with a brief introduction about the user's credit report and the changes that have happened.
# - Keep it detailed with some details and word count around 700-800 words.
# - Write in first person perspective addressing the user directly about their credit report changes

# DATA:
# {summary_text}

# Make sure to include the following in the summary:
# **Positive Changes:**
# **New Accounts:**
# **Removed Accounts:**
# **Status Changes:**
# **Negative Accounts:**
# **Balance & Payment Updates:**
# **Personal Info Updates:**
# **Credit Utilization:**
# **Credit Monitoring Recommendations:**
# **Overall Summary:**

# Provide a clear and concise natural language answer based on this summary, using first person perspective throughout.
# """
#     try:
#         llm = ChatGroq(
#             model="openai/gpt-oss-20b",
#             groq_api_key=key_manager.get_key()
#         )
#         response = llm.invoke(prompt)
#         return response.content.strip()

#     except Exception as e:
#         logger.error(f"Error in Groq communicator agent: {e}", exc_info=True)
#         return "I found the comparison data, but had trouble summarizing the changes."


# # --- Main Orchestrator ---
# def handle_comparison_query(user_id: int, user_type: str):
#     """
#     Orchestrates the new "Fetch-then-Compare" workflow.
#     """
#     # 1. Fetch data
#     fetch_result = run_guardian_fetcher(user_id, user_type)
    
#     if fetch_result["status"] == "error":
#         # Handle error case with flattened structure
#         return {
#             "status": "error", 
#             "natural_answer": f"I'm sorry, I couldn't retrieve your reports. Reason: {fetch_result['reason']}",
#             "error": True, # Explicitly setting error flag
#             "message": fetch_result['reason'], # Using reason as message
#             "data": {} # Empty data object
#         }

#     # 2. Handle the "First Report" case
#     if fetch_result["status"] == "first_report":
#         # Handle first report case with flattened structure
#         return {
#             "status": "success", 
#             "natural_answer": "As your Creditfixrr AI assistant, I've loaded your latest report. I don't have a previous report on file to compare it against.",
#             "error": False,
#             "message": "First report loaded successfully, no comparison performed.",
#             "data": { "new_report_only": True }
#         }

#     # 3. Compare data in Python (Returns the custom JSON structure)
#     fetched_data = fetch_result["data"]
#     comparison_output = run_comparator_agent(fetched_data)
    
#     # 4. Generate natural language answer (Pass the custom JSON to the communicator)
#     natural_answer = run_communicator_agent(comparison_output)
    
#     # 5. Return the final structured response (MERGED and FLATTENED)
#     final_response = {
#         "status": "success", 
#         "natural_answer": natural_answer,
#         # Merge comparison_output fields to the top level
#         "error": comparison_output.get("error", False),
#         "message": comparison_output.get("message", "Comparison complete."),
#         "data": comparison_output.get("data", {})
#     }
#     return final_response





# report_compare_api/utils.py

# import os
# import json
# import logging
# from decimal import Decimal, InvalidOperation
# from datetime import datetime, date
# from django.db import connection, ProgrammingError

# # --- Imports for Groq (from email.py) ---
# from langchain_groq import ChatGroq
# from itertools import cycle
# from threading import Lock

# # Configure logging
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)

# # --- Bureau Mappings ---
# # Using the bureau name strings directly for mapping utilization
# BUREAU_MAPPING = {
#     "TransUnion": "TransUnion",
#     "Equifax": "Equifax",
#     "Experian": "Experian"
# }

# # --- Groq Key Manager (Assuming implementation is present) ---
# class GroqKeyManager:
#     # ... (Implementation of GroqKeyManager remains the same) ...
#     _instance = None
#     _lock = Lock()

#     def __new__(cls):
#         with cls._lock:
#             if cls._instance is None:
#                 cls._instance = super(GroqKeyManager, cls).__new__(cls)
#                 cls._instance._initialized = False
#         return cls._instance

#     def __init__(self):
#         if self._initialized:
#             return
#         with self._lock:
#             if self._initialized:
#                 return
#             self.keys = self._load_keys()
#             if not self.keys:
#                 self.keys = ["dummy_key"]
            
#             logger.info(f"Loaded {len(self.keys)} Groq API keys for rotation.")
#             self.key_cycler = cycle(self.keys)
#             self._initialized = True

#     def _load_keys(self) -> list[str]:
#         keys = []
#         i = 1
#         while True:
#             key = os.getenv(f"GROQ_API_KEY_{i}")
#             if key:
#                 keys.append(key)
#                 i += 1
#             else:
#                 break
#         return list(dict.fromkeys(keys))

#     def get_key(self) -> str:
#         with self._lock:
#             return next(self.key_cycler)

# key_manager = GroqKeyManager()


# # --- Custom Legend for Comparison States ---
# STATE_NOT_REPORTED = 0
# STATE_NEW = 1
# STATE_DELETED = 2
# STATE_IN_DISPUTE = 3
# STATE_NOT_DISPUTED = 4
# STATE_UPDATED_TO_POSITIVE = 5


# # Helper to fetch ONLY dispute statuses from account_histories
# # NOTE: Renamed and simplified
# def fetch_dispute_statuses(account_id: int):
#     """Fetches bureau_dispute_status and creditor_dispute_status from account_histories."""
#     if not account_id:
#         return {}
    
#     query = """
#         SELECT 
#             bureau_dispute_status, 
#             creditor_dispute_status
#         FROM account_histories 
#         WHERE id = %s;
#     """
#     try:
#         with connection.cursor() as cursor:
#             cursor.execute(query, [account_id])
#             row = cursor.fetchone()
#             if row:
#                 columns = [col[0] for col in cursor.description]
#                 return dict(zip(columns, row))
#     except ProgrammingError as e:
#         logger.error(f"Error fetching dispute statuses for ID {account_id}: {e}")
#     except Exception as e:
#         logger.error(f"Unexpected error in fetch_dispute_statuses: {e}")
        
#     return {}


# # --- Helper to map report type integers to strings for the error message ---
# def map_report_type(type_int):
#     type_map = {1: 'Identity IQ', 2: 'Smartcredit', 3: 'MyScoreIQ'}
#     return type_map.get(type_int, 'Unknown Source')


# # --- AGENT 1: The Guardian (Data Fetcher) ---
# def run_guardian_fetcher(user_id: int, user_type: str):
#     """
#     Agent 1: Fetches the latest report and the specific previous report.
#     Uses user_id/user_type for filtering and hybrid approach for account details.
#     """
#     report_data = {"new_report": None, "old_report": None}
    
#     try:
#         with connection.cursor() as cursor:
#             # 1. Get the single most recent report (New Report)
#             cursor.execute(
#                 "SELECT * FROM identity_i_q_s WHERE user_id = %s AND user_type = %s ORDER BY created_at DESC LIMIT 1;",
#                 [user_id, user_type]
#             )
            
#             new_report_row = cursor.fetchone()
#             if not new_report_row:
#                 return {"status": "error", "reason": "No reports found for this user.", "data": None}
            
#             report_columns = [col[0] for col in cursor.description]
#             new_report = dict(zip(report_columns, new_report_row))
#             report_data["new_report"] = new_report
            
#             # 2. Get the ID of the report to compare against (Old Report ID)
#             old_report_id = new_report.get("identity_i_q_id")
            
#             if not old_report_id:
#                 return {"status": "first_report", "reason": "This is the user's first report, nothing to compare.", "data": report_data}

#             # 3. Get the specific Old Report
#             cursor.execute(
#                 "SELECT * FROM identity_i_q_s WHERE id = %s AND user_id = %s AND user_type = %s;",
#                 [old_report_id, user_id, user_type]
#             )
#             old_report_row = cursor.fetchone()
            
#             if not old_report_row:
#                  return {"status": "error", "reason": f"Could not find the previous report (ID: {old_report_id}) to compare against.", "data": None}
            
#             old_report = dict(zip(report_columns, old_report_row))
#             report_data["old_report"] = old_report

#             # --- VALIDATION STEP: Check Report Type Consistency (Remains the same) ---
#             new_report_type = new_report.get("type")
#             old_report_type = old_report.get("type")
            
#             if new_report_type != old_report_type:
#                 new_type_name = map_report_type(new_report_type)
#                 old_type_name = map_report_type(old_report_type)
                
#                 reason = (f"Report source mismatch. The new report source is '{new_type_name}' "
#                           f"(Type ID: {new_report_type}), but the previous report source is '{old_type_name}' "
#                           f"(Type ID: {old_report_type}). Comparison cannot proceed.")
                          
#                 logger.warning(reason)
#                 return {"status": "error", "reason": reason, "data": None}
#             # --- END VALIDATION ---


#             # 4. Extract and enrich account history (Hybrid approach)
#             def enrich_account_data(report):
#                 accounts = []
#                 account_history_blob = report.get("account_history") 
#                 if not account_history_blob: return accounts
                
#                 # --- Helper: Robustly Clean Numerical String (Prevents ConversionSyntax) ---
#                 def clean_numeric_string(s):
#                     from decimal import InvalidOperation, Decimal
#                     if s is None:
#                         return "0"
#                     # Remove common symbols/characters
#                     s = str(s).replace('$', '').replace(',', '').strip()
#                     try:
#                         # Attempt to parse as Decimal to catch any ConversionSyntax errors early
#                         Decimal(s)
#                         return s
#                     except InvalidOperation:
#                         return "0"
#                 # --- End Clean Helper ---

#                 def flatten_list(nested_list_or_dict):
#                     """Yields dictionaries from potentially deep nested lists/dicts."""
#                     if isinstance(nested_list_or_dict, dict):
#                         list_keys = ['accounts', 'items', 'data'] 
#                         for key in list_keys:
#                             if key in nested_list_or_dict:
#                                 yield from flatten_list(nested_list_or_dict[key])
#                         if 'id' in nested_list_or_dict or 'furnisher_name' in nested_list_or_dict:
#                             yield nested_list_or_dict
#                         return
#                     if isinstance(nested_list_or_dict, list):
#                         for item in nested_list_or_dict:
#                             yield from flatten_list(item)
#                         return
#                     return

#                 if isinstance(account_history_blob, str):
#                      try:
#                         account_history_blob = json.loads(account_history_blob)
#                      except json.JSONDecodeError:
#                         logger.error("Failed to decode account_history JSON string.")
#                         return accounts
                
#                 for account_json_item in flatten_list(account_history_blob):
#                     if not isinstance(account_json_item, dict):
#                         logger.warning(f"Skipping unexpected non-dictionary item: {type(account_json_item)}")
#                         continue 
                    
#                     # --- HYBRID FETCHING: 1. Extract and Clean from JSON ---
#                     account_id = account_json_item.get("id")
                    
#                     # Apply the robust cleaning helper to financial fields
#                     balance_str = clean_numeric_string(account_json_item.get("balance"))
#                     # Prioritize 'high_credit' then fallback to 'credit_limit'
#                     limit_str = clean_numeric_string(account_json_item.get("high_credit") or account_json_item.get("credit_limit"))

#                     # --- HYBRID FETCHING: 2. SQL Lookup for Disputes ---
#                     dispute_details = fetch_dispute_statuses(account_id)
                        
#                     canonical_account = {
#                         # Data extracted directly from JSON
#                         "furnisher_name": account_json_item.get('furnisher_name', 'Unknown'),
#                         "account_number": account_json_item.get('account_number') or account_json_item.get('detail', 'Unknown'),
#                         "account_type": account_json_item.get('account_type'),
#                         "payment_status": account_json_item.get('payment_status'),
                        
#                         # Utilization Data (Clean strings ready for Decimal conversion)
#                         "balance": balance_str,
#                         "credit_limit": limit_str, 
#                         "credit_bureau": account_json_item.get('credit_bureau'), # Bureau Name String

#                         # Dispute Statuses (From relational lookup)
#                         "bureau_dispute_status": dispute_details.get('bureau_dispute_status', 0),
#                         "creditor_dispute_status": dispute_details.get('creditor_dispute_status', 0),
                        
#                         "account_id": account_id 
#                     }
#                     accounts.append(canonical_account)
#                 return accounts

#             report_data["new_accounts"] = enrich_account_data(new_report)
#             report_data["old_accounts"] = enrich_account_data(old_report)

#             # 5. Return the final data structure
#             return {"status": "success", "reason": None, "data": report_data}

#     except ProgrammingError as e:
#         logger.error(f"Guardian SQL Error: {e}", exc_info=True)
#         return {"status": "error", "reason": f"SQL Error: {e}", "data": None}
#     except Exception as e:
#         logger.error(f"Guardian Unexpected Error: {e}", exc_info=True)
#         return {"status": "error", "reason": f"An unexpected error occurred: {e}", "data": None}

# # --- AGENT 2: The Comparator (Python Logic) ---

# def calculate_utilization_by_bureau(accounts):
#     """Calculates utilization for revolving accounts, grouped by bureau name string."""
#     from decimal import Decimal, InvalidOperation 
    
#     # Initialize totals dynamically based on expected bureau strings
#     bureau_totals = {
#         name: {"total_balance": Decimal(0), "total_limit": Decimal(0)}
#         for name in BUREAU_MAPPING.values()
#     }
    
#     for acct in accounts:
#         acct_type = (acct.get("account_type") or "").lower()
#         bureau_name = acct.get("credit_bureau") # <-- Now using the name string
        
#         is_revolving = 'revolving' in acct_type or 'credit card' in acct_type

#         if is_revolving and bureau_name in BUREAU_MAPPING: # Check if name is TransUnion, Equifax, or Experian
#             try:
#                 # Balance is already cleaned in enrich_account_data
#                 balance = Decimal(acct.get("balance") or "0")
#                 limit = Decimal(acct.get("credit_limit") or "0") 
                
#                 if limit > 0:
#                     bureau_totals[bureau_name]["total_balance"] += balance
#                     bureau_totals[bureau_name]["total_limit"] += limit
            
#             except (InvalidOperation, TypeError, ValueError) as e:
#                 logger.warning(f"Utilization calculation failed for account {acct.get('account_number')}: {e}")
#                 pass 
    
#     # Final calculation and formatting
#     utilization_output = {}
#     for name, totals in bureau_totals.items():
#         limit = totals["total_limit"]
#         balance = totals["total_balance"]
        
#         util_percent = (balance / limit) * 100 if limit > 0 else Decimal(0)

#         utilization_output[name] = {
#             "total_balance": float(balance), 
#             "total_limit": float(limit), 
#             "utilization_percent": round(float(util_percent), 2)
#         }
        
#     return utilization_output


# def run_comparator_agent(data: dict):
#     """
#     Agent 2: Performs a 'diff' on the fetched data and formats it 
#     into the desired creditfixrr.code.json structure, including 
#     multi-bureau utilization.
#     """
#     new_accounts = data.get("new_accounts", [])
#     old_accounts = data.get("old_accounts", [])
    
#     # ... (rest of the comparison logic remains the same, but now utilization should work) ...
#     def get_key(acct):
#         return f"{acct['furnisher_name']}:{acct['account_number']}"

#     new_map = {get_key(a): a for a in new_accounts}
#     old_map = {get_key(a): a for a in old_accounts}
    
#     new_keys = set(new_map.keys())
#     old_keys = set(old_map.keys())


#     # Initialize the custom output structure
#     comparison_output = {
#         "error": False,
#         "message": "Account comparison successful",
#         "data": {
#             "credit_utilization": {}, # <-- NEW FIELD
#             "update_positive": [], 
#             "new_accounts": [],    
#             "accounts_in_dispute": [], 
#             "inquiries_in_dispute": [], 
#             "accounts_deleted": [],    
#             "inquiries_deleted": [],   
#             "negative_data": [],       
#             "all_data": []             
#         }
#     }
    
#     # --- NEW: Credit Utilization Calculation ---
#     comparison_output["data"]["credit_utilization"] = {
#         "new": calculate_utilization_by_bureau(new_accounts),
#         "old": calculate_utilization_by_bureau(old_accounts)
#     }
    
#     # Helper to check if an account is negative
#     def is_negative(account):
#         status = (account.get("payment_status") or "").lower()
#         return "collection" in status or "late" in status or "charge off" in status

#     # Helper function to populate bureau fields based on dispute status/type
#     def map_status_to_bureaus(item, acct, is_dispute=False):
#         bureau_status = acct.get("bureau_dispute_status") or 0
#         creditor_status = acct.get("creditor_dispute_status") or 0
        
#         if is_dispute:
#             # For disputed items, map the bureau status (3) to all three
#             item["transunion"] = bureau_status
#             item["experian"] = bureau_status
#             item["equifax"] = bureau_status
#             item["direct"] = creditor_status # Confirmed: direct is for creditor status
#         elif acct.get("report_type"):
#             # For new/deleted/negative items without explicit dispute status, use report type ID
#             report_type = acct["report_type"] if acct["report_type"] in [1, 2] else None
#             item["transunion"] = report_type
#             item["experian"] = report_type
#             item["equifax"] = report_type
#             item["direct"] = report_type

#         return item

#     # --- Process New Accounts (STATE_NEW) ---
#     for key in new_keys - old_keys:
#         acct = new_map[key]
#         item = {
#             "furnisher_name": acct["furnisher_name"],
#             "type": "Account",
#             "detail": acct["account_number"],
#             "transunion": None, "experian": None, "equifax": None, "direct": None,
#         }
#         item = map_status_to_bureaus(item, acct) 
        
#         comparison_output["data"]["new_accounts"].append(item)
#         comparison_output["data"]["all_data"].append(item)
        
#         if is_negative(acct):
#             item_negative = item.copy()
#             comparison_output["data"]["negative_data"].append(item_negative)

#     # --- Process Deleted Accounts (STATE_DELETED) ---
#     for key in old_keys - new_keys:
#         acct = old_map[key]
#         item = {
#             "furnisher_name": acct["furnisher_name"],
#             "type": "Account",
#             "detail": acct["account_number"],
#             "transunion": None, "experian": None, "equifax": None, "direct": None,
#         }
#         item = map_status_to_bureaus(item, acct)
        
#         comparison_output["data"]["accounts_deleted"].append(item)
#         comparison_output["data"]["all_data"].append(item)

#     # --- Process Common Accounts (Status Changes and Disputes) ---
#     for key in new_keys.intersection(old_keys):
#         new_acct = new_map[key]
#         old_acct = old_map[key]
        
#         # Base item for all common account statuses
#         base_item = {
#             "furnisher_name": new_acct["furnisher_name"],
#             "type": "Account",
#             "detail": new_acct["account_number"],
#             "transunion": None, "experian": None, "equifax": None, "direct": None,
#         }
        
#         # --- 1. Check Dispute Status (STATE_IN_DISPUTE) ---
#         bureau_status = new_acct.get("bureau_dispute_status") or 0
#         creditor_status = new_acct.get("creditor_dispute_status") or 0
        
#         if bureau_status == 3 or creditor_status == 3:
#             item_dispute = base_item.copy()
#             item_dispute = map_status_to_bureaus(item_dispute, new_acct, is_dispute=True)
            
#             comparison_output["data"]["accounts_in_dispute"].append(item_dispute)
#             comparison_output["data"]["all_data"].append(item_dispute)

#         # --- 2. Check Negative Status Changes ---
#         was_negative = is_negative(old_acct)
#         now_negative = is_negative(new_acct)
        
#         if was_negative and not now_negative:
#             # Positive Update
#             item_positive = base_item.copy()
#             item_positive = map_status_to_bureaus(item_positive, new_acct)
            
#             comparison_output["data"]["update_positive"].append(item_positive)
#             comparison_output["data"]["all_data"].append(item_positive)

#         elif now_negative:
#             # Newly Negative OR Still Negative
#             item_negative = base_item.copy()
            
#             # Map dispute status if present, otherwise use default report type
#             item_negative = map_status_to_bureaus(item_negative, new_acct)
#             if bureau_status or creditor_status:
#                 item_negative["transunion"] = bureau_status
#                 item_negative["experian"] = bureau_status
#                 item_negative["equifax"] = bureau_status
#                 item_negative["direct"] = creditor_status
            
#             comparison_output["data"]["negative_data"].append(item_negative)
            
#             # Add to all_data only if it wasn't already added as a dispute
#             if bureau_status != 3 and creditor_status != 3:
#                 comparison_output["data"]["all_data"].append(item_negative)
                
#     return comparison_output


# # --- AGENT 3: The Communicator (Natural Language Presenter) ---
# def run_communicator_agent(comparison_output: dict):
#     # ... (function body remains the same) ...
#     data = comparison_output["data"]

#     # --- Extract Utilization Data for Summary ---
#     util_data = data.get("credit_utilization", {}).get("new", {})
#     util_summary = ""
#     if util_data:
#         # Assuming we just need to list the new utilization for the LLM prompt
#         util_summary = "Your current credit utilization is:\n"
#         for bureau, values in util_data.items():
#             util_summary += f"- {bureau}: {values.get('utilization_percent')}% (Limit: ${values.get('total_limit'):,.0f})"
        
#     summary_text = f"\n{util_summary}\n"
#     # ... (rest of the summary_text generation remains the same) ...
#     if data["update_positive"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["update_positive"]]))
#         summary_text += f"\n- Accounts with Positive Updates (STATE_UPDATED_TO_POSITIVE): {len(data['update_positive'])} found. Items resolved include: {names}"
    
#     if data["new_accounts"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["new_accounts"]]))
#         summary_text += f"\n- New Accounts Added (STATE_NEW): {len(data['new_accounts'])} found. New creditors: {names}"

#     if data["accounts_deleted"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["accounts_deleted"]]))
#         summary_text += f"\n- Accounts Deleted (STATE_DELETED): {len(data['accounts_deleted'])} found. Items removed include: {names}"
        
#     if data["accounts_in_dispute"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["accounts_in_dispute"]]))
#         summary_text += f"\n- Accounts Currently In Dispute (STATE_IN_DISPUTE): {len(data['accounts_in_dispute'])} found. Disputed items: {names}"

#     if data["negative_data"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["negative_data"]]))
#         summary_text += f"\n- Accounts with Negative Status: {len(data['negative_data'])} accounts are still reporting or newly reporting negative information. Creditors: {names}"

#     if not summary_text.strip():
#         summary_text = "I've analyzed your reports, but I did not find any significant changes in the accounts being monitored."

#     prompt = f"""You are the AI assistant for "Creditfixrr", an AI-powered credit repair software.

# Generate a clear, professional summary of month-over-month credit report changes based on the data below. This summary will be displayed directly in the user's dashboard.

# REQUIREMENTS:
# - Use a helpful, professional, and empowering tone with FIRST PERSON perspective (e.g., "Your new credit utilization is...", "You have...", "Your account...")
# - Present information in bullet points (no tables)
# - Focus purely on factual changes - this is a report summary, not a conversation
# - Organize changes by category (New Accounts, Removed Accounts, Status Changes, Balance/Payment Updates, etc.)
# - Highlight positive changes to encourage the user
# - Be specific: mention account names, types, and relevant details
# - Keep it concise but comprehensive
# - Do NOT include conversational phrases like "let me know if...", "feel free to...", or questions
# - Do NOT offer next steps or call-to-action statements
# - Mention **Summary for [Month Year]** at the beginning of the summary.
# - Start the summary with a brief introduction about the user's credit report and the changes that have happened.
# - Keep it detailed with some details and word count around 700-800 words.
# - Write in first person perspective addressing the user directly about their credit report changes

# DATA:
# {summary_text}

# Make sure to include the following in the summary:
# **Positive Changes:**
# **New Accounts:**
# **Removed Accounts:**
# **Status Changes:**
# **Negative Accounts:**
# **Balance & Payment Updates:**
# **Personal Info Updates:**
# **Credit Utilization:**
# **Credit Monitoring Recommendations:**
# **Overall Summary:**

# Provide a clear and concise natural language answer based on this summary, using first person perspective throughout.
# """
#     try:
#         llm = ChatGroq(
#             model="openai/gpt-oss-20b",
#             groq_api_key=key_manager.get_key()
#         )
#         response = llm.invoke(prompt)
#         return response.content.strip()

#     except Exception as e:
#         logger.error(f"Error in Groq communicator agent: {e}", exc_info=True)
#         return "I found the comparison data, but had trouble summarizing the changes."


# # --- Main Orchestrator ---
# def handle_comparison_query(user_id: int, user_type: str):
#     # ... (rest of the function remains the same) ...
#     fetch_result = run_guardian_fetcher(user_id, user_type)
    
#     if fetch_result["status"] == "error":
#         # Handle error case with flattened structure
#         return {
#             "status": "error", 
#             "natural_answer": f"I'm sorry, I couldn't retrieve your reports. Reason: {fetch_result['reason']}",
#             "error": True, # Explicitly setting error flag
#             "message": fetch_result['reason'], # Using reason as message
#             "data": {} # Empty data object
#         }

#     # 2. Handle the "First Report" case
#     if fetch_result["status"] == "first_report":
#         # Handle first report case with flattened structure
#         return {
#             "status": "success", 
#             "natural_answer": "As your Creditfixrr AI assistant, I've loaded your latest report. I don't have a previous report on file to compare it against.",
#             "error": False,
#             "message": "First report loaded successfully, no comparison performed.",
#             "data": { "new_report_only": True }
#         }

#     # 3. Compare data in Python (Returns the custom JSON structure)
#     fetched_data = fetch_result["data"]
#     comparison_output = run_comparator_agent(fetched_data)
    
#     # 4. Generate natural language answer (Pass the custom JSON to the communicator)
#     natural_answer = run_communicator_agent(comparison_output)
    
#     # 5. Return the final structured response (MERGED and FLATTENED)
#     final_response = {
#         "status": "success", 
#         "natural_answer": natural_answer,
#         # Merge comparison_output fields to the top level
#         "error": comparison_output.get("error", False),
#         "message": comparison_output.get("message", "Comparison complete."),
#         "data": comparison_output.get("data", {})
#     }
#     return final_response


# # report_compare_api/utils.py

# import os
# import json
# import logging
# from decimal import Decimal, InvalidOperation
# from datetime import datetime, date
# from django.db import connection, ProgrammingError

# # --- Imports for Groq ---
# from langchain_groq import ChatGroq
# from itertools import cycle
# from threading import Lock

# # Configure logging
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)

# # --- Bureau Mappings ---
# BUREAU_MAPPING = {
#     "TransUnion": "TransUnion",
#     "Equifax": "Equifax",
#     "Experian": "Experian"
# }

# # --- Groq Key Manager ---
# class GroqKeyManager:
#     _instance = None
#     _lock = Lock()

#     def __new__(cls):
#         with cls._lock:
#             if cls._instance is None:
#                 cls._instance = super(GroqKeyManager, cls).__new__(cls)
#                 cls._instance._initialized = False
#         return cls._instance

#     def __init__(self):
#         if self._initialized:
#             return
#         with self._lock:
#             if self._initialized:
#                 return
#             self.keys = self._load_keys()
#             if not self.keys:
#                 self.keys = [os.getenv("GROQ_API_KEY") or "dummy_key"] 
            
#             logger.info(f"Loaded {len(self.keys)} Groq API keys for rotation.")
#             self.key_cycler = cycle(self.keys)
#             self._initialized = True

#     def _load_keys(self) -> list[str]:
#         keys = []
#         i = 1
#         while True:
#             key = os.getenv(f"GROQ_API_KEY_{i}")
#             if key:
#                 keys.append(key)
#                 i += 1
#             else:
#                 break
#         return list(dict.fromkeys(keys))

#     def get_key(self) -> str:
#         with self._lock:
#             return next(self.key_cycler)

# key_manager = GroqKeyManager()


# # --- Custom Legend for Comparison States ---
# STATE_NOT_REPORTED = 0
# STATE_NEW = 1
# STATE_DELETED = 2
# STATE_IN_DISPUTE = 3
# STATE_NOT_DISPUTED = 4
# STATE_UPDATED_TO_POSITIVE = 5


# # Helper to fetch ONLY dispute statuses from account_histories
# def fetch_dispute_statuses(account_id: int):
#     """Fetches bureau_dispute_status and creditor_dispute_status from account_histories."""
#     if not account_id:
#         return {}
    
#     query = """
#         SELECT 
#             bureau_dispute_status, 
#             creditor_dispute_status,
#             type 
#         FROM account_histories 
#         WHERE id = %s;
#     """
#     try:
#         with connection.cursor() as cursor:
#             cursor.execute(query, [account_id])
#             row = cursor.fetchone()
#             if row:
#                 columns = [col[0] for col in cursor.description]
#                 return dict(zip(columns, row))
#     except ProgrammingError as e:
#         logger.error(f"Error fetching dispute statuses for ID {account_id}: {e}")
#     except Exception as e:
#         logger.error(f"Unexpected error in fetch_dispute_statuses: {e}")
        
#     return {}


# # Helper to map report type integers to strings for the error message
# def map_report_type(type_int):
#     type_map = {1: 'Identity IQ', 2: 'Smartcredit', 3: 'MyScoreIQ'}
#     return type_map.get(type_int, 'Unknown Source')


# # --- AGENT 1: The Guardian (Data Fetcher) ---
# def run_guardian_fetcher(user_id: int, user_type: str):
#     """
#     Agent 1: Fetches the latest report and the specific previous report.
#     Uses user_id/user_type for filtering and hybrid approach for account details.
#     """
#     report_data = {"new_report": None, "old_report": None}
    
#     try:
#         with connection.cursor() as cursor:
#             # 1. Get the single most recent report (New Report)
#             cursor.execute(
#                 "SELECT * FROM identity_i_q_s WHERE user_id = %s AND user_type = %s ORDER BY created_at DESC LIMIT 1;",
#                 [user_id, user_type]
#             )
            
#             new_report_row = cursor.fetchone()
#             if not new_report_row:
#                 return {"status": "error", "reason": "No reports found for this user.", "data": None}
            
#             report_columns = [col[0] for col in cursor.description]
#             new_report = dict(zip(report_columns, new_report_row))
#             report_data["new_report"] = new_report
            
#             # 2. Get the ID of the report to compare against (Old Report ID)
#             old_report_id = new_report.get("identity_i_q_id")
            
#             if not old_report_id:
#                 return {"status": "first_report", "reason": "This is the user's first report, nothing to compare.", "data": report_data}

#             # 3. Get the specific Old Report
#             cursor.execute(
#                 "SELECT * FROM identity_i_q_s WHERE id = %s AND user_id = %s AND user_type = %s;",
#                 [old_report_id, user_id, user_type]
#             )
#             old_report_row = cursor.fetchone()
            
#             if not old_report_row:
#                  return {"status": "error", "reason": f"Could not find the previous report (ID: {old_report_id}) to compare against.", "data": None}
            
#             old_report = dict(zip(report_columns, old_report_row))
#             report_data["old_report"] = old_report

#             # --- VALIDATION STEP: Check Report Type Consistency ---
#             new_report_type = new_report.get("type")
#             old_report_type = old_report.get("type")
            
#             if new_report_type != old_report_type:
#                 new_type_name = map_report_type(new_report_type)
#                 old_type_name = map_report_type(old_report_type)
                
#                 reason = (f"Report source mismatch. The new report source is '{new_type_name}' "
#                           f"(Type ID: {new_report_type}), but the previous report source is '{old_type_name}' "
#                           f"(Type ID: {old_report_type}). Comparison cannot proceed.")
                          
#                 logger.warning(reason)
#                 return {"status": "error", "reason": reason, "data": None}
#             # --- END VALIDATION ---


#             # 4. Extract and enrich account history (Hybrid approach)
#             def enrich_account_data(report):
#                 accounts = []
#                 account_history_blob = report.get("account_history") 
#                 if not account_history_blob: return accounts
                
#                 # --- Helper: Robustly Clean Numerical String (Prevents ConversionSyntax) ---
#                 def clean_numeric_string(s):
#                     from decimal import InvalidOperation, Decimal
#                     if s is None:
#                         return "0"
#                     s = str(s).replace('$', '').replace(',', '').strip()
#                     try:
#                         Decimal(s)
#                         return s
#                     except InvalidOperation:
#                         return "0"
#                 # --- End Clean Helper ---

#                 def flatten_list(nested_list_or_dict):
#                     """Yields dictionaries from potentially deep nested lists/dicts."""
#                     if isinstance(nested_list_or_dict, dict):
#                         list_keys = ['accounts', 'items', 'data'] 
#                         for key in list_keys:
#                             if key in nested_list_or_dict:
#                                 yield from flatten_list(nested_list_or_dict[key])
#                         if 'id' in nested_list_or_dict or 'furnisher_name' in nested_list_or_dict:
#                             yield nested_list_or_dict
#                         return
#                     if isinstance(nested_list_or_dict, list):
#                         for item in nested_list_or_dict:
#                             yield from flatten_list(item)
#                         return
#                     return

#                 if isinstance(account_history_blob, str):
#                      try:
#                         account_history_blob = json.loads(account_history_blob)
#                      except json.JSONDecodeError:
#                         logger.error("Failed to decode account_history JSON string.")
#                         return accounts
                
#                 for account_json_item in flatten_list(account_history_blob):
#                     if not isinstance(account_json_item, dict):
#                         logger.warning(f"Skipping unexpected non-dictionary item: {type(account_json_item)}")
#                         continue 
                    
#                     # --- HYBRID FETCHING: 1. Extract and Clean from JSON ---
#                     account_id = account_json_item.get("id")
                    
#                     balance_str = clean_numeric_string(account_json_item.get("balance"))
#                     limit_str = clean_numeric_string(account_json_item.get("high_credit") or account_json_item.get("credit_limit"))

#                     # --- HYBRID FETCHING: 2. SQL Lookup for Disputes ---
#                     dispute_details = fetch_dispute_statuses(account_id)
                        
#                     canonical_account = {
#                         # Data extracted directly from JSON
#                         "furnisher_name": account_json_item.get('furnisher_name', 'Unknown'),
#                         "account_number": account_json_item.get('account_number') or account_json_item.get('detail', 'Unknown'),
#                         "account_type": account_json_item.get('account_type'),
#                         "payment_status": account_json_item.get('payment_status'),
                        
#                         # Utilization Data (Clean strings ready for Decimal conversion)
#                         "balance": balance_str,
#                         "credit_limit": limit_str, 
#                         "credit_bureau": account_json_item.get('credit_bureau'), 

#                         # Dispute Statuses (From relational lookup)
#                         "bureau_dispute_status": dispute_details.get('bureau_dispute_status', 0),
#                         "creditor_dispute_status": dispute_details.get('creditor_dispute_status', 0),
#                         "report_type": dispute_details.get('type'), # Needed for generic mapping
                        
#                         "account_id": account_id 
#                     }
#                     accounts.append(canonical_account)
#                 return accounts

#             report_data["new_accounts"] = enrich_account_data(new_report)
#             report_data["old_accounts"] = enrich_account_data(old_report)

#             # 5. Return the final data structure
#             return {"status": "success", "reason": None, "data": report_data}

#     except ProgrammingError as e:
#         logger.error(f"Guardian SQL Error: {e}", exc_info=True)
#         return {"status": "error", "reason": f"SQL Error: {e}", "data": None}
#     except Exception as e:
#         logger.error(f"Guardian Unexpected Error: {e}", exc_info=True)
#         return {"status": "error", "reason": f"An unexpected error occurred: {e}", "data": None}


# # --- AGENT 2: The Comparator (Python Logic) ---

# def calculate_utilization_by_bureau(accounts):
#     """Calculates utilization for revolving accounts, grouped by bureau name string."""
#     from decimal import Decimal, InvalidOperation 
    
#     bureau_totals = {
#         name: {"total_balance": Decimal(0), "total_limit": Decimal(0)}
#         for name in BUREAU_MAPPING.values()
#     }
    
#     for acct in accounts:
#         acct_type = (acct.get("account_type") or "").lower()
#         bureau_name = acct.get("credit_bureau")
        
#         is_revolving = 'revolving' in acct_type or 'credit card' in acct_type

#         if is_revolving and bureau_name in BUREAU_MAPPING:
#             try:
#                 # Values are guaranteed to be clean strings ("0" if invalid)
#                 balance = Decimal(acct.get("balance"))
#                 limit = Decimal(acct.get("credit_limit"))
                
#                 if limit > 0:
#                     bureau_totals[bureau_name]["total_balance"] += balance
#                     bureau_totals[bureau_name]["total_limit"] += limit
            
#             except (InvalidOperation, TypeError, ValueError) as e:
#                 logger.warning(f"Utilization calculation failed for account {acct.get('account_number')}: {e}")
#                 pass 
    
#     # Final calculation and formatting
#     utilization_output = {}
#     for name, totals in bureau_totals.items():
#         limit = totals["total_limit"]
#         balance = totals["total_balance"]
        
#         util_percent = (balance / limit) * 100 if limit > 0 else Decimal(0)

#         utilization_output[name] = {
#             "total_balance": float(balance), 
#             "total_limit": float(limit), 
#             "utilization_percent": round(float(util_percent), 2)
#         }
        
#     return utilization_output


# def run_comparator_agent(data: dict):
#     """
#     Agent 2: Performs a 'diff' on the fetched data and formats it 
#     into the desired creditfixrr.code.json structure.
#     """
#     new_report = data.get("new_report", {})
#     old_report = data.get("old_report", {})
#     new_accounts = data.get("new_accounts", [])
#     old_accounts = data.get("old_accounts", [])
    
#     def get_key(acct):
#         return f"{acct['furnisher_name']}:{acct['account_number']}"

#     new_map = {get_key(a): a for a in new_accounts}
#     old_map = {get_key(a): a for a in old_accounts}
    
#     new_keys = set(new_map.keys())
#     old_keys = set(old_map.keys())

#     # Initialize the custom output structure
#     comparison_output = {
#         "error": False,
#         "message": "Account comparison successful",
#         "data": {
#             "credit_utilization": {},
#             "credit_score_diff": [], # Added field for score comparison
#             "update_positive": [],
#             "new_accounts": [],    
#             "accounts_in_dispute": [], 
#             "inquiries_in_dispute": [], 
#             "accounts_deleted": [],    
#             "inquiries_deleted": [],   
#             "negative_data": [],       
#             "all_data": []             
#         }
#     }
    
#     # --- 1. Credit Score Comparison Logic (Re-introduced) ---
#     try:
#         # Check if credit_score exists and is a dict
#         if new_report and old_report and \
#            isinstance(new_report.get("credit_score"), dict) and \
#            isinstance(old_report.get("credit_score"), dict):
            
#             # Using get() safely with default 0
#             new_score = int(new_report["credit_score"].get("vantageScore", 0))
#             old_score = int(old_report["credit_score"].get("vantageScore", 0))
            
#             if new_score > 0 and old_score > 0:
#                 comparison_output["data"]["credit_score_diff"] = {
#                     "new_score": new_score,
#                     "old_score": old_score,
#                     "change": new_score - old_score
#                 }
#     except Exception as e:
#         logger.warning(f"Failed to compare credit scores: {e}")
#     # ---------------------------------------------------------
    
#     # Constants
#     DEFAULT_PRESENT_STATUS = STATE_NOT_REPORTED # 0
    
#     # --- Credit Utilization Calculation ---
#     comparison_output["data"]["credit_utilization"] = calculate_utilization_by_bureau(new_accounts)

#     # Helper to check if an account is negative
#     def is_negative(account):
#         status = (account.get("payment_status") or "").lower()
#         return "collection" in status or "late" in status or "charge off" in status

#     # --- Process New Accounts (STATE_NEW) ---
#     for key in new_keys - old_keys:
#         acct = new_map[key]
        
#         status_to_use = STATE_NEW 
        
#         item = {
#             "furnisher_name": acct["furnisher_name"],
#             "type": "Account",
#             "detail": acct["account_number"],
#             "transunion": status_to_use, 
#             "experian": status_to_use, 
#             "equifax": status_to_use, 
#             "direct": status_to_use,
#         }
        
#         comparison_output["data"]["new_accounts"].append(item)
#         comparison_output["data"]["all_data"].append(item)
        
#         if is_negative(acct):
#             item_negative = item.copy()
#             comparison_output["data"]["negative_data"].append(item_negative)

#     # --- Process Deleted Accounts (STATE_DELETED) ---
#     for key in old_keys - new_keys:
#         acct = old_map[key]
#         status_to_use = STATE_DELETED 
#         item = {
#             "furnisher_name": acct["furnisher_name"],
#             "type": "Account",
#             "detail": acct["account_number"],
#             "transunion": status_to_use, 
#             "experian": status_to_use, 
#             "equifax": status_to_use, 
#             "direct": status_to_use,
#         }
        
#         comparison_output["data"]["accounts_deleted"].append(item)
#         comparison_output["data"]["all_data"].append(item)

#     # --- Process Common Accounts (Status Changes and Disputes) ---
#     for key in new_keys.intersection(old_keys):
#         new_acct = new_map[key]
#         old_acct = old_map[key]
        
#         # Base item with default 0 status
#         base_item = {
#             "furnisher_name": new_acct["furnisher_name"],
#             "type": "Account",
#             "detail": new_acct["account_number"],
#             "transunion": DEFAULT_PRESENT_STATUS, 
#             "experian": DEFAULT_PRESENT_STATUS, 
#             "equifax": DEFAULT_PRESENT_STATUS, 
#             "direct": DEFAULT_PRESENT_STATUS,
#         }
        
#         bureau_status = new_acct.get("bureau_dispute_status") or 0
#         creditor_status = new_acct.get("creditor_dispute_status") or 0
        
#         # 1. Check Dispute Status (STATE_IN_DISPUTE)
#         if bureau_status == STATE_IN_DISPUTE or creditor_status == STATE_IN_DISPUTE:
#             item_dispute = base_item.copy()
            
#             item_dispute["transunion"] = bureau_status
#             item_dispute["experian"] = bureau_status
#             item_dispute["equifax"] = bureau_status
#             item_dispute["direct"] = creditor_status 
            
#             comparison_output["data"]["accounts_in_dispute"].append(item_dispute)
#             comparison_output["data"]["all_data"].append(item_dispute)

#         # 2. Check Negative Status Changes
#         was_negative = is_negative(old_acct)
#         now_negative = is_negative(new_acct)
        
#         if was_negative and not now_negative:
#             # Positive Update
#             item_positive = base_item.copy()
#             status_to_use = STATE_UPDATED_TO_POSITIVE
#             item_positive["transunion"] = status_to_use
#             item_positive["experian"] = status_to_use
#             item_positive["equifax"] = status_to_use
#             item_positive["direct"] = status_to_use
            
#             # Appending to specific list AND all_data list
#             comparison_output["data"]["update_positive"].append(item_positive)
#             comparison_output["data"]["all_data"].append(item_positive)

#         elif now_negative:
#             # Newly Negative OR Still Negative
#             item_negative = base_item.copy()
            
#             # Map dispute status if present, otherwise use default 0
#             if bureau_status or creditor_status:
#                 item_negative["transunion"] = bureau_status
#                 item_negative["experian"] = bureau_status
#                 item_negative["equifax"] = bureau_status
#                 item_negative["direct"] = creditor_status
            
#             comparison_output["data"]["negative_data"].append(item_negative)
            
#             # Add to all_data only if it wasn't already added as a dispute (status 3)
#             if bureau_status != STATE_IN_DISPUTE and creditor_status != STATE_IN_DISPUTE:
#                 comparison_output["data"]["all_data"].append(item_negative)
        
#         # Default status for common accounts that have no changes
#         if not (bureau_status == STATE_IN_DISPUTE or creditor_status == STATE_IN_DISPUTE) and \
#            not was_negative and not now_negative:
#             comparison_output["data"]["all_data"].append(base_item)
                
#     return comparison_output


# # --- AGENT 3: The Communicator (Natural Language Presenter) ---
# def run_communicator_agent(comparison_output: dict):
#     data = comparison_output["data"]

#     # --- 1. Score Data ---
#     score_summary = ""
#     score_diff = data.get("credit_score_diff")
#     if score_diff:
#         change = score_diff['change']
#         direction = "increased" if change > 0 else "decreased" if change < 0 else "remained stable"
#         sign = "+" if change > 0 else ""
#         score_summary = f"\n- Credit Score: Your score {direction} from {score_diff['old_score']} to {score_diff['new_score']} (Change: {sign}{change} points)."

#     # --- 2. Utilization Data ---
#     util_data_new = data.get("credit_utilization", {})
#     util_summary = ""
#     if util_data_new:
#         util_summary = "\n=== CREDIT UTILIZATION DATA ===\n"
#         for bureau, values in util_data_new.items():
#             balance = values.get('total_balance', 0)
#             limit = values.get('total_limit', 0)
#             percent = values.get('utilization_percent', 0)
#             util_summary += f"- {bureau}: {percent}% utilization (Balance: ${balance:,.2f} / Limit: ${limit:,.2f})\n"
#         util_summary += "=== END UTILIZATION DATA ===\n"
        
#     summary_text = f"{score_summary}\n{util_summary}"
    
#     if data["update_positive"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["update_positive"]]))
#         summary_text += f"\n- Accounts with Positive Updates: {len(data['update_positive'])} found. Items resolved include: {names}"
    
#     if data["new_accounts"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["new_accounts"]]))
#         summary_text += f"\n- New Accounts Added: {len(data['new_accounts'])} found. New creditors: {names}"

#     if data["accounts_deleted"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["accounts_deleted"]]))
#         summary_text += f"\n- Accounts Deleted: {len(data['accounts_deleted'])} found. Items removed include: {names}"
        
#     if data["accounts_in_dispute"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["accounts_in_dispute"]]))
#         summary_text += f"\n- Accounts Currently In Dispute: {len(data['accounts_in_dispute'])} found. Disputed items: {names}"

#     if data["negative_data"]:
#         names = ", ".join(set([a["furnisher_name"] for a in data["negative_data"]]))
#         summary_text += f"\n- Accounts with Negative Status: {len(data['negative_data'])} accounts are still reporting or newly reporting negative information. Creditors: {names}"

#     if not summary_text.strip():
#         summary_text = "I've analyzed your reports, but I did not find any significant changes in the accounts being monitored."

#     prompt = f"""You are the AI assistant for "Creditfixrr", an AI-powered credit repair software.

# Generate a JSON object summary of month-over-month credit report changes based on the data below.

# REQUIREMENTS:
# - OUTPUT MUST BE STRICT VALID JSON.
# - DO NOT INCLUDE MARKDOWN FORMATTING (like ```json).
# - DO NOT INCLUDE CONVERSATIONAL TEXT OUTSIDE THE JSON.
# - Use a helpful, professional, and empowering tone with FIRST PERSON perspective (e.g., "Your credit utilization...", "You have...").
# - Each field should provide MEANINGFUL, ACTIONABLE insights - not just one-line statements.
# - Write 2-4 sentences per field to give context and helpful information.
# - When there are no changes, explain what this means positively and provide relevant advice.

# CRITICAL INSTRUCTION FOR MISSING DATA:
# - **NEVER return null, "None", or single-sentence dismissals.**
# - When no changes exist for a category, write 2-3 sentences that:
#   1. Acknowledge the stability/lack of changes
#   2. Explain what this means for the user's credit health
#   3. Provide a brief, relevant tip or positive framing

# EXAMPLES OF GOOD vs BAD RESPONSES:

# ❌ BAD: "No negative accounts reported."
# ✅ GOOD: "Great news! You have no new negative accounts this month, which means your payment history remains clean. Continue making on-time payments to maintain this positive trajectory and strengthen your credit profile over time."

# ❌ BAD: "No changes to personal information."
# ✅ GOOD: "Your personal information matches your previous report with no updates. This consistency is good for credit verification purposes. If you've recently moved or changed contact details, make sure to update your information with your creditors to avoid any communication issues."

# ❌ BAD: "No status changes detected."
# ✅ GOOD: "All your accounts maintained their current status this month. This stability is positive as long as you're keeping accounts in good standing. Continue your current payment patterns to build a strong credit history over time."

# ❌ BAD: "Balances and payment history remained consistent."
# ✅ GOOD: "Your account balances and payment patterns have remained steady this month. Consistent, on-time payments are one of the most important factors in building strong credit. If your balances are high, consider creating a paydown strategy to improve your credit utilization ratio."

# DATA:
# {summary_text}

# JSON SCHEMA TO FOLLOW:
# {{
#   "summary_title": "Summary for [Month Year]",
  
#   "introduction": "Write 2-3 engaging sentences that provide an overview of the most important changes (or stability) in the credit report. Highlight the biggest wins or areas needing attention.",
  
#   "positive_changes": "Write 2-4 sentences about successful deletions, positive status updates, or score improvements. If none exist, explain that maintaining clean credit is itself positive and provide encouragement about consistent payment behavior building long-term credit health.",
  
#   "negative_accounts": "Write 2-4 sentences about accounts reporting negative information. If none exist, celebrate this achievement, explain its importance for creditworthiness, and encourage continued responsible credit behavior.",
  
#   "new_accounts": "Write 2-3 sentences about newly added accounts. If none were added, explain that strategic account opening can help (but isn't always necessary), and that existing accounts are continuing to build history.",
  
#   "removed_accounts": "Write 2-3 sentences about deleted accounts. If none were removed, explain that account stability is normal and positive, and mention that dispute resolution (if applicable) takes time.",
  
#   "status_changes": "Write 2-3 sentences about any status changes in existing accounts. If none occurred, frame this as stability, which is positive for credit consistency.",
  
#   "balance_and_payment_updates": "Write 3-4 sentences analyzing balance changes and payment patterns. If balances are consistent, provide tips on strategic paydown or maintaining current positive behavior.",
  
#   "personal_info_updates": "Write 2-3 sentences about personal information changes. If none occurred, mention the importance of data accuracy and encourage periodic verification.",
  
#   "credit_utilization": "Write 3-4 sentences providing detailed analysis of utilization per bureau with specific percentages from the data. Explain what the percentages mean (ideal is under 30%, excellent is under 10%) and provide actionable advice on improvement if needed.",
  
#   "credit_monitoring_recommendations": "Write 3-4 sentences with specific, actionable recommendations based on the current report status. Tailor advice to the user's specific situation (e.g., if utilization is high, focus on that; if disputes are active, explain next steps).",
  
#   "credit_score_changes": "Write 3-4 sentences about score changes if data is available. Explain what caused the change and what it means. If no data is available, explain why score tracking is important and encourage checking back next month.",
  
#   "overall_summary": "Write 3-4 sentences that tie everything together, provide encouragement, and give 1-2 specific action items the user should focus on for the coming month."
# }}

# Remember: Every field should provide value, context, and actionable insights. Users are checking their credit health - give them meaningful information, not placeholder text.
# """
#     try:
#         llm = ChatGroq(
#             model="openai/gpt-oss-20b", 
#             groq_api_key=key_manager.get_key(),
#             temperature=0.4
#         )
#         response = llm.invoke(prompt)
#         content = response.content.strip()

#         # --- PARSING LOGIC TO ENSURE PROPER JSON OBJECT IS RETURNED ---
#         # 1. Clean Markdown Code Blocks if present
#         if content.startswith("```json"):
#             content = content.replace("```json", "", 1)
#             if content.endswith("```"):
#                 content = content[:-3]
#         elif content.startswith("```"):
#             content = content.replace("```", "", 1)
#             if content.endswith("```"):
#                 content = content[:-3]
        
#         # 2. Parse string to Dictionary
#         try:
#             parsed_json = json.loads(content.strip())
#             return parsed_json
#         except json.JSONDecodeError as e:
#             logger.error(f"LLM failed to generate valid JSON. Raw content: {content[:100]}... Error: {e}")
#             return {
#                 "summary_title": "Analysis Error",
#                 "overall_summary": "We could not generate the text summary at this time, but your detailed data is available below."
#             }

#     except Exception as e:
#         logger.error(f"Error in Groq communicator agent: {e}", exc_info=True)
#         return {
#             "summary_title": "Service Unavailable",
#             "overall_summary": "We encountered an error generating your summary."
#         }


# # --- Main Orchestrator ---
# def handle_comparison_query(user_id: int, user_type: str):
#     """
#     Orchestrates the new "Fetch-then-Compare" workflow.
#     """
#     # 1. Fetch data
#     fetch_result = run_guardian_fetcher(user_id, user_type)
    
#     if fetch_result["status"] == "error":
#         return {
#             "status": "error", 
#             "natural_answer": {"error": f"I'm sorry, I couldn't retrieve your reports. Reason: {fetch_result['reason']}"},
#             "error": True,
#             "message": fetch_result['reason'],
#             "data": {}
#         }

#     # 2. Handle the "First Report" case
#     if fetch_result["status"] == "first_report":
#         return {
#             "status": "success", 
#             "natural_answer": {
#                 "summary_title": "First Report Loaded", 
#                 "overall_summary": "As your Creditfixrr AI assistant, I've loaded your latest report. I don't have a previous report on file to compare it against."
#             },
#             "error": False,
#             "message": "First report loaded successfully, no comparison performed.",
#             "data": { "new_report_only": True }
#         }

#     # 3. Compare data in Python (Returns the custom JSON structure)
#     fetched_data = fetch_result["data"]
#     comparison_output = run_comparator_agent(fetched_data)
    
#     # 4. Generate natural language answer (Pass the custom JSON to the communicator)
#     # This now returns a DICTIONARY (Parsed JSON), not a string.
#     natural_answer_json = run_communicator_agent(comparison_output)
    
#     # 5. Return the final structured response (MERGED and FLATTENED)
#     final_response = {
#         "status": "success", 
#         "natural_answer": natural_answer_json, # Now a nested object
#         "error": comparison_output.get("error", False),
#         "message": comparison_output.get("message", "Comparison complete."),
#         "data": comparison_output.get("data", {})
#     }
#     return final_response






# report_compare_api/utils.py

import os
import json
import logging
from decimal import Decimal, InvalidOperation
from datetime import datetime, date
from django.db import connection, ProgrammingError

# --- Imports for Groq ---
from langchain_groq import ChatGroq
from itertools import cycle
from threading import Lock

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- Bureau Mappings ---
BUREAU_MAPPING = {
    "TransUnion": "TransUnion",
    "Equifax": "Equifax",
    "Experian": "Experian"
}

# --- Groq Key Manager ---
class GroqKeyManager:
    _instance = None
    _lock = Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(GroqKeyManager, cls).__new__(cls)
                cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        with self._lock:
            if self._initialized:
                return
            self.keys = self._load_keys()
            if not self.keys:
                self.keys = [os.getenv("GROQ_API_KEY") or "dummy_key"] 
            
            logger.info(f"Loaded {len(self.keys)} Groq API keys for rotation.")
            self.key_cycler = cycle(self.keys)
            self._initialized = True

    def _load_keys(self) -> list[str]:
        keys = []
        i = 1
        while True:
            key = os.getenv(f"GROQ_API_KEY_{i}")
            if key:
                keys.append(key)
                i += 1
            else:
                break
        return list(dict.fromkeys(keys))

    def get_key(self) -> str:
        with self._lock:
            return next(self.key_cycler)

key_manager = GroqKeyManager()


# --- Custom Legend for Comparison States ---
STATE_NOT_REPORTED = 0
STATE_NEW = 1
STATE_DELETED = 2
STATE_IN_DISPUTE = 3
STATE_NOT_DISPUTED = 4
STATE_UPDATED_TO_POSITIVE = 5


# Helper to fetch ONLY dispute statuses from account_histories
def fetch_dispute_statuses(account_id: int):
    """Fetches bureau_dispute_status and creditor_dispute_status from account_histories."""
    if not account_id:
        return {}
    
    query = """
        SELECT 
            bureau_dispute_status, 
            creditor_dispute_status,
            type 
        FROM account_histories 
        WHERE id = %s;
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute(query, [account_id])
            row = cursor.fetchone()
            if row:
                columns = [col[0] for col in cursor.description]
                return dict(zip(columns, row))
    except ProgrammingError as e:
        logger.error(f"Error fetching dispute statuses for ID {account_id}: {e}")
    except Exception as e:
        logger.error(f"Unexpected error in fetch_dispute_statuses: {e}")
        
    return {}


# Helper to map report type integers to strings for the error message
def map_report_type(type_int):
    type_map = {1: 'Identity IQ', 2: 'Smartcredit', 3: 'MyScoreIQ'}
    return type_map.get(type_int, 'Unknown Source')


# --- Data Extraction Helpers ---

def flatten_list(nested_list_or_dict):
    """Yields dictionaries from potentially deep nested lists/dicts."""
    if isinstance(nested_list_or_dict, dict):
        list_keys = ['accounts', 'items', 'data', 'inquiries'] 
        for key in list_keys:
            if key in nested_list_or_dict:
                yield from flatten_list(nested_list_or_dict[key])
        if 'id' in nested_list_or_dict or 'furnisher_name' in nested_list_or_dict or 'inquiry_date' in nested_list_or_dict:
            yield nested_list_or_dict
        return
    if isinstance(nested_list_or_dict, list):
        for item in nested_list_or_dict:
            yield from flatten_list(item)
        return
    return

def is_placeholder_value(val):
    """Checks if a value is one of the blacklisted placeholder values."""
    if val is None:
        return True
    v = str(val).strip().lower()
    placeholders = {
        "", "-", "--", "- -", "n/a", "na", "none", "null", "(empty)", "unknown"
    }
    return v in placeholders


def clean_numeric_string(s):
    from decimal import InvalidOperation, Decimal
    if s is None:
        return "0"
    s = str(s).replace('$', '').replace(',', '').strip()
    try:
        Decimal(s)
        return s
    except InvalidOperation:
        return "0"


def enrich_account_data(report):
    accounts = []
    account_history_blob = report.get("account_history") 
    if not account_history_blob: return accounts
    
    # 1. Decode JSON if necessary
    if isinstance(account_history_blob, str):
        try:
            account_history_blob = json.loads(account_history_blob)
        except json.JSONDecodeError:
            logger.error("Failed to decode account_history JSON string.")
            return accounts

    # 2. Collect ALL IDs first (to avoid N+1 query problem)
    all_items = list(flatten_list(account_history_blob))
    ids_to_fetch = [item.get("id") for item in all_items if isinstance(item, dict) and item.get("id")]
    
    # 3. Bulk Fetch Dispute Statuses in ONE query
    dispute_map = {}
    if ids_to_fetch:
        # Use tuple(ids_to_fetch) for SQL IN clause safe formatting
        placeholders = ','.join(['%s'] * len(ids_to_fetch))
        query = f"""
            SELECT id, bureau_dispute_status, creditor_dispute_status, type 
            FROM account_histories 
            WHERE id IN ({placeholders})
        """
        try:
            with connection.cursor() as cursor:
                cursor.execute(query, ids_to_fetch)
                rows = cursor.fetchall()
                # Create a lookup dictionary: id -> details
                for row in rows:
                    # row structure: (id, bureau_status, creditor_status, type)
                    dispute_map[row[0]] = {
                        "bureau_dispute_status": row[1],
                        "creditor_dispute_status": row[2],
                        "type": row[3]
                    }
        except Exception as e:
            logger.error(f"Bulk fetch failed: {e}")

    # 4. Process accounts using the lookup map (No SQL inside loop)
    for account_json_item in all_items:
        if not isinstance(account_json_item, dict): continue 
        
        # --- NEW: Filter out items with placeholder values in specified fields ---
        fields_to_check = ['account_number', 'furnisher_name', 'creditor_name', 'reference_number', 'furnisher']
        is_bad = False
        bad_field = None
        bad_val = None
        
        for f in fields_to_check:
            # Check if field exists and has a placeholder value
            if f in account_json_item:
                val = account_json_item[f]
                if is_placeholder_value(val):
                    is_bad = True
                    bad_field = f
                    bad_val = val
                    break
        
        if is_bad:
            # Simply log it in the terminal
            print(f"--- [FILTERED ACCOUNT] Found blacklisted value in '{bad_field}': '{bad_val}'. Skipping item.")
            logger.info(f"Filtering out account with placeholder {bad_field}: '{bad_val}'")
            continue
        # --- END FILTER ---

        account_id = account_json_item.get("id")
        balance_str = clean_numeric_string(account_json_item.get("current_balance"))
        limit_str = clean_numeric_string(account_json_item.get("high_credit") or account_json_item.get("credit_limit"))

        # Lookup from memory instead of DB
        dispute_details = dispute_map.get(account_id, {})
            
        canonical_account = {
            "furnisher_name": account_json_item.get('furnisher_name', 'Unknown'),
            "account_number": account_json_item.get('account_number') or account_json_item.get('detail', 'Unknown'),
            "account_type": account_json_item.get('account_type'),
            "payment_status": account_json_item.get('payment_status'),
            "balance": balance_str,
            "credit_limit": limit_str, 
            "credit_bureau": account_json_item.get('credit_bureau'), 
            "bureau_dispute_status": dispute_details.get('bureau_dispute_status', 0),
            "creditor_dispute_status": dispute_details.get('creditor_dispute_status', 0),
            "report_type": dispute_details.get('type'),
            "account_id": account_id 
        }
        accounts.append(canonical_account)
    return accounts


# def enrich_account_data(report):
#     accounts = []
#     account_history_blob = report.get("account_history") 
#     if not account_history_blob: return accounts
    
#     if isinstance(account_history_blob, str):
#             try:
#                 account_history_blob = json.loads(account_history_blob)
#             except json.JSONDecodeError:
#                 logger.error("Failed to decode account_history JSON string.")
#                 return accounts
    
#     for account_json_item in flatten_list(account_history_blob):
#         if not isinstance(account_json_item, dict): continue 
        
#         # 1. Extract and Clean from JSON
#         account_id = account_json_item.get("id")
#         balance_str = clean_numeric_string(account_json_item.get("balance"))
#         limit_str = clean_numeric_string(account_json_item.get("high_credit") or account_json_item.get("credit_limit"))

#         # 2. SQL Lookup for Disputes
#         dispute_details = fetch_dispute_statuses(account_id)
            
#         canonical_account = {
#             "furnisher_name": account_json_item.get('furnisher_name', 'Unknown'),
#             "account_number": account_json_item.get('account_number') or account_json_item.get('detail', 'Unknown'),
#             "account_type": account_json_item.get('account_type'),
#             "payment_status": account_json_item.get('payment_status'),
#             "balance": balance_str,
#             "credit_limit": limit_str, 
#             "credit_bureau": account_json_item.get('credit_bureau'), 
#             "bureau_dispute_status": dispute_details.get('bureau_dispute_status', 0),
#             "creditor_dispute_status": dispute_details.get('creditor_dispute_status', 0),
#             "report_type": dispute_details.get('type'),
#             "account_id": account_id 
#         }
#         accounts.append(canonical_account)
#     return accounts

def enrich_inquiry_data(report):
    """Extracts inquiry data from the 'inquiry' JSON column."""
    inquiries = []
    inquiry_blob = report.get("inquiry")
    if not inquiry_blob: return inquiries

    if isinstance(inquiry_blob, str):
        try:
            inquiry_blob = json.loads(inquiry_blob)
        except json.JSONDecodeError:
            return inquiries

    for item in flatten_list(inquiry_blob):
        if not isinstance(item, dict): continue
        
        # --- NEW: Filter out items with placeholder values in specified fields ---
        fields_to_check = ['account_number', 'furnisher_name', 'creditor_name', 'reference_number', 'furnisher']
        is_bad = False
        bad_field = None
        bad_val = None
        
        for f in fields_to_check:
            if f in item:
                val = item[f]
                if is_placeholder_value(val):
                    is_bad = True
                    bad_field = f
                    bad_val = val
                    break
        
        if is_bad:
            # Simply log it in the terminal
            print(f"--- [FILTERED INQUIRY] Found blacklisted value in '{bad_field}': '{bad_val}'. Skipping item.")
            logger.info(f"Filtering out inquiry with placeholder {bad_field}: '{bad_val}'")
            continue
        # --- END FILTER ---

        # 1. Flexible Name Extraction
        # Try every possible variation of the creditor name field
        name = (
            item.get("creditor") or 
            item.get("furnisher_name") or 
            item.get("FurnisherName") or 
            item.get("Creditor") or 
            "Unknown"
        )
        
        # 2. Flexible Date Extraction
        # Try every possible variation of the date field
        date_val = (
            item.get("date_of_inquiry") or 
            item.get("inquiry_date") or 
            item.get("DateOfInquiry") or 
            item.get("InquiryDate") or
            "UnknownDate"
        )
        
        # 3. Extract detail/identifier field (PREVIOUS CODE - COMMENTED OUT)
        # detail_val = (
        #     item.get("detail") or 
        #     item.get("account_number") or 
        #     item.get("inquiry_id") or 
        #     item.get("id") or
        #     date_val  # Fallback to date if no detail field
        # )
        
        # 3. Detail is the date (date_of_inquiry from DB)
        detail_val = date_val
        
        # 4. Create Key
        unique_key = f"{name}|{date_val}"
        
        # --- DEBUG: Catch failures immediately ---
        if unique_key == "Unknown|UnknownDate":
            logger.warning(f"Failed to parse inquiry item: {item}")

        inquiries.append({
            "furnisher_name": name,
            "inquiry_date": date_val,
            "detail": detail_val,  # detail is the date (date_of_inquiry)
            "credit_bureau": item.get("credit_bureau"),
            "unique_key": unique_key
        })
    return inquiries


# --- AGENT 1: The Guardian (Data Fetcher) ---
def run_guardian_fetcher(user_id: int, user_type: str):
    """
    Fetches T (New), T-1 (Old), and T-2 (Older) reports to allow for trend analysis.
    """
    report_data = {
        "new_report": None, "old_report": None, "older_report": None,
        "new_accounts": [], "old_accounts": [], "older_accounts": [],
        "new_inquiries": [], "old_inquiries": [], "older_inquiries": []
    }
    
    try:
        with connection.cursor() as cursor:
            # 1. Get T (New Report) - Use report_date DESC as source of truth for month/year comparison
            # report_date determines which month's report we're analyzing, pull_date is just when it was fetched
            cursor.execute(
                # "SELECT * FROM identity_i_q_s WHERE user_id = %s AND user_type = %s AND deleted_at IS NULL AND report_date IS NOT NULL ORDER BY report_date DESC, pull_date DESC, created_at DESC LIMIT 1;",
                "SELECT * FROM identity_i_q_s WHERE user_id = %s AND user_type = %s ORDER BY GREATEST(report_date, pull_date) DESC, created_at DESC LIMIT 1;",
                [user_id, user_type]
            )
            new_report_row = cursor.fetchone()
            if not new_report_row:
                return {"status": "error", "reason": "No reports found for this user.", "data": None}
            
            cols = [col[0] for col in cursor.description]
            new_report = dict(zip(cols, new_report_row))
            report_data["new_report"] = new_report

            # --- LOGGER: NEW REPORT (Latest) ---
            new_pull_date = new_report.get('pull_date')
            new_report_date = new_report.get('report_date')
            new_created_at = new_report.get('created_at')
            logger.info(f"=== LATEST REPORT (T) - Using report_date as source of truth ===")
            logger.info(f"ID: {new_report.get('id')}")
            logger.info(f"Report Date (Month/Year Source): {new_report_date}")
            logger.info(f"Pull Date (When User Fetched): {new_pull_date}")
            logger.info(f"Created At: {new_created_at}")
            logger.info(f"Previous Pointer (identity_i_q_id): {new_report.get('identity_i_q_id')}")
            logger.info(f"=================================================================")
            
            # 2. Get T-1 (Old Report) using ID from T
            old_report_id = new_report.get("identity_i_q_id")
            
            if not old_report_id:
                # First report ever
                report_data["new_accounts"] = enrich_account_data(new_report)
                report_data["new_inquiries"] = enrich_inquiry_data(new_report)
                return {"status": "first_report", "reason": "First report", "data": report_data}

            cursor.execute(
                "SELECT * FROM identity_i_q_s WHERE id = %s AND user_id = %s AND user_type = %s;",
                [old_report_id, user_id, user_type]
            )
            old_report_row = cursor.fetchone()
            
            if old_report_row:
                old_report = dict(zip(cols, old_report_row))
                report_data["old_report"] = old_report
                
                # --- LOGGER: OLD REPORT (Previous) ---
                old_pull_date = old_report.get('pull_date')
                old_report_date = old_report.get('report_date')
                old_created_at = old_report.get('created_at')
                logger.info(f"=== PREVIOUS REPORT (T-1) ===")
                logger.info(f"ID: {old_report.get('id')}")
                logger.info(f"Report Date (Month/Year Source): {old_report_date}")
                logger.info(f"Pull Date (When User Fetched): {old_pull_date}")
                logger.info(f"Created At: {old_created_at}")
                logger.info(f"Previous Pointer (identity_i_q_id): {old_report.get('identity_i_q_id')}")
                logger.info(f"=============================")

                # 3. Get T-2 (Older Report) using ID from T-1
                older_report_id = old_report.get("identity_i_q_id")
                if older_report_id:
                    cursor.execute(
                        "SELECT * FROM identity_i_q_s WHERE id = %s AND user_id = %s AND user_type = %s;",
                        [older_report_id, user_id, user_type]
                    )
                    older_report_row = cursor.fetchone()
                    if older_report_row:
                        older_report = dict(zip(cols, older_report_row))
                        report_data["older_report"] = older_report
                        # --- LOGGER: OLDER REPORT (T-2) ---
                        older_pull_date = older_report.get('pull_date')
                        older_report_date = older_report.get('report_date')
                        older_created_at = older_report.get('created_at')
                        logger.info(f"=== OLDER REPORT (T-2) ===")
                        logger.info(f"ID: {older_report.get('id')}")
                        logger.info(f"Report Date (Month/Year Source): {older_report_date}")
                        logger.info(f"Pull Date (When User Fetched): {older_pull_date}")
                        logger.info(f"Created At: {older_created_at}")
                        logger.info(f"Previous Pointer (identity_i_q_id): {older_report.get('identity_i_q_id')}")
                        logger.info(f"==========================")
                    else:
                        logger.warning(f"Could not find T-2 report with ID {older_report_id}")
                else:
                    logger.info("No pointer to T-2 found in T-1 report.")

            # --- Process Data for all valid reports ---
            report_data["new_accounts"] = enrich_account_data(new_report)
            report_data["new_inquiries"] = enrich_inquiry_data(new_report)

            if report_data["old_report"]:
                report_data["old_accounts"] = enrich_account_data(report_data["old_report"])
                report_data["old_inquiries"] = enrich_inquiry_data(report_data["old_report"])
            
            if report_data["older_report"]:
                report_data["older_accounts"] = enrich_account_data(report_data["older_report"])
                report_data["older_inquiries"] = enrich_inquiry_data(report_data["older_report"])

            return {"status": "success", "reason": None, "data": report_data}

    except ProgrammingError as e:
        logger.error(f"Guardian SQL Error: {e}", exc_info=True)
        return {"status": "error", "reason": f"SQL Error: {e}", "data": None}
    except Exception as e:
        logger.error(f"Guardian Unexpected Error: {e}", exc_info=True)
        return {"status": "error", "reason": f"An unexpected error occurred: {e}", "data": None}


# --- AGENT 2: The Comparator (Python Logic) ---

def calculate_utilization_by_bureau(accounts):
    """Calculates utilization for revolving accounts."""
    bureau_totals = {
        name: {"total_balance": Decimal(0), "total_limit": Decimal(0)}
        for name in BUREAU_MAPPING.values()
    }
    
    for acct in accounts:
        acct_type = (acct.get("account_type") or "").lower()
        bureau_name = acct.get("credit_bureau")
        is_revolving = 'revolving' in acct_type or 'credit card' in acct_type

        if is_revolving and bureau_name in BUREAU_MAPPING:
            try:
                balance = Decimal(acct.get("balance"))
                limit = Decimal(acct.get("credit_limit"))
                if limit > 0:
                    bureau_totals[bureau_name]["total_balance"] += balance
                    bureau_totals[bureau_name]["total_limit"] += limit
            except (InvalidOperation, TypeError):
                pass 
    
    output = {}
    for name, totals in bureau_totals.items():
        limit = totals["total_limit"]
        balance = totals["total_balance"]
        util_percent = (balance / limit) * 100 if limit > 0 else Decimal(0)
        output[name] = {
            "total_balance": float(balance), 
            "total_limit": float(limit), 
            "utilization_percent": round(float(util_percent), 2)
        }
    return output

def _normalize_bureau_key(bureau_name):
    """Maps API bureau name (e.g. 'TransUnion', 'Experian') to item key: transunion, experian, equifax."""
    if not bureau_name:
        return None
    s = (bureau_name or "").strip().lower()
    if "trans" in s and "union" in s:
        return "transunion"
    if "experian" in s:
        return "experian"
    if "equifax" in s:
        return "equifax"
    return None


def _get_logical_account_key(acct):
    """
    One logical account may appear once per bureau with the same account_number.
    Group by account_number when present; otherwise keep distinct by furnisher:id.
    """
    an = (acct.get("account_number") or "").strip()
    if an and an != "-":
        return an
    fid = acct.get("account_id") or ""
    fn = (acct.get("furnisher_name") or "").strip() or "Unknown"
    return f"furnisher:{fn}:{fid}"


def _pick_furnisher_and_detail(records, prefer_from_new=True):
    """Pick display furnisher_name and detail (account_number) from a list of records."""
    if not records:
        return "Unknown", "-"
    # Prefer first record with non-empty furnisher and detail
    for r in records:
        fn = (r.get("furnisher_name") or "").strip()
        detail = (r.get("account_number") or r.get("detail") or "").strip()
        if fn or detail:
            return fn or "Unknown", detail or "-"
    r = records[0]
    return (r.get("furnisher_name") or "Unknown", (r.get("account_number") or r.get("detail") or "-"))


def compare_datasets(newer_accounts, older_accounts, newer_inquiries, older_inquiries):
    """
    Compare two sets of data (A vs B) with bureau-level tracking.
    One logical account (same account_number across bureaus) produces one row;
    transunion/experian/equifax show status per bureau (New, Deleted, Not reported).
    """
    def is_negative(acct):
        status = (acct.get("payment_status") or "").lower()
        return "collection" in status or "late" in status or "charge off" in status

    bureau_keys = ["transunion", "experian", "equifax"]

    # Index new/old by logical account key, then by bureau (each record has credit_bureau)
    def build_by_logical_and_bureau(accounts):
        by_key = {}
        by_key_bureau = {}
        for acct in accounts:
            key = _get_logical_account_key(acct)
            by_key.setdefault(key, []).append(acct)
            bureau = _normalize_bureau_key(acct.get("credit_bureau"))
            if bureau:
                by_key_bureau[(key, bureau)] = acct
        return by_key, by_key_bureau

    new_by_key, new_by_key_bureau = build_by_logical_and_bureau(newer_accounts)
    old_by_key, old_by_key_bureau = build_by_logical_and_bureau(older_accounts)
    all_logical_keys = set(new_by_key.keys()) | set(old_by_key.keys())

    results = {
        "new_accounts": [], "accounts_deleted": [], "new_negative_account": [],
        "inquiries_deleted": [], "inquiries": [], "update_positive": [], "accounts_in_dispute": [],
        "negative_data": [], "accounts_still_negative": [], "all_data": []
    }

    def make_item(furnisher_name, detail, status_by_bureau, direct=STATE_NOT_REPORTED):
        return {
            "furnisher_name": furnisher_name,
            "type": "Account",
            "detail": detail,
            "transunion": status_by_bureau.get("transunion", STATE_NOT_REPORTED),
            "experian": status_by_bureau.get("experian", STATE_NOT_REPORTED),
            "equifax": status_by_bureau.get("equifax", STATE_NOT_REPORTED),
            "direct": direct,
        }

    for logical_key in all_logical_keys:
        new_records = new_by_key.get(logical_key, [])
        old_records = old_by_key.get(logical_key, [])
        furnisher, detail = _pick_furnisher_and_detail(new_records or old_records)
        # When grouped by account_number, show that number; avoid "-" when we have it
        if not logical_key.startswith("furnisher:") and logical_key.strip():
            detail = logical_key

        # Per-bureau status: New, Deleted, or Not reported
        status_by_bureau = {}
        for b in bureau_keys:
            in_new = (logical_key, b) in new_by_key_bureau
            in_old = (logical_key, b) in old_by_key_bureau
            if in_new and not in_old:
                status_by_bureau[b] = STATE_NEW
            elif in_old and not in_new:
                status_by_bureau[b] = STATE_DELETED
            else:
                status_by_bureau[b] = STATE_NOT_REPORTED

        has_new = any(status_by_bureau.get(b) == STATE_NEW for b in bureau_keys)
        has_deleted = any(status_by_bureau.get(b) == STATE_DELETED for b in bureau_keys)
        has_existing = any(
            (logical_key, b) in new_by_key_bureau and (logical_key, b) in old_by_key_bureau
            for b in bureau_keys
        )

        is_negative_new = any(is_negative(r) for r in new_records)
        is_negative_old = any(is_negative(r) for r in old_records)

        # 1. New accounts (at least one bureau newly reporting this account)
        if has_new:
            item = make_item(furnisher, detail, status_by_bureau, STATE_NEW)
            results["new_accounts"].append(item)
            results["all_data"].append(item)
            if is_negative_new:
                item_neg = make_item(furnisher, detail, status_by_bureau, STATE_NEW)
                results["new_negative_account"].append(item_neg)
                results["negative_data"].append(item_neg)

        # 2. Deleted (at least one bureau dropped this account)
        if has_deleted:
            item = make_item(furnisher, detail, status_by_bureau, STATE_DELETED)
            results["accounts_deleted"].append(item)
            results["all_data"].append(item)

        # 3. Existing (in both reports for at least one bureau): dispute, update_positive, still_negative, newly_negative
        if has_existing:
            # Per-bureau status for existing: updated positive, still negative, or newly negative
            existing_status = {}
            for b in bureau_keys:
                new_acct = new_by_key_bureau.get((logical_key, b))
                old_acct = old_by_key_bureau.get((logical_key, b))
                if not new_acct or not old_acct:
                    existing_status[b] = status_by_bureau.get(b, STATE_NOT_REPORTED)
                else:
                    was_neg = is_negative(old_acct)
                    now_neg = is_negative(new_acct)
                    if was_neg and not now_neg:
                        existing_status[b] = STATE_UPDATED_TO_POSITIVE
                    elif was_neg and now_neg:
                        existing_status[b] = STATE_NOT_REPORTED  # still negative (we emit in accounts_still_negative)
                    elif not was_neg and now_neg:
                        existing_status[b] = STATE_NEW  # newly negative for this bureau
                    else:
                        existing_status[b] = STATE_NOT_REPORTED

            b_disp = (new_records[0].get("bureau_dispute_status", 0) if new_records else 0) or 0
            c_disp = (new_records[0].get("creditor_dispute_status", 0) if new_records else 0) or 0

            if b_disp == STATE_IN_DISPUTE or c_disp == STATE_IN_DISPUTE:
                item_disp = make_item(furnisher, detail, {b: b_disp for b in bureau_keys}, c_disp)
                results["accounts_in_dispute"].append(item_disp)
                results["all_data"].append(item_disp)

            if any(existing_status.get(b) == STATE_UPDATED_TO_POSITIVE for b in bureau_keys):
                item_pos = make_item(furnisher, detail, existing_status, STATE_UPDATED_TO_POSITIVE)
                results["update_positive"].append(item_pos)
                results["all_data"].append(item_pos)

            if is_negative_old and is_negative_new and has_existing:
                still_neg_status = {b: STATE_NOT_REPORTED for b in bureau_keys}
                for b in bureau_keys:
                    if (logical_key, b) in new_by_key_bureau and (logical_key, b) in old_by_key_bureau:
                        if is_negative(new_by_key_bureau[(logical_key, b)]):
                            still_neg_status[b] = STATE_NOT_REPORTED  # present and still negative
                item_still = make_item(furnisher, detail, still_neg_status, STATE_NOT_REPORTED)
                results["accounts_still_negative"].append(item_still)
                results["negative_data"].append(item_still)
                if item_still not in results["all_data"]:
                    results["all_data"].append(item_still)

            # Only add "turned negative" here if we didn't already add this account as "new negative" in section 1
            if not is_negative_old and is_negative_new and not has_new:
                item_new_neg = make_item(furnisher, detail, existing_status, STATE_NOT_REPORTED)
                results["new_negative_account"].append(item_new_neg)
                results["negative_data"].append(item_new_neg)
                if item_new_neg not in results["all_data"]:
                    results["all_data"].append(item_new_neg)
            elif is_negative_new and not any(existing_status.get(b) == STATE_UPDATED_TO_POSITIVE for b in bureau_keys):
                results["negative_data"].append(make_item(furnisher, detail, existing_status, STATE_NOT_REPORTED))

    # --- 4. PROCESS ALL INQUIRIES ---
    new_inq_keys = {x['unique_key'] for x in newer_inquiries}
    old_inq_keys = {x['unique_key'] for x in older_inquiries}
    
    # Add all inquiries from newer report with correct format (matching account format)
    for inquiry in newer_inquiries:
        # Determine status: STATE_NEW for new inquiries, STATE_NOT_REPORTED for existing
        status_to_use = STATE_NEW if inquiry['unique_key'] not in old_inq_keys else STATE_NOT_REPORTED
        # detail is the date (date_of_inquiry from DB)
        detail_date = inquiry.get("detail") or inquiry.get("inquiry_date", "Unknown")
        results["inquiries"].append({
            "furnisher_name": inquiry["furnisher_name"],
            "type": "Inquiry",
            "detail": detail_date,  # detail is the date (date_of_inquiry)
            "transunion": status_to_use,
            "experian": status_to_use,
            "equifax": status_to_use,
            "direct": status_to_use  # direct represents creditor status
        })
    
    # Check if we are in the "Previous" comparison (T-1 vs T-2)
    # We can guess this if 'newer_inquiries' matches the length of T-1 we saw earlier
    if len(older_inquiries) > 0:
        logger.info(f"\n--- DEBUGGING INQUIRY COMPARISON ---")
        logger.info(f"Older Set (Count: {len(older_inquiries)}): {list(old_inq_keys)[:3]}...") 
        logger.info(f"Newer Set (Count: {len(newer_inquiries)}): {list(new_inq_keys)[:3]}...")
        diff = old_inq_keys - new_inq_keys
        logger.info(f"Calculated Difference (Deleted): {diff}")
        logger.info(f"------------------------------------\n")

    # Track deleted inquiries (inquiries that were in old but not in new)
    for key in old_inq_keys - new_inq_keys:
        original = next(x for x in older_inquiries if x['unique_key'] == key)
        # detail is the date (date_of_inquiry from DB)
        detail_date = original.get("detail") or original.get("inquiry_date", "Unknown")
        results["inquiries_deleted"].append({
            "furnisher_name": original["furnisher_name"],
            "type": "Inquiry",
            "detail": detail_date,  # detail is the date (date_of_inquiry)
            "transunion": STATE_DELETED,
            "experian": STATE_DELETED,
            "equifax": STATE_DELETED,
            "direct": STATE_DELETED
        })

    return results


def run_comparator_agent(data: dict):
    """
    Runs comparison for (T vs T-1) AND (T-1 vs T-2) to get counts.
    """
    # 1. Fetch Data
    new_rpt = data.get("new_report", {})
    old_rpt = data.get("old_report", {})
    
    new_accts = data.get("new_accounts", [])
    old_accts = data.get("old_accounts", [])
    older_accts = data.get("older_accounts", []) # T-2

    new_inqs = data.get("new_inquiries", [])
    old_inqs = data.get("old_inquiries", [])
    older_inqs = data.get("older_inquiries", []) # T-2

    # --- 2. Compare T vs T-1 (Current Period) ---
    current_diff = compare_datasets(new_accts, old_accts, new_inqs, old_inqs)

    # --- 3. Compare T-1 vs T-2 (Previous Period) ---
    previous_diff = compare_datasets(old_accts, older_accts, old_inqs, older_inqs)

    # --- 4. Build Output Structure ---
    output_data = {
        # -- Metrics for Graph/Frontend --
        "credit_utilization": calculate_utilization_by_bureau(new_accts),
        # "credit_score_diff": None,

        # -- Current Comparison (Arrays) --
        "new_accounts": current_diff["new_accounts"],
        "accounts_deleted": current_diff["accounts_deleted"],
        "new_negative_account": current_diff["new_negative_account"],
        "inquiries_deleted": current_diff["inquiries_deleted"],
        "inquiries": current_diff["inquiries"],
        
        # -- Other Current Lists --
        "update_positive": current_diff["update_positive"],
        # "accounts_in_dispute": current_diff["accounts_in_dispute"],
        "negative_data": current_diff["negative_data"],
        "all_data": current_diff["all_data"],
        
        # -- Current Counts --
        "count_new_accounts": len(current_diff["new_accounts"]),
        "count_accounts_deleted": len(current_diff["accounts_deleted"]),
        "count_new_negative": len(current_diff["new_negative_account"]),
        "count_inquiries_deleted": len(current_diff["inquiries_deleted"]),

        # -- Previous Counts (T-1 vs T-2) --
        "previous_count_new_accounts": len(previous_diff["new_accounts"]),
        "previous_count_accounts_deleted": len(previous_diff["accounts_deleted"]),
        "previous_count_new_negative": len(previous_diff["new_negative_account"]),
        "previous_count_inquiries_deleted": len(previous_diff["inquiries_deleted"]),
        
        # -- Previous Comparison Arrays (T-1 vs T-2) --
        "previous_inquiries": previous_diff["inquiries"],
        "previous_inquiries_deleted": previous_diff["inquiries_deleted"],
        
        # -- Accounts Still Negative (Current: T vs T-1) --
        "accounts_still_negative": current_diff["accounts_still_negative"],
        "count_accounts_still_negative": len(current_diff["accounts_still_negative"]),
        
        # -- Accounts Still Negative (Previous: T-1 vs T-2) --
        "previous_accounts_still_negative": previous_diff["accounts_still_negative"],
        "previous_count_accounts_still_negative": len(previous_diff["accounts_still_negative"]),
        
        # -- Report Dates for Summary Title --
        "new_report_date": new_rpt.get("report_date"),
        "new_pull_date": new_rpt.get("pull_date"),
        "old_report_date": old_rpt.get("report_date") if old_rpt else None,
        "old_pull_date": old_rpt.get("pull_date") if old_rpt else None,
    }

    # --- SCORE EXTRACTION LOGIC (UPDATED) ---
    def get_avg_score(rpt_dict):
        if not rpt_dict: return 0
        
        # Handle stringified JSON if necessary
        raw = rpt_dict.get("credit_score")
        if isinstance(raw, str):
            try: raw = json.loads(raw)
            except: return 0
        if not isinstance(raw, dict): return 0

        # Try to find scores in the nested bureau objects
        valid_scores = []
        for bureau in ["TransUnion", "Experian", "Equifax"]:
            bureau_data = raw.get(bureau)
            if isinstance(bureau_data, dict):
                # Try "score" (string or int)
                val = bureau_data.get("score")
                if val:
                    try: valid_scores.append(int(val))
                    except: pass
        
        # If we found scores, return the average
        if valid_scores:
            return sum(valid_scores) // len(valid_scores)
            
        # Fallback: Try "vantageScore" (Legacy)
        return int(raw.get("vantageScore", 0))

    try:
        ns = get_avg_score(new_rpt)
        os = get_avg_score(old_rpt)
        
        # Only populate if we have valid scores for BOTH months
        # if ns > 0 and os > 0:
        #     output_data["credit_score_diff"] = {
        #         "new_score": ns,
        #         "old_score": os,
        #         "change": ns - os
        #     }
    except Exception as e:
        logger.warning(f"Score calculation failed: {e}")

    return {
        "error": False,
        "message": "Comparison complete",
        "data": output_data
    }


# --- AGENT 3: The Communicator (Natural Language Presenter) ---
def run_communicator_agent(comparison_output: dict):
    data = comparison_output["data"]
    
    # Extract report date for summary title - report_date is the source of truth for month/year
    report_date = data.get("new_report_date")
    if not report_date:
        logger.warning("No report_date found, falling back to pull_date for summary title")
        report_date = data.get("new_pull_date")
    summary_month_year = "Unknown Month"
    
    if report_date:
        try:
            # Handle both string and datetime objects
            if isinstance(report_date, str):
                # Try parsing different date formats
                for fmt in ["%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"]:
                    try:
                        dt = datetime.strptime(report_date.split('.')[0], fmt)
                        summary_month_year = dt.strftime("%B %Y")
                        break
                    except:
                        continue
            elif isinstance(report_date, datetime):
                summary_month_year = report_date.strftime("%B %Y")
            elif hasattr(report_date, 'strftime'):
                summary_month_year = report_date.strftime("%B %Y")
        except Exception as e:
            logger.warning(f"Could not parse report date for summary title: {e}. Using default.")
    
    logger.info(f"=== SUMMARY TITLE GENERATION ===")
    logger.info(f"Using report_date as source of truth for month/year: {summary_month_year}")
    logger.info(f"Report Date Used: {report_date}")
    logger.info(f"=================================")

    # --- 1. Score Data ---
    score_summary = ""
    # score_diff = data.get("credit_score_diff")
    # if score_diff:
    #     change = score_diff['change']
    #     direction = "increased" if change > 0 else "decreased" if change < 0 else "remained stable"
    #     sign = "+" if change > 0 else ""
    #     score_summary = f"\n- Credit Score: Your score {direction} from {score_diff['old_score']} to {score_diff['new_score']} (Change: {sign}{change} points)."

    # --- 2. Utilization Data ---
    util_data_new = data.get("credit_utilization", {})
    util_summary = ""
    if util_data_new:
        util_summary = "\n=== CREDIT UTILIZATION DATA ===\n"
        for bureau, values in util_data_new.items():
            balance = values.get('total_balance', 0)
            limit = values.get('total_limit', 0)
            percent = values.get('utilization_percent', 0)
            util_summary += f"- {bureau}: {percent}% utilization (Balance: ${balance:,.2f} / Limit: ${limit:,.2f})\n"
        util_summary += "=== END UTILIZATION DATA ===\n"
        
    summary_text = f"{score_summary}\n{util_summary}"
    
    if data["update_positive"]:
        names = ", ".join(set([a["furnisher_name"] for a in data["update_positive"]]))
        summary_text += f"\n- Accounts with Positive Updates: {len(data['update_positive'])} found. Items resolved include: {names}"
    
    if data["new_accounts"]:
        names = ", ".join(set([a["furnisher_name"] for a in data["new_accounts"]]))
        summary_text += f"\n- New Accounts Added: {len(data['new_accounts'])} found. New creditors: {names}"

    if data["accounts_deleted"]:
        names = ", ".join(set([a["furnisher_name"] for a in data["accounts_deleted"]]))
        summary_text += f"\n- Accounts Deleted: {len(data['accounts_deleted'])} found. Items removed include: {names}"
        
    # if data["accounts_in_dispute"]:
    #     names = ", ".join(set([a["furnisher_name"] for a in data["accounts_in_dispute"]]))
    #     summary_text += f"\n- Accounts Currently In Dispute: {len(data['accounts_in_dispute'])} found. Disputed items: {names}"

    if data["negative_data"]:
        names = ", ".join(set([a["furnisher_name"] for a in data["negative_data"]]))
        summary_text += f"\n- Accounts with Negative Status: {len(data['negative_data'])} accounts are still reporting or newly reporting negative information. Creditors: {names}"

    if not summary_text.strip():
        summary_text = "I've analyzed your reports, but I did not find any significant changes in the accounts being monitored."

    prompt = f"""You are the AI assistant for "Creditfixrr", an AI-powered credit repair software.

Generate a JSON object summary of month-over-month credit report changes based on the data below.

REQUIREMENTS:
- OUTPUT MUST BE STRICT VALID JSON.
- DO NOT INCLUDE MARKDOWN FORMATTING (like ```json).
- DO NOT INCLUDE CONVERSATIONAL TEXT OUTSIDE THE JSON.
- Use a helpful, professional, and empowering tone with FIRST PERSON perspective (e.g., "Your credit utilization...", "You have...").
- Each field should provide MEANINGFUL, ACTIONABLE insights - not just one-line statements.
- Write 2-4 sentences per field to give context and helpful information.
- When there are no changes, explain what this means positively and provide relevant advice.

CRITICAL INSTRUCTION FOR MISSING DATA:
- **NEVER return null, "None", or single-sentence dismissals.**
- When no changes exist for a category, write 2-3 sentences that:
  1. Acknowledge the stability/lack of changes
  2. Explain what this means for the user's credit health
  3. Provide a brief, relevant tip or positive framing

EXAMPLES OF GOOD vs BAD RESPONSES:

❌ BAD: "No negative accounts reported."
✅ GOOD: "Great news! You have no new negative accounts this month, which means your payment history remains clean. Continue making on-time payments to maintain this positive trajectory and strengthen your credit profile over time."

❌ BAD: "No changes to personal information."
✅ GOOD: "Your personal information matches your previous report with no updates. This consistency is good for credit verification purposes. If you've recently moved or changed contact details, make sure to update your information with your creditors to avoid any communication issues."

❌ BAD: "No status changes detected."
✅ GOOD: "All your accounts maintained their current status this month. This stability is positive as long as you're keeping accounts in good standing. Continue your current payment patterns to build a strong credit history over time."

❌ BAD: "Balances and payment history remained consistent."
✅ GOOD: "Your account balances and payment patterns have remained steady this month. Consistent, on-time payments are one of the most important factors in building strong credit. If your balances are high, consider creating a paydown strategy to improve your credit utilization ratio."

DATA:
{summary_text}

JSON SCHEMA TO FOLLOW:
{{
  "summary_title": "Summary for {summary_month_year}",
  
  "introduction": "Write 2-3 engaging sentences that provide an overview of the most important changes (or stability) in the credit report. Highlight the biggest wins or areas needing attention.",
  
  "positive_changes": "Write 2-4 sentences about successful deletions, positive status updates, or score improvements. If none exist, explain that maintaining clean credit is itself positive and provide encouragement about consistent payment behavior building long-term credit health.",
  
  "negative_accounts": "Write 2-4 sentences about accounts reporting negative information. If none exist, celebrate this achievement, explain its importance for creditworthiness, and encourage continued responsible credit behavior.",
  
  "new_accounts": "Write 2-3 sentences about newly added accounts. If none were added, explain that strategic account opening can help (but isn't always necessary), and that existing accounts are continuing to build history.",
  
  "removed_accounts": "Write 2-3 sentences about deleted accounts. If none were removed, explain that account stability is normal and positive, and mention that dispute resolution (if applicable) takes time.",
  
  "status_changes": "Write 2-3 sentences about any status changes in existing accounts. If none occurred, frame this as stability, which is positive for credit consistency.",
  
  "balance_and_payment_updates": "Write 3-4 sentences analyzing balance changes and payment patterns. If balances are consistent, provide tips on strategic paydown or maintaining current positive behavior.",
  
  "personal_info_updates": "Write 2-3 sentences about personal information changes. If none occurred, mention the importance of data accuracy and encourage periodic verification.",
  
  "credit_utilization": "Write 3-4 sentences providing detailed analysis of utilization per bureau with specific percentages from the data. Explain what the percentages mean (ideal is under 30%, excellent is under 10%) and provide actionable advice on improvement if needed.",
  
  "credit_monitoring_recommendations": "Write 3-4 sentences with specific, actionable recommendations based on the current report status. Tailor advice to the user's specific situation (e.g., if utilization is high, focus on that; if disputes are active, explain next steps).",
  
  "credit_score_changes": "Write 3-4 sentences about score changes if data is available. Explain what caused the change and what it means. If no data is available, explain why score tracking is important and encourage checking back next month.",
  
  "overall_summary": "Write 3-4 sentences that tie everything together, provide encouragement, and give 1-2 specific action items the user should focus on for the coming month."
}}

Remember: Every field should provide value, context, and actionable insights. Users are checking their credit health - give them meaningful information, not placeholder text.
"""
    try:
        llm = ChatGroq(
            model="openai/gpt-oss-20b", 
            groq_api_key=key_manager.get_key(),
            temperature=0.4
        )
        response = llm.invoke(prompt)
        content = response.content.strip()

        # --- PARSING LOGIC TO ENSURE PROPER JSON OBJECT IS RETURNED ---
        # 1. Clean Markdown Code Blocks if present
        if content.startswith("```json"):
            content = content.replace("```json", "", 1)
            if content.endswith("```"):
                content = content[:-3]
        elif content.startswith("```"):
            content = content.replace("```", "", 1)
            if content.endswith("```"):
                content = content[:-3]
        
        # 2. Parse string to Dictionary
        try:
            parsed_json = json.loads(content.strip())
            return parsed_json
        except json.JSONDecodeError as e:
            logger.error(f"LLM failed to generate valid JSON. Raw content: {content[:100]}... Error: {e}")
            return {
                "summary_title": "Analysis Error",
                "overall_summary": "We could not generate the text summary at this time, but your detailed data is available below."
            }

    except Exception as e:
        logger.error(f"Error in Groq communicator agent: {e}", exc_info=True)
        return {
            "summary_title": "Service Unavailable",
            "overall_summary": "We encountered an error generating your summary."
        }



# --- Main Orchestrator ---
def handle_comparison_query(user_id: int, user_type: str):
    fetch_result = run_guardian_fetcher(user_id, user_type)
    
    if fetch_result["status"] == "error":
        return {"error": True, "message": fetch_result['reason'], "data": {}}

    if fetch_result["status"] == "first_report":
         return {"error": False, "message": "First report", "data": {"new_report_only": True}}

    # Compare
    comparison_output = run_comparator_agent(fetch_result["data"])
    
    # Communicate
    natural_answer = run_communicator_agent(comparison_output)
    
    return {
        "status": "success", 
        "natural_answer": natural_answer,
        "error": False,
        "message": "Comparison successful",
        "data": comparison_output["data"]
    }