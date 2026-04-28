# # importers/parser.py
# import os
# import json
# import logging
# import re
# from typing import Optional, List, Dict, Any
# from threading import Lock
# from itertools import cycle
# from datetime import datetime  # ← ADDED

# import asyncio

# from groq import Groq, AsyncGroq
# from sqlalchemy.ext.asyncio import AsyncSession
# from dotenv import load_dotenv

# # Import your database models and schemas
# from .models import AnnualCreditReport, AnnualCreditReportAccountHistory
# from . import schemas

# logger = logging.getLogger(__name__)
# load_dotenv()

# # --- GroqKeyManager (No changes needed) ---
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
#             key = next(self.key_cycler)
#             logger.info(f"[KeyManager] Providing rotated Groq API key: {key[:12]}...")
#             return key

# key_manager = GroqKeyManager()

# # --- Bureau Detection ---
# BUREAU_MAPPING = {1: "TransUnion", 2: "Equifax", 3: "Experian"}

# def sniff_bureau(text: str) -> Optional[int]:
#     txt = text[:5000].lower()
#     if "transunion" in txt:
#         return 1
#     if "equifax" in txt:
#         return 2
#     if "experian" in txt:
#         return 3
#     return None

# # --- LLM "Brain" Function (STAGE 2: PARSER) ---
# async def get_json_from_groq(text_chunk: str, schema: dict) -> Optional[dict]:
#     if not text_chunk or not text_chunk.strip():
#         logger.warning("Received empty text chunk. Skipping LLM call.")
#         return None

#     try:
#         api_key = key_manager.get_key()
#         client = AsyncGroq(api_key=api_key, timeout=45.0) 
        
#         system_prompt = f"""
#         You are a highly accurate parsing assistant. You will be given a chunk of text
#         from a credit report and a JSON schema. Your task is to parse the text
#         and return a JSON object that strictly adheres to the provided schema.
#         If a value is not found, use null or an empty array/object as appropriate.
        
#         JSON SCHEMA:
#         {json.dumps(schema, indent=2)}
#         """
        
#         user_prompt = f"""
#         Here is the text to parse:
#         ---
#         {text_chunk}
#         ---
#         """
        
#         chat_completion = await client.chat.completions.create(
#             messages=[
#                 {"role": "system", "content": system_prompt},
#                 {"role": "user", "content": user_prompt},
#             ],
#             model="openai/gpt-oss-120b", 
#             temperature=0.0,
#             response_format={"type": "json_object"},
#         )
        
#         response_content = chat_completion.choices[0].message.content
#         parsed_json = json.loads(response_content)
#         logger.info(f"Groq successfully parsed JSON for schema type")
#         return parsed_json
    
#     except Exception as e:
#         logger.error(f"Failed to get/parse JSON from Groq: {e}", exc_info=True)
#         return None

# # --- LLM "Brain" Function (STAGE 1: CLASSIFIER) ---
# async def classify_sections(section_titles: List[str]) -> Dict[str, Optional[str]]:
#     logger.info("Calling Groq to classify section titles...")
    
#     CLASSIFIER_SCHEMA = {
#         "type": "object",
#         "properties": {
#             "personal_info": {"type": ["string", "null"], "description": "The section containing names, addresses, phone numbers, year of birth, employers. Typically titled 'Names', 'Addresses', 'Personal Information', or 'Phone Numbers'."},
#             "public_records": {"type": ["string", "null"], "description": "The section about bankruptcies, judgments, tax liens. Titled 'Public Records'."},
#             "inquiries": {"type": ["string", "null"], "description": "The section about credit inquiries. Titled 'Hard Inquiries' or 'Soft Inquiries'."},
#             "account_history": {"type": ["string", "null"], "description": "The section containing individual credit accounts like credit cards, loans, mortgages. Often titled 'Accounts', 'Account History', or the name of a specific creditor like 'CAPITAL ONE', 'DRIVETIME', etc."},
#         },
#         "required": ["personal_info", "public_records", "inquiries", "account_history"]
#     }

#     try:
#         api_key = key_manager.get_key()
#         client = AsyncGroq(api_key=api_key, timeout=45.0)
        
#         system_prompt = f"""
#         You are a classification assistant for credit reports. You will be given a list of section titles.
#         Your job is to identify which titles correspond to these 4 categories:
        
#         1. personal_info: Sections with names, addresses, phone numbers, DOB, employers (e.g., "Names", "Addresses", "Phone Numbers")
#         2. public_records: Sections about bankruptcies, judgments (titled "Public Records")
#         3. inquiries: Sections about credit inquiries (titled "Hard Inquiries" or "Soft Inquiries")
#         4. account_history: The FIRST section that marks the START of the account listings. 
#            This could be titled "Accounts" OR it could be the FIRST actual account name like "CAPITAL ONE"
        
#         Return the EXACT title from the list for each category. If not found, use null.
        
#         JSON SCHEMA:
#         {json.dumps(CLASSIFIER_SCHEMA, indent=2)}
#         """
        
#         user_prompt = f"""
#         Here is the list of section titles to classify:
#         ---
#         {json.dumps(section_titles)}
#         ---
        
#         Find the exact matching titles. For account_history, return the title that marks 
#         where the account list begins (could be "Accounts" or the first creditor name).
#         """

#         chat_completion = await client.chat.completions.create(
#             messages=[
#                 {"role": "system", "content": system_prompt},
#                 {"role": "user", "content": user_prompt},
#             ],
#             model="openai/gpt-oss-120b", 
#             temperature=0.0,
#             response_format={"type": "json_object"},
#         )
        
