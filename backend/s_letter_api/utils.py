
# # s_letter_api/utils.py

# import os
# import json
# from dotenv import load_dotenv
# from crewai import Agent, Task, Crew
# from typing import Dict, Any
# from bs4 import BeautifulSoup  # Import BeautifulSoup
# from threading import Lock
# from itertools import cycle
# import logging

# # from langchain_openai import ChatOpenAI


# from langchain_groq import ChatGroq

# # Load environment variables
# load_dotenv()

# # --- Load Environment and Configure Dependencies ---
# load_dotenv()
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)

# try:
#     from langchain_openai import ChatOpenAI
# except ImportError:
#     raise ImportError("langchain_openai is not installed. Please install it with 'pip install langchain-openai'")


# # --- NEW: HTML to Text Utility ---
# def get_text_from_html(html_content: str) -> str:
#     """Extracts clean text from an HTML string."""
#     try:
#         soup = BeautifulSoup(html_content, 'html.parser')
#         # Extract text and join with spaces to ensure separation
#         text = ' '.join(soup.stripped_strings)
#         return text
#     except Exception as e:
#         # Fallback to returning the original content if parsing fails
#         return html_content
    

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


# # --- Agent Definition (No Tools) ---
# class ComplaintLetterAgents:
#     def __init__(self, model_name: str = "groq/openai/gpt-oss-120b"):
#         self.model_name = model_name
#         self.llm = ChatGroq(model=model_name, groq_api_key=key_manager.get_key())

#     def letter_drafting_agent(self, authority_name: str) -> Agent:
#         return Agent(
#             role=f'Expert Legal Correspondent for {authority_name} Complaints',
#             goal=(
#                 "Draft a formal, professional, and persuasive complaint letter. "
#                 "You must use the user's information and the provided context (text summary or previous HTML letter) to construct the new letter. "
#                 "Extract the recipient's name and address from the context and place it at the top of the letter."
#             ),
#             backstory=(
#                 "You are a meticulous paralegal specializing in consumer rights. "
#                 "You craft clear, well-structured complaint letters based on facts and correspondence history."
#             ),
#             verbose=True,
#             allow_delegation=False,
#             tools=[],
#             llm=self.llm
#         )

# # --- Task Definition ---
# class ComplaintLetterTasks:
#     def generate_complaint_letter_task(self, agent: Agent, user_info: Dict[str, Any], context: str, authority_name: str, custom_instructions: str) -> Task:
#         user_full_name = f"{user_info.get('firstname', '')} {user_info.get('lastname', '')}".strip()

#         return Task(
#             description=f"""
#             **TASK: Draft a formal complaint letter.**

#             **1. Recipient Information:**
#             - The recipient's name and full mailing address are provided within the 'Dispute Context' below.
#             - You MUST extract this information and use it to format the recipient block of the letter.

#             **2. Letter Content:**
#             - **User's Details (Sender):**
#                 - Name: {user_full_name}
#                 - Address: {user_info.get('address', '')}, {user_info.get('city', '')}, {user_info.get('state', '')} {user_info.get('zipcode', '')}
#                 - Email: {user_info.get('email', '')}
#                 - SSN: {user_info.get('ssn', '')}
#                 - DOB: {user_info.get('date_of_birth', '')}

#             - **Dispute Context (Use this to write the letter body):**
#               This context, extracted from either a summary or a previous HTML letter, contains the history of the dispute AND the recipient's address.
#               ---
#               {context}
#               ---

#             - **Specific Instructions for This Letter:**
#               Follow these instructions for the letter's tone and content:
#               ---
#               {custom_instructions}
#               ---

#             **3. Final Output:**
#             - Do not include other texts and formats like [Sender's Name] etc.
#             - Avoid tables and use bullet points instead where necessary
#             - Your final output MUST be a markdown format.
#             - The value should be the complete, formatted letter as a single string with the letter enclosed in ```markdown.
#             """,
#             agent=agent,
#             expected_output="A well-structured content of the dispute letter 'complaint_letter' in Markdown format."
#         )

# # --- Main Workflow Function ---
# def process_special_letter_request(payload: Dict[str, Any]) -> Dict[str, Any]:
#     """Orchestrates the special complaint letter generation process."""
#     try:
#         user_info = payload['user_info']
#         complaint_type = payload['complaint_type']
#         previous_letter_html = payload.get('previous_letter_html')
#         previous_letter_summary = payload.get('previous_letter_summary')

#         # --- Unified context extraction ---
#         if previous_letter_html:
#             dispute_context = get_text_from_html(previous_letter_html)
#         elif previous_letter_summary:
#             dispute_context = previous_letter_summary
#         else:
#             return {
#                 "status": "error",
#                 "message": "Payload must contain either 'previous_letter_html' or 'previous_letter_summary'."
#             }
        
#         custom_prompt_mapping = {
#         "Attorney General Complaint": """
#         You are drafting a formal complaint to the State Attorney General's Consumer Protection Division. This is a high-stakes legal document that can trigger investigations and enforcement actions.
        
#         STRUCTURE & TONE:
#         - Use authoritative, fact-based language with legal precision
#         - Open with a clear statement of consumer rights violation
#         - Emphasize pattern of deceptive practices affecting multiple consumers
#         - Reference specific state consumer protection statutes when applicable
        
#         KEY ELEMENTS TO INCLUDE:
#         1. VIOLATION IDENTIFICATION: Clearly identify which consumer protection laws were violated (deceptive practices, false advertising, unfair business practices)
#         2. CHRONOLOGICAL EVIDENCE: Present a detailed timeline with dates, communications, and failed resolution attempts
#         3. FINANCIAL HARM: Quantify monetary damages, including opportunity costs and consequential damages
#         4. PRIOR RESOLUTION ATTEMPTS: Document all previous attempts to resolve with the business, including dates, methods, and responses
#         5. BROADER IMPACT: Explain how this affects other consumers and public interest
#         6. SPECIFIC RELIEF SOUGHT: Request investigation, enforcement action, restitution, and injunctive relief
#         7. SUPPORTING DOCUMENTATION: Reference all attached evidence (contracts, communications, receipts, photos)
        
#         END WITH: Formal request for the AG's office to investigate, mediate, and take appropriate enforcement action to protect consumers. Include willingness to cooperate fully with any investigation.
        
#         Use phrases like: "violation of consumer protection statutes," "deceptive business practices," "failure to honor legal obligations," "pattern of consumer harm," "request immediate investigation and enforcement action."
#         """,
        
#         "CFPB Complaint": """
#         You are drafting a complaint to the Consumer Financial Protection Bureau, a federal regulator with enforcement power over financial institutions. This complaint will be forwarded to the company for mandatory response within 15 days.
        
#         STRUCTURE & TONE:
#         - Use precise financial terminology and regulatory language
#         - Emphasize federal law violations and systemic issues
#         - Present clear evidence of financial harm with dollar amounts
#         - Demonstrate understanding of consumer financial protection laws
        
