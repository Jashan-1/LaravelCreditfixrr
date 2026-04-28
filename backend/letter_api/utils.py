import os
import json
from dotenv import load_dotenv
from crewai import Agent, Task, Crew
from typing import Dict, Any, List
import logging
import base64
from datetime import datetime, date
import tempfile
import shutil
import concurrent.futures
from itertools import cycle
from threading import Lock
import re

from langchain_openai import ChatOpenAI

# Load environment variables from .env file
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s') # Set to INFO for production
logger = logging.getLogger(__name__)

# --- NEW: Date Utility Functions ---
def standardize_date_format(date_value: Any, target_format: str = "US") -> str:
    """
    Standardizes date formats to either US (MM/DD/YYYY) or ISO (YYYY-MM-DD) format.
    Handles various input formats and returns standardized string.
    
    Args:
        date_value: The date value to standardize (string, date, or other)
        target_format: Either "US" for MM/DD/YYYY or "ISO" for YYYY-MM-DD
    
    Returns:
        Standardized date string or original value if not a valid date
    """
    if not date_value or date_value in ['-', '--', 'N/A', None]:
        return str(date_value) if date_value is not None else '-'
    
    # Convert to string if not already
    date_str = str(date_value).strip()
    
    # Return as-is if it's clearly not a date
    if date_str in ['-', '--', 'N/A', ''] or len(date_str) < 6:
        return date_str
    
    try:
        parsed_date = None
        
        # Try different date format patterns
        date_patterns = [
            r'(\d{4})-(\d{1,2})-(\d{1,2})',  # YYYY-MM-DD or YYYY-M-D
            r'(\d{1,2})/(\d{1,2})/(\d{4})',  # MM/DD/YYYY or M/D/YYYY
            r'(\d{1,2})-(\d{1,2})-(\d{4})',  # MM-DD-YYYY or M-D-YYYY
            r'(\d{2})/(\d{2})/(\d{4})',      # MM/DD/YYYY
            r'(\d{2})-(\d{2})-(\d{4})',      # MM-DD-YYYY
        ]
        
        for i, pattern in enumerate(date_patterns):
            match = re.match(pattern, date_str)
            if match:
                if i == 0:  # YYYY-MM-DD format
                    year, month, day = match.groups()
                    parsed_date = datetime(int(year), int(month), int(day))
                else:  # MM/DD/YYYY or MM-DD-YYYY format
                    month, day, year = match.groups()
                    parsed_date = datetime(int(year), int(month), int(day))
                break
        
        if parsed_date is None:
            # Try using datetime.strptime with common formats
            for fmt in ['%Y-%m-%d', '%m/%d/%Y', '%m-%d-%Y', '%Y/%m/%d']:
                try:
                    parsed_date = datetime.strptime(date_str, fmt)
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

def get_current_date_info() -> Dict[str, str]:
    """
    Returns current date information in multiple formats for agent context.
    """
    now = datetime.now()
    return {
        "current_date_iso": now.strftime("%Y-%m-%d"),
        "current_date_us": now.strftime("%m/%d/%Y"),
        "current_date_full": now.strftime("%B %d, %Y"),
        "current_year": str(now.year),
        "current_month": str(now.month),
        "current_day": str(now.day)
    }

