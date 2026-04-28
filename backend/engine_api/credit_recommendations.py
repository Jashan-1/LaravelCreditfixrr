"""
credit_recommendations.py

Generates credit card keep/evaluate recommendations using Groq (fast LLM).
Designed to be called from Django view when user clicks "Analyse" on frontend.

- Takes the exact same credit.json payload (list of credit card groups)
- Returns EXACT JSON format required by frontend
- Uses Groq with key rotation + token usage tracking (mirrors letters_v2.py style)
- Extremely fast single LLM call (no CrewAI, no multi-step)
- Handles manual cards added/removed by frontend
"""

import json
import logging
from datetime import datetime
from typing import Dict, Any, List

from groq import Groq

# Reuse shared utilities from utils
from .utils import (
    GroqKeyManager,
)

# Groq pricing for cost calculation
GROQ_PRICING = {
    "openai/gpt-oss-20b": {
        "input": 0.10 / 1_000_000,
        "output": 0.50 / 1_000_000,
    },
    "openai/gpt-oss-120b": {
        "input": 0.15 / 1_000_000,
        "output": 0.75 / 1_000_000,
    },
    "deepseek-r1-distill-llama-70B-128k": {
        "input": 0.75 / 1_000_000,
        "output": 0.99 / 1_000_000,
    },
}

key_manager = GroqKeyManager()

def get_groq_client_with_rotation() -> Groq:
    """Get a Groq client with API key rotation."""
    return Groq(api_key=key_manager.get_key())

logger = logging.getLogger(__name__)

# Current date for age calculation (matches the document's 2026 context)
CURRENT_DATE = datetime(2026, 3, 27)


def _calculate_age(date_opened: str) -> Dict[str, int]:
    """Calculate years + months since date_opened."""
    if not date_opened or date_opened in ("-", "--", "N/A"):
        return {"years": 0, "months": 0}
    try:
        opened = datetime.strptime(date_opened.split("T")[0], "%Y-%m-%d")
        delta = CURRENT_DATE - opened
        years = delta.days // 365
        months = (delta.days % 365) // 30
        return {"years": years, "months": months}
    except Exception:
        return {"years": 0, "months": 0}