#         KEY ELEMENTS TO INCLUDE:
#         1. PRODUCT/SERVICE IDENTIFICATION: Specify exact financial product (mortgage, credit card, auto loan, debt collection, etc.) with account numbers
#         2. REGULATORY VIOLATIONS: Reference specific federal laws (TILA, FCRA, FDCPA, ECOA, etc.) and how they were violated
#         3. FINANCIAL IMPACT: Detail all financial harm including fees, interest, credit score damage, opportunity costs
#         4. TIMELINE WITH EVIDENCE: Chronological account with dates, amounts, and documentation references
#         5. COMPANY FAILURES: Document how the company failed to follow federal regulations and internal procedures
#         6. ATTEMPTED RESOLUTIONS: List all contact attempts with dates, representatives spoken to, and outcomes
#         7. SYSTEMIC CONCERNS: Explain how this indicates broader compliance failures affecting other consumers
#         8. SPECIFIC REMEDY: Request specific corrective actions, monetary relief, and procedural changes
        
#         MANDATORY SECTIONS:
#         - What happened (detailed narrative)
#         - What financial harm occurred (quantified)
#         - What resolution is sought (specific and actionable)
#         - Supporting documentation list
        
#         Use regulatory language: "violation of federal consumer financial protection laws," "failure to comply with regulatory requirements," "systemic compliance failure," "request regulatory intervention and enforcement."
#         """,
        
#         "OCC Complaint": """
#         You are filing a complaint with the Office of the Comptroller of the Currency regarding a federally chartered bank. This is a formal regulatory complaint that can trigger federal banking examinations and enforcement actions.
        
#         STRUCTURE & TONE:
#         - Use highly professional, regulatory-focused language
#         - Emphasize federal banking law violations and safety/soundness concerns
#         - Demonstrate understanding of federal banking regulations
#         - Present evidence that suggests systemic compliance failures
        
#         KEY ELEMENTS TO INCLUDE:
#         1. BANK IDENTIFICATION: Full legal name of the national bank and relevant account/loan numbers
#         2. FEDERAL BANKING LAW VIOLATIONS: Cite specific regulations (12 CFR sections, federal banking statutes) that were violated
#         3. UNFAIR/DECEPTIVE PRACTICES: Detail practices that violate federal banking standards for fair treatment of customers
#         4. COMPLIANCE FAILURES: Show how the bank failed to follow its own policies or federal requirements
#         5. DOCUMENTATION TRAIL: Present chronological evidence with all attempts to resolve through bank's internal processes
#         6. SYSTEMIC RISK INDICATORS: Explain how this suggests broader compliance or operational failures
#         7. CONSUMER HARM: Quantify financial damages and explain impact on banking relationship
#         8. REGULATORY INTERVENTION REQUEST: Specifically request OCC examination, enforcement action, and corrective measures
        
#         REGULATORY FOCUS AREAS:
#         - Safety and soundness of banking operations
#         - Compliance with federal consumer protection laws
#         - Fair treatment of bank customers
#         - Adherence to federal banking regulations
        
#         END WITH: Formal request for OCC supervisory review, bank examination focus on this issue, and appropriate enforcement action to ensure compliance with federal banking laws.
        
#         Use language like: "violation of federal banking regulations," "failure to maintain safe and sound banking practices," "systemic compliance deficiency," "request supervisory intervention."
#         """,
        
#         "NCUA Complaint": """
#         You are filing a complaint with the National Credit Union Administration regarding a federally insured credit union. Credit unions have special member-focused obligations under federal law.
        
#         STRUCTURE & TONE:
#         - Emphasize the unique member-owner relationship and fiduciary duties
#         - Reference federal credit union regulations and member rights
#         - Focus on how actions violated the cooperative principles of credit unions
#         - Use collaborative but firm language reflecting the member relationship
        
#         KEY ELEMENTS TO INCLUDE:
#         1. CREDIT UNION IDENTIFICATION: Full name of the federal credit union and member account details
#         2. MEMBER RIGHTS VIOLATIONS: Explain how actions violated member agreement, bylaws, or federal credit union regulations
#         3. FIDUCIARY DUTY BREACH: Detail how the credit union failed in its duty to serve member interests
#         4. REGULATORY COMPLIANCE FAILURES: Reference specific NCUA regulations (12 CFR 700 series) that were violated
#         5. MEMBER IMPACT: Explain financial harm and damage to the member relationship
#         6. INTERNAL RESOLUTION ATTEMPTS: Document all attempts to resolve through credit union's internal processes, including board complaints if applicable
#         7. COOPERATIVE PRINCIPLE VIOLATIONS: Show how actions contradict credit union principles of member service and democratic control
#         8. REGULATORY RELIEF SOUGHT: Request NCUA examination, enforcement action, and restoration of proper member treatment
        
#         CREDIT UNION SPECIFIC FOCUS:
#         - Member-owner rights and protections
#         - Credit union's duty to serve member interests
#         - Compliance with federal credit union regulations
#         - Adherence to cooperative principles
        
#         END WITH: Request for NCUA supervisory review focusing on member treatment and compliance with federal credit union regulations, and appropriate corrective action to restore proper member relationship.
        
#         Use phrases like: "violation of member rights," "breach of fiduciary duty to members," "failure to uphold credit union principles," "request regulatory intervention to protect member interests."
#         """,
        
#         "BBB Complaint": """
#         You are filing a complaint with the Better Business Bureau to resolve a business dispute and potentially affect the company's BBB rating. This is focused on business practices and resolution rather than legal violations.
        
#         STRUCTURE & TONE:
#         - Use clear, factual, business-focused language
#         - Emphasize fair business practices and reasonable resolution
#         - Focus on specific business conduct rather than legal violations
#         - Maintain professional tone while clearly stating disappointment
        
#         KEY ELEMENTS TO INCLUDE:
#         1. BUSINESS RELATIONSHIP: Clearly describe the business transaction, service, or product involved
#         2. BUSINESS PRACTICE CONCERNS: Detail specific practices that were unfair, misleading, or below reasonable business standards
#         3. EXPECTATION vs. REALITY: Explain what was promised versus what was delivered
#         4. RESOLUTION ATTEMPTS: Document all attempts to resolve directly with the business, including dates and outcomes
#         5. BUSINESS IMPACT: Explain how the poor business practices affected you as a customer
#         6. DESIRED RESOLUTION: Provide specific, reasonable remedies (refund, replacement, service correction, policy change)
#         7. SUPPORTING EVIDENCE: Reference documentation that supports your complaint
#         8. PATTERN CONCERNS: If applicable, note if this appears to be a recurring business practice issue
        
#         RESOLUTION-FOCUSED ELEMENTS:
#         - Specific corrective actions sought
#         - Reasonable compensation for harm caused
#         - Improved business practices to prevent future issues
#         - Acknowledgment and apology where appropriate
        
#         END WITH: Clear statement of desired resolution and willingness to work with both the business and BBB to reach a fair outcome.
        
#         Use business-focused language: "unfair business practices," "failure to meet reasonable business standards," "poor customer service resolution," "seeking fair business resolution," "improvement in business practices."
#         """,
        
#         "default": """
#         You are drafting a formal complaint letter to address an unresolved issue. This letter should be professional, comprehensive, and focused on achieving resolution.
        
#         STRUCTURE & TONE:
#         - Use professional, assertive language without being aggressive
#         - Present facts clearly and chronologically
#         - Demonstrate reasonable attempts at resolution
#         - Focus on specific, achievable outcomes
        
