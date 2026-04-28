# import os
# import json
# import logging
# import re
# from decimal import Decimal, InvalidOperation
# from datetime import datetime, date
# from django.db import connection, ProgrammingError
# from concurrent.futures import ThreadPoolExecutor, as_completed

# # --- Imports for Groq & AI ---
# from langchain_groq import ChatGroq
# from langchain_core.prompts import ChatPromptTemplate
# from langchain_core.output_parsers import JsonOutputParser
# from itertools import cycle
# from threading import Lock

# # --- Import Models ---
# from .models import CreditProfileSnapshot

# # Configure logging
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)

# # ==========================================
# # 0. CONFIGURATION & HELPERS
# # ==========================================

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
#         if self._initialized: return
#         with self._lock:
#             if self._initialized: return
#             self.keys = self._load_keys()
#             if not self.keys:
#                 self.keys = [os.getenv("GROQ_API_KEY") or "dummy_key"]
#             logger.info(f"Loaded {len(self.keys)} Groq API keys.")
#             self.key_cycler = cycle(self.keys)
#             self._initialized = True

#     def _load_keys(self) -> list[str]:
#         keys = []
#         i = 1
#         while True:
#             key = os.getenv(f"GROQ_API_KEY_{i}")
#             if key: keys.append(key); i += 1
#             else: break
#         return list(dict.fromkeys(keys))

#     def get_key(self) -> str:
#         with self._lock: return next(self.key_cycler)

# key_manager = GroqKeyManager()

# def get_llm():
#     """Returns a ChatGroq instance with a rotated key."""
#     return ChatGroq(
#         model_name="openai/gpt-oss-120b", # High intelligence model
#         api_key=key_manager.get_key(),
#         temperature=0.1 # Low temp for factual compliance analysis
#     )

# def flatten_list(nested):
#     if isinstance(nested, dict):
#         for k, v in nested.items():
#             if k in ['accounts', 'items', 'data']: yield from flatten_list(v)
#         if 'id' in nested or 'furnisher_name' in nested: yield nested
#     elif isinstance(nested, list):
#         for i in nested: yield from flatten_list(i)

# def clean_numeric(s):
#     if not s: return "0"
#     return str(s).replace('$', '').replace(',', '').strip()

# # ==========================================
# # 1. DATA INGESTION & COMPARISON
# # ==========================================

# def enrich_account_data(report):
#     """Parses raw JSON report into clean, flat account objects."""
#     accounts = []
#     blob = report.get("account_history")
#     if not blob: return accounts
    
#     if isinstance(blob, str):
#         try: blob = json.loads(blob)
#         except: return accounts

#     all_items = list(flatten_list(blob))
#     ids = [i.get("id") for i in all_items if isinstance(i, dict) and i.get("id")]
    
#     dispute_map = {}
#     if ids:
#         try:
#             with connection.cursor() as c:
#                 placeholders = ','.join(['%s'] * len(ids))
#                 c.execute(f"SELECT id, bureau_dispute_status, creditor_dispute_status FROM account_histories WHERE id IN ({placeholders})", ids)
#                 for r in c.fetchall():
#                     dispute_map[r[0]] = {"bureau": r[1], "creditor": r[2]}
#         except Exception as e: logger.error(f"DB Error: {e}")

#     for item in all_items:
#         if not isinstance(item, dict): continue
#         aid = item.get("id")
#         d_info = dispute_map.get(aid, {})
        
#         accounts.append({
#             "account_id": aid,
#             "furnisher": item.get('furnisher_name', 'Unknown'),
#             "account_number": item.get('account_number') or item.get('detail'),
#             "type": item.get('account_type', 'Unknown'),
#             "status": item.get('account_status', 'Unknown'),
#             "payment_status": item.get('payment_status', 'Unknown'),
#             "balance": clean_numeric(item.get('balance')),
#             "limit": clean_numeric(item.get('credit_limit') or item.get('high_credit')),
#             "date_opened": item.get('date_opened'),
#             "date_last_active": item.get('date_last_payment') or item.get('date_last_active'),
#             "comments": item.get('comments'),
#             "bureau_dispute_status": d_info.get('bureau'),
#             "creditor_dispute_status": d_info.get('creditor')
#         })
#     return accounts

# def get_account_history(account_id):
#     """Fetches the 'Round' history from the database."""
#     if not account_id: return 0
#     try:
#         with connection.cursor() as c:
#             c.execute("""
#                 SELECT MAX(l.letter_round) 
#                 FROM letters l 
#                 JOIN letterables lb ON l.id = lb.letter_id 
#                 WHERE lb.letterable_id = %s AND lb.letterable_type = 'App\\Models\\AccountHistory'
#             """, [account_id])
#             res = c.fetchone()
#             return res[0] if res and res[0] else 0
#     except: return 0

# # ==========================================
# # 2. SPECIALIZED AGENT PROMPTS
# # ==========================================

# AGENTS = {
#     "METRO2": """
#         ROLE: Metro-2 Compliance Auditor.
#         TASK: Check for logical data inconsistencies.
#         RULES:
#         1. If 'Payment Status' is 'Paid' or 'Closed', 'Balance' MUST be 0.
#         2. 'Date Last Active' cannot be after 'Date Reported'.
#         3. Identify any 'Header' or 'Segment' anomalies implied by the data.
        
#         CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
#         OUTPUT JSON: {{{{ "flags": ["list of specific violation strings"], "detected": true/false }}}}
#     """,
#     "FCRA": """
#         ROLE: FCRA Legal Analyst.
#         TASK: Check for Accuracy, Completeness, and Obsolescence.
#         RULES:
#         1. Check if 'Date Opened' is missing.
#         2. Check if 'Account Number' is missing or empty.
#         3. Check if account is >7 years old (Date Last Active vs Current Date).
        
#         CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
#         OUTPUT JSON: {{{{ "flags": ["list of violations"], "detected": true/false }}}}
#     """,
#     "FDCPA": """
#         ROLE: FDCPA Violation Detector.
#         TASK: Analyze Collection/Debt Buyer accounts.
#         CONTEXT: This account is marked as NEW on the report? {{is_new}}
#         RULES:
#         1. If 'is_new' is True and Status is 'Collection', flag as potential 'Debt Parking'.
#         2. Check for abusive language in 'Comments'.
        
#         CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
#         OUTPUT JSON: {{{{ "flags": ["list of violations"], "detected": true/false }}}}
#     """,
#     "TILA": """
#         ROLE: TILA/FCBA Auditor.
#         TASK: Analyze Revolving Credit Accounts.
#         RULES:
#         1. If Type is 'Credit Card'/'Revolving', 'Credit Limit' MUST be present and > 0.
#         2. Check for billing error dispute flags.
        
#         CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
#         OUTPUT JSON: {{{{ "flags": ["list of violations"], "detected": true/false }}}}
#     """,
#     "FACTA": """
#         ROLE: FACTA Security Auditor.
#         TASK: Check Account Number Masking.
#         RULES:
#         1. If 'Account Number' shows more than last 4 digits unmasked, FLAG IT.
#         2. Look for identity theft indicators.
        
#         CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
#         OUTPUT JSON: {{{{ "flags": ["list of violations"], "detected": true/false }}}}
#     """,
#     "ECOA": """
#         ROLE: ECOA & State Law Auditor.
#         TASK: Check for Authorized User & Spousal nuances.
#         RULES:
#         1. If user is 'Authorized User' but has negative history, FLAG as ECOA violation.
#         2. Check for Repo notices if Status is 'Repossession'.
        
#         CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
#         OUTPUT JSON: {{{{ "flags": ["list of violations"], "detected": true/false }}}}
#     """
# }

# STRATEGIST_PROMPT = """
#     ROLE: Lead Credit Repair Strategist.
#     INPUT: 
#     - Account: {account_json}
#     - Violations Found: {violations}
#     - Current Dispute Round: {round}
    
#     TASK: Determine the optimal next action.
    
#     LOGIC LADDER:
#     1. IF Round > 3 AND Violations are Serious: Recommend "ESCALATE" (CFPB/AG/BBB).
#     2. IF Collection AND Balance < 500 AND No Violations: Recommend "NEGOTIATE_PFD" (Pay for Delete).
#     3. IF Violation exists: Recommend "DISPUTE" (Cite specific laws).
#     4. IF Positive Account: Recommend "MONITOR" (Do not dispute).
#     5. IF Round > 5: Recommend "ATTORNEY_CONSULT" or "NCUA/OCC Complaint".

#     OUTPUT JSON:
#     {{
#         "action": "DISPUTE | ESCALATE_CFPB | ESCALATE_AG | NEGOTIATE_PFD | MONITOR",
#         "method": "Factual | Metro2 | 609_Validation | Goodwill | Complaint",
#         "score_impact": "High (20-40 pts) | Med (10-20 pts) | Low",
#         "reasoning": "Brief explanation for the user."
#     }}
# """

# EXECUTIVE_PROMPT = """
#     ROLE: Executive Credit Consultant.
#     INPUT: Analysis of {count} accounts. Summary of issues: {summary_text}.
    
#     TASK: Write a high-level "Executive Summary" and "General Recommendations".
    
#     OUTPUT JSON:
#     {{
#         "executive_summary": "4-5 sentences summarizing the overall profile health and major risks.",
#         "general_recommendations": ["List of 5-6 bullet points for overall credit health (e.g. Lower Utilization, Freeze LexisNexis)"]
#     }}
# """

# # ==========================================
# # 3. AGENT EXECUTION FUNCTIONS
# # ==========================================

# def run_specialized_agent(agent_name, account_data, extra_context={}):
#     """Runs a single specialized agent prompt with hardened error handling."""
#     try:
#         llm = get_llm()
#         prompt_text = AGENTS[agent_name].format(**extra_context)
#         # Add strict JSON instruction
#         enhanced_prompt = prompt_text + "\n\nIMPORTANT: Return ONLY valid JSON. No markdown, no code blocks, no explanations. Just the JSON object."
        
#         # Escape braces in the JSON to prevent LangChain from treating them as template variables
#         account_json_str = json.dumps(account_data).replace("{", "{{").replace("}", "}}")
        
#         prompt = ChatPromptTemplate.from_messages([
#             ("system", enhanced_prompt),
#             ("human", f"Account Data: {account_json_str}")
#         ])
        
#         # First get raw string output
#         chain_raw = prompt | llm
#         raw_response = chain_raw.invoke({})
        
#         # Extract content if it's an AIMessage object
#         if hasattr(raw_response, 'content'):
#             response_text = raw_response.content
#         else:
#             response_text = str(raw_response)
        
#         # Clean up markdown code blocks if present
#         response_text = response_text.strip()
#         if response_text.startswith("```json"):
#             response_text = response_text[7:]
#         if response_text.startswith("```"):
#             response_text = response_text[3:]
#         if response_text.endswith("```"):
#             response_text = response_text[:-3]
#         response_text = response_text.strip()
        
#         # Try to parse JSON
#         try:
#             result = json.loads(response_text)
#         except json.JSONDecodeError as json_err:
#             logger.warning(f"Agent {agent_name} JSON parse failed. Raw response: {response_text[:200]}")
#             # Try to extract JSON from the response
#             json_match = re.search(r'\{[^{}]*"flags"[^{}]*\}', response_text, re.DOTALL)
#             if json_match:
#                 try:
#                     result = json.loads(json_match.group())
#                 except:
#                     result = {"flags": [], "detected": False}
#             else:
#                 result = {"flags": [], "detected": False}
        
#         # Safety Check: Ensure result is a dict
#         if not isinstance(result, dict):
#             logger.warning(f"Agent {agent_name} returned non-dict: {result}")
#             return {"flags": [], "detected": False}
            
#         # Safety Check: Ensure 'flags' key exists
#         if "flags" not in result:
#             result["flags"] = []
#         if "detected" not in result:
#             result["detected"] = len(result.get("flags", [])) > 0
            
#         return result

#     except Exception as e:
#         # Logs the actual error preventing the crash
#         logger.warning(f"Agent {agent_name} crashed. Error: {e}")
#         return {"flags": [], "detected": False}

# def run_strategist_agent(account_data, violations, current_round):
#     """Runs the Strategist agent to decide next steps."""
#     try:
#         llm = get_llm()
#         prompt = ChatPromptTemplate.from_template(STRATEGIST_PROMPT)
#         chain = prompt | llm | JsonOutputParser()
#         return chain.invoke({
#             "account_json": json.dumps(account_data),
#             "violations": json.dumps(violations),
#             "round": current_round
#         })
#     except Exception as e:
#         logger.error(f"Strategist failed: {e}")
#         return {"action": "MONITOR", "method": "None", "score_impact": "Unknown", "reasoning": "Manual Review"}

# def run_executive_agent(all_results):
#     """Runs the final aggregation agent."""
#     try:
#         llm = get_llm()
#         count = len(all_results)
#         # Summarize violations for the prompt context
#         summary = ", ".join([f"{k}: {v['action']}" for k, v in all_results.items()])
        
#         prompt = ChatPromptTemplate.from_template(EXECUTIVE_PROMPT)
#         chain = prompt | llm | JsonOutputParser()
#         return chain.invoke({"count": count, "summary_text": summary[:2000]})
#     except:
#         return {"executive_summary": "Analysis complete.", "general_recommendations": []}

# # ==========================================
# # 4. THE MAIN ORCHESTRATOR PIPELINE
# # ==========================================

# def run_deep_analysis_pipeline(user_id, user_type):
#     """
#     The Master Function.
#     1. Fetches Reports.
#     2. Routes accounts to agents.
#     3. Aggregates and saves.
#     """
#     logger.info(f"Starting Deep Analysis for User {user_id}")
    
#     # 1. Fetch & Enrich (Reusing existing logic logic essentially)
#     # For brevity, assuming run_guardian_fetcher exists or we implement logic here
#     # (Using the logic from your provided file but simplified for this function)
#     # ... [Insert Guardian Fetcher Call Here] ...
#     # Let's assume we have the 'new_accounts' list from enrich_account_data
    
#     # Fetch report data directly from the database
#     # This is self-contained and doesn't require external comparison functions
#     try:
#         with connection.cursor() as c:
#             c.execute("SELECT * FROM identity_i_q_s WHERE user_id = %s ORDER BY created_at DESC LIMIT 1", [user_id])
#             row = c.fetchone()
#             if not row: return {"error": "No report found"}
#             cols = [col[0] for col in c.description]
#             report = dict(zip(cols, row))
#             accounts = enrich_account_data(report)
#     except Exception as e:
#         return {"error": str(e)}

#     analyzed_results = {}
#     metrics = {"total_violations": 0, "dispute_ready": 0, "potential_points": 0}

#     # 2. Parallel Agent Execution Loop
#     with ThreadPoolExecutor(max_workers=5) as executor:
#         future_map = {}
        
#         for acct in accounts:
#             acct_id = acct['account_id']
#             # Determine Applicability (The "Router" Logic)
#             agents_to_run = ["METRO2", "FCRA", "FACTA"] # Base agents
            
#             # Contextual Routing
#             acct_type = str(acct['type']).lower()
#             status = str(acct['payment_status']).lower()
            
#             if "collection" in status or "collection" in acct_type:
#                 agents_to_run.append("FDCPA")
            
#             if "credit card" in acct_type or "revolving" in acct_type:
#                 agents_to_run.append("TILA")
                
#             if "authorized" in str(acct.get('comments', '')).lower():
#                 agents_to_run.append("ECOA")

#             # Check DB for History
#             current_round = get_account_history(acct_id)
#             is_new = False # In full version, compare with T-1 report here

#             future_map[executor.submit(process_single_account, acct, agents_to_run, current_round, is_new)] = acct_id

#         # 3. Collect Results
#         for future in as_completed(future_map):
#             res = future.result()
#             analyzed_results[res['unique_key']] = res
#             if res['violations']: metrics['total_violations'] += len(res['violations'])
#             if res['action'] != "MONITOR": metrics['dispute_ready'] += 1

#     # 4. Executive Summary
#     executive_insight = run_executive_agent(analyzed_results)

#     # 5. Final JSON Payload
#     final_snapshot = {
#         "summary": {
#             "metrics": metrics,
#             "executive_report": executive_insight
#         },
#         "accounts": analyzed_results
#     }

#     # 6. Save to DB
#     CreditProfileSnapshot.objects.create(
#         user_id=user_id,
#         analysis_data=final_snapshot,
#         total_negative_items=metrics['dispute_ready'],
#         health_score=50 # Placeholder or calculate
#     )

#     return final_snapshot

# def process_single_account(acct, agents, round_num, is_new):
#     """Worker function to run all agents for one account."""
#     violations = []
    
#     # Run specialized agents
#     for agent in agents:
#         context = {"is_new": is_new}
#         res = run_specialized_agent(agent, acct, context)
#         if res.get("detected"):
#             for v in res.get("flags", []):
#                 violations.append(f"[{agent}] {v}")

#     # Run Strategist
#     strategy = run_strategist_agent(acct, violations, round_num)
    
#     return {
#         "unique_key": f"{acct['furnisher']}:{acct['account_number']}",
#         "furnisher": acct['furnisher'],
#         "violations": violations,
#         "round": round_num,
#         "action": strategy.get("action"),
#         "method": strategy.get("method"),
#         "reasoning": strategy.get("reasoning"),
#         "score_impact": strategy.get("score_impact"),
#         "details": acct # Pass raw details for frontend if needed
#     }



# import os
# import json
# import logging
# import re
# from decimal import Decimal, InvalidOperation
# from datetime import datetime, date, timedelta
# from django.db import connection, ProgrammingError
# from concurrent.futures import ThreadPoolExecutor, as_completed
# from typing import Dict, List, Tuple, Optional
# from threading import Lock
# from itertools import cycle