#         response_content = chat_completion.choices[0].message.content
#         mapping = json.loads(response_content)
#         logger.info(f"Groq successfully classified sections: {mapping}")
#         return mapping

#     except Exception as e:
#         logger.error(f"Failed to classify sections with Groq: {e}", exc_info=True)
#         return {"personal_info": None, "public_records": None, "inquiries": None, "account_history": None}

# # --- HELPER: Extract Text from Node ---
# def get_text_from_node(node: Dict[str, Any]) -> str:
#     if not node:
#         return ""
    
#     text_parts = []
#     if 'summary' in node:
#         text_parts.append(node['summary'])
#     elif 'prefix_summary' in node:
#         text_parts.append(node['prefix_summary'])
    
#     if 'nodes' in node:
#         for child in node.get('nodes', []):
#             child_text = get_text_from_node(child)
#             if child_text:
#                 text_parts.append(child_text)
    
#     return "\n\n".join(filter(None, text_parts))

# # --- HELPER: Extract Section Text ---
# def extract_section_text(structure: List[Dict], start_idx: int, end_idx: int) -> str:
#     nodes_in_range = structure[start_idx:end_idx]
#     text_chunks = [get_text_from_node(node) for node in nodes_in_range if get_text_from_node(node)]
#     return "\n\n".join(text_chunks)

# # --- MAIN PARSER ---
# async def parse_and_save_report(session: AsyncSession, pageindex_tree: dict, pdf_md: str, user_id: int) -> AnnualCreditReport:
#     logger.info(f"Starting 2-STAGE parser for user {user_id}...")
    
#     # --- STAGE 0: Create Report with Bureau + Today's Date ---
#     structure = pageindex_tree.get('structure', [])
#     if not structure:
#         raise ValueError("PageIndex tree has no 'structure' or is empty.")

#     # Detect bureau and set today's date
#     bureau_id = sniff_bureau(pdf_md)
#     bureau_name = BUREAU_MAPPING.get(bureau_id, "Unknown")
#     today = datetime.utcnow().date()

#     new_report = AnnualCreditReport(
#         user_id=user_id,
#         bureau=bureau_name,
#         report_date=today,
#         personal_info=None,
#         public_records=None,
#         inquiries=None,
#         pdf_md=pdf_md,
#         pageindex_tree=pageindex_tree
#     )
#     session.add(new_report)
#     await session.commit()
#     logger.info(f"Created placeholder report with ID: {new_report.id} | Bureau: {bureau_name} | Date: {today}")

#     # --- STAGE 1: CLASSIFY ---
#     top_level_titles = [node.get('title', '').strip() for node in structure if node.get('title')]
#     logger.info(f"Found {len(top_level_titles)} top-level titles: {top_level_titles}")
    
#     section_mapping = await classify_sections(top_level_titles)
    
#     # --- STAGE 2: Extract & Parse Sections ---
#     title_to_index = {
#         node.get('title', '').strip(): i 
#         for i, node in enumerate(structure) if node.get('title')
#     }
    
#     section_indices = {}
#     for category, title in section_mapping.items():
#         if title and title.strip() in title_to_index:
#             section_indices[category] = title_to_index[title.strip()]
#             logger.info(f"Found '{category}' at index {title_to_index[title.strip()]} with title '{title}'")
    
#     section_text_map = {}
    
#     if 'personal_info' in section_indices:
#         start = section_indices['personal_info']
#         end = section_indices.get('account_history') or section_indices.get('public_records') or len(structure)
#         section_text_map['personal_info'] = extract_section_text(structure, start, end)
#         logger.info(f"Extracted personal_info: {len(section_text_map['personal_info'])} chars")
    
#     if 'public_records' in section_indices:
#         start = section_indices['public_records']
#         end = section_indices.get('inquiries') or len(structure)
#         section_text_map['public_records'] = extract_section_text(structure, start, end)
#         logger.info(f"Extracted public_records: {len(section_text_map['public_records'])} chars")
    
#     if 'inquiries' in section_indices:
#         start = section_indices['inquiries']
#         end = len(structure)
#         section_text_map['inquiries'] = extract_section_text(structure, start, end)
#         logger.info(f"Extracted inquiries: {len(section_text_map['inquiries'])} chars")

#     # --- Parse Parent Sections ---
#     parsing_tasks = [
#         get_json_from_groq(section_text_map.get('personal_info', ''), schemas.PERSONAL_INFO_SCHEMA),
#         get_json_from_groq(section_text_map.get('public_records', ''), schemas.PUBLIC_RECORDS_SCHEMA),
#         get_json_from_groq(section_text_map.get('inquiries', ''), schemas.INQUIRIES_SCHEMA)
#     ]
    
#     logger.info("Parsing Personal, Public, and Inquiries sections with Groq...")
#     results = await asyncio.gather(*parsing_tasks)
#     personal_json, public_json, inquiries_json = results

#     # --- Update Report ---
#     new_report.personal_info = personal_json
#     new_report.public_records = public_json
#     new_report.inquiries = inquiries_json
#     await session.commit()
#     logger.info(f"Updated report {new_report.id} with parsed sections")
    
#     # --- Parse Accounts (in batches) ---
#     if 'account_history' in section_indices:
#         account_start_idx = section_indices['account_history']
#         account_end_idx = len(structure)
#         for category in ['public_records', 'inquiries']:
#             if category in section_indices and section_indices[category] > account_start_idx:
#                 account_end_idx = section_indices[category]
#                 break
        
