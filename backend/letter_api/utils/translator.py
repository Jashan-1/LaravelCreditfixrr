
# import json
# import os
# from dotenv import load_dotenv
# from crewai import Agent, Task, Crew
# from typing import Dict, Any, Union
# import logging
# from datetime import datetime
# from threading import Lock
# from itertools import cycle
# import concurrent.futures

# from langchain_groq import ChatGroq
# import litellm
# from litellm import completion_cost

# # Load environment variables
# load_dotenv()

# # Configure logging
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)

# # --- GLOBAL TOKEN TRACKING ---
# # These globals track the *current* execution context (mostly for the callback)
# input_tokens = 0
# output_tokens = 0
# total_tokens = 0
# cost = 0.0

# # Pricing reference
# MODEL_PRICING = {
#     "groq/openai/gpt-oss-120b": {
#         "input": 0.15 / 1_000_000,
#         "output": 0.75 / 1_000_000,
#     }
# }

# class GroqKeyManager:
#     """Manages and rotates Groq API keys."""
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
#             self.key_cycler = cycle(self.keys)
#             self._initialized = True

#     def _load_keys(self) -> list[str]:
#         keys = []
#         i = 1
#         while True:
#             key = os.getenv(f"GROQ_API_KEY_{i}")
#             if key: keys.append(key)
#             else: break
#             i += 1
#         return list(dict.fromkeys(keys))

#     def get_key(self) -> str:
#         with self._lock:
#             return next(self.key_cycler)

# key_manager = GroqKeyManager()

# # --- LITE LLM CALLBACK ---
# def track_litellm_usage(response):
#     global input_tokens, output_tokens, total_tokens, cost
#     try:
#         usage = response.get("usage", {})
#         input_tokens = usage.get("prompt_tokens", 0)
#         output_tokens = usage.get("completion_tokens", 0)
#         total_tokens = usage.get("total_tokens", 0)
#         cost = completion_cost(response)
#     except Exception:
#         pass

# litellm.success_callback = [track_litellm_usage]

# # --- AGENTS AND TASKS ---

# class TranslationAgents:
#     def translator_agent(self) -> Agent:
#         # Each agent gets a fresh key rotation
#         llm = ChatGroq(model="groq/openai/gpt-oss-20b", groq_api_key=key_manager.get_key())
#         return Agent(
#             role='Expert Legal Document Translator',
#             goal='Accurately translate text into the target language while strictly preserving Markdown formatting.',
#             backstory="You are a professional translator. You preserve Markdown syntax (##, **, -) exactly while translating the prose naturally.",
#             verbose=False, # Reduce noise in logs for batch processing
#             allow_delegation=False,
#             llm=llm
#         )

# class TranslationTasks:
#     def translate_task(self, agent: Agent, content: str, target_language: str) -> Task:
#         return Task(
#             description=f"""
#              **TASK: TRANSLATE MARKDOWN CONTENT TO {target_language.upper()}**

#             Translate the following text content into **{target_language}**.
            
#              **CRITICAL INSTRUCTIONS:**
#             1. **Preserve Markdown:** Do NOT translate or alter Markdown syntax symbols (e.g., `##`, `**`, `-`, `[ ]`). Only translate the text *inside* them.
#             2. **Terminology:** Maintain professional financial/legal tone suitable for credit repair contexts.
#             3. **Placeholders:** If there are placeholders like `[DATE]` or `{{recipient}}`, keep them intact or translate them only if contextually appropriate (e.g., `[FECHA]`), but generally prefer keeping variable names intact.
#             4. **Output:** Return ONLY the translated Markdown content. Do not add conversational filler like "Here is the translation".
#             5. **Formatting:** Maintain the same formatting as the original content. Along with the placeholders, keep the formatting as is.

#             **CONTENT TO TRANSLATE:**
#             ```markdown
#             {content}
#             ```
#             """,
#             agent=agent,
#             expected_output=f"The translated text in {target_language} with Markdown preserved.",
#         )