# # --- Imports for Groq & AI ---
# from langchain_groq import ChatGroq
# from langchain_core.prompts import ChatPromptTemplate
# from langchain_core.output_parsers import JsonOutputParser

# # --- Import Models ---
# from .models import CreditProfileSnapshot

# # Configure logging
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)

# # ==========================================
# # 0. CONFIGURATION & INFRASTRUCTURE
# # ==========================================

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
#         if self._initialized: return
#         with self._lock:
#             if self._initialized: return
#             self.keys = self._load_keys()
#             # Fallback if no specific keys found
#             if not self.keys:
#                 self.keys = [os.getenv("GROQ_API_KEY") or "dummy_key"]
#             logger.info(f"Loaded {len(self.keys)} Groq API keys.")
#             self.key_cycler = cycle(self.keys)
#             self._initialized = True

#     def _load_keys(self) -> list[str]:
#         keys = []
#         i = 1
#         while True:
#             key = os.getenv(f"GROQ_API_KEY_{i}")
#             if key: keys.append(key); i += 1
#             else: break
#         return list(dict.fromkeys(keys))

#     def get_key(self) -> str:
#         with self._lock: return next(self.key_cycler)

# key_manager = GroqKeyManager()

# def get_llm():
#     """Returns a ChatGroq instance with a rotated key."""
#     # Using a larger model for the "Holistic" reasoning capabilities
#     return ChatGroq(
#         model_name="openai/gpt-oss-120b", 
#         api_key=key_manager.get_key(),
#         temperature=0.1
#     )

# def make_json_safe(value):
#     """Recursively convert data to JSON-serializable formats."""
#     if isinstance(value, (datetime, date)):
#         return value.isoformat()
#     if isinstance(value, Decimal):
#         try: return float(value)
#         except: return str(value)
#     if isinstance(value, dict):
#         return {k: make_json_safe(v) for k, v in value.items()}
#     if isinstance(value, list):
#         return [make_json_safe(v) for v in value]
#     return value

# def clean_numeric(s):
#     """Convert various string representations to numeric string."""
#     if not s or s in ['--', '-', '']: return "0"
#     return str(s).replace('$', '').replace(',', '').strip()

# def parse_date(date_str) -> Optional[datetime]:
#     """Parse various date formats into datetime object."""
#     if not date_str or date_str in ['--', '-', '']: return None
#     formats = ['%Y-%m-%d', '%m/%d/%Y', '%d/%m/%Y', '%Y/%m/%d', '%b %Y', '%B %Y']
#     for fmt in formats:
#         try: return datetime.strptime(str(date_str), fmt)
#         except ValueError: continue
#     return None

# def calculate_account_age_months(date_opened_str) -> int:
#     d = parse_date(date_opened_str)
#     if not d: return 0
#     today = datetime.now()
#     return (today.year - d.year) * 12 + (today.month - d.month)

# def calculate_utilization(balance, limit) -> float:
#     try:
#         bal = float(clean_numeric(balance))
#         lim = float(clean_numeric(limit))
#         if lim > 0: return round((bal / lim) * 100, 2)
#     except: pass
#     return 0.0

# def flatten_accounts(account_history_json):
#     """Preserved original flattening logic for nested structures."""
#     accounts = []
#     if not account_history_json: return accounts
#     if isinstance(account_history_json, str):
#         try: account_history_json = json.loads(account_history_json)
#         except: return accounts
    
#     # Original structure: [[{TU}, {EXP}, {EQ}], ...]
#     if isinstance(account_history_json, list):
#         for group in account_history_json:
#             if isinstance(group, list):
#                 for record in group:
#                     if isinstance(record, dict) and record.get('id'):
#                          # Basic filter for empty records
#                         if record.get('furnisher_name') not in ['-', '']:
#                             accounts.append(record)
#             elif isinstance(group, dict) and group.get('id'):
#                 accounts.append(group)
#     return accounts

# # ==========================================
# # 1. SCORE SIMULATOR (NEW PYTHON ENGINE)
# # ==========================================

# class ScoreSimulator:
#     """
#     Pure Python heuristic engine to replace LLM guessing for scores.
#     Calculates metrics and projects score improvements mathematically.
#     """
#     @staticmethod
#     def calculate_metrics(accounts):
#         total_limit = 0.0
#         total_balance = 0.0
#         revolving_count = 0
#         missed_payments = 0
#         account_ages = []
        
#         for a in accounts:
#             try:
#                 bal = float(clean_numeric(a.get('balance')))
#                 lim = float(clean_numeric(a.get('limit')))
#                 type_str = str(a.get('type', '')).lower()
#                 status_str = str(a.get('status', '')).lower()
                
#                 # Utilization Logic
#                 if 'card' in type_str or 'revolving' in type_str:
#                     total_limit += lim
#                     total_balance += bal
#                     revolving_count += 1
                
#                 # Age Logic
#                 if a.get('account_age_months'):
#                     account_ages.append(a['account_age_months'])
                
#                 # Negative Logic
#                 if 'late' in status_str or 'collection' in status_str or 'charge' in status_str:
#                     missed_payments += 1
#             except:
#                 continue

#         util_rate = (total_balance / total_limit * 100) if total_limit > 0 else 0
#         avg_age_years = (sum(account_ages) / len(account_ages) / 12) if account_ages else 0
        
#         return {
#             "utilization": round(util_rate, 2),
#             "average_age_years": round(avg_age_years, 1),
#             "total_accounts": len(accounts),
#             "missed_payments": missed_payments,
#             "revolving_accounts": revolving_count
#         }

#     @staticmethod
#     def simulate_scenarios(metrics, violations_count):
#         """Returns heuristic score projections."""
#         # Baseline start (median low credit)
#         base_score = 640 
        
#         # Penalties
#         util_penalty = max(0, (metrics['utilization'] - 30) * 0.8) # Lose points over 30%
#         payment_penalty = metrics['missed_payments'] * 20 # Major hit per derogatory
        
#         # Bonuses
#         age_bonus = min(metrics['average_age_years'] * 4, 60) # Cap age bonus
        
#         # Estimates
#         current_est = max(300, min(850, base_score - util_penalty - payment_penalty + age_bonus))
        
#         # Potential: Assume 60% of violations are removed + utilization fix
#         potential_recovery = (violations_count * 0.6) * 15
#         potential_util_fix = util_penalty * 0.8 # Assume they pay down debt
        
#         potential_est = max(300, min(850, current_est + potential_recovery + potential_util_fix))
#         max_est = max(300, min(850, current_est + (violations_count * 20) + util_penalty))

#         return {
#             "current_score_est": int(current_est),
#             "potential_score_est": int(potential_est),
#             "max_score_est": int(max_est),
#             "factors": {
#                 "utilization_impact": int(util_penalty),
#                 "payment_impact": int(payment_penalty),
#                 "age_contribution": int(age_bonus)
#             }
#         }

# # ==========================================
# # 2. DATA INGESTION & ENRICHMENT
# # ==========================================

# def enrich_account_data(report):
#     """
#     Combines your original logic with new flags for the specialized agents.
#     """
#     if not isinstance(report, dict): return []
    
#     raw_accounts = flatten_accounts(report.get("account_history"))
#     enriched_accounts = []
    
#     # 1. Fetch DB Dispute Statuses (Preserved Optimization)
#     ids = [x.get('id') for x in raw_accounts if x.get('id')]
#     dispute_map = {}
#     if ids:
#         try:
#             with connection.cursor() as c:
#                 placeholders = ','.join(['%s'] * len(ids))
#                 # Using your exact query logic
#                 query = f"""SELECT id, bureau_dispute_status, creditor_dispute_status, 
#                            payment_history FROM account_histories WHERE id IN ({placeholders})"""
#                 c.execute(query, ids)
#                 for r in c.fetchall():
#                     dispute_map[r[0]] = {
#                         "bureau": r[1], 
#                         "creditor": r[2],
#                         "history": r[3]
#                     }
#         except Exception as e:
#             logger.error(f"DB Enrichment Error: {e}")

#     # 2. Process Accounts
#     for item in raw_accounts:
#         aid = item.get("id")
#         d_info = dispute_map.get(aid, {})
        
#         # Basic fields
#         status = str(item.get('account_status', 'Unknown'))
#         type_str = str(item.get('account_type', 'Unknown'))
#         furnisher = str(item.get('furnisher_name', 'Unknown')).upper()
        
#         # --- NEW: Categorization Flags for Router ---
#         is_medical = any(x in furnisher for x in ['MED', 'HEALTH', 'HOSPITAL', 'AMBULANCE', 'LAB'])
#         is_student = any(x in type_str.upper() for x in ['STUDENT', 'EDUCATION']) or 'DEPT OF ED' in furnisher
#         is_bankruptcy = 'BANKRUPTCY' in furnisher or 'BANKRUPTCY' in type_str.upper() or 'BANKRUPTCY' in status.upper()
#         is_repo = 'REPOSSESSION' in status.upper() or 'REPO' in furnisher
        
#         acc = {
#             "account_id": aid,
#             "furnisher": item.get('furnisher_name', 'Unknown'),
#             "account_number": item.get('account_number') or item.get('detail'),
#             "type": item.get('account_type', 'Unknown'),
#             "status": status,
#             "payment_status": item.get('payment_status', 'Unknown'),
#             "balance": clean_numeric(item.get('balance')),
#             "limit": clean_numeric(item.get('credit_limit') or item.get('high_credit')),
#             "date_opened": item.get('date_opened'),
#             "last_reported": item.get('date_reported') or item.get('date_last_active'),
#             "comments": item.get('comments'),
#             "payment_history": d_info.get('history', item.get('payment_history')),
            
#             # Derived Metadata
#             "is_medical": is_medical,
#             "is_student": is_student,
#             "is_bankruptcy": is_bankruptcy,
#             "is_repo": is_repo,
#             "bureau_dispute_status": d_info.get('bureau'),
#         }
        
#         # Calculate Helpers
#         acc['account_age_months'] = calculate_account_age_months(acc['date_opened'])
#         acc['utilization_ratio'] = calculate_utilization(acc['balance'], acc['limit'])
        
#         # Check Obsolescence (7/10 yr rule)
#         lr_date = parse_date(acc['last_reported'])
#         is_obsolete = False
#         if lr_date:
#             years = (datetime.now() - lr_date).days / 365
#             limit = 10 if is_bankruptcy else 7
#             if years > limit: is_obsolete = True
#         acc['is_obsolete'] = is_obsolete

#         enriched_accounts.append(acc)
        
#     return enriched_accounts

# def get_account_history(account_id):
#     """Preserved DB lookup for round counts."""
#     if not account_id: return 0
#     try:
#         with connection.cursor() as c:
#             c.execute("""
#                 SELECT MAX(l.letter_round) 
#                 FROM letters l 
#                 JOIN letterables lb ON l.id = lb.letter_id 
#                 WHERE lb.letterable_id = %s AND lb.letterable_type = 'App\\Models\\AccountHistory'
#             """, [account_id])
#             res = c.fetchone()
#             return res[0] if res and res[0] else 0
#     except: return 0

# # ==========================================
# # 3. ENHANCED AGENT PROMPTS
# # ==========================================

# AGENTS = {
#     # --- Original Agents (Enhanced) ---
#     "METRO2": """
#         ROLE: Metro-2 Compliance Auditor.
#         TASK: Check logical inconsistencies.
#         RULES:
#         1. If Payment Status is 'Paid'/'Current', Balance MUST be 0.
#         2. Date Last Active cannot be in the future.
#         3. Past Due amount cannot exceed Total Balance.
#         OUTPUT JSON: {{{{ "flags": ["violation_string"], "detected": true/false, "severity": "medium" }}}}
#     """,
#     "FCRA": """
#         ROLE: FCRA Legal Analyst.
#         TASK: Check Accuracy, Completeness, Obsolescence.
#         RULES:
#         1. OBSOLESCENCE: Negative items >7 years old must be removed.
#         2. MISSING DATA: Account Number and Date Opened are mandatory.
#         3. INACCURACY: Status must match Payment History.
#         OUTPUT JSON: {{{{ "flags": ["violation_string"], "detected": true/false, "severity": "high" }}}}
#     """,
#     "FDCPA": """
#         ROLE: FDCPA Collection Analyst.
#         TASK: Analyze Collections.
#         RULES:
#         1. DEBT PARKING: Collection appeared without prior original creditor history?
#         2. ZOMBIE DEBT: Reporting past Statute of Limitations?
#         3. ABUSIVE: Threatening language in comments?
#         OUTPUT JSON: {{{{ "flags": ["violation_string"], "detected": true/false, "severity": "high" }}}}
#     """,
#     "FACTA": """
#         ROLE: FACTA Security Auditor.
#         TASK: Check Privacy/Identity.
#         RULES:
#         1. MASKING: Account Number must be truncated.
#         2. ID THEFT: Flags on accounts opened during known fraud alerts.
#         OUTPUT JSON: {{{{ "flags": ["violation_string"], "detected": true/false, "severity": "critical" }}}}
#     """,
    
#     # --- NEW HOLISTIC AGENTS ---
#     "MEDICAL": """
#         ROLE: Medical Debt Specialist (No Surprises Act).
#         TASK: specific medical debt rules.
#         RULES:
#         1. PAID: Paid medical collections must be removed (NCAP).
#         2. SMALL DEBT: Collections <$500 must not be reported.
#         3. PRIVACY: Furnisher name revealing medical condition (e.g. "Cancer Center").
#         OUTPUT JSON: {{{{ "flags": ["violation_string"], "detected": true/false, "severity": "critical" }}}}
#     """,
#     "STUDENT": """
#         ROLE: Student Loan Auditor.
#         TASK: Check Federal/Private loan compliance.
#         RULES:
#         1. DEFERMENT: Lates reported during in-school deferment are violations.
#         2. DATES: Date Last Payment must align with graduation/withdrawal.
#         OUTPUT JSON: {{{{ "flags": ["violation_string"], "detected": true/false, "severity": "medium" }}}}
#     """,
#     "BANKRUPTCY": """
#         ROLE: Bankruptcy Specialist.
#         TASK: Verify Public Record & Included Accounts.
#         RULES:
#         1. TIMING: Ch7 deleted after 10yrs, Ch13 after 7yrs.
#         2. INCLUDED ACCOUNTS: Must show $0 balance and 'Included in BK' status.
#         3. DISCHARGE: Cannot report as 'Late' or 'Collection' after discharge date.
#         OUTPUT JSON: {{{{ "flags": ["violation_string"], "detected": true/false, "severity": "critical" }}}}
#     """
# }

# STRATEGIST_PROMPT = """
#     ROLE: Senior Credit Strategist.
    
#     INPUT:
#     - Account: {furnisher} ({type})
#     - Age: {age_months} months
#     - Balance: {balance}
#     - Violations: {violations}
#     - User Goal: {user_goal}
    
#     TASK: Determine optimal action.
    
#     RETENTION LOGIC (CRITICAL):
#     1. POSITIVE RETENTION: If account >24 months old, Status=Paid/Closed, and NO Lates -> ACTION: "KEEP_POSITIVE".
#        (Reason: Preserves Average Age of Accounts).
#     2. MEDICAL: If <$500 or Paid -> ACTION: "DISPUTE_NCAP".
#     3. OBSOLETE: If >7 years -> ACTION: "DISPUTE_OBSOLETE".
#     4. GOAL ALIGNMENT: 
#        - Goal=Mortgage -> Prioritize removing 'Dispute' remarks from clean accounts (Lenders hate active disputes).
#        - Goal=Auto -> Prioritize recent lates/repos.

#     OUTPUT JSON:
#     {{
#         "action": "DISPUTE | MONITOR | KEEP_POSITIVE | PAY_DOWN | ESCALATE",
#         "method": "Factual | Metro2 | 609 | Goodwill | None",
#         "priority": "Critical | High | Medium | Low",
#         "reasoning": "Brief explanation...",
#         "retention_decision": "Explain why keeping or deleting",
#         "estimated_points": <number>
#     }}
# """

# EXECUTIVE_PROMPT = """
#     ROLE: Executive Credit Consultant.
#     INPUT: {summary_text}
#     CONTEXT: Goal: {user_goal}, Score Est: {score}
    
#     TASK: Summarize health and top 3 steps.
    
#     OUTPUT JSON:
#     {{
#         "health_score": <0-100>,
#         "credit_grade": "A/B/C/D/F",
#         "executive_summary": "Text...",
#         "priority_actions": [{{"action": "...", "impact": "High"}}],
#         "recommendations": ["..."]
#     }}
# """

# # ==========================================
# # 4. AGENT EXECUTION
# # ==========================================

# def run_agent_safely(agent_name, data_context):
#     """Wrapper to run agent and handle JSON errors safely."""
#     try:
#         llm = get_llm()
#         # Get base prompt text
#         prompt_text = AGENTS[agent_name]
        
#         # Manually substitute variables if they exist in the prompt (like {is_new})
#         # But preserve JSON examples by not using .format() which would break them
#         if '{is_new}' in prompt_text:
#             prompt_text = prompt_text.replace('{is_new}', str(data_context.get('is_new', False)))
#         if '{status}' in prompt_text:
#             prompt_text = prompt_text.replace('{status}', str(data_context.get('status', '')))
#         if '{furnisher}' in prompt_text:
#             prompt_text = prompt_text.replace('{furnisher}', str(data_context.get('furnisher', '')))
        
#         # Force strict JSON instruction
#         sys_msg = prompt_text + "\nIMPORTANT: Return ONLY valid JSON. No markdown."
        
#         # Escape JSON in the human message to prevent template variable issues
#         account_json_str = json.dumps(data_context, default=str).replace("{", "{{").replace("}", "}}")
        
#         prompt = ChatPromptTemplate.from_messages([
#             ("system", sys_msg),
#             ("human", f"Account Data: {account_json_str}")
#         ])
#         chain = prompt | llm | JsonOutputParser()
#         return chain.invoke({})
#     except Exception as e:
#         logger.warning(f"Agent {agent_name} warning: {e}")
#         return {"flags": [], "detected": False, "severity": "low"}

