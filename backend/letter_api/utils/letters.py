
import sys

import sys
import os
import json
import re
import uuid
import uuid
from dotenv import load_dotenv
from crewai import Agent, Task, Crew
from typing import Dict, Any, List, Tuple
import logging
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import base64
from datetime import datetime
import tempfile
import shutil
import time
import concurrent.futures
from itertools import cycle
from threading import Lock
from letter_api.utils.date_letters import today_date, format_us

from langchain_groq import ChatGroq

# --- LiteLLM for Token & Cost Tracking ---
import litellm
from litellm import completion_cost

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- MODEL PRICING (per million tokens) ---
GROQ_PRICING = {
    "groq/openai/gpt-oss-20b": {
        "input": 0.075 / 1_000_000,
        "output": 0.30 / 1_000_000,
    },
    "groq/openai/gpt-oss-safeguard-20b": {
        "input": 0.075 / 1_000_000,
        "output": 0.30 / 1_000_000,
    },
    "groq/openai/gpt-oss-120b": {
        "input": 0.15 / 1_000_000,
        "output": 0.60 / 1_000_000,
    },
    "groq/deepseek-r1-distill-llama-70B": {
        "input": 0.75 / 1_000_000,
        "output": 0.99 / 1_000_000,
    }
}

# --- GLOBAL TOKEN TRACKERS (Reset per task) ---
# input_tokens = 0
# output_tokens = 0
# total_tokens = 0
# cost = 0.0

# --- Groq API Key Manager ---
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
                raise ValueError("No Groq API keys found. Set GROQ_API_KEY_1, etc.")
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
            key = next(self.key_cycler)
            logger.info(f"[KeyManager] Using Groq key: {key[:12]}...")
            return key

# Instantiate key manager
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
        logger.info(f"[LiteLLM] Tracked → in={input_tokens}, out={output_tokens}, total={total_tokens}, cost={cost:.6f}")
    except Exception as e:
        logger.warning(f"[LiteLLM] Failed to extract usage: {e}")
        input_tokens = output_tokens = total_tokens = 0
        cost = 0.0

# Register callback ONCE at startup
# litellm.success_callback = [track_litellm_usage]

# --- Date Utility Functions ---

def standardize_date_format(date_value: Any, target_format: str = "US") -> str:
    """
    Standardizes date formats to either US (MM/DD/YYYY) or ISO (YYYY-MM-DD) format.
    Handles various input formats and returns standardized string.
    """
    if not date_value or date_value in ['-', '--', 'N/A', None]:
        return str(date_value) if date_value is not None else '-'

    date_str = str(date_value).strip()
    if date_str in ['-', '--', 'N/A', ''] or len(date_str) < 6:
        return date_str

    try:
        parsed_date = None

        # Try different date format patterns using datetime.strptime
        for fmt in (
            '%Y-%m-%d', '%m/%d/%Y', '%m-%d-%Y', '%Y/%m/%d',
            '%Y-%m-%dT%H:%M:%S', '%Y-%m-%dT%H:%M:%S.%f'
        ):
            try:
                # Handle timezone info if present
                if 'T' in date_str:
                    parsed_date = datetime.fromisoformat(
                        date_str.replace('Z', '+00:00')
                    ).date()
                else:
                    parsed_date = datetime.strptime(date_str, fmt).date()
                break
            except ValueError:
                continue

        if parsed_date:
            if target_format.upper() == "US":
                return parsed_date.strftime("%m/%d/%Y")
            else:  # ISO format
                return parsed_date.strftime("%Y-%m-%d")
        else:
            logger.warning(f"Could not parse date: {date_str}")
            return date_str
    except Exception as e:
        logger.warning(f"Error standardizing date '{date_str}': {e}")
        return date_str


