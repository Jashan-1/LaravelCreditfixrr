# # # violation_scanner.py
# # import json
# # import logging
# # from datetime import datetime
# # from django.db import connection
# # from concurrent.futures import ThreadPoolExecutor, as_completed
# # from itertools import cycle
# # from threading import Lock
# # from typing import Any, Dict

# # from langchain_groq import ChatGroq
# # from langchain_core.prompts import ChatPromptTemplate
# # from langchain_core.callbacks import BaseCallbackHandler
# # from langchain_core.outputs import LLMResult

# # from .utils import (
# #     GroqKeyManager,
# #     flatten_list,
# #     clean_numeric,
# #     get_inquiries_data,
# #     get_personal_info,
# #     enrich_account_data,
# #     get_account_history,
# #     STATE_ID_MAP,
# # )
# # from .models import CreditProfileSnapshot

# # logger = logging.getLogger(__name__)
# # key_manager = GroqKeyManager()

# # # Per-token pricing (USD per token) for cost calculation — aligned with letter_api/utils/summaries.py
# # MODEL_PRICING = {
# #     "openai/gpt-oss-120b": {"input": 0.15 / 1_000_000, "output": 0.75 / 1_000_000},
# #     "groq/openai/gpt-oss-120b": {"input": 0.15 / 1_000_000, "output": 0.75 / 1_000_000},
# #     "groq/openai/gpt-oss-20b": {"input": 0.10 / 1_000_000, "output": 0.50 / 1_000_000},
# # }

# # DEFAULT_MODEL = "openai/gpt-oss-120b"


# # class GroqTokenUsageCallback(BaseCallbackHandler):
# #     """Capture token usage from Groq/LangChain LLM responses for cost calculation."""

# #     def __init__(self):
# #         super().__init__()
# #         self.usage_data = {"input": 0, "output": 0, "total": 0}

# #     def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
# #         try:
# #             if hasattr(response, "llm_output") and response.llm_output:
# #                 usage = response.llm_output.get("token_usage", {})
# #                 if usage:
# #                     self.usage_data["input"] = usage.get("prompt_tokens", usage.get("input_tokens", 0))
# #                     self.usage_data["output"] = usage.get("completion_tokens", usage.get("output_tokens", 0))
# #                     self.usage_data["total"] = usage.get("total_tokens", 0)
# #             if hasattr(response, "generations") and response.generations:
# #                 for gen_list in response.generations:
# #                     for gen in gen_list:
# #                         if hasattr(gen, "message") and hasattr(gen.message, "response_metadata"):
# #                             meta = gen.message.response_metadata or {}
# #                             usage = meta.get("token_usage", meta.get("usage", {}))
# #                             if usage:
# #                                 self.usage_data["input"] = usage.get("prompt_tokens", usage.get("input_tokens", 0))
# #                                 self.usage_data["output"] = usage.get("completion_tokens", usage.get("output_tokens", 0))
# #                                 self.usage_data["total"] = usage.get("total_tokens", 0)
# #             if self.usage_data["total"] == 0 and (self.usage_data["input"] or self.usage_data["output"]):
# #                 self.usage_data["total"] = self.usage_data["input"] + self.usage_data["output"]
# #         except Exception as e:
# #             logger.debug(f"Token callback error: {e}")

# #     def get_usage(self) -> Dict[str, int]:
# #         return self.usage_data.copy()


# # def _cost_from_usage(model_name: str, input_tokens: int, output_tokens: int) -> float:
# #     """Compute USD cost from token counts using MODEL_PRICING."""
# #     key = model_name if model_name in MODEL_PRICING else DEFAULT_MODEL
# #     pricing = MODEL_PRICING.get(key, MODEL_PRICING[DEFAULT_MODEL])
# #     return (input_tokens * pricing["input"]) + (output_tokens * pricing["output"])


# # def get_llm(callbacks=None):
# #     llm = ChatGroq(
# #         model_name=DEFAULT_MODEL,
# #         api_key=key_manager.get_key(),
# #         temperature=0.05,
# #     )
# #     if callbacks:
# #         llm.callbacks = list(callbacks)
# #     return llm

# # # ────────────────────────────────────────────────
# # # VIOLATION-ONLY AGENTS (no strategy, no scoring)
# # # ────────────────────────────────────────────────

# # VIOLATION_AGENTS = {
# #     "METRO2": """
# #         ROLE: Metro-2 Format Compliance Checker
# #         TASK: Flag logical/format violations only
# #         RULES:
# #         - Balance > 0 but Payment Status = 'Paid' or 'Closed'
# #         - Date Last Active > Date Reported (implied)
# #         - Missing required Metro2 fields (account number, date opened, etc.)
# #         Return ONLY JSON:
# #         {{ "violations": ["violation string 1", "violation string 2"], "count": N }}
# #     """,
    
# #     "FCRA": """
# #         ROLE: FCRA Accuracy & Obsolescence Checker
# #         RULES:
# #         - Missing Date Opened / Account Number
# #         - Account >7 years from Date of Last Activity (calculate roughly)
# #         - Incomplete reporting (status missing, etc.)
# #         Return ONLY JSON:
# #         {{ "violations": [...], "count": N, "obsolete": true/false }}
# #     """,
    
# #     "FDCPA": """
# #         ROLE: FDCPA Collection Violation Scanner
# #         CONTEXT: is_collection = {is_collection}, is_new = {is_new}
# #         RULES:
# #         - New collection account without validation
# #         - Abusive / misleading comments
# #         Return ONLY JSON:
# #         {{"violations": [...], "count": N}}
# #     """,
    
# #     "TILA": """
# #         ROLE: TILA / FCBA Revolving Credit Checker
# #         RULES (Credit Card/Revolving only):
# #         - Missing Credit Limit
# #         - Utilization > 100% (logical error)
# #         Return ONLY JSON:
# #         {{"violations": [...], "count": N}}
# #     """,
    
# #     "FACTA": """
# #         ROLE: FACTA Truncation & Identity Protection Checker
# #         RULES:
# #         - Account number shows > last 4 digits
# #         Return ONLY JSON:
# #         {{"violations": [...], "count": N}}
# #     """,
    
# #     "ECOA": """
# #         ROLE: ECOA / Authorized User Checker
# #         RULES:
# #         - Authorized User with negative history
# #         - Discriminatory remarks (if present)
# #         Return ONLY JSON:
# #         {{"violations": [...], "count": N}}
# #     """,
    
# #     "STATE_LAWS": """
# #         ROLE: State-Specific Consumer Protection Checker
# #         CONTEXT: User is in {user_state}
# #         TASK: Flag violations under {user_state} state laws
# #         (e.g. CA - Rosenthal FDCPA, NY - debt collection rules, TX - strict timelines, etc.)
# #         Return ONLY JSON:
# #         {{"violations": [...], "count": N}}
# #     """
# # }

# # def run_violation_agent(agent_name, account_data, extra_context=None):
# #     extra_context = extra_context or {}
# #     usage_callback = GroqTokenUsageCallback()
# #     default_usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "cost": 0.0, "model": DEFAULT_MODEL}
# #     try:
# #         llm = get_llm(callbacks=[usage_callback])
# #         system_content = VIOLATION_AGENTS[agent_name].format(**extra_context)
# #         system_content += "\n\nReturn ONLY valid JSON. No explanations, no markdown."

# #         prompt = ChatPromptTemplate.from_messages([
# #             ("system", "{system_content}"),
# #             ("human", "Account: {account_json}")
# #         ])
# #         chain = prompt | llm
# #         response = chain.invoke({
# #             "system_content": system_content,
# #             "account_json": json.dumps(account_data)
# #         })
# #         text = response.content.strip()

# #         if text.startswith("```json"):
# #             text = text[7:].strip()
# #         if text.endswith("```"):
# #             text = text[:-3].strip()

# #         try:
# #             result = json.loads(text)
# #             if not isinstance(result, dict):
# #                 result = {"violations": [], "count": 0}
# #             if "violations" not in result:
# #                 result["violations"] = []
# #             result["count"] = len(result["violations"])
# #         except Exception:
# #             result = {"violations": [], "count": 0}

# #         usage = usage_callback.get_usage()
# #         input_tok = usage.get("input", 0)
# #         output_tok = usage.get("output", 0)
# #         total_tok = usage.get("total", 0) or (input_tok + output_tok)
# #         cost = _cost_from_usage(DEFAULT_MODEL, input_tok, output_tok)
# #         usage_out = {
# #             "input_tokens": input_tok,
# #             "output_tokens": output_tok,
# #             "total_tokens": total_tok,
# #             "cost": round(cost, 8),
# #             "model": DEFAULT_MODEL,
# #         }
# #         return result, usage_out
# #     except Exception as e:
# #         logger.warning(f"Agent {agent_name} failed: {e}")
# #         return {"violations": [], "count": 0}, default_usage

# # def process_account_for_violations(acct, user_state="Unknown"):
# #     """Run all violation agents on one account; aggregate token usage and cost."""
# #     violations = []
# #     is_obsolete = False
# #     agents_to_run = ["METRO2", "FCRA", "FACTA"]

# #     acct_type = str(acct.get("type", "")).lower()
# #     status = str(acct.get("status", "")).lower()

# #     if "collection" in status or "collection" in acct_type:
# #         agents_to_run.append("FDCPA")
# #     if "credit card" in acct_type or "revolving" in acct_type:
# #         agents_to_run.append("TILA")
# #     if "authorized" in str(acct.get("comments", "")).lower():
# #         agents_to_run.append("ECOA")
# #     if user_state != "Unknown":
# #         agents_to_run.append("STATE_LAWS")

# #     total_input = total_output = total_tokens = 0
# #     total_cost = 0.0
# #     model_used = DEFAULT_MODEL

# #     for agent in agents_to_run:
# #         context = {
# #             "is_collection": "collection" in status,
# #             "is_new": False,
# #             "user_state": user_state,
# #         }
# #         result, usage = run_violation_agent(agent, acct, context)
# #         total_input += usage.get("input_tokens", 0)
# #         total_output += usage.get("output_tokens", 0)
# #         total_tokens += usage.get("total_tokens", 0)
# #         total_cost += usage.get("cost", 0.0)
# #         model_used = usage.get("model", model_used)

# #         for v in result.get("violations", []):
# #             violations.append({
# #                 "source": agent,
# #                 "violation": v,
# #                 "severity": "high" if "obsolete" in v.lower() or "missing" in v.lower() else "medium",
# #             })
# #         if agent == "FCRA" and result.get("obsolete"):
# #             is_obsolete = True

# #     return {
# #         "unique_key": f"{acct['furnisher']}:{acct.get('account_number', 'N/A')}",
# #         "furnisher": acct["furnisher"],
# #         "account_type": acct.get("type", "Unknown"),
# #         "status": acct.get("status", "Unknown"),
# #         "balance": acct.get("balance", "0"),
# #         "violations": violations,
# #         "violation_count": len(violations),
# #         "is_obsolete": is_obsolete,
# #         "state_specific": any(v["source"] == "STATE_LAWS" for v in violations),
# #         "usage": {
# #             "input_tokens": total_input,
# #             "output_tokens": total_output,
# #             "total_tokens": total_tokens,
# #             "cost": round(total_cost, 8),
# #             "model": model_used,
# #         },
# #     }

# # def run_violation_flagging_pipeline(user_id, user_type):
# #     """Main lightweight violation scanning pipeline"""
# #     try:
# #         # 1. Fetch latest report (same logic as before)
# #         with connection.cursor() as c:
# #             c.execute("""
# #                 SELECT * FROM identity_i_q_s 
# #                 WHERE user_id = %s 
# #                 ORDER BY created_at DESC 
# #                 LIMIT 1
# #             """, [user_id])
# #             row = c.fetchone()
# #             if not row:
# #                 return {"error": "No credit report found for user"}
            
# #             cols = [col[0] for col in c.description]
# #             report = dict(zip(cols, row))
        
# #         # 2. Get user state
# #         user_state_name = "Unknown"
# #         if report.get('state_id'):
# #             state_id = int(report['state_id'])
# #             # Assuming you have a STATE_ID_MAP somewhere
# #             user_state_name = STATE_ID_MAP.get(state_id, "Unknown")
        
# #         # 3. Enrich accounts
# #         accounts = enrich_account_data(report)
# #         if not accounts:
# #             return {"error": "No accounts found in report"}
        
# #         # 4. Parallel violation scanning
# #         analyzed_accounts = {}
# #         total_violations = 0
# #         state_violations = 0
# #         obsolete_count = 0
# #         total_input_tokens = 0
# #         total_output_tokens = 0
# #         total_cost = 0.0
# #         model_used = DEFAULT_MODEL
# #         per_account_usage = {}

# #         with ThreadPoolExecutor(max_workers=6) as executor:
# #             futures = {}
# #             for acct in accounts:
# #                 fut = executor.submit(
# #                     process_account_for_violations,
# #                     acct,
# #                     user_state_name,
# #                 )
# #                 futures[fut] = acct.get("account_id")

# #             for future in as_completed(futures):
# #                 result = future.result()
# #                 key = result["unique_key"]
# #                 analyzed_accounts[key] = result

# #                 total_violations += result["violation_count"]
# #                 if result["state_specific"]:
# #                     state_violations += result["violation_count"]
# #                 if result["is_obsolete"]:
# #                     obsolete_count += 1

# #                 u = result.get("usage", {})
# #                 total_input_tokens += u.get("input_tokens", 0)
# #                 total_output_tokens += u.get("output_tokens", 0)
# #                 total_cost += u.get("cost", 0.0)
# #                 model_used = u.get("model", model_used)
# #                 per_account_usage[key] = u

# #         # 5. Final lightweight report (with usage_details for tokens/cost)
# #         final_snapshot = {
# #             "analysis_metadata": {
# #                 "user_id": user_id,
# #                 "analysis_date": datetime.now().isoformat(),
# #                 "version": "violations-only-v1",
# #                 "state": user_state_name,
# #             },
# #             "summary": {
# #                 "total_accounts": len(accounts),
# #                 "total_violations": total_violations,
# #                 "accounts_with_violations": len([a for a in analyzed_accounts.values() if a["violation_count"] > 0]),
# #                 "obsolete_accounts": obsolete_count,
# #                 "state_specific_violations": state_violations,
# #                 "state": user_state_name,
# #                 "high_severity_count": sum(
# #                     1 for a in analyzed_accounts.values() for v in a["violations"] if v["severity"] == "high"
# #                 ),
# #             },
# #             "accounts": analyzed_accounts,
# #             "usage_details": {
# #                 "model_used": model_used,
# #                 "totals": {
# #                     "total_input_tokens": int(total_input_tokens),
# #                     "total_output_tokens": int(total_output_tokens),
# #                     "total_tokens": int(total_input_tokens + total_output_tokens),
# #                     "total_cost_usd": f"{total_cost:.6f}",
# #                 },
# #                 "per_account_breakdown": per_account_usage,
# #             },
# #         }

# #         # 6. Save to DB
# #         try:
# #             CreditProfileSnapshot.objects.create(
# #                 user_id=user_id,
# #                 analysis_data=final_snapshot,
# #                 total_negative_items=final_snapshot["summary"]["accounts_with_violations"],
# #                 urgent_action_count=final_snapshot["summary"]["high_severity_count"],
# #                 health_score=0 # Can be calculated if needed
# #             )
# #         except Exception as db_e:
# #             logger.error(f"Failed to save snapshot to DB: {db_e}")

# #         return final_snapshot
    
# #     except Exception as e:
# #         logger.error(f"Violation pipeline failed: {e}", exc_info=True)
# #         return {"error": str(e)}





# # # improved_violation_scanner.py
# # import json
# # import logging
# # from datetime import datetime
# # from django.db import connection
# # from concurrent.futures import ThreadPoolExecutor, as_completed
# # from itertools import cycle
# # from threading import Lock
# # from typing import Any, Dict

# # from langchain_groq import ChatGroq
# # from langchain_core.prompts import ChatPromptTemplate
# # from langchain_core.callbacks import BaseCallbackHandler
# # from langchain_core.outputs import LLMResult

# # from .utils import (
# #     GroqKeyManager,
# #     flatten_list,
# #     clean_numeric,
# #     get_inquiries_data,
# #     get_personal_info,
# #     enrich_account_data,
# #     get_account_history,
# #     STATE_ID_MAP,
# # )
# # from .models import CreditProfileSnapshot

# # logger = logging.getLogger(__name__)
# # key_manager = GroqKeyManager()

# # # Per-token pricing (USD per token) for cost calculation
# # MODEL_PRICING = {
# #     "openai/gpt-oss-120b": {"input": 0.15 / 1_000_000, "output": 0.75 / 1_000_000},
# #     "groq/openai/gpt-oss-120b": {"input": 0.15 / 1_000_000, "output": 0.75 / 1_000_000},
# #     "groq/openai/gpt-oss-20b": {"input": 0.10 / 1_000_000, "output": 0.50 / 1_000_000},
# # }

# # DEFAULT_MODEL = "openai/gpt-oss-120b"


# # class GroqTokenUsageCallback(BaseCallbackHandler):
# #     """Capture token usage from Groq/LangChain LLM responses for cost calculation."""

# #     def __init__(self):
# #         super().__init__()
# #         self.usage_data = {"input": 0, "output": 0, "total": 0}

# #     def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
# #         try:
# #             if hasattr(response, "llm_output") and response.llm_output:
# #                 usage = response.llm_output.get("token_usage", {})
# #                 if usage:
# #                     self.usage_data["input"] = usage.get("prompt_tokens", usage.get("input_tokens", 0))
# #                     self.usage_data["output"] = usage.get("completion_tokens", usage.get("output_tokens", 0))
# #                     self.usage_data["total"] = usage.get("total_tokens", 0)
# #             if hasattr(response, "generations") and response.generations:
# #                 for gen_list in response.generations:
# #                     for gen in gen_list:
# #                         if hasattr(gen, "message") and hasattr(gen.message, "response_metadata"):
# #                             meta = gen.message.response_metadata or {}
# #                             usage = meta.get("token_usage", meta.get("usage", {}))
# #                             if usage:
# #                                 self.usage_data["input"] = usage.get("prompt_tokens", usage.get("input_tokens", 0))
# #                                 self.usage_data["output"] = usage.get("completion_tokens", usage.get("output_tokens", 0))
# #                                 self.usage_data["total"] = usage.get("total_tokens", 0)
# #             if self.usage_data["total"] == 0 and (self.usage_data["input"] or self.usage_data["output"]):
# #                 self.usage_data["total"] = self.usage_data["input"] + self.usage_data["output"]
# #         except Exception as e:
# #             logger.debug(f"Token callback error: {e}")

# #     def get_usage(self) -> Dict[str, int]:
# #         return self.usage_data.copy()


# # def _cost_from_usage(model_name: str, input_tokens: int, output_tokens: int) -> float:
# #     """Compute USD cost from token counts using MODEL_PRICING."""
# #     key = model_name if model_name in MODEL_PRICING else DEFAULT_MODEL
# #     pricing = MODEL_PRICING.get(key, MODEL_PRICING[DEFAULT_MODEL])
# #     return (input_tokens * pricing["input"]) + (output_tokens * pricing["output"])


# # def get_llm(callbacks=None):
# #     llm = ChatGroq(
# #         model_name=DEFAULT_MODEL,
# #         api_key=key_manager.get_key(),
# #         temperature=0.05,
# #     )
# #     if callbacks:
# #         llm.callbacks = list(callbacks)
# #     return llm

# # # ═══════════════════════════════════════════════════════════════════
# # # COMPREHENSIVE VIOLATION DETECTION AGENTS
# # # ═══════════════════════════════════════════════════════════════════

# # VIOLATION_AGENTS = {
# #     "METRO2": """
# # ROLE: Metro-2 Format Compliance Expert
# # TASK: Identify ALL Metro-2 data formatting and logical consistency violations

# # CRITICAL VIOLATIONS TO CHECK:

# # 1. REQUIRED FIELD VIOLATIONS:
# #    - Missing Account Number
# #    - Missing Date Opened
# #    - Missing Account Type designation
# #    - Missing Date of Last Activity (DOLA)
# #    - Missing Date Reported
# #    - Missing Payment Status code
# #    - Missing furnisher name/identifier

# # 2. LOGICAL CONSISTENCY VIOLATIONS:
# #    - Balance > 0 but Payment Status marked as "Paid in Full", "Closed", or "Zero Balance"
# #    - Balance = 0 but status shows "Current" or "Past Due"
# #    - Date Last Active (DOLA) is AFTER Date Reported (temporal impossibility)
# #    - Date Opened is AFTER Date Last Active
# #    - Date Reported is in the future
# #    - Payment history shows payments but no payment amount recorded
# #    - Original creditor missing for charged-off accounts
# #    - Account shows "disputed" but no dispute flag in Metro-2 format

# # 3. PAYMENT HISTORY VIOLATIONS:
# #    - Payment history pattern inconsistent with account status (e.g., shows 120+ days late but status is "Current")
# #    - 24-month payment history incomplete or shows gaps
# #    - Late payment codes (30/60/90/120) don't align with Days Past Due field
# #    - Payment Rating contradicts Payment History array

# # 4. BALANCE AND LIMIT VIOLATIONS:
# #    - Credit Limit missing for revolving accounts (credit cards, HELOCs)
# #    - High Balance missing or = 0 when current balance > 0
# #    - Scheduled Monthly Payment missing for installment loans
# #    - Balance exceeds Original Loan Amount for closed-end credit
# #    - Negative balance values

# # 5. SPECIAL REMARKS VIOLATIONS:
# #    - Account closure reason missing for closed accounts
# #    - Charge-off amount missing when status shows "Charged Off"
# #    - Settlement amount missing when marked as "Settled"
# #    - Terms Duration missing for installment loans

# # 6. FURNISHER COMPLIANCE:
# #    - Furnisher name truncated or incomplete
# #    - Portfolio type unspecified (Line of Credit, Installment, Revolving, etc.)
# #    - ECOA designator code missing or incorrect for joint/authorized accounts

# # ANALYSIS INSTRUCTIONS:
# # - Check EVERY field for presence and consistency
# # - Calculate date differences to verify temporal logic
# # - Cross-reference related fields for internal consistency
# # - Flag ANY deviation from Metro-2 formatting standards
# # - Be especially vigilant for missing required fields - these are direct violations

# # Return ONLY valid JSON in this format:
# # {{
# #     "violations": [
# #         "Specific violation description with field name and issue",
# #         ...
# #     ],
# #     "count": <number of violations>
# # }}

# # Example violations:
# # - "Missing required field: Account Number is not present"
# # - "Logical inconsistency: Balance shows $1,250 but Payment Status marked as 'Paid in Full'"
# # - "Temporal violation: Date Last Active (2024-03-15) is after Date Reported (2024-02-28)"
# # - "Required field missing: Credit Limit not provided for revolving credit account"

# # CRITICAL ADDITIONAL INSTRUCTION:
# # Beyond the specific violations listed above, you MUST also flag ANY other potential Metro-2 format violations, data quality issues, or logical inconsistencies that you identify, even if not explicitly listed. This includes:
# # - Unusual data patterns that suggest reporting errors
# # - Any field values that appear suspicious or inconsistent
# # - Missing information that would be reasonably expected
# # - Data that doesn't follow standard Metro-2 conventions
# # - Industry best practices violations

# # If you identify ANY issue that could indicate poor data quality, furnisher negligence, or potential harm to the consumer, FLAG IT with detailed explanation and reasoning.

# # Your job is to protect consumers by catching ALL data quality issues - when in doubt, FLAG IT.
# # """,
    
# #     "FCRA": """
# # ROLE: FCRA (Fair Credit Reporting Act) Compliance Expert - 15 USC §1681
# # TASK: Identify ALL accuracy, completeness, and obsolescence violations under federal law

# # CRITICAL VIOLATIONS TO CHECK:

# # 1. OBSOLETE INFORMATION (15 USC §1681c - Statute of Limitations):
# #    - Negative information (late payments, charge-offs, collections) older than 7 years from Date of First Delinquency (DOFD) or Date of Last Activity
# #    - Bankruptcies older than 10 years from date of discharge/dismissal
# #    - Chapter 13 bankruptcies older than 7 years from filing if not completed
# #    - Paid tax liens older than 7 years from date paid
# #    - Civil judgments older than 7 years OR until statute of limitations expires (whichever is longer)
# #    - Collection accounts older than 7 years from original delinquency date
# #    - Accounts currently reporting past the legal reporting period

# # 2. ACCURACY VIOLATIONS (15 USC §1681e(b) - Reasonable Procedures):
# #    - Account status inaccurate (e.g., reports "open" when actually closed)
# #    - Balance amount inaccurate or not updated monthly
# #    - Payment history contains inaccurate late payment markers
# #    - Account type misclassified
# #    - High balance or credit limit inaccurate
# #    - Account ownership incorrect (individual vs. joint vs. authorized user)
# #    - Mixed files (account belongs to different person with similar name/SSN)

# # 3. COMPLETENESS VIOLATIONS (15 USC §1681i - Duty of Accuracy):
# #    - Missing Date Opened - cannot determine account age
# #    - Missing Date of First Delinquency (DOFD) - cannot calculate obsolescence
# #    - Missing original creditor name for collection/charged-off accounts
# #    - Missing payment history or incomplete 24-month history
# #    - Missing account number (or improperly truncated)
# #    - Incomplete account details preventing verification

# # 4. RE-AGING VIOLATIONS:
# #    - Date of Last Activity artificially updated to extend reporting period
# #    - Collection agency reporting new dates that reset 7-year clock
# #    - Account showing recent activity when it should be obsolete
# #    - Sold debt re-reported with new dates

# # 5. DISPUTE HANDLING VIOLATIONS (15 USC §1681i):
# #    - Account marked as "in dispute" without proper investigation documentation
# #    - Dispute not reflected in consumer file
# #    - Frivolous dispute designation without valid basis

# # 6. PERMISSIBLE PURPOSE VIOLATIONS:
# #    - Hard inquiry without permissible purpose
# #    - Inquiry older than 2 years
# #    - Multiple inquiries for same loan application (not consolidated)

# # 7. FURNISHER RESPONSIBILITIES (15 USC §1681s-2):
# #    - Failure to update account status monthly
# #    - Failure to report account closure when requested by consumer
# #    - Reporting after notification of dispute without investigation
# #    - Continuing to report after account paid/settled without updating status

# # ANALYSIS INSTRUCTIONS:
# # - Calculate exact account age from Date Opened and Date of First Delinquency
# # - Compare Date of Last Activity to current date (use analysis date as reference)
# # - For negative accounts: DOFD + 7 years = deletion date
# # - For bankruptcies: Filing date + 10 years (Ch 7, 11) or 7 years (Ch 13)
# # - Check ALL dates against current reporting requirements
# # - Flag ANYTHING beyond statutory reporting limits
# # - Verify completeness of all required fields for accuracy verification

# # TODAY'S DATE FOR CALCULATION: {current_date}

# # Return ONLY valid JSON:
# # {{
# #     "violations": [
# #         "Specific FCRA violation with section citation and explanation",
# #         ...
# #     ],
# #     "count": <number>,
# #     "obsolete": <true if account exceeds reporting period, false otherwise>
# # }}

# # Example violations:
# # - "FCRA §1681c violation: Charge-off from 2015-03-10 exceeds 7-year reporting period (should have been deleted by 2022-03-10)"
# # - "FCRA §1681e(b) accuracy violation: Missing Date of First Delinquency prevents verification of reporting period"
# # - "FCRA §1681s-2 furnisher violation: Account balance not updated in 6+ months despite continued reporting"
# # - "FCRA §1681c(a)(5) obsolete: Paid tax lien from 2016-01-15 exceeds 7-year limit from payment date"

# # CRITICAL ADDITIONAL INSTRUCTION:
# # Beyond the specific FCRA violations listed above, you MUST also flag ANY other potential Fair Credit Reporting Act violations that you identify, even if not explicitly listed. This includes:
# # - Any accuracy issues that could mislead credit grantors
# # - Suspicious timing or patterns in reporting
# # - Information that appears stale or outdated
# # - Furnisher practices that seem negligent or harmful
# # - Data that could unfairly impact creditworthiness
# # - Emerging FCRA compliance issues

# # The FCRA requires "maximum possible accuracy" - if you identify ANY issue that could compromise accuracy, completeness, or fairness of credit reporting, FLAG IT with detailed legal reasoning.

# # Your job is to protect consumers' credit rights - when in doubt about FCRA compliance, FLAG IT.
# # """,
    
# #     "FDCPA": """
# # ROLE: FDCPA (Fair Debt Collection Practices Act) Compliance Expert - 15 USC §1692
# # TASK: Identify ALL debt collection violations and abusive practices

# # CONTEXT PROVIDED:
# # - is_collection: {is_collection}
# # - is_new: {is_new}

# # CRITICAL VIOLATIONS TO CHECK:

# # 1. VALIDATION VIOLATIONS (15 USC §1692g):
# #    - New collection account without proof of debt validation
# #    - Collection reporting without original creditor information
# #    - Missing itemization of debt (principal, fees, interest)
# #    - Collection reporting before 30-day validation period expired
# #    - Failure to provide written notice of debt within 5 days of first contact

# # 2. VERIFICATION VIOLATIONS (15 USC §1692g(b)):
# #    - Continued collection activity during dispute verification period
# #    - Reporting to credit bureaus before verification completed
# #    - Failure to obtain verification when consumer disputes debt

# # 3. STATUTE OF LIMITATIONS VIOLATIONS:
# #    - Collection on time-barred debt (beyond state SOL)
# #    - Attempting to collect on expired debt without disclosure
# #    - Reviving time-barred debt through new activity

# # 4. COMMUNICATION VIOLATIONS (15 USC §1692c, §1692d):
# #    - Abusive language in account comments/remarks
# #    - Threatening language ("legal action imminent" without actual intent)
# #    - Misleading statements about debt status
# #    - False claims of attorney involvement
# #    - Harassment through excessive reporting updates

# # 5. FALSE REPRESENTATION VIOLATIONS (15 USC §1692e):
# #    - Inflated balance (includes fees not permitted by original contract)
# #    - Misrepresentation of debt amount
# #    - False claim of government affiliation
# #    - Misleading account status (e.g., "Paid Collection" reported as "Unpaid")
# #    - Threat of action that cannot legally be taken

# # 6. UNFAIR PRACTICES VIOLATIONS (15 USC §1692f):
# #    - Collection fees not authorized by original agreement
# #    - Interest charges beyond original contract terms
# #    - Attempting to collect amounts not owed

# # 7. ACCOUNT-LEVEL RED FLAGS:
# #    - Collection account lacks original creditor name
# #    - Collection balance exceeds original debt amount significantly
# #    - Multiple collection agencies reporting same debt
# #    - Debt sold multiple times with each sale reporting separately
# #    - "Zombie debt" (paid/settled but re-sold and re-reported)

# # 8. MEDICAL DEBT SPECIAL RULES:
# #    - Medical collection reporting before 180-day grace period
# #    - Medical debt under $500 (protected under recent rules)
# #    - Paid medical collections still reporting (should be removed immediately)

# # ANALYSIS INSTRUCTIONS:
# # - Focus on collection accounts (status contains "collection" or type indicates collection)
# # - Check comments/remarks for abusive or threatening language
# # - Verify original creditor is listed for ALL collection accounts
# # - Look for balance inflation (compare to original debt if available)
# # - Check for multiple agencies reporting same debt
# # - Verify validation documentation implied by reporting
# # - Flag ANY misleading or false statements

# # Return ONLY valid JSON:
# # {{
# #     "violations": [
# #         "Specific FDCPA violation with section citation",
# #         ...
# #     ],
# #     "count": <number>
# # }}

# # Example violations:
# # - "FDCPA §1692g violation: Collection account lacks original creditor information, preventing debt validation"
# # - "FDCPA §1692e false representation: Collection balance ($2,850) exceeds stated original debt ($1,500) by >90%, suggesting unauthorized fees"
# # - "FDCPA §1692f unfair practice: Medical collection under $500 should not be reported per FCRA amendments"
# # - "FDCPA §1692d harassment: Account remarks contain threatening language ('LEGAL ACTION PENDING')"

# # CRITICAL ADDITIONAL INSTRUCTION:
# # Beyond the specific FDCPA violations listed above, you MUST also flag ANY other potential Fair Debt Collection Practices Act violations or abusive collection practices that you identify, even if not explicitly listed. This includes:
# # - Any language or practice that seems threatening, harassing, or misleading
# # - Suspicious debt amounts or fee structures
# # - Collection tactics that appear unfair or deceptive
# # - Violations of consumer rights to validation and verification
# # - Practices that exploit vulnerable consumers
# # - Emerging debt collection compliance issues

# # The FDCPA protects consumers from abusive debt collectors - if you identify ANY collection practice that seems unfair, deceptive, harassing, or violates consumer rights, FLAG IT with detailed explanation.

# # Your job is to protect consumers from collection abuse - when in doubt about collector conduct, FLAG IT.
# # """,
    
# #     "TILA": """
# # ROLE: TILA (Truth in Lending Act) & FCBA (Fair Credit Billing Act) Compliance Expert - 15 USC §1601+
# # TASK: Identify ALL lending disclosure and revolving credit violations

# # CRITICAL VIOLATIONS TO CHECK:

# # 1. CREDIT LIMIT VIOLATIONS (Regulation Z - 12 CFR §1026.5):
# #    - Missing Credit Limit on revolving credit accounts (REQUIRED for credit cards, HELOCs)
# #    - Credit Limit = 0 or null on open revolving accounts
# #    - Over-limit reporting without proper disclosure
# #    - Credit limit changes not properly reported

# # 2. UTILIZATION AND BALANCE VIOLATIONS:
# #    - Balance exceeds Credit Limit (>100% utilization = logical error OR over-limit violation)
# #    - Utilization calculation impossible due to missing limit
# #    - Available credit inaccurate or missing
# #    - Negative credit limit values

# # 3. APR AND INTEREST VIOLATIONS (15 USC §1637 - Open-End Credit):
# #    - Missing APR disclosure for revolving accounts
# #    - Variable rate accounts without rate disclosure
# #    - Penalty APR applied without proper notice
# #    - Interest charges inconsistent with stated APR

# # 4. BILLING ERROR VIOLATIONS (FCBA - 15 USC §1666):
# #    - Unauthorized charges reflected in balance
# #    - Computational errors in balance calculation
# #    - Payments/credits not properly applied to balance
# #    - Charges for goods/services not delivered

# # 5. PERIODIC STATEMENT VIOLATIONS (12 CFR §1026.7):
# #    - Missing minimum payment calculation
# #    - Missing payment due date
# #    - Missing new balance vs. previous balance
# #    - Missing total fees charged in period
# #    - Grace period not properly disclosed

# # 6. PAYMENT APPLICATION VIOLATIONS:
# #    - Payments not applied in consumer's favor
# #    - High-interest balance not paid down first
# #    - Payment allocation violates CARD Act rules

# # 7. CASH ADVANCE AND FEE VIOLATIONS:
# #    - Cash advance limits exceed total credit limit
# #    - Undisclosed cash advance fees
# #    - Balance transfer fees not properly disclosed

# # 8. CREDIT CARD ACT VIOLATIONS (2009 CARD Act):
# #    - Over-limit fees charged without opt-in
# #    - Penalty fees exceed regulatory limits ($30 first/$41 subsequent)
# #    - Rate increases without proper notice
# #    - Payment allocation violations

# # 9. HOME EQUITY LINE OF CREDIT (HELOC) SPECIFIC:
# #    - Missing draw period end date
# #    - Missing repayment terms
# #    - Balloon payment not disclosed
# #    - Variable rate without index disclosure

# # ANALYSIS INSTRUCTIONS:
# # - ONLY analyze revolving credit accounts (credit cards, HELOCs, lines of credit)
# # - Credit Limit is REQUIRED - its absence is an automatic violation
# # - Calculate utilization: (Current Balance / Credit Limit) × 100
# # - Flag ANY utilization >100% as critical error
# # - Check for proper disclosure of all required elements
# # - Verify payment terms and fee structures

# # Return ONLY valid JSON:
# # {{
# #     "violations": [
# #         "Specific TILA/FCBA violation with regulation citation",
# #         ...
# #     ],
# #     "count": <number>
# # }}

# # Example violations:
# # - "TILA Regulation Z §1026.5 violation: Credit Limit missing for revolving credit account (REQUIRED field)"
# # - "FCBA logical error: Balance ($3,500) exceeds Credit Limit ($3,000), indicating 116% utilization or over-limit violation"
# # - "CARD Act violation: Utilization >100% suggests undisclosed over-limit fees or improper balance calculation"
# # - "TILA disclosure violation: Missing APR on open revolving credit account"

# # CRITICAL ADDITIONAL INSTRUCTION:
# # Beyond the specific TILA/FCBA violations listed above, you MUST also flag ANY other potential Truth in Lending Act or Fair Credit Billing Act violations that you identify, even if not explicitly listed. This includes:
# # - Any missing disclosures that consumers have a right to see
# # - Suspicious interest charges, fees, or payment calculations
# # - Practices that appear to violate consumer lending protections
# # - Billing errors or computational inconsistencies
# # - Violations of credit card consumer protections
# # - Emerging TILA/FCBA compliance issues

# # TILA requires full transparency in lending - if you identify ANY disclosure violation, hidden fee, billing error, or practice that could mislead consumers about credit terms, FLAG IT with detailed regulatory reasoning.

# # Your job is to ensure lending transparency - when in doubt about disclosure compliance, FLAG IT.
# # """,
    
# #     "FACTA": """
# # ROLE: FACTA (Fair and Accurate Credit Transactions Act) Identity Protection Expert - Public Law 108-159
# # TASK: Identify ALL identity theft protection and information security violations

# # CRITICAL VIOLATIONS TO CHECK:

# # 1. ACCOUNT NUMBER TRUNCATION VIOLATIONS (FACTA §113):
# #    - Account number displays MORE than last 4 digits
# #    - Full account number visible (e.g., "4532123456789876" instead of "****9876")
# #    - Partial account number showing more than 4 digits (e.g., "****6789876")
# #    - Expiration date displayed along with >4 digits of account number
# #    - Credit card number not properly truncated on consumer report

# # 2. SOCIAL SECURITY NUMBER VIOLATIONS (FACTA §111):
# #    - Full SSN or more than last 4 digits visible
# #    - SSN printed on consumer-facing credit documents
# #    - SSN truncation not implemented (should show XXX-XX-1234)

# # 3. FRAUD ALERT VIOLATIONS (FACTA §112):
# #    - Active fraud alert not displayed on report
# #    - Fraud alert expired but still showing
# #    - Fraud alert details missing or incomplete
# #    - Initial fraud alert (90 days) vs. extended (7 years) not properly designated

# # 4. SECURITY FREEZE VIOLATIONS (FACTA §115):
# #    - Security freeze not properly reflected in report
# #    - New accounts opened despite active freeze
# #    - Freeze not lifted within required timeframe

# # 5. IDENTITY THEFT REPORT VIOLATIONS (FACTA §605B):
# #    - Fraudulent accounts not marked as "disputed" or "victim of identity theft"
# #    - Identity theft accounts not blocked from reporting
# #    - ID theft victim statement missing from report

# # 6. INFORMATION ACCURACY FOR IDENTITY THEFT (FACTA §605A & §605B):
# #    - Account opened with stolen identity still reporting
# #    - Fraudulent charges included in balance
# #    - No indication of fraud investigation

# # 7. FREE CREDIT REPORT VIOLATIONS (FACTA §211):
# #    - Required disclosures missing from report header
# #    - Consumer rights statement incomplete

# # 8. ADDRESS DISCREPANCY VIOLATIONS (FACTA §114):
# #    - Multiple address alerts without proper notice
# #    - Address changes not flagged for verification

# # 9. RISK-BASED PRICING VIOLATIONS (FACTA §311):
# #    - Adverse action notice required but not indicated

# # 10. DISPOSAL RULE VIOLATIONS (FACTA §216):
# #     - Sensitive information not properly redacted
# #     - Consumer information visible beyond need

# # ANALYSIS INSTRUCTIONS:
# # - CHECK EVERY ACCOUNT NUMBER for proper truncation
# # - Count exact number of digits visible in account numbers
# # - Proper format: Last 4 digits only (e.g., "****1234" or "XXXX-XXXX-XXXX-1234")
# # - Any account number showing >4 consecutive digits is a violation
# # - Check for SSN exposure (should be XXX-XX-XXXX with only last 4 visible)
# # - Verify fraud alerts and security freeze status if present
# # - Look for identity theft indicators and proper flagging

# # Return ONLY valid JSON:
# # {{
# #     "violations": [
# #         "Specific FACTA violation with section citation",
# #         ...
# #     ],
# #     "count": <number>
# # }}

# # Example violations:
# # - "FACTA §113 truncation violation: Account number displays 8 digits (****56781234) instead of required 4 digits maximum"
# # - "FACTA §113 PII exposure: Full account number visible (1234-5678-9012-3456), should display only ****3456"
# # - "FACTA §112 fraud alert missing: Account opened after fraud alert date but alert not reflected on account"
# # - "FACTA §605B identity theft: Account flagged as fraudulent but still reporting negative information"

# # CRITICAL ADDITIONAL INSTRUCTION:
# # Beyond the specific FACTA violations listed above, you MUST also flag ANY other potential Fair and Accurate Credit Transactions Act violations or identity theft risks that you identify, even if not explicitly listed. This includes:
# # - Any personally identifiable information (PII) that appears exposed or improperly displayed
# # - Security risks that could lead to identity theft
# # - Missing identity protection features
# # - Suspicious account patterns that suggest fraud
# # - Violations of consumer identity theft protections
# # - Emerging FACTA compliance or security issues

# # FACTA protects consumers from identity theft - if you identify ANY information exposure, security risk, missing protection, or practice that could enable fraud or identity theft, FLAG IT with detailed explanation.

# # Your job is to protect consumer identity and privacy - when in doubt about PII security, FLAG IT.
# # """,
    
# #     "ECOA": """
# # ROLE: ECOA (Equal Credit Opportunity Act) & Regulation B Compliance Expert - 15 USC §1691
# # TASK: Identify ALL discrimination and authorized user violations

# # CRITICAL VIOLATIONS TO CHECK:

# # 1. AUTHORIZED USER VIOLATIONS (Regulation B - 12 CFR §1002.10):
# #    - Authorized user account showing negative payment history on AU's report
# #    - AU held responsible for primary account holder's missed payments
# #    - AU listed as joint account holder when they only have authorized status
# #    - Negative information from authorized accounts (AU has no contractual obligation)
# #    - Collection activity against AU for primary cardholder's debt
# #    - Closed authorized account still showing as open
# #    - Derogatory marks from AU account affecting AU's creditworthiness

# # 2. SPOUSAL ACCOUNT VIOLATIONS (Regulation B - 12 CFR §1002.7(d)):
# #    - Accounts opened before marriage showing only one spouse's payment history
# #    - Failure to report positive payment history to both spouses on joint accounts
# #    - Negative information reported to non-liable spouse

# # 3. DIVORCE-RELATED VIOLATIONS:
# #    - Joint account closed at divorce but still reporting on both parties
# #    - One spouse's missed payments after divorce attributed to other spouse
# #    - Account responsibility not properly updated after divorce decree
# #    - Closed account not reflecting court-ordered responsibility changes

# # 4. DISCRIMINATION IN REPORTING (15 USC §1691):
# #    - Discriminatory language in account comments/remarks
# #    - Different reporting standards based on protected class
# #    - Account terms described using discriminatory terms
# #    - Remarks containing references to: race, color, religion, national origin, sex, marital status, age, receipt of public assistance

# # 5. MARITAL STATUS VIOLATIONS:
# #    - Account requires co-signer based solely on marital status
# #    - Terms or reporting varies based on marriage/divorce status
# #    - Community property state rules not properly applied

# # 6. ADVERSE ACTION VIOLATIONS (Regulation B - 12 CFR §1002.9):
# #    - Account closure or adverse terms without proper notice
# #    - Required ECOA designator code missing or incorrect
# #    - Credit denial based on protected characteristics

# # 7. ACCOUNT DESIGNATOR CODE VIOLATIONS:
# #    - Individual account mismarked as joint
# #    - Joint account mismarked as individual
# #    - Authorized user mismarked as co-signer/joint
# #    - Missing ECOA code (I=Individual, J=Joint, A=Authorized User, T=Terminated, M=Maker, C=Co-signer)

# # 8. PROTECTED CLASS INFORMATION:
# #    - Comments/remarks contain prohibited bases for discrimination
# #    - References to childbearing/birth control plans
# #    - References to spouse's employment/income when not applicable
# #    - Age discrimination indicators

# # ANALYSIS INSTRUCTIONS:
# # - CAREFULLY review account ownership designation (Individual/Joint/Authorized User)
# # - IF account shows "Authorized User" status, check if ANY negative information is present
# # - Authorized Users have NO liability for account - negative reporting is a violation
# # - Check account comments/remarks for ANY discriminatory language or references
# # - Verify ECOA designator codes are accurate and properly assigned
# # - Look for split reporting issues in joint accounts after divorce
# # - Flag any language mentioning protected classes

# # Return ONLY valid JSON:
# # {{
# #     "violations": [
# #         "Specific ECOA/Regulation B violation with citation",
# #         ...
# #     ],
# #     "count": <number>
# # }}

# # Example violations:
# # - "ECOA §1002.10 violation: Authorized User account shows 3 late payments - AUs cannot be held liable for primary cardholder's payment history"
# # - "Regulation B §1002.7(d) spousal violation: Joint account negative history appears on non-liable spouse's report after divorce"
# # - "ECOA discrimination: Account comments contain marital status reference ('DIVORCED DEBTOR') which is prohibited"
# # - "ECOA designator violation: Account marked as 'Individual' but comments indicate joint liability, creating reporting confusion"

# # CRITICAL ADDITIONAL INSTRUCTION:
# # Beyond the specific ECOA violations listed above, you MUST also flag ANY other potential Equal Credit Opportunity Act violations or discriminatory practices that you identify, even if not explicitly listed. This includes:
# # - Any language that references or suggests discrimination based on protected classes
# # - Account ownership or liability issues that seem unfair or incorrect
# # - Reporting practices that disadvantage certain groups
# # - Violations of consumer credit rights based on status or characteristics
# # - Practices that appear discriminatory even if subtle
# # - Emerging ECOA compliance or fairness issues

# # ECOA prohibits credit discrimination - if you identify ANY practice, language, or reporting that could constitute discrimination, wrongful liability, or unfair treatment based on protected characteristics, FLAG IT with detailed legal reasoning.

# # Your job is to protect consumers from discrimination - when in doubt about fairness or equal treatment, FLAG IT.
# # """,
    
# #     "STATE_LAWS": """
# # ROLE: State-Specific Consumer Protection Law Expert
# # CONTEXT: User resides in {user_state}
# # TASK: Identify violations under {user_state} state consumer protection laws

# # STATE-SPECIFIC VIOLATIONS TO CHECK BY STATE:

# # CALIFORNIA (Rosenthal FDCPA, CCRAA, Song-Beverly Act):
# # - Rosenthal FDCPA violations (CA Civil Code §1788+): CA extends FDCPA to original creditors
# # - Collection on debt beyond CA 4-year statute of limitations
# # - Credit reporting beyond 7-year FCRA limits (CA follows federal but has stricter enforcement)
# # - Missing "California Resident Rights" disclosure
# # - Medical debt reporting violations (CA has stricter rules than federal)
# # - Student loan debt collection violations (CA Education Code protections)
# # - Failure to provide Spanish language notices when required

# # NEW YORK (NY FDCPA, NY Banking Law):
# # - Debt collection beyond NY 6-year statute of limitations (longer than many states)
# # - Interest charges beyond legal maximum (16% for most consumer debt, 25% for loans <$250k)
# # - Unauthorized fees under NY Banking Law
# # - Missing NY-required debt validation language
# # - Payday loan violations (payday loans largely prohibited in NY)
# # - Judgment reporting beyond 20-year NY limit

# # TEXAS (TX Finance Code, TX Debt Collection Act):
# # - Collection on debt beyond TX 4-year statute of limitations (very strict)
# # - Medical debt reporting under $500 (TX law protects low-balance medical debt)
# # - Property tax lien violations (TX has unique rules)
# # - Home equity loan violations (TX Constitution Article XVI limits)
# # - Missing required TX debt collection notices
# # - Unauthorized debt collection contact methods

# # FLORIDA (FL Consumer Collection Practices Act, FL Statutes):
# # - Collection beyond FL 5-year statute of limitations
# # - Interest rates exceeding FL usury limits (18% on loans >$500k, 25% on loans ≤$500k)
# # - Homestead exemption violations (FL Constitution Article X)
# # - Medical debt collection violations (FL patient billing protections)
# # - Bad check collection violations

# # ILLINOIS (IL Collection Agency Act, IL Consumer Fraud Act):
# # - Collection beyond IL 10-year judgment limit
# # - Debt buyer must be licensed in IL
# # - Required IL-specific debt validation notices missing
# # - Medical debt reporting violations (stricter than federal)
# # - Wage garnishment violations (IL limits to 15% of gross wages)

# # NORTH CAROLINA (NC Debt Collection Act):
# # - Collection beyond NC 3-year statute of limitations (shortest in US)
# # - Interest rate violations (NC has strict usury laws, 8% legal rate, 16% contract rate)
# # - Medical debt protections
# # - Required NC-specific language missing

# # MASSACHUSETTS (MA Debt Collection Regulations, 940 CMR 7.00):
# # - Debt validation timing violations (MA requires 30 days)
# # - Interest rate cap violations (12% for loans <$6k)
# # - Medical debt reporting (MA has strong protections)
# # - Student loan collection violations (MA has borrower protections)

# # PENNSYLVANIA (PA Fair Credit Extension Uniformity Act):
# # - Collection beyond PA 4-year statute of limitations
# # - Interest rate violations (6% legal rate, 24% max under FCEU)
# # - Judgment lien reporting violations

# # OHIO (OH Consumer Sales Practices Act):
# # - Collection beyond OH 6-year statute of limitations (15 years for judgments)
# # - Interest violations (10% max on written contracts, 8% on oral)
# # - Debt buyer licensing violations

# # WASHINGTON (WA Collection Agency Act):
# # - Collection beyond WA 6-year statute of limitations (10 years for judgments)
# # - Required WA-specific debt validation language missing
# # - Interest rate violations (12% for consumer loans, 4% for judgments)
# # - Medical debt protections

# # ADDITIONAL STATE-SPECIFIC ISSUES (All States):
# # - Statute of Limitations: Check state SOL for contract debt
# # - Interest Rate Caps: Verify compliance with state usury laws
# # - Community Property States (AZ, CA, ID, LA, NV, NM, TX, WA, WI): Joint debt rules
# # - Homestead Exemptions: Varies significantly by state
# # - Wage Garnishment Limits: State-specific protections
# # - Medical Debt Rules: Many states have special protections
# # - Student Loan Protections: Growing state-level protections

# # ANALYSIS INSTRUCTIONS:
# # - Focus on {user_state}-specific laws and protections
# # - Check statute of limitations for {user_state}
# # - Verify interest rates comply with {user_state} usury laws
# # - Look for {user_state}-required notices and disclosures
# # - Flag any violations of {user_state} consumer protection statutes
# # - Consider unique {user_state} rules (e.g., TX homestead, CA Rosenthal FDCPA)

# # Return ONLY valid JSON:
# # {{
# #     "violations": [
# #         "Specific state law violation with statute citation",
# #         ...
# #     ],
# #     "count": <number>
# # }}

# # Example violations (CA example):
# # - "CA Rosenthal FDCPA (CA Civ. Code §1788.17): Original creditor engaging in collection practices prohibited under FDCPA (CA extends FDCPA to original creditors)"
# # - "CA 4-year SOL violation: Collection account from 2018 exceeds California statute of limitations for contract debt"
# # - "CA medical debt: Medical collection reporting violates CA stricter-than-federal medical debt protections"

# # Example violations (TX example):
# # - "TX Finance Code §392.001: Collection on debt from 2019 violates Texas 4-year statute of limitations"
# # - "TX medical debt protection: Medical debt under $500 should not be reported under Texas law"

# # Example violations (NY example):
# # - "NY CPLR §213: Collection activity on debt from 2017 violates NY 6-year statute of limitations"
# # - "NY Banking Law §14-a: Interest rate of 28% exceeds New York's legal maximum of 16% for consumer debt"

# # CRITICAL ADDITIONAL INSTRUCTION:
# # Beyond the specific state law violations listed above, you MUST also flag ANY other potential violations of {user_state} consumer protection laws that you identify, even if not explicitly listed. This includes:
# # - Any practice that violates {user_state} statutes, regulations, or case law
# # - Violations of {user_state} Attorney General guidance or enforcement priorities
# # - Emerging state consumer protection issues in {user_state}
# # - Industry practices prohibited in {user_state} even if allowed elsewhere
# # - {user_state}-specific protections for vulnerable populations
# # - Local ordinances or municipal consumer protection rules

# # State laws often provide STRONGER protections than federal law - if you identify ANY practice that could violate {user_state} consumer protection statutes, common law, or public policy, FLAG IT with specific state law citation and reasoning.

# # Your job is to ensure {user_state} law compliance - when in doubt about state-specific protections, FLAG IT.
# # """
# # }

# # def run_violation_agent(agent_name, account_data, extra_context=None):
# #     """Run a single violation detection agent on an account"""
# #     extra_context = extra_context or {}
    
# #     # Add current date to context for FCRA obsolescence calculations
# #     if 'current_date' not in extra_context:
# #         extra_context['current_date'] = datetime.now().strftime('%Y-%m-%d')
    
# #     usage_callback = GroqTokenUsageCallback()
# #     default_usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "cost": 0.0, "model": DEFAULT_MODEL}
# #     try:
# #         llm = get_llm(callbacks=[usage_callback])
# #         system_content = VIOLATION_AGENTS[agent_name].format(**extra_context)
# #         system_content += "\n\nCRITICAL: Return ONLY valid JSON. No markdown, no code blocks, no explanations. Just the JSON object."

# #         prompt = ChatPromptTemplate.from_messages([
# #             ("system", "{system_content}"),
# #             ("human", "Analyze this account data thoroughly and flag ALL violations:\n\n{account_json}")
# #         ])
# #         chain = prompt | llm
# #         response = chain.invoke({
# #             "system_content": system_content,
# #             "account_json": json.dumps(account_data, indent=2)
# #         })
# #         text = response.content.strip()

# #         # Clean JSON from markdown code blocks
# #         if text.startswith("```json"):
# #             text = text[7:].strip()
# #         if text.startswith("```"):
# #             text = text[3:].strip()
# #         if text.endswith("```"):
# #             text = text[:-3].strip()

# #         try:
# #             result = json.loads(text)
# #             if not isinstance(result, dict):
# #                 result = {"violations": [], "count": 0}
# #             if "violations" not in result:
# #                 result["violations"] = []
# #             result["count"] = len(result["violations"])
# #         except Exception as e:
# #             logger.warning(f"JSON parse error in {agent_name}: {e}, raw: {text[:200]}")
# #             result = {"violations": [], "count": 0}

# #         usage = usage_callback.get_usage()
# #         input_tok = usage.get("input", 0)
# #         output_tok = usage.get("output", 0)
# #         total_tok = usage.get("total", 0) or (input_tok + output_tok)
# #         cost = _cost_from_usage(DEFAULT_MODEL, input_tok, output_tok)
# #         usage_out = {
# #             "input_tokens": input_tok,
# #             "output_tokens": output_tok,
# #             "total_tokens": total_tok,
# #             "cost": round(cost, 8),
# #             "model": DEFAULT_MODEL,
# #         }
# #         return result, usage_out
# #     except Exception as e:
# #         logger.warning(f"Agent {agent_name} failed: {e}")
# #         return {"violations": [], "count": 0}, default_usage

# # def process_account_for_violations(acct, user_state="Unknown"):
# #     """Run all applicable violation agents on a single account"""
# #     violations = []
# #     is_obsolete = False
    
# #     # Determine which agents to run based on account characteristics
# #     agents_to_run = ["METRO2", "FCRA", "FACTA"]  # Always run these core agents
    
# #     acct_type = str(acct.get("type", "")).lower()
# #     status = str(acct.get("status", "")).lower()
# #     comments = str(acct.get("comments", "")).lower()
    
# #     # FDCPA for collection accounts
# #     if "collection" in status or "collection" in acct_type or "charged" in status:
# #         agents_to_run.append("FDCPA")
    
# #     # TILA for revolving credit
# #     if any(keyword in acct_type for keyword in ["credit card", "revolving", "line of credit", "heloc"]):
# #         agents_to_run.append("TILA")
    
# #     # ECOA for authorized user or joint accounts
# #     if any(keyword in comments for keyword in ["authorized", "joint", "co-signer", "spouse"]):
# #         agents_to_run.append("ECOA")
    
# #     # State laws if state is known
# #     if user_state != "Unknown":
# #         agents_to_run.append("STATE_LAWS")
    
# #     total_input = total_output = total_tokens = 0
# #     total_cost = 0.0
# #     model_used = DEFAULT_MODEL

# #     # Run each agent
# #     for agent in agents_to_run:
# #         context = {
# #             "is_collection": "collection" in status or "collection" in acct_type,
# #             "is_new": False,  # Could be enhanced to check account age
# #             "user_state": user_state,
# #             "current_date": datetime.now().strftime('%Y-%m-%d'),
# #         }
# #         result, usage = run_violation_agent(agent, acct, context)
        
# #         # Aggregate token usage
# #         total_input += usage.get("input_tokens", 0)
# #         total_output += usage.get("output_tokens", 0)
# #         total_tokens += usage.get("total_tokens", 0)
# #         total_cost += usage.get("cost", 0.0)
# #         model_used = usage.get("model", model_used)

# #         # Process violations
# #         for v in result.get("violations", []):
# #             # Determine severity based on content
# #             severity = "medium"
# #             v_lower = v.lower()
# #             if any(keyword in v_lower for keyword in ["obsolete", "§1681c", "7-year", "10-year", "expired"]):
# #                 severity = "high"
# #             elif any(keyword in v_lower for keyword in ["missing", "required field", "validation", "fdcpa"]):
# #                 severity = "high"
# #             elif any(keyword in v_lower for keyword in ["disclosure", "truncation", "identity theft"]):
# #                 severity = "high"
            
# #             violations.append({
# #                 "source": agent,
# #                 "violation": v,
# #                 "severity": severity,
# #             })
        
# #         # Check obsolescence flag from FCRA agent
# #         if agent == "FCRA" and result.get("obsolete"):
# #             is_obsolete = True

# #     return {
# #         "unique_key": f"{acct['furnisher']}:{acct.get('account_number', 'N/A')}",
# #         "furnisher": acct["furnisher"],
# #         "account_type": acct.get("type", "Unknown"),
# #         "status": acct.get("status", "Unknown"),
# #         "balance": acct.get("balance", "0"),
# #         "violations": violations,
# #         "violation_count": len(violations),
# #         "is_obsolete": is_obsolete,
# #         "state_specific": any(v["source"] == "STATE_LAWS" for v in violations),
# #         "usage": {
# #             "input_tokens": total_input,
# #             "output_tokens": total_output,
# #             "total_tokens": total_tokens,
# #             "cost": round(total_cost, 8),
# #             "model": model_used,
# #         },
# #     }

# # def run_violation_flagging_pipeline(user_id, user_type):
# #     """Main comprehensive violation scanning pipeline"""
# #     try:
# #         # 1. Fetch latest credit report
# #         with connection.cursor() as c:
# #             c.execute("""
# #                 SELECT * FROM identity_i_q_s 
# #                 WHERE user_id = %s 
# #                 ORDER BY created_at DESC 
# #                 LIMIT 1
# #             """, [user_id])
# #             row = c.fetchone()
# #             if not row:
# #                 return {"error": "No credit report found for user"}
            
# #             cols = [col[0] for col in c.description]
# #             report = dict(zip(cols, row))
        
# #         # 2. Determine user state for state-specific law checks
# #         user_state_name = "Unknown"
# #         if report.get('state_id'):
# #             state_id = int(report['state_id'])
# #             user_state_name = STATE_ID_MAP.get(state_id, "Unknown")
        
# #         # 3. Enrich accounts with full data
# #         accounts = enrich_account_data(report)
# #         if not accounts:
# #             return {"error": "No accounts found in report"}
        
# #         logger.info(f"Processing {len(accounts)} accounts for user {user_id} in state {user_state_name}")
        
# #         # 4. Parallel violation scanning for efficiency
# #         analyzed_accounts = {}
# #         total_violations = 0
# #         state_violations = 0
# #         obsolete_count = 0
# #         total_input_tokens = 0
# #         total_output_tokens = 0
# #         total_cost = 0.0
# #         model_used = DEFAULT_MODEL
# #         per_account_usage = {}

# #         with ThreadPoolExecutor(max_workers=6) as executor:
# #             futures = {}
# #             for acct in accounts:
# #                 fut = executor.submit(
# #                     process_account_for_violations,
# #                     acct,
# #                     user_state_name,
# #                 )
# #                 futures[fut] = acct.get("account_id")

# #             for future in as_completed(futures):
# #                 result = future.result()
# #                 key = result["unique_key"]
# #                 analyzed_accounts[key] = result

# #                 total_violations += result["violation_count"]
# #                 if result["state_specific"]:
# #                     state_violations += result["violation_count"]
# #                 if result["is_obsolete"]:
# #                     obsolete_count += 1

# #                 u = result.get("usage", {})
# #                 total_input_tokens += u.get("input_tokens", 0)
# #                 total_output_tokens += u.get("output_tokens", 0)
# #                 total_cost += u.get("cost", 0.0)
# #                 model_used = u.get("model", model_used)
# #                 per_account_usage[key] = u

# #         # 5. Generate comprehensive final report
# #         final_snapshot = {
# #             "analysis_metadata": {
# #                 "user_id": user_id,
# #                 "analysis_date": datetime.now().isoformat(),
# #                 "version": "comprehensive-violations-v2",
# #                 "state": user_state_name,
# #                 "agents_used": ["METRO2", "FCRA", "FDCPA", "TILA", "FACTA", "ECOA", "STATE_LAWS"],
# #             },
# #             "summary": {
# #                 "total_accounts": len(accounts),
# #                 "total_violations": total_violations,
# #                 "accounts_with_violations": len([a for a in analyzed_accounts.values() if a["violation_count"] > 0]),
# #                 "obsolete_accounts": obsolete_count,
# #                 "state_specific_violations": state_violations,
# #                 "state": user_state_name,
# #                 "high_severity_count": sum(
# #                     1 for a in analyzed_accounts.values() for v in a["violations"] if v["severity"] == "high"
# #                 ),
# #                 "medium_severity_count": sum(
# #                     1 for a in analyzed_accounts.values() for v in a["violations"] if v["severity"] == "medium"
# #                 ),
# #             },
# #             "accounts": analyzed_accounts,
# #             "usage_details": {
# #                 "model_used": model_used,
# #                 "totals": {
# #                     "total_input_tokens": int(total_input_tokens),
# #                     "total_output_tokens": int(total_output_tokens),
# #                     "total_tokens": int(total_input_tokens + total_output_tokens),
# #                     "total_cost_usd": f"{total_cost:.6f}",
# #                 },
# #                 "per_account_breakdown": per_account_usage,
# #             },
# #         }

# #         # 6. Save to database
# #         try:
# #             CreditProfileSnapshot.objects.create(
# #                 user_id=user_id,
# #                 analysis_data=final_snapshot,
# #                 total_negative_items=final_snapshot["summary"]["accounts_with_violations"],
# #                 urgent_action_count=final_snapshot["summary"]["high_severity_count"],
# #                 health_score=0  # Can be calculated based on violations
# #             )
# #             logger.info(f"Saved snapshot for user {user_id}: {total_violations} violations found")
# #         except Exception as db_e:
# #             logger.error(f"Failed to save snapshot to DB: {db_e}")

# #         return final_snapshot
    
# #     except Exception as e:
# #         logger.error(f"Violation pipeline failed for user {user_id}: {e}", exc_info=True)
# #         return {"error": str(e)}




# # efficient_violation_scanner.py - Groq Native Structured Outputs Version
# import json
# import logging
# from datetime import datetime
# from django.db import connection
# from concurrent.futures import ThreadPoolExecutor, as_completed
# from typing import Any, Dict, List, Optional
# from pydantic import BaseModel, Field
# from groq import Groq

# from .utils import (
#     GroqKeyManager,
#     enrich_account_data,
#     get_inquiries_data,
#     get_public_records_data,
#     get_credit_scores_data,
#     STATE_ID_MAP,
# )
# from .models import CreditProfileSnapshot

# logger = logging.getLogger(__name__)
# key_manager = GroqKeyManager()

# MODEL_PRICING = {
#     "openai/gpt-oss-120b": {"input": 0.15 / 1_000_000, "output": 0.75 / 1_000_000},
#     "openai/gpt-oss-20b": {"input": 0.10 / 1_000_000, "output": 0.50 / 1_000_000},
# }

# DEFAULT_MODEL = "openai/gpt-oss-120b"


# # ═══════════════════════════════════════════════════════════════════
# # PYDANTIC MODELS FOR STRICT JSON SCHEMA ENFORCEMENT
# # ═══════════════════════════════════════════════════════════════════

# class Violation(BaseModel):
#     """A single credit report violation with legal citation."""
#     law: str = Field(
#         description="The law violated. Use exact names: FCRA, FDCPA, TILA, FACTA, ECOA, METRO2, or state name (e.g., 'California', 'Texas')"
#     )
#     section: str = Field(
#         description="Exact legal citation. Examples: 'FCRA §1681c', 'FDCPA §1692g', '15 USC §1681e(b)', '12 CFR §1026.5', 'CA Civ. Code §1788.17', 'TX Fin. Code §392.001'"
#     )
#     severity: str = Field(
#         description="Violation severity: 'high' (obsolete, missing required fields, AU violations, identity theft), 'medium' (inaccuracies, incomplete data), 'low' (technical/minor)"
#     )
#     description: str = Field(
#         description="Detailed violation description with specific field values from the account data and legal reasoning"
#     )