#         KEY ELEMENTS TO INCLUDE:
#         1. ISSUE IDENTIFICATION: Clearly state the problem, including relevant dates, account numbers, and transaction details
#         2. CHRONOLOGICAL NARRATIVE: Present a detailed timeline of events, including all interactions and attempts at resolution
#         3. IMPACT ASSESSMENT: Explain the specific harm, inconvenience, or financial impact caused by the issue
#         4. PREVIOUS RESOLUTION ATTEMPTS: Document all prior attempts to resolve the issue, including dates, methods of contact, and responses received
#         5. SUPPORTING DOCUMENTATION: Reference all relevant evidence, contracts, receipts, communications, and other supporting materials
#         6. REASONABLE EXPECTATIONS: Explain what should have happened based on agreements, policies, or reasonable business practices
#         7. SPECIFIC RESOLUTION REQUEST: Clearly state what corrective action is sought, including monetary compensation, service correction, or policy changes
#         8. NEXT STEPS: Indicate what further action may be taken if the issue remains unresolved
        
#         PROFESSIONAL ELEMENTS:
#         - Maintain respectful but firm tone throughout
#         - Use specific facts and avoid emotional language
#         - Reference relevant policies, agreements, or standards
#         - Provide clear deadlines for response and resolution
        
#         END WITH: Professional closing that emphasizes desire for prompt resolution while maintaining option for further action if necessary.
        
#         Use professional language: "failure to resolve," "seeking prompt corrective action," "reasonable resolution," "documented attempts," "appropriate remedy."
#         """
#     }

#         agents_manager = ComplaintLetterAgents()
#         tasks = ComplaintLetterTasks()

#         authority_mapping = {
#             "Attorney General Complaint": "the State Attorney General",
#             "CFPB Complaint": "the CFPB",
#             "OCC Complaint": "the OCC",
#             "NCUA Complaint": "the NCUA",
#             "BBB Complaint": "the BBB",
#         }

#         if complaint_type not in authority_mapping:
#             return {"status": "error", "message": f"Invalid complaint type: {complaint_type}"}

#         authority_name = authority_mapping[complaint_type]
#         custom_instructions = custom_prompt_mapping.get(complaint_type, custom_prompt_mapping["default"])

#         agents_manager = ComplaintLetterAgents()
#         tasks = ComplaintLetterTasks()
#         selected_agent = agents_manager.letter_drafting_agent(authority_name=authority_name)
#         # Use the unified context (dispute_context)
#         task = tasks.generate_complaint_letter_task(
#             agent=selected_agent,
#             user_info=user_info,
#             context=dispute_context,
#             authority_name=authority_name,
#             custom_instructions=custom_instructions
#         )
#         crew = Crew(agents=[selected_agent], tasks=[task], verbose=True)
#         crew_output = crew.kickoff()

#         # --- NEW: Token/cost reporting ---
#         # Try to get usage from either Crew or CrewOutput depending on lib version
#         usage = getattr(crew_output, "token_usage", None)
#         if usage is None and hasattr(crew, "usage_metrics"):
#             usage = crew.usage_metrics

#         model_name = payload.get("model", "groq/openai/gpt-oss-120b")
#         agents_manager = ComplaintLetterAgents(model_name=model_name)
#         input_tokens = getattr(usage, "prompt_tokens", 0) if usage else 0
#         output_tokens = getattr(usage, "completion_tokens", 0) if usage else 0
#         total_tokens = getattr(usage, "total_tokens", 0) if usage else 0
#         #pricer = MODEL_PRICING.get(model_name, MODEL_PRICING["gpt-4o"])
#         pricer = GROQ_PRICING.get(model_name, {"input": 0, "output": 0})
#         total_cost = (input_tokens * pricer['input']) + (output_tokens * pricer['output'])

#         letter_markdown = crew_output.raw

#         return {
#             "status": "success",
#             "complaint_type": complaint_type,
#             "complaint_letter": letter_markdown,
#             "token_usage": {
#                 "model": model_name,
#                 "input_tokens": input_tokens,
#                 "output_tokens": output_tokens,
#                 "total_tokens": total_tokens,
#                 "total_cost_usd": f"{total_cost:.6f}"
#             }
#         }
#     except Exception as e:
#         return {
#             "status": "error",
#             "message": f"A critical error occurred in the workflow: {str(e)}"
#         }



# # s_letter_api/utils.py

# import os
# import json
# from dotenv import load_dotenv
# from crewai import Agent, Task, Crew
# from typing import Dict, Any

# from langchain_openai import ChatOpenAI

# # Load environment variables
# load_dotenv()

# # --- Agent Definition (No Tools) ---

# class ComplaintLetterAgents:
#     def __init__(self):
#         self.openai_api_key = os.getenv("OPENAI_API_KEY")
#         if not self.openai_api_key:
#             raise ValueError("OPENAI_API_KEY environment variable not set.")
#         self.llm = ChatOpenAI(model="gpt-4o", openai_api_key=self.openai_api_key)

#     def letter_drafting_agent(self, authority_name: str) -> Agent:
#         """An agent focused solely on drafting the letter."""
#         return Agent(
#             role=f'Expert Legal Correspondent for {authority_name} Complaints',
#             goal=(
#                 "Draft a formal, professional, and persuasive complaint letter. "
#                 "You must use the user's information and the provided summary to construct the letter. "
#                 "The recipient's name and address are included in the summary, which you must extract and place at the top of the letter."
#             ),
#             backstory=(
#                 "You are a meticulous paralegal specializing in consumer rights. Your strength is drafting clear, "
#                 "well-structured complaint letters based on a given set of facts and correspondence history."
#             ),
#             verbose=True,
#             allow_delegation=False,
#             # The agent has no tools and relies only on the prompt
#             tools=[],
#             llm=self.llm
#         )

# # --- Task Definition ---
# class ComplaintLetterTasks:
#     def generate_complaint_letter_task(self, agent: Agent, user_info: Dict[str, Any], summary: str, authority_name: str, custom_instructions: str) -> Task:
#         user_full_name = f"{user_info.get('firstname', '')} {user_info.get('lastname', '')}".strip()

#         return Task(
#             description=f"""
#             **TASK: Draft a formal complaint letter.**

#             **1. Recipient Information:**
#             - The recipient's name and full mailing address are provided within the 'Previous Dispute Summary' below.
#             - You MUST extract this information and use it to format the recipient block of the letter.

#             **2. Letter Content:**
#             - **User's Details (Sender):**
#                 - Name: {user_full_name}
#                 - Address: {user_info.get('address', '')}, {user_info.get('city', '')}, {user_info.get('state', '')} {user_info.get('zipcode', '')}
#                 - Email: {user_info.get('email', '')}
#                 - SSN: {user_info.get('ssn', '')}
#                 - DOB: {user_info.get('date_of_birth', '')}

#             - **Previous Dispute Summary (Context for the letter body):**
#               Use this summary to write the body of the letter. It contains the history of the dispute AND the recipient's address.
#               ---
#               {summary}
#               ---

#             - **Specific Instructions for This Letter:**
#               Follow these instructions for the letter's tone and content:
#               ---
#               {custom_instructions}
#               ---

#             **3. Final Output:**
#             - Dont include other texts and formats like [Sender's Name] etc.
#             - Your final output MUST be a markdown format with a single key: "complaint_letter".
#             - The value should be the complete, formatted letter as a single string with the letter enclosed in ```markdown.
#             """,
#             agent=agent,
#             expected_output="A well-structured content of the dispute letter 'complaint_letter' in Markdown format."
#         )

