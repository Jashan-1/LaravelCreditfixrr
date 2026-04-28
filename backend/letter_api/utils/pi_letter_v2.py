"""
pi_letters.py - Personal Information letter generation using pre-flagged violations from CreditProfileSnapshot.

This module fetches violations from the 'analysis_personal_information' column of 
CreditProfileSnapshot for a specific user and month, then generates letters to each bureau.
"""

import json
import logging
import shutil
import tempfile
import concurrent.futures
from datetime import datetime
from typing import Dict, Any, List, Optional

from django.db.models import Q
from crewai import Agent, Task, Crew
from crewai.llm import LLM
from engine_api.models import CreditProfileSnapshot

# Import shared components from letters.py and letters_v2.py
from .letters import (
    extract_personal_info,
    get_recipient_address,
    safe_get,
    BUREAU_MAPPING,
    RECIPIENT,
    normalize_bureau_name,
    GROQ_PRICING,
)

from .letters_v2 import _transform_engine_violations_to_letter_format

logger = logging.getLogger(__name__)

# PI snapshot violations often use bureau "Unknown"; map those onto real CRAs for address lookup.
_UNKNOWN_BUREAU_LABELS = frozenset({"unknown", "none", "n/a", "unspecified", ""})


def _is_unknown_bureau_label(name: Optional[str]) -> bool:
    if name is None or not str(name).strip():
        return True
    return str(name).strip().lower() in _UNKNOWN_BUREAU_LABELS


def _redistribute_unknown_bureau_violations(bureau_violations: Dict[str, List[Any]]) -> None:
    """
    In-place: pull violations off Unknown/empty keys; merge into named bureaus, or fan out to
    TransUnion/Equifax/Experian when every violation was unlabeled.
    """
    unknown_bucket: List[Any] = []
    for key in list(bureau_violations.keys()):
        if _is_unknown_bureau_label(key):
            unknown_bucket.extend(bureau_violations.pop(key, []))

    if not unknown_bucket:
        return

    if bureau_violations:
        for vals in bureau_violations.values():
            vals.extend(unknown_bucket)
        logger.info(
            "PI violations used unknown bureau; merged into %s named bureau group(s).",
            len(bureau_violations),
        )
        return

    for _bid, canonical in BUREAU_MAPPING.items():
        bureau_violations[canonical] = list(unknown_bucket)
    logger.info(
        "PI violations were only unknown bureau; fanning out to %s CRA(s) for letters.",
        len(BUREAU_MAPPING),
    )


