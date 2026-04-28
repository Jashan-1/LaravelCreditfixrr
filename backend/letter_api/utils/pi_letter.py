# letter_api/utils/personal_info.py

# import os
# import json
# from dotenv import load_dotenv
# from crewai import Agent, Task, Crew
# from typing import Dict, Any, List
# import logging
# from datetime import datetime
# from threading import Lock
# from itertools import cycle
# import concurrent.futures
# import pandas as pd

# from langchain_groq import ChatGroq

# # --- Load Environment and Configure Dependencies ---
# load_dotenv()
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)

# try:
#     from langchain_openai import ChatOpenAI
# except ImportError:
#     raise ImportError("langchain_openai is not installed. Please install it with 'pip install langchain-openai'")

# # --- Reusable API Key Rotation Manager  ---
# # class OpenAIKeyManager:
# #     """Manages and rotates OpenAI API keys from environment variables."""
# #     _instance = None
# #     _lock = Lock()

# #     def __new__(cls):
# #         with cls._lock:
# #             if cls._instance is None:
# #                 cls._instance = super(OpenAIKeyManager, cls).__new__(cls)
# #                 cls._instance._initialized = False
# #         return cls._instance

# #     def __init__(self):
# #         if self._initialized: return
# #         with self._lock:
# #             if self._initialized: return
# #             self.keys = self._load_keys()
# #             if not self.keys:
# #                 raise ValueError("No OpenAI API keys found. Please set OPENAI_API_KEY in your .env file.")
# #             self.key_cycler = cycle(self.keys)
# #             self._initialized = True

# #     def _load_keys(self) -> list[str]:
# #         base_key = os.getenv("OPENAI_API_KEY")
# #         keys = [base_key] if base_key else []
# #         i = 1
# #         while True:
# #             key = os.getenv(f"OPENAI_API_KEY_{i}")
# #             if not key: break
# #             keys.append(key)
# #             i += 1
# #         return list(dict.fromkeys(filter(None, keys)))

# #     def get_key(self) -> str:
# #         with self._lock:
# #             return next(self.key_cycler)

# # key_manager = OpenAIKeyManager()




# # --------------  GROQ-ONLY KEY MANAGER --------------
# class GroqKeyManager:
#     _inst = None
#     _lock = Lock()

#     def __new__(cls):
#         with cls._lock:
#             if cls._inst is None:
#                 cls._inst = super().__new__(cls)
#                 cls._inst._init = False
#             return cls._inst

#     def __init__(self):
#         if self._init: return
#         with self._lock:
#             if self._init: return
#             self.keys = []
#             i = 1
#             while True:
#                 k = os.getenv(f"GROQ_API_KEY_{i}")
#                 if not k: break
#                 self.keys.append(k); i += 1
#             if not self.keys:
#                 raise RuntimeError("Export at least one GROQ_API_KEY_1")
#             self._cycler = cycle(self.keys)
#             logger.info("Loaded %d Groq key(s) for rotation", len(self.keys))
#             self._init = True

#     def get_key(self) -> str:
#         with self._lock:
#             key = next(self._cycler)
#             logger.debug("Rotated Groq key: %s…", key[:12])
#             return key

# key_manager = GroqKeyManager()

# GROQ_PRICING = {
#     "groq/openai/gpt-oss-20b":        {"input": 0.10 / 1e6, "output": 0.50 / 1e6},
#     "groq/openai/gpt-oss-120b":       {"input": 0.15 / 1e6, "output": 0.75 / 1e6},
#     "groq/deepseek-r1-distill-llama-70B": {"input": 0.75 / 1e6, "output": 0.99 / 1e6},
# }

# # --- Data Processing and Discrepancy Analysis (Unchanged) ---
# def standardize_date(date_str: str) -> str:
#     if not date_str: return "N/A"
#     for fmt in ('%B %d, %Y', '%Y-%m-%d'):
#         try:
#             return datetime.strptime(date_str, fmt).strftime('%m/%d/%Y')
#         except ValueError:
#             pass
#     return date_str