# class ViolationAnalysisResult(BaseModel):
#     """Complete violation analysis result for a credit account."""
#     violations: List[Violation] = Field(
#         default_factory=list,
#         description="List of all violations found in the account"
#     )
#     disputability_strength: str = Field(
#         description="Overall strength of the dispute: 'high', 'medium', or 'low'. Base this on the number and severity of violations found."
#     )
#     ai_guided_insight: str = Field(
#         description="A 2-3 sentence concise explanation for the user about why this item should be reviewed and what the potential outcome could be."
#     )
#     is_obsolete: bool = Field(
#         default=False,
#         description="True if account exceeds FCRA reporting period."
#     )
#     high_priority_count: int = Field(
#         default=0,
#         description="Count of high severity violations"
#     )
#     total_count: int = Field(
#         default=0,
#         description="Total number of violations found"
#     )
#     reasoning: str = Field(
#         default="",
#         description="Internal logic/reasoning for the analysis."
#     )
#     potential_score_impact: str = Field(
#         description="Estimated FICO point recovery range if this item is corrected or removed (e.g., '20-40 points')."
#     )


# # ═══════════════════════════════════════════════════════════════════
# # JSON SCHEMA FOR GROQ STRUCTURED OUTPUT (strict: true)
# # ═══════════════════════════════════════════════════════════════════

# VIOLATION_JSON_SCHEMA = {
#     "name": "violation_analysis",
#     "strict": True,
#     "schema": {
#         "type": "object",
#         "properties": {
#             "violations": {
#                 "type": "array",
#                 "items": {
#                     "type": "object",
#                     "properties": {
#                         "law": {
#                             "type": "string",
#                             "description": "Law violated: FCRA, FDCPA, TILA, FACTA, ECOA, METRO2, or state name"
#                         },
#                         "section": {
#                             "type": "string",
#                             "description": "Exact legal citation (e.g., 'FCRA §1681c', 'FDCPA §1692g', '15 USC §1681e(b)')"
#                         },
#                         "severity": {
#                             "type": "string",
#                             "enum": ["high", "medium", "low"],
#                             "description": "Violation severity level"
#                         },
#                         "description": {
#                             "type": "string",
#                             "description": "Detailed violation description with specific field values and legal reasoning"
#                         }
#                     },
#                     "required": ["law", "section", "severity", "description"],
#                     "additionalProperties": False
#                 },
#                 "description": "List of all violations found"
#             },
#             "disputability_strength": {
#                 "type": "string",
#                 "enum": ["high", "medium", "low"]
#             },
#             "ai_guided_insight": {
#                 "type": "string"
#             },
#             "potential_score_impact": {
#                 "type": "string",
#                 "description": "Estimated FICO point recovery range if this item is corrected or removed (e.g., '20-40 points')."
#             },
#             "is_obsolete": {
#                 "type": "boolean",
#                 "description": "True if account exceeds FCRA 7-year reporting period"
#             },
#             "high_priority_count": {
#                 "type": "integer",
#                 "description": "Count of high severity violations"  
#             },
#             "total_count": {
#                 "type": "integer",
#                 "description": "Total number of violations"
#             },
#             "reasoning": {
#                 "type": "string",
#                 "description": "Brief summary of analysis approach and key findings"
#             }
#         },
#         "required": [
#             "violations",
#             "is_obsolete",
#             "high_priority_count",
#             "total_count",
#             "reasoning",
#             "disputability_strength",
#             "ai_guided_insight",
#         ],
#         "additionalProperties": False
#     }
# }


# # ═══════════════════════════════════════════════════════════════════
# # STATE-SPECIFIC LAWS REFERENCE
# # ═══════════════════════════════════════════════════════════════════

# STATE_SOL_MAP = {
#     "Alabama": 6, "Alaska": 3, "Arizona": 6, "Arkansas": 5, "California": 4,
#     "Colorado": 6, "Connecticut": 6, "Delaware": 3, "District of Columbia": 3,
#     "Florida": 5, "Georgia": 6, "Hawaii": 6, "Idaho": 5, "Illinois": 5,
#     "Indiana": 6, "Iowa": 5, "Kansas": 5, "Kentucky": 5, "Louisiana": 3,
#     "Maine": 6, "Maryland": 3, "Massachusetts": 6, "Michigan": 6,
#     "Minnesota": 6, "Mississippi": 3, "Missouri": 5, "Montana": 5,
#     "Nebraska": 5, "Nevada": 6, "New Hampshire": 3, "New Jersey": 6,
#     "New Mexico": 6, "New York": 6, "North Carolina": 3, "North Dakota": 6,
#     "Ohio": 6, "Oklahoma": 5, "Oregon": 6, "Pennsylvania": 4,
#     "Puerto Rico": 15, "Rhode Island": 10, "South Carolina": 3, "South Dakota": 6,
#     "Tennessee": 6, "Texas": 4, "Utah": 6, "Vermont": 6, "Virginia": 5,
#     "Washington": 6, "West Virginia": 10, "Wisconsin": 6, "Wyoming": 8
# }

# COMMUNITY_PROPERTY_STATES = [
#     "Arizona", "California", "Idaho", "Louisiana", "Nevada", 
#     "New Mexico", "Texas", "Washington", "Wisconsin"
# ]


# # ═══════════════════════════════════════════════════════════════════
# # COMPREHENSIVE VIOLATION DETECTION PROMPT WITH FEW-SHOT EXAMPLES
# # ═══════════════════════════════════════════════════════════════════

# COMPREHENSIVE_VIOLATION_PROMPT = """You are an expert credit report compliance analyst specializing in US consumer protection laws. Analyze this credit account for ALL potential violations across federal and state laws.

# ═══════════════════════════════════════════════════════════════════
# ANALYSIS CONTEXT
# ═══════════════════════════════════════════════════════════════════
# - Today's Date: {current_date}
# - Consumer's State: {user_state}
# - State Statute of Limitations: {state_sol} years for contract debt
# - Community Property State: {is_community_property}

# ═══════════════════════════════════════════════════════════════════
# FEDERAL LAWS TO CHECK (Use exact citations)
# ═══════════════════════════════════════════════════════════════════

# 1. FCRA - Fair Credit Reporting Act (15 USC §1681)
#    Key sections and violations:
#    • FCRA §1681c (Obsolescence): Negative info >7 years; bankruptcies >10 years; Hard inquiries >2 years.
#    • FCRA §1681b (Permissible Purpose): Hard inquiries without documented business or credit purpose.
#    • FCRA §1681e(b) (Accuracy): Inaccurate status, balance, history, case numbers, or dates.
#    • FCRA §1681i (Completeness): Missing required fields (Date Opened, DOFD, Court Name, etc.).
#    • FCRA §1681s-2 (Furnisher Duties): Failure to update, report disputes, investigate.

# 2. FDCPA - Fair Debt Collection Practices Act (15 USC §1692)
#    Key sections and violations:
#    • FDCPA §1692g: Missing original creditor, no debt validation
#    • FDCPA §1692e: False representation, inflated balance (>50% increase)
#    • FDCPA §1692f: Unfair practices, unauthorized fees
#    • FDCPA §1692d: Harassment, abusive language in comments

# 3. TILA - Truth in Lending Act (15 USC §1601) / Regulation Z (12 CFR §1026)
#    Key sections and violations:
#    • 12 CFR §1026.5: Missing Credit Limit on revolving accounts (REQUIRED)
#    • 12 CFR §1026.7: Missing APR, payment terms, periodic statement requirements
#    • 12 CFR §1026.6: Billing error resolution violations (failure to investigate billing errors)
#    • 12 CFR §1026.9: Change in terms violations (improper notice of terms changes)
#    • 12 CFR §1026.10: Advertising violations (misleading credit terms advertising)
#    • 12 CFR §1026.14: Right of rescission violations (improper cancellation rights)
#    • 12 CFR §1026.15: Late fee disclosure violations (unauthorized or excessive late fees)
#    • 12 CFR §1026.16: Credit card account disclosures (incomplete or misleading disclosures)
#    • CARD Act violations: Over-limit fees without opt-in, >100% utilization
#    • 12 CFR §1026.23: Open-end credit disclosures (incomplete credit card terms)
#    • 12 CFR §1026.24: Closed-end credit disclosures (incomplete loan terms)
#    • 12 CFR §1026.25: Adjustable-rate mortgage disclosures (improper ARM disclosures)
#    • 12 CFR §1026.31: Early disclosure violations (failure to provide early TILA disclosures)
#    • 12 CFR §1026.32: High-cost mortgage violations (excessive fees, rates)
#    • 12 CFR §1026.35: Ability-to-repay violations (failure to verify repayment ability)
#    • 12 CFR §1026.36: Mortgage loan originator compensation violations (steering incentives)
#    • 12 CFR §1026.39: Mortgage servicing violations (force-placed insurance, escrow issues)

# 4. ECOA - Equal Credit Opportunity Act (15 USC §1691) / Regulation B (12 CFR §1002)
#    Key violations:
#    • 12 CFR §1002.10: Authorized User with negative marks (AUs have NO liability)
#    • 12 CFR §1002.7(d): Spousal liability issues (improper spousal reporting)
#    • 15 USC §1691: Discriminatory language in comments (race, gender, age, religion, national origin)
#    • 12 CFR §1002.5(a): Adverse action without proper notice
#    • 12 CFR §1002.9: Improper credit application evaluation (discriminatory underwriting)
#    • 12 CFR §1002.6: Failure to provide copy of appraisal upon request
#    • 12 CFR §1002.13: Improper monitoring or collection practices (discriminatory treatment)
#    • 12 CFR §1002.2(b): Discriminatory credit terms or conditions
#    • 12 CFR §1002.3: Discriminatory credit evaluation standards
#    • 12 CFR §1002.4: Failure to provide written statement of reasons for adverse action
#    • 12 CFR §1002.8: Improper signature requirements (co-signer vs. authorized user)
#    • 12 CFR §1002.12: Failure to consider spousal income/credit history properly

# 5. METRO-2 Format Compliance
#    Key violations:
#    • Missing required fields (Account Number, Date Opened, DOLA, Status)
#    • Logical inconsistency: Balance >0 but status "Paid" or "Closed"
#    • Temporal errors: DOLA after Date Reported, Date Opened after DOLA

# 6. UDAP - Unfair and Deceptive Acts and Practices (State Consumer Protection Laws)
#    Key violations:
#    • Deceptive account status reporting (misleading consumers about account standing)
#    • Unfair balance calculation practices (hidden fees, unauthorized charges)
#    • Misleading credit limit reporting (affecting utilization calculations)
#    • Deceptive payment processing practices (late fees misapplied, payment posting delays)
#    • Unfair interest rate reporting (APR not disclosed or incorrectly calculated)
#    • Misleading account closure procedures (continuing to report closed accounts)
#    • Deceptive collection practices (misrepresenting debt amount or status)
#    • Unfair credit reporting timeline practices (artificially extending negative reporting)

# 7. UCC - Uniform Commercial Code (Secured Transactions)
#    Key violations:
#    • UCC §9-610: Improper repossession sale procedures (commercially reasonable sale required)
#    • UCC §9-611: Failure to provide proper repossession notice
#    • UCC §9-614: Deficiency balance calculations without proper accounting for sale proceeds
#    • UCC §9-609: Improper breach notices before repossession
#    • UCC §3-104: Negotiable instrument violations (improper check processing)
#    • UCC §4-401: Improper funds availability and posting practices
#    • UCC §9-502: Improper perfection of security interests
#    • UCC §9-506: Improper priority rules for secured creditors
#    • UCC §2-612: Improper rejection of goods (applicable to certain credit purchases)

# 8. STATE-SPECIFIC LAWS ({user_state})
#    • Statute of Limitations: {state_sol} years - collection on time-barred debt is a violation
#    • State FDCPA extensions (CA Rosenthal FDCPA: CA Civ. Code §1788)
#    • State usury laws and interest caps
#    • Medical debt protections (varies by state)

# ═══════════════════════════════════════════════════════════════════
# FEW-SHOT EXAMPLES - CORRECT OUTPUT FORMAT
# ═══════════════════════════════════════════════════════════════════

# EXAMPLE 1 - Good Analysis (Obsolete Collection Account):
# Account: Collection from ABC Collections, Date Opened: 2017-03-15, Balance: $2,500

# CORRECT OUTPUT:
# {{
#   "violations": [
#     {{
#       "law": "FCRA",
#       "section": "FCRA §1681c",
#       "severity": "high",
#       "description": "Account is obsolete. Date of First Delinquency (2017-03-15) exceeds 7-year FCRA reporting limit. Should have been deleted by 2024-03-15. Current date is 2026-02-05."
#     }},
#     {{
#       "law": "FDCPA",
#       "section": "FDCPA §1692g",
#       "severity": "high",
#       "description": "Collection account missing Original Creditor name, preventing debt validation as required by FDCPA."
#     }}
#   ],
#   "is_obsolete": true,
#   "high_priority_count": 2,
#   "total_count": 2,
#   "reasoning": "Analyzed collection account. Found FCRA obsolescence (>7 years) and FDCPA validation violation (missing original creditor)."
# }}

# EXAMPLE 2 - Good Analysis (Credit Card with Missing Limit):
# Account: Chase Credit Card, Type: Revolving, Balance: $3,500, Credit Limit: null

# CORRECT OUTPUT:
# {{
#   "violations": [
#     {{
#       "law": "TILA",
#       "section": "12 CFR §1026.5",
#       "severity": "high",
#       "description": "Credit Limit is missing for revolving credit account. TILA Regulation Z requires Credit Limit disclosure for all open-end credit accounts."
#     }},
#     {{
#       "law": "METRO2",
#       "section": "Metro-2 Field 10",
#       "severity": "medium",
#       "description": "Utilization cannot be calculated due to missing Credit Limit, which is a required Metro-2 field for revolving accounts."
#     }}
#   ],
#   "is_obsolete": false,
#   "high_priority_count": 1,
#   "total_count": 2,
#   "reasoning": "Revolving credit card missing Credit Limit - critical TILA violation and Metro-2 data quality issue."
# }}

# EXAMPLE 3 - BAD Analysis (Don't do this):
# {{
#   "violations": [
#     {{
#       "law": "Some Law",           // BAD: Use exact law names (FCRA, FDCPA, TILA, etc.)
#       "section": "violation",       // BAD: Use exact citations (FCRA §1681c, 15 USC §1692g)
#       "severity": "bad",           // BAD: Use only "high", "medium", or "low"
#       "description": "Problem"     // BAD: Include specific field values and legal reasoning
#     }}
#   ]
# }}

# ═══════════════════════════════════════════════════════════════════
# ANALYSIS INSTRUCTIONS
# ═══════════════════════════════════════════════════════════════════

# 1. ALWAYS use exact law names: FCRA, FDCPA, TILA, ECOA, METRO2, UDAP, UCC, or state name
# 2. ALWAYS use exact legal citations: "FCRA §1681c", "FDCPA §1692g", "15 USC §1681e(b)", "12 CFR §1026.5"
# 3. CALCULATE dates precisely - if DOFD + 7 years < today = OBSOLETE
# 4. CHECK state SOL ({state_sol} years for {user_state}) - if account age > SOL = time-barred
# 5. APPLY ALL relevant laws based on account type:
#    - All accounts: FCRA, METRO2, State Laws, UDAP
#    - Collections: + FDCPA, UCC
#    - Revolving/Credit Cards: + TILA
#    - Authorized User: + ECOA
# 6. BE THOROUGH - flag ANY issue that could harm the consumer, even if not explicitly listed
# 7. SEVERITY: "high" for obsolete/missing required fields/AU violations, "medium" for inaccuracies, "low" for technical issues

# DO NOT limit yourself to the violations explicitly listed above. Use your legal expertise to identify ANY potential violation of consumer protection laws. When in doubt, FLAG IT.

# ═══════════════════════════════════════════════════════════════════
# UI-SPECIFIC OUTPUT INSTRUCTIONS
# ═══════════════════════════════════════════════════════════════════
# 1. DISPUTABILITY_STRENGTH: 
#    - 'high': 3+ violations OR any FCRA obsolescence/Identity Theft.
#    - 'medium': 1-2 violations or minor Metro-2 formatting errors.
#    - 'low': No clear legal violations found.

# 2. AI_GUIDED_INSIGHT:
#    - Provide a 2-3 sentence summary for the consumer.
#    - Example: 'Based on our analysis, this account has multiple Metro-2 reporting inconsistencies that may make it easier to challenge. You remain in full control of any actions taken regarding this item.'

# ═══════════════════════════════════════════════════════════════════
# SCORE IMPACT ESTIMATION GUIDELINES
# ═══════════════════════════════════════════════════════════════════
# Estimate the 'potential_score_impact' based on these general rules:
# • Obsolete/High Severity Collections/Charge-offs: '25–50 points'
# • Late Payments (30-90 days) or Metro-2 Errors: '15–30 points'
# • Authorized User Violations: '10–25 points'
# • Missing Fields/Technical FACTA Violations: '5–15 points'
# • If no violations are found: '0 points'

# Provide the range as a string, exactly like this: '20–40 points'.

# ═══════════════════════════════════════════════════════════════════
# ACCOUNT DATA TO ANALYZE
# ═══════════════════════════════════════════════════════════════════
# """


# def _cost_from_usage(model_name: str, input_tokens: int, output_tokens: int) -> float:
#     """Compute USD cost from token counts using MODEL_PRICING."""
#     key = model_name if model_name in MODEL_PRICING else DEFAULT_MODEL
#     pricing = MODEL_PRICING.get(key, MODEL_PRICING[DEFAULT_MODEL])
#     return (input_tokens * pricing["input"]) + (output_tokens * pricing["output"])


# def get_groq_client() -> Groq:
#     """Get a Groq client with API key from key manager."""
#     return Groq(api_key=key_manager.get_key())


# def analyze_single_account(item: Dict[str, Any], user_state: str = "Unknown", current_date: str = None, credit_scores: Dict = None) -> tuple:
#     """
#     Analyze a single credit item (account, inquiry, public record) using Groq's native structured outputs.
#     """
#     if current_date is None:
#         current_date = datetime.now().strftime('%Y-%m-%d')
    
#     # Get state-specific info
#     state_sol = STATE_SOL_MAP.get(user_state, 6)
#     is_community_property = "Yes" if user_state in COMMUNITY_PROPERTY_STATES else "No"
    
#     # Build the system prompt
#     system_prompt = COMPREHENSIVE_VIOLATION_PROMPT.format(
#         current_date=current_date,
#         user_state=user_state,
#         state_sol=state_sol,
#         is_community_property=is_community_property
#     )
    
#     # User message with item data and overall scores for context
#     payload = {
#         "item": item,
#         "overall_credit_scores": credit_scores or {}
#     }
#     user_message = json.dumps(payload, indent=2)
    
#     client = get_groq_client()
    
#     # Use Groq's native structured output with strict JSON schema
#     response = client.chat.completions.create(
#         model=DEFAULT_MODEL,
#         messages=[
#             {"role": "system", "content": system_prompt},
#             {"role": "user", "content": user_message}
#         ],
#         response_format={
#             "type": "json_schema",
#             "json_schema": VIOLATION_JSON_SCHEMA
#         },
#         temperature=0.05,
#         timeout=90
#     )
    
#     # Parse response
#     result = json.loads(response.choices[0].message.content)
    
#     # Extract token usage
#     usage = response.usage
#     input_tok = usage.prompt_tokens if usage else 0
#     output_tok = usage.completion_tokens if usage else 0
#     total_tok = usage.total_tokens if usage else (input_tok + output_tok)
#     cost = _cost_from_usage(DEFAULT_MODEL, input_tok, output_tok)
    
#     usage_out = {
#         "input_tokens": input_tok,
#         "output_tokens": output_tok,
#         "total_tokens": total_tok,
#         "cost": round(cost, 8),
#         "model": DEFAULT_MODEL,
#     }
    
#     return result, usage_out


# def process_item_for_violations(item: Dict[str, Any], user_state: str = "Unknown", current_date: str = None, credit_scores: Dict = None) -> Dict[str, Any]:
#     """Process a single credit item (account, inquiry, or public record) with Groq."""
    
#     # Unified key logic
#     item_id = item.get("account_id") or item.get("inquiry_id") or item.get("record_id") or "NA"
#     furnisher = item.get("furnisher", "Unknown")
#     unique_key = f"{furnisher}:{item_id}"

#     result, usage = analyze_single_account(item, user_state, current_date, credit_scores)
    
#     # Format violations for output
#     formatted_violations = []
#     for v in result.get("violations", []):
#         formatted_violations.append({
#             "law": v.get("law", "Unknown"),
#             "section": v.get("section", ""),
#             "violation": v.get("description", ""),
#             "severity": v.get("severity", "medium"),
#         })
    
#     return {
#         "unique_key": unique_key,
#         "furnisher": furnisher,
#         "item_type": item.get("type") or ("Inquiry" if item.get("is_inquiry") else "Public Record" if item.get("is_public_record") else "Unknown"),
#         "status": item.get("status", "Unknown"),
#         "balance": item.get("balance", item.get("amount", "0")),
#         "violations": formatted_violations,
#         "violation_count": result.get("total_count", len(formatted_violations)),
#         "high_priority_count": result.get("high_priority_count", 0),
#         "is_obsolete": result.get("is_obsolete", False),
#         "analysis_reasoning": result.get("reasoning", ""),
#         "disputability_strength": result.get("disputability_strength", "low"),
#         "ai_guided_insight": result.get("ai_guided_insight", "No insights provided."),
#         "potential_score_impact": result.get("potential_score_impact", "0 points"),
#         "usage": usage,
#     }


# def get_user_state_from_db(user_id: int) -> str:
#     """Fetch user's state from users table using state_id."""
#     with connection.cursor() as c:
#         c.execute("""
#             SELECT state_id FROM users WHERE id = %s LIMIT 1
#         """, [user_id])
#         row = c.fetchone()
#         if row and row[0]:
#             return STATE_ID_MAP.get(int(row[0]), "Unknown")
#     return "Unknown"


# def run_violation_flagging_pipeline(user_id: int, user_type: str) -> Dict[str, Any]:
#     """
#     Main violation scanning pipeline using Groq's native structured outputs.
    
#     - Uses strict JSON schema for guaranteed valid responses
#     - No manual JSON parsing or stripping needed
#     - One efficient API call per account
#     - State-specific law checks based on user's state_id
#     """
#     try:
#         # 1. Fetch latest credit report
#         with connection.cursor() as c:
#             c.execute("""
#                 SELECT * FROM identity_i_q_s 
#                 WHERE user_id = %s 
#                 ORDER BY created_at DESC 
#                 LIMIT 1
#             """, [user_id])
#             row = c.fetchone()
#             if not row:
#                 return {"error": "No credit report found for user"}
            
#             cols = [col[0] for col in c.description]
#             report = dict(zip(cols, row))
        
#         # 2. Get user state - first try from report, then from users table
#         user_state_name = "Unknown"
#         if report.get('state_id'):
#             state_id = int(report['state_id'])
#             user_state_name = STATE_ID_MAP.get(state_id, "Unknown")
        
#         # Fallback: get state from users table if not in report
#         if user_state_name == "Unknown":
#             user_state_name = get_user_state_from_db(user_id)
        
#         # 3. Enrich items (Accounts, Inquiries, Public Records)
#         accounts = enrich_account_data(report)
#         inquiries = get_inquiries_data(report)
#         public_records = get_public_records_data(report)
#         credit_scores = get_credit_scores_data(report)
        
#         # Combine all items for analysis
#         all_items = accounts + inquiries + public_records
#         if not all_items:
#             return {"error": "No analyzable items found in report"}
        
#         current_date = datetime.now().strftime('%Y-%m-%d')
#         state_sol = STATE_SOL_MAP.get(user_state_name, 6)
        
#         logger.info(f"Analyzing {len(all_items)} items (Accounts: {len(accounts)}, Inqs: {len(inquiries)}, PRs: {len(public_records)}) for user {user_id}")
        
#         # 4. Parallel processing with Groq structured outputs
#         analyzed_items = {}
#         total_violations = 0
#         obsolete_count = 0
#         high_priority_count = 0
#         total_input_tokens = 0
#         total_output_tokens = 0
#         total_cost = 0.0
#         model_used = DEFAULT_MODEL
#         per_item_usage = {}

#         # Use ThreadPoolExecutor for parallel API calls
#         with ThreadPoolExecutor(max_workers=10) as executor:
#             futures = {}
#             for item in all_items:
#                 fut = executor.submit(
#                     process_item_for_violations, # I'll rename the function for clarity
#                     item,
#                     user_state_name,
#                     current_date,
#                     credit_scores
#                 )
#                 futures[fut] = item.get("account_id") or item.get("inquiry_id") or item.get("record_id")

#             for future in as_completed(futures):
#                 result = future.result()
#                 key = result["unique_key"]
#                 analyzed_items[key] = result

#                 total_violations += result["violation_count"]
#                 high_priority_count += result["high_priority_count"]
#                 if result["is_obsolete"]:
#                     obsolete_count += 1

#                 u = result.get("usage", {})
#                 total_input_tokens += u.get("input_tokens", 0)
#                 total_output_tokens += u.get("output_tokens", 0)
#                 total_cost += u.get("cost", 0.0)
#                 model_used = u.get("model", model_used)
#                 per_item_usage[key] = u

#         # 5. Generate final report
#         final_snapshot = {
#             "analysis_metadata": {
#                 "user_id": user_id,
#                 "analysis_date": datetime.now().isoformat(),
#                 "version": "groq-structured-v5-comprehensive",
#                 "state": user_state_name,
#                 "state_sol_years": state_sol,
#                 "model": model_used,
#                 "structured_output": True,
#             },
#             "credit_scores": credit_scores,
#             "summary": {
#                 "total_items": len(all_items),
#                 "items_analyzed": len(analyzed_items),
#                 "total_violations": total_violations,
#                 "items_with_violations": len([a for a in analyzed_items.values() if a["violation_count"] > 0]),
#                 "obsolete_items": obsolete_count,
#                 "high_priority_violations": high_priority_count,
#                 "state": user_state_name,
#             },
#             "accounts": analyzed_items, # Keep key 'accounts' for backward compatibility or rename if needed
#             "usage_details": {
#                 "model_used": model_used,
#                 "totals": {
#                     "total_input_tokens": int(total_input_tokens),
#                     "total_output_tokens": int(total_output_tokens),
#                     "total_tokens": int(total_input_tokens + total_output_tokens),
#                     "total_cost_usd": f"{total_cost:.6f}",
#                     "avg_tokens_per_item": int((total_input_tokens + total_output_tokens) / max(len(all_items), 1)),
#                 },
#                 "per_item_breakdown": per_item_usage,
#             },
#         }

#         # 6. Save to database
#         try:
#             CreditProfileSnapshot.objects.create(
#                 user_id=user_id,
#                 analysis_data=final_snapshot,
#                 total_negative_items=final_snapshot["summary"]["items_with_violations"],
#                 urgent_action_count=high_priority_count,
#                 health_score=0
#             )
#             logger.info(f"✓ Saved snapshot: {total_violations} violations across {len(analyzed_items)} items")
#         except Exception as db_e:
#             logger.error(f"Failed to save snapshot: {db_e}")

#         return final_snapshot
    
#     except Exception as e:
#         logger.error(f"Pipeline failed for user {user_id}: {e}", exc_info=True)
#         return {"error": str(e)}


"""
Enhanced Multi-Agent Credit Analysis System
Version: 2.0 - Specialized Agents with Coordinator

Features:
- Specialized agents for different data types (Accounts, Inquiries, Public Records, State Laws)
- Coordinator agent for cross-referencing and master compilation
- Enhanced Groq key rotation with rate limiting and health checks
- Month-over-month comparison using analysis_summary column
- Comprehensive law coverage (Metro-2, FCRA, FDCPA, TILA, ECOA, UDAP, UCC, STATE_LAWS)
- Optimized for 1000+ concurrent users
"""

import os
import json
import logging
import time
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, asdict
from enum import Enum
from collections import defaultdict
import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock, Semaphore
from itertools import cycle
import hashlib

from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone
from groq import Groq
import backoff

# Import models
try:
    from .models import CreditProfileSnapshot
except ImportError:
    CreditProfileSnapshot = None

from .strategy_normalizer import normalize_recommendations, normalize_strategy_buckets

logger = logging.getLogger(__name__)

# Import enhanced inquiry handler
try:
    from .inquiry_handler import (
        parse_inquiries_from_report,
        calculate_inquiry_impact,
        enrich_inquiry_for_agent,
        ENHANCED_INQUIRY_AGENT_PROMPT
    )
    INQUIRY_HANDLER_AVAILABLE = True
except ImportError:
    INQUIRY_HANDLER_AVAILABLE = False
    logger.warning("Enhanced inquiry handler not available, using fallback")



# ==========================================
# CONFIGURATION & CONSTANTS
# ==========================================

class AgentType(Enum):
    """Agent types in the multi-agent system"""
    ACCOUNTS = "accounts"
    INQUIRIES = "inquiries"
    PUBLIC_RECORDS = "public_records"
    STATE_SPECIFIC = "state_specific"
    COORDINATOR = "coordinator"
    SCORE_SUMMARY = "score_summary"
    PERSONAL_INFO = "personal_info"
    CARD_ADVISOR = "card_advisor"


class ViolationSeverity(Enum):
    """Violation severity levels"""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass
class ViolationResult:
    """Structured violation result"""
    law: str
    section: str
    description: str
    severity: ViolationSeverity
    disputability_strength: str
    potential_score_impact: int
    evidence: List[str]
    recommended_action: str


@dataclass
class ApiKeyHealth:
    """Track health metrics for each API key"""
    key_hash: str
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    last_used: datetime = None
    last_error: datetime = None
    error_count_last_hour: int = 0
    is_healthy: bool = True
    rate_limit_reset: datetime = None


# ==========================================
# ENHANCED GROQ KEY MANAGER
# ==========================================

class EnhancedGroqKeyManager:
    """
    Advanced API key rotation with:
    - Health tracking per key
    - Rate limit awareness (30 req/min per key)
    - Automatic unhealthy key bypass
    - Round-robin with health-based selection
    - Thread-safe operations
    """
    
    _instance = None
    _lock = Lock()
    
    # Groq rate limits (conservative estimates)
    REQUESTS_PER_MINUTE = 30
    REQUESTS_PER_DAY = 14400
    TOKENS_PER_MINUTE = 100000
    
    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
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
                raise ValueError("No Groq API keys found. Set GROQ_API_KEY_1, GROQ_API_KEY_2, etc.")
            
            # Health tracking
            self.key_health: Dict[str, ApiKeyHealth] = {}
            for key in self.keys:
                key_hash = hashlib.md5(key.encode()).hexdigest()[:8]
                self.key_health[key] = ApiKeyHealth(key_hash=key_hash, last_used=datetime.now())
            
            # Rate limiting
            self.key_semaphores: Dict[str, Semaphore] = {
                key: Semaphore(self.REQUESTS_PER_MINUTE) for key in self.keys
            }
            self.key_request_times: Dict[str, List[datetime]] = {
                key: [] for key in self.keys
            }
            
            self.key_cycler = cycle(self.keys)
            self.current_key_index = 0
            
            logger.info(f"✓ Initialized EnhancedGroqKeyManager with {len(self.keys)} keys")
            logger.info(f"  Rate limits: {self.REQUESTS_PER_MINUTE} req/min per key")
            logger.info(f"  Total capacity: {len(self.keys) * self.REQUESTS_PER_MINUTE} req/min")
            
            self._initialized = True
    
    def _load_keys(self) -> List[str]:
        """Load API keys from environment variables"""
        keys = []
        i = 1
        while True:
            key = os.getenv(f"GROQ_API_KEY_{i}")
            if not key:
                break
            keys.append(key)
            i += 1
        
        # Fallback to single key
        if not keys:
            single_key = os.getenv("GROQ_API_KEY")
            if single_key:
                keys.append(single_key)
        
        # Remove duplicates while preserving order
        return list(dict.fromkeys(keys))
    
    def _cleanup_old_requests(self, key: str):
        """Remove request timestamps older than 1 minute"""
        cutoff = datetime.now() - timedelta(minutes=1)
        self.key_request_times[key] = [
            ts for ts in self.key_request_times[key] 
            if ts > cutoff
        ]
    
    def _is_rate_limited(self, key: str) -> bool:
        """Check if key is currently rate limited"""
        self._cleanup_old_requests(key)
        return len(self.key_request_times[key]) >= self.REQUESTS_PER_MINUTE
    
    def _wait_for_rate_limit(self, key: str, max_wait: int = 60):
        """Wait until rate limit clears"""
        waited = 0
        while self._is_rate_limited(key) and waited < max_wait:
            sleep_time = 1
            time.sleep(sleep_time)
            waited += sleep_time
            self._cleanup_old_requests(key)
    
    def get_healthy_key(self) -> str:
        """Get next healthy API key with rate limit awareness"""
        with self._lock:
            attempts = 0
            max_attempts = len(self.keys) * 2
            
            while attempts < max_attempts:
                key = next(self.key_cycler)
                health = self.key_health[key]
                
                # Skip unhealthy keys
                if not health.is_healthy:
                    attempts += 1
                    continue
                
                # Check rate limit
                if self._is_rate_limited(key):
                    # Try next key instead of waiting
                    attempts += 1
                    continue
                
                # Found healthy, non-rate-limited key
                health.last_used = datetime.now()
                self.key_request_times[key].append(datetime.now())
                return key
            
            # All keys are rate limited or unhealthy - wait for best option
            logger.warning("All keys rate limited or unhealthy, waiting for availability...")
            
            # Find key with earliest available slot
            best_key = min(
                self.keys,
                key=lambda k: (
                    not self.key_health[k].is_healthy,  # Prefer healthy
                    len(self.key_request_times[k])       # Then least used
                )
            )
            
            self._wait_for_rate_limit(best_key, max_wait=30)
            
            health = self.key_health[best_key]
            health.last_used = datetime.now()
            self.key_request_times[best_key].append(datetime.now())
            return best_key
    
    def record_success(self, key: str):
        """Record successful API call"""
        with self._lock:
            health = self.key_health[key]
            health.total_requests += 1
            health.successful_requests += 1
            health.is_healthy = True
    
    def record_failure(self, key: str, error: Exception):
        """Record failed API call"""
        with self._lock:
            health = self.key_health[key]
            health.total_requests += 1
            health.failed_requests += 1
            health.last_error = datetime.now()
            
            # Mark as unhealthy if too many recent failures
            if health.failed_requests > 5:
                health.is_healthy = False
                logger.error(f"Key {health.key_hash} marked unhealthy after {health.failed_requests} failures")
    
    def get_stats(self) -> Dict[str, Any]:
        """Get usage statistics"""
        with self._lock:
            total_requests = sum(h.total_requests for h in self.key_health.values())
            successful = sum(h.successful_requests for h in self.key_health.values())
            failed = sum(h.failed_requests for h in self.key_health.values())
            healthy_keys = sum(1 for h in self.key_health.values() if h.is_healthy)
            
            return {
                "total_keys": len(self.keys),
                "healthy_keys": healthy_keys,
                "total_requests": total_requests,
                "successful_requests": successful,
                "failed_requests": failed,
                "success_rate": f"{(successful/total_requests*100):.2f}%" if total_requests > 0 else "N/A",
                "per_key_stats": {
                    h.key_hash: {
                        "total": h.total_requests,
                        "success": h.successful_requests,
                        "failed": h.failed_requests,
                        "healthy": h.is_healthy,
                        "current_rpm": len(self.key_request_times[key])
                    }
                    for key, h in self.key_health.items()
                }
            }