# def run_strategist(account, violations, user_goal):
#     """Runs the strategist with goal and retention logic."""
#     try:
#         llm = get_llm()
#         ctx = {
#             "furnisher": account['furnisher'],
#             "type": account['type'],
#             "age_months": account.get('account_age_months', 0),
#             "balance": account['balance'],
#             "violations": json.dumps(violations),
#             "user_goal": user_goal
#         }
#         prompt = ChatPromptTemplate.from_template(STRATEGIST_PROMPT)
#         chain = prompt | llm | JsonOutputParser()
#         return chain.invoke(ctx)
#     except Exception as e:
#         logger.error(f"Strategist failed: {e}")
#         return {
#             "action": "MONITOR", 
#             "priority": "Low", 
#             "reasoning": "Manual Review (AI Error)",
#             "estimated_points": 0
#         }

# def run_executive(summary_text, user_goal, score):
#     try:
#         llm = get_llm()
#         ctx = {"summary_text": summary_text[:3000], "user_goal": user_goal, "score": score}
#         prompt = ChatPromptTemplate.from_template(EXECUTIVE_PROMPT)
#         chain = prompt | llm | JsonOutputParser()
#         return chain.invoke(ctx)
#     except:
#         return {"executive_summary": "Analysis generated.", "health_score": 50}

# # ==========================================
# # 5. PIPELINE ORCHESTRATOR
# # ==========================================

# def process_single_account(acct, round_num, user_goal):
#     """Worker function for ThreadPool."""
#     violations = []
    
#     # 1. Router Logic (Holistic V3)
#     agents_to_run = ["METRO2", "FCRA"] # Base
#     if acct['is_medical']: agents_to_run.append("MEDICAL")
#     if acct['is_student']: agents_to_run.append("STUDENT")
#     if acct['is_bankruptcy']: agents_to_run.append("BANKRUPTCY")
#     if 'collection' in str(acct['status']).lower(): agents_to_run.append("FDCPA")
#     if 'revolving' in str(acct['type']).lower(): agents_to_run.append("FACTA") # Simplified routing

#     # 2. Run Compliance Agents
#     severity_map = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    
#     for agent in agents_to_run:
#         # Context building
#         ctx = {
#             "is_new": False, # Could be passed from diff
#             "status": acct['status'],
#             "furnisher": acct['furnisher']
#         }
#         res = run_agent_safely(agent, ctx)
#         if res.get('detected'):
#             sev = res.get('severity', 'low').lower()
#             if sev in severity_map: severity_map[sev] += 1
#             for f in res.get('flags', []):
#                 violations.append({
#                     "source": agent, 
#                     "violation": f, 
#                     "severity": sev
#                 })

#     # 3. Run Strategist
#     strategy = run_strategist(acct, violations, user_goal)
    
#     return {
#         "unique_key": f"{acct['furnisher']}:{acct['account_number']}",
#         "account_id": acct['account_id'],
#         "furnisher": acct['furnisher'],
#         "violations": violations,
#         "round": round_num,
#         # Strategy fields
#         "action": strategy.get("action"),
#         "method": strategy.get("method"),
#         "reasoning": strategy.get("reasoning"),
#         "retention_decision": strategy.get("retention_decision"),
#         "priority": strategy.get("priority"),
#         "estimated_points": strategy.get("estimated_points", 0),
#         "details": acct # Keep raw details for frontend
#     }

# def run_deep_analysis_pipeline(user_id, user_type, user_goals=None):
#     """
#     Main Orchestrator.
#     Now accepts user_goals for targeted strategy.
#     """
#     logger.info(f"Starting V3 Holistic Analysis for User {user_id}")
    
#     # 1. Fetch Report
#     try:
#         with connection.cursor() as c:
#             c.execute("""
#                 SELECT * FROM identity_i_q_s 
#                 WHERE user_id = %s 
#                 ORDER BY created_at DESC LIMIT 1
#             """, [user_id])
#             row = c.fetchone()
#             if not row: return {"error": "No report found"}
#             cols = [col[0] for col in c.description]
#             report = dict(zip(cols, row))
#     except Exception as e:
#         return {"error": str(e)}

#     # 2. Enrich Data
#     accounts = enrich_account_data(report)
    
#     # 3. Score Simulation (Run BEFORE agents to give context)
#     score_metrics = ScoreSimulator.calculate_metrics(accounts)
#     # We estimate violations count loosely here, updated later
#     score_sim = ScoreSimulator.simulate_scenarios(score_metrics, violations_count=5) 

#     # 4. Parallel Agent Execution
#     analyzed_results = {}
#     metrics = {"total_violations": 0, "dispute_ready": 0, "potential_points": 0}
    
#     # Default goal
#     goal_str = "General Credit Health"
#     if user_goals and user_goals.get('target'):
#         goal_str = f"{user_goals['target']} (Timeline: {user_goals.get('timeline', 'Flexible')})"

#     with ThreadPoolExecutor(max_workers=5) as executor:
#         future_map = {}
#         for acct in accounts:
#             round_num = get_account_history(acct['account_id'])
#             future = executor.submit(process_single_account, acct, round_num, goal_str)
#             future_map[future] = acct['account_id']
            
#         for future in as_completed(future_map):
#             try:
#                 res = future.result()
#                 analyzed_results[res['unique_key']] = res
                
#                 # Metrics update
#                 v_count = len(res['violations'])
#                 metrics['total_violations'] += v_count
#                 if res['action'] not in ['MONITOR', 'KEEP_POSITIVE']:
#                     metrics['dispute_ready'] += 1
#                 metrics['potential_points'] += res.get('estimated_points', 0)
#             except Exception as e:
#                 logger.error(f"Account process error: {e}")

#     # 5. Re-Run Score Sim with actual violation count
#     final_score_sim = ScoreSimulator.simulate_scenarios(score_metrics, metrics['total_violations'])

#     # 6. Executive Summary
#     # Summary of actions for the executive context
#     action_summary = ", ".join([f"{v['furnisher']}: {v['action']}" for k,v in analyzed_results.items()][:20])
#     exec_insight = run_executive(action_summary, goal_str, final_score_sim['current_score_est'])

#     # 7. Construct Final Payload
#     # Keeping structure compatible with your Views
#     final_snapshot = {
#         "analysis_metadata": {
#             "user_id": user_id,
#             "date": datetime.now().isoformat(),
#             "version": "3.0_Holistic"
#         },
#         "score_analysis": {
#             "current_metrics": score_metrics,
#             "predictions": final_score_sim
#         },
#         "executive_summary": exec_insight,
#         "metrics": metrics,
#         "accounts_analysis": analyzed_results, # Used by views
#         "accounts": analyzed_results, # Legacy support
#         "action_plan": {
#             "immediate": [k for k,v in analyzed_results.items() if str(v.get('priority')).lower() == 'critical'],
#             "secondary": [k for k,v in analyzed_results.items() if str(v.get('priority')).lower() == 'high'],
#         }
#     }

#     # 8. Save to DB
#     try:
#         CreditProfileSnapshot.objects.create(
#             user_id=user_id,
#             analysis_data=make_json_safe(final_snapshot),
#             total_negative_items=metrics['dispute_ready'],
#             health_score=final_score_sim['current_score_est']
#         )
#     except Exception as e:
#         logger.error(f"Save snapshot failed: {e}")

#     return make_json_safe(final_snapshot)

# # Legacy aliases for view compatibility
# def get_inquiries_data(report):
#     """Simple extractor for view compatibility."""
#     # (Implementation similar to original, simplified for brevity as logic didn't change)
#     if not isinstance(report, dict): return []
#     blob = report.get("inquiries")
#     if isinstance(blob, str): 
#         try: blob = json.loads(blob)
#         except: return []
#     if isinstance(blob, list): return blob
#     if isinstance(blob, dict): return blob.get('inquiries', [])
#     return []


# import os
# import json
# import logging
# import re
# from decimal import Decimal, InvalidOperation
# from datetime import datetime, date, timedelta
# from django.db import connection, ProgrammingError
# from concurrent.futures import ThreadPoolExecutor, as_completed
# from typing import Dict, List, Tuple, Optional

# # --- Imports for Groq & AI ---
# from langchain_groq import ChatGroq
# from langchain_core.prompts import ChatPromptTemplate
# from langchain_core.output_parsers import JsonOutputParser
# from itertools import cycle
# from threading import Lock

# # --- Import Models ---
# from .models import CreditProfileSnapshot

# # Configure logging
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)

# # ==========================================
# # 0. CONFIGURATION & HELPERS
# # ==========================================

# def make_json_safe(value):
#     """
#     Recursively convert data to JSON-serializable formats.
#     Handles datetime/date and Decimal objects produced by DB queries.
#     """
#     if isinstance(value, (datetime, date)):
#         return value.isoformat()
#     if isinstance(value, Decimal):
#         try:
#             return float(value)
#         except (TypeError, InvalidOperation):
#             return str(value)
#     if isinstance(value, dict):
#         return {k: make_json_safe(v) for k, v in value.items()}
#     if isinstance(value, list):
#         return [make_json_safe(v) for v in value]
#     return value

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
#         if self._initialized: return
#         with self._lock:
#             if self._initialized: return
#             self.keys = self._load_keys()
#             if not self.keys:
#                 self.keys = [os.getenv("GROQ_API_KEY") or "dummy_key"]
#             logger.info(f"Loaded {len(self.keys)} Groq API keys.")
#             self.key_cycler = cycle(self.keys)
#             self._initialized = True

#     def _load_keys(self) -> list[str]:
#         keys = []
#         i = 1
#         while True:
#             key = os.getenv(f"GROQ_API_KEY_{i}")
#             if key: keys.append(key); i += 1
#             else: break
#         return list(dict.fromkeys(keys))

#     def get_key(self) -> str:
#         with self._lock: return next(self.key_cycler)

# key_manager = GroqKeyManager()

# def get_llm():
#     """Returns a ChatGroq instance with a rotated key."""
#     return ChatGroq(
#         model_name="openai/gpt-oss-120b",
#         api_key=key_manager.get_key(),
#         temperature=0.1
#     )

# def flatten_accounts(account_history_json):
#     """
#     Flattens the nested account_history structure from your DB.
#     Your structure is: [[[bureaus]], [[bureaus]], ...]
#     Each inner array contains 3 objects (TransUnion, Experian, Equifax)
#     """
#     accounts = []
    
#     if not account_history_json:
#         return accounts
    
#     # Handle if it's a string
#     if isinstance(account_history_json, str):
#         try:
#             account_history_json = json.loads(account_history_json)
#         except:
#             return accounts
    
#     # Your structure: [[{TU}, {EXP}, {EQ}], [{TU}, {EXP}, {EQ}], ...]
#     if isinstance(account_history_json, list):
#         for account_group in account_history_json:
#             if isinstance(account_group, list):
#                 for bureau_record in account_group:
#                     if isinstance(bureau_record, dict):
#                         # Skip empty placeholder records
#                         if bureau_record.get('furnisher_name') == '-' or \
#                            bureau_record.get('furnisher_name') == '' or \
#                            not bureau_record.get('id'):
#                             continue
                        
#                         accounts.append(bureau_record)
    
#     return accounts

# def clean_numeric(s):
#     """Convert various string representations to numeric string."""
#     if not s or s in ['--', '-', '']:
#         return "0"
#     return str(s).replace('$', '').replace(',', '').strip()

# def parse_date(date_str) -> Optional[datetime]:
#     """Parse various date formats into datetime object."""
#     if not date_str or date_str in ['--', '-', '']:
#         return None
    
#     date_formats = [
#         '%Y-%m-%d', '%m/%d/%Y', '%d/%m/%Y', '%Y/%m/%d',
#         '%m-%d-%Y', '%d-%m-%Y', '%b %Y', '%B %Y'
#     ]
    
#     for fmt in date_formats:
#         try:
#             return datetime.strptime(str(date_str), fmt)
#         except ValueError:
#             continue
    
#     return None

# def calculate_account_age_months(date_opened_str) -> int:
#     """Calculate account age in months from date opened."""
#     date_opened = parse_date(date_opened_str)
#     if not date_opened:
#         return 0
    
#     today = datetime.now()
#     return (today.year - date_opened.year) * 12 + (today.month - date_opened.month)

# def calculate_late_payment_count(payment_history) -> int:
#     """Calculate late payment count from payment_history object."""
#     if not payment_history:
#         return 0
    
#     # Handle if payment_history is a string
#     if isinstance(payment_history, str):
#         try:
#             payment_history = json.loads(payment_history)
#         except:
#             # If it's just a status string
#             return payment_history.count('1') + payment_history.count('2') + \
#                    payment_history.count('3') + payment_history.count('4') + \
#                    payment_history.count('5') + payment_history.count('6')
    
#     if isinstance(payment_history, dict):
#         status_string = payment_history.get('status', '')
#         # Count late payments: 1=30days, 2=60days, 3=90days, etc.
#         late_count = 0
#         for char in str(status_string):
#             if char.isdigit() and char != '0':
#                 late_count += 1
#         return late_count
    
#     return 0

# def is_account_obsolete(last_reported_str, account_status, payment_status) -> bool:
#     """
#     Check if account is obsolete per FCRA 7-year rule.
#     10 years for bankruptcy, 7 years for most negative items.
#     """
#     last_reported = parse_date(last_reported_str)
#     if not last_reported:
#         return False
    
#     today = datetime.now()
#     years_old = (today - last_reported).days / 365.25
    
#     # Bankruptcy gets 10 years
#     status_combined = f"{account_status} {payment_status}".lower()
#     if 'bankruptcy' in status_combined:
#         return years_old > 10
    
#     # Most negative items get 7 years
#     negative_keywords = ['charge off', 'collection', 'repossession', 'foreclosure', 
#                          'derogatory', 'charge-off', 'chargeoff']
#     if any(neg in status_combined for neg in negative_keywords):
#         return years_old > 7
    
#     return False

# def calculate_utilization(balance, limit) -> float:
#     """Calculate credit utilization ratio."""
#     try:
#         bal = float(clean_numeric(balance))
#         lim = float(clean_numeric(limit))
#         if lim > 0:
#             return round((bal / lim) * 100, 2)
#     except (ValueError, ZeroDivisionError):
#         pass
#     return 0.0

# # ==========================================
# # 1. DATA INGESTION & COMPARISON
# # ==========================================

# def enrich_account_data(report):
#     """Parses raw JSON report into clean, flat account objects with enhanced metadata."""
#     # Ensure report is a dict
#     if not isinstance(report, dict):
#         logger.warning(f"enrich_account_data received non-dict report: {type(report)}")
#         return []
    
#     account_history = report.get("account_history")
#     accounts = flatten_accounts(account_history)
    
#     enriched_accounts = []
    
#     for item in accounts:
#         if not isinstance(item, dict):
#             continue
        
#         aid = item.get("id")
        
#         # Enhanced account object with additional metadata
#         account = {
#             "account_id": aid,
#             "furnisher": item.get('furnisher_name', 'Unknown'),
#             "account_number": item.get('account_number') or item.get('portfolio_type'),
#             "type": item.get('account_type', 'Unknown'),
#             "status": item.get('account_status', 'Unknown'),
#             "payment_status": item.get('payment_status', 'Unknown'),
#             "late_status": item.get('worst_payment_status', 'Unknown'),
#             "balance": clean_numeric(item.get('current_balance')),
#             "original_balance": clean_numeric(item.get('amount_past_due') or item.get('current_balance')),
#             "limit": clean_numeric(item.get('credit_limit') or item.get('high_credit')),
#             "date_opened": item.get('date_opened'),
#             "date_last_payment": item.get('date_of_last_payment'),
#             "last_reported": item.get('last_reported'),
#             "comments": item.get('special_comment'),
#             "payment_history": item.get('payment_history'),
#             "monthly_payment": clean_numeric(item.get('scheduled_monthly_payment')),
#             "responsibility": item.get('account_ownership', 'Individual'),
#             "past_due": clean_numeric(item.get('amount_past_due')),
#             "credit_bureau": item.get('credit_bureau', 'Unknown'),
#             "number_of_months": item.get('terms_duration'),
#         }
        
#         # Calculate derived fields
#         account['account_age_months'] = calculate_account_age_months(account['date_opened'])
#         account['late_payment_count'] = calculate_late_payment_count(account['payment_history'])
#         account['is_obsolete'] = is_account_obsolete(
#             account['last_reported'], 
#             account['status'], 
#             account['payment_status']
#         )
#         account['utilization_ratio'] = calculate_utilization(account['balance'], account['limit'])
        
#         enriched_accounts.append(account)
    
#     return enriched_accounts

# def get_account_history(account_id):
#     """Fetches the 'Round' history from the database."""
#     if not account_id: return 0
#     try:
#         with connection.cursor() as c:
#             c.execute("""
#                 SELECT MAX(l.letter_round) 
#                 FROM letters l 
#                 JOIN letterables lb ON l.id = lb.letter_id 
#                 WHERE lb.letterable_id = %s AND lb.letterable_type = 'App\\Models\\AccountHistory'
#             """, [account_id])
#             res = c.fetchone()
#             return res[0] if res and res[0] else 0
#     except: return 0

# def get_inquiries_data(report) -> List[Dict]:
#     """Extract and parse inquiry data from report."""
#     inquiries = []
    
#     # Ensure report is a dict
#     if not isinstance(report, dict):
#         logger.warning(f"get_inquiries_data received non-dict report: {type(report)}")
#         return inquiries
    
#     inquiry_blob = report.get("inquiry")
    
#     if not inquiry_blob:
#         return inquiries
    