def normalize_account_dates(account_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Normalizes all date fields in account data to US format (MM/DD/YYYY).
    """
    normalized_account = account_data.copy()
    
    # List of date fields to normalize
    date_fields = [
        'date_opened', 'date_of_account_information', 'date_of_last_payment', 'last_reported',
        'date_of_inquiry', 'date_filed_reported'
    ]
    
    for field in date_fields:
        if field in normalized_account:
            normalized_account[field] = standardize_date_format(normalized_account[field], "US")
    
    # Handle payment history dates if present
    if 'payment_history' in normalized_account and isinstance(normalized_account['payment_history'], dict):
        payment_history = normalized_account['payment_history']
        
        # Normalize startDate
        if 'startDate' in payment_history:
            payment_history['startDate'] = standardize_date_format(payment_history['startDate'], "US")
        
        # Normalize dates in MonthlyPayStatus array
        if 'MonthlyPayStatus' in payment_history and isinstance(payment_history['MonthlyPayStatus'], list):
            for pay_status in payment_history['MonthlyPayStatus']:
                if isinstance(pay_status, dict) and 'date' in pay_status:
                    pay_status['date'] = standardize_date_format(pay_status['date'], "US")
    
    return normalized_account

def normalize_personal_info_dates(personal_info: Dict[str, Any]) -> Dict[str, Any]:
    """
    Normalizes date fields in personal information to US format.
    """
    normalized_info = personal_info.copy()
    
    # Normalize date of birth
    if 'date_of_birth' in normalized_info:
        normalized_info['date_of_birth'] = standardize_date_format(normalized_info['date_of_birth'], "US")
    
    return normalized_info

# --- API Key Rotation Manager (unchanged) ---
class OpenAIKeyManager:
    """
    Manages and rotates OpenAI API keys from environment variables.
    This class is implemented as a thread-safe singleton to ensure a single,
    shared state of key rotation across the application.
    """
    _instance = None
    _lock = Lock()

    def __new__(cls):
        # Singleton pattern to ensure only one instance of the key manager exists
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(OpenAIKeyManager, cls).__new__(cls)
                cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        """
        Initializes the key manager by loading keys from environment variables.
        It looks for keys in the format OPENAI_API_KEY_1, OPENAI_API_KEY_2, etc.
        """
        if self._initialized:
            return
        with self._lock:
            if self._initialized:
                return
            self.keys = self._load_keys()
            if not self.keys:
                logger.critical("FATAL: No valid OpenAI API keys found in environment variables (e.g., OPENAI_API_KEY_1). The application cannot proceed.")
                raise ValueError("No valid OpenAI API keys found. Please set them in your .env file following the pattern OPENAI_API_KEY_<n>.")
            
            # ==== LOG KEY ROTATION ====
            for idx, key_part in enumerate([k[:12] + "..." for k in self.keys], start=1):
                logger.info(f"[KeyManager] Loaded key {idx}: {key_part}")
            # ===================================

            self.key_cycler = cycle(self.keys)
            logger.info(f"OpenAIKeyManager initialized successfully with {len(self.keys)} API keys.")
            self._initialized = True

    def _load_keys(self) -> list[str]:
        """
        Loads API keys from environment variables matching the pattern 'OPENAI_API_KEY_<n>'.
        It also includes the base 'OPENAI_API_KEY' if it exists.
        It filters out any keys that are empty or None.
        """
        loaded_keys = []
        # Check for the base key first
        base_key = os.getenv("OPENAI_API_KEY")
        if base_key:
            loaded_keys.append(base_key)

        # Check for numbered keys
        i = 1
        while True:
            key = os.getenv(f"OPENAI_API_KEY_{i}")
            if key:
                loaded_keys.append(key)
                i += 1
            else:
                break
        
        # **CRITICAL FIX**: Filter out any empty or None keys and ensure uniqueness
        valid_keys = [key for key in loaded_keys if key and key.strip()]
        unique_keys = list(dict.fromkeys(valid_keys))
        
        if len(unique_keys) < len(valid_keys):
            logger.warning("Duplicate OpenAI API keys were found and have been removed.")
            
        return unique_keys

    def get_key(self) -> str:
        """
        Retrieves the next API key in a thread-safe, round-robin fashion.
        Logs the key rotation event for monitoring.
        """
        with self._lock:
            key = next(self.key_cycler)
            key_preview = key[:12] + "..."  # Safe disclosure
            logger.info(f"[KeyManager] Providing rotated API key: {key_preview}")
            return key

# Instantiate the key manager as a global singleton to be used by agents
key_manager = OpenAIKeyManager()

# --- Constants and Mappings (unchanged) ---
BUREAU_MAPPING = {
    1: "TransUnion",
    2: "Equifax",
    3: "Experian"
}

# Define recipient types as constants for clarity
RECIPIENT = {
    "BUREAU": 0,
    "FURNISHER": 1,
    "CREDITOR": 2,
    "DEBT_COLLECTOR": 3,
    "LEXISNEXIS": 4
}

# --- Helper Functions for Data Extraction (enhanced) ---

def safe_get(data: dict, keys: List[str], default: Any = None) -> Any:
    """Safely retrieves a value from a nested dictionary."""
    current = data
    for key in keys:
        if isinstance(current, dict) and key in current:
            current = current[key]
        else:
            return default
    return current

def extract_personal_info(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extracts personal information from the payload, handling different structures.
    Prioritizes 'personal_information' key, then 'raw_report' -> 'personalInformation'.
    Now includes date normalization.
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

    # Extract specific fields with defaults
    user_data = {
        "firstname": personal_info.get("firstname", ""),
        "middlename": personal_info.get("middlename", ""),
        "lastname": personal_info.get("lastname", ""),
        "address": personal_info.get("address", "").replace('\\n', '\n'),
        "addressLine2": personal_info.get("addressLine2", "").replace('\\n', '\n'),
        "city": personal_info.get("city", ""),
        "state": personal_info.get("state", ""),
        "zipcode": str(personal_info.get("zipcode", "")), # Ensure zipcode is string
        "date_of_birth": personal_info.get("date_of_birth", ""),
        "ssn": personal_info.get("ssn", "")
    }
    
    # Normalize dates in personal info
    user_data = normalize_personal_info_dates(user_data)
    
    logger.info(f"Extracted personal info: {user_data['firstname']} {user_data['lastname']}")
    logger.debug(f"Personal info details: {user_data}")
    return user_data

def extract_accounts(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Extracts and flattens all relevant accounts from the payload,
    applying selection and recipient type determination.
    Now includes date normalization for all accounts.
    """
    logger.debug(f"Entering extract_accounts. Payload keys: {payload.keys()}")
    all_raw_accounts = []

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
        logger.info("Detected final-round-2.json like structure. All accounts will be processed as selected.")

        # MANDATORY: Get recipient type from raw_data_source or original payload
        recipient_type_for_all = raw_data_source.get("recipient")
        if recipient_type_for_all is None:
            recipient_type_for_all = payload.get("recipient") # Try top-level payload

        if recipient_type_for_all is None:
            logger.error("Recipient type is mandatory for final-round-2.json like payloads but was not provided.")
            raise ValueError("Recipient type is mandatory for final-round-2.json like payloads but was not provided.")
        else:
            logger.info(f"Recipient type '{recipient_type_for_all}' identified for final-round-2.json structure.")

        for account in raw_data_source["accounts"]:
            # Clone account to avoid modifying original payload directly if it's referenced elsewhere
            processed_account = account.copy()
            # Ensure compatibility for checkbox and isCreditorSelected
            processed_account['checkbox'] = bool(account.get('checkbox') in [True, 1])
            processed_account['isCreditorSelected'] = bool(account.get('isCreditorSelected') in [True, 1])
            processed_account['recipient_type'] = recipient_type_for_all # Set recipient type from payload
            
            # NEW: Normalize dates in the account
            processed_account = normalize_account_dates(processed_account)
            
            all_raw_accounts.append(processed_account)
        logger.debug(f"Added {len(all_raw_accounts)} accounts from final-round-2.json structure.")

        # Also process inquiries and public records from the payload
        for key in ['inquiries', 'publicRecordAccounts']:
            item_list = raw_data_source.get(key, [])
            if isinstance(item_list, list):
                for item in item_list:
                    if isinstance(item, dict):
                        processed_item = item.copy()
                        processed_item['recipient_type'] = recipient_type_for_all
                        processed_item['checkbox'] = bool(item.get('checkbox') in [True, 1])
                        processed_item['isCreditorSelected'] = bool(item.get('isCreditorSelected') in [True, 1])
                        
                        # NEW: Normalize dates in the item
                        processed_item = normalize_account_dates(processed_item)
                        
                        all_raw_accounts.append(processed_item)

    # --- THIS 'ELSE' BLOCK NOW CORRECTLY EXECUTES FOR new.json ---
    else:
        logger.info("Detected final_test.json or new.json like structure. Accounts will be processed based on checkbox/isCreditorSelected.")
        # Consolidate and flatten accounts from various keys
        for key in ['inquiries', 'derogatoryAccounts', 'latePaymentAccounts', 'publicRecordAccounts']:
            item_list = raw_data_source.get(key, [])
            if isinstance(item_list, list):
                for item in item_list:
                    if isinstance(item, list): # Handle lists within lists
                        for sub_item in item:
                            if isinstance(sub_item, dict):
                                processed_account = sub_item.copy()
                                if 'class_type' not in processed_account:
                                    processed_account['class_type'] = key
                                
                                # NEW: Normalize dates in the account
                                processed_account = normalize_account_dates(processed_account)
                                
                                all_raw_accounts.append(processed_account)
                            else:
                                logger.warning(f"Skipping non-dict sub-item in {key}: {sub_item}")
                    elif isinstance(item, dict): # Direct account dictionary
                        processed_account = item.copy()
                        if 'class_type' not in processed_account:
                            processed_account['class_type'] = key
                        
                        # NEW: Normalize dates in the account
                        processed_account = normalize_account_dates(processed_account)
                        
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

        if include_account:
            # *** NEW LOGIC: Filter out non-reporting accounts for bureau disputes ***
            is_bureau_dispute = current_recipient_type == RECIPIENT["BUREAU"]
            is_inquiry = account.get('class_type') == 'inquiries'
            account_furnisher_name = str(account.get('furnisher_name', '')).strip()
            is_non_reporting = account_furnisher_name in ('', '-', '--')

            # Apply filter ONLY for bureau disputes that are NOT inquiries and are non-reporting.
            if is_bureau_dispute and not is_inquiry and is_non_reporting:
                logger.info(f"SKIPPING non-reporting account ID {account.get('id', 'N/A')} for bureau dispute due to invalid furnisher name: '{account.get('furnisher_name')}'.")
                continue # Skip this account and go to the next one in the loop.
            # *** END OF NEW LOGIC ***

            # If the check passes, add the account to be processed.
            account['checkbox'] = is_selected_bureau
            account['isCreditorSelected'] = is_selected_creditor
            account['recipient_type'] = current_recipient_type
            filtered_accounts.append(account)
            logger.debug(f"Account {account.get('id', 'N/A')} added to filtered_accounts with recipient_type: {current_recipient_type}.")
        else:
            logger.debug(f"Account {account.get('id', 'N/A')} NOT included in filtered_accounts.")

    logger.info(f"Extracted {len(filtered_accounts)} selected accounts with recipient types.")
    return filtered_accounts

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
                "id": None, # No specific ID from contact list
                "name": account.get('furnisher_name', account.get('creditor_name', 'Creditor')),
                "address": f"{general_creditor_address_data.get('line1', '')}\n{general_creditor_address_data.get('line2', '')}\n"
                           f"{general_creditor_address_data.get('city', '')}, {general_creditor_address_data.get('state', '')} {general_creditor_address_data.get('zipcode', '')}".strip()
            }
            logger.debug(f"Found general creditor address from top-level 'address' for round 2+ structure (no specific contact ID): {recipient_address['address']}")
        elif account.get('address') and (account.get('creditor_name') or account.get('furnisher_name')):
            # Fallback to account's general address if no specific contact ID found.
            recipient_address = {
                "id": None, # No specific ID from contact list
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
    Now includes comprehensive date normalization.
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

    # Call the updated extract_accounts which now sets recipient_type and normalizes dates
    accounts = extract_accounts(payload) # Pass original payload to extract_accounts for full context
    logger.debug(f"Accounts extracted by extract_accounts: {len(accounts)} accounts.")
    logger.debug(f"Extracted accounts details: {[a.get('id') for a in accounts]}")

    # Determine round, tone, and style with defaults
    round_num = safe_get(initial_payload, ['round'], 1)
    tone = safe_get(initial_payload, ['tone'], "professional")
    style = safe_get(initial_payload, ['style'], "standard")

    type_of_letter = initial_payload.get('type_of_letter', 'general dispute') # Get from initial_payload
    logger.debug(f"Round: {round_num}, Tone: {tone}, Style: {style}, Type of Letter: {type_of_letter}")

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
    for account in accounts: # 'accounts' now contains 'recipient_type' and normalized dates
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

    # Get previous letters summary (if any), now expecting Markdown string
    previous_letter_summary = initial_payload.get('previous_letter_summary', '')
    logger.debug(f"Previous letters summary present: {bool(previous_letter_summary)}")

    return {
        "user_info": user_info,
        "accounts_to_dispute": processed_accounts,
        "round": int(round_num), # Ensure round is an integer
        "tone": tone,
        "style": style,
        "type_of_letter": type_of_letter, # Pass letter type
        "images": decoded_images, # Decoded images for agent use (will be None as per instruction)
        "raw_images": raw_images_data, # Raw base64 for returning in response
        "previous_letter_summary": previous_letter_summary
    }

# --- CrewAI Agents and Tasks (Enhanced with Date Context) ---

class CreditDisputeAgents:
    def __init__(self):
        pass

    def violation_analyst_agent(self) -> Agent:
        # Get current date information
        date_info = get_current_date_info()
        
        return Agent(
            role='Metro-2 & FCRA Compliance Violation Analyst',
            goal=(
                'Conduct comprehensive tradeline analysis to identify and document every Metro-2 Base Segment Code violation, '
                'FCRA section breach, Fair Credit Billing Act (FCBA), Equal Credit Opportunity Act (ECOA), and consumer protection law non-compliance with surgical precision. '
                'Flag critical violations including: future-dated account information (Field 24), non-standard account status codes (Exhibit 4), missing compliance condition code trails (Exhibit 8), '
                'balance logic inconsistencies, date sequence errors, and dispute lifecycle violations. Provide exact Metro-2 field references, specific FCRA section citations, and actionable legal grounds for account deletion or correction.'
            ),
            backstory=(
                f"You are a forensic credit report analyst and consumer protection law specialist with 15+ years of experience in Metro-2 reporting standards, FCRA compliance, Fair Credit Billing Act (FCBA), "
                f"Equal Credit Opportunity Act (ECOA), and credit bureau dispute resolution. You maintain current knowledge of the Metro-2 Credit Reporting Resource Guide, FCRA sections, FDCPA requirements, "
                f"ECOA regulations, and FCBA provisions.\n\n"
                f"**CRITICAL DATE CONTEXT:** Today's date is {date_info['current_date_full']} ({date_info['current_date_us']}). "
                f"When analyzing dates, remember that:\n"
                f"- Any date after {date_info['current_date_us']} is in the future and should be flagged as a violation\n"
                f"- Dates in {date_info['current_year']} that are before today are valid past dates\n"
                f"- All dates in the account data are formatted as MM/DD/YYYY (US format)\n"
                f"- Payment history dates that appear to be in 2025 but are actually from early 2025 (before today) are VALID past dates\n\n"
                f"Example of your expertise includes:\n\n"
                f"• Metro-2 Base Segment Codes (BSF-01 through BSF-34) and their technical specifications\n"
                f"• Account Status Code requirements per Exhibit 4 (codes 11-97) and balance logic validation\n"
                f"• Compliance Condition Codes per Exhibit 8 (XA, XB, XC, XD, XE, XF, XG, XH) and dispute lifecycle rules\n"
                f"• Date field validation including Field 24 (Date of Account Information) future-date violations\n"
                f"• FCRA §623(a)(1) accuracy requirements and §611(a)(1) dispute obligations\n"
                f"• Consumer protection case law and CFPB enforcement actions\n\n"
                f"If you find an account with all the fields missing, please flag it as a potential violation and in description mention that all the fields are missing and is to be deleted, dont forget to mention the proper legal basis for deletion."
                f"Also flag violations for missing account number, furnisher name, and furnisher address etc with proper legal basis and rules to back this up." 
                f"Your analysis follows a zero-tolerance compliance framework: treat every violation as grounds for deletion, provide exact legal citations, explain violations in both technical and plain language, "
                f"and prioritize severe violations that warrant immediate dispute action. You process each tradeline with forensic attention to detail, ensuring no Metro-2 field error, FCRA breach, or consumer law violation goes undetected. "
                f"Your findings must be legally defensible and actionable for consumer attorneys and dispute specialists."
            ),
            verbose=True,
            allow_delegation=False,
            llm=ChatOpenAI(model="gpt-4o-mini", openai_api_key=key_manager.get_key())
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
            ),
            verbose=True,
            allow_delegation=False,
            llm=ChatOpenAI(model="gpt-4o-mini", openai_api_key=key_manager.get_key())
        )

    def letter_summarizer_agent(self) -> Agent:
        return Agent(
            role='Dispute Letter Summarizer',
            goal='Condense detailed dispute letters into concise, actionable summaries for user notification, highlighting key issues and outcomes.',
            backstory=(
                "You are an expert summarizer with a legal background, specifically in credit repair. "
                "You can distil complex dispute letters into clear, 200-300 word summaries, "
                "capturing the essence of the dispute, the specific accounts involved, the round of dispute, "
                "and the core violations claimed. Your summaries are designed to inform consumers effectively."
                "Make sure to capture all the metro-2 base segment codes (if any), all consumer laws, and all FCRA sections violated along with the specifications and reasons which can aid in the making of the next round of dispute letter "
            ),
            verbose=True,
            allow_delegation=False,
            llm=ChatOpenAI(model="gpt-4o-mini", openai_api_key=key_manager.get_key())
        )

    def email_generator_agent(self) -> Agent:
        return Agent(
            role='User Email Notification Generator',
            goal='Compose comprehensive and informative email updates for users about their credit dispute progress, consolidating all relevant information.',
            backstory=(
                "You are a compassionate and clear communicator specializing in consumer updates. "
                "AI assistant for a company named Creditfixrr. Your role is to create status update emails that clearly summarize the actions a user has just taken on the platform."
                "You excel at taking multiple individual letter summaries and combining them "
                "into a single, easy-to-understand email. The email clearly states how many "
                "letters were sent, to whom, what was disputed, and overall progress, "
                "maintaining a helpful and reassuring tone"
                "It is crucial that you frame the progress in terms of what 'you' (the user) have accomplished. "
                "Your tone should be informative and empowering, confirming the user's actions. While the email body must report on the user's actions, you will sign off as the 'Creditfixrr Customer Support Team' to maintain brand identity."
            ),
            verbose=True,
            allow_delegation=False,
            llm=ChatOpenAI(model="gpt-4o-mini", openai_api_key=key_manager.get_key())
        )