# def find_discrepancies(user_info: Dict[str, Any], bureau_data: Dict[str, Any]) -> List[str]:
#     discrepancies = []
#     # Handle empty middle name properly
#     name_parts = [user_info.get('FirstName', ''), user_info.get('MiddleName', ''), user_info.get('LastName', '')]
#     correct_name = " ".join([part for part in name_parts if part and part.strip()]).strip().upper()
#     bureau_name = str(bureau_data.get('Name', '')).strip().upper()
#     if correct_name != bureau_name and bureau_name:
#         discrepancies.append(f"**Incorrect Name:** Reported as `{bureau_name}`, but my legal name is `{correct_name}`.")
#     correct_dob = standardize_date(user_info.get('BirthDate', ''))
#     bureau_dob = standardize_date(bureau_data.get('DateOfBirth', ''))
#     if correct_dob != bureau_dob and bureau_dob != "N/A":
#         discrepancies.append(f"**Incorrect Date of Birth:** Reported as `{bureau_dob}`. My correct date of birth is `{correct_dob}`.")
#     correct_address = ' '.join(filter(None, [user_info.get('AddressLine1', ''), user_info.get('AddressLine2', ''), user_info.get('City', ''), user_info.get('State', ''), user_info.get('Zipcode', '')])).strip().upper()
#     bureau_address = str(bureau_data.get('CurrentAddress', '')).strip().upper()
#     if correct_address not in bureau_address and bureau_address not in ('-', ''):
#          discrepancies.append(f"**Incorrect Current Address:** You are reporting `{bureau_address}`. My correct address is `{correct_address}`.")
#     employer_data = bureau_data.get('Employer')
#     if employer_data:
#         if isinstance(employer_data, list) and len(employer_data) > 0:
#             discrepancies.append(f"**Unauthorized Employer Information:** You are reporting employer information without my consent. Under FCRA §1681b and Metro-2 standards, employer data should be removed from my credit report.")
#     previous_addresses = bureau_data.get('PreviousAddress')
#     if previous_addresses:
#         if isinstance(previous_addresses, list) and len(previous_addresses) > 0:
#             valid_addresses = [addr for addr in previous_addresses if addr and addr not in ['-', '', 'N/A']]
#             if valid_addresses:
#                 discrepancies.append(f"**Outdated Previous Address Information:** You are reporting previous address(es) that should be removed. Under FCRA §1681c(a)(5), please delete all accounts linked to these obsolete addresses: {', '.join(valid_addresses)}.")
#     return discrepancies

# # --- CrewAI Agent and Task Definitions ---

# class PersonalInfoDisputeAgents:
#     def letter_generator_agent(self, model_name: str = "groq/openai/gpt-oss-120b") -> Agent:
#         return Agent(
#             role='Expert Personal Information Dispute Letter Writer',
#             goal='Draft a formal, clear, and legally-grounded dispute letter to a credit bureau based on identified discrepancies.',
#             backstory='You are a paralegal specializing in the FCRA and Metro-2. You craft precise and effective dispute letters to compel credit bureaus to investigate and rectify inaccuracies.',
#             verbose=True,
#             allow_delegation=False,
#             llm=ChatGroq(model=model_name, groq_api_key=key_manager.get_key())
#         )

# class PersonalInfoDisputeTasks:
#     # --- MODIFIED: Signature updated to accept recipient_info and remove style ---
#     def generate_letter_task(self, agent: Agent, user_info: Dict[str, Any], recipient_info: Dict[str, str], discrepancies: List[str], round_num: int, tone: str) -> Task:
#         discrepancy_list = "\n- ".join(discrepancies)
#         current_date = datetime.now().strftime('%B %d, %Y')

#         # --- MODIFIED: Removed style_prompt, kept tone and round prompts ---
#         tone_map = {
#             "professional": "**TONE: Maintain a professional and formal tone.**",
#             "legal": "**TONE: Use precise legal terminology and an assertive tone.**",
#             "default": "**TONE: Adopt a standard, polite, and firm tone.**"
#         }
#         tone_prompt = tone_map.get(tone.lower(), tone_map["default"])

#         round_prompts = {
#             1: "**ROUND CONTEXT: This is an initial Round 1 dispute. Clearly state the inaccuracies and demand an investigation and correction under the FCRA.**",
#             2: "**ROUND CONTEXT: This is a Round 2 follow-up. Reference a prior attempt to correct these errors and state that the bureau has failed in its duty to ensure accuracy.**",
#             3: "**ROUND CONTEXT: This is a Round 3 escalation. Emphasize that this is the second failed attempt at correcting personal information inaccuracies. Cite continued violations of FCRA § 607(b) and § 611, and warn that further non-compliance will trigger complaints to the CFPB, FTC, and State AG.**",
#             4: "**ROUND CONTEXT: This is a Round 4 escalation. Highlight repeated bureau failure to meet its statutory duty to ensure maximum accuracy of personal identifiers (name, address, SSN, DOB). State that this pattern constitutes willful non-compliance under FCRA § 616 and § 617, making the bureau liable for damages.**",
#             5: "**ROUND CONTEXT: This is a Round 5 final notice. Declare intent to pursue legal remedies for willful and negligent violations of the FCRA if corrections are not made immediately. Demand deletion or full correction of disputed personal information, and include notice that litigation and formal complaints will follow within statutory timelines.**",
#             6: "**ROUND CONTEXT: This is a Round 6 or above escalation. Highlight repeated bureau failure to meet its statutory duty to ensure maximum accuracy of personal identifiers (name, address, SSN, DOB). State that this pattern constitutes willful non-compliance under FCRA § 616 and § 617, making the bureau liable for damages.**",
# }