# # --- WORKER FUNCTION ---

# def _run_translation_task(key: str, content: str, target_language: str):
#     """Worker function to translate a single piece of content."""
#     # Reset thread-local globals (approximate for ThreadPool)
#     global input_tokens, output_tokens, total_tokens, cost
#     input_tokens = output_tokens = total_tokens = 0
#     cost = 0.0
    
#     try:
#         if not content or not isinstance(content, str):
#             return {"key": key, "text": "", "usage": {}}

#         agents = TranslationAgents()
#         tasks = TranslationTasks()
#         translator = agents.translator_agent()
        
#         task = tasks.translate_task(translator, content, target_language)
#         crew = Crew(agents=[translator], tasks=[task], verbose=False)
        
#         result = crew.kickoff()
#         translated_text = str(result)

#         # Fallback usage calculation if callback didn't fire (common in threads)
#         if input_tokens == 0:
#             input_tokens = len(content.split()) * 1.3
#             output_tokens = len(translated_text.split()) * 1.1
#             total_tokens = input_tokens + output_tokens
#             cost = (input_tokens * 0.15 + output_tokens * 0.75) / 1_000_000

#         return {
#             "key": key,
#             "text": translated_text,
#             "usage": {
#                 "input_tokens": int(input_tokens),
#                 "output_tokens": int(output_tokens),
#                 "total_tokens": int(total_tokens),
#                 "cost": cost
#             }
#         }
#     except Exception as e:
#         logger.error(f"Error translating {key}: {e}")
#         return {"key": key, "text": f"[Error] {str(e)}", "usage": {}}

# # --- MAIN FUNCTION ---

# def translate_batch_content(payload: Dict[str, Any]) -> Dict[str, Any]:
#     """
#     Translates multiple items (letters, summaries, etc.) in parallel.
#     Accepts payload keys: 'content' (dict), 'summaries' (dict), 'letters' (dict), or 'letter_content' (str).
#     """
#     target_language = payload.get("language", "English")
#     logger.info(f"Starting batch translation to: {target_language}")

#     # 1. Normalize Input into a single dictionary
#     items_to_translate = {}

#     # Case A: Explicit dictionary passed in 'content', 'summaries', or 'letters'
#     for category in ['content', 'summaries', 'letters', 'dispute_letters']:
#         if category in payload and isinstance(payload[category], dict):
#             items_to_translate.update(payload[category])
    
#     # Case B: Single strings passed (legacy support)
#     if 'summary_content' in payload and isinstance(payload['summary_content'], str):
#         items_to_translate['summary_content'] = payload['summary_content']
#     if 'letter_content' in payload and isinstance(payload['letter_content'], str):
#         items_to_translate['letter_content'] = payload['letter_content']

#     if not items_to_translate:
#         return {"status": "error", "message": "No valid content found to translate."}

#     # 2. Parallel Processing
#     results_map = {}
#     total_input = 0
#     total_output = 0
#     total_cost_usd = 0.0

#     with concurrent.futures.ThreadPoolExecutor() as executor:
#         future_to_key = {
#             executor.submit(_run_translation_task, k, v, target_language): k
#             for k, v in items_to_translate.items()
#         }

#         for future in concurrent.futures.as_completed(future_to_key):
#             res = future.result()
#             key = res['key']
#             results_map[key] = res['text']
            
#             # Aggregate usage
#             usage = res.get('usage', {})
#             total_input += usage.get('input_tokens', 0)
#             total_output += usage.get('output_tokens', 0)
#             total_cost_usd += usage.get('cost', 0.0)

#     # 3. Structure Output
#     return {
#         "status": "success",
#         "language": target_language,
#         "translated_content": results_map, # Returns dictionary {key: translated_text}
#         "usage_details": {
#             "model": "groq/openai/gpt-oss-120b",
#             "totals": {
#                 "input_tokens": int(total_input),
#                 "output_tokens": int(total_output),
#                 "total_tokens": int(total_input + total_output),
#                 "total_cost_usd": f"{total_cost_usd:.6f}"
#             }
#         },
#         "timestamp": datetime.now().isoformat()
#     }



