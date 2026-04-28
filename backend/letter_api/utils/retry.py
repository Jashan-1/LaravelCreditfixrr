# letter_api/utils/retry.py

import os
import json
import logging
from bs4 import BeautifulSoup, Tag
from langchain_groq import ChatGroq
from itertools import cycle
from threading import Lock
import re

# --- LiteLLM for Token & Cost Tracking ---
import litellm
from litellm import completion_cost

# Configure logging
logger = logging.getLogger(__name__)

# --- MODEL PRICING ---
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

# --- GLOBAL TOKEN TRACKERS ---
input_tokens = 0
output_tokens = 0
total_tokens = 0
cost = 0.0

# --- Groq API Key Manager (Singleton) ---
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

# --- LiteLLM Success Callback ---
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

# Register callback
litellm.success_callback = [track_litellm_usage]

def extract_images_from_html(html_content):
    """
    Extracts img tags from HTML to re-insert them later.
    Returns a list of image tags and the text content without images.
    """
    soup = BeautifulSoup(html_content, "html.parser")
    images = []
    
    # Find all image tags
    for img in soup.find_all('img'):
        images.append(str(img))
        # Replace image with a unique placeholder to preserve position
        placeholder = soup.new_tag("p")
        placeholder.string = f"[[IMAGE_PLACEHOLDER_{len(images)-1}]]"
        img.replace_with(placeholder)
    
    return images, str(soup)

def restore_images_to_content(content, images, is_markdown=True):
    """
    Restores images to the content replacing placeholders.
    Handles placeholders that may be wrapped in <p> tags from extraction.
    """
    for i, img_tag in enumerate(images):
        placeholder = f"[[IMAGE_PLACEHOLDER_{i}]]"
        # Try replacing the placeholder wrapped in <p> tag first (from extract_images_from_html)
        wrapped_placeholder = f"<p>{placeholder}</p>"
        if wrapped_placeholder in content:
            content = content.replace(wrapped_placeholder, img_tag)
        else:
            # Fallback to direct replacement
            content = content.replace(placeholder, img_tag)
        # Fallback for spacing variations
        content = content.replace(f"[[ IMAGE_PLACEHOLDER_{i} ]]", img_tag)
        content = content.replace(f"<p>[[ IMAGE_PLACEHOLDER_{i} ]]</p>", img_tag)
        
    return content

