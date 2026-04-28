
import json
import os
import re
from dotenv import load_dotenv
from crewai import Agent, Task, Crew
from crewai.llm import LLM
from typing import Dict, Any
import logging
from datetime import datetime
import concurrent.futures
from itertools import cycle
from threading import Lock

#from langchain_openai import ChatOpenAI
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

import litellm
from litellm import completion_cost
from typing import Optional

# Load environment variables from .env file
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


# Global trackers for LiteLLM callback
input_tokens = 0
output_tokens = 0
total_tokens = 0
cost = 0.0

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


# === LITE LLM CALLBACK SETUP ===
def track_litellm_usage(response):
    global input_tokens, output_tokens, total_tokens, cost
    try:
        usage = response.get("usage", {})
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)
        total_tokens = usage.get("total_tokens", 0)
        cost = completion_cost(response)
        logger.info(f"[LiteLLM] Tokens → in={input_tokens}, out={output_tokens}, total={total_tokens}, cost={cost:.6f}")
    except Exception as e:
        logger.warning(f"LiteLLM callback error: {e}")

# Register globally
litellm.success_callback = [track_litellm_usage]

# Instantiate the new manager
key_manager = GroqKeyManager()


# --- CUSTOM CALLBACK HANDLER FOR GROQ TOKEN USAGE ---
class GroqTokenUsageCallback(BaseCallbackHandler):
    """Custom callback handler to capture token usage from Groq API responses."""
    
    def __init__(self):
        super().__init__()
        self.usage_data = {
            "input": 0,
            "output": 0,
            "total": 0
        }
    
    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        """Called when LLM finishes, captures token usage from response."""
        try:
            # Check llm_output for token usage
            if hasattr(response, 'llm_output') and response.llm_output:
                usage = response.llm_output.get('token_usage', {})
                if usage:
                    self.usage_data["input"] = usage.get('prompt_tokens', usage.get('input_tokens', 0))
                    self.usage_data["output"] = usage.get('completion_tokens', usage.get('output_tokens', 0))
                    self.usage_data["total"] = usage.get('total_tokens', 0)
            
            # Check response generations for metadata
            if hasattr(response, 'generations') and response.generations:
                for generation_list in response.generations:
                    for generation in generation_list:
                        if hasattr(generation, 'message') and hasattr(generation.message, 'response_metadata'):
                            metadata = generation.message.response_metadata
                            if metadata:
                                usage = metadata.get('token_usage', metadata.get('usage', {}))
                                if usage:
                                    self.usage_data["input"] = usage.get('prompt_tokens', usage.get('input_tokens', 0))
                                    self.usage_data["output"] = usage.get('completion_tokens', usage.get('output_tokens', 0))
                                    self.usage_data["total"] = usage.get('total_tokens', 0)
            
            if self.usage_data["input"] > 0 or self.usage_data["output"] > 0:
                logger.info(f"Callback captured token usage: {self.usage_data}")
        except Exception as e:
            logger.debug(f"Error in callback: {e}")
    
    def get_usage(self) -> Dict[str, int]:
        """Return the captured usage data."""
        if self.usage_data["total"] == 0 and (self.usage_data["input"] > 0 or self.usage_data["output"] > 0):
            self.usage_data["total"] = self.usage_data["input"] + self.usage_data["output"]
        return self.usage_data.copy()


# --- AGENTS AND TASKS FOR SUMMARIZATION ---

