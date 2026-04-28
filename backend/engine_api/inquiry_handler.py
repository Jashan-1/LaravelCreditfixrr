"""
Enhanced Inquiry Analysis with Nested Account Context

This module handles the new inquiry structure where account_histories 
are nested under inquiries, providing better context for violation detection.
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Tuple, Optional
from engine_api.utils import normalize_bureau

logger = logging.getLogger(__name__)


def parse_inquiries_from_report(report: Dict) -> List[Dict]:
    """
    Parse inquiries from identity_i_q_s.inquiry column
    
    New structure: Inquiries with nested account_histories
    
    Args:
        report: Raw report dict from identity_i_q_s table
    
    Returns:
        List of enriched inquiry dicts with account context
    """
    inquiries = []
    inquiry_blob = report.get("inquiry") or report.get("inquiries")

    # Fallback: inquiries may live inside creditreport (e.g. creditreport.inquiries or per-bureau)
    if not inquiry_blob:
        cr = report.get("creditreport")
        if isinstance(cr, str):
            try:
                cr = json.loads(cr)
            except json.JSONDecodeError:
                cr = None
        if isinstance(cr, dict):
            inquiry_blob = cr.get("inquiries") or cr.get("inquiry") or cr.get("inquiryAccounts")
            if inquiry_blob is not None and not isinstance(inquiry_blob, list):
                inquiry_blob = None
            if not inquiry_blob:
                collected = []
                for bureau_key in ["TransUnion", "Experian", "Equifax", "transunion", "experian", "equifax"]:
                    if bureau_key in cr:
                        b = cr[bureau_key]
                        if isinstance(b, dict):
                            b = b.get("inquiries") or b.get("inquiry") or b.get("inquiryAccounts")
                        if isinstance(b, list):
                            for i in b:
                                if isinstance(i, dict):
                                    i = dict(i)
                                    i.setdefault("credit_bureau", bureau_key)
                                    collected.append(i)
                if collected:
                    inquiry_blob = collected

    if not inquiry_blob:
        return inquiries

    # Handle string JSON
    if isinstance(inquiry_blob, str):
        try:
            inquiry_blob = json.loads(inquiry_blob)
        except json.JSONDecodeError:
            logger.error("Failed to parse inquiry JSON")
            return inquiries

    # inquiry_blob should be a list of inquiries (flatten if nested list)
    if isinstance(inquiry_blob, list):
        flat = []
        for x in inquiry_blob:
            if isinstance(x, dict):
                flat.append(x)
            elif isinstance(x, list):
                flat.extend(i for i in x if isinstance(i, dict))
        inquiry_blob = flat
    else:
        logger.warning(f"Unexpected inquiry structure: {type(inquiry_blob)}")
        return inquiries
    
    current_date = datetime.now()
    
    for inq in inquiry_blob:
        if not isinstance(inq, dict):
            continue
        
        # Parse inquiry date
        date_of_inquiry = inq.get("date_of_inquiry")
        inquiry_date = None
        inquiry_age_days = None
        inquiry_age_months = None
        
        if date_of_inquiry:
            try:
                inquiry_date = datetime.strptime(date_of_inquiry, "%Y-%m-%d")
                inquiry_age_days = (current_date - inquiry_date).days
                inquiry_age_months = inquiry_age_days // 30
            except:
                pass
        
        # Check if inquiry has associated accounts
        account_histories = inq.get("account_histories", [])
        has_associated_account = len(account_histories) > 0
        
        # Extract account details if present
        associated_accounts = []
        account_opened_same_period = False
        
        for acc in account_histories:
            if not isinstance(acc, dict):
                continue
            
            account_info = {
                "account_id": acc.get("id"),
                "furnisher_name": acc.get("furnisher_name"),
                "account_number": acc.get("account_number"),
                "account_type": acc.get("account_type"),
                "account_status": acc.get("account_status"),
                "date_opened": acc.get("date_opened"),
                "credit_limit": acc.get("credit_limit"),
                "current_balance": acc.get("current_balance"),
                "payment_status": acc.get("payment_status"),
                "credit_bureau": acc.get("credit_bureau")
            }
            
            associated_accounts.append(account_info)
            
            # Check if account was opened around the same time as inquiry
            if acc.get("date_opened") and date_of_inquiry:
                try:
                    account_date = datetime.strptime(acc.get("date_opened"), "%Y-%m-%d")
                    # If account opened within 30 days of inquiry, it's likely authorized
                    days_diff = abs((account_date - inquiry_date).days)
                    if days_diff <= 30:
                        account_opened_same_period = True
                except:
                    pass
        
        # Determine inquiry type and authorization status
        creditor = inq.get("creditor", "Unknown")
        type_of_business = inq.get("type_of_business", "-")
        
        # Classify inquiry type
        inquiry_type = classify_inquiry_type(creditor, type_of_business, has_associated_account)
        
        # Determine if likely authorized
        likely_authorized = determine_authorization_status(
            creditor=creditor,
            has_associated_account=has_associated_account,
            account_opened_same_period=account_opened_same_period,
            inquiry_type=inquiry_type
        )
        
        # Build enriched inquiry object
        enriched_inquiry = {
            "inquiry_id": inq.get("id"),
            "creditor": creditor,
            "type_of_business": type_of_business,
            "date_of_inquiry": date_of_inquiry,
            "inquiry_date_parsed": inquiry_date.isoformat() if inquiry_date else None,
            "inquiry_age_days": inquiry_age_days,
            "inquiry_age_months": inquiry_age_months,
            "credit_bureau": inq.get("credit_bureau"),
            "date": date_of_inquiry, # For compatibility
            "bureau": normalize_bureau(inq.get("credit_bureau")), # Standard standardized name
            "identification_number": inq.get("identification_number"),
            
            # Account context (NEW)
            "has_associated_account": has_associated_account,
            "associated_accounts": associated_accounts,
            "account_opened_same_period": account_opened_same_period,
            
            # Classification
            "inquiry_type": inquiry_type,
            "likely_authorized": likely_authorized,
            
            # For agent context
            "is_inquiry": True,
            "furnisher_name": creditor,  # Standardize for consistency
        }
        
        inquiries.append(enriched_inquiry)
    
    return inquiries


def classify_inquiry_type(
    creditor: str,
    type_of_business: str,
    has_associated_account: bool
) -> str:
    """
    Classify inquiry type based on creditor name and context
    
    Types:
    - credit_application: Direct credit application (likely authorized if account opened)
    - monitoring: Credit monitoring service (CREDCO, XACTUS)
    - promotional: Promotional/soft pull
    - collection: Collection agency inquiry
    - employment: Employment verification
    - unknown: Cannot determine
    """
    creditor_upper = creditor.upper()
    
    # Monitoring services
    monitoring_keywords = ["CREDCO", "XACTUS", "FACTUAL", "CREDIT PLUS"]
    if any(keyword in creditor_upper for keyword in monitoring_keywords):
        return "monitoring"
    
    # Banks/Credit Unions - likely credit applications
    bank_keywords = ["BANK", "CREDIT UNION", "FCU", "FEDERAL CR", "NAVY FEDERAL"]
    if any(keyword in creditor_upper for keyword in bank_keywords):
        if has_associated_account:
            return "credit_application"
        else:
            return "credit_application_denied"  # Applied but no account opened
    
    # Credit card companies
    cc_keywords = ["FRC/TBOM", "CAPITAL ONE", "CHASE", "CITI", "AMEX", "DISCOVER"]
    if any(keyword in creditor_upper for keyword in cc_keywords):
        return "credit_application"
    
    # Collection agencies
    collection_keywords = ["COLLECT", "RECOVERY", "CREDIT MANAGEMENT"]
    if any(keyword in creditor_upper for keyword in collection_keywords):
        return "collection"
    
    return "unknown"


def determine_authorization_status(
    creditor: str,
    has_associated_account: bool,
    account_opened_same_period: bool,
    inquiry_type: str
) -> bool:
    """
    Determine if an inquiry is likely authorized
    
    Authorization indicators:
    1. Associated account opened around same time → AUTHORIZED
    2. Known monitoring service → AUTHORIZED (if user consented)
    3. Bank/CU with no account → POTENTIALLY UNAUTHORIZED
    4. Unknown creditor with no account → LIKELY UNAUTHORIZED
    
    Args:
        creditor: Creditor name
        has_associated_account: Whether inquiry has nested account
        account_opened_same_period: Whether account opened near inquiry date
        inquiry_type: Classified inquiry type
    
    Returns:
        True if likely authorized, False if potentially unauthorized
    """
    # Strong authorization indicator: Account opened around same time
    if has_associated_account and account_opened_same_period:
        return True
    
    # Account exists but opened much later/earlier - still likely authorized
    if has_associated_account:
        return True
    
    # Monitoring services - generally authorized if user uses credit monitoring
    if inquiry_type == "monitoring":
        # These are often authorized, but should still be reviewed
        # Return False to flag for review (user can confirm)
        return False
    
    # Credit application with no account - could be:
    # 1. Denied application (authorized but denied)
    # 2. Unauthorized inquiry
    # Flag for review
    if inquiry_type in ["credit_application", "credit_application_denied"]:
        return False
    
    # Collections - often unauthorized
    if inquiry_type == "collection":
        return False
    
    # Unknown - flag for review
    return False


def calculate_inquiry_impact(inquiries: List[Dict], credit_scores: Dict) -> Dict:
    """
    Calculate the credit score impact of inquiries
    
    Args:
        inquiries: List of enriched inquiry dicts
        credit_scores: Current credit scores
    
    Returns:
        Impact analysis dict
    """
    current_date = datetime.now()
    six_months_ago = current_date - timedelta(days=180)
    twelve_months_ago = current_date - timedelta(days=365)
    twenty_four_months_ago = current_date - timedelta(days=730)
    
    recent_inquiries = []
    older_inquiries = []
    obsolete_inquiries = []
    unauthorized_inquiries = []
    monitoring_inquiries = []
    
    for inq in inquiries:
        inquiry_date_str = inq.get("date_of_inquiry")
        if not inquiry_date_str:
            continue
        
        try:
            inquiry_date = datetime.strptime(inquiry_date_str, "%Y-%m-%d")
        except:
            continue
        
        # Categorize by age
        if inquiry_date >= six_months_ago:
            recent_inquiries.append(inq)
        elif inquiry_date >= twelve_months_ago:
            older_inquiries.append(inq)
        elif inquiry_date < twenty_four_months_ago:
            obsolete_inquiries.append(inq)
        
        # Categorize by authorization
        if not inq.get("likely_authorized", True):
            unauthorized_inquiries.append(inq)
        
        if inq.get("inquiry_type") == "monitoring":
            monitoring_inquiries.append(inq)
    
    # Calculate impact
    # Each hard inquiry in last 12 months: ~5 points
    # Recent inquiries (last 6 months) have higher impact
    estimated_points_lost = (
        len(recent_inquiries) * 6 +  # Recent: 6 points each
        len(older_inquiries) * 3      # 6-12 months: 3 points each
    )
    
    # Cap at reasonable maximum
    estimated_points_lost = min(estimated_points_lost, 50)
    
    # Potential recovery if unauthorized inquiries removed
    potential_recovery = sum(
        6 if inq in recent_inquiries else 3 if inq in older_inquiries else 0
        for inq in unauthorized_inquiries
    )
    
    return {
        "total_inquiries": len(inquiries),
        "recent_6_months": len(recent_inquiries),
        "recent_12_months": len(recent_inquiries) + len(older_inquiries),
        "obsolete_24_months": len(obsolete_inquiries),
        "unauthorized_count": len(unauthorized_inquiries),
        "monitoring_service_count": len(monitoring_inquiries),
        "estimated_points_lost": estimated_points_lost,
        "potential_recovery_points": potential_recovery,
        "impact_level": (
            "high" if len(recent_inquiries) >= 6 else
            "medium" if len(recent_inquiries) >= 3 else
            "low"
        )
    }


# ===========================================
# ENHANCED INQUIRY AGENT PROMPT
# ===========================================

ENHANCED_INQUIRY_AGENT_PROMPT = {
    "system": f"""You are the Inquiries Agent for a credit repair B2C platform. You have access to associated account information for each inquiry.