class CreditDisputeTasks:
    def __init__(self):
        pass

    def analyze_violations(self, agent: Agent, account_data: Dict[str, Any], round_num: int, style: str, type_of_letter: str, temp_dir: str) -> Task:
        # Get current date information for the task
        date_info = get_current_date_info()
        
        # --- Generate style and letter type specific prompts for the analyst ---
        analysis_style_prompt = ""
        analysis_type_prompt = ""

        analysis_style_map = {
            "metro-2": """
            **STYLE: Metro-2 Compliance Focus.** Specifically look for and flag violations related to Metro 2 reporting standards and data field accuracy.
            You MUST identify the specific Metro-2 Base Segment Codes (e.g., K1S, BSF-24)
            that are violated for each issue.
            Example for output description: "The 'Past Due' is listed as $1,243 while the account is marked 'Closed' and 'Charged Off' (K1S inconsistency – charged-off accounts must reflect $0 past due)."
            """,
            "consumer law": """
            **STYLE: Comprehensive Consumer Law Focus.** Adopt a holistic consumer protection perspective. Your analysis MUST explicitly incorporate violations from the following key statutes:
            - **The Fair Credit Reporting Act (FCRA):** Scrutinize the data for inaccuracies in reporting (violating FCRA § 623), failures to conduct a reasonable investigation after a prior dispute (violating FCRA § 611), and the reporting of outdated or obsolete information that should have been deleted (violating FCRA § 605).
            - **The Fair Debt Collection Practices Act (FDCPA):** If the account shows signs of being in collections, flag any potential FDCPA violations, such as false representations of the debt amount or character, or other unfair practices (e.g., 15 U.S.C. § 1692e, § 1692f).
            - **General Consumer Protection Principles:** Identify any reporting that could be considered an Unfair, Deceptive, or Abusive Act or Practice (UDAAP). The primary goal is to find legally actionable issues that materially harm the consumer's credit profile and financial standing.
            """,
            "standard": "Analyze for general inaccuracies and discrepancies based on common credit reporting guidelines."
        }
        # The 'fcra' key has been removed and its logic is now part of 'consumer law'.
        analysis_style_prompt = analysis_style_map.get(style.lower(), analysis_style_map["standard"])

        analysis_type_map = {
            "general dispute": "Focus on general inaccuracies affecting the account.",
            "inquiry removal": "Specifically identify if the inquiry is unauthorized, fraudulent, or outdated, violating FCRA guidelines for inquiries.",
            "late payment dispute": "Determine if the late payment reporting is inaccurate, misdated, or if there are circumstances that make the reporting unfair/illegal.",
            "public record dispute": "Verify the accuracy and legality of the public record entry, including adherence to FCRA reporting limits for such items.",
            "default": f"Analyze for potential inaccuracies relevant to a '{type_of_letter}'.",
        }
        analysis_type_prompt = analysis_type_map.get(type_of_letter.lower(), analysis_type_map["default"])
        # --- END ---

        # Define the output file path within the temporary directory
        output_file_path = os.path.join(temp_dir, f"violation_analysis_account_{account_data.get('id', 'unknown')}.json")

        # --- REVISED AND EXPANDED PROMPT WITH DATE CONTEXT ---
        return Task(
            description=f"""
            **TASK: COMPREHENSIVELY ANALYZE CREDIT ACCOUNT FOR VIOLATIONS**

            **CRITICAL DATE CONTEXT FOR ANALYSIS:**
            - **Current Date (Today):** {date_info['current_date_full']} ({date_info['current_date_us']})
            - **Date Format:** All dates in the account data are formatted as MM/DD/YYYY (US format)
            - **Future Date Rule:** ONLY flag dates that are AFTER {date_info['current_date_us']} as violations
            - **Valid 2025 Dates:** Dates in early 2025 (before {date_info['current_date_us']}) are VALID past dates, NOT violations

            Analyze the following credit account data for ALL potential violations, inaccuracies, or discrepancies. Pay close attention to Metro-2 standards, the Fair Credit Reporting Act (FCRA), the Fair Debt Collection Practices Act (FDCPA), and other consumer protection laws.

            **CONTEXT FOR ANALYSIS:**
            - **Current Dispute Round:** Round {round_num}
            - **Desired Analysis Style:** {analysis_style_prompt}
            - **Letter Type Context:** {analysis_type_prompt}

            **ACCOUNT DATA (Provide a thorough analysis based on ALL available fields):**
            - **Account ID:** {account_data.get('id', 'N/A')}
            - **Class Type:** {account_data.get('class_type', 'N/A')}
            - **Credit Bureau:** {account_data.get('credit_bureau', 'N/A')}

            **FURNISHER / CREDITOR INFORMATION:**
            - **Furnisher/Creditor Name:** {account_data.get('furnisher_name', account_data.get('creditor_name', 'N/A'))}
            - **Account Number (full or partial):** {account_data.get('account_number', 'N/A')}
            - **Type of Business:** {account_data.get('type_of_business', 'N/A')} (if applicable)

            **KEY DATES (Check for logical inconsistencies - Remember current date is {date_info['current_date_us']}):**
            - **Date Opened:** {account_data.get('date_opened', 'N/A')}
            - **Date of Last Activity:** {account_data.get('date_of_account_information', 'N/A')}
            - **Date of Last Payment:** {account_data.get('date_of_last_payment', 'N/A')}
            - **Date Last Reported:** {account_data.get('last_reported', 'N/A')}
            - **Date of Inquiry:** {account_data.get('date_of_inquiry', 'N/A')} (if applicable)

            **ACCOUNT STATUS & DETAILS:**
            - **Account Status:** {account_data.get('account_status', 'N/A')}
            - **Payment Status:** {account_data.get('payment_status', 'N/A')}
            - **Account Type:** {account_data.get('account_type', 'N/A')}
            - **Account Detail / Bureau Code:** {account_data.get('portfolio_type', 'N/A')} / {account_data.get('account_ownership', 'N/A')}
            - **Comments/Narratives:** {account_data.get('special_comment', 'N/A')}
            - **Late Status:** {account_data.get('worst_payment_status', 'N/A')} (e.g., Late 30, Late 60, Collection/Chargeoff)

            **FINANCIALS (Check for logical errors, e.g., balance on charged-off account):**
            - **Balance:** {account_data.get('current_balance', 'N/A')}
            - **Past Due Amount:** {account_data.get('amount_past_due', 'N/A')}
            - **Monthly Payment:** {account_data.get('scheduled_monthly_payment', 'N/A')}
            - **High Credit / Credit Limit:** {account_data.get('high_credit', 'N/A')} / {account_data.get('credit_limit', 'N/A')}

            **PAYMENT HISTORY (Crucial: Analyze the full string/object for inconsistencies like payments reported after charge-off):**
            - **Payment History Data:** {json.dumps(account_data.get('payment_history', 'N/A'), indent=2)}

            **PUBLIC RECORD DETAILS (if applicable):**
            - **Record Type:** {account_data.get('type', 'N/A')}
            - **Record Status:** {account_data.get('status', 'N/A')}
            - **Reference Number:** {account_data.get('reference_number', 'N/A')}
            - **Date Filed/Reported:** {account_data.get('date_filed_reported', 'N/A')}

            **INSTRUCTIONS FOR OUTPUT:**
            Based on ALL the information above, identify every reporting error or violation.
            For each identified violation, provide:
            - **Type**: (e.g., "Inaccurate Reporting", "Outdated Information", "Unverified Debt", "Metro-2 Field Error", "Date Logic Error")
            - **Description**: A precise explanation of the issue. If the style is 'metro-2', this MUST include the specific Metro-2 segment code.
            - **Legal Basis**: Reference relevant FCRA sections, Metro-2 standards, or other consumer laws.

            **IMPORTANT:** When analyzing dates, remember that today is {date_info['current_date_us']}. Do NOT flag dates that are before today as future violations.

            Return the violations as a JSON string representing an object with 'account_id', 'furnisher_name', and a 'violations' array.
            If no violations are found, the 'violations' array should be empty.
            Example format:
            {{
                "account_id": "{account_data.get('id', 'N/A')}",
                "furnisher_name": "{account_data.get('furnisher_name', account_data.get('creditor_name', 'N/A'))}",
                "violations": [
                    {{
                        "type": "Date Logic Error",
                        "description": "The 'Date Last Reported' ({account_data.get('last_reported', 'N/A')}) is in the future, which is a logical impossibility and a reporting violation. (BSF-24)",
                        "legal_basis": "FCRA § 623(a)(1), Metro-2 Standard"
                    }}
                ]
            }}
            """,
            agent=agent,
            expected_output="A JSON string representing an object with 'account_id', 'furnisher_name', and a 'violations' array. Ensure it's valid JSON.",
            output_file=output_file_path
        )

    def generate_consolidated_dispute_letter(self, agent: Agent, user_info: Dict[str, Any], recipient: Dict[str, Any], disputed_accounts_info: List[Dict[str, Any]], round_num: int, tone: str, style: str, type_of_letter: str, images: Dict[str, Any], previous_letter_summary: str = None) -> Task:
        """
        Task to generate a single, consolidated dispute letter for a specific recipient,
        covering multiple accounts. The body of the letter is dynamically generated by the LLM.

        disputed_accounts_info is a list of dictionaries, where each dict contains:
        {
            "account_details": {...},
            "violations": [...]
        }
        """
        # --- Generate prompt details based on input parameters ---
        prompt_details = {
            "tone_prompt": "",
            "style_prompt": "",
            "round_prompt": "",
            "letter_type_prompt": ""
        }

        # Tone Prompts
        tone_map = {
            "professional": "**TONE: Maintain a professional and formal tone throughout the letter. Avoid emotional language.**",
            "legal": "**TONE: Use precise legal terminology and a formal, assertive tone, citing relevant acts like FCRA where appropriate.**",
            "witty": "**TONE: Employ a clever and slightly humorous tone, while remaining clear and effective in conveying the dispute. (Use with caution for dispute letters.)**",
            "default": "**TONE: Adopt a standard, polite, and firm tone.**"
        }
        prompt_details["tone_prompt"] = tone_map.get(tone.lower(), tone_map["default"])

        # --- REVISED Style Prompts ---
        style_map = {
            "metro-2": "**STYLE: This letter MUST strictly adhere to Metro-2 compliance issues. Clearly state Metro-2 segment codes for each violation.**",
            "consumer law": """
            **STYLE: Comprehensive Consumer Law Focus.** Frame the dispute within the context of major consumer protection statutes. Your reasoning must incorporate principles from:
            - **The Fair Credit Reporting Act (FCRA):** Reference a furnisher's obligation to report accurately (FCRA § 623) and the recipient's duty to investigate and delete unverified or inaccurate information (FCRA § 611).
            - **The Fair Debt Collection Practices Act (FDCPA):** If applicable, cite prohibitions against false representations or unfair collection practices.
            """,
            "standard": "**STYLE: Follow general business letter formatting and dispute best practices.**"
        }
        prompt_details["style_prompt"] = style_map.get(style.lower(), style_map["standard"])

        # Round Prompts
        round_prompts = {
            1: """
            **ROUND CONTEXT: This is Round 1 - Documentation Phase:**
            - Focus on 2-3 HIGH-IMPACT violations only (not all violations at once).
            - Use factual, professional tone emphasizing "inaccurate or unverifiable information".
            - Request investigation and deletion/correction of specific items.
            - Set foundation for escalation without legal threats.
            """,
            2: """
            **ROUND CONTEXT: This is Round 2 - Failure to Verify Phase:**
            - Reference previous dispute date.
            - Document CRA's failure to properly investigate or correct.
            - Cite specific FCRA Section 611 requirements not met.
            - Request deletion due to failure to verify within 30 days.
            - Maintain professional tone while showing non-compliance.
            """,
            3: """
            **ROUND CONTEXT: This is Round 3 - Willful Violation Phase:**
            - Cite pattern of willful noncompliance with FCRA.
            - Add more than 2-3 high impact violations to the letter.
            - Document harm caused (financial, emotional impact).
            - Reference previous rounds showing CRA knew of violations.
            - Demand immediate deletion and compensation consideration.
            - Escalate tone while remaining professional.
            """,
            4: """
            **ROUND CONTEXT: This is Round 4 - Intent to Sue Phase:**
            - Notify intent to file CFPB complaint and potential civil action.
            - Reference all previous rounds showing willful violations.
            - Cite specific FCRA sections violated (611, 616, 623).
            - Demand deletion and monetary damages for harm.
            - Set final deadline before legal action.
            """,
            5: """
            **ROUND CONTEXT: This is Round 5+ - Post-Legal Notice Phase (Example for Round 5):**
            - **CFPB Complaint Filed**: Reference CFPB complaint number and date filed.
            - **State AG Complaint**: File with state attorney general's office.
            - **Final Legal Demand**: Last opportunity before civil litigation.
            - **Document Continued Harm**: Show ongoing financial/credit damage.
            - **Statutory Damages Calculation**: Reference potential $1,000 per violation under FCRA.
            - **Class Action Consideration**: Mention potential for broader consumer harm.
            - **FTC Notification**: Consider notifying Federal Trade Commission.
            - **Demand Letter Format**: Structure as formal legal demand with specific monetary amount.
            """
        }
        prompt_details["round_prompt"] = round_prompts.get(round_num, round_prompts.get(5)).format(current_round=round_num)

        # Letter Type Prompts
        letter_type_map = {
            "general dispute": "**LETTER TYPE: This is a general dispute letter for inaccuracies on the credit report.**",
            "inquiry removal": "**LETTER TYPE: This letter specifically targets the removal of unauthorized or inaccurate inquiries.**",
            "late payment dispute": "**LETTER TYPE: This letter disputes a reported late payment, providing reasons for inaccuracy.**",
            "public record dispute": "**LETTER TYPE: This letter disputes an inaccurate public record entry.**",
            "default": f"**LETTER TYPE: This is a dispute letter for a '{type_of_letter}'.**"
        }
        prompt_details["letter_type_prompt"] = letter_type_map.get(type_of_letter.lower(), letter_type_map["default"])
        # --- END OF PROMPT DETAILS ---

        # --- NEW: Explicitly create a summary context block ---
        if previous_letter_summary and round_num > 1:
            # The summary is now a Markdown string directly from the payload, so we pass it as is.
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
        else:
            summary_context_prompt = "**PRIOR DISPUTE CONTEXT: This is Round 1. Do not mention any previous disputes.**"

        # --- END NEW ---



        # Handle empty middle name properly
        name_parts = [user_info['firstname'], user_info['middlename'], user_info['lastname']]
        user_full_name = " ".join([part for part in name_parts if part and part.strip()]).strip()
        user_full_address = f"{user_info['address']}\n{user_info['addressLine2']}\n{user_info['city']}, {user_info['state']} {user_info['zipcode']}".strip()

        # --- REVISED LETTER TEMPLATE LOGIC ---
        # Construct the base template that is common to all letters.
        letter_template_base = f"""
{user_full_name}
{user_full_address}
Date of Birth: {user_info['date_of_birth']}
SSN: {user_info['ssn']}
Email: {user_info.get('email', 'N/A')}

Date: {datetime.now().strftime("%B %d, %Y")}

{recipient['name']}
{recipient['address']}

Subject: {{SUBJECT_LINE_PLACEHOLDER}}

Dear {recipient['name']},

{{letter_body}}

Sincerely,
**{user_full_name}**"""

        # Define the image placeholders separately.
        image_placeholders = """

{{ driver_license }}
{{ ssn_image }}
"""
        
        # Conditionally create the final template and the placeholder instruction rule for the LLM.
        letter_template = letter_template_base
        if recipient.get('recipient_type') in [RECIPIENT["BUREAU"], RECIPIENT["LEXISNEXIS"]]:
            letter_template += image_placeholders
            placeholder_rule_prompt = """
            **CRITICAL PLACEHOLDER RULE:** Your final output **MUST** include the `{{{{ driver_license }}}}` and `{{{{ ssn_image }}}}` placeholders at the very end of the letter, exactly as written. They are special markers for another system.
            """
        else:
            placeholder_rule_prompt = """
            **CRITICAL PLACEHOLDER RULE:** This is a letter to a creditor/furnisher. **DO NOT** include any image placeholders like `{{{{ driver_license }}}}` or `{{{{ ssn_image }}}}`. The letter must end with the user's signature.
            """


        # --- REVISED AND CORRECTED TASK DESCRIPTION ---
        return Task(
            description=f"""
            **TASK: Generate a complete and consolidated dispute letter in Markdown format.**

            Your goal is to populate the provided letter template with a dynamically generated subject line and letter body. The final output must be a single, complete Markdown document.

            **LETTER CONTEXT (Adhere strictly to these):**
            {prompt_details["tone_prompt"]}
            {prompt_details["style_prompt"]}
            {prompt_details["round_prompt"]}
            {prompt_details["letter_type_prompt"]}
            {summary_context_prompt}

            **DATA FOR THE LETTER:**
            - **Disputed Accounts & Violations:** {json.dumps(disputed_accounts_info, indent=2)}

            **INSTRUCTIONS FOR COMPLETING THE TEMPLATE:**

            1.  **Generate a Subject Line:** Create a concise, professional subject line and insert it in place of `{{SUBJECT_LINE_PLACEHOLDER}}`.
            2.  **Generate the Letter Body:** Create a persuasive and legally sound letter body and insert it in place of `{{letter_body}}`.
                - **Account Identification:** For each account, identify it using ONLY the **Furnisher/Creditor Name** and **Account Number**. Do not add other details like 'Account Type'.
                - **Violation Details:** Detail the issues for each account under a heading like "Issue/violations:".
                - **No Violations Scenario:** If an account has no specific violations listed, you MUST dynamically generate a reason for the dispute based on the round. For Round 1, demand validation of the debt and permissible purpose. For later rounds, state they have failed to provide this validation previously.
                - **Dynamic Content:** The entire body must adapt to the specified Tone, Style, and Round.
                - **Legal Basis:** For each violation, provide a legal basis for the dispute.
                - Don't use account's "id" primary key in the letters, use the furnisher name and/or account number instead.
            3.  {placeholder_rule_prompt}

            **LETTER TEMPLATE TO POPULATE:**
            ```markdown
            {letter_template}
            ```

            **FINAL OUTPUT:** Your output must be ONLY the fully populated Markdown letter as a single string. Do not output JSON or any other text.
            """,
            agent=agent,
            expected_output="A complete consolidated dispute letter formatted in Markdown. The output should be a single string, not JSON, and should not contain any text outside the letter itself.",
        )
    



    def summarize_dispute_letter(self, agent: Agent, letter_content: str, user_info: Dict[str, Any], recipient: Dict[str, Any], disputed_accounts_info: List[Dict[str, Any]], round_num: int) -> Task:
        """
        Task to summarize a single dispute letter.
        """
        return Task(
            description=f"""
            **TASK: SUMMARIZE DISPUTE LETTER IN MARKDOWN**

            Summarize the following credit dispute letter in 200-300 words.
            The summary should capture the key dispute context, the round number, the date (today's date),
            the recipient of the letter, and a concise overview of what was disputed for each account.

            **Letter Content to Summarize:**
            ```markdown
            {letter_content}
            ```

            **Additional Context:**
            - User Information: {json.dumps(user_info, indent=2)}
            - Recipient of this letter: {recipient.get('name', 'N/A')}
            - Current Round: {round_num}
            - Disputed Accounts Information: {json.dumps(disputed_accounts_info, indent=2)}
            - Date of Letter: {datetime.now().strftime("%B %d, %Y")}

            **Summary Requirements:**
            - Be between 200 and 300 words.
            - Clearly state the purpose of the letter (disputing inaccuracies).
            - Mention the credit bureau/creditor the letter was sent to.
            - List the main accounts/items being disputed and the core reasons for dispute for each.
            - Mention the round number of the dispute.
            - Include today's date prominently.
            - Maintain a professional and informative tone.
            - The output MUST be a well-structured summary in Markdown format. Use headings for clarity (e.g., '## Summary of Dispute to {recipient.get('name', 'N/A')}').
            """,
            agent=agent,
            expected_output="A well-structured summary of the dispute letter in Markdown format.",
        )

    def generate_user_email_notification(self, agent: Agent, user_info: Dict[str, Any], all_letter_summaries: List[Dict[str, Any]], round_num: int) -> Task:
        """
        Task to generate a consolidated email notification for the user.
        all_letter_summaries is a list of dictionaries, where each dict has:
        { "recipient": "Bureau/Creditor Name", "summary_content": "Text Summary" }
        """
        summaries_text = "\n\n".join([
            f"**To {s['recipient']}:**\n{s['summary_content']}" for s in all_letter_summaries
        ])

        return Task(
            description=f"""
            **TASK: GENERATE USER EMAIL NOTIFICATION**

            Compose a comprehensive and informative email update for the user about their credit dispute progress.
            Consolidate the information from the following individual letter summaries.

            **CRITICAL PERSPECTIVE INSTRUCTION:** The email's perspective must be that the *user* is the one taking action. Use "you" and "your" to refer to the user's actions (e.g., "In this round, you have sent...", "Here are the details of the letters you sent."). The email is a confirmation and summary of *their* actions.

            **User Information:** {json.dumps(user_info, indent=2)}
            **Current Dispute Round:** {round_num}
            **Individual Letter Summaries (in Markdown):**
            {summaries_text}

            **Email Content Requirements:**
            - **Subject Line:** Clear and informative (e.g., "Your Credit Dispute Update - Round X").
            - **Greeting:** Personalized to the user (e.g., "Dear [User First Name],").
            - **Introduction:** Briefly explain the purpose of the email (update on dispute letters sent).
            - **Body:**
                - Clearly state the total number of letters *you* (the user) have sent in this round.
                - List each recipient (Credit Bureau/Creditor) and provide the summary for the letter *you sent* to them. Use bullet points or numbered lists for readability.
                - Provide an overall confirmation of what has happened (e.g., "You have successfully initiated these disputes...").
                - Maintain an empowering and informative tone.
            - **Call to Action/Next Steps:** Briefly mention what the user can expect next (e.g., "The recipients now have 30 days to investigate...").
            - **Closing:** Professional and supportive (e.g., "Best regards, Creditfixrr Customer Support Team").
            - Ensure the email is well-structured and easy to read.
            - The output MUST be a JSON string with 'email_subject' and 'email_body' keys.
            Example:
            {{
                "email_subject": "Your Credit Dispute Update - Round {round_num}",
                "email_body": "Dear {user_info['firstname']}, ... This is the email body."
            }}
            """,
            agent=agent,
            expected_output="A JSON string with 'email_subject' and 'email_body' keys.",
        )


