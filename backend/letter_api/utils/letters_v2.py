"""
letters_v2.py - Letter generation using pre-flagged violations from CreditProfileSnapshot.

This module skips the violation flagging step (already done by engine_api analysis)
and instead matches payload accounts to analysis/creditprofile snapshot columns,
then uses those violations to generate letters.

Input/Output payloads remain the same as letters.py.
"""

import json
import logging
import shutil
import tempfile
import concurrent.futures
from datetime import datetime
from typing import Dict, Any, List, Optional

from engine_api.models import CreditProfileSnapshot
from crewai import Crew, Task, Agent

# Import shared components from letters.py
from .letters import (
    extract_personal_info,
    extract_accounts,
    get_recipient_address,
    safe_get,
    BUREAU_MAPPING,
    RECIPIENT,
    normalize_bureau_name,
    CreditDisputeAgents,
    GROQ_PRICING,
)

logger = logging.getLogger(__name__)

ALLOWED_STRATEGIES_BY_GROUP = {
    "public_record": {
        "BUREAU_DISPUTE",
        "MOV_REQUEST",
        "INTENT_TO_LITIGATE",
        "BROKER_DISPUTE",
        "DIRECT_DISPUTE",
        "COURT_RECORDS_REQUEST",
        "CFPB_COMPLAINT",
        "BBB_COMPLAINT",
        "ATTORNEY_GENERAL_COMPLAINT",
    },
    "negative_account": {
        "DEBT_VALIDATION",
        "CEASE_AND_DESIST",
        "PAY_FOR_DELETE",
        "BUREAU_DISPUTE",
        "DIRECT_DISPUTE",
        "CFPB_COMPLAINT",
        "BBB_COMPLAINT",
        "ATTORNEY_GENERAL_COMPLAINT",
    },
    "hard_inquiry": {
        "BUREAU_DISPUTE",
        "INQUIRY_REMOVAL",
        "AUTHORIZATION_CHALLENGE",
        "CFPB_COMPLAINT",
        "BBB_COMPLAINT",
        "ATTORNEY_GENERAL_COMPLAINT",
    },
    "late_payment": {
        "BUREAU_DISPUTE",
        "DIRECT_DISPUTE",
        "GOODWILL_LETTER",
        "CFPB_COMPLAINT",
        "BBB_COMPLAINT",
        "ATTORNEY_GENERAL_COMPLAINT",
    },
}

STRATEGY_TARGET = {
    "BUREAU_DISPUTE": "credit_bureau",
    "MOV_REQUEST": "credit_bureau",
    "INTENT_TO_LITIGATE": "credit_bureau",
    "INQUIRY_REMOVAL": "credit_bureau",
    "DIRECT_DISPUTE": "furnisher",
    "AUTHORIZATION_CHALLENGE": "furnisher",
    "GOODWILL_LETTER": "furnisher",
    "DEBT_VALIDATION": "debt_collector",
    "CEASE_AND_DESIST": "debt_collector",
    "PAY_FOR_DELETE": "debt_collector",
    "BROKER_DISPUTE": "data_broker",
    "COURT_RECORDS_REQUEST": "court_clerk",
    "CFPB_COMPLAINT": "regulatory",
    "BBB_COMPLAINT": "regulatory",
    "ATTORNEY_GENERAL_COMPLAINT": "regulatory",
}

NON_BUREAU_CONTACT_TARGETS = {"data_broker", "court_clerk", "regulatory", "debt_collector"}

CONTACT_KEYS_BY_TARGET = {
    "data_broker": ["data_broker_contacts", "dataBrokerContacts", "data_broker_addresses", "dataBrokerAddresses"],
    "court_clerk": ["court_clerk_contacts", "courtClerkContacts", "court_contacts", "courtContacts"],
    "regulatory": ["regulatory_contacts", "regulatoryContacts", "cfpb_contacts", "cfpbContacts", "bbb_contacts", "ag_contacts", "attorney_general_contacts"],
    "debt_collector": ["debt_collector_contacts", "debtCollectorContacts", "debt_collectors", "debtCollectors", "creditContacts"],
}