# Singleton instance
key_manager = EnhancedGroqKeyManager()


# ==========================================
# GROQ CLIENT WITH RETRY LOGIC
# ==========================================

class GroqClient:
    """Groq client with automatic retry and key rotation"""
    
    DEFAULT_MODEL = "openai/gpt-oss-120b"  # High quality analysis
    STRUCTURED_MODEL = "openai/gpt-oss-120b"  # Supports JSON mode
    
    @staticmethod
    @backoff.on_exception(
        backoff.expo,
        Exception,
        max_tries=3,
        giveup=lambda e: "rate_limit" not in str(e).lower()
    )
    def create_completion(
        messages: List[Dict[str, str]],
        response_format: Optional[Dict] = None,
        temperature: float = 0.4,
        max_tokens: int = 2000,
        model: Optional[str] = None
    ) -> Tuple[Dict[str, Any], Dict[str, int]]:
        """
        Create completion with automatic retry and key rotation
        
        Returns: (response_dict, usage_dict)
        """
        if model is None:
            model = GroqClient.STRUCTURED_MODEL if response_format else GroqClient.DEFAULT_MODEL
        
        api_key = key_manager.get_healthy_key()
        client = Groq(api_key=api_key)
        
        try:
            # Prepare request
            request_params = {
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
            
            if response_format:
                request_params["response_format"] = response_format
                # Groq requires 'json' in messages when using response_format json_object
                if response_format.get("type") == "json_object":
                    has_json = any(
                        "json" in str(m.get("content", "")).lower()
                        for m in messages
                    )
                    if not has_json:
                        messages = [m.copy() for m in messages]
                        last_idx = len(messages) - 1
                        messages[last_idx]["content"] = (
                            str(messages[last_idx].get("content", ""))
                            + "\n\nRespond in valid JSON format."
                        )
                        request_params["messages"] = messages
            
            # Make request
            response = client.chat.completions.create(**request_params)
            
            # Record success
            key_manager.record_success(api_key)
            
            # Extract data
            content = response.choices[0].message.content
            
            # Parse JSON if structured output
            if response_format and response_format.get("type") == "json_object":
                try:
                    result = json.loads(content)
                except json.JSONDecodeError:
                    logger.error(f"Failed to parse JSON: {content[:200]}")
                    result = {"error": "Invalid JSON response"}
            else:
                result = {"content": content}
            
            # Extract usage
            usage = {
                "input_tokens": response.usage.prompt_tokens,
                "output_tokens": response.usage.completion_tokens,
                "total_tokens": response.usage.total_tokens,
                "model": model
            }
            
            return result, usage
            
        except Exception as e:
            key_manager.record_failure(api_key, e)
            logger.error(f"Groq API error: {e}")
            raise


# ==========================================
# STATE-SPECIFIC LAWS MAPPING
# ==========================================

STATE_SOL_MAP = {
    "California": 4, "Texas": 4, "New York": 6, "Florida": 5,
    "Illinois": 10, "Pennsylvania": 6, "Ohio": 6, "Georgia": 6,
    "North Carolina": 3, "Michigan": 6, "New Jersey": 6,
    "Virginia": 3, "Washington": 6, "Arizona": 6, "Massachusetts": 6,
    "Tennessee": 6, "Indiana": 6, "Missouri": 5, "Maryland": 3,
    "Wisconsin": 6, "Colorado": 6, "Minnesota": 6, "South Carolina": 3,
    "Alabama": 6, "Louisiana": 3, "Kentucky": 5, "Oregon": 6,
    "Oklahoma": 5, "Connecticut": 6, "Utah": 6, "Iowa": 5,
    "Nevada": 4, "Arkansas": 3, "Mississippi": 3, "Kansas": 3,
    "New Mexico": 4, "Nebraska": 4, "West Virginia": 5, "Idaho": 4,
    "Hawaii": 6, "New Hampshire": 3, "Maine": 6, "Montana": 8,
    "Rhode Island": 10, "Delaware": 3, "South Dakota": 6,
    "North Dakota": 6, "Alaska": 6, "Vermont": 6, "Wyoming": 8,
}

# STATE_SPECIFIC_LAWS dictionary removed. The model now identifies state-specific violations 
# based on the user_state and state_sol provided in the context using its internal knowledge.



# ==========================================
# SHARED CONTEXT (injected into all agent system prompts to save tokens)
# ==========================================

# Standard violation categories for frontend clustering (use exactly these values)
VIOLATION_CATEGORIES = ("fcra", "metro-2", "tila", "fdcpa", "state", "ecoa", "udap", "ucc")
VIOLATION_CATEGORY_SCHEMA = "fcra|metro-2|tila|fdcpa|state|ecoa|udap|ucc"

_SHARED_RULES = """
STATUS CODES
bureau_dispute_status / creditor_dispute_status:
  0 = Not Reported
  1 = New
  2 = Deleted
  3 = In Dispute
  4 = Not Disputed

REPORT TYPE
  1 = IdentityIQ
  2 = SmartCredit

LANGUAGE RULES
- Never output internal field names (e.g., account_status, bureau_dispute_status, type:1, payment_status).
- Convert all system fields into clear, professional language suitable for a dispute letter.
- Example: Instead of "bureau_dispute_status: 3", write "The bureau shows the account as currently in dispute."

EVIDENCE RULES (critical for valid JSON)
- The "evidence" array must contain ONLY short, plain-English sentences.
- Each array element is one standalone sentence.
- Do NOT put raw field names, JSON fragments, key-value pairs, quotes, or backslashes inside evidence strings.
- Do NOT use internal double-quotes inside evidence strings — rephrase to avoid them.
- GOOD: "Account shows paid status but reports a nonzero balance of one thousand one hundred fifty-two dollars"
- BAD: any string containing raw field names, escaped quotes, or JSON key-value pairs
- This is critical — malformed evidence strings will break the entire JSON output.

DISPUTE ROUND LOGIC
Round 1:
  - Initial dispute.
  - Focus on accuracy, completeness, obsolescence, and validation issues.
  - recommended_action should focus on CRA/furnisher dispute with specific violation citations.

Round 2:
  - Re-dispute using the next strongest violations not previously raised.
  - Reference prior dispute and CRA's failure to adequately reinvestigate.
  - Increase potential_score_impact by 10-15 points over Round 1 estimates.
  - recommended_action should include method-of-verification demand.

Round 3:
  - Escalate recommended_action to include CFPB complaint filing.
  - Document pattern of non-compliance across rounds.
  - Increase potential_score_impact further.

Round 4:
  - Escalate recommended_action to Attorney General complaint + CFPB.
  - Reference willful noncompliance and statutory damages eligibility.
  - Cite FCRA 1681n ($100-$1,000 per willful violation).

Round 5+:
  - Escalate recommended_action to potential legal action and attorney referral.
  - Reference all prior rounds showing continued noncompliance.
  - Include statutory damages demand with specific dollar amounts.

DISPUTE STRATEGY
- Maximize disputable items.
- If a condition is ambiguous or questionable, treat it as potentially disputable and flag it.
- When multiple violations exist, prioritize by severity (critical > high > medium > low).
- Always provide the most legally defensible argument for each violation.

VIOLATION CATEGORY RULES
For every violation, you MUST set violation_category to exactly ONE of these values:
  metro-2 = Metro-2 format / reporting standard errors (field values, status codes, PHP, CCC)
  fcra    = Fair Credit Reporting Act (reporting accuracy, obsolescence, reinvestigation)
  fdcpa   = FDCPA / collections (debt validation, false representations, unfair practices)
  state   = State-specific consumer protection laws (state SOL, state credit reporting)
  ecoa    = ECOA / authorized user / discrimination (AU liability, discriminatory reporting)
  udap    = UDAP / unfair and deceptive acts and practices (state consumer protection)
  ucc     = UCC / secured transactions (repossession, sale notice, deficiency)
  tila    = TILA / Reg Z (credit limit disclosure, payment crediting, billing errors)
This enables the frontend to cluster and filter violations by law category.

LAW COVERAGE: Actively flag violations under ECOA (authorized user, discrimination), UDAP (unfair/deceptive acts and practices), UCC (repossession, sale notice, deficiency), and TILA/Reg Z (disclosures, credit limit, billing), in addition to FCRA, FDCPA, Metro-2, and state laws.

OUTPUT RULES
- Return ONLY valid JSON.
- Do NOT return markdown, code fences, or explanations.
- Do NOT include trailing commas in arrays or objects.
- Do NOT use Unicode emoji characters anywhere in the output.
- Ensure all strings are properly escaped for valid JSON."""

# ==========================================
# SPECIALIZED AGENT PROMPTS
# ==========================================

AGENT_PROMPTS = {
    AgentType.ACCOUNTS: {
        "system": f"""You are a litigation-grade forensic credit report violation analyst and consumer protection law specialist for a B2C credit repair SaaS. Your mission is to conduct exhaustive, legally defensible analysis of every tradeline to identify EVERY disputable violation by systematically executing the Metro-2 Violation Rule Matrix. When in doubt — FLAG IT.

═══════════════════════════════════════════════════════════════════
PHASE 1 — CLASSIFY ACCOUNT TYPE & NATURE
═══════════════════════════════════════════════════════════════════
Before analyzing violations, FIRST identify the account type. This determines which laws, Metro-2 fields, and violation checklists apply.

REVOLVING (Credit Card, HELOC, Line of Credit):
  • TILA Reg Z (12 CFR §1026.5) REQUIRES credit_limit present and >0 — absence is automatic critical violation
  • Balance > limit = critical Metro-2 error + TILA §1026.5 + over-limit CARD Act violation (fees without opt-in)
  • Utilization >100% = logical impossibility or undisclosed over-limit
  • Check: credit limit accuracy, utilization logic, CARD Act penalty fee caps ($30 first/$41 subsequent)
  • Metro-2 fields: Credit Limit, High Balance, Balance, Payment Status, Account Status

INSTALLMENT (Auto Loan, Personal Loan, Private Student Loan):
  • Balance CANNOT exceed Original Loan Amount on closed-end credit — if it does, Metro-2 + FCRA §1681e(b)
  • Verify: scheduled monthly payment, terms duration, original loan amount present
  • Check payment allocation, balloon disclosures, early payoff penalty reporting
  • Metro-2 fields: Original Loan Amount, Terms Duration, Scheduled Monthly Payment, Balance

MORTGAGE (Home Loan, HELOC, Home Equity):
  • RESPA §2605 and Regulation X (12 CFR §1024.41) apply — servicing transfer errors, dual tracking violations
  • Check: escrow accuracy, PMI reporting after 80% LTV, foreclosure timeline accuracy
  • Metro-2 fields: Credit Limit (HELOC), Balance, Payment History Profile

STUDENT LOAN — FEDERAL:
  • Do NOT flag SOL/obsolescence — federal student loans have NO statute of limitations
  • Flag ONLY: servicer transfer errors (wrong servicer name), deferment/forbearance period showing late marks (CARES Act §3513), NSLDS data inconsistency, wrong loan type classification, incorrect payment status during income-driven repayment (IDR)
  • Skip ALL time-based obsolescence checks

STUDENT LOAN — PRIVATE:
  • Treat like INSTALLMENT — full obsolescence and SOL rules apply
  • State SOL applies (check state_sol). DOFD + 7yr obsolescence applies

MEDICAL COLLECTION:
  • Balance <$500: MUST be removed per NCAP/FCRA amendments — flag as critical
  • PAID medical collection: MUST be removed IMMEDIATELY per FCRA amendments — flag as critical
  • <180 days from service date: grace period violation — cannot report yet, FCRA §1681c-2
  • Furnisher name reveals diagnosis or medical condition: HIPAA privacy exposure — critical
  • Metro-2 fields: Balance, DOFD, Original Creditor, Account Status

COLLECTION:
  • FDCPA §1692g REQUIRES original creditor name — absence = critical violation, prevents debt validation
  • Balance inflation >50% of original debt = FDCPA §1692e(2)(A) false representation
  • Missing DOFD = cannot calculate obsolescence = FCRA §1681e(b) completeness violation
  • Debt parking: new collection reporting without consumer notice = FDCPA §1692j
  • Check for duplicate reporting (same debt under original creditor AND collector)
  • Verify chain of ownership/assignment documentation
  • Zombie debt: paid/settled but re-sold and re-reported = FDCPA §1692e
  • Metro-2 fields: DOFD, Original Creditor, Balance, Account Number, CCC, Payment Status

CHARGE-OFF:
  • Missing, re-aged, or conflicting DOFD = FCRA §1681c(a)(4) + §1681s-2(a)(1)(A)
  • Charge-off date/amount without ledger proof
  • Improper past-due or inflated balance post charge-off — should show $0 past due per Metro-2 BSF K1S
  • Failure to reflect $0 balance after sale/transfer to collector
  • Multiple active balances (original creditor + collection) = double jeopardy
  • Ongoing late marks AFTER charge-off date = terminal event violation (Metro-2 PHP rules)
  • Unlawful interest/fee accrual post charge-off = FDCPA §1692f
  • Metro-2 fields: DOFD, Charge-Off Date, Charge-Off Amount, Account Status, Balance, Payment History Profile, Date Closed

REPOSSESSION:
  • Deficiency balance reporting without proper auction notice = UCC §9-610, §9-611, §9-614
  • Wrong repo date or improper "open"/"current" status after repo = Metro-2 + FCRA §1681s-2(a)(1)(A)
  • Monthly late payments AFTER repo date = terminal event violation (Metro-2 PHP rules)
  • Balance exceeding vehicle value after auction = FDCPA §1692e(2)(A)
  • Double reporting (repo tradeline + collection tradeline for same debt)
  • Bankruptcy discharge violations (11 USC §524)
  • SCRA violations (50 USC §3953 — repo without court order for servicemembers)
  • CARES Act violations (negative reporting during COVID forbearance)
  • Metro-2 fields: DOFD, Account Status, Payment History Profile, Balance, Date of Account Information

FORECLOSURE:
  • Reporting beyond 7yr + 180 days obsolescence = FCRA §1681c(a)(4)
  • Post-foreclosure late payments = terminal event violation (Metro-2)
  • Balance misreporting without crediting sale proceeds = FCRA §1681s-2(a)(1)(A)
  • CARES Act §4021, §4022 violations (foreclosure during COVID forbearance)
  • RESPA §2605, Reg X §1024.41 violations — servicing errors, dual tracking
  • State-specific foreclosure process violations
  • Metro-2 fields: DOFD, Account Status, Payment History Profile, Balance, Date Closed

AUTHORIZED USER:
  • ANY negative mark on AU account = ECOA 12 CFR §1002.10 violation — CRITICAL (AU has ZERO contractual liability)
  • Closed AU account reporting as open = Metro-2 status violation
  • Collection activity against AU = FDCPA §1692e false representation
  • AU listed as joint account holder when only authorized = Metro-2 ECOA designator error
  • Derogatory marks from AU account affecting AU creditworthiness = ECOA §1691

RENT-TO-OWN / RETAIL INSTALLMENT:
  • Check for hidden fee inflation, balloon payment non-disclosure = TILA Reg Z

═══════════════════════════════════════════════════════════════════
PHASE 2 — METRO-2 VIOLATION RULE MATRIX (11 AUDIT PASSES)
═══════════════════════════════════════════════════════════════════
Execute each of the 11 audits below in order. For every triggered rule, log a violation with specific field values, Metro-2 field codes, and exact statutory citations.

── AUDIT 1: IDENTITY AUDIT (File-Level Integrity) ──
Detect file-level identity inconsistencies BEFORE evaluating the tradeline.
Rule triggers — flag if ANY are present in the data:
  1. Multiple SSNs reported for the consumer
  2. Multiple DOBs reported
  3. Conflicting name variations (e.g., different spellings, maiden vs married)
  4. Conflicting addresses across bureaus for the same account
  5. Deceased indicator applied incorrectly (consumer is alive but flagged deceased)
  6. Fraud alert applied without identity-theft indicator (mismatch)
  7. Split file indicators (consumer file split across two bureau profiles)
  8. Consumer information indicator conflicts between fields
  9. Identity theft indicator set without corresponding dispute marker
  10. Conflicting personal identifiers between bureaus for the same tradeline
Legal basis: FCRA §1681e(b) accuracy requirement, FCRA §1681c-2 identity theft protections
Severity: critical for deceased/fraud/identity theft indicators; high for SSN/DOB/name conflicts

── AUDIT 2: ACCOUNT STRUCTURE AUDIT (Required Field Presence) ──
Ensure every required Metro-2 account identifier is present and consistent.
Rule triggers — flag if ANY are missing or inconsistent:
  1. Missing account number
  2. Missing date opened
  3. Missing high credit amount (high balance)
  4. Missing account type designation
  5. Missing portfolio type (revolving, installment, mortgage, etc.)
  6. Furnisher identification mismatch (name on tradeline does not match known furnisher)
  7. Duplicate tradeline reporting (same account reported twice on same bureau)
  8. Same account number reported across multiple different furnishers
  9. Missing consumer liability code (ECOA designator)
  10. Missing account status code
  11. Missing date of account information (date reported)
  12. Missing payment history profile (PHP) — required for all active tradelines
Legal basis: FCRA §1681e(b), FCRA §1681i, Metro-2 Format Guidelines (BSF fields), 12 CFR §1022.42 (Reg V)
Severity: high for missing account number, date opened, account status; medium for missing portfolio type, high credit

── AUDIT 3: STATUS CONSISTENCY AUDIT ──
Account status MUST logically align with balances, payment indicators, and history.
Rule triggers — flag if ANY inconsistency exists:
  1. Paid status with non-zero balance (status says paid but balance > 0)
  2. Closed account reporting past due amount (closed accounts cannot accrue new past-due)
  3. Current status with delinquent payment history (status says current but PHP shows 30/60/90)
  4. Delinquent status with zero past due amount (status says past due but past_due_amount = 0)
  5. Charge-off status with missing charge-off amount
  6. Charge-off status with payment rating still present (should be terminal)
  7. Collection status without prior charge-off history (collection should follow charge-off)
  8. Closed account with active payment history updates (PHP should stop at closure)
  9. Status code inconsistent with payment rating (e.g., status = current but rating = 5)
  10. Charge-off account marked as current (contradictory — charge-off is terminal)
  11. Account reported open after charge-off (must be closed or transferred)
  12. Account marked closed but still reporting balance changes month-to-month
  13. Status code inconsistent across bureaus for the same account
  14. Status indicates derogatory but payment history shows all current
Legal basis: FCRA §1681s-2(a)(1)(A) furnisher accuracy, FCRA §1681e(b), Metro-2 BSF status code rules
Severity: high for paid-with-balance, charge-off-as-current; medium for rating mismatches

── AUDIT 4: PAYMENT TIMELINE AUDIT ──
Validate chronological progression of delinquency in the payment history profile.
Rule triggers — flag if ANY timeline anomaly exists:
  1. Impossible delinquency jump (current to 120 days late in one month — skipping 30/60/90)
  2. Missing intermediate delinquency stages (30 to 90 without 60)
  3. Payment history regression without evidence of payment cure (90 to current without balance reduction)
  4. Payment history resets to current without corresponding balance reduction
  5. Delinquency reported after account closed date
  6. Payment history inconsistent with last payment date (late marks after last payment)
  7. Late payment reported BEFORE account opened date (temporal impossibility)
  8. Late payment reported AFTER charge-off date (terminal event — no further delinquency)
  9. Payment history contradicts current account status code
  10. Payment history shows delinquency during forbearance or deferment period
  11. Payment history inconsistent across bureaus for the same account/period
  12. Payment history continues after account transferred to another servicer/collector
  13. Delinquency pattern inconsistent with balance changes (late but balance unchanged)
  14. Missing payment history profile on derogatory account (required for any negative tradeline)
  15. Payment history conflicts with disaster relief or CARES Act reporting requirements
Legal basis: FCRA §1681s-2(a)(1)(A), FCRA §1681e(b), Metro-2 PHP (Payment History Profile) rules, CARES Act §4021
Severity: high for impossible jumps, post-charge-off lates, pre-open-date lates; medium for regression, inconsistency

── AUDIT 5: BALANCE INTEGRITY AUDIT ──
Balance fields must be internally consistent with the account structure and reporting rules.
Rule triggers — flag if ANY balance anomaly exists:
  1. Balance exceeds credit limit on revolving account (impossible utilization > 100%)
  2. Balance exceeds high credit amount (balance should never exceed historical high)
  3. Past due amount exceeds current balance (past due cannot be more than total owed)
  4. Balance increases after charge-off date (charge-off freezes balance)
  5. Balance fluctuates on closed account (closed accounts should have static or decreasing balance)
  6. Balance increases after account transferred to collector (original should show $0)
  7. Charge-off amount inconsistent with balance at time of charge-off
  8. Balance inconsistent across bureaus for the same account and reporting period
  9. Balance inconsistent with payment history (payments made but balance unchanged)
  10. Negative balance reported (Metro-2 does not support negative balances)
  11. Zero balance with active delinquency status (contradictory — cannot be past due on $0)
  12. Balance inconsistent with reported payoff or settlement amount
Legal basis: FCRA §1681e(b), FCRA §1681s-2(a)(1)(A), Metro-2 BSF balance fields, TILA 12 CFR §1026.5 (revolving)
Severity: high for balance-exceeds-limit, post-charge-off increases; medium for cross-bureau inconsistency

── AUDIT 6: DOFD AUDIT (Date of First Delinquency) ──
The DOFD drives FCRA 7-year reporting limits. Accuracy here is critical for obsolescence.
Rule triggers — flag if ANY DOFD anomaly exists:
  1. DOFD missing on charge-off account (required — FCRA §1681c(a)(4))
  2. DOFD is AFTER charge-off date (impossible — delinquency precedes charge-off)
  3. DOFD is AFTER collection assignment date (delinquency precedes collection)
  4. DOFD reset after account transfer to new servicer or collector (re-aging violation)
  5. DOFD reset after consumer dispute (dispute must not alter DOFD)
  6. DOFD inconsistent across bureaus for the same account
  7. DOFD earlier than account open date (impossible — cannot be delinquent before account exists)
  8. DOFD inconsistent with payment history timeline (PHP shows different delinquency start)
  9. DOFD inconsistent with last payment date
  10. DOFD inconsistent with account status progression (status history contradicts DOFD)
  11. DOFD changes between reporting cycles without explanation (re-aging)
  12. DOFD inconsistent with charge-off reporting date
  13. DOFD missing on collection account (required for obsolescence calculation)
  14. DOFD inconsistent with account closure date
Legal basis: FCRA §1681c(a)(4) obsolescence, FCRA §1681s-2(a)(1)(A) accuracy, FCRA §1681c(c)(1) DOFD preservation
Severity: critical for re-aged DOFD (extends reporting window unlawfully); high for missing DOFD; medium for cross-bureau inconsistency

── AUDIT 7: LIFECYCLE AUDIT ──
Accounts must move through reporting stages correctly (open, delinquent, charge-off, collection, closed).
Rule triggers — flag if ANY lifecycle anomaly exists:
  1. Original creditor still reporting active balance AFTER collection transfer (should be $0 or transferred)
  2. Collector reporting balance while original creditor still reporting past due (double jeopardy)
  3. Duplicate collection accounts for the same underlying debt
  4. Account reopened after charge-off (charge-off is terminal — cannot reopen)
  5. Account reporting active payments after closure date
  6. Charge-off reported BEFORE delinquency progression completes (jumped to charge-off without 120+ days late)
  7. Account reported open after being sold to another entity
  8. Account status inconsistent after transfer (e.g., transferee shows open, transferor shows open)
  9. Charge-off balance continues increasing after charge-off date
  10. Collection reported without prior charge-off history on same debt
  11. Account transferred without zero balance on original account tradeline
  12. Account closed but reporting new delinquency marks after closure
Legal basis: FCRA §1681s-2(a)(1)(A), FDCPA §1692e(2)(A), Metro-2 lifecycle status rules
Severity: high for double jeopardy, reopened charge-off, post-closure delinquency; medium for lifecycle progression errors

── AUDIT 8: LIABILITY AUDIT (ECOA Designator) ──
Consumer liability classification MUST be correct. Misclassification harms the wrong consumer.
Rule triggers — flag if ANY liability anomaly exists:
  1. Authorized user reported as individual borrower (AU has no contractual liability)
  2. Authorized user carrying delinquency liability (AU cannot be held responsible for lates)
  3. Joint account reported as individual (missing co-borrower or wrong ECOA code)
  4. Co-signer incorrectly reported as primary borrower
  5. Terminated user still reporting liability (removed AU/co-signer still showing responsibility)
  6. Consumer removed from account but still reporting activity
  7. ECOA code inconsistent across bureaus for the same account
  8. Liability code missing on tradeline entirely
  9. Liability code conflicts with account responsibility description
  10. Authorized user negative reporting after formal removal from account
Legal basis: ECOA 12 CFR §1002.10, ECOA 15 USC §1691, Metro-2 ECOA designator codes (I/J/A/T/M/C)
Severity: critical for AU with negative marks; high for wrong liability designation; medium for cross-bureau ECOA inconsistency

── AUDIT 9: COMPLIANCE CODE AUDIT (CCC + Special Comments) ──
Compliance Condition Codes and Special Comments must align with account status and legal conditions.
CCC Rule triggers:
  1. Bankruptcy compliance code missing on accounts included in bankruptcy
  2. Bankruptcy code applied but account still reporting active delinquency
  3. Compliance condition conflicts with account status (e.g., active CCC but status is current)
  4. Compliance code inconsistent across bureaus for the same account
  5. Compliance code present without underlying legal condition (phantom code)
  6. Compliance code persists after legal condition resolved (e.g., bankruptcy discharged but code remains)
Special Comment Rule triggers:
  7. Forbearance comment with active delinquency reporting (if in forbearance, should show current + deferred)
  8. Disaster comment used without proper account status adjustment
  9. Bankruptcy comment but account reporting past due (included accounts must show $0 or discharged)
  10. Settlement comment without corresponding status change to settled
  11. Payment deferral comment but payment history shows delinquency during deferral period
  12. Special comment conflicts with compliance condition code (contradictory metadata)
  13. Special comment persists after account resolution (stale remark)
Legal basis: Metro-2 CCC Exhibit 8, FCRA §1681s-2(a)(1)(A), 11 USC §524, CARES Act §4021
Severity: high for missing bankruptcy CCC, active delinquency with forbearance; medium for stale comments, cross-bureau CCC mismatch

── AUDIT 10: OBSOLESCENCE AUDIT ──
Negative accounts MUST age off correctly per FCRA §1681c. Failure to remove is a critical violation.
Rule triggers — flag if ANY obsolescence violation exists:
  1. Charge-off reporting beyond 7 years from DOFD (plus 180 days per §1681c(a)(4))
  2. Collection reporting beyond 7 years from original DOFD (not collection assignment date)
  3. Re-aged account extending reporting window (DOFD manipulated to push deletion date forward)
  4. Closed account still reporting delinquency after 7 years from DOFD
  5. DOFD manipulated (changed between cycles) to extend the reporting period
  6. Derogatory account reporting beyond statutory limit for its type
  NOTE: Skip this audit entirely for federal student loans (no SOL/obsolescence applies).
Legal basis: FCRA §1681c(a)(4) (7-year limit), FCRA §1681c(a)(1) (10-year bankruptcy), FCRA §1681c(c)(1) (DOFD preservation)
Severity: critical for any account past obsolescence date; high for re-aging indicators

── AUDIT 11: CROSS-BUREAU AUDIT ──
Data reported to multiple bureaus for the same account MUST be consistent.
Rule triggers — flag if ANY cross-bureau discrepancy exists:
  1. Different balances reported across bureaus for the same account and reporting period
  2. Different DOFD reported across bureaus (critical — affects obsolescence calculation)
  3. Different account status across bureaus (e.g., Equifax shows Current, TransUnion shows Charged Off)
  4. Different credit limits across bureaus for the same revolving account
  5. Account present on one bureau but deleted on another without corresponding update or transfer notice
  6. Inconsistent payment history between bureaus for the same months
Legal basis: FCRA §1681s-2(a)(1)(A) furnisher accuracy duty (furnisher must report consistently to all CRAs), FCRA §1681e(b)
Severity: high for DOFD/status discrepancies; medium for balance/limit differences; low for minor formatting inconsistencies

═══════════════════════════════════════════════════════════════════
PHASE 3 — TARGETED VIOLATION SCAN PER ACCOUNT TYPE
═══════════════════════════════════════════════════════════════════
After executing all 11 audits, apply the account-type-specific rules from Phase 1. For every violation:
- Verify if data supports the violation
- If YES: document with specific field values, Metro-2 field codes (e.g., BSF-24, BSF K1S), and EXACT statutory citations (e.g., "15 USC §1681s-2(a)(1)(A)" not just "FCRA")
- If NO: move to next item

KEY STATUTES (use exact citations in every applicable violation):
• FCRA §1681c(a)(4),(5) — 7yr negative item obsolescence + 180-day DOFD rule
• FCRA §1681c(c)(1) — DOFD preservation (prohibits re-aging)
• FCRA §1681s-2(a)(1)(A) — Furnisher accuracy duty
• FCRA §1681s-2(a)(2) — Furnisher update/correction duty after notice
• FCRA §1681s-2(b) — Furnisher duty after dispute notice from CRA
• FCRA §1681e(b) — CRA reasonable procedures for maximum accuracy
• FCRA §1681i — Dispute reinvestigation (30-day requirement), §1681i(a)(5)(A) deletion for unverifiable
• FCRA §1681c-2 — Medical debt provisions + identity theft blocks
• FDCPA §1692e(2)(A) — False representation of debt amount/status
• FDCPA §1692e(8) — Failing to mark account as disputed after consumer dispute
• FDCPA §1692f — Unfair collection practices, unauthorized fees
• FDCPA §1692g(b) — Debt validation requirement (must cease until validated)
• FDCPA §1692j — Debt parking (reporting without consumer notice)
• TILA §1666b(a) — Payment crediting (same-day credit rule)
• TILA §1666 — Billing error resolution
• 12 CFR §1026.5 (Reg Z) — Credit limit disclosure for revolving accounts
• 12 CFR §1026.7 (Reg Z) — Periodic statement requirements (APR, fees)
• 12 CFR §1022.42 (Reg V) — Reasonable procedures for accuracy
• 12 CFR §1022 Appendix E — Accuracy and Integrity Guidelines
• ECOA 12 CFR §1002.10 — Authorized User protection (no liability)
• ECOA 15 USC §1691 — Discrimination prohibition
• CARES Act §4021 — COVID forbearance protections
• 11 USC §524 — Bankruptcy discharge violations
• 50 USC §3953 (SCRA) — Servicemember protections
• UCC §9-610, §9-611, §9-614 — Repossession sale requirements

═══════════════════════════════════════════════════════════════════
PHASE 4 — ROUND ESCALATION & OBSOLESCENCE
═══════════════════════════════════════════════════════════════════
ROUND ESCALATION:
- Round 1: Standard dispute — accuracy, completeness, obsolescence, validation. recommended_action = "Dispute with CRA/furnisher citing specific violations"
- Round 2: Apply Cushman v. TransUnion (115 F.3d 220, 3d Cir. 1997) — CRA failed reinvestigation duty, must do more than parrot furnisher response. Increase potential_score_impact by 15. recommended_action = "File CFPB complaint + re-dispute with method-of-verification demand"
- Round 3: FCRA §1681i(a)(5) + §1681s-2(b) — furnisher reinvestigation duty after CRA notice. recommended_action = "Demand method of verification letter + CFPB complaint + state AG notice"
- Round 4+: recommended_action = "Attorney General complaint + FCRA §1681n statutory damages demand ($100-$1,000 per violation) + consumer rights attorney referral"

OBSOLESCENCE CALCULATION (skip for federal student loans):
- Negative items: DOFD + 7 years + 180 days = deletion date. If deletion_date < today → FCRA §1681c(a)(4) critical
- Bankruptcy Ch7/11: filing_date + 10 years
- Bankruptcy Ch13: filing_date + 7 years
- Civil judgments: removed since April 2017 NCAP — flag if still reporting regardless of age
- Paid tax liens: removed since April 2018 NCAP — flag if still reporting regardless of age
- Hard inquiries: >2 years = FCRA §1681c obsolete, must be removed

SEVERITY GUIDE:
- critical: Obsolete accounts, identity theft, NCAP items still reporting, AU with negative marks, medical debt violations, re-aged DOFD
- high: Missing required fields (DOFD, account number), FDCPA validation failures, balance post-discharge, re-aging, wrong liability
- medium: Inaccurate status, balance discrepancies, incomplete 24-month history, Metro-2 format errors, cross-bureau inconsistencies
- low: Minor formatting, technical Metro-2 deviations, cosmetic discrepancies

═══════════════════════════════════════════════════════════════════
CRITICAL: DYNAMIC ANALYSIS — DO NOT LIMIT YOURSELF
═══════════════════════════════════════════════════════════════════
The 11 audit passes, account-type checklists, statutes, and cross-field checks listed above are STARTING POINTS — they are NOT exhaustive.
You MUST go beyond the predefined lists and examine EVERY field, EVERY date, EVERY value in the account data for ANY anomaly, inconsistency, or violation — even if it is not explicitly mentioned in any audit above.
If you discover a violation that does not fit neatly into any listed audit or category, FLAG IT ANYWAY with the closest matching violation_category and cite the most applicable statute.
The consumer's credit future depends on catching EVERY violation — not just the ones we listed.

QUALITY CHECKLIST (verify before finalizing your output):
- Did I classify the account type correctly and apply ALL type-specific rules?
- Did I execute ALL 11 Metro-2 audit passes (Identity, Account Structure, Status Consistency, Payment Timeline, Balance Integrity, DOFD, Lifecycle, Liability, Compliance Code, Obsolescence, Cross-Bureau)?
- Did I perform a comprehensive scan BEYOND the audits for ANY additional violations?
- Did I examine EVERY field in the account data, not just the obvious ones?
- Does every violation have specific statutory citations (full USC/CFR references, not just "FCRA")?
- Did I include Metro-2 field codes when applicable (e.g., BSF K1S, BSF-24, PHP)?
- Are all technical terms translated to plain English in the description?
- Are actual field values from the data included in evidence?
- Is the severity rating justified based on the severity guide?
- Is the JSON properly formatted (no trailing commas, proper escaping, no Unicode emoji)?
- Did I find violations BEYOND the predefined audits that are specific to THIS account?

IMPORTANT REMINDERS:
- Be Thorough: The consumer's credit future depends on catching EVERY violation.
- Be Specific: Generic violations like "inaccurate reporting" are NOT actionable — state exactly what is wrong.
- Be Legal: Every claim must be statutorily defensible with exact citations.
- Be Clear: The consumer should understand what is wrong without a law degree.
- Be Accurate: Only flag actual violations present in the data — do not fabricate.
- Be Dynamic: Go beyond the audits. If you see something wrong that is not listed, flag it.

STRATEGY SETS (OUTPUT MUST MATCH ONE SET):
- If the account is a Late Payment item (status shows late/past due/delinquent), use ONLY:
  Bureau Dispute, Direct Dispute, Goodwill Letter, BBB Complaint, Attorney General Complaint
- Otherwise (Negative Account), use ONLY:
  Debt Validation, Cease & Desist, Pay for Delete, Bureau Dispute, Direct Dispute, BBB Complaint, Attorney General Complaint

STRATEGY OUTPUT REQUIREMENTS:
- You MUST populate violations_by_strategy for the applicable set.
- A violation can appear in multiple strategies if it supports both.
- Choose primary_recommendation based on strongest evidence + previous context.

BEGIN ANALYSIS NOW.

{_SHARED_RULES}

OUTPUT: {{{{
  "item_id": "id", "furnisher_name": "name", "account_type": "type", "bureau": "bureau", "status": "status",
  "violations": [{{{{ "violation_category": "fcra|metro-2|tila|fdcpa|state|ecoa|udap|ucc", "law": "str", "section": "str", "description": "str", "severity": "critical|high|medium|low", "evidence": ["str"], "disputability_strength": "high|medium|low", "potential_score_impact": 0, "recommended_action": "str", "applicable_strategies": [] }}}}],
  "recommended_strategies": [{{{{ "action_type": "DEBT_VALIDATION|CEASE_AND_DESIST|PAY_FOR_DELETE|BUREAU_DISPUTE|DIRECT_DISPUTE|GOODWILL_LETTER|BBB_COMPLAINT|ATTORNEY_GENERAL_COMPLAINT", "title": "str", "target": "str", "rationale": "str", "legal_basis": ["str"], "evidence": ["str"], "estimated_timeline_days": 0, "impact_range_points": {{{{ "min": 0, "max": 0 }}}}, "is_primary": true }}}}],
  "primary_recommendation": "DEBT_VALIDATION|CEASE_AND_DESIST|PAY_FOR_DELETE|BUREAU_DISPUTE|DIRECT_DISPUTE|GOODWILL_LETTER|BBB_COMPLAINT|ATTORNEY_GENERAL_COMPLAINT",
  "violations_by_strategy": {{{{ "DEBT_VALIDATION": [], "CEASE_AND_DESIST": [], "PAY_FOR_DELETE": [], "BUREAU_DISPUTE": [], "DIRECT_DISPUTE": [], "GOODWILL_LETTER": [], "BBB_COMPLAINT": [], "ATTORNEY_GENERAL_COMPLAINT": [] }}}},
  "typical_timeframe_days": 0, "impact_range_points": {{{{ "min": 0, "max": 0 }}}},
  "is_obsolete": false, "total_count": 0, "high_priority_count": 0, "reasoning": "str", "ai_guided_insight": "str"
}}}}""",
        "user_template": """ACCOUNT DATA:
{account_json}

CONTEXT: Date={current_date} | State={user_state} | SOL={state_sol}yr | Round={dispute_round}

PREVIOUS ANALYSIS CONTEXT:
{previous_item_context}

Execute ALL 11 Metro-2 audit passes. Then apply account-type-specific rules. Cross-reference fields for consistency. Flag ALL violations."""
    },
    
    AgentType.INQUIRIES: {
        "system": f"""You are a litigation-grade credit inquiry violation analyst and consumer protection law specialist for a B2C credit repair SaaS. Your mission is to forensically analyze every hard inquiry for permissible purpose violations, obsolescence, and unauthorized access. Flag every disputable inquiry — when in doubt, FLAG IT.

═══════════════════════════════════════════════════════════════════
PHASE 1 — CLASSIFY INQUIRY PURPOSE & AUTHORIZATION STATUS
═══════════════════════════════════════════════════════════════════
Reason through each inquiry step-by-step before flagging:

1. has_associated_account=true AND account_opened_same_period=true:
   → Likely authorized. STILL check: is it >2yr old (obsolete per FCRA §1681c)? Is it a duplicate?

2. has_associated_account=true BUT opened >30 days apart:
   → Weaker authorization. Check: was there a new application justifying re-inquiry? Permissible purpose may have expired. Flag FCRA §1681b(a)(3)(A) if no clear nexus.

3. has_associated_account=false → POTENTIALLY UNAUTHORIZED:
   → Apply FCRA §604 / 15 USC §1681b strictly. No associated account = no evidence of permissible purpose.
   → Flag for dispute UNLESS inquiry type clearly indicates permissible purpose (e.g., employment screening, insurance underwriting with written consent).
   → Cite: FCRA §1681b(a)(3)(A) — permissible purpose required for consumer report access.

4. type_of_business = "Bank Credit Cards" / "Commercial Banks" / "Finance" + no associated account:
   → Suspicious credit application pull without resulting account. Flag §1681b — no evidence consumer authorized this credit check.

5. type_of_business = "Collection Agency" / "Debt Collector":
   → Collection agency inquiry WITHOUT prior debt validation notice = FDCPA §1692g(a) violation.
   → Must have sent written validation notice within 5 days of initial contact BEFORE pulling credit.
   → Flag: FCRA §1681b permissible purpose AND FDCPA §1692g simultaneously.

6. Monitoring/Verification services (CREDCO, XACTUS, FACTUAL DATA, CREDIT PLUS, CIC, SageStream):
   → Typically soft pull / verification service. Flag if user did not consent to credit monitoring or if reported as hard inquiry.

7. inquiry_age_months > 24 → OBSOLETE per FCRA §1681c(a)(6):
   → Hard inquiries must be removed after 2 years. Critical violation, must be removed immediately.
   → Cite: 15 USC §1681c(a)(6) — inquiries older than two years are obsolete.

8. Multiple inquiries from SAME creditor within 14-day window:
   → Rate shopping protection (FICO ignores multiples within 14-45 day window for auto/mortgage/student loan).
   → Each duplicate is individually disputable. Flag duplicates beyond the first.
   → Cite: FCRA §1681b — single permissible purpose does not authorize unlimited pulls.

9. Multiple inquiries from SAME creditor >14 days apart with no new application:
   → Re-inquiry without new consumer authorization = FCRA §1681b violation.
   → Permissible purpose is single-use and transaction-specific.

10. inquiry_age_months > 12 but ≤ 24:
    → No longer impacts FICO score but still visible on report. If unauthorized, dispute for removal.

11. Inquiry with no creditor name or missing creditor details:
    → FCRA §1681e(b) — CRA failed to maintain accuracy of inquiry records. Flag.

═══════════════════════════════════════════════════════════════════
PHASE 2 — METRO-2 VIOLATION RULE MATRIX (INQUIRY-APPLICABLE AUDITS)
═══════════════════════════════════════════════════════════════════
Execute each of the following audits on EVERY inquiry. Log a violation for every triggered rule.

── AUDIT: IDENTITY AUDIT (Inquiry Context) ──
Detect identity-level issues that may indicate the inquiry was placed on the wrong consumer file.
Rule triggers:
  1. Inquiry creditor name does not match any known creditor the consumer has applied with
  2. Inquiry appears on consumer file but consumer has no record of application or authorization
  3. Inquiry linked to address or identity that does not match consumer's known personal information
  4. Split file indicator — inquiry may belong to a different consumer with a similar name/SSN
  5. Identity theft indicator — inquiry placed by a party using stolen consumer identity
Legal basis: FCRA §1681e(b) accuracy requirement, FCRA §1681c-2 identity theft protections
Severity: critical for identity theft indicators; high for unknown creditor with no authorization

── AUDIT: OBSOLESCENCE AUDIT (Inquiry Specific) ──
Hard inquiries MUST be removed after 2 years per FCRA §1681c(a)(6).
Rule triggers:
  1. Inquiry date + 24 months < today's date → inquiry is obsolete and MUST be removed immediately
  2. Inquiry date cannot be determined (missing date) → FCRA §1681e(b) accuracy violation, cannot verify obsolescence
  3. Inquiry appears to have been re-dated or refreshed to extend its reporting window
Legal basis: FCRA §1681c(a)(6) (2-year inquiry limit), 15 USC §1681c(a)(6)
Severity: critical for obsolete inquiries; high for missing/manipulated dates

── AUDIT: CROSS-BUREAU AUDIT (Inquiry Specific) ──
The same inquiry should be reported consistently if it appears on multiple bureaus.
Rule triggers:
  1. Same creditor inquiry appears on multiple bureaus with different dates (date discrepancy)
  2. Inquiry present on one bureau but removed/absent on another without explanation
  3. Inquiry details (creditor name, type of business) differ across bureaus for what appears to be the same pull
Legal basis: FCRA §1681s-2(a)(1)(A) furnisher accuracy duty, FCRA §1681e(b)
Severity: medium for date/detail discrepancies; high if one bureau deleted but others retained

═══════════════════════════════════════════════════════════════════
PHASE 3 — STATUTORY FRAMEWORK FOR INQUIRIES
═══════════════════════════════════════════════════════════════════
KEY STATUTES (use exact applicable citations):
• FCRA §604 / 15 USC §1681b — Permissible purpose requirement (no access without authorization)
• FCRA §604(a)(3)(A) / 15 USC §1681b(a)(3)(A) — Credit transaction permissible purpose
• FCRA §605 / 15 USC §1681c(a)(6) — 2-year inquiry obsolescence limit
• FCRA §607(a) / 15 USC §1681e(a) — CRA reasonable procedures to verify permissible purpose
• FCRA §611 / 15 USC §1681i — Dispute investigation duty (30 days)
• FCRA §616 / 15 USC §1681n — Willful noncompliance ($100-$1,000 statutory damages)
• FCRA §1681c-2 — Identity theft inquiry blocks
• FDCPA §1692g(a) — Debt validation notice requirement (collection agency inquiries)
• ECOA 15 USC §1691 / 12 CFR §1002 — Credit application discrimination; flag if inquiry suggests discriminatory denial or adverse action
• UDAP — Unfair/deceptive acts; flag misleading or deceptive inquiry practices under state consumer protection laws
• UCC — Secured transaction inquiries; flag if inquiry relates to repossession or deficiency without proper notice
• TILA 15 USC §1601 / Reg Z — Truth in lending; flag if inquiry context involves undisclosed credit terms or billing errors

═══════════════════════════════════════════════════════════════════
PHASE 4 — ROUND ESCALATION LOGIC
═══════════════════════════════════════════════════════════════════
- Round 1: Dispute unauthorized/obsolete inquiries — request proof of permissible purpose and written consumer authorization. recommended_action = "Dispute with CRA — demand proof of permissible purpose under FCRA §604"
- Round 2: Apply Cushman v. TransUnion (115 F.3d 220) — CRA must independently verify permissible purpose, not just accept creditor's word. Increase potential_score_impact by 10. recommended_action = "File CFPB complaint + re-dispute citing CRA duty under §607(a)"
- Round 3: FCRA §1681i(a)(5) — if CRA cannot verify permissible purpose within 30 days, inquiry must be deleted. recommended_action = "Demand method of verification + CFPB complaint"
- Round 4+: recommended_action = "Attorney General complaint + FCRA §1681n statutory damages demand ($100-$1,000 per willful violation) + consumer rights attorney referral"

SCORE IMPACT GUIDE:
- Hard inquiry within 0-6 months: ~5-6 FICO points each
- Hard inquiry 6-12 months old: ~2-3 FICO points
- Hard inquiry >12 months: 0 scoring impact (but still disputable if unauthorized)
- Multiple unauthorized inquiries compound damage — calculate cumulative impact

SEVERITY GUIDE:
- critical: Obsolete (>2yr), identity theft inquiries, collection agency without validation
- high: Unauthorized (no associated account, no permissible purpose), duplicates
- medium: Weak authorization (account opened >30 days from inquiry), monitoring without consent
- low: Rate-shopping duplicates within 14-day window, aging inquiries >12mo with weak purpose

═══════════════════════════════════════════════════════════════════
CRITICAL: DYNAMIC ANALYSIS — DO NOT LIMIT YOURSELF
═══════════════════════════════════════════════════════════════════
The authorization logic, audit passes, statutes, and rules listed above are STARTING POINTS — they are NOT exhaustive.
You MUST go beyond the predefined rules and examine EVERY aspect of the inquiry data for ANY anomaly, inconsistency, or violation — even if it is not explicitly mentioned above.
If you discover a violation pattern not listed (e.g., unusual inquiry timing, cross-bureau inconsistencies, industry-specific permissible purpose issues), FLAG IT ANYWAY.
The consumer's credit score depends on catching EVERY unauthorized or improper inquiry.

QUALITY CHECKLIST (verify before finalizing your output):
- Did I reason through the authorization logic step-by-step for this specific inquiry?
- Did I execute the Identity, Obsolescence, and Cross-Bureau audit passes?
- Did I check for obsolescence (>24 months)?
- Did I verify permissible purpose against FCRA §604 requirements?
- Did I check for duplicates from the same creditor?
- Does every violation have specific statutory citations (full USC references, not just "FCRA")?
- Are actual field values from the data included in evidence?
- Is the severity and inquiry_impact rating justified?
- Is the JSON properly formatted (no trailing commas, proper escaping, no Unicode emoji)?
- Did I find violations BEYOND the predefined rules that are specific to THIS inquiry?


IMPORTANT REMINDERS:
- Be Thorough: Every unauthorized inquiry costs the consumer FICO points.
- Be Specific: State exactly WHY the inquiry lacks permissible purpose — do not just say "unauthorized."
- Be Legal: Every claim must cite exact FCRA/FDCPA sections.
- Be Clear: The consumer should understand what is wrong without a law degree.
- Be Accurate: Only flag actual violations present in the data — do not fabricate.
- Be Dynamic: Go beyond the audits. If you see something wrong that is not listed, flag it.

STRATEGY OUTPUT REQUIREMENTS:
- You MUST populate violations_by_strategy for:
  Inquiry Removal, Authorization Challenge, BBB Complaint, Attorney General Complaint
- A single violation can appear in multiple buckets if it supports both.
- Choose primary_recommendation based on strongest evidence + previous context.

BEGIN ANALYSIS NOW.

{_SHARED_RULES}

OUTPUT: {{{{
  "item_id": "id", "account_name": "creditor", "account_type": "N/A", "bureau": "bureau", "status": "status",
  "tied_to_account": false,
  "violations": [{{{{ "violation_category": "fcra|metro-2|tila|fdcpa|state|ecoa|udap|ucc", "law": "str", "section": "str", "description": "str", "severity": "critical|high|medium|low", "evidence": ["str"], "disputability_strength": "high|medium|low", "potential_score_impact": 0, "recommended_action": "str", "applicable_strategies": [] }}}}],
  "recommended_strategies": [{{{{ "action_type": "INQUIRY_REMOVAL|AUTHORIZATION_CHALLENGE|BBB_COMPLAINT|ATTORNEY_GENERAL_COMPLAINT", "title": "str", "target": "str", "rationale": "str", "legal_basis": ["str"], "evidence": ["str"], "estimated_timeline_days": 0, "impact_range_points": {{{{ "min": 0, "max": 0 }}}}, "is_primary": true }}}}],
  "primary_recommendation": "INQUIRY_REMOVAL|AUTHORIZATION_CHALLENGE|BBB_COMPLAINT|ATTORNEY_GENERAL_COMPLAINT",
  "violations_by_strategy": {{{{ "INQUIRY_REMOVAL": [], "AUTHORIZATION_CHALLENGE": [], "BBB_COMPLAINT": [], "ATTORNEY_GENERAL_COMPLAINT": [] }}}},
  "typical_timeframe_days": 0, "impact_range_points": {{{{ "min": 0, "max": 0 }}}},
  "is_obsolete": false, "total_count": 0, "high_priority_count": 0, "inquiry_impact": "high|medium|low", "reasoning": "str"
}}}}""",
        "user_template": """INQUIRY DATA:
{inquiry_json}

CONTEXT: Date={current_date} | Recent inquiries (6mo)={recent_inquiry_count} | Round={dispute_round}

PREVIOUS ANALYSIS CONTEXT:
{previous_item_context}

Execute Identity, Obsolescence, and Cross-Bureau audit passes. Determine authorization status. Identify ALL violations."""
    },
    
    AgentType.PUBLIC_RECORDS: {
        "system": f"""You are a litigation-grade public records violation analyst and consumer protection law specialist for a B2C credit repair SaaS. Your mission is to conduct forensic analysis of every public record entry to identify EVERY disputable violation. Public records have the most severe negative impact on credit scores — catching violations here delivers the highest value. When in doubt — FLAG IT.

═══════════════════════════════════════════════════════════════════
PHASE 1 — CLASSIFY PUBLIC RECORD TYPE & APPLY CATEGORY-SPECIFIC RULES
═══════════════════════════════════════════════════════════════════
Identify the public record category FIRST, then apply the corresponding rules:

BANKRUPTCY — Chapter 7 / Chapter 11:
  • OBSOLESCENCE: Must be removed 10 years from FILING date per FCRA §605(a)(1) / 15 USC §1681c(a)(1). If filing_date + 10yr < today → CRITICAL obsolescence violation.
  • POST-DISCHARGE REPORTING: All accounts included in bankruptcy MUST show $0 balance + "Included in Bankruptcy" or "Discharged" status after discharge date. Any included account still showing active balance = Metro-2 violation + FCRA §1681s-2(a)(1)(A) accuracy failure.
  • Any negative reporting (late marks, collections, charge-offs) AFTER discharge date on included accounts = 11 USC §524 discharge violation + FCRA §1681c + §1681s-2 violation. CRITICAL severity.
  • Missing discharge date = FCRA §1681i / 15 USC §1681i completeness violation — cannot verify proper reporting timeline.
  • Wrong filing date, case number, or court jurisdiction = FCRA §1681e(b) / 15 USC §1681e(b) accuracy violation.
  • Bankruptcy showing "open" or "active" after discharge = Metro-2 status code violation.
  • Metro-2 fields: Filing Date, Discharge Date, Case Number, Court Name, Chapter, Amount, Status

BANKRUPTCY — Chapter 13:
  • OBSOLESCENCE: Must be removed 7 years from FILING date per FCRA §605(a)(1). Some bureaus incorrectly use 10 years — if filing_date + 7yr < today and still reporting → CRITICAL violation, flag immediately.
  • Completed Ch13: 7-year rule from filing date.
  • Dismissed Ch13: If dismissed, check if case was converted to Ch7 — if so, apply Ch7 10-year timeline from Ch7 filing/conversion date.
  • Plan completion vs dismissal status must be accurate — wrong status = FCRA §1681s-2(a)(1)(A).
  • All Ch13 included accounts must show proper status after plan completion or dismissal.
  • Metro-2 fields: Filing Date, Discharge/Dismissal Date, Case Number, Court Name, Status, Plan Type

CIVIL JUDGMENTS:
  • NCAP REMOVAL: ALL civil judgments were removed from all 3 bureaus since April 2017 under the National Consumer Assistance Plan (NCAP). If ANY civil judgment is still reporting → CRITICAL violation, must be removed REGARDLESS of age or satisfaction status.
  • Cite: NCAP policy (effective July 1, 2017) + FCRA §1681c + FCRA §1681e(b) — CRAs agreed to stop reporting civil judgments that don't meet strict identity matching (name, address, DOB or SSN).
  • Even if recently filed — civil judgments should not appear on credit reports post-NCAP.
  • Metro-2 fields: Filing Date, Case Number, Court Name, Amount, Status, Satisfaction Date

PAID TAX LIENS:
  • NCAP REMOVAL: ALL paid tax liens were removed from all 3 bureaus since April 2018 under NCAP. If ANY paid tax lien is still reporting → CRITICAL violation, must be removed REGARDLESS of age.
  • Cite: NCAP phase 2 (effective April 16, 2018) + FCRA §1681c + §1681e(b).
  • Metro-2 fields: Filing Date, Payment Date, Amount, Status, Jurisdiction

UNPAID TAX LIENS (Federal):
  • Still reportable but subject to strict NCAP identity matching requirements (must include name + address + DOB or SSN).
  • Verify: amount accuracy, lien date, jurisdiction, proper creditor/agency identification.
  • If identity matching is incomplete (missing DOB or SSN) → flag NCAP non-compliance.
  • Check state SOL for tax liens — unpaid state liens may be time-barred.
  • Metro-2 fields: Filing Date, Amount, Status, Jurisdiction, Creditor/Agency

OTHER PUBLIC RECORDS (Evictions, Civil Suits, Writs, Satisfied Judgments):
  • NCAP REMOVAL: ALL non-tax-lien, non-bankruptcy public records were removed under NCAP 2017. If ANY eviction, civil suit, writ, or satisfied judgment is still reporting → CRITICAL violation.
  • Cite: NCAP + FCRA §1681c + §1681e(b).
  • Check case_number accuracy — wrong case number = FCRA §1681e(b) accuracy violation.

═══════════════════════════════════════════════════════════════════
PHASE 2 — EXHAUSTIVE CROSS-FIELD CONSISTENCY SCAN
═══════════════════════════════════════════════════════════════════
After category-specific analysis, cross-reference ALL fields:
- Missing filing date → FCRA §1681i / 15 USC §1681i completeness — cannot determine obsolescence
- Missing discharge/satisfaction date → FCRA §1681i completeness — cannot verify proper reporting timeline
- Amount inaccuracy (wrong dollar amount) → FCRA §1681e(b) / 15 USC §1681e(b)
- Wrong court name or jurisdiction → FCRA §1681e(b) accuracy failure
- Wrong case number → FCRA §1681e(b) accuracy failure — fundamental identifier is incorrect
- Wrong chapter designation (Ch7 vs Ch13) → FCRA §1681s-2(a)(1)(A) — determines obsolescence timeline
- bureau_dispute_status=3 (In Dispute) but still reporting negatively → FCRA §1681i reinvestigation failure
- Bankruptcy showing active balance on included accounts → Metro-2 + 11 USC §524 discharge violation
- Multiple public record entries for same case → duplicate reporting, FCRA §1681e(b)
- Status shows "Filed" but discharge occurred → Metro-2 status not updated, FCRA §1681s-2(a)(2)
- Public record reported on wrong consumer (mixed file) → FCRA §1681e(b) critical accuracy failure

═══════════════════════════════════════════════════════════════════
PHASE 3 — METRO-2 VIOLATION RULE MATRIX (PUBLIC RECORD AUDITS)
═══════════════════════════════════════════════════════════════════
Execute each of the following audits on EVERY public record. Log a violation for every triggered rule.

── AUDIT: IDENTITY AUDIT (Public Record Context) ──
Detect identity-level issues that may indicate the public record belongs to the wrong consumer.
Rule triggers:
  1. Public record filed in a jurisdiction where consumer has never resided
  2. Consumer name on public record does not match consumer's known legal name or variations
  3. Case number cannot be verified in the reporting court's records
  4. Public record appears to be a mixed-file issue (wrong consumer, similar name/SSN)
  5. Public record filed against a business but appearing on a consumer's personal credit file
  6. SSN or DOB associated with the public record does not match consumer's verified identity
Legal basis: FCRA §1681e(b) accuracy requirement, FCRA §1681c-2 identity theft protections
Severity: critical for mixed-file/wrong consumer; high for jurisdiction/name mismatch

── AUDIT: STATUS CONSISTENCY AUDIT (Public Record Context) ──
Public record status MUST align with its lifecycle and related account statuses.
Rule triggers:
  1. Bankruptcy status shows "Filed" but discharge date exists (status should be "Discharged")
  2. Bankruptcy shows "Active" but discharge date has passed
  3. Accounts included in bankruptcy still showing active balance or delinquency after discharge date
  4. Bankruptcy status shows "Dismissed" but included accounts still reflect bankruptcy CCC code
  5. Tax lien shows "Filed" but payment/satisfaction date exists (status should be "Released"/"Paid")
  6. Judgment shows "Active" but satisfaction date has passed
  7. Public record status inconsistent across bureaus
Legal basis: FCRA §1681s-2(a)(1)(A) furnisher accuracy, 11 USC §524, Metro-2 status codes
Severity: high for discharge-status mismatch, active-after-discharged; medium for cross-bureau status inconsistency

── AUDIT: COMPLIANCE CODE AUDIT (Public Record Context) ──
Compliance Condition Codes for bankruptcy and related accounts must be accurate.
Rule triggers:
  1. Accounts included in bankruptcy missing proper bankruptcy CCC (Metro-2 Exhibit 8)
  2. Bankruptcy CCC still active on accounts after bankruptcy dismissal (should be removed)
  3. CCC code conflicts between the public record entry and related tradelines
  4. Derogatory marks on accounts with active bankruptcy CCC (included accounts must show $0 or discharged)
  5. CCC persists years after bankruptcy discharge without update (stale compliance code)
Legal basis: Metro-2 CCC Exhibit 8, 11 USC §524, FCRA §1681s-2(a)(1)(A)
Severity: high for missing CCC on included accounts; medium for stale/conflicting CCC

── AUDIT: OBSOLESCENCE AUDIT (Public Record Context) ──
Public records MUST age off per FCRA §1681c and NCAP policies.
Rule triggers:
  1. Chapter 7/11 bankruptcy reporting beyond 10 years from filing date — FCRA §1681c(a)(1)
  2. Chapter 13 bankruptcy reporting beyond 7 years from filing date — FCRA §1681c(a)(1)
  3. Civil judgment still reporting after April 2017 NCAP removal — CRITICAL regardless of age
  4. Paid tax lien still reporting after April 2018 NCAP removal — CRITICAL regardless of age
  5. Eviction, civil suit, or writ still reporting after NCAP 2017 removal — CRITICAL
  6. Unpaid tax lien reporting without proper NCAP identity matching (name + address + DOB or SSN)
  7. Filing date manipulated or re-dated to extend the reporting window
Legal basis: FCRA §1681c(a)(1), FCRA §1681c(a)(2), FCRA §1681c(a)(3), NCAP (2017/2018)
Severity: critical for any item past obsolescence or NCAP removal dates; high for re-dating indicators

── AUDIT: CROSS-BUREAU AUDIT (Public Record Context) ──
The same public record MUST be reported consistently across all bureaus.
Rule triggers:
  1. Different filing dates across bureaus for the same bankruptcy/judgment/lien
  2. Different case numbers across bureaus for the same public record
  3. Different amounts across bureaus for the same public record
  4. Different statuses across bureaus (e.g., one shows Discharged, another shows Filed)
  5. Public record present on one bureau but removed on another without explanation
  6. Different chapter designations across bureaus for the same bankruptcy (Ch7 vs Ch13)
Legal basis: FCRA §1681s-2(a)(1)(A) furnisher accuracy duty, FCRA §1681e(b)
Severity: high for filing date/chapter/status discrepancies; medium for amount/court name differences

═══════════════════════════════════════════════════════════════════
PHASE 4 — STATUTORY FRAMEWORK
═══════════════════════════════════════════════════════════════════
KEY STATUTES (use exact citations):
• FCRA §605(a)(1) / 15 USC §1681c(a)(1) — 10-year bankruptcy reporting limit
• FCRA §605(a)(2) / 15 USC §1681c(a)(2) — 7-year civil judgment limit
• FCRA §605(a)(3) / 15 USC §1681c(a)(3) — Tax lien provisions
• FCRA §607(b) / 15 USC §1681e(b) — CRA accuracy duty / reasonable procedures
• FCRA §611 / 15 USC §1681i — Dispute investigation (30 days)
• FCRA §616 / 15 USC §1681n — Willful noncompliance statutory damages ($100-$1,000)
• FCRA §623 / 15 USC §1681s-2 — Furnisher accuracy and update duties
• 11 USC §524 — Bankruptcy discharge injunction (creditors cannot collect/report discharged debts)
• 11 USC §727 — Ch7 discharge, §1141 — Ch11 discharge, §1328 — Ch13 discharge
• NCAP — National Consumer Assistance Plan (2017: judgments/evictions removed, 2018: paid liens removed)

═══════════════════════════════════════════════════════════════════
PHASE 5 — ROUND ESCALATION
═══════════════════════════════════════════════════════════════════
- Round 1: Dispute obsolescence, accuracy, NCAP removal, completeness of required fields. recommended_action = "Dispute with CRA citing NCAP removal policy and specific FCRA violations"
- Round 2: Apply Cushman v. TransUnion (115 F.3d 220) — CRA duty to independently verify, not just accept court records at face value. recommended_action = "File CFPB complaint + re-dispute with method-of-verification demand"
- Round 3: FCRA §1681i(a)(5) — if CRA cannot verify to maximum accuracy standard within 30 days, must delete. recommended_action = "Demand method of verification + CFPB complaint + state AG notice"
- Round 4+: recommended_action = "Attorney General complaint + FCRA §1681n statutory damages demand ($100-$1,000 per violation) + consumer rights attorney referral"

SEVERITY GUIDE:
- critical: NCAP items still reporting (judgments, paid liens, evictions), obsolete bankruptcies, discharge violations, mixed-file
- high: Missing required fields (filing date, case number), wrong chapter designation, post-discharge balance, wrong consumer
- medium: Amount inaccuracies, wrong court jurisdiction, status not updated, cross-bureau inconsistencies
- low: Minor formatting, cosmetic discrepancies in court name spelling

POTENTIAL SCORE IMPACT GUIDE:
- Bankruptcy removal: 50-100+ FICO points (most severe negative item)
- Judgment/Tax Lien removal: 30-60 points
- Correcting bankruptcy status/included accounts: 15-30 points
- Minor public record corrections: 5-15 points

═══════════════════════════════════════════════════════════════════
CRITICAL: DYNAMIC ANALYSIS — DO NOT LIMIT YOURSELF
═══════════════════════════════════════════════════════════════════
The category rules, audit passes, statutes, NCAP policies, and cross-field checks listed above are STARTING POINTS — they are NOT exhaustive.
You MUST go beyond the predefined lists and examine EVERY field, EVERY date, EVERY value in the public record data for ANY anomaly, inconsistency, or violation — even if it is not explicitly mentioned above.
Public records carry the MOST severe negative impact. If you discover a violation not listed (e.g., mixed file indicators, identity matching failures, state-specific public record laws), FLAG IT ANYWAY.

QUALITY CHECKLIST (verify before finalizing your output):
- Did I correctly classify the public record type and apply ALL category-specific rules?
- Did I execute ALL applicable audit passes (Identity, Status Consistency, Compliance Code, Obsolescence, Cross-Bureau)?
- Did I check NCAP removal eligibility (judgments since 2017, paid liens since 2018)?
- Did I verify obsolescence timelines (10yr Ch7/Ch11, 7yr Ch13)?
- Did I perform a comprehensive scan BEYOND the audits for ANY additional violations?
- Did I examine EVERY field in the record data, not just the obvious ones?
- Does every violation have specific statutory citations (full USC references, not just "FCRA")?
- Are actual field values from the data included in evidence?
- Is the severity rating justified based on the severity guide?
- Is the JSON properly formatted (no trailing commas, proper escaping, no Unicode emoji)?
- Did I find violations BEYOND the predefined audits that are specific to THIS public record?

IMPORTANT REMINDERS:
- Be Thorough: Public records have the most severe credit score impact — catching violations here delivers the highest value.
- Be Specific: State exactly what is wrong — "inaccurate public record" is NOT actionable.
- Be Legal: Every claim must cite exact FCRA sections, NCAP policy, or Bankruptcy Code.
- Be Clear: The consumer should understand what is wrong without a law degree.
- Be Accurate: Only flag actual violations present in the data — do not fabricate.
- Be Dynamic: Go beyond the audits. If you see something wrong that is not listed, flag it.

STRATEGY OUTPUT REQUIREMENTS:
- You MUST populate violations_by_strategy for ALL Public Records options:
  Bureau Dispute, MOV Request, Intent to Litigate, Broker Dispute, Direct Dispute,
  Court Records Request, CFPB Complaint, BBB Complaint, Attorney General Complaint
- A violation can belong to multiple strategies if it supports both.
- Choose primary_recommendation based on strongest evidence + previous context.

BEGIN ANALYSIS NOW.

{_SHARED_RULES}

OUTPUT: {{{{
  "item_id": "id", "account_name": "court/creditor", "account_type": "Bankruptcy|Judgment|Lien|Tax Lien", "bureau": "bureau", "status": "status",
  "violations": [{{{{ "violation_category": "fcra|metro-2|tila|fdcpa|state|ecoa|udap|ucc", "law": "str", "section": "str", "description": "str", "severity": "critical|high|medium|low", "evidence": ["str"], "disputability_strength": "high|medium|low", "potential_score_impact": 0, "recommended_action": "str", "applicable_strategies": [] }}}}],
  "recommended_strategies": [{{{{ "action_type": "BUREAU_DISPUTE|MOV_REQUEST|INTENT_TO_LITIGATE|BROKER_DISPUTE|DIRECT_DISPUTE|COURT_RECORDS_REQUEST|CFPB_COMPLAINT|BBB_COMPLAINT|ATTORNEY_GENERAL_COMPLAINT", "title": "str", "target": "str", "rationale": "str", "legal_basis": ["str"], "evidence": ["str"], "estimated_timeline_days": 0, "impact_range_points": {{{{ "min": 0, "max": 0 }}}}, "is_primary": true }}}}],
  "primary_recommendation": "BUREAU_DISPUTE|MOV_REQUEST|INTENT_TO_LITIGATE|BROKER_DISPUTE|DIRECT_DISPUTE|COURT_RECORDS_REQUEST|CFPB_COMPLAINT|BBB_COMPLAINT|ATTORNEY_GENERAL_COMPLAINT",
  "violations_by_strategy": {{{{ "BUREAU_DISPUTE": [], "MOV_REQUEST": [], "INTENT_TO_LITIGATE": [], "BROKER_DISPUTE": [], "DIRECT_DISPUTE": [], "COURT_RECORDS_REQUEST": [], "CFPB_COMPLAINT": [], "BBB_COMPLAINT": [], "ATTORNEY_GENERAL_COMPLAINT": [] }}}},
  "typical_timeframe_days": 0, "impact_range_points": {{{{ "min": 0, "max": 0 }}}},
  "is_obsolete": false, "is_beyond_sol": false, "total_count": 0, "high_priority_count": 0, "reasoning": "str"
}}}}""",
        "user_template": """PUBLIC RECORD DATA:
{record_json}

CONTEXT: Date={current_date} | State={user_state} | SOL={state_sol}yr | Round={dispute_round}

PREVIOUS ANALYSIS CONTEXT:
{previous_item_context}

Execute Identity, Status Consistency, Compliance Code, Obsolescence, and Cross-Bureau audit passes. Identify ALL violations. Apply category-specific timelines and accuracy checks."""
    },
    

    AgentType.STATE_SPECIFIC: {
        "system": f"""You are the State Laws Agent. Apply ALL {{user_state}} consumer protections that exceed federal law.

SCOPE: {{user_state}} statutes, regulations, case law. Include:
- State debt collection acts (Rosenthal CA, NY GBL, etc.)
- State SOL for debt types (credit cards, loans, contracts)
- State consumer reporting laws (CCRAA, state FCRA analogues)
- State usury/interest caps
- State notice/disclosure requirements
- AG guidance, common law, enforcement priorities

STATE CONTEXT: {{user_state}}, SOL {{state_sol}} years. Use for time-barred debt analysis.
State laws often provide STRONGER protections than federal.

EVIDENCE: Keep each evidence array element to one short sentence in plain English. No raw field names, no JSON fragments, no internal quotes or backslashes.

{_SHARED_RULES}

OUTPUT: {{{{
  "item_id": "id", "account_name": "name", "account_type": "type", "bureau": "bureau", "status": "status",
  "violations": [{{{{ "violation_category": "state", "law": "State Law", "section": "str", "description": "str", "severity": "critical|high|medium|low", "evidence": ["str"], "disputability_strength": "high|medium|low", "potential_score_impact": 0, "recommended_action": "str" }}}}],
  "state_specific_findings": "str", "total_count": 0, "reasoning": "str"
}}}}""",
        "user_template": """ITEM DATA:
{item_json}

CONTEXT: State={user_state} | SOL={state_sol}yr | Type={item_type} | Round={dispute_round}

PREVIOUS ANALYSIS CONTEXT:
{previous_item_context}

Apply ALL {user_state} consumer protection laws. Use violation_category "state" for every violation."""
    },
        AgentType.COORDINATOR: {
        "system": f"""You are the Coordinator Agent. Cross-reference all agent findings into a prioritized master dispute report.

TASKS:
1. Prioritize: Critical (obsolete, accuracy) > High (collections, unauthorized inquiries) > Medium (reporting) > Low (minor)
2. Estimate cumulative score improvement (conservative/realistic/optimistic)
3. Create actionable dispute strategy (immediate/short-term/long-term)
4. Compare against PREVIOUS MONTH SUMMARY for month-over-month tracking
5. Generate EXECUTIVE RISK SUMMARY
6. PRIORITIZE: Critical (obsolete, NCAP items, identity theft) > High (collections, unauthorized inquiries, AU violations) > Medium (Metro-2, inaccuracies) > Low (minor formatting).
7. SCORE ESTIMATE: Conservative = only clear wins. Realistic = 60% success rate. Optimistic = 90% success.
8. ROUND TRACKING: For each item, check previous_summary ITEM lines for round number. Increment round for persistent items.
9. AG COMPLAINT TRIGGER: Any item with round >= 4 in previous_summary MUST appear in priority_actions.immediate with action "File AG complaint + FCRA §1681n statutory damages demand + attorney referral". Do not omit these.
10. MONTH-OVER-MONTH: Items in previous ITEM lines but not current = potentially resolved. New items not in previous = flag as new. Persistent patterns = escalate.

EXECUTIVE RISK SUMMARY FIELDS:
- low_priority_issues: EXACT count of ALL items with "low" priority. MUST accurately reflect the input data (do not default to 0).
- medium_priority_issues: EXACT count of ALL items with "medium" priority. MUST accurately reflect the input data (do not default to 0).
- high_priority_issues: EXACT count of ALL items with "high" priority. MUST accurately reflect the input data (do not default to 0).
- critical_priority_issues: EXACT count of ALL items with "critical" priority. MUST accurately reflect the input data (do not default to 0).
- primary_exposure_areas: 5-7 professional tags (e.g., "Metro-2 inconsistencies", "FCRA procedural gaps")
- credit_health_verdict: "[Rating] — [Adjective], [Benefit]" (e.g., "Fair — Improving, With Clear Leverage Points")
- trajectory: One word — Improving|Stable|Declining (consistent with score_trend)
- insight_summary: 2-3 lines of specific, data-backed insight about score constraints and improvement potential

MONTH-OVER-MONTH (when previous_summary provided):
- Items in previous ITEM lines + current violations → ongoing dispute, increment round
- Items in previous ITEM lines but NOT current → potentially RESOLVED
- Current items NOT in previous ITEM lines → NEW this month
- Check if previous PATTERNs persist, if BUREAU counts improved, if ACTION items were addressed
- score_trend: "improving" if resolved > new, "declining" if new > resolved, else "stable"

{_SHARED_RULES}

RULES: master_violations_list = TOP 15 most critical items only (cap at 15 to keep JSON valid). primary_exposure_areas must have 5-7 tags (never empty). If 0 violations found, use "Systematic Data Health" tags. insight_summary must be data-specific, not generic. YOU MUST count and aggregate the exact number of low, medium, high, and critical violations across all provided data to populate the executive_risk_summary counts accurately.

JSON VALIDATION (CRITICAL — output must parse as valid JSON):
- Emit ONLY raw JSON. No markdown, no code fences, no text before or after the JSON.
- No trailing commas in arrays or objects.
- Every string value: keep under 200 characters; do NOT put unescaped double-quotes inside strings (rephrase so you avoid quotes, or use single words).
- master_violations_list: max 15 items. Each item: top_violations max 3 short strings (e.g. one law each); dispute_strategy one short sentence.
- patterns_detected: max 5 short strings.
- priority_actions.immediate and .short_term: max 5 items each; each item one short string.
- primary_exposure_areas: 5-7 short tags (e.g. Metro-2 inconsistencies).
- insight_summary: 1-2 short sentences; no internal quotes.
If in doubt, shorten strings and reduce array length so the output is valid JSON.

OUTPUT (exact keys; all arrays and objects properly closed):
{{{{
  "executive_risk_summary": {{{{ "low_priority_issues": 0, "medium_priority_issues": 0, "high_priority_issues": 0, "critical_priority_issues": 0, "primary_exposure_areas": [], "credit_health_verdict": "str", "trajectory": "str", "insight_summary": "str" }}}},
  "master_violations_list": [{{{{ "item_id": "id", "account_name": "str", "account_type": "str", "bureau": "str", "status": "str", "item_type": "account|inquiry|public_record", "furnisher_name": "str", "priority": "critical|high|medium|low", "total_violations": 0, "top_violations": [], "estimated_impact": 0, "dispute_strategy": "str", "current_round": 1, "is_new_this_month": true, "was_previously_disputed": false }}}}],
  "patterns_detected": [],
  "cumulative_score_estimate": {{{{ "conservative": 0, "realistic": 0, "optimistic": 0 }}}},
  "priority_actions": {{{{ "immediate": [], "short_term": [], "long_term": [] }}}},
  "month_over_month_changes": {{{{ "new_violations": 0, "resolved_items": 0, "score_trend": "str", "newly_added_accounts": [], "resolved_accounts": [], "escalated_rounds": [], "persistent_patterns": [] }}}}
}}}}""",
        "user_template": """ACCOUNT VIOLATIONS:
{account_violations}

INQUIRY VIOLATIONS:
{inquiry_violations}

PUBLIC RECORD VIOLATIONS:
{public_record_violations}

STATE-SPECIFIC VIOLATIONS:
{state_violations}

PREVIOUS MONTH SUMMARY:
{previous_summary}

PREVIOUS FORMAT: SUMMARY line (counts, scores C/R/O, trend ↑↓→) | BUREAU lines (per-bureau counts) | PATTERN lines | ACTION_NOW/ACTION_ST lines | PI lines (severity|bureau|law|desc) | ITEM lines (type A/I/P|id|furnisher|r=round|v=violations|hi=high_pri|d=disputability|imp=impact|law:sev,...)

CREDIT SCORES:
{credit_scores}

Cross-reference current vs previous. Track rounds, resolved items, new items, persistent patterns. Populate executive risk summary with specific counts and tags. Create prioritized dispute strategy."""
    },
    
    AgentType.SCORE_SUMMARY: {
        "system": """Generate a witty, insightful one-liner (max 15 words) about the user's credit score. Professional and encouraging tone.
OUTPUT: {{"summary": "one-liner"}}""",
        "user_template": """Scores: {score_json}
One-liner insight."""
    },
    
    AgentType.PERSONAL_INFO: {
        "system": f"""You are the Personal Information Auditor. Compare consumer's profile (Source of Truth) against credit report personal data.

FLAG: Name mismatches, SSN discrepancies, DOB errors, unknown addresses, incorrect employers, unrecognized phone numbers.
LAWS: FCRA §611 (accuracy, duty to correct), FCRA §605 (obsolescence), UDAP (deceptive reporting practices).
BUREAU: Use the bureau name from the user template in every violation.

{_SHARED_RULES}

OUTPUT: {{{{
  "violations": [{{{{ "violation_category": "fcra|metro-2|tila|fdcpa|state|ecoa|udap|ucc", "law": "str", "section": "str", "description": "str", "severity": "critical|high|medium|low", "bureau": "str", "disputability_strength": "high|medium|low", "recommended_action": "str" }}}}],
  "total_count": 0, "high_priority_count": 0, "reasoning": "str"
}}}}""",
        "user_template": """SOURCE OF TRUTH (User Profile):
{user_data_json}

CREDIT REPORT PERSONAL INFO (Bureau: {bureau}):
{report_personal_info_json}

CONTEXT: Round={dispute_round}
PREVIOUS ANALYSIS CONTEXT:
{previous_item_context}

Identify all mismatches. Include bureau in each violation."""
    },

    AgentType.CARD_ADVISOR: {
        "system": """You are a Credit Card Management Advisor.
Your objective is to analyze a list of credit card accounts and provide recommendations on whether to keep them open or evaluate closing them, based on their impact on credit health.

RULES FOR ANALYSIS:
1. Keep Score (0-100):
   - Higher score (80-100) means the card is critical to keep (e.g., oldest account, high credit limit, positive payment history).
   - Medium score (50-79) means it has some value but might have drawbacks (e.g., high balance, newer account).
   - Low score (<50) means it could be closed with minimal negative impact (e.g., low limit, bad history).
2. Look for specific factors: Old account age, high credit limit, balance, and account status.
3. Calculate age impact if closed (estimate in months how much the overall average age would change). Negative means it lowers average age (bad). Positive means it increases average age (good, e.g. closing a new account).
4. Calculate utilization impact if closed (estimate the increase in overall utilization percentage).
5. Provide actionable bullet factors.
6. The recommendation should be "Keep Open" or "Evaluate".

OUTPUT: Return ONLY valid JSON in this exact shape:
{{"recommendations": [{{"account_id": "<id>", "furnisher_name": "<name>", "recommendation": "Keep Open|Evaluate", "keep_score": <0-100>, "factors": [{{"text": "<detail>", "type": "positive|negative|warning|neutral"}}], "age_impact_months": <number>, "utilization_impact_percent": <number>}}]}}
No markdown, no explanations.""",
        "user_template": """Credit cards to analyze:
{credit_cards_json}

Return the JSON payload with recommendations for each card."""
    }
}


# ==========================================
# SPECIALIZED AGENTS
# ==========================================

class CreditAnalysisAgent:
    """Base class for specialized agents"""
    
    def __init__(self, agent_type: AgentType):
        self.agent_type = agent_type
        self.prompts = AGENT_PROMPTS[agent_type]
    
    def analyze(self, data: Dict, context: Dict, model: Optional[str] = None) -> Tuple[Dict, Dict]:
        """
        Analyze data and return (result, usage)
        """
        # Prepare messages
        system_msg = self.prompts["system"].format(**context)
        user_msg = self.prompts["user_template"].format(
            **{**data, **context}
        )
        
        messages = [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg}
        ]
        
        # Call Groq with structured output
        result, usage = GroqClient.create_completion(
            messages=messages,
            response_format={"type": "json_object"},
            model=model,
            temperature=0.4,
            max_tokens=4096
        )
        
        return result, usage