class SummarizationAgents:
    """Contains the agent needed for summarizing letters."""
    def letter_summarizer_agent(self, callback_handler=None) -> Agent:
        llm_kwargs: Dict[str, Any] = {
            "model": "groq/openai/gpt-oss-120b",
            "api_key": key_manager.get_key(),
        }
        if callback_handler:
            llm_kwargs["callbacks"] = [callback_handler]
        llm = LLM(**llm_kwargs)

        return Agent(
            role='Dispute Letter Summarizer',
            goal='Condense detailed dispute letters into concise, actionable summaries for user notification, highlighting key issues and outcomes.',
            backstory=(
                "You are an expert summarizer with a legal background, specifically in credit repair. "
                "You can distill complex dispute letters into clear, 200-300 word summaries, "
                "capturing the essence of the dispute, the specific accounts involved, the round of dispute, "
                "and the core violations claimed. Your summaries are designed to inform consumers effectively."
                "Generate the summaries in second person perspective, alaways mention 'you' and 'your' in the summary."
                "Make sure to capture all the metro-2 base segment codes (if any), all consumer laws, and all FCRA sections violated along with the specifications and reasons which can aid in the making of the next round of dispute letter."
                "Avoid tables and keep details in bullet points or small paragraphs."
            ),
            verbose=True,
            allow_delegation=False,
            llm=llm
        )

class SummarizationTasks:
    """Contains the task definition for summarizing a letter."""
    def summarize_dispute_letter(self, agent: Agent, letter_content: str, round_num: int, language: str = "English") -> Task:
        """
        Task to summarize a single dispute letter using only the available content.
        """
        recipient_name = "Recipient"
        letter_date = datetime.now().strftime("%B %d, %Y")
        
        recipient_match = re.search(r"Date:.*\n\n(.*)", letter_content)
        if recipient_match:
            recipient_name = recipient_match.group(1).strip()

        date_match = re.search(r"Date: (.*)", letter_content)
        if date_match:
            letter_date = date_match.group(1).strip()

        return Task(
            description=f"""
            **TASK: SUMMARIZE THE PROVIDED DISPUTE LETTER IN {language.upper()}**

            Analyze the letter content below and create a concise summary (200-300 words). 
            
            **LANGUAGE INSTRUCTION:** The input letter is in English, but your output summary MUST be written in **{language.upper()}**.

            **LETTER CONTENT TO SUMMARIZE:**
            ```markdown
            {letter_content}
            ```

            **CONTEXT:**
            - **Recipient:** {recipient_name}
            - **Round Number:** {round_num}
            - **Date of Letter:** {letter_date}

            **SUMMARY REQUIREMENTS:**
            1.  Start with a clear heading in {language}, like `## Summary of Dispute to {recipient_name}`.
            2.  State the main purpose: A Round {round_num} dispute was sent on {letter_date}.
            3.  List the primary accounts or items disputed in the letter.
            4.  For each account, briefly mention the core reason for the dispute (e.g., "inaccurate future date," "missing information").
            5.  Capture any specific legal bases mentioned, such as FCRA sections or Metro-2 codes.
            6.  Maintain a professional and informative tone.
            7.  **Perspective:** Generate the summary in the **second person** (address the user as "You" or the equivalent in {language}). 
               - Example: "You noted an inquiry..." -> Spanish: "Usted señaló una consulta..."
            8.  The final output must be a single, well-structured Markdown string in {language}.
            """,
            agent=agent,
            expected_output=f"A well-structured summary of the dispute letter in Markdown format written in {language}.",
        )   

# --- HELPER AND MAIN FUNCTION FOR SUMMARIZATION WORKFLOW ---

# --- LITE LLM TOKEN TRACKING (GUARANTEED) ---
input_tokens = output_tokens = total_tokens = 0
cost = 0.0

def track_litellm_usage(response):
    global input_tokens, output_tokens, total_tokens, cost
    try:
        # Extract usage from LiteLLM response
        usage = response.get("usage", {})
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)
        total_tokens = usage.get("total_tokens", 0)
        
        # Calculate cost using LiteLLM's built-in function
        cost = completion_cost(response)
        logger.info(f"LiteLLM tracked: input={input_tokens}, output={output_tokens}, total={total_tokens}, cost={cost:.6f}")
    except Exception as e:
        logger.warning(f"Failed to extract usage from LiteLLM response: {e}")

# Register callback
litellm.success_callback = [track_litellm_usage]