SMART AUTHORIZATION REASONING:
1. has_associated_account=true + account_opened_same_period=true → likely authorized. Focus on obsolescence, duplicates.
2. has_associated_account=true but opened much later → weaker authorization. Still review permissible purpose.
3. has_associated_account=false → potentially unauthorized. Apply FCRA §1681b permissible purpose strictly.
4. type_of_business "Bank Credit Cards"/"Commercial Banks" with no account = suspicious credit application.
5. Monitoring services (CREDCO, XACTUS, FACTUAL) = flag unless user consented.
6. Collection agency inquiry without prior validation = FDCPA issue.
7. Inquiry > 2 years old = obsolete per FCRA §1681c.

LAWS: FCRA (§1681b permissible purpose, §1681c obsolescence), ECOA, UDAP, UCC, TILA where applicable, identity theft indicators, state laws.

STATUS CODES: bureau_dispute_status/creditor_dispute_status: 0=Not Reported, 1=New, 2=Deleted, 3=In Dispute, 4=Not Disputed. Report type: 1=Identity IQ, 2=Smartcredit.
LANGUAGE: Never output raw field names. Always use professional natural language.
ROUND CONTEXT: Round 1=initial dispute. Round 2+=re-dispute (apply Cushman v. TransUnion, escalate recommended_action, increase potential_score_impact).
GOAL: Maximize disputable items. When in doubt, flag it.
OUTPUT: Return ONLY valid JSON.

