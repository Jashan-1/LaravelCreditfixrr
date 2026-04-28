import re
from typing import Any, Dict, List, Optional

# Fixed strategy sets (use exact UI labels as keys)
STRATEGY_SETS = {
    "public_records": [
        "BUREAU_DISPUTE",
        "MOV_REQUEST",
        "INTENT_TO_LITIGATE",
        "BROKER_DISPUTE",
        "DIRECT_DISPUTE",
        "COURT_RECORDS_REQUEST",
        "CFPB_COMPLAINT",
        "BBB_COMPLAINT",
        "ATTORNEY_GENERAL_COMPLAINT",
    ],
    "negative_accounts": [
        "DEBT_VALIDATION",
        "CEASE_AND_DESIST",
        "PAY_FOR_DELETE",
        "BUREAU_DISPUTE",
        "DIRECT_DISPUTE",
        "BBB_COMPLAINT",
        "ATTORNEY_GENERAL_COMPLAINT",
    ],
    "hard_inquiries": [
        "INQUIRY_REMOVAL",
        "AUTHORIZATION_CHALLENGE",
        "BBB_COMPLAINT",
        "ATTORNEY_GENERAL_COMPLAINT",
    ],
    "late_payments": [
        "BUREAU_DISPUTE",
        "DIRECT_DISPUTE",
        "GOODWILL_LETTER",
        "BBB_COMPLAINT",
        "ATTORNEY_GENERAL_COMPLAINT",
    ],
}

# Core action metadata for UI-friendly strategies
ALLOWED_ACTIONS = {
    "BUREAU_DISPUTE": {"title": "Bureau Dispute", "target": "Credit Bureaus", "default_timeline_days": 35},
    "DIRECT_DISPUTE": {"title": "Direct Dispute", "target": "Furnisher", "default_timeline_days": 30},
    "DEBT_VALIDATION": {"title": "Debt Validation", "target": "Collector", "default_timeline_days": 35},
    "INQUIRY_REMOVAL": {"title": "Inquiry Removal", "target": "Credit Bureaus", "default_timeline_days": 30},
    "GOODWILL_LETTER": {"title": "Goodwill Letter", "target": "Furnisher", "default_timeline_days": 45},
    "PAY_FOR_DELETE": {"title": "Pay for Delete", "target": "Collector", "default_timeline_days": 30},
    "CEASE_AND_DESIST": {"title": "Cease & Desist", "target": "Collector", "default_timeline_days": 20},
    "MOV_REQUEST": {"title": "MOV Request", "target": "Credit Bureaus", "default_timeline_days": 30},
    "INTENT_TO_LITIGATE": {"title": "Intent to Litigate", "target": "Credit Bureaus", "default_timeline_days": 30},
    "BROKER_DISPUTE": {"title": "Broker Dispute", "target": "Data Broker", "default_timeline_days": 30},
    "COURT_RECORDS_REQUEST": {"title": "Court Records Request", "target": "Court", "default_timeline_days": 30},
    "CFPB_COMPLAINT": {"title": "CFPB Complaint", "target": "CFPB", "default_timeline_days": 30},
    "BBB_COMPLAINT": {"title": "BBB Complaint", "target": "Better Business Bureau", "default_timeline_days": 30},
    "ATTORNEY_GENERAL_COMPLAINT": {"title": "Attorney General Complaint", "target": "Attorney General", "default_timeline_days": 45},
    "AUTHORIZATION_CHALLENGE": {"title": "Authorization Challenge", "target": "Furnisher", "default_timeline_days": 30},
}

