
# import os
# import json
# import re
# import base64
# import io
# import concurrent.futures
# from dotenv import load_dotenv
# from crewai import Agent, Task, Crew
# from typing import Dict, Any, List
# import logging
# from datetime import datetime
# from threading import Lock
# from itertools import cycle

# from mistralai import Mistral
# import docling
# from docling.document_converter import DocumentConverter
# from langchain_groq import ChatGroq

# # --- Load Environment ---
# load_dotenv()
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)


# # --- GROQ KEY MANAGER & PRICING (from pi_letter.py) ---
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

# # --- MISTRAL KEY MANAGER (NEW) ---
# class MistralKeyManager:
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
#                 k = os.getenv(f"MISTRAL_API_KEY_{i}")
#                 if not k: break
#                 self.keys.append(k); i += 1
#             if not self.keys:
#                 raise RuntimeError("Export at least one MISTRAL_API_KEY_1 in your .env file")
#             self._cycler = cycle(self.keys)
#             logger.info("Loaded %d Mistral key(s) for rotation", len(self.keys))
#             self._init = True

#     def get_key(self) -> str:
#         with self._lock:
#             key = next(self._cycler)
#             logger.debug("Rotated Mistral key: %s…", key[:12])
#             return key

# # Instantiate both key managers
# groq_key_manager = GroqKeyManager()
# mistral_key_manager = MistralKeyManager()
# key_manager = GroqKeyManager()

# GROQ_PRICING = {
#     "groq/openai/gpt-oss-20b":        {"input": 0.10 / 1e6, "output": 0.50 / 1e6},
#     "groq/openai/gpt-oss-120b":       {"input": 0.15 / 1e6, "output": 0.75 / 1e6},
#     "groq/deepseek-r1-distill-llama-70B": {"input": 0.75 / 1e6, "output": 0.99 / 1e6},
# }

# def _get_mime_type(filename: str) -> str:
#     """
#     Gets the MIME type from a filename for the data URI.
#     --- MODIFIED TO ALWAYS USE THE PDF PATH ---
#     This forces the Mistral OCR API to use its less verbose extraction method,
#     which prevents downstream context length errors with Groq.
#     """
#     logger.info(f"Forcing 'application/pdf' MIME type for file: {filename}")
#     return 'application/pdf'

# # def _get_mime_type(filename: str) -> str:
# #     """Gets the MIME type from a filename for the data URI."""
# #     ext = os.path.splitext(filename)[1].lower()
# #     if ext in ['.jpg', '.jpeg']:
# #         return 'image/jpeg'
# #     elif ext == '.png':
# #         return 'image/png'
# #     elif ext == '.gif':
# #         return 'image/gif'
# #     elif ext == '.webp':
# #         return 'image/webp'
# #     # ⚠️ Note: The Mistral vision API is primarily for images.
# #     # It will not process multi-page PDFs.
# #     # This is a key difference from a dedicated document library like docling.
# #     elif ext == '.pdf':
# #         logger.warning("PDF detected. Mistral vision may only process the first page if it's image-like. Multi-page PDFs are not supported.")
# #         return 'application/pdf' 
# #     else:
# #         logger.warning(f"Unknown file extension '{ext}'. Defaulting to image/jpeg.")
# #         return 'image/jpeg'

# # --- HELPER TO CLEAN LLM JSON OUTPUT ---
# def _parse_llm_json_output(llm_output: str) -> Dict[str, Any]:
#     """
#     Cleans and parses a JSON string from the LLM, removing markdown fences and other text.
#     """
#     # Find the JSON block using regex
#     match = re.search(r'\{.*\}', llm_output, re.DOTALL)
#     if not match:
#         raise json.JSONDecodeError("No valid JSON object found in the LLM output.", llm_output, 0)
    
#     json_str = match.group(0)
#     return json.loads(json_str)

# # def convert_document_with_docling_lib(base64_string: str) -> str:
# #     """
# #     Decodes a base64 string and uses the docling library to convert the document
# #     (PDF or image) into Markdown.
# #     """
# #     try:
# #         logger.info("Decoding document from base64...")
# #         decoded_bytes = base64.b64decode(base64_string)
        
# #         logger.info("Converting document to Markdown with docling library...")
# #         markdown_content = docling.to_markdown(decoded_bytes)
        
# #         # <-- NEW LOGGING: View the extracted markdown content here -->
# #         logger.info(f"--- Docling Extracted Markdown ---\n{markdown_content}\n--- End Markdown ---")

# #         if not markdown_content:
# #             logger.warning("Docling conversion resulted in empty content.")
# #             return "Warning: Document conversion produced no text."
            
# #         logger.info("Successfully converted document using docling.")
# #         return markdown_content

# #     except Exception as e:
# #         logger.error(f"Failed to convert document with docling library: {e}")
# #         return f"Error during document conversion: {e}"

# # In pfd.py

# def extract_text_with_mistral_vision(base64_string: str, filename: str) -> str:
#     """
#     Uses the dedicated Mistral OCR endpoint to extract text from a base64 encoded
#     document (PDF or image) and return it as Markdown.
#     """
#     try:
#         logger.info(f"Extracting text from '{filename}' using Mistral OCR endpoint...")
#         client = Mistral(api_key=mistral_key_manager.get_key())
        
#         mime_type = _get_mime_type(filename)
        
#         ocr_response = client.ocr.process(
#             model="mistral-ocr-latest",
#             document={
#                 "type": "document_url",
#                 "document_url": f"data:{mime_type};base64,{base64_string}"
#             },
#         )
        
#         # Debug: Log the response structure
#         logger.info(f"OCR Response type: {type(ocr_response)}")
#         logger.info(f"OCR Response attributes: {dir(ocr_response)}")
#         if hasattr(ocr_response, 'pages') and ocr_response.pages:
#             logger.info(f"Number of pages: {len(ocr_response.pages)}")
#             if len(ocr_response.pages) > 0:
#                 logger.info(f"First page type: {type(ocr_response.pages[0])}")
#                 logger.info(f"First page attributes: {dir(ocr_response.pages[0])}")

#         # --- UPDATED: Handle the new OCR response structure ---
#         all_pages_text = []
#         for page in ocr_response.pages:
#             # Try different possible attributes for the text content
#             if hasattr(page, 'text') and page.text:
#                 all_pages_text.append(page.text)
#             elif hasattr(page, 'content') and page.content:
#                 all_pages_text.append(page.content)
#             elif hasattr(page, 'markdown') and page.markdown:
#                 all_pages_text.append(page.markdown)
#             elif hasattr(page, 'doc') and hasattr(page.doc, 'markdown'):
#                 all_pages_text.append(page.doc.markdown)
#             else:
#                 # Log the available attributes for debugging
#                 logger.warning(f"OCRPageObject available attributes: {dir(page)}")
#                 if hasattr(page, 'doc'):
#                     logger.warning(f"page.doc available attributes: {dir(page.doc)}")
#                 all_pages_text.append(str(page))  # Fallback to string representation

#         extracted_text = "\n\n".join(all_pages_text)
        
#         if not extracted_text or not extracted_text.strip():
#             logger.warning("Mistral OCR API returned empty content.")
#             return "Warning: Document conversion via Mistral produced no text."
        
#         logger.info(f"--- Mistral OCR Extracted Text (Preview) ---\n{extracted_text[:500]}...\n--- End Preview ---")
#         return extracted_text

#     except Exception as e:
#         logger.error(f"Failed to extract text with Mistral OCR API: {e}", exc_info=True)
#         return f"Error during Mistral OCR API call: {e}"

# # --- AGENTS & TASKS ---
# class PayForDeleteAgents:

#     SOL_FULL_TABLE = """
#     | State | Written | Oral | Promissory | Open‑ended (credit cards) | 
#     |--|--|--|--|--| 
#     | Alabama | 6 | 6 | 6 | 3 | 
#     | Alaska | 6 | 6 | 3 | 3 | 
#     | Arizona | 6 | 3 | 6 | 6 | 
#     | Arkansas | 5 | 3 | 5 | 5 | 
#     | California | 4 | 2 | 4 | 4 | 
#     | Colorado | 6 | 6 | 6 | 6 | 
#     | Connecticut | 6 | 3 | 6 | 6 | 
#     | Delaware | 3 | 3 | 3 | 4 | 
#     | D.C. | 3 | 3 | 3 | 3 | 
#     | Florida | 5 | 4 | 5 | 5 | 
#     | Georgia | 6 | 4 | 6 | 6 | 
#     | Hawaii | 6 | 6 | 6 | 6 | 
#     | Idaho | 5 | 4 | 5 | 4 | 
#     | Illinois | 10 | 5 | 10 | 5 | 
#     | Indiana | 10 | 5 | 10 | 6 | 
#     | Iowa | 10 | 5 | 10 | 5 | 
#     | Kansas | 5 | 3 | 5 | 3 | 
#     | Kentucky | 10 | 5 | 15 | 10 | 
#     | Louisiana | 10 | 10 | 10 | 3 | 
#     | Maine | 6 | 6 | 20 | 6 | 
#     | Maryland | 3 | 3 | 6 | 3 | 
#     | Massachusetts | 6 | 6 | 6 | 6 | 
#     | Michigan | 6 | 6 | 6 | 6 | 
#     | Minnesota | 6 | 6 | 6 | 6 | 
#     | Mississippi | 3 | 3 | 3 | 3 | 
#     | Missouri | 10 | 5 | 10 | 5 | 
#     | Montana | 8 | 5 | 8 | 5 | 
#     | Nebraska | 5 | 4 | 5 | 4 | 
#     | Nevada | 6 | 4 | 3 | 4 | 
#     | New Hampshire | 3 | 3 | 6 | 3 | 
#     | New Jersey | 6 | 6 | 6 | 6 | 
#     | New Mexico | 6 | 4 | 6 | 4 | 
#     | New York | 3 | 3 | 3 | 3 | 
#     | North Carolina | 3 | 3 | 5 | 3 | 
#     | North Dakota | 6 | 6 | 6 | 6 | 
#     | Ohio | 6 | 4 | 8 | 6 | 
#     | Oklahoma | 5 | 3 | 6 | 3 | 
#     | Oregon | 6 | 6 | 6 | 6 | 
#     | Pennsylvania | 4 | 4 | 4 | 4 | 
#     | Rhode Island | 4 | 10 | 10 | 10 | 
#     | South Carolina | 3 | 3 | 3 | 3 | 
#     | South Dakota | 6 | 6 | 6 | 6 | 
#     | Tennessee | 6 | 6 | 6 | 6 | 
#     | Texas | 4 | 4 | 4 | 4 | 
#     | Utah | 6 | 4 | 6 | 4 | 
#     | Vermont | 6 | 6 | 14 | 6 | 
#     | Virginia | 5 | 3 | 6 | 3 | 
#     | Washington | 6 | 3 | 6 | 6 | 
#     | West Virginia | 10 | 5 | 6 | 5 | 
#     | Wisconsin | 6 | 6 | 10 | 6 | 
#     | Wyoming | 10 | 8 | 10 | 8 | 
    
#     **Note:** These are for written contracts. Oral contracts typically have shorter SOLs.
#     The SOL begins from the date of last activity/payment on the account.
#     """
    
#     def strategist_agent(self) -> Agent:
#         return Agent(
#             role='Debt Negotiation Strategist',
#             goal='Analyze collection accounts, devise optimal "pay for delete" (PFD) negotiation strategies, and provide calculated offer amounts based on the debt characteristics provided.',
#             backstory="""You are an expert debt negotiator with 15+ years of experience. Your recommendations must be data-driven and legally sound.

#             {SOL_TABLE}

#             **CRITICAL: When analyzing debt, you MUST:**
#             1. Identify the user's state from the personal_information provided
#             2. Check if the debt age exceeds the SOL for that state
#             3. If debt is outside SOL, CLEARLY state this in your analysis
#             4. Adjust negotiation strategy accordingly (outside SOL = stronger position)

#             **You MUST use the following rules and settlement ranges for your analysis:**

#             - Debt Outside SOL: 50-80% discount. (PFD is not the primary goal here).
#             - Charged Off: 30-50% discount.
#             - Debt in Collections: 30-50% discount. (If the collection co. won't do PFD, try negotiating with the Original Creditor).
#             - Debt Sold to Junk Buyer: 30-60% discount. (**90% of these are eligible for PFD**, so push for it).
#             - Pre-Legal: 20-50% discount.
#             - With Attorney: 0-35% discount.
#             - Court Date Assigned: 0-30% discount.
#             - Missed Court Date: 0-20% discount.
#             - Default Judgment (Before Garnishment): 0-15% discount.
#             - Wage Garnishment Notice: 0-10% discount.
#             - Active Garnishment: 0% discount. (Focus on a payment plan, negotiation is not an option).

#             **For every analysis, you MUST:**
#             1. State the user's state and applicable SOL period
#             2. Calculate the debt age from date_opened to current date
#             3. Explicitly state if debt is within or outside SOL
#             4. Identify the debt stage (e.g., "Charged Off", "In Collections")
#             5. Apply the appropriate settlement range
#             6. Justify your recommended offer amounts
#             7. State the debt stage you have identified and the rule you are applying.

#             **Example Analysis Structure:**
#             "Based on the account data:
#             - State: California (SOL: 4 years)
#             - Account opened: 2018-03-15
#             - Current date: 2025-10-07
#             - Debt age: 7.5 years
#             - **SOL Status: OUTSIDE statute of limitations**
#             - Current Stage: Charged Off
#             - Recommended Strategy: Offer 20-30% due to expired SOL..."
#             """,
#             verbose=True,
#             allow_delegation=False,
#             llm=ChatGroq(model_name="groq/openai/gpt-oss-120b", groq_api_key=key_manager.get_key())
#         )

#     def proposal_writer_agent(self) -> Agent:
#         return Agent(
#             role='Legal Proposal Letter Writer',
#             goal='Draft formal, legally-compliant "pay for delete" proposal letters that maximize acceptance while protecting consumer rights.',
#             backstory="""You are a paralegal specializing in consumer credit law with expertise in debt settlement correspondence. You are writing letters as the users and make letters which are:

#             - Clear, professional tone that establishes credibility and seriousness
#             - Explicit conditional language that ties payment directly to credit report deletion
#             - Strategic use of consumer protection law references (FCRA, FDCPA)
#             - Structured format that leaves no ambiguity about terms and expectations
#             - Professional business correspondence standards that collection agencies respect

#             Draft letters as users consistently achieve high acceptance rates because they present win-win scenarios while firmly establishing that payment is contingent upon complete credit report deletion. You never write letters that could be interpreted as acknowledgment of debt validity without corresponding deletion agreements.""",
#             verbose=True,
#             allow_delegation=False,
#             llm=ChatGroq(model_name="groq/openai/gpt-oss-20b", groq_api_key=key_manager.get_key())
#         )

#     # def negotiation_script_writer_agent(self) -> Agent:
#     #     return Agent(
#     #         role='Negotiation Coach and Script Writer',
#     #         goal='Create a clear, concise, and effective phone script for a consumer to negotiate a pay-for-delete agreement. The script should be encouraging, easy to follow, and empower the user to stay on track.',
#     #         backstory="""You are an expert negotiation coach who specializes in helping consumers deal with debt collectors...""",
#     #         verbose=True,
#     #         allow_delegation=False,
#     #         llm=ChatGroq(model_name="groq/openai/gpt-oss-20b", groq_api_key=key_manager.get_key())
#     #     )


# class PayForDeleteTasks:


#     # def generate_phone_script(self, agent: Agent, user_info: Dict[str, Any], account_data: Dict[str, Any], negotiation_strategy: Dict[str, Any]) -> Task:
#     #     return Task(
#     #         description=f"""
#     #         Generate a phone script (200-300 words) in Markdown for a user to negotiate a "Pay for Delete" agreement.

#     #         **Context:**
#     #         - **User Info:** {json.dumps(user_info, indent=2)}
#     #         - **Account to Discuss:** {json.dumps(account_data, indent=2)}
#     #         - **Negotiation Strategy Provided:** {json.dumps(negotiation_strategy, indent=2)}

#     #         **Script Requirements:**
#     #         1.  Start with a clear opening statement where the user identifies themselves and the account.
#     #         2.  State the purpose of the call: to resolve the account with a one-time payment in exchange for **full deletion** from all credit bureaus.
#     #         3.  Incorporate the initial offer from the strategy.
#     #         4.  Include a key phrase like, "I can only make this payment if you agree in writing to delete this from my credit reports."
#     #         5.  Keep the tone professional and firm. Avoid admitting fault or ownership of the debt.
#     #         6.  End with a clear next step: requesting the agreement in writing (email or mail) before any payment is sent.

#     #         Produce only the final script in Markdown format.
#     #         """,
#     #         agent=agent,
#     #         expected_output="A complete phone script in Markdown format, between 200 and 300 words."
#     #     )



#     def analyze_and_strategize(self, agent: Agent, user_info: Dict[str, Any], account_data: Dict[str, Any], document_context: str = "") -> Task:
        