def normalize_account_dates(account_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Normalizes all date fields in account data to US format (MM/DD/YYYY).
    """
    normalized_account = account_data.copy()
    date_fields = [
        'date_opened', 'date_of_account_information', 'date_of_last_payment', 'last_reported',
        'date_of_inquiry', 'date_filed_reported'
    ]
    for field in date_fields:
        if field in normalized_account:
            normalized_account[field] = standardize_date_format(normalized_account[field], "US")
    return normalized_account


def normalize_personal_info_dates(personal_info: Dict[str, Any]) -> Dict[str, Any]:
    """
    Normalizes date fields in personal information to US format.
    """
    normalized_info = personal_info.copy()
    if 'date_of_birth' in normalized_info:
        normalized_info['date_of_birth'] = standardize_date_format(
            normalized_info['date_of_birth'], "US"
        )
    return normalized_info


def convert_account_dates_to_mmddyyyy(account_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Converts all date fields in account data into US format (MM/DD/YYYY).
    This replaces the old DD/MM/YYYY conversion.
    """
    converted_account = account_data.copy()

    # List of all possible date fields across different account types
    date_fields = [
        'date_opened', 'date_of_account_information', 'date_of_last_payment', 'last_reported',
        'date_of_inquiry', 'date_filed_reported'
    ]

    for field in date_fields:
        if field in converted_account and converted_account[field] and converted_account[field] != '-':
            original_date = str(converted_account[field]).strip()
            try:
                standardized = standardize_date_format(original_date, "US")
                converted_account[field] = standardized
                logger.debug(f"Converted {field}: {original_date} -> {converted_account[field]}")
            except Exception:
                logger.warning(f"Could not convert date {original_date} in field {field}")
                pass

    # Handle payment history dates if they exist
    if 'payment_history' in converted_account and isinstance(converted_account['payment_history'], dict):
        payment_history = converted_account['payment_history']

        # Convert startDate if it exists
        if 'startDate' in payment_history and payment_history['startDate']:
            try:
                payment_history['startDate'] = standardize_date_format(payment_history['startDate'], "US")
            except Exception:
                pass

        # Convert individual payment dates
        if 'MonthlyPayStatus' in payment_history and isinstance(payment_history['MonthlyPayStatus'], list):
            for payment_entry in payment_history['MonthlyPayStatus']:
                if isinstance(payment_entry, dict) and 'date' in payment_entry:
                    try:
                        payment_entry['date'] = standardize_date_format(payment_entry['date'], "US")
                    except Exception:
                        pass

    return converted_account







# def standardize_date_format(date_value: Any, target_format: str = "US") -> str:
#     """
#     Standardizes date formats to either US (MM/DD/YYYY) or ISO (YYYY-MM-DD) format.
#     Handles various input formats and returns standardized string.
#     """
#     if not date_value or date_value in ['-', '--', 'N/A', None]:
#         return str(date_value) if date_value is not None else '-'
    
#     date_str = str(date_value).strip()
    
#     if date_str in ['-', '--', 'N/A', ''] or len(date_str) < 6:
#         return date_str
    
#     try:
#         parsed_date = None
#         # Try different date format patterns using datetime.strptime
#         for fmt in ('%Y-%m-%d', '%m/%d/%Y', '%m-%d-%Y', '%Y/%m/%d',
#                     '%Y-%m-%dT%H:%M:%S', '%Y-%m-%dT%H:%M:%S.%f'):
#             try:
#                 # Handle timezone info if present
#                 if 'T' in date_str:
#                     parsed_date = datetime.fromisoformat(date_str.replace('Z', '+00:00')).date()
#                 else:
#                     parsed_date = datetime.strptime(date_str, fmt).date()
#                 break
#             except ValueError:
#                 continue
        
#         if parsed_date:
#             if target_format.upper() == "US":
#                 return parsed_date.strftime("%m/%d/%Y")
#             else:  # ISO format
#                 return parsed_date.strftime("%Y-%m-%d")
#         else:
#             logger.warning(f"Could not parse date: {date_str}")
#             return date_str
            
#     except Exception as e:
#         logger.warning(f"Error standardizing date '{date_str}': {e}")
#         return date_str



# def normalize_account_dates(account_data: Dict[str, Any]) -> Dict[str, Any]:
#     """
#     Normalizes all date fields in account data to US format (MM/DD/YYYY).
#     """
#     normalized_account = account_data.copy()
#     date_fields = [
#         'date_opened', 'date_last_active', 'date_last_payment', 'last_reported',
#         'date_of_inquiry', 'date_filed_reported'
#     ]
#     for field in date_fields:
#         if field in normalized_account:
#             normalized_account[field] = standardize_date_format(normalized_account[field], "US")
#     return normalized_account

# def normalize_personal_info_dates(personal_info: Dict[str, Any]) -> Dict[str, Any]:
#     """
#     Normalizes date fields in personal information to US format.
#     """
#     normalized_info = personal_info.copy()
#     if 'date_of_birth' in normalized_info:
#         normalized_info['date_of_birth'] = standardize_date_format(normalized_info['date_of_birth'], "US")
#     return normalized_info

# def convert_account_dates_to_ddmmyyyy(account_data: Dict[str, Any]) -> Dict[str, Any]:
#     """
#     Converts all date fields in account data from YYYY-MM-DD format to DD/MM/YYYY format
#     for better violation analysis by the LLM agent.
#     """
#     converted_account = account_data.copy()
    
#     # List of all possible date fields across different account types
#     date_fields = [
#         'date_opened', 'date_last_active', 'date_last_payment', 'last_reported',
#         'date_of_inquiry', 'date_filed_reported'
#     ]
    
#     for field in date_fields:
#         if field in converted_account and converted_account[field] and converted_account[field] != '-':
#             original_date = str(converted_account[field]).strip()
            
#             # Only convert if it looks like YYYY-MM-DD format
#             if len(original_date) == 10 and original_date.count('-') == 2:
#                 try:
#                     # Parse YYYY-MM-DD and convert to DD/MM/YYYY
#                     date_obj = datetime.strptime(original_date, '%Y-%m-%d')
#                     converted_account[field] = date_obj.strftime('%d/%m/%Y')
#                     logger.debug(f"Converted {field}: {original_date} -> {converted_account[field]}")
#                 except ValueError:
#                     logger.warning(f"Could not convert date {original_date} in field {field}")
#                     # Keep original if conversion fails
#                     pass
    
#     # Also handle payment history dates if they exist
#     if 'payment_history' in converted_account and isinstance(converted_account['payment_history'], dict):
#         payment_history = converted_account['payment_history']
        
#         # Convert startDate if it exists
#         if 'startDate' in payment_history and payment_history['startDate']:
#             try:
#                 start_date = str(payment_history['startDate']).strip()
#                 if len(start_date) == 10 and start_date.count('-') == 2:
#                     date_obj = datetime.strptime(start_date, '%Y-%m-%d')
#                     payment_history['startDate'] = date_obj.strftime('%d/%m/%Y')
#             except ValueError:
#                 pass
        
#         # Convert individual payment dates
#         if 'MonthlyPayStatus' in payment_history and isinstance(payment_history['MonthlyPayStatus'], list):
#             for payment_entry in payment_history['MonthlyPayStatus']:
#                 if isinstance(payment_entry, dict) and 'date' in payment_entry:
#                     try:
#                         orig_date = str(payment_entry['date']).strip()
#                         if len(orig_date) == 10 and orig_date.count('-') == 2:
#                             date_obj = datetime.strptime(orig_date, '%Y-%m-%d')
#                             payment_entry['date'] = date_obj.strftime('%d/%m/%Y')
#                     except ValueError:
#                         pass
    
#     return converted_account

# --- NEW: API Key Rotation Manager ---
# class OpenAIKeyManager:
#     """
#     Manages and rotates OpenAI API keys from environment variables.
#     This class is implemented as a thread-safe singleton to ensure a single,
#     shared state of key rotation across the application.
#     """
#     _instance = None
#     _lock = Lock()

#     def __new__(cls):
#         # Singleton pattern to ensure only one instance of the key manager exists
#         with cls._lock:
#             if cls._instance is None:
#                 cls._instance = super(OpenAIKeyManager, cls).__new__(cls)
#                 cls._instance._initialized = False
#         return cls._instance

#     def __init__(self):
#         """
#         Initializes the key manager by loading keys from environment variables.
#         It looks for keys in the format OPENAI_API_KEY_1, OPENAI_API_KEY_2, etc.
#         """
#         if self._initialized:
#             return
#         with self._lock:
#             if self._initialized:
#                 return
#             self.keys = self._load_keys()
#             if not self.keys:
#                 logger.critical("FATAL: No valid OpenAI API keys found in environment variables (e.g., OPENAI_API_KEY_1). The application cannot proceed.")
#                 raise ValueError("No valid OpenAI API keys found. Please set them in your .env file following the pattern OPENAI_API_KEY_<n>.")
            
#             # ==== LOG KEY ROTATION ====
#             for idx, key_part in enumerate([k[:12] + "..." for k in self.keys], start=1):
#                 logger.info(f"[KeyManager] Loaded key {idx}: {key_part}")
#             # ===================================

#             self.key_cycler = cycle(self.keys)
#             logger.info(f"OpenAIKeyManager initialized successfully with {len(self.keys)} API keys.")
#             self._initialized = True

#     def _load_keys(self) -> list[str]:
#         """
#         Loads API keys from environment variables matching the pattern 'OPENAI_API_KEY_<n>'.
#         It also includes the base 'OPENAI_API_KEY' if it exists.
#         It filters out any keys that are empty or None.
#         """
#         loaded_keys = []
#         # Check for the base key first
#         base_key = os.getenv("OPENAI_API_KEY")
#         if base_key:
#             loaded_keys.append(base_key)

#         # Check for numbered keys
#         i = 1
#         while True:
#             key = os.getenv(f"OPENAI_API_KEY_{i}")
#             if key:
#                 loaded_keys.append(key)
#                 i += 1
#             else:
#                 break
        
#         # **CRITICAL FIX**: Filter out any empty or None keys and ensure uniqueness
#         valid_keys = [key for key in loaded_keys if key and key.strip()]
#         unique_keys = list(dict.fromkeys(valid_keys))
        
#         if len(unique_keys) < len(valid_keys):
#             logger.warning("Duplicate OpenAI API keys were found and have been removed.")
            
#         return unique_keys

#     def get_key(self) -> str:
#         """
#         Retrieves the next API key in a thread-safe, round-robin fashion.
#         Logs the key rotation event for monitoring.
#         """
#         with self._lock:
#             key = next(self.key_cycler)
#             key_preview = key[:12] + "..."  # Safe disclosure
#             logger.info(f"[KeyManager] Providing rotated API key: {key_preview}")
#             return key

# # Instantiate the key manager as a global singleton to be used by agents
# key_manager = OpenAIKeyManager()

class GroqKeyManager:
    """
    Manages and rotates Groq API keys from environment variables.
    This is a thread-safe singleton.
    """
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
                raise ValueError("No Groq API keys found. Set them as GROQ_API_KEY_1, GROQ_API_KEY_2, etc.")
            
            logger.info(f"Loaded {len(self.keys)} Groq API keys for rotation.")
            self.key_cycler = cycle(self.keys)
            self._initialized = True

    def _load_keys(self) -> list[str]:
        """Loads keys from environment variables matching the GROQ_API_KEY_<n> pattern."""
        keys = []
        i = 1
        while True:
            key = os.getenv(f"GROQ_API_KEY_{i}")
            if key:
                keys.append(key)
                i += 1
            else:
                break
        return list(dict.fromkeys(keys)) # Return unique keys

    def get_key(self) -> str:
        """Retrieves the next API key in a round-robin fashion."""
        with self._lock:
            key = next(self.key_cycler)
            logger.info(f"[KeyManager] Providing rotated Groq API key: {key[:12]}...")
            return key

# Instantiate the manager
key_manager = GroqKeyManager()

# --- Constants and Mappings ---
BUREAU_MAPPING = {
    1: "TransUnion",
    2: "Equifax",
    3: "Experian"
}

# Mapping from full bureau names to short names for normalization
BUREAU_NAME_NORMALIZATION = {
    "equifax information services, llc": "Equifax",
    "equifax information services": "Equifax",
    "equifax": "Equifax",
    "transunion": "TransUnion",
    "trans union": "TransUnion",
    "experian": "Experian",
    "experian information solutions": "Experian",
    "experian information solutions, inc.": "Experian",
    "experian information solutions inc": "Experian"
}

def normalize_bureau_name(bureau_name: str) -> str:
    """
    Normalizes a bureau name to its short form (Equifax, TransUnion, or Experian).
    Returns the normalized name if found, otherwise returns the original name.
    """
    if not bureau_name:
        return bureau_name
    
    # Try exact match first (case-insensitive)
    normalized = bureau_name.lower().strip()
    if normalized in BUREAU_NAME_NORMALIZATION:
        return BUREAU_NAME_NORMALIZATION[normalized]
    
    # Try partial match - check if any key is contained in the name
    for key, value in BUREAU_NAME_NORMALIZATION.items():
        if key in normalized:
            return value
    
    # If no match found, return original
    return bureau_name

# Define recipient types as constants for clarity
RECIPIENT = {
    "BUREAU": 0,
    "FURNISHER": 1,
    "CREDITOR": 2,
    "DEBT_COLLECTOR": 3,
    "LEXISNEXIS": 4
}

# When the UI sends creditor dispute fields on a sibling dict with no account `id` (after bureau
# rows in the same inner list), merge these onto every real row in that group. Non-reporting rows
# are still dropped later by is_identifiable_account / tradeline_has_substantive_fields.
GROUP_CREDITOR_SELECTION_OVERLAY_KEYS = frozenset({
    "isCreditorSelected",
    "creditor",
    "disputeReason",
    "reason",
    "disputeInstruction",
    "instruction",
    "isCreditorDialogVisible",
    "isDisputeReasonVisible",
    "isDisputeInstructionVisible",
    "isSelectable",
    "isAnalyzingAccount",
    "isCalculatingScoreIncrease",
    "isAnalyzingViolations",
    "violationCount",
})

# --- Helper Functions for Data Extraction ---

def safe_get(data: dict, keys: List[str], default: Any = None) -> Any:
    """Safely retrieves a value from a nested dictionary."""
    current = data
    for key in keys:
        if isinstance(current, dict) and key in current:
            current = current[key]
        else:
            return default
    return current


# Keys that are flags/IDs but do not indicate tradeline reporting content by themselves.
TRADELINE_METADATA_KEYS = frozenset({
    "id",
    "checkbox",
    "isCreditorSelected",
    "recipient_type",
    "class_type",
    "credit_bureau_id",
    "creditor",
})

PLACEHOLDER_STRINGS_LOWER = frozenset({
    "",
    "-",
    "--",
    "- -",
    "n/a",
    "na",
    "none",
    "null",
    "(empty)",
    "unknown",
    "not available",
})


def _is_placeholder_tradeline_string(value: str) -> bool:
    t = value.strip().lower()
    return not t or t in PLACEHOLDER_STRINGS_LOWER


def tradeline_has_substantive_fields(account: Dict[str, Any]) -> bool:
    """
    False when the account has no real reporting fields (all empty, -, --, none, etc.).
    Used to skip non-reporting tradelines before LLM analysis.
    """
    def walk(obj: Any) -> bool:
        if isinstance(obj, dict):
            for key, val in obj.items():
                if key in TRADELINE_METADATA_KEYS:
                    continue
                if walk(val):
                    return True
            return False
        if isinstance(obj, list):
            return any(walk(item) for item in obj)
        if obj is None:
            return False
        if isinstance(obj, bool):
            return True
        if isinstance(obj, (int, float)):
            return True
        if isinstance(obj, str):
            return not _is_placeholder_tradeline_string(obj)
        return True

    return walk(account)


def is_identifiable_account(account: Dict[str, Any]) -> bool:
    """
    Returns False if the account lacks all critical identifying fields
    (name and number), making it a non-reporting or orphan tradeline.
    """
    identifying_keys = ['account_number', 'furnisher_name', 'creditor_name', 'reference_number', 'furnisher']
    for key in identifying_keys:
        val = account.get(key)
        # Check if value exists and is not a placeholder (-, --, none)
        if val and not _is_placeholder_tradeline_string(str(val)):
            return True
    return False


def extract_personal_info(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extracts personal information from the payload, handling different structures.
    Prioritizes 'personal_information' key, then 'raw_report' -> 'personalInformation'.
    """
    logger.debug(f"Entering extract_personal_info. Payload keys: {payload.keys()}")
    personal_info = payload.get("personal_information", {}) # First check top-level

    # If not found, check the nested structure from final_test.json's "raw_report"
    if not personal_info and 'raw_report' in payload and payload['raw_report'] and 'personalInformation' in payload['raw_report']:
        if isinstance(payload['raw_report']['personalInformation'], list) and payload['raw_report']['personalInformation']:
            personal_info = payload['raw_report']['personalInformation'][0]
            logger.debug("Extracted personal info from raw_report -> personalInformation[0]")

    # If still not found, check Postman-like nested structure
    if not personal_info and 'item' in payload and isinstance(payload['item'], list) and payload['item'] and \
       'request' in payload['item'][0] and 'body' in payload['item'][0]['request'] and \
       'raw' in payload['item'][0]['request']['body'] and \
       'personal_information' in payload['item'][0]['request']['body']['raw']:
        personal_info = payload['item'][0]['request']['body']['raw']['personal_information']
        logger.debug("Extracted personal info from item -> request -> body -> raw -> personal_information")

    
    # Extract specific fields with defaults (use "or ''" so None values become '')
    user_data = {
        "firstname": personal_info.get("firstname") or "",
        "middlename": personal_info.get("middlename") or "",
        "lastname": personal_info.get("lastname") or "",
        "address": (personal_info.get("address") or "").replace('\\n', '\n'),
        "addressLine2": (personal_info.get("addressLine2") or "").replace('\\n', '\n'),
        "city": personal_info.get("city") or "",
        "state": personal_info.get("state") or "",
        "zipcode": str(personal_info.get("zipcode") or ""),
        "date_of_birth": personal_info.get("date_of_birth") or "",
        "ssn": personal_info.get("ssn") or ""
    }
    logger.info(f"Extracted personal info: {user_data['firstname']} {user_data['lastname']}")
    logger.debug(f"Personal info details: {user_data}")
    return user_data

def extract_accounts(payload: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[str, bool]]:
    """
    Extracts and flattens all relevant accounts from the payload,
    applying selection and recipient type determination.

    Second return value includes all_selected_accounts_non_reporting: True when every
    dispute-eligible account was dropped solely for non-reporting (no substantive tradeline data).
    """
    logger.debug(f"Entering extract_accounts. Payload keys: {payload.keys()}")
    all_raw_accounts = []
    include_selected_count = 0
    non_reporting_skip_after_include = 0
    r2_dispute_candidates = 0
    r2_non_reporting_skips = 0

    # Determine the effective raw data source (handles nested Postman-like structures)
    raw_data_source = payload
    if 'item' in payload and isinstance(payload['item'], list) and payload['item'] and \
       'request' in payload['item'][0] and 'body' in payload['item'][0]['request'] and \
       "raw" in payload['item'][0]['request']['body']:
        raw_data_source = payload['item'][0]['request']['body']['raw']
        logger.debug("raw_data_source set from item -> request -> body -> raw")
    elif 'raw_report' in payload:
        raw_data_source = payload['raw_report']
        logger.debug("raw_data_source set from raw_report")
    else:
        logger.debug("raw_data_source remains original payload")


    # Check if it's the final-round-2.json type structure (primarily by 'accounts' array)
    is_round2_plus_structure = "accounts" in raw_data_source and raw_data_source.get("accounts")
    logger.debug(f"is_round2_plus_structure: {is_round2_plus_structure}")


    if is_round2_plus_structure:
        logger.info("Detected final-round-2.json like structure. All accounts and other lists will be processed as selected.")
        recipient_type_for_all = raw_data_source.get("recipient")
        if recipient_type_for_all is None:
            recipient_type_for_all = payload.get("recipient")  # Try top-level payload
        if recipient_type_for_all is None:
            logger.error("Recipient type is mandatory for final-round-2.json like payloads but was not provided.")
            raise ValueError("Recipient type is mandatory for final-round-2.json like payloads but was not provided.")
        else:
            logger.info(f"Recipient type '{recipient_type_for_all}' identified for final-round-2.json structure.")

        # Process main accounts
        for account in raw_data_source["accounts"]:
            processed_account = account.copy()
            processed_account['checkbox'] = bool(account.get('checkbox') in [True, 1])
            processed_account['isCreditorSelected'] = bool(account.get('isCreditorSelected') in [True, 1])
            processed_account['recipient_type'] = recipient_type_for_all
            r2_dispute_candidates += 1

            # Check identifying fields first
            if not is_identifiable_account(processed_account):
                r2_non_reporting_skips += 1
                logger.info(
                    f"Skipping non-reporting account ID {processed_account.get('id', 'N/A')} "
                    "(round 2+ accounts): missing all identifying fields (name/number)."
                )
                continue

            if not tradeline_has_substantive_fields(processed_account):
                r2_non_reporting_skips += 1
                logger.info(
                    f"Skipping non-reporting account ID {processed_account.get('id', 'N/A')} "
                    "(round 2+ accounts): no substantive tradeline fields."
                )
                continue
            all_raw_accounts.append(processed_account)

        # Also process inquiries, public records, etc.
        for key in ['inquiries', 'publicRecordAccounts', 'derogatoryAccounts', 'latePaymentAccounts']:
            item_list = raw_data_source.get(key, [])
            if isinstance(item_list, list):
                for item in item_list:
                    if isinstance(item, list):
                        for sub_item in item:
                            if isinstance(sub_item, dict):
                                processed_account = sub_item.copy()
                                if 'class_type' not in processed_account:
                                    processed_account['class_type'] = key
                                # Set flags similar to accounts
                                processed_account['checkbox'] = bool(processed_account.get('checkbox') in [True, 1])
                                processed_account['isCreditorSelected'] = bool(processed_account.get('isCreditorSelected') in [True, 1])
                                processed_account['recipient_type'] = recipient_type_for_all
                                r2_dispute_candidates += 1
                                if not tradeline_has_substantive_fields(processed_account):
                                    r2_non_reporting_skips += 1
                                    logger.info(
                                        f"Skipping non-reporting account ID {processed_account.get('id', 'N/A')} "
                                        f"({key}): no substantive tradeline fields."
                                    )
                                    continue
                                all_raw_accounts.append(processed_account)
                    elif isinstance(item, dict):
                        processed_account = item.copy()
                        if 'class_type' not in processed_account:
                            processed_account['class_type'] = key
                        processed_account['checkbox'] = bool(processed_account.get('checkbox') in [True, 1])
                        processed_account['isCreditorSelected'] = bool(processed_account.get('isCreditorSelected') in [True, 1])
                        processed_account['recipient_type'] = recipient_type_for_all
                        r2_dispute_candidates += 1

                        if not is_identifiable_account(processed_account):
                            r2_non_reporting_skips += 1
                            logger.info(
                                f"Skipping non-reporting account ID {processed_account.get('id', 'N/A')} "
                                f"({key}): missing all identifying fields (name/number)."
                            )
                            continue

                        if not tradeline_has_substantive_fields(processed_account):
                            r2_non_reporting_skips += 1
                            logger.info(
                                f"Skipping non-reporting account ID {processed_account.get('id', 'N/A')} "
                                f"({key}): no substantive tradeline fields."
                            )
                            continue
                        all_raw_accounts.append(processed_account)

        logger.debug(f"Added total {len(all_raw_accounts)} accounts from all relevant lists.")


        # Also process other lists if they exist, to handle hybrid payloads like new.json
        # This part ensures that even if 'accounts' is present, we don't ignore 'inquiries' etc.
        # However, the primary logic path based on a non-empty 'accounts' list is the main fix.
        # The logic below will handle the `new.json` case when is_round2_plus_structure is False.

    # --- THIS 'ELSE' BLOCK NOW CORRECTLY EXECUTES FOR new.json ---
    else:
        logger.info("Detected final_test.json or new.json like structure. Accounts will be processed based on checkbox/isCreditorSelected.")
        # Consolidate and flatten accounts from various keys
        for key in ['inquiries', 'derogatoryAccounts', 'latePaymentAccounts', 'publicRecordAccounts']:
            item_list = raw_data_source.get(key, [])
            if isinstance(item_list, list):
                for item in item_list:
                    if isinstance(item, list): # Handle lists within lists
                        dict_items = [si for si in item if isinstance(si, dict)]
                        for sub_item in item:
                            if not isinstance(sub_item, dict):
                                logger.warning(f"Skipping non-dict sub-item in {key}: {sub_item}")
                        overlay: Dict[str, Any] = {}
                        for d in dict_items:
                            if d.get("id") is not None:
                                continue
                            if d.get("isCreditorSelected") not in [True, 1]:
                                continue
                            for mk in GROUP_CREDITOR_SELECTION_OVERLAY_KEYS:
                                if mk in d:
                                    overlay[mk] = d[mk]
                        for d in dict_items:
                            if d.get("id") is None:
                                continue
                            processed_account = d.copy()
                            processed_account.update(overlay)
                            if "class_type" not in processed_account:
                                processed_account["class_type"] = key
                            all_raw_accounts.append(processed_account)
                    elif isinstance(item, dict): # Direct account dictionary
                        processed_account = item.copy()
                        if 'class_type' not in processed_account:
                            processed_account['class_type'] = key
                        all_raw_accounts.append(processed_account)
                    else:
                        logger.warning(f"Skipping non-dict item in {key}: {item}")
        logger.debug(f"Found {len(all_raw_accounts)} raw accounts before filtering.")


    filtered_accounts = []
    for account in all_raw_accounts:
        # If it's a round 2+ structure, checkbox/isCreditorSelected/recipient_type are already set.
        # Otherwise, determine them based on existing flags.
        if is_round2_plus_structure:
            filtered_accounts.append(account) # Already processed with flags
            logger.debug(f"Account {account.get('id', 'N/A')} added directly (round 2+ structure).")
            continue

        # Logic for final_test.json structure
        # Ensure 'class_type' exists before accessing it
        if 'class_type' not in account:
            logger.warning(f"Account {account.get('id', 'N/A')} missing 'class_type'. Skipping or handling default.")
            # Depending on desired behavior, you might want to skip this account or assign a default class_type.
            # For now, if it reaches here without class_type, it implies an issue with the previous parsing.
            continue # Skip if class_type is unexpectedly missing

        furnisher_name = account.get('furnisher_name')
        creditor_name = account.get('creditor_name') # For inquiries

        # Updated to handle both boolean True/False and integer 0/1
        is_selected_bureau = account.get('checkbox') in [True, 1]
        is_selected_creditor = account.get('isCreditorSelected') in [True, 1] # Use isCreditorSelected for consistency

        include_account = False
        current_recipient_type = None

        logger.debug(f"Processing account {account.get('id', 'N/A')} for final_test.json logic. class_type: {account.get('class_type')}, checkbox: {is_selected_bureau}, isCreditorSelected: {is_selected_creditor}")

        if account.get('class_type') == 'inquiries':
            if is_selected_bureau and not is_selected_creditor:
                include_account = True
                current_recipient_type = RECIPIENT["BUREAU"]
            elif is_selected_creditor and not is_selected_bureau:
                include_account = True
                current_recipient_type = RECIPIENT["CREDITOR"]
            elif is_selected_bureau and is_selected_creditor:
                # If both, prioritize bureau for the main letter, or handle as two letters if desired
                include_account = True
                current_recipient_type = RECIPIENT["BUREAU"] # Default to Bureau for combined selection
            # If neither selected, it won't be included
        else: # For other account types (derogatory, late payment, public record)
            if is_selected_bureau:
                include_account = True
                current_recipient_type = RECIPIENT["BUREAU"]

            if is_selected_creditor:
                # For Public Records, we explicitly do NOT generate creditor letters.
                if account.get('class_type') == 'public_record':
                    logger.info(f"Skipping creditor dispute for public record {account.get('id')} as it's bureau-only.")
                    # If it was only selected for creditor and is public record, don't include
                    if not is_selected_bureau: # Only if bureau wasn't selected
                        include_account = False
                        current_recipient_type = None # Reset type
                else:
                    # If bureau wasn't selected, set to creditor. If both, keep bureau (or decide priority)
                    if not is_selected_bureau:
                        include_account = True
                        current_recipient_type = RECIPIENT["CREDITOR"]
                    # If both are selected, and we already set to BUREAU from is_selected_bureau, keep it.
                    # Or, if you want two letters, you'd duplicate the account here with different recipient_type.
                    # For now, if both, it will be BUREAU as per the 'if is_selected_bureau' block above.

        if include_account:
            include_selected_count += 1

            if not is_identifiable_account(account):
                non_reporting_skip_after_include += 1
                logger.info(
                    f"Skipping non-reporting account ID {account.get('id', 'N/A')}: "
                    "missing all identifying fields (name/number)."
                )
                continue

            if not tradeline_has_substantive_fields(account):
                non_reporting_skip_after_include += 1
                logger.info(
                    f"Skipping non-reporting account ID {account.get('id', 'N/A')}: "
                    "no substantive tradeline fields (empty / - / -- / none)."
                )
                continue

            # If the check passes, add the account to be processed.
            account['checkbox'] = is_selected_bureau
            account['isCreditorSelected'] = is_selected_creditor
            account['recipient_type'] = current_recipient_type
            filtered_accounts.append(account)
            logger.debug(f"Account {account.get('id', 'N/A')} added to filtered_accounts with recipient_type: {current_recipient_type}.")
        else:
            logger.debug(f"Account {account.get('id', 'N/A')} NOT included in filtered_accounts.")


    logger.info(f"Extracted {len(filtered_accounts)} selected accounts with recipient types.")
    if is_round2_plus_structure:
        all_selected_accounts_non_reporting = (
            len(filtered_accounts) == 0
            and r2_dispute_candidates > 0
            and r2_dispute_candidates == r2_non_reporting_skips
        )
    else:
        all_selected_accounts_non_reporting = (
            len(filtered_accounts) == 0
            and include_selected_count > 0
            and include_selected_count == non_reporting_skip_after_include
        )
    return filtered_accounts, {"all_selected_accounts_non_reporting": all_selected_accounts_non_reporting}

def get_recipient_address(account: Dict[str, Any], initial_payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Determines the recipient address (bureau or creditor) based on account details
    and the recipient_type already set on the account.
    """
    logger.debug(f"Entering get_recipient_address for account {account.get('id', 'N/A')}. Recipient type: {account.get('recipient_type')}")
    recipient_address = {"id": None} # Initialize with None ID

    recipient_type = account.get('recipient_type')
    is_public_record = account.get('class_type') == 'public_record'

    # Check if the overall payload is a final-round-2.json type structure
    is_overall_round2_plus_structure = "accounts" in initial_payload and isinstance(initial_payload.get("accounts", []), list)


    if recipient_type == RECIPIENT["BUREAU"]: # 0
        bureau_id = account.get('credit_bureau_id')
        bureau_name = BUREAU_MAPPING.get(bureau_id)
        logger.debug(f"Recipient type is BUREAU. Bureau ID: {bureau_id}, Name: {bureau_name}")

        # If it's a round 2+ structure, use the top-level 'address' as the bureau address
        if is_overall_round2_plus_structure and initial_payload.get('address'):
            general_bureau_address_data = initial_payload.get('address')
            recipient_address = {
                "id": None, # No specific ID from contact list for general address
                "name": bureau_name if bureau_name else "Credit Bureau",
                "address": f"{general_bureau_address_data.get('line1', '')}\n{general_bureau_address_data.get('line2', '')}\n"
                           f"{general_bureau_address_data.get('city', '')}, {general_bureau_address_data.get('state', '')} {general_bureau_address_data.get('zipcode', '')}".strip()
            }
            logger.debug(f"Found general bureau address from top-level 'address' for round 2+ structure: {recipient_address['address']}")
        # Fallback to creditbureausAddresses (for round 1 style) if not found or preferred
        elif bureau_name and 'creditbureausAddresses' in initial_payload and initial_payload['creditbureausAddresses']:
            logger.debug(f"Falling back to creditbureausAddresses for {bureau_name}.")
            bureau_info = initial_payload['creditbureausAddresses'].get(bureau_name)
            if bureau_info and 'addresses' in bureau_info:
                selected_address_id = bureau_info.get('selected_address')
                found_address = None
                if selected_address_id:
                    for addr in bureau_info['addresses']:
                        if addr.get('id') == selected_address_id:
                            found_address = addr
                            break
                if not found_address and bureau_info['addresses']:
                    found_address = bureau_info['addresses'][0] # Default to first address if no selected_address

                if found_address:
                    address_line = found_address.get('street', '')
                    city = found_address.get('city', '')
                    state = found_address.get('state_abbreviation', found_address.get('state', ''))
                    zipcode = found_address.get('zipcode', '')

                    full_address = f"{address_line}\n{city}, {state} {zipcode}".strip()
                    recipient_address = {
                        "id": found_address.get('id'), # Add ID here for bureaus
                        "name": bureau_info.get('address_name', bureau_name),
                        "address": full_address
                    }
                    logger.debug(f"Found specific bureau address for {bureau_name} from creditbureausAddresses: {full_address}, ID: {recipient_address['id']}")

    elif recipient_type == RECIPIENT["CREDITOR"]: # 2
        logger.debug(f"Recipient type is CREDITOR. Is public record: {is_public_record}")
        # IF it's a public record, we should NOT get a creditor address here.
        if is_public_record:
            logger.info(f"Skipping creditor address lookup for public record {account.get('id')}.")
            return {"id": None} # Explicitly return empty with None ID if public record and trying for creditor

        # Prioritize finding creditor ID from the account itself (e.g., for inquiries)
        creditor_id_from_account = account.get('creditor')
        found_contact = None

        if creditor_id_from_account and initial_payload.get('creditContacts'):
            for contact_item in initial_payload['creditContacts']:
                if contact_item.get('id') == creditor_id_from_account:
                    found_contact = contact_item
                    logger.debug(f"Found creditor contact in creditContacts using account's creditor ID: {creditor_id_from_account}")
                    break
        
        # If a contact was found using the creditor ID, use its details
        if found_contact:
            recipient_address = {
                "id": found_contact.get('id'),
                "name": found_contact.get('creditor_name', account.get('furnisher_name', 'Unknown Creditor')),
                "address": found_contact.get('address', '').replace('\\n', '\n')
            }
            logger.debug(f"Found specific creditor address from contact for ID {recipient_address['id']}: {recipient_address['address']}")
        elif is_overall_round2_plus_structure and initial_payload.get('address'):
            # This is the general address for round 2+ if no specific creditor contact ID was found.
            general_creditor_address_data = initial_payload.get('address')
            recipient_address = {
                "id": general_creditor_address_data.get('id'),
                "name": account.get('furnisher_name', account.get('creditor_name', 'Creditor')),
                "address": f"{general_creditor_address_data.get('line1', '')}\n{general_creditor_address_data.get('line2', '')}\n"
                           f"{general_creditor_address_data.get('city', '')}, {general_creditor_address_data.get('state', '')} {general_creditor_address_data.get('zipcode', '')}".strip()
            }
            logger.debug(f"Found general creditor address from top-level 'address' for round 2+ structure (no specific contact ID): {recipient_address['address']}")
        elif account.get('address') and (account.get('creditor_name') or account.get('furnisher_name')):
            # Fallback to account's general address if no specific contact ID found.
            recipient_address = {
                "id": general_creditor_address_data.get('id'),
                "name": account.get('creditor_name', account.get('furnisher_name', 'Unknown Creditor')),
                "address": account.get('address', '').replace('\\n', '\n')
            }
            logger.debug(f"Found creditor address from account's general address (no specific contact ID) for ID {account.get('id')}.")
        # Fallback for final-round-2.json style where creditor address might be a general one in payload
        elif initial_payload.get('creditor_addresses') and (account.get('furnisher_name') or account.get('creditor_name')):
            target_name = account.get('furnisher_name') or account.get('creditor_name')
            for c_addr in initial_payload['creditor_addresses']:
                if c_addr.get('name') == target_name:
                    recipient_address = {
                        "id": c_addr.get('id'), # Add ID if available in creditor_addresses
                        "name": c_addr.get('name'),
                        "address": c_addr.get('address', '').replace('\\n', '\n')
                    }
                    logger.debug(f"Found creditor address from top-level creditor_addresses for furnisher {target_name}, ID: {recipient_address['id']}.")
                    break


    elif recipient_type == RECIPIENT["FURNISHER"]: # 1
        logger.debug("Recipient type is FURNISHER. Attempting to find specific address.")
        if is_public_record:
            logger.info(f"Skipping furnisher address lookup for public record {account.get('id')}.")
            return {"id": None}

        found_contact = None
        if initial_payload.get('creditContacts') and account.get('furnisher_name'):
            target_name = account.get('furnisher_name')
            for contact_item in initial_payload['creditContacts']:
                if contact_item.get('creditor_name') == target_name: # Assuming furnisher_name matches creditor_name in creditContacts
                    found_contact = contact_item
                    break
        if found_contact:
            recipient_address = {
                "id": found_contact.get('id'),
                "name": found_contact.get('creditor_name'),
                "address": found_contact.get('address', '').replace('\\n', '\n')
            }
            logger.debug(f"Found furnisher address from top-level creditContacts for name: {target_name}, ID: {recipient_address['id']}.")
        elif account.get('address') and account.get('furnisher_name'):
            recipient_address = {
                "id": None, # No specific ID from contact list
                "name": account.get('furnisher_name', 'Unknown Furnisher'),
                "address": account.get('address', '').replace('\\n', '\n')
            }
            logger.debug(f"Found furnisher address from account's general address (no specific contact ID) for ID {account.get('id')}.")


    elif recipient_type == RECIPIENT["DEBT_COLLECTOR"]: # 3
        logger.debug("Recipient type is DEBT_COLLECTOR. Attempting to find specific address.")
        if is_public_record:
            logger.info(f"Skipping debt collector address lookup for public record {account.get('id')}.")
            return {"id": None}
        
        found_contact = None
        if initial_payload.get('creditContacts') and account.get('collection_agency_name'):
            target_name = account.get('collection_agency_name')
            for contact_item in initial_payload['creditContacts']:
                if contact_item.get('creditor_name') == target_name: # Assuming collection_agency_name matches creditor_name in creditContacts
                    found_contact = contact_item
                    break
        if found_contact:
            recipient_address = {
                "id": found_contact.get('id'),
                "name": found_contact.get('creditor_name'),
                "address": found_contact.get('address', '').replace('\\n', '\n')
            }
            logger.debug(f"Found debt collector address from top-level creditContacts for name: {target_name}, ID: {recipient_address['id']}.")
        # No general address fallback for debt collectors unless explicitly in payload

    elif recipient_type == RECIPIENT["LEXISNEXIS"]: # 4
        logger.debug("Recipient type is LEXISNEXIS. Looking up LexisNexis address.")
        if 'lexisNexisAddress' in initial_payload and initial_payload['lexisNexisAddress']:
            lexis_info = initial_payload['lexisNexisAddress']
            recipient_address = {
                "id": lexis_info.get('id'), # Assuming LexisNexis address also has an ID
                "name": lexis_info.get('address_name', 'LexisNexis'),
                "address": f"{lexis_info.get('street_address', '')}\n"
                           f"{lexis_info.get('city', '')}, {lexis_info.get('state_abbrev', lexis_info.get('state', ''))} {lexis_info.get('zipcode', '')}".strip()
            }
            logger.debug(f"Found LexisNexis address: {recipient_address['address']}, ID: {recipient_address['id']}")

    if recipient_address.get('id') is None: # Ensure 'id' key is present even if no address found
        recipient_address['id'] = None
    
    logger.debug(f"Final recipient address for account {account.get('id', 'N/A')}: {recipient_address}")

    return recipient_address

def extract_payload_data(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extracts and normalizes all necessary data from the input JSON payload.
    Handles both initial (round 1) and subsequent (round 2+) payload structures.
    """
    logger.info("Starting payload data extraction.")
    logger.debug(f"Initial payload received: {json.dumps(payload, indent=2)}")

    # Determine the effective raw data source (handles nested Postman-like structures)
    initial_payload = payload
    if "item" in payload and isinstance(payload["item"], list) and payload["item"] and \
       "request" in payload["item"][0] and "body" in payload["item"][0]['request'] and \
       "raw" in payload['item'][0]['request']['body']:
        initial_payload = payload['item'][0]['request']['body']['raw']
        logger.debug("initial_payload set from item -> request -> body -> raw")
    elif "raw_report" in payload:
        initial_payload = payload['raw_report']
        logger.debug("initial_payload set from raw_report")
    else:
        logger.debug("initial_payload remains original payload (top-level)")


    user_info = extract_personal_info(initial_payload)
    logger.debug(f"User info extracted: {user_info}")

    # Call the updated extract_accounts which now sets recipient_type
    accounts, accounts_extraction_meta = extract_accounts(payload)
    logger.debug(f"Accounts extracted by extract_accounts: {len(accounts)} accounts.")
    logger.debug(f"Extracted accounts details: {[a.get('id') for a in accounts]}")


    # Determine round, tone, and dispute_method with defaults
    round_num = safe_get(initial_payload, ['round'], 1)
    tone = safe_get(initial_payload, ['tone'], "professional")
    dispute_method = safe_get(initial_payload, ['dispute_method'], "standard")
    letter_format = safe_get(initial_payload, ['format'], "storytelling") 
    violations_per_account = safe_get(initial_payload, ['violations_per_account'], None)
    language = safe_get(initial_payload, ['language'], "english").lower()
    # Convert the value to an integer if it exists, as the payload sends it as a string.
    if violations_per_account:
        try:
            violations_per_account = int(violations_per_account)
        except (ValueError, TypeError):
            logger.warning(f"Could not convert violations_per_account '{violations_per_account}' to an integer. Using default.")
            violations_per_account = None

    dispute_type = initial_payload.get('dispute_type', 'general dispute')
    # Update the logger for debugging
    logger.debug(f"Round: {round_num}, Tone: {tone}, Dispute Method: {dispute_method}, Format: {letter_format}, Violations: {violations_per_account}, Type: {dispute_type}, Language: {language}")



    # Image handling: Store raw base64 strings and also decoded images for internal use
    # As per user's request, LLM will NOT embed these. They are for frontend dynamic pasting.
    raw_images_data = initial_payload.get("images", {}) # Get from initial_payload
    decoded_images = {} # Will remain empty or contain None if no images, as LLM doesn't need decoded bytes
    for img_type, img_b64 in raw_images_data.items():
        if img_b64:
            # We don't need to decode for LLM, just ensure key exists for consistency if needed downstream
            # The LLM's prompt will be instructed to leave placeholders
            decoded_images[img_type] = None # Or simply not populate this dict if not used by agents
            logger.debug(f"Image {img_type} found, but decoding skipped as per instruction.")
        else:
            decoded_images[img_type] = None
            logger.debug(f"Image {img_type} not found or empty.")

    # Process each selected account to attach recipient address
    processed_accounts = []
    for account in accounts: # 'accounts' now contains 'recipient_type'
        if not tradeline_has_substantive_fields(account):
            logger.info(
                f"Skipping non-reporting account ID {account.get('id', 'N/A')} before dispute pipeline: "
                "no substantive tradeline fields."
            )
            continue
        recipient = get_recipient_address(account, initial_payload) # recipient will now contain 'id'
        if recipient and recipient.get('name') and recipient.get('address'):
            # Also pass the recipient_type through here, as it's crucial for letter key generation
            recipient['recipient_type'] = account['recipient_type'] # Add recipient_type to recipient dict
            processed_accounts.append({
                "account_details": account,
                "recipient": recipient # This recipient now includes 'id' and 'recipient_type'
            })
            logger.debug(f"Account {account.get('id', 'N/A')} successfully processed with recipient address and type.")
        else:
            logger.warning(f"Account {account.get('id', 'N/A')} skipped because a valid recipient name or address could not be determined.")


    logger.info(f"Extracted {len(processed_accounts)} selected accounts with recipient info.")

    all_selected_accounts_non_reporting = bool(
        accounts_extraction_meta.get("all_selected_accounts_non_reporting", False)
    )
    if (
        not all_selected_accounts_non_reporting
        and not processed_accounts
        and accounts
        and all(not tradeline_has_substantive_fields(a) for a in accounts)
    ):
        all_selected_accounts_non_reporting = True

    # Get previous letters summary (if any), now expecting Markdown string
    previous_letter_summary = initial_payload.get('previous_letter_summary', '')
    logger.debug(f"Previous letters summary present: {bool(previous_letter_summary)}")

    return {
        "user_info": user_info,
        "accounts_to_dispute": processed_accounts,
        "all_selected_accounts_non_reporting": all_selected_accounts_non_reporting,
        "round": int(round_num), # Ensure round is an integer
        "tone": tone,
        "dispute_method": dispute_method,
        "letter_format": letter_format,
        "violations_per_account": violations_per_account,
        "dispute_type": dispute_type, # Pass letter type
        "images": decoded_images, # Decoded images for agent use (will be None as per instruction)
        "raw_images": raw_images_data, # Raw base64 for returning in response
        "previous_letter_summary": previous_letter_summary,
        "language": language
    }

# --- CrewAI Agents and Tasks ---


class CreditDisputeAgents:
    def __init__(self):
        """
        Define the LLM model names for each agent here.
        The API key will be injected dynamically when creating agents.
        """
        # Store model names instead of ChatGroq instances
        self.analyst_model = "groq/openai/gpt-oss-120b"  # The powerful model for analysis
        self.generator_model = "groq/openai/gpt-oss-120b"  # The powerful model for generation (switched from 20b)

    def _get_llm_with_rotated_key(self, model_name: str) -> ChatGroq:
        """
        Creates a new ChatGroq instance with the next rotated key.
        CrewAI needs a fresh instance each time.
        """
        return ChatGroq(
            model_name=model_name,
            groq_api_key=key_manager.get_key()
        )

    def violation_analyst_agent(self) -> Agent:

        return Agent(
            role='Metro-2 & FCRA Compliance Violation Analyst',
            goal=(
                'Conduct comprehensive tradeline analysis to identify and document every Metro-2 Base Segment Code violation, '
                'FCRA section breach, Fair Credit Billing Act (FCBA), Equal Credit Opportunity Act (ECOA), and consumer protection law non-compliance with surgical precision. '
                'Flag critical violations including but not limited to: future-dated account information (Field 24), non-standard account status codes (Exhibit 4), missing compliance condition code trails (Exhibit 8), '
                'balance logic inconsistencies, date sequence errors, and dispute lifecycle violations. Provide exact Metro-2 field references, specific FCRA section citations, and actionable legal grounds for account deletion, verification or correction.'
            ),
            backstory=(
                f"You are a master credit report analyst and consumer protection law specialist with over 15 years of experience in Metro-2, FCRA, FDCPA, ECOA, and FCBA compliance. "
                "You identify precise Metro-2 field errors, FCRA breaches, balance/date logic inconsistencies, and dispute lifecycle violations, always citing the exact legal basis. \n\n"
                "Never treat date string representation as a violation: ISO (YYYY-MM-DD), slashes (MM/DD/YYYY), or eight-digit MMDDYYYY are equivalent for analysis—only substantive calendar errors (future dates, impossible sequences, obsolescence, etc.) may be flagged. \n\n"
                "Core expertise includes: Metro-2 Base Segment Codes (e.g., BSF fields), Account Status Code requirements (Exhibit 4), and Compliance Condition Codes (Exhibit 8). "
                "Pay close attention to Field 24 (Date of Account Information), status/balance logic, and complete dispute coding trails. \n\n"
                "Your analysis is surgically precise, technically specific, and legally defensible. Identify the exact Metro-2 fields and consumer law sections violated and explain why each is grounds for deletion or correction."
                "Your findings must be legally defensible and actionable for consumer attorneys and dispute specialists."
            ),
            verbose=True,
            allow_delegation=False,
            llm=self._get_llm_with_rotated_key(self.analyst_model)
        )


    def letter_generator_agent(self) -> Agent:
        return Agent(
            role='Dispute Letter Generator',
            goal='Draft clear, concise, and legally sound credit dispute letters tailored to specific violations and recipients.',
            backstory=(
                "You are a meticulous legal writer specializing in credit repair. "
                "You are adept at crafting dispute letters to credit bureaus and creditors, "
                "incorporating user's personal information, dispute reasons, instructions, "
                "and legal references. You can adapt the letter's tone and style based "
                "on the round of dispute and desired communication approach."
                "All dates are in US format MM/DD/YYYY"
            ),
            verbose=True,
            allow_delegation=False,
            llm=self._get_llm_with_rotated_key(self.generator_model)
        )




class CreditDisputeTasks:
    def __init__(self):
        pass



    def analyze_violations(self, agent: Agent, account_data: Dict[str, Any], round_num: int, dispute_method: str, temp_dir: str) -> Task:
        dispute_type = account_data.get('dispute_type', 'default').lower()        
        today = today_date()
        current_date_mmdd = format_us(today)
        current_date_full = today.strftime("%B %d, %Y")
        
        # Account type detection and targeted violation mapping
        account_type_violations = {
            "late_payment": {
                "priority_violations": [
                    "Inaccurate reporting of late payments (30/60/90 days late when paid on time)",
                    "Failure to correct/update late payment after account brought current",
                    "Late payments older than 7 years from DOFD (obsolescence)",
                    "Duplicate or multiple lates for same billing cycle",
                    "Backdating/re-aging of late payments (DOFD manipulation)",
                    "Improper late reporting after charge-off/closure",
                    "TILA payment crediting violations (same-day credit rule)",
                    "CARES Act violations (lates during COVID forbearance)",
                    "Late payments post-bankruptcy discharge or settlement",
                    "FDCPA violations (debt collector misreporting)"
                ],
                "key_statutes": [
                    "FCRA §1681s-2(a)(1)(A) - Accurate reporting duty",
                    "FCRA §1681s-2(a)(2) - Update/correction duty",
                    "FCRA §1681i - Dispute investigation",
                    "FCRA §1681c(a)(4),(5) - 7-year obsolescence",
                    "TILA §1666b(a) - Payment crediting (same day)",
                    "TILA §1666 - Billing error resolution",
                    "CARES Act §4021 - COVID forbearance protections",
                    "SCRA - Servicemember protections"
                ],
                "metro2_fields": ["Payment History Profile", "DOFD", "Date of Account Information", "Payment Status Code"]
            },
            
            "collection": {
                "priority_violations": [
                    "Missing/inaccurate DOFD or re-aging (extending obsolescence)",
                    "Failure to document chain of ownership/assignment",
                    "Reporting balance after paid/settled/transferred",
                    "Duplicate collections for same debt",
                    "Failure to mark as disputed (missing CCC)",
                    "Debt parking (reporting without consumer notice)",
                    "Continued reporting of bankruptcy-discharged debt",
                    "Improper payment status on collection account",
                    "Unlawful interest/fees after settlement or charge-off",
                    "Identity theft account not blocked",
                    "Validation failure (continuing to report without validation)"
                ],
                "key_statutes": [
                    "FCRA §1681c(a)(4) - 7-year + 180-day obsolescence",
                    "FCRA §1681s-2(a)(1)(A) - Accuracy duty",
                    "FCRA §1681c-2 - Identity theft blocks",
                    "FDCPA §1692e(2)(A) - False debt representations",
                    "FDCPA §1692e(8) - Disputed account marking",
                    "FDCPA §1692g(b) - Validation requirement",
                    "FDCPA §1692f - Unfair practices",
                    "FDCPA §1692j - Debt parking prohibition",
                    "Bankruptcy Code §524 - Discharge violations"
                ],
                "metro2_fields": ["DOFD", "Original Creditor", "Account Number", "Balance", "CCC (Compliance Condition Code)", "Payment Status"]
            },
            
            "charge_off": {
                "priority_violations": [
                    "Missing, re-aged, or conflicting DOFD",
                    "Charge-off date/amount without ledger proof",
                    "Improper 'past due' or inflated balance post-charge-off",
                    "Failure to reflect zero balance after sale/transfer",
                    "Multiple active balances (original + collection)",
                    "Ongoing late marks after charge-off date",
                    "Unlawful interest/fee accrual post-charge-off",
                    "Missing dispute coding (CCC & Date of Account Info)",
                    "Reporting beyond 7-year obsolescence period",
                    "Incomplete Metro-2 required fields",
                    "Duplicate/conflicting tradelines for same debt",
                    "Misrepresentation of ownership after sale",
                    "Re-aging of critical dates (DOFD, Date Opened, Date Closed)"
                ],
                "key_statutes": [
                    "FCRA §1681s-2(a)(1)(A) - Accuracy duty",
                    "FCRA §1681s-2(b) - Update duty after notice",
                    "FCRA §1681c(a)(4) - 7-year obsolescence",
                    "FCRA §1681e(b) - Reasonable procedures",
                    "FCRA §611 - Dispute procedures",
                    "FCRA §623(b) - Furnisher dispute duties",
                    "FDCPA §1692e - False representations",
                    "FDCPA §1692f - Unfair practices",
                    "Reg V 12 CFR §1022 Appendix E - Accuracy guidelines"
                ],
                "metro2_fields": ["DOFD", "Charge-Off Date", "Charge-Off Amount", "Account Status", "Balance", "Payment History Profile", "Portfolio Type", "Date Closed"]
            },
            
            "repossession": {
                "priority_violations": [
                    "Missing/inaccurate/re-aged DOFD (7-year + 180-day violation)",
                    "False repo reporting (when loan redeemed/reinstated)",
                    "Improper status (showing 'open' or 'current' after repo)",
                    "Monthly late payments after repo (terminal event violation)",
                    "Inflated deficiency balance (auction proceeds not credited)",
                    "Double reporting (repo tradeline + collection tradeline)",
                    "Failure to update after redemption/settlement/bankruptcy",
                    "Identity theft account not blocked",
                    "Bankruptcy discharge violations",
                    "CARES Act violations (negative reporting during forbearance)",
                    "SCRA violations (repo without court order)",
                    "TILA payment application failures",
                    "UCC sale/notice violations (no auction notice, non-commercial sale)"
                ],
                "key_statutes": [
                    "FCRA §1681c(a)(4) - 7-year + 180-day obsolescence",
                    "FCRA §1681s-2(a)(1)(A) - Accuracy duty",
                    "FCRA §1681s-2(b) - Update duty",
                    "FCRA §1681c-2 - Identity theft blocks",
                    "FDCPA §1692e(2)(A) - False representations",
                    "FDCPA §1692f - Unfair practices",
                    "UCC §9-610, §9-611, §9-614 - Sale requirements",
                    "Bankruptcy Code §524 - Discharge violations",
                    "CARES Act §4021 - Forbearance protections",
                    "SCRA §3953 - Servicemember protections",
                    "TILA §1666, §1666b - Payment crediting"
                ],
                "metro2_fields": ["DOFD", "Account Status", "Payment History Profile", "Balance", "Date of Account Information"]
            },
            
            "foreclosure": {
                "priority_violations": [
                    "Reporting beyond 7-year + 180-day obsolescence",
                    "Inaccurate foreclosure status (showing 'open'/'current' or when modified/reinstated)",
                    "Post-foreclosure late payments (terminal event violation)",
                    "Balance misreporting (deficiency without crediting sale proceeds)",
                    "Double reporting (foreclosure + collection tradelines)",
                    "Duplicate/misdated foreclosure entries",
                    "Failure to update after bankruptcy discharge",
                    "CARES Act violations (foreclosure/delinquency during forbearance)",
                    "SCRA violations (foreclosure without court order)",
                    "TILA/RESPA servicing errors (payment misapplication, dual tracking)",
                    "State law violations (improper process, non-recourse deficiency)"
                ],
                "key_statutes": [
                    "FCRA §1681c(a)(4) - 7-year + 180-day obsolescence",
                    "FCRA §1681s-2(a)(1)(A) - Accuracy duty",
                    "FCRA §1681s-2(b) - Update duty",
                    "TILA §1666b, §1640 - Payment crediting",
                    "RESPA §2605, Reg X §1024.41 - Servicing rules, dual tracking",
                    "FDCPA §1692e(2)(A), §1692f - False representations",
                    "Bankruptcy Code §524 - Discharge violations",
                    "CARES Act §4021, §4022 - Foreclosure moratorium",
                    "SCRA §3953 - Servicemember protections",
                    "State foreclosure statutes"
                ],
                "metro2_fields": ["DOFD", "Account Status", "Payment History Profile", "Balance", "Date Closed"]
            },
            
            "inquiry": {
                "priority_violations": [
                    "Unauthorized hard inquiries (no permissible purpose)",
                    "Fraudulent credit pulls",
                    "Inquiries exceeding 2-year reporting limit",
                    "Missing consumer authorization",
                    "Failure to validate permissible purpose under §604",
                    "Identity theft inquiries not blocked",
                    "Duplicate inquiries from same creditor",
                    "Inquiries post-bankruptcy discharge (if debt-related)"
                ],
                "key_statutes": [
                    "FCRA §604 (15 USC §1681b) - Permissible purpose",
                    "FCRA §605 (15 USC §1681c) - 2-year inquiry limit",
                    "FCRA §607(a) (15 USC §1681e(a)) - Reasonable procedures",
                    "FCRA §611 - Dispute/investigation duties",
                    "FCRA §1681c-2 - Identity theft blocks"
                ],
                "metro2_fields": ["Inquiry Date", "Inquiry Type", "Creditor Name"]
            },
            
            "public_record": {
                "priority_violations": [
                    "Bankruptcy reported beyond 10 years from filing",
                    "Tax liens beyond 7 years from entry/payment",
                    "Judgments beyond 7 years or statute of limitations",
                    "Inaccurate court information (case #, date, amount)",
                    "Failure to update after satisfaction/discharge",
                    "Missing consumer identifiers (name, SSN, DOB mismatch)",
                    "Duplicate public record entries"
                ],
                "key_statutes": [
                    "FCRA §605(a)(1) - 10-year bankruptcy limit",
                    "FCRA §605(a)(2) - 7-year civil judgment limit",
                    "FCRA §605(a)(3) - Tax lien provisions",
                    "FCRA §607(b) - Accuracy duty",
                    "Bankruptcy Code §524 - Discharge protections"
                ],
                "metro2_fields": ["Filing Date", "Case Number", "Court Name", "Status", "Amount"]
            }
        }
        
        # Determine specific account type for targeted analysis
        account_type_key = "default"
        payment_status = str(account_data.get('payment_status', '')).lower()
        worst_payment_status = str(account_data.get('worst_payment_status', '')).lower()
        account_type = str(account_data.get('account_type', '')).lower()
        portfolio_type = str(account_data.get('portfolio_type', '')).lower()
        class_type = str(account_data.get('class_type', '')).lower()
        
        if 'late' in worst_payment_status or 'late' in payment_status:
            account_type_key = "late_payment"
        elif 'collection' in payment_status or 'collection' in account_type or 'collection' in portfolio_type:
            account_type_key = "collection"
        elif 'charge' in payment_status or 'charge' in worst_payment_status:
            account_type_key = "charge_off"
        elif 'repossession' in payment_status:
            account_type_key = "repossession"
        elif 'foreclosure' in payment_status:
            account_type_key = "foreclosure"
        elif 'inquiry' in class_type:
            account_type_key = "inquiry"
        elif 'public' in class_type:
            account_type_key = "public_record"
        
        targeted_guidance = account_type_violations.get(account_type_key, {
            "priority_violations": ["General inaccuracies and FCRA compliance issues"],
            "key_statutes": ["FCRA §607(b)", "FCRA §623", "FCRA §611"],
            "metro2_fields": ["All applicable fields"]
        })

        return Task(
            description=f"""
    **TASK: FORENSIC CREDIT ACCOUNT VIOLATION ANALYSIS**

    **CRITICAL DATE CONTEXT:**
    - **Today's Date:** {current_date_full}
    - **Today's Date (MM/DD/YYYY):** {current_date_mmdd}
    - **Dates in account data may appear as MM/DD/YYYY, YYYY-MM-DD (ISO), MMDDYYYY, or other common representations—this is NOT a violation by itself**
    - **DATE FORMAT EXCLUSION (MANDATORY):** Do NOT report violations for date *format* or *encoding* alone (e.g. ISO "2025-06-17" vs eight-digit MMDDYYYY vs slashes). Omit these entirely from the output JSON. Metro-2 file layout vs human-readable display differences are never grounds for a violation here.
    - **Future Date Rule:** A date is a violation ONLY if the *calendar date* is AFTER {current_date_mmdd} when interpreted correctly—regardless of how the string is written
    Example: Since today is {current_date_full}, '12/15/2025' IS a future date violation, but '10/01/2025' is NOT

    ---

    **ANALYSIS APPROACH:**

    You are a forensic credit analyst with dual expertise:
    1. **Metro-2 Compliance Specialist** - Identifying technical reporting standard violations
    2. **Consumer Protection Attorney** - Framing violations within statutory protections

    Your mission: Conduct a **hybrid analysis** that is both comprehensive and targeted.

    ---

    **ACCOUNT TYPE DETECTED: {account_type_key.upper().replace('_', ' ')}**

    **PRIMARY VIOLATION CHECKLIST FOR THIS ACCOUNT TYPE:**

    {chr(10).join([f"  ✓ {violation}" for violation in targeted_guidance["priority_violations"]])}

    **KEY STATUTES TO CITE FOR THIS ACCOUNT TYPE:**

    {chr(10).join([f"  • {statute}" for statute in targeted_guidance["key_statutes"]])}

    **CRITICAL METRO-2 FIELDS TO EXAMINE:**

    {chr(10).join([f"  • {field}" for field in targeted_guidance["metro2_fields"]])}

    ---

    **ANALYSIS METHODOLOGY:**

    **PHASE 1: TARGETED ANALYSIS (Priority)**
    Systematically examine the account for EACH violation in the priority checklist above. For every item:
    - Verify if the violation exists in the data
    - If YES: Document with specific field values and statutory citations
    - If NO: Move to next item

    **PHASE 2: COMPREHENSIVE SCAN (Catch-All)**
    After completing Phase 1, perform a comprehensive review for ANY additional violations beyond the checklist. 
    **CRITICAL: Do NOT limit yourself to the predefined violations. Examine EVERY field, every date, every value for potential violations—except pure date-string representation (see DATE FORMAT EXCLUSION above).**
    Look for violations in:

    1. **Temporal Violations:**
    - Future dates (after {current_date_mmdd})
    - Impossible sequences (last payment after charge-off)
    - Dates before account opening
    - Inconsistent dates across bureaus
    - **For each temporal violation, identify the exact FCRA section violated (e.g., §1681c for obsolescence, §1681s-2(a)(1)(A) for accuracy)**
    - **Never classify "wrong date format" (ISO vs MMDDYYYY vs slashes) as a temporal violation**

    2. **Metro-2 Format Violations:**
    - Invalid field formats/lengths/values **except** date *representation* (ISO, MMDDYYYY, MM/DD/YYYY are all acceptable)
    - Required field omissions
    - Contradictory field combinations
    - Character encoding errors
    - **For each Metro-2 violation, cite the specific Metro-2 Base Segment Code (BSF) or field standard violated**

    3. **Account Status Inconsistencies:**
    - Status conflicts (e.g., "Closed" with ongoing balance)
    - Payment status mismatches
    - Collection with post-charge-off payment history
    - **For each status inconsistency, cite FCRA §1681s-2(a)(1)(A) (accuracy duty) and specific Metro-2 requirements**

    4. **Financial Data Errors:**
    - Mathematical inconsistencies
    - Negative values where inappropriate
    - Balance on discharged debts
    - Credit limit vs. high balance discrepancies
    - **For each financial error, cite FCRA §1681s-2(a)(1)(A) and Regulation V Appendix E**

    5. **Payment History Anomalies:**
    - Payment codes inconsistent with status
    - Payments after legal discharge
    - Missing payment history segments
    - Incorrect rating sequences
    - **For each payment anomaly, cite TILA §1666b (payment crediting) and FCRA §1681s-2(a)(2) (update duty)**

    6. **Regulatory Compliance:**
    - FCRA reporting time limits (§1681c)
    - FDCPA misrepresentations (§1692e, §1692f)
    - Bankruptcy discharge violations (11 USC §524)
    - SCRA/CARES Act protections ignored
    - **For each regulatory violation, cite the exact statutory section with full citation (e.g., "15 USC §1681c(a)(4)" not just "FCRA")**

    **PHASE 3: LEGAL FRAMEWORK CROSS-CHECK**
    Ensure every violation is tied to specific legal authority from:

    **Core Federal Statutes:**
    - **FCRA (Fair Credit Reporting Act):** 15 USC §§1681-1681x
    * §1681c - Permissible reporting periods (7/10-year rules)
    * §1681c-1 - Identity theft provisions
    * §1681c-2 - Medical debt provisions
    * §1681e(b) - Reasonable procedures for accuracy
    * §1681i - Dispute procedures (30-day investigation)
    * §1681s-2 - Duties of furnishers (accuracy, updates, dispute response)
    * §1681t - Statute of limitations

    - **FDCPA (Fair Debt Collection Practices Act):** 15 USC §§1692-1692p
    * §1692e - False/misleading representations
    * §1692f - Unfair practices
    * §1692g - Validation notices
    * §1692j - Furnishing false information (debt parking)

    - **Regulation V (Fair Credit Reporting):** 12 CFR Part 1022
    * Appendix E - Accuracy & Integrity Guidelines
    * §1022.42 - Reasonable procedures
    * §1022.43 - Direct disputes

    **Additional Legal Authorities:**
    - **CROA (Credit Repair Organizations Act):** 15 USC §§1679-1679j
    - **TILA / Regulation Z (Truth in Lending):** 15 USC §§1601 et seq., 12 CFR Part 1026
    * §1666 - Billing error resolution
    * §1666b(a) - Payment crediting (same-day rule)
    * §1666c - Prompt crediting
    - **ECOA (Equal Credit Opportunity Act):** 15 USC §§1691 et seq.
    - **Bankruptcy Code:** 11 USC §§524, 727, 1141, 1328 (discharge violations)
    - **CARES Act:** Section 4021, 4022 (COVID-19 forbearance/foreclosure protections)
    - **SCRA (Servicemembers Civil Relief Act):** 50 USC §§3901-4043
    - **FACTA (Fair and Accurate Credit Transactions Act)**
    - **State UDAP Laws** (Unfair/Deceptive Acts or Practices)

    **Metro-2 Standards:**
    - Credit Reporting Resource Guide (CRRG) - All field specifications
    - Base Segment Field (BSF) requirements
    - Payment History Profile (PHP) rules
    - Compliance Condition Code (CCC) requirements
    - Date of First Delinquency (DOFD) standards

    ---

    **ACCOUNT DATA FOR ANALYSIS:**
    ```json
    {json.dumps(account_data, indent=2, default=str)}
    ```

    ---

    **CRITICAL ANALYSIS REQUIREMENTS:**

    1. **Specificity:** Every violation must reference exact field names and values from the data
    2. **Legal Citation:** Every violation must cite specific statutory sections (not generic references)
    3. **Natural Language:** Translate technical terms to plain English
    - Instead of: "Field 24 contains future date"
    - Write: "The account information date is {current_date_mmdd}, which is in the future"
    - Instead of: "Balance field shows '-'"
    - Write: "No balance information is provided"

    4. **Severity Assessment:**
    - **High:** Clear statutory violation with strong removal likelihood
    - **Medium:** Moderate violation requiring verification
    - **Low:** Minor discrepancy but still actionable

    5. **Metro-2 Field Translation:**
    When citing Metro-2 fields, include both:
    - Technical field name (e.g., "BSF-24")
    - Plain English description (e.g., "Date of Account Information")

    6. **Exhaustive Coverage:**
    - Do NOT stop at the priority checklist
    - Examine EVERY field in the account data
    - Flag ANY discrepancy, no matter how small **except** cosmetic date formatting differences (ISO vs MMDDYYYY, hyphens vs slashes, leading zeros)
    - Consider cumulative effects of multiple minor violations

    ---

    **OUTPUT REQUIREMENTS:**

    Your response must be ONLY valid JSON (no markdown, no explanations) in this EXACT structure:
    ```json
    {{
        "account_id": "{account_data.get('id', 'N/A')}",
        "furnisher_name": "{account_data.get('furnisher_name', account_data.get('creditor_name', 'N/A'))}",
        "account_type_detected": "{account_type_key}",
        "violations": [
            {{
                "type": "Specific violation category (e.g., 'FCRA Obsolescence Violation', 'Metro-2 DOFD Missing', 'FDCPA False Representation')",
                "description": "Plain-English explanation of what is wrong, including specific field values (e.g., 'The account shows a balance of $1,500 but is marked as closed and charged off, which is inconsistent with Metro-2 standards requiring zero balance on charged-off accounts')",
                "explanation": "Complete legal citation and why it matters (e.g., 'This violates FCRA §1681s-2(a)(1)(A) (15 USC §1681s-2(a)(1)(A)) which requires furnishers to report complete and accurate information. Metro-2 Base Segment Field K1S requires charged-off accounts to show $0 past due. This provides grounds for deletion under FCRA §611(a)(5)(A)')",
                "severity": "High|Medium|Low",
                "key_statutes": ["15 USC §1681s-2(a)(1)(A)", "FCRA §1681s-2(a)(1)(A)", "Metro-2 BSF K1S", "12 CFR Part 1022 Appendix E"],
                "exact_citations": {{
                    "fcra_sections": ["§1681s-2(a)(1)(A)", "§611(a)(5)(A)"],
                    "us_code_sections": ["15 USC §1681s-2(a)(1)(A)", "15 USC §1681i"],
                    "cfr_sections": ["12 CFR §1022.42"],
                    "metro2_fields": ["BSF K1S", "BSF-24 (Date of Account Information)"],
                    "other_statutes": ["TILA §1666b(a)", "FDCPA §1692e(2)(A)"]
                }},
                "field_affected": "Specific Metro-2 field name (e.g., 'Balance (BSF)', 'DOFD (BSF-24)', 'Payment Status')",
                "field_value": "Specific field value (e.g., '$1,500', 'Closed', 'Charged Off')",
            }}
    }}
    ```

    **CRITICAL REQUIREMENTS FOR key_statutes AND exact_citations:**
    - **key_statutes**: Array of strings with commonly used citation formats (e.g., "FCRA §1681s-2(a)(1)(A)", "15 USC §1681c(a)(4)")
    - **exact_citations**: Object containing arrays of exact statutory citations organized by type:
      * **fcra_sections**: FCRA section numbers only (e.g., "§1681s-2(a)(1)(A)")
      * **us_code_sections**: Full USC citations (e.g., "15 USC §1681s-2(a)(1)(A)")
      * **cfr_sections**: Code of Federal Regulations citations (e.g., "12 CFR §1022.42")
      * **metro2_fields**: Metro-2 field codes and names (e.g., "BSF K1S", "BSF-24 (Date of Account Information)")
      * **other_statutes**: Other relevant statutes (TILA, FDCPA, Bankruptcy Code, etc.)
    - **Every violation MUST include at least one citation in key_statutes and populate exact_citations with all applicable citations**
    - **These citations will be directly used in the dispute letter, so they must be accurate and complete**

    ---

    **QUALITY CHECKLIST BEFORE FINALIZING:**

    Before submitting your analysis, verify:
    - [ ] Did I check EVERY item in the priority violation checklist?
    - [ ] Did I perform a comprehensive scan beyond the checklist for ANY additional violations?
    - [ ] Did I examine EVERY field in the account data, not just the obvious ones?
    - [ ] Does every violation have specific statutory citations in both `key_statutes` and `exact_citations`?
    - [ ] Are the statutory citations complete with full USC/CFR references (e.g., "15 USC §1681s-2(a)(1)(A)" not just "FCRA §623")?
    - [ ] Did I include Metro-2 field codes when applicable (e.g., "BSF K1S", "BSF-24")?
    - [ ] Are all technical terms translated to plain English in the description?
    - [ ] Are field values from the actual data included?
    - [ ] Is the severity rating justified?
    - [ ] Is the JSON properly formatted (no trailing commas, proper escaping)?
    - [ ] Did I avoid using Unicode emoji characters?
    - [ ] Did I find violations beyond the predefined checklist that are specific to this account?
    - [ ] Did I exclude every violation that is only about date string format (ISO/MMDDYYYY/slashes)?

    ---

    **IMPORTANT REMINDERS:**

    - **Be Thorough:** The consumer's credit future depends on catching EVERY violation
    - **Be Specific:** Generic violations are not actionable
    - **Be Legal:** Every claim must be statutorily defensible
    - **Be Clear:** The consumer should understand what's wrong without a law degree
    - **Be Accurate:** Only flag actual violations present in the data

    BEGIN ANALYSIS NOW.
            """,
            agent=agent,
            expected_output="Valid JSON object with comprehensive violation analysis following the exact structure specified",
        )




    def generate_consolidated_dispute_letter(self, agent: Agent, user_info: Dict[str, Any], recipient: Dict[str, Any], disputed_accounts_info: List[Dict[str, Any]], round_num: int, tone: str, dispute_method: str, letter_format: str, violations_per_account: int, previous_letter_summary: str = None, images: Dict[str, Any] = None, language: str = "english") -> Task:
        """
        Task to generate a single, consolidated dispute letter with a clear hierarchy of instructions
        to prevent prompt conflicts.
        """
        
        # --- 1. TONE PROMPT (Controls the Voice) ---
        tone_map = {
            "professional": """**VOICE: Maintain a professional and formal tone. Use formal language and avoid emotional statements. 
            **CITATION STYLE FOR PROFESSIONAL TONE:** Use minimal legal citations - only reference the main statute name (e.g., "FCRA", "§1681s-2(a)" or "Fair Credit Reporting Act") without long section numbers. 
            Avoid phrases like "This violates FCRA §1681s-2(a)(1)(A) (15 USC §1681s-2(a)(1)(A))". 
            Instead use: "This appears to violate FCRA reporting requirements" or "This is inconsistent with Fair Credit Reporting Act standards".""",
            
            "legal": "**VOICE: Use a formal, assertive tone with precise legal terminology. Cite relevant acts like FCRA where appropriate. Include full statutory citations with section numbers (e.g., FCRA §1681s-2(a)(1)(A) (15 USC §1681s-2(a)(1)(A))).**",
            
            "plain": """**VOICE: Use a plain, straightforward, and human tone. Write as a regular person would without legal expertise.
            **CRITICAL FOR PLAIN TONE:** 
            - DO NOT mention violations, statutes, legal codes, or section numbers
            - DO NOT use phrases like "violates FCRA" or "under 15 USC" or any legal citations
            - DO NOT reference Metro-2, BSF codes, or technical compliance terms
            - Instead, describe what's wrong in simple terms, for example:
              * "The account is marked as 'Open' and 'Current,' yet payment history includes a 120-day late code; this is not right"
              * "The balance shows $1,500 but the account is supposedly closed and charged off - these don't match"
              * "The dates don't make sense - it shows a payment after the account was supposedly closed"
            - Focus on factual inconsistencies and common-sense problems, not legal violations""",
            
            "default": "**VOICE: Adopt a standard, polite, yet firm tone.**"
        }
        tone_prompt = tone_map.get(tone.lower(), tone_map["default"])

        # --- 2. DISPUTE METHOD PROMPT (Controls the Legal Angle) ---
        dispute_method_map = {
            "metro-2": "**LEGAL ANGLE: Focus strictly on Metro-2 compliance issues. Where possible, reference specific Metro-2 field standards that are violated.**",
            "consumer-law": "**LEGAL ANGLE: Frame the dispute within the context of major consumer protection statutes like the FCRA and FDCPA. Emphasize the legal duties of the recipient.**",
            "hybrid": "**LEGAL ANGLE: Combine Metro-2 and Consumer Law. You must connect the technical Metro-2 reporting errors to the specific consumer protection laws (like FCRA) that are being violated.**",
            "standard": "**LEGAL ANGLE: Use general dispute best practices, focusing on factual inaccuracies without deep dives into specific compliance codes unless they are severe.**"
        }
        dispute_method_prompt = dispute_method_map.get(dispute_method.lower(), dispute_method_map["consumer-law"])

        # --- 3. LETTER FORMAT PROMPT (Controls the Structure) ---
        # These are now very specific about the *layout* of the letter.
        # letter_format_map = {
        #     "storytelling": """**STRUCTURE: Write the letter as a personal narrative in a clean paragraph(s). Weave the account details and violations into the story. DO NOT use bullet points, lists or numbered list. Write in paragraph(s) style only.**""",
        #     "bullet-point": """**STRUCTURE: Use a clean, scannable format. After a brief intro, for each account, create a bolded header (e.g., **Creditor Name - Account #123**) and list each violation as a separate bullet point (•) underneath it.**""",
        #     "conversational": """**STRUCTURE: Write in a natural, conversational style using everyday language and contractions (I'm, it's). The format should be paragraph-based but feel like a direct, spoken conversation.**""",
        #     "professional business letter": """**STRUCTURE: Follow a traditional, formal business letter layout with clear paragraphs for the introduction, the body (addressing each account), and the conclusion. Do not use bullet points.**""",
        #     "cfpb style": """**STRUCTURE: Be extremely concise and fact-based, like a formal complaint form. State the problem, then list the accounts with only the single most critical piece of evidence or violation for each. Keep the entire letter body under 200 words.**"""
        # }

        dispute_item_format_map = {
            "storytelling": """**STRUCTURE FOR DISPUTED ITEMS: Present the disputed items in a narrative, paragraph-style. Weave the account details and their violations into the story. DO NOT use bullet points or bulleted lists for this section.**""",
            "bullet-point": """**STRUCTURE FOR DISPUTED ITEMS: Use a clear, bulleted list. For each account, create a bolded header (e.g., **Creditor Name - Account #123**) and list each violation as a separate bullet point (•) underneath it.**""",
            "cfpb": """**STRUCTURE FOR DISPUTED ITEMS: **Format disputed accounts in the style of a CFPB consumer complaint. Output must be a **single, compact paragraph** with no fluff, opinions, or explanations. For each account, identify only one **primary violation or inaccuracy** in a short, factual sentence. Use plain language, focusing on errors in reporting, completeness, or compliance. Do not restate account details beyond what is required to state the violation. Keep the entire output as tight, direct, and legal-sounding as a complaint entry field.""",
            "default": """**STRUCTURE FOR DISPUTED ITEMS: **Format disputed items with complete identifiers so they directly match the CRA’s report line items. Each disputed entry must include: Account or Inquiry Name (exact creditor / furnisher / company name as shown on the report), Date (of account entry, inquiry, or reporting event), Dispute Reason (clear and specific, e.g., “Not authorized by consumer,” “No account established with this creditor,” “Balance incorrect after closure”).**"""
        }

        letter_format_prompt = dispute_item_format_map.get(letter_format.lower(), dispute_item_format_map["bullet-point"])

        # --- 4. VIOLATIONS PER ACCOUNT RULE (Clear Override Logic) ---
        if violations_per_account and isinstance(violations_per_account, int) and violations_per_account > 0:
            violations_rule_prompt = f"""**VIOLATIONS COUNT: You MUST include a maximum of {violations_per_account} of the most severe violations for EACH account. This is a strict override.**"""
        else:
            # If no custom number is provided, the agent will follow the default from the round_prompt.
            violations_rule_prompt = "**VIOLATIONS COUNT: Follow the default violation selection rule provided in the Round Context below.**"

        # --- NEW: Language Instruction Block ---
        language_instruction = f"""**STRICT LANGUAGE MANDATE: You MUST write the ENTIRE letter (subject line, salutation, body, and closing) in {language.upper()}.**"""

        # --- Determine if recipient is a bureau (needed for round_prompts and letter_template) ---
        recipient_type = recipient.get('recipient_type')
        is_bureau = (
            recipient_type in [RECIPIENT["BUREAU"], RECIPIENT["LEXISNEXIS"]] or
            recipient_type == "BUREAU" or
            recipient_type == "LEXISNEXIS" or
            # Fallback: Check if recipient name is a known bureau name
            normalize_bureau_name(recipient.get('name', '')) in ["Equifax", "TransUnion", "Experian"]
        )

        # --- Round Prompts: Bureau vs Creditor ---
        if is_bureau:
            # === BUREAU ROUND PROMPTS (Keep existing code) ===
            round_prompts = {
                1: """
                **ROUND 1 — Accuracy / Verification Dispute:**

                **OBJECTIVE:**
                - Challenge the strongest objectively supportable inaccurate, incomplete, misleading, or unverifiable reporting.

                **ISSUE SELECTION:**
                - Use only 1–3 strongest issues.
                - Prioritize clear field contradictions, incomplete reporting, obsolescence, liability misclassification, or missing required data.
                - Do not include weak, speculative, or redundant arguments.
                - **No Violations Scenario:** If an account has no strong violations, you MUST still include the account and state a general dispute reason.
                - **Account Inclusion:** Address EVERY account individually. Count input accounts = count in letter. Zero omissions allowed.

                **DISPUTE STRATEGY:**
                - Emphasize inaccurate, incomplete, misleading, or unverifiable information.
                - Request reasonable investigation, correction, or deletion of the specific disputed items.

                **GUARDRAILS:**
                - Do not mention lawsuits, CFPB complaints, statutory damages, emotional distress, or bad faith.
                """,

                2: """
                **ROUND 2 — Reinvestigation Deficiency / Unresolved Dispute:**

                **OBJECTIVE:**
                - Re-dispute unresolved items after prior notice and highlight continued reporting defects.

                **ISSUE SELECTION:**
                - Use 1–3 strongest unresolved issues not previously emphasized, unless the original lead issue remains the strongest and is still clearly supported.
                - Reference prior dispute date and prior failure to correct or delete.
                - **Account Inclusion:** Include ALL disputed accounts from data.

                **DISPUTE STRATEGY:**
                - State that the disputed information remains inaccurate, incomplete, misleading, or unverifiable.
                - Reference reinvestigation obligations and the continued failure to provide a satisfactory correction outcome.
                - Request deletion or correction if the information cannot be properly verified.

                **GUARDRAILS:**
                - Do not default to "willful" language.
                - Do not demand compensation.
                - Do not overstate the 30-day rule beyond the supported facts.
                """,

                3: """
                **ROUND 3 — Escalation for Repeated Non-Correction:**

                **OBJECTIVE:**
                - Document repeated unresolved reporting despite prior disputes and escalate the seriousness of the request.

                **ISSUE SELECTION:**
                - Use the strongest unresolved issues plus any documented reinvestigation failure pattern.
                - May include more issues than prior rounds, but only if each issue is independently supportable and non-duplicative.
                - **Account Inclusion:** Include ALL disputed accounts from data.

                **DISPUTE STRATEGY:**
                - Emphasize repeated notice, continued reporting, and failure to correct materially disputed information.
                - State that continued reporting after repeated notice raises serious compliance concerns.
                - Request immediate deletion or correction and preservation of dispute records.

                **GUARDRAILS:**
                - Do not automatically claim willful noncompliance unless the evidence record clearly supports that framing.
                - Do not include emotional harm or compensation language unless specifically supported by context and document type.
                """,

                4: """
                **ROUND 4 — Regulatory Escalation / Pre-Litigation Notice:**

                **OBJECTIVE:**
                - Serve as a final escalation before or alongside regulatory complaint or attorney review.

                **ISSUE SELECTION:**
                - Include only the strongest unresolved issues and the dispute history necessary to show repeated non-correction.
                - **Account Inclusion:** Include ALL disputed accounts from data.

                **DISPUTE STRATEGY:**
                - Reference prior dispute history, continued reporting, and failure to correct disputed information.
                - State that the matter may be escalated to the CFPB, applicable state regulators, or counsel for further review.
                - Demand prompt correction or deletion and a written response.

                **GUARDRAILS:**
                - Do not threaten litigation casually.
                - Do not state a legal claim as proven fact.
                - Do not include damages calculations unless this is specifically a demand-letter workflow.
                """,

                5: """
                **ROUND 5+ — Post-Complaint / Attorney Review / Formal Demand:**

                **OBJECTIVE:**
                - Support formal escalation after repeated unresolved disputes and prior complaint activity, if applicable.

                **ISSUE SELECTION:**
                - Focus on the strongest legally mature issues, the dispute chronology, and the ongoing failure to correct.
                - **Account Inclusion:** Include ALL disputed accounts from data.

                **DISPUTE STRATEGY:**
                - Reference complaint history, prior disputes, continued reporting, and ongoing consumer harm where supported.
                - Use this round for CFPB follow-up, state regulator escalation, attorney review memo support, or formal demand workflow.
                - If applicable, include dates, complaint identifiers, and documented continued inaccuracies.

                **GUARDRAILS:**
                - Do not mention class actions, FTC reporting, or statutory damages by default.
                - Do not include a monetary demand unless the artifact type is specifically a legal demand letter reviewed for that purpose.
                """
            }
        else:
            # === CREDITOR ROUND PROMPTS (Structure for you to paste your prompts) ===
            round_prompts = {
                1: """
                    **ROUND 1 – Initial Debt Validation & Documentation Request (FDCPA/FCRA Furnisher Dispute):**
                    - **Violation Selection Rule (Default):** For EACH account, select **one most clear and supportable violation** related to validation, reporting accuracy, ownership, or documentation gaps. 
                    If no strong violation exists, use the fallback: 
                    “Requesting complete debt validation, verification, and proof of permissible purpose to collect and report.”
                    - **Legal Framing:**  
                    Request full validation under **FDCPA §809(a) / 15 USC 1692g(b)** for debt collectors, and accuracy verification under **FCRA §623(a)(1)(A)** for original creditors/furnishers.  
                    State that no collection activity or credit reporting may continue until proper validation is supplied.
                    - **Validation Requirements:**  
                    Request:  
                    1. Proof of ownership or assignment (chain of title)  
                    2. Contract or agreement bearing the consumer’s name  
                    3. Itemized accounting of all charges, interest, and fees  
                    4. Identity of original creditor  
                    5. Proof of permissible purpose to report to bureaus  
                    6. Copies of prior notices required by law  
                    - **No-Violation Scenario:**  
                    If an account lacks clear violations, still include it and dispute based on insufficient validation, documentation gaps, inconsistent reporting, or inability to establish ownership. Zero omissions.
                    - **Account Inclusion:**  
                    EVERY account in the input must appear. Number in = number out.
                    """,

                2: """
                    **ROUND 2 – Failure to Validate / Continued Collection or Reporting:**
                        - **Account Inclusion:** Include ALL accounts from data with a follow-up statement. No omissions.
                        - **Follow-Up Requirements:**  
                        - Reference the date of the Round 1 validation request.  
                        - Document that the collector/creditor did not provide proper validation, provided incomplete validation, or continued collecting/reporting despite the dispute.
                        - **Legal Framing:**  
                    Cite **FDCPA §809(b)** (collector must cease collection until validation is provided) and **FCRA §623(a)(1)(A)** for inaccurate or unverified reporting by furnishers.
                    - **Action Request:**  
                        - Demand immediate cessation of collection activity until proper validation is completed.  
                        - Request deletion/suppression of the account from credit reporting due to failure to validate.
                    """,

                3: """
                    **ROUND 3 – Pattern of Noncompliance / Escalation Notice:**
                    - **Account Inclusion:** All accounts must be included with updated findings. Zero omissions.
                    - **Escalation Logic:**  
                    - Document the timeline: Round 1 request → Round 2 follow-up → continued failure to validate or continued collection/reporting.  
                    - Cite specific inaccuracies, missing documents, or violations observed so far.  
                    - Include **1–2 concrete, high-impact violations** per account (e.g., reporting while disputed, incorrect balances, re-aging, failure to produce contract).
                    - **Legal Framing:**  
                    Reference **ongoing noncompliance** with FDCPA duties (for collectors) or **FCRA §623** responsibilities (for creditors/furnishers).  
                    Note that repeated inaccurate reporting may constitute negligent or willful furnishing of false information.
                    - **Harm Documentation:**  
                    Mention factual harms such as credit denials, higher insurance rates, or emotional distress (without exaggeration).
                    - **Request:**  
                    Demand deletion/correction due to the repeated noncompliance.
                    """,

                4: """
                    **ROUND 4 – Final Opportunity to Resolve Before Regulatory Escalation:**
                    - **Account Inclusion:** Include ALL accounts with updated summary of dispute history.
                    - **Escalation Message:**  
                    Inform the collector/creditor that due to the documented pattern of failure to validate and continued inaccurate reporting/collection, you are preparing complaints to:  
                    - Consumer Financial Protection Bureau (CFPB),  
                    - State Attorney General,  
                    - Relevant state consumer protection agencies.
                    - **Legal Framing:**  
                    Cite the continued failures under **FDCPA §809(b)** and **FCRA §623(a)**.  
                    State that maintain inaccurate information may constitute willful furnishing of false data.
                    - **Action Request:**  
                    Demand:  
                    - Immediate deletion or correction,  
                    - Proper validation documents,  
                    - Written response by a set deadline.
                    """,

                5: """
                    **ROUND 5 – Final Notice Before Attorney Review / Post-Regulatory Filing:**
                    - **Account Inclusion:** Every disputed account must be included. No exceptions.
                    - **Complaint References:**  
                    If CFPB/AG complaints were filed, reference complaint numbers and dates.  
                    If not filed yet, reference preparation of these filings.
                    - **Final Demand:**  
                    - Document ongoing harm caused by inaccurate reporting or unlawful collection.  
                    - Reference that continued noncompliance may expose the collector/furnisher to statutory damages (FDCPA + FCRA).  
                    - Clearly request: deletion, validation, or correction.
                    - **Legal Note (Safe Language):**  
                    Use conditional phrasing only, for example:  
                    “I am considering consulting a consumer-rights attorney to review potential remedies for the ongoing violations.”
                    """
            }

        
        round_prompt = round_prompts.get(round_num, round_prompts.get(5)).format(current_round=round_num)

        # --- NEW: Explicitly create a summary context block ---
        # if previous_letter_summary and round_num > 1:
        #     # The summary is now a Markdown string directly from the payload, so we pass it as is.
        #     summary_context_prompt = f"""
        #     **PRIOR DISPUTE CONTEXT (CRITICAL):**
        #     This is a Round {round_num} follow-up letter. You MUST reference a previous dispute.
        #     The summary of the previously sent letter is provided below (in Markdown). You are required to:
        #     1.  **Scan this summary to find the date of the previous dispute.**
        #     2.  **Incorporate this date into the letter body** where you mention the prior communication (e.g., "I previously submitted a dispute regarding this matter on [Date from summary]").
            
        #     **Previous Letter Summary:**
        #     ```markdown
        #     {previous_letter_summary}
        #     ```
        #     """
        # else:
        #     summary_context_prompt = "**PRIOR DISPUTE CONTEXT: This is Round 1. Do not mention any previous disputes.**"


        if previous_letter_summary and round_num > 1:
            # Case 1: Round 2+ AND we have the previous context (Current Behavior)
            summary_context_prompt = f"""
            **PRIOR DISPUTE CONTEXT (CRITICAL):**
            This is a Round {round_num} follow-up letter. You MUST reference a previous dispute.
            The summary of the previously sent letter is provided below (in Markdown). You are required to:
            1.  **Scan this summary to find the date of the previous dispute.**
            2.  **Incorporate this date into the letter body** where you mention the prior communication (e.g., "I previously submitted a dispute regarding this matter on [Date from summary]").
            
            **Previous Letter Summary:**
            ```markdown
            {previous_letter_summary}
            ```
            """
        elif round_num > 1:
            # Case 2: Round 2+ BUT NO previous context is provided (NEW REQUIREMENT)
            summary_context_prompt = f"""
            **PRIOR DISPUTE CONTEXT (NEW USER/MISSING DATA):**
            This is a Round {round_num} letter. No summary of previous correspondence was provided.
            You MUST treat this as a **follow-up dispute** (Round {round_num}) but you **MUST NOT** reference a specific previous dispute date or its content.
            Instead, state generally that: "**This is a follow-up to my initial efforts to secure an accurate credit report.**" or similar phrasing.
            Focus the arguments on the recipient's continued failure to verify/correct after a reasonable time.
            """
        else:
            # Case 3: Round 1 (Initial Dispute)
            summary_context_prompt = "**PRIOR DISPUTE CONTEXT: This is Round 1. Do not mention any previous disputes.**"

        # --- END NEW ---



        # --- NEW: Dynamic Legal Framing Based on Recipient Type ---
        # Note: recipient_type and is_bureau are already defined above
        legal_framing_prompt = ""

        if recipient_type == RECIPIENT["BUREAU"]:
            legal_framing_prompt = """
            **LEGAL ANGLE: CRA Reinvestigation Duty.** Your primary legal argument MUST center on the bureau's duty to conduct a reasonable reinvestigation under FCRA §611 and ensure maximum possible accuracy under §607. 
            """
        elif recipient_type in [RECIPIENT["CREDITOR"], RECIPIENT["FURNISHER"]]:
            legal_framing_prompt = """
            **LEGAL ANGLE: Furnisher Accuracy Duty.** Your primary legal argument MUST center on the furnisher's duty to report complete and accurate information under FCRA §623. State that they have a responsibility to correct any inaccuracies they are being notified of.
            """
        elif recipient_type == RECIPIENT["DEBT_COLLECTOR"]:
            legal_framing_prompt = """
            **LEGAL ANGLE: FDCPA Debt Validation.** Your primary legal argument MUST be a formal demand for validation of the debt under the FDCPA, 15 U.S.C. § 1692g. State that all collection activities must cease until the debt is validated.
            """
        else:
            # Default to the CRA logic if type is unknown
            legal_framing_prompt = """
            **LEGAL ANGLE: CRA Reinvestigation Duty.** Your primary legal argument MUST center on the bureau's duty to conduct a reasonable reinvestigation under FCRA §611.
            """


        # --- 6. LETTER STRUCTURE (CRA-FRIENDLY FORMAT) ---

        # Handle empty middle name properly
        name_parts = [user_info['firstname'], user_info['middlename'], user_info['lastname']]
        user_full_name = " ".join([part for part in name_parts if part and part.strip()]).strip()
        user_full_address = f"{user_info['address']}\n{user_info['addressLine2']}\n{user_info['city']}, {user_info['state']} {user_info['zipcode']}".strip()

        # Get last 4 of SSN
        ssn_full = user_info.get('ssn', '')
        last4_ssn = ssn_full[-4:] if len(ssn_full) >= 4 else ssn_full

        # --- LETTER TEMPLATE: Bureau vs Creditor ---
        if is_bureau:
            # === BUREAU LETTER TEMPLATE (Keep existing code) ===
            letter_template = f"""
            {user_full_name}
            {user_full_address}
            DOB: {user_info['date_of_birth']}
            Last 4 of SSN: {last4_ssn}

            {recipient['name']}
            {recipient['address']}

            Date: {datetime.now().strftime("%B %d, %Y")}

            {{SUBJECT_LINE}}

            To Whom It May Concern:

            {{OPENING_PARAGRAPH}}

            {{FACTUAL_BASIS}}

            {{ACCURACY_AND_DUTY}}

            {{REQUEST_FOR_ACTION}}

            {{PROCEDURAL_TRANSPARENCY}}

            {{DISPUTED_ITEMS_TABLE}}

            {{REQUESTED_RESOLUTION}}

            {{DEADLINE_AND_CLOSING}}

            Sincerely,
            
            {{user_signature}}
            **{user_full_name}**

            {{ driver_license }}
            {{ ssn_image }}
            {{ address_verification }}"""
            
            # UPDATE: Much stronger instruction
            placeholder_note = """
            **CRITICAL MANDATE: You MUST output the `{user_signature}` placeholder exactly as written in the closing. 
            DO NOT remove it. DO NOT replace it with a name. DO NOT leave it out. 
            It is required for a downstream digital signature system.**
            """
        else:
            # === CREDITOR LETTER TEMPLATE ===
            letter_template = f"""
            {user_full_name}
            {user_full_address}
            DOB: {user_info['date_of_birth']}
            SSN: {last4_ssn}

            {recipient['name']}
            {recipient['address']}

            Date: {datetime.now().strftime("%-m/%-d/%Y")}

            {{SUBJECT_LINE}}

            To Whom it May Concern,

            {{OPENING_PARAGRAPH}}

            {{VALIDATION_REQUEST}}

            {{DISPUTED_ITEMS}}

            {{CLOSING_PARAGRAPH}}

            With Regards,
            {user_full_name}"""
            
            placeholder_note = "Do NOT include image placeholders or the user_signature placeholder for creditor/furnisher letters."


        # --- 7. TASK DESCRIPTION: Bureau vs Creditor ---
        if is_bureau:

            if tone.lower() == "plain":
                citation_instruction = """
                **CITATION RULE FOR PLAIN TONE:**
                - DO NOT mention any statute names (FCRA, FDCPA, Metro-2, etc.)
                - DO NOT include section numbers (§1681, 15 USC, etc.)
                - DO NOT use legal terminology like "violates" or "pursuant to"
                - Instead, describe problems factually:
                * "The dates don't match up"
                * "The balance shows $500 but it's marked as closed"
                * "I never opened this account"
                """
            elif tone.lower() == "professional":
                citation_instruction = """
                **CITATION RULE FOR PROFESSIONAL TONE:**
                - Use minimal legal citations - only main statute names (e.g., "FCRA" or "Fair Credit Reporting Act")
                - Avoid long section numbers
                - Focus on describing the problem clearly
                """
            else:  # legal tone
                citation_instruction = """
                **CITATION RULE FOR LEGAL TONE:**
                - Include full statutory citations with section numbers
                - Use exact citations from violations data (FCRA §1681s-2(a)(1)(A) (15 USC §1681s-2(a)(1)(A)))
                - Reference Metro-2 field codes when applicable
                """

            # === BUREAU TASK DESCRIPTION (Keep existing perfect prompt) ===
            task_description = f"""
            **TASK: Generate a CRA-Friendly Dispute Letter**
            
            **🚨 CRITICAL TONE ENFORCEMENT - READ THIS FIRST:**
            {citation_instruction}
            **THIS TONE RULE OVERRIDES ALL OTHER INSTRUCTIONS. If there is ANY conflict between this tone rule and other instructions below, the TONE RULE WINS.**
            
            You must follow this EXACT structural flow for maximum CRA compatibility:
            
            **MANDATORY CONTENT FLOW (seamlessly integrated):**
        
            **Section 1 - Subject Line (RE: line)**
            - **Requirement:** Generate a long, dynamic, and legally dense subject line (approx. 16-20 words).
            - **Structure:** Start with "RE:" and combine the following elements into a single powerful sentence:
              1. The phrase "Formal Dispute" or "Legal Demand"
              2. The specific nature of the error (e.g., "Unverified Accounts," "Fraudulent Inquiries")
              - **Examples (use similar structure, adapt to context):**
                - RE: Formal Dispute of Inaccurate Credit Reporting
                - RE: Legal Demand for Investigation Under FCRA §611
                - RE: Dispute of Unverified/Unsubstantiated Account
                - RE: Dispute of Unauthorized Inquiry
                - RE: Final Notice Before CFPB Complaint Filing
                - RE: Demand for Verification of Reporting Accuracy (FCRA §609(e))
            - **Goal:** The subject line must summarize the entire legal argument to force the CRA to categorize this as a priority dispute in the language specified in the {language_instruction}.
            
            **Section 2 - Opening (First Paragraph)**
            - Begin: "To Whom It May Concern: (in the language specified in the {language_instruction})"
            - Clearly identify what you're disputing
            - For Round 2+: Reference the previous dispute date from the summary provided
            
            **Section 3 - Factual Basis (Second Paragraph)**
            - Explain WHY the items are invalid
            - {citation_instruction}
            - State you did not authorize/initiate the accounts/inquiries if applicable
            - Use natural language, not bullet points
            
            **Section 4 - Disputed Items (Core Section)**
            {letter_format_prompt}
            - Use header: "**Disputed Items**" or "**Disputed Accounts**" (in the language specified in the {language_instruction})"
            - List each item with:
            * Creditor/Furnisher name and Account # (use bullets or dashes)
            * Describe violations in natural language - NO field names like "Field 24" or "credit_limit"
            * **MANDATORY: Follow {citation_instruction} strictly for how to describe violations**
            * **PLAIN TONE EXAMPLE:** "The account is marked as 'Current' but the payment history shows 120-day late codes - this doesn't make sense"
            * **PROFESSIONAL TONE EXAMPLE:** "The account shows conflicting status information, which appears inconsistent with FCRA reporting requirements"
            * **LEGAL TONE EXAMPLE:** "The account shows a balance of $500 but is marked as closed and charged off, which violates FCRA §1681s-2(a)(1)(A) (15 USC §1681s-2(a)(1)(A)) requiring accurate reporting"
            - **CRITICAL STATUTORY CITATION RULES (TONE-DEPENDENT):**
            * **IF PLAIN TONE:** DO NOT extract or use ANY citations - describe problems factually without legal references
            * **IF PROFESSIONAL TONE:** Use only main statute names (e.g., "FCRA" or "Fair Credit Reporting Act") - NO section numbers
            * **IF LEGAL TONE:** Extract and use exact citations from violation's `key_statutes` and `exact_citations` fields with full section numbers
            - **CRITICAL**: Translate all technical Metro-2 terms into plain English:
            * For example: Instead of writing like- "Balance field contains '-' " or "status are shown as '-' ", write like- "No balance information is provided" or "Are shown empty"
            
            **Section 5 - Resolution (Second-to-Last Paragraph)**
            - Use header: "**Requested Resolution**" (in the language specified in the {language_instruction})"
            - Number 2-3 concrete actions:
            1. Delete unverifiable items
            2. Provide updated credit report
            3. Include verification documentation
            
            **Section 6 - Closing (Final Paragraph)**
            - Professional closing referencing 30-day deadline
            - Example: "I appreciate your timely attention to this matter. Please complete the reinvestigation and mail the results to the address listed above within 30 days, as required by the Fair Credit Reporting Act."
            
            ---
            
            **WRITING STYLE RULES:**
            - NO section headers except for "**Disputed Items**" and "**Requested Resolution**"
            - NO technical database field names (credit_limit, date_opened, etc.) as it would violate policy
            - Translate database placeholders into natural language:
            * "-" or "--" = "not provided" or "no information available"
            * Empty/null = "missing" or "absent"
            * Future dates = "incorrectly shows a future date"
            - Use bullet points (•) or dashes (-) ONLY for listing disputed items
            - For Round 1: Reference Cushman v. TransUnion Corp., 115 F.3d 220
            
            ---
            
            **EXECUTION RULES:**
            - {language_instruction}
            - {legal_framing_prompt}
            - {violations_rule_prompt}
            - {dispute_method_prompt}
            - {tone_prompt}
            - {summary_context_prompt}
            - {placeholder_note}
            - {round_prompt}
            
            ---
            
            **DATA SOURCE:**
            ```json
            {disputed_accounts_info}
            ```

            **CRITICAL INSTRUCTION FOR USING VIOLATION DATA:**
            - Each account in `disputed_accounts_info` contains a `violations` array
            - Write the Section Dispute sections using the `dispute_reason` field in the tone mentioned in {citation_instruction} and {tone_prompt}
            - Each violation object contains:
              * `key_statutes`: Array of statutory citations in common formats (e.g., ["FCRA §1681s-2(a)(1)(A)", "15 USC §1681c(a)(4)"])
              * `exact_citations`: Object with organized citations by type (fcra_sections, us_code_sections, cfr_sections, metro2_fields, other_statutes)
            - **YOU MUST extract and use these exact citations when describing violations in the letter depending on the tone mentioned in {citation_instruction} and {tone_prompt}**
            - **DO NOT make up or guess statutory citations - use ONLY what is provided in the violations data**
            - **For each violation you describe, cite at least one statute from the violation's key_statutes array**
            - **When multiple violations exist for an account, prioritize citing the most severe violations' statutes**

            ---
            
            **TEMPLATE TO POPULATE:**
            ```markdown
            {letter_template}
            ```
            
            **OUTPUT:** Fully populated Markdown letter as a single string. The letter should be in the language specified in the {language_instruction}. Address every account from the data. Use natural, human-readable language. Include exact statutory citations from the violations data.
            """
            expected_output_text = "A complete CRA-friendly dispute letter in Markdown format, following the 9-section structural flow."
        else:

            if tone.lower() == "plain":
                citation_instruction = """
                **CITATION RULE FOR PLAIN TONE:**
                - DO NOT mention any statute names (FCRA, FDCPA, Metro-2, etc.)
                - DO NOT include section numbers (§1681, 15 USC, etc.)
                - DO NOT use legal terminology like "violates" or "pursuant to"
                - Instead, describe problems factually:
                * "The dates don't match up"
                * "The balance shows $500 but it's marked as closed"
                * "I never opened this account"
                """
            elif tone.lower() == "professional":
                citation_instruction = """
                **CITATION RULE FOR PROFESSIONAL TONE:**
                - Use minimal legal citations - only main statute names (e.g., "FCRA" or "Fair Credit Reporting Act")
                - Avoid long section numbers
                - Focus on describing the problem clearly
                """
            else:  # legal tone
                citation_instruction = """
                **CITATION RULE FOR LEGAL TONE:**
                - Include full statutory citations with section numbers
                - Use exact citations from violations data (FCRA §1681s-2(a)(1)(A) (15 USC §1681s-2(a)(1)(A)))
                - Reference Metro-2 field codes when applicable
                """
            # === CREDITOR TASK DESCRIPTION ===
            task_description = f"""
            **TASK: Generate a Creditor/Furnisher Validation Request Letter**
            
            **🚨 CRITICAL TONE ENFORCEMENT - READ THIS FIRST:**
            {citation_instruction}
            **THIS TONE RULE OVERRIDES ALL OTHER INSTRUCTIONS. If there is ANY conflict between this tone rule and other instructions below, the TONE RULE WINS.**
            
            You must follow this EXACT structural flow for creditor/debt collector validation requests:
            
            **MANDATORY CONTENT FLOW (seamlessly integrated):**

            **🚨 CONSUMER-FACING IDENTIFIERS (MANDATORY — CREDITOR/FURNISHER LETTERS ONLY):**
            - In the **Subject line**, **Disputed Items**, and **entire letter body**, you MUST **NOT** include internal or database-style identifiers: no "Inquiry ID", "Creditor ID", "ID 12345", "(ID …)", `account_id`, or any numeric id that exists only for app/software tracking in the JSON.
            - You **MUST** describe each item the way it would appear on a credit report: **Furnisher/Creditor name**, **Account number** (from fields like `account_number` or equivalent reported identifier—if missing, say the account number is not shown; **never** substitute an internal id), and **relevant date(s)** (e.g. `date_of_inquiry`, `date_opened`, `last_reported`, or bureau-specific dates in the data).
        
            **Section 1 - Subject Line (RE: line)**
            - **Requirement:** Generate a dynamic, and legally dense subject line (approx. 16-20 words).
            - **Structure:** Start with "Re:" followed by the request type; include **furnisher/creditor name**, **account number** when present in the data, and **date(s)**. **Do not** put internal Inquiry/Creditor IDs in the subject.
            - **Format Example:** "Re: Request for Validation of Reported Account"
            - **Goal:** Clear identification using **name + account number + dates** in {language_instruction}
            
            **Section 2 - Opening (First Paragraph)**
            - Begin with: "To Whom it May Concern," (in the language specified in the {language_instruction})
            - State the purpose: Writing regarding the account being reported to credit bureaus as a collection
            - Mention the review date of credit report (use current date or date from summary if Round 2+)
            - Identify inconsistencies found: "I identified inconsistencies in the information being reported. The status, activity dates, and overall reporting differ between TransUnion and Experian, and these inconsistencies make it necessary for me to request full validation of this account."
            - Keep tone professional and factual
            
            **Section 3 - Validation Request (Second Section with numbered list)**
            - Lead-in sentence (for example): "To ensure the accuracy of any information appearing under my name, please provide documentation establishing:"
            - Create a numbered list (1-7) requesting specific documentation:
              1. Your authority to collect or report this account
              2. The complete history of the debt, including original balance and current balance
              3. Identification of the original creditor (mention creditor name from data if available)
              4. Documentation showing assignment or transfer of the account to [current creditor/collector name]
              5. A full itemized accounting of all charges, credits, interest, and fees
              6. Records supporting the reported Date of Last Activity
              7. Copies of any notices or correspondence sent to me regarding this account
            - After the list, add a bridging paragraph explaining the inconsistencies, for example:
              * "The information currently appearing across credit bureaus contains conflicting statuses, including differences in whether the account is open or closed. Accurate documentation is needed to confirm the legitimacy of the reporting."
            
            **Section 4 - Disputed Items (Core Section)**
            Use header: "**Disputed Items**" or "**Disputed Accounts**" (in the language specified in the {language_instruction})"
            - List each item with:
            * **Furnisher/Creditor name**, **Account #** (reported field only), and **date(s)** — bullets or dashes. **Never** write "Inquiry ID …" or any internal numeric id for the item.
            * **MANDATORY: Follow {citation_instruction} strictly for how to describe violations**
            * **PLAIN TONE EXAMPLE:** "The account shows as open on one bureau but closed on another - this doesn't match up"
            * **PROFESSIONAL TONE EXAMPLE:** "The account shows conflicting status information across bureaus, which appears inconsistent with FCRA reporting requirements"
            * **LEGAL TONE EXAMPLE:** "The account shows a balance of $500 but is marked as closed and charged off, which violates FCRA §1681s-2(a)(1)(A) (15 USC §1681s-2(a)(1)(A)) requiring accurate reporting"
            - **CRITICAL STATUTORY CITATION RULES (TONE-DEPENDENT):**
            * **IF PLAIN TONE:** DO NOT extract or use ANY citations - describe problems factually without legal references (e.g., "The account shows as open on one bureau but closed on another - this doesn't match up")
            * **IF PROFESSIONAL TONE:** Use only main statute names (e.g., "FCRA" or "Fair Credit Reporting Act") - NO section numbers
            * **IF LEGAL TONE:** Extract and use exact citations from violation's `key_statutes` and `exact_citations` fields with full section numbers
            - **CRITICAL**: Translate all technical Metro-2 terms into plain English:
            * For example: Instead of writing like- "Balance field contains '-' " or "status are shown as '-' ", write like- "No balance information is provided" or "Are shown empty"
            
            **Section 5 - Closing (Final Paragraph)**
            - Request for mailing documentation, for example: "Please mail the requested documentation to the address associated with this correspondence."
            - State intention to review, for example: "I will review the information once received before taking any further steps regarding this account."
            - Professional sign-off: "With Regards," followed by the consumer's name
            - DO NOT include "Sincerely" - use "With Regards," as shown in the example
            
            
            **WRITING STYLE RULES FOR CREDITOR LETTERS:**
            - {citation_instruction}
            - Focus on requesting validation and documentation
            - NO section headers except when listing multiple disputed accounts
            - NO technical database field names (credit_limit, date_opened, etc.)
            - Translate database placeholders into natural language:
              * "-" or "--" = "not provided" or "no information available" or "missing" (for example: The furnisher name and account number are missing, the balance, status, and dates are all missing, and the last reported date is in the future.)
              * Empty/null = "missing" or "absent"
              * Inconsistent dates = "differ between bureaus" or "show conflicting information"
            
            **CRITICAL DIFFERENCES FROM BUREAU LETTERS:**
            - Creditor letters are validation requests, NOT disputes
            - Focus on requesting documentation and proof of authority
            - Mention inconsistencies across bureaus as justification
            - Follow {citation_instruction} for citation style based on tone
            - Request for mailing documentation to address
            - Use "With Regards," instead of "Sincerely,"
            
            ---
            
            **EXECUTION RULES:**
            - {language_instruction}
            - {tone_prompt}
            - {legal_framing_prompt}
            - {violations_rule_prompt}
            - {summary_context_prompt}
            - {placeholder_note}
            - {round_prompt}
            
            ---
            
            **DATA SOURCE:**
            ```json
            {disputed_accounts_info}
            ```
            
            **USING ACCOUNT DATA FOR CREDITOR LETTERS:**
            - Extract account number, creditor name, and original creditor from the data
            - Use **account number** (real reported value only), **creditor/furnisher name**, and **original creditor** when present; **do not** copy internal `id`, `inquiry_id`, `account_id`, or similar into the letter text.
            - Identify what information is inconsistent (status, dates, balances across bureaus)
            - Mention specific inconsistencies found in plain language
            - DO NOT cite violations or statutes in Round 1 - just describe what's wrong
            - Focus on: "The information differs between TransUnion and Experian" type statements
            - Example: "The account shows as open on one bureau but closed on another"
            - Example: "No date of last activity is provided"
            - Example: "The balance reported differs between bureaus"

            ---
            
            **TEMPLATE TO POPULATE:**
            ```markdown
            {letter_template}
            ```
            
            **OUTPUT:** Fully populated Markdown letter as a single string. The letter should be in the language specified in the {language_instruction}. Address every account from the data. Use natural, human-readable language appropriate for a validation request to a creditor or debt collector. NO legal citations for Round 1.
            """
            expected_output_text = "A complete creditor/furnisher validation request letter in Markdown format, following the plain-language structural flow shown in the example."

        return Task(
            description=task_description,
            agent=agent,
            expected_output=expected_output_text,
        )

        #GPT 4o LOGIC

        # user_full_name = f"{user_info['firstname']} {user_info['middlename']} {user_info['lastname']}".strip()
        # user_full_address = f"{user_info['address']}\n{user_info['addressLine2']}\n{user_info['city']}, {user_info['state']} {user_info['zipcode']}".strip()

        # letter_template_base = f"""
        # {user_full_name}
        # {user_full_address}
        # Date of Birth: {user_info['date_of_birth']}
        # SSN: {user_info['ssn']}
        # Email: {user_info.get('email', 'N/A')}

        # Date: {datetime.now().strftime("%B %d, %Y")}

        # {recipient['name']}
        # {recipient['address']}

        # Subject: {{SUBJECT_LINE_PLACEHOLDER}}

        # Dear {recipient['name']},

        # {{letter_body}}

        # Sincerely,
        # **{user_full_name}**"""

        # image_placeholders = """

        # { driver_license }
        # { ssn_image }
        # """

        # letter_template = letter_template_base
        # if recipient.get('recipient_type') in [RECIPIENT["BUREAU"], RECIPIENT["LEXISNEXIS"]]:
        #     letter_template += image_placeholders
        #     placeholder_rule_prompt = """
        #     - **Placeholder Rule:** Your final output **MUST** include the `{{ driver_license }}` and `{{ ssn_image }}` placeholders at the very end of the letter, exactly as written.
        #     """
        # else:
        #     placeholder_rule_prompt = """
        #     - **Placeholder Rule:** This is a letter to a creditor/furnisher. **DO NOT** include any image placeholders. The letter must end with the user's signature.
        #     """

        # # --- REVISED AND CORRECTED TASK DESCRIPTION ---
        # return Task(
        #     description=f"""
        #     ### 1. GOAL ###
        #     Your goal is to generate a complete and consolidated dispute letter in Markdown format by populating the provided template.

        #     ### 2. CONTEXT & RULES ###
        #     Adhere strictly to these rules:
        #     - **Tone:** {prompt_details["tone_prompt"]}
        #     - **Style:** {prompt_details["style_prompt"]}
        #     - **Round:** {prompt_details["round_prompt"]}
        #     - **Prior History:** {summary_context_prompt}

        #     ### 3. DATA FOR THE LETTER ###
        #     - **Disputed Accounts & Violations:**
        #     ```json
        #     {json.dumps(disputed_accounts_info, indent=2)}
        #     ```

        #     ### 4. INSTRUCTIONS ###
        #     1.  **Generate Subject Line:** Create a concise, professional subject line to replace `{{SUBJECT_LINE_PLACEHOLDER}}`.
        #     2.  **Generate Letter Body:** Create a persuasive and legally sound letter body to replace `{{letter_body}}`.
        #         -   Address every account listed in the data.
        #         -   Identify each account using ONLY its **Furnisher/Creditor Name** and **Account Number**.
        #         -   Detail the specific violations for each account. If none are listed, state the account is inaccurate and unverifiable, demanding verification under FCRA §§607(b) & 611.
        #         -   For Round 1, demand validation and reference `Cushman v. TransUnion Corp.`.
        #         -   For Round 2+, state that they have failed to provide a method of verification previously.
        #     3.  **Follow the Placeholder Rule:** {placeholder_rule_prompt}
        #     4.  **Use the Template:** Assemble the final letter using the provided template.

        #     **LETTER TEMPLATE TO POPULATE:**
        #     ```markdown
        #     {letter_template}
        #     ```

        #     ### 5. OUTPUT REQUIREMENTS ###
        #     - Your final output **MUST** be the complete, fully populated Markdown letter as a single string.
        #     - You **MUST** wrap this entire Markdown letter inside a `Final Answer:` block.
        #     - Do not include any text, notes, or explanations outside of the `Final Answer:` block.

        #     ### 6. EXAMPLE OUTPUT STRUCTURE ###
        #     ```
        #     Thought: I have analyzed all requirements and data. I will now draft the complete dispute letter in Markdown, ensuring all accounts are included and the tone, style, and round context are correct. I will then wrap the final letter in the Final Answer block.
        #     Final Answer: {user_full_name}
        # {user_full_address}
        # Date of Birth: {user_info['date_of_birth']}
        # SSN: {user_info['ssn']}
        # Email: {user_info.get('email', 'N/A')}

        # Date: {datetime.now().strftime("%B %d, %Y")}

        # {recipient['name']}
        # {recipient['address']}

        # Subject: Formal Dispute of Inaccurate Information on My Credit Report

        # Dear {recipient['name']},

        # This letter is a formal dispute of the inaccurate and unverified information you are reporting on my credit file...
        # ... (rest of the complete markdown letter) ...
        #     ```
        #     """,
        #     agent=agent,
        #     expected_output="A complete consolidated dispute letter formatted in Markdown. The output should be a single string, not JSON, and should not contain any text outside the letter itself.",
        # )
    

# --- MODEL PRICING (NEW) ---
# MODEL_PRICING = {
#     "gpt-5": {
#         "input": 1.25 / 1_000_000,
#         "output": 10.00 / 1_000_000,
#     },
#     "gpt-5-mini": {
#         "input": 0.25 / 1_000_000,
#         "output": 2.00 / 1_000_000,
#     },
#     "gpt-5-nano": {
#         "input": 0.05 / 1_000_000,
#         "output": 0.40 / 1_000_000,
#     },
#     "gpt-5-chat-latest": {
#         "input": 1.25 / 1_000_000,
#         "output": 10.00 / 1_000_000,
#     },
#     "gpt-4.1": {
#         "input": 2.00 / 1_000_000,
#         "output": 8.00 / 1_000_000,
#     },
#     "gpt-4.1-mini": {
#         "input": 0.40 / 1_000_000,
#         "output": 1.60 / 1_000_000,
#     },
#     "gpt-4.1-nano": {
#         "input": 0.10 / 1_000_000,
#         "output": 0.40 / 1_000_000,
#     },
#     "gpt-4o": {
#         "input": 2.50 / 1_000_000,
#         "output": 10.00 / 1_000_000,
#     },
#     "gpt-4o-2024-05-13": {
#         "input": 5.00 / 1_000_000,
#         "output": 15.00 / 1_000_000,
#     },
#     "gpt-4o-mini": {
#         "input": 0.15 / 1_000_000,
#         "output": 0.60 / 1_000_000,
#     },
#     "gpt-realtime": {
#         "input": 4.00 / 1_000_000,
#         "output": 16.00 / 1_000_000,
#     },
#     "gpt-4o-realtime-preview": {
#         "input": 5.00 / 1_000_000,
#         "output": 20.00 / 1_000_000,
#     },
#     "gpt-4o-mini-realtime-preview": {
#         "input": 0.60 / 1_000_000,
#         "output": 2.40 / 1_000_000,
#     },
# }


GROQ_PRICING = {
    "groq/openai/gpt-oss-20b": {
        "input": 0.10 / 1_000_000,
        "output": 0.50 / 1_000_000,
    },
    "groq/openai/gpt-oss-120b": {
        "input": 0.15 / 1_000_000,
        "output": 0.75 / 1_000_000,
    },
    "groq/deepseek-r1-distill-llama-70B-128k": {
        "input": 0.75 / 1_000_000,
        "output": 0.99 / 1_000_000,
    },
}


VIOLATION_ANALYSIS_KICKOFF_RETRIES = 2


def _unwrap_markdown_json_fence(text: str) -> str:
    t = text.strip()
    if not t.startswith("```"):
        return t
    lines = t.split("\n")
    if lines and lines[0].strip().startswith("```"):
        lines = lines[1:]
    while lines and lines[-1].strip().rstrip("`").strip() == "":
        lines.pop()
    while lines and lines[-1].strip() in ("```", "````"):
        lines.pop()
    return "\n".join(lines).strip()


def _extract_balanced_json_object(text: str) -> str | None:
    """Find first top-level {...} slice, respecting strings and escapes."""
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def _try_decode_llm_json_blob(text: str) -> Any | None:
    """Parse JSON from raw LLM text (direct, fenced, or embedded object)."""
    if not text or not str(text).strip():
        return None
    candidates = []
    unwrapped = _unwrap_markdown_json_fence(text)
    candidates.append(unwrapped.strip())
    extracted = _extract_balanced_json_object(unwrapped)
    if extracted:
        candidates.append(extracted)
    seen: set[str] = set()
    for blob in candidates:
        if not blob or blob in seen:
            continue
        seen.add(blob)
        try:
            return json.loads(blob)
        except json.JSONDecodeError:
            continue
    return None


def _default_violation_analysis_dict(account_details: Dict[str, Any], **extra: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "account_id": str(account_details.get("id", "N/A")),
        "furnisher_name": account_details.get("furnisher_name")
        or account_details.get("creditor_name")
        or "N/A",
        "account_type_detected": "unknown",
        "violations": [],
    }
    out.update(extra)
    return out


def _coerce_parsed_violation_structure(parsed: Any, account_details: Dict[str, Any]) -> Dict[str, Any]:
    bid = str(account_details.get("id", "N/A"))
    bfn = account_details.get("furnisher_name") or account_details.get("creditor_name") or "N/A"
    if isinstance(parsed, list):
        return {
            "account_id": bid,
            "furnisher_name": bfn,
            "account_type_detected": "unknown",
            "violations": parsed,
        }
    if not isinstance(parsed, dict):
        return _default_violation_analysis_dict(
            account_details,
            parse_note=f"root_type_{type(parsed).__name__}",
        )

    d = parsed
    viols = d.get("violations")
    if isinstance(viols, list):
        vlist = viols
    elif viols is None and ("description" in d or "type" in d):
        meta = {"account_id", "furnisher_name", "account_type_detected", "violations"}
        one = {k: v for k, v in d.items() if k not in meta}
        vlist = [one] if one else []
    else:
        vlist = []

    return {
        "account_id": str(d.get("account_id") or bid),
        "furnisher_name": d.get("furnisher_name") or d.get("creditor_name") or bfn,
        "account_type_detected": d.get("account_type_detected") or "unknown",
        "violations": vlist,
    }


def _looks_like_date_representation_format_violation(text: str) -> bool:
    """ISO vs MMDDYYYY / delimiters — excluded from violation output."""
    t = text.lower()
    if ("eight-digit" in t or "eight digit" in t or "8-digit" in t or "8 digit" in t) and "mmdd" in t:
        return True
    if "iso format" in t or "iso-style" in t:
        if any(x in t for x in ("mmdd", "mm/dd", "metro-2", "eight", "8-digit", "8 digit")):
            return True
    if re.search(r"yyyy-mm-dd|yyyy–mm–dd", t):
        if any(
            x in t
            for x in (
                "mmdd",
                "mm/dd",
                "eight",
                "8-digit",
                "8 digit",
                "required format",
                "instead of",
                "rather than",
            )
        ):
            return True
    for phrase in (
        "wrong date format",
        "incorrect date format",
        "invalid date format",
        "non-standard date format",
        "date format violation",
        "improper date format",
    ):
        if phrase in t and any(
            x in t for x in ("iso", "yyyy", "mmdd", "slash", "hyphen", "delimiter", "metro-2", "eight", "8-digit")
        ):
            return True
    if "metro-2" in t and "date" in t and "format" in t:
        if any(x in t for x in ("iso", "yyyy-mm", "mmddyyyy", "eight-digit", "8-digit", "delimiter")):
            return True
    return False


def _filter_date_format_violations(violations: List[Any]) -> List[Any]:
    """Drop violations that are only about date string representation; temporal logic relies on the analyst prompt."""
    if not violations:
        return violations
    out: List[Any] = []
    for v in violations:
        if not isinstance(v, dict):
            out.append(v)
            continue
        parts = [
            str(v.get("type") or ""),
            str(v.get("description") or ""),
            str(v.get("explanation") or ""),
            str(v.get("field_affected") or ""),
            str(v.get("field_value") or ""),
        ]
        blob = " ".join(parts)
        if _looks_like_date_representation_format_violation(blob):
            continue
        out.append(v)
    return out


def _normalize_violation_analysis_output(raw_text: str, account_details: Dict[str, Any]) -> Dict[str, Any]:
    parsed = _try_decode_llm_json_blob(raw_text)
    if parsed is None:
        acc_id = account_details.get("id", "unknown")
        logger.error(
            f"Violation analyst output not parseable as JSON (account {acc_id}); using empty violations shell."
        )
        return _default_violation_analysis_dict(
            account_details,
            error="unparseable_json",
            raw_output_preview=(raw_text or "")[:8000],
        )
    coerced = _coerce_parsed_violation_structure(parsed, account_details)
    viols = coerced.get("violations")
    if isinstance(viols, list):
        coerced["violations"] = _filter_date_format_violations(viols)
    if not coerced.get("violations"):
        logger.warning(
            f"Violation analyst JSON parsed but violations empty (account {account_details.get('id', 'unknown')})."
        )
    return coerced


def _analysis_usage_and_cost(
    result_obj: Any,
    crew_analysis: Any,
    analysis_task: Task,
    analysis_content: str,
    model_name: str,
    pricing: Dict[str, float],
    account_id: Any,
) -> tuple[float, float, float, float]:
    input_tokens = output_tokens = total_tokens = 0.0
    if result_obj is not None:
        usage = getattr(result_obj, "token_usage", None)
        if usage:
            input_tokens = float(getattr(usage, "prompt_tokens", 0) or 0)
            output_tokens = float(getattr(usage, "completion_tokens", 0) or 0)
            total_tokens = float(getattr(usage, "total_tokens", input_tokens + output_tokens) or 0)

    if total_tokens == 0 and crew_analysis is not None:
        if hasattr(crew_analysis, "usage_metrics") and crew_analysis.usage_metrics:
            um = crew_analysis.usage_metrics
            input_tokens = float(getattr(um, "prompt_tokens", 0) or 0)
            output_tokens = float(getattr(um, "completion_tokens", 0) or 0)
            total_tokens = float(getattr(um, "total_tokens", input_tokens + output_tokens) or 0)

    if total_tokens == 0:
        logger.warning(f"No usage metadata for account {account_id} – using estimate.")
        input_tokens = len(analysis_task.description.split()) * 1.3
        ac = (analysis_content or "").strip()
        output_tokens = (len(ac.split()) * 1.1) if ac else 50.0
        total_tokens = float(int(input_tokens + output_tokens))

    cost = (input_tokens * pricing["input"]) + (output_tokens * pricing["output"])
    return input_tokens, output_tokens, total_tokens, cost


# --- Helper function for parallel analysis, now with usage/cost ---
def _run_analysis_task(analyst: Agent, analysis_task: Task, account_item: Dict[str, Any]) -> Dict[str, Any] | None:
    if not account_item or not isinstance(account_item, dict):
        logger.error("Violation analysis: missing or invalid account_item")
        return None
    details = account_item.get("account_details")
    if not details or not isinstance(details, dict):
        logger.error("Violation analysis: missing account_details on account_item")
        return None

    acc_id = details.get("id", "unknown")
    model_name = getattr(getattr(analyst, "llm", None), "model", None) or "groq/openai/gpt-oss-120b"
    pricing = GROQ_PRICING.get(model_name, {"input": 0.75 / 1e6, "output": 0.99 / 1e6})

    def _result_dict(
        violations_data: Dict[str, Any],
        result_obj: Any,
        crew_analysis: Any,
        analysis_content: str,
    ) -> Dict[str, Any]:
        it, ot, tt, cost = _analysis_usage_and_cost(
            result_obj,
            crew_analysis,
            analysis_task,
            analysis_content,
            model_name,
            pricing,
            acc_id,
        )
        return {
            "account_item": account_item,
            "violations": violations_data,
            "usage": {
                "model": model_name,
                "input_tokens": int(it),
                "output_tokens": int(ot),
                "total_tokens": int(tt),
                "cost_usd": round(cost, 8),
            },
        }

    result_obj: Any = None
    crew_analysis: Any = None
    analysis_content = ""
    last_error: Exception | None = None

    for attempt in range(VIOLATION_ANALYSIS_KICKOFF_RETRIES):
        try:
            crew_analysis = Crew(agents=[analyst], tasks=[analysis_task], verbose=True)
            result_obj = crew_analysis.kickoff()
        except Exception as e:
            last_error = e
            logger.warning(
                f"Violation analysis kickoff failed (attempt {attempt + 1}/{VIOLATION_ANALYSIS_KICKOFF_RETRIES}) "
                f"account {acc_id}: {e}"
            )
            if attempt + 1 < VIOLATION_ANALYSIS_KICKOFF_RETRIES:
                time.sleep(1.0)
            continue

        if result_obj is None:
            last_error = ValueError("Crew kickoff returned None")
            logger.warning(f"Violation analysis empty result object (account {acc_id}); retrying.")
            if attempt + 1 < VIOLATION_ANALYSIS_KICKOFF_RETRIES:
                time.sleep(1.0)
            continue

        text = str(result_obj).strip()
        if not text or text.lower() in ("none", "null"):
            last_error = ValueError("Empty LLM response body")
            logger.warning(f"Violation analysis empty string output (account {acc_id}); retrying.")
            result_obj = None
            if attempt + 1 < VIOLATION_ANALYSIS_KICKOFF_RETRIES:
                time.sleep(1.0)
            continue

        analysis_content = text
        break
    else:
        logger.error(f"Violation analysis exhausted retries for account {acc_id}: {last_error}")
        fallback = _default_violation_analysis_dict(
            details,
            error="violation_analysis_llm_failed",
            detail=str(last_error) if last_error else "unknown",
        )
        return _result_dict(fallback, None, None, "")

    try:
        violations_data = _normalize_violation_analysis_output(analysis_content, details)
        return _result_dict(violations_data, result_obj, crew_analysis, analysis_content)
    except Exception as e:
        logger.error(f"Violation analysis post-process failed for account {acc_id}: {e}", exc_info=True)
        fallback = _default_violation_analysis_dict(
            details,
            error="violation_analysis_postprocess_failed",
            detail=str(e),
            raw_output_preview=analysis_content[:8000],
        )
        return _result_dict(fallback, result_obj, crew_analysis, analysis_content)

# --- RUN LETTER GENERATION TASK ---
def _run_letter_generation_task(agents: CreditDisputeAgents, tasks: CreditDisputeTasks, group_data: Dict[str, Any], user_info: Dict[str, Any], round_num: int, tone: str, dispute_method: str, letter_format: str, violations_per_account: Dict[str, Any], previous_letter_summary: str, language: str) -> Dict[str, Any]:
    global input_tokens, output_tokens, total_tokens, cost
    input_tokens = output_tokens = total_tokens = 0
    cost = 0.0

    letter_agent = agents.letter_generator_agent()
    
    # Extract recipient info and accounts from group_data
    recipient_info = group_data["recipient_info"]
    disputed_accounts_info = group_data["accounts"]

    # Handle violations count logic
    violations_count = violations_per_account
    if isinstance(violations_per_account, dict):
        violations_count = violations_per_account.get('count', violations_per_account.get('max', 3))
    elif not isinstance(violations_per_account, int):
        violations_count = 3

    # --- PASS THE STRING, NOT THE DICT ---
    letter_generation_task = tasks.generate_consolidated_dispute_letter(
        agent=letter_agent,
        user_info=user_info,
        recipient=recipient_info,
        disputed_accounts_info=disputed_accounts_info,  # <--- Passing the TOON string here
        round_num=round_num,
        tone=tone,
        dispute_method=dispute_method,
        letter_format=letter_format,
        violations_per_account=violations_count,
        previous_letter_summary=previous_letter_summary,
        images=None,
        language=language
    )
    crew_letter = Crew(agents=[letter_agent], tasks=[letter_generation_task], verbose=True)
    
    try:
        letter_result_obj = crew_letter.kickoff()
        letter_content = str(letter_result_obj)

        # --- START NEW LOGIC: FORCE SIGNATURE PLACEHOLDER ---
        recipient_info = group_data["recipient_info"]
        
        # 1. Check if this is a bureau
        is_bureau = (
            recipient_info.get('recipient_type') in [RECIPIENT["BUREAU"], RECIPIENT["LEXISNEXIS"]] or
            recipient_info.get('recipient_type') in ["BUREAU", "LEXISNEXIS"] or
            normalize_bureau_name(recipient_info.get('name', '')) in ["Equifax", "TransUnion", "Experian"]
        )

        # 2. If it is a bureau and the placeholder is missing, inject it manually
        if is_bureau and "{user_signature}" not in letter_content:
            logger.warning(f"LLM missed {{user_signature}} for {recipient_info.get('name')}. Injecting manually.")
            
            # Attempt to find the user's name bolded or standard to inject before it
            name_check = f"**{user_info['firstname']}"
            
            if name_check in letter_content:
                # Inject before the bolded name
                letter_content = letter_content.replace(name_check, f"{{user_signature}}\n{name_check}")
            elif "Sincerely," in letter_content:
                # Inject after Sincerely
                letter_content = letter_content.replace("Sincerely,", f"Sincerely,\n\n{{user_signature}}")
            else:
                # Fallback: Append to the end
                letter_content += f"\n\nSincerely,\n\n{{user_signature}}\n**{user_info['firstname']} {user_info['lastname']}**"
        # --- END NEW LOGIC ---

        # --- ROBUST USAGE EXTRACTION ---
        input_tokens = 0
        output_tokens = 0
        total_tokens = 0
        
        # Determine pricing
        model_name = letter_agent.llm.model
        pricing = GROQ_PRICING.get(model_name, {"input": 0.15/1e6, "output": 0.75/1e6})
        
        # 1. Try result object
        usage = getattr(letter_result_obj, "token_usage", None)
        if usage:
            input_tokens = getattr(usage, "prompt_tokens", 0)
            output_tokens = getattr(usage, "completion_tokens", 0)
            total_tokens = getattr(usage, "total_tokens", input_tokens + output_tokens)
            
        # 2. Check Crew metrics
        if total_tokens == 0 and hasattr(crew_letter, "usage_metrics") and crew_letter.usage_metrics:
            input_tokens = getattr(crew_letter.usage_metrics, "prompt_tokens", 0)
            output_tokens = getattr(crew_letter.usage_metrics, "completion_tokens", 0)
            total_tokens = getattr(crew_letter.usage_metrics, "total_tokens", input_tokens + output_tokens)
            
        # 3. Fallback to estimation
        if total_tokens == 0:
            logger.warning(f"No usage metadata for {recipient_info.get('name')} – using estimate.")
            input_tokens = len(letter_generation_task.description.split()) * 1.3
            output_tokens = len(letter_content.split()) * 1.1
            total_tokens = int(input_tokens + output_tokens)

        cost = (input_tokens * pricing["input"]) + (output_tokens * pricing["output"])

        # Letter key generation
        recipient_info = group_data["recipient_info"]
        if recipient_info.get('recipient_type') == "BUREAU" or recipient_info.get('recipient_type') == RECIPIENT["BUREAU"]:
            # For bureau letters, normalize the bureau name to short form (e.g., "Experian", "TransUnion", "Equifax")
            bureau_name = recipient_info.get('name', '')
            letter_key = normalize_bureau_name(bureau_name)
        else:
            # For creditor letters, use the recipient ID
            recipient_id = recipient_info.get('id')
            if recipient_id is not None:
                letter_key = str(recipient_id)
            else:
                first_account_id = group_data["accounts"][0]['account_details'].get('id')
                letter_key = str(first_account_id) if first_account_id else f"creditor-{recipient_info['name'].lower()}"

        return {
            "letter_key": letter_key,
            "letter_content": letter_content,
            "usage": {
                "model": model_name,
                "input_tokens": int(input_tokens),
                "output_tokens": int(output_tokens),
                "total_tokens": int(total_tokens),
                "cost_usd": round(cost, 8)
            }
        }
    except Exception as e:
        logger.error(f"Letter gen failed for {group_data['recipient_info']['name']}: {e}")
        return None

# --- Main CrewAI Workflow Function ---
# --- Main CrewAI Workflow Function ---
def process_accounts_with_crewai(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Orchestrates the entire credit dispute letter generation process.
    Returns detailed token usage and cost structure as in summaries.py.
    """
    logger.info("Starting main workflow.")
    temp_dir = tempfile.mkdtemp()

    # --- TOKEN AND COST AGGREGATION ---
    per_task_usage = {}
    total_input_tokens = 0
    total_output_tokens = 0
    total_cost = 0.0
    used_models = set()

    try:
        extracted_data = extract_payload_data(payload)
        accounts_to_dispute = extracted_data['accounts_to_dispute']
        if not accounts_to_dispute:
            if extracted_data.get("all_selected_accounts_non_reporting"):
                return {
                    "status": "failed- account(s) selected has no data",
                    "letters_generated": 0,
                    "round_number": extracted_data.get("round", 1),
                    "language": extracted_data.get("language", "english"),
                    "dispute_letters": {},
                    "dispute_id": payload.get("dispute_id", "N/A"),
                    "timestamp": datetime.now().isoformat(),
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
                }
            return {
                "status": "success",
                "letters_generated": 0,
                "round_number": extracted_data.get("round", 1),
                "language": extracted_data.get('language', 'english'),
                "dispute_letters": {},
                "dispute_id": payload.get("dispute_id", "N/A"),
                "timestamp": datetime.now().isoformat(),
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
            }

        agents = CreditDisputeAgents()
        tasks = CreditDisputeTasks()
        violation_analyst = agents.violation_analyst_agent()

        # Step 3: Parallel Violation Analysis
        analysis_results = []
        analysis_task_idx = 0
        with concurrent.futures.ThreadPoolExecutor() as executor:
            future_to_item = {
                executor.submit(
                    _run_analysis_task,
                    violation_analyst,
                    tasks.analyze_violations(
                        violation_analyst, item['account_details'], extracted_data['round'], extracted_data['dispute_method'], temp_dir
                    ),
                    item
                ): item
                for item in accounts_to_dispute
            }
            for future in concurrent.futures.as_completed(future_to_item):
                item = future_to_item[future]
                acc_id = item["account_details"].get("id", "unknown")
                try:
                    result = future.result()
                except Exception as e:
                    logger.error(f"Violation analysis task failed for account {acc_id}: {e}", exc_info=True)
                    result = None
                if result is None:
                    logger.warning(
                        f"Violation analysis returned no usable result for account {acc_id} "
                        "(LLM empty/error response). Skipping this account."
                    )
                    continue
                analysis_results.append(result)
                if result.get("usage"):
                    per_task_usage[f"analysis_task_{analysis_task_idx}"] = result["usage"]
                    total_input_tokens += result["usage"].get("input_tokens", 0)
                    total_output_tokens += result["usage"].get("output_tokens", 0)
                    total_cost += result["usage"].get("cost_usd", 0.0)
                    used_models.add(result["usage"].get("model"))
                analysis_task_idx += 1

        if not analysis_results:
            logger.error("All violation analyses failed; no dispute letters generated.")
            return {
                "status": "success",
                "letters_generated": 0,
                "round_number": extracted_data["round"],
                "language": extracted_data.get("language", "english"),
                "dispute_letters": {},
                "dispute_id": payload.get("dispute_id", "N/A"),
                "timestamp": datetime.now().isoformat(),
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
                "message": "All violation analyses failed; no letters generated.",
            }

        # Step 4: Group Accounts by Recipient
        grouped_disputed_accounts = {}
        for result in analysis_results:
            recipient_key = result['account_item']['recipient']['name']
            if recipient_key not in grouped_disputed_accounts:
                grouped_disputed_accounts[recipient_key] = {
                    "recipient_info": result['account_item']['recipient'],
                    "accounts": []
                }
            grouped_disputed_accounts[recipient_key]["accounts"].append({
                "account_details": result['account_item']['account_details'],
                "violations": result['violations']
            })

        # Step 5: Parallel Letter Generation
        final_dispute_letters = {}
        with concurrent.futures.ThreadPoolExecutor() as executor:
            letter_futures = [
                executor.submit(
                    _run_letter_generation_task,
                    agents, 
                    tasks, 
                    group_data, 
                    extracted_data['user_info'], 
                    extracted_data['round'],
                    extracted_data['tone'], 
                    extracted_data['dispute_method'], 
                    extracted_data['letter_format'], 
                    extracted_data['violations_per_account'],
                    extracted_data['previous_letter_summary'],
                    extracted_data['language']
                ) for group_data in grouped_disputed_accounts.values()  
            ]
            offset = len(per_task_usage)
            for idx, future in enumerate(concurrent.futures.as_completed(letter_futures)):
                result = future.result()
                if result:
                    final_dispute_letters[result['letter_key']] = {
                        "letter_content": result['letter_content']
                    }
                    if result.get("usage"):
                        per_task_usage[f"letter_task_{offset + idx}"] = result["usage"]
                        total_input_tokens += result["usage"].get("input_tokens", 0)
                        total_output_tokens += result["usage"].get("output_tokens", 0)
                        total_cost += result["usage"].get("cost_usd", 0.0)
                        used_models.add(result["usage"].get("model"))

        # --- VALIDATION LAYER (unchanged) ---
        logger.info("--- Validation Layer Summary ---")
        all_letter_content = " ".join([letter['letter_content'] for letter in final_dispute_letters.values()])
        total_selected_accounts = len(accounts_to_dispute)
        validated_account_ids = set()
        missing_account_ids = set()
        for account_item in accounts_to_dispute:
            details = account_item['account_details']
            acc_id = details.get('id', 'Unknown ID')
            acc_num = details.get('account_number')
            if acc_num and str(acc_num) in all_letter_content:
                validated_account_ids.add(acc_id)
            else:
                missing_account_ids.add(acc_id)
        logger.info(f"Total Selected Accounts for Dispute: {total_selected_accounts}")
        logger.info(f"Accounts Found in Generated Letters: {len(validated_account_ids)}")
        logger.info(f"Accounts Missing from Generated Letters: {len(missing_account_ids)}")
        if missing_account_ids:
            logger.warning(f"MISSING Account IDs: {list(missing_account_ids)}")
        else:
            logger.info("✅ All selected accounts were successfully included in the generated letters.")

        # --- FORMAT TOKEN USAGE PAYLOAD (standardized shape) ---
        models_used_with_pricing = []
        for model_name in used_models:
            if model_name and model_name in GROQ_PRICING:
                models_used_with_pricing.append({
                    "name": model_name,
                    "input_token_price_per_million": GROQ_PRICING[model_name]["input"] * 1_000_000,
                    "output_token_price_per_million": GROQ_PRICING[model_name]["output"] * 1_000_000,
                })
        per_task_breakdown = {}
        for task_key, task_usage in per_task_usage.items():
            if task_usage:
                model_name = task_usage.get("model", "unknown")
                if "analysis_task_" in task_key:
                    idx = task_key.replace("analysis_task_", "")
                    task_name = f"Violation Analysis - {idx}"
                else:
                    idx = task_key.replace("letter_task_", "")
                    task_name = f"Letter Generation - {idx}"
                per_task_breakdown[task_key] = {
                    "task_name": task_name,
                    "model_used": model_name,
                    "input_tokens": int(task_usage.get("input_tokens", 0)),
                    "output_tokens": int(task_usage.get("output_tokens", 0)),
                    "total_tokens": int(task_usage.get("total_tokens", 0)),
                    "cost_usd": f"{task_usage.get('cost_usd', 0):.6f}",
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

        # --- FINAL PAYLOAD ---
        return {
            "status": "success",
            "letters_generated": len(final_dispute_letters),
            "round_number": extracted_data['round'],
            "language": extracted_data['language'], # <--- ADDED LANGUAGE HERE
            "dispute_letters": final_dispute_letters,
            "dispute_id": payload.get("dispute_id", "N/A"),
            "timestamp": datetime.now().isoformat(),
            "token_usage": processed_token_usage,
        }

    except Exception as e:
        logger.error(f"Critical error in workflow: {e}", exc_info=True)
        return {"status": "error", "message": str(e)}
    finally:
        shutil.rmtree(temp_dir)