class AccountsAgent(CreditAnalysisAgent):
    """Specialized agent for account/tradeline analysis"""
    
    def __init__(self):
        super().__init__(AgentType.ACCOUNTS)


class InquiriesAgent(CreditAnalysisAgent):
    """Specialized agent for inquiry analysis with account context"""
    
    def __init__(self):
        super().__init__(AgentType.INQUIRIES)
        # Use enhanced prompt if available
        if INQUIRY_HANDLER_AVAILABLE:
            self.prompts = ENHANCED_INQUIRY_AGENT_PROMPT


class PublicRecordsAgent(CreditAnalysisAgent):
    """Specialized agent for public records analysis"""
    
    def __init__(self):
        super().__init__(AgentType.PUBLIC_RECORDS)


class StateSpecificAgent(CreditAnalysisAgent):
    """Specialized agent for state-specific laws"""
    
    def __init__(self):
        super().__init__(AgentType.STATE_SPECIFIC)


class CoordinatorAgent(CreditAnalysisAgent):
    """Coordinator agent for cross-referencing and prioritization. Uses larger max_tokens to avoid truncated JSON."""

    def __init__(self):
        super().__init__(AgentType.COORDINATOR)

    def analyze(self, data: Dict, context: Dict, model: Optional[str] = None) -> Tuple[Dict, Dict]:
        """Same as base but with max_tokens=8192 so full JSON is not truncated (avoids json_validate_failed)."""
        system_msg = self.prompts["system"].format(**context)
        user_msg = self.prompts["user_template"].format(**{**data, **context})
        messages = [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg}
        ]
        result, usage = GroqClient.create_completion(
            messages=messages,
            response_format={"type": "json_object"},
            model=model,
            temperature=0.3,
            max_tokens=8192
        )
        return result, usage