#         account_nodes = structure[account_start_idx:account_end_idx]
#         logger.info(f"Found {len(account_nodes)} potential account nodes to parse.")

#         BATCH_SIZE = 5
#         all_parsed_accounts = []
        
#         for i in range(0, len(account_nodes), BATCH_SIZE):
#             batch = account_nodes[i:i+BATCH_SIZE]
#             account_tasks = []
            
#             for account_node in batch:
#                 account_text = get_text_from_node(account_node)
#                 if account_text and len(account_text) > 100:
#                     has_indicators = any(term in account_text.lower() for term in 
#                         ['account number', 'balance', 'credit limit', 'monthly payment', 'account name'])
#                     if has_indicators:
#                         logger.info(f"Parsing account: {account_node.get('title', 'Untitled')}")
#                         account_tasks.append(get_json_from_groq(account_text, schemas.ACCOUNT_SCHEMA))
            
#             if account_tasks:
#                 parsed_batch = await asyncio.gather(*account_tasks)
#                 all_parsed_accounts.extend(parsed_batch)
                
#                 for account_json in parsed_batch:
#                     if not account_json or not account_json.get('furnisher_name'):
#                         continue
#                     new_account = AnnualCreditReportAccountHistory(
#                         credit_report_id=new_report.id,
#                         user_id=user_id,
#                         furnisher_name=account_json.get('furnisher_name'),
#                         account_number=account_json.get('account_number'),
#                         account_type=account_json.get('account_type'),
#                         account_status=account_json.get('account_status'),
#                         date_opened=account_json.get('date_opened'),
#                         balance=account_json.get('balance'),
#                         credit_limit=account_json.get('credit_limit'),
#                         monthly_payment=account_json.get('monthly_payment'),
#                         past_due=account_json.get('past_due'),
#                         payment_history=account_json.get('payment_history'),
#                         raw_account_json=account_json
#                     )
#                     session.add(new_account)
                
#                 await session.commit()
#                 logger.info(f"Committed batch {i//BATCH_SIZE + 1}, total accounts so far: {len(all_parsed_accounts)}")
            
#         logger.info(f"Added {len(all_parsed_accounts)} total valid accounts.")
#     else:
#         logger.warning("No account section found.")
        
#     await session.commit()
#     logger.info("Successfully committed report and all accounts to the database.")
    
#     return new_report



# # importers/parser.py
# import os
# import json
# import logging
# import re
# from typing import Optional, List, Dict, Any
# from threading import Lock
# from itertools import cycle
# from datetime import datetime  # ← ADDED

# import asyncio

# from groq import Groq, AsyncGroq
# from sqlalchemy.ext.asyncio import AsyncSession
# from dotenv import load_dotenv

# # Import your database models and schemas
# from .models import AnnualCreditReport, AnnualCreditReportAccountHistory
# from . import schemas

# logger = logging.getLogger(__name__)
# load_dotenv()

# # --- GroqKeyManager (No changes needed) ---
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
#             key = next(self.key_cycler)
#             logger.info(f"[KeyManager] Providing rotated Groq API key: {key[:12]}...")
#             return key

# key_manager = GroqKeyManager()

# # --- Bureau Detection ---
# BUREAU_MAPPING = {1: "1", 2: "2", 3: "3"}

# def sniff_bureau(text: str) -> Optional[str]:
#     txt = text[:5000].lower()
#     if "transunion" in txt:
#         return "1"
#     if "equifax" in txt:
#         return "2"
#     if "experian" in txt:
#         return "3"
#     return None

# # --- LLM "Brain" Function (STAGE 2: PARSER) ---
# async def get_json_from_groq(text_chunk: str, schema: dict) -> Optional[dict]:
#     if not text_chunk or not text_chunk.strip():
#         logger.warning("Received empty text chunk. Skipping LLM call.")
#         return None

#     try:
#         api_key = key_manager.get_key()
#         client = AsyncGroq(api_key=api_key, timeout=45.0) 
        
#         system_prompt = f"""
#         You are a highly accurate parsing assistant. You will be given a chunk of text
#         from a credit report and a JSON schema. Your task is to parse the text
#         and return a JSON object that strictly adheres to the provided schema.
#         If a value is not found, use null or an empty array/object as appropriate.
        
#         JSON SCHEMA:
#         {json.dumps(schema, indent=2)}
#         """
        
#         user_prompt = f"""
#         Here is the text to parse:
#         ---
#         {text_chunk}
#         ---
#         """
        
#         chat_completion = await client.chat.completions.create(
#             messages=[
#                 {"role": "system", "content": system_prompt},
#                 {"role": "user", "content": user_prompt},
#             ],
#             model="openai/gpt-oss-120b", 
#             temperature=0.0,
#             response_format={"type": "json_object"},
#         )
        
#         response_content = chat_completion.choices[0].message.content
#         parsed_json = json.loads(response_content)
#         logger.info(f"Groq successfully parsed JSON for schema type")
#         return parsed_json
    
#     except Exception as e:
#         logger.error(f"Failed to get/parse JSON from Groq: {e}", exc_info=True)
#         return None

# # --- LLM "Brain" Function (STAGE 1: CLASSIFIER) ---
# async def classify_sections(section_titles: List[str]) -> Dict[str, Optional[str]]:
#     logger.info("Calling Groq to classify section titles...")
    