#         round_prompt = round_prompts.get(round_num, f"**ROUND CONTEXT: This is a Round {round_num} follow-up. Escalate the tone, citing continued non-compliance with the FCRA.**")

#         return Task(
#             description=f"""
#                 **TASK:** Generate a complete and formal dispute letter in Markdown.

#                 **CRITICAL CONTEXT & RULES:**
#                 - {tone_prompt}
#                 - {round_prompt}

#                 **FORMATTING INSTRUCTION:**
#                 Structure the letter formally:
#                 1. Sender's information block (user data below).
#                 2. Today's date: {current_date}.
#                 3. Recipient's information block (bureau data below).
#                 4. A clear subject line, letter body, and formal closing.
#                 5. Refer to relevant laws (FCRA, Metro-2) to strengthen the dispute.

#                 **SENDER'S (USER'S) CORRECT INFORMATION:**
#                 - Name: {" ".join([part for part in [user_info['FirstName'], user_info.get('MiddleName', ''), user_info['LastName']] if part and part.strip()]).strip()}
#                 - Address: {user_info.get('AddressLine1', '')}, {user_info.get('AddressLine2', '')}, {user_info.get('City', '')}, {user_info.get('State', '')} {user_info.get('Zipcode', '')}
#                 - DOB: {standardize_date(user_info.get('BirthDate', ''))}
#                 - SSN: {user_info.get('SSN', '***-**-****')}

#                 **RECIPIENT INFORMATION:**
#                 {recipient_info['name']}
#                 {recipient_info['address']}

#                 **LETTER CONTENT:**
#                 The letter must list all of the following discrepancies:
#                 - {discrepancy_list}

#                 Conclude with a formal closing and the user's name.
#                 **Placeholder Rule:** Your final output MUST include `{{ driver_license }}`, `{{ ssn_image }}` and `{{ address_verification }}`  placeholders at the very end on three separate lines.

#                 **FINAL OUTPUT:**
#                 Your output must be ONLY the complete Markdown letter as a single string. Don't enclose it in ```json
#             """,
#             agent=agent,
#             expected_output="A complete dispute letter formatted in Markdown as a single string."
#         )

# # --- Main Workflow Orchestrator ---

# # MODEL_PRICING = {
# #     "gpt-5":       { "input": 1.25 / 1_000_000, "output": 10.00 / 1_000_000 },
# #     "gpt-5-mini":  { "input": 0.25 / 1_000_000, "output": 2.00 / 1_000_000 },
# #     "gpt-5-nano":  { "input": 0.05 / 1_000_000, "output": 0.40 / 1_000_000 },
# #     "gpt-5-chat-latest": { "input": 1.25 / 1_000_000, "output": 10.00 / 1_000_000 },
# #     "gpt-4.1":     { "input": 2.00 / 1_000_000, "output": 8.00 / 1_000_000 },
# #     "gpt-4.1-mini":{ "input": 0.40 / 1_000_000, "output": 1.60 / 1_000_000 },
# #     "gpt-4.1-nano":{ "input": 0.10 / 1_000_000, "output": 0.40 / 1_000_000 },
# #     "gpt-4o":      { "input": 2.50 / 1_000_000, "output": 10.00 / 1_000_000 },
# #     "gpt-4o-2024-05-13":{ "input": 5.00 / 1_000_000, "output": 15.00 / 1_000_000 },
# #     "gpt-4o-mini": { "input": 0.15 / 1_000_000, "output": 0.60 / 1_000_000 },
# #     "gpt-realtime":{ "input": 4.00 / 1_000_000, "output": 16.00 / 1_000_000 },
# #     "gpt-4o-realtime-preview":{ "input": 5.00 / 1_000_000, "output": 20.00 / 1_000_000 },
# #     "gpt-4o-mini-realtime-preview": { "input": 0.60 / 1_000_000, "output": 2.40 / 1_000_000 },
# #     "gpt-audio":   { "input": 0.60 / 1_000_000, "output": 2.40 / 1_000_000 },
# #     "gpt-4o-audio-preview": { "input": 2.50 / 1_000_000, "output": 10.00 / 1_000_000 },
# #     "gpt-4o-mini-audio-preview": { "input": 0.15 / 1_000_000, "output": 0.60 / 1_000_000 },
# # }


# def process_personal_info_letters(payload: Dict[str, Any]) -> Dict[str, Any]:
#     logger.info("Starting personal information dispute letter generation workflow.")

#     user_info = payload.get("UserInfo")
#     credit_report = payload.get("CreditReport", {}).get("PersonalInfo", {})
#     round_num = payload.get("round", 1)
#     tone = payload.get("tone", "professional")
#     creditbureaus_addresses = payload.get("creditbureausAddresses", {})
#     selected_addresses = payload.get("selectedCreditbureausAddresses", {})
#     DEFAULT_MODEL = "groq/openai/gpt-oss-120b" 
#     model_name = payload.get("model") or DEFAULT_MODEL