ACTION_SYNONYMS = {
    "BUREAU": "BUREAU_DISPUTE",
    "BUREAU_DISPUTE": "BUREAU_DISPUTE",
    "DISPUTE_BUREAU": "BUREAU_DISPUTE",
    "DIRECT": "DIRECT_DISPUTE",
    "DIRECT_DISPUTE": "DIRECT_DISPUTE",
    "FURNISHER_DISPUTE": "DIRECT_DISPUTE",
    "DEBT_VALIDATION": "DEBT_VALIDATION",
    "VALIDATION": "DEBT_VALIDATION",
    "INQUIRY_REMOVAL": "INQUIRY_REMOVAL",
    "REMOVE_INQUIRY": "INQUIRY_REMOVAL",
    "GOODWILL": "GOODWILL_LETTER",
    "GOODWILL_LETTER": "GOODWILL_LETTER",
    "PAY_FOR_DELETE": "PAY_FOR_DELETE",
    "PFD": "PAY_FOR_DELETE",
    "CEASE_AND_DESIST": "CEASE_AND_DESIST",
    "MOV": "MOV_REQUEST",
    "MOV_REQUEST": "MOV_REQUEST",
    "INTENT_TO_LITIGATE": "INTENT_TO_LITIGATE",
    "BROKER_DISPUTE": "BROKER_DISPUTE",
    "COURT_RECORDS_REQUEST": "COURT_RECORDS_REQUEST",
    "CFPB_COMPLAINT": "CFPB_COMPLAINT",
    "BBB_COMPLAINT": "BBB_COMPLAINT",
    "BBB": "BBB_COMPLAINT",
    "ATTORNEY_GENERAL": "ATTORNEY_GENERAL_COMPLAINT",
    "AG_COMPLAINT": "ATTORNEY_GENERAL_COMPLAINT",
    "ATTORNEY_GENERAL_COMPLAINT": "ATTORNEY_GENERAL_COMPLAINT",
    "AUTHORIZATION_CHALLENGE": "AUTHORIZATION_CHALLENGE",
}


def _normalize_action_type(raw: Any) -> Optional[str]:
    if not raw:
        return None
    s = str(raw).strip().upper()
    s = re.sub(r"[^A-Z_ ]", "", s).replace(" ", "_")
    return ACTION_SYNONYMS.get(s) or (s if s in ALLOWED_ACTIONS else None)


def _compute_disputability(violations: List[Dict]) -> str:
    if not violations:
        return "low"
    high = 0
    for v in violations:
        if v.get("disputability_strength") == "high":
            high += 1
    if high >= 2:
        return "high"
    if high >= 1 or len(violations) >= 3:
        return "medium"
    return "low"


def _estimate_impact_range(
    item_type: str,
    violations: List[Dict],
    item_context: Optional[Dict] = None,
) -> Dict[str, int]:
    item_type = (item_type or "").lower()
    sev = "low"
    for v in violations:
        s = (v.get("severity") or "").lower()
        if s in ("critical", "high"):
            sev = "high"
            break
        if s == "medium":
            sev = "medium"
    if item_type == "public_record":
        return {"min": 40, "max": 100} if sev == "high" else {"min": 20, "max": 60}
    if item_type == "inquiry":
        return {"min": 5, "max": 20} if sev == "high" else {"min": 2, "max": 10}
    # accounts
    status = str(
        (item_context or {}).get("status")
        or (item_context or {}).get("account_status")
        or ""
    ).lower()
    if "late" in status or "past due" in status:
        return {"min": 10, "max": 40}
    return {"min": 10, "max": 60} if sev == "high" else {"min": 5, "max": 25}


def _derive_default_actions(review_type: str) -> List[str]:
    return list(STRATEGY_SETS.get(review_type, []))


def _normalize_strategy(
    raw: Dict[str, Any],
    is_primary: bool,
    fallback_action: str,
    impact_range: Dict[str, int],
) -> Dict[str, Any]:
    action_type = _normalize_action_type(raw.get("action_type")) or fallback_action
    defaults = ALLOWED_ACTIONS.get(action_type, ALLOWED_ACTIONS["BUREAU_DISPUTE"])
    timeline = raw.get("estimated_timeline_days")
    if not isinstance(timeline, int):
        timeline = defaults["default_timeline_days"]
    legal_basis = raw.get("legal_basis") or []
    if isinstance(legal_basis, str):
        legal_basis = [legal_basis]
    evidence = raw.get("evidence") or []
    if isinstance(evidence, str):
        evidence = [evidence]
    return {
        "action_type": action_type,
        "title": raw.get("title") or defaults["title"],
        "target": raw.get("target") or defaults["target"],
        "rationale": raw.get("rationale") or "Based on the identified inaccuracies.",
        "legal_basis": legal_basis[:4],
        "evidence": evidence[:4],
        "estimated_timeline_days": timeline,
        "impact_range_points": raw.get("impact_range_points") or impact_range,
        "is_primary": bool(raw.get("is_primary", is_primary)),
    }