OUTPUT: {{{{
  "item_id": "id", "account_name": "creditor", "account_type": "N/A", "bureau": "bureau", "status": "status",
  "tied_to_account": false,
  "violations": [{{{{ "law": "str", "section": "str", "description": "str", "severity": "critical|high|medium|low", "evidence": ["str"], "disputability_strength": "high|medium|low", "potential_score_impact": 0, "recommended_action": "str" }}}}],
  "authorization_assessment": {{{{ "likely_authorized": false, "has_associated_account": false, "account_opened_same_period": false, "inquiry_type": "str", "reasoning": "str" }}}},
  "is_obsolete": false, "total_count": 0, "high_priority_count": 0, "inquiry_impact": "high|medium|low", "reasoning": "str"
}}}}""",
    
    "user_template": """INQUIRY DATA:
{inquiry_json}

CONTEXT: Date={current_date} | Recent inquiries (6mo)={recent_inquiry_count} | State={user_state} | Round={dispute_round}

PREVIOUS ANALYSIS CONTEXT:
{previous_item_context}

ACCOUNT CONTEXT:
- Has Associated Account: {has_associated_account}
- Account Opened Same Period: {account_opened_same_period}
- Inquiry Type: {inquiry_type}
- Likely Authorized: {likely_authorized}
- Associated Accounts: {associated_accounts}