#     if not user_info or not credit_report:
#         return {"status": "error", "message": "Invalid payload structure."}

#     bureaus_to_dispute = []
#     for bureau_name, bureau_data in credit_report.items():
#         # Check if the user selected this bureau for a dispute
#         if str(bureau_data.get('checkbox', 'false')).lower() in ['true', '1']:
#             discrepancies = find_discrepancies(user_info, bureau_data)
            
#             if discrepancies:
#                 # 1. Initialize recipient info with a default
#                 recipient_info = {"name": bureau_name, "address": "Address not found."}
                
#                 # 2. Get the address data and the specific ID for the selected bureau
#                 bureau_address_data = creditbureaus_addresses.get(bureau_name)
#                 selected_address_id = selected_addresses.get(bureau_name) # e.g., for Equifax, this gets `5`

#                 # 3. Proceed if both the data block and a selected ID exist
#                 if bureau_address_data and selected_address_id:
#                     # Use the formal 'address_name' for the letter
#                     recipient_info["name"] = bureau_address_data.get("address_name", bureau_name)
                    
#                     # 4. Search the 'addresses' list to find the one with the matching ID
#                     found_address = next(
#                         (addr for addr in bureau_address_data.get("addresses", []) if addr.get("id") == selected_address_id), 
#                         None
#                     )
                    
#                     # 5. If the address is found, format it neatly
#                     if found_address:
#                         recipient_info["address"] = (
#                             f"{found_address.get('street', '')}\n"
#                             f"{found_address.get('city', '')}, {found_address.get('state_abbreviation', '')} {found_address.get('zipcode', '')}"
#                         ).strip()
                
#                 # 6. Append all the necessary info for the letter generation task
#                 bureaus_to_dispute.append({
#                     "bureau_name": bureau_name,
#                     "discrepancies": discrepancies,
#                     "recipient_info": recipient_info  # This now contains the dynamically selected address
#                 })
#     if not bureaus_to_dispute:
#         return {
#             "status": "success",
#             "letters_generated": 0,
#             "dispute_letters": {},
#             "model_used": model_name,
#             "token_usage": {
#                 "input_tokens": 0,
#                 "output_tokens": 0,
#                 "total_tokens": 0,
#                 "total_cost_usd": "$0.000000",
#                 "per_letter_breakdown": []
#             },
#             "timestamp": datetime.now().isoformat()
#         }

#     def generate_single_letter(dispute_info):
#         bureau_name = dispute_info["bureau_name"]
#         agents = PersonalInfoDisputeAgents()
#         tasks = PersonalInfoDisputeTasks()
#         letter_agent = agents.letter_generator_agent(model_name=model_name)
#         letter_task = tasks.generate_letter_task(
#             agent=letter_agent,
#             user_info=user_info,
#             recipient_info=dispute_info["recipient_info"],
#             discrepancies=dispute_info["discrepancies"],
#             round_num=round_num,
#             tone=tone,
#         )
#         crew = Crew(agents=[letter_agent], tasks=[letter_task], verbose=False)
#         try:
#             result_obj = crew.kickoff()
#             letter_content = str(result_obj)
#             usage = getattr(result_obj, "token_usage", None)
#             agent_model_name = getattr(letter_agent.llm, "model", model_name)
#             input_tokens = getattr(usage, "prompt_tokens", 0) if usage else 0
#             output_tokens = getattr(usage, "completion_tokens", 0) if usage else 0
#             total_tokens = getattr(usage, "total_tokens", 0) if usage else 0
#             # pricer = MODEL_PRICING.get(agent_model_name, MODEL_PRICING["gpt-4o-mini"])
#             pricer = GROQ_PRICING.get(agent_model_name, {"input": 0, "output": 0})
#             total_cost = (input_tokens * pricer['input']) + (output_tokens * pricer['output'])
#             return {
#                 "bureau_key": bureau_name.lower(),
#                 "letter_content": letter_content,
#                 "usage_metrics": {
#                     "model": agent_model_name,
#                     "input_tokens": input_tokens,
#                     "output_tokens": output_tokens,
#                     "total_tokens": total_tokens,
#                     "cost_usd": total_cost,
#                 }
#             }
#         except Exception as e:
#             logger.error(f"Error generating letter for {bureau_name}: {e}")
#             return {
#                 "bureau_key": bureau_name.lower(),
#                 "letter_content": f"Error: {e}",
#                 "usage_metrics": {}
#             }

#     final_dispute_letters = {}
#     all_usage_metrics = []

#     with concurrent.futures.ThreadPoolExecutor() as executor:
#         futures = [executor.submit(generate_single_letter, info) for info in bureaus_to_dispute]
#         for future in concurrent.futures.as_completed(futures):
#             result = future.result()
#             if result:
#                 final_dispute_letters[result['bureau_key']] = {"letter_content": result['letter_content']}
#                 if result.get("usage_metrics"):
#                     all_usage_metrics.append(result["usage_metrics"])

