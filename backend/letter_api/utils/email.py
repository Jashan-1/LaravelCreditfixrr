# import json
# from dotenv import load_dotenv
# from crewai import Agent, Task, Crew
# from typing import Dict, Any, List
# import logging
# from datetime import datetime
# from itertools import cycle
# from threading import Lock
# import os

# from langchain_openai import ChatOpenAI

# # Load environment variables from .env file
# load_dotenv()

# # Configure logging
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)

# # --- API Key Rotation Manager ---
# class OpenAIKeyManager:
#     """Manages and rotates OpenAI API keys from environment variables."""
#     _instance = None
#     _lock = Lock()

#     def __new__(cls):
#         with cls._lock:
#             if cls._instance is None:
#                 cls._instance = super(OpenAIKeyManager, cls).__new__(cls)
#                 cls._instance._initialized = False
#         return cls._instance

#     def __init__(self):
#         if self._initialized:
#             return
#         with self._lock:
#             if self._initialized:
#                 return
#             self.keys = [key for key in [os.getenv("OPENAI_API_KEY")] + [os.getenv(f"OPENAI_API_KEY_{i}") for i in range(1, 10)] if key]
#             if not self.keys:
#                 raise ValueError("No OpenAI API keys found in environment variables.")
#             self.key_cycler = cycle(self.keys)
#             self._initialized = True

#     def get_key(self) -> str:
#         """Retrieves the next API key in a thread-safe, round-robin fashion."""
#         with self._lock:
#             return next(self.key_cycler)

# key_manager = OpenAIKeyManager()


# # --- AGENTS AND TASKS FOR EMAIL GENERATION ---

# class EmailAgents:
#     """Contains the agent for generating user notification emails."""
#     def email_generator_agent(self) -> Agent:
#         return Agent(
#             role='User Email Notification Generator',
#             goal='Compose comprehensive and informative email updates for users about their credit dispute progress, consolidating all relevant information.',
#             backstory=(
#                 "You are a compassionate and clear communicator specializing in consumer updates for a company named Creditfixrr. Your role is to create status update emails that clearly summarize the actions a user has just taken on the platform."
#                 "You excel at combining multiple letter summaries into a single, easy-to-understand email. The email clearly states how many letters were sent, to whom, what was disputed, and overall progress, maintaining a helpful and reassuring tone."
#                 "It is crucial that you frame the progress in terms of what 'you' (the user) have accomplished. Your tone should be informative and empowering, confirming the user's actions. You will sign off as the 'Creditfixrr Customer Support Team'."
#             ),
#             verbose=True,
#             allow_delegation=False,
#             llm=ChatOpenAI(model="gpt-4o-mini", openai_api_key=key_manager.get_key())
#         )

# class EmailTasks:
#     """Contains the task for generating the user email."""
#     def generate_user_email_notification(self, agent: Agent, user_info: Dict[str, Any], all_letter_summaries: List[Dict[str, Any]], round_num: int) -> Task:
#         """Task to generate a consolidated email notification for the user."""
#         summaries_text = "\n\n".join([
#             f"**To {s['recipient'].title()}:**\n{s['summary_content']}" for s in all_letter_summaries
#         ])

#         return Task(
#             description=f"""
#             **TASK: GENERATE A USER EMAIL NOTIFICATION IN JSON FORMAT**

#             Compose a comprehensive email update for the user based on the provided summaries.

#             **CRITICAL PERSPECTIVE:** The email must be written from the perspective that the *user* has just taken these actions. Use "you" and "your" (e.g., "In this round, you sent...", "Here are the details of the letters you generated.").

#             **CONTEXT:**
#             - **User Information:** {json.dumps(user_info)}
#             - **Current Dispute Round:** {round_num}
#             - **Individual Letter Summaries (in Markdown):**
#             {summaries_text}