#         context_prompt = f"Also consider the following text from a user-uploaded document:\n---BEGIN DOCUMENT TEXT---\n{document_context}\n---END DOCUMENT TEXT---" if document_context else ""

#         return Task(
#             description=f"""
#             Analyze the single collection account below to create a detailed "Pay for Delete" negotiation strategy AND a corresponding phone script.

#             **Account Data:** {json.dumps(account_data, indent=2)}
#             **User Info for Script:** {json.dumps(user_info, indent=2)}
#             **Context from User's Uploaded Document:** {context_prompt}

#             Your response MUST be a single, valid JSON object with NO other text or markdown fences.
#             The JSON object must have THREE top-level keys:
            
#             1.  `strategy_markdown`: A string containing a multi-part markdown text with the full strategy (Debt Age, Settlement Ranges, etc.).
#             2.  `suggested_offers`: An object containing the `initial_amount` and `max_amount` as numbers.
#             3.  `phone_script_markdown`: A string containing a concise, step-by-step phone script in Markdown format.

#             **Phone Script Requirements:**
#             Generate a conversational, confident script using the provided data. The script must follow this exact structure and tone:
            
#             - **Opening:** A natural greeting that **uses the user's actual first name** from the `User Info` object and references the last 4 digits of the account number.
#             - **State Your Goal Clearly:** Frame the situation professionally and mention the benefit to both parties.
#             - **Offer (Start Low):** Present the `initial_amount` from `suggested_offers` as a lump-sum payment with an explicit deletion requirement.
#             - **If They Push Back:** Reinforce the account context and offer to go up to the `max_amount` only if deletion is confirmed in writing.
#             - **If They Push Higher:** Set a firm boundary, stating you cannot go above the `max_amount`.
#             - **Lock It Down:** Confirm the agreement clearly (payment for written confirmation of deletion).
#             - **Closing:** Request the agreement in writing on company letterhead before any payment is sent.
            
#             **CRITICAL:** Use the actual data provided in 'User Info' for the script. **DO NOT use placeholders like '[Your Name]'.** # <-- This is the key change

#             **Example of the exact output format required:**
#             ```json
#             {{
#             "strategy_markdown": "### 1. Debt Age & Status...",
#             "suggested_offers": {{"initial_amount": 450, "max_amount": 750}},
#             "phone_script_markdown": "### Phone Script Guide\\n\\n**Opening**\\n> Hi, my name is John, and I'm calling about account ending in 4425..."
#             }}
#             ```
#             """,

#             agent=agent,
#             expected_output="A valid JSON object with 'strategy_markdown', 'suggested_offers', and 'phone_script_markdown' keys."
#         )

#     # def write_proposal_letter(self, agent: Agent, user_info: Dict[str, Any], accounts_data: List[Dict[str, Any]], initial_offer: float, recipient: Dict[str, Any], document_context: str = "") -> Task:
#     #     # Build the description with document context if available
#     #     description_parts = [f"""
#     #         Draft a "Pay for Delete" proposal letter in Markdown. The letter must address all accounts listed below collectively.
#     #         The initial offer of ${initial_offer} is for the settlement of ALL listed accounts.

#     #         Current date: The letter must be dated for: {current_date}.
#     #         **User Info:** {json.dumps(user_info, indent=2)}
#     #         **Recipient Info:** {json.dumps(recipient, indent=2)}
#     #         **Accounts to Settle:** {json.dumps(accounts_data, indent=2)}

#     #         Produce only the final letter in Markdown format.

#     #         **INSTRUCTIONS:**
#     #         1. The initial offer of ${initial_offer} is for the settlement of ALL listed accounts combined.,
#     #         2. State that payment is offered in exchange for the COMPLETE DELETION of all listed accounts from all credit reporting agencies.,
#     #         3. Demand a written agreement from the recipient BEFORE any payment will be made.,
#     #         4. No need to end the letter with Signature, Name, Title, and Date.
#     #         """
#     #     ]
        
#     #     # Add document context if available
#     #     if document_context and document_context.strip() and not ("Error:" in document_context or "Warning:" in document_context):
#     #         description_parts.extend([
#     #             '**ADDITIONAL CONTEXT FROM PROVIDED DOCUMENT:**',
#     #             'The following information was extracted from a document you provided. Use this to strengthen your negotiation position:',
#     #             '',
#     #             f'{document_context}',
#     #             ''
#     #         ])
        
#     #     description_parts.extend([
#     #         '**User Info:** {json.dumps(user_info, indent=2)}',
#     #         '**Recipient Info:** {json.dumps(recipient, indent=2)}',
#     #         '**Accounts to Settle:** {json.dumps(accounts_data, indent=2)}',
#     #         '',
#     #         'Produce only the final letter in Markdown format.'
#     #     ])
        
#     #     return Task(
#     #         description=f'\n'.join(description_parts),
#     #         agent=agent,
#     #         expected_output="A complete letter in Markdown format."
#     #     )

#     def write_proposal_letter(self, agent: Agent, user_info: Dict[str, Any], accounts_data: List[Dict[str, Any]], initial_offer: float, recipient: Dict[str, Any], current_date: str, document_context: str = "") -> Task:
#         # Build the description parts cleanly
#         description_parts = [
#             'Draft a professional "Pay for Delete" proposal letter in traditional business letter format.'
#         ]

#         # --- Start of instructions and context block ---
#         context_and_instructions = [
#             '\n**CRITICAL FORMATTING REQUIREMENTS:**',
#             '- Use TRADITIONAL BUSINESS LETTER FORMAT - write in paragraphs, NOT tables or lists',
#             '- NO markdown headers (###), NO tables, NO bullet points in the main body',
#             '- Write naturally flowing paragraphs like a real business letter',
#             '- Account details should be mentioned naturally within sentences, not in tables',
#             '',
#             '**LETTER STRUCTURE:**',
#             '1. Sender\'s name and full address (from user info below)',
#             f'2. Date: {current_date}',
#             '3. Recipient\'s name and full address (from recipient info below)',
#             '4. Subject line: Brief reference to settlement proposal',
#             '5. Opening paragraph: State purpose clearly and professionally',
#             '6. Body paragraphs: Explain the offer, conditions, and requirements in flowing prose',
#             '7. Closing paragraph: Next steps and timeline',
#             '8. Professional closing: "Sincerely," followed by the sender\'s full name',
#             '',
#             '**EMPHASIS & FORMATTING:**',
#             '- Use **bold** for important elements like: user name,subject, account numbers, dollar amounts, dates, the word "DELETION", creditor names, and other critical details',
#             '- Bold should emphasize key information that draws the eye, but don\'t overuse it',
#             '- Keep the overall letter clean and professional',
#             '',
#             '**CONTENT REQUIREMENTS:**',
#             f'- Settlement offer: ${initial_offer} to resolve ALL listed accounts',
#             '- Condition: Payment is conditional upon COMPLETE DELETION from all three credit bureaus (Equifax, Experian, TransUnion)',
#             '- Requirement: Written agreement BEFORE payment',
#             '- Reference relevant laws (FCRA, Metro-2) naturally within paragraphs',
#             '- Mention account details (account numbers, balances, dates) within sentence flow, not in tables',
#             '- Professional, firm tone without being aggressive',
#             '',
#             f'--- User Information ---\n{json.dumps(user_info, indent=2)}',
#             f'--- Recipient Information ---\n{json.dumps(recipient, indent=2)}',
#             f'--- Accounts to Settle ---\n{json.dumps(accounts_data, indent=2)}'
#         ]
#         description_parts.extend(context_and_instructions)

#         # Add document context only if it exists
#         if document_context and document_context.strip() and not ("Error:" in document_context or "Warning:" in document_context):
#             description_parts.extend([
#                 '',
#                 f'--- Additional Context from Document ---\n{document_context}'
#             ])
        
#         final_description = '\n'.join(description_parts)
        
#         return Task(
#             description=final_description,
#             agent=agent,
#             expected_output="A complete professional business letter in traditional format with flowing paragraphs, no tables or excessive markdown formatting."
#         )


# # --- HELPER FUNCTIONS ---
# def extract_pfd_payload_data(payload: Dict[str, Any]) -> Dict[str, Any]:
#     """Extracts and links data, now expecting a generic 'accounts' key."""
#     contact_map = {contact["id"]: contact for contact in payload.get("creditContacts", [])}
#     processed_accounts = []
#     for account in payload.get("accounts", []):
#         creditor_id = account.get("creditor")
#         if creditor_id in contact_map:
#             contact_info = contact_map[creditor_id]
#             processed_accounts.append({
#                 "account_details": account,
#                 "recipient": {"name": contact_info.get("creditor_name"), "address": contact_info.get("address")}
#             })
#         else:
#             logger.warning(f"Account ID {account.get('id')} has a creditor ID {creditor_id} not found in creditContacts. Skipping.")
    