def _extract_credit_cards(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Flatten the nested credit.json into a clean list of credit cards only."""
    cards = []
    if isinstance(payload, list):
        for group in payload:
            if isinstance(group, list):
                for acc in group:
                    if isinstance(acc, dict):
                        acct_type = str(acc.get("account_type", "")).lower()
                        portfolio = str(acc.get("portfolio_type", "")).lower()
                        if (
                            "credit card" in acct_type
                            or "charge account" in acct_type
                            or "credit card" in portfolio
                            or acc.get("credit_type_symbol") == "R"
                        ):
                            cards.append(acc)
    return cards


SYSTEM_PROMPT = """You are an expert credit card portfolio advisor. 
Your job is to analyze the user's credit cards and decide for each one whether to **Keep Open**, **Evaluate** or **Consider Closing** for possible closure.

Return ONLY valid JSON in this exact structure (no extra text, no markdown):

{
  "recommendations": [
    {
      "account_id": "the exact id from input",
      "furnisher_name": "furnisher_name or clean card name",
      "recommendation": "Keep Open" or "Evaluate",
      "keep_score": integer 0-100,
      "factors": [
        {"text": "short clear reason", "type": "positive|negative|warning|neutral"}
      ],
      "age_impact_months": integer (months of history lost if closed),
      "utilization_impact_percent": integer (estimated % change in overall utilization)
    }
  ]
}

Ranking rules:
- Oldest accounts + high limits = highest keep_score
- High annual fee + low utilization + recent card = lower score / Evaluate
- Always give 3-6 realistic factors per card
- Be conservative and data-driven."""

def _clean_llm_json_response(raw_response: str) -> str:
    """Clean common JSON syntax errors from LLM responses."""
    cleaned = raw_response.strip()
    
    # Fix the specific error pattern: },"type": becomes ","type":
    import re
    # Pattern: },"type": becomes ","type":
    cleaned = re.sub(r'}\s*,\s*"type"\s*:', '","type":', cleaned)
    
    # Fix other common patterns
    cleaned = re.sub(r'}\s*,\s*"text"\s*:', '","text":', cleaned)
    
    # Ensure proper JSON structure
    return cleaned


def generate_credit_recommendations(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Main entry point.
    Called from Django view when user presses "Analyse".
    Returns exactly the JSON the frontend expects + token usage.
    """
    logger.info("Starting credit card recommendation generation")

    cards = _extract_credit_cards(payload)
    if not cards:
        logger.warning("No credit cards found in payload")
        return {"recommendations": []}

    # Build clean summary for LLM
    card_list = []
    for card in cards:
        age = _calculate_age(card.get("date_opened", ""))
        card_list.append({
            "account_id": card.get("id"),
            "furnisher_name": card.get("furnisher_name", "Unknown Lender"),
            "account_type": card.get("account_type", "Credit Card"),
            "status": card.get("account_status", "Open"),
            "date_opened": card.get("date_opened"),
            "age_years": age["years"],
            "age_months": age["months"],
            "credit_limit": card.get("credit_limit", 0) or 0,
            "current_balance": card.get("current_balance", 0) or 0,
            "high_credit": card.get("high_credit", 0) or 0,
            "payment_status": card.get("payment_status", "Current"),
            "scheduled_monthly_payment": card.get("scheduled_monthly_payment", 0) or 0,
        })

    user_message = f"""Current date: 2026-03-27

User's credit cards:
{json.dumps(card_list, indent=2)}

Analyze and return the exact JSON format specified above."""

    # ========================= GROQ CALL WITH KEY ROTATION =========================
    try:
        client = get_groq_client_with_rotation()   # reuses your existing rotation logic from letters_v2

        completion = client.chat.completions.create(
            model="openai/gpt-oss-120b",        # fast & cheap on Groq
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_message}
            ],
            temperature=0.2,
            max_tokens=4000,
            response_format={"type": "json_object"},
            timeout=15
        )

        raw_response = completion.choices[0].message.content.strip()
        
        # Clean up JSON syntax errors from LLM
        cleaned_response = _clean_llm_json_response(raw_response)
        
        try:
            recommendations_data = json.loads(cleaned_response)
        except json.JSONDecodeError as e:
            logger.error(f"JSON parsing failed: {e}")
            logger.error(f"Raw response: {raw_response}")
            logger.error(f"Cleaned response: {cleaned_response}")
            # Return the raw response for debugging
            return {"recommendations": [], "status": "error", "message": "Invalid JSON from LLM", "raw_response": raw_response}

        # Token usage tracking (exactly like letters_v2.py)
        usage = completion.usage
        input_tokens = usage.prompt_tokens
        output_tokens = usage.completion_tokens
        model_name = completion.model

        cost = (
            (input_tokens * GROQ_PRICING.get(model_name, {}).get("input", 0.00059)) +
            (output_tokens * GROQ_PRICING.get(model_name, {}).get("output", 0.00079))
        )

        token_usage = {
            "models_used": [model_name],
            "totals": {
                "total_input_tokens": input_tokens,
                "total_output_tokens": output_tokens,
                "total_tokens": input_tokens + output_tokens,
                "total_cost_usd": f"{cost:.6f}",
            },
            "per_task_breakdown": {
                "recommendation_analysis": {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "cost_usd": f"{cost:.6f}",
                    "model": model_name
                }
            }
        }

        logger.info(f"Recommendations generated successfully | {len(recommendations_data.get('recommendations', []))} cards | cost ${cost:.6f}")

        return {
            "recommendations": recommendations_data.get("recommendations", []),
            "token_usage": token_usage,
            "status": "success",
            "timestamp": datetime.now().isoformat()
        }

    except json.JSONDecodeError:
        logger.error("LLM did not return valid JSON")
        return {"recommendations": [], "status": "error", "message": "Invalid JSON from LLM"}
    except Exception as e:
        logger.error(f"Recommendation generation failed: {e}", exc_info=True)
        return {"recommendations": [], "status": "error", "message": str(e)}