#     CLASSIFIER_SCHEMA = {
#         "type": "object",
#         "properties": {
#             "personal_info": {"type": ["string", "null"], "description": "The section containing names, addresses, phone numbers, year of birth, employers. Typically titled 'Personal Information', 'Identifying Information', 'Subject Information', or sections like 'Names', 'Addresses', 'Phone Numbers'."},
#             "public_records": {"type": ["string", "null"], "description": "The section about bankruptcies, judgments, tax liens. Titled 'Public Records' or 'Supplemental Public Records' or similar."},
#             "inquiries": {"type": ["string", "null"], "description": "The section about credit inquiries. Titled 'Inquiries', 'Regular Inquiries', 'Account Review Inquiries', 'Hard Inquiries', or 'Soft Inquiries'."},
#             "account_history": {"type": ["string", "null"], "description": "The section containing individual credit accounts like credit cards, loans, mortgages. Often titled 'Accounts', 'Trades', 'Account Information', 'Accounts With Adverse Information', 'Satisfactory Accounts', or the name of a specific creditor like 'CAPITAL ONE', 'DRIVETIME', etc."},
#         },
#         "required": ["personal_info", "public_records", "inquiries", "account_history"]
#     }

#     try:
#         api_key = key_manager.get_key()
#         client = AsyncGroq(api_key=api_key, timeout=45.0)
        
#         # --- classify_sections() system prompt (improved) ---
#         system_prompt = f"""
#         You are a classification assistant for credit reports. You will be given a list of section titles.
#         Your job is to identify which titles correspond to these 4 categories:

#         1. personal_info: Sections with names, addresses, phone numbers, DOB, employers 
#         (e.g., "Personal Information", "Identifying Information", "Names", "Addresses")

#         2. public_records: Sections about bankruptcies, judgments 
#         (titled "Public Records", "Public Record Information", "Adverse Public Records")

#         3. inquiries: Sections about credit inquiries 
#         (titled "Inquiries", "Credit Inquiries", "Account Review Inquiries")

#         4. account_history: The section that CONTAINS the list of credit accounts.
#         Look for titles like:
#         - "Credit Accounts"
#         - "Account Information"
#         - "Trades"
#         - "Your Credit History"
#         - "Satisfactory Accounts"
#         If no parent section, use the first creditor name like "CAPITAL ONE"

#         Return the EXACT title from the list. If not found, use null.

#         JSON SCHEMA:
#         {json.dumps(CLASSIFIER_SCHEMA, indent=2)}
#         """
        
#         user_prompt = f"""
#         Here is the list of section titles to classify:
#         ---
#         {json.dumps(section_titles)}
#         ---
        
#         Find the exact matching titles. For account_history, return the title that marks 
#         where the account list begins (could be "Accounts" or the first creditor name).
#         """

#         chat_completion = await client.chat.completions.create(
#             messages=[
#                 {"role": "system", "content": system_prompt},
#                 {"role": "user", "content": user_prompt},
#             ],
#             model="openai/gpt-oss-120b", 
#             temperature=0.0,
#             response_format={"type": "json_object"},
#         )
        
#         response_content = chat_completion.choices[0].message.content
#         mapping = json.loads(response_content)
#         logger.info(f"Groq successfully classified sections: {mapping}")
#         return mapping

#     except Exception as e:
#         logger.error(f"Failed to classify sections with Groq: {e}", exc_info=True)
#         return {"personal_info": None, "public_records": None, "inquiries": None, "account_history": None}

# # --- HELPER: Extract Text from Node ---
# def get_text_from_node(node: Dict[str, Any]) -> str:
#     if not node:
#         return ""
    
#     text_parts = []
    
#     # Prefer full 'text' field from PageIndex
#     if 'text' in node and node['text'].strip():
#         text_parts.append(node['text'])
#     elif 'summary' in node:
#         text_parts.append(node['summary'])
#     elif 'prefix_summary' in node:
#         text_parts.append(node['prefix_summary'])
    
#     if 'nodes' in node:
#         for child in node.get('nodes', []):
#             child_text = get_text_from_node(child)
#             if child_text:
#                 text_parts.append(child_text)
    
#     return "\n\n".join(filter(None, text_parts))

# # --- HELPER: Extract Section Text ---
# def extract_section_text(structure: List[Dict], start_idx: int, end_idx: int) -> str:
#     nodes_in_range = structure[start_idx:end_idx]
#     text_chunks = [get_text_from_node(node) for node in nodes_in_range if get_text_from_node(node)]
#     return "\n\n".join(text_chunks)

# # --- MAIN PARSER ---
# async def parse_and_save_report(session: AsyncSession, pageindex_tree: dict, pdf_md: str, user_id: int) -> AnnualCreditReport:
#     logger.info(f"Starting 2-STAGE parser for user {user_id}...")
    
#     # --- STAGE 0: Create Report with Bureau + Today's Date ---
#     structure = pageindex_tree.get('structure', [])
#     if not structure:
#         raise ValueError("PageIndex tree has no 'structure' or is empty.")

#     # Detect bureau and set today's date
#     # --- In parse_and_save_report: STAGE 0 ---
#     bureau_id = sniff_bureau(pdf_md)
#     today = datetime.utcnow().date()

#     new_report = AnnualCreditReport(
#         user_id=user_id,
#         bureau=bureau_id,  
#         report_date=today,
#         personal_info=None,
#         public_records=None,
#         inquiries=None,
#         pdf_md=pdf_md,
#         pageindex_tree=pageindex_tree
#     )
#     session.add(new_report)
#     await session.commit()
#     logger.info(f"Created placeholder report with ID: {new_report.id} | Bureau: {bureau_id} | Date: {today}")