#     if isinstance(inquiry_blob, str):
#         try:
#             inquiry_blob = json.loads(inquiry_blob)
#         except:
#             return inquiries
    
#     # Handle different inquiry structures
#     if isinstance(inquiry_blob, list):
#         for inq in inquiry_blob:
#             if isinstance(inq, dict) and inq.get('id'):
#                 inquiries.append({
#                     "inquiry_id": inq.get('id'),
#                     "name": inq.get('name', 'Unknown'),
#                     "date": inq.get('date'),
#                     "type": inq.get('type', 'Hard'),
#                     "bureau": inq.get('bureau'),
#                 })
#     elif isinstance(inquiry_blob, dict):
#         # If it's a dict with arrays per bureau
#         for bureau, inq_list in inquiry_blob.items():
#             if isinstance(inq_list, list):
#                 for inq in inq_list:
#                     if isinstance(inq, dict):
#                         inquiries.append({
#                             "inquiry_id": inq.get('id'),
#                             "name": inq.get('name', 'Unknown'),
#                             "date": inq.get('date'),
#                             "type": inq.get('type', 'Hard'),
#                             "bureau": bureau,
#                         })
    
#     return inquiries

# def get_personal_info(report) -> Dict:
#     """Extract personal information from report."""
#     # Ensure report is a dict
#     if not isinstance(report, dict):
#         logger.warning(f"get_personal_info received non-dict report: {type(report)}")
#         return {
#             "name": None,
#             "ssn": None,
#             "dob": None,
#             "addresses": [],
#             "employers": [],
#             "phone_numbers": [],
#         }
    
#     personal = report.get("personal_information", {})
    
#     # Handle if personal is a list (shouldn't happen, but defensive)
#     if isinstance(personal, list):
#         if len(personal) > 0 and isinstance(personal[0], dict):
#             personal = personal[0]  # Take first item if it's a dict
#         else:
#             personal = {}
    
#     if isinstance(personal, str):
#         try:
#             personal = json.loads(personal)
#         except:
#             personal = {}
    
#     # Ensure personal is a dict before calling .get()
#     if not isinstance(personal, dict):
#         personal = {}
    
#     return {
#         "name": personal.get('name'),
#         "ssn": personal.get('ssn'),
#         "dob": personal.get('date_of_birth'),
#         "addresses": personal.get('addresses', []),
#         "employers": personal.get('employers', []),
#         "phone_numbers": personal.get('phone_numbers', []),
#     }

# # ==========================================
# # 2. ENHANCED SPECIALIZED AGENT PROMPTS
# # ==========================================

# AGENTS = {
#     "METRO2": """
#         ROLE: Metro-2 Compliance Auditor.
#         TASK: Check for logical data inconsistencies per Metro 2 format specifications.
        
#         RULES:
#         1. If 'Payment Status' is 'Paid', 'Closed', or 'Current', Balance MUST be 0 or very close to 0
#         2. Date Last Payment cannot be after Last Reported date
#         3. Check for duplicate account numbers from same furnisher
#         4. Verify payment history status codes are valid (C, 1-9, X, etc.)
#         5. Past due amount should be 0 if status is Current
        
#         CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
#         OUTPUT JSON: {{"flags": ["list of specific violation strings"], "detected": true/false, "severity": "high/medium/low"}}
#     """,
    
#     "FCRA": """
#         ROLE: FCRA Legal Analyst (Fair Credit Reporting Act).
#         TASK: Check for Accuracy, Completeness, and Obsolescence violations.
        
#         RULES:
#         1. OBSOLESCENCE: Negative items >7 years old must be removed (10 years for bankruptcy)
#         2. ACCURACY: Date Opened must be present and valid
#         3. COMPLETENESS: Account Number must be present (can be masked)
#         4. ACCURACY: Account status must match payment history
#         5. Check if last_reported date is recent (within 90 days is current reporting)
#         6. Verify payment_status aligns with late_status
        
#         CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
#         OUTPUT JSON: {{"flags": ["list of violations"], "detected": true/false, "severity": "high/medium/low"}}
#     """,
    
#     "FDCPA": """
#         ROLE: FDCPA Violation Detector (Fair Debt Collection Practices Act).
#         TASK: Analyze Collection/Debt Buyer accounts for violations.
        
#         CONTEXT: This account is marked as NEW on the report: {{is_new}}
        
#         RULES:
#         1. DEBT PARKING: If 'is_new' is True and Status contains 'Collection', flag as potential debt parking
#         2. RE-AGING: Check if account continues reporting beyond statute of limitations
#         3. ABUSIVE LANGUAGE: Check for threatening language in Comments
#         4. ZOMBIE DEBT: Flag collections where Last Reported is >7 years from Date Opened
#         5. Check if payment_status is 'Repossession' but account_type doesn't match
        
#         CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
#         OUTPUT JSON: {{"flags": ["list of violations"], "detected": true/false, "severity": "high/medium/low"}}
#     """,
    
#     "TILA": """
#         ROLE: TILA/FCBA Auditor (Truth in Lending Act / Fair Credit Billing Act).
#         TASK: Analyze Revolving Credit Accounts for billing and disclosure violations.
        
#         RULES:
#         1. CREDIT LIMIT: If Type is 'Credit Card'/'Revolving', Credit Limit MUST be present and > 0
#         2. BILLING ERRORS: Check for unusual balance vs credit limit ratios
#         3. UTILIZATION: Flag if revolving account shows >100% utilization (balance > limit)
#         4. Check if closed revolving accounts still show balance
        
#         CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
#         OUTPUT JSON: {{"flags": ["list of violations"], "detected": true/false, "severity": "high/medium/low"}}
#     """,
    
#     "FACTA": """
#         ROLE: FACTA Security Auditor (Fair and Accurate Credit Transactions Act).
#         TASK: Check Account Number Masking and Identity Theft Indicators.
        
#         RULES:
#         1. ACCOUNT MASKING: Account number should be properly masked (show only last 4-5 digits)
#         2. IDENTITY THEFT: Look for accounts opened on dates inconsistent with consumer's history
#         3. SUSPICIOUS ACTIVITY: Check for sudden changes in account status
#         4. Verify account_number doesn't expose full number
        
#         CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
#         OUTPUT JSON: {{"flags": ["list of violations"], "detected": true/false, "severity": "high/medium/low"}}
#     """,
    
#     "ECOA": """
#         ROLE: ECOA & State Law Auditor (Equal Credit Opportunity Act).
#         TASK: Check for discrimination and unauthorized reporting.
        
#         RULES:
#         1. AUTHORIZED USER: If responsibility shows 'Authorized User', check if negatives are incorrectly reporting
#         2. Check if bureau_code indicates joint account but negative items reported to individual
#         3. SPOUSAL LIABILITY: Verify individual liability on joint accounts
#         4. Check comments for any discriminatory language
        
#         CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
#         OUTPUT JSON: {{"flags": ["list of violations"], "detected": true/false, "severity": "high/medium/low"}}
#     """,
    
#     "FURNISHER_SPECIFIC": """
#         ROLE: Furnisher-Specific Pattern Analyzer.
#         TASK: Identify furnisher-specific issues and patterns.
        
#         RULES:
#         1. Check if furnisher_name indicates known problematic creditor
#         2. FLAG if furnisher name is generic like "MB FIN SVCS" (potential debt buyer)
#         3. Check for inconsistent reporting across bureaus (same account, different data)
#         4. Flag if multiple late payments with same furnisher
#         5. Identify collection agencies vs original creditors
        
#         CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
#         OUTPUT JSON: {{"flags": ["list of issues"], "detected": true/false, "severity": "high/medium/low"}}
#     """,
# }

# STRATEGIST_PROMPT = """
# You are an Expert Credit Strategist analyzing violation data to recommend optimal dispute strategies.

# ACCOUNT DATA:
# {account_json}

# VIOLATIONS FOUND:
# {violations}

# CURRENT DISPUTE ROUND: {round}

# CONTEXT:
# - Account Age: {account_age_months} months
# - Utilization: {utilization}%
# - Late Payments: {late_count}
# - Account Status: {status}
# - Payment Status: {payment_status}
# - Is Obsolete: {is_obsolete}

# STRATEGIC CONSIDERATIONS:
# 1. DON'T DELETE OLD POSITIVE ACCOUNTS: If account is 24+ months old, has good payment history (mostly C's), and low/no balance, it's VALUABLE for credit history length. Recommend MONITOR instead of deletion.

# 2. YOUNG NEGATIVE ACCOUNTS: Accounts <12 months old with violations should be aggressively disputed as they have maximum score impact.

# 3. OBSOLETE ITEMS: Items >7 years old (10 for bankruptcy) MUST be challenged for immediate removal. This is HIGH priority.

# 4. REPOSSESSIONS/CHARGE-OFFS: These are CRITICAL priority - huge score impact. Dispute or negotiate pay-for-delete.

# 5. COLLECTION STRATEGY: Collections should almost always be disputed. If recent (<2 years), high priority.

# 6. DISPUTE FATIGUE: If Round >= 3, consider escalating to CFPB complaint or attorney review.

# 7. UTILIZATION: High utilization (>70%) on open revolving accounts hurts score. If otherwise positive, recommend OPTIMIZE_PAYMENT over dispute.

# 8. CLOSED POSITIVE ACCOUNTS: Keep these! They help average account age. Only dispute if there are violations.

# SCORE IMPACT ESTIMATION:
# - High Impact (50-100 points): Repossessions, charge-offs, collections, late payments <12 months
# - Medium Impact (20-50 points): Older late payments (1-3 years), high utilization
# - Low Impact (5-20 points): Minor reporting errors, old accounts with good history

# ACTIONS AVAILABLE:
# - DISPUTE: Challenge through credit bureau (method: FCRA, FDCPA, etc.)
# - DEMAND_VALIDATION: Request debt validation from collector
# - GOODWILL: Request goodwill deletion for one-time issue
# - PAY_FOR_DELETE: Negotiate deletion in exchange for payment
# - CFPB_COMPLAINT: Escalate to Consumer Financial Protection Bureau
# - ATTORNEY_REVIEW: Refer to attorney for legal violations
# - MONITOR: Watch account but don't dispute (for valuable positive accounts)
# - OPTIMIZE_PAYMENT: Pay down balance to improve utilization

# OUTPUT JSON STRUCTURE:
# {{
#     "action": "<PRIMARY_ACTION>",
#     "method": "<dispute_method_if_applicable>",
#     "score_impact": "<high/medium/low>",
#     "estimated_points": <number>,
#     "reasoning": "<detailed strategic rationale>",
#     "priority": "<critical/high/medium/low>",
#     "disputability_strength": "<strong/moderate/weak>",
#     "keep_account": <true/false>,
#     "alternative_actions": ["<list of backup strategies>"],
#     "timeline": "<expected resolution time>",
#     "risks": ["<potential risks of this strategy>"]
# }}

# CRITICAL: Return ONLY valid JSON. No markdown, no explanations outside JSON.
# """

# EXECUTIVE_PROMPT = """
# You are the Executive Credit Analyst providing a comprehensive strategic overview.

# ANALYSIS SUMMARY:
# Total Accounts Analyzed: {count}
# Account Actions: {summary_text}

# PROVIDE:
# 1. Overall Credit Health Assessment (0-100 score)
# 2. Top 3-5 Priority Actions
# 3. Estimated Total Score Improvement (points)
# 4. Timeline for Optimal Results
# 5. Risk Assessment
# 6. Next Steps Roadmap

# OUTPUT JSON:
# {{
#     "health_score": <0-100>,
#     "credit_grade": "<A+, A, B+, B, C+, C, D, F>",
#     "executive_summary": "<2-3 sentence overview>",
#     "priority_actions": [
#         {{"action": "<action>", "accounts": <count>, "estimated_impact": "<points>"}}
#     ],
#     "total_potential_improvement": <points>,
#     "timeline": "<estimated time to achieve goals>",
#     "risk_level": "<low/medium/high>",
#     "recommendations": ["<strategic recommendations>"],
#     "goal_alignment": {{
#         "auto_loan_ready": <true/false>,
#         "mortgage_ready": <true/false>,
#         "credit_card_approval": <true/false>
#     }},
#     "next_steps": ["<ordered list of next steps>"]
# }}

# CRITICAL: Return ONLY valid JSON.
# """

# # ==========================================
# # 3. AGENT EXECUTION
# # ==========================================

# def run_specialized_agent(agent_name, account_data, context=None):
#     """Runs a single specialized compliance agent on account data."""
#     try:
#         if agent_name not in AGENTS:
#             logger.warning(f"Unknown agent: {agent_name}")
#             return {"flags": [], "detected": False, "severity": "low"}

#         llm = get_llm()
#         base_prompt = AGENTS[agent_name]
        
#         # Inject context if provided
#         if context:
#             for key, value in context.items():
#                 placeholder = f"{{{{{key}}}}}"
#                 base_prompt = base_prompt.replace(placeholder, str(value))
        
#         # Escape curly braces for format string
#         enhanced_prompt = base_prompt.replace("{", "{{").replace("}", "}}")
#         account_json_str = json.dumps(account_data).replace("{", "{{").replace("}", "}}")
        
#         prompt = ChatPromptTemplate.from_messages([
#             ("system", enhanced_prompt),
#             ("human", f"Account Data: {account_json_str}")
#         ])
        
#         chain_raw = prompt | llm
#         raw_response = chain_raw.invoke({})
        
#         if hasattr(raw_response, 'content'):
#             response_text = raw_response.content
#         else:
#             response_text = str(raw_response)
        
#         # Clean up markdown code blocks
#         response_text = response_text.strip()
#         if response_text.startswith("```json"):
#             response_text = response_text[7:]
#         if response_text.startswith("```"):
#             response_text = response_text[3:]
#         if response_text.endswith("```"):
#             response_text = response_text[:-3]
#         response_text = response_text.strip()
        
#         try:
#             result = json.loads(response_text)
#         except json.JSONDecodeError:
#             logger.warning(f"Agent {agent_name} JSON parse failed. Raw: {response_text[:200]}")
#             json_match = re.search(r'\{[^{}]*"flags"[^{}]*\}', response_text, re.DOTALL)
#             if json_match:
#                 try:
#                     result = json.loads(json_match.group())
#                 except:
#                     result = {"flags": [], "detected": False, "severity": "low"}
#             else:
#                 result = {"flags": [], "detected": False, "severity": "low"}
        
#         if not isinstance(result, dict):
#             logger.warning(f"Agent {agent_name} returned non-dict: {result}")
#             return {"flags": [], "detected": False, "severity": "low"}
        
#         if "flags" not in result:
#             result["flags"] = []
#         if "detected" not in result:
#             result["detected"] = len(result.get("flags", [])) > 0
#         if "severity" not in result:
#             result["severity"] = "low"
            
#         return result

#     except Exception as e:
#         logger.warning(f"Agent {agent_name} crashed. Error: {e}")
#         return {"flags": [], "detected": False, "severity": "low"}

# def run_strategist_agent(account_data, violations, current_round):
#     """Runs the Strategist agent with enhanced context."""
#     try:
#         llm = get_llm()
        
#         # Build enhanced context
#         context_data = {
#             "account_json": json.dumps(account_data),
#             "violations": json.dumps(violations),
#             "round": current_round,
#             "account_age_months": account_data.get('account_age_months', 0),
#             "utilization": account_data.get('utilization_ratio', 0),
#             "late_count": account_data.get('late_payment_count', 0),
#             "status": account_data.get('status', 'Unknown'),
#             "payment_status": account_data.get('payment_status', 'Unknown'),
#             "is_obsolete": account_data.get('is_obsolete', False)
#         }
        
#         prompt = ChatPromptTemplate.from_template(STRATEGIST_PROMPT)
#         chain = prompt | llm | JsonOutputParser()
        
#         result = chain.invoke(context_data)
        
#         # Ensure all required fields exist
#         default_result = {
#             "action": "MONITOR",
#             "method": "None",
#             "score_impact": "low",
#             "estimated_points": 0,
#             "reasoning": "Manual Review Required",
#             "priority": "low",
#             "disputability_strength": "weak",
#             "keep_account": True,
#             "alternative_actions": [],
#             "timeline": "Unknown",
#             "risks": []
#         }
        
#         return {**default_result, **result}
        
#     except Exception as e:
#         logger.error(f"Strategist failed: {e}")
#         return {
#             "action": "MONITOR",
#             "method": "None",
#             "score_impact": "low",
#             "estimated_points": 0,
#             "reasoning": f"Error: {str(e)}",
#             "priority": "low",
#             "disputability_strength": "weak",
#             "keep_account": True,
#             "alternative_actions": [],
#             "timeline": "Unknown",
#             "risks": ["Analysis failed - manual review required"]
#         }

# def run_executive_agent(all_results):
#     """Runs the final aggregation agent with enhanced analytics."""
#     try:
#         llm = get_llm()
#         count = len(all_results)
        
#         # Build comprehensive summary
#         summary_parts = []
#         total_estimated_points = 0
        
#         for key, result in all_results.items():
#             action = result.get('action', 'MONITOR')
#             points = result.get('estimated_points', 0)
#             total_estimated_points += points
#             summary_parts.append(f"{key}: {action} ({points}pts)")
        
#         summary_text = ", ".join(summary_parts[:50])  # Limit for token size
        
#         prompt = ChatPromptTemplate.from_template(EXECUTIVE_PROMPT)
#         chain = prompt | llm | JsonOutputParser()
        
#         result = chain.invoke({
#             "count": count,
#             "summary_text": summary_text
#         })
        
#         # Ensure required fields
#         if "health_score" not in result:
#             result["health_score"] = 50
#         if "total_potential_improvement" not in result:
#             result["total_potential_improvement"] = total_estimated_points
            
#         return result
        