# # --- Main Workflow Function ---
# def process_special_letter_request(payload: Dict[str, Any]) -> Dict[str, Any]:
#     """Orchestrates the special complaint letter generation process."""
#     try:
#         user_info = payload['user_info']
#         summary = payload['previous_letter_summary']
#         complaint_type = payload['complaint_type']

#         # custom_prompt_mapping = {
#         #     "Attorney General Complaint": "Emphasize consumer protection and failed resolution attempts. Request mediation or enforcement.",
#         #     "CFPB Complaint": "Use a firm, formal tone for a federal regulator. Detail the financial harm and reference specific products.",
#         #     "OCC Complaint": "Use a highly professional tone. Focus on violations of federal banking regulations.",
#         #     "NCUA Complaint": "Focus on how the credit union violated its member agreement or federal regulations.",
#         #     "BBB Complaint": "Focus on poor business practices and a desired resolution (e.g., refund, correction).",
#         #     "default": "Generate a standard complaint letter focusing on the failure to resolve the issue."
#         # }

#         custom_prompt_mapping = {
#         "Attorney General Complaint": """
#         You are drafting a formal complaint to the State Attorney General's Consumer Protection Division. This is a high-stakes legal document that can trigger investigations and enforcement actions.
        
#         STRUCTURE & TONE:
#         - Use authoritative, fact-based language with legal precision
#         - Open with a clear statement of consumer rights violation
#         - Emphasize pattern of deceptive practices affecting multiple consumers
#         - Reference specific state consumer protection statutes when applicable
        
#         KEY ELEMENTS TO INCLUDE:
#         1. VIOLATION IDENTIFICATION: Clearly identify which consumer protection laws were violated (deceptive practices, false advertising, unfair business practices)
#         2. CHRONOLOGICAL EVIDENCE: Present a detailed timeline with dates, communications, and failed resolution attempts
#         3. FINANCIAL HARM: Quantify monetary damages, including opportunity costs and consequential damages
#         4. PRIOR RESOLUTION ATTEMPTS: Document all previous attempts to resolve with the business, including dates, methods, and responses
#         5. BROADER IMPACT: Explain how this affects other consumers and public interest
#         6. SPECIFIC RELIEF SOUGHT: Request investigation, enforcement action, restitution, and injunctive relief
#         7. SUPPORTING DOCUMENTATION: Reference all attached evidence (contracts, communications, receipts, photos)
        
#         END WITH: Formal request for the AG's office to investigate, mediate, and take appropriate enforcement action to protect consumers. Include willingness to cooperate fully with any investigation.
        
#         Use phrases like: "violation of consumer protection statutes," "deceptive business practices," "failure to honor legal obligations," "pattern of consumer harm," "request immediate investigation and enforcement action."
#         """,
        
#         "CFPB Complaint": """
#         You are drafting a complaint to the Consumer Financial Protection Bureau, a federal regulator with enforcement power over financial institutions. This complaint will be forwarded to the company for mandatory response within 15 days.
        
#         STRUCTURE & TONE:
#         - Use precise financial terminology and regulatory language
#         - Emphasize federal law violations and systemic issues
#         - Present clear evidence of financial harm with dollar amounts
#         - Demonstrate understanding of consumer financial protection laws
        
#         KEY ELEMENTS TO INCLUDE:
#         1. PRODUCT/SERVICE IDENTIFICATION: Specify exact financial product (mortgage, credit card, auto loan, debt collection, etc.) with account numbers
#         2. REGULATORY VIOLATIONS: Reference specific federal laws (TILA, FCRA, FDCPA, ECOA, etc.) and how they were violated
#         3. FINANCIAL IMPACT: Detail all financial harm including fees, interest, credit score damage, opportunity costs
#         4. TIMELINE WITH EVIDENCE: Chronological account with dates, amounts, and documentation references
#         5. COMPANY FAILURES: Document how the company failed to follow federal regulations and internal procedures
#         6. ATTEMPTED RESOLUTIONS: List all contact attempts with dates, representatives spoken to, and outcomes
#         7. SYSTEMIC CONCERNS: Explain how this indicates broader compliance failures affecting other consumers
#         8. SPECIFIC REMEDY: Request specific corrective actions, monetary relief, and procedural changes
        
#         MANDATORY SECTIONS:
#         - What happened (detailed narrative)
#         - What financial harm occurred (quantified)
#         - What resolution is sought (specific and actionable)
#         - Supporting documentation list
        
#         Use regulatory language: "violation of federal consumer financial protection laws," "failure to comply with regulatory requirements," "systemic compliance failure," "request regulatory intervention and enforcement."
#         """,
        
#         "OCC Complaint": """
#         You are filing a complaint with the Office of the Comptroller of the Currency regarding a federally chartered bank. This is a formal regulatory complaint that can trigger federal banking examinations and enforcement actions.
        
#         STRUCTURE & TONE:
#         - Use highly professional, regulatory-focused language
#         - Emphasize federal banking law violations and safety/soundness concerns
#         - Demonstrate understanding of federal banking regulations
#         - Present evidence that suggests systemic compliance failures
        
#         KEY ELEMENTS TO INCLUDE:
#         1. BANK IDENTIFICATION: Full legal name of the national bank and relevant account/loan numbers
#         2. FEDERAL BANKING LAW VIOLATIONS: Cite specific regulations (12 CFR sections, federal banking statutes) that were violated
#         3. UNFAIR/DECEPTIVE PRACTICES: Detail practices that violate federal banking standards for fair treatment of customers
#         4. COMPLIANCE FAILURES: Show how the bank failed to follow its own policies or federal requirements
#         5. DOCUMENTATION TRAIL: Present chronological evidence with all attempts to resolve through bank's internal processes
#         6. SYSTEMIC RISK INDICATORS: Explain how this suggests broader compliance or operational failures
#         7. CONSUMER HARM: Quantify financial damages and explain impact on banking relationship
#         8. REGULATORY INTERVENTION REQUEST: Specifically request OCC examination, enforcement action, and corrective measures
        
#         REGULATORY FOCUS AREAS:
#         - Safety and soundness of banking operations
#         - Compliance with federal consumer protection laws
#         - Fair treatment of bank customers
#         - Adherence to federal banking regulations
        
#         END WITH: Formal request for OCC supervisory review, bank examination focus on this issue, and appropriate enforcement action to ensure compliance with federal banking laws.
        
#         Use language like: "violation of federal banking regulations," "failure to maintain safe and sound banking practices," "systemic compliance deficiency," "request supervisory intervention."
#         """,
        
#         "NCUA Complaint": """
#         You are filing a complaint with the National Credit Union Administration regarding a federally insured credit union. Credit unions have special member-focused obligations under federal law.
        
#         STRUCTURE & TONE:
#         - Emphasize the unique member-owner relationship and fiduciary duties
#         - Reference federal credit union regulations and member rights
#         - Focus on how actions violated the cooperative principles of credit unions
#         - Use collaborative but firm language reflecting the member relationship
        
#         KEY ELEMENTS TO INCLUDE:
#         1. CREDIT UNION IDENTIFICATION: Full name of the federal credit union and member account details
#         2. MEMBER RIGHTS VIOLATIONS: Explain how actions violated member agreement, bylaws, or federal credit union regulations
#         3. FIDUCIARY DUTY BREACH: Detail how the credit union failed in its duty to serve member interests
#         4. REGULATORY COMPLIANCE FAILURES: Reference specific NCUA regulations (12 CFR 700 series) that were violated
#         5. MEMBER IMPACT: Explain financial harm and damage to the member relationship
#         6. INTERNAL RESOLUTION ATTEMPTS: Document all attempts to resolve through credit union's internal processes, including board complaints if applicable
#         7. COOPERATIVE PRINCIPLE VIOLATIONS: Show how actions contradict credit union principles of member service and democratic control
#         8. REGULATORY RELIEF SOUGHT: Request NCUA examination, enforcement action, and restoration of proper member treatment
        