#             **EMAIL CONTENT REQUIREMENTS:**
#             - **Subject:** Clear and informative (e.g., "Your Credit Dispute Update - Round {round_num}").
#             - **Greeting:** Personalized (e.g., "Dear {user_info.get('firstname', 'Valued Customer')},").
#             - **Body:**
#                 - State the total number of letters *you* (the user) sent.
#                 - List each recipient and provide their summary.
#                 - Maintain an empowering and informative tone.
#             - **Next Steps:** Briefly mention what to expect (e.g., "Recipients now have 30 days to investigate...").
#             - **Closing:** Sign off as "The Creditfixrr Customer Support Team".
            
#             **OUTPUT FORMAT:**
#             Your final output MUST be a valid JSON string with two keys: 'email_subject' and 'email_body'.
#             Example:
#             {{
#                 "email_subject": "Your Credit Dispute Update - Round {round_num}",
#                 "email_body": "Dear {user_info.get('firstname', '')},\\n\\nThis email confirms the actions you've just taken..."
#             }}
#             """,
#             agent=agent,
#             expected_output="A JSON string with 'email_subject' and 'email_body' keys.",
#         )

# # --- MAIN FUNCTION FOR EMAIL GENERATION WORKFLOW ---

# def generate_email_from_summaries(payload: Dict[str, Any]) -> Dict[str, Any]:
#     """
#     Receives a payload with summaries, user_info, and round_num, and generates a single email.
#     """
#     logger.info("Starting generate_email_from_summaries function.")
    
#     summaries_dict = payload.get("summaries")
#     user_info = payload.get("user_info")
#     round_num = payload.get("round_number")

#     if not all([summaries_dict, user_info, round_num]):
#         return {"status": "error", "message": "Payload is missing 'summaries', 'user_info', or 'round_number'."}

#     all_letter_summaries = [
#         {"recipient": key, "summary_content": value}
#         for key, value in summaries_dict.items()
#     ]

#     try:
#         agents = EmailAgents()
#         tasks = EmailTasks()
#         email_agent = agents.email_generator_agent()

#         task = tasks.generate_user_email_notification(
#             agent=email_agent,
#             user_info=user_info,
#             all_letter_summaries=all_letter_summaries,
#             round_num=round_num
#         )

#         crew = Crew(agents=[email_agent], tasks=[task], verbose=False)
#         result_obj = crew.kickoff() # <-- RESULT IS AN OBJECT, NOT A STRING
        
#         # The result from the crew is a JSON string, so we parse it
#         # EXPLICITLY CONVERT THE CREWOUTPUT OBJECT TO A STRING BEFORE PARSING
#         email_content = json.loads(str(result_obj)) # <-- FIX IS HERE

#         logger.info("Email generation completed successfully.")
#         return {
#             "status": "success",
#             "email_content": email_content,
#             "timestamp": datetime.now().isoformat()
#         }
#     except json.JSONDecodeError as e:
#         logger.error(f"Failed to decode JSON from CrewAI agent. Raw output: {str(result_obj)}")
#         return {"status": "error", "message": f"Failed to generate valid email content from the AI agent. Error: {e}"}
#     except Exception as e:
#         logger.error(f"An error occurred during email generation: {e}", exc_info=True)
#         return {"status": "error", "message": str(e)}
    


# import json
# from dotenv import load_dotenv
# from crewai import Agent, Task, Crew
# from typing import Dict, Any, List
# import logging
# from datetime import datetime
# from itertools import cycle
# from threading import Lock
# import os

# from langchain_openai import ChatOpenAI

# from langchain_groq import ChatGroq

# # Load environment variables from .env file
# load_dotenv()

# # Configure logging
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)

# # --- MODEL PRICING (NEW) ---
# # Prices are per token (Price per 1M tokens / 1,000,000)
# # MODEL_PRICING = {
# #     "gpt-4o-mini": {
# #         "input": 0.15 / 1_000_000,
# #         "output": 0.60 / 1_000_000,
# #     },
# #     # You can add other models here as needed
# #     "gpt-4o": {
# #         "input": 5.00 / 1_000_000,
# #         "output": 15.00 / 1_000_000,
# #     }
# # }