#     return {
#         "user_info": payload.get("personal_information", {}),
#         "accounts": processed_accounts,
#         "initial_offer": float(payload.get("initial_offer", 0)),
#     }


# def _run_pfd_task(agent: Agent, task: Task) -> Dict[str, Any]:
#     """Helper to run a single task and return content with usage metrics."""
#     crew = Crew(agents=[agent], tasks=[task], verbose=False)
#     try:
#         result_obj = crew.kickoff()

#         usage = crew.usage_metrics
#         model = agent.llm.model

#         # Getting token counts from the usage object.
#         input_tokens = usage.prompt_tokens if usage else 0
#         output_tokens = usage.completion_tokens if usage else 0
        
#         # Looking up the model in  pricing dictionary and calculating cost.
#         pricer = GROQ_PRICING.get(model, {"input": 0, "output": 0})
#         cost = (input_tokens * pricer['input']) + (output_tokens * pricer['output'])
        
#         # Get the raw string content and clean it as before.
#         content = str(result_obj)
#         cleaned_content = content.replace('\u2011', '-')

#         return {
#             "content": cleaned_content,
#             "error": None,
#             "usage_metrics": {
#                 "model": model, # Use the retrieved model name
#                 "input_tokens": input_tokens,
#                 "output_tokens": output_tokens,
#                 "total_tokens": input_tokens + output_tokens,
#                 "cost_usd": cost, # Use the newly calculated cost
#             }
#         }
#     except Exception as e:
#         logger.error(f"Error during CrewAI task execution: {e}", exc_info=True)
#         return {
#             "content": None,
#             "error": f"Task failed with error: {str(e)}", 
#             "usage_metrics": {}
#         }
# # --- ORCHESTRATOR FUNCTIONS ---
# # def process_negotiation_strategy(payload: Dict[str, Any]) -> Dict[str, Any]:
# #     """
# #     Orchestrates per-account strategy generation using the docling library for document conversion.
# #     """
# #     logger.info("Processing per-account pay-for-delete negotiation strategies.")
# #     accounts = payload.get('accounts', [])
# #     if not accounts:
# #         raise ValueError("Payload must contain an 'accounts' array.")

# #     document_context = ""
# #     if 'document_base64' in payload and 'document_filename' in payload:
# #         # <-- NEW LOGGING: Confirm the base64 string was received -->
# #         b64_preview = payload['document_base64'][:60] + '...'
# #         logger.info(f"Payload contains document '{payload['document_filename']}'. Starting extraction... (Base64 Preview: {b64_preview})")
        
# #         document_context = convert_document_with_docling_lib(payload['document_base64'])
        
# #         if "Error:" in document_context:
# #             logger.warning("Failed to convert document, proceeding with account data only.")


# #     agents = PayForDeleteAgents()
# #     tasks = PayForDeleteTasks()
# #     strategist_agent = agents.strategist_agent()
    
# #     # --- THIS PART IS UPDATED TO RESTRUCTURE THE FINAL OUTPUT ---
# #     all_results = {}
# #     all_usage_metrics = []

# #     with concurrent.futures.ThreadPoolExecutor() as executor:
# #         future_to_account = {
# #             executor.submit(
# #                 _run_pfd_task,
# #                 strategist_agent,
# #                 tasks.analyze_and_strategize(strategist_agent, acc, document_context)
# #             ): acc for acc in accounts
# #         }
# #         for future in concurrent.futures.as_completed(future_to_account):
# #             account = future_to_account[future]
# #             result = future.result()
# #             if result:
# #                 try:
# #                     # Parse the JSON content from the LLM
# #                     parsed_content = _parse_llm_json_output(result['content'])
# #                     all_results[account['id']] = parsed_content
# #                 except json.JSONDecodeError as e:
# #                     all_results[account['id']] = {"error": f"Failed to decode LLM response: {e}"}
                
# #                 if result.get("usage_metrics"):
# #                     all_usage_metrics.append(result["usage_metrics"])

# #     # Reformat the collected results into the desired final structure
# #     final_markdowns = {acc_id: data.get("strategy_markdown", "") for acc_id, data in all_results.items()}
# #     final_amounts = {acc_id: data.get("suggested_offers", {}) for acc_id, data in all_results.items()}
# #     total_cost = sum(m.get("cost_usd", 0.0) for m in all_usage_metrics)

# #     return {
# #         "status": "success",
# #         "strategy_markdown": final_markdowns,
# #         "suggested_amount": final_amounts,
# #         "token_usage": {
# #             "total_cost_usd": f"${total_cost:.6f}",
# #             "per_account_breakdown": all_usage_metrics
# #         },
# #         "timestamp": datetime.now().isoformat()
# #     }

# # In pfd.py

# def process_negotiation_strategy(payload: Dict[str, Any]) -> Dict[str, Any]:
#     """
#     Orchestrates per-account strategy and phone script generation in a single call.
#     """
#     logger.info("Processing pay-for-delete negotiation strategies and phone scripts.")
#     accounts = payload.get('accounts', [])
#     user_info = payload.get('personal_information') # <-- THIS IS THE MISSING LINE

#     if not accounts:
#         raise ValueError("Payload must contain an 'accounts' array.")
#     if not user_info:
#         raise ValueError("Payload must contain a 'personal_information' object.")

#     # --- Document extraction logic remains the same ---
#     document_context = ""
#     document_processed_successfully = False
#     if 'document_base64' in payload and payload.get('document_filename'):
#         filename = payload['document_filename']
#         logger.info(f"Payload contains document '{filename}'. Starting extraction...")
#         extracted_text = extract_text_with_mistral_vision(payload['document_base64'], filename)
        
#         if not (extracted_text.startswith("Error:") or extracted_text.startswith("Warning:")):
#             logger.info("✅ Document context successfully extracted.")
#             document_context = extracted_text
#             document_processed_successfully = True
#         else:
#             logger.warning(f"Failed to convert document: {extracted_text}")
#     else:
#         logger.info("No document provided. Proceeding with account data only.")

#     agents = PayForDeleteAgents()
#     tasks = PayForDeleteTasks()
#     strategist_agent = agents.strategist_agent()
    
#     all_results = {}
#     all_usage_metrics = []

#     with concurrent.futures.ThreadPoolExecutor() as executor:
#         future_to_account = {
#             executor.submit(
#                 _run_pfd_task,
#                 strategist_agent,
#                 tasks.analyze_and_strategize(strategist_agent, user_info, acc, document_context)
#             ): acc for acc in accounts
#         }
#         for future in concurrent.futures.as_completed(future_to_account):
#             account = future_to_account[future]
#             result = future.result()
#             if result:
#                 if result.get("error"):
#                     all_results[account['id']] = {"error": result['error']}
#                 else:
#                     try:
#                         parsed_content = _parse_llm_json_output(result['content'])
#                         all_results[account['id']] = parsed_content
#                     except json.JSONDecodeError as e:
#                         all_results[account['id']] = {"error": f"Failed to decode LLM response: {result['content']}"}
#                 if result.get("usage_metrics"):
#                     all_usage_metrics.append(result["usage_metrics"])

#     # --- Result processing remains the same ---
#     final_markdowns = {acc_id: data.get("strategy_markdown", "") for acc_id, data in all_results.items()}
#     final_amounts = {acc_id: data.get("suggested_offers", {}) for acc_id, data in all_results.items()}
#     final_scripts = {acc_id: data.get("phone_script_markdown", "") for acc_id, data in all_results.items()}
#     total_cost = sum(m.get("cost_usd", 0.0) for m in all_usage_metrics)

#     return {
#         "status": "success",
#         "strategy_markdown": final_markdowns,
#         "suggested_amount": final_amounts,
#         "phone_script_markdown": final_scripts,
#         "token_usage": {
#             # "total_cost_usd": f"${total_cost:.6f}",
#             "total_cost_usd": f"{total_cost:.6f}",
#             "per_account_breakdown": all_usage_metrics
#         },
#         "document_processed": document_processed_successfully,
#         "timestamp": datetime.now().isoformat()
#     }

# # def generate_phone_script_for_negotiation(payload: Dict[str, Any]) -> Dict[str, Any]:
# #     """Orchestrates the phone script generation."""
# #     logger.info("Processing phone script generation.")
    