#         CREDIT UNION SPECIFIC FOCUS:
#         - Member-owner rights and protections
#         - Credit union's duty to serve member interests
#         - Compliance with federal credit union regulations
#         - Adherence to cooperative principles
        
#         END WITH: Request for NCUA supervisory review focusing on member treatment and compliance with federal credit union regulations, and appropriate corrective action to restore proper member relationship.
        
#         Use phrases like: "violation of member rights," "breach of fiduciary duty to members," "failure to uphold credit union principles," "request regulatory intervention to protect member interests."
#         """,
        
#         "BBB Complaint": """
#         You are filing a complaint with the Better Business Bureau to resolve a business dispute and potentially affect the company's BBB rating. This is focused on business practices and resolution rather than legal violations.
        
#         STRUCTURE & TONE:
#         - Use clear, factual, business-focused language
#         - Emphasize fair business practices and reasonable resolution
#         - Focus on specific business conduct rather than legal violations
#         - Maintain professional tone while clearly stating disappointment
        
#         KEY ELEMENTS TO INCLUDE:
#         1. BUSINESS RELATIONSHIP: Clearly describe the business transaction, service, or product involved
#         2. BUSINESS PRACTICE CONCERNS: Detail specific practices that were unfair, misleading, or below reasonable business standards
#         3. EXPECTATION vs. REALITY: Explain what was promised versus what was delivered
#         4. RESOLUTION ATTEMPTS: Document all attempts to resolve directly with the business, including dates and outcomes
#         5. BUSINESS IMPACT: Explain how the poor business practices affected you as a customer
#         6. DESIRED RESOLUTION: Provide specific, reasonable remedies (refund, replacement, service correction, policy change)
#         7. SUPPORTING EVIDENCE: Reference documentation that supports your complaint
#         8. PATTERN CONCERNS: If applicable, note if this appears to be a recurring business practice issue
        
#         RESOLUTION-FOCUSED ELEMENTS:
#         - Specific corrective actions sought
#         - Reasonable compensation for harm caused
#         - Improved business practices to prevent future issues
#         - Acknowledgment and apology where appropriate
        
#         END WITH: Clear statement of desired resolution and willingness to work with both the business and BBB to reach a fair outcome.
        
#         Use business-focused language: "unfair business practices," "failure to meet reasonable business standards," "poor customer service resolution," "seeking fair business resolution," "improvement in business practices."
#         """,
        
#         "default": """
#         You are drafting a formal complaint letter to address an unresolved issue. This letter should be professional, comprehensive, and focused on achieving resolution.
        
#         STRUCTURE & TONE:
#         - Use professional, assertive language without being aggressive
#         - Present facts clearly and chronologically
#         - Demonstrate reasonable attempts at resolution
#         - Focus on specific, achievable outcomes
        
#         KEY ELEMENTS TO INCLUDE:
#         1. ISSUE IDENTIFICATION: Clearly state the problem, including relevant dates, account numbers, and transaction details
#         2. CHRONOLOGICAL NARRATIVE: Present a detailed timeline of events, including all interactions and attempts at resolution
#         3. IMPACT ASSESSMENT: Explain the specific harm, inconvenience, or financial impact caused by the issue
#         4. PREVIOUS RESOLUTION ATTEMPTS: Document all prior attempts to resolve the issue, including dates, methods of contact, and responses received
#         5. SUPPORTING DOCUMENTATION: Reference all relevant evidence, contracts, receipts, communications, and other supporting materials
#         6. REASONABLE EXPECTATIONS: Explain what should have happened based on agreements, policies, or reasonable business practices
#         7. SPECIFIC RESOLUTION REQUEST: Clearly state what corrective action is sought, including monetary compensation, service correction, or policy changes
#         8. NEXT STEPS: Indicate what further action may be taken if the issue remains unresolved
        
#         PROFESSIONAL ELEMENTS:
#         - Maintain respectful but firm tone throughout
#         - Use specific facts and avoid emotional language
#         - Reference relevant policies, agreements, or standards
#         - Provide clear deadlines for response and resolution
        
#         END WITH: Professional closing that emphasizes desire for prompt resolution while maintaining option for further action if necessary.
        
#         Use professional language: "failure to resolve," "seeking prompt corrective action," "reasonable resolution," "documented attempts," "appropriate remedy."
#         """
#     }

#         agents_manager = ComplaintLetterAgents()
#         tasks = ComplaintLetterTasks()

#         authority_mapping = {
#             "Attorney General Complaint": "the State Attorney General",
#             "CFPB Complaint": "the CFPB",
#             "OCC Complaint": "the OCC",
#             "NCUA Complaint": "the NCUA",
#             "BBB Complaint": "the BBB",
#         }

#         if complaint_type not in authority_mapping:
#             return {"status": "error", "message": f"Invalid complaint type: {complaint_type}"}

#         authority_name = authority_mapping[complaint_type]
#         custom_instructions = custom_prompt_mapping.get(complaint_type, custom_prompt_mapping["default"])

#         selected_agent = agents_manager.letter_drafting_agent(authority_name=authority_name)

#         task = tasks.generate_complaint_letter_task(
#             agent=selected_agent,
#             user_info=user_info,
#             summary=summary,
#             authority_name=authority_name,
#             custom_instructions=custom_instructions
#         )

#         crew = Crew(
#             agents=[selected_agent],
#             tasks=[task],
#             verbose=True
#         )
        
# # The agent now outputs raw markdown text, not JSON
#         crew_output = crew.kickoff()
#         letter_markdown = crew_output.raw

#         # Return the markdown in a simple JSON response
#         return {
#             "status": "success",
#             "complaint_type": complaint_type,
#             "complaint_letter": letter_markdown # The key now holds the raw markdown
#         }

#     except Exception as e:
#         return {
#             "status": "error",
#             "message": f"A critical error occurred in the workflow: {str(e)}"
#         }





# s_letter_api/utils.py

import os
import json
from dotenv import load_dotenv
from crewai import Agent, Task, Crew
from crewai.llm import LLM
from typing import Dict, Any
from bs4 import BeautifulSoup  # Import BeautifulSoup
from threading import Lock
from itertools import cycle
import logging
from datetime import datetime
import pytz

# from langchain_openai import ChatOpenAI

# Load environment variables
load_dotenv()

# --- Load Environment and Configure Dependencies ---
load_dotenv()
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

try:
    from langchain_openai import ChatOpenAI
except ImportError:
    raise ImportError("langchain_openai is not installed. Please install it with 'pip install langchain-openai'")


# --- NEW: HTML to Text Utility ---
def get_text_from_html(html_content: str) -> str:
    """Extracts clean text from an HTML string."""
    try:
        soup = BeautifulSoup(html_content, 'html.parser')
        # Extract text and join with spaces to ensure separation
        text = ' '.join(soup.stripped_strings)
        return text
    except Exception as e:
        # Fallback to returning the original content if parsing fails
        return html_content
    