#     # --- STAGE 1: CLASSIFY ---
#     top_level_titles = [node.get('title', '').strip() for node in structure if node.get('title')]
#     logger.info(f"Found {len(top_level_titles)} top-level titles: {top_level_titles}")
    
#     section_mapping = await classify_sections(top_level_titles)
    
#     # --- STAGE 2: Extract & Parse Sections ---
#     title_to_index = {
#         node.get('title', '').strip(): i 
#         for i, node in enumerate(structure) if node.get('title')
#     }
    
#     section_indices = {}
#     for category, title in section_mapping.items():
#         if title and title.strip() in title_to_index:
#             section_indices[category] = title_to_index[title.strip()]
#             logger.info(f"Found '{category}' at index {title_to_index[title.strip()]} with title '{title}'")
    
#     section_text_map = {}
    
#     if 'personal_info' in section_indices:
#         start = section_indices['personal_info']
#         end = section_indices.get('account_history') or section_indices.get('public_records') or len(structure)
#         section_text_map['personal_info'] = extract_section_text(structure, start, end)
#         logger.info(f"Extracted personal_info: {len(section_text_map['personal_info'])} chars")
    
#     if 'public_records' in section_indices:
#         start = section_indices['public_records']
#         end = section_indices.get('inquiries') or len(structure)
#         section_text_map['public_records'] = extract_section_text(structure, start, end)
#         logger.info(f"Extracted public_records: {len(section_text_map['public_records'])} chars")
    
#     if 'inquiries' in section_indices:
#         start = section_indices['inquiries']
#         end = len(structure)
#         section_text_map['inquiries'] = extract_section_text(structure, start, end)
#         logger.info(f"Extracted inquiries: {len(section_text_map['inquiries'])} chars")

#     # --- Parse Parent Sections ---
#     parsing_tasks = [
#         get_json_from_groq(section_text_map.get('personal_info', ''), schemas.PERSONAL_INFO_SCHEMA),
#         get_json_from_groq(section_text_map.get('public_records', ''), schemas.PUBLIC_RECORDS_SCHEMA),
#         get_json_from_groq(section_text_map.get('inquiries', ''), schemas.INQUIRIES_SCHEMA)
#     ]
    
#     logger.info("Parsing Personal, Public, and Inquiries sections with Groq...")
#     results = await asyncio.gather(*parsing_tasks)
#     personal_json, public_json, inquiries_json = results

#     # --- Update Report ---
#     new_report.personal_info = personal_json
#     new_report.public_records = public_json
#     new_report.inquiries = inquiries_json
#     await session.commit()
#     logger.info(f"Updated report {new_report.id} with parsed sections")
    
#     # --- Parse Accounts (IMPROVED: Nested Support) ---
#     if 'account_history' in section_indices:
#         account_start_idx = section_indices['account_history']
#         account_end_idx = len(structure)
#         for category in ['public_records', 'inquiries']:
#             if category in section_indices and section_indices[category] > account_start_idx:
#                 account_end_idx = section_indices[category]
#                 break

#         # Get the parent node
#         parent_node = structure[account_start_idx:account_end_idx][0]  # First node in range
#         account_nodes = parent_node.get('nodes', [])  # ← GET CHILD NODES

#         if not account_nodes:
#             logger.warning("No child nodes found under account_history section.")
#             account_nodes = structure[account_start_idx:account_end_idx]  # fallback

#         logger.info(f"Found {len(account_nodes)} account nodes (from nested structure) to parse.")

#         BATCH_SIZE = 5
#         all_parsed_accounts = []
        
#         for i in range(0, len(account_nodes), BATCH_SIZE):
#             batch = account_nodes[i:i+BATCH_SIZE]
#             account_tasks = []
            
#             for account_node in batch:
#                 account_text = get_text_from_node(account_node)
#                 if account_text and len(account_text) > 100:
#                     has_indicators = any(term in account_text.lower() for term in 
#                         ['account number', 'balance', 'credit limit', 'monthly payment', 'account name'])
#                     if has_indicators:
#                         logger.info(f"Parsing account: {account_node.get('title', 'Untitled')}")
#                         account_tasks.append(get_json_from_groq(account_text, schemas.ACCOUNT_SCHEMA))
            
#             if account_tasks:
#                 parsed_batch = await asyncio.gather(*account_tasks)
#                 all_parsed_accounts.extend(parsed_batch)
                
#                 for account_json in parsed_batch:
#                     if not account_json or not account_json.get('furnisher_name'):
#                         continue
#                     new_account = AnnualCreditReportAccountHistory(
#                         credit_report_id=new_report.id,
#                         user_id=user_id,
#                         furnisher_name=account_json.get('furnisher_name'),
#                         account_number=account_json.get('account_number'),
#                         account_type=account_json.get('account_type'),
#                         account_status=account_json.get('account_status'),
#                         date_opened=account_json.get('date_opened'),
#                         balance=account_json.get('balance'),
#                         credit_limit=account_json.get('credit_limit'),
#                         monthly_payment=account_json.get('monthly_payment'),
#                         past_due=account_json.get('past_due'),
#                         payment_history=account_json.get('payment_history'),
#                         raw_account_json=account_json
#                     )
#                     session.add(new_account)
                
#                 await session.commit()
#                 logger.info(f"Committed batch {i//BATCH_SIZE + 1}, total accounts so far: {len(all_parsed_accounts)}")
            
#         logger.info(f"Added {len(all_parsed_accounts)} total valid accounts.")
#     else:
#         logger.warning("No account section found.")
        