def _normalize_strategy_key(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().upper().replace(" ", "_")


def _extract_selected_strategy(account: Dict[str, Any]) -> str:
    for key in ("selected_strategy", "strategy", "selectedStrategy", "dispute_strategy"):
        if key in account and account.get(key):
            return _normalize_strategy_key(account.get(key))
    return ""


def _classify_item_group(account: Dict[str, Any]) -> str:
    class_type = str(account.get("class_type") or "").lower()
    status = str(account.get("account_status") or account.get("status") or "").lower()
    acct_type = str(account.get("account_type") or "").lower()
    if "inquir" in class_type or "inquir" in acct_type:
        return "hard_inquiry"
    if "public_record" in class_type or "bankrupt" in acct_type:
        return "public_record"
    if "late" in class_type or "late" in status or "past due" in status or "delinquent" in status:
        return "late_payment"
    return "negative_account"


def _get_payload_contacts(payload_root: Dict[str, Any], target: str) -> List[Dict[str, Any]]:
    keys = CONTACT_KEYS_BY_TARGET.get(target, [])
    all_contacts = []
    for k in keys:
        val = payload_root.get(k)
        if isinstance(val, list):
            all_contacts.extend([c for c in val if isinstance(c, dict)])
        elif isinstance(val, dict):
            all_contacts.append(val)
    return all_contacts


def _build_address(contact: Dict[str, Any]) -> str:
    if not isinstance(contact, dict):
        return ""
    if contact.get("address"):
        return str(contact.get("address")).strip()
    line1 = contact.get("line1") or contact.get("street") or contact.get("address_line_1") or ""
    line2 = contact.get("line2") or contact.get("address_line_2") or ""
    city = contact.get("city") or ""
    state = contact.get("state") or contact.get("state_abbreviation") or ""
    zipcode = contact.get("zipcode") or contact.get("zip") or ""
    rows = []
    first_line = " ".join([str(x).strip() for x in [line1, line2] if str(x).strip()]).strip()
    if first_line:
        rows.append(first_line)
    second_line = ", ".join([str(x).strip() for x in [city, state] if str(x).strip()]).strip()
    if zipcode:
        second_line = (second_line + f" {zipcode}").strip()
    if second_line:
        rows.append(second_line)
    return "\n".join(rows).strip()


def _pick_contact_by_name(contacts: List[Dict[str, Any]], account: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not contacts:
        return None
    match_name = _normalize_match_value(
        account.get("furnisher_name") or account.get("creditor_name") or account.get("furnisher")
    )
    if match_name:
        for c in contacts:
            cname = _normalize_match_value(c.get("name") or c.get("company") or c.get("entity_name"))
            if cname and (match_name in cname or cname in match_name):
                return c
    return contacts[0]


def _recipient_from_payload_contact(contact: Dict[str, Any], target: str) -> Dict[str, Any]:
    address = _build_address(contact)
    return {
        "id": contact.get("id"),
        "name": contact.get("name") or contact.get("company") or contact.get("entity_name") or target.replace("_", " ").title(),
        "address": address,
        "recipient_type": target.upper(),
    }


def _strategy_prompt_prefix(strategy: str, target: str) -> str:
    target_label = target.replace("_", " ").title()
    return (
        f"[V2 STRATEGY MODE]\n"
        f"- Selected strategy: {strategy}\n"
        f"- Target authority: {target_label}\n"
        f"- IMPORTANT: Draft this as a {strategy} letter. Do not default to generic dispute wording.\n"
        f"- Use only violations and facts relevant to {strategy}.\n"
    )


def _strategy_dispute_method(strategy: str, fallback: str) -> str:
    mapping = {
        "MOV_REQUEST": "metro-2",
        "DEBT_VALIDATION": "consumer-law",
        "CEASE_AND_DESIST": "consumer-law",
        "PAY_FOR_DELETE": "consumer-law",
        "CFPB_COMPLAINT": "consumer-law",
        "AUTHORIZATION_CHALLENGE": "consumer-law",
    }
    return mapping.get(strategy, fallback)


def _strategy_letter_format(strategy: str, fallback: str) -> str:
    mapping = {
        "CFPB_COMPLAINT": "cfpb",
        "BBB_COMPLAINT": "cfpb",
        "ATTORNEY_GENERAL_COMPLAINT": "cfpb",
        "GOODWILL_LETTER": "storytelling",
    }
    return mapping.get(strategy, fallback)


def _strategy_key(strategy: str) -> str:
    return strategy.lower().replace("_", "-")


class CreditDisputeTasksV2:
    """V2-native strategy prompt builders. No v1 prompt reuse. Might change the architecture of this."""

    STRATEGY_SPECS = {
        "BUREAU_DISPUTE": {
            "objective": "Request CRA reinvestigation and correction/deletion of inaccurate reporting.",
            "legal_framing": "FCRA §§ 611, 607 and Metro-2 reporting accuracy standards.",
            "remedy": "Verify, correct, or delete unsupported/inaccurate entries within statutory timelines.",
        },
        "MOV_REQUEST": {
            "objective": "Demand Method of Verification details for disputed reporting.",
            "legal_framing": "FCRA §611(a) reinvestigation obligations and verification transparency.",
            "remedy": "Provide MOV details or delete unverifiable tradelines.",
        },
        "INTENT_TO_LITIGATE": {
            "objective": "Issue final pre-litigation notice for repeated unresolved inaccuracies.",
            "legal_framing": "FCRA §§ 611, 623 and preserved rights for formal escalation.",
            "remedy": "Immediate correction/deletion and written response before formal action.",
        },
        "BROKER_DISPUTE": {
            "objective": "Dispute data broker reporting and demand suppression/deletion of inaccurate records.",
            "legal_framing": "FCRA accuracy principles and applicable state privacy/UDAP protections.",
            "remedy": "Delete/suppress disputed broker data and confirm action in writing.",
        },
        "DIRECT_DISPUTE": {
            "objective": "Dispute directly with furnisher and require internal investigation.",
            "legal_framing": "FCRA §623 duties for furnishers to report complete and accurate information.",
            "remedy": "Correct or delete inaccurate reporting and notify bureaus of corrections.",
        },
        "COURT_RECORDS_REQUEST": {
            "objective": "Request certified court records to validate public record reporting accuracy.",
            "legal_framing": "Public-record accuracy duties and evidentiary verification standards.",
            "remedy": "Provide certified record details or acknowledge record mismatch.",
        },
        "CFPB_COMPLAINT": {
            "objective": "File formal regulatory complaint style letter summarizing unresolved harms and defects.",
            "legal_framing": "Consumer protection and credit reporting compliance obligations.",
            "remedy": "Regulatory intervention and documented corrective action plan.",
        },
        "BBB_COMPLAINT": {
            "objective": "File formal complaint with the Better Business Bureau regarding unfair business practices and reporting inaccuracies.",
            "legal_framing": "Business ethics, consumer protection standards, and FCRA/FDCPA compliance.",
            "remedy": "Mediation to correct inaccuracies and resolve business practice failure.",
        },
        "ATTORNEY_GENERAL_COMPLAINT": {
            "objective": "File formal complaint with the State Attorney General regarding systemic violations of consumer protection laws.",
            "legal_framing": "State consumer protection acts (UDAP) and federal statutes (FCRA/FDCPA).",
            "remedy": "State regulatory review and enforcement of consumer reporting rights.",
        },
        "DEBT_VALIDATION": {
            "objective": "Demand full debt validation and chain-of-title proof.",
            "legal_framing": "FDCPA §809 and FCRA furnishing accuracy duties.",
            "remedy": "Cease collection/reporting until proper validation is supplied.",
        },
        "CEASE_AND_DESIST": {
            "objective": "Demand cessation of impermissible collection communications/actions.",
            "legal_framing": "FDCPA communication restrictions and unfair practice prohibitions.",
            "remedy": "Stop collection contact and update reporting conduct immediately.",
        },
        "PAY_FOR_DELETE": {
            "objective": "Propose negotiated settlement conditioned on tradeline deletion.",
            "legal_framing": "Consumer settlement negotiation with reporting correction commitments.",
            "remedy": "Written pay-for-delete terms and post-payment deletion confirmation.",
        },
        "INQUIRY_REMOVAL": {
            "objective": "Dispute hard inquiry lacking permissible purpose and request removal.",
            "legal_framing": "FCRA §604 permissible purpose and §611 dispute rights.",
            "remedy": "Remove unverifiable/unauthorized inquiry from bureau files.",
        },
        "AUTHORIZATION_CHALLENGE": {
            "objective": "Challenge furnisher authorization proof for inquiry access.",
            "legal_framing": "FCRA permissible purpose and recordkeeping duties.",
            "remedy": "Provide signed authorization evidence or request deletion support.",
        },
        "GOODWILL_LETTER": {
            "objective": "Request goodwill adjustment for isolated late payment event.",
            "legal_framing": "Good-faith creditor accommodation; avoid hard legal threat framing.",
            "remedy": "Courtesy removal/adjustment of negative mark based on payment history context.",
        },
    }

    TONE_GUIDE = {
        "professional": "Use professional business language and concise factual statements.",
        "legal": "Use assertive legal language with clear statutory references.",
        "plain": "Use plain-language, consumer-friendly wording without technical jargon overload.",
    }

    def _build_strategy_task(
        self,
        agent: Agent,
        strategy: str,
        user_info: Dict[str, Any],
        recipient: Dict[str, Any],
        disputed_accounts_info: List[Dict[str, Any]],
        round_num: int,
        tone: str,
        language: str,
        previous_letter_summary: str = "",
    ) -> Task:
        spec = self.STRATEGY_SPECS.get(strategy, self.STRATEGY_SPECS["BUREAU_DISPUTE"])
        tone_rule = self.TONE_GUIDE.get((tone or "").lower(), self.TONE_GUIDE["professional"])

        return Task(
            description=f"""
You are drafting a strategy-specific dispute letter.

MANDATE:
- Strategy: {strategy}
- Language: {language.upper()}
- Round: {round_num}
- Target Recipient: {recipient.get("name", "Unknown Recipient")}

STRATEGY OBJECTIVE:
{spec["objective"]}

LEGAL FRAMING:
{spec["legal_framing"]}

REQUESTED REMEDY:
{spec["remedy"]}

TONE:
{tone_rule}

RECIPIENT BLOCK (must appear exactly in letter header):
{recipient.get("name", "")}
{recipient.get("address", "")}

CONSUMER INFO:
{json.dumps(user_info, indent=2, default=str)}

DISPUTED ITEMS (strategy-scoped violations already filtered):
{json.dumps(disputed_accounts_info, indent=2, default=str)}

PREVIOUS LETTER SUMMARY (if any):
{previous_letter_summary or "None"}

HARD RULES:
1. Write a complete mail-ready letter with date, recipient block, subject, salutation, body, and close.
2. Address each disputed item present in input with specific facts and requested remedy.
3. Keep all arguments consistent with strategy {strategy}; do not switch to unrelated strategy.
4. If strategy is GOODWILL_LETTER, avoid litigation threat language and keep goodwill framing.
5. If strategy is CFPB_COMPLAINT, use concise complaint style and explicit chronology of prior disputes.
6. Do not output JSON. Output only final letter text.
""",
            expected_output="A complete strategy-specific dispute letter in final ready-to-send format.",
            agent=agent,
        )

    # Explicit per-strategy task methods
    def bureau_dispute(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="BUREAU_DISPUTE", **kwargs)

    def mov_request(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="MOV_REQUEST", **kwargs)

    def intent_to_litigate(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="INTENT_TO_LITIGATE", **kwargs)

    def broker_dispute(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="BROKER_DISPUTE", **kwargs)

    def direct_dispute(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="DIRECT_DISPUTE", **kwargs)

    def court_records_request(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="COURT_RECORDS_REQUEST", **kwargs)

    def cfpb_complaint(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="CFPB_COMPLAINT", **kwargs)

    def bbb_complaint(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="BBB_COMPLAINT", **kwargs)

    def attorney_general_complaint(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="ATTORNEY_GENERAL_COMPLAINT", **kwargs)

    def debt_validation(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="DEBT_VALIDATION", **kwargs)

    def cease_and_desist(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="CEASE_AND_DESIST", **kwargs)

    def pay_for_delete(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="PAY_FOR_DELETE", **kwargs)

    def inquiry_removal(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="INQUIRY_REMOVAL", **kwargs)

    def authorization_challenge(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="AUTHORIZATION_CHALLENGE", **kwargs)

    def goodwill_letter(self, *args, **kwargs) -> Task:
        return self._build_strategy_task(*args, strategy="GOODWILL_LETTER", **kwargs)


def _run_letter_generation_task_v2(
    agents: CreditDisputeAgents,
    tasks_v2: CreditDisputeTasksV2,
    group_data: Dict[str, Any],
    user_info: Dict[str, Any],
    round_num: int,
    tone: str,
    strategy: str,
    previous_letter_summary: str,
    language: str,
) -> Optional[Dict[str, Any]]:
    """
    V2-only runner: routes to explicit strategy prompt functions and executes Crew.
    """
    letter_agent = agents.letter_generator_agent()
    recipient_info = group_data["recipient_info"]
    disputed_accounts_info = group_data["accounts"]

    strategy_method_map = {
        "BUREAU_DISPUTE": tasks_v2.bureau_dispute,
        "MOV_REQUEST": tasks_v2.mov_request,
        "INTENT_TO_LITIGATE": tasks_v2.intent_to_litigate,
        "BROKER_DISPUTE": tasks_v2.broker_dispute,
        "DIRECT_DISPUTE": tasks_v2.direct_dispute,
        "COURT_RECORDS_REQUEST": tasks_v2.court_records_request,
        "CFPB_COMPLAINT": tasks_v2.cfpb_complaint,
        "BBB_COMPLAINT": tasks_v2.bbb_complaint,
        "ATTORNEY_GENERAL_COMPLAINT": tasks_v2.attorney_general_complaint,
        "DEBT_VALIDATION": tasks_v2.debt_validation,
        "CEASE_AND_DESIST": tasks_v2.cease_and_desist,
        "PAY_FOR_DELETE": tasks_v2.pay_for_delete,
        "INQUIRY_REMOVAL": tasks_v2.inquiry_removal,
        "AUTHORIZATION_CHALLENGE": tasks_v2.authorization_challenge,
        "GOODWILL_LETTER": tasks_v2.goodwill_letter,
    }
    builder = strategy_method_map.get(strategy)
    if builder is None:
        logger.error(f"No v2 task builder found for strategy {strategy}")
        return None

    try:
        task = builder(
            agent=letter_agent,
            user_info=user_info,
            recipient=recipient_info,
            disputed_accounts_info=disputed_accounts_info,
            round_num=round_num,
            tone=tone,
            language=language,
            previous_letter_summary=previous_letter_summary,
        )
        crew_letter = Crew(agents=[letter_agent], tasks=[task], verbose=True)
        result_obj = crew_letter.kickoff()
        letter_content = str(result_obj)

        input_tokens = 0
        output_tokens = 0
        total_tokens = 0
        model_name = getattr(letter_agent.llm, "model", "groq/openai/gpt-oss-120b")
        pricing = GROQ_PRICING.get(model_name, {"input": 0.15 / 1_000_000, "output": 0.60 / 1_000_000})

        usage = getattr(result_obj, "token_usage", None)
        if usage:
            input_tokens = getattr(usage, "prompt_tokens", 0)
            output_tokens = getattr(usage, "completion_tokens", 0)
            total_tokens = getattr(usage, "total_tokens", input_tokens + output_tokens)
        if total_tokens == 0 and hasattr(crew_letter, "usage_metrics") and crew_letter.usage_metrics:
            input_tokens = getattr(crew_letter.usage_metrics, "prompt_tokens", 0)
            output_tokens = getattr(crew_letter.usage_metrics, "completion_tokens", 0)
            total_tokens = getattr(crew_letter.usage_metrics, "total_tokens", input_tokens + output_tokens)
        if total_tokens == 0:
            input_tokens = int(len(task.description.split()) * 1.3)
            output_tokens = int(len(letter_content.split()) * 1.1)
            total_tokens = input_tokens + output_tokens

        cost = (input_tokens * pricing["input"]) + (output_tokens * pricing["output"])

        recipient_name = recipient_info.get("name", "recipient").lower().replace(" ", "-")
        base_letter_key = f"{recipient_name}-{_strategy_key(strategy)}"
        return {
            "letter_key": base_letter_key,
            "letter_content": letter_content,
            "usage": {
                "model": model_name,
                "input_tokens": int(input_tokens),
                "output_tokens": int(output_tokens),
                "total_tokens": int(total_tokens),
                "cost_usd": round(cost, 8),
            },
        }
    except Exception as e:
        logger.error(f"V2 letter generation failed for strategy {strategy}: {e}", exc_info=True)
        return None


def _normalize_match_value(val: Any) -> str:
    """Normalize a value for matching (handle None, empty, type coercion)."""
    if val is None or val == "" or val in ("-", "--", "N/A"):
        return ""
    return str(val).strip().lower()


def _match_account_to_analysis(
    payload_account: Dict[str, Any],
    analysis_item: Dict[str, Any],
) -> bool:
    """
    Match a payload account to an analysis result using key identifiers.
    Uses: id, credit_bureau_id, furnisher_name, account_number, date_opened.
    """
    item_type = analysis_item.get("item_type")
    if item_type not in ("account", "inquiry", "public_record"):
        return False

    # Primary match: id (account_history id, inquiry_id, record_id)
    payload_id = payload_account.get("id") or payload_account.get("account_id")
    analysis_item_id = analysis_item.get("item_id")
    if payload_id is not None and analysis_item_id is not None:
        if str(payload_id) == str(analysis_item_id):
            return True

    # Fallback: match by composite key
    payload_bureau = _normalize_match_value(
        payload_account.get("credit_bureau_id") or payload_account.get("credit_bureau")
    )
    payload_furnisher = _normalize_match_value(
        payload_account.get("furnisher_name") or payload_account.get("creditor_name") or payload_account.get("furnisher")
    )
    payload_acct_num = _normalize_match_value(payload_account.get("account_number"))
    payload_date_opened = _normalize_match_value(payload_account.get("date_opened"))

    analysis_furnisher = _normalize_match_value(analysis_item.get("furnisher"))
    # Analysis result may have nested structure - check result for account details
    result = analysis_item.get("result", {})
    analysis_acct_num = _normalize_match_value(
        result.get("account_number") or result.get("account_name")
    )

    # Match on furnisher + account_number (for accounts)
    if item_type == "account" and payload_furnisher and payload_acct_num:
        if payload_furnisher == analysis_furnisher and payload_acct_num == analysis_acct_num:
            if payload_bureau:
                # If bureau specified, try to match (analysis may not store bureau per-item)
                return True
            return True

    # For inquiries: match by furnisher/creditor
    if item_type == "inquiry" and payload_furnisher == analysis_furnisher:
        return True

    return False


def _transform_engine_violations_to_letter_format(
    engine_violations: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Transform engine_api analysis violations to the format expected by the letter generator.
    Letter generator expects: key_statutes, exact_citations, dispute_reason.
    Engine returns: law, section, description, severity, evidence, recommended_action.
    """
    transformed = []
    for v in engine_violations or []:
        law = v.get("law", "")
        section = v.get("section", "")
        description = v.get("description", "")
        recommended = v.get("recommended_action", "")

        key_statutes = []
        if section:
            key_statutes.append(f"{law} {section}".strip() if law else section)
        elif law:
            key_statutes.append(law)

        dispute_reason = description or recommended or "Potential reporting inaccuracy."

        fcra_sections = [s for s in key_statutes if "FCRA" in str(s) or "1681" in str(s)]
        other_statutes = [s for s in key_statutes if s not in fcra_sections] if key_statutes else []

        transformed.append({
            "key_statutes": key_statutes if key_statutes else ["FCRA"],
            "dispute_reason": dispute_reason,
            "exact_citations": {
                "fcra_sections": fcra_sections,
                "us_code_sections": [],
                "cfr_sections": [],
                "metro2_fields": [],
                "other_statutes": other_statutes or key_statutes,
            },
            "law": law,
            "section": section,
            "description": description,
            "severity": v.get("severity", "medium"),
        })
    return {"violations": transformed, "count": len(transformed)}


def _fetch_analysis_snapshot(user_id: int) -> Optional[Dict[str, Any]]:
    """Fetch the latest CreditProfileSnapshot for a user."""
    try:
        snapshot = CreditProfileSnapshot.objects.filter(
            user_id=user_id,
            deleted_at__isnull=True,
        ).order_by("-created_at").first()

        if not snapshot:
            logger.warning(f"No CreditProfileSnapshot found for user_id={user_id}")
            return None

        # Parse analysis_account_history (stored as JSON string)
        account_results = []
        if snapshot.analysis_account_history:
            try:
                account_results = json.loads(snapshot.analysis_account_history)
            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse analysis_account_history: {e}")
                return None

        # Parse inquiries and public records
        inquiry_results = snapshot.analysis_inquiries or []
        public_record_results = snapshot.analysis_public_records or []

        return {
            "account_results": account_results,
            "inquiry_results": inquiry_results,
            "public_record_results": public_record_results,
        }
    except Exception as e:
        logger.error(f"Error fetching CreditProfileSnapshot: {e}", exc_info=True)
        return None


def extract_payload_data_v2(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extract payload data for v2 flow. Same structure as letters.py but requires
    user_id for snapshot lookup. Uses pre-flagged violations from analysis.
    """
    logger.info("Starting v2 payload data extraction.")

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

    user_info = extract_personal_info(payload)
    extracted_accounts = extract_accounts(payload)
    if isinstance(extracted_accounts, tuple):
        accounts, _account_meta = extracted_accounts
    else:
        accounts = extracted_accounts

    # Defensive normalization: downstream logic expects a flat list of account dicts.
    if not isinstance(accounts, list):
        logger.warning(
            f"Unexpected extract_accounts payload type {type(accounts).__name__}; defaulting to empty account list."
        )
        accounts = []

    if not accounts:
        return {
            "user_info": user_info,
            "accounts_to_dispute": [],
            "user_id": None,
            "round": 1,
            "tone": "professional",
            "dispute_method": "standard",
            "letter_format": "storytelling",
            "violations_per_account": None,
            "previous_letter_summary": "",
            "language": "english",
            "validation_errors": [],
        }

    user_id = initial_payload.get("user_id") or payload.get("user_id")
    if not user_id:
        logger.warning("user_id not found in payload - cannot fetch analysis snapshot")

    # Fetch analysis snapshot
    analysis_data = _fetch_analysis_snapshot(int(user_id)) if user_id else None

    round_num = safe_get(initial_payload, ["round"], 1)
    tone = safe_get(initial_payload, ["tone"], "professional")
    dispute_method = safe_get(initial_payload, ["dispute_method"], "standard")
    letter_format = safe_get(initial_payload, ["format"], "storytelling")
    violations_per_account = safe_get(initial_payload, ["violations_per_account"], None)
    language = safe_get(initial_payload, ["language"], "english").lower()
    previous_letter_summary = initial_payload.get("previous_letter_summary", "")

    if violations_per_account:
        try:
            violations_per_account = int(violations_per_account)
        except (ValueError, TypeError):
            violations_per_account = None

    # Build combined analysis results for matching
    all_analysis_items = []
    if analysis_data:
        all_analysis_items.extend(analysis_data.get("account_results", []))
        all_analysis_items.extend(analysis_data.get("inquiry_results", []))
        all_analysis_items.extend(analysis_data.get("public_record_results", []))

    # Process each account: strict strategy validation + recipient + scoped violations
    processed_accounts = []
    validation_errors = []
    for account in accounts:
        account_id = account.get("id", "N/A")
        selected_strategy = _extract_selected_strategy(account)
        if not selected_strategy:
            validation_errors.append({
                "account_id": account_id,
                "error": "missing_selected_strategy",
                "message": "Each selected item must include selected_strategy in v2 payload.",
            })
            continue

        item_group = _classify_item_group(account)
        allowed = ALLOWED_STRATEGIES_BY_GROUP.get(item_group, set())
        if selected_strategy not in allowed:
            validation_errors.append({
                "account_id": account_id,
                "error": "invalid_strategy_for_item_type",
                "item_group": item_group,
                "selected_strategy": selected_strategy,
                "allowed_strategies": sorted(list(allowed)),
                "message": f"Strategy {selected_strategy} is not allowed for item group {item_group}.",
            })
            continue

        target = STRATEGY_TARGET.get(selected_strategy)
        if not target:
            validation_errors.append({
                "account_id": account_id,
                "error": "unsupported_strategy_target",
                "selected_strategy": selected_strategy,
                "message": f"No target mapping found for strategy {selected_strategy}.",
            })
            continue

        # Resolve recipient by strategy target
        recipient = None
        if target == "credit_bureau":
            account_for_recipient = {**account, "recipient_type": RECIPIENT["BUREAU"]}
            recipient = get_recipient_address(account_for_recipient, initial_payload)
            if recipient:
                recipient["recipient_type"] = RECIPIENT["BUREAU"]
        elif target == "furnisher":
            account_for_recipient = {**account, "recipient_type": RECIPIENT["FURNISHER"]}
            recipient = get_recipient_address(account_for_recipient, initial_payload)
            if recipient:
                recipient["recipient_type"] = RECIPIENT["FURNISHER"]
        else:
            contacts = _get_payload_contacts(initial_payload, target)
            # Strategy-aware contact picking for regulatory/other targets
            contact = None
            if target == "regulatory":
                # Prefer contact whose name contains strategy keywords (BBB, Attorney General, etc.)
                keywords = selected_strategy.replace("_", " ").lower().split()
                for c in contacts:
                    cname = (c.get("name") or c.get("company") or "").lower()
                    if any(kw in cname for kw in keywords):
                        contact = c
                        break
            
            if not contact:
                contact = _pick_contact_by_name(contacts, account)
                
            if contact:
                recipient = _recipient_from_payload_contact(contact, target)

        if not recipient or not recipient.get("name") or not recipient.get("address"):
            error_type = "missing_required_target_contact" if target in NON_BUREAU_CONTACT_TARGETS else "missing_recipient"
            validation_errors.append({
                "account_id": account_id,
                "error": error_type,
                "selected_strategy": selected_strategy,
                "target_type": target,
                "message": f"Missing valid recipient/contact for strategy target {target}.",
            })
            continue

        # Match to analysis and get violations
        violations_data = {"violations": [], "count": 0}
        fallback_reason = None
        if analysis_data and all_analysis_items:
            for analysis_item in all_analysis_items:
                if _match_account_to_analysis(account, analysis_item):
                    result = analysis_item.get("result", {})
                    strategy_buckets = result.get("violations_by_strategy", {})
                    engine_violations = []
                    
                    # 1. Try strategy_buckets first
                    if isinstance(strategy_buckets, dict):
                        engine_violations = strategy_buckets.get(selected_strategy, []) or []
                    
                    # 2. Filter result.violations by applicable_strategies field
                    if not engine_violations:
                        all_violations = result.get("violations", []) or []
                        engine_violations = [
                            v for v in all_violations 
                            if isinstance(v, dict) and selected_strategy in v.get("applicable_strategies", [])
                        ]
                        if engine_violations:
                            fallback_reason = f"filtered_by_applicable_strategies:{selected_strategy}"
                    
                    # 3. Fallback to all violations if still empty
                    if not engine_violations:
                        engine_violations = result.get("violations", []) or []
                        fallback_reason = (
                            f"strategy_bucket_missing_or_empty:{selected_strategy}; used total result.violations fallback"
                        )
                    violations_data = _transform_engine_violations_to_letter_format(
                        engine_violations
                    )
                    logger.info(
                        f"Matched account {account.get('id')} to analysis for {selected_strategy}, "
                        f"found {len(engine_violations)} violations"
                    )
                    break
            else:
                validation_errors.append({
                    "account_id": account_id,
                    "error": "analysis_match_not_found",
                    "selected_strategy": selected_strategy,
                    "message": "No matching analysis item found in latest snapshot.",
                })
                continue
        else:
            validation_errors.append({
                "account_id": account_id,
                "error": "missing_analysis_snapshot",
                "selected_strategy": selected_strategy,
                "message": "No analysis snapshot data available for v2 strategy-scoped letters.",
            })
            continue

        processed_accounts.append({
            "account_details": account,
            "recipient": recipient,
            "violations": violations_data,
            "strategy": selected_strategy,
            "target_type": target,
            "item_group": item_group,
            "analysis_match_id": analysis_item.get("item_id"),
            "fallback_reason": fallback_reason,
        })

    logger.info(
        f"V2 extracted {len(processed_accounts)} strategy-scoped accounts "
        f"(validation_errors={len(validation_errors)})."
    )

    return {
        "user_info": user_info,
        "accounts_to_dispute": processed_accounts,
        "user_id": user_id,
        "round": int(round_num),
        "tone": tone,
        "dispute_method": dispute_method,
        "letter_format": letter_format,
        "violations_per_account": violations_per_account,
        "previous_letter_summary": previous_letter_summary,
        "language": language,
        "validation_errors": validation_errors,
    }


def process_accounts_with_crewai_v2(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    V2 letter generation: uses pre-flagged violations from CreditProfileSnapshot.
    Skips violation analysis step; matches payload accounts to analysis and generates letters.
    Input/output payload format same as process_accounts_with_crewai.
    """
    logger.info("Starting v2 letter generation workflow (no violation flagging).")
    temp_dir = tempfile.mkdtemp()

    per_task_usage = {}
    total_input_tokens = 0
    total_output_tokens = 0
    total_cost = 0.0
    used_models = set()

    try:
        extracted_data = extract_payload_data_v2(payload)
        accounts_to_dispute = extracted_data["accounts_to_dispute"]
        validation_errors = extracted_data.get("validation_errors", [])

        if validation_errors:
            return {
                "status": "error",
                "message": "V2 validation failed for one or more selected items.",
                "errors": validation_errors,
                "letters_generated": 0,
                "dispute_letters": {},
                "language": extracted_data.get("language", "english"),
                "token_usage": {
                    "models_used": [],
                    "totals": {
                        "total_input_tokens": 0,
                        "total_output_tokens": 0,
                        "total_tokens": 0,
                        "total_cost_usd": "0.000000",
                    },
                    "per_task_breakdown": {},
                },
            }

        if not accounts_to_dispute:
            return {
                "status": "success",
                "letters_generated": 0,
                "dispute_letters": {},
                "token_usage": {
                    "models_used": [],
                    "totals": {
                        "total_input_tokens": 0,
                        "total_output_tokens": 0,
                        "total_tokens": 0,
                        "total_cost_usd": "0.000000",
                    },
                    "per_task_breakdown": {}
                },
                "language": extracted_data.get("language", "english"),
            }

        agents = CreditDisputeAgents()
        tasks_v2 = CreditDisputeTasksV2()

        # Skip Step 3 (violation analysis) - we already have violations from snapshot.
        # Group by recipient + strategy (v2 requirement).
        grouped_disputed_accounts = {}
        for item in accounts_to_dispute:
            recipient_key = item["recipient"]["name"]
            strategy = item.get("strategy", "BUREAU_DISPUTE")
            group_key = f"{recipient_key}::{strategy}"
            if group_key not in grouped_disputed_accounts:
                grouped_disputed_accounts[group_key] = {
                    "recipient_info": item["recipient"],
                    "accounts": [],
                    "strategy": strategy,
                    "target_type": item.get("target_type"),
                }
            grouped_disputed_accounts[group_key]["accounts"].append({
                "account_details": item["account_details"],
                "violations": item["violations"],
                "strategy": strategy,
            })

        # Step 5: Parallel Letter Generation (same as letters.py)
        final_dispute_letters = {}
        with concurrent.futures.ThreadPoolExecutor() as executor:
            letter_futures = {}
            for group_key, group_data in grouped_disputed_accounts.items():
                strategy = group_data.get("strategy", "BUREAU_DISPUTE")
                target_type = group_data.get("target_type", "credit_bureau")
                fut = executor.submit(
                    _run_letter_generation_task_v2,
                    agents,
                    tasks_v2,
                    group_data,
                    extracted_data["user_info"],
                    extracted_data["round"],
                    extracted_data["tone"],
                    strategy,
                    extracted_data["previous_letter_summary"],
                    extracted_data["language"],
                )
                letter_futures[fut] = {
                    "group_key": group_key,
                    "strategy": strategy,
                    "target_type": target_type,
                    "matched_item_ids": [
                        x.get("account_details", {}).get("id")
                        for x in group_data.get("accounts", [])
                    ],
                }

            for idx, future in enumerate(concurrent.futures.as_completed(letter_futures)):
                meta = letter_futures[future]
                result = future.result()
                if result:
                    recipient_name = meta["group_key"].split("::", 1)[0]
                    output_key = (
                        f"{recipient_name.lower().replace(' ', '-')}"
                        f"-{_strategy_key(meta['strategy'])}"
                    )
                    final_dispute_letters[output_key] = {
                        "letter_content": result["letter_content"],
                        "strategy": meta["strategy"],
                        "target_type": meta["target_type"],
                        "matched_item_ids": meta["matched_item_ids"],
                        "base_letter_key": result.get("letter_key"),
                    }
                    if result.get("usage"):
                        per_task_usage[f"letter_task_{idx}"] = result["usage"]
                        total_input_tokens += result["usage"].get("input_tokens", 0)
                        total_output_tokens += result["usage"].get("output_tokens", 0)
                        total_cost += result["usage"].get("cost_usd", 0.0)
                        used_models.add(result["usage"].get("model"))

        # Validation layer
        logger.info("--- Validation Layer Summary ---")
        all_letter_content = " ".join(
            letter["letter_content"] for letter in final_dispute_letters.values()
        )
        total_selected = len(accounts_to_dispute)
        validated_ids = set()
        missing_ids = set()
        for item in accounts_to_dispute:
            details = item["account_details"]
            acc_id = details.get("id", "Unknown ID")
            acc_num = details.get("account_number")
            if acc_num and str(acc_num) in all_letter_content:
                validated_ids.add(acc_id)
            else:
                missing_ids.add(acc_id)
        logger.info(f"Total Selected: {total_selected}")
        logger.info(f"Accounts in Letters: {len(validated_ids)}")
        logger.info(f"Missing: {len(missing_ids)}")
        if missing_ids:
            logger.warning(f"MISSING Account IDs: {list(missing_ids)}")

        processed_token_usage = {
            "models_used": list(filter(None, used_models)),
            "totals": {
                "total_input_tokens": total_input_tokens,
                "total_output_tokens": total_output_tokens,
                "total_tokens": total_input_tokens + total_output_tokens,
                "total_cost_usd": f"{total_cost:.6f}",
            },
            "per_task_breakdown": per_task_usage,
        }

        return {
            "status": "success",
            "letters_generated": len(final_dispute_letters),
            "round_number": extracted_data["round"],
            "language": extracted_data["language"],
            "dispute_letters": final_dispute_letters,
            "dispute_id": payload.get("dispute_id", "N/A"),
            "timestamp": datetime.now().isoformat(),
            "token_usage": processed_token_usage,
        }

    except Exception as e:
        logger.error(f"V2 workflow error: {e}", exc_info=True)
        return {"status": "error", "message": str(e)}
    finally:
        try:
            shutil.rmtree(temp_dir)
        except OSError:
            pass