# --------------  GROQ-ONLY KEY MANAGER --------------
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

GROQ_PRICING = {
    "groq/openai/gpt-oss-20b":        {"input": 0.10 / 1e6, "output": 0.50 / 1e6},
    "groq/openai/gpt-oss-120b":       {"input": 0.15 / 1e6, "output": 0.75 / 1e6},
    "groq/deepseek-r1-distill-llama-70B": {"input": 0.75 / 1e6, "output": 0.99 / 1e6},
}


# MODEL_PRICING = {
#     "gpt-5":       { "input": 1.25 / 1_000_000, "output": 10.00 / 1_000_000 },
#     "gpt-5-mini":  { "input": 0.25 / 1_000_000, "output": 2.00 / 1_000_000 },
#     "gpt-5-nano":  { "input": 0.05 / 1_000_000, "output": 0.40 / 1_000_000 },
#     "gpt-5-chat-latest": { "input": 1.25 / 1_000_000, "output": 10.00 / 1_000_000 },
#     "gpt-4.1":     { "input": 2.00 / 1_000_000, "output": 8.00 / 1_000_000 },
#     "gpt-4.1-mini":{ "input": 0.40 / 1_000_000, "output": 1.60 / 1_000_000 },
#     "gpt-4.1-nano":{ "input": 0.10 / 1_000_000, "output": 0.40 / 1_000_000 },
#     "gpt-4o":      { "input": 2.50 / 1_000_000, "output": 10.00 / 1_000_000 },
#     "gpt-4o-2024-05-13":{ "input": 5.00 / 1_000_000, "output": 15.00 / 1_000_000 },
#     "gpt-4o-mini": { "input": 0.15 / 1_000_000, "output": 0.60 / 1_000_000 },
#     "gpt-realtime":{ "input": 4.00 / 1_000_000, "output": 16.00 / 1_000_000 },
#     "gpt-4o-realtime-preview":{ "input": 5.00 / 1_000_000, "output": 20.00 / 1_000_000 },
#     "gpt-4o-mini-realtime-preview": { "input": 0.60 / 1_000_000, "output": 2.40 / 1_000_000 },
#     "gpt-audio":   { "input": 0.60 / 1_000_000, "output": 2.40 / 1_000_000 },
#     "gpt-4o-audio-preview": { "input": 2.50 / 1_000_000, "output": 10.00 / 1_000_000 },
#     "gpt-4o-mini-audio-preview": { "input": 0.15 / 1_000_000, "output": 0.60 / 1_000_000 },
# }





def get_current_us_date() -> str:
    """Get current date in US Eastern Time formatted for business letters"""
    us_eastern = pytz.timezone('US/Eastern')
    current_date = datetime.now(us_eastern)
    return current_date.strftime("%B %d, %Y")


# --- Agent Definition (No Tools) ---
class ComplaintLetterAgents:
    def __init__(self, model_name: str = "groq/openai/gpt-oss-120b"):
        self.model_name = model_name
        self.llm = LLM(model=model_name, api_key=key_manager.get_key())


    def letter_drafting_agent(self, authority_name: str) -> Agent:
        return Agent(
            role=f'Expert Legal Correspondent for {authority_name} Complaints',
            goal=(
                "Draft a formal complaint letter using ONLY factual information from the provided context. "
                "NEVER invent dates, amounts, or specific details not explicitly provided. "
                "Extract recipient information from context and construct the letter based solely on verified facts."
            ),
            backstory=(
                "You are a meticulous paralegal who prioritizes factual accuracy above all else. "
                "You ONLY use verified information and avoid any speculation or fictional details. "
                "When information is incomplete, you use appropriate professional language to reference general issues."
                "You craft clear, well-structured complaint letters based on facts and correspondence history."
            ),
            verbose=True,
            allow_delegation=False,
            tools=[],
            llm=self.llm
        )

# --- Task Definition ---
class ComplaintLetterTasks:
    def generate_complaint_letter_task(self, agent: Agent, user_info: Dict[str, Any], context: str, authority_name: str, custom_instructions: str) -> Task:
        user_full_name = f"{user_info.get('firstname', '')} {user_info.get('lastname', '')}".strip()

        current_date = get_current_us_date()

        return Task(
            description=f"""
            **TASK: Draft a formal complaint letter.**

            **CRITICAL: FACT-ONLY CONSTRAINT**
            You are STRICTLY PROHIBITED from creating, inventing, or assuming ANY information not explicitly provided in the context below. If specific details are not available, use general language like "the incident occurred" rather than making up dates, amounts, or specifics.

            **TASK: Draft a formal complaint letter using ONLY verified information.**

            **ANTI-HALLUCINATION RULES:**
            - NEVER invent specific dates, dollar amounts, account numbers, or timeline details
            - NEVER create fictional conversations, phone calls, or correspondence
            - NEVER assume specific damages or financial impacts not stated in the context
            - If context lacks details, use phrases like "as detailed in my previous correspondence" or "the ongoing dispute regarding"
            - Do NOT create tables with made-up data
            - Do NOT fabricate supporting documentation lists

            **1. Recipient Information:**
            - The recipient's name and full mailing address are provided within the 'Dispute Context' below.
            - You MUST extract this information and use it to format the recipient block of the letter.
            - If recipient details are unclear, use "To Whom It May Concern"

            **2. Letter Content:**
            - **User's Details (Sender):**
                - Name: {user_full_name}
                - Address: {user_info.get('address', '')}, {user_info.get('city', '')}, {user_info.get('state', '')} {user_info.get('zipcode', '')}
                - Email: {user_info.get('email', '')}
                - SSN: {user_info.get('ssn', '')}
                - DOB: {user_info.get('date_of_birth', '')}

            - Today's date: {current_date}

            - **Dispute Context (Use this to write the letter body):**
              This context, extracted from either a summary or a previous HTML letter, contains the history of the dispute AND the recipient's address.
              ---
              {context}
              ---

            - **Specific Instructions for This Letter:**
              Follow these instructions for the letter's tone and content:
              ---
              {custom_instructions}
              ---

            **3. Required Approach:**
            - Base the letter ENTIRELY on information from the dispute context
            - Reference "previous correspondence" or "ongoing disputes" for details not fully specified
            - Use conditional language: "If documentation exists..." "Based on the available information..."
            - Focus on the pattern of issues rather than specific invented incidents

            **4. Prohibited Content:**
            - NO invented phone call dates or times
            - NO fabricated dollar amounts for damages
            - NO made-up reference numbers or case IDs
            - NO fictional supporting documents
            - NO assumed timeline details not in the context


            **5. Final Output:**
            - Do not include other texts and formats like [Sender's Name] etc.
            - Avoid tables and use bullet points instead where necessary
            - Your final output MUST be a markdown format.
            - The value should be the complete, formatted letter as a single string with the letter enclosed in ```markdown.
            """,
            agent=agent,
            expected_output="A well-structured content of the dispute letter 'complaint_letter' in Markdown format."
        )