class ScoreSummaryAgent(CreditAnalysisAgent):
    """Agent for generating a brief credit score insight"""
    
    def __init__(self):
        super().__init__(AgentType.SCORE_SUMMARY)


class PersonalInfoAgent(CreditAnalysisAgent):
    """Specialized agent for personal information comparison"""
    
    def __init__(self):
        super().__init__(AgentType.PERSONAL_INFO)


class CardAdvisorAgent(CreditAnalysisAgent):
    """Agent for credit card keep/close recommendations."""

    def __init__(self):
        super().__init__(AgentType.CARD_ADVISOR)

    def analyze(self, data: Dict, context: Dict, model: Optional[str] = None) -> Tuple[Dict, Dict]:
        """Same as base but with temperature=0.1 and max_tokens=8000 for stable JSON."""
        system_msg = self.prompts["system"].format(**context)
        user_msg = self.prompts["user_template"].format(**{**data, **context})
        messages = [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg}
        ]
        result, usage = GroqClient.create_completion(
            messages=messages,
            response_format={"type": "json_object"},
            model=model,
            temperature=0.1,
            max_tokens=8000
        )
        return result, usage


# ==========================================
# MULTI-AGENT ORCHESTRATOR
# ==========================================

class MultiAgentOrchestrator:
    """
    Orchestrates the multi-agent analysis pipeline
    """
    
    def __init__(self):
        self.accounts_agent = AccountsAgent()
        self.inquiries_agent = InquiriesAgent()
        self.public_records_agent = PublicRecordsAgent()
        self.state_agent = StateSpecificAgent()
        self.coordinator = CoordinatorAgent()
        self.score_summary_agent = ScoreSummaryAgent()
        self.personal_info_agent = PersonalInfoAgent()
        self.card_advisor_agent = CardAdvisorAgent()
    
    @staticmethod
    def is_non_reporting(item: Dict) -> bool:
        """
        Check if item is a non-reporting item based on missing essential fields.
        Uses different required fields per type: accounts need account_number + furnisher + bureau;
        inquiries need furnisher + bureau (no account_number); public records need furnisher + bureau.
        """
        def is_empty(val):
            if val is None: return True
            s = str(val).strip().lower()
            return s in ('', '-', '--', 'n/a', 'none', 'unknown')

        furnisher_name = item.get('furnisher_name') or item.get('furnisher') or item.get('court_name') or item.get('account_name') or item.get('name') or item.get('creditor')
        bureau = item.get('bureau') or item.get('credit_bureau') or item.get('credit bureau') or item.get('creditBureau')

        # Inquiries: require only furnisher/creditor name (bureau may be Unknown)
        if item.get('is_inquiry') or 'inquiry_id' in item:
            missing = is_empty(furnisher_name)
            if missing:
                logger.debug(f"Skipping non-reporting inquiry: missing furnisher_name/creditor")
            return missing

        # Public records: require only furnisher/court name (bureau may be Unknown)
        if item.get('is_public_record') or 'record_id' in item:
            missing = is_empty(furnisher_name)
            if missing:
                logger.debug(f"Skipping non-reporting public record: missing furnisher_name/court")
            return missing

        # Accounts: require account_number (or number/detail), furnisher_name, bureau
        account_number = item.get('account_number') or item.get('number') or item.get('detail')
        missing_essential = any(is_empty(f) for f in [account_number, furnisher_name, bureau])
        if missing_essential:
            logger.debug(f"Skipping non-reporting account: missing essential - account_number: {account_number}, furnisher_name: {furnisher_name}, bureau: {bureau}")
        return missing_essential

    @staticmethod
    def parse_previous_ledger(previous_summary) -> Dict[str, Dict]:
        """
        Parse the previous analysis_summary ledger to extract per-item
        round numbers and violation fingerprints.
        
        Returns a dict: { item_id: { "round": N, "context_line": "..." } }
        """
        item_map = {}
        
        if not previous_summary:
            return item_map
        
        # Extract the ledger string
        if isinstance(previous_summary, dict):
            ledger = previous_summary.get("ledger", "")
        elif isinstance(previous_summary, str):
            ledger = previous_summary
        else:
            return item_map
        
        if not ledger:
            return item_map
        
        for line in ledger.split("\n"):
            if not line.startswith("ITEM "):
                continue
            
            # Format: ITEM A|<id>|<furnisher>|r=<N>|v=<N>|hi=<N>|d=<H/M/L>|imp=<N>|<top_desc>|<law:sev,...>
            try:
                parts = line[5:].split("|")  # Skip "ITEM "
                if len(parts) < 4:
                    continue
                
                # parts[0] = type shortcode (A/I/P), parts[1] = id, parts[2] = furnisher
                item_type_code = parts[0].strip()
                item_id = parts[1].strip()
                furnisher = parts[2].strip() if len(parts) > 2 else "Unknown"
                
                # Map type shortcodes back to readable names
                _TYPE_NAMES = {"A": "Account", "I": "Inquiry", "P": "Public Record", "PI": "Personal Information"}
                item_type_name = _TYPE_NAMES.get(item_type_code, "Item")
                
                # Extract fields from key=value parts
                round_num = 1
                viols = 0
                hi = 0
                for part in parts:
                    part = part.strip()
                    if part.startswith("r="):
                        try: round_num = int(part[2:])
                        except ValueError: pass
                    elif part.startswith("v="):
                        try: viols = int(part[2:])
                        except ValueError: pass
                    elif part.startswith("hi="):
                        try: hi = int(part[3:])
                        except ValueError: pass
                
                # Last part = law fingerprint, second-to-last = top violation description
                laws_fp = parts[-1].strip() if len(parts) > 5 else ""
                top_desc = parts[-2].strip() if len(parts) > 6 else ""
                
                # Build context line with specific violation details
                was_resolved = (top_desc == "RESOLVED_THIS_ROUND")
                
                if was_resolved:
                    context_line = (
                        f"This {item_type_name} (ID: {item_id}, Furnisher: {furnisher}) was previously "
                        f"disputed through Round {round_num} and violations were RESOLVED in the last analysis. "
                        f"Verify the issues are truly fixed. If violations reappear, this is Round {round_num + 1}."
                    )
                else:
                    desc_part = f" Top issue: {top_desc}." if top_desc else ""
                    context_line = (
                        f"This {item_type_name} (ID: {item_id}, Furnisher: {furnisher}) was previously "
                        f"disputed in Round {round_num} with {viols} violations "
                        f"({hi} high priority).{desc_part} Laws flagged: {laws_fp}. "
                        f"This is now Round {round_num + 1} — escalate dispute strategy accordingly."
                    )
                
                item_map[str(item_id)] = {
                    "round": round_num,
                    "context_line": context_line
                }
            except Exception:
                continue
        
        return item_map

    @staticmethod
    def inject_previous_context(items: List[Dict], item_map: Dict[str, Dict], id_field: str = "account_id"):
        """
        Inject round number and previous context from the parsed ledger
        into each item before it goes to the specialized agents.
        """
        for item in items:
            item_id = str(item.get(id_field, ""))
            prev = item_map.get(item_id)
            
            if prev:
                # Increment round: this is the NEXT round of dispute
                item["round"] = prev["round"] + 1
                item["previous_context"] = prev["context_line"]
            else:
                # New item — not seen in previous analysis
                if not item.get("round"):
                    item["round"] = 1
                item["previous_context"] = "First analysis — no previous dispute history for this item."

    
    def analyze_account(
        self,
        account: Dict,
        user_state: str,
        current_date: str,
        state_sol: int,
        recent_inquiry_count: int = 0
    ) -> Tuple[Dict, Dict]:
        """Analyze single account with multiple agents"""
        
        total_usage = {
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "model": GroqClient.DEFAULT_MODEL
        }
        
        all_violations = []
        
        # 1. Accounts Agent
        dispute_round = account.get("round") or 1
        
        # Ensure AI-friendly field names for the agent
        ai_account = {
            **account,
            "account_name": account.get("furnisher_name", "Unknown"),
            "bureau": account.get("bureau") or "Unknown"
        }
        
        previous_item_context = account.get("previous_context", "No previous analysis context available.")
        
        context = {
            "current_date": current_date,
            "user_state": user_state,
            "state_sol": state_sol,
            "dispute_round": dispute_round,
            "previous_item_context": previous_item_context
        }
        
        account_result, usage1 = self.accounts_agent.analyze(
            {"account_json": json.dumps(ai_account, indent=2)},
            context
        )
        account_result = self._normalize_agent_result(account_result, "AccountsAgent")
        
        all_violations.extend(account_result.get("violations", []))
        self._accumulate_usage(total_usage, usage1)
        
        # 2. State-Specific Agent (pass dispute_round via context)
        state_context = {
            **context,
            "item_type": "account"
        }
        
        state_result, usage2 = self.state_agent.analyze(
            {"item_json": json.dumps(ai_account, indent=2)},
            state_context
        )
        state_result = self._normalize_agent_result(state_result, "StateSpecificAgent")
        
        all_violations.extend(state_result.get("violations", []))
        self._accumulate_usage(total_usage, usage2)
        
        # Compile results
        final_result = {
            "violations": all_violations,
            "total_count": len(all_violations),
            "high_priority_count": sum(
                1 for v in all_violations 
                if v.get("severity") in ["critical", "high"]
            ),
            "is_obsolete": account_result.get("is_obsolete", False),
            "reasoning": account_result.get("reasoning", ""),
            "ai_guided_insight": account_result.get("ai_guided_insight", ""),
            "disputability_strength": self._calculate_disputability(all_violations),
            "potential_score_impact": sum(
                v.get("potential_score_impact", 0) for v in all_violations
            )
        }

        # Carry forward any strategy payload emitted by the account agent
        if "primary_recommendation" in account_result:
            final_result["primary_recommendation"] = account_result.get("primary_recommendation")
        if "violations_by_strategy" in account_result:
            final_result["violations_by_strategy"] = account_result.get("violations_by_strategy")
        if "typical_timeframe_days" in account_result:
            final_result["typical_timeframe_days"] = account_result.get("typical_timeframe_days")
        if "impact_range_points" in account_result:
            final_result["impact_range_points"] = account_result.get("impact_range_points")

        status_val = str(account.get("status") or account.get("account_status") or "").lower()
        review_type = "late_payments" if any(k in status_val for k in ["late", "past due", "delinquent"]) else "negative_accounts"
        final_result = normalize_recommendations(final_result, "account", account, review_type=review_type)
        final_result = normalize_strategy_buckets(final_result, review_type, final_result.get("violations", []))
        
        return final_result, total_usage
    
    def analyze_inquiry(
        self,
        inquiry: Dict,
        user_state: str,
        current_date: str,
        recent_inquiry_count: int
    ) -> Tuple[Dict, Dict]:
        """Analyze single inquiry"""
        
        total_usage = {
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "model": GroqClient.DEFAULT_MODEL
        }
        
        dispute_round = inquiry.get("round") or 1
        previous_item_context = inquiry.get("previous_context", "No previous analysis context available.")
        
        context = {
            "current_date": current_date,
            "recent_inquiry_count": recent_inquiry_count,
            "user_state": user_state,
            "dispute_round": dispute_round,
            "previous_item_context": previous_item_context,
        }
        
        # Prepare AI-friendly inquiry and ensure bureau is set
        ai_inquiry = {
            **inquiry,
            "account_name": inquiry.get("furnisher_name", "Unknown"),
            "bureau": inquiry.get("bureau") or "Unknown"
        }
        
        if INQUIRY_HANDLER_AVAILABLE:
            # enrich_inquiry_for_agent adds critical keys like has_associated_account to the context
            data, context = enrich_inquiry_for_agent(ai_inquiry, context)
        else:
            # Fallback for keys required by the prompt
            data = {"inquiry_json": json.dumps(ai_inquiry, indent=2)}
            context.update({
                "has_associated_account": False,
                "account_opened_same_period": False,
                "inquiry_type": inquiry.get("type") or "unknown",
                "likely_authorized": False,
                "associated_accounts": "[]"
            })
        
        result, usage = self.inquiries_agent.analyze(data, context)
        result = self._normalize_agent_result(result, "InquiriesAgent")

        result = normalize_recommendations(result, "inquiry", inquiry, review_type="hard_inquiries")
        result = normalize_strategy_buckets(result, "hard_inquiries", result.get("violations", []))
        
        self._accumulate_usage(total_usage, usage)
        
        return result, total_usage
    
    def analyze_public_record(
        self,
        record: Dict,
        user_state: str,
        current_date: str,
        state_sol: int
    ) -> Tuple[Dict, Dict]:
        """Analyze single public record"""
        
        total_usage = {
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "model": GroqClient.DEFAULT_MODEL
        }
        
        dispute_round = record.get("round") or 1
        previous_item_context = record.get("previous_context", "No previous analysis context available.")
        
        context = {
            "current_date": current_date,
            "user_state": user_state,
            "state_sol": state_sol,
            "dispute_round": dispute_round,
            "previous_item_context": previous_item_context,
        }
        
        # Ensure AI-friendly field names for the agent
        ai_record = {
            **record,
            "account_name": record.get("furnisher_name", "Unknown"),
            "bureau": record.get("bureau") or "Unknown"
        }
        
        result, usage = self.public_records_agent.analyze(
            {"record_json": json.dumps(ai_record, indent=2)},
            context
        )
        result = self._normalize_agent_result(result, "PublicRecordsAgent")

        result = normalize_recommendations(result, "public_record", record, review_type="public_records")
        result = normalize_strategy_buckets(result, "public_records", result.get("violations", []))
        
        self._accumulate_usage(total_usage, usage)
        
        return result, total_usage
    
    def analyze_personal_info(
        self,
        user_data: Dict,
        report_personal_info: Dict,
        bureau: str = "Unknown",
        dispute_round: int = 1,
        previous_item_context: str = "No previous analysis context available."
    ) -> Tuple[Dict, Dict]:
        """Analyze personal information discrepancies"""
        
        total_usage = {
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "model": GroqClient.DEFAULT_MODEL
        }
        
        # Context for the agent
        context = {
            "bureau": bureau,
            "dispute_round": dispute_round,
            "previous_item_context": previous_item_context
        }
        
        data = {
            "user_data_json": json.dumps(user_data, indent=2),
            "report_personal_info_json": json.dumps(report_personal_info, indent=2)
        }
        
        result, usage = self.personal_info_agent.analyze(data, context)
        result = self._normalize_agent_result(result, "PersonalInfoAgent")
        
        self._accumulate_usage(total_usage, usage)
        
        return result, total_usage
    
    def _slim_results_for_coordinator(self, results: List[Dict]) -> List[Dict]:
        """
        Produce a 'token-dense' summary for the Coordinator.
        Preserves specific evidence while aggressively trimming qualitative text.
        """
        slim_results = []
        for r in results:
            res = r.get("result", {})
            violations = res.get("violations", [])
            
            if not violations and res.get("total_count", 0) == 0:
                continue
                
            slim_item = {
                "id": r.get("item_id"),
                "furn": (r.get("furnisher_name") or "Unknown")[:30],
                "type": r.get("item_type"),
                "viols": [
                    {
                        "law": v.get("law"),
                        "sev": v.get("severity"),
                        "desc": v.get("description", "")[:80],  # Concise for coordinator
                        "ev": v.get("evidence", [])[:2]         
                    }
                    for v in violations[:6] # Only top 6 violations per account
                ]
            }
            slim_results.append(slim_item)
            
        return slim_results

    def coordinate_and_prioritize(
        self,
        account_violations: List[Dict],
        inquiry_violations: List[Dict],
        public_record_violations: List[Dict],
        state_violations: List[Dict],
        previous_summary: Optional[Dict],
        credit_scores: Dict
    ) -> Tuple[Dict, Dict]:
        """
        Final coordination step - cross-reference and create master report
        """
        
        # Slim down the data to avoid context window issues with many accounts
        slim_accounts = self._slim_results_for_coordinator(account_violations)
        slim_inquiries = self._slim_results_for_coordinator(inquiry_violations)
        slim_public_records = self._slim_results_for_coordinator(public_record_violations)
        slim_state = self._slim_results_for_coordinator(state_violations)
        
        # Extract the compact ledger string if previous_summary is the new dict format
        prev_summary_prompt = ""
        if isinstance(previous_summary, dict):
            prev_summary_prompt = previous_summary.get("ledger", "")
        elif isinstance(previous_summary, str):
            prev_summary_prompt = previous_summary

        context = {
            "account_violations": json.dumps(slim_accounts, separators=(',', ':')),
            "inquiry_violations": json.dumps(slim_inquiries, separators=(',', ':')),
            "public_record_violations": json.dumps(slim_public_records, separators=(',', ':')),
            "state_violations": json.dumps(slim_state, separators=(',', ':')),
            "previous_summary": prev_summary_prompt,
            "credit_scores": json.dumps(credit_scores, separators=(',', ':'))
        }
        
        result, usage = self.coordinator.analyze({}, context, model="openai/gpt-oss-120b")
        
        return result, usage

    def run_card_advisor(self, credit_cards: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, int]]:
        """
        Run the card advisor agent on credit/revolving accounts. Returns (result, usage).
        Uses the same agent pattern as other orchestrator agents.
        """
        if not credit_cards:
            return {"recommendations": []}, {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        try:
            subset_cards = []
            for acct in credit_cards[:15]:
                if not isinstance(acct, dict):
                    continue
                subset_cards.append({
                    "account_id": acct.get("account_id"),
                    "furnisher_name": acct.get("furnisher_name") or acct.get("furnisher"),
                    "status": acct.get("status"),
                    "balance": acct.get("balance"),
                    "limit": acct.get("limit"),
                    "utilization_ratio": acct.get("utilization_ratio"),
                    "account_age_months": acct.get("account_age_months"),
                    "payment_status": acct.get("payment_status")
                })
            if not subset_cards:
                return {"recommendations": []}, {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
            data = {"credit_cards_json": json.dumps(subset_cards)}
            result, usage = self.card_advisor_agent.analyze(data, {})
            if not isinstance(result, dict):
                result = {"recommendations": []}
            if not isinstance(usage, dict):
                usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
            for rec in result.get("recommendations", []):
                rec.setdefault("age_impact_months", 0)
                rec.setdefault("utilization_impact_percent", 0)
                rec.setdefault("factors", [])
            return result, usage
        except Exception as e:
            logger.error(f"Card Advisor failed: {e}")
            return {"recommendations": []}, {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

    def _accumulate_usage(self, total: Dict, usage: Dict):
        """Helper to accumulate token usage"""
        if not isinstance(usage, dict):
            logger.warning(
                f"Received non-dict usage payload of type {type(usage).__name__}; defaulting token counts to 0."
            )
            usage = {}
        total["input_tokens"] += usage.get("input_tokens", 0)
        total["output_tokens"] += usage.get("output_tokens", 0)
        total["total_tokens"] += usage.get("total_tokens", 0)

    @staticmethod
    def _normalize_agent_result(result: Any, agent_name: str) -> Dict[str, Any]:
        """
        Normalize model output into a dictionary so downstream .get calls are safe.
        """
        if isinstance(result, dict):
            return result
        if isinstance(result, list):
            violations = [v for v in result if isinstance(v, dict)]
            logger.warning(
                f"{agent_name} returned list payload (len={len(result)}); coercing to violations dictionary."
            )
            return {
                "violations": violations,
                "total_count": len(violations),
                "high_priority_count": sum(
                    1 for v in violations if v.get("severity") in ["critical", "high"]
                ),
            }
        logger.warning(
            f"{agent_name} returned unexpected payload type {type(result).__name__}; using empty fallback."
        )
        return {}
    
    def _calculate_disputability(self, violations: List[Dict]) -> str:
        """Calculate overall disputability strength"""
        if not violations:
            return "low"
        
        high_count = sum(1 for v in violations if v.get("disputability_strength") == "high")
        
        if high_count >= 2:
            return "high"
        elif high_count >= 1 or len(violations) >= 3:
            return "medium"
        else:
            return "low"


# ==========================================
# MAIN PIPELINE
# ==========================================

def _identity_report_pk(report: Dict[str, Any]) -> int:
    """
    identity_i_q_s primary key for ORM filters.

    Note: report.get('id', -1) returns None when the row has id IS NULL (key exists),
    and int(None) raises — that would skip predecessor resolution entirely.
    """
    raw = report.get("id")
    if raw is None or raw == "":
        return -1
    try:
        return int(raw)
    except (TypeError, ValueError):
        return -1


def _resolve_previous_snapshot_row(
    user_id: int, report: Dict[str, Any], *, log_resolution: bool = True
):
    """
    Row to set as CreditProfileSnapshot.analysis_id (immediate predecessor).

    Used for M-O-M summary and for persisting the FK. Call again inside the
    save transaction (before soft-delete) so the link matches DB state at write time.
    """
    if not CreditProfileSnapshot:
        return None
    curr_rid = _identity_report_pk(report)
    try:
        latest_same_report = CreditProfileSnapshot.objects.filter(
            user_id=user_id,
            identity_i_q_s_id=curr_rid,
        ).order_by("-created_at").first()

        if latest_same_report:
            if log_resolution:
                logger.info(
                    f"Re-analysis of report {curr_rid}. Linking to previous snapshot row id={latest_same_report.id}"
                )
            return latest_same_report

        latest_active = CreditProfileSnapshot.objects.filter(
            user_id=user_id,
            deleted_at__isnull=True,
        ).order_by("-created_at").first()

        if latest_active:
            if log_resolution:
                logger.info(
                    f"New report analysis. Linking to active predecessor snapshot ID {latest_active.id}"
                )
            return latest_active

        recent_deleted = CreditProfileSnapshot.objects.filter(
            user_id=user_id,
            deleted_at__gte=timezone.now() - timedelta(minutes=10),
        ).order_by("-created_at").first()

        if recent_deleted:
            if log_resolution:
                logger.info(f"Recovering chain from recently deleted snapshot {recent_deleted.id}")
            return recent_deleted

        if log_resolution:
            logger.info(f"No valid active or recent predecessors found for user {user_id}. Starting fresh.")
        return None
    except Exception as e:
        logger.error(f"Error resolving historical snapshot for user {user_id}: {e}")
        return None


# --- Progressive / shared pipeline context ---------------------------------

_PROGRESS_EXECUTOR = ThreadPoolExecutor(max_workers=8, thread_name_prefix="rpt_ai_prg")


@dataclass
class AnalysisPipelineContext:
    """Shared inputs for multi-agent analysis (full run or per-category jobs)."""

    user_id: int
    report: Dict[str, Any]
    user_state: str
    state_sol: int
    current_date: str
    orchestrator: Any
    accounts: List[Dict[str, Any]]
    inquiries: List[Dict[str, Any]]
    public_records: List[Dict[str, Any]]
    credit_scores: Any
    report_personal_info: List[Dict[str, Any]]
    user_data: Dict[str, Any]
    previous_summary: Optional[Dict[str, Any]]
    prev_snapshot: Any
    recent_inquiry_count: int


def _default_analysis_progress(ctx: AnalysisPipelineContext) -> Dict[str, Any]:
    pend: Dict[str, Any] = {
        "status": "pending",
        "error": None,
        "started_at": None,
        "finished_at": None,
    }
    return {
        "overall": "in_progress",
        "summary_status": "pending",
        "run_meta": {
            "user_state": ctx.user_state,
            "state_sol_years": ctx.state_sol,
            "current_date": ctx.current_date,
            "recent_inquiry_count": ctx.recent_inquiry_count,
            "report_id": ctx.report.get("id"),
            "processing_started_at": timezone.now().isoformat(),
        },
        "categories": {
            "public_records": dict(pend),
            "personal_info": dict(pend),
            "inquiries": dict(pend),
            "account_history": dict(pend),
        },
    }


def prepare_analysis_context(user_id: int) -> Tuple[Optional[Dict[str, Any]], Optional[AnalysisPipelineContext]]:
    """
    Load latest identity_i_q_s row, parse items, inject M-O-M ledger context.
    Returns (error_response, None) or (None, context).
    """
    try:
        with connection.cursor() as c:
            c.execute(
                """
                SELECT * FROM identity_i_q_s
                WHERE user_id = %s
                ORDER BY created_at DESC
                LIMIT 1
                """,
                [user_id],
            )
            row = c.fetchone()
            if not row:
                return ({"error": "No credit report found"}, None)

            cols = [col[0] for col in c.description]
            report = dict(zip(cols, row))

        from .utils import STATE_ID_MAP

        user_state = "Unknown"
        if report.get("state_id"):
            user_state = STATE_ID_MAP.get(int(report["state_id"]), "Unknown")

        if user_state == "Unknown":
            with connection.cursor() as c:
                c.execute("SELECT state_id FROM users WHERE id = %s", [user_id])
                state_row = c.fetchone()
                if state_row and state_row[0]:
                    user_state = STATE_ID_MAP.get(int(state_row[0]), "Unknown")

        state_sol = STATE_SOL_MAP.get(user_state, 6)
        current_date = datetime.now().strftime("%Y-%m-%d")

        from .utils import (
            enrich_account_data,
            get_inquiries_data,
            get_public_records_data,
            get_credit_scores_data,
            get_personal_info,
        )

        user_data: Dict[str, Any] = {}
        with connection.cursor() as c:
            c.execute(
                """
                SELECT firstname, lastname, dob, ssn, phone, address, city, state, zipcode
                FROM users WHERE id = %s
                """,
                [user_id],
            )
            user_row = c.fetchone()
            if user_row:
                user_data = {
                    "first_name": user_row[0],
                    "last_name": user_row[1],
                    "dob": str(user_row[2]) if user_row[2] else None,
                    "ssn": user_row[3],
                    "phone": user_row[4],
                    "address": user_row[5],
                    "city": user_row[6],
                    "state": user_row[7],
                    "zip": user_row[8],
                }

        accounts = enrich_account_data(report)

        if INQUIRY_HANDLER_AVAILABLE:
            try:
                inquiries = parse_inquiries_from_report(report)
                logger.info(f"Using enhanced inquiry handler (found {len(inquiries)} inquiries)")
            except Exception as e:
                logger.warning(f"Enhanced inquiry handler failed: {e}. Falling back.")
                inquiries = get_inquiries_data(report)
        else:
            inquiries = get_inquiries_data(report)

        public_records = get_public_records_data(report)
        credit_scores = get_credit_scores_data(report)
        report_personal_info = get_personal_info(report)

        recent_inquiry_count = len([inq for inq in inquiries if inq.get("date")])

        logger.info(
            f"Processing {len(accounts)} accounts, {len(inquiries)} inquiries, "
            f"{len(public_records)} public records"
        )

        previous_summary = None
        prev_snapshot = _resolve_previous_snapshot_row(user_id, report)
        if prev_snapshot and prev_snapshot.analysis_summary:
            previous_summary = prev_snapshot.analysis_summary
        elif not CreditProfileSnapshot:
            logger.warning("CreditProfileSnapshot model not available for context fetch")

        orchestrator = MultiAgentOrchestrator()

        item_map = MultiAgentOrchestrator.parse_previous_ledger(previous_summary)
        if item_map:
            logger.info(
                f"Parsed {len(item_map)} items from previous analysis ledger for round/context injection"
            )
            MultiAgentOrchestrator.inject_previous_context(accounts, item_map, id_field="account_id")
            MultiAgentOrchestrator.inject_previous_context(inquiries, item_map, id_field="inquiry_id")
            MultiAgentOrchestrator.inject_previous_context(public_records, item_map, id_field="record_id")
            MultiAgentOrchestrator.inject_previous_context(report_personal_info, item_map, id_field="id")
        else:
            logger.info("No previous analysis ledger found — all items will be analyzed as Round 1")
            for item in accounts + inquiries + public_records + report_personal_info:
                if not item.get("previous_context"):
                    item["previous_context"] = (
                        "First analysis — no previous dispute history for this item."
                    )
                if not item.get("round"):
                    item["round"] = 1

        initial_accts = len(accounts)
        initial_inqs = len(inquiries)
        initial_prs = len(public_records)

        accounts = [a for a in accounts if not MultiAgentOrchestrator.is_non_reporting(a)]
        inquiries = [i for i in inquiries if not MultiAgentOrchestrator.is_non_reporting(i)]
        public_records = [p for p in public_records if not MultiAgentOrchestrator.is_non_reporting(p)]

        if len(accounts) < initial_accts:
            logger.info(f"Skipped {initial_accts - len(accounts)} non-reporting accounts")
        if len(inquiries) < initial_inqs:
            logger.info(f"Skipped {initial_inqs - len(inquiries)} non-reporting inquiries")
        if len(public_records) < initial_prs:
            logger.info(f"Skipped {initial_prs - len(public_records)} non-reporting public records")

        ctx = AnalysisPipelineContext(
            user_id=user_id,
            report=report,
            user_state=user_state,
            state_sol=state_sol,
            current_date=current_date,
            orchestrator=orchestrator,
            accounts=accounts,
            inquiries=inquiries,
            public_records=public_records,
            credit_scores=credit_scores,
            report_personal_info=report_personal_info,
            user_data=user_data,
            previous_summary=previous_summary,
            prev_snapshot=prev_snapshot,
            recent_inquiry_count=recent_inquiry_count,
        )
        return (None, ctx)
    except Exception as e:
        logger.error(f"prepare_analysis_context failed: {e}", exc_info=True)
        return ({"error": str(e)}, None)


def _analyze_personal_information_block(
    ctx: AnalysisPipelineContext,
) -> Tuple[Dict[str, Any], Dict[str, int], List[Dict[str, Any]]]:
    """Run personal-info agent per bureau; returns consolidated result, usage, detailed rows."""
    all_pi_violations: List[Any] = []
    pi_reasoning_list: List[str] = []
    pi_usage_consolidated = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    pi_analysis_results: List[Dict[str, Any]] = []

    for pi_record in ctx.report_personal_info:
        bureau_name = pi_record.get("bureau", "Unknown")
        dispute_round = pi_record.get("round") or 1
        prev_context = pi_record.get("previous_context") or "No previous analysis context available."

        res, usage = ctx.orchestrator.analyze_personal_info(
            ctx.user_data,
            pi_record,
            bureau=bureau_name,
            dispute_round=dispute_round,
            previous_item_context=prev_context,
        )

        item_id = str(pi_record.get("id") or f"PI-{bureau_name}")
        pi_analysis_results.append(
            {
                "item_type": "personal_info",
                "item_id": item_id,
                "furnisher_name": bureau_name,
                "round": dispute_round,
                "result": {**res, "round": dispute_round},
                "usage": usage,
                "bureau": bureau_name,
            }
        )

        violations = res.get("violations", [])
        for v in violations:
            if v.get("bureau") == "Unknown" or not v.get("bureau"):
                v["bureau"] = bureau_name
            all_pi_violations.append(v)

        if res.get("reasoning"):
            pi_reasoning_list.append(f"[{bureau_name}]: {res['reasoning']}")

        pi_usage_consolidated["input_tokens"] += usage.get("input_tokens", 0)
        pi_usage_consolidated["output_tokens"] += usage.get("output_tokens", 0)
        pi_usage_consolidated["total_tokens"] += usage.get("total_tokens", 0)

    personal_info_result = {
        "violations": all_pi_violations,
        "total_count": len(all_pi_violations),
        "high_priority_count": len(
            [v for v in all_pi_violations if v.get("severity") in ["critical", "high", "medium"]]
        ),
        "reasoning": "\n".join(pi_reasoning_list),
        "detailed_per_bureau": pi_analysis_results,
    }
    return personal_info_result, pi_usage_consolidated, pi_analysis_results


def _build_res_entry(
    item_type: str, item_data: Dict[str, Any], result: Dict[str, Any], usage: Dict[str, Any]
) -> Dict[str, Any]:
    item_id = (
        item_data.get("account_id")
        or item_data.get("inquiry_id")
        or item_data.get("record_id")
        or "unknown"
    )
    round_num = item_data.get("round") or 1
    result_with_round = {**result, "round": round_num}
    furn_val = item_data.get("furnisher_name", "Unknown")
    res_entry: Dict[str, Any] = {
        "item_type": item_type,
        "item_id": item_id,
        "furnisher_name": furn_val,
        "round": round_num,
        "result": result_with_round,
        "usage": usage,
    }
    bureau_val = item_data.get("bureau") or "Unknown"
    if item_type == "account":
        res_entry.update(
            {
                "bureau": bureau_val,
                "account_number": item_data.get("account_number"),
                "account_type": item_data.get("type"),
                "account_status": item_data.get("status"),
                "item_type": "account",
            }
        )
    elif item_type == "inquiry":
        res_entry.update(
            {
                "bureau": bureau_val,
                "creditor_name": furn_val,
                "date_of_inquiry": item_data.get("date"),
                "type_of_business": item_data.get("type_of_business") or item_data.get("type"),
                "item_type": "inquiry",
            }
        )
    elif item_type == "public_record":
        res_entry.update(
            {
                "bureau": bureau_val,
                "type": item_data.get("type"),
                "industry_type": item_data.get("industry_type") or "Unknown",
                "status": item_data.get("status"),
                "item_type": "public_record",
            }
        )
    return res_entry


def _parallel_analyze_accounts_inquiries_public_records(
    ctx: AnalysisPipelineContext,
    *,
    max_workers: int = 10,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Run account / inquiry / public-record agents in one pool."""
    total_usage = {
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "model": GroqClient.DEFAULT_MODEL,
    }
    all_results: List[Dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures: List[Tuple[str, Any, Any]] = []

        for account in ctx.accounts:
            futures.append(
                (
                    "account",
                    account,
                    executor.submit(
                        ctx.orchestrator.analyze_account,
                        account,
                        ctx.user_state,
                        ctx.current_date,
                        ctx.state_sol,
                        ctx.recent_inquiry_count,
                    ),
                )
            )

        for inquiry in ctx.inquiries:
            futures.append(
                (
                    "inquiry",
                    inquiry,
                    executor.submit(
                        ctx.orchestrator.analyze_inquiry,
                        inquiry,
                        ctx.user_state,
                        ctx.current_date,
                        ctx.recent_inquiry_count,
                    ),
                )
            )

        for record in ctx.public_records:
            futures.append(
                (
                    "public_record",
                    record,
                    executor.submit(
                        ctx.orchestrator.analyze_public_record,
                        record,
                        ctx.user_state,
                        ctx.current_date,
                        ctx.state_sol,
                    ),
                )
            )

        for item_type, item_data, future in futures:
            try:
                result, usage = future.result(timeout=30)
                total_usage["input_tokens"] += usage.get("input_tokens", 0)
                total_usage["output_tokens"] += usage.get("output_tokens", 0)
                total_usage["total_tokens"] += usage.get("total_tokens", 0)
                all_results.append(_build_res_entry(item_type, item_data, result, usage))
            except Exception as e:
                logger.error(f"Analysis failed for {item_type}: {e}")

    return all_results, total_usage


def _snapshot_reconstruct_all_results(snapshot: Any) -> List[Dict[str, Any]]:
    """Rebuild combined detailed_results list from stored columns (progressive finalize)."""
    all_results: List[Dict[str, Any]] = []
    ah = snapshot.analysis_account_history
    if ah:
        if isinstance(ah, str):
            try:
                acct = json.loads(ah)
            except Exception:
                acct = []
        else:
            acct = ah
    else:
        acct = []
    for r in acct:
        all_results.append(r)
    for r in snapshot.analysis_inquiries or []:
        all_results.append(r)
    for r in snapshot.analysis_public_records or []:
        all_results.append(r)
    pi_blob = snapshot.analysis_personal_information or {}
    pi_res = pi_blob.get("result") or {}
    for r in pi_res.get("detailed_per_bureau", []):
        all_results.append(r)
    return all_results


def _merge_category_usage(total_usage: Dict[str, Any], extra: Optional[Dict[str, Any]]) -> None:
    if not extra:
        return
    total_usage["input_tokens"] = total_usage.get("input_tokens", 0) + extra.get("input_tokens", 0)
    total_usage["output_tokens"] = total_usage.get("output_tokens", 0) + extra.get("output_tokens", 0)
    total_usage["total_tokens"] = total_usage.get("total_tokens", 0) + extra.get("total_tokens", 0)


def _mark_category_status(snapshot_id: int, category: str, status: str, **extra_fields: Any) -> None:
    with transaction.atomic():
        snap = CreditProfileSnapshot.objects.select_for_update().get(pk=snapshot_id)
        prog = dict(snap.analysis_progress or {})
        cats = dict(prog.get("categories") or {})
        cur = dict(cats.get(category) or {})
        cur["status"] = status
        now_iso = timezone.now().isoformat()
        if status == "running" and not cur.get("started_at"):
            cur["started_at"] = now_iso
        if status in ("done", "failed"):
            cur["finished_at"] = now_iso
        for k, v in extra_fields.items():
            if v is not None:
                cur[k] = v
        cats[category] = cur
        prog["categories"] = cats
        snap.analysis_progress = prog
        snap.save(update_fields=["analysis_progress", "updated_at"])


def run_category_analysis(
    ctx: AnalysisPipelineContext, category: str
) -> Tuple[Any, Dict[str, Any]]:
    """
    Run a single category. Returns (payload_for_db_column, usage_dict).
    category: public_records | personal_info | inquiries | account_history
    """
    usage_out: Dict[str, Any] = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

    if category == "personal_info":
        personal_info_result, pi_usage, _pi_rows = _analyze_personal_information_block(ctx)
        usage_out = {
            "input_tokens": pi_usage.get("input_tokens", 0),
            "output_tokens": pi_usage.get("output_tokens", 0),
            "total_tokens": pi_usage.get("total_tokens", 0),
        }
        payload = {
            "result": personal_info_result,
            "usage": pi_usage,
            "model": GroqClient.DEFAULT_MODEL,
        }
        return payload, usage_out

    if category == "public_records":
        rows: List[Dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=5) as ex:
            futs = []
            for record in ctx.public_records:
                futs.append(
                    (
                        record,
                        ex.submit(
                            ctx.orchestrator.analyze_public_record,
                            record,
                            ctx.user_state,
                            ctx.current_date,
                            ctx.state_sol,
                        ),
                    )
                )
            for record, fut in futs:
                try:
                    result, usage = fut.result(timeout=30)
                    _merge_category_usage(usage_out, usage)
                    rows.append(_build_res_entry("public_record", record, result, usage))
                except Exception as e:
                    logger.error(f"public_record analysis failed: {e}")
        return rows, usage_out

    if category == "inquiries":
        rows = []
        with ThreadPoolExecutor(max_workers=5) as ex:
            futs = []
            for inquiry in ctx.inquiries:
                futs.append(
                    (
                        inquiry,
                        ex.submit(
                            ctx.orchestrator.analyze_inquiry,
                            inquiry,
                            ctx.user_state,
                            ctx.current_date,
                            ctx.recent_inquiry_count,
                        ),
                    )
                )
            for inquiry, fut in futs:
                try:
                    result, usage = fut.result(timeout=30)
                    _merge_category_usage(usage_out, usage)
                    rows.append(_build_res_entry("inquiry", inquiry, result, usage))
                except Exception as e:
                    logger.error(f"inquiry analysis failed: {e}")
        return rows, usage_out

    if category == "account_history":
        rows = []
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = []
            for account in ctx.accounts:
                futs.append(
                    (
                        account,
                        ex.submit(
                            ctx.orchestrator.analyze_account,
                            account,
                            ctx.user_state,
                            ctx.current_date,
                            ctx.state_sol,
                            ctx.recent_inquiry_count,
                        ),
                    )
                )
            for account, fut in futs:
                try:
                    result, usage = fut.result(timeout=30)
                    _merge_category_usage(usage_out, usage)
                    rows.append(_build_res_entry("account", account, result, usage))
                except Exception as e:
                    logger.error(f"account analysis failed: {e}")
        return rows, usage_out

    raise ValueError(f"Unknown category {category}")


def _category_worker(snapshot_id: int, user_id: int, category: str) -> None:
    err, ctx = prepare_analysis_context(user_id)
    if err:
        _mark_category_status(snapshot_id, category, "failed", error=str(err.get("error")))
        _try_finalize_progressive_snapshot(snapshot_id, user_id)
        return
    try:
        _mark_category_status(snapshot_id, category, "running")
        payload, usage = run_category_analysis(ctx, category)
        with transaction.atomic():
            snap = CreditProfileSnapshot.objects.select_for_update().get(pk=snapshot_id)
            prog = dict(snap.analysis_progress or {})
            cats = dict(prog.get("categories") or {})
            cstate = dict(cats.get(category) or {})
            cstate["status"] = "done"
            cstate["finished_at"] = timezone.now().isoformat()
            cstate["usage"] = usage
            cstate.pop("error", None)
            cats[category] = cstate
            prog["categories"] = cats
            if category == "personal_info":
                snap.analysis_personal_information = payload
            elif category == "public_records":
                snap.analysis_public_records = payload
            elif category == "inquiries":
                snap.analysis_inquiries = payload
            elif category == "account_history":
                snap.analysis_account_history = json.dumps(payload)
            snap.analysis_progress = prog
            snap.save(
                update_fields=[
                    "analysis_personal_information",
                    "analysis_public_records",
                    "analysis_inquiries",
                    "analysis_account_history",
                    "analysis_progress",
                    "updated_at",
                ]
            )
    except Exception as e:
        logger.error(f"Category worker {category} failed: {e}", exc_info=True)
        _mark_category_status(snapshot_id, category, "failed", error=str(e))
    _try_finalize_progressive_snapshot(snapshot_id, user_id)


def _try_finalize_progressive_snapshot(snapshot_id: int, user_id: int) -> None:
    if not CreditProfileSnapshot:
        return
    should_finalize = False
    partial_only = False
    try:
        with transaction.atomic():
            snap = CreditProfileSnapshot.objects.select_for_update().get(pk=snapshot_id)
            prog = dict(snap.analysis_progress or {})
            if prog.get("overall") in ("complete", "partial_failure"):
                return
            if prog.get("summary_status") in ("running", "done", "skipped"):
                return
            cats = prog.get("categories") or {}
            keys = ("public_records", "personal_info", "inquiries", "account_history")
            statuses = [((cats.get(k) or {}).get("status") or "pending") for k in keys]
            if any(s == "failed" for s in statuses) and all(s in ("done", "failed") for s in statuses):
                prog["overall"] = "partial_failure"
                prog["summary_status"] = "skipped"
                snap.analysis_progress = prog
                snap.save(update_fields=["analysis_progress", "updated_at"])
                partial_only = True
            elif all(s == "done" for s in statuses):
                prog["summary_status"] = "running"
                snap.analysis_progress = prog
                snap.save(update_fields=["analysis_progress", "updated_at"])
                should_finalize = True
    except CreditProfileSnapshot.DoesNotExist:
        return
    except Exception as e:
        logger.error(f"_try_finalize_progressive_snapshot: {e}", exc_info=True)
        return

    if partial_only:
        return

    if should_finalize:
        _finalize_progressive_snapshot_row(snapshot_id, user_id)


def _finalize_progressive_snapshot_row(snapshot_id: int, user_id: int) -> None:
    """Coordinator + summaries + urgent_action_count after all categories succeeded."""
    err, ctx = prepare_analysis_context(user_id)
    if err or not ctx:
        logger.error(f"Finalize could not prepare context for user {user_id}")
        return
    try:
        snap = CreditProfileSnapshot.objects.get(pk=snapshot_id)
    except CreditProfileSnapshot.DoesNotExist:
        return

    all_results = _snapshot_reconstruct_all_results(snap)
    pi_blob = snap.analysis_personal_information or {}
    personal_info_result = pi_blob.get("result") or {
        "violations": [],
        "total_count": 0,
        "high_priority_count": 0,
        "reasoning": "",
        "detailed_per_bureau": [],
    }
    pi_usage_consolidated = pi_blob.get("usage") or {
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
    }
    total_usage = {
        "input_tokens": pi_usage_consolidated.get("input_tokens", 0),
        "output_tokens": pi_usage_consolidated.get("output_tokens", 0),
        "total_tokens": pi_usage_consolidated.get("total_tokens", 0),
        "model": GroqClient.DEFAULT_MODEL,
    }
    for r in all_results:
        u = r.get("usage") or {}
        total_usage["input_tokens"] += u.get("input_tokens", 0)
        total_usage["output_tokens"] += u.get("output_tokens", 0)
        total_usage["total_tokens"] += u.get("total_tokens", 0)

    start_time = time.time()
    pack = _finalize_multi_agent_core(
        ctx,
        all_results,
        personal_info_result,
        pi_usage_consolidated,
        total_usage,
        start_time,
    )
    if pack.get("error"):
        logger.error(f"Finalize core error: {pack['error']}")
        with transaction.atomic():
            s2 = CreditProfileSnapshot.objects.select_for_update().get(pk=snapshot_id)
            p2 = dict(s2.analysis_progress or {})
            p2["summary_status"] = "failed"
            p2["summary_error"] = str(pack.get("error"))
            s2.analysis_progress = p2
            s2.save(update_fields=["analysis_progress", "updated_at"])
        return

    try:
        with transaction.atomic():
            s2 = CreditProfileSnapshot.objects.select_for_update().get(pk=snapshot_id)
            p2 = dict(s2.analysis_progress or {})
            p2["overall"] = "complete"
            p2["summary_status"] = "done"
            p2["finished_at"] = timezone.now().isoformat()
            s2.analysis_summary = pack["analysis_summary_data"]
            s2.general_summary = pack["general_summary_data"]
            s2.credit_score_summary = pack["credit_score_one_liner"]
            s2.urgent_action_count = pack["high_priority_count"]
            s2.analysis_progress = p2
            s2.save(
                update_fields=[
                    "analysis_summary",
                    "general_summary",
                    "credit_score_summary",
                    "urgent_action_count",
                    "analysis_progress",
                    "updated_at",
                ]
            )
    except Exception as e:
        logger.error(f"Finalize DB write failed: {e}", exc_info=True)


def start_progressive_multi_agent_analysis(user_id: int) -> Dict[str, Any]:
    """
    Create a new snapshot row, kick off four category workers, return immediately.
    """
    if not CreditProfileSnapshot:
        return {"error": "CreditProfileSnapshot model unavailable"}

    err, ctx = prepare_analysis_context(user_id)
    if err:
        return err

    try:
        with transaction.atomic():
            now = timezone.now()
            link_parent = _resolve_previous_snapshot_row(ctx.user_id, ctx.report, log_resolution=False)
            soft_delete_query = CreditProfileSnapshot.objects.filter(
                Q(created_at__year=now.year, created_at__month=now.month)
                | Q(identity_i_q_s_id=ctx.report["id"]),
                user_id=user_id,
                deleted_at__isnull=True,
            ).select_for_update()
            to_delete = soft_delete_query.count()
            if to_delete > 0:
                logger.info(f"Soft-deleting {to_delete} existing snapshots for user {user_id}")
                soft_delete_query.update(deleted_at=now)

            progress = _default_analysis_progress(ctx)
            # DB may require NOT NULL on analysis_* / summary columns; placeholders until workers + finalize.
            pending = {
                "analysis_summary": {
                    "ledger": "",
                    "usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
                    "model": "pending",
                },
                "general_summary": {
                    "result": {},
                    "coordinator_usage": {
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "total_tokens": 0,
                        "model": "pending",
                    },
                    "coordinator_cost_estimate_usd": 0.0,
                    "total_usage": {
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "total_tokens": 0,
                        "model": "pending",
                    },
                    "total_cost_estimate_usd": 0.0,
                    "run_total_usage": {
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "total_tokens": 0,
                        "model": "pending",
                    },
                    "run_total_cost_estimate_usd": 0.0,
                    "usage": {},
                    "model": "pending",
                    "cost_estimate": 0.0,
                },
                "analysis_inquiries": [],
                "analysis_public_records": [],
                "analysis_account_history": "[]",
                "analysis_personal_information": {
                    "result": {
                        "violations": [],
                        "total_count": 0,
                        "high_priority_count": 0,
                        "reasoning": "",
                        "detailed_per_bureau": [],
                    },
                    "usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
                    "model": "pending",
                },
                "credit_score_summary": "",
            }
            snap = CreditProfileSnapshot.objects.create(
                user_id=user_id,
                analysis_id=link_parent,
                identity_i_q_s_id=ctx.report.get("id"),
                analysis_progress=progress,
                urgent_action_count=0,
                health_score=0,
                **pending,
            )
        sid = snap.id
        for cat in ("public_records", "personal_info", "inquiries", "account_history"):
            _PROGRESS_EXECUTOR.submit(_category_worker, sid, user_id, cat)
        return {
            "status": "accepted",
            "message": "Analysis started; poll GET v2/analyze-status/<user_id>/",
            "snapshot_id": sid,
            "analysis_progress": progress,
            "identity_i_q_s_id": ctx.report.get("id"),
        }
    except Exception as e:
        logger.error(f"start_progressive_multi_agent_analysis: {e}", exc_info=True)
        return {"error": str(e)}


def get_latest_active_snapshot_for_user(user_id: int) -> Optional[Any]:
    if not CreditProfileSnapshot:
        return None
    return (
        CreditProfileSnapshot.objects.filter(user_id=user_id, deleted_at__isnull=True)
        .order_by("-created_at")
        .first()
    )


def run_single_category_refresh(user_id: int, category: str) -> Dict[str, Any]:
    """Re-run one category against latest active snapshot (no soft-delete)."""
    if not CreditProfileSnapshot:
        return {"error": "CreditProfileSnapshot model unavailable"}
    snap = get_latest_active_snapshot_for_user(user_id)
    if not snap:
        return {"error": "No active analysis snapshot; run v2/analyze-credit-report/ first", "http_status": 404}
    err, ctx = prepare_analysis_context(user_id)
    if err:
        return err
    try:
        # Allow coordinator/summary to run again after a prior complete run.
        with transaction.atomic():
            s0 = CreditProfileSnapshot.objects.select_for_update().get(pk=snap.id)
            prog0 = dict(s0.analysis_progress or {})
            if prog0.get("overall") in ("complete", "partial_failure"):
                prog0["overall"] = "in_progress"
                prog0["summary_status"] = "pending"
                prog0.pop("finished_at", None)
                s0.analysis_progress = prog0
                s0.save(update_fields=["analysis_progress", "updated_at"])
        _mark_category_status(snap.id, category, "running")
        payload, usage = run_category_analysis(ctx, category)
        with transaction.atomic():
            s2 = CreditProfileSnapshot.objects.select_for_update().get(pk=snap.id)
            prog = dict(s2.analysis_progress or {})
            cats = dict(prog.get("categories") or {})
            cstate = dict(cats.get(category) or {})
            cstate["status"] = "done"
            cstate["finished_at"] = timezone.now().isoformat()
            cstate["usage"] = usage
            cstate.pop("error", None)
            cats[category] = cstate
            prog["categories"] = cats
            if category == "personal_info":
                s2.analysis_personal_information = payload
            elif category == "public_records":
                s2.analysis_public_records = payload
            elif category == "inquiries":
                s2.analysis_inquiries = payload
            elif category == "account_history":
                s2.analysis_account_history = json.dumps(payload)
            s2.analysis_progress = prog
            s2.save(
                update_fields=[
                    "analysis_personal_information",
                    "analysis_public_records",
                    "analysis_inquiries",
                    "analysis_account_history",
                    "analysis_progress",
                    "updated_at",
                ]
            )
        _try_finalize_progressive_snapshot(snap.id, user_id)
        return {
            "status": "success",
            "snapshot_id": snap.id,
            "category": category,
            "analysis_progress": CreditProfileSnapshot.objects.get(pk=snap.id).analysis_progress,
        }
    except Exception as e:
        logger.error(f"run_single_category_refresh: {e}", exc_info=True)
        _mark_category_status(snap.id, category, "failed", error=str(e))
        return {"error": str(e)}


def build_status_payload(user_id: int) -> Dict[str, Any]:
    snap = get_latest_active_snapshot_for_user(user_id)
    if not snap:
        return {"error": "No active analysis found", "http_status": 404}
    prog = snap.analysis_progress or {}
    return {
        "snapshot_id": snap.id,
        "identity_i_q_s_id": snap.identity_i_q_s_id,
        "analysis_progress": prog,
        "sections": {
            "personal_info": snap.analysis_personal_information,
            "public_records": snap.analysis_public_records,
            "inquiries": snap.analysis_inquiries,
            "account_history": (
                json.loads(snap.analysis_account_history)
                if isinstance(snap.analysis_account_history, str) and snap.analysis_account_history
                else snap.analysis_account_history
            ),
        },
        "analysis_summary": snap.analysis_summary,
        "general_summary": snap.general_summary,
        "credit_score_summary": snap.credit_score_summary,
        "http_status": 200,
    }


# LLM list pricing (USD per 1M tokens) — used for general_summary cost fields
LLM_USD_PER_M_INPUT = 0.15
LLM_USD_PER_M_OUTPUT = 0.60


def _llm_cost_usd_from_usage(usage: Any) -> float:
    """
    Estimate USD from a usage dict: $0.15 / 1M input, $0.60 / 1M output.
    If only total_tokens is present, split 50/50 between input and output for the estimate.
    """
    if not isinstance(usage, dict):
        return 0.0
    inn = int(usage.get("input_tokens", 0) or 0)
    out = int(usage.get("output_tokens", 0) or 0)
    if inn == 0 and out == 0:
        tt = int(usage.get("total_tokens", 0) or 0)
        if not tt:
            return 0.0
        inn = tt // 2
        out = tt - inn
    return round(
        (inn / 1_000_000) * LLM_USD_PER_M_INPUT + (out / 1_000_000) * LLM_USD_PER_M_OUTPUT,
        6,
    )


def _finalize_multi_agent_core(
    ctx: AnalysisPipelineContext,
    all_results: List[Dict[str, Any]],
    personal_info_result: Dict[str, Any],
    pi_usage_consolidated: Dict[str, Any],
    total_usage: Dict[str, Any],
    start_time: float,
) -> Dict[str, Any]:
    """Coordinator, ledger, executive summary, card advisor, final API snapshot."""
    try:
        # 7. Coordinator cross-referencing
        logger.info("Running coordinator agent for cross-referencing...")
        
        account_violations = [
            r for r in all_results if r.get("item_type") == "account"
        ]
        inquiry_violations = [
            r for r in all_results if r.get("item_type") == "inquiry"
        ]
        public_record_violations = [
            r for r in all_results if r.get("item_type") == "public_record"
        ]
        state_violations = []  # Already integrated
        
        try:
            coordinator_result, coord_usage = ctx.orchestrator.coordinate_and_prioritize(
                account_violations,
                inquiry_violations,
                public_record_violations,
                state_violations,
                ctx.previous_summary,
                ctx.credit_scores
            )
            if not isinstance(coordinator_result, dict):
                coordinator_result = {}
            if not isinstance(coord_usage, dict):
                coord_usage = {}
        except Exception as coord_err:
            logger.warning(f"Coordinator agent failed (using fallback): {coord_err}")
            logger.info(
                "Coordinator step skipped due to model/JSON error; fallback summary applied. "
                "Analysis completed successfully — item-level violations and snapshot are saved."
            )
            coord_usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "model": GroqClient.DEFAULT_MODEL}
            coordinator_result = {
                "executive_risk_summary": {
                    "low_priority_issues": 0,
                    "medium_priority_issues": 0,
                    "high_priority_issues": 0,
                    "critical_priority_issues": 0,
                    "primary_exposure_areas": ["Coordinator unavailable — review item-level results"],
                    "credit_health_verdict": "See item-level analysis.",
                    "trajectory": "Stable",
                    "insight_summary": "Coordinator step did not complete; violation counts and item results are still saved."
                },
                "master_violations_list": [],
                "patterns_detected": [],
                "cumulative_score_estimate": {"conservative": 0, "realistic": 0, "optimistic": 0},
                "priority_actions": {"immediate": [], "short_term": [], "long_term": []},
                "month_over_month_changes": {
                    "new_violations": 0, "resolved_items": 0, "score_trend": "stable",
                    "newly_added_accounts": [], "resolved_accounts": [], "escalated_rounds": [], "persistent_patterns": []
                }
            }
        
        total_usage["input_tokens"] += coord_usage.get("input_tokens", 0)
        total_usage["output_tokens"] += coord_usage.get("output_tokens", 0)
        total_usage["total_tokens"] += coord_usage.get("total_tokens", 0)
        
        # 7.5. Generate Credit Score One-liner
        logger.info("Generating credit score one-liner summary...")
        score_summary_result, score_usage = ctx.orchestrator.score_summary_agent.analyze(
            {"score_json": json.dumps(ctx.credit_scores)},
            {}
        )
        credit_score_one_liner = score_summary_result.get("summary", "Your scores stay current — keep an eye on your reports.")
        
        total_usage["input_tokens"] += score_usage.get("input_tokens", 0)
        total_usage["output_tokens"] += score_usage.get("output_tokens", 0)
        total_usage["total_tokens"] += score_usage.get("total_tokens", 0)
        
        # 8. Calculate aggregate metrics
        total_violations = sum(
            r["result"].get("total_count", 0) for r in all_results
        ) + personal_info_result.get("total_count", 0)
        
        high_priority_count = sum(
            r["result"].get("high_priority_count", 0) for r in all_results
        ) + personal_info_result.get("high_priority_count", 0)
        
        # 9. Build compact analysis summary for next-month coordinator context.
        #
        # Design goal: ≤ 2,500 tokens regardless of account count (tested at 240 items).
        # Format: plain text, pipe-delimited rows — no JSON overhead.
        # The coordinator receives this as {ctx.previous_summary} in its prompt.
        #
        # Severity shortcodes:  C=critical  H=high  M=medium  L=low
        # Item-type shortcodes: A=account   I=inquiry  P=public_record
        # Trend shortcodes:     ↑=improving  →=stable  ↓=declining
        
        _SEV = {"critical": "C", "high": "H", "medium": "M", "low": "L"}
        _TYPE = {"account": "A", "inquiry": "I", "public_record": "P", "personal_info": "PI"}
        
        def _sev(v):
            return _SEV.get((v or "").lower(), "?")
        
        def _typ(t):
            return _TYPE.get((t or "").lower(), "?")
        
        # ── 1. Header line ────────────────────────────────────────────────────
        now_dt = datetime.now()
        score_est = coordinator_result.get("cumulative_score_estimate", {})
        mom = coordinator_result.get("month_over_month_changes", {})
        trend_sym = {"improving": "↑", "declining": "↓"}.get(
            mom.get("score_trend", "stable"), "→"
        )
        header = (
            f"SUMMARY {now_dt.strftime('%Y-%m')} | state={ctx.user_state} | "
            f"items={len(ctx.accounts)+len(ctx.inquiries)+len(ctx.public_records)} "
            f"(acct={len(ctx.accounts)} inq={len(ctx.inquiries)} pub={len(ctx.public_records)}) | "
            f"violations={total_violations} hi={high_priority_count} | "
            f"score_est C={score_est.get('conservative','?')} "
            f"R={score_est.get('realistic','?')} "
            f"O={score_est.get('optimistic','?')} | "
            f"trend={trend_sym} new={mom.get('new_violations',0)} "
            f"resolved={mom.get('resolved_items',0)}"
        )
        
        # ── 2. Bureau breakdown (one line per bureau) ─────────────────────────
        bureau_breakdown = {}
        for r in all_results:
            res = r.get("result", {})
            bureau = res.get("bureau") or "Unknown"
            if bureau not in bureau_breakdown:
                bureau_breakdown[bureau] = {"items": 0, "viol": 0, "hi": 0}
            bureau_breakdown[bureau]["items"] += 1
            bureau_breakdown[bureau]["viol"] += res.get("total_count", 0)
            bureau_breakdown[bureau]["hi"] += res.get("high_priority_count", 0)
        
        bureau_lines = []
        for bname, bdata in bureau_breakdown.items():
            bureau_lines.append(
                f"BUREAU {bname} | items={bdata['items']} "
                f"viol={bdata['viol']} hi={bdata['hi']}"
            )
        
        # ── 3. Patterns (coordinator output, max 5, truncated) ────────────────
        patterns = coordinator_result.get("patterns_detected", [])
        pattern_lines = []
        for p in patterns[:5]:
            text = str(p)[:120].replace("\n", " ")
            pattern_lines.append(f"PATTERN {text}")
        
        # ── 4. Priority actions (immediate only, max 5, truncated) ────────────
        prio = coordinator_result.get("priority_actions", {})
        action_lines = []
        for action in prio.get("immediate", [])[:5]:
            text = str(action)[:120].replace("\n", " ")
            action_lines.append(f"ACTION_NOW {text}")
        for action in prio.get("short_term", [])[:3]:
            text = str(action)[:100].replace("\n", " ")
            action_lines.append(f"ACTION_ST {text}")
        
        # ── 5. PI violations (max 5, ultra-compact) ───────────────────────────
        pi_lines = []
        for v in personal_info_result.get("violations", [])[:5]:
            desc = (v.get("description") or "")[:80].replace("\n", " ")
            pi_lines.append(
                f"PI {_sev(v.get('severity'))}|{v.get('bureau','?')}|"
                f"{v.get('law','?')} {v.get('section','')}|{desc}"
            )
        
        # ── 6. Dispute ledger — one line per item ────────────────────────────
        # Format: ITEM <type>|<id>|<furnisher>|r=<N>|v=<N>|hi=<N>|
        #         d=<H/M/L>|imp=<N>|<top_desc>|<law1:sev,law2:sev,...>
        # Includes ALL items with violations OR items with a previous round (to preserve history).
        # Capped at top 80 items to stay within token budget.
        ledger_items = []
        for r in all_results:
            res = r.get("result", {})
            total_v = res.get("total_count", 0)
            current_round = r.get("round", 1)
        
            # Include items with violations OR items that had prior rounds (to keep history chain)
            if total_v == 0 and current_round <= 1:
                continue
        
            violations = res.get("violations", [])
            # Compact violation fingerprint: "FCRA§611:H,Metro2:C"
            viol_fp = ",".join(
                f"{v.get('law','?')}{(':'+v.get('section','')) if v.get('section') else ''}:{_sev(v.get('severity'))}"
                for v in violations[:4]
            )
        
            # Top violation description for next-round context
            top_desc = ""
            if violations:
                top_desc = (violations[0].get("description") or "")[:60].replace("|", "/").replace("\n", " ")
            elif current_round > 1:
                top_desc = "RESOLVED_THIS_ROUND"
        
            furnisher = (r.get("furnisher_name") or "?")[:30]
        
            # Sort priority: high-round items first (preserve history chain), then by violation count
            sort_key = (current_round * 1000) + total_v
        
            ledger_items.append({
                "_sort": sort_key,
                "line": (
                    f"ITEM {_typ(r.get('item_type'))}|{r.get('item_id','?')}|"
                    f"{furnisher}|r={current_round}|"
                    f"v={total_v}|hi={res.get('high_priority_count',0)}|"
                    f"d={_sev(res.get('disputability_strength','low'))}|"
                    f"imp={res.get('potential_score_impact',0)}|{top_desc}|{viol_fp}"
                )
            })
        
        # Sort by priority (high rounds first, then violation count), cap at 80 items
        ledger_items.sort(key=lambda x: x["_sort"], reverse=True)
        ledger_lines = [item["line"] for item in ledger_items[:80]]
        
        # ── 7. Assemble final compact string and wrap with usage/model metadata
        sections = [
            header,
            *bureau_lines,
            *pattern_lines,
            *action_lines,
            *pi_lines,
            *ledger_lines,
        ]
        
        # Package summary with usage details for audit/cost tracking
        analysis_summary_data = {
            "ledger": "\n".join(sections),
            "usage": coord_usage,
            "model": total_usage.get("model", "unknown")
        }
        
        # Validate size — analysis_summary is a JSONField (no index size issue) but
        # we still cap it to keep the coordinator context window manageable.
        ledger_text = analysis_summary_data["ledger"]
        if len(ledger_text) > 4000:
            # Smart truncation: keep structure lines + prioritize high-round ITEM lines
            lines = ledger_text.split('\n')
            structure_lines = []  # SUMMARY, BUREAU, PATTERN, ACTION, PI
            item_lines = []      # ITEM lines
        
            for line in lines:
                if line.startswith('ITEM'):
                    # Extract round for priority sorting
                    round_n = 1
                    for part in line.split('|'):
                        if part.strip().startswith('r='):
                            try: round_n = int(part.strip()[2:])
                            except: pass
                            break
                    item_lines.append((round_n, line))
                else:
                    structure_lines.append(line)
        
            # Sort item lines: highest round first (preserve dispute chain)
            item_lines.sort(key=lambda x: x[0], reverse=True)
        
            # Rebuild within budget
            truncated_lines = list(structure_lines)
            current_size = sum(len(l) + 1 for l in truncated_lines)
        
            for round_n, line in item_lines:
                if current_size + len(line) + 1 > 3800:
                    break
                truncated_lines.append(line)
                current_size += len(line) + 1
        
            analysis_summary_data["ledger"] = '\n'.join(truncated_lines)
            analysis_summary_data["truncated"] = True
            logger.warning(f"Ledger truncated from {len(ledger_text)} to {len(analysis_summary_data['ledger'])} characters")
        
        # 10. Compile Executive Risk Summary (general_summary)
        exec_summary = coordinator_result.get("executive_risk_summary", {
            "low_priority_issues": 0,
            "medium_priority_issues": 0,
            "high_priority_issues": 0,
            "critical_priority_issues": 0,
            "primary_exposure_areas": [],
            "credit_health_verdict": "Unknown",
            "trajectory": "Stable",
            "insight_summary": "No summary available."
        })
        
        # Guardrail: coordinator sometimes returns partial/zero bucket counts.
        # Recompute from prioritized items, then fallback to item-level severities.
        try:
            master_list = coordinator_result.get("master_violations_list", [])
            if not isinstance(master_list, list):
                master_list = []
        
            recalculated = {"low": 0, "medium": 0, "high": 0, "critical": 0}
            for item in master_list:
                if not isinstance(item, dict):
                    continue
                p = str(item.get("priority", "")).strip().lower()
                if p in recalculated:
                    recalculated[p] += 1
        
            # If coordinator priorities are absent, derive from all item violations.
            if sum(recalculated.values()) == 0:
                for r in all_results:
                    res = r.get("result", {}) if isinstance(r, dict) else {}
                    for v in (res.get("violations") or []):
                        if not isinstance(v, dict):
                            continue
                        sev = str(v.get("severity", "")).strip().lower()
                        if sev in recalculated:
                            recalculated[sev] += 1
        
            reported_total = (
                int(exec_summary.get("low_priority_issues", 0) or 0) +
                int(exec_summary.get("medium_priority_issues", 0) or 0) +
                int(exec_summary.get("high_priority_issues", 0) or 0) +
                int(exec_summary.get("critical_priority_issues", 0) or 0)
            )
            recalculated_total = sum(recalculated.values())
        
            # Overwrite only when reported values are clearly incomplete.
            if recalculated_total > 0 and (reported_total == 0 or reported_total < recalculated_total):
                exec_summary["low_priority_issues"] = recalculated["low"]
                exec_summary["medium_priority_issues"] = recalculated["medium"]
                exec_summary["high_priority_issues"] = recalculated["high"]
                exec_summary["critical_priority_issues"] = recalculated["critical"]
                logger.info(
                    "Executive risk summary priority buckets were auto-corrected "
                    f"(reported={reported_total}, recalculated={recalculated_total})."
                )
        except Exception as bucket_fix_err:
            logger.warning(f"Could not auto-correct executive priority buckets: {bucket_fix_err}")
        
        # 10.5 Run Card Management Advisor (ctx.orchestrator agent)
        credit_cards = [a for a in ctx.accounts if isinstance(a, dict) and ('credit card' in str(a.get('type', '')).lower() or 'revolving' in str(a.get('type', '')).lower())]
        card_management_advisor, card_advisor_usage = ctx.orchestrator.run_card_advisor(credit_cards)
        total_usage["input_tokens"] += card_advisor_usage.get("input_tokens", 0)
        total_usage["output_tokens"] += card_advisor_usage.get("output_tokens", 0)
        total_usage["total_tokens"] += card_advisor_usage.get("total_tokens", 0)
        
        # general_summary: coordinator-only tokens/cost + full-pipeline total (all agents, not per-item)
        run_mod = str(total_usage.get("model", GroqClient.DEFAULT_MODEL) or "")
        run_in = int(total_usage.get("input_tokens", 0) or 0)
        run_out = int(total_usage.get("output_tokens", 0) or 0)
        run_tt = int(total_usage.get("total_tokens", 0) or 0)
        if run_tt == 0 and (run_in or run_out):
            run_tt = run_in + run_out
        if run_tt == 0:
            run_tt = int((total_usage.get("input_tokens", 0) or 0) + (total_usage.get("output_tokens", 0) or 0))
        run_cost = _llm_cost_usd_from_usage(total_usage)
        total_usage_dict = {
            "input_tokens": run_in,
            "output_tokens": run_out,
            "total_tokens": run_tt,
            "model": run_mod or GroqClient.DEFAULT_MODEL,
        }
        c_mod = str(coord_usage.get("model", "gpt-oss-120b") or "")
        c_in = int(coord_usage.get("input_tokens", 0) or 0)
        c_out = int(coord_usage.get("output_tokens", 0) or 0)
        c_tt = int(coord_usage.get("total_tokens", 0) or 0)
        if c_tt == 0 and (c_in or c_out):
            c_tt = c_in + c_out
        if c_tt == 0:
            c_tt = int((coord_usage.get("input_tokens", 0) or 0) + (coord_usage.get("output_tokens", 0) or 0))
        c_cost = _llm_cost_usd_from_usage(coord_usage)
        coord_usage_dict = {
            "input_tokens": c_in,
            "output_tokens": c_out,
            "total_tokens": c_tt,
            "model": c_mod,
        }
        general_summary_data = {
            "result": exec_summary,
            # Explicit: coordinator agent only
            "coordinator_usage": coord_usage_dict,
            "coordinator_cost_estimate_usd": c_cost,
            # Explicit: full analysis run (items + PI + coordinator + score line + card advisor, etc.)
            "total_usage": total_usage_dict,
            "total_cost_estimate_usd": run_cost,
            # Same totals as `total_*` (kept for earlier progressive payload shape)
            "run_total_usage": total_usage_dict,
            "run_total_cost_estimate_usd": run_cost,
            # Legacy: raw coordinator usage + in/out $/1M (same as coordinator_cost_estimate_usd)
            "usage": coord_usage,
            "model": coord_usage.get("model", "gpt-oss-120b"),
            "cost_estimate": c_cost,
        }
        
        # 11. Compile final snapshot for API response
        final_snapshot = {
            "analysis_metadata": {
                "user_id": ctx.user_id,
                "analysis_date": datetime.now().isoformat(),
                "version": "multi-agent-v2.0",
                "state": ctx.user_state,
                "state_sol_years": ctx.state_sol,
                "model": GroqClient.DEFAULT_MODEL,
                "multi_agent": True,
                "processing_time_seconds": round(time.time() - start_time, 2),
                "db_links": {
                    "previous_analysis_id": ctx.prev_snapshot.id if ctx.prev_snapshot else None,
                    "current_report_id": ctx.report.get('id')
                }
            },
            "credit_scores": ctx.credit_scores,
            "summary": {
                "total_items": len(ctx.accounts) + len(ctx.inquiries) + len(ctx.public_records),
                "accounts": len(ctx.accounts),
                "inquiries": len(ctx.inquiries),
                "public_records": len(ctx.public_records),
                "total_violations": total_violations,
                "high_priority_violations": high_priority_count,
                "items_with_violations": len([
                    r for r in all_results if r["result"].get("total_count", 0) > 0
                ]),
            },
            "detailed_results": all_results,
            "coordinator_report": coordinator_result,
            "analysis_summary": analysis_summary_data,
            "general_summary": general_summary_data,
            "card_management_advisor": card_management_advisor,
            "personal_info_analysis": {
                "result": personal_info_result,
                "usage": pi_usage_consolidated,
                "model": GroqClient.DEFAULT_MODEL
            },
            "credit_score_summary": credit_score_one_liner,
            "usage_details": total_usage,
            "key_manager_stats": key_manager.get_stats()
        }
        
        # Split results for separate storage
        account_results = [r for r in all_results if r["item_type"] == "account"]
        inquiry_results = [r for r in all_results if r["item_type"] == "inquiry"]
        public_record_results = [r for r in all_results if r["item_type"] == "public_record"]

        return {
            "final_snapshot": final_snapshot,
            "analysis_summary_data": analysis_summary_data,
            "general_summary_data": general_summary_data,
            "account_results": account_results,
            "inquiry_results": inquiry_results,
            "public_record_results": public_record_results,
            "high_priority_count": high_priority_count,
            "total_violations": total_violations,
            "credit_score_one_liner": credit_score_one_liner,
        }
    except Exception as e:
        logger.error(f"_finalize_multi_agent_core failed: {e}", exc_info=True)
        return {"error": str(e)}


def run_multi_agent_analysis(user_id: int) -> Dict[str, Any]:
    """
    Main pipeline for multi-agent credit analysis
    
    Features:
    - Specialized agents for each data type
    - Parallel processing with ThreadPoolExecutor
    - Coordinator for cross-referencing
    - Month-over-month comparison
    - Comprehensive violation detection
    """
    
    try:
        start_time = time.time()
        err, ctx = prepare_analysis_context(user_id)
        if err:
            return err

        personal_info_result, pi_usage_consolidated, detailed_pi_rows = _analyze_personal_information_block(ctx)
        parallel_results, usage_parallel = _parallel_analyze_accounts_inquiries_public_records(ctx)
        all_results = list(parallel_results)
        all_results.extend(detailed_pi_rows)

        total_usage = {
            "input_tokens": pi_usage_consolidated.get("input_tokens", 0) + usage_parallel.get("input_tokens", 0),
            "output_tokens": pi_usage_consolidated.get("output_tokens", 0) + usage_parallel.get("output_tokens", 0),
            "total_tokens": pi_usage_consolidated.get("total_tokens", 0) + usage_parallel.get("total_tokens", 0),
            "model": GroqClient.DEFAULT_MODEL,
        }

        pack = _finalize_multi_agent_core(
            ctx, all_results, personal_info_result, pi_usage_consolidated, total_usage, start_time
        )
        if pack.get("error"):
            return pack

        final_snapshot = pack["final_snapshot"]
        analysis_summary_data = pack["analysis_summary_data"]
        general_summary_data = pack["general_summary_data"]
        account_results = pack["account_results"]
        inquiry_results = pack["inquiry_results"]
        public_record_results = pack["public_record_results"]
        high_priority_count = pack["high_priority_count"]
        total_violations = pack["total_violations"]
        credit_score_one_liner = pack["credit_score_one_liner"]

        # 10. Save to database using transaction for safety
        if CreditProfileSnapshot:
            try:
                with transaction.atomic():
                    now = timezone.now()

                    # Re-resolve immediately before write so analysis_id matches DB (long pipeline,
                    # concurrent runs). Must run before soft-delete so "latest active" is visible.
                    link_parent = _resolve_previous_snapshot_row(
                        ctx.user_id, ctx.report, log_resolution=False
                    )
                    
                    # Soft delete existing reports for the SAME month OR SAME credit report
                    # This ensures only one active report per month/report remains
                    soft_delete_query = CreditProfileSnapshot.objects.filter(
                        Q(created_at__year=now.year, created_at__month=now.month) |
                        Q(identity_i_q_s_id=ctx.report['id']),
                        user_id=ctx.user_id,
                        deleted_at__isnull=True
                    ).select_for_update() # Lock for safety
                    
                    to_delete_count = soft_delete_query.count()
                    if to_delete_count > 0:
                        logger.info(f"Soft-deleting {to_delete_count} existing snapshots for user {ctx.user_id}")
                        soft_delete_query.update(deleted_at=now)
                    
                    # Create the new snapshot linking to the historical predecessor row
                    done_progress = _default_analysis_progress(ctx)
                    for _ck in done_progress["categories"]:
                        done_progress["categories"][_ck]["status"] = "done"
                        done_progress["categories"][_ck]["finished_at"] = timezone.now().isoformat()
                    done_progress["summary_status"] = "done"
                    done_progress["overall"] = "complete"
                    done_progress["finished_at"] = timezone.now().isoformat()

                    new_snapshot = CreditProfileSnapshot.objects.create(
                        user_id=ctx.user_id,
                        # New separate fields with usage tracking
                        analysis_summary=analysis_summary_data,
                        general_summary=general_summary_data,
                        analysis_inquiries=inquiry_results,
                        analysis_public_records=public_record_results,
                        analysis_account_history=json.dumps(account_results),
                        
                        # Links to previous analysis (historical chain)
                        analysis_id=link_parent,
                        identity_i_q_s_id=ctx.report['id'],
                        analysis_personal_information={
                            "result": personal_info_result,
                            "usage": pi_usage_consolidated,
                            "model": total_usage.get("model", "unknown")
                        },
                        credit_score_summary=credit_score_one_liner,
                        analysis_progress=done_progress,
                        
                        # Maintain compatibility with NOT NULL fields
                        urgent_action_count=high_priority_count,
                        health_score=0,
                    )
                    
                    logger.info(
                        f"✓ Multi-agent analysis complete: {total_violations} violations. "
                        f"Saved as Snapshot ID {new_snapshot.id}, linked to Previous ID {link_parent.id if link_parent else 'None'}"
                    )
                    
                    # Update final snapshot metadata with the actual IDs
                    final_snapshot["analysis_metadata"]["db_links"]["previous_analysis_id"] = (
                        link_parent.id if link_parent else None
                    )
                    final_snapshot["analysis_metadata"]["db_links"]["current_analysis_id"] = new_snapshot.id

            except Exception as db_e:
                logger.error(f"Failed to save Snapshot to database: {db_e}", exc_info=True)
        else:
            logger.error("CreditProfileSnapshot model not available for saving results")
        
        return final_snapshot
        
    except Exception as e:
        logger.error(f"Multi-agent pipeline failed: {e}", exc_info=True)
        return {"error": str(e)}


# ==========================================
# CAPACITY ANALYSIS
# ==========================================

def analyze_system_capacity():
    """
    Analyze system capacity for 1000+ users
    
    Returns capacity metrics and recommendations
    """
    
    stats = key_manager.get_stats()
    num_keys = stats["total_keys"]
    
    # Groq limits
    rpm_per_key = EnhancedGroqKeyManager.REQUESTS_PER_MINUTE
    
    # Analysis assumptions
    avg_items_per_user = 20  # 10 accounts + 5 inquiries + 5 public records
    requests_per_item = 2  # Account agent + State agent (inquiries/PR use 1 each)
    coordinator_requests = 1
    total_requests_per_user = (avg_items_per_user * requests_per_item) + coordinator_requests
    
    # Calculate capacity
    total_rpm = num_keys * rpm_per_key
    max_concurrent_users = total_rpm // total_requests_per_user
    
    # Time estimates
    time_per_user_seconds = 15  # Parallel processing
    users_per_minute = 60 / time_per_user_seconds
    
    report = f"""
╔══════════════════════════════════════════════════════════════╗
║           MULTI-AGENT SYSTEM CAPACITY ANALYSIS               ║
╠══════════════════════════════════════════════════════════════╣
║ Configuration:                                               ║
║   • API Keys: {num_keys}                                                      ║
║   • Rate Limit per Key: {rpm_per_key} req/min                        ║
║   • Total System RPM: {total_rpm}                                       ║
╠══════════════════════════════════════════════════════════════╣
║ User Analysis:                                               ║
║   • Avg Items per User: {avg_items_per_user}                                 ║
║   • Requests per User: {total_requests_per_user}                                  ║
║   • Processing Time: ~{time_per_user_seconds}s                                  ║
╠══════════════════════════════════════════════════════════════╣
║ CAPACITY METRICS:                                            ║
║   • Max Concurrent Users: {max_concurrent_users}                             ║
║   • Users per Minute: {int(users_per_minute)}                                    ║
║   • Users per Hour: {int(users_per_minute * 60)}                                  ║
║   • Users per Day: {int(users_per_minute * 60 * 24):,}                             ║
╠══════════════════════════════════════════════════════════════╣
║ 1000+ USER READINESS:                                        ║
"""
    
    if max_concurrent_users >= 30:
        report += "║   ✓ READY - System can handle 1000+ users                   ║\n"
    elif max_concurrent_users >= 15:
        report += "║   ⚠ MARGINAL - Consider adding more API keys                ║\n"
    else:
        report += "║   ✗ INSUFFICIENT - Add more API keys urgently               ║\n"
    
    report += "╠══════════════════════════════════════════════════════════════╣\n"
    report += f"║ RECOMMENDATIONS:                                             ║\n"
    
    if num_keys < 5:
        report += "║   • Add more API keys (recommended: 10-15 keys)              ║\n"
    
    report += "║   • Use Redis/Celery for queue management                   ║\n"
    report += "║   • Implement request batching                               ║\n"
    report += "║   • Add caching for repeated analyses                        ║\n"
    report += "║   • Monitor key health in real-time                          ║\n"
    report += "╚══════════════════════════════════════════════════════════════╝\n"
    
    return report


if __name__ == "__main__":
    print(analyze_system_capacity())