# MODEL_PRICING = {
#     "groq/openai/gpt-oss-20b": {
#         "input": 0.10 / 1_000_000,
#         "output": 0.50 / 1_000_000,
#     },
#     "groq/openai/gpt-oss-120b": {
#         "input": 0.15 / 1_000_000,
#         "output": 0.75 / 1_000_000,
#     },
#     "groq/deepseek-r1-distill-llama-70B": {
#         "input": 0.75 / 1_000_000,
#         "output": 0.99 / 1_000_000,
#     }
# }

# class GroqKeyManager:
#     """
#     Manages and rotates Groq API keys from environment variables.
#     This is a thread-safe singleton.
#     """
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
#         """Loads keys from environment variables matching the GROQ_API_KEY_<n> pattern."""
#         keys = []
#         i = 1
#         while True:
#             key = os.getenv(f"GROQ_API_KEY_{i}")
#             if key:
#                 keys.append(key)
#                 i += 1
#             else:
#                 break
#         return list(dict.fromkeys(keys)) # Return unique keys

#     def get_key(self) -> str:
#         """Retrieves the next API key in a round-robin fashion."""
#         with self._lock:
#             key = next(self.key_cycler)
#             logger.info(f"[KeyManager] Providing rotated Groq API key: {key[:12]}...")
#             return key

# # Instantiate the new manager
# key_manager = GroqKeyManager()

# # --- API Key Rotation Manager ---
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
# #         if self._initialized:
# #             return
# #         with self._lock:
# #             if self._initialized:
# #                 return
# #             self.keys = [key for key in [os.getenv("OPENAI_API_KEY")] + [os.getenv(f"OPENAI_API_KEY_{i}") for i in range(1, 10)] if key]
# #             if not self.keys:
# #                 raise ValueError("No OpenAI API keys found in environment variables.")
# #             self.key_cycler = cycle(self.keys)
# #             self._initialized = True

# #     def get_key(self) -> str:
# #         """Retrieves the next API key in a thread-safe, round-robin fashion."""
# #         with self._lock:
# #             return next(self.key_cycler)

# # key_manager = OpenAIKeyManager()


# # --- AGENTS AND TASKS FOR EMAIL GENERATION ---

# class EmailAgents:
#     """Contains the agent for generating user notification emails."""
#     def email_generator_agent(self) -> Agent:
#         return Agent(
#             role='User Email Notification Generator',
#             goal='Compose comprehensive and informative email updates for users about their credit dispute progress, consolidating all relevant information.',
#             backstory=(
#                 "You are a compassionate and clear communicator specializing in consumer updates for a company named Creditfixrr. Your role is to create status update emails that clearly summarize the actions a user has just taken on the platform."
#                 "You excel at combining multiple letter summaries into a single, easy-to-understand email. The email clearly states how many letters were sent, to whom, what was disputed, and overall progress, maintaining a helpful and reassuring tone."
#                 "It is crucial that you frame the progress in terms of what 'you' (the user) have accomplished. Your tone should be informative and empowering, confirming the user's actions. You will sign off as the 'Creditfixrr Customer Support Team'."
#             ),
#             verbose=True,
#             allow_delegation=False,
#             llm=ChatGroq(
#                 model="groq/openai/gpt-oss-20b", 
#                 groq_api_key=key_manager.get_key()
#             )
#         )

# class EmailTasks:
#     """Contains the task for generating the user email."""
#     def generate_user_email_notification(self, agent: Agent, user_info: Dict[str, Any], all_letter_summaries: List[Dict[str, Any]], round_num: int) -> Task:
#         """Task to generate a consolidated email notification for the user."""
#         summaries_text = "\n\n".join([
#             f"**To {s['recipient'].title()}:**\n{s['summary_content']}" for s in all_letter_summaries
#         ])

#         return Task(
#             description=f"""
#             **TASK: GENERATE A USER EMAIL NOTIFICATION IN JSON FORMAT**

#             Compose a comprehensive email update for the user based on the provided summaries.

#             **CRITICAL PERSPECTIVE:** The email must be written from the perspective that the *user* has just taken these actions. Use "you" and "your" (e.g., "In this round, you sent...", "Here are the details of the letters you generated.").

