"""
s_letter_api/utils_v2.py – Complaint letter generation using pre-flagged violations from CreditProfileSnapshot.

Same prompts and flow as utils.process_special_letter_request, but:
- Payload must include user_id.
- Dispute context is built from analysis violations (accounts, inquiries, public records).
- Supports an `items` list in the payload for targeted item selection across all types.
- Fetches up to 3 months of historical snapshot context via analysis_id FK chain.
- Items can appear at any dispute round; the LLM works with whatever context is available.
"""

import json
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional

from engine_api.models import CreditProfileSnapshot

from .utils import (
    ComplaintLetterAgents,
    ComplaintLetterTasks,
    GROQ_PRICING,
    get_current_us_date,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
#  Default model (not accepted from frontend)
# ---------------------------------------------------------------------------
DEFAULT_MODEL = "groq/openai/gpt-oss-120b"


# ---------------------------------------------------------------------------
#  Snapshot fetching — single + historical chain
# ---------------------------------------------------------------------------

def _fetch_analysis_snapshot(user_id: int) -> Optional[Dict[str, Any]]:
    """Fetch the latest CreditProfileSnapshot for a user (analysis_account_history, etc.)."""
    try:
        snapshot = CreditProfileSnapshot.objects.filter(
            user_id=user_id,
            deleted_at__isnull=True,
        ).order_by("-created_at").first()

        if not snapshot:
            logger.warning(f"No CreditProfileSnapshot found for user_id={user_id}")
            return None

        account_results = []
        if snapshot.analysis_account_history:
            try:
                account_results = json.loads(snapshot.analysis_account_history)
            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse analysis_account_history: {e}")
                return None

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


def _fetch_historical_snapshots(user_id: int, depth: int = 3) -> List[CreditProfileSnapshot]:
    """
    Fetch up to *depth* CreditProfileSnapshot records for a user by walking
    the analysis_id FK chain (newest → oldest).

    Returns a list ordered [current, previous, oldest] (newest first).
    """
    snapshots: List[CreditProfileSnapshot] = []
    try:
        current = CreditProfileSnapshot.objects.filter(
            user_id=user_id,
            deleted_at__isnull=True,
        ).order_by("-created_at").first()

        while current and len(snapshots) < depth:
            snapshots.append(current)
            current = current.analysis_id  # FK to previous snapshot
    except Exception as e:
        logger.error(f"Error fetching historical snapshots for user_id={user_id}: {e}", exc_info=True)

    logger.info(f"Fetched {len(snapshots)} historical snapshots for user_id={user_id}")
    return snapshots


# ---------------------------------------------------------------------------
#  Item matching — match frontend `items` against analysis results
# ---------------------------------------------------------------------------

def _normalize(val: Any) -> str:
    """Lowercase-strip a value for fuzzy matching."""
    if val is None or val == "" or val in ("-", "--", "N/A"):
        return ""
    return str(val).strip().lower()


def _get_all_analysis_items(snapshot: CreditProfileSnapshot) -> List[Dict[str, Any]]:
    """
    Extract all analysis items (accounts, inquiries, public records) from a snapshot.
    Each item already has item_type, item_id, furnisher_name, etc. from the violation scanner.
    """
    all_items: List[Dict[str, Any]] = []

    # Accounts (stored as JSON text)
    if snapshot.analysis_account_history:
        try:
            accounts = json.loads(snapshot.analysis_account_history)
            all_items.extend(accounts if isinstance(accounts, list) else [])
        except (json.JSONDecodeError, TypeError):
            pass

    # Inquiries (JSONField — already a list)
    if snapshot.analysis_inquiries:
        items = snapshot.analysis_inquiries if isinstance(snapshot.analysis_inquiries, list) else []
        all_items.extend(items)

    # Public records (JSONField — already a list)
    if snapshot.analysis_public_records:
        items = snapshot.analysis_public_records if isinstance(snapshot.analysis_public_records, list) else []
        all_items.extend(items)

    return all_items


def _match_requested_items(
    requested_items: List[Dict[str, Any]],
    analysis_items: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Match each item from the frontend `items` list to the corresponding
    analysis result from the snapshot.

    Matching strategy (in priority order):
    1. item_id exact match
    2. furnisher_name + item_type + bureau composite match

    Returns a list of matched analysis items (with their full violation data).
    """
    matched: List[Dict[str, Any]] = []
    used_indices: set = set()

    for req in requested_items:
        req_id = _normalize(req.get("item_id"))
        req_type = _normalize(req.get("item_type"))
        req_furnisher = _normalize(req.get("furnisher_name"))
        req_bureau = _normalize(req.get("bureau"))

        best_match = None
        best_idx = None

        for idx, analysis_item in enumerate(analysis_items):
            if idx in used_indices:
                continue

            a_id = _normalize(analysis_item.get("item_id"))
            a_type = _normalize(analysis_item.get("item_type"))
            a_furnisher = _normalize(analysis_item.get("furnisher_name") or analysis_item.get("furnisher"))
            a_bureau = _normalize(analysis_item.get("bureau"))

            # Priority 1: exact item_id match
            if req_id and a_id and req_id == a_id:
                best_match = analysis_item
                best_idx = idx
                break

            # Priority 2: composite match (type + furnisher + bureau)
            if req_type and a_type and req_type == a_type:
                if req_furnisher and a_furnisher and req_furnisher == a_furnisher:
                    if not req_bureau or req_bureau == a_bureau:
                        best_match = analysis_item
                        best_idx = idx
                        # Don't break — keep looking for a tighter match

        if best_match is not None and best_idx is not None:
            used_indices.add(best_idx)
            matched.append(best_match)
            logger.info(
                f"Matched requested item {req.get('item_id', '?')} "
                f"({req.get('item_type', '?')}) → analysis item_id={best_match.get('item_id')}"
            )
        else:
            logger.warning(
                f"No analysis match for requested item: "
                f"id={req.get('item_id')}, type={req.get('item_type')}, "
                f"furnisher={req.get('furnisher_name')}"
            )

    return matched


# ---------------------------------------------------------------------------
#  Chronological context builder — 3-month history
# ---------------------------------------------------------------------------

def _extract_ledger_lines_for_items(
    snapshot: CreditProfileSnapshot,
    target_item_ids: set,
) -> List[str]:
    """
    From a snapshot's analysis_summary ledger, extract ITEM lines whose
    item_id matches one of the target_item_ids.

    Also extracts structural lines (SUMMARY, BUREAU, PATTERN) for context.
    """
    lines: List[str] = []
    summary = snapshot.analysis_summary
    if not summary:
        return lines

    ledger_text = ""
    if isinstance(summary, dict):
        ledger_text = summary.get("ledger", "")
    elif isinstance(summary, str):
        ledger_text = summary

    if not ledger_text:
        return lines

    for line in ledger_text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        # Always include structural context lines
        if stripped.startswith(("SUMMARY ", "BUREAU ", "PATTERN ")):
            lines.append(stripped)
            continue
        # For ITEM lines, filter to matching item_ids
        if stripped.startswith("ITEM "):
            # ITEM format: ITEM <type>|<item_id>|<furnisher>|r=<N>|...
            parts = stripped.split("|")
            if len(parts) >= 2:
                item_id_part = parts[1].strip()
                if item_id_part in target_item_ids or not target_item_ids:
                    lines.append(stripped)

    return lines


def _build_chronological_context(
    snapshots: List[CreditProfileSnapshot],
    matched_items: List[Dict[str, Any]],
) -> str:
    """
    Build chronological evidence string from up to 3 months of snapshots.

    - Current month (snapshots[0]): uses full violation details from matched items
    - Older months (snapshots[1:]) : uses compact ledger lines filtered to the same item_ids
    """
    if not snapshots or not matched_items:
        return ""

    # Collect item_ids from the matched items for filtering historical ledgers
    target_ids = set()
    for item in matched_items:
        iid = item.get("item_id")
        if iid:
            target_ids.add(str(iid))

    parts: List[str] = []

    # ── Historical months (oldest first for chronological order) ──
    historical = list(reversed(snapshots[1:])) if len(snapshots) > 1 else []
    for snap in historical:
        month_label = snap.created_at.strftime("%B %Y") if snap.created_at else "Previous Month"
        ledger_lines = _extract_ledger_lines_for_items(snap, target_ids)
        if ledger_lines:
            parts.append(f"--- {month_label} Analysis ---")
            parts.extend(ledger_lines)
            parts.append("")

    if parts:
        return "\n".join(parts).strip()
    return ""


# ---------------------------------------------------------------------------
#  Context builder — current month violations (detailed)
# ---------------------------------------------------------------------------

def _build_complaint_context_from_analysis(analysis_data: Dict[str, Any]) -> str:
    """
    Build a single dispute context string from analysis_account_history (and inquiries/public records).
    Used as the 'context' passed to the complaint letter task (same role as previous_letter_summary in v1).
    """
    if not analysis_data:
        return "No credit profile analysis available."

    parts = [
        "The following dispute context is derived from the consumer's credit profile analysis (pre-flagged violations).",
        "Use ONLY this information when drafting the letter. Do not invent dates, amounts, or account details.",
        "",
    ]

    def add_violations(items: List[Dict], item_label: str, get_name: Any) -> None:
        for i, analysis_item in enumerate(items or []):
            result = analysis_item.get("result", {})
            violations = result.get("violations", [])
            if not violations:
                continue
            name = get_name(analysis_item, result)
            parts.append(f"{item_label}: {name}")
            for v in violations:
                law = v.get("law", "")
                section = v.get("section", "")
                desc = v.get("description", "")
                rec = v.get("recommended_action", "")
                line = f"  - {law} {section}".strip() if (law or section) else "  -"
                if desc:
                    line += f": {desc}"
                if rec:
                    line += f" Recommended action: {rec}"
                parts.append(line)
            parts.append("")

    def name_from_account(analysis_item: Dict, result: Dict) -> str:
        furnisher = analysis_item.get("furnisher_name") or analysis_item.get("furnisher") or result.get("furnisher") or "Unknown"
        acct = result.get("account_number") or result.get("account_name") or analysis_item.get("item_id") or ""
        return f"{furnisher} (Account: {acct})".strip(" ()") if acct else furnisher

    def name_from_inquiry(analysis_item: Dict, result: Dict) -> str:
        return analysis_item.get("furnisher_name") or analysis_item.get("furnisher") or result.get("furnisher") or "Inquiry"

    def name_from_public_record(analysis_item: Dict, result: Dict) -> str:
        return result.get("record_type") or analysis_item.get("item_id") or "Public record"

    add_violations(
        analysis_data.get("account_results", []),
        "Account/Tradeline",
        name_from_account,
    )
    add_violations(
        analysis_data.get("inquiry_results", []),
        "Inquiry",
        name_from_inquiry,
    )
    add_violations(
        analysis_data.get("public_record_results", []),
        "Public record",
        name_from_public_record,
    )

    if len(parts) <= 4 and not any("violations" in str(p).lower() for p in parts):
        return "No violations found in credit profile analysis."

    return "\n".join(parts).strip()


def _build_complaint_context_from_matched_items(matched_items: List[Dict[str, Any]]) -> str:
    """
    Build a dispute context string from specifically matched/selected items
    (when frontend passes an `items` list).
    """
    if not matched_items:
        return "No matching items found in credit profile analysis."

    parts = [
        "The following dispute context is derived from the consumer's credit profile analysis (pre-flagged violations).",
        "Use ONLY this information when drafting the letter. Do not invent dates, amounts, or account details.",
        "",
    ]

    for item in matched_items:
        item_type = item.get("item_type", "unknown")
        furnisher = item.get("furnisher_name") or item.get("furnisher") or "Unknown"
        item_id = item.get("item_id", "")
        bureau = item.get("bureau", "")
        result = item.get("result", {})
        violations = result.get("violations", [])
        dispute_round = item.get("round", 1)

        # Build item header
        if item_type == "account":
            acct_num = result.get("account_number") or result.get("account_name") or item_id
            label = f"Account/Tradeline: {furnisher} (Account: {acct_num})"
            if bureau:
                label += f" [{bureau}]"
        elif item_type == "inquiry":
            label = f"Inquiry: {furnisher}"
            if bureau:
                label += f" [{bureau}]"
        elif item_type == "public_record":
            record_type = result.get("record_type") or item_id
            label = f"Public Record: {record_type}"
            if bureau:
                label += f" [{bureau}]"
        else:
            label = f"Item: {furnisher} ({item_id})"

        if dispute_round and dispute_round > 1:
            label += f" [Round {dispute_round}]"

        parts.append(label)

        if not violations:
            parts.append("  - No violations flagged for this item.")
        else:
            for v in violations:
                law = v.get("law", "")
                section = v.get("section", "")
                desc = v.get("description", "")
                rec = v.get("recommended_action", "")
                severity = v.get("severity", "")
                line = f"  - {law} {section}".strip() if (law or section) else "  -"
                if severity:
                    line += f" [{severity.upper()}]"
                if desc:
                    line += f": {desc}"
                if rec:
                    line += f" Recommended action: {rec}"
                parts.append(line)
        parts.append("")

    return "\n".join(parts).strip()


# Same prompt mapping and authority mapping as in utils.py (keep in sync for "same prompts and everything")
CUSTOM_PROMPT_MAPPING = {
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
""",
}

AUTHORITY_MAPPING = {
    "Attorney General Complaint": "the State Attorney General",
    "CFPB Complaint": "the CFPB",
    "OCC Complaint": "the OCC",
    "NCUA Complaint": "the NCUA",
    "BBB Complaint": "the BBB",
}


# ---------------------------------------------------------------------------
#  Main entry point
# ---------------------------------------------------------------------------

def process_special_letter_request_v2(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    V2 complaint letter generation.

    Two modes:
    1. **Items mode** (new): payload contains `items` list → match specific items,
       fetch 3-month history, build targeted context with chronological evidence.
    2. **Legacy mode**: no `items` → fetch all violations from latest snapshot
       (backward compatible with original v2 behavior).

    Payload must include user_id, user_info, complaint_type.
    Optional: items, previous_letter_summary, language.
    """
    try:
        # Unwrap payload if sent in item/raw or raw_report shape (same as letters_v2)
        initial_payload = payload
        if "item" in payload and isinstance(payload.get("item"), list) and payload["item"]:
            req = payload["item"][0].get("request", {})
            raw = req.get("body", {}).get("raw")
            if raw:
                try:
                    initial_payload = json.loads(raw) if isinstance(raw, str) else raw
                except (json.JSONDecodeError, TypeError):
                    pass
        elif "raw_report" in payload:
            initial_payload = payload.get("raw_report", payload)

        user_id = initial_payload.get("user_id") or payload.get("user_id")
        if not user_id:
            return {"status": "error", "message": "Payload must include user_id for v2 complaint letter."}

        user_info = initial_payload.get("user_info") or payload.get("user_info")
        if not user_info:
            return {"status": "error", "message": "Payload must include user_info."}

        complaint_type = initial_payload.get("complaint_type") or payload.get("complaint_type")
        if not complaint_type:
            return {"status": "error", "message": "Payload must include complaint_type."}

        if complaint_type not in AUTHORITY_MAPPING:
            return {"status": "error", "message": f"Invalid complaint type: {complaint_type}"}

        # Check for items-based payload (enhanced flow)
        requested_items = initial_payload.get("items") or payload.get("items")
        language = initial_payload.get("language") or payload.get("language") or "English"
        model_name = DEFAULT_MODEL

        if requested_items and isinstance(requested_items, list) and len(requested_items) > 0:
            # ── Enhanced items-based flow ──
            logger.info(f"Items-based complaint letter: {len(requested_items)} items requested")
            violations_context, historical_months = _build_items_based_context(
                int(user_id), requested_items
            )
        else:
            # ── Legacy flow: all violations from latest snapshot ──
            logger.info("Legacy complaint letter flow (no items filter)")
            analysis_data = _fetch_analysis_snapshot(int(user_id))
            violations_context = _build_complaint_context_from_analysis(analysis_data)
            historical_months = 1

        # Assemble final dispute context
        dispute_context = (
            "Recipient: This complaint is to be sent to the authority indicated by the complaint type. "
            "Use the standard mailing address for that authority or 'To Whom It May Concern' if not specified.\n\n"
            + violations_context
        )

        authority_name = AUTHORITY_MAPPING[complaint_type]
        custom_instructions = CUSTOM_PROMPT_MAPPING.get(complaint_type, CUSTOM_PROMPT_MAPPING["default"])

        # Inject language instruction into custom_instructions
        if language and language.lower() != "english":
            custom_instructions += f"\n\nIMPORTANT: Write the entire letter in {language}."

        agents_manager = ComplaintLetterAgents(model_name=model_name)
        tasks = ComplaintLetterTasks()
        selected_agent = agents_manager.letter_drafting_agent(authority_name=authority_name)
        task = tasks.generate_complaint_letter_task(
            agent=selected_agent,
            user_info=user_info,
            context=dispute_context,
            authority_name=authority_name,
            custom_instructions=custom_instructions,
        )
        from crewai import Crew
        crew = Crew(agents=[selected_agent], tasks=[task], verbose=True)
        crew_output = crew.kickoff()

        # ── Token usage extraction (4-step fallback, same as v1) ──
        input_tokens = 0
        output_tokens = 0
        total_tokens = 0

        # 1. Try crew_output.token_usage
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

        # Strip markdown code fences if the LLM wrapped the output in ```markdown ... ```
        if letter_markdown:
            stripped = letter_markdown.strip()
            if stripped.startswith("```"):
                # Remove opening fence (```markdown, ```html, ```, etc.)
                first_newline = stripped.find("\n")
                if first_newline != -1:
                    stripped = stripped[first_newline + 1:]
                # Remove closing fence
                if stripped.rstrip().endswith("```"):
                    stripped = stripped.rstrip()[:-3].rstrip()
                letter_markdown = stripped

        # 4. Fallback estimation if all else fails
        if total_tokens == 0 and letter_markdown:
            logger.warning("Token usage not found in CrewAI metadata - using fallback estimation")
            input_tokens = int(len(task.description.split()) * 1.3)
            output_tokens = int(len(letter_markdown.split()) * 1.1)
            total_tokens = input_tokens + output_tokens

        pricer = GROQ_PRICING.get(model_name, {"input": 0.15/1e6, "output": 0.75/1e6})
        total_cost = (input_tokens * pricer["input"]) + (output_tokens * pricer["output"])

        return {
            "status": "success",
            "complaint_type": complaint_type,
            "complaint_letter": letter_markdown,
            "language": language,
            "timestamp": datetime.now().isoformat(),
            "historical_months_used": historical_months,
            "items_count": len(requested_items) if requested_items else 0,
            "token_usage": {
                "model": model_name,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": total_tokens,
                "total_cost_usd": f"${total_cost:.6f}",
            },
        }
    except Exception as e:
        logger.error(f"V2 complaint letter workflow error: {e}", exc_info=True)
        return {"status": "error", "message": str(e)}


def _build_items_based_context(
    user_id: int,
    requested_items: List[Dict[str, Any]],
) -> tuple:
    """
    Enhanced context builder for the items-based flow.

    1. Fetches up to 3 months of historical snapshots.
    2. Matches requested items against the latest snapshot's analysis.
    3. Builds current-month violation context from matched items.
    4. Appends chronological evidence from historical snapshots.

    Returns: (context_string, historical_months_count)
    """
    snapshots = _fetch_historical_snapshots(user_id, depth=3)
    if not snapshots:
        return "No credit profile analysis available for this user.", 0

    # Match items against LATEST snapshot
    latest_snapshot = snapshots[0]
    all_analysis_items = _get_all_analysis_items(latest_snapshot)
    matched_items = _match_requested_items(requested_items, all_analysis_items)

    if not matched_items:
        return "No matching items found in the latest credit profile analysis.", 1

    # Build current-month context from matched items (detailed violations)
    current_context = _build_complaint_context_from_matched_items(matched_items)

    # Build historical context from older snapshots (compact ledger lines)
    historical_context = _build_chronological_context(snapshots, matched_items)

    # Assemble final context
    parts = []
    if historical_context:
        parts.append("=== CHRONOLOGICAL DISPUTE HISTORY ===")
        parts.append("The following shows how these items have been tracked across previous analysis periods:")
        parts.append("")
        parts.append(historical_context)
        parts.append("")
        parts.append("=== CURRENT MONTH VIOLATIONS ===")
        parts.append("")

    parts.append(current_context)

    return "\n".join(parts), len(snapshots)