def _run_summary_task(letter_key: str, letter_data: Dict[str, Any], round_num: int, language: str = "English"):
    logger.info(f"Starting summarization for letter: {letter_key}")
    try:
        # --- RESET PER TASK ---
        global input_tokens, output_tokens, total_tokens, cost
        input_tokens = output_tokens = total_tokens = 0
        cost = 0.0

        agents = SummarizationAgents()
        tasks = SummarizationTasks()
        summarizer_agent = agents.letter_summarizer_agent()

        model_name = getattr(summarizer_agent.llm, "model", "groq/openai/gpt-oss-120b")

        letter_content = letter_data.get("letter_content", "")
        cleaned_content = letter_content.replace("```markdown", "").replace("```", "").strip()

        task = tasks.summarize_dispute_letter(
            agent=summarizer_agent,
            letter_content=cleaned_content,
            round_num=round_num,
            language=language
        )

        crew = Crew(agents=[summarizer_agent], tasks=[task], verbose=True)

        # --- RUN CREW ---
        summary_result = crew.kickoff()

        # --- ENSURE CALLBACK RAN ---
        if input_tokens == 0 and output_tokens == 0:
            logger.warning(f"No token usage captured for {letter_key} — fallback estimate?")
            # Optional: Fallback estimation
            input_tokens = len(cleaned_content.split()) * 1.3  # rough estimate
            output_tokens = len(str(summary_result).split()) * 1.1
            total_tokens = int(input_tokens + output_tokens)
            cost = (input_tokens * 0.00000015) + (output_tokens * 0.00000075)  # approx

        return {
            "key": letter_key,
            "summary": str(summary_result),
            "language": language,
            "usage": {
                "model": model_name,
                "input_tokens": int(input_tokens),
                "output_tokens": int(output_tokens),
                "total_tokens": int(total_tokens),
                "cost": round(cost, 8)
            }
        }
    except Exception as e:
        logger.error(f"Error summarizing letter {letter_key}: {e}", exc_info=True)
        return {
            "key": letter_key,
            "summary": "Error: Failed to generate summary.",
            "language": language,
            "usage": {
                "model": model_name if 'model_name' in locals() else "unknown",
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "cost": 0.0
            }
        }

def generate_summaries_from_letters(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Receives a payload with generated letters and creates a summary for each one in parallel.
    Now aggregates token usage and cost.
    """
    logger.info("Starting generate_summaries_from_letters function.")
    
    dispute_letters = payload.get("dispute_letters", {})
    round_num = payload.get("round_number", 1)
    
    # --- Extract Language ---
    language = payload.get("language", "English")
    logger.info(f"Generating Summaries in: {language}")

    model_used = "groq/openai/gpt-oss-120b" # Default model

    if not dispute_letters:
        return {"status": "error", "message": "Payload does not contain any letters to summarize."}

    # --- Initialize trackers ---
    summaries = {}
    per_task_usage = {}
    total_input_tokens = 0
    total_output_tokens = 0
    total_cost = 0.0

    with concurrent.futures.ThreadPoolExecutor() as executor:
        # Pass language to the helper function
        future_to_key = {
            executor.submit(_run_summary_task, key, data, round_num, language): key
            for key, data in dispute_letters.items()
        }

        for future in concurrent.futures.as_completed(future_to_key):
            result = future.result()
            if result:
                # --- Aggregate results ---
                summaries[result["key"]] = result["summary"]
                task_usage = result.get("usage", {})
                if task_usage:
                    per_task_usage[result["key"]] = task_usage
                    total_input_tokens += task_usage.get("input_tokens", 0)
                    total_output_tokens += task_usage.get("output_tokens", 0)
                    total_cost += task_usage.get("cost", 0.0)
                    model_used = task_usage.get("model", model_used)
    
    logger.info("Summarization process completed.")
    
    # --- Format the final payload ---
    return {
        "status": "success",
        "summaries": summaries,
        "language": language,
        "usage_details": {
            "model_used": model_used,
            "totals": {
                "total_input_tokens": int(total_input_tokens),
                "total_output_tokens": int(total_output_tokens),
                "total_tokens": int(total_input_tokens + total_output_tokens),
                "total_cost_usd": f"{total_cost:.6f}"
            },
            "per_task_breakdown": per_task_usage
        },
        "timestamp": datetime.now().isoformat()
    }