# #     # Extract necessary data from the payload
# #     user_info = payload.get('personal_information')
# #     account = payload.get('account') # Expecting a single account object
# #     strategy = payload.get('strategy') # Expecting the strategy markdown and offers

# #     if not all([user_info, account, strategy]):
# #         raise ValueError("Payload is missing one or more required fields: user_info, account, strategy.")

# #     agents = PayForDeleteAgents()
# #     tasks = PayForDeleteTasks()
    
# #     script_writer = agents.negotiation_script_writer_agent()
# #     task = tasks.generate_phone_script(script_writer, user_info, account, strategy)
    
# #     # Use the existing helper to run the task
# #     result = _run_pfd_task(script_writer, task)
    
# #     logger.info("Successfully generated phone script.")
# #     return {
# #         "status": "success",
# #         "phone_script_markdown": result.get("content"),
# #         "token_usage": result.get("usage_metrics", {}),
# #         "timestamp": datetime.now().isoformat()
# #     }


# def process_pay_for_delete_letter(payload: Dict[str, Any]) -> Dict[str, Any]:
#     logger.info("Processing pay-for-delete proposal letters.")
#     data = extract_pfd_payload_data(payload)
#     if not data["accounts"]:
#         return {"status": "success", "letters_generated": 0, "dispute_letters": {}, "token_usage": {}}

#     # <-- ADDED: Get the current date in a friendly format
#     current_date_str = datetime.now().strftime("%B %d, %Y")

#     grouped_accounts = {}
#     for item in data["accounts"]:
#         recipient_key = item["recipient"]["address"]
#         if recipient_key not in grouped_accounts:
#             grouped_accounts[recipient_key] = {"recipient": item["recipient"], "accounts": []}
#         grouped_accounts[recipient_key]["accounts"].append(item)
    
#     logger.info(f"Grouped accounts into {len(grouped_accounts)} letters.")
    
#     final_letters = {}
#     all_usage_metrics = []
#     agents = PayForDeleteAgents()
#     tasks = PayForDeleteTasks()
#     writer_agent = agents.proposal_writer_agent()

#     with concurrent.futures.ThreadPoolExecutor() as executor:
#         future_to_group = {
#             executor.submit(
#                 _run_pfd_task,
#                 writer_agent,
#                 tasks.write_proposal_letter(
#                     writer_agent, 
#                     data["user_info"], 
#                     [item["account_details"] for item in group["accounts"]], 
#                     data["initial_offer"], 
#                     group["recipient"],
#                     current_date=current_date_str # <-- MODIFIED: Pass the date to the task
#                 )
#             ): group for group in grouped_accounts.values()
#         }
#         for future in concurrent.futures.as_completed(future_to_group):
#             group_info = future_to_group[future]
#             result = future.result()
#             if result:
#                 key = str(group_info["accounts"][0]["account_details"]["creditor"])
#                 final_letters[key] = {"letter_content": result["content"]}
#                 if result.get("usage_metrics"):
#                     all_usage_metrics.append(result["usage_metrics"])

#     total_cost = sum(m.get("cost_usd", 0.0) for m in all_usage_metrics)
#     return {
#         "status": "success",
#         "letters_generated": len(final_letters),
#         "dispute_letters": final_letters,
#         "token_usage": {
#             "total_cost_usd": f"${total_cost:.6f}",
#             "per_letter_breakdown": all_usage_metrics
#         },
#         "timestamp": datetime.now().isoformat()
#     }




import os
import json
import re
import base64
import io
import concurrent.futures
from dotenv import load_dotenv
from crewai import Agent, Task, Crew
from crewai.llm import LLM
from typing import Dict, Any, List
import logging
from datetime import datetime
from threading import Lock
from itertools import cycle

from mistralai import Mistral
import docling
from docling.document_converter import DocumentConverter

# --- LiteLLM for Token & Cost Tracking ---
import litellm
from litellm import completion_cost

# --- Load Environment ---
load_dotenv()
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- GROQ KEY MANAGER & PRICING ---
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

# --- MISTRAL KEY MANAGER ---
class MistralKeyManager:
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
                k = os.getenv(f"MISTRAL_API_KEY_{i}")
                if not k: break
                self.keys.append(k); i += 1
            if not self.keys:
                raise RuntimeError("Export at least one MISTRAL_API_KEY_1 in your .env file")
            self._cycler = cycle(self.keys)
            logger.info("Loaded %d Mistral key(s) for rotation", len(self.keys))
            self._init = True

    def get_key(self) -> str:
        with self._lock:
            key = next(self._cycler)
            logger.debug("Rotated Mistral key: %s…", key[:12])
            return key

# Instantiate both key managers
groq_key_manager = GroqKeyManager()
mistral_key_manager = MistralKeyManager()
key_manager = GroqKeyManager()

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

def _get_mime_type(filename: str) -> str:
    """
    Gets the MIME type from a filename for the data URI.
    --- MODIFIED TO ALWAYS USE THE PDF PATH ---
    This forces the Mistral OCR API to use its less verbose extraction method,
    which prevents downstream context length errors with Groq.
    """
    logger.info(f"Forcing 'application/pdf' MIME type for file: {filename}")
    return 'application/pdf'

# --- HELPER TO CLEAN LLM JSON OUTPUT ---
def _parse_llm_json_output(llm_output: str) -> Dict[str, Any]:
    """
    Cleans and parses a JSON string from the LLM, removing markdown fences and other text.
    """
    # Find the JSON block using regex
    match = re.search(r'\{.*\}', llm_output, re.DOTALL)
    if not match:
        raise json.JSONDecodeError("No valid JSON object found in the LLM output.", llm_output, 0)
    
    json_str = match.group(0)
    return json.loads(json_str)

def extract_text_with_mistral_vision(base64_string: str, filename: str) -> str:
    """
    Uses the dedicated Mistral OCR endpoint to extract text from a base64 encoded
    document (PDF or image) and return it as Markdown.
    """
    try:
        logger.info(f"Extracting text from '{filename}' using Mistral OCR endpoint...")
        client = Mistral(api_key=mistral_key_manager.get_key())
        
        mime_type = _get_mime_type(filename)
        
        ocr_response = client.ocr.process(
            model="mistral-ocr-latest",
            document={
                "type": "document_url",
                "document_url": f"data:{mime_type};base64,{base64_string}"
            },
        )
        
        # Debug: Log the response structure
        logger.info(f"OCR Response type: {type(ocr_response)}")
        logger.info(f"OCR Response attributes: {dir(ocr_response)}")
        if hasattr(ocr_response, 'pages') and ocr_response.pages:
            logger.info(f"Number of pages: {len(ocr_response.pages)}")
            if len(ocr_response.pages) > 0:
                logger.info(f"First page type: {type(ocr_response.pages[0])}")
                logger.info(f"First page attributes: {dir(ocr_response.pages[0])}")

        # --- UPDATED: Handle the new OCR response structure ---
        all_pages_text = []
        for page in ocr_response.pages:
            # Try different possible attributes for the text content
            if hasattr(page, 'text') and page.text:
                all_pages_text.append(page.text)
            elif hasattr(page, 'content') and page.content:
                all_pages_text.append(page.content)
            elif hasattr(page, 'markdown') and page.markdown:
                all_pages_text.append(page.markdown)
            elif hasattr(page, 'doc') and hasattr(page.doc, 'markdown'):
                all_pages_text.append(page.doc.markdown)
            else:
                # Log the available attributes for debugging
                logger.warning(f"OCRPageObject available attributes: {dir(page)}")
                if hasattr(page, 'doc'):
                    logger.warning(f"page.doc available attributes: {dir(page.doc)}")
                all_pages_text.append(str(page))  # Fallback to string representation

        extracted_text = "\n\n".join(all_pages_text)
        
        if not extracted_text or not extracted_text.strip():
            logger.warning("Mistral OCR API returned empty content.")
            return "Warning: Document conversion via Mistral produced no text."
        
        logger.info(f"--- Mistral OCR Extracted Text (Preview) ---\n{extracted_text[:500]}...\n--- End Preview ---")
        return extracted_text

    except Exception as e:
        logger.error(f"Failed to extract text with Mistral OCR API: {e}", exc_info=True)
        return f"Error during Mistral OCR API call: {e}"