#     await session.commit()
#     logger.info("Successfully committed report and all accounts to the database.")
    
#     return new_report



# importers/parser.py
import os
import json
import logging
import re
from typing import Optional, List, Dict, Any
from threading import Lock
from itertools import cycle
from datetime import datetime, date

import asyncio

from groq import Groq, AsyncGroq
from sqlalchemy.ext.asyncio import AsyncSession
from dotenv import load_dotenv

# Import your database models and schemas
from .models import AnnualCreditReport, AnnualCreditReportAccountHistory
from . import schemas

logger = logging.getLogger(__name__)
load_dotenv()

# --- GroqKeyManager (No changes needed) ---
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
                raise ValueError("No Groq API keys found. Set them as GROQ_API_KEY_1, GROQ_API_KEY_2, etc.")
            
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
            logger.info(f"[KeyManager] Providing rotated Groq API key: {key[:12]}...")
            return key

key_manager = GroqKeyManager()

# --- Bureau Detection ---
BUREAU_MAPPING = {1: "1", 2: "2", 3: "3"}

def sniff_bureau(text: str) -> Optional[str]:
    txt = text[:5000].lower()
    if "transunion" in txt:
        return "1"
    if "equifax" in txt:
        return "2"
    if "experian" in txt:
        return "3"
    return None


# --- HELPER: Extract Report Number (from top 1-2 pages) ---
def extract_file_number(pdf_md: str) -> str:
    """
    Extracts the report identifier (report number/file number/report ID/confirmation number) 
    from the top 1-2 pages of the credit report.
    
    These are all the same thing - just different names for the report identifier.
    Typically appears in the header of page 1-2 of the PDF.
    
    Examples:
    - "File Number: 401848703"
    - "Report Number: 1234567890"
    - "Report ID: 00-0008095-00-037"
    - "Report Confirmation: ABC123456"
    
    Returns: str or 'unknown-YYYYMMDD'
    """
    # Focus on top 1-2 pages (first 3000 characters)
    text = pdf_md[:3000].lower()
    
    # All these terms mean the same thing - report identifier
    # Pattern: (file|report|confirmation|reference) (number|id|no|#) : <value>
    # Handles variations with/without colons, whitespace, newlines
    pattern = r'(?:file|report|confirmation|reference)\s+(?:number|id|no\.?|#)\s*:?\s*([\d\w\-]{6,30})'
    
    match = re.search(pattern, text, re.IGNORECASE)
    if match:
        num = match.group(1).strip()
        # Validate: must contain at least some digits or alphanumeric
        if len(num) >= 6 and (re.search(r'\d', num) or re.search(r'\w', num)):
            logger.info(f"Extracted report number: {num}")
            return num
    
    # Fallback: Look for phrases like "Your report number is X" or "Report Number X"
    pattern2 = r'(?:your|the)?\s*(?:report|file|confirmation)\s+(?:number|id|no\.?|#)\s+is\s*:?\s*([\d\w\-]{6,30})'
    match = re.search(pattern2, text, re.IGNORECASE)
    if match:
        num = match.group(1).strip()
        if len(num) >= 6 and (re.search(r'\d', num) or re.search(r'\w', num)):
            logger.info(f"Extracted report number (alternative format): {num}")
            return num

    # Fallback if no match
    fallback = f"unknown-{datetime.utcnow().strftime('%Y%m%d')}"
    logger.warning(f"No report number found in top 1-2 pages. Using fallback: {fallback}")
    return fallback

# --- LLM "Brain" Function (STAGE 2: PARSER) ---
async def get_json_from_groq(text_chunk: str, schema: dict) -> Optional[dict]:
    if not text_chunk or not text_chunk.strip():
        logger.warning("Received empty text chunk. Skipping LLM call.")
        return None

    try:
        api_key = key_manager.get_key()
        client = AsyncGroq(api_key=api_key, timeout=45.0) 
        
        system_prompt = f"""
        You are a highly accurate parsing assistant. You will be given a chunk of text
        from a credit report and a JSON schema. Your task is to parse the text
        and return a JSON object that strictly adheres to the provided schema.
        If a value is not found, use null or an empty array/object as appropriate.
        
        JSON SCHEMA:
        {json.dumps(schema, indent=2)}
        """
        
        user_prompt = f"""
        Here is the text to parse:
        ---
        {text_chunk}
        ---
        """
        
        chat_completion = await client.chat.completions.create(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            model="openai/gpt-oss-120b", 
            temperature=0.0,
            response_format={"type": "json_object"},
        )
        
        response_content = chat_completion.choices[0].message.content
        parsed_json = json.loads(response_content)
        logger.info(f"Groq successfully parsed JSON for schema type")
        return parsed_json
    
    except Exception as e:
        logger.error(f"Failed to get/parse JSON from Groq: {e}", exc_info=True)
        return None