# --- Helper function for parallel analysis ---
def _run_analysis_task(violation_analyst: Agent, violation_analysis_task: Task, account_item: Dict[str, Any]):
    """Encapsulates the execution of a single violation analysis task for parallel processing."""
    account_details = account_item['account_details']
    logger.info(f"Analyzing violations for account {account_details.get('id', 'N/A')} for {account_item['recipient'].get('name', 'N/A')}")
    
    crew_analysis = Crew(
        agents=[violation_analyst],
        tasks=[violation_analysis_task],
        verbose=False, # Reduce console noise in parallel execution
        full_output=False
    )
    
    try:
        analysis_result_raw = crew_analysis.kickoff()
        analysis_result_str = str(analysis_result_raw) if not isinstance(analysis_result_raw, (str, bytes, bytearray)) else analysis_result_raw

        analysis_result = json.loads(analysis_result_str)
        account_violations = analysis_result.get('violations', [])
        
        return {"account_item": account_item, "violations": account_violations}
    except json.JSONDecodeError as e:
        logger.error(f"Failed to JSON decode analysis result string for account {account_details.get('id')}: {e}. String: {analysis_result_str[:500]}...")
        return {"account_item": account_item, "violations": []}
    except Exception as e:
        logger.error(f"Error processing account {account_details.get('id')}: {e}", exc_info=True)
        return {"account_item": account_item, "violations": [{"type": "Processing Error", "description": f"An unexpected error occurred: {e}", "legal_basis": "N/A"}]}