#     except Exception as e:
#         logger.error(f"Executive agent failed: {e}")
#         return {
#             "health_score": 50,
#             "credit_grade": "C",
#             "executive_summary": "Analysis complete with errors. Manual review recommended.",
#             "priority_actions": [],
#             "total_potential_improvement": 0,
#             "timeline": "Unknown",
#             "risk_level": "medium",
#             "recommendations": ["Review analysis results", "Consult credit specialist"],
#             "goal_alignment": {
#                 "auto_loan_ready": False,
#                 "mortgage_ready": False,
#                 "credit_card_approval": False
#             },
#             "next_steps": ["Manual review required"]
#         }

# # ==========================================
# # 4. ENHANCED MAIN ORCHESTRATOR PIPELINE
# # ==========================================

# def run_deep_analysis_pipeline(user_id, user_type, user_goals=None):
#     """
#     Enhanced Master Function with complete analysis capabilities.
    
#     Args:
#         user_id: Database user ID
#         user_type: Type of user model
#         user_goals: Dict with keys like 'auto_loan', 'mortgage', 'credit_card'
    
#     Returns:
#         Comprehensive analysis JSON
#     """
#     logger.info(f"Starting Enhanced Deep Analysis for User {user_id}")
    
#     # 1. Fetch report data from database
#     try:
#         with connection.cursor() as c:
#             c.execute("""
#                 SELECT * FROM identity_i_q_s 
#                 WHERE user_id = %s 
#                 ORDER BY created_at DESC 
#                 LIMIT 1
#             """, [user_id])
#             row = c.fetchone()
            
#             if not row:
#                 return {"error": "No report found"}
            
#             if not c.description:
#                 return {"error": "Database query returned no columns"}
            
#             cols = [col[0] for col in c.description]
#             report = dict(zip(cols, row))
            
#             # Ensure report is a dict
#             if not isinstance(report, dict):
#                 logger.error(f"Report is not a dict, got: {type(report)}")
#                 return {"error": f"Invalid report format: expected dict, got {type(report)}"}
            
#             # Enrich data
#             accounts = enrich_account_data(report)
#             inquiries = get_inquiries_data(report)
#             personal_info = get_personal_info(report)
            
#     except Exception as e:
#         logger.error(f"Database error: {e}", exc_info=True)
#         return {"error": str(e)}

#     if not accounts:
#         return {"error": "No accounts found in report"}

#     # 2. Initialize results
#     analyzed_results = {}
#     metrics = {
#         "total_accounts": len(accounts),
#         "total_violations": 0,
#         "dispute_ready": 0,
#         "obsolete_items": 0,
#         "high_priority": 0,
#         "accounts_to_keep": 0,
#         "potential_points": 0
#     }

#     # 3. Parallel Agent Execution
#     with ThreadPoolExecutor(max_workers=5) as executor:
#         future_map = {}
        
#         for acct in accounts:
#             acct_id = acct['account_id']
            
#             # Enhanced Router Logic
#             agents_to_run = ["METRO2", "FCRA", "FACTA", "FURNISHER_SPECIFIC"]
            
#             acct_type = str(acct['type']).lower()
#             status = str(acct['payment_status']).lower()
#             account_status = str(acct['status']).lower()
            
#             # Add specialist agents based on account characteristics
#             if "collection" in status or "collection" in acct_type or "collection" in account_status:
#                 agents_to_run.append("FDCPA")
            
#             if "credit card" in acct_type or "revolving" in acct_type:
#                 agents_to_run.append("TILA")
            
#             if "authorized" in str(acct.get('comments', '')).lower() or \
#                "authorized" in str(acct.get('responsibility', '')).lower():
#                 agents_to_run.append("ECOA")

#             # Get dispute history
#             current_round = get_account_history(acct_id)
#             is_new = False  # Would compare with previous report in production
            
#             # Submit for processing
#             future = executor.submit(
#                 process_single_account,
#                 acct,
#                 agents_to_run,
#                 current_round,
#                 is_new
#             )
#             future_map[future] = acct_id

#         # 4. Collect Results
#         for future in as_completed(future_map):
#             try:
#                 result = future.result()
#                 analyzed_results[result['unique_key']] = result
                
#                 # Update metrics
#                 if result['violations']:
#                     metrics['total_violations'] += len(result['violations'])
                
#                 if result['action'] != "MONITOR":
#                     metrics['dispute_ready'] += 1
                
#                 if result.get('is_obsolete'):
#                     metrics['obsolete_items'] += 1
                
#                 if result.get('priority') in ['critical', 'high']:
#                     metrics['high_priority'] += 1
                
#                 if result.get('keep_account'):
#                     metrics['accounts_to_keep'] += 1
                
#                 metrics['potential_points'] += result.get('estimated_points', 0)
                
#             except Exception as e:
#                 logger.error(f"Error processing account: {e}")

#     # 5. Executive Summary
#     executive_insight = run_executive_agent(analyzed_results)

#     # 6. Final JSON Payload
#     final_snapshot = {
#         "analysis_metadata": {
#             "user_id": user_id,
#             "analysis_date": datetime.now().isoformat(),
#             "report_date": report.get('created_at'),
#             "version": "2.0_enhanced"
#         },
#         "executive_summary": executive_insight,
#         "metrics": metrics,
#         "accounts_analysis": analyzed_results,
#         "personal_info_summary": {
#             "name": personal_info.get('name'),
#             "addresses_count": len(personal_info.get('addresses', [])),
#             "employers_count": len(personal_info.get('employers', []))
#         },
#         # Legacy compatibility fields
#         "summary": {
#             "metrics": metrics,
#             "executive_report": executive_insight
#         },
#         "accounts": analyzed_results
#     }

#     # 7. Save to Database
#     final_snapshot_safe = make_json_safe(final_snapshot)

#     try:
#         CreditProfileSnapshot.objects.create(
#             user_id=user_id,
#             analysis_data=final_snapshot_safe,
#             total_negative_items=metrics['dispute_ready'],
#             health_score=executive_insight.get('health_score', 50)
#         )
#         logger.info(f"Analysis saved successfully for user {user_id}")
#     except Exception as e:
#         logger.error(f"Failed to save analysis: {e}")

#     return final_snapshot_safe

# def process_single_account(acct, agents, round_num, is_new):
#     """Enhanced worker function to run all agents for one account."""
#     violations = []
#     severity_scores = {"high": 0, "medium": 0, "low": 0}
    
#     # Run specialized agents
#     for agent in agents:
#         context = {
#             "is_new": is_new,
#             "account_age": acct.get('account_age_months', 0)
#         }
        
#         result = run_specialized_agent(agent, acct, context)
        
#         if result.get("detected"):
#             severity = result.get("severity", "low")
#             severity_scores[severity] += 1
            
#             for v in result.get("flags", []):
#                 violations.append({
#                     "source": agent,
#                     "violation": v,
#                     "severity": severity
#                 })

#     # Run Strategist with enhanced context
#     strategy = run_strategist_agent(acct, violations, round_num)
    
#     # Determine overall priority
#     if severity_scores["high"] > 0 or acct.get('is_obsolete'):
#         priority = "critical"
#     elif severity_scores["medium"] > 2:
#         priority = "high"
#     elif violations:
#         priority = "medium"
#     else:
#         priority = "low"

#     return {
#         "unique_key": f"{acct['furnisher']}:{acct['account_number']}",
#         "account_id": acct['account_id'],
#         "furnisher": acct['furnisher'],
#         "account_type": acct['type'],
#         "account_status": acct['status'],
#         "payment_status": acct['payment_status'],
#         "balance": acct['balance'],
#         "violations": violations,
#         "violation_count": len(violations),
#         "severity_breakdown": severity_scores,
#         "current_dispute_round": round_num,
#         "recommeneded_dispute_action": strategy.get("action"),
#         "dispute_method": strategy.get("method"),
#         "dispute_reasoning": strategy.get("reasoning"),
#         "score_impact": strategy.get("score_impact"),
#         "estimated_point_impact": strategy.get("estimated_points", 0),
#         "priority": priority,
#         "disputability_strength": strategy.get("disputability_strength"),
#         "keep_account": strategy.get("keep_account", False),
#         "alternative_actions": strategy.get("alternative_actions", []),
#         "timeline": strategy.get("timeline"),
#         "notes": strategy.get("risks", []),
#         "is_obsolete": acct.get('is_obsolete', False),
#         "account_age_months": acct.get('account_age_months', 0),
#         "utilization": acct.get('utilization_ratio', 0),
#         "tradeline_details": acct
#     }




import os
import json
import logging
import re
from decimal import Decimal, InvalidOperation
from datetime import datetime, date, timedelta
from dateutil.relativedelta import relativedelta
from django.db import connection, ProgrammingError
from django.db.models import Q
from django.utils import timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Tuple, Optional

# --- Imports for Groq & AI ---
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser
from itertools import cycle
from threading import Lock

# --- Import Models ---
from .models import CreditProfileSnapshot

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ==========================================
# 0. CONFIGURATION & HELPERS
# ==========================================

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
        if self._initialized: return
        with self._lock:
            if self._initialized: return
            self.keys = self._load_keys()
            if not self.keys:
                self.keys = [os.getenv("GROQ_API_KEY") or "dummy_key"]
            logger.info(f"Loaded {len(self.keys)} Groq API keys.")
            self.key_cycler = cycle(self.keys)
            self._initialized = True

    def _load_keys(self) -> list[str]:
        keys = []
        i = 1
        while True:
            key = os.getenv(f"GROQ_API_KEY_{i}")
            if key: keys.append(key); i += 1
            else: break
        return list(dict.fromkeys(keys))

    def get_key(self) -> str:
        with self._lock: return next(self.key_cycler)

key_manager = GroqKeyManager()

def get_llm():
    """Returns a ChatGroq instance with a rotated key."""
    return ChatGroq(
        model_name="groq/openai/gpt-oss-120b",
        api_key=key_manager.get_key(),
        temperature=0.6
    )

BUREAU_NAME_MAP = {
    '1': 'TransUnion', 'transunion': 'TransUnion', 'trans_union': 'TransUnion', 'tu': 'TransUnion',
    '2': 'Equifax', 'equifax': 'Equifax', 'eq': 'Equifax',
    '3': 'Experian', 'experian': 'Experian', 'ex': 'Experian', 'exp': 'Experian'
}

def normalize_bureau(val):
    if not val: return None
    v = str(val).strip().lower()
    return BUREAU_NAME_MAP.get(v, val)

def flatten_list(nested, bureau=None):
    if isinstance(nested, dict):
        # Determine bureau if we're at a bureau-level key
        for k, v in nested.items():
            k_low = k.lower()
            if k_low in ['transunion', 'experian', 'equifax', 'trans_union']:
                yield from flatten_list(v, bureau=normalize_bureau(k))
            elif k_low in ['accounts', 'items', 'data']:
                yield from flatten_list(v, bureau=bureau)
        
        # If this dict is an actual item, yield it
        if 'id' in nested or 'furnisher_name' in nested or 'creditor' in nested:
            # 1. Propagate bureau from parent key if not already set
            if bureau and not nested.get('bureau'):
                nested['bureau'] = bureau
            
            # 2. Extract and Normalize from item-level fields
            # Check various common keys for bureau info
            bid = (
                nested.get('credit_bureau') or nested.get('creditBureau') or
                nested.get('credit_bureau_id') or nested.get('creditBureauId') or
                nested.get('bureau') # Treat existing bureau as raw source if needed
            )
            
            if bid:
                nested['bureau'] = normalize_bureau(bid)
            
            # Ensure it's never just an empty string
            if not nested.get('bureau'):
                nested['bureau'] = bureau or 'Unknown'
                    
            yield nested
            
    elif isinstance(nested, list):
        for i in nested:
            yield from flatten_list(i, bureau=bureau)

def clean_numeric(s):
    """Convert to numeric string; treat '--', '-', empty as 0."""
    if s is None or s == '' or str(s).strip() in ('--', '-'):
        return "0"
    return str(s).replace('$', '').replace(',', '').strip()

def parse_date(date_str) -> Optional[datetime]:
    """Parse various date formats into datetime object."""
    if not date_str:
        return None
    
    date_formats = [
        '%Y-%m-%d', '%m/%d/%Y', '%d/%m/%Y', '%Y/%m/%d',
        '%m-%d-%Y', '%d-%m-%Y', '%b %Y', '%B %Y'
    ]
    
    for fmt in date_formats:
        try:
            return datetime.strptime(str(date_str), fmt)
        except ValueError:
            continue
    
    return None

def calculate_account_age_months(date_opened_str) -> int:
    """Calculate account age in months from date opened."""
    date_opened = parse_date(date_opened_str)
    if not date_opened:
        return 0
    
    today = datetime.now()
    return (today.year - date_opened.year) * 12 + (today.month - date_opened.month)

def is_account_obsolete(date_last_active_str, status) -> bool:
    """
    Check if account is obsolete per FCRA 7-year rule.
    10 years for bankruptcy, 7 years for most negative items.
    """
    date_last_active = parse_date(date_last_active_str)
    if not date_last_active:
        return False
    
    today = datetime.now()
    years_old = (today - date_last_active).days / 365.25
    
    # Bankruptcy gets 10 years
    if 'bankruptcy' in str(status).lower():
        return years_old > 10
    
    # Most negative items get 7 years
    negative_statuses = ['charge off', 'collection', 'repossession', 'foreclosure']
    if any(neg in str(status).lower() for neg in negative_statuses):
        return years_old > 7
    
    return False

def calculate_late_payment_count(payment_history) -> int:
    """Calculate late payment count from payment_history object."""
    if not payment_history:
        return 0
    
    # Handle if payment_history is a string
    if isinstance(payment_history, str):
        try:
            payment_history = json.loads(payment_history)
        except:
            # If it's just a status string (e.g. "000120")
            late_count = 0
            for char in payment_history:
                if char.isdigit() and char != '0':
                    late_count += 1
            return late_count
    
    if isinstance(payment_history, dict):
        status_string = payment_history.get('status', '')
        # Count late payments: 1=30days, 2=60days, 3=90days, etc.
        late_count = 0
        for char in str(status_string):
            if char.isdigit() and char != '0':
                late_count += 1
        return late_count
    
    if isinstance(payment_history, list):
        # Handle if it's a list of status objects
        late_count = 0
        for item in payment_history:
            if isinstance(item, dict):
                status = item.get('status', '0')
                if str(status).isdigit() and str(status) != '0':
                    late_count += 1
        return late_count
    
    return 0


# --- NEW: State ID Mapping ---
STATE_ID_MAP = {
    1: "Alabama", 2: "Alaska", 3: "Arizona", 4: "Arkansas", 5: "California",
    6: "Colorado", 7: "Connecticut", 8: "Delaware", 9: "District of Columbia",
    10: "Florida", 11: "Georgia", 12: "Hawaii", 13: "Idaho", 14: "Illinois",
    15: "Indiana", 16: "Iowa", 17: "Kansas", 18: "Kentucky", 19: "Louisiana",
    20: "Maine", 21: "Maryland", 22: "Massachusetts", 23: "Michigan",
    24: "Minnesota", 25: "Mississippi", 26: "Missouri", 27: "Montana",
    28: "Nebraska", 29: "Nevada", 30: "New Hampshire", 31: "New Jersey",
    32: "New Mexico", 33: "New York", 34: "North Carolina", 35: "North Dakota",
    36: "Ohio", 37: "Oklahoma", 38: "Oregon", 39: "Pennsylvania",
    40: "Puerto Rico", 41: "Rhode Island", 42: "South Carolina", 43: "South Dakota",
    44: "Tennessee", 45: "Texas", 46: "Utah", 47: "Vermont", 48: "Virginia",
    49: "Washington", 50: "West Virginia", 51: "Wisconsin", 52: "Wyoming"
}

# ==========================================
# 1. DATA INGESTION & COMPARISON
# ==========================================

def enrich_account_data(report):
    """Parses raw JSON report into clean, flat account objects with enhanced metadata."""
    accounts = []
    blob = report.get("account_history")
    if not blob: return accounts
    
    if isinstance(blob, str):
        try: blob = json.loads(blob)
        except: return accounts

    all_items = list(flatten_list(blob))
    ids = [i.get("id") for i in all_items if isinstance(i, dict) and i.get("id")]
    
    dispute_map = {}
    if ids:
        try:
            with connection.cursor() as c:
                placeholders = ','.join(['%s'] * len(ids))
                c.execute(f"""
                    SELECT id, bureau_dispute_status, creditor_dispute_status, 
                           payment_history
                    FROM account_histories WHERE id IN ({placeholders})
                """, ids)
                for r in c.fetchall():
                    ph = r[3]
                    dispute_map[r[0]] = {
                        "bureau": r[1], 
                        "creditor": r[2],
                        "payment_history": ph,
                        "late_count": calculate_late_payment_count(ph)
                    }
        except Exception as e: 
            logger.error(f"DB Error: {e}")

    for item in all_items:
        if not isinstance(item, dict): continue
        # Skip public records - they are handled by get_public_records_data
        if item.get("class_type") == "public_record" or item.get("dispute_type") == "public record":
            continue
            
        # Check for essential fields - skip if any are missing (non-reporting account)
        def is_empty(val):
            if val is None: return True
            s = str(val).strip().lower()
            return s in ('', '-', '--', 'n/a', 'none', 'unknown')
            
        account_number = item.get('account_number') or item.get('detail')
        furnisher_name = item.get('furnisher_name') or item.get('furnisher') or item.get('court_name') or item.get('account_name') or item.get('name')
        bureau = item.get('bureau') or item.get('credit bureau') or item.get('credit_bureau')
        
        # Skip if ANY of the essential fields are missing/empty
        if any(is_empty(field) for field in [account_number, furnisher_name, bureau]):
            logger.debug(f"Skipping non-reporting account: missing essential fields - account_number: {account_number}, furnisher_name: {furnisher_name}, bureau: {bureau}")
            continue
            
        aid = item.get("id")
        d_info = dispute_map.get(aid, {})
        
        # Enhanced account object with additional metadata
        account = {
            "account_id": aid,
            "furnisher_name": item.get('furnisher_name', 'Unknown'),
            "account_number": item.get('account_number') or item.get('detail'),
            "type": item.get('account_type', 'Unknown'),
            "account_detail": item.get('account_detail') or item.get('detail'),
            "status": item.get('account_status', 'Unknown'),
            "bureau": item.get('bureau'),
            "payment_status": item.get('payment_status', 'Unknown'),
            "balance": clean_numeric(item.get('balance')),
            "original_balance": clean_numeric(item.get('original_balance') or item.get('balance')),
            "limit": clean_numeric(item.get('credit_limit') or item.get('high_credit')),
            "date_opened": item.get('date_opened'),
            "date_last_active": item.get('date_last_payment') or item.get('date_last_active'),
            "date_reported": item.get('date_reported'),
            "comments": item.get('comments'),
            "bureau_dispute_status": d_info.get('bureau'),
            "creditor_dispute_status": d_info.get('creditor'),
            "payment_history": d_info.get('payment_history'),
            "late_payment_count": d_info.get('late_count', 0),
            "monthly_payment": clean_numeric(item.get('monthly_payment')),
            "responsibility": item.get('responsibility', 'Individual'),
            "terms": item.get('terms'),
            "remarks": item.get('remarks'),
            "creditor_type": item.get('creditor_type'),
            "round": item.get('round'),  # Dispute round from identity_i_q_s (1=initial, 2+=re-dispute)
        }
        
        # Calculate derived fields
        account['account_age_months'] = calculate_account_age_months(account['date_opened'])
        account['is_obsolete'] = is_account_obsolete(account['date_last_active'], account['status'])
        account['utilization_ratio'] = calculate_utilization(account['balance'], account['limit'])
        
        accounts.append(account)
    
    return accounts