def rewrite_dispute_letter(payload):
    """
    Rewrites a dispute letter based on specific tone, format, and content instructions.
    Tracks token usage and cost.
    """
    # Reset globals for this request
    global input_tokens, output_tokens, total_tokens, cost
    input_tokens = output_tokens = total_tokens = 0
    cost = 0.0

    try:
        # 1. Extract Payload Data
        letter_preview = payload.get('letter_preview', '')
        fmt = payload.get('format', 'default') # storytelling, bullet-point, cfpb, default
        tone = payload.get('tone', 'default') # plain, professional, legal
        is_markdown = payload.get('is_markdown', True)
        
        # 2. Pre-process Content
        extracted_images = []
        content_to_rewrite = letter_preview

        if not is_markdown or is_markdown is False:
            # HTML HANDLING STRATEGY:
            # 1. Extract images first to protect them from LLM rewriting
            extracted_images, temp_html = extract_images_from_html(letter_preview)
            
            # 2. Keep HTML structure intact - DO NOT convert to plain text
            # The LLM needs to see the HTML tags to preserve them
            content_to_rewrite = temp_html

        # 3. Define Tone Logic
        tone_map = {
            "professional": """**VOICE: Maintain a professional and formal tone. Use formal language and avoid emotional statements.** **CITATION STYLE:** Use minimal legal citations - only reference the main statute name (e.g., "FCRA", "§1681s-2(a)" or "Fair Credit Reporting Act") without long section numbers. 
            Avoid phrases like "This violates FCRA §1681s-2(a)(1)(A) (15 USC §1681s-2(a)(1)(A))". 
            Instead use: "This appears to violate FCRA reporting requirements" or "This is inconsistent with Fair Credit Reporting Act standards".""",
            
            "legal": """**VOICE: Use a formal, assertive tone with precise legal terminology.** **CITATION STYLE:** Include full statutory citations with section numbers (e.g., FCRA §1681s-2(a)(1)(A) (15 USC §1681s-2(a)(1)(A))). 
            Cite specific Metro-2 field codes if applicable within the context.""",
            
            "plain": """**VOICE: Use a plain, straightforward, and human tone. Write as a regular person would without legal expertise.**
            **CITATION STYLE:** - DO NOT mention any statute names (FCRA, FDCPA, Metro-2, etc.)
            - DO NOT include section numbers (§1681, 15 USC, etc.)
            - DO NOT use legal terminology like "violates" or "pursuant to"
            - Instead, describe what's wrong in simple terms (e.g., "The dates don't match," "I never opened this").""",
            
            "default": "**VOICE: Adopt a standard, polite, yet firm tone.**"
        }
        selected_tone_instruction = tone_map.get(tone.lower(), tone_map["default"])

        # 4. Define Format Logic
        dispute_item_format_map = {
            "storytelling": """**STRUCTURE FOR DISPUTED ITEMS: Present the disputed items in a narrative, paragraph-style. Weave the account details and their violations into the story. DO NOT use bullet points or bulleted lists for this section.**""",
            "bullet-point": """**STRUCTURE FOR DISPUTED ITEMS: Use a clear, bulleted list. For each account, create a bolded header (e.g., **Creditor Name - Account #123**) and list each violation as a separate bullet point (•) underneath it.**""",
            "cfpb": """**STRUCTURE FOR DISPUTED ITEMS: **Format disputed accounts in the style of a CFPB consumer complaint. Output must be a **single, compact paragraph** with no fluff, opinions, or explanations. For each account, identify only one **primary violation or inaccuracy** in a short, factual sentence. Use plain language, focusing on errors in reporting, completeness, or compliance. Do not restate account details beyond what is required to state the violation.""",
            "default": """**STRUCTURE FOR DISPUTED ITEMS: **Format disputed items with complete identifiers so they directly match the CRA’s report line items. Each disputed entry must include: Account or Inquiry Name, Date, and Dispute Reason.**"""
        }
        selected_format_instruction = dispute_item_format_map.get(fmt.lower(), dispute_item_format_map["default"])

        # 5. Detect content type and set appropriate instructions
        is_html = not is_markdown or is_markdown is False or '<p>' in letter_preview or '<br' in letter_preview.lower() or '<table' in letter_preview.lower()
        
        # 6. Construct Prompt
        if is_html:
            prompt = f"""
        You are an expert credit repair specialist. Your task is to REWRITE the following dispute letter content.

        **INPUT CONTEXT:**
        Target Tone: {tone}
        Target Format (for Disputed Items): {fmt}
        Content Type: HTML

        **STRICT TONE & CITATION INSTRUCTIONS:**
        {selected_tone_instruction}

        **STRICT FORMATTING INSTRUCTIONS:**
        {selected_format_instruction}

        **CRITICAL HTML PRESERVATION RULES (MUST FOLLOW EXACTLY):**
        1. **PRESERVE ALL HTML TAGS:** Do NOT modify, remove, add, or change ANY HTML tags (e.g., `<p>`, `<br />`, `<b>`, `<table>`, `<tr>`, `<td>`, `<h3>`, `<hr>`, `<div>`, `<span>`, `<img>`, etc.). Keep them EXACTLY as they appear in the input.
        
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
        
        4. **ONLY REWRITE TEXT CONTENT:** You may ONLY rewrite the text content that appears BETWEEN HTML tags or within text nodes. Do NOT touch:
           - Tag names
           - Attribute names or values
           - HTML structure
           - Placeholders like `[[IMAGE_PLACEHOLDER_0]]` - keep them EXACTLY as is
        
        5. **IMAGES (STRICT):** 
           - If you see a placeholder like `[[IMAGE_PLACEHOLDER_0]]`, YOU MUST KEEP IT EXACTLY AS IS in the output at the same position
           - Do not move, delete, or modify image placeholders
           - Do not modify any `<img>` tags if they appear
        
        6. **Terminology:** Maintain professional financial/legal tone suitable for credit repair contexts.
        
        7. **Placeholders:** If there are placeholders like `[DATE]` or `{{recipient}}`, keep them exactly as they are.
        
        8. **Output Format:** Return ONLY the rewritten HTML content. Do not add any explanations, code blocks, or markdown formatting around it.

        **CONTENT TO REWRITE:**
        {content_to_rewrite}

        **OUTPUT INSTRUCTIONS:**
        1. **Preserve Data:** Keep all account numbers, dates, balances, names, and case numbers EXACTLY as they appear in the original text. Do not hallucinate new data.
        2. **Apply Tone:** Rewrite ONLY the text content (between tags) to match the requested '{tone}' voice.
        3. **Apply Format:** Reformat ONLY the text content in the section listing the disputed accounts according to the '{fmt}' instruction above, while keeping all HTML tags and structure intact.
        4. **Return HTML:** Return the complete HTML letter with all tags, attributes, and structure preserved exactly as input, with only the text content rewritten.
        """
        else:
            prompt = f"""
        You are an expert credit repair specialist. Your task is to REWRITE the following dispute letter content.

        **INPUT CONTEXT:**
        Target Tone: {tone}
        Target Format (for Disputed Items): {fmt}
        Content Type: Markdown

        **STRICT TONE & CITATION INSTRUCTIONS:**
        {selected_tone_instruction}

        **STRICT FORMATTING INSTRUCTIONS:**
        {selected_format_instruction}

        **PRESERVATION RULES (CRITICAL):**
        1. **Preserve Markdown:** Do NOT change or alter Markdown syntax symbols (e.g., `##`, `**`, `-`, `[ ]`). Only translate/rewrite the text *inside* them.
        2. **IMAGES & LINKS (STRICT):** Never translate, remove, or modify image tags like `![Alt Text](URL)` or HTML `<img>` tags.
           - **CRITICAL:** If you see a placeholder like `[[IMAGE_PLACEHOLDER_0]]`, YOU MUST KEEP IT EXACTLY AS IS in the output. Do not move or delete it.
        3. **Terminology:** Maintain professional financial/legal tone suitable for credit repair contexts.
        4. **Placeholders:** If there are placeholders like `[DATE]` or `{{recipient}}`, keep them exactly as they are.
        5. **Output:** Return ONLY the rewritten content. Do not add any additional text, explanations, or code blocks.
        6. **Formatting:** Maintain the exact spacing, newlines, and structure of the original content.

        **CONTENT TO REWRITE:**
        {content_to_rewrite}

        **OUTPUT INSTRUCTIONS:**
        1. **Preserve Data:** Keep all account numbers, dates, balances, names, and case numbers EXACTLY as they appear in the original text. Do not hallucinate new data.
        2. **Apply Tone:** Rewrite the sentences to match the requested '{tone}' voice.
        3. **Apply Format:** Reformat ONLY the section listing the disputed accounts according to the '{fmt}' instruction above.
        4. **Clean Output:** Return ONLY the body of the letter with the same format as the input (Markdown).
        """

        # 6. Call LLM
        # Use the specific 120b model name required for Groq
        model_name = "openai/gpt-oss-120b" 
        
        llm = ChatGroq(
            model=model_name, 
            groq_api_key=key_manager.get_key(),
            temperature=0.7 
        )
        
        response = llm.invoke(prompt)
        rewritten_content = response.content.strip()

        # 7. Restore Images (if HTML mode)
        if not is_markdown or is_markdown is False:
            rewritten_content = restore_images_to_content(rewritten_content, extracted_images, is_markdown=False)

        # 8. Calculate Usage & Cost
        # Force check metadata if global trackers are empty
        if input_tokens == 0 and hasattr(response, 'response_metadata'):
            token_usage = response.response_metadata.get('token_usage', {})
            input_tokens = token_usage.get('prompt_tokens', 0)
            output_tokens = token_usage.get('completion_tokens', 0)
            total_tokens = token_usage.get('total_tokens', 0)
        
        # Calculate cost based on pricing dict
        # Ensure the model key matches exactly with GROQ_PRICING
        pricing = GROQ_PRICING.get(model_name, GROQ_PRICING.get("groq/openai/gpt-oss-120b"))
        final_cost = (input_tokens * pricing["input"]) + (output_tokens * pricing["output"])

        # 9. Return Result
        return {
            "status": "success",
            "original_tone": tone,
            "original_format": fmt,
            "rewritten_content": rewritten_content,
            "usage": {
                "model": model_name,
                "input_tokens": int(input_tokens),
                "output_tokens": int(output_tokens),
                "total_tokens": int(total_tokens),
                "cost_usd": round(final_cost, 8)
            }
        }

    except Exception as e:
        logger.error(f"Error in rewrite_dispute_letter: {e}", exc_info=True)
        return {"status": "error", "message": str(e)}