import json
import os
import re
from dotenv import load_dotenv
from crewai import Agent, Task, Crew
from crewai.llm import LLM
from typing import Dict, Any, Union
import logging
from datetime import datetime
from threading import Lock
from itertools import cycle
import concurrent.futures
import litellm
from litellm import completion_cost

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- GLOBAL TOKEN TRACKING ---
input_tokens = 0
output_tokens = 0
total_tokens = 0
cost = 0.0

# Pricing reference
MODEL_PRICING = {
    "groq/openai/gpt-oss-20b": {
        "input": 0.10 / 1_000_000,
        "output": 0.50 / 1_000_000,
    },
    "groq/openai/gpt-oss-120b": {
        "input": 0.15 / 1_000_000,
        "output": 0.75 / 1_000_000,
    },
}

class GroqKeyManager:
    """Manages and rotates Groq API keys."""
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
            self.key_cycler = cycle(self.keys)
            self._initialized = True

    def _load_keys(self) -> list[str]:
        keys = []
        i = 1
        while True:
            key = os.getenv(f"GROQ_API_KEY_{i}")
            if key: keys.append(key)
            else: break
            i += 1
        return list(dict.fromkeys(keys))

    def get_key(self) -> str:
        with self._lock:
            return next(self.key_cycler)

key_manager = GroqKeyManager()

# --- LITE LLM CALLBACK ---
def track_litellm_usage(response):
    global input_tokens, output_tokens, total_tokens, cost
    try:
        usage = response.get("usage", {})
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)
        total_tokens = usage.get("total_tokens", 0)
        cost = completion_cost(response)
    except Exception:
        pass

litellm.success_callback = [track_litellm_usage]

# --- AGENTS AND TASKS ---

class TranslationAgents:
    def translator_agent(self) -> Agent:
        # Using the model defined in your previous active code
        llm = LLM(model="groq/openai/gpt-oss-20b", api_key=key_manager.get_key())
        return Agent(
            role='Expert Legal Document Translator',
            goal='Accurately translate text into the target language while strictly preserving Markdown formatting and Image Links.',
            backstory="You are a professional translator. You preserve Markdown syntax (##, **, -) and Image syntax (![text](url)) exactly while translating the prose naturally.",
            verbose=False, 
            allow_delegation=False,
            llm=llm
        )