def safe_float(value, default=0.0):
    """Convert value to float; return default for '--', '-', None, or invalid strings."""
    if value is None or value == '' or str(value).strip() in ('--', '-'):
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default

def calculate_utilization(balance, limit) -> float:
    """Calculate credit utilization ratio."""
    bal = safe_float(balance)
    lim = safe_float(limit)
    if lim > 0:
        return round((bal / lim) * 100, 2)
    return 0.0

def get_account_history(account_id):
    """Fetches the 'Round' history from the database."""
    if not account_id: return 0
    try:
        with connection.cursor() as c:
            c.execute("""
                SELECT MAX(l.letter_round) 
                FROM letters l 
                JOIN letterables lb ON l.id = lb.letter_id 
                WHERE lb.letterable_id = %s AND lb.letterable_type = 'App\\Models\\AccountHistory'
            """, [account_id])
            res = c.fetchone()
            return res[0] if res and res[0] else 0
    except: return 0

def _extract_inquiry_items_from_blob(blob):
    """Extract list of raw inquiry dicts from various blob structures (inquiry column, creditreport, etc.)."""
    if not blob:
        return []
    if isinstance(blob, str):
        try:
            blob = json.loads(blob)
        except Exception:
            return []
    if isinstance(blob, list):
        return _flatten_to_record_dicts(blob)
    if isinstance(blob, dict):
        raw_items = (
            blob.get('inquiries') or blob.get('inquiry') or
            blob.get('inquiryAccounts') or blob.get('reportInquiry') or []
        )
        if raw_items:
            return _flatten_to_record_dicts(raw_items if isinstance(raw_items, list) else [raw_items])
        # Bureau-grouped dict (e.g. creditreport.TransUnion = [...])
        items = []
        for bureau_key in ['TransUnion', 'Experian', 'Equifax', 'transunion', 'experian', 'equifax', 'Transunion']:
            if bureau_key in blob:
                b_items = blob[bureau_key]
                if isinstance(b_items, list):
                    norm_bureau = normalize_bureau(bureau_key)
                    flat_b_items = _flatten_to_record_dicts(b_items)
                    for bi in flat_b_items:
                        if isinstance(bi, dict):
                            bi['bureau'] = norm_bureau
                    items.extend(flat_b_items)
                elif isinstance(b_items, dict):
                    # Nested: bureau -> { inquiries: [...] }
                    sub = b_items.get('inquiries') or b_items.get('inquiry') or b_items.get('inquiryAccounts') or []
                    if isinstance(sub, list):
                        norm_bureau = normalize_bureau(bureau_key)
                        for bi in _flatten_to_record_dicts(sub):
                            if isinstance(bi, dict):
                                bi['bureau'] = norm_bureau
                                items.append(bi)
        if not items and ('creditor' in blob or 'name' in blob):
            return [blob]
        return items
    return []


def get_inquiries_data(report) -> List[Dict]:
    """Extract and parse inquiry data from report. Checks inquiry column, creditreport, and account_history."""
    inquiries = []
    seen_keys = set()

    def add_inquiry(inq: Dict) -> None:
        if not isinstance(inq, dict):
            return
        key = inq.get('id') or (inq.get('creditor') or inq.get('name'), inq.get('date_of_inquiry') or inq.get('date'))
        if key in seen_keys:
            return
        seen_keys.add(key)
        inquiries.append({
            "inquiry_id": inq.get('id'),
            "furnisher_name": inq.get('creditor') or inq.get('name') or inq.get('furnisher') or 'Unknown',
            "date": inq.get('date_of_inquiry') or inq.get('date') or inq.get('inquiry_date'),
            "type": inq.get('type') or inq.get('inquiry_type') or 'Hard',
            "type_of_business": inq.get('type_of_business') or 'Unknown',
            "bureau": normalize_bureau(
                inq.get('credit_bureau') or inq.get('creditBureau') or
                inq.get('bureau') or inq.get('credit_bureau_id') or inq.get('creditBureauId')
            ) or 'Unknown',
            "round": inq.get('round'),
            "is_inquiry": True
        })

    # 1. Primary: inquiry / inquiries columns (identity_i_q_s)
    items = _extract_inquiry_items_from_blob(report.get("inquiry") or report.get("inquiries"))
    for inq in items:
        add_inquiry(inq)

    # 2. Fallback: creditreport JSON (may nest inquiries under bureau keys or inquiries key)
    cr = report.get("creditreport")
    items = _extract_inquiry_items_from_blob(cr)
    for inq in items:
        add_inquiry(inq)

    # 3. Fallback: account_history may contain mixed items with class_type 'inquiry' / 'inquiries'
    ah = report.get("account_history")
    if ah and isinstance(ah, str):
        try:
            ah = json.loads(ah)
        except Exception:
            ah = None
    if ah:
        flat = list(flatten_list(ah))
        for item in flat:
            if not isinstance(item, dict):
                continue
            ct = (item.get('class_type') or item.get('dispute_type') or '').lower()
            if ct in ('inquiry', 'inquiries'):
                add_inquiry(item)

    return inquiries

def _flatten_to_record_dicts(items) -> List[Dict]:
    """Flatten nested lists to a flat list of record dicts. Handles [[{...}, {...}]] structure."""
    out = []
    for x in items:
        if isinstance(x, dict):
            out.append(x)
        elif isinstance(x, list):
            out.extend(_flatten_to_record_dicts(x))
    return out


def _extract_public_record_items_from_blob(blob) -> List[Dict]:
    """Extract list of public record dicts from various blob structures."""
    if not blob:
        return []
    if isinstance(blob, str):
        try:
            blob = json.loads(blob)
        except Exception:
            return []
    if isinstance(blob, list):
        return _flatten_to_record_dicts(blob)
    if isinstance(blob, dict):
        items = (
            blob.get('public_records') or blob.get('public_record') or
            blob.get('publicRecordAccounts') or blob.get('PublicRecordAccounts') or
            blob.get('publicRecords')
        )
        if items and isinstance(items, list):
            return _flatten_to_record_dicts(items)
        # Bureau-grouped dict (e.g. creditreport.TransUnion = list or { publicRecordAccounts: [...] })
        all_items = []
        for bureau_key in ['TransUnion', 'Experian', 'Equifax', 'transunion', 'experian', 'equifax']:
            if bureau_key in blob and isinstance(blob[bureau_key], list):
                b_items = blob[bureau_key]
                norm_bureau = normalize_bureau(bureau_key)
                for bi in b_items:
                    if isinstance(bi, dict):
                        bi['bureau'] = norm_bureau
                all_items.extend(_flatten_to_record_dicts(b_items))
        return all_items
    return []


def _normalize_public_record(record: Dict) -> Dict:
    """Convert a raw public record dict to the canonical format for analysis."""
    if not isinstance(record, dict):
        return None
    # Skip placeholder/empty records (e.g. "-" in all fields)
    type_val = record.get('type') or record.get('public_record_type') or ''
    status_val = record.get('status') or record.get('public_record_status') or ''
    if str(type_val).strip() in ('', '-') and str(status_val).strip() in ('', '-'):
        return None
    return {
        "record_id": record.get('id'),
        "furnisher_name": (
            record.get('furnisher_name') or record.get('furnisher') or 
            record.get('creditor') or record.get('court_name') or 'Public Record'
        ),
        "type": record.get('type') or record.get('public_record_type') or record.get('record_type', 'Unknown'),
        "status": record.get('status') or record.get('public_record_status', 'Unknown'),
        "bureau": normalize_bureau(record.get('credit_bureau') or record.get('bureau') or record.get("credit_bureau_id") or record.get("creditBureauId")) or 'Unknown',
        "industry_type": record.get('industry_type') or record.get('industry') or record.get('type_of_business', 'Unknown'),
        "date_filed": (
            record.get('date_filed') or record.get('date_reported') or
            record.get('date_filed_reported') or record.get('date_of_inquiry')
        ),
        "case_number": record.get('case_number') or record.get('reference_number'),
        "amount": record.get('amount') or record.get('liabilities_amount', '0'),
        "round": record.get('round'),  # Dispute round from identity_i_q_s (1=initial, 2+=re-dispute)
        "is_public_record": True
    }


def _flatten_public_records_from_nested(nested, _seen=None, bureau=None) -> List[Dict]:
    """Recursively extract items with class_type=public_record from nested structure."""
    _seen = _seen if _seen is not None else set()
    out = []
    if isinstance(nested, list):
        for item in nested:
            out.extend(_flatten_public_records_from_nested(item, _seen, bureau))
    elif isinstance(nested, dict):
        current_bureau = normalize_bureau(nested.get('bureau') or nested.get('credit_bureau') or nested.get('credit_bureau_id') or nested.get('creditBureauId') or bureau)
        if nested.get('class_type') == 'public_record' or nested.get('dispute_type') == 'public record':
            rid = nested.get('id')
            key = rid if rid is not None else (nested.get('furnisher_name'), nested.get('type'), nested.get('date_filed_reported'))
            if key not in _seen:
                _seen.add(key)
                if current_bureau and 'bureau' not in nested:
                    nested['bureau'] = current_bureau
                out.append(nested)
        for k, v in nested.items():
            k_low = k.lower()
            if k_low in ['transunion', 'experian', 'equifax', 'trans_union']:
                out.extend(_flatten_public_records_from_nested(v, _seen, bureau=normalize_bureau(k)))
            elif k_low in ('publicrecordaccounts', 'public_records', 'public_record', 'publicrecords', 'accounts', 'items', 'data'):
                out.extend(_flatten_public_records_from_nested(v, _seen, bureau=current_bureau))
    return out


def get_public_records_data(report) -> List[Dict]:
    """
    Extract and parse public record data from identity_i_q_s report.
    Checks multiple sources: public_record column, creditreport JSON, and account_history.
    """
    public_records = []
    seen_ids = set()

    def add_records(items: List[Dict]) -> None:
        for record in items:
            if not isinstance(record, dict):
                continue
            normalized = _normalize_public_record(record)
            if not normalized:
                continue
            rid = normalized.get("record_id")
            key = rid if rid is not None else id(record)
            if key not in seen_ids:
                seen_ids.add(key)
                public_records.append(normalized)

    # 1. Primary: public_record column (identity_i_q_s)
    blob = report.get("public_record") or report.get("public_records")
    items = _extract_public_record_items_from_blob(blob)
    add_records(items)

    # 2. Fallback: creditreport JSON (may contain publicRecords, publicRecordAccounts)
    cr = report.get("creditreport")
    items = _extract_public_record_items_from_blob(cr)
    if not items and isinstance(cr, dict):
        items = _flatten_public_records_from_nested(cr)
    add_records(items)

    # 3. Fallback: account_history may contain publicRecordAccounts or mixed structure (list with class_type=public_record)
    ah = report.get("account_history")
    if ah:
        if isinstance(ah, str):
            try:
                ah = json.loads(ah)
            except Exception:
                ah = None
        if ah:
            # Prefer nested extractor so we only get items with class_type=public_record (avoids adding accounts as public records)
            items = _flatten_public_records_from_nested(ah)
            if not items:
                items = _extract_public_record_items_from_blob(ah)
            add_records(items)

    return public_records

def get_credit_scores_data(report) -> Dict:
    """Extract credit scores from report."""
    scores = report.get("credit_score") or report.get("credit_scores")
    if not scores:
        return {}
    
    if isinstance(scores, str):
        try:
            return json.loads(scores)
        except:
            return {}
    
    if isinstance(scores, dict):
        return scores
        
    return {}

def get_personal_info(report) -> List[Dict]:
    """Extract list of personal information records per bureau."""
    personal_blob = report.get("personal_information", [])
    
    if isinstance(personal_blob, str):
        try:
            personal_blob = json.loads(personal_blob)
        except:
            personal_blob = []
    
    if not isinstance(personal_blob, list):
        personal_blob = [personal_blob] if personal_blob else []

    results = []
    for item in personal_blob:
        if not isinstance(item, dict): continue
        
        results.append({
            "id": item.get('id'), # Extract ID if available
            "round": item.get('round', 1), # Extract round or default to 1
            "bureau": item.get('credit_bureau', 'Unknown'),
            "name": item.get('name'),
            "ssn": item.get('ssn'),
            "dob": item.get('dob') or item.get('date_of_birth'),
            "addresses": item.get('current_addresses', []) + item.get('previous_addresses', []),
            "employers": item.get('employers', []),
            "phone_numbers": item.get('phone_numbers', []),
        })
    
    return results


# ==========================================
# 2. ENHANCED SPECIALIZED AGENT PROMPTS
# ==========================================

