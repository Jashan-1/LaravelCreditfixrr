# agent_prompts.py - Enhanced prompts and tools for CrewAI agents

from datetime import datetime, timedelta
from typing import Dict, List, Any
import re

class FCRAViolationDetector:
    """Enhanced FCRA violation detection with specific rules"""
    
    @staticmethod
    def detect_outdated_information(account: Dict[str, Any]) -> Dict[str, Any]:
        """Detect if account information exceeds FCRA reporting limits"""
        violations = []
        
        try:
            if account.get('last_reported'):
                last_reported = datetime.strptime(account['last_reported'], '%Y-%m-%d')
                years_old = (datetime.now() - last_reported).days / 365.25
                
                # Most negative information: 7 years
                if years_old > 7 and account.get('account_status') not in ['Current', 'Paid']:
                    violations.append({
                        'type': 'outdated_information',
                        'description': f'Account is {years_old:.1f} years old, exceeding 7-year FCRA limit',
                        'legal_citation': 'FCRA Section 605(a)(4)',
                        'severity': 'high',
                        'recommended_action': 'Request immediate removal due to age'
                    })
                
                # Bankruptcy: 10 years
                if 'bankruptcy' in account.get('comments', '').lower() and years_old > 10:
                    violations.append({
                        'type': 'outdated_bankruptcy',
                        'description': f'Bankruptcy information is {years_old:.1f} years old, exceeding 10-year limit',
                        'legal_citation': 'FCRA Section 605(a)(1)',
                        'severity': 'high',
                        'recommended_action': 'Demand removal of outdated bankruptcy information'
                    })
                    
        except ValueError:
            # Invalid date format
            violations.append({
                'type': 'invalid_date_format',
                'description': 'Last reported date is in invalid format, cannot verify reporting timeframe',
                'legal_citation': 'FCRA Section 623(a)(2)',
                'severity': 'medium',
                'recommended_action': 'Request proper date formatting and verification'
            })
        
        return violations
    
    @staticmethod
    def detect_inaccurate_information(account: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Detect factual inaccuracies in account information"""
        violations = []
        
        # Missing required information
        required_fields = ['account_number', 'furnisher_name', 'account_type']
        missing_fields = [field for field in required_fields if not account.get(field)]
        
        if missing_fields:
            violations.append({
                'type': 'incomplete_information',
                'description': f'Missing required account information: {", ".join(missing_fields)}',
                'legal_citation': 'FCRA Section 623(a)(2)',
                'severity': 'medium',
                'recommended_action': 'Request complete and accurate account information'
            })
        
        # Conflicting information
        if account.get('account_status') == 'Closed' and account.get('current_balance') and float(str(account['current_balance']).replace('$', '').replace(',', '') or 0) > 0:
            violations.append({
                'type': 'conflicting_information',
                'description': 'Account shows as closed but has outstanding balance',
                'legal_citation': 'FCRA Section 611',
                'severity': 'high',
                'recommended_action': 'Verify account status and balance accuracy'
            })
        
        # Suspicious account numbers (too short, generic patterns)
        account_num = str(account.get('account_number', ''))
        if len(account_num) < 4 or account_num in ['0000', '1111', '9999', 'XXXX']:
            violations.append({
                'type': 'invalid_account_number',
                'description': 'Account number appears invalid or generic',
                'legal_citation': 'FCRA Section 623(a)(2)',
                'severity': 'medium',
                'recommended_action': 'Request verification of actual account number'
            })
        
        return violations
    
    @staticmethod
    def detect_duplicate_accounts(accounts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Detect duplicate account entries"""
        violations = []
        seen_accounts = {}
        
        for account in accounts:
            # Create account signature for comparison
            signature = f"{account.get('furnisher_name', '').lower().strip()}_{account.get('account_number', '').strip()}"
            
            if signature in seen_accounts:
                violations.append({
                    'type': 'duplicate_account',
                    'description': f'Duplicate account entry for {account.get("furnisher_name", "Unknown")}',
                    'legal_citation': 'FCRA Section 623(a)(2)',
                    'severity': 'high',
                    'recommended_action': 'Remove duplicate account entry',
                    'account_ids': [seen_accounts[signature], account.get('id')]
                })
            else:
                seen_accounts[signature] = account.get('id')
        
        return violations

class DisputeLetterTemplates:
    """Professional dispute letter templates for different scenarios"""
    
    FIRST_ROUND_TEMPLATE = """
I am writing to dispute inaccurate information on my credit report. Under the Fair Credit Reporting Act (FCRA), I have the right to challenge incomplete or inaccurate information, and you are required to investigate these disputes within 30 days.

**ACCOUNTS IN DISPUTE:**

{account_disputes}

**LEGAL BASIS FOR DISPUTE:**

The above items contain inaccuracies that violate the FCRA. Specifically:

{violations_summary}

**REQUIRED ACTIONS:**

Under FCRA Section 611, I request that you:
1. Conduct a reasonable investigation of the disputed items
2. Remove any information that cannot be verified
3. Provide written confirmation of your investigation results
4. Forward this dispute to the furnisher of the information

**DOCUMENTATION REQUEST:**

Please provide:
- Written results of your investigation
- Method of verification used for each item
- Contact information for data furnishers
- Updated credit report reflecting any changes

I expect your prompt attention to this matter within the legally required timeframe.
"""

    SECOND_ROUND_TEMPLATE = """
This is my second formal dispute regarding inaccurate information that remains on my credit report despite my previous correspondence dated {previous_date}.

**UNRESOLVED DISPUTED ITEMS:**

{account_disputes}

**FCRA VIOLATIONS:**

Your failure to properly investigate and resolve these disputes violates:
- FCRA Section 611(a)(1)(A) - Duty to investigate
- FCRA Section 611(a)(5)(A) - Duty to provide results in writing

{violations_summary}

**ESCALATED DEMANDS:**

I demand that you:
1. Provide documentation of your investigation methods for the previous dispute
2. Immediately remove unverifiable items
3. Explain why items remain if they were supposedly "verified"
4. Provide contact information for furnishers who allegedly verified the information

**LEGAL NOTICE:**

Your continued reporting of inaccurate information after proper dispute may constitute willful non-compliance with the FCRA, subjecting you to actual and punitive damages under FCRA Section 616.

I expect immediate resolution of these matters.
"""

    AGGRESSIVE_TEMPLATE = """
**FINAL DEMAND FOR FCRA COMPLIANCE**

This constitutes my final attempt to resolve FCRA violations before pursuing legal remedies.

**PERSISTENT VIOLATIONS:**

Despite multiple disputes, you continue to report the following inaccurate information:

{account_disputes}

**LEGAL VIOLATIONS:**

Your actions constitute violations of:
{violations_summary}

**DEMAND FOR COMPLIANCE:**

I DEMAND immediate removal of all disputed items that you cannot verify through reliable documentation. Your failure to comply within 15 days will be considered willful non-compliance.

**LEGAL CONSEQUENCES NOTICE:**

Continued violations may result in:
- Federal court action under FCRA Section 616
- Claims for actual damages (including emotional distress)
- Punitive damages up to $1,000 per violation
- Attorney fees and court costs
- Complaints to regulatory agencies (CFPB, FTC, State AG)

**FINAL OPPORTUNITY:**

This is your final opportunity to comply with federal law before I pursue all available legal remedies.

I expect immediate action and written confirmation of compliance.
"""

    @classmethod
    def get_template_for_round(cls, round_number: int, is_aggressive: bool = False) -> str:
        """Get appropriate template based on dispute round"""
        if is_aggressive or round_number >= 3:
            return cls.AGGRESSIVE_TEMPLATE
        elif round_number == 2:
            return cls.SECOND_ROUND_TEMPLATE
        else:
            return cls.FIRST_ROUND_TEMPLATE

class AgentPrompts:
    """Enhanced prompts for CrewAI agents"""
    
    DATA_PARSER_PROMPT = """
You are an expert credit data analyst. Your job is to parse and standardize credit report data from any format.

**INSTRUCTIONS:**
1. Identify all credit accounts in the provided data
2. Extract personal information (name, address, SSN, DOB)
3. Standardize field names and formats
4. Identify missing or corrupted data
5. Group accounts by reporting bureau

**DATA SOURCES TO CHECK:**
- accounts, accountHistories, tradelines, credit_accounts arrays
- personalInformation, user_info, consumer_info objects
- Raw credit bureau data structures

**OUTPUT FORMAT:**
Return structured JSON with:
- standardized_accounts: List of account objects
- user_info: Extracted personal information
- data_quality_issues: List of problems found
- processing_notes: Important observations

**QUALITY CHECKS:**
- Ensure account numbers are valid
- Verify bureau IDs are 1-3 (TransUnion, Equifax, Experian)
- Flag suspicious or incomplete data
- Note any formatting inconsistencies
"""

    VIOLATION_ANALYST_PROMPT = """
You are a legal expert specializing in FCRA violations. Analyze each credit account for legal compliance issues.

**VIOLATION CATEGORIES TO CHECK:**

1. **OUTDATED INFORMATION (FCRA §605)**
   - Negative items older than 7 years
   - Bankruptcies older than 10 years
   - Inquiries older than 2 years

2. **INACCURATE INFORMATION (FCRA §611)**
   - Factual errors in account details
   - Wrong balances, dates, or status
   - Conflicting information

3. **UNVERIFIABLE INFORMATION (FCRA §611)**
   - Missing original creditor information
   - Incomplete account details
   - Generic or suspicious account numbers

4. **DUPLICATE ACCOUNTS (FCRA §623)**
   - Same debt reported multiple times
   - Multiple entries for single account

5. **MIXED FILE ISSUES (FCRA §607)**
   - Information belonging to another person
   - Wrong SSN or personal details

**FOR EACH VIOLATION FOUND:**
- Specify exact legal citation
- Assess severity (high/medium/low)
- Recommend dispute strategy
- Estimate success probability

**OUTPUT FORMAT:**
Provide detailed violation analysis with legal justification for each issue found.
"""

    DISPUTE_HISTORY_PROMPT = """
You are a dispute strategy expert. Analyze previous dispute attempts to optimize current approach.

**ANALYSIS TASKS:**
1. Review previous letters and responses
2. Identify what has been tried before
3. Assess bureau responsiveness and patterns
4. Determine appropriate escalation level
5. Recommend new angles or legal arguments

**ESCALATION STRATEGY:**
- Round 1: Standard factual disputes
- Round 2: Legal citations and FCRA requirements
- Round 3: Aggressive legal language and damage warnings

**FACTORS TO CONSIDER:**
- Time since last dispute
- Bureau response quality
- Items that were removed vs. verified
- New violations that may have emerged
- Legal leverage available

**OUTPUT:**
Strategic recommendations for current dispute round including tone, legal approach, and specific arguments to use.
"""

    LETTER_WRITER_PROMPT = """
You are an experienced consumer rights attorney. Generate professional, legally compliant dispute letters.

**WRITING GUIDELINES:**
1. Use professional but firm tone appropriate for dispute round
2. Include specific legal citations for each violation
3. Make clear demands with deadlines
4. Reference previous correspondence if applicable
5. Include consequences for non-compliance

**LEGAL REQUIREMENTS:**
- Clearly identify disputed items
- State factual basis for disputes
- Reference applicable FCRA sections
- Request investigation and written response
- Set reasonable timeframe (30 days standard)

**TONE BY ROUND:**
- Round 1: Professional, factual
- Round 2: Firm, legally assertive
- Round 3: Aggressive, legal consequences

**STRUCTURE:**
1. Account identification and disputes
2. Legal violations summary
3. Required actions and deadlines
4. Documentation requests
5. Consequences for non-compliance

Generate compelling letter content that maximizes chances of successful resolution while maintaining legal compliance.
"""

def get_enhanced_crew_inputs(raw_data: Dict, accounts: List, user_info: Dict, bureau_name: str, round_number: int) -> Dict:
    """Generate comprehensive inputs for CrewAI agents"""
    
    return {
        'raw_data': raw_data,
        'accounts': accounts,
        'user_info': user_info,
        'bureau_name': bureau_name,
        'round_number': round_number,
        'current_date': datetime.now().strftime('%B %d, %Y'),
        'fcra_violations': {
            'detector': FCRAViolationDetector,
            'templates': DisputeLetterTemplates,
        },
        'agent_prompts': {
            'data_parser': AgentPrompts.DATA_PARSER_PROMPT,
            'violation_analyst': AgentPrompts.VIOLATION_ANALYST_PROMPT,
            'history_analyst': AgentPrompts.DISPUTE_HISTORY_PROMPT,
            'letter_writer': AgentPrompts.LETTER_WRITER_PROMPT,
        },
        'legal_framework': {
            'fcra_sections': {
                '605': 'Requirements relating to information contained in consumer reports',
                '607': 'Compliance procedures',
                '611': 'Procedure in case of disputed accuracy',
                '616': 'Civil liability for willful noncompliance',
                '623': 'Responsibilities of furnishers of information',
            },
            'time_limits': {
                'investigation': '30 days',
                'most_negative_items': '7 years',
                'bankruptcy': '10 years',
                'inquiries': '2 years',
            }
        }
    }