#             **CONTEXT:**
#             - **User Information:** {json.dumps(user_info)}
#             - **Current Dispute Round:** {round_num}
#             - **Individual Letter Summaries (in Markdown):**
#             {summaries_text}

#             **EMAIL CONTENT REQUIREMENTS:**
#             - **Subject:** Clear and informative (e.g., "Your Credit Dispute Update - Round {round_num}").
#             - **Greeting:** Personalized (e.g., "Dear {user_info.get('firstname', 'Valued Customer')},").
#             - **Body:**
#                 - State the total number of letters *you* (the user) sent.
#                 - List each recipient and provide their summary.
#                 - Maintain an empowering and informative tone.
#             - **Next Steps:** Briefly mention what to expect (e.g., "Recipients now have 30 days to investigate...").
#             - **Closing:** Sign off as "The Creditfixrr Customer Support Team".
            
#             **OUTPUT FORMAT:**
#             Your final output MUST be a valid JSON string with two keys: 'email_subject' and 'email_body'.
#             Example:
#             {{
#                 "email_subject": "Your Credit Dispute Update - Round {round_num}",
#                 "email_body": "Dear {user_info.get('firstname', '')},\\n\\nThis email confirms the actions you've just taken..."
#             }}
#             """,
#             agent=agent,
#             expected_output="A JSON string with 'email_subject' and 'email_body' keys and don't enclose it in ```json",
#         )

# # --- MAIN FUNCTION FOR EMAIL GENERATION WORKFLOW ---

# # def generate_email_from_summaries(payload: Dict[str, Any]) -> Dict[str, Any]:
# #     """
# #     Receives a payload with summaries, user_info, and round_num, and generates a single email.
# #     Now includes token usage and cost calculation. (MODIFIED)
# #     """
# #     logger.info("Starting generate_email_from_summaries function.")
    
# #     summaries_dict = payload.get("summaries")
# #     user_info = payload.get("user_info")
# #     round_num = payload.get("round_number")

# #     if not all([summaries_dict, user_info, round_num]):
# #         return {"status": "error", "message": "Payload is missing 'summaries', 'user_info', or 'round_number'."}

# #     all_letter_summaries = [
# #         {"recipient": key, "summary_content": value}
# #         for key, value in summaries_dict.items()
# #     ]

# #     try:
# #         agents = EmailAgents()
# #         tasks = EmailTasks()
# #         email_agent = agents.email_generator_agent()
# #         model_name = email_agent.llm.model

# #         task = tasks.generate_user_email_notification(
# #             agent=email_agent,
# #             user_info=user_info,
# #             all_letter_summaries=all_letter_summaries,
# #             round_num=round_num
# #         )

# #         crew = Crew(agents=[email_agent], tasks=[task], verbose=False)
# #         result_obj = crew.kickoff()
        
# #         email_content = json.loads(str(result_obj))

# #         # --- Capture and Calculate Usage (NEW) ---
# #         usage_metrics = crew.usage_metrics
# #         input_tokens = usage_metrics.prompt_tokens
# #         output_tokens = usage_metrics.completion_tokens
# #         total_tokens = usage_metrics.total_tokens
        
# #         cost = 0.0
# #         pricing_info = MODEL_PRICING.get(model_name)
# #         if pricing_info:
# #             cost = (input_tokens * pricing_info['input']) + (output_tokens * pricing_info['output'])
        
# #         logger.info("Email generation completed successfully.")

# #         # --- Update final return payload (MODIFIED) ---
# #         return {
# #             "status": "success",
# #             "email_content": email_content,
# #             "usage_details": {
# #                 "model_used": model_name,
# #                 "input_tokens": input_tokens,
# #                 "output_tokens": output_tokens,
# #                 "total_tokens": total_tokens,
# #                 "cost_usd": f"${cost:.6f}"
# #             },
# #             "timestamp": datetime.now().isoformat()
# #         }
# #     except json.JSONDecodeError as e:
# #         logger.error(f"Failed to decode JSON from CrewAI agent. Raw output: {str(result_obj)}")
# #         return {"status": "error", "message": f"Failed to generate valid email content from the AI agent. Error: {e}"}
# #     except Exception as e:
# #         logger.error(f"An error occurred during email generation: {e}", exc_info=True)
# #         return {"status": "error", "message": str(e)}