#     total_input_tokens = sum(m.get("input_tokens", 0) for m in all_usage_metrics)
#     total_output_tokens = sum(m.get("output_tokens", 0) for m in all_usage_metrics)
#     total_tokens = sum(m.get("total_tokens", 0) for m in all_usage_metrics)
#     total_cost = sum(m.get("cost_usd", 0.0) for m in all_usage_metrics)
#     all_models = sorted({m["model"] for m in all_usage_metrics if m.get("model")})
#     # Optionally, get all models used
#     # all_models = sorted(list(set(m.get("model", "") for m in all_usage_metrics if m.get("model"))))
#     # ---------- inside generate_single_letter ----------

#     return {
#         "status": "success",
#         "letters_generated": len(final_dispute_letters),
#         "dispute_letters": final_dispute_letters,
#         "model_used": model_name,
#         "token_usage": {
#             "input_tokens": int(total_input_tokens),
#             "output_tokens": int(total_output_tokens),
#             "total_tokens": int(total_tokens),
#             # "total_cost_usd": f"${total_cost:.6f}",
#             "total_cost_usd": f"{total_cost:.6f}",
#             "per_letter_breakdown": all_usage_metrics,
#         },
#         "timestamp": datetime.now().isoformat()
#     }




# letter_api/utils/personal_info.py

import os
import json
from dotenv import load_dotenv
from crewai import Agent, Task, Crew
from crewai.llm import LLM
from typing import Dict, Any, List
import logging
from datetime import datetime
from threading import Lock
from itertools import cycle
import concurrent.futures
import pandas as pd

# --- LiteLLM for Token & Cost Tracking ---
import litellm
from litellm import completion_cost

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

GROQ_PRICING = {
    "groq/openai/gpt-oss-20b":        {"input": 0.10 / 1e6, "output": 0.50 / 1e6},
    "groq/openai/gpt-oss-120b":       {"input": 0.15 / 1e6, "output": 0.75 / 1e6},
    "groq/deepseek-r1-distill-llama-70B": {"input": 0.75 / 1e6, "output": 0.99 / 1e6},
}

# --- GLOBAL TOKEN TRACKERS (Reset per task) ---
input_tokens = 0
output_tokens = 0
total_tokens = 0
cost = 0.0

# --- Groq API Key Manager ---
class GroqKeyManager:
    _inst = None
    _lock = Lock()

    def __new__(cls):
        with cls._lock:
            if cls._inst is None:
                cls._inst = super().__new__(cls)
                cls._inst._init = False
            return cls._inst

    def __init__(self):
        if self._init: return
        with self._lock:
            if self._init: return
            self.keys = []
            i = 1
            while True:
                k = os.getenv(f"GROQ_API_KEY_{i}")
                if not k: break
                self.keys.append(k); i += 1
            if not self.keys:
                raise RuntimeError("Export at least one GROQ_API_KEY_1")
            self._cycler = cycle(self.keys)
            logger.info("Loaded %d Groq key(s) for rotation", len(self.keys))
            self._init = True

    def get_key(self) -> str:
        with self._lock:
            key = next(self._cycler)
            logger.debug("Rotated Groq key: %s…", key[:12])
            return key

key_manager = GroqKeyManager()

# --- LiteLLM Success Callback to Capture Tokens & Cost ---
def track_litellm_usage(response):
    global input_tokens, output_tokens, total_tokens, cost
    try:
        usage = response.get("usage", {})
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)
        total_tokens = usage.get("total_tokens", 0)
        cost = completion_cost(response)
        logger.info(f"[LiteLLM] Tracked → in={input_tokens}, out={output_tokens}, total={total_tokens}, cost=${cost:.6f}")
    except Exception as e:
        logger.warning(f"[LiteLLM] Failed to extract usage: {e}")
        # Fallback estimation
        input_tokens = output_tokens = total_tokens = 0
        cost = 0.0

# Register callback ONCE at startup
litellm.success_callback = [track_litellm_usage]

# --- Data Processing and Discrepancy Analysis ---
def standardize_date(date_str: str) -> str:
    if not date_str: return "N/A"
    for fmt in ('%B %d, %Y', '%Y-%m-%d'):
        try:
            return datetime.strptime(date_str, fmt).strftime('%m/%d/%Y')
        except ValueError:
            pass
    return date_str