class TranslationTasks:
    def translate_task(self, agent: Agent, content: str, target_language: str, is_html: bool = False) -> Task:
        # Detect if content is HTML
        if not is_html:
            is_html = '<p>' in content or '<br' in content.lower() or '<table' in content.lower() or '<div' in content.lower() or '<span' in content.lower()
        
        if is_html:
            return Task(
                description=f"""
                 **TASK: TRANSLATE HTML CONTENT TO {target_language.upper()}**

                Translate the following HTML content into **{target_language}**.
                
                 **CRITICAL HTML PRESERVATION INSTRUCTIONS:**
                1. **PRESERVE ALL HTML TAGS:** Do NOT modify, remove, add, or change ANY HTML tags (e.g., `<p>`, `<br />`, `<b>`, `<table>`, `<tr>`, `<td>`, `<h3>`, `<hr>`, `<div>`, `<span>`, `<img>`, etc.). Keep them EXACTLY as they appear.
                
                2. **PRESERVE ALL HTML ATTRIBUTES:** Do NOT modify any HTML attributes or their values. This includes:
                   - Style attributes: `style="color: red;"`, `style="border-collapse: unset;width: 100%;"`, etc.
                   - Class attributes: `class="letter-content"`, etc.
                   - All other attributes: `width`, `src`, `alt`, etc.
                   - Keep them EXACTLY as written, including spacing and formatting within attribute values.
                
                3. **PRESERVE HTML STRUCTURE & SPACING:**
                   - Maintain the exact indentation and whitespace between tags
                   - Preserve all line breaks (`<br />` tags) exactly as they appear
                   - Keep the same nesting structure of HTML elements
                   - Do NOT add or remove any HTML tags
                   - Preserve spacing within tags (e.g., `<br />` not `<br/>`)
                
                4. **ONLY TRANSLATE TEXT CONTENT:** You may ONLY translate the text content that appears BETWEEN HTML tags or within text nodes. Do NOT touch:
                   - Tag names
                   - Attribute names or values
                   - HTML structure
                   - Image URLs or image tags
                
                5. **IMAGES (STRICT):** 
                   - Never translate or modify `<img>` tags or their attributes
                   - Keep image URLs exactly as they are
                   - Keep alt text exactly as it is
                
                6. **Terminology:** Maintain professional financial/legal tone suitable for credit repair contexts.
                
                7. **Placeholders:** If there are placeholders like `[DATE]` or `{{recipient}}`, generally prefer keeping variable names intact unless standard (e.g., `[FECHA]`).
                
                8. **Output Format:** Return ONLY the translated HTML content. Do NOT wrap it in markdown code blocks (```html or ```markdown). Do not add any explanations, code blocks, or markdown formatting around it. Return the raw HTML exactly as it should appear.

                **CONTENT TO TRANSLATE:**
                {content}
                """,
                agent=agent,
                expected_output=f"The translated HTML text in {target_language} with all HTML tags, attributes, and structure preserved exactly.",
            )
        else:
            return Task(
                description=f"""
                 **TASK: TRANSLATE MARKDOWN CONTENT TO {target_language.upper()}**

                Translate the following text content into **{target_language}**.
                
                 **CRITICAL INSTRUCTIONS:**
                1. **Preserve Markdown:** Do NOT translate or alter Markdown syntax symbols (e.g., `##`, `**`, `-`, `[ ]`). Only translate the text *inside* them.
                2. **IMAGES & LINKS (STRICT):** Never translate or modify image tags like `![Alt Text](URL)`. 
                   - Keep the URL exactly as is.
                   - Keep the Alt Text exactly as is (do not translate "Driver License" inside the brackets).
                   - Example: `![Driver License](https://site.com/img.jpg)` must remain exactly `![Driver License](https://site.com/img.jpg)`.
                3. **Terminology:** Maintain professional financial/legal tone suitable for credit repair contexts.
                4. **Placeholders:** If there are placeholders like `[DATE]` or `{{recipient}}`, generally prefer keeping variable names intact unless standard (e.g., `[FECHA]`).
                5. **Output:** Return ONLY the translated Markdown content. Do not add conversational filler like "Here is the translation".
                6. **Formatting:** Maintain the exact spacing and newlines as the original.

                **CONTENT TO TRANSLATE:**
                ```markdown
                {content}
                ```
                """,
                agent=agent,
                expected_output=f"The translated text in {target_language} with Markdown and Image links preserved exactly.",
            )

# --- WORKER FUNCTION ---