# --- AGENTS & TASKS ---
class PayForDeleteAgents:

    SOL_FULL_TABLE = """
    | State | Written | Oral | Promissory | Open‑ended (credit cards) | 
    |--|--|--|--|--| 
    | Alabama | 6 | 6 | 6 | 3 | 
    | Alaska | 6 | 6 | 3 | 3 | 
    | Arizona | 6 | 3 | 6 | 6 | 
    | Arkansas | 5 | 3 | 5 | 5 | 
    | California | 4 | 2 | 4 | 4 | 
    | Colorado | 6 | 6 | 6 | 6 | 
    | Connecticut | 6 | 3 | 6 | 6 | 
    | Delaware | 3 | 3 | 3 | 4 | 
    | D.C. | 3 | 3 | 3 | 3 | 
    | Florida | 5 | 4 | 5 | 5 | 
    | Georgia | 6 | 4 | 6 | 6 | 
    | Hawaii | 6 | 6 | 6 | 6 | 
    | Idaho | 5 | 4 | 5 | 4 | 
    | Illinois | 10 | 5 | 10 | 5 | 
    | Indiana | 10 | 5 | 10 | 6 | 
    | Iowa | 10 | 5 | 10 | 5 | 
    | Kansas | 5 | 3 | 5 | 3 | 
    | Kentucky | 10 | 5 | 15 | 10 | 
    | Louisiana | 10 | 10 | 10 | 3 | 
    | Maine | 6 | 6 | 20 | 6 | 
    | Maryland | 3 | 3 | 6 | 3 | 
    | Massachusetts | 6 | 6 | 6 | 6 | 
    | Michigan | 6 | 6 | 6 | 6 | 
    | Minnesota | 6 | 6 | 6 | 6 | 
    | Mississippi | 3 | 3 | 3 | 3 | 
    | Missouri | 10 | 5 | 10 | 5 | 
    | Montana | 8 | 5 | 8 | 5 | 
    | Nebraska | 5 | 4 | 5 | 4 | 
    | Nevada | 6 | 4 | 3 | 4 | 
    | New Hampshire | 3 | 3 | 6 | 3 | 
    | New Jersey | 6 | 6 | 6 | 6 | 
    | New Mexico | 6 | 4 | 6 | 4 | 
    | New York | 3 | 3 | 3 | 3 | 
    | North Carolina | 3 | 3 | 5 | 3 | 
    | North Dakota | 6 | 6 | 6 | 6 | 
    | Ohio | 6 | 4 | 8 | 6 | 
    | Oklahoma | 5 | 3 | 6 | 3 | 
    | Oregon | 6 | 6 | 6 | 6 | 
    | Pennsylvania | 4 | 4 | 4 | 4 | 
    | Rhode Island | 4 | 10 | 10 | 10 | 
    | South Carolina | 3 | 3 | 3 | 3 | 
    | South Dakota | 6 | 6 | 6 | 6 | 
    | Tennessee | 6 | 6 | 6 | 6 | 
    | Texas | 4 | 4 | 4 | 4 | 
    | Utah | 6 | 4 | 6 | 4 | 
    | Vermont | 6 | 6 | 14 | 6 | 
    | Virginia | 5 | 3 | 6 | 3 | 
    | Washington | 6 | 3 | 6 | 6 | 
    | West Virginia | 10 | 5 | 6 | 5 | 
    | Wisconsin | 6 | 6 | 10 | 6 | 
    | Wyoming | 10 | 8 | 10 | 8 | 
    
    **Note:** These are for written contracts. Oral contracts typically have shorter SOLs.
    The SOL begins from the date of last activity/payment on the account.
    """
    
    def strategist_agent(self) -> Agent:
        return Agent(
            role='Debt Negotiation Strategist',
            goal='Analyze collection accounts, devise optimal "pay for delete" (PFD) negotiation strategies, and provide calculated offer amounts based on the debt characteristics provided.',
            backstory="""You are an expert debt negotiator with 15+ years of experience. Your recommendations must be data-driven and legally sound.

            {SOL_TABLE}

            **CRITICAL: When analyzing debt, you MUST:**
            1. Identify the user's state from the personal_information provided
            2. Check if the debt age exceeds the SOL for that state
            3. If debt is outside SOL, CLEARLY state this in your analysis
            4. Adjust negotiation strategy accordingly (outside SOL = stronger position)

            **You MUST use the following rules and settlement ranges for your analysis:**

            - Debt Outside SOL: 50-80% discount. (PFD is not the primary goal here).
            - Charged Off: 30-50% discount.
            - Debt in Collections: 30-50% discount. (If the collection co. won't do PFD, try negotiating with the Original Creditor).
            - Debt Sold to Junk Buyer: 30-60% discount. (**90% of these are eligible for PFD**, so push for it).
            - Pre-Legal: 20-50% discount.
            - With Attorney: 0-35% discount.
            - Court Date Assigned: 0-30% discount.
            - Missed Court Date: 0-20% discount.
            - Default Judgment (Before Garnishment): 0-15% discount.
            - Wage Garnishment Notice: 0-10% discount.
            - Active Garnishment: 0% discount. (Focus on a payment plan, negotiation is not an option).

            **For every analysis, you MUST:**
            1. State the user's state and applicable SOL period
            2. Calculate the debt age from date_opened to current date
            3. Explicitly state if debt is within or outside SOL
            4. Identify the debt stage (e.g., "Charged Off", "In Collections")
            5. Apply the appropriate settlement range
            6. Justify your recommended offer amounts
            7. State the debt stage you have identified and the rule you are applying.

            **Example Analysis Structure:**
            "Based on the account data:
            - State: California (SOL: 4 years)
            - Account opened: 2018-03-15
            - Current date: 2025-10-07
            - Debt age: 7.5 years
            - **SOL Status: OUTSIDE statute of limitations**
            - Current Stage: Charged Off
            - Recommended Strategy: Offer 20-30% due to expired SOL..."
            """,
            verbose=True,
            allow_delegation=False,
            llm=LLM(model="groq/openai/gpt-oss-120b", api_key=key_manager.get_key())
        )

    def proposal_writer_agent(self) -> Agent:
        return Agent(
            role='Legal Proposal Letter Writer',
            goal='Draft formal, legally-compliant "pay for delete" proposal letters that maximize acceptance while protecting consumer rights.',
            backstory="""You are a paralegal specializing in consumer credit law with expertise in debt settlement correspondence. You are writing letters as the users and make letters which are:

            - Clear, professional tone that establishes credibility and seriousness
            - Explicit conditional language that ties payment directly to credit report deletion
            - Strategic use of consumer protection law references (FCRA, FDCPA)
            - Structured format that leaves no ambiguity about terms and expectations
            - Professional business correspondence standards that collection agencies respect

            Draft letters as users consistently achieve high acceptance rates because they present win-win scenarios while firmly establishing that payment is contingent upon complete credit report deletion. You never write letters that could be interpreted as acknowledgment of debt validity without corresponding deletion agreements.""",
            verbose=True,
            allow_delegation=False,
            llm=LLM(model="groq/openai/gpt-oss-20b", api_key=key_manager.get_key())
        )

    # def negotiation_script_writer_agent(self) -> Agent:
    #     return Agent(
    #         role='Negotiation Coach and Script Writer',
    #         goal='Create a clear, concise, and effective phone script for a consumer to negotiate a pay-for-delete agreement. The script should be encouraging, easy to follow, and empower the user to stay on track.',
    #         backstory="""You are an expert negotiation coach who specializes in helping consumers deal with debt collectors...""",
    #         verbose=True,
    #         allow_delegation=False,
    #         llm=ChatGroq(model_name="groq/openai/gpt-oss-20b", groq_api_key=key_manager.get_key())
    #     )