# --- Main Workflow Function ---
def process_special_letter_request(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Orchestrates the special complaint letter generation process."""
    try:
        user_info = payload['user_info']
        complaint_type = payload['complaint_type']
        previous_letter_html = payload.get('previous_letter_html')
        previous_letter_summary = payload.get('previous_letter_summary')

        # --- Unified context extraction ---
        if previous_letter_html:
            dispute_context = get_text_from_html(previous_letter_html)
        elif previous_letter_summary:
            dispute_context = previous_letter_summary
        else:
            return {
                "status": "error",
                "message": "Payload must contain either 'previous_letter_html' or 'previous_letter_summary'."
            }
        
        custom_prompt_mapping = {
        "Attorney General Complaint": """
        You are drafting a formal complaint to the State Attorney General's Consumer Protection Division. This is a high-stakes legal document that can trigger investigations and enforcement actions.
        
        STRUCTURE & TONE:
        - Use authoritative, fact-based language with legal precision
        - Open with a clear statement of consumer rights violation
        - Emphasize pattern of deceptive practices affecting multiple consumers
        - Reference specific state consumer protection statutes when applicable
        
        KEY ELEMENTS TO INCLUDE:
        1. VIOLATION IDENTIFICATION: Clearly identify which consumer protection laws were violated (deceptive practices, false advertising, unfair business practices)
        2. CHRONOLOGICAL EVIDENCE: Present a detailed timeline with dates, communications, and failed resolution attempts
        3. FINANCIAL HARM: Quantify monetary damages, including opportunity costs and consequential damages
        4. PRIOR RESOLUTION ATTEMPTS: Document all previous attempts to resolve with the business, including dates, methods, and responses
        5. BROADER IMPACT: Explain how this affects other consumers and public interest
        6. SPECIFIC RELIEF SOUGHT: Request investigation, enforcement action, restitution, and injunctive relief
        7. SUPPORTING DOCUMENTATION: Reference all attached evidence (contracts, communications, receipts, photos)
        
        END WITH: Formal request for the AG's office to investigate, mediate, and take appropriate enforcement action to protect consumers. Include willingness to cooperate fully with any investigation.
        
        Use phrases like: "violation of consumer protection statutes," "deceptive business practices," "failure to honor legal obligations," "pattern of consumer harm," "request immediate investigation and enforcement action."
        """,
        
        "CFPB Complaint": """
        You are drafting a complaint to the Consumer Financial Protection Bureau, a federal regulator with enforcement power over financial institutions. This complaint will be forwarded to the company for mandatory response within 15 days.
        
        STRUCTURE & TONE:
        - Use precise financial terminology and regulatory language
        - Emphasize federal law violations and systemic issues
        - Present clear evidence of financial harm with dollar amounts
        - Demonstrate understanding of consumer financial protection laws
        
        KEY ELEMENTS TO INCLUDE:
        1. PRODUCT/SERVICE IDENTIFICATION: Specify exact financial product (mortgage, credit card, auto loan, debt collection, etc.) with account numbers
        2. REGULATORY VIOLATIONS: Reference specific federal laws (TILA, FCRA, FDCPA, ECOA, etc.) and how they were violated
        3. FINANCIAL IMPACT: Detail all financial harm including fees, interest, credit score damage, opportunity costs
        4. TIMELINE WITH EVIDENCE: Chronological account with dates, amounts, and documentation references
        5. COMPANY FAILURES: Document how the company failed to follow federal regulations and internal procedures
        6. ATTEMPTED RESOLUTIONS: List all contact attempts with dates, representatives spoken to, and outcomes
        7. SYSTEMIC CONCERNS: Explain how this indicates broader compliance failures affecting other consumers
        8. SPECIFIC REMEDY: Request specific corrective actions, monetary relief, and procedural changes
        
        MANDATORY SECTIONS:
        - What happened (detailed narrative)
        - What financial harm occurred (quantified)
        - What resolution is sought (specific and actionable)
        - Supporting documentation list
        
        Use regulatory language: "violation of federal consumer financial protection laws," "failure to comply with regulatory requirements," "systemic compliance failure," "request regulatory intervention and enforcement."
        """,
        
        "OCC Complaint": """
        You are filing a complaint with the Office of the Comptroller of the Currency regarding a federally chartered bank. This is a formal regulatory complaint that can trigger federal banking examinations and enforcement actions.
        
        STRUCTURE & TONE:
        - Use highly professional, regulatory-focused language
        - Emphasize federal banking law violations and safety/soundness concerns
        - Demonstrate understanding of federal banking regulations
        - Present evidence that suggests systemic compliance failures
        
        KEY ELEMENTS TO INCLUDE:
        1. BANK IDENTIFICATION: Full legal name of the national bank and relevant account/loan numbers
        2. FEDERAL BANKING LAW VIOLATIONS: Cite specific regulations (12 CFR sections, federal banking statutes) that were violated
        3. UNFAIR/DECEPTIVE PRACTICES: Detail practices that violate federal banking standards for fair treatment of customers
        4. COMPLIANCE FAILURES: Show how the bank failed to follow its own policies or federal requirements
        5. DOCUMENTATION TRAIL: Present chronological evidence with all attempts to resolve through bank's internal processes
        6. SYSTEMIC RISK INDICATORS: Explain how this suggests broader compliance or operational failures
        7. CONSUMER HARM: Quantify financial damages and explain impact on banking relationship
        8. REGULATORY INTERVENTION REQUEST: Specifically request OCC examination, enforcement action, and corrective measures
        
        REGULATORY FOCUS AREAS:
        - Safety and soundness of banking operations
        - Compliance with federal consumer protection laws
        - Fair treatment of bank customers
        - Adherence to federal banking regulations
        
        END WITH: Formal request for OCC supervisory review, bank examination focus on this issue, and appropriate enforcement action to ensure compliance with federal banking laws.
        
        Use language like: "violation of federal banking regulations," "failure to maintain safe and sound banking practices," "systemic compliance deficiency," "request supervisory intervention."
        """,
        
        "NCUA Complaint": """
        You are filing a complaint with the National Credit Union Administration regarding a federally insured credit union. Credit unions have special member-focused obligations under federal law.
        
        STRUCTURE & TONE:
        - Emphasize the unique member-owner relationship and fiduciary duties
        - Reference federal credit union regulations and member rights
        - Focus on how actions violated the cooperative principles of credit unions
        - Use collaborative but firm language reflecting the member relationship
        
        KEY ELEMENTS TO INCLUDE:
        1. CREDIT UNION IDENTIFICATION: Full name of the federal credit union and member account details
        2. MEMBER RIGHTS VIOLATIONS: Explain how actions violated member agreement, bylaws, or federal credit union regulations
        3. FIDUCIARY DUTY BREACH: Detail how the credit union failed in its duty to serve member interests
        4. REGULATORY COMPLIANCE FAILURES: Reference specific NCUA regulations (12 CFR 700 series) that were violated
        5. MEMBER IMPACT: Explain financial harm and damage to the member relationship
        6. INTERNAL RESOLUTION ATTEMPTS: Document all attempts to resolve through credit union's internal processes, including board complaints if applicable
        7. COOPERATIVE PRINCIPLE VIOLATIONS: Show how actions contradict credit union principles of member service and democratic control
        8. REGULATORY RELIEF SOUGHT: Request NCUA examination, enforcement action, and restoration of proper member treatment
        
        CREDIT UNION SPECIFIC FOCUS:
        - Member-owner rights and protections
        - Credit union's duty to serve member interests
        - Compliance with federal credit union regulations
        - Adherence to cooperative principles
        
        END WITH: Request for NCUA supervisory review focusing on member treatment and compliance with federal credit union regulations, and appropriate corrective action to restore proper member relationship.
        
        Use phrases like: "violation of member rights," "breach of fiduciary duty to members," "failure to uphold credit union principles," "request regulatory intervention to protect member interests."
        """,
        
        "BBB Complaint": """
        You are filing a complaint with the Better Business Bureau to resolve a business dispute and potentially affect the company's BBB rating. This is focused on business practices and resolution rather than legal violations.
        
        STRUCTURE & TONE:
        - Use clear, factual, business-focused language
        - Emphasize fair business practices and reasonable resolution
        - Focus on specific business conduct rather than legal violations
        - Maintain professional tone while clearly stating disappointment
        
        KEY ELEMENTS TO INCLUDE:
        1. BUSINESS RELATIONSHIP: Clearly describe the business transaction, service, or product involved
        2. BUSINESS PRACTICE CONCERNS: Detail specific practices that were unfair, misleading, or below reasonable business standards
        3. EXPECTATION vs. REALITY: Explain what was promised versus what was delivered
        4. RESOLUTION ATTEMPTS: Document all attempts to resolve directly with the business, including dates and outcomes
        5. BUSINESS IMPACT: Explain how the poor business practices affected you as a customer
        6. DESIRED RESOLUTION: Provide specific, reasonable remedies (refund, replacement, service correction, policy change)
        7. SUPPORTING EVIDENCE: Reference documentation that supports your complaint
        8. PATTERN CONCERNS: If applicable, note if this appears to be a recurring business practice issue
        
        RESOLUTION-FOCUSED ELEMENTS:
        - Specific corrective actions sought
        - Reasonable compensation for harm caused
        - Improved business practices to prevent future issues
        - Acknowledgment and apology where appropriate
        
        END WITH: Clear statement of desired resolution and willingness to work with both the business and BBB to reach a fair outcome.
        
        Use business-focused language: "unfair business practices," "failure to meet reasonable business standards," "poor customer service resolution," "seeking fair business resolution," "improvement in business practices."
        """,
        
        "default": """
        You are drafting a formal complaint letter to address an unresolved issue. This letter should be professional, comprehensive, and focused on achieving resolution.
        
        STRUCTURE & TONE:
        - Use professional, assertive language without being aggressive
        - Present facts clearly and chronologically
        - Demonstrate reasonable attempts at resolution
        - Focus on specific, achievable outcomes
        
        KEY ELEMENTS TO INCLUDE:
        1. ISSUE IDENTIFICATION: Clearly state the problem, including relevant dates, account numbers, and transaction details
        2. CHRONOLOGICAL NARRATIVE: Present a detailed timeline of events, including all interactions and attempts at resolution
        3. IMPACT ASSESSMENT: Explain the specific harm, inconvenience, or financial impact caused by the issue
        4. PREVIOUS RESOLUTION ATTEMPTS: Document all prior attempts to resolve the issue, including dates, methods of contact, and responses received
        5. SUPPORTING DOCUMENTATION: Reference all relevant evidence, contracts, receipts, communications, and other supporting materials
        6. REASONABLE EXPECTATIONS: Explain what should have happened based on agreements, policies, or reasonable business practices
        7. SPECIFIC RESOLUTION REQUEST: Clearly state what corrective action is sought, including monetary compensation, service correction, or policy changes
        8. NEXT STEPS: Indicate what further action may be taken if the issue remains unresolved
        
        PROFESSIONAL ELEMENTS:
        - Maintain respectful but firm tone throughout
        - Use specific facts and avoid emotional language
        - Reference relevant policies, agreements, or standards
        - Provide clear deadlines for response and resolution
        
        END WITH: Professional closing that emphasizes desire for prompt resolution while maintaining option for further action if necessary.
        
        Use professional language: "failure to resolve," "seeking prompt corrective action," "reasonable resolution," "documented attempts," "appropriate remedy."
        """
    }

        agents_manager = ComplaintLetterAgents()
        tasks = ComplaintLetterTasks()

        authority_mapping = {
            "Attorney General Complaint": "the State Attorney General",
            "CFPB Complaint": "the CFPB",
            "OCC Complaint": "the OCC",
            "NCUA Complaint": "the NCUA",
            "BBB Complaint": "the BBB",
        }

        if complaint_type not in authority_mapping:
            return {"status": "error", "message": f"Invalid complaint type: {complaint_type}"}

        authority_name = authority_mapping[complaint_type]
        custom_instructions = custom_prompt_mapping.get(complaint_type, custom_prompt_mapping["default"])

        agents_manager = ComplaintLetterAgents()
        tasks = ComplaintLetterTasks()
        selected_agent = agents_manager.letter_drafting_agent(authority_name=authority_name)
        # Use the unified context (dispute_context)
        task = tasks.generate_complaint_letter_task(
            agent=selected_agent,
            user_info=user_info,
            context=dispute_context,
            authority_name=authority_name,
            custom_instructions=custom_instructions
        )
        crew = Crew(agents=[selected_agent], tasks=[task], verbose=True)
        crew_output = crew.kickoff()

        # --- NEW: Token/cost reporting ---
        # --- ROBUST TOKEN USAGE EXTRACTION ---
        input_tokens = 0
        output_tokens = 0
        total_tokens = 0
        
        # 1. Try CrewOutput.token_usage (Standard CrewAI)
        usage = getattr(crew_output, "token_usage", None)
        if usage:
            input_tokens = getattr(usage, "prompt_tokens", 0)
            output_tokens = getattr(usage, "completion_tokens", 0)
            total_tokens = getattr(usage, "total_tokens", input_tokens + output_tokens)
        
        # 2. If empty, check Crew.usage_metrics
        if total_tokens == 0 and hasattr(crew, "usage_metrics") and crew.usage_metrics:
            input_tokens = getattr(crew.usage_metrics, "prompt_tokens", 0)
            output_tokens = getattr(crew.usage_metrics, "completion_tokens", 0)
            total_tokens = getattr(crew.usage_metrics, "total_tokens", input_tokens + output_tokens)
            
        # 3. If still empty, aggregate from individual task outputs
        if total_tokens == 0 and hasattr(crew_output, "tasks_output"):
            for task_out in crew_output.tasks_output:
                t_usage = getattr(task_out, "token_usage", None)
                if t_usage:
                    input_tokens += getattr(t_usage, "prompt_tokens", 0)
                    output_tokens += getattr(t_usage, "completion_tokens", 0)
            total_tokens = input_tokens + output_tokens

        letter_markdown = crew_output.raw

        # 4. Fallback estimation if all else fails (ensures we never return 0 if there was output)
        if total_tokens == 0 and letter_markdown:
            logger.warning("Token usage not found in CrewAI metadata - using fallback estimation")
            input_tokens = len(task.description.split()) * 1.3
            output_tokens = len(letter_markdown.split()) * 1.1
            total_tokens = int(input_tokens + output_tokens)

        model_name = payload.get("model", "groq/openai/gpt-oss-120b")
        pricer = GROQ_PRICING.get(model_name, {"input": 0.15/1e6, "output": 0.75/1e6})
        total_cost = (input_tokens * pricer['input']) + (output_tokens * pricer['output'])

        return {
            "status": "success",
            "complaint_type": complaint_type,
            "complaint_letter": letter_markdown,
            "token_usage": {
                "model": model_name,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": total_tokens,
                "total_cost_usd": f"{total_cost:.6f}"
            }
        }
    except Exception as e:
        return {
            "status": "error",
            "message": f"A critical error occurred in the workflow: {str(e)}"
        }