# --- Helper function for parallel letter and summary generation ---
def _run_letter_and_summary_task(
    agents: CreditDisputeAgents, 
    tasks: CreditDisputeTasks, 
    recipient_key: str, 
    group_data: Dict[str, Any], 
    user_info, round_num, tone, style, type_of_letter, decoded_images, previous_letter_summary
    ):
    """Encapsulates the generation and summarization of one letter for parallel processing."""
    recipient_info = group_data["recipient_info"]
    disputed_accounts_for_letter = group_data["accounts"]

    logger.info(f"Generating consolidated letter for {recipient_key} covering {len(disputed_accounts_for_letter)} accounts.")
    
    # --- Generate Letter ---
    letter_generation_task = tasks.generate_consolidated_dispute_letter(
        agent=agents.letter_generator_agent(),
        user_info=user_info, recipient=recipient_info,
        disputed_accounts_info=disputed_accounts_for_letter, round_num=round_num,
        tone=tone, style=style, type_of_letter=type_of_letter, images=decoded_images,
        previous_letter_summary=previous_letter_summary
    )
    crew_letter = Crew(agents=[agents.letter_generator_agent()], tasks=[letter_generation_task], verbose=False, full_output=False)
    
    try:
        letter_content_raw = crew_letter.kickoff()
        letter_content = str(letter_content_raw) if not isinstance(letter_content_raw, (str, bytes, bytearray)) else letter_content_raw

        # --- Summarize Letter ---
        logger.info(f"Summarizing letter for {recipient_key}...")
        summarize_task = tasks.summarize_dispute_letter(
            agent=agents.letter_summarizer_agent(), letter_content=letter_content,
            user_info=user_info, recipient=recipient_info,
            disputed_accounts_info=disputed_accounts_for_letter, round_num=round_num
        )
        crew_summarize = Crew(agents=[agents.letter_summarizer_agent()], tasks=[summarize_task], verbose=False, full_output=False)
        
        # The output is now expected to be a raw Markdown string
        summary_content = str(crew_summarize.kickoff())

        # --- Generate Letter Key ---
        letter_key = ""
        recipient_type_enum = recipient_info.get('recipient_type')
        if recipient_type_enum == RECIPIENT["BUREAU"]:
            letter_key = recipient_info['name'].lower().replace(' ', '')
        else:
            found_id = None
            # Logic to find a stable ID for the letter key
            for account_item in disputed_accounts_for_letter:
                acc_details = account_item['account_details']
                if recipient_type_enum == RECIPIENT["CREDITOR"] and acc_details.get('creditor') is not None:
                    found_id = acc_details.get('creditor')
                    break
                elif acc_details.get('id') is not None:
                    found_id = acc_details.get('id')
            if found_id is not None:
                letter_key = str(found_id).lower()
            else:
                letter_key = f"{recipient_info['name'].lower().replace(' ', '-')}-no-id"

        return {
            "recipient_key": recipient_key,
            "letter_key": letter_key,
            "letter_content": letter_content,
            "summary_content": summary_content,
            "error": None
        }

    except Exception as e:
        logger.error(f"Error generating or summarizing letter for {recipient_key}: {e}", exc_info=True)
        error_key = f"{recipient_key.lower().replace(' ', '-')}-error"
        return {
            "recipient_key": recipient_key,
            "letter_key": error_key,
            "letter_content": f"Failed to generate letter: {e}",
            "summary_content": f"Failed to summarize letter due to generation error: {e}",
            "error": str(e)
        }