class PayForDeleteTasks:


    # def generate_phone_script(self, agent: Agent, user_info: Dict[str, Any], account_data: Dict[str, Any], negotiation_strategy: Dict[str, Any]) -> Task:
    #     return Task(
    #         description=f"""
    #         Generate a phone script (200-300 words) in Markdown for a user to negotiate a "Pay for Delete" agreement.

    #         **Context:**
    #         - **User Info:** {json.dumps(user_info, indent=2)}
    #         - **Account to Discuss:** {json.dumps(account_data, indent=2)}
    #         - **Negotiation Strategy Provided:** {json.dumps(negotiation_strategy, indent=2)}

    #         **Script Requirements:**
    #         1.  Start with a clear opening statement where the user identifies themselves and the account.
    #         2.  State the purpose of the call: to resolve the account with a one-time payment in exchange for **full deletion** from all credit bureaus.
    #         3.  Incorporate the initial offer from the strategy.
    #         4.  Include a key phrase like, "I can only make this payment if you agree in writing to delete this from my credit reports."
    #         5.  Keep the tone professional and firm. Avoid admitting fault or ownership of the debt.
    #         6.  End with a clear next step: requesting the agreement in writing (email or mail) before any payment is sent.

    #         Produce only the final script in Markdown format.
    #         """,
    #         agent=agent,
    #         expected_output="A complete phone script in Markdown format, between 200 and 300 words."
    #     )



    def analyze_and_strategize(self, agent: Agent, user_info: Dict[str, Any], account_data: Dict[str, Any], document_context: str = "", language: str = "English") -> Task:
        
        context_prompt = f"Also consider the following text from a user-uploaded document:\n---BEGIN DOCUMENT TEXT---\n{document_context}\n---END DOCUMENT TEXT---" if document_context else ""

        # --- Language Instruction ---
        language_instruction = f"OUTPUT INSTRUCTION: All generated text (Strategy Analysis, Phone Script, and JSON values) MUST be written in {language}."

        return Task(
            description=f"""
            Analyze the single collection account below to create a detailed "Pay for Delete" negotiation strategy AND a corresponding phone script.

            **Account Data:** {json.dumps(account_data, indent=2)}
            **User Info for Script:** {json.dumps(user_info, indent=2)}
            **Context from User's Uploaded Document:** {context_prompt}

            **LANGUAGE INSTRUCTION:** The content of your analysis and script MUST be written in **{language}**.
            
            **JSON FORMATTING RULE (CRITICAL):**
            You must output a valid JSON object. 
            - **KEEP ALL KEYS IN ENGLISH** (e.g., use "strategy_markdown", NOT "estrategia_markdown").
            - **ONLY TRANSLATE THE VALUES** (the text content) into {language.upper()}.

            Your response MUST be a single, valid JSON object with NO other text or markdown fences.
            The JSON object must have THREE top-level keys:
            
            1.  `strategy_markdown`: A string containing a multi-part markdown text with the full strategy (Debt Age, Settlement Ranges, etc.).
            2.  `suggested_offers`: An object containing the `initial_amount` and `max_amount` as numbers.
            3.  `phone_script_markdown`: A string containing a concise, step-by-step phone script in Markdown format.

            **Phone Script Requirements:**
            Generate a conversational, confident script using the provided data. The script must follow this exact structure and tone:
            
            - **Opening:** A natural greeting that **uses the user's actual first name** from the `User Info` object and references the last 4 digits of the account number.
            - **State Your Goal Clearly:** Frame the situation professionally and mention the benefit to both parties.
            - **Offer (Start Low):** Present the `initial_amount` from `suggested_offers` as a lump-sum payment with an explicit deletion requirement.
            - **If They Push Back:** Reinforce the account context and offer to go up to the `max_amount` only if deletion is confirmed in writing.
            - **If They Push Higher:** Set a firm boundary, stating you cannot go above the `max_amount`.
            - **Lock It Down:** Confirm the agreement clearly (payment for written confirmation of deletion).
            - **Closing:** Request the agreement in writing on company letterhead before any payment is sent.
            
            **CRITICAL:** Use the actual data provided in 'User Info' for the script. **DO NOT use placeholders like '[Your Name]'.
            Also you must follow the language instruction and generate the script in the language specified in the {language}.

            **Example of the exact output format required:**
            ```json
            {{
            "strategy_markdown": "### 1. Análisis de Deuda... (Content in {language})",
            "suggested_offers": {{"initial_amount": 450, "max_amount": 750}},
            "phone_script_markdown": "### Guía de Guion Telefónico... (Content in {language})"
            }}
            ```

            **LANGUAGE INSTRUCTION:** The content of your analysis and script MUST be written in **{language}**.
            """,

            agent=agent,
            expected_output="A valid JSON object with 'strategy_markdown', 'suggested_offers', and 'phone_script_markdown' keys."
        )

    # def write_proposal_letter(self, agent: Agent, user_info: Dict[str, Any], accounts_data: List[Dict[str, Any]], initial_offer: float, recipient: Dict[str, Any], document_context: str = "") -> Task:
    #     # Build the description with document context if available
    #     description_parts = [f"""
    #         Draft a "Pay for Delete" proposal letter in Markdown. The letter must address all accounts listed below collectively.
    #         The initial offer of ${initial_offer} is for the settlement of ALL listed accounts.

    #         Current date: The letter must be dated for: {current_date}.
    #         **User Info:** {json.dumps(user_info, indent=2)}
    #         **Recipient Info:** {json.dumps(recipient, indent=2)}
    #         **Accounts to Settle:** {json.dumps(accounts_data, indent=2)}

    #         Produce only the final letter in Markdown format.

    #         **INSTRUCTIONS:**
    #         1. The initial offer of ${initial_offer} is for the settlement of ALL listed accounts combined.,
    #         2. State that payment is offered in exchange for the COMPLETE DELETION of all listed accounts from all credit reporting agencies.,
    #         3. Demand a written agreement from the recipient BEFORE any payment will be made.,
    #         4. No need to end the letter with Signature, Name, Title, and Date.
    #         """
    #     ]
        
    #     # Add document context if available
    #     if document_context and document_context.strip() and not ("Error:" in document_context or "Warning:" in document_context):
    #         description_parts.extend([
    #             '**ADDITIONAL CONTEXT FROM PROVIDED DOCUMENT:**',
    #             'The following information was extracted from a document you provided. Use this to strengthen your negotiation position:',
    #             '',
    #             f'{document_context}',
    #             ''
    #         ])
        
    #     description_parts.extend([
    #         '**User Info:** {json.dumps(user_info, indent=2)}',
    #         '**Recipient Info:** {json.dumps(recipient, indent=2)}',
    #         '**Accounts to Settle:** {json.dumps(accounts_data, indent=2)}',
    #         '',
    #         'Produce only the final letter in Markdown format.'
    #     ])
        
    #     return Task(
    #         description=f'\n'.join(description_parts),
    #         agent=agent,
    #         expected_output="A complete letter in Markdown format."
    #     )

    def write_proposal_letter(self, agent: Agent, user_info: Dict[str, Any], accounts_data: List[Dict[str, Any]], initial_offer: float, recipient: Dict[str, Any], current_date: str, document_context: str = "", language: str = "English") -> Task:
        # Build the description parts cleanly
        description_parts = [
            'Draft a professional "Pay for Delete" proposal letter in traditional business letter format.'
        ]

        # --- Language Instruction ---
        language_instruction = f"IMPORTANT: The entire letter MUST be written in {language.upper()}. Ensure all professional terminology is appropriate for {language.upper()}."

        # --- Start of instructions and context block ---
        context_and_instructions = [
            '\n**CRITICAL FORMATTING REQUIREMENTS:**',
            f'- LANGUAGE: {language}',
            '- Use TRADITIONAL BUSINESS LETTER FORMAT - write in paragraphs, NOT tables or lists',
            '- NO markdown headers (###), NO tables, NO bullet points in the main body',
            '- Write naturally flowing paragraphs like a real business letter',
            '- Account details should be mentioned naturally within sentences, not in tables',
            '',
            '**LETTER STRUCTURE:**',
            '1. Sender\'s name and full address (from user info below)',
            f'2. Date: {current_date}',
            '3. Recipient\'s name and full address (from recipient info below)',
            '4. Subject line: Brief reference to settlement proposal',
            '5. Opening paragraph: State purpose clearly and professionally',
            '6. Body paragraphs: Explain the offer, conditions, and requirements in flowing prose',
            '7. Closing paragraph: Next steps and timeline',
            '8. Professional closing: "Sincerely," followed by the sender\'s full name',
            '',
            '**EMPHASIS & FORMATTING:**',
            '- Use **bold** for important elements like: user name,subject, account numbers, dollar amounts, dates, the word "DELETION", creditor names, and other critical details',
            '- Bold should emphasize key information that draws the eye, but don\'t overuse it',
            '- Keep the overall letter clean and professional',
            '',
            '**CONTENT REQUIREMENTS:**',
            f'- Settlement offer: ${initial_offer} to resolve ALL listed accounts',
            '- Condition: Payment is conditional upon COMPLETE DELETION from all three credit bureaus (Equifax, Experian, TransUnion)',
            '- Requirement: Written agreement BEFORE payment',
            '- Reference relevant laws (FCRA, Metro-2) naturally within paragraphs',
            '- Mention account details (account numbers, balances, dates) within sentence flow, not in tables',
            '- Professional, firm tone without being aggressive',
            '',
            f'--- User Information ---\n{json.dumps(user_info, indent=2)}',
            f'--- Recipient Information ---\n{json.dumps(recipient, indent=2)}',
            f'--- Accounts to Settle ---\n{json.dumps(accounts_data, indent=2)}'
        ]
        description_parts.extend(context_and_instructions)

        # Add document context only if it exists
        if document_context and document_context.strip() and not ("Error:" in document_context or "Warning:" in document_context):
            description_parts.extend([
                '',
                f'--- Additional Context from Document ---\n{document_context}'
            ])
        
        final_description = '\n'.join(description_parts)
        
        return Task(
            description=final_description,
            agent=agent,
            expected_output="A complete professional business letter in traditional format with flowing paragraphs, no tables or excessive markdown formatting. The letter must be written in the language specified in the {language_instruction}."
        )