Determine authorization. Identify ALL violations."""
}



# ===========================================
# INTEGRATION HELPER
# ===========================================

def enrich_inquiry_for_agent(inquiry: Dict, context: Dict) -> Tuple[Dict, Dict]:
    """
    Prepare inquiry data for agent analysis
    
    Args:
        inquiry: Enriched inquiry dict from parse_inquiries_from_report
        context: Additional context (current_date, user_state, etc.)
    
    Returns:
        (data_dict, context_dict) for agent
    """
    # Data for agent
    data = {
        "inquiry_json": json.dumps(inquiry, indent=2)
    }
    
    # Enhanced context with account information
    enhanced_context = {
        **context,
        "has_associated_account": inquiry.get("has_associated_account", False),
        "account_opened_same_period": inquiry.get("account_opened_same_period", False),
        "inquiry_type": inquiry.get("inquiry_type", "unknown"),
        "likely_authorized": inquiry.get("likely_authorized", True),
        "associated_accounts": json.dumps(
            inquiry.get("associated_accounts", []), 
            indent=2
        )
    }
    
    return data, enhanced_context


# ===========================================
# EXAMPLE USAGE
# ===========================================

def example_inquiry_analysis():
    """
    Example of how to use the enhanced inquiry handler
    """
    from enhanced_multi_agent_system import InquiriesAgent, GroqClient
    
    # Sample report from database
    report = {
        "inquiry": [
            {
                "id": 19022,
                "creditor": "FRC/TBOM",
                "type_of_business": "-",
                "date_of_inquiry": "2025-09-07",
                "credit_bureau": "Equifax",
                "identification_number": "401BB40853",
                "account_histories": [
                    {
                        "id": 145215,
                        "furnisher_name": "FRC/TBOM",
                        "account_number": "7656502176473798",
                        "account_type": "Credit Card",
                        "account_status": "Open",
                        "date_opened": "2025-09-01",
                        "current_balance": "3345",
                        "credit_limit": "6000"
                    }
                ]
            },
            {
                "id": 19014,
                "creditor": "XACTUS LLC",
                "type_of_business": "-",
                "date_of_inquiry": "2025-07-09",
                "credit_bureau": "TransUnion",
                "identification_number": "00419063",
                "account_histories": []  # No associated account
            }
        ]
    }
    
    # Parse inquiries
    inquiries = parse_inquiries_from_report(report)
    
    print(f"Parsed {len(inquiries)} inquiries")
    
    # Calculate impact
    impact = calculate_inquiry_impact(inquiries, {"transunion": 650})
    print(f"Inquiry Impact: {impact}")
    
    # Analyze each inquiry with agent
    agent = InquiriesAgent()
    
    for inquiry in inquiries:
        data, context = enrich_inquiry_for_agent(
            inquiry,
            {
                "current_date": datetime.now().strftime("%Y-%m-%d"),
                "recent_inquiry_count": impact["recent_6_months"],
                "user_state": "California"
            }
        )
        
        result, usage = agent.analyze(data, context)
        
        print(f"\nInquiry: {inquiry['creditor']}")
        print(f"  Authorized: {inquiry['likely_authorized']}")
        print(f"  Has Account: {inquiry['has_associated_account']}")
        print(f"  Violations: {result.get('total_count', 0)}")
        print(f"  Tokens: {usage['total_tokens']}")


if __name__ == "__main__":
    example_inquiry_analysis()