# --- Main CrewAI Workflow Function (Parallelized) ---
def process_accounts_with_crewai(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Orchestrates the entire credit dispute letter generation process using CrewAI with parallel execution.
    """
    logger.info("Starting process_accounts_with_crewai function with parallel processing.")
    
    temp_dir = None
    try:
        temp_dir = tempfile.mkdtemp()
        logger.info(f"Created temporary directory: {temp_dir}")

        # 1. Extract and Normalize Data
        extracted_data = extract_payload_data(payload)
        user_info = extracted_data['user_info']
        accounts_to_dispute = extracted_data['accounts_to_dispute']
        round_num = extracted_data['round']
        tone = extracted_data['tone']
        style = extracted_data['style']
        type_of_letter = extracted_data['type_of_letter']
        decoded_images = extracted_data['images']
        previous_letter_summary = extracted_data['previous_letter_summary']

        if not accounts_to_dispute:
            logger.warning("No valid accounts selected for dispute after filtering.")
            return {"status": "success", "message": "No dispute letters generated as no valid accounts were selected.", "letters_generated": 0, "dispute_letters": {}, "overall_mail_content": {}}

        # 2. Initialize Agents and Task Definitions
        agents = CreditDisputeAgents()
        tasks = CreditDisputeTasks()
        violation_analyst = agents.violation_analyst_agent()

        # 3. PARALLEL VIOLATION ANALYSIS
        logger.info(f"Starting parallel violation analysis for {len(accounts_to_dispute)} accounts...")
        analysis_results = []
        with concurrent.futures.ThreadPoolExecutor() as executor:
            future_to_account = {
                executor.submit(
                    _run_analysis_task,
                    violation_analyst,
                    tasks.analyze_violations(violation_analyst, item['account_details'], round_num, style, type_of_letter, temp_dir),
                    item
                ): item for item in accounts_to_dispute
            }
            
            for future in concurrent.futures.as_completed(future_to_account):
                analysis_results.append(future.result())
        
        logger.info("Parallel violation analysis completed.")

        # 4. Group Accounts by Recipient
        grouped_disputed_accounts = {}
        for result in analysis_results:
            account_item = result['account_item']
            recipient_key = account_item['recipient'].get('name', 'Unknown Recipient')
            
            if recipient_key not in grouped_disputed_accounts:
                grouped_disputed_accounts[recipient_key] = {
                    "recipient_info": account_item['recipient'],
                    "accounts": []
                }
            
            grouped_disputed_accounts[recipient_key]["accounts"].append({
                "account_details": account_item['account_details'],
                "violations": result['violations']
            })

        # 5. PARALLEL LETTER GENERATION AND SUMMARIZATION
        logger.info(f"Starting parallel letter generation for {len(grouped_disputed_accounts)} recipients...")
        all_generated_letters_with_summaries = {}
        all_summaries_for_email = []
        
        with concurrent.futures.ThreadPoolExecutor() as executor:
            future_to_recipient = {
                executor.submit(
                    _run_letter_and_summary_task,
                    agents, tasks, recipient_key, group_data, user_info, round_num,
                    tone, style, type_of_letter, decoded_images, previous_letter_summary
                ): recipient_key for recipient_key, group_data in grouped_disputed_accounts.items()
            }

            for future in concurrent.futures.as_completed(future_to_recipient):
                result = future.result()
                recipient_key = future_to_recipient[future]
                
                all_generated_letters_with_summaries[result['letter_key']] = {
                    "letter_content": result['letter_content'],
                    "summary": result['summary_content']
                }
                all_summaries_for_email.append({
                    "recipient": recipient_key,
                    "summary_content": result['summary_content']
                })
        
        logger.info("Parallel letter generation and summarization completed.")

        # 6. SEQUENTIAL EMAIL GENERATION (Depends on all summaries)
        overall_mail_content = {"email_subject": "No Email Generated", "email_body": "No summaries were available to generate an email."}
        if all_summaries_for_email:
            logger.info("Generating overall email notification...")
            email_generator = agents.email_generator_agent()
            email_task = tasks.generate_user_email_notification(email_generator, user_info, all_summaries_for_email, round_num)
            crew_email = Crew(agents=[email_generator], tasks=[email_task], verbose=False, full_output=False)
            try:
                email_result_raw = crew_email.kickoff()
                overall_mail_content = json.loads(str(email_result_raw))
                logger.info("Overall email notification generated successfully.")
            except Exception as e:
                logger.error(f"Error generating overall email notification: {e}", exc_info=True)
                overall_mail_content = {"email_subject": "Error", "email_body": f"Failed to generate email notification: {e}"}
        
        logger.info("CrewAI workflow completed.")
        return {
            "status": "success",
            "message": "Dispute letters and summaries generated successfully.",
            "letters_generated": len(all_generated_letters_with_summaries),
            "round_number": round_num,
            "dispute_letters": all_generated_letters_with_summaries,
            "overall_mail_content": overall_mail_content,
            "timestamp": datetime.now().isoformat()
        }

    except Exception as e:
        logger.error(f"A critical error occurred in the main workflow: {e}", exc_info=True)
        return {
            "status": "error",
            "message": f"A critical error occurred: {e}",
            "letters_generated": 0,
            "dispute_letters": {},
            "overall_mail_content": {},
            "timestamp": datetime.now().isoformat()
        }
    finally:
        if temp_dir and os.path.exists(temp_dir):
            try:
                shutil.rmtree(temp_dir)
                logger.info(f"Temporary directory {temp_dir} cleaned up successfully.")
            except Exception as e:
                logger.error(f"Error cleaning up temporary directory {temp_dir}: {e}")