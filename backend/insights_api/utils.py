# insights_recommendations/utils.py
from typing import Dict, List, Any, Tuple
from datetime import datetime
import logging
import uuid

logger = logging.getLogger(__name__)

class CreditInsightsGenerator:
    """Generates insights from credit report data."""
    
    def __init__(self, credit_report: Dict[str, Any]):
        self.credit_report = credit_report
        self.positive_insights: List[Dict[str, str]] = []
        self.negative_insights: List[Dict[str, str]] = []
        self.insight_categories = {
            'payment_history': 'Payment History',
            'credit_utilization': 'Credit Utilization',
            'credit_mix': 'Credit Mix',
            'credit_age': 'Length of Credit History',
            'new_credit': 'New Credit',
            'derogatory_marks': 'Derogatory Marks' #deliquent/late payment
        }
    
        # Field mapping for different possible field names
        self.field_mappings = {
            "account_type": ["account_type", "type_of_account", "account_category", "portfolio_type"],
            "payment_status": ["payment_status", "payment_rating", "account_status", "status"],
            "credit_limit": ["credit_limit", "credit_line_amount", "max_credit", "limit"],
            "date_opened": ["opened_date", "date_opened", "account_opened_date", "open_date"],
            "highest_credit": ["highest_credit", "high_credit", "highest_balance", "original_loan_amount", "max_amount"],
            "date_of_first_delinquency": ["date_of_first_delinquency", "first_delinquency_date", "initial_delinquency_date"],
            "date_of_last_payment": ["date_of_last_payment", "last_payment_date", "most_recent_payment"],
            "actual_payment_amount": ["actual_payment_amount", "payment_amount", "last_payment_amount", "monthly_payment"],
            "balance": ["balance", "current_balance", "amount_owed", "outstanding_balance"]
        }
        
        # Comprehensive account type mapping including all synonyms
        self.account_type_mapping = {
            # Standard Metro-2 codes
            "01": "Auto Loan (Secured)", "Auto": "Auto Loan (Secured)",
            "02": "Credit Card",
            "03": "Line of Credit",
            "04": "Charge Card",
            "05": "Home Equity Line of Credit (HELOC)",
            "06": "Personal Loan (Unsecured)",
            "07": "Business Credit Card",
            "08": "Business Loan",
            "09": "Student Loan",
            "10": "Mortgage",
            "11": "Installment Loan",
            "12": "Open Account",
            "13": "Revolving Account",
            "14": "Retail Store Credit",
            "15": "Medical Debt",
            "16": "Debt Consolidation",
            "17": "Government Secured Loan",
            "18": "Government Unsecured Loan",
            "19": "Overdraft Protection",
            "20": "Factoring Company Account",
            "21": "Commercial Line of Credit",
            "22": "Unsecured Loan",
            "23": "Secured Loan",
            "24": "Utility Account",
            "25": "Telecommunications/Cellular Account",
            "26": "Rental Agreement",
            "27": "Timeshare Loan",
            "28": "Lease Agreement",
            "29": "Appliance/Furniture Loan",
            "30": "Recreational Vehicle Loan",
            
            # Additional synonyms and variations
            "Agricultural": "Agricultural Loan",
            "Appliance/Furniture": "Appliance/Furniture Loan",
            "Attorney fees": "Legal Fees Account",
            "Auto Lease": "Auto Lease",
            "Auto Loan": "Auto Loan",
            "AutoLease": "Auto Lease",
            "Automobile": "Auto Loan",
            "Business": "Business Loan",
            "Business Credit Card": "Business Credit Card",
            "Business Line - Personally Guaranteed": "Personal Guarantee Business Line",
            "Business Line Of Credit": "Business Line of Credit",
            "Business Loan - Personally Guaranteed": "Personal Guarantee Business Loan",
            "COLLECTION": "Collection Account",
            "Cell Phone": "Telecommunications Account",
            "Charge Card": "Charge Card",
            "Charge account": "Charge Account",
            "ChargeAccount": "Charge Account",
            "Check credit/Line of credit": "Line of Credit",
            "CheckCreditOrLineOfCredit": "Line of Credit",
            "Child Support": "Child Support Obligation",
            "Child support": "Child Support Obligation",
            "ChildSupport": "Child Support Obligation",
            "Collection": "Collection Account",
            "CollectionAttorney": "Attorney Collection Account",
            "Combined Credit Plan": "Combined Credit Account",
            "Commercial Credit Obligation": "Commercial Credit",
            "Commercial Line of Credit": "Commercial Line of Credit",
            "Commercial installment loan": "Commercial Installment Loan",
            "Commercial mortgage": "Commercial Mortgage",
            "Consolidation": "Debt Consolidation Loan",
            "Conventional real estate mortgage": "Conventional Mortgage",
            "ConventionalRealEstateMortgage": "Conventional Mortgage",
            "Credit Card": "Credit Card",
            "Credit Line": "Line of Credit",
            "Credit Line Secured": "Secured Line of Credit",
            "Credit line secured": "Secured Line of Credit",
            "CreditCard": "Credit Card",
            "CreditLineSecured": "Secured Line of Credit",
            "Debit card": "Debit Card",
            "Debt Consolidation": "Debt Consolidation Loan",
            "Debt consolidation": "Debt Consolidation Loan",
            "Deposit": "Deposit Account",
            "Deposit related": "Deposit-Related Account",
            "DepositRelated": "Deposit-Related Account",
            "Education Loan": "Student Loan",
            "Educational": "Student Loan",
            "FHA Mortgage": "FHA Mortgage",
            "FHA home improvement": "FHA Home Improvement Loan",
            "FHA real estate mortgage": "FHA Mortgage",
            "FHARealEstateMortgage": "FHA Mortgage",
            "FMHA real estate mortgage": "FMHA Mortgage",
            "FactoringCompanyAccount": "Factoring Company Account",
            "Family support": "Family Support Obligation",
            "FamilySupport": "Family Support Obligation",
            "Flexible spending credit card": "Flexible Spending Credit Card",
            "Government": "Government Loan",
            "Government grant": "Government Grant",
            "Government miscellaneous debt": "Government Miscellaneous Debt",
            "Government overpayment": "Government Overpayment",
            "Government secured": "Government Secured Loan",
            "Government secured guaranteed loan": "Government Secured Loan",
            "Government unsecured guaranteed loan": "Government Unsecured Loan",
            "Government unsecured guaranteed/direct loan": "Government Unsecured Loan",
            "HomeEquity": "Home Equity Loan",
            "Home equity": "Home Equity Loan",
            "Home improvement": "Home Improvement Loan",
            "Household goods": "Household Goods Loan",
            "INSTALLMENT": "Installment Loan",
            "Installment": "Installment Loan",
            "Installment account": "Installment Account",
            "Installment loan": "Installment Loan",
            "Installment sales contract": "Installment Sales Contract",
            "InstallmentSalesContract": "Installment Sales Contract",
            "Lease": "Lease Agreement",
            "Line Of Credit": "Line of Credit",
            "Line of Credit": "Line of Credit",
            "Manufactured home": "Manufactured Home Loan",
            "Medical debt": "Medical Debt",
            "Mobile home": "Mobile Home Loan",
            "MobilePhone": "Mobile Phone Account",
            "Mortgage": "Mortgage",
            "Mortgage account": "Mortgage Account",
            "Note Loan": "Note Loan",
            "Note loan": "Note Loan",
            "NoteLoan": "Note Loan",
            "Open Account": "Open Account",
            "Open account": "Open Account",
            "Overdraft / reserve checking account": "Overdraft Account",
            "Partially secured": "Partially Secured Loan",
            "REAL ESTATE": "Real Estate Loan",
            "REVOLVING": "Revolving Account",
            "Real estate": "Real Estate Loan",
            "Real estate junior liens": "Junior Lien Mortgage",
            "Real estate mortgage": "Mortgage",
            "Recreational": "Recreational Loan",
            "Recreational Merchandise": "Recreational Merchandise Loan",
            "Recreational merchandise": "Recreational Merchandise Loan",
            "Rental": "Rental Agreement",
            "Rental agreement": "Rental Agreement",
            "RentalAgreement": "Rental Agreement",
            "Revolving": "Revolving Account",
            "Revolving account": "Revolving Account",
            "Sales Contract": "Sales Contract",
            "Second mortgage": "Second Mortgage",
            "Secured": "Secured Loan",
            "Secured Credit Card": "Secured Credit Card",
            "Secured Loan": "Secured Loan",
            "Secured by household goods": "Household Goods Secured Loan",
            "Secured by household goods/collateral": "Collateral Secured Loan",
            "Secured credit card": "Secured Credit Card",
            "Secured home improvement": "Secured Home Improvement Loan",
            "Telecom": "Telecommunications Account",
            "Telecommunications/Cellular": "Telecommunications Account",
            "Time share loan": "Timeshare Loan",
            "TimeSharedLoan": "Timeshare Loan",
            "credit extension, review, or collection": "Credit Account",
            "Unsecured": "Unsecured Loan",
            "Unsecured Loan": "Unsecured Loan",
            "Unsecured loan": "Unsecured Loan",
            "Unspecified": "Unspecified Account Type",
            "Utility": "Utility Account",
            "Utility company": "Utility Account",
            "UtilityCompany": "Utility Account",
            "VA real estate mortgage": "VA Mortgage",
            "Wireless": "Wireless Service Account"
        }

        # Payment status codes and their meanings
        self.payment_status_mapping = {
            # Standard codes
            "0": "Too new to rate",
            "1": "Pays as agreed",
            "2": "30+ days past due",
            "3": "60+ days past due",
            "4": "90+ days past due",
            "5": "120+ days past due",
            "6": "150+ days past due",
            "7": "180+ days past due",
            "8": "Collection/Chargeoff",
            "9": "Bad Debt",
            
            # Additional status variations
            "Current": "Pays as agreed",
            "Paid": "Paid as agreed",
            "Closed": "Account closed",
            "Derogatory": "Derogatory mark",
            "Collection": "In collection",
            "Chargeoff": "Charged off",
            "Foreclosure": "Foreclosure",
            "Repossession": "Repossession",
            "Bankruptcy": "Included in bankruptcy",
            "Deferred": "Deferred payment",
            "Delinquent": "Delinquent",
            "Late": "Late payment",
            "Default": "Defaulted"
        }

        # Revolving account types (case-insensitive)
        self.revolving_account_types = {
            'business credit card', 'business line - personally guaranteed',
            'business line of credit', 'charge card', 'charge account',
            'chargeaccount', 'check credit/line of credit',
            'checkcreditorlineofcredit', 'combined credit plan', 'credit card',
            'credit line', 'credit line secured', 'credit line secured',
            'creditcard', 'creditlinesecured', 'flexible spending credit card',
            'line of credit', 'line of credit', 'line of credit', 'open account',
            'open account', 'overdraft / reserve checking account', 'revolving',
            'revolving', 'revolving account', 'secured credit card',
            'secured credit card'
        }

        # Valid codes for various fields
        self.valid_payment_history_codes = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "B", "D", "E", "H", "G"]
        self.valid_payment_ratings = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"]
        self.valid_terms_frequency = ["D", "P", "W", "B", "E", "M", "L", "Q", "T", "S", "Y"]
        self.valid_special_comments = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z", "AA", "AB", "AC", "AD"]

        # Insight categories
        self.insight_categories = {
            'payment_history': 'Payment History',
            'credit_utilization': 'Credit Utilization',
            'credit_mix': 'Credit Mix',
            'credit_age': 'Length of Credit History',
            'new_credit': 'New Credit',
            'derogatory_marks': 'Derogatory Marks'
        }


    def _calculate_years_since(self, date_str: str) -> float:
        """Calculate years since a given date string."""
        try:
            if not date_str:
                return 0
            date_obj = datetime.strptime(date_str.split('T')[0], '%Y-%m-%d')
            return (datetime.now() - date_obj).days / 365
        except (ValueError, TypeError):
            return 0
    
    def _get_report_summary(self) -> Dict[str, Any]:
        """Get the summary section from the credit report."""
        try:
            # Handle both structures: with or without nested 'report' key
            report_data = self.credit_report.get('report', self.credit_report)
            summary = report_data.get('summary', [{}])
            if isinstance(summary, list) and len(summary) > 0:
                return summary[0]
            elif isinstance(summary, dict):
                return summary
            return {}
        except (IndexError, AttributeError, TypeError):
            return {}
    
    # def _get_account_histories(self) -> List[Dict[str, Any]]:
    #     """Get account histories from the credit report including accounts from inquiries and public records."""
    #     try:
    #         def is_valid_account(acc: Dict[str, Any]) -> bool:
    #             """Check if account has valid account_number and furnisher_name."""
    #             account_number = str(acc.get('account_number', '')).strip()
    #             furnisher_name = str(acc.get('furnisher_name', '')).strip()
    #             return (account_number not in ('', '-', 'unknown', 'n/a') and 
    #                     furnisher_name not in ('', '-', 'unknown', 'n/a'))

    #         # Get and filter accounts from accountHistories section
    #         accounts = [
    #             acc for acc in self.credit_report.get('report', {}).get('accountHistories', [])
    #             if is_valid_account(acc)
    #         ]
            
    #         # Get accounts from inquiries section (we'll keep these as they're different)
    #         inquiries = self.credit_report.get('report', {}).get('inquiries', [])
    #         inquiry_accounts = [{
    #             'account_name': i.get('creditorName', 'Inquiry'),
    #             'account_number': i.get('accountNumber', str(uuid.uuid4())),
    #             'credit_bureau_id': i.get('creditBureauId', 'Unknown'),
    #             'account_type': 'Inquiry',
    #             'balance': 0,
    #             'credit_limit': 0,
    #             'payment_status': 'Inquiry',
    #             'status': 'Inquiry',
    #             'date_opened': i.get('dateReported', ''),
    #             'is_inquiry': True
    #         } for i in inquiries if str(i.get('creditorName', '')).strip() not in ('', '-')]
            
    #         # Get accounts from publicRecords section
    #         public_records = self.credit_report.get('report', {}).get('publicRecords', [])
    #         public_record_accounts = [{
    #             'account_name': pr.get('recordType', 'Public Record'),
    #             'account_number': str(uuid.uuid4()),
    #             'credit_bureau_id': pr.get('creditBureauId', 'Unknown'),
    #             'account_type': 'Public Record',
    #             'balance': pr.get('amount', 0),
    #             'credit_limit': 0,
    #             'payment_status': 'Derogatory',
    #             'status': pr.get('status', 'Active'),
    #             'date_opened': pr.get('dateFiled', ''),
    #             'is_public_record': True
    #         } for pr in public_records if str(pr.get('recordType', '')).strip() not in ('', '-')]
            
    #         # Combine all accounts
    #         all_accounts = accounts + inquiry_accounts + public_record_accounts
            
    #         # Process each account to ensure required fields
    #         processed_accounts = []
    #         for acc in all_accounts:
    #             # Set defaults for missing fields
    #             account = {
    #                 'account_name': acc.get('furnisher_name', acc.get('account_name', 'Unknown')),
    #                 'account_number': acc.get('account_number', 'Unknown'),
    #                 'credit_bureau_id': acc.get('credit_bureau_id', 'Unknown'),
    #                 'account_type': acc.get('account_type', 'Unknown'),
    #                 'balance': float(acc.get('balance', 0)),
    #                 'credit_limit': float(acc.get('credit_limit', 0)),
    #                 'payment_status': acc.get('payment_status', 'Unknown'),
    #                 'status': acc.get('account_status', acc.get('status', 'Unknown')),
    #                 'date_opened': acc.get('date_opened', ''),
    #                 'is_inquiry': acc.get('is_inquiry', False),
    #                 'is_public_record': acc.get('is_public_record', False),
    #                 'days_late': acc.get('days_late', 'Unknown')
    #             }
    #             processed_accounts.append(account)
                
    #         return processed_accounts
    #     except Exception as e:
    #         logger.error(f"Error processing account histories: {str(e)}")
    #         return []
        

    def _get_account_histories(self) -> List[Dict[str, Any]]:
        """Get and clean account histories, ensuring valid numerics."""
        try:
            # Handle both structures: with or without nested 'report' key
            report_data = self.credit_report.get('report', self.credit_report)
            accounts = report_data.get('accountHistories', [])
            processed_accounts = []
            
            for acc in accounts:
                # Clean balance (handle '--', null, or strings like '$1,000')
                balance = self._clean_numeric(acc.get('current_balance'))
                
                # Clean credit limit (handle missing/placeholder values)
                credit_limit = self._clean_numeric(acc.get('credit_limit'))
                
                # Clean payment status (handle null or invalid values)
                payment_status = str(acc.get('payment_status', 'Unknown')).strip()
                if not payment_status or payment_status == '--':
                    payment_status = 'Unknown'
                
                processed_accounts.append({
                    'id': acc.get('id'), 
                    'account_name': acc.get('furnisher_name', 'Unknown'),
                    'account_number': acc.get('account_number', 'Unknown'),
                    'credit_bureau_id': acc.get('credit_bureau_id', 'Unknown'),
                    'account_type': acc.get('account_type', 'Unknown'),
                    'balance': balance,
                    'credit_limit': credit_limit,
                    'payment_status': payment_status,
                    'status': acc.get('account_status', 'Unknown'),
                    'date_opened': acc.get('date_opened'),
                    'last_reported': acc.get('last_reported')
                })
            
            return processed_accounts
            
        except Exception as e:
            logger.error(f"Error processing account histories: {str(e)}")
            return []

    def _clean_numeric(self, value: Any) -> float:
        """Convert a string/number to float, handling edge cases like '--' or '$1,000'."""
        if isinstance(value, (int, float)):
            return float(value)
        if not value or str(value).strip() in ('--', 'N/A', ''):
            return 0.0
        try:
            return float(str(value).replace(',', '').replace('$', ''))
        except (ValueError, TypeError):
            return 0.0


    def analyze_public_records(self) -> None:
        """Analyze public records (bankruptcies, liens, etc.)."""
        try:
            # Handle both structures: with or without nested 'report' key
            report_data = self.credit_report.get('report', self.credit_report)
            public_records = report_data.get('publicRecords', [])
            if public_records:
                self.negative_insights.append({
                    "id": str(uuid.uuid4()),
                    "category": "Public Records",
                    "title": "Public Records Found",
                    "description": f"You have {len(public_records)} public record(s) on your report.",
                    "impact": "High",
                    "details": {
                        "records": public_records,
                        "types": list(set(record.get('type', 'Unknown') for record in public_records))
                    }
                })
            else:
                self.positive_insights.append({
                    "id": str(uuid.uuid4()),
                    "category": "Public Records",
                    "title": "No Public Records",
                    "description": "No bankruptcies, tax liens, or judgments found.",
                    "impact": "Positive",
                    "details": {}
                })
                
        except Exception as e:
            logger.error(f"Error analyzing public records: {str(e)}")


    def analyze_payment_history(self) -> None:
        """Analyze payment history for insights."""
        account_histories = self._get_account_histories()
        summary = self._get_report_summary()
        
        # Check for late payments, excluding invalid accounts
        late_payments = [
            acc for acc in account_histories 
            if (acc.get('payment_status', '').lower() not in ('current', 'paid', '1', '') and
            not acc.get('is_inquiry', False) and
            not acc.get('is_public_record', False))
        ]
        
        if late_payments:
            affected_accounts = [{
                'account_name': acc.get('account_name', 'Unknown'),
                'account_number': acc.get('account_number', 'Unknown'),
                'credit_bureau_id': acc.get('credit_bureau_id', 'Unknown'),
                'days_late': acc.get('days_late', 'Unknown'),
                'payment_status': self.payment_status_mapping.get(acc.get('payment_status'), acc.get('payment_status')),
                'account_type': acc.get('account_type', 'Unknown'),
                'id': acc.get('id', 'Unknown')
            } for acc in late_payments 
            if str(acc.get('account_name', '')).strip() not in ('', '-') and
                str(acc.get('account_number', '')).strip() not in ('', '-')]
            
            if affected_accounts:  # Only add insight if we have valid affected accounts
                self.negative_insights.append({
                    "id": str(uuid.uuid4()),
                    "category": self.insight_categories['payment_history'],
                    "title": "Late Payments Detected",
                    "description": f"You have {len(affected_accounts)} account(s) with late payment history.",
                    "impact": "High",
                    "details": {
                        "accounts_affected": affected_accounts,
                        "creditors": list(set(acc.get('account_name') for acc in affected_accounts if acc.get('account_name')))
                    }
                })
        else:
            self.positive_insights.append({
                "id": str(uuid.uuid4()),
                "category": self.insight_categories['payment_history'],
                "title": "Clean Payment History",
                "description": "All your accounts show current payment status.",
                "impact": "Positive",
                "details": {}
            })

    def analyze_credit_utilization(self) -> None:
        """Analyze credit utilization for revolving accounts only, with comprehensive error handling."""
        try:
            account_histories = self._get_account_histories()
            
            # Initialize tracking variables
            total_revolving_balance = 0.0
            total_revolving_limit = 0.0
            high_util_accounts = []       # 50-80% utilization
            very_high_util_accounts = []  # >80% utilization
            problem_accounts_exist = False

            # Filter only revolving accounts using your predefined types
            revolving_accounts = [
                acc for acc in account_histories 
                if any(rt in acc.get('account_type', '').lower() 
                    for rt in self.revolving_account_types)
            ]

            # Handle case where no revolving accounts exist
            if not revolving_accounts:
                self.positive_insights.append({
                    "id": str(uuid.uuid4()),
                    "category": self.insight_categories['credit_utilization'],
                    "title": "No Revolving Accounts",
                    "description": "No revolving credit accounts found to analyze utilization.",
                    "impact": "Neutral",
                    "details": {}
                })
                return

            # Process each revolving account
            for acc in revolving_accounts:
                try:
                    balance = self._clean_numeric(acc.get('balance', 0))
                    limit = self._clean_numeric(acc.get('credit_limit', 0))
                    
                    # Skip accounts with no limit or negative values
                    if limit <= 0:
                        continue
                        
                    # Calculate individual utilization
                    utilization = (balance / limit) * 100
                    
                    # Track totals for overall utilization
                    total_revolving_balance += balance
                    total_revolving_limit += limit
                    
                    # Identify problem accounts
                    if utilization > 80:
                        very_high_util_accounts.append({
                            'id': acc.get('id', 'Unknown'),
                            "account_name": acc.get('account_name', 'Unknown'),
                            'account_type': acc.get('account_type', 'Unknown'),
                            "account_number": acc.get('account_number', 'Unknown'),
                            "utilization": f"{utilization:.1f}%",
                            "balance": balance,
                            "limit": limit,
                            "status": "Very High (>80%)"
                        })
                        problem_accounts_exist = True
                    elif utilization > 50:
                        high_util_accounts.append({
                            'id': acc.get('id', 'Unknown'),
                            "account_name": acc.get('account_name', 'Unknown'),
                            'account_type': acc.get('account_type', 'Unknown'),
                            "account_number": acc.get('account_number', 'Unknown'),
                            "utilization": f"{utilization:.1f}%",
                            "balance": balance,
                            "limit": limit,
                            "status": "High (50-80%)"
                        })
                        problem_accounts_exist = True
                        
                except Exception as e:
                    logger.warning(f"Error processing account {acc.get('account_number')}: {str(e)}")
                    continue

            # Calculate overall utilization if valid data exists
            if total_revolving_limit > 0:
                overall_utilization = (total_revolving_balance / total_revolving_limit) * 100
                
                # Determine rating based on industry standards
                if overall_utilization <= 9:
                    rating = "Excellent (0-9%)"
                    impact = "Positive"
                elif overall_utilization <= 29:
                    rating = "Good (10-29%)"
                    impact = "Positive" 
                elif overall_utilization <= 49:
                    rating = "Fair (30-49%)"
                    impact = "Medium"
                else:
                    rating = "Poor (50%+)"
                    impact = "High"
                
                # Build insight object
                insight = {
                    "id": str(uuid.uuid4()),
                    "category": self.insight_categories['credit_utilization'],
                    "title": f"Credit Utilization: {rating}",
                    "description": (
                        f"Your overall credit utilization is {overall_utilization:.1f}%. "
                        f"Recommended to keep below 30% for optimal credit scores."
                    ),
                    "impact": impact,
                    "details": {
                        "current_utilization": f"{overall_utilization:.1f}%",
                        "total_revolving_balance": total_revolving_balance,
                        "total_revolving_limit": total_revolving_limit,
                        "utilization_rating": rating,
                        "recommended_max": "30%",
                        "breakdown": {
                            "0-9%": "Excellent",
                            "10-29%": "Good",
                            "30-49%": "Fair",
                            "50%+": "Poor"
                        }
                    }
                }
                
                # Add problem accounts if they exist
                if problem_accounts_exist:
                    insight["details"]["problem_accounts"] = {
                        "very_high_utilization": very_high_util_accounts,
                        "high_utilization": high_util_accounts
                    }
                
                # Store in appropriate insights list
                if impact == "Positive":
                    self.positive_insights.append(insight)
                else:
                    self.negative_insights.append(insight)
                    
            else:
                # Case where all accounts had 0 limits
                self.negative_insights.append({
                    "id": str(uuid.uuid4()),
                    "category": self.insight_categories['credit_utilization'],
                    "title": "Unavailable Utilization Data",
                    "description": "Could not calculate utilization - no accounts with valid credit limits.",
                    "impact": "Medium",
                    "details": {}
                })
                
        except Exception as e:
            logger.error(f"Critical error in credit utilization analysis: {str(e)}")
            self.negative_insights.append({
                "id": str(uuid.uuid4()),
                "category": self.insight_categories['credit_utilization'],
                "title": "Analysis Failed",
                "description": "System error occurred while analyzing credit utilization.",
                "impact": "High",
                "details": {
                    "error": str(e)
                }
            })
        
    # def analyze_credit_utilization(self) -> None:
    #     """Analyze credit utilization for insights."""
    #     summary = self._get_report_summary()
    #     account_histories = self._get_account_histories()
        
    #     try:
    #         total_balance = float(summary.get('balances', 0))
    #         total_limit = 0
    #         revolving_accounts = [acc for acc in account_histories 
    #                             if any(revolving_type in acc.get('account_type', '').lower() 
    #                                   for revolving_type in self.revolving_account_types)]
            
    #         high_util_accounts = []
    #         for acc in revolving_accounts:
    #             try:
    #                 balance = float(acc.get('balance', 0))
    #                 limit = float(acc.get('credit_limit', 0))
    #                 if limit > 0:
    #                     total_limit += limit
    #                     utilization = (balance / limit) * 100
    #                     if utilization > 80:
    #                         high_util_accounts.append({
    #                             'account_name': acc.get('account_name', 'Unknown'),
    #                             'account_number': acc.get('account_number', 'Unknown'),
    #                             'credit_bureau_id': acc.get('credit_bureau_id', 'Unknown'),
    #                             'utilization': f"{utilization:.1f}%",
    #                             'balance': balance,
    #                             'limit': limit
    #                         })
    #             except (ValueError, TypeError, ZeroDivisionError):
    #                 continue
            
    #         if total_limit > 0:
    #             utilization = (total_balance / total_limit) * 100
    #             if utilization > 30:
    #                 self.negative_insights.append({
    #                     "id": str(uuid.uuid4()),
    #                     "category": self.insight_categories['credit_utilization'],
    #                     "title": "High Credit Utilization",
    #                     "description": f"Your credit utilization is {utilization:.1f}%, above the recommended 30% threshold.",
    #                     "impact": "Medium",
    #                     "details": {
    #                         "current_utilization": f"{utilization:.1f}%",
    #                         "recommended_max": "30%",
    #                         "high_utilization_accounts": high_util_accounts
    #                     }
    #                 })
    #             else:
    #                 self.positive_insights.append({
    #                     "id": str(uuid.uuid4()),
    #                     "category": self.insight_categories['credit_utilization'],
    #                     "title": "Good Credit Utilization",
    #                     "description": f"Your credit utilization is {utilization:.1f}%, within recommended limits.",
    #                     "impact": "Positive",
    #                     "details": {
    #                         "current_utilization": f"{utilization:.1f}%",
    #                         "recommended_max": "30%"
    #                     }
    #                 })
                    
    #         # Check for individual accounts with high utilization (>80%)
    #         if high_util_accounts:
    #             self.negative_insights.append({
    #                 "id": str(uuid.uuid4()),
    #                 "category": self.insight_categories['credit_utilization'],
    #                 "title": "Accounts With Very High Utilization",
    #                 "description": f"You have {len(high_util_accounts)} account(s) with utilization above 80%.",
    #                 "impact": "Medium",
    #                 "details": {
    #                     "accounts_affected": high_util_accounts,
    #                     "recommended_max": "30%"
    #                 }
    #             })
    #     except (ValueError, ZeroDivisionError):
    #         pass
    
    def analyze_credit_mix(self) -> None:
        """Analyze credit mix diversity for insights."""
        account_histories = self._get_account_histories()
        account_types = set()
        
        for acc in account_histories:
            if acc.get('account_type'):
                account_types.add(acc['account_type'].lower())
        
        credit_mix_types = {
            'revolving': ['credit card', 'line of credit', 'revolving'],
            'installment': ['mortgage', 'auto loan', 'student loan', 'personal loan', 'installment']
        }
        
        has_revolving = any(t in account_types for t in credit_mix_types['revolving'])
        has_installment = any(t in account_types for t in credit_mix_types['installment'])
        
        if has_revolving and has_installment:
            self.positive_insights.append({
                "id": str(uuid.uuid4()),
                "category": self.insight_categories['credit_mix'],
                "title": "Diverse Credit Mix",
                "description": "You have both revolving and installment accounts, which helps your credit profile.",
                "impact": "Positive",
                "details": {
                    "account_types": list(account_types)
                }
            })
        elif len(account_types) == 0:
            pass  # No accounts to analyze
        else:
            self.negative_insights.append({
                "id": str(uuid.uuid4()),
                "category": self.insight_categories['credit_mix'],
                "title": "Limited Credit Mix",
                "description": "Your credit profile could benefit from more diverse account types.",
                "impact": "Low",
                "details": {
                    "current_types": list(account_types),
                    "recommended_types": ["Credit Card", "Installment Loan"]
                }
            })
    
    def analyze_credit_age(self) -> None:
        """Analyze length of credit history for insights."""
        account_histories = self._get_account_histories()
        open_dates = [acc.get('date_opened') for acc in account_histories if acc.get('date_opened')]
        
        if not open_dates:
            return
            
        oldest_account_age = min(self._calculate_years_since(date) for date in open_dates)
        average_account_age = sum(self._calculate_years_since(date) for date in open_dates) / len(open_dates)
        
        if oldest_account_age < 3:
            self.negative_insights.append({
                "id": str(uuid.uuid4()),
                "category": self.insight_categories['credit_age'],
                "title": "Short Credit History",
                "description": "Your oldest account is relatively new, which may limit your credit score.",
                "impact": "Medium",
                "details": {
                    "oldest_account_age": f"{oldest_account_age:.1f} years",
                    "average_account_age": f"{average_account_age:.1f} years"
                }
            })
        else:
            self.positive_insights.append({
                "id": str(uuid.uuid4()),
                "category": self.insight_categories['credit_age'],
                "title": "Established Credit History",
                "description": f"Your oldest account is {oldest_account_age:.1f} years old, which helps your credit profile.",
                "impact": "Positive",
                "details": {
                    "oldest_account_age": f"{oldest_account_age:.1f} years",
                    "average_account_age": f"{average_account_age:.1f} years"
                }
            })
    
    def analyze_new_credit(self) -> None:
        """Analyze new credit inquiries for insights."""
        summary = self._get_report_summary()
        
        try:
            inquiries = int(summary.get('inquiries', 0))
            if inquiries > 3:
                self.negative_insights.append({
                    "id": str(uuid.uuid4()),
                    "category": self.insight_categories['new_credit'],
                    "title": "Multiple Recent Inquiries",
                    "description": f"You have {inquiries} hard inquiries, which may temporarily lower your score.",
                    "impact": "Low",
                    "details": {
                        "inquiry_count": inquiries,
                        "recommended_limit": "2-3 per year"
                    }
                })
            elif inquiries > 0:
                self.positive_insights.append({
                    "id": str(uuid.uuid4()),
                    "category": self.insight_categories['new_credit'],
                    "title": "Moderate Credit Activity",
                    "description": f"You have {inquiries} recent inquiry(s), which shows normal credit activity.",
                    "impact": "Neutral",
                    "details": {
                        "inquiry_count": inquiries
                    }
                })
        except (ValueError, TypeError):
            pass
    
    def analyze_derogatory_marks(self) -> None:
        """Analyze derogatory marks for insights."""
        summary = self._get_report_summary()
        account_histories = self._get_account_histories()
        
        derogatory_count = int(summary.get('derogatory', 0))
        collections = [acc for acc in account_histories 
                      if 'collection' in acc.get('account_status', '').lower()]
        charge_offs = [acc for acc in account_histories 
                      if acc.get('payment_status') == '97' or 'chargeoff' in acc.get('account_status', '').lower()]
        
        if derogatory_count > 0 or collections or charge_offs:
            affected_accounts = []
            for acc in collections + charge_offs:
                affected_accounts.append({
                    'account_name': acc.get('account_name', 'Unknown'),
                    'account_number': acc.get('account_number', 'Unknown'),
                    'account_type': acc.get('account_type', 'Unknown'),
                    'credit_bureau_id': acc.get('credit_bureau_id', 'Unknown'),
                    'status': acc.get('account_status', 'Unknown'),
                    'balance': acc.get('balance', 'Unknown'),
                    'id': acc.get('id', 'Unknown')
                })
            
            self.negative_insights.append({
                "id": str(uuid.uuid4()),
                "category": self.insight_categories['derogatory_marks'],
                "title": "Derogatory Marks Found",
                "description": f"You have {derogatory_count} derogatory mark(s) on your credit report.",
                "impact": "High",
                "details": {
                    "derogatory_count": derogatory_count,
                    "collection_accounts": len(collections),
                    "charge_off_accounts": len(charge_offs),
                    "affected_accounts": affected_accounts
                }
            })
        else:
            self.positive_insights.append({
                "id": str(uuid.uuid4()),
                "category": self.insight_categories['derogatory_marks'],
                "title": "No Derogatory Marks",
                "description": "No serious negative items found on your credit report.",
                "impact": "Positive",
                "details": {}
            })
    
    def generate_all_insights(self) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Run all analysis methods and return insights."""
        self.analyze_payment_history()
        self.analyze_credit_utilization()
        self.analyze_credit_mix()
        self.analyze_credit_age()
        self.analyze_new_credit()
        self.analyze_derogatory_marks()
        self.analyze_public_records()
        
        return self.positive_insights, self.negative_insights


class CreditRecommendationEngine:
    """Generates personalized credit improvement recommendations."""
    
    def __init__(self, credit_report: Dict[str, Any], insights: Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]):
        self.credit_report = credit_report
        self.positive_insights, self.negative_insights = insights
        self.recommendations: List[Dict[str, Any]] = []
        self.priority_map = {
            'High': 3,
            'Medium': 2,
            'Low': 1,
            'Positive': 0,
            'Neutral': 0
        }
    
    def _get_report_summary(self) -> Dict[str, Any]:
        """Get the summary section from the credit report."""
        try:
            # Handle both structures: with or without nested 'report' key
            report_data = self.credit_report.get('report', self.credit_report)
            summary = report_data.get('summary', [{}])
            if isinstance(summary, list) and len(summary) > 0:
                return summary[0]
            elif isinstance(summary, dict):
                return summary
            return {}
        except (IndexError, AttributeError, TypeError):
            return {}
    
    def _get_account_histories(self) -> List[Dict[str, Any]]:
        """Get account histories from the credit report."""
        try:
            # Handle both structures: with or without nested 'report' key
            report_data = self.credit_report.get('report', self.credit_report)
            accounts = report_data.get('accountHistories', [])
            # Filter out accounts with N/A for account_number and furnisher_name
            # Map fields for consistency with CreditInsightsGenerator
            processed_accounts = []
            for acc in accounts:
                if (acc.get('account_number', '').upper() != 'N/A' and 
                    acc.get('furnisher_name', '').upper() != 'N/A'):
                    # Map furnisher_name to account_name for consistency
                    processed_acc = dict(acc)
                    processed_acc['account_name'] = acc.get('furnisher_name', acc.get('account_name', 'Unknown'))
                    processed_accounts.append(processed_acc)
            return processed_accounts
        except (AttributeError, TypeError):
            return []
    
    def generate_payment_history_recommendations(self) -> None:
        """Generate recommendations for payment history issues."""
        late_payment_insights = [i for i in self.negative_insights 
                               if i['category'] == 'Payment History']
        
        if late_payment_insights:
            for insight in late_payment_insights:
                affected_accounts = insight.get('details', {}).get('accounts_affected', [])
                
                self.recommendations.append({
                    "id": str(uuid.uuid4()),
                    "title": "Address Late Payments",
                    "category": "Payment History",
                    "priority": self.priority_map[insight['impact']],
                    "description": "Late payments significantly impact your credit score.",
                    "action_steps": [
                        "Bring all delinquent accounts current immediately",
                        "Contact creditors to discuss payment options if needed",
                        "Set up payment reminders or automatic payments",
                        "After bringing accounts current, request goodwill adjustments"
                    ],
                    "estimated_impact": "High (30-100 point potential improvement)",
                    "timeframe": "Immediate (effects may take 1-2 billing cycles)",
                    "related_insight_id": insight['id'],
                    "affected_accounts": affected_accounts
                })
                
                # Additional recommendation for setting up automatic payments
                self.recommendations.append({
                    "id": str(uuid.uuid4()),
                    "title": "Set Up Automatic Payments",
                    "category": "Payment History",
                    "priority": self.priority_map[insight['impact']],
                    "description": "Automatic payments can help prevent future late payments.",
                    "action_steps": [
                        "Set up automatic minimum payments for all credit accounts",
                        "Consider automatic full balance payments if possible",
                        "Ensure your payment account always has sufficient funds",
                        "Monitor statements even with automatic payments enabled"
                    ],
                    "estimated_impact": "+20 points (prevention of future late payments)",
                    "timeframe": "Immediate",
                    "related_insight_id": insight['id']
                })
    
    def generate_utilization_recommendations(self) -> None:
        """Generate recommendations for credit utilization issues."""
        utilization_insights = [i for i in self.negative_insights 
                              if i['category'] == 'Credit Utilization']
        
        if utilization_insights:
            for insight in utilization_insights:
                affected_accounts = insight.get('details', {}).get('high_utilization_accounts', [])
                current_util = insight.get('details', {}).get('current_utilization', 'Unknown')
                
                self.recommendations.append({
                    "id": str(uuid.uuid4()),
                    "title": "Reduce Credit Utilization",
                    "category": "Credit Utilization",
                    "priority": self.priority_map[insight['impact']],
                    "description": f"Lowering your credit utilization from {current_util} can quickly improve your score.",
                    "action_steps": [
                        "Pay down balances to below 30% of limits (ideally below 10%)",
                        "Request credit limit increases on existing cards",
                        "Spread balances across multiple cards if possible",
                        "Avoid closing unused credit cards (hurts utilization ratio)"
                    ],
                    "estimated_impact": "Medium (10-30 point potential improvement)",
                    "timeframe": "1-2 months (reports update after billing cycles)",
                    "related_insight_id": insight['id'],
                    "affected_accounts": affected_accounts
                })
                
                # Additional recommendation for high balance accounts
                if affected_accounts:
                    self.recommendations.append({
                        "id": str(uuid.uuid4()),
                        "title": "Pay Down High Balance Accounts",
                        "category": "Credit Utilization",
                        "priority": self.priority_map[insight['impact']],
                        "description": "Some accounts have very high utilization (>80%) which hurts your score.",
                        "action_steps": [
                            "Focus on paying down accounts with highest utilization first",
                            "Make multiple payments per month to lower reported balances",
                            "Consider balance transfer to a lower utilization card if available",
                            "Contact creditors to discuss hardship programs if needed"
                        ],
                        "estimated_impact": "+15 points per account below 80% utilization",
                        "timeframe": "1-3 months",
                        "related_insight_id": insight['id'],
                        "affected_accounts": affected_accounts
                    })
                
                # Recommendation for increasing credit limits
                self.recommendations.append({
                    "id": str(uuid.uuid4()),
                    "title": "Request Credit Limit Increases",
                    "category": "Credit Utilization",
                    "priority": self.priority_map[insight['impact']] - 1,  # Slightly lower priority
                    "description": "Higher credit limits can improve your utilization ratio without requiring debt payoff.",
                    "action_steps": [
                        "Contact card issuers to request limit increases",
                        "Only request increases if you won't be tempted to spend more",
                        "Highlight your good payment history when requesting",
                        "Space out limit increase requests by 6 months"
                    ],
                    "estimated_impact": "+10 points per successful limit increase",
                    "timeframe": "1-2 months",
                    "related_insight_id": insight['id']
                })
    
    def generate_credit_mix_recommendations(self) -> None:
        """Generate recommendations for credit mix issues."""
        credit_mix_insights = [i for i in self.negative_insights 
                             if i['category'] == 'Credit Mix']
        
        if credit_mix_insights:
            for insight in credit_mix_insights:
                self.recommendations.append({
                    "id": str(uuid.uuid4()),
                    "title": "Diversify Credit Types",
                    "category": "Credit Mix",
                    "priority": self.priority_map[insight['impact']],
                    "description": "Adding different types of credit can help your score long-term.",
                    "action_steps": [
                        "Consider a credit-builder loan if you only have credit cards",
                        "If you only have loans, apply for a secured credit card",
                        "Only open new credit when necessary and manageable",
                        "Maintain a mix of revolving and installment accounts"
                    ],
                    "estimated_impact": "Low (5-10 point potential improvement)",
                    "timeframe": "6-12 months (new accounts need time to age)",
                    "related_insight_id": insight['id']
                })
                
                # Additional recommendation based on missing credit types
                current_types = insight.get('details', {}).get('current_types', [])
                if not any(t in ['mortgage', 'auto loan'] for t in current_types):
                    self.recommendations.append({
                        "id": str(uuid.uuid4()),
                        "title": "Consider Installment Loan",
                        "category": "Credit Mix",
                        "priority": self.priority_map[insight['impact']] - 1,
                        "description": "Adding an installment loan could improve your credit mix.",
                        "action_steps": [
                            "Consider a small personal loan if needed",
                            "Look into credit-builder loans from local credit unions",
                            "Only borrow what you can afford to repay",
                            "Make all payments on time to maximize benefit"
                        ],
                        "estimated_impact": "+15 points after 6 months of on-time payments",
                        "timeframe": "6-12 months",
                        "related_insight_id": insight['id']
                    })
    
    def generate_credit_age_recommendations(self) -> None:
        """Generate recommendations for credit age issues."""
        credit_age_insights = [i for i in self.negative_insights 
                             if i['category'] == 'Length of Credit History']
        
        if credit_age_insights:
            for insight in credit_age_insights:
                self.recommendations.append({
                    "id": str(uuid.uuid4()),
                    "title": "Build Credit History",
                    "category": "Length of Credit History",
                    "priority": self.priority_map[insight['impact']],
                    "description": "A longer credit history improves your score over time.",
                    "action_steps": [
                        "Keep oldest accounts open and active",
                        "Become an authorized user on a long-standing account",
                        "Use older cards periodically to keep them active",
                        "Avoid opening several new accounts at once"
                    ],
                    "estimated_impact": "Medium (10-20 point potential improvement over time)",
                    "timeframe": "Long-term (6+ months)",
                    "related_insight_id": insight['id']
                })
                
                # Additional recommendation for using oldest accounts
                self.recommendations.append({
                    "id": str(uuid.uuid4()),
                    "title": "Use Oldest Accounts Regularly",
                    "category": "Length of Credit History",
                    "priority": self.priority_map[insight['impact']] - 1,
                    "description": "Using your oldest accounts helps keep them active and contributing to your credit age.",
                    "action_steps": [
                        "Make small purchases on oldest credit cards every few months",
                        "Set up automatic payments for recurring bills on oldest accounts",
                        "Pay balances in full each month",
                        "Avoid closing these accounts even if you don't use them frequently"
                    ],
                    "estimated_impact": "+15 points over time",
                    "timeframe": "6+ months",
                    "related_insight_id": insight['id']
                })
    
    def generate_inquiry_recommendations(self) -> None:
        """Generate recommendations for inquiry issues."""
        inquiry_insights = [i for i in self.negative_insights 
                          if i['category'] == 'New Credit']
        
        if inquiry_insights:
            for insight in inquiry_insights:
                self.recommendations.append({
                    "id": str(uuid.uuid4()),
                    "title": "Limit New Credit Applications",
                    "category": "New Credit",
                    "priority": self.priority_map[insight['impact']],
                    "description": "Too many recent inquiries can temporarily lower your score.",
                    "action_steps": [
                        "Avoid applying for new credit for 6-12 months",
                        "Use pre-qualification tools that don't cause hard inquiries",
                        "Space out credit applications by at least 6 months",
                        "Monitor your credit for unauthorized inquiries"
                    ],
                    "estimated_impact": "Low (5-10 point potential improvement)",
                    "timeframe": "6-12 months (inquiries stay for 2 years but impact lessens)",
                    "related_insight_id": insight['id']
                })
                
                # Additional recommendation for rate shopping
                self.recommendations.append({
                    "id": str(uuid.uuid4()),
                    "title": "Consolidate Rate Shopping",
                    "category": "New Credit",
                    "priority": self.priority_map[insight['impact']] - 1,
                    "description": "Multiple inquiries for the same type of loan within a short period count as one.",
                    "action_steps": [
                        "Complete all mortgage or auto loan applications within 14-45 days",
                        "Research lenders first to minimize needed applications",
                        "Ask lenders if they use soft pulls for pre-approvals",
                        "Avoid applying for different types of credit simultaneously"
                    ],
                    "estimated_impact": "Minimizes additional inquiry impact",
                    "timeframe": "Immediate",
                    "related_insight_id": insight['id']
                })
    
    def generate_derogatory_mark_recommendations(self) -> None:
        """Generate recommendations for derogatory mark issues."""
        derogatory_insights = [i for i in self.negative_insights 
                             if i['category'] == 'Derogatory Marks']
        
        if derogatory_insights:
            for insight in derogatory_insights:
                affected_accounts = insight.get('details', {}).get('affected_accounts', [])
                
                self.recommendations.append({
                    "id": str(uuid.uuid4()),
                    "title": "Address Derogatory Marks",
                    "category": "Derogatory Marks",
                    "priority": self.priority_map[insight['impact']],
                    "description": "Serious negative items significantly impact your credit.",
                    "action_steps": [
                        "Verify accuracy of all derogatory items",
                        "Dispute any inaccuracies with credit bureaus",
                        "Negotiate pay-for-delete agreements if possible",
                        "Ensure paid collections show zero balance"
                    ],
                    "estimated_impact": "High (50-150 point potential improvement)",
                    "timeframe": "Varies (disputes take 30-45 days, items age off after 7 years)",
                    "related_insight_id": insight['id'],
                    "affected_accounts": affected_accounts
                })
                
                # Additional recommendation for charge-offs
                charge_off_accounts = [acc for acc in affected_accounts 
                                      if 'chargeoff' in acc.get('status', '').lower()]
                if charge_off_accounts:
                    self.recommendations.append({
                        "id": str(uuid.uuid4()),
                        "title": "Address Charge-Off Accounts",
                        "category": "Derogatory Marks",
                        "priority": self.priority_map[insight['impact']],
                        "description": "Charge-offs are serious negative marks that hurt your credit.",
                        "action_steps": [
                            "Contact the original creditor to discuss repayment options",
                            "Negotiate a settlement if you can't pay in full",
                            "Request the creditor update the status after payment",
                            "Get any agreements in writing before making payments"
                        ],
                        "estimated_impact": "+30 points per resolved charge-off",
                        "timeframe": "1-3 months",
                        "related_insight_id": insight['id'],
                        "affected_accounts": charge_off_accounts
                    })
                
                # Additional recommendation for collections
                collection_accounts = [acc for acc in affected_accounts 
                                     if 'collection' in acc.get('status', '').lower()]
                if collection_accounts:
                    self.recommendations.append({
                        "id": str(uuid.uuid4()),
                        "title": "Resolve Collection Accounts",
                        "category": "Derogatory Marks",
                        "priority": self.priority_map[insight['impact']],
                        "description": "Collection accounts significantly damage your credit score.",
                        "action_steps": [
                            "Validate the debt is yours and the amount is correct",
                            "Negotiate a pay-for-delete agreement if possible",
                            "Get any agreements in writing before paying",
                            "If paying in full isn't possible, negotiate a settlement"
                        ],
                        "estimated_impact": "+25 points per resolved collection",
                        "timeframe": "1-3 months",
                        "related_insight_id": insight['id'],
                        "affected_accounts": collection_accounts
                    })
    
    def generate_positive_reinforcement(self) -> None:
        """Generate positive reinforcement for good credit behaviors."""
        for insight in self.positive_insights:
            self.recommendations.append({
                "id": str(uuid.uuid4()),
                "title": f"Maintain Good {insight['category']}",
                "category": insight['category'],
                "priority": 0,  # Positive items are lowest priority
                "description": f"Continue your positive credit habits in this area.",
                "action_steps": [
                    "Keep doing what you're doing",
                    "Monitor this aspect periodically",
                    "Consider optimizing further if possible"
                ],
                "estimated_impact": "Maintenance",
                "timeframe": "Ongoing",
                "related_insight_id": insight['id']
            })
            
            # Special positive recommendations for specific categories
            if insight['category'] == 'Payment History':
                self.recommendations.append({
                    "id": str(uuid.uuid4()),
                    "title": "Continue On-Time Payments",
                    "category": insight['category'],
                    "priority": 0,
                    "description": "Your consistent on-time payments are helping your credit score.",
                    "action_steps": [
                        "Maintain your current payment habits",
                        "Consider setting up automatic payments if not already using them",
                        "Review statements monthly to catch any potential issues early"
                    ],
                    "estimated_impact": "Maintains positive payment history",
                    "timeframe": "Ongoing",
                    "related_insight_id": insight['id']
                })
            elif insight['category'] == 'Credit Utilization':
                self.recommendations.append({
                    "id": str(uuid.uuid4()),
                    "title": "Maintain Low Credit Utilization",
                    "category": insight['category'],
                    "priority": 0,
                    "description": "Your low credit utilization is positively impacting your score.",
                    "action_steps": [
                        "Continue keeping balances low relative to limits",
                        "Monitor utilization monthly",
                        "Consider requesting credit limit increases to further improve ratios"
                    ],
                    "estimated_impact": "Maintains positive utilization impact",
                    "timeframe": "Ongoing",
                    "related_insight_id": insight['id']
                })
    


    def generate_unauthorized_inquiry_recommendations(self) -> None:
        """Check for unauthorized inquiries and suggest action."""
        # Handle both structures: with or without nested 'report' key
        report_data = self.credit_report.get('report', self.credit_report)
        inquiries = report_data.get('inquiries', [])
        unauthorized = [inq for inq in inquiries if inq.get('authorized', True) is False]

        if unauthorized:
            self.recommendations.append({
                "id": str(uuid.uuid4()),
                "title": "Remove Unauthorized Inquiries",
                "category": "New Credit",
                "priority": 1,
                "description": "Unauthorized inquiries can harm your credit score and indicate possible fraud.",
                "action_steps": [
                    "Check inquiry details in your report",
                    "Dispute any unauthorized inquiries with credit bureaus",
                    "Consider freezing your credit if fraud is suspected",
                    "Monitor for future unauthorized activity"
                ],
                "estimated_impact": "+5 points from removing unauthorized inquiries",
                "timeframe": "30–60 days after dispute",
                "affected_items": unauthorized
            })



    def generate_responsible_credit_usage_recommendation(self) -> None:
        """Encourage ongoing responsible use of credit."""
        account_histories = self._get_account_histories()
        if len(account_histories) < 3:
            self.recommendations.append({
                "id": str(uuid.uuid4()),
                "title": "Use Credit Responsibly Over Time",
                "category": "Credit Building",
                "priority": 1,
                "description": "Building your credit profile takes consistent, responsible use of credit.",
                "action_steps": [
                    "Make small purchases and pay them off in full",
                    "Avoid late payments and maintain low balances",
                    "Keep accounts open to build age",
                    "Monitor your credit regularly"
                ],
                "estimated_impact": "+15 points over time",
                "timeframe": "6–12 months of steady behavior"
            })



    def generate_all_recommendations(self) -> List[Dict[str, Any]]:
        """Generate all recommendations across all categories."""
        self.generate_payment_history_recommendations()
        self.generate_utilization_recommendations()
        self.generate_credit_mix_recommendations()
        self.generate_credit_age_recommendations()
        self.generate_inquiry_recommendations()
        self.generate_derogatory_mark_recommendations()
        self.generate_positive_reinforcement()
        self.generate_unauthorized_inquiry_recommendations()
        self.generate_responsible_credit_usage_recommendation()


        
        # Add additional recommendations from the PDF that aren't tied to specific insights
        self._add_general_recommendations()
        
        # Sort recommendations by priority (highest first)
        self.recommendations.sort(key=lambda x: (-x['priority'], x['category']))
        
        return self.recommendations
    
    def _add_general_recommendations(self) -> None:
        """Add general recommendations from the PDF that aren't tied to specific insights."""
        account_histories = self._get_account_histories()
        summary = self._get_report_summary()
        
        # Check for accounts with only minimum payments
        min_payment_accounts = [acc for acc in account_histories 
                              if acc.get('payment_pattern', '').lower() == 'minimum']
        if min_payment_accounts:
            self.recommendations.append({
                "id": str(uuid.uuid4()),
                "title": "Pay More Than Minimum Payments",
                "category": "Payment History",
                "priority": 1,
                "description": "Paying only the minimum amount prolongs debt and increases interest costs.",
                "action_steps": [
                    "Pay as much above the minimum as possible each month",
                    "Focus on highest interest rate cards first",
                    "Consider debt avalanche or snowball methods",
                    "Create a budget to allocate more funds to debt repayment"
                ],
                "estimated_impact": "+10 points over time",
                "timeframe": "3-6 months",
                "affected_accounts": [{
                    'account_name': acc.get('account_name', 'Unknown'),
                    'account_number': acc.get('account_number', 'Unknown'),
                    'credit_bureau_id': acc.get('credit_bureau_id', 'Unknown'),
                    'account_type': acc.get('account_type', 'Unknown')
                } for acc in min_payment_accounts]
            })
        

        high_interest_accounts = [
            acc for acc in account_histories 
            if float(acc.get('interest_rate', 0)) > 20  # Adjust this threshold as needed
        ]
        if high_interest_accounts:
            self.recommendations.append({
                "id": str(uuid.uuid4()),
                "title": "Refinance High-Interest Debt",
                "category": "Debt Management",
                "priority": 2,
                "description": "Refinancing high-interest loans helps you reduce total debt and save money.",
                "action_steps": [
                    "Research personal loans or balance transfer offers",
                    "Use lower-interest options to pay off higher-interest balances",
                    "Ensure you're eligible based on credit score and income",
                    "Compare total cost (fees + interest) before refinancing"
                ],
                "estimated_impact": "+25 points with reduced debt load",
                "timeframe": "1-2 months after refinance",
                "affected_accounts": [{
                    'account_name': acc.get('account_name', 'Unknown'),
                    'account_type': acc.get('account_type', 'Unknown'),
                    'account_number': acc.get('account_number', 'Unknown'),
                    'interest_rate': acc.get('interest_rate', 'Unknown')
                } for acc in high_interest_accounts]
            })
    

        credit_usage_ratio = float(summary.get('credit_card_usage_ratio', 0))
        if credit_usage_ratio > 0.7:
            self.recommendations.append({
                "id": str(uuid.uuid4()),
                "title": "Reduce Dependence on Credit Cards",
                "category": "Spending Habits",
                "priority": 1,
                "description": "Using credit cards for most purchases can hurt your credit score and financial flexibility.",
                "action_steps": [
                    "Use debit or cash for everyday expenses",
                    "Create a budget to track non-essential spending",
                    "Limit credit card use to essentials and pay in full",
                    "Review statements monthly to catch overuse early"
                ],
                "estimated_impact": "+5 points from improved spending patterns",
                "timeframe": "1-2 months with consistent behavior"
            })


        # Check for co-signed loans
        co_signed_loans = [acc for acc in account_histories 
                          if acc.get('account_responsibility', '').lower() == 'co-signer']
        if co_signed_loans:
            self.recommendations.append({
                "id": str(uuid.uuid4()),
                "title": "Avoid Co-Signing Loans",
                "category": "New Credit",
                "priority": 1,
                "description": "Co-signed loans appear on your credit report and affect your debt-to-income ratio.",
                "action_steps": [
                    "Avoid co-signing additional loans",
                    "Monitor co-signed loans for on-time payments",
                    "Consider removing yourself as co-signer if possible",
                    "Have primary borrower refinance in their name only"
                ],
                "estimated_impact": "+5 points per removed co-signed loan",
                "timeframe": "6-12 months",
                "affected_accounts": [{
                    'account_name': acc.get('account_name', 'Unknown'),
                    'account_type': acc.get('account_type', 'Unknown'),
                    'account_number': acc.get('account_number', 'Unknown'),
                    'credit_bureau_id': acc.get('credit_bureau_id', 'Unknown')
                } for acc in co_signed_loans]
            })
        
        # Check for credit monitoring
        if not summary.get('credit_monitoring', False):
            self.recommendations.append({
                "id": str(uuid.uuid4()),
                "title": "Enroll in Credit Monitoring",
                "category": "New Credit",
                "priority": 1,
                "description": "Credit monitoring helps you track changes and detect potential fraud early.",
                "action_steps": [
                    "Sign up for a free credit monitoring service",
                    "Consider paid monitoring for more frequent updates",
                    "Set up alerts for key changes to your credit report",
                    "Review reports regularly for accuracy"
                ],
                "estimated_impact": "+10 points from better credit management",
                "timeframe": "Immediate"
            })
        
        # Check for secured credit card recommendation (for rebuilding credit)
        if (any(i['category'] == 'Derogatory Marks' for i in self.negative_insights) and 
            not any(acc.get('account_type', '').lower() == 'secured credit card' for acc in account_histories)):
            self.recommendations.append({
                "id": str(uuid.uuid4()),
                "title": "Apply for Secured Credit Card",
                "category": "Credit Mix",
                "priority": 2,
                "description": "Secured cards can help rebuild credit after negative marks.",
                "action_steps": [
                    "Research secured cards from reputable issuers",
                    "Choose one with low fees and graduation potential",
                    "Deposit only what you can afford",
                    "Use card lightly and pay in full each month"
                ],
                "estimated_impact": "+20 points after 6 months of responsible use",
                "timeframe": "6-12 months"
            })



def analyze_credit_report(credit_report: Dict[str, Any]) -> Dict[str, Any]:
    """Main function to analyze credit report and generate insights and recommendations."""
    try:
        # Generate insights
        insights_generator = CreditInsightsGenerator(credit_report)
        positive_insights, negative_insights = insights_generator.generate_all_insights()
        
        # Generate recommendations
        recommendation_engine = CreditRecommendationEngine(credit_report, (positive_insights, negative_insights))
        recommendations = recommendation_engine.generate_all_recommendations()
        
        return {
            "status": "success",
            "insights": {
                "positive": positive_insights,
                "negative": negative_insights
            },
            "recommendations": recommendations,
            "summary": {
                "total_insights": len(positive_insights) + len(negative_insights),
                "total_recommendations": len(recommendations),
                "priority_breakdown": {
                    "high": sum(1 for r in recommendations if r['priority'] == 3),
                    "medium": sum(1 for r in recommendations if r['priority'] == 2),
                    "low": sum(1 for r in recommendations if r['priority'] == 1)
                }
            }
        }
    except Exception as e:
        logger.error(f"Error analyzing credit report: {str(e)}")
        return {
            "status": "error",
            "message": f"An error occurred while analyzing the credit report: {str(e)}"
        }