def normalize_recommendations(
    result: Dict[str, Any],
    item_type: str,
    item_context: Optional[Dict] = None,
    review_type: Optional[str] = None,
) -> Dict[str, Any]:
    if not isinstance(result, dict):
        return result

    violations = result.get("violations", []) or []
    impact_range = _estimate_impact_range(item_type, violations, item_context)
    default_actions = _derive_default_actions(review_type or "")
    if not default_actions:
        default_actions = ["BUREAU_DISPUTE"]

    raw_list = result.get("recommended_strategies")
    strategies: List[Dict[str, Any]] = []

    if isinstance(raw_list, list) and raw_list:
        for idx, raw in enumerate(raw_list):
            if not isinstance(raw, dict):
                continue
            fallback_action = default_actions[min(idx, len(default_actions) - 1)]
            strategies.append(
                _normalize_strategy(raw, idx == 0, fallback_action, impact_range)
            )
    else:
        for idx, action in enumerate(default_actions):
            strategies.append(
                _normalize_strategy(
                    {"action_type": action},
                    idx == 0,
                    action,
                    impact_range,
                )
            )

    if review_type:
        allowed = set(STRATEGY_SETS.get(review_type, []))
        if allowed:
            strategies = [s for s in strategies if s.get("action_type") in allowed]
            if not strategies:
                for idx, action in enumerate(default_actions):
                    strategies.append(
                        _normalize_strategy(
                            {"action_type": action},
                            idx == 0,
                            action,
                            impact_range,
                        )
                    )

    # Ensure one primary
    if strategies and not any(s.get("is_primary") for s in strategies):
        strategies[0]["is_primary"] = True
    elif strategies:
        first_primary = next((i for i, s in enumerate(strategies) if s.get("is_primary")), 0)
        for i, s in enumerate(strategies):
            s["is_primary"] = i == first_primary

    # Hold normalized strategy metadata for bucket merger; don't keep a top-level field.
    result["_normalized_strategies"] = strategies

    if strategies and not isinstance(result.get("typical_timeframe_days"), int):
        result["typical_timeframe_days"] = strategies[0]["estimated_timeline_days"]
    if not isinstance(result.get("impact_range_points"), dict):
        result["impact_range_points"] = impact_range

    if not result.get("disputability_strength"):
        result["disputability_strength"] = _compute_disputability(violations)

    return result