AGENTS = {
    "METRO2": """
        ROLE: Metro-2 Compliance Auditor.
        TASK: Check for logical data inconsistencies per Metro 2 format specifications.
        
        RULES:
        1. If 'Payment Status' is 'Paid', 'Closed', or 'Current', Balance MUST be 0 or very close to 0
        2. Date Last Active cannot be after Date Reported
        3. Original Balance cannot be less than Current Balance
        4. Account Type must match payment structure (e.g., Revolving has no fixed term)
        5. Payment Rating must align with Payment Status
        6. Check for duplicate account numbers from same furnisher
        7. Verify compliance code is present and valid
        
        CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
        OUTPUT JSON: {{"flags": ["list of specific violation strings"], "detected": true/false, "severity": "high/medium/low"}}
    """,
    
    "FCRA": """
        ROLE: FCRA Legal Analyst (Fair Credit Reporting Act).
        TASK: Check for Accuracy, Completeness, and Obsolescence violations.
        
        RULES:
        1. OBSOLESCENCE: Negative items >7 years old must be removed (10 years for bankruptcy)
        2. ACCURACY: Date Opened must be present and valid
        3. COMPLETENESS: Account Number must be present (can be masked)
        4. ACCURACY: Account status must match payment history
        5. MIXED FILES: Check for data that doesn't match consumer profile
        6. REINSERTION: Check if previously deleted item was reinserted without notice
        7. DISPUTE RIGHTS: Check if account marked as "In Dispute" when consumer disputed
        
        CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
        OUTPUT JSON: {{"flags": ["list of violations"], "detected": true/false, "severity": "high/medium/low"}}
    """,
    
    "FDCPA": """
        ROLE: FDCPA Violation Detector (Fair Debt Collection Practices Act).
        TASK: Analyze Collection/Debt Buyer accounts for violations.
        
        CONTEXT: This account is marked as NEW on the report: {{is_new}}
        
        RULES:
        1. DEBT PARKING: If 'is_new' is True and Status is 'Collection', flag as potential debt parking
        2. RE-AGING: Check if Date Last Active was reset without legal basis
        3. ABUSIVE LANGUAGE: Check for threatening or abusive language in Comments/Remarks
        4. ZOMBIE DEBT: Flag collections on debts beyond statute of limitations (typically 3-6 years)
        5. VERIFICATION: Check if consumer requested validation and debt is still reporting
        6. MINI-MIRANDA: If furnisher is debt collector, check proper disclosures
        7. FALSE THREATS: Check for threats of legal action that won't be taken
        
        CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
        OUTPUT JSON: {{"flags": ["list of violations"], "detected": true/false, "severity": "high/medium/low"}}
    """,
    
    "TILA": """
        ROLE: TILA/FCBA Auditor (Truth in Lending Act / Fair Credit Billing Act).
        TASK: Analyze Revolving Credit Accounts for billing and disclosure violations.
        
        RULES:
        1. CREDIT LIMIT: If Type is 'Credit Card'/'Revolving', Credit Limit MUST be present and > 0
        2. BILLING ERRORS: Check for duplicate charges or unauthorized transactions in remarks
        3. INTEREST RATES: Verify disclosed APR is present for revolving accounts
        4. PAYMENT APPLICATION: Check if payments are applied correctly (oldest balance first)
        5. BILLING DISPUTE: Check if billing error was disputed and not resolved within 60 days
        6. UNAUTHORIZED CHARGES: Flag if comments mention unauthorized user or fraud
        7. PERIODIC STATEMENTS: Verify monthly reporting is consistent
        
        CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
        OUTPUT JSON: {{"flags": ["list of violations"], "detected": true/false, "severity": "high/medium/low"}}
    """,
    
    "FACTA": """
        ROLE: FACTA Security Auditor (Fair and Accurate Credit Transactions Act).
        TASK: Check Account Number Masking and Identity Theft Indicators.
        
        RULES:
        1. ACCOUNT MASKING: If Account Number shows more than last 4-5 digits unmasked, FLAG IT
        2. IDENTITY THEFT: Look for accounts opened on dates inconsistent with consumer's history
        3. FRAUD ALERTS: Check if fraud alert should be present but isn't
        4. ADDRESS DISCREPANCIES: Flag if address on account doesn't match known addresses
        5. SUSPICIOUS ACTIVITY: Check for sudden credit limit increases or unusual activity
        6. DATA BREACH: Flag accounts from known breached creditors
        7. SYNTHETIC IDENTITY: Check for patterns suggesting synthetic identity fraud
        
        CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
        OUTPUT JSON: {{"flags": ["list of violations"], "detected": true/false, "severity": "high/medium/low"}}
    """,
    
    "ECOA": """
        ROLE: ECOA & State Law Auditor (Equal Credit Opportunity Act).
        TASK: Check for discrimination and unauthorized reporting.
        
        RULES:
        1. AUTHORIZED USER: If responsibility shows 'Authorized User', check if negatives are incorrectly reporting
        2. DIVORCE: Check if account should have been removed due to divorce decree
        3. IDENTITY THEFT: Flag if account opened fraudulently
        4. SPOUSAL LIABILITY: Check if spouse is incorrectly held liable for individual debt
        5. DISCRIMINATION: Look for patterns suggesting discriminatory treatment
        6. CO-SIGNER RIGHTS: Verify co-signer was properly notified before negative reporting
        7. COMMUNITY PROPERTY: Check if state law requires joint liability
        
        CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
        OUTPUT JSON: {{"flags": ["list of violations"], "detected": true/false, "severity": "high/medium/low"}}
    """,
    
    "FURNISHER_SPECIFIC": """
        ROLE: Furnisher-Specific Pattern Analyzer.
        TASK: Identify furnisher-specific issues and patterns.
        
        RULES:
        1. KNOWN BAD ACTORS: Flag if furnisher is known for frequent reporting errors
        2. SYSTEMIC ISSUES: Check for patterns across multiple accounts from same furnisher
        3. DATA BREACH: Flag if furnisher had recent data breach
        4. COMPLIANCE HISTORY: Note if furnisher has history of consent orders
        5. REPORTING ACCURACY: Check if furnisher is known for inaccurate reporting
        6. CONTACT ISSUES: Flag if furnisher is difficult to contact or unresponsive
        7. VERIFICATION PROBLEMS: Note if furnisher typically fails to verify disputes
        
        CRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations.
        OUTPUT JSON: {{"flags": ["list of issues"], "detected": true/false, "severity": "high/medium/low"}}
    """,

    # --- NEW AGENT: STATE SPECIFIC ---
    "STATE_LAWS": """
        ROLE: State Consumer Law Specialist.
        TASK: Identify violations of specific state laws based on the user's location.
        
        CONTEXT:
        - User Location: {{user_state}}
        - Account Status: {{status}}
        - Account Type: {{account_type}}
        - Is Collection: {{is_collection}}
        
        KNOWLEDGE BASE (Examples):
        - California (CCRAA): Stricter reinvestigation timelines (30 days hard limit), specific written notice requirements before reporting negative info.
        - Texas (TDFCPA): Bond requirements for 3rd party collectors, strict validation timelines.
        - New York (NY FCRA): Paid collections must be removed after 5 years (vs 7 federal).
        - Florida (FCCPA): Registration requirements for out-of-state collectors.
        
        RULES:
        1. Identify if {{user_state}} has laws superseding the FCRA/FDCPA for this account.
        2. Flag if the furnisher likely violated specific state notice requirements.
        3. Check for state-specific statute of limitations issues.
        4. If no specific state law applies, return detected: false.
        
        CRITICAL: Return ONLY valid JSON.
        OUTPUT JSON: {{"flags": ["Specific State Law Violation (e.g. Cal. Civ. Code §1785...)"], "detected": true/false, "severity": "high"}}
    """,
}

STRATEGIST_PROMPT = """
You are an Expert Credit Strategist analyzing violation data to recommend optimal dispute strategies.

ACCOUNT DATA:
{account_json}

VIOLATIONS FOUND:
{violations}

CURRENT DISPUTE ROUND: {round}

CONTEXT:
- Account Age: {account_age_months} months
- Utilization: {utilization}%
- Late Payments: {late_count}
- Account Status: {status}
- Is Obsolete: {is_obsolete}

STRATEGIC CONSIDERATIONS:
1. DON'T DELETE OLD POSITIVE ACCOUNTS: If account is 24+ months old, has good payment history, and low/no balance, it's VALUABLE for credit history length. Recommend MONITOR instead of deletion.

2. YOUNG NEGATIVE ACCOUNTS: Accounts <12 months old with violations should be aggressively disputed as they have maximum score impact.

3. OBSOLETE ITEMS: Items >7 years old (10 for bankruptcy) MUST be challenged for immediate removal.

4. UTILIZATION OPTIMIZATION: High utilization (>30%) on revolving accounts hurts score even if account is positive. Consider payment strategy over dispute.

5. COLLECTION STRATEGY: Collections should almost always be disputed. If paid, request deletion (pay-for-delete). If unpaid and old, dispute validation.

6. DISPUTE FATIGUE: If Round >= 3, consider escalating to CFPB complaint or attorney review rather than another bureau dispute.

7. MIXED FILES: Identity theft and mixed file issues get HIGHEST priority.

8. ZOMBIE DEBT: Collections beyond statute of limitations should be challenged for legal obsolescence.

SCORE IMPACT ESTIMATION:
- High Impact (50-100 points): Collections, charge-offs, late payments <12 months, high utilization
- Medium Impact (20-50 points): Older late payments, authorized user negatives, inquiries
- Low Impact (5-20 points): Minor reporting errors, old accounts with good history

ACTIONS AVAILABLE:
- DISPUTE: Challenge through credit bureau
- DEMAND_VALIDATION: Request debt validation from collector
- GOODWILL: Request goodwill deletion for one-time issue
- PAY_FOR_DELETE: Negotiate deletion in exchange for payment
- CFPB_COMPLAINT: Escalate to Consumer Financial Protection Bureau
- ATTORNEY_REVIEW: Refer to attorney for legal violations
- MONITOR: Watch account but don't dispute (for valuable positive accounts)
- OPTIMIZE_PAYMENT: Pay down balance to improve utilization

OUTPUT JSON STRUCTURE:
{{
    "action": "<PRIMARY_ACTION>",
    "method": "<dispute_method_if_applicable>",
    "score_impact": "<high/medium/low>",
    "estimated_points": <number>,
    "reasoning": "<detailed strategic rationale>",
    "priority": "<critical/high/medium/low>",
    "disputability_strength": "<strong/moderate/weak>",
    "keep_account": <true/false>,
    "alternative_actions": ["<list of backup strategies>"],
    "timeline": "<expected resolution time>",
    "risks": ["<potential risks of this strategy>"]
}}

CRITICAL: Return ONLY valid JSON. No markdown, no explanations outside JSON.
"""

EXECUTIVE_PROMPT = """
You are the Executive Credit Analyst providing a comprehensive strategic overview.

ANALYSIS SUMMARY:
Total Accounts Analyzed: {count}
Account Actions: {summary_text}

PROVIDE:
1. Overall Credit Health Assessment (0-100 score)
2. Top 3 Priority Actions
3. Estimated Total Score Improvement (points)
4. Timeline for Optimal Results
5. Risk Assessment
6. Next Steps Roadmap

OUTPUT JSON:
{{
    "health_score": <0-100>,
    "credit_grade": "<A+, A, B+, B, C+, C, D, F>",
    "executive_summary": "<2-3 sentence overview>",
    "priority_actions": [
        {{"action": "<action>", "accounts": <count>, "estimated_impact": "<points>"}}
    ],
    "total_potential_improvement": <points>,
    "timeline": "<estimated time to achieve goals>",
    "risk_level": "<low/medium/high>",
    "recommendations": ["<strategic recommendations>"],
    "goal_alignment": {{
        "auto_loan_ready": <true/false>,
        "mortgage_ready": <true/false>,
        "credit_card_approval": <true/false>
    }},
    "next_steps": ["<ordered list of next steps>"]
}}

CRITICAL: Return ONLY valid JSON.
"""

SCORE_PREDICTION_PROMPT = """
You are a FICO Score Prediction Model trained on credit scoring algorithms.

CURRENT PROFILE:
{profile_data}

SCORING FACTORS (FICO Weights):
1. Payment History (35%): {payment_history_data}
2. Credit Utilization (30%): {utilization_data}
3. Credit History Length (15%): {history_length_data}
4. Credit Mix (10%): {credit_mix_data}
5. New Credit/Inquiries (10%): {inquiries_data}

SCENARIOS TO PREDICT:
{scenarios}

For each scenario, calculate:
- New Payment History Score
- New Utilization Score
- New History Length Score
- New Credit Mix Score
- New Inquiries Score
- Projected FICO Score (FICO 8 Model)
- Projected FICO Auto Score (if applicable)
- Projected FICO Mortgage Score (if applicable)

OUTPUT JSON:
{{
    "current_estimated_score": <score>,
    "score_range": "<min-max>",
    "scenarios": [
        {{
            "scenario_name": "<name>",
            "description": "<what changes>",
            "projected_score": <score>,
            "projected_range": "<min-max>",
            "score_change": <+/- points>,
            "confidence": "<high/medium/low>",
            "timeline": "<when this score would be achieved>",
            "fico_auto_score": <score>,
            "fico_mortgage_score": <score>
        }}
    ],
    "best_scenario": "<scenario with highest improvement>",
    "fastest_improvement": "<scenario with quickest results>"
}}

CRITICAL: Return ONLY valid JSON.
"""

INQUIRY_ANALYZER_PROMPT = """
You are an Inquiry Analysis Specialist.

INQUIRIES DATA:
{inquiries}

RULES:
1. Hard inquiries impact score for 12 months, remain visible for 24 months
2. Multiple auto/mortgage inquiries within 14-45 days count as one
3. Unauthorized inquiries can be disputed
4. Inquiries >24 months are obsolete
5. Excessive inquiries (>6 in 6 months) suggest credit seeking behavior

ANALYZE:
- Total hard inquiries
- Inquiries in last 6 months
- Inquiries in last 12 months
- Potential unauthorized inquiries
- Obsolete inquiries (>24 months)
- Impact on score (high/medium/low)

OUTPUT JSON:
{{
    "total_inquiries": <count>,
    "last_6_months": <count>,
    "last_12_months": <count>,
    "unauthorized_possible": [<list of suspicious inquiries>],
    "obsolete": [<list of inquiries >24 months>],
    "score_impact": "<high/medium/low>",
    "estimated_points_lost": <points>,
    "recommendations": ["<list of actions>"]
}}

CRITICAL: Return ONLY valid JSON.
"""

# ==========================================
# 3. AGENT EXECUTION
# ==========================================

def run_specialized_agent(agent_name, account_data, context=None):
    """Runs a single specialized compliance agent on account data."""
    try:
        if agent_name not in AGENTS:
            logger.warning(f"Unknown agent: {agent_name}")
            return {"flags": [], "detected": False, "severity": "low"}

        llm = get_llm()
        base_prompt = AGENTS[agent_name]
        
        # Inject context if provided
        if context:
            for key, value in context.items():
                placeholder = f"{{{{{key}}}}}"
                base_prompt = base_prompt.replace(placeholder, str(value))
        
        # Escape curly braces for format string
        enhanced_prompt = base_prompt.replace("{", "{{").replace("}", "}}")
        account_json_str = json.dumps(account_data).replace("{", "{{").replace("}", "}}")
        
        prompt = ChatPromptTemplate.from_messages([
            ("system", enhanced_prompt),
            ("human", f"Account Data: {account_json_str}")
        ])
        
        chain_raw = prompt | llm
        raw_response = chain_raw.invoke({})
        
        if hasattr(raw_response, 'content'):
            response_text = raw_response.content
        else:
            response_text = str(raw_response)
        
        # Clean up markdown code blocks
        response_text = response_text.strip()
        if response_text.startswith("```json"):
            response_text = response_text[7:]
        if response_text.startswith("```"):
            response_text = response_text[3:]
        if response_text.endswith("```"):
            response_text = response_text[:-3]
        response_text = response_text.strip()
        
        try:
            result = json.loads(response_text)
        except json.JSONDecodeError:
            logger.warning(f"Agent {agent_name} JSON parse failed. Raw: {response_text[:200]}")
            json_match = re.search(r'\{[^{}]*"flags"[^{}]*\}', response_text, re.DOTALL)
            if json_match:
                try:
                    result = json.loads(json_match.group())
                except:
                    result = {"flags": [], "detected": False, "severity": "low"}
            else:
                result = {"flags": [], "detected": False, "severity": "low"}
        
        if not isinstance(result, dict):
            logger.warning(f"Agent {agent_name} returned non-dict: {result}")
            return {"flags": [], "detected": False, "severity": "low"}
        
        if "flags" not in result:
            result["flags"] = []
        if "detected" not in result:
            result["detected"] = len(result.get("flags", [])) > 0
        if "severity" not in result:
            result["severity"] = "low"
            
        return result

    except Exception as e:
        logger.warning(f"Agent {agent_name} crashed. Error: {e}")
        return {"flags": [], "detected": False, "severity": "low"}

def run_strategist_agent(account_data, violations, current_round):
    """Runs the Strategist agent with enhanced context."""
    try:
        llm = get_llm()
        
        # Build enhanced context
        context_data = {
            "account_json": json.dumps(account_data),
            "violations": json.dumps(violations),
            "round": current_round,
            "account_age_months": account_data.get('account_age_months', 0),
            "utilization": account_data.get('utilization_ratio', 0),
            "late_count": account_data.get('late_payment_count', 0),
            "status": account_data.get('status', 'Unknown'),
            "is_obsolete": account_data.get('is_obsolete', False)
        }
        
        prompt = ChatPromptTemplate.from_template(STRATEGIST_PROMPT)
        chain = prompt | llm | JsonOutputParser()
        
        result = chain.invoke(context_data)
        
        # Ensure all required fields exist
        default_result = {
            "action": "MONITOR",
            "method": "None",
            "score_impact": "low",
            "estimated_points": 0,
            "reasoning": "Manual Review Required",
            "priority": "low",
            "disputability_strength": "weak",
            "keep_account": True,
            "alternative_actions": [],
            "timeline": "Unknown",
            "risks": []
        }
        
        return {**default_result, **result}
        
    except Exception as e:
        logger.error(f"Strategist failed: {e}")
        return {
            "action": "MONITOR",
            "method": "None",
            "score_impact": "low",
            "estimated_points": 0,
            "reasoning": f"Error: {str(e)}",
            "priority": "low",
            "disputability_strength": "weak",
            "keep_account": True,
            "alternative_actions": [],
            "timeline": "Unknown",
            "risks": ["Analysis failed - manual review required"]
        }

def run_executive_agent(all_results):
    """Runs the final aggregation agent with enhanced analytics."""
    try:
        llm = get_llm()
        count = len(all_results)
        
        # Build comprehensive summary
        summary_parts = []
        total_estimated_points = 0
        
        for key, result in all_results.items():
            action = result.get('action', 'MONITOR')
            points = result.get('estimated_points', 0)
            total_estimated_points += points
            summary_parts.append(f"{key}: {action} ({points}pts)")
        
        summary_text = ", ".join(summary_parts[:50])  # Limit for token size
        
        prompt = ChatPromptTemplate.from_template(EXECUTIVE_PROMPT)
        chain = prompt | llm | JsonOutputParser()
        
        result = chain.invoke({
            "count": count,
            "summary_text": summary_text
        })
        
        # Ensure required fields
        if "health_score" not in result:
            result["health_score"] = 50
        if "total_potential_improvement" not in result:
            result["total_potential_improvement"] = total_estimated_points
            
        return result
        
    except Exception as e:
        logger.error(f"Executive agent failed: {e}")
        return {
            "health_score": 50,
            "credit_grade": "C",
            "executive_summary": "Analysis complete with errors. Manual review recommended.",
            "priority_actions": [],
            "total_potential_improvement": 0,
            "timeline": "Unknown",
            "risk_level": "medium",
            "recommendations": ["Review analysis results", "Consult credit specialist"],
            "goal_alignment": {
                "auto_loan_ready": False,
                "mortgage_ready": False,
                "credit_card_approval": False
            },
            "next_steps": ["Manual review required"]
        }

def analyze_inquiries(inquiries_data):
    """Analyze inquiries for violations and score impact."""
    try:
        llm = get_llm()
        prompt = ChatPromptTemplate.from_template(INQUIRY_ANALYZER_PROMPT)
        chain = prompt | llm | JsonOutputParser()
        
        result = chain.invoke({"inquiries": json.dumps(inquiries_data)})
        return result
        
    except Exception as e:
        logger.error(f"Inquiry analysis failed: {e}")
        return {
            "total_inquiries": len(inquiries_data),
            "last_6_months": 0,
            "last_12_months": 0,
            "unauthorized_possible": [],
            "obsolete": [],
            "score_impact": "low",
            "estimated_points_lost": 0,
            "recommendations": []
        }