# --- LLM "Brain" Function (STAGE 1: CLASSIFIER) ---
async def classify_sections(section_titles: List[str]) -> Dict[str, Optional[str]]:
    logger.info("Calling Groq to classify section titles...")
    
    CLASSIFIER_SCHEMA = {
        "type": "object",
        "properties": {
            "personal_info": {"type": ["string", "null"], "description": "The section containing names, addresses, phone numbers, year of birth, employers. Typically titled 'Personal Information', 'Identifying Information', 'Names', 'Addresses', 'Phone Numbers'."},
            "public_records": {"type": ["string", "null"], "description": "The section about bankruptcies, judgments, tax liens. Titled 'Public Records' or 'Supplemental Public Records'."},
            "inquiries": {"type": ["string", "null"], "description": "The section about credit inquiries. Titled 'Inquiries', 'Account Review Inquiries', 'Hard Inquiries' or 'Soft Inquiries'."},
            "account_history": {"type": ["string", "null"], "description": "The FIRST section containing individual credit accounts. Often titled 'Accounts', 'Accounts with Adverse Information', 'Satisfactory Accounts', 'Account Information', or the name of a specific creditor like 'CAPITAL ONE'."},
        },
        "required": ["personal_info", "public_records", "inquiries", "account_history"]
    }

    try:
        api_key = key_manager.get_key()
        client = AsyncGroq(api_key=api_key, timeout=45.0)
        
        system_prompt = f"""
        You are a classification assistant for credit reports. You will be given a list of section titles.
        Your job is to identify which titles correspond to these 4 categories:
        
        1. personal_info: Sections with names, addresses, phone numbers, DOB, employers (e.g., "Personal Information", "Identifying Information", "Names", "Addresses", "Phone Numbers")
        2. public_records: Sections about bankruptcies, judgments (titled "Public Records" or "Supplemental Public Records")
        3. inquiries: Sections about credit inquiries (titled "Inquiries", "Account Review Inquiries", "Hard Inquiries" or "Soft Inquiries")
        4. account_history: The FIRST section that marks the START of the account listings. 
           This could be titled "Accounts", "Accounts with Adverse Information", "Satisfactory Accounts", "Account Information", OR the FIRST actual account name like "CAPITAL ONE"
        
        Return the EXACT title from the list for each category. If not found, use null.
        
        JSON SCHEMA:
        {json.dumps(CLASSIFIER_SCHEMA, indent=2)}
        """
        
        user_prompt = f"""
        Here is the list of section titles to classify:
        ---
        {json.dumps(section_titles)}
        ---
        
        Find the exact matching titles. For account_history, return the title that marks 
        where the account list begins (could be "Accounts" or the first creditor name).
        """

        chat_completion = await client.chat.completions.create(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            model="openai/gpt-oss-120b", 
            temperature=0.0,
            response_format={"type": "json_object"},
        )
        
        response_content = chat_completion.choices[0].message.content
        mapping = json.loads(response_content)
        logger.info(f"Groq successfully classified sections: {mapping}")
        return mapping

    except Exception as e:
        logger.error(f"Failed to classify sections with Groq: {e}", exc_info=True)
        return {"personal_info": None, "public_records": None, "inquiries": None, "account_history": None}

# --- HELPER: Get Text from Node ---
def get_text_from_node(node: Dict[str, Any]) -> str:
    if not node:
        return ""
    
    text_parts = []
    if 'text' in node and node['text'].strip():
        text_parts.append(node['text'])
    elif 'summary' in node:
        text_parts.append(node['summary'])
    elif 'prefix_summary' in node:
        text_parts.append(node['prefix_summary'])
    
    if 'nodes' in node:
        for child in node.get('nodes', []):
            child_text = get_text_from_node(child)
            if child_text:
                text_parts.append(child_text)
    
    return "\n\n".join(filter(None, text_parts))

# --- HELPER: Extract Section Text ---
def extract_section_text(structure: List[Dict], start_idx: int, end_idx: int) -> str:
    nodes_in_range = structure[start_idx:end_idx]
    text_chunks = [get_text_from_node(node) for node in nodes_in_range if get_text_from_node(node)]
    return "\n\n".join(text_chunks)

# --- HELPER: Get All Leaf Nodes ---
def get_all_leaf_nodes(nodes: List[Dict]) -> List[Dict]:
    leaves = []
    for node in nodes:
        if 'nodes' in node and node['nodes']:
            leaves.extend(get_all_leaf_nodes(node['nodes']))
        else:
            if get_text_from_node(node).strip():
                leaves.append(node)
    return leaves