def normalize_strategy_buckets(
    result: Dict[str, Any],
    review_type: str,
    violations: List[Dict],
) -> Dict[str, Any]:
    if not isinstance(result, dict):
        return result
    strategy_keys = STRATEGY_SETS.get(review_type, [])
    if not strategy_keys:
        return result

    buckets_raw = result.get("violations_by_strategy")
    if not isinstance(buckets_raw, dict):
        buckets_raw = {}

    normalized_strategies = result.pop("_normalized_strategies", [])
    strategy_meta_map: Dict[str, Dict[str, Any]] = {}
    for rec in normalized_strategies:
        if isinstance(rec, dict) and rec.get("action_type"):
            strategy_meta_map[rec["action_type"]] = rec

    # Keep original shape: violations[] + extra metadata per violation.
    safe_violations: List[Dict[str, Any]] = []
    for v in (result.get("violations") or []):
        if isinstance(v, dict):
            safe_violations.append(v)
    result["violations"] = safe_violations

    def infer_from_text(v: Dict[str, Any]) -> List[str]:
        text = " ".join([
            str(v.get("recommended_action") or ""),
            str(v.get("description") or ""),
            str(v.get("law") or ""),
            str(v.get("section") or ""),
        ]).upper()
        hits = []
        if "BUREAU" in text or "CRA" in text:
            hits.append("BUREAU_DISPUTE")
        if "DIRECT" in text or "FURNISHER" in text or "CREDITOR" in text:
            hits.append("DIRECT_DISPUTE")
        if "GOODWILL" in text:
            hits.append("GOODWILL_LETTER")
        if "INQUIRY" in text and "REMOVE" in text:
            hits.append("INQUIRY_REMOVAL")
        if "AUTHORIZATION" in text or "PERMISSIBLE PURPOSE" in text:
            hits.append("AUTHORIZATION_CHALLENGE")
        if "VALIDATION" in text:
            hits.append("DEBT_VALIDATION")
        if "CEASE" in text:
            hits.append("CEASE_AND_DESIST")
        if "PAY FOR DELETE" in text or "PFD" in text:
            hits.append("PAY_FOR_DELETE")
        if "MOV" in text or "METHOD OF VERIFICATION" in text:
            hits.append("MOV_REQUEST")
        if "LITIGATE" in text:
            hits.append("INTENT_TO_LITIGATE")
        if "BROKER" in text:
            hits.append("BROKER_DISPUTE")
        if "COURT RECORD" in text:
            hits.append("COURT_RECORDS_REQUEST")
        if "CFPB" in text:
            hits.append("CFPB_COMPLAINT")
        if "BBB" in text or "BETTER BUSINESS BUREAU" in text:
            hits.append("BBB_COMPLAINT")
        if "ATTORNEY GENERAL" in text or "AG COMPLAINT" in text:
            hits.append("ATTORNEY_GENERAL_COMPLAINT")
        return [h for h in hits if h in strategy_keys]

    # Add applicable_strategies into each violation (user-requested shape)
    for v in result["violations"]:
        raw = v.get("applicable_strategies")
        normalized = []
        if isinstance(raw, list):
            for s in raw:
                key = _normalize_action_type(s)
                if key in strategy_keys and key not in normalized:
                    normalized.append(key)
        elif isinstance(raw, str):
            key = _normalize_action_type(raw)
            if key in strategy_keys:
                normalized.append(key)

        if not normalized:
            normalized = infer_from_text(v)
        if not normalized:
            # default: actionable in all available strategies for the item type
            normalized = list(strategy_keys)

        v["applicable_strategies"] = normalized

    # Build simple buckets: {STRATEGY_KEY: [violations...]}
    normalized_buckets: Dict[str, List[Dict[str, Any]]] = {k: [] for k in strategy_keys}
    for v in result["violations"]:
        for key in v.get("applicable_strategies", []):
            if key in normalized_buckets:
                normalized_buckets[key].append(v)

    # Determine primary recommendation
    primary = result.get("primary_recommendation")
    if primary not in strategy_keys:
        primary = None
        for key in strategy_keys:
            meta = strategy_meta_map.get(key, {})
            if meta.get("is_primary"):
                primary = key
                break
    if primary not in strategy_keys:
        best_key = None
        best_count = -1
        for key in strategy_keys:
            count = len(normalized_buckets.get(key, []))
            if count > best_count:
                best_key = key
                best_count = count
        primary = best_key or strategy_keys[0]

    result["primary_recommendation"] = primary
    result["violations_by_strategy"] = normalized_buckets
    # keep the result compact and backward-friendly
    result.pop("recommended_strategies", None)

    return result


def classify_item_group(item_type: str, item_context: Optional[Dict]) -> str:
    t = (item_type or "").lower()
    if t == "inquiry":
        return "hard_inquiry"
    if t == "public_record":
        return "public_record"
    status = str(
        (item_context or {}).get("status")
        or (item_context or {}).get("account_status")
        or (item_context or {}).get("payment_status")
        or ""
    ).lower()
    if "late" in status or "past due" in status or "delinquent" in status:
        return "late_payment"
    return "negative_account"