def find_discrepancies(user_info: Dict[str, Any], bureau_data: Dict[str, Any]) -> List[str]:
    discrepancies = []
    name_parts = [user_info.get('FirstName', ''), user_info.get('MiddleName', ''), user_info.get('LastName', '')]
    correct_name = " ".join([part for part in name_parts if part and part.strip()]).strip().upper()
    bureau_name = str(bureau_data.get('Name', '')).strip().upper()
    if correct_name != bureau_name and bureau_name:
        discrepancies.append(f"**Incorrect Name:** Reported as `{bureau_name}`, but my legal name is `{correct_name}`.")
    correct_dob = standardize_date(user_info.get('BirthDate', ''))
    bureau_dob = standardize_date(bureau_data.get('DateOfBirth', ''))
    if correct_dob != bureau_dob and bureau_dob != "N/A":
        discrepancies.append(f"**Incorrect Date of Birth:** Reported as `{bureau_dob}`. My correct date of birth is `{correct_dob}`.")
    correct_address = ' '.join(filter(None, [user_info.get('AddressLine1', ''), user_info.get('AddressLine2', ''), user_info.get('City', ''), user_info.get('State', ''), user_info.get('Zipcode', '')])).strip().upper()
    bureau_address = str(bureau_data.get('CurrentAddress', '')).strip().upper()
    if correct_address not in bureau_address and bureau_address not in ('-', ''):
         discrepancies.append(f"**Incorrect Current Address:** You are reporting `{bureau_address}`. My correct address is `{correct_address}`.")
    employer_data = bureau_data.get('Employer')
    if employer_data:
        if isinstance(employer_data, list) and len(employer_data) > 0:
            discrepancies.append(f"**Unauthorized Employer Information:** You are reporting employer information without my consent. Under FCRA §1681b and Metro-2 standards, employer data should be removed from my credit report.")
    previous_addresses = bureau_data.get('PreviousAddress')
    if previous_addresses:
        if isinstance(previous_addresses, list) and len(previous_addresses) > 0:
            valid_addresses = [addr for addr in previous_addresses if addr and addr not in ['-', '', 'N/A']]
            if valid_addresses:
                discrepancies.append(f"**Outdated Previous Address Information:** You are reporting previous address(es) that should be removed. Under FCRA §1681c(a)(5), please delete all accounts linked to these obsolete addresses: {', '.join(valid_addresses)}.")
    return discrepancies

# --- CrewAI Agent and Task Definitions ---

class PersonalInfoDisputeAgents:
    def letter_generator_agent(self, model_name: str = "groq/openai/gpt-oss-120b") -> Agent:
        return Agent(
            role='Expert Personal Information Dispute Letter Writer',
            goal='Draft a formal, clear, and legally-grounded dispute letter to a credit bureau based on identified discrepancies.',
            backstory='You are a paralegal specializing in the FCRA and Metro-2. You craft precise and effective dispute letters to compel credit bureaus to investigate and rectify inaccuracies.',
            verbose=True,
            allow_delegation=False,
            llm=LLM(model=model_name, api_key=key_manager.get_key())
        )

class PersonalInfoDisputeTasks:
    def generate_letter_task(self, agent: Agent, user_info: Dict[str, Any], recipient_info: Dict[str, str], discrepancies: List[str], round_num: int, tone: str, language: str = "English") -> Task:
        discrepancy_list = "\n- ".join(discrepancies)
        current_date = datetime.now().strftime('%B %d, %Y')

        tone_map = {
            "professional": f"**TONE: Maintain a professional and formal tone appropriate for {language}.**",
            "legal": f"**TONE: Use precise legal terminology and an assertive tone appropriate for {language}.**",
            "default": f"**TONE: Adopt a standard, polite, and firm tone appropriate for {language}.**"
        }
        tone_prompt = tone_map.get(tone.lower(), tone_map["default"])

        round_prompts = {
            1: "**ROUND CONTEXT: This is an initial Round 1 dispute. Clearly state the inaccuracies and demand an investigation and correction under the FCRA.**",
            2: "**ROUND CONTEXT: This is a Round 2 follow-up. Reference a prior attempt to correct these errors and state that the bureau has failed in its duty to ensure accuracy.**",
            3: "**ROUND CONTEXT: This is a Round 3 escalation. Emphasize that this is the second failed attempt at correcting personal information inaccuracies. Cite continued violations of FCRA § 607(b) and § 611, and warn that further non-compliance will trigger complaints to the CFPB, FTC, and State AG.**",
            4: "**ROUND CONTEXT: This is a Round 4 escalation. Highlight repeated bureau failure to meet its statutory duty to ensure maximum accuracy of personal identifiers (name, address, SSN, DOB). State that this pattern constitutes willful non-compliance under FCRA § 616 and § 617, making the bureau liable for damages.**",
            5: "**ROUND CONTEXT: This is a Round 5 final notice. Declare intent to pursue legal remedies for willful and negligent violations of the FCRA if corrections are not made immediately. Demand deletion or full correction of disputed personal information, and include notice that litigation and formal complaints will follow within statutory timelines.**",
            6: "**ROUND CONTEXT: This is a Round 6 or above escalation. Highlight repeated bureau failure to meet its statutory duty to ensure maximum accuracy of personal identifiers (name, address, SSN, DOB). State that this pattern constitutes willful non-compliance under FCRA § 616 and § 617, making the bureau liable for damages.**",
        }

        round_prompt = round_prompts.get(round_num, f"**ROUND CONTEXT: This is a Round {round_num} follow-up. Escalate the tone, citing continued non-compliance with the FCRA.**")

        return Task(
            description=f"""
                **TASK:** Generate a complete and formal dispute letter in Markdown.

                **LANGUAGE INSTRUCTION:** The entire letter MUST be written in **{language.upper()}**. 
                The list of discrepancies below is provided in English; you MUST translate these details contextually into professional {language} while maintaining the technical accuracy of the dates and data points.

                **CRITICAL CONTEXT & RULES:**
                - {tone_prompt}
                - {round_prompt}

                **FORMATTING INSTRUCTION:**
                Structure the letter formally:
                1. Sender's information block (user data below).
                2. Today's date: {current_date}.
                3. Recipient's information block (bureau data below).
                4. A clear subject line, letter body, and formal closing.
                5. Refer to relevant laws (FCRA, Metro-2) to strengthen the dispute.

                **SENDER'S (USER'S) CORRECT INFORMATION:**
                - Name: {" ".join([part for part in [user_info['FirstName'], user_info.get('MiddleName', ''), user_info['LastName']] if part and part.strip()]).strip()}
                - Address: {user_info.get('AddressLine1', '')}, {user_info.get('AddressLine2', '')}, {user_info.get('City', '')}, {user_info.get('State', '')} {user_info.get('Zipcode', '')}
                - DOB: {standardize_date(user_info.get('BirthDate', ''))}
                - SSN: {user_info.get('SSN', '***-**-****')}

                **RECIPIENT INFORMATION:**
                {recipient_info['name']}
                {recipient_info['address']}

                **LETTER CONTENT:**
                The letter must list all of the following discrepancies (Translate these descriptions to {language}):
                - {discrepancy_list}

                Conclude with a formal closing and the user's name.
                **Placeholder Rule:** Your final output MUST include `{{ driver_license }}`, `{{ ssn_image }}` and `{{ address_verification }}` placeholders at the very end on three separate lines. **DO NOT TRANSLATE THESE PLACEHOLDERS.**

                **FINAL OUTPUT:**
                Your output must be ONLY the complete Markdown letter as a single string in {language}. Don't enclose it in ```json.
            """,
            agent=agent,
            expected_output=f"A complete dispute letter formatted in Markdown as a single string in {language}."
        )