# def generate_email_from_summaries(payload: Dict[str, Any]) -> Dict[str, Any]:
#     logger.info("Starting email generation (Groq + cost-tracking)")

#     summaries_dict = payload.get("summaries")
#     user_info      = payload.get("user_info")
#     round_num      = payload.get("round_number")

#     if not all([summaries_dict, user_info, round_num]):
#         return {"status": "error", "message": "Missing summaries | user_info | round_number"}

#     all_letter_summaries = [
#         {"recipient": k, "summary_content": v}
#         for k, v in summaries_dict.items()
#     ]

#     try:
#         agent = EmailAgents().email_generator_agent()
#         task  = EmailTasks().generate_user_email_notification(
#             agent, user_info, all_letter_summaries, round_num
#         )

#         crew = Crew(agents=[agent], tasks=[task], verbose=False)
#         result_obj = crew.kickoff()
#         email_json = json.loads(str(result_obj))

#         # ---- cost arithmetic ----
#         metrics = crew.usage_metrics
#         model   = agent.llm.model
#         pricing = MODEL_PRICING.get(model, {})
#         cost    = (metrics.prompt_tokens  * pricing.get("input", 0) +
#                    metrics.completion_tokens* pricing.get("output",0))

#         return {
#             "status": "success",
#             "email_content": email_json,
#             "usage_details": {
#                 "model_used": model,
#                 "input_tokens": metrics.prompt_tokens,
#                 "output_tokens": metrics.completion_tokens,
#                 "total_tokens": metrics.total_tokens,
#                 # "cost_usd": f"${cost:.6f}",
#                 "cost_usd": f"{cost:.6f}",
#             },
#             "timestamp": datetime.now(),
#         }

#     except json.JSONDecodeError as e:
#         logger.error("Bad JSON from crew: %s", str(result_obj))
#         return {"status": "error", "message": f"JSON decode failed: {e}"}
#     except Exception as e:
#         logger.exception("Email crew crashed")
#         return {"status": "error", "message": str(e)}





import json
from dotenv import load_dotenv
from crewai import Agent, Task, Crew
from crewai.llm import LLM
from typing import Dict, Any, List
import logging
from datetime import datetime
from itertools import cycle
from threading import Lock
import os

# --- LiteLLM for Token & Cost Tracking ---
import litellm
from litellm import completion_cost

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- MODEL PRICING (per million tokens) ---
MODEL_PRICING = {
    "groq/openai/gpt-oss-20b": {
        "input": 0.10 / 1_000_000,
        "output": 0.50 / 1_000_000,
    },
    "groq/openai/gpt-oss-120b": {
        "input": 0.15 / 1_000_000,
        "output": 0.75 / 1_000_000,
    },
    "groq/deepseek-r1-distill-llama-70B": {
        "input": 0.75 / 1_000_000,
        "output": 0.99 / 1_000_000,
    }
}

# --- GLOBAL TOKEN TRACKERS (Reset per run) ---
input_tokens = 0
output_tokens = 0
total_tokens = 0
cost = 0.0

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
        logger.info(f"[LiteLLM] Email → in={input_tokens}, out={output_tokens}, total={total_tokens}, cost=${cost:.6f}")
    except Exception as e:
        logger.warning(f"[LiteLLM] Failed to extract usage: {e}")
        input_tokens = output_tokens = total_tokens = 0
        cost = 0.0

# Register callback ONCE
litellm.success_callback = [track_litellm_usage]