# --- MAIN PARSER ---
async def parse_and_save_report(session: AsyncSession, pageindex_tree: dict, pdf_md: str, user_id: int, user_type: str) -> AnnualCreditReport:
    logger.info(f"Starting 2-STAGE parser for user {user_id}...")
    
    # --- STAGE 0: Create Report with Bureau + Today's Date ---
    structure = pageindex_tree.get('structure', [])
    if not structure:
        raise ValueError("PageIndex tree has no 'structure' or is empty.")

    # Extract file number BEFORE creating report
    file_number = extract_file_number(pdf_md)  # ← ADD THIS LINE

    # Detect bureau and set today's date
    bureau_id = sniff_bureau(pdf_md)
    report_date = datetime.utcnow().date()

    new_report = AnnualCreditReport(
        user_id=user_id,
        user_type=user_type,
        bureau=bureau_id,
        report_date=report_date,
        slug=file_number,  # ← Now safe to use
        personal_info=None,
        public_records=None,
        inquiries=None,
        pdf_md=pdf_md,
        pageindex_tree=pageindex_tree
    )
    session.add(new_report)
    await session.commit()
    logger.info(f"Created placeholder report with ID: {new_report.id} | Bureau: {bureau_id} | Date: {report_date}")

    # --- STAGE 1: CLASSIFY ---
    top_level_titles = []
    title_to_index = {}
    original_to_cleaned = {}

    for i, node in enumerate(structure):
        title = node.get('title', '').strip()
        if not title:
            continue
        cleaned = re.sub(r'^[A-Z]\s+\d*\.\s*|^[A-Z]\s+', '', title).strip()
        cleaned = cleaned if cleaned else title
        top_level_titles.append(cleaned)
        title_to_index[cleaned] = i
        title_to_index[title] = i
        original_to_cleaned[title] = cleaned

    logger.info(f"Found {len(top_level_titles)} cleaned top-level titles: {top_level_titles}")

    section_mapping = await classify_sections(top_level_titles)
    logger.info(f"LLM classified sections: {section_mapping}")

    section_indices = {}
    for category, title in section_mapping.items():
        if title and title.strip() in title_to_index:
            idx = title_to_index[title.strip()]
            section_indices[category] = idx
            orig_title = next((k for k, v in original_to_cleaned.items() if v == title.strip()), title)
            logger.info(f"Found '{category}' at index {idx} with title '{orig_title}'")

    # --- STAGE 2: Extract & Parse Sections ---
    section_text_map = {}  # ← ADDED (This was missing)

    if 'personal_info' in section_indices:
        start = section_indices['personal_info']
        end = section_indices.get('account_history') or section_indices.get('public_records') or len(structure)
        section_text_map['personal_info'] = extract_section_text(structure, start, end)
        logger.info(f"Extracted personal_info: {len(section_text_map['personal_info'])} chars")
    
    if 'public_records' in section_indices:
        start = section_indices['public_records']
        end = section_indices.get('inquiries') or len(structure)
        section_text_map['public_records'] = extract_section_text(structure, start, end)
        logger.info(f"Extracted public_records: {len(section_text_map['public_records'])} chars")
    
    if 'inquiries' in section_indices:
        start = section_indices['inquiries']
        end = len(structure)
        section_text_map['inquiries'] = extract_section_text(structure, start, end)
        logger.info(f"Extracted inquiries: {len(section_text_map['inquiries'])} chars")

    # --- Parse Parent Sections ---
    parsing_tasks = [
        get_json_from_groq(section_text_map.get('personal_info', ''), schemas.PERSONAL_INFO_SCHEMA),
        get_json_from_groq(section_text_map.get('public_records', ''), schemas.PUBLIC_RECORDS_SCHEMA),
        get_json_from_groq(section_text_map.get('inquiries', ''), schemas.INQUIRIES_SCHEMA)
    ]
    
    logger.info("Parsing Personal, Public, and Inquiries sections with Groq...")
    results = await asyncio.gather(*parsing_tasks)
    personal_json, public_json, inquiries_json = results

    # --- Update Report ---
    new_report.personal_info = personal_json
    new_report.public_records = public_json
    new_report.inquiries = inquiries_json
    await session.commit()
    logger.info(f"Updated report {new_report.id} with parsed sections")
    
    # --- Parse Accounts ---
    if 'account_history' in section_indices:
        account_start_idx = section_indices['account_history']
        next_sections = [section_indices[c] for c in ['inquiries', 'public_records'] if c in section_indices and section_indices[c] > account_start_idx]
        account_end_idx = min(next_sections) if next_sections else len(structure)
        
        account_nodes = get_all_leaf_nodes(structure[account_start_idx:account_end_idx])
        logger.info(f"Found {len(account_nodes)} leaf account nodes to parse.")

        BATCH_SIZE = 5
        all_parsed_accounts = []
        
        for i in range(0, len(account_nodes), BATCH_SIZE):
            batch = account_nodes[i:i+BATCH_SIZE]
            account_tasks = []
            
            for account_node in batch:
                account_text = get_text_from_node(account_node)
                if account_text and len(account_text) > 100:
                    has_indicators = any(term in account_text.lower() for term in 
                        ['account number', 'balance', 'credit limit', 'monthly payment', 'account name'])
                    if has_indicators:
                        logger.info(f"Parsing account: {account_node.get('title', 'Untitled')}")
                        account_tasks.append(get_json_from_groq(account_text, schemas.ACCOUNT_SCHEMA))
            
            if account_tasks:
                parsed_batch = await asyncio.gather(*account_tasks)
                all_parsed_accounts.extend(parsed_batch)
                
                for account_json in parsed_batch:
                    if not account_json or not account_json.get('furnisher_name'):
                        continue
                    
                    # Convert date_opened to date object
                    date_opened_str = account_json.get('date_opened')
                    date_opened = None
                    if date_opened_str:
                        try:
                            date_opened = datetime.strptime(date_opened_str, '%m/%d/%Y').date()
                        except ValueError as e:
                            logger.warning(f"Invalid date_opened format: {date_opened_str} | {e} | Skipping date")
                    
                    new_account = AnnualCreditReportAccountHistory(
                        credit_report_id=new_report.id,
                        user_id=user_id,
                        furnisher_name=account_json.get('furnisher_name'),
                        account_number=account_json.get('account_number'),
                        account_type=account_json.get('account_type'),
                        account_status=account_json.get('account_status'),
                        date_opened=date_opened,
                        balance=account_json.get('current_balance'),
                        credit_limit=account_json.get('credit_limit'),
                        monthly_payment=account_json.get('scheduled_monthly_payment'),
                        past_due=account_json.get('amount_past_due'),
                        payment_history=account_json.get('payment_history'),
                        raw_account_json=account_json
                    )
                    session.add(new_account)
                
                await session.commit()
                logger.info(f"Committed batch {i//BATCH_SIZE + 1}, total accounts so far: {len(all_parsed_accounts)}")
            
        logger.info(f"Added {len(all_parsed_accounts)} total valid accounts.")
    else:
        logger.warning("No account section found.")
        
    await session.commit()
    logger.info("Successfully committed report and all accounts to the database.")
    
    return new_report