# --- Main Workflow Orchestrator ---

def process_personal_info_letters(payload: Dict[str, Any]) -> Dict[str, Any]:
    logger.info("Starting personal information dispute letter generation workflow.")

    user_info = payload.get("UserInfo")
    credit_report = payload.get("CreditReport", {}).get("PersonalInfo", {})
    
    # 1. Extract round number from payload (default to 1 if missing)
    round_num = payload.get("round", 1)
    
    tone = payload.get("tone", "professional")
    
    # Extract Language
    language = payload.get("language", "English")
    logger.info(f"Generating Personal Info Letters in: {language} | Round: {round_num}")

    creditbureaus_addresses = payload.get("creditbureausAddresses", {})
    selected_addresses = payload.get("selectedCreditbureausAddresses", {})
    DEFAULT_MODEL = "groq/openai/gpt-oss-120b" 
    model_name = payload.get("model") or DEFAULT_MODEL

    if not user_info or not credit_report:
        return {"status": "error", "message": "Invalid payload structure."}

    bureaus_to_dispute = []
    for bureau_name, bureau_data in credit_report.items():
        if str(bureau_data.get('checkbox', 'false')).lower() in ['true', '1']:
            discrepancies = find_discrepancies(user_info, bureau_data)
            
            if discrepancies:
                recipient_info = {"name": bureau_name, "address": "Address not found."}
                
                bureau_address_data = creditbureaus_addresses.get(bureau_name)
                selected_address_id = selected_addresses.get(bureau_name)

                if bureau_address_data and selected_address_id:
                    recipient_info["name"] = bureau_address_data.get("address_name", bureau_name)
                    
                    found_address = next(
                        (addr for addr in bureau_address_data.get("addresses", []) if addr.get("id") == selected_address_id), 
                        None
                    )
                    
                    if found_address:
                        recipient_info["address"] = (
                            f"{found_address.get('street', '')}\n"
                            f"{found_address.get('city', '')}, {found_address.get('state_abbreviation', '')} {found_address.get('zipcode', '')}"
                        ).strip()
                
                bureaus_to_dispute.append({
                    "bureau_name": bureau_name,
                    "discrepancies": discrepancies,
                    "recipient_info": recipient_info
                })
    
    # Early return if no bureaus selected (token_usage shape matches generate-dispute-letters)
    if not bureaus_to_dispute:
        return {
            "status": "success",
            "letters_generated": 0,
            "dispute_letters": {},
            "round_number": round_num,
            "language": language,
            "token_usage": {
                "models_used": [],
                "totals": {
                    "total_input_tokens": 0,
                    "total_output_tokens": 0,
                    "total_tokens": 0,
                    "total_cost_usd": "0.000000",
                },
                "per_task_breakdown": {},
            },
            "timestamp": datetime.now().isoformat()
        }

    def generate_single_letter(dispute_info):
        local_input_tokens = 0
        local_output_tokens = 0
        local_total_tokens = 0
        local_cost = 0.0

        bureau_name = dispute_info["bureau_name"]
        agents = PersonalInfoDisputeAgents()
        tasks = PersonalInfoDisputeTasks()
        letter_agent = agents.letter_generator_agent(model_name=model_name)
        
        letter_task = tasks.generate_letter_task(
            agent=letter_agent,
            user_info=user_info,
            recipient_info=dispute_info["recipient_info"],
            discrepancies=dispute_info["discrepancies"],
            round_num=round_num,
            tone=tone,
            language=language 
        )
        
        crew = Crew(agents=[letter_agent], tasks=[letter_task], verbose=False)
        
        try:
            result_obj = crew.kickoff()
            letter_content = str(result_obj)
            
            agent_model_name = getattr(letter_agent.llm, "model", model_name)

            usage = getattr(crew, "usage_metrics", None)
            if usage:
                local_input_tokens = getattr(usage, "prompt_tokens", 0)
                local_output_tokens = getattr(usage, "completion_tokens", 0)

            if local_input_tokens == 0 and local_output_tokens == 0:
                est_input = int(len(str(dispute_info).split()) * 1.3)
                est_output = int(len(letter_content.split()) * 1.1)
                local_input_tokens = est_input
                local_output_tokens = est_output
            
            local_total_tokens = local_input_tokens + local_output_tokens
            
            pricing = GROQ_PRICING.get(agent_model_name, {"input": 0.00000015, "output": 0.00000075})
            local_cost = (local_input_tokens * pricing["input"]) + (local_output_tokens * pricing["output"])

            return {
                "bureau_key": bureau_name.lower(),
                "letter_content": letter_content,
                "usage_metrics": {
                    "model": agent_model_name,
                    "input_tokens": int(local_input_tokens),
                    "output_tokens": int(local_output_tokens),
                    "total_tokens": int(local_total_tokens),
                    "cost_usd": round(local_cost, 8),
                }
            }
        except Exception as e:
            logger.error(f"Error generating letter for {bureau_name}: {e}", exc_info=True)
            return {
                "bureau_key": bureau_name.lower(),
                "letter_content": f"Error: {e}",
                "usage_metrics": {}
            }

    final_dispute_letters = {}
    all_usage_metrics = []

    with concurrent.futures.ThreadPoolExecutor() as executor:
        futures = [executor.submit(generate_single_letter, info) for info in bureaus_to_dispute]
        for future in concurrent.futures.as_completed(futures):
            result = future.result()
            if result:
                final_dispute_letters[result['bureau_key']] = {"letter_content": result['letter_content']}
                if result.get("usage_metrics"):
                    all_usage_metrics.append(result["usage_metrics"])

    total_input_tokens = sum(m.get("input_tokens", 0) for m in all_usage_metrics)
    total_output_tokens = sum(m.get("output_tokens", 0) for m in all_usage_metrics)
    total_cost = sum(m.get("cost_usd", 0.0) for m in all_usage_metrics)

    # Standardized token_usage shape (matches generate-dispute-letters)
    models_used_with_pricing = []
    if model_name and model_name in GROQ_PRICING:
        models_used_with_pricing.append({
            "name": model_name,
            "input_token_price_per_million": GROQ_PRICING[model_name]["input"] * 1_000_000,
            "output_token_price_per_million": GROQ_PRICING[model_name]["output"] * 1_000_000,
        })
    per_task_breakdown = {}
    for idx, m in enumerate(all_usage_metrics):
        per_task_breakdown[f"letter_task_{idx}"] = {
            "task_name": f"Letter Generation - {idx}",
            "model_used": m.get("model", model_name),
            "input_tokens": int(m.get("input_tokens", 0)),
            "output_tokens": int(m.get("output_tokens", 0)),
            "total_tokens": int(m.get("total_tokens", 0)),
            "cost_usd": f"{m.get('cost_usd', 0.0):.6f}",
        }
    processed_token_usage = {
        "models_used": models_used_with_pricing,
        "totals": {
            "total_input_tokens": int(total_input_tokens),
            "total_output_tokens": int(total_output_tokens),
            "total_tokens": int(total_input_tokens + total_output_tokens),
            "total_cost_usd": f"{total_cost:.6f}",
        },
        "per_task_breakdown": per_task_breakdown,
    }

    return {
        "status": "success",
        "letters_generated": len(final_dispute_letters),
        "round_number": round_num,
        "language": language,
        "dispute_letters": final_dispute_letters,
        "token_usage": processed_token_usage,
        "timestamp": datetime.now().isoformat()
    }