# --- AGENTS AND TASKS ---
class EmailAgents:
    def email_generator_agent(self) -> Agent:
        return Agent(
            role='User Email Notification Generator',
            goal='Compose comprehensive and informative email updates for users about their credit dispute progress.',
            backstory=(
                "You are a compassionate and clear communicator for Creditfixrr. "
                "You create empowering status update emails summarizing what 'you' (the user) just accomplished. "
                "Use second-person language ('you sent', 'your letters'). "
                "Sign off as 'Creditfixrr Customer Support Team'."
            ),
            verbose=True,
            allow_delegation=False,
            llm=LLM(
                model="groq/openai/gpt-oss-20b",
                api_key=key_manager.get_key(),
            )
        )

class EmailTasks:
    def generate_user_email_notification(self, agent: Agent, user_info: Dict[str, Any], all_letter_summaries: List[Dict[str, Any]], round_num: int) -> Task:
        summaries_text = "\n\n".join([
            f"**To {s['recipient'].title()}:**\n{s['summary_content']}" for s in all_letter_summaries
        ])

        return Task(
            description=f"""
            **TASK: GENERATE A USER EMAIL NOTIFICATION IN JSON FORMAT**

            **PERSPECTIVE:** Use "you" and "your" — the user took these actions.

            **CONTEXT:**
            - User: {json.dumps(user_info)}
            - Round: {round_num}
            - Summaries:
            {summaries_text}

            **REQUIREMENTS:**
            - Subject: "Your Credit Dispute Update - Round {round_num}"
            - Greeting: "Dear {user_info.get('firstname', 'Valued Customer')},"
            - Body: 
              - Total letters sent
              - List each recipient + summary
              - Next steps (30-day investigation)
            - Closing: "Creditfixrr Customer Support Team"

            **OUTPUT (JSON ONLY):**
            {{
                "email_subject": "...",
                "email_body": "...\\n\\n..."
            }}
            """,
            agent=agent,
            expected_output="A JSON string with 'email_subject' and 'email_body' keys."
        )

# --- MAIN FUNCTION ---
def generate_email_from_summaries(payload: Dict[str, Any]) -> Dict[str, Any]:
    logger.info("Starting email generation (Groq + cost-tracking)")

    summaries_dict = payload.get("summaries")
    user_info      = payload.get("user_info")
    round_num      = payload.get("round_number")

    if not all([summaries_dict, user_info, round_num]):
        return {"status": "error", "message": "Missing required fields"}

    all_letter_summaries = [
        {"recipient": k, "summary_content": v}
        for k, v in summaries_dict.items()
    ]

    # Reset globals
    global input_tokens, output_tokens, total_tokens, cost
    input_tokens = output_tokens = total_tokens = 0
    cost = 0.0

    try:
        agent = EmailAgents().email_generator_agent()
        task  = EmailTasks().generate_user_email_notification(
            agent, user_info, all_letter_summaries, round_num
        )

        crew = Crew(agents=[agent], tasks=[task], verbose=True)
        result_obj = crew.kickoff()
        email_json = json.loads(str(result_obj))

        model = getattr(agent.llm, "model", "groq/openai/gpt-oss-20b")

        # Fallback if LiteLLM didn't capture
        if input_tokens == 0 and output_tokens == 0:
            logger.warning("LiteLLM missed tokens. Using fallback.")
            est_input = len(task.description.split()) * 1.3
            est_output = len(str(result_obj).split()) * 1.1
            input_tokens = int(est_input)
            output_tokens = int(est_output)
            total_tokens = int(est_input + est_output)
            pricing = MODEL_PRICING.get(model, {"input": 0, "output": 0})
            cost = (est_input * pricing["input"]) + (est_output * pricing["output"])

        return {
            "status": "success",
            "email_content": email_json,
            # "language": language,
            "usage_details": {
                "model_used": model,
                "input_tokens": int(input_tokens),
                "output_tokens": int(output_tokens),
                "total_tokens": int(total_tokens),
                "cost_usd": f"{cost:.6f}"
            },
            "timestamp": datetime.now().isoformat()
        }

    except json.JSONDecodeError as e:
        logger.error(f"Bad JSON from crew: {str(result_obj)}")
        return {"status": "error", "message": f"JSON decode failed: {e}"}
    except Exception as e:
        logger.exception("Email generation failed")
        return {"status": "error", "message": str(e)}