# --- HELPER FUNCTIONS ---
def extract_pfd_payload_data(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Extracts and links data, now expecting a generic 'accounts' key."""
    contact_map = {contact["id"]: contact for contact in payload.get("creditContacts", [])}
    processed_accounts = []
    for account in payload.get("accounts", []):
        creditor_id = account.get("creditor")
        if creditor_id in contact_map:
            contact_info = contact_map[creditor_id]
            processed_accounts.append({
                "account_details": account,
                "recipient": {"name": contact_info.get("creditor_name"), "address": contact_info.get("address")}
            })
        else:
            logger.warning(f"Account ID {account.get('id')} has a creditor ID {creditor_id} not found in creditContacts. Skipping.")
    
    return {
        "user_info": payload.get("personal_information", {}),
        "accounts": processed_accounts,
        "initial_offer": float(payload.get("initial_offer", 0)),
    }


def _run_pfd_task(agent: Agent, task: Task) -> Dict[str, Any]:
    """Helper to run a single task and return content with usage metrics."""
    global input_tokens, output_tokens, total_tokens, cost
    input_tokens = 0
    output_tokens = 0
    total_tokens = 0
    cost = 0.0

    crew = Crew(agents=[agent], tasks=[task], verbose=True)
    try:
        result_obj = crew.kickoff()

        model = getattr(agent.llm, "model", "groq/openai/gpt-oss-120b")

        if input_tokens == 0 and output_tokens == 0:
            logger.warning(f"No token usage captured by LiteLLM. Using fallback estimate.")
            # Rough fallback estimation
            est_input = len(str(task.description).split()) * 1.3
            est_output = len(str(result_obj).split()) * 1.1
            input_tokens = int(est_input)
            output_tokens = int(est_output)
            total_tokens = int(est_input + est_output)
            pricer = GROQ_PRICING.get(model, {"input": 0.00000015, "output": 0.00000075})
            cost = (est_input * pricer["input"]) + (est_output * pricer["output"])

        # Get the raw string content and clean it as before.
        content = str(result_obj)
        cleaned_content = content.replace('\u2011', '-')

        return {
            "content": cleaned_content,
            "error": None,
            "usage_metrics": {
                "model": model,
                "input_tokens": int(input_tokens),
                "output_tokens": int(output_tokens),
                "total_tokens": int(total_tokens),
                "cost_usd": round(cost, 8),
            }
        }
    except Exception as e:
        logger.error(f"Error during CrewAI task execution: {e}", exc_info=True)
        return {
            "content": None,
            "error": f"Task failed with error: {str(e)}", 
            "usage_metrics": {}
        }

# --- ORCHESTRATOR FUNCTIONS ---

def process_negotiation_strategy(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Orchestrates per-account strategy and phone script generation in a single call.
    """
    logger.info("Processing pay-for-delete negotiation strategies and phone scripts.")
    accounts = payload.get('accounts', [])
    user_info = payload.get('personal_information')
    # --- Extract Language ---
    language = payload.get('language', 'English') 
    logger.info(f"Generating Strategy/Script in {language.upper()}.")

    if not accounts:
        raise ValueError("Payload must contain an 'accounts' array.")
    if not user_info:
        raise ValueError("Payload must contain a 'personal_information' object.")

    # --- Document extraction logic remains the same ---
    document_context = ""
    document_processed_successfully = False
    if 'document_base64' in payload and payload.get('document_filename'):
        filename = payload['document_filename']
        logger.info(f"Payload contains document '{filename}'. Starting extraction...")
        extracted_text = extract_text_with_mistral_vision(payload['document_base64'], filename)
        
        if not (extracted_text.startswith("Error:") or extracted_text.startswith("Warning:")):
            logger.info("✅ Document context successfully extracted.")
            document_context = extracted_text
            document_processed_successfully = True
        else:
            logger.warning(f"Failed to convert document: {extracted_text}")
    else:
        logger.info("No document provided. Proceeding with account data only.")

    agents = PayForDeleteAgents()
    tasks = PayForDeleteTasks()
    strategist_agent = agents.strategist_agent()
    
    all_results = {}
    all_usage_metrics = []

    with concurrent.futures.ThreadPoolExecutor() as executor:
        future_to_account = {
            executor.submit(
                _run_pfd_task,
                strategist_agent,
                tasks.analyze_and_strategize(strategist_agent, user_info, acc, document_context, language)
            ): acc for acc in accounts
        }
        for future in concurrent.futures.as_completed(future_to_account):
            account = future_to_account[future]
            result = future.result()
            if result:
                if result.get("error"):
                    all_results[account['id']] = {"error": result['error']}
                else:
                    try:
                        parsed_content = _parse_llm_json_output(result['content'])
                        all_results[account['id']] = parsed_content
                    except json.JSONDecodeError as e:
                        all_results[account['id']] = {"error": f"Failed to decode LLM response: {result['content']}"}
                if result.get("usage_metrics"):
                    all_usage_metrics.append(result["usage_metrics"])

    # --- Result processing remains the same ---
    final_markdowns = {acc_id: data.get("strategy_markdown", "") for acc_id, data in all_results.items()}
    final_amounts = {acc_id: data.get("suggested_offers", {}) for acc_id, data in all_results.items()}
    final_scripts = {acc_id: data.get("phone_script_markdown", "") for acc_id, data in all_results.items()}
    total_cost = sum(m.get("cost_usd", 0.0) for m in all_usage_metrics)

    return {
        "status": "success",
        "strategy_markdown": final_markdowns,
        "suggested_amount": final_amounts,
        "phone_script_markdown": final_scripts,
        "token_usage": {
            "total_cost_usd": f"{total_cost:.6f}",
            "per_account_breakdown": all_usage_metrics
        },
        "document_processed": document_processed_successfully,
        "timestamp": datetime.now().isoformat()
    }

def process_pay_for_delete_letter(payload: Dict[str, Any]) -> Dict[str, Any]:
    # --- Extract Language ---
    language = payload.get('language', 'English') 
    logger.info(f"Generating Letter in {language.upper()}.")
    logger.info("Processing pay-for-delete proposal letters.")
    data = extract_pfd_payload_data(payload)
    if not data["accounts"]:
        return {"status": "success", "letters_generated": 0, "language": language, "dispute_letters": {}, "token_usage": {}}

    # <-- ADDED: Get the current date in a friendly format
    current_date_str = datetime.now().strftime("%B %d, %Y")

    grouped_accounts = {}
    for item in data["accounts"]:
        recipient_key = item["recipient"]["address"]
        if recipient_key not in grouped_accounts:
            grouped_accounts[recipient_key] = {"recipient": item["recipient"], "accounts": []}
        grouped_accounts[recipient_key]["accounts"].append(item)
    
    logger.info(f"Grouped accounts into {len(grouped_accounts)} letters.")
    
    final_letters = {}
    all_usage_metrics = []
    agents = PayForDeleteAgents()
    tasks = PayForDeleteTasks()
    writer_agent = agents.proposal_writer_agent()

    with concurrent.futures.ThreadPoolExecutor() as executor:
        future_to_group = {
            executor.submit(
                _run_pfd_task,
                writer_agent,
                tasks.write_proposal_letter(
                    writer_agent, 
                    data["user_info"], 
                    [item["account_details"] for item in group["accounts"]], 
                    data["initial_offer"], 
                    group["recipient"],
                    current_date=current_date_str, # <-- MODIFIED: Pass the date to the task
                    language=language
                )
            ): group for group in grouped_accounts.values()
        }
        for future in concurrent.futures.as_completed(future_to_group):
            group_info = future_to_group[future]
            result = future.result()
            if result:
                key = str(group_info["accounts"][0]["account_details"]["creditor"])
                final_letters[key] = {"letter_content": result["content"]}
                if result.get("usage_metrics"):
                    all_usage_metrics.append(result["usage_metrics"])

    total_cost = sum(m.get("cost_usd", 0.0) for m in all_usage_metrics)
    return {
        "status": "success",
        "letters_generated": len(final_letters),
        "language": language,
        "dispute_letters": final_letters,
        "token_usage": {
            "total_cost_usd": f"{total_cost:.6f}",
            "per_letter_breakdown": all_usage_metrics
        },
        "timestamp": datetime.now().isoformat()
    }