def _run_translation_task(key: str, content: str, target_language: str, is_html: bool = False):
    """Worker function to translate a single piece of content."""
    # Reset thread-local globals (approximate for ThreadPool)
    global input_tokens, output_tokens, total_tokens, cost
    input_tokens = output_tokens = total_tokens = 0
    cost = 0.0
    
    try:
        if not content or not isinstance(content, str):
            return {"key": key, "text": "", "usage": {}}

        # Detect HTML if not explicitly set
        if not is_html:
            is_html = '<p>' in content or '<br' in content.lower() or '<table' in content.lower() or '<div' in content.lower() or '<span' in content.lower()

        agents = TranslationAgents()
        tasks = TranslationTasks()
        translator = agents.translator_agent()
        
        task = tasks.translate_task(translator, content, target_language, is_html=is_html)
        crew = Crew(agents=[translator], tasks=[task], verbose=False)
        
        result = crew.kickoff()
        translated_text = str(result)
        
        # Strip markdown code blocks if they appear in output (common LLM behavior)
        if is_html:
            translated_text = re.sub(r'^```(?:html|markdown)?\s*\n', '', translated_text, flags=re.MULTILINE)
            translated_text = re.sub(r'\n```\s*$', '', translated_text, flags=re.MULTILINE)
            translated_text = translated_text.strip()

        # Fallback usage calculation if callback didn't fire
        if input_tokens == 0:
            input_tokens = len(content.split()) * 1.3
            output_tokens = len(translated_text.split()) * 1.1
            total_tokens = input_tokens + output_tokens
            cost = (input_tokens * 0.15 + output_tokens * 0.75) / 1_000_000

        return {
            "key": key,
            "text": translated_text,
            "usage": {
                "input_tokens": int(input_tokens),
                "output_tokens": int(output_tokens),
                "total_tokens": int(total_tokens),
                "cost": cost
            }
        }
    except Exception as e:
        logger.error(f"Error translating {key}: {e}")
        return {"key": key, "text": f"[Error] {str(e)}", "usage": {}}

# --- MAIN FUNCTION ---

def translate_batch_content(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Translates multiple items (letter_preview, summary, etc.) in parallel.
    """
    target_language = payload.get("language", "English")
    is_markdown = payload.get("is_markdown", True)  # Default to True for backward compatibility
    logger.info(f"Starting batch translation to: {target_language}")

    # 1. Normalize Input into a single dictionary
    items_to_translate = {}
    items_is_html = {}  # Track which items are HTML

    # Map the specific fields from your request payload
    if 'letter_preview' in payload and isinstance(payload['letter_preview'], str):
        items_to_translate['letter_preview'] = payload['letter_preview']
        # Detect HTML for letter_preview
        letter_content = payload['letter_preview']
        items_is_html['letter_preview'] = not is_markdown or '<p>' in letter_content or '<br' in letter_content.lower() or '<table' in letter_content.lower()
    
    if 'summary' in payload and isinstance(payload['summary'], str):
        items_to_translate['summary'] = payload['summary']
        # Summaries are typically markdown, but check anyway
        summary_content = payload['summary']
        items_is_html['summary'] = '<p>' in summary_content or '<br' in summary_content.lower() or '<table' in summary_content.lower()

    # Legacy support (optional, keeps code flexible)
    if 'content' in payload and isinstance(payload['content'], dict):
        items_to_translate.update(payload['content'])
        # For legacy content dict, assume markdown unless HTML tags detected
        for k, v in payload['content'].items():
            if isinstance(v, str):
                items_is_html[k] = '<p>' in v or '<br' in v.lower() or '<table' in v.lower()

    if not items_to_translate:
        return {"status": "error", "message": "No valid content (letter_preview or summary) found to translate."}

    # 2. Parallel Processing
    results_map = {}
    total_input = 0
    total_output = 0
    total_cost_usd = 0.0

    with concurrent.futures.ThreadPoolExecutor() as executor:
        future_to_key = {
            executor.submit(_run_translation_task, k, v, target_language, items_is_html.get(k, False)): k
            for k, v in items_to_translate.items()
        }

        for future in concurrent.futures.as_completed(future_to_key):
            res = future.result()
            key = res['key']
            results_map[key] = res['text']
            
            # Aggregate usage
            usage = res.get('usage', {})
            total_input += usage.get('input_tokens', 0)
            total_output += usage.get('output_tokens', 0)
            total_cost_usd += usage.get('cost', 0.0)

    # 3. Structure Output
    return {
        "status": "success",
        "language": target_language,
        "translated_content": results_map,
        "usage_details": {
            "model": "groq/openai/gpt-oss-20b",
            "totals": {
                "input_tokens": int(total_input),
                "output_tokens": int(total_output),
                "total_tokens": int(total_input + total_output),
                "total_cost_usd": f"{total_cost_usd:.6f}"
            }
        },
        "timestamp": datetime.now().isoformat()
    }