def _fetch_pi_analysis_snapshot(user_id: int, month: Optional[int] = None, year: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """Fetch the CreditProfileSnapshot for a user and specific month/year."""
    try:
        query = CreditProfileSnapshot.objects.filter(
            user_id=user_id,
            deleted_at__isnull=True,
        )
        
        if month:
            query = query.filter(created_at__month=month)
        if year:
            query = query.filter(created_at__year=year)
            
        snapshot = query.order_by("-created_at").first()

        if not snapshot:
            logger.warning(f"No CreditProfileSnapshot found for user_id={user_id}, month={month}, year={year}")
            return None

        return snapshot.analysis_personal_information
    except Exception as e:
        logger.error(f"Error fetching CreditProfileSnapshot for PI: {e}", exc_info=True)
        return None

def _normalize_user_info(raw: Dict[str, Any]) -> Dict[str, Any]:
    """
    Normalize UserInfo (or similar) from payload to the format expected by the letter task.
    Accepts both camelCase/PascalCase (FirstName, AddressLine1, etc.) and lowercase (firstname, address).
    """
    def get(*keys: str) -> str:
        for k in keys:
            v = raw.get(k)
            if v is not None and str(v).strip():
                return str(v).strip().replace("\\n", "\n")
        return ""

    address_line1 = get("AddressLine1", "addressLine1", "address")
    address_line2 = get("AddressLine2", "addressLine2")
    address = address_line1
    if address_line2:
        address = f"{address_line1}\n{address_line2}" if address_line1 else address_line2

    return {
        "firstname": get("FirstName", "firstname"),
        "middlename": get("MiddleName", "middleName", "middlename"),
        "lastname": get("LastName", "lastname"),
        "address": address,
        "addressLine2": address_line2,
        "city": get("City", "city"),
        "state": get("State", "state"),
        "zipcode": str(get("Zipcode", "ZipCode", "zipcode") or ""),
        "date_of_birth": get("BirthDate", "DateOfBirth", "date_of_birth", "dob"),
        "ssn": get("SSN", "ssn", "social_security"),
    }


def extract_pi_payload_data(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extract payload data for PI letters.
    Same payload shape as letters_v2: previous payload + user_id.
    Fetches pre-flagged PI violations from CreditProfileSnapshot.analysis_personal_information.
    Uses personal_information if present; otherwise falls back to UserInfo for sender details.
    """
    logger.info("Starting PI payload data extraction.")

    initial_payload = payload
    if "item" in payload and isinstance(payload["item"], list) and payload["item"]:
        req = payload["item"][0].get("request", {})
        body = req.get("body", {})
        raw = body.get("raw")
        if raw:
            try:
                initial_payload = json.loads(raw) if isinstance(raw, str) else raw
                # Fix for legacy letters.py functions: they fail if 'raw' is a string
                if isinstance(raw, str) and isinstance(initial_payload, dict):
                    body["raw"] = initial_payload
            except (json.JSONDecodeError, TypeError):
                pass
    elif "raw_report" in payload:
        initial_payload = payload.get("raw_report", payload)

    if not isinstance(initial_payload, dict):
        logger.warning(
            f"initial_payload has unexpected type {type(initial_payload).__name__}; using top-level payload for safe access."
        )
        initial_payload = payload if isinstance(payload, dict) else {}

    user_info = extract_personal_info(payload)
    # Fallback: many payloads send UserInfo (FirstName, AddressLine1, etc.) instead of personal_information
    if (not (user_info.get("firstname") or user_info.get("lastname"))) or not (user_info.get("address") or user_info.get("city")):
        ui_raw = initial_payload.get("UserInfo") or payload.get("UserInfo") or initial_payload.get("personal_information") or payload.get("personal_information")
        if isinstance(ui_raw, list) and ui_raw:
            ui_raw = ui_raw[0]
        if isinstance(ui_raw, dict):
            normalized = _normalize_user_info(ui_raw)
            if normalized.get("firstname") or normalized.get("lastname") or normalized.get("address"):
                user_info = {**user_info, **normalized}
                logger.info("Using UserInfo from payload for sender details.")
    
    user_id = initial_payload.get("user_id") or payload.get("user_id")
    month = initial_payload.get("month") or payload.get("month")
    year = initial_payload.get("year") or payload.get("year") or datetime.now().year

    if not user_id:
        logger.warning("user_id not found in payload - cannot fetch analysis snapshot")
        return {"error": "user_id not found"}

    # Fetch analysis snapshot specifically for PI
    pi_analysis = _fetch_pi_analysis_snapshot(int(user_id), int(month) if month else None, int(year) if year else None)

    if not pi_analysis:
        logger.warning(f"No PI analysis found for user {user_id}")
        return {"error": "No PI analysis found"}

    # Snapshot stores PI as { "result": { "violations": [...] }, "usage": ..., "model": ... }
    # but older/failed runs can occasionally store a list payload.
    if not isinstance(pi_analysis, dict):
        logger.warning(
            f"PI analysis snapshot has unexpected type {type(pi_analysis).__name__}; no PI violations will be used."
        )
        pi_analysis = {}
    result = pi_analysis.get("result") or {}
    if not isinstance(result, dict):
        logger.warning(
            f"PI analysis 'result' has unexpected type {type(result).__name__}; falling back to empty result."
        )
        result = {}
    violations = result.get("violations", [])
    
    # Group violations by bureau; normalize real bureau strings to match BUREAU_MAPPING values.
    bureau_violations: Dict[str, List[Any]] = {}
    for v in violations:
        raw = v.get("bureau")
        label = str(raw).strip() if raw is not None and str(raw).strip() else "Unknown"
        if _is_unknown_bureau_label(label):
            bureau = label
        else:
            bureau = normalize_bureau_name(label)
        if bureau not in bureau_violations:
            bureau_violations[bureau] = []
        bureau_violations[bureau].append(v)

    _redistribute_unknown_bureau_violations(bureau_violations)

    round_num = safe_get(initial_payload, ["round"], 1)
    tone = safe_get(initial_payload, ["tone"], "professional")
    dispute_method = safe_get(initial_payload, ["dispute_method"], "standard")
    letter_format = safe_get(initial_payload, ["format"], "storytelling")
    language = safe_get(initial_payload, ["language"], "english").lower()
    previous_letter_summary = initial_payload.get("previous_letter_summary", "")

    # Process each bureau: attach recipient and transformed violations
    bureaus_to_dispute = []
    
    # We need to map bureau names to the format expected by get_recipient_address
    # In letters.py, BUREAU_MAPPING maps IDs to Names.
    # Here we have Names.
    
    # We'll mock an "account" object for get_recipient_address to work
    # since it expects an account with credit_bureau_id
    reverse_bureau_mapping = {v.lower(): k for k, v in BUREAU_MAPPING.items()}

    for bureau_name, eng_violations in bureau_violations.items():
        # Mock account
        bureau_id = reverse_bureau_mapping.get(bureau_name.lower())
        mock_account = {
            "credit_bureau_id": bureau_id,
            "recipient_type": RECIPIENT["BUREAU"]
        }
        
        recipient = get_recipient_address(mock_account, initial_payload)
        if not recipient or not recipient.get("name") or not recipient.get("address"):
            logger.warning(f"Bureau {bureau_name} skipped: no valid recipient address in payload.")
            continue

        violations_data = _transform_engine_violations_to_letter_format(eng_violations)
        
        # We need a structure similar to what _run_letter_generation_task expects
        # { "recipient_info": ..., "accounts": [ { "account_details": ..., "violations": ... } ] }
        # For PI, we don't have "accounts", but the letter generator expects them.
        # We'll provide a dummy account detail since PI letters usually just list discrepancies.
        
        item = {
            "recipient_info": recipient,
            "accounts": [
                {
                    "account_details": {
                        "id": "PI_DISPUTE",
                        "furnisher_name": "Personal Information",
                        "account_number": "N/A"
                    },
                    "violations": violations_data
                }
            ]
        }
        bureaus_to_dispute.append(item)

    return {
        "user_info": user_info,
        "bureaus_to_dispute": bureaus_to_dispute,
        "user_id": user_id,
        "round": int(round_num),
        "tone": tone,
        "dispute_method": dispute_method,
        "letter_format": letter_format,
        "previous_letter_summary": previous_letter_summary,
        "language": language,
    }

class PI_DisputeAgents:
    def letter_generator_agent(self, model_name: str = "groq/openai/gpt-oss-120b") -> Agent:
        from .letters import key_manager
        return Agent(
            role='Expert Personal Information Dispute Letter Writer',
            goal='Draft a formal, clear, and legally-grounded dispute letter to a credit bureau based on personal information inaccuracies.',
            backstory='You are a paralegal specializing in the FCRA and Metro-2. You craft precise and effective dispute letters to compelling credit bureaus to investigate and rectify inaccuracies in consumer personal identifiers.',
            verbose=True,
            allow_delegation=False,
            llm=LLM(model=model_name, api_key=key_manager.get_key()),
        )

class PI_DisputeTasks:
    def generate_pi_letter_task(
        self, 
        agent: Agent, 
        user_info: Dict[str, Any], 
        recipient_info: Dict[str, str], 
        violations: List[Dict[str, Any]], 
        round_num: int, 
        tone: str, 
        language: str = "English"
    ) -> Task:
        violation_list = ""
        for v in violations:
            violation_list += f"- **{v.get('law', 'FCRA')} {v.get('section', '')}:** {v.get('description', '')}\n"
            if v.get('recommended_action'):
                violation_list += f"  *Recommended Action:* {v.get('recommended_action')}\n"

        current_date = datetime.now().strftime('%B %d, %Y')

        tone_map = {
            "professional": f"**TONE: Maintain a professional and formal tone appropriate for {language}.**",
            "legal": f"**TONE: Use precise legal terminology and an assertive tone appropriate for {language}.**",
            "default": f"**TONE: Adopt a standard, polite, and firm tone appropriate for {language}.**"
        }
        tone_prompt = tone_map.get(tone.lower(), tone_map["default"])

        round_prompts = {
            1: "**ROUND CONTEXT: This is an initial Round 1 dispute. Clearly state the inaccuracies and demand an investigation and correction under the FCRA.**",
            2: "**ROUND CONTEXT: This is a Round 2 follow-up. Reference a prior attempt to correct these errors and state that the bureau has failed in its duty to ensure accuracy.**",
            3: "**ROUND CONTEXT: This is a Round 3 escalation. Emphasize that this is the second failed attempt at correcting personal information inaccuracies. Cite continued violations of FCRA § 607(b) and § 611, and warn that further non-compliance will trigger complaints to the CFPB, FTC, and State AG.**",
            4: "**ROUND CONTEXT: This is a Round 4 escalation. Highlight repeated bureau failure to meet its statutory duty to ensure maximum accuracy of personal identifiers (name, address, SSN, DOB). State that this pattern constitutes willful non-compliance under FCRA § 616 and § 617, making the bureau liable for damages.**",
            5: "**ROUND CONTEXT: This is a Round 5 final notice. Declare intent to pursue legal remedies for willful and negligent violations of the FCRA if corrections are not made immediately. Demand deletion or full correction of disputed personal information, and include notice that litigation and formal complaints will follow within statutory timelines.**",
            6: "**ROUND CONTEXT: This is a Round 6 or above escalation. Highlight repeated bureau failure to meet its statutory duty to ensure maximum accuracy of personal identifiers (name, address, SSN, DOB). State that this pattern constitutes willful non-compliance under FCRA § 616 and § 617, making the bureau liable for damages.**",
        }
        round_prompt = round_prompts.get(round_num, f"**ROUND CONTEXT: This is a Round {round_num} follow-up. Escalate the tone, citing continued non-compliance with the FCRA.**")

        description = f"""
            **TASK:** Generate a complete and formal Personal Information dispute letter in Markdown.

            **LANGUAGE:** The entire letter MUST be written in **{language.upper()}**.
            The list of discrepancies below is provided in English; you MUST translate these details contextually into professional {language} while maintaining the technical accuracy of the dates and data points.

            **CRITICAL CONTEXT & RULES:**
            - {tone_prompt}
            - {round_prompt}

            **FORMATTING INSTRUCTION:**
            Structure the letter formally:
            1. Sender's information block — YOU MUST use the EXACT name, address, DOB, and SSN from "SENDER'S (USER'S) CORRECT INFORMATION" below. Do NOT use placeholders like [Your Name], [Your Address], [City, State ZIP], or [Your Full Legal Name].
            2. Today's date: {current_date}.
            3. Recipient's information block (bureau data below).
            4. A clear subject line regarding Personal Information Inaccuracies.
            5. Body paragraphs explaining the inaccuracies and demanding correction.
            6. Refer to relevant laws (FCRA, Metro-2) to strengthen the dispute.
            7. Formal closing with the sender's actual name.
            8. Placeholder Rule: Your final output MUST include `{{ driver_license }}`, `{{ ssn_image }}` and `{{ address_verification }}` placeholders at the very end on three separate lines.

            **SENDER'S (USER'S) CORRECT INFORMATION (use these exact values in the letter header):**
            - Name: {user_info.get('firstname', '')} {user_info.get('middlename', '')} {user_info.get('lastname', '')}
            - Address: {user_info.get('address', '')}, {user_info.get('city', '')}, {user_info.get('state', '')} {user_info.get('zipcode', '')}
            - DOB: {user_info.get('date_of_birth', 'N/A')}
            - SSN: {user_info.get('ssn', '***-**-****')}

            **RECIPIENT INFORMATION:**
            {recipient_info.get('name', 'BUREAU')}
            {recipient_info.get('address', 'ADDRESS NOT FOUND')}

            **LIST OF VIOLATIONS TO ADDRESS (Translate these descriptions to {language})::**
            {violation_list}

            **FINAL OUTPUT:** ONLY the Markdown letter string.
        """
        return Task(
            description=description,
            agent=agent,
            expected_output=f"A complete Personal Information dispute letter in Markdown in {language}."
        )

def process_pi_letters(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Main entry point for generating Personal Information dispute letters.
    Uses pre-flagged violations from CreditProfileSnapshot.analysis_personal_information.
    """
    logger.info("Starting PI letter generation workflow.")

    user_id = payload.get("user_id")
    month = payload.get("month")
    year = payload.get("year")
    language = payload.get("language", "english").lower()
    round_num = payload.get("round", 1)

    try:
        extracted_data = extract_pi_payload_data(payload)
        if "error" in extracted_data:
            return {
                "status": "error",
                "message": extracted_data["error"],
                "letters_generated": 0,
                "dispute_letters": {},
                "dispute_id": payload.get("dispute_id", "N/A"),
                "token_usage": {
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0,
                    "total_cost_usd": "0.000000",
                    "per_letter_breakdown": []
                },
                "timestamp": datetime.now().isoformat()
            }
            
        user_info = extracted_data["user_info"]
        tone = extracted_data["tone"]
        
        # Get model name from payload
        DEFAULT_MODEL = "groq/openai/gpt-oss-120b"
        model_name = payload.get("model") or DEFAULT_MODEL
        
        agents = PI_DisputeAgents()
        tasks = PI_DisputeTasks()
        
        final_dispute_letters = {}
        all_usage_metrics = []
        total_input_tokens = 0
        total_output_tokens = 0
        total_cost = 0.0

        for idx, bureau_item in enumerate(extracted_data["bureaus_to_dispute"]):
            recipient = bureau_item["recipient_info"]
            # The violations are in accounts[0]["violations"]["violations"]
            violations = bureau_item["accounts"][0]["violations"]["violations"]
            
            letter_agent = agents.letter_generator_agent(model_name=model_name)
            letter_task = tasks.generate_pi_letter_task(
                agent=letter_agent,
                user_info=user_info,
                recipient_info=recipient,
                violations=violations,
                round_num=round_num,
                tone=tone,
                language=language
            )
            
            from crewai import Crew
            crew = Crew(agents=[letter_agent], tasks=[letter_task], verbose=False)
            result_obj = crew.kickoff()
            
            letter_content = str(result_obj)
            bureau_key = recipient["name"].lower()
            final_dispute_letters[bureau_key] = {"letter_content": letter_content}
            
            # Simple usage tracking
            input_toks = 0
            output_toks = 0
            
            usage = getattr(crew, "usage_metrics", None)
            if usage:
                input_toks = getattr(usage, "prompt_tokens", 0)
                output_toks = getattr(usage, "completion_tokens", 0)

            # Fallback estimation if no usage metrics (matching pi_letter.py logic)
            if input_toks == 0 and output_toks == 0:
                input_toks = int(len(str(bureau_item).split()) * 1.3)
                output_toks = int(len(letter_content.split()) * 1.1)
                
            total_toks = input_toks + output_toks
            
            # Calculate cost
            pricing = GROQ_PRICING.get(model_name, {"input": 0.15 / 1e6, "output": 0.75 / 1e6})
            letter_cost = (input_toks * pricing["input"]) + (output_toks * pricing["output"])
            
            usage_metrics = {
                "model": model_name,
                "input_tokens": int(input_toks),
                "output_tokens": int(output_toks),
                "total_tokens": int(total_toks),
                "cost_usd": round(letter_cost, 8),
            }
            all_usage_metrics.append(usage_metrics)
            
            total_input_tokens += input_toks
            total_output_tokens += output_toks
            total_cost += letter_cost

        return {
            "status": "success",
            "letters_generated": len(final_dispute_letters),
            "round_number": round_num,
            "language": language,
            "dispute_letters": final_dispute_letters,
            "dispute_id": payload.get("dispute_id", "N/A"),
            "model_used": model_name,
            "token_usage": {
                "input_tokens": int(total_input_tokens),
                "output_tokens": int(total_output_tokens),
                "total_tokens": int(total_input_tokens + total_output_tokens),
                "total_cost_usd": f"{total_cost:.6f}",
                "per_letter_breakdown": all_usage_metrics,
            },
            "timestamp": datetime.now().isoformat(),
        }

    except Exception as e:
        logger.error(f"PI letter workflow error: {e}", exc_info=True)
        return {
            "status": "error",
            "message": str(e),
            "letters_generated": 0,
            "dispute_letters": {},
            "dispute_id": payload.get("dispute_id", "N/A"),
            "token_usage": {
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "total_cost_usd": "0.000000",
                "per_letter_breakdown": []
            },
            "timestamp": datetime.now().isoformat(),
        }