def predict_score_scenarios(profile_data, current_accounts):
    """Predict credit score under various scenarios."""
    try:
        llm = get_llm()
        
        # Build scoring factor data
        payment_history_data = calculate_payment_history_score(current_accounts)
        utilization_data = calculate_utilization_score(current_accounts)
        history_length_data = calculate_history_length_score(current_accounts)
        credit_mix_data = calculate_credit_mix_score(current_accounts)
        inquiries_data = profile_data.get('inquiries_analysis', {})
        
        # Define scenarios
        scenarios = [
            "Remove all collections",
            "Remove all late payments",
            "Pay down revolving balances to 30% utilization",
            "Pay down revolving balances to 10% utilization",
            "Remove obsolete accounts",
            "Optimal scenario (all removable negatives gone, utilization at 10%)"
        ]
        
        prompt = ChatPromptTemplate.from_template(SCORE_PREDICTION_PROMPT)
        chain = prompt | llm | JsonOutputParser()
        
        result = chain.invoke({
            "profile_data": json.dumps(profile_data),
            "payment_history_data": json.dumps(payment_history_data),
            "utilization_data": json.dumps(utilization_data),
            "history_length_data": json.dumps(history_length_data),
            "credit_mix_data": json.dumps(credit_mix_data),
            "inquiries_data": json.dumps(inquiries_data),
            "scenarios": json.dumps(scenarios)
        })
        
        return result
        
    except Exception as e:
        logger.error(f"Score prediction failed: {e}")
        return {
            "current_estimated_score": 650,
            "score_range": "620-680",
            "scenarios": [],
            "best_scenario": "Unknown",
            "fastest_improvement": "Unknown"
        }

def calculate_payment_history_score(accounts):
    """Calculate payment history component score."""
    total_accounts = len(accounts)
    if total_accounts == 0:
        return {"score": 0, "details": "No accounts"}
    
    negative_accounts = sum(1 for a in accounts if 
                           'collection' in str(a.get('status', '')).lower() or
                           'charge off' in str(a.get('status', '')).lower() or
                           a.get('late_payment_count', 0) > 0)
    
    positive_ratio = (total_accounts - negative_accounts) / total_accounts
    score = positive_ratio * 100
    
    return {
        "score": round(score, 2),
        "total_accounts": total_accounts,
        "negative_accounts": negative_accounts,
        "positive_ratio": round(positive_ratio * 100, 2)
    }

def calculate_utilization_score(accounts):
    """Calculate utilization component score."""
    revolving_accounts = [a for a in accounts if 
                         'credit card' in str(a.get('type', '')).lower() or
                         'revolving' in str(a.get('type', '')).lower()]
    
    if not revolving_accounts:
        return {"score": 100, "details": "No revolving accounts"}
    
    total_balance = sum(safe_float(a.get('balance', 0)) for a in revolving_accounts)
    total_limit = sum(safe_float(a.get('limit', 0)) for a in revolving_accounts)
    
    if total_limit == 0:
        return {"score": 0, "details": "No credit limit data"}
    
    utilization = (total_balance / total_limit) * 100
    
    # Score calculation (inverse of utilization)
    if utilization <= 10:
        score = 100
    elif utilization <= 30:
        score = 85
    elif utilization <= 50:
        score = 65
    elif utilization <= 75:
        score = 40
    else:
        score = 20
    
    return {
        "score": score,
        "utilization": round(utilization, 2),
        "total_balance": total_balance,
        "total_limit": total_limit
    }

def calculate_history_length_score(accounts):
    """Calculate credit history length component score."""
    if not accounts:
        return {"score": 0, "details": "No accounts"}
    
    account_ages = [a.get('account_age_months', 0) for a in accounts if a.get('account_age_months', 0) > 0]
    
    if not account_ages:
        return {"score": 0, "details": "No account age data"}
    
    avg_age_months = sum(account_ages) / len(account_ages)
    oldest_account_months = max(account_ages)
    
    # Score based on average age
    if avg_age_months >= 120:  # 10+ years
        score = 100
    elif avg_age_months >= 84:  # 7+ years
        score = 85
    elif avg_age_months >= 60:  # 5+ years
        score = 70
    elif avg_age_months >= 36:  # 3+ years
        score = 55
    elif avg_age_months >= 24:  # 2+ years
        score = 40
    else:
        score = 25
    
    return {
        "score": score,
        "average_age_months": round(avg_age_months, 2),
        "oldest_account_months": oldest_account_months,
        "average_age_years": round(avg_age_months / 12, 2)
    }

def calculate_credit_mix_score(accounts):
    """Calculate credit mix component score."""
    if not accounts:
        return {"score": 0, "details": "No accounts"}
    
    account_types = set()
    for a in accounts:
        acct_type = str(a.get('type', '')).lower()
        if 'credit card' in acct_type or 'revolving' in acct_type:
            account_types.add('revolving')
        elif 'mortgage' in acct_type:
            account_types.add('mortgage')
        elif 'auto' in acct_type or 'car' in acct_type:
            account_types.add('auto')
        elif 'student' in acct_type:
            account_types.add('student')
        elif 'installment' in acct_type:
            account_types.add('installment')
    
    num_types = len(account_types)
    
    # Score based on diversity
    if num_types >= 4:
        score = 100
    elif num_types == 3:
        score = 85
    elif num_types == 2:
        score = 70
    elif num_types == 1:
        score = 50
    else:
        score = 0
    
    return {
        "score": score,
        "account_types": list(account_types),
        "diversity": num_types
    }

# ==========================================
# 4. ENHANCED MAIN ORCHESTRATOR PIPELINE
# ==========================================

def run_deep_analysis_pipeline(user_id, user_type, user_goals=None):
    """
    Enhanced Master Function with State-Specific Logic.
    
    Args:
        user_id: Database user ID
        user_type: Type of user model
        user_goals: Dict with keys like 'auto_loan', 'mortgage', 'credit_card'
    
    Returns:
        Comprehensive analysis JSON
    """
    logger.info(f"Starting Analysis for User {user_id}")
    
    user_state_name = "Unknown"

    # 1. Fetch report data and user state from database
    try:
        with connection.cursor() as c:
            # 1. Fetch Report
            c.execute("""
                SELECT * FROM identity_i_q_s 
                WHERE user_id = %s 
                ORDER BY created_at DESC 
                LIMIT 1
            """, [user_id])
            row = c.fetchone()
            
            if not row:
                return {"error": "No report found"}
            
            cols = [col[0] for col in c.description]
            report = dict(zip(cols, row))
            
            # 2. Fetch User State (users.state_id -> state name)
            c.execute("SELECT state_id FROM users WHERE id = %s", [user_id])
            user_row = c.fetchone()
            if user_row and user_row[0]:
                state_id = int(user_row[0])
                user_state_name = STATE_ID_MAP.get(state_id, "Unknown")
                logger.info(f"Detected User State: {user_state_name}")

            # Enrich data
            accounts = enrich_account_data(report)
            inquiries = get_inquiries_data(report)
            personal_info = get_personal_info(report)
            
    except Exception as e:
        logger.error(f"Database error: {e}")
        return {"error": str(e)}

    if not accounts:
        return {"error": "No accounts found in report"}

    # 2. Analyze inquiries
    inquiry_analysis = analyze_inquiries(inquiries)

    # 3. Initialize results
    analyzed_results = {}
    metrics = {
        "total_accounts": len(accounts),
        "total_violations": 0,
        "dispute_ready": 0,
        "obsolete_items": 0,
        "high_priority": 0,
        "accounts_to_keep": 0,
        "potential_points": 0
    }

    # 4. Parallel Agent Execution
    with ThreadPoolExecutor(max_workers=5) as executor:
        future_map = {}
        
        for acct in accounts:
            acct_id = acct['account_id']
            
            # Updated Router Logic (STATE_LAWS in base list)
            agents_to_run = ["METRO2", "FCRA", "FACTA", "STATE_LAWS"]
            
            acct_type = str(acct['type']).lower()
            status = str(acct['payment_status']).lower()
            
            # Add specialist agents based on account characteristics
            if "collection" in status or "collection" in acct_type:
                agents_to_run.append("FDCPA")
            
            if "credit card" in acct_type or "revolving" in acct_type:
                agents_to_run.append("TILA")
            
            if "authorized" in str(acct.get('comments', '')).lower() or \
               "authorized" in str(acct.get('responsibility', '')).lower():
                agents_to_run.append("ECOA")

            # Get dispute history
            current_round = get_account_history(acct_id)
            is_new = False  # Would compare with previous report in production
            
            # Submit for processing (pass user_state_name for state-specific logic)
            future = executor.submit(
                process_single_account,
                acct,
                agents_to_run,
                current_round,
                is_new,
                user_state_name
            )
            future_map[future] = acct_id

        # 5. Collect Results
        for future in as_completed(future_map):
            try:
                result = future.result()
                analyzed_results[result['unique_key']] = result
                
                # Update metrics
                if result['violations']:
                    metrics['total_violations'] += len(result['violations'])
                
                if result['action'] != "MONITOR":
                    metrics['dispute_ready'] += 1
                
                if result.get('is_obsolete'):
                    metrics['obsolete_items'] += 1
                
                if result.get('priority') in ['critical', 'high']:
                    metrics['high_priority'] += 1
                
                if result.get('keep_account'):
                    metrics['accounts_to_keep'] += 1
                
                metrics['potential_points'] += result.get('estimated_points', 0)
                
            except Exception as e:
                logger.error(f"Error processing account: {e}")

    # 6. Executive Summary
    executive_insight = run_executive_agent(analyzed_results)

    # 7. Score Prediction
    profile_data = {
        "accounts": accounts,
        "inquiries": inquiries,
        "personal_info": personal_info,
        "inquiries_analysis": inquiry_analysis,
        "user_goals": user_goals or {}
    }
    
    score_predictions = predict_score_scenarios(profile_data, accounts)

    # 8. Generate Action Plan
    action_plan = generate_action_plan(analyzed_results, metrics, user_goals)

    # 9. Final JSON Payload (ensure all values are JSON-serializable)
    report_date = report.get('created_at')
    if hasattr(report_date, 'isoformat'):
        report_date = report_date.isoformat()
    
    final_snapshot = {
        "analysis_metadata": {
            "user_id": user_id,
            "analysis_date": datetime.now().isoformat(),
            "report_date": report_date,
            "version": "2.0_enhanced"
        },
        "user_context": {
            "state": user_state_name,
            "laws_applied": "Specific State Laws" if user_state_name != "Unknown" else "Federal Only"
        },
        "executive_summary": executive_insight,
        "metrics": metrics,
        "score_predictions": score_predictions,
        "inquiry_analysis": inquiry_analysis,
        "action_plan": action_plan,
        "accounts_analysis": analyzed_results,
        "personal_info_summary": {
            "name": personal_info.get('name'),
            "addresses_count": len(personal_info.get('addresses', [])),
            "employers_count": len(personal_info.get('employers', []))
        }
    }

    # 10. Save to Database
    try:
        # Fetch the most recent analysis to link it (previous month's analysis)
        previous_snapshot = CreditProfileSnapshot.objects.filter(
            user_id=user_id,
            deleted_at__isnull=True
        ).order_by('-created_at').first()

        now = timezone.now()

        # Soft delete existing reports for the SAME month OR SAME credit report
        # This ensures only one active report per month/report remains
        CreditProfileSnapshot.objects.filter(
            Q(created_at__year=now.year, created_at__month=now.month) |
            Q(identity_i_q_s_id=report['id']),
            user_id=user_id,
            deleted_at__isnull=True
        ).update(deleted_at=now)

        CreditProfileSnapshot.objects.create(
            user_id=user_id,
            analysis_data=final_snapshot,
            total_negative_items=metrics['dispute_ready'],
            health_score=executive_insight.get('health_score', 50),
            analysis_id=previous_snapshot
        )
        logger.info(f"Analysis saved successfully for user {user_id}")
    except Exception as e:
        logger.error(f"Failed to save analysis: {e}")

    return final_snapshot

def process_single_account(acct, agents, round_num, is_new, user_state=None):
    """Updated worker function to handle state context."""
    user_state = user_state or "Unknown"
    violations = []
    severity_scores = {"high": 0, "medium": 0, "low": 0}
    
    # Run specialized agents with enhanced context (including user_state for STATE_LAWS)
    for agent in agents:
        context = {
            "is_new": is_new,
            "account_age": acct.get('account_age_months', 0),
            "user_state": user_state,
            "status": acct.get('status', ''),
            "account_type": acct.get('type', ''),
            "is_collection": "collection" in str(acct.get('status', '')).lower()
        }
        
        result = run_specialized_agent(agent, acct, context)
        
        if result.get("detected"):
            severity = result.get("severity", "low")
            severity_scores[severity] += 1
            
            for v in result.get("flags", []):
                violations.append({
                    "source": agent,
                    "violation": v,
                    "severity": severity
                })

    # Run Strategist with enhanced context
    strategy = run_strategist_agent(acct, violations, round_num)
    
    # Simple Priority Calculation
    priority = "low"
    if severity_scores["high"] > 0:
        priority = "critical"
    elif severity_scores["medium"] > 0:
        priority = "high"
    elif violations:
        priority = "medium"

    return {
        "unique_key": f"{acct['furnisher']}:{acct['account_number']}",
        "account_id": acct['account_id'],
        "furnisher": acct['furnisher'],
        "account_type": acct['type'],
        "status": acct['status'],
        "balance": acct['balance'],
        "violations": violations,
        "violation_count": len(violations),
        "severity_breakdown": severity_scores,
        "round": round_num,
        "action": strategy.get("action"),
        "method": strategy.get("method"),
        "reasoning": strategy.get("reasoning"),
        "score_impact": strategy.get("score_impact"),
        "estimated_points": strategy.get("estimated_points", 0),
        "priority": priority,
        "disputability_strength": strategy.get("disputability_strength"),
        "keep_account": strategy.get("keep_account", False),
        "alternative_actions": strategy.get("alternative_actions", []),
        "timeline": strategy.get("timeline"),
        "risks": strategy.get("risks", []),
        "is_obsolete": acct.get('is_obsolete', False),
        "account_age_months": acct.get('account_age_months', 0),
        "utilization": acct.get('utilization_ratio', 0),
        "details": acct
    }

def generate_action_plan(analyzed_results, metrics, user_goals):
    """Generate prioritized, sequenced action plan."""
    
    # Group actions by priority and type
    critical_actions = []
    high_priority_actions = []
    medium_priority_actions = []
    monitoring_actions = []
    
    for key, result in analyzed_results.items():
        action_item = {
            "account": key,
            "action": result['action'],
            "priority": result['priority'],
            "estimated_impact": result['estimated_points'],
            "timeline": result['timeline'],
            "method": result['method']
        }
        
        if result['priority'] == 'critical':
            critical_actions.append(action_item)
        elif result['priority'] == 'high':
            high_priority_actions.append(action_item)
        elif result['priority'] == 'medium':
            medium_priority_actions.append(action_item)
        else:
            monitoring_actions.append(action_item)
    
    # Sort by estimated impact
    critical_actions.sort(key=lambda x: x['estimated_impact'], reverse=True)
    high_priority_actions.sort(key=lambda x: x['estimated_impact'], reverse=True)
    
    # Build timeline-based plan
    immediate = critical_actions[:5]  # Top 5 critical items
    short_term = critical_actions[5:] + high_priority_actions[:10]  # Rest of critical + top high priority
    medium_term = high_priority_actions[10:] + medium_priority_actions[:10]
    long_term = medium_priority_actions[10:] + monitoring_actions
    
    return {
        "immediate_actions": {
            "timeframe": "0-30 days",
            "actions": immediate,
            "expected_impact": sum(a['estimated_impact'] for a in immediate),
            "description": "Critical violations and high-impact items requiring immediate attention"
        },
        "short_term_actions": {
            "timeframe": "1-3 months",
            "actions": short_term,
            "expected_impact": sum(a['estimated_impact'] for a in short_term),
            "description": "High-priority disputes and strategic removals"
        },
        "medium_term_actions": {
            "timeframe": "3-6 months",
            "actions": medium_term,
            "expected_impact": sum(a['estimated_impact'] for a in medium_term),
            "description": "Secondary disputes and optimization strategies"
        },
        "long_term_actions": {
            "timeframe": "6-12 months",
            "actions": long_term,
            "expected_impact": sum(a['estimated_impact'] for a in long_term),
            "description": "Monitoring and maintenance activities"
        },
        "total_potential_improvement": metrics['potential_points'],
        "goal_specific_recommendations": generate_goal_recommendations(user_goals, analyzed_results)
    }

def generate_goal_recommendations(user_goals, analyzed_results):
    """Generate recommendations based on specific user goals."""
    if not user_goals:
        return {}
    
    recommendations = {}
    
    if user_goals.get('auto_loan'):
        # Focus on payment history and reducing collections
        recommendations['auto_loan'] = {
            "priority_factors": ["Payment History", "Credit Mix", "Collections"],
            "target_score": 660,
            "recommended_actions": [
                "Remove all collections accounts (highest impact for auto loans)",
                "Dispute recent late payments",
                "Maintain diverse credit mix including auto trade lines"
            ]
        }
    
    if user_goals.get('mortgage'):
        # More stringent requirements
        recommendations['mortgage'] = {
            "priority_factors": ["Payment History", "Credit Utilization", "Derogatory Marks"],
            "target_score": 740,
            "recommended_actions": [
                "Remove all derogatory marks",
                "Reduce utilization below 30%",
                "Maintain 2+ years of clean payment history",
                "Keep old positive accounts open"
            ]
        }
    
    if user_goals.get('credit_card'):
        # Focus on utilization and recent behavior
        recommendations['credit_card'] = {
            "priority_factors": ["Credit Utilization", "Recent Inquiries", "Payment History"],
            "target_score": 680,
            "recommended_actions": [
                "Pay down balances to below 30% utilization",
                "Limit new credit applications",
                "Dispute unauthorized inquiries"
            ]
        }
    
    return recommendations