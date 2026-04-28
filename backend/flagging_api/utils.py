from typing import Dict, Any, List, Set, Optional
import json
from datetime import datetime
import re
from django.urls import path
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
import logging
import uuid

logger = logging.getLogger(__name__)


def normalize_empty_fields(data):
    if isinstance(data, dict):
        for key, value in data.items():
            if value in ['--', '-']:
                data[key] = 'N/A'
            elif isinstance(value, (dict, list)):
                normalize_empty_fields(value)
    elif isinstance(data, list):
        for item in data:
            normalize_empty_fields(item)



class ViolationDetectionProcessor:
    def detect_violations(self, account: Dict[str, Any]) -> Dict[str, Any]:
        """Hardcoded violation detection logic"""
        violations = {
            "metro2_violations": [],
            "fcra_violations": []
        }
        
        # Skip violation detection if account number or furnisher name is missing/invalid
        account_number = account.get("account_number")
        furnisher_name = account.get("furnisher_name")
        
        if not account_number or account_number in ["-", "--"] or not furnisher_name or furnisher_name in ["-", "--"]:
            return violations
        
        # Continue with existing violation detection logic
        if not account.get("account_number"):
            violations["metro2_violations"].append({
                "id": str(uuid.uuid4()),  # Add dynamic ID
                "short_name": "Missing Account Number",
                "issue": "Account number is required",
                "impact": "High"
            })
        
        return violations



# class ViolationDetectionProcessor:
#     def detect_violations(self, account: Dict[str, Any]) -> Dict[str, Any]:
#         """Hardcoded violation detection logic"""
#         violations = {
#             "metro2_violations": [],
#             "fcra_violations": []
#         }
        
#         if not account.get("account_number"):
#             violations["metro2_violations"].append({
#                 "id": str(uuid.uuid4()),  # Add dynamic ID
#                 "short_name": "Missing Account Number",
#                 "issue": "Account number is required",
#                 "impact": "High"
#             })
        
#         return violations


class Metro2Validator:
    """Validates Metro-2 compliance based on documentation rules."""

    def __init__(self):
        # Field mapping for different possible field names
        self.field_mappings = {
            "account_type": ["account_type", "type_of_account", "account_category"],
            "payment_status": ["payment_status", "payment_rating", "account_status"],
            "credit_limit": ["credit_limit", "credit_line_amount", "max_credit"],
            "date_opened": ["opened_date", "date_opened", "account_opened_date"],
            "highest_credit": ["highest_credit", "highest_balance", "original_loan_amount", "max_amount"],
            "date_of_first_delinquency": ["date_of_first_delinquency", "first_delinquency_date", "initial_delinquency_date"],
            "date_of_last_payment": ["date_of_last_payment", "last_payment_date"],
            "actual_payment_amount": ["actual_payment_amount", "payment_amount", "last_payment_amount"]
        }
        


        # self.field_mappings = {
        #     # Payment Status (nested under account_history)
        #     "payment_status": [
        #         "account_history.payment_status",  # Direct nested path
        #         "account_history.current_status",
        #         "current_payment_status",
        #         "paymentStatus",
        #         "accountStatus",
        #         "status",
        #         "account_history.status"
        #     ],
            
        #     # Date Reported (last_reported at different levels)
        #     "date_reported": [
        #         "last_reported",  # Top-level
        #         "account_history.last_reported_date",
        #         "reporting_date",
        #         "date_last_reported",
        #         "account_history.updated_at",
        #         "lastUpdated"
        #     ],
            
        #     # Account Type (with common variations)
        #     "account_type": [
        #         "account_type",
        #         "type_of_account",
        #         "accountHistory.account_category",
        #         "accountCategory",
        #         "loan_type",
        #         "credit_type"
        #     ],
            
        #     # Date Opened (nested and alternate names)
        #     "date_opened": [
        #         "opened_date",
        #         "account_history.origination_date",
        #         "account_opened_date",
        #         "originationDate",
        #         "start_date"
        #     ],
            
        #     # Credit Limit (including line of credit fields)
        #     "credit_limit": [
        #         "credit_limit",
        #         "account_history.credit_line_amount",
        #         "creditLine",
        #         "line_of_credit",
        #         "approved_limit"
        #     ],
            
        #     # Date of First Delinquency (nested paths)
        #     "date_of_first_delinquency": [
        #         "date_of_first_delinquency",
        #         "account_history.first_delinquency_date",
        #         "firstLateDate",
        #         "initial_delinquency_date",
        #         "delinquency_start_date"
        #     ],
            
        #     # Date of Last Payment (multiple possible locations)
        #     "date_of_last_payment": [
        #         "last_payment_date",
        #         "account_history.most_recent_payment_date",
        #         "recentPaymentDate",
        #         "most_recent_payment.date"
        #     ]
        # }




        self.metro2_account_types = {
            "01": ["Auto Loan (Secured)", "Auto", "Auto Loan", "AutoLease", "Automobile", "Auto Lease"],
            "02": ["Credit Card", "CreditCard", "Flexible spending credit card"],
            "03": ["Line of Credit", "Line Of Credit", "Line of credit", "Check credit/Line of credit", 
                   "CheckCreditOrLineOfCredit", "Credit Line", "CreditLineSecured", 
                   "Credit Line Secured", "Credit line secured"],
            "04": ["Charge Card", "Charge account", "ChargeAccount"],
            "05": ["Home Equity Line of Credit (HELOC)", "Home Equity", "Home equity", "HomeEquity"],
            "06": ["Personal Loan (Unsecured)", "Personal Loan", "Note Loan", "Note loan", 
                   "NoteLoan", "Unsecured", "Unsecured Loan", "Unsecured loan"],
            "07": ["Business Credit Card"],
            "08": ["Business Loan", "Business", "Business Loan - Personally Guaranteed"],
            "09": ["Student Loan", "Education Loan", "Educational"],
            "10": ["Mortgage", "Mortgage account", "FHA Mortgage", "FHA real estate mortgage",
                   "FHARealEstateMortgage", "Conventional real estate mortgage",
                   "ConventionalRealEstateMortgage", "FMHA real estate mortgage",
                   "Real estate mortgage", "VA real estate mortgage"],
            "11": ["Installment Loan", "INSTALLMENT", "Installment", "Installment account",
                   "Installment loan", "Installment sales contract", "InstallmentSalesContract"],
            "12": ["Open Account", "Open account"],
            "13": ["Revolving Account", "REVOLVING", "Revolving", "Revolving account"],
            "14": ["Retail Store Credit"],
            "15": ["Medical Debt", "Medical debt"],
            "16": ["Debt Consolidation", "Debt consolidation", "Consolidation"],
            "17": ["Government Secured Loan", "Government secured", 
                   "Government secured guaranteed loan"],
            "18": ["Government Unsecured Loan", "Government unsecured guaranteed loan",
                   "Government unsecured guaranteed/direct loan"],
            "19": ["Overdraft Protection", "Overdraft / reserve checking account"],
            "20": ["Factoring Company Account", "FactoringCompanyAccount"],
            "21": ["Commercial Line of Credit"],
            "22": ["Unsecured Loan"],
            "23": ["Secured Loan", "Secured", "Secured loan", "Partially secured",
                   "Secured by household goods", "Secured by household goods/collateral"],
            "24": ["Utility Account", "Utility", "Utility company", "UtilityCompany"],
            "25": ["Telecommunications/Cellular Account", "Telecom", 
                   "Telecommunications/Cellular", "MobilePhone", "Wireless", "Cell Phone"],
            "26": ["Rental Agreement", "Rental agreement", "RentalAgreement", "Rental"],
            "27": ["Timeshare Loan", "Time share loan", "TimeSharedLoan"],
            "28": ["Lease Agreement", "Lease"],
            "29": ["Appliance/Furniture Loan", "Appliance/Furniture"],
            "30": ["Recreational Vehicle Loan", "Recreational", "Recreational Merchandise",
                   "Recreational merchandise"],
            "99": ["Other / Unknown", "-", "--", "(empty or missing value)", "Unknown",
                   "Unknown - credit extension, review, or collection", "Agricultural",
                   "Attorney fees", "COLLECTION", "Child Support", "Child support",
                   "ChildSupport", "Collection", "CollectionAttorney", "Combined Credit Plan",
                   "Commercial Credit Obligation", "Commercial installment loan",
                   "Commercial mortgage", "REAL ESTATE", "Real estate", "Real estate junior liens",
                   "Sales Contract", "Second mortgage", "Deposit", "Deposit related",
                   "DepositRelated", "Government", "Government grant",
                   "Government miscellaneous debt", "Government overpayment",
                   "Family support", "FamilySupport"]
        }

        # Enhanced payment status mappings
        self.payment_status_mappings = {
            # Current/As Agreed statuses
            "11": ["Current", "Pays account as agreed", "AsAgreed", "Paid or paying as agreed",
                  "PaidAsAgreed", "Paying as agreed", "Performing as agreed"],
            
            # Delinquency statuses
            "61": ["30 Days Past Due", "Late 30 Days", "Past due 30 days", "Past due 30-59 days",
                   "Now past due 30 days, was past due 60 days", "Past due 30 days two times",
                   "Past due 30 days three times", "Past due 30 days four times",
                   "Past due 30 days six times or more", "Not more than two payments past due"],
            "62": ["60 Days Past Due", "Late 60 Days", "Past due 60 days", "Past due 60-89 days"],
            "63": ["90 Days Past Due", "Late 90 Days", "Past due 90 days", "Past due 90-119 days"],
            "64": ["120 Days Past Due", "Late 120 Days", "Past due 120 days", 
                  "Past due 120-149 days", "At least 120 days or more than four payments past due",
                  "30, 60, or 90 days past due date, was past due 120 days or more"],
            "65": ["150 Days Past Due", "Late 150 Days", "Past due 150 days", "Past due 150-179 days"],
            "71": ["Late 180 Days", "Past due 180 days", "Past due 180+ days"],
            
            # Current with previous delinquency
            "81": ["Current, was past due 30 days"],
            "82": ["Current, was past due 30 days two times"],
            "83": ["Current, was past due 30 days three times"],
            "84": ["Current, was past due 30 days four times"],
            "85": ["Current, was past due 30 days five times"],
            "86": ["Current, was past due 30 days six times or more"],
            "87": ["Current, was past due 60 days"],
            "88": ["Current, was past due 90 days"],
            "89": ["Current, was past due 120 days"],
            "90": ["Current, was past due 150 days"],
            "91": ["Current, was past due 180 days or more"],
            
            # Charge-off and collections
            "93": ["Collection", "Collection account", "Collection/Charge-off"],
            "96": ["Charge-off", "Charged off as bad debt", "Charged-off as bad debt",
                  "Charge-off as bad debt", "Now paying / was a charge-off",
                  "Payment after charge off / collection"],
            "97": ["Account is in Charge-Off Status", "Seriously past due date / assigned to attorney, collection agency, or credit grantor's internal collection department"],
            
            # Bankruptcy
            "BK": ["Bankruptcy", "BankruptcyOrWageEarnerPlan", "Wage Earner Plan",
                  "Wage earner or similar plan", "Debt included in or discharged through Bankruptcy Chapter 13",
                  "Debt included in or discharged through Bankruptcy Chapter 7, 11, or 12",
                  "INCLUDED IN BANKRUPTCY", "Included in Chapter 13"],
            
            # Foreclosure and repossession
            "94": ["Foreclosure", "Foreclosure proceeding started"],
            "95": ["Current, foreclosure was started"],
            "98": ["Repossession", "Voluntary repossession", "Voluntary surrender",
                  "Now redeemed, was a repossession", "Payment after repossession"],
            
            # Paid/Closed accounts
            "13": ["Paid", "Paid satisfactorily", "Paid, zero balance", "Paid, was past due 30 days",
                  "Paid, was past due 30 days two or three times", "Paid, was past due 30 days four times",
                  "Paid, was past due 30 days five times", "Paid, was past due 30 days six times or more",
                  "Paid, was past due 60 days", "Paid, was past due 90 days", "Paid, was past due 120 days",
                  "Paid, was past due 150 days", "Paid, was past due 180 days or more",
                  "Paid, was a collection account, insurance claim or government claim or was terminated for default",
                  "Paid, was a charge-off", "Closed"],
            
            # Other statuses
            "00": ["Too New to Rate", "TooNew", "No status", "NoDataAvailable"],
            "D": ["Consumer reported as deceased"],
            "U": ["Unrated or bankruptcy", "CONTACT MEMBER FOR STATUS"],
            "X": ["Credit line closed", "Credit line closed / not paying as agreed"],
            "T": ["Account transferred to another office"],
            "L": ["Credit Grantor could not locate consumer / consumer now located",
                 "Credit grantor cannot locate consumer"],
            "P": ["Credit grantor paid by company who originally sold the merchandise"],
            "R": ["Account renewed or refinanced"],
            "S": ["Credit card lost or stolen", "LOST OR STOLEN CARD"],
            "V": ["Legally paid in full for less than the full balance"],
            "A": ["Approved but not used", "Too new to rate; Approved but not used"]
        }

        self.valid_payment_history_codes = ["OK", "U", "30", "90", "120", "150", "180", "CO", "RF", "PP", "VS"]
        # self.valid_payment_ratings = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"]
        # self.valid_terms_frequency = ["D", "P", "W", "B", "E", "M", "L", "Q", "T", "S", "Y"]
        # self.valid_special_comments = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z", "AA", "AB", "AC", "AD"]

        # self.ecoa_map = {
        #     "Individual": "1",
        #     "Joint": "2", 
        #     "Authorized User": "T",
        #     "Co-signer": "W",
        #     "Guarantor": "W",
        #     "Maker": "M",
        #     "Co-maker": "C",
        #     "Shared": "S",
        #     "Deceased": "Z",
        #     "Association": "A"
        # }


        payment_status_legend = {
        "OK": "Current",
        "U": "Unknown",
        "": "No Data Provided",
        "30": "30 Days Late",
        "60": "60 Days Late",
        "90": "90 Days Late",
        "120": "120 Days Late",
        "150": "150 Days Late",
        "180": "180 Days Late",
        "CO": "Chargeoff or Collection",
        "RF": "Repossession or Foreclosure",
        "PP": "Payment Plan",
        "VS": "Voluntary Surrender"
    }

    late_payment_legend = {
        "Late 120 days",
        "Late 90 days",
        "Late 60 days",
        "Late 30 days",
        "30 Days Late",
        "60 Days Late",
        "90 Days Late",
        "120 Days Late",
        "150 Days Late",
        "180 Days Late",
        "90 days past due",
        "Past due 30 days two times",
        "Past due 30 days three times",
        "Past due 30 days four times",
        "Past due 30 days six times or more",
        "Past due 60 days",
        "Past due 90 days",
        "Past due 120 days",
        "Past due 150 days",
        "Past due 180 days",
        "30, 60, or 90 days past due date, was past due 120 days or more",
        "At least 120 days or more than four payments past due",
        "Not more than two payments past due",
        "Not more than three payments past due",
        "Current, was past due 30 days",
        "Current, was past due 30 days two times",
        "Current, was past due 30 days three times",
        "Current, was past due 30 days four times",
        "Current, was past due 30 days five times",
        "Current, was past due 30 days six times or more",
        "Current, was past due 60 days",
        "Current, was past due 90 days",
        "Current, was past due 120 days",
        "Current, was past due 150 days",
        "Current, was past due 180 days or more",
        "Seriously past due date / assigned to attorney, collection agency, or credit grantor's internal collection department",
        "Now past due 30 days, was past due 60 days",
    }

    # def _map_payment_status(self, status: str) -> str:
    #     """Map various payment status strings to standard Metro-2 codes."""
    #     if not status:
    #         return "N/A"
            
    #     status = str(status).strip().upper()
        
    #     # First check for exact matches in the standard codes
    #     if status in self.payment_status_mappings:
    #         return status
            
    #     # Then check all synonyms
    #     for code, synonyms in self.payment_status_mappings.items():
    #         if status in [s.upper() for s in synonyms]:
    #             return code
                
    #     return "N/A"



    def _map_payment_status(self, status: str) -> str:
        """Map payment status strings to Metro-2 codes, case-insensitive."""
        if not status:
            return "N/A"
        
        status = str(status).strip().upper()
        
        # Check for exact matches first
        if status in self.payment_status_mappings:
            return status
        
        # Check all synonyms (case-insensitive)
        for code, synonyms in self.payment_status_mappings.items():
            if status in [s.upper() for s in synonyms]:
                return code
        
        return "N/A"




    def _is_valid_account_type(self, account_type: str) -> bool:
        """Check if the account type is valid by comparing against all synonyms."""
        if not account_type:
            return False
            
        account_type = str(account_type).strip()
        
        # Check if it matches any standard code directly
        if account_type in self.metro2_account_types:
            return True
            
        # Check all synonyms across all account types
        for synonyms in self.metro2_account_types.values():
            if account_type in synonyms:
                return True
                
        return False

    def _get_standard_account_type(self, account_type: str) -> str:
        """Convert various account type strings to standard Metro-2 codes."""
        if not account_type:
            return "N/A"
            
        account_type = str(account_type).strip()
        
        # First check for exact matches in the standard codes
        if account_type in self.metro2_account_types:
            return account_type
            
        # Then check all synonyms
        for code, synonyms in self.metro2_account_types.items():
            if account_type in synonyms:
                return code
                
        return "N/A"


    def _map_bureau_code_to_ecoa(self, bureau_code: str) -> str:
        """Maps bureau_code to ECOA code with fallback"""
        return self.ecoa_map.get(bureau_code.strip(), "1")  # Default to '1' if unknown
    



    # def get_field_value(self, account: Dict[str, Any], field_key: str) -> Any:
    #     """Get field value using possible field name variations."""
    #     possible_fields = self.field_mappings.get(field_key, [field_key])
    #     for field in possible_fields:
    #         if field in account:
    #             return account[field]
    #     return None



    def get_field_value(self, account: Dict[str, Any], field_key: str) -> Any:
        """Get field value using possible field name variations, including nested fields."""
        possible_fields = self.field_mappings.get(field_key, [field_key])
        
        for field in possible_fields:
            # Handle nested fields (e.g. "account_history.payment_status")
            if '.' in field:
                keys = field.split('.')
                value = account
                for key in keys:
                    if isinstance(value, dict):
                        value = value.get(key, {})
                    else:
                        value = {}
                        break
                if value != {}:
                    return value
            # Check top-level fields
            elif field in account:
                return account[field]
            
            # Special handling for accountHistories structure
            if 'accountHistories' in account and isinstance(account['accountHistories'], list) and len(account['accountHistories']) > 0:
                account_history = account['accountHistories'][0]
                if field in account_history:
                    return account_history[field]
        
        return None



    def _create_violation_base(self, account: Dict[str, Any]) -> Dict[str, Any]:
        """Create base violation dictionary with common fields."""
        violation_attribute = account.get("violation_attribute", "accountHistories")
        
        # Handle credit_bureau_id differently for inquiries
        if violation_attribute == "inquiries":
            # For inquiries, credit_bureau_id is in account_history.credit_bureau_id
            credit_bureau_id = account.get("account_history", {}).get("credit_bureau_id", "N/A")
            
            # Fallback to parsing from credit_bureau string if not found in account_history
            if credit_bureau_id == "N/A":
                bureau_name = account.get("credit_bureau", "")
                if bureau_name == "TransUnion":
                    credit_bureau_id = 1
                elif bureau_name == "Experian":
                    credit_bureau_id = 3
                elif bureau_name == "Equifax":
                    credit_bureau_id = 2
        else:
            # For other types, use direct credit_bureau_id
            credit_bureau_id = account.get("credit_bureau_id", "N/A")
        
        base = {
            "id": str(uuid.uuid4()),
            "account_number": account.get("account_number", "N/A") if violation_attribute != "inquiries" else account.get("account_history", {}).get("account_number", "N/A"),
            "creditor_name": account.get("furnisher_name", account.get("creditor_name", "N/A")),
            "credit_bureau_id": credit_bureau_id,
            "account_id": account.get("id", "N/A"),
            "violation_attribute": violation_attribute
        }
        
        if violation_attribute == "publicRecords":
            base["reference_number"] = account.get("reference_number", account.get("account_number", "N/A"))
            
        return base

    
    # def _get_first_delinquency_date(self, account: Dict[str, Any]) -> Optional[str]:
    #     """Get first delinquency date from payment history."""
    #     payment_history = account.get("payment_history", {})
    #     monthly_status = payment_history.get("MonthlyPayStatus", [])
        
    #     # Handle case where payment_history is directly the array
    #     if not monthly_status and isinstance(payment_history, list):
    #         monthly_status = payment_history
        
    #     for entry in sorted(monthly_status, key=lambda x: x.get("date", "")):
    #         status = entry.get("status", "").upper()
    #         if status not in ["C", "U", " ", ""]:  # Not current/unknown
    #             return entry.get("date")
    #     return None


    # def validate_account_type(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     account_type = self.get_field_value(account, "account_type")
    #     violation_base = self._create_violation_base(account)
        
    #     if not account_type or account_type == "N/A":
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Account Type",
    #             "compliance_issue": "Account Type Code Missing",
    #             "issue_summary": "Account type must be reported with valid Metro-2 status code",
    #             "impact_on_credit_report": "May result in incorrect account classification and improper scoring model application",
    #             "responsible_field": "account_type",
    #             "metro2_field_code": "Account Type (Base Segment, Field 9)"
    #         })
    #         violations.append(violation)
    #     elif not self._is_valid_account_type(account_type):
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Invalid Account Type",
    #             "compliance_issue": f"Account type '{account_type}' is not a valid Metro-2 code",
    #             "issue_summary": "Account type must be one of the valid Metro-2 codes (01-30, 99) or their recognized synonyms",
    #             "impact_on_credit_report": "May result in incorrect account classification",
    #             "responsible_field": "account_type",
    #             "metro2_field_code": "Account Type (Base Segment, Field 9)"
    #         })
    #         violations.append(violation)
            
    #     return violations





    def validate_account_type(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []
        account_type = self.get_field_value(account, "account_type")
        violation_base = self._create_violation_base(account)

        # 1. Missing Account Type
        if not account_type or str(account_type).strip() in ["", "N/A", "-", "--"]:
            violations.append({
                **violation_base,
                "violation_name": "Missing Account Type",
                "compliance_issue": "Account Type Code Missing",
                "issue_summary": "Account type must be reported with a valid Metro-2 status code",
                "impact_on_credit_report": "May result in incorrect account classification and improper scoring model application",
                "responsible_field": "account_type",
                "metro2_field_code": "Account Type (Base Segment, Field 9)"
            })
            return violations  # Stop further checks if missing

        # 2. Invalid Account Type
        if not self._is_valid_account_type(account_type):
            violations.append({
                **violation_base,
                "violation_name": "Invalid Account Type",
                "compliance_issue": f"Account type '{account_type}' is not a valid Metro-2 code",
                "issue_summary": "Account type must be a valid Metro-2 code (01-30, 99) or recognized synonym",
                "impact_on_credit_report": "May result in incorrect account classification and scoring",
                "responsible_field": "account_type",
                "metro2_field_code": "Account Type (Base Segment, Field 9)"
            })

        return violations






    # def validate_date_opened(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     # date_opened = self.get_field_value(account, "date_opened")
    #     date_opened = self.get_field_value(account, "date_opened")
    #     violation_base = self._create_violation_base(account)

    #     if not date_opened or date_opened == "N/A":
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Date Opened",
    #             "compliance_issue": "Date Opened is Missing",
    #             "issue_summary": "The date opened field is missing",
    #             "impact_on_credit_report": "May affect credit history length calculation",
    #             "responsible_field": "date_opened",
    #             "metro2_field_code": "Date Opened (Base Segment, Field 10)"
    #         })
    #         violations.append(violation)
    #     else:
    #         try:
    #             # Convert date string to datetime object
    #             if isinstance(date_opened, str):
    #                 date_str = date_opened.split('T')[0] if 'T' in date_opened else date_opened
    #                 opened_date = datetime.strptime(date_str, '%Y-%m-%d')
    #             else:
    #                 raise ValueError("Date opened must be a string")

    #             current_date = datetime.now()

    #             # Check future date
    #             if opened_date > current_date:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Future Date Opened",
    #                     "compliance_issue": "Date Opened is in the Future",
    #                     "issue_summary": "The date opened cannot be a future date",
    #                     "impact_on_credit_report": "May affect credit history accuracy",
    #                     "responsible_field": "date_opened",
    #                     "metro2_field_code": "Date Opened (Base Segment, Field 10)"
    #                 })
    #                 violations.append(violation)

    #             # Check if opened after closed
    #             closed_date = account.get("closed_date")
    #             if closed_date and closed_date != "N/A":
    #                 try:
    #                     closed_str = closed_date.split('T')[0] if 'T' in closed_date else closed_date
    #                     closed_dt = datetime.strptime(closed_str, '%Y-%m-%d')
    #                     if opened_date > closed_dt:
    #                         violation = violation_base.copy()
    #                         violation.update({
    #                             "violation_name": "Invalid Date Sequence",
    #                             "compliance_issue": "Date Opened After Date Closed",
    #                             "issue_summary": "The date opened cannot be after the account was closed",
    #                             "impact_on_credit_report": "Illogical date sequence can cause credit scoring issues",
    #                             "responsible_field": "date_opened",
    #                             "metro2_field_code": "Date Opened (Base Segment, Field 10)"
    #                         })
    #                         violations.append(violation)
    #                 except (ValueError, AttributeError):
    #                     pass

    #             # Check if date opened before consumer's date of birth
    #             consumer_dob = account.get("consumer_date_of_birth")
    #             if consumer_dob and consumer_dob != "N/A":
    #                 try:
    #                     dob_str = consumer_dob.split('T')[0] if 'T' in consumer_dob else consumer_dob
    #                     dob_dt = datetime.strptime(dob_str, '%Y-%m-%d')
    #                     if opened_date < dob_dt:
    #                         violation = violation_base.copy()
    #                         violation.update({
    #                             "violation_name": "Date Opened Before Date of Birth",
    #                             "compliance_issue": "Account opened before consumer's birth date",
    #                             "issue_summary": "The date opened cannot be before consumer's date of birth",
    #                             "impact_on_credit_report": "Indicates a major error in reporting, possibly identity theft",
    #                             "responsible_field": "date_opened",
    #                             "metro2_field_code": "Date Opened (Base Segment, Field 10)"
    #                         })
    #                         violations.append(violation)
    #                 except (ValueError, AttributeError):
    #                     pass

    #             # Check if date opened after first delinquency
    #             date_of_first_delinquency = account.get("date_of_first_delinquency")
    #             if date_of_first_delinquency and date_of_first_delinquency != "N/A":
    #                 try:
    #                     delinq_str = date_of_first_delinquency.split('T')[0] if 'T' in date_of_first_delinquency else date_of_first_delinquency
    #                     delinq_dt = datetime.strptime(delinq_str, '%Y-%m-%d')
    #                     if opened_date > delinq_dt:
    #                         violation = violation_base.copy()
    #                         violation.update({
    #                             "violation_name": "Date Opened After First Delinquency",
    #                             "compliance_issue": "Account opened after first delinquency date",
    #                             "issue_summary": "The date opened cannot be after the first delinquency",
    #                             "impact_on_credit_report": "Can affect credit score calculations and payment history accuracy",
    #                             "responsible_field": "date_opened",
    #                             "metro2_field_code": "Date Opened (Base Segment, Field 10)"
    #                         })
    #                         violations.append(violation)
    #                 except (ValueError, AttributeError):
    #                     pass

    #         except (ValueError, AttributeError) as e:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Invalid Date Format",
    #                 "compliance_issue": "Invalid Date Opened Format",
    #                 "issue_summary": "The date opened is not in a valid format",
    #                 "impact_on_credit_report": "May cause data processing errors",
    #                 "responsible_field": "date_opened",
    #                 "metro2_field_code": "Date Opened (Base Segment, Field 10)"
    #             })
    #             violations.append(violation)

    #     return violations





    def validate_date_opened(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []
        date_opened = self.get_field_value(account, "date_opened")
        violation_base = self._create_violation_base(account)
        
        # Helper function for date parsing
        def parse_date(date_str: Any) -> Optional[datetime]:
            if not date_str or date_str in ["N/A", "--", "-", ""]:
                return None
            try:
                if isinstance(date_str, str):
                    clean_str = date_str.split('T')[0] if 'T' in date_str else str(date_str)
                    return datetime.strptime(clean_str, '%Y-%m-%d')
                return datetime.fromisoformat(str(date_str))
            except (ValueError, TypeError):
                return None

        # 1. Missing Date Check
        if not date_opened or str(date_opened).strip() in ["", "N/A", "--", "-"]:
            violations.append({
                **violation_base,
                "violation_name": "Missing Date Opened",
                "compliance_issue": "Required Field Missing",
                "issue_summary": "Date opened is required for all accounts",
                "impact_on_credit_report": "Prevents accurate age of account calculations",
                "responsible_field": "date_opened",
                "metro2_field_code": "Date Opened (Base Segment, Field 10)"
            })
            return violations  # Critical failure
        
        # 2. Date Format Validation
        opened_dt = parse_date(date_opened)
        if not opened_dt:
            violations.append({
                **violation_base,
                "violation_name": "Invalid Date Format",
                "compliance_issue": "Unparseable Date Format",
                "issue_summary": "Date opened must be in YYYY-MM-DD format",
                "impact_on_credit_report": "Causes data processing failures in credit systems",
                "responsible_field": "date_opened",
                "metro2_field_code": "Date Opened (Base Segment, Field 10)"
            })
            return violations  # Invalid format blocks further checks
        
        current_dt = datetime.now()
        
        # 3. Future Date Check
        if opened_dt > current_dt:
            violations.append({
                **violation_base,
                "violation_name": "Future Date Opened",
                "compliance_issue": "Temporal Impossibility",
                "issue_summary": "Date opened cannot be in the future",
                "impact_on_credit_report": "Triggers fraud alerts in scoring models",
                "responsible_field": "date_opened",
                "metro2_field_code": "Date Opened (Base Segment, Field 10)"
            })
        
        # 4. Closed Date Consistency
        closed_dt = parse_date(account.get("closed_date"))
        if closed_dt and opened_dt > closed_dt:
            violations.append({
                **violation_base,
                "violation_name": "Invalid Date Sequence",
                "compliance_issue": "Opened After Closure",
                "issue_summary": "Account cannot open after being closed",
                "impact_on_credit_report": "Makes account status history unreadable",
                "responsible_field": "date_opened",
                "metro2_field_code": "Date Opened (Base Segment, Field 10)"
            })
        
        # 5. Date of Birth Check
        dob_dt = parse_date(account.get("dob"))
        if dob_dt and opened_dt < dob_dt:
            violations.append({
                **violation_base,
                "violation_name": "Impossible Account Age",
                "compliance_issue": "Opened Before Birth",
                "issue_summary": "Account opened before consumer's date of birth",
                "impact_on_credit_report": "Indicates potential identity theft",
                "responsible_field": "date_opened",
                "metro2_field_code": "Date Opened (Base Segment, Field 10)"
            })
        
        # 6. Delinquency Sequence Check
        first_delinq_dt = parse_date(account.get("date_of_first_delinquency"))
        if first_delinq_dt and opened_dt > first_delinq_dt:
            violations.append({
                **violation_base,
                "violation_name": "Illogical Delinquency",
                "compliance_issue": "Delinquency Before Opening",
                "issue_summary": "First delinquency predates account opening",
                "impact_on_credit_report": "Distorts payment history analysis",
                "responsible_field": "date_opened",
                "metro2_field_code": "Date Opened (Base Segment, Field 10)"
            })
        
        return violations

    




    # def validate_credit_limit(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     credit_limit = self.get_field_value(account, "credit_limit")
    #     current_balance = account.get("balance", "N/A")
    #     highest_credit = self.get_field_value(account, "high_credit")
    #     account_type = self.get_field_value(account, "account_type")
    #     violation_base = self._create_violation_base(account)
        
    #     # Check if credit limit is required for this account type
    #     revolving_types = ["02", "03", "05", "07", "13", "Credit Card", "Line of Credit", 
    #                       "Home Equity Line of Credit (HELOC)", "Business Credit Card", "Revolving Account"]
        
    #     if account_type in revolving_types and (credit_limit is None or credit_limit == "N/A"):
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Credit Limit",
    #             "compliance_issue": "Credit Limit is Missing",
    #             "issue_summary": "Credit limit field is missing for a revolving account, leading to incomplete Metro-2 record",
    #             "impact_on_credit_report": "May cause incomplete or inaccurate credit report",
    #             "responsible_field": "credit_limit",
    #             "metro2_field_code": "Credit Limit (Base Segment, Field 11)"
    #         })
    #         violations.append(violation)
    #     elif credit_limit not in (None, "N/A"):
    #         try:
    #             credit_limit = float(str(credit_limit).strip())
    #             if credit_limit == 0:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Zero Credit Limit",
    #                     "compliance_issue": "Credit Limit Reported as $0",
    #                     "issue_summary": "Credit limit incorrectly reported as zero",
    #                     "impact_on_credit_report": "Incorrect utilization calculations can lower credit scores",
    #                     "responsible_field": "credit_limit",
    #                     "metro2_field_code": "Credit Limit (Base Segment, Field 11)"
    #                 })
    #                 violations.append(violation)
                
    #             # Check against high balance
    #             if highest_credit not in (None, "N/A"):
    #                 try:
    #                     highest_credit = float(str(highest_credit).strip())
    #                     if credit_limit < highest_credit:
    #                         violation = violation_base.copy()
    #                         violation.update({
    #                             "violation_name": "Invalid Credit Limit",
    #                             "compliance_issue": "Credit Limit Less Than Highest Balance",
    #                             "issue_summary": "Credit limit should not be less than the highest balance",
    #                             "impact_on_credit_report": "May lead to inaccurate credit scoring due to data inconsistency",
    #                             "responsible_field": "credit_limit",
    #                             "metro2_field_code": "Credit Limit (Base Segment, Field 11)"
    #                         })
    #                         violations.append(violation)
    #                 except (ValueError, TypeError):
    #                     pass
                
    #             # Check against current balance for revolving accounts
    #             if account_type in revolving_types and current_balance not in (None, "N/A"):
    #                 try:
    #                     current_balance = float(str(current_balance).strip())
    #                     if current_balance > credit_limit:
    #                         violation = violation_base.copy()
    #                         violation.update({
    #                             "violation_name": "Balance Exceeds Credit Limit",
    #                             "compliance_issue": "Current Balance Exceeds Credit Limit",
    #                             "issue_summary": "The current balance should not exceed the credit limit for revolving accounts",
    #                             "impact_on_credit_report": "Can overstate a consumer's credit utilization, lowering their score",
    #                             "responsible_field": "credit_limit",
    #                             "metro2_field_code": "Credit Limit (Base Segment, Field 11)"
    #                         })
    #                         violations.append(violation)
    #                 except (ValueError, TypeError):
    #                     pass
                
    #         except (ValueError, TypeError):
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Invalid Credit Limit Format",
    #                 "compliance_issue": "Credit Limit Not Numeric",
    #                 "issue_summary": "Credit limit must be a numeric value",
    #                 "impact_on_credit_report": "May cause calculation errors in credit scoring",
    #                 "responsible_field": "credit_limit",
    #                 "metro2_field_code": "Credit Limit (Base Segment, Field 11)"
    #             })
    #             violations.append(violation)
        
    #     return violations






    def validate_credit_limit(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []
        credit_limit = self.get_field_value(account, "credit_limit")
        current_balance = account.get("balance", "N/A")
        highest_credit = self.get_field_value(account, "high_credit")
        account_type = self.get_field_value(account, "account_type")
        violation_base = self._create_violation_base(account)
        
        revolving_types = [
            "02", "03", "05", "07", "13", "Credit Card", "Line of Credit", 
            "Home Equity Line of Credit (HELOC)", "Business Credit Card", "Revolving Account"
        ]
        
        # 1. Missing Credit Limit Check
        if account_type in revolving_types and credit_limit in (None, "N/A", "", "-", "--"):
            violations.append({
                **violation_base,
                "violation_name": "Missing Credit Limit",
                "compliance_issue": "Credit Limit is Missing",
                "issue_summary": "Revolving account missing required credit limit",
                "impact_on_credit_report": "Prevents accurate credit utilization calculations",
                "responsible_field": "credit_limit",
                "metro2_field_code": "Credit Limit (Base Segment, Field 11)"
            })
            return violations  # Critical failure, stop checks
        
        # Proceed only if credit_limit exists
        if credit_limit not in (None, "N/A", "", "--", "-"):
            # 2. Numeric Validation
            try:
                clean_cl = int(str(credit_limit)
                                .replace('$', '').replace(',', '').strip())
            except (ValueError, TypeError):
                violations.append({
                    **violation_base,
                    "violation_name": "Invalid Credit Limit Format",
                    "compliance_issue": "Non-Numeric Value in Credit Limit",
                    "issue_summary": "Credit limit contains non-numeric characters",
                    "impact_on_credit_report": "Renders utilization calculations impossible",
                    "responsible_field": "credit_limit",
                    "metro2_field_code": "Credit Limit (Base Segment, Field 11)"
                })
                return violations  # Invalid format blocks further checks
            
            # 3. Zero Value Check
            if clean_cl == 0:
                violations.append({
                    **violation_base,
                    "violation_name": "Zero Credit Limit",
                    "compliance_issue": "$0 Credit Limit Reported",
                    "issue_summary": "Revolving account shows $0 credit limit",
                    "impact_on_credit_report": "Artificially inflates credit utilization",
                    "responsible_field": "credit_limit",
                    "metro2_field_code": "Credit Limit (Base Segment, Field 11)"
                })
            
            # 4. Historical Balance Check
            if highest_credit not in (None, "N/A", "", "--", "-"):
                try:
                    clean_hc = int(str(highest_credit)
                                    .replace('$', '').replace(',', '').strip())
                    if clean_cl < clean_hc:
                        violations.append({
                            **violation_base,
                            "violation_name": "Credit Limit is less than Highest Balance",
                            "compliance_issue": "Credit Limit < Highest Balance",
                            "issue_summary": "Credit limit cannot be less than historical high balance",
                            "impact_on_credit_report": "Indicates possible data corruption",
                            "responsible_field": "credit_limit",
                            "metro2_field_code": "Credit Limit (Base Segment, Field 11)"
                        })
                except (ValueError, TypeError):
                    pass  # Ignore invalid high credit values
            
            # 5. Current Balance Check
            if account_type in revolving_types and current_balance not in (None, "N/A", "--", "", "-"):
                try:
                    clean_cb = int(str(current_balance)
                                    .replace('$', '').replace(',', '').strip())
                    if clean_cb > clean_cl:
                        violations.append({
                            **violation_base,
                            "violation_name": "Balance Exceeds Limit",
                            "compliance_issue": "Current Balance > Credit Limit",
                            "issue_summary": "Revolving balance exceeds reported credit limit",
                            "impact_on_credit_report": "Triggers over-limit alerts in scoring models",
                            "responsible_field": "credit_limit",
                            "metro2_field_code": "Credit Limit (Base Segment, Field 11)"
                        })
                except (ValueError, TypeError):
                    pass  # Ignore invalid balance values
        
        return violations







    

    # def validate_payment_history(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     payment_history = account.get("payment_history_profile", "N/A")
    #     payment_status = self.get_field_value(account, "payment_status")
    #     violation_base = self._create_violation_base(account)
        
    #     if payment_history == "N/A":
    #         if account.get("late_dates"):
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Missing Payment History",
    #                 "compliance_issue": "Payment History Profile Missing",
    #                 "issue_summary": "Late payments reported without payment history profile",
    #                 "impact_on_credit_report": "Can result in incorrect late payment reporting and improper score impact",
    #                 "responsible_field": "payment_history_profile",
    #                 "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #             })
    #             violations.append(violation)
    #     else:
    #         invalid_codes = [code for code in str(payment_history) if code not in self.valid_payment_history_codes]
    #         if invalid_codes:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Invalid Payment History Codes",
    #                 "compliance_issue": f"Invalid payment history codes found: {', '.join(invalid_codes)}",
    #                 "issue_summary": "Payment history must use valid Metro-2 codes",
    #                 "impact_on_credit_report": "May result in incorrect payment history reporting",
    #                 "responsible_field": "payment_history_profile",
    #                 "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #             })
    #             violations.append(violation)
            
    #         # Check if payment history matches payment status
    #         if payment_status != "N/A" and len(payment_history) > 0:
    #             current_status = payment_history[0]
    #             if payment_status in ["11", "Current"] and current_status in ["2", "3", "4", "5", "6", "7", "8", "9"]:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Inconsistent Payment Data",
    #                     "compliance_issue": "Current Account Reported with Past Due History",
    #                     "issue_summary": "Payment history profile does not match payment status",
    #                     "impact_on_credit_report": "Inconsistent payment reporting can affect credit score calculations",
    #                     "responsible_field": "payment_history_profile",
    #                     "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                 })
    #                 violations.append(violation)
        
    #     return violations





    def validate_payment_history(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []
        payment_history_data = account.get("payment_history", {})
        payment_status_list = payment_history_data.get("MonthlyPayStatus", [])
        violation_base = self._create_violation_base(account)

        # Normalize payment statuses
        payment_history = {}
        for entry in payment_status_list:
            date = entry.get("date")
            raw_status = (entry.get("status") or "").strip()

            # Normalization rules
            if raw_status == "C":
                status = "OK"
            elif raw_status in ["--", "-", "", " "]:
                status = ""  # Treat as missing
            else:
                status = raw_status

            if date:
                payment_history[date] = status

        # Define sets
        late_status_codes = {"30", "60", "90", "120", "150", "180"}
        valid_status_codes = {"OK", "U", ""}.union(late_status_codes)
        invalid_status_codes = {"CO", "RF", "PP", "VS"}

        # Detect late indicators
        late_dates = [date for date, status in payment_history.items() if status in late_status_codes]

        # Fallback check for delinquencies in top-level fields
        if not late_dates:
            payment_status_text = (account.get("payment_status") or "").lower()
            account_status_text = (account.get("account_status") or "").lower()
            if any(kw in payment_status_text for kw in ["30", "60", "90", "120", "150", "180", "past due"]):
                late_dates.append("from_payment_status")

        # ❗Check 1: Missing or blank payment history with delinquencies detected
        if (not payment_history or all(status == "" for status in payment_history.values())) and late_dates:
            violations.append({
                **violation_base,
                "violation_name": "Missing Payment History",
                "compliance_issue": "Missing MonthlyPayStatus with Late Indicators Present",
                "issue_summary": "Account reports delinquencies but has empty or missing MonthlyPayStatus",
                "impact_on_credit_report": "May lead to inaccurate credit scoring or reporting",
                "responsible_field": "payment_history.MonthlyPayStatus",
                "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
            })
            return violations  # Stop further checks

        # Check 2: Invalid status codes
        invalid_codes = [status for status in payment_history.values() 
                        if status not in valid_status_codes and status not in invalid_status_codes]
        if invalid_codes:
            violations.append({
                **violation_base,
                "violation_name": "Invalid Payment History Codes",
                "compliance_issue": f"Unrecognized codes in MonthlyPayStatus: {', '.join(set(invalid_codes))}",
                "issue_summary": "Non-standard codes used in payment history",
                "impact_on_credit_report": "May cause misinterpretation by lenders and scoring models",
                "responsible_field": "payment_history.MonthlyPayStatus",
                "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
            })

        # Check 3: Contradictory recent status
        if payment_history:
            sorted_months = sorted(payment_history.keys(), reverse=True)
            most_recent_status = payment_history.get(sorted_months[0], "")
            if most_recent_status == "OK" and any(s in late_status_codes for s in payment_history.values()):
                violations.append({
                    **violation_base,
                    "violation_name": "Inconsistent Payment History",
                    "compliance_issue": "Recent OK Status with Past Delinquencies",
                    "issue_summary": "Current status shows OK but historical data contains late payments",
                    "impact_on_credit_report": "Could mask true repayment behavior during credit evaluation",
                    "responsible_field": "payment_history.MonthlyPayStatus",
                    "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
                })

        return violations







    # def validate_terms_duration(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     terms_duration = account.get("terms_duration", "N/A")
    #     account_type = self.get_field_value(account, "account_type")
    #     violation_base = self._create_violation_base(account)
        
    #     installment_types = ["01", "09", "10", "11", "16", "17", "18", "23", "27", "29", "30",
    #                        "Auto Loan (Secured)", "Student Loan", "Mortgage", "Installment Loan",
    #                        "Debt Consolidation", "Government Secured Loan", "Government Unsecured Loan",
    #                        "Secured Loan", "Timeshare Loan", "Appliance/Furniture Loan", "Recreational Vehicle Loan"]
        
    #     if terms_duration == "N/A" and account_type in installment_types:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Terms Duration",
    #             "compliance_issue": "Terms Duration Missing for Installment Account",
    #             "issue_summary": "Installment accounts must report terms duration",
    #             "impact_on_credit_report": "May affect credit score calculations by making loan appear open-ended",
    #             "responsible_field": "terms_duration",
    #             "metro2_field_code": "Terms Duration (Base Segment, Field 13)"
    #         })
    #         violations.append(violation)
    #     elif terms_duration != "N/A":
    #         try:
    #             duration = int(terms_duration)
    #             if duration == 0 and account_type in installment_types:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Invalid Terms Duration",
    #                     "compliance_issue": "Terms Duration Set to 0 for Installment Account",
    #                     "issue_summary": "Installment accounts cannot have zero terms duration",
    #                     "impact_on_credit_report": "May impact credit score calculations by making loan appear closed",
    #                     "responsible_field": "terms_duration",
    #                     "metro2_field_code": "Terms Duration (Base Segment, Field 13)"
    #                 })
    #                 violations.append(violation)
                
    #             # Check for excessive terms duration that exceeds normal loan terms
    #             if account_type in ["10", "Mortgage"] and duration > 400:  # 30+ years in months
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Excessive Terms Duration",
    #                     "compliance_issue": "Terms Duration Exceeds Maximum Allowed",
    #                     "issue_summary": "Mortgage terms duration exceeds reasonable limits",
    #                     "impact_on_credit_report": "Raises concerns during underwriting and loan approval",
    #                     "responsible_field": "terms_duration",
    #                     "metro2_field_code": "Terms Duration (Base Segment, Field 13)"
    #                 })
    #                 violations.append(violation)
    #             elif account_type in ["01", "30", "Auto Loan (Secured)", "Recreational Vehicle Loan"] and duration > 96:  # 8 years in months
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Excessive Terms Duration",
    #                     "compliance_issue": "Terms Duration Exceeds Maximum Allowed",
    #                     "issue_summary": "Auto loan terms duration exceeds reasonable limits",
    #                     "impact_on_credit_report": "Raises concerns during underwriting and loan approval",
    #                     "responsible_field": "terms_duration",
    #                     "metro2_field_code": "Terms Duration (Base Segment, Field 13)"
    #                 })
    #                 violations.append(violation)
    #             elif account_type in ["09", "Student Loan"] and duration > 300:  # 25 years in months
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Excessive Terms Duration",
    #                     "compliance_issue": "Terms Duration Exceeds Maximum Allowed",
    #                     "issue_summary": "Student loan terms duration exceeds reasonable limits",
    #                     "impact_on_credit_report": "Raises concerns during underwriting and loan approval",
    #                     "responsible_field": "terms_duration",
    #                     "metro2_field_code": "Terms Duration (Base Segment, Field 13)"
    #                 })
    #                 violations.append(violation)
    #         except ValueError:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Invalid Terms Duration Format",
    #                 "compliance_issue": "Terms Duration Not Numeric",
    #                 "issue_summary": "Terms duration must be a numeric value",
    #                 "impact_on_credit_report": "May cause calculation errors in credit scoring",
    #                 "responsible_field": "terms_duration",
    #                 "metro2_field_code": "Terms Duration (Base Segment, Field 13)"
    #             })
    #             violations.append(violation)
                
    #         # Check if terms duration is reported for an open or revolving account
    #         if account_type in ["12", "13", "Open Account", "Revolving Account"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Incorrect Terms Duration",
    #                 "compliance_issue": "Terms Duration Reported for Open/Revolving Account",
    #                 "issue_summary": "Open/Revolving accounts should not have terms duration",
    #                 "impact_on_credit_report": "Incorrectly indicates a fixed-term loan",
    #                 "responsible_field": "terms_duration",
    #                 "metro2_field_code": "Terms Duration (Base Segment, Field 13)"
    #             })
    #             violations.append(violation)
            
    #     return violations




    def validate_terms_duration(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []
        terms_duration = account.get("number_of_months", "N/A")
        account_type = self.get_field_value(account, "account_type")
        violation_base = self._create_violation_base(account)

        installment_types = [
            "01", "09", "10", "11", "16", "17", "18", "23", "27", "29", "30",
            "Auto Loan (Secured)", "Student Loan", "Mortgage", "Installment Loan",
            "Debt Consolidation", "Government Secured Loan", "Government Unsecured Loan",
            "Secured Loan", "Timeshare Loan", "Appliance/Furniture Loan", "Recreational Vehicle Loan"
        ]
        revolving_or_open_types = ["12", "13", "Open Account", "Revolving Account"]

        # 1. Missing terms duration
        if terms_duration in ["N/A", "-", "—", None, ""] and account_type in installment_types:
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Missing Terms Duration",
                "compliance_issue": "Terms Duration Missing for Installment Account",
                "issue_summary": "Installment accounts must report terms duration",
                "impact_on_credit_report": "May affect credit score calculations by making loan appear open-ended",
                "responsible_field": "terms_duration",
                "metro2_field_code": "Terms Duration (Base Segment, Field 13)"
            })
            violations.append(violation)
            return violations  # Stop further checks if missing

        # 2. Validate numeric value
        try:
            duration = int(terms_duration)
        except (TypeError, ValueError):
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Invalid Terms Duration Format",
                "compliance_issue": "Terms Duration Not Numeric",
                "issue_summary": "Terms duration must be a numeric value",
                "impact_on_credit_report": "May cause calculation errors in credit scoring",
                "responsible_field": "terms_duration",
                "metro2_field_code": "Terms Duration (Base Segment, Field 13)"
            })
            violations.append(violation)
            return violations  # Stop if format is invalid

        # 3. Zero terms duration
        if duration == 0 and account_type in installment_types:
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Invalid Terms Duration",
                "compliance_issue": "Terms Duration Set to 0 for Installment Account",
                "issue_summary": "Installment accounts cannot have zero terms duration",
                "impact_on_credit_report": "May impact credit score calculations by making loan appear closed",
                "responsible_field": "terms_duration",
                "metro2_field_code": "Terms Duration (Base Segment, Field 13)"
            })
            violations.append(violation)

        # 4. Excessive terms duration check
        if account_type in ["10", "Mortgage"] and duration > 400:
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Excessive Terms Duration",
                "compliance_issue": "Terms Duration Exceeds Maximum for Mortgage",
                "issue_summary": "Mortgage terms duration exceeds reasonable limits (400+ months)",
                "impact_on_credit_report": "Raises concerns during underwriting and credit modeling",
                "responsible_field": "terms_duration",
                "metro2_field_code": "Terms Duration (Base Segment, Field 13)"
            })
            violations.append(violation)
        elif account_type in ["01", "30", "Auto Loan (Secured)", "Recreational Vehicle Loan"] and duration > 96:
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Excessive Terms Duration",
                "compliance_issue": "Terms Duration Exceeds Maximum for Auto/Vehicle Loan",
                "issue_summary": "Loan term exceeds industry norms for auto or vehicle loans (96+ months)",
                "impact_on_credit_report": "May signal data entry errors or misclassification",
                "responsible_field": "terms_duration",
                "metro2_field_code": "Terms Duration (Base Segment, Field 13)"
            })
            violations.append(violation)
        elif account_type in ["09", "Student Loan"] and duration > 300:
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Excessive Terms Duration",
                "compliance_issue": "Terms Duration Exceeds Maximum for Student Loan",
                "issue_summary": "Student loan term exceeds typical repayment periods (25 years+)",
                "impact_on_credit_report": "Raises red flags during credit evaluation",
                "responsible_field": "terms_duration",
                "metro2_field_code": "Terms Duration (Base Segment, Field 13)"
            })
            violations.append(violation)

        # 5. Improper terms duration for revolving/open accounts
        if account_type in revolving_or_open_types:
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Incorrect Terms Duration",
                "compliance_issue": "Terms Duration Reported for Open/Revolving Account",
                "issue_summary": "Open or revolving accounts should not report a fixed term duration",
                "impact_on_credit_report": "May cause misinterpretation of credit obligations",
                "responsible_field": "terms_duration",
                "metro2_field_code": "Terms Duration (Base Segment, Field 13)"
            })
            violations.append(violation)

        return violations






    # def validate_scheduled_payment(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     scheduled_payment = account.get("monthly_payment", "N/A")
    #     account_type = self.get_field_value(account, "account_type")
    #     current_balance = account.get("balance", "N/A")
    #     terms_duration = account.get("terms_duration", "N/A")
    #     violation_base = self._create_violation_base(account)
        
    #     installment_types = ["01", "09", "10", "11", "16", "17", "18", "23", "27", "29", "30",
    #                        "Auto Loan (Secured)", "Student Loan", "Mortgage", "Installment Loan",
    #                        "Debt Consolidation", "Government Secured Loan", "Government Unsecured Loan",
    #                        "Secured Loan", "Timeshare Loan", "Appliance/Furniture Loan", "Recreational Vehicle Loan"]
        
    #     if scheduled_payment == "N/A" and account_type in installment_types:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Scheduled Payment",
    #             "compliance_issue": "Scheduled Monthly Payment Missing",
    #             "issue_summary": "Installment accounts must report scheduled monthly payment",
    #             "impact_on_credit_report": "May affect debt-to-income calculations and credit decisions",
    #             "responsible_field": "monthly_payment",
    #             "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
    #         })
    #         violations.append(violation)
    #     elif scheduled_payment != "N/A":
    #         try:
    #             payment = float(scheduled_payment)
    #             if payment == 0 and account_type in installment_types:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Invalid Scheduled Payment",
    #                     "compliance_issue": "Scheduled Payment Amount is $0",
    #                     "issue_summary": "Installment accounts should not have zero scheduled payment",
    #                     "impact_on_credit_report": "May impact credit scoring and lending decisions",
    #                     "responsible_field": "monthly_payment",
    #                     "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
    #                 })
    #                 violations.append(violation)
                
    #             # Check for reasonability of payment against balance
    #             if current_balance != "N/A" and terms_duration != "N/A":
    #                 try:
    #                     balance = float(current_balance)
    #                     duration = int(terms_duration)
                        
    #                     if duration > 0 and balance > 0 and payment > 0:
    #                         # Simple amortization check (very basic, doesn't account for interest)
    #                         estimated_payment = balance / duration
                            
    #                         # Allow for reasonable difference (200% higher to account for interest)
    #                         if payment > estimated_payment * 3:
    #                             violation = violation_base.copy()
    #                             violation.update({
    #                                 "violation_name": "Excessive Scheduled Payment",
    #                                 "compliance_issue": "Scheduled Payment Amount Exceeds Expected Value",
    #                                 "issue_summary": "The scheduled payment appears too high relative to balance and term",
    #                                 "impact_on_credit_report": "May artificially increase monthly obligations, misleading credit evaluation",
    #                                 "responsible_field": "monthly_payment",
    #                                 "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
    #                             })
    #                             violations.append(violation)
    #                         elif payment < estimated_payment * 0.5 and account_type != "10" and account_type != "Mortgage":
    #                             violation = violation_base.copy()
    #                             violation.update({
    #                                 "violation_name": "Insufficient Scheduled Payment",
    #                                 "compliance_issue": "Scheduled Payment Amount Below Expected Value",
    #                                 "issue_summary": "The scheduled payment appears too low to amortize the loan in the reported term",
    #                                 "impact_on_credit_report": "May artificially decrease monthly obligations, misleading credit evaluation",
    #                                 "responsible_field": "monthly_payment",
    #                                 "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
    #                             })
    #                             violations.append(violation)
    #                 except (ValueError, ZeroDivisionError):
    #                     pass
                
    #             # Check for reported payment on closed accounts
    #             closed_date = account.get("closed_date")
    #             if closed_date and closed_date != "N/A" and payment > 0:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Payment on Closed Account",
    #                     "compliance_issue": "Scheduled Payment Reported for Closed Account",
    #                     "issue_summary": "Closed accounts should not report ongoing scheduled payments",
    #                     "impact_on_credit_report": "Incorrectly implies ongoing payment obligations on a closed account",
    #                     "responsible_field": "monthly_payment",
    #                     "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
    #                 })
    #                 violations.append(violation)
                
    #         except ValueError:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Invalid Scheduled Payment Format",
    #                 "compliance_issue": "Scheduled Payment Not Numeric",
    #                 "issue_summary": "Scheduled monthly payment must be a numeric value",
    #                 "impact_on_credit_report": "May cause calculation errors in credit scoring",
    #                 "responsible_field": "monthly_payment",
    #                 "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
    #             })
    #             violations.append(violation)
            
    #     return violations





    def validate_scheduled_payment(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []
        scheduled_payment = account.get("monthly_payment", "N/A")
        account_type = self.get_field_value(account, "account_type")
        current_balance = account.get("balance", "N/A")
        terms_duration = account.get("terms_duration", "N/A")
        violation_base = self._create_violation_base(account)

        installment_types = [
            "01", "09", "10", "11", "16", "17", "18", "23", "27", "29", "30",
            "Auto Loan (Secured)", "Student Loan", "Mortgage", "Installment Loan",
            "Debt Consolidation", "Government Secured Loan", "Government Unsecured Loan",
            "Secured Loan", "Timeshare Loan", "Appliance/Furniture Loan", "Recreational Vehicle Loan"
        ]

        # 1. Check for missing scheduled payment
        if scheduled_payment in ["N/A", "-", "—", None, "--", ""] and account_type in installment_types:
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Missing Scheduled Payment",
                "compliance_issue": "Scheduled Monthly Payment Missing",
                "issue_summary": "Installment accounts must report scheduled monthly payment",
                "impact_on_credit_report": "May affect debt-to-income calculations and credit decisions",
                "responsible_field": "monthly_payment",
                "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
            })
            violations.append(violation)
            return violations  # Stop further checks if missing

        # 2. Check if scheduled payment is numeric
        try:
            payment = int(scheduled_payment)
        except (TypeError, ValueError):
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Invalid Scheduled Payment Format",
                "compliance_issue": "Scheduled Payment Not Numeric",
                "issue_summary": "Scheduled monthly payment must be a numeric value",
                "impact_on_credit_report": "May cause processing errors in credit analysis",
                "responsible_field": "monthly_payment",
                "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
            })
            violations.append(violation)
            return violations  # Stop further checks if format is invalid

        # 3. Check if scheduled payment is zero for installment types
        if payment == 0 and account_type in installment_types:
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Zero Scheduled Payment",
                "compliance_issue": "Scheduled Payment Amount is $0",
                "issue_summary": "Installment accounts should not have zero scheduled payment",
                "impact_on_credit_report": "May impact credit scoring and lending decisions",
                "responsible_field": "monthly_payment",
                "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
            })
            violations.append(violation)

        # 4. Reasonability check: compare payment vs balance/term
        if current_balance not in ["N/A", "-", "—", None, ""] and terms_duration not in ["N/A", "-", "—", None, ""]:
            try:
                balance = int(current_balance)
                duration = int(terms_duration)

                if duration > 0 and balance > 0 and payment > 0:
                    estimated_payment = balance / duration
                    if payment > estimated_payment * 2:  # Allowing 200% margin for interest
                        violation = violation_base.copy()
                        violation.update({
                            "violation_name": "Unreasonably High Scheduled Payment",
                            "compliance_issue": "Scheduled Payment Too High vs. Term",
                            "issue_summary": "The scheduled payment appears unreasonably high for the term and balance",
                            "impact_on_credit_report": "May indicate incorrect reporting of payment or term",
                            "responsible_field": "monthly_payment",
                            "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
                        })
                        violations.append(violation)
            except (TypeError, ValueError):
                pass  # Skip if balance or term are invalid

        return violations







    def validate_current_balance(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []
        current_balance = account.get("current_balance")
        account_status = account.get("account_status")
        credit_limit = account.get("credit_limit", "N/A")
        closed_date = account.get("closed_date")
        account_type = self.get_field_value(account, "account_type")
        violation_base = self._create_violation_base(account)

        # 1. Check for missing values
        if current_balance in ["N/A", "-", "—", None, ""]:
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Missing Current Balance",
                "compliance_issue": "Current Balance is Missing",
                "issue_summary": "Current balance must be reported",
                "impact_on_credit_report": "Causes incomplete credit reporting, affecting credit score calculations",
                "responsible_field": "balance",
                "metro2_field_code": "Current Balance (Base Segment, Field 21)"
            })
            violations.append(violation)
            return violations  # Stop here if value is missing

        # 2. Check if the value is numeric
        try:
            balance = int(current_balance)
        except (TypeError, ValueError):
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Invalid Balance Format",
                "compliance_issue": "Current Balance Not Numeric",
                "issue_summary": "Current balance must be a numeric value",
                "impact_on_credit_report": "May cause calculation errors in credit scoring",
                "responsible_field": "balance",
                "metro2_field_code": "Current Balance (Base Segment, Field 21)"
            })
            violations.append(violation)
            return violations  # Stop here if value is not numeric

        # 3. Check for negative balance
        if balance < 0:
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Negative Balance",
                "compliance_issue": "Current Balance is Negative",
                "issue_summary": "Current balance cannot be negative",
                "impact_on_credit_report": "Incorrect balance calculations may harm credit score",
                "responsible_field": "balance",
                "metro2_field_code": "Current Balance (Base Segment, Field 21)"
            })
            violations.append(violation)

        # 4. Check for non-zero balance on closed account
        if balance > 0 and account_status in ["13", "Paid", "Closed"]:
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Balance on Closed Account",
                "compliance_issue": "Non-Zero Balance on Closed Account",
                "issue_summary": "Closed accounts should have zero balance",
                "impact_on_credit_report": "Incorrectly indicates outstanding balance on closed account",
                "responsible_field": "balance",
                "metro2_field_code": "Current Balance (Base Segment, Field 21)"
            })
            violations.append(violation)

        # 5. Check if balance exceeds credit limit (only for term loans)
        if credit_limit != ["N/A", "-", "—", None, ""]:
            try:
                credit_limit = int(credit_limit)
                revolving_types = [
                    "02", "03", "05", "07", "13",
                    "Credit Card", "Line of Credit", "Home Equity Line of Credit (HELOC)",
                    "Business Credit Card", "Revolving Account"
                ]
                if balance > credit_limit and account_type in revolving_types:
                    violation = violation_base.copy()
                    violation.update({
                        "violation_name": "Balance Exceeds Credit Limit",
                        "compliance_issue": "Current Balance Exceeds Credit Limit",
                        "issue_summary": "The current balance cannot exceed the credit limit for revolving accounts.",
                        "impact_on_credit_report": "Can overstate a consumer's credit utilization, lowering their score.",
                        "responsible_field": "balance",
                        "metro2_field_code": "Current Balance (Base Segment, Field 21)"
                    })
                    violations.append(violation)
            except (TypeError, ValueError):
                pass  # Ignore if original amount is invalid

        # 6. Check for $0 balance on open revolving account
        if balance == 0 and account_type in revolving_types and (not closed_date or date_closed == "N/A", "--", "-", ""):
            violation = violation_base.copy()
            violation.update({
                "violation_name": "Zero Balance on Open Account",
                "compliance_issue": "Current Balance is $0 for Open Revolving Account",
                "issue_summary": "Open revolving accounts with zero balance may be inactive",
                "impact_on_credit_report": "Incorrectly indicates an open account with no utilization, affecting credit utilization calculations",
                "responsible_field": "balance",
                "metro2_field_code": "Current Balance (Base Segment, Field 21)"
            })
            violations.append(violation)

        return violations





    def validate_amount_past_due(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []
        past_due = self.get_field_value(account, "amount_past_due")
        current_balance = self.get_field_value(account,"current_balance")
        payment_status = self.get_field_value(account, "payment_status")
        violation_base = self._create_violation_base(account)
        
        # Check for missing values
        if past_due in ["N/A", "-", "—","--", None, "", "Unknown"]:
            # # Only flag as violation if account is delinquent
            # if payment_status in [#"Current", "Collection/Chargeoff"
            #     "Late 120 days", "Late 90 days", "Late 60 days", "Late 30 days",
            #     "30 Days Late", "60 Days Late", "90 Days Late", "120 Days Late",
            #     "150 Days Late", "180 Days Late", "90 days past due",
            #     "Past due 30 days two times", "Past due 30 days three times",
            #     "Past due 30 days four times", "Past due 30 days six times or more",
            #     "Past due 60 days", "Past due 90 days", "Past due 120 days",
            #     "Past due 150 days", "Past due 180 days",
            #     "30, 60, or 90 days past due date, was past due 120 days or more",
            #     "At least 120 days or more than four payments past due",
            #     "Not more than two payments past due", "Not more than three payments past due",
            #     "Current, was past due 30 days", "Current, was past due 30 days two times",
            #     "Current, was past due 30 days three times", "Current, was past due 30 days four times",
            #     "Current, was past due 30 days five times", "Current, was past due 30 days six times or more",
            #     "Current, was past due 60 days", "Current, was past due 90 days",
            #     "Current, was past due 120 days", "Current, was past due 150 days",
            #     "Current, was past due 180 days or more",
            #     "Seriously past due date / assigned to attorney, collection agency, or credit grantor's internal collection department",
            #     "Now past due 30 days, was past due 60 days"
            # ]:
                violation = violation_base.copy()
                violation.update({
                    "violation_name": "Missing Past Due Amount",
                    "compliance_issue": "Amount Past Due Missing for Delinquent Account",
                    "issue_summary": "Delinquent accounts must report amount past due",
                    "impact_on_credit_report": "Causes incomplete credit reporting, affecting credit score calculations",
                    "responsible_field": "past_due",
                    "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
                })
                violations.append(violation)

                return violations  # Return early if value is missing

        # # Check if value is numeric
        # try:
        #     past_due = float(past_due)
        # except (ValueError, TypeError):
        #     violation = violation_base.copy()
        #     violation.update({
        #         "violation_name": "Invalid Past Due Format",
        #         "compliance_issue": "Amount Past Due Not Numeric",
        #         "issue_summary": "Past due amount must be a numeric value",
        #         "impact_on_credit_report": "May cause calculation errors",
        #         "responsible_field": "past_due",
        #         "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
        #     })
        #     violations.append(violation)
        #     return violations  # Return early if format is invalid
            
        # # Validate numeric past due amount
        # try:
        #     past_due = float(past_due)
        # except (ValueError, TypeError):
        # if past_due < 0:
        #     violation = violation_base.copy()
        #     violation.update({
        #         "violation_name": "Negative Past Due Amount",
        #         "compliance_issue": "Amount Past Due is Negative",
        #         "issue_summary": "Past due amount cannot be negative",
        #         "impact_on_credit_report": "Incorrect calculations may harm credit score",
        #         "responsible_field": "past_due",
        #         "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
        #     })
        #     violations.append(violation)
        #     return violations  # Return early if past due is negative
            

    def validate_amount_past_due_1(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []
        past_due = self.get_field_value(account, "amount_past_due")
        current_balance = self.get_field_value(account,"current_balance")
        payment_status = self.get_field_value(account, "payment_status")
        violation_base = self._create_violation_base(account)

        # Check for missing values
        try:
            past_due = int(past_due)
            if past_due < 0:
                violation = violation_base.copy()
                violation.update({
                    "violation_name": "Negative Past Due Amount",
                    "compliance_issue": "Amount Past Due is Negative",
                    "issue_summary": "Past due amount cannot be negative",
                    "impact_on_credit_report": "Incorrect calculations may harm credit score",
                    "responsible_field": "past_due",
                    "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
                })
                violations.append(violation)
                return violations  # Return early if past due is negative
        except (ValueError, TypeError):
         return violations  # Skip if non-numeric, assuming handled elsewhere






    #     # Check for past due on current accounts
    #     if past_due > 0 and payment_status in ["11", "Current"]:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Past Due on Current Account",
    #             "compliance_issue": "Past Due Amount on Current Account",
    #             "issue_summary": "Current accounts should not have past due amounts",
    #             "impact_on_credit_report": "Inconsistent payment status reporting",
    #             "responsible_field": "past_due",
    #             "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
    #         })
    #         violations.append(violation)
            
    #     # Check against current balance
    #     # if current_balance != "N/A":
    #     if current_balance in ["N/A", "-", "—", None, ""]:
    #         try:
    #             balance = float(current_balance)
    #             if past_due > balance:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Invalid Past Due Amount",
    #                     "compliance_issue": "Past Due Amount Exceeds Current Balance",
    #                     "issue_summary": "Past due amount cannot exceed current balance",
    #                     "impact_on_credit_report": "May cause incorrect delinquency calculations",
    #                     "responsible_field": "past_due",
    #                     "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
    #                 })
    #                 violations.append(violation)
    #         except ValueError:
    #             pass
            
    #     # Check for past due amount on closed or paid accounts
    #     account_status = account.get("status")
    #     if past_due > 0 and account_status in ["13", "Paid or Closed Account"]:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Past Due on Closed Account",
    #             "compliance_issue": "Past Due Amount Reported for Paid Account",
    #             "issue_summary": "Paid accounts should report $0 past due",
    #             "impact_on_credit_report": "Incorrectly indicates outstanding debt on a closed account",
    #             "responsible_field": "past_due",
    #             "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
    #         })
    #         violations.append(violation)
            
    #     # Check for charge-off accounts with incorrect past due
    #     if payment_status in ["96", "97", "Charge-Off", "Account is in Charge-Off Status"] and past_due == 0:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Past Due for Charge-Off",
    #             "compliance_issue": "Charge-Off Account With Zero Past Due",
    #             "issue_summary": "Charge-off accounts should reflect the charged-off balance in past due amount",
    #             "impact_on_credit_report": "Incorrectly reports a charge-off balance, affecting collections and scoring models",
    #             "responsible_field": "past_due",
    #             "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
    #         })
    #         violations.append(violation)
                
    #     return violations






    # MISSING_VALUES = {"n/a", "-", "--", "—", "", None}

    # def is_missing(value: Any) -> bool:
    #     return str(value).strip().lower() in MISSING_VALUES

    # def validate_amount_past_due(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     amount_past_due = account.get("past_due")
    #     current_balance = account.get("balance")
    #     payment_status = account.get("payment_status")
    #     account_status = account.get("status")
    #     violation_base = self._create_violation_base(account)

    #     # 1. Missing past due on delinquent accounts
    #     if is_missing(amount_past_due) and payment_status in [
    #         "Late 120 days", "Late 90 days", "Late 60 days", "Late 30 days",
    #         "30 Days Late", "60 Days Late", "90 Days Late", "120 Days Late",
    #         "150 Days Late", "180 Days Late", "90 days past due",
    #         "Past due 30 days two times", "Past due 30 days three times",
    #         "Past due 30 days four times", "Past due 30 days six times or more",
    #         "Past due 60 days", "Past due 90 days", "Past due 120 days",
    #         "Past due 150 days", "Past due 180 days",
    #         "30, 60, or 90 days past due date, was past due 120 days or more",
    #         "At least 120 days or more than four payments past due",
    #         "Not more than two payments past due", "Not more than three payments past due",
    #         "Current, was past due 30 days", "Current, was past due 30 days two times",
    #         "Current, was past due 30 days three times", "Current, was past due 30 days four times",
    #         "Current, was past due 30 days five times", "Current, was past due 30 days six times or more",
    #         "Current, was past due 60 days", "Current, was past due 90 days",
    #         "Current, was past due 120 days", "Current, was past due 150 days",
    #         "Current, was past due 180 days or more",
    #         "Seriously past due date / assigned to attorney, collection agency, or credit grantor's internal collection department",
    #         "Now past due 30 days, was past due 60 days"
    #     ]:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Past Due Amount",
    #             "compliance_issue": "Amount Past Due Missing for Delinquent Account",
    #             "issue_summary": "Delinquent accounts must report amount past due",
    #             "impact_on_credit_report": "Causes incomplete credit reporting, affecting credit score calculations",
    #             "responsible_field": "past_due",
    #             "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
    #         })
    #         violations.append(violation)
    #         return violations  # Stop further validation if it's missing

    #     # 2. Invalid (non-numeric) past due
    #     try:
    #         past_due = float(amount_past_due)
    #     except (ValueError, TypeError):
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Invalid Past Due Format",
    #             "compliance_issue": "Amount Past Due Not Numeric",
    #             "issue_summary": "Past due amount must be a numeric value",
    #             "impact_on_credit_report": "May cause calculation errors",
    #             "responsible_field": "past_due",
    #             "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
    #         })
    #         violations.append(violation)
    #         return violations

    #     # 3. Negative past due
    #     if past_due < 0:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Negative Past Due Amount",
    #             "compliance_issue": "Amount Past Due is Negative",
    #             "issue_summary": "Past due amount cannot be negative",
    #             "impact_on_credit_report": "Incorrect calculations may harm credit score",
    #             "responsible_field": "past_due",
    #             "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
    #         })
    #         violations.append(violation)
    #         return violations

    #     # 4. Past due on "Current" accounts
    #     if past_due > 0 and payment_status in ["11", "Current"]:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Past Due on Current Account",
    #             "compliance_issue": "Past Due Amount on Current Account",
    #             "issue_summary": "Current accounts should not have past due amounts",
    #             "impact_on_credit_report": "Inconsistent payment status reporting",
    #             "responsible_field": "past_due",
    #             "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
    #         })
    #         violations.append(violation)

    #     # 5. Past due exceeds current balance
    #     if not is_missing(current_balance):
    #         try:
    #             balance = float(current_balance)
    #             if past_due > balance:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Invalid Past Due Amount",
    #                     "compliance_issue": "Past Due Amount Exceeds Current Balance",
    #                     "issue_summary": "Past due amount cannot exceed current balance",
    #                     "impact_on_credit_report": "May cause incorrect delinquency calculations",
    #                     "responsible_field": "past_due",
    #                     "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
    #                 })
    #                 violations.append(violation)
    #         except (ValueError, TypeError):
    #             pass  # Bad balance format is ignored here

    #     # 6. Past due on closed/paid accounts
    #     if past_due > 0 and account_status in ["13", "Paid", "Closed", "Paid or Closed Account"]:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Past Due on Closed Account",
    #             "compliance_issue": "Past Due Amount Reported for Paid Account",
    #             "issue_summary": "Paid accounts should report $0 past due",
    #             "impact_on_credit_report": "Incorrectly indicates outstanding debt on a closed account",
    #             "responsible_field": "past_due",
    #             "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
    #         })
    #         violations.append(violation)

    #     # 7. Charge-off with $0 past due
    #     if payment_status in ["96", "97", "Charge-Off", "Account is in Charge-Off Status"] and past_due == 0:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Past Due for Charge-Off",
    #             "compliance_issue": "Charge-Off Account With Zero Past Due",
    #             "issue_summary": "Charge-off accounts should reflect the charged-off balance in past due amount",
    #             "impact_on_credit_report": "Incorrectly reports a charge-off balance, affecting collections and scoring models",
    #             "responsible_field": "past_due",
    #             "metro2_field_code": "Amount Past Due (Base Segment, Field 23)"
    #         })
    #         violations.append(violation)

    #     return violations



    def validate_highest_credit(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []

        highest_credit = self.get_field_value(account, "high_credit")
        original_loan_amount = self.get_field_value(account, "credit_limit")
        account_type = self.get_field_value(account, "account_type")
        credit_limit = self.get_field_value(account, "credit_limit")
        violation_base = self._create_violation_base(account)

        installment_types = [
            "01", "09", "10", "11", "16", "17", "18", "23", "27", "29", "30",
            "Auto Loan (Secured)", "Student Loan", "Mortgage", "Installment Loan",
            "Debt Consolidation", "Government Secured Loan", "Government Unsecured Loan",
            "Secured Loan", "Timeshare Loan", "Appliance/Furniture Loan", "Recreational Vehicle Loan"
        ]

        revolving_types = [
            "02", "03", "05", "07", "13", "Credit Card", "Line of Credit",
            "Home Equity Line of Credit (HELOC)", "Business Credit Card", "Revolving Account"
        ]

        # Check if highest credit is missing
        if not highest_credit or highest_credit in ["N/A", "", "-", "--"]:
            violations.append({
                **violation_base,
                "violation_name": "Missing Highest Credit",
                "compliance_issue": "Highest Credit is Missing",
                "issue_summary": "Highest credit field is missing, leading to incomplete Metro-2 record",
                "impact_on_credit_report": "Causes incomplete credit record, affecting credit utilization calculations",
                "responsible_field": "highest_credit",
                "metro2_field_code": "High Credit/Original Loan Amount (Base Segment, Field 12)"
            })
            return violations  # Skip further checks

        try:
            highest_credit_value = int(highest_credit)
        except ValueError:
            violations.append({
                **violation_base,
                "violation_name": "Invalid Highest Credit Format",
                "compliance_issue": "Highest Credit Not Numeric",
                "issue_summary": "Highest credit must be a numeric value",
                "impact_on_credit_report": "May cause calculation errors in credit scoring",
                "responsible_field": "highest_credit",
                "metro2_field_code": "High Credit/Original Loan Amount (Base Segment, Field 12)"
            })
            return violations

        # Check if highest credit is zero
        if highest_credit_value == 0:
            violations.append({
                **violation_base,
                "violation_name": "Zero Highest Credit",
                "compliance_issue": "Highest Credit Reported as $0",
                "issue_summary": "Highest Credit incorrectly reported as zero",
                "impact_on_credit_report": "Incorrect utilization calculations can affect credit scores",
                "responsible_field": "highest_credit",
                "metro2_field_code": "High Credit/Original Loan Amount (Base Segment, Field 12)"
            })

        # Validate against original loan amount for installment accounts
        if account_type in installment_types and original_loan_amount and original_loan_amount != ["N/A", "", "-", "--"]:
            try:
                original_amount = int(original_loan_amount)
                if abs(highest_credit_value - original_amount) > 1:  # Allow $1 discrepancy
                    violations.append({
                        **violation_base,
                        "violation_name": "Mismatched Highest Credit",
                        "compliance_issue": "Highest Credit Does Not Match Original Loan Amount",
                        "issue_summary": "For installment loans, highest credit should equal original loan amount",
                        "impact_on_credit_report": "Leads to inconsistencies between lender agreements and credit reports",
                        "responsible_field": "highest_credit",
                        "metro2_field_code": "High Credit/Original Loan Amount (Base Segment, Field 12)"
                    })
            except ValueError:
                pass  # Ignore if original amount isn't numeric

        # Validate against credit limit for revolving accounts
        if account_type in revolving_types and credit_limit and credit_limit != ["N/A", "", "-", "--"]:
            try:
                limit = int(credit_limit)
                if highest_credit_value > limit and limit > 0:
                    violations.append({
                        **violation_base,
                        "violation_name": "Highest Credit Exceeds Limit",
                        "compliance_issue": "Highest Credit Higher Than Credit Limit",
                        "issue_summary": "Highest credit should not exceed the credit limit for revolving accounts",
                        "impact_on_credit_report": "Misrepresents the consumer's credit utilization and risk assessment",
                        "responsible_field": "highest_credit",
                        "metro2_field_code": "High Credit/Original Loan Amount (Base Segment, Field 12)"
                    })
            except ValueError:
                pass  # Ignore if credit limit isn't numeric

        return violations





    # def validate_highest_credit(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     highest_credit = self.get_field_value(account, "highest_credit")
    #     original_loan_amount = account.get("original_loan_amount", "N/A")
    #     account_type = self.get_field_value(account, "account_type")
    #     violation_base = self._create_violation_base(account)
        
    #     installment_types = ["01", "09", "10", "11", "16", "17", "18", "23", "27", "29", "30", 
    #                        "Auto Loan (Secured)", "Student Loan", "Mortgage", "Installment Loan",
    #                        "Debt Consolidation", "Government Secured Loan", "Government Unsecured Loan",
    #                        "Secured Loan", "Timeshare Loan", "Appliance/Furniture Loan", "Recreational Vehicle Loan"]
        
    #     revolving_types = ["02", "03", "05", "07", "13", "Credit Card", "Line of Credit", 
    #                      "Home Equity Line of Credit (HELOC)", "Business Credit Card", "Revolving Account"]
        
    #     if not highest_credit or highest_credit == "N/A":
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Highest Credit",
    #             "compliance_issue": "Highest Credit is Missing",
    #             "issue_summary": "Highest credit field is missing, leading to incomplete Metro-2 record",
    #             "impact_on_credit_report": "Causes incomplete credit record, affecting credit utilization calculations",
    #             "responsible_field": "highest_credit",
    #             "metro2_field_code": "High Credit/Original Loan Amount (Base Segment, Field 12)"
    #         })
    #         violations.append(violation)
    #     else:
    #         try:
    #             highest_credit_value = float(highest_credit)
    #             if highest_credit_value == 0:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Zero Highest Credit",
    #                     "compliance_issue": "Highest Credit Reported as $0",
    #                     "issue_summary": "Highest Credit incorrectly reported as zero",
    #                     "impact_on_credit_report": "Incorrect utilization calculations can affect credit scores",
    #                     "responsible_field": "highest_credit",
    #                     "metro2_field_code": "High Credit/Original Loan Amount (Base Segment, Field 12)"
    #                 })
    #                 violations.append(violation)
                
    #             # For installment loans, highest credit should match original loan amount
    #             if account_type in installment_types and original_loan_amount != "N/A":
    #                 try:
    #                     original_amount = float(original_loan_amount)
    #                     if abs(highest_credit_value - original_amount) > 1:  # Allow for small rounding differences
    #                         violation = violation_base.copy()
    #                         violation.update({
    #                             "violation_name": "Mismatched Highest Credit",
    #                             "compliance_issue": "Highest Credit Does Not Match Original Loan Amount",
    #                             "issue_summary": "For installment loans, highest credit should equal original loan amount",
    #                             "impact_on_credit_report": "Leads to inconsistencies between lender agreements and credit reports",
    #                             "responsible_field": "highest_credit",
    #                             "metro2_field_code": "High Credit/Original Loan Amount (Base Segment, Field 12)"
    #                         })
    #                         violations.append(violation)
    #                 except ValueError:
    #                     pass
                
    #             # For revolving accounts, verify against credit limit
    #             credit_limit = self.get_field_value(account, "credit_limit")
    #             if account_type in revolving_types and credit_limit != "N/A":
    #                 try:
    #                     limit = float(credit_limit)
    #                     if highest_credit_value > limit and limit > 0:
    #                         violation = violation_base.copy()
    #                         violation.update({
    #                             "violation_name": "Highest Credit Exceeds Limit",
    #                             "compliance_issue": "Highest Credit Higher Than Credit Limit",
    #                             "issue_summary": "Highest credit should not exceed the credit limit for revolving accounts",
    #                             "impact_on_credit_report": "Misrepresents the consumer's credit utilization and risk assessment",
    #                             "responsible_field": "highest_credit",
    #                             "metro2_field_code": "High Credit/Original Loan Amount (Base Segment, Field 12)"
    #                         })
    #                         violations.append(violation)
    #                 except ValueError:
    #                     pass
                
    #         except ValueError:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Invalid Highest Credit Format",
    #                 "compliance_issue": "Highest Credit Not Numeric",
    #                 "issue_summary": "Highest credit must be a numeric value",
    #                 "impact_on_credit_report": "May cause calculation errors in credit scoring",
    #                 "responsible_field": "highest_credit",
    #                 "metro2_field_code": "High Credit/Original Loan Amount (Base Segment, Field 12)"
    #             })
    #             violations.append(violation)
            
    #     return violations





    def validate_delinquency_via_payment_history(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        """Validate delinquency information through payment history analysis."""
        violations = []
        violation_base = self._create_violation_base(account)
        current_date = datetime.now()

        # Helper function for date parsing
        def parse_date(date_str: Any) -> Optional[datetime]:
            if not date_str or date_str in ["N/A", "-", ""]:
                return None
            try:
                clean_str = str(date_str).split('T')[0]
                return datetime.strptime(clean_str, '%Y-%m-%d')
            except (ValueError, TypeError):
                return None

        # 1. Extract and normalize payment history
        payment_history = account.get("payment_history", {})
        monthly_status = []
        
        if isinstance(payment_history, dict):
            monthly_status = payment_history.get("MonthlyPayStatus", [])
        elif isinstance(payment_history, list):
            monthly_status = payment_history

        # 2. Determine first delinquency date
        first_delinquency_date = None
        for entry in sorted(monthly_status, key=lambda x: x.get("date", "")):
            status = str(entry.get("status", "")).strip().upper()
            if status and status not in {"", "C", "U", "0", "1", "OK", "CURRENT"}:
                first_delinquency_date = entry.get("date")
                break

        # 3. Validation Rules
        
        # Rule 1: Missing DOFD for delinquent accounts
        delinquent_statuses = {
            "61", "62", "63", "64", "65", "71", "80", "82", "83", "84", "93", "94", "95", "96", "97",
            "30 Days Past Due", "60 Days Past Due", "90 Days Past Due", "120 Days Past Due",
            "150 Days Past Due", "Collection Account", "Late 180+ Days", "Repossession",
            "Foreclosure Started", "Foreclosure Completed", "Account in Collections",
            "Foreclosure", "Voluntary Surrender", "Charge-Off", "Account is in Charge-Off Status"
        }
        
        payment_status = self.get_field_value(account, "payment_status")
        account_status = account.get("account_status", "")
        
        if (payment_status in delinquent_statuses or account_status in delinquent_statuses) and not first_delinquency_date:
            violations.append({
                **violation_base,
                "violation_name": "Missing First Delinquency Date",
                "compliance_issue": "Delinquent Account Missing DOFD",
                "issue_summary": "Delinquent accounts must report date of first delinquency",
                "impact_on_credit_report": "Causes incomplete derogatory information",
                "responsible_field": "payment_history.MonthlyPayStatus",
                "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
            })
            return violations  # Critical failure

        # Rule 2: Future delinquency date
        dofd_dt = parse_date(first_delinquency_date) if first_delinquency_date else None
        if dofd_dt and dofd_dt > current_date:
            violations.append({
                **violation_base,
                "violation_name": "Future Delinquency Date",
                "compliance_issue": "DOFD Cannot Be Future-Dated",
                "issue_summary": "First delinquency date appears in the future",
                "impact_on_credit_report": "Indicates potential data entry error or fraud",
                "responsible_field": "payment_history.MonthlyPayStatus",
                "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
            })

        # Rule 3: DOFD before account opening
        open_dt = parse_date(self.get_field_value(account, "date_opened"))
        if dofd_dt and open_dt and dofd_dt < open_dt:
            violations.append({
                **violation_base,
                "violation_name": "Invalid Delinquency Timeline",
                "compliance_issue": "DOFD Before Account Opening",
                "issue_summary": "Delinquency cannot precede account opening",
                "impact_on_credit_report": "Creates logical inconsistency in credit history",
                "responsible_field": "payment_history.MonthlyPayStatus",
                "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
            })

        # Rule 4: DOFD after charge-off
        chargeoff_dt = parse_date(account.get("chargeoff_date"))
        if dofd_dt and chargeoff_dt and dofd_dt > chargeoff_dt:
            violations.append({
                **violation_base,
                "violation_name": "Invalid Delinquency Sequence",
                "compliance_issue": "DOFD After Charge-Off",
                "issue_summary": "Charge-off must follow first delinquency",
                "impact_on_credit_report": "Distorts account status timeline",
                "responsible_field": "payment_history.MonthlyPayStatus",
                "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
            })

        # Rule 5: DOFD after foreclosure
        foreclosure_dt = parse_date(account.get("foreclosure_date"))
        if dofd_dt and foreclosure_dt and dofd_dt > foreclosure_dt:
            violations.append({
                **violation_base,
                "violation_name": "Invalid Foreclosure Timeline",
                "compliance_issue": "DOFD After Foreclosure",
                "issue_summary": "Foreclosure must follow first delinquency",
                "impact_on_credit_report": "Misrepresents foreclosure timeline",
                "responsible_field": "payment_history.MonthlyPayStatus",
                "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
            })

        # Rule 6: Current account with delinquency
        if dofd_dt and account_status in ["11", "Current"]:
            violations.append({
                **violation_base,
                "violation_name": "Contradictory Account Status",
                "compliance_issue": "Current Account with Delinquency",
                "issue_summary": "DOFD exists for account marked as current",
                "impact_on_credit_report": "Suggests possible re-aging of delinquencies",
                "responsible_field": "account_status",
                "metro2_field_code": "Account Status (Base Segment, Field 17A)"
            })

        return violations







    # def validate_delinquency_via_payment_history(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     """Validate delinquency information by analyzing payment history patterns.
    #     Handles both dictionary-style and list-style payment history formats.
    #     """
    #     violations = []
    #     violation_base = self._create_violation_base(account)
        
    #     # 1. Extract and normalize payment history data
    #     payment_history = account.get("payment_history", {})
        
    #     # Handle both possible formats:
    #     # Format 1: {"MonthlyPayStatus": [{"date":..., "status":...}]}
    #     # Format 2: [{"date":..., "status":...}] (direct list)
    #     monthly_status = []
    #     if isinstance(payment_history, dict):
    #         monthly_status = payment_history.get("MonthlyPayStatus", [])
    #     elif isinstance(payment_history, list):
    #         monthly_status = payment_history
        
    #     # 2. Get relevant dates and statuses
    #     payment_status = self.get_field_value(account, "payment_status")
    #     account_status = account.get("account_status", "Unknown")
    #     account_open_date = self.get_field_value(account, "date_opened")
    #     chargeoff_date = account.get("chargeoff_date")
    #     foreclosure_date = account.get("foreclosure_date")
    #     current_date = datetime.now()

    #     # 3. Determine first delinquency date from payment history
    #     first_delinquency_date = None
    #     for entry in sorted(monthly_status, key=lambda x: x.get("date", "")):
    #         try:
    #             status = str(entry.get("status", "")).upper().strip()
    #             if status and status not in ["C", "U", " ", "", "0", "1", "OK", "CURRENT"]:
    #                 first_delinquency_date = entry.get("date")
    #                 break
    #         except (AttributeError, KeyError):
    #             continue

    #     # 4. Validation Rules
        
    #     # Rule 1: Missing DOFD for delinquent accounts
    #     delinquent_statuses = ["61", "62", "63", "64", "65", "71", "80", "82", "83", "84", "93", "94", "95", "96", "97",
    #                         "30 Days Past Due", "60 Days Past Due", "90 Days Past Due", "120 Days Past Due", 
    #                         "150 Days Past Due", "Collection Account", "Late 180+ Days", "Repossession",
    #                         "Foreclosure Started", "Foreclosure Completed", "Account in Collections",
    #                         "Foreclosure", "Voluntary Surrender", "Charge-Off", "Account is in Charge-Off Status"]
        
    #     if (payment_status in delinquent_statuses or account_status in delinquent_statuses) and not first_delinquency_date:
    #         violations.append({
    #             **violation_base,
    #             "violation_name": "Missing First Delinquency Date",
    #             "compliance_issue": "Delinquent account has no payment history indicating DOFD",
    #             "issue_summary": "Delinquent accounts must indicate date of first delinquency",
    #             "impact_on_credit_report": "Causes incomplete or misleading derogatory info",
    #             "responsible_field": "payment_history",
    #             "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #         })

    #     # Rule 2: Future delinquency date
    #     if first_delinquency_date:
    #         try:
    #             dofd_dt = datetime.strptime(first_delinquency_date.split('T')[0], '%Y-%m-%d')
    #             if dofd_dt > current_date:
    #                 violations.append({
    #                     **violation_base,
    #                     "violation_name": "Future First Delinquency Date",
    #                     "compliance_issue": "Inferred DOFD is in the future",
    #                     "issue_summary": "Delinquency should never be dated beyond today",
    #                     "impact_on_credit_report": "Creates data inconsistency and false negatives",
    #                     "responsible_field": "payment_history",
    #                     "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                 })
    #         except (ValueError, TypeError, AttributeError):
    #             violations.append({
    #                 **violation_base,
    #                 "violation_name": "Invalid Delinquency Date Format",
    #                 "compliance_issue": "Invalid format for inferred DOFD",
    #                 "issue_summary": "Inferred DOFD could not be parsed into a valid date",
    #                 "impact_on_credit_report": "Could cause rejection by bureaus or CRAs",
    #                 "responsible_field": "payment_history",
    #                 "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #             })

    #     # Rule 3: DOFD before account open date
    #     if first_delinquency_date and account_open_date:
    #         try:
    #             dofd_dt = datetime.strptime(first_delinquency_date.split('T')[0], '%Y-%m-%d')
    #             open_dt = datetime.strptime(account_open_date.split('T')[0], '%Y-%m-%d')
    #             if dofd_dt < open_dt:
    #                 violations.append({
    #                     **violation_base,
    #                     "violation_name": "Invalid Delinquency Date",
    #                     "compliance_issue": "DOFD before account open date",
    #                     "issue_summary": "A delinquency before the account opened is invalid",
    #                     "impact_on_credit_report": "Creates logical inconsistency in tradeline",
    #                     "responsible_field": "payment_history",
    #                     "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                 })
    #         except (ValueError, TypeError):
    #             pass

    #     # Rule 4: DOFD after charge-off
    #     if first_delinquency_date and chargeoff_date:
    #         try:
    #             dofd_dt = datetime.strptime(first_delinquency_date.split('T')[0], '%Y-%m-%d')
    #             co_dt = datetime.strptime(chargeoff_date.split('T')[0], '%Y-%m-%d')
    #             if dofd_dt > co_dt:
    #                 violations.append({
    #                     **violation_base,
    #                     "violation_name": "Invalid Delinquency Sequence",
    #                     "compliance_issue": "DOFD after charge-off date",
    #                     "issue_summary": "Charge-off must follow first delinquency, not precede it",
    #                     "impact_on_credit_report": "May misrepresent charge-off age and impact",
    #                     "responsible_field": "payment_history",
    #                     "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                 })
    #         except (ValueError, TypeError):
    #             pass

    #     # Rule 5: DOFD after foreclosure
    #     if first_delinquency_date and foreclosure_date:
    #         try:
    #             dofd_dt = datetime.strptime(first_delinquency_date.split('T')[0], '%Y-%m-%d')
    #             fc_dt = datetime.strptime(foreclosure_date.split('T')[0], '%Y-%m-%d')
    #             if dofd_dt > fc_dt:
    #                 violations.append({
    #                     **violation_base,
    #                     "violation_name": "Invalid Delinquency Sequence",
    #                     "compliance_issue": "DOFD after foreclosure date",
    #                     "issue_summary": "Foreclosure must follow delinquency, not precede it",
    #                     "impact_on_credit_report": "Could mislead lenders on risk exposure",
    #                     "responsible_field": "payment_history",
    #                     "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                 })
    #         except (ValueError, TypeError):
    #             pass

    #     # Rule 6: Current account has delinquency
    #     if first_delinquency_date and account_status in ["11", "Current"]:
    #         violations.append({
    #             **violation_base,
    #             "violation_name": "Delinquency on Current Account",
    #             "compliance_issue": "Inferred DOFD for account reported as Current",
    #             "issue_summary": "DOFD should not exist on an account marked as current",
    #             "impact_on_credit_report": "Indicates possible re-aging or misreporting",
    #             "responsible_field": "payment_history",
    #             "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #         })

    #     return violations








    def validate_date_of_last_payment(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []

        date_of_last_payment = account.get("date_of_last_payment")
        payment_status = account.get("payment_status")
        violation_base = self._create_violation_base(account)

        active_statuses = {
            "11", "Current", "61", "62", "63", "64", "65",
            "30 Days Past Due", "60 Days Past Due", "90 Days Past Due",
            "120 Days Past Due", "150 Days Past Due"
        }

        missing_values = {"", "N/A", "-", "--"}
        is_missing = str(date_of_last_payment).strip() in missing_values

        # 1. Missing date check
        if is_missing and payment_status in active_statuses:
            violations.append({
                **violation_base,
                "violation_name": "Missing Date of Last Payment",
                "compliance_issue": "Date of Last Payment is Missing",
                "issue_summary": "The date of last payment is missing for an active account",
                "impact_on_credit_report": "May affect payment history accuracy",
                "responsible_field": "date_last_payment",
                "metro2_field_code": "Date of Last Payment (Base Segment, Field 22)"
            })
            return violations  # Critical failure, skip further checks

        # 2. Future date or invalid format check
        if date_of_last_payment and not is_missing:
            try:
                date_str = str(date_of_last_payment).split('T')[0].strip()
                last_payment_date = datetime.strptime(date_str, "%Y-%m-%d")

                if last_payment_date > datetime.now():
                    violations.append({
                        **violation_base,
                        "violation_name": "Future Last Payment Date",
                        "compliance_issue": "Date of Last Payment is in the Future",
                        "issue_summary": "The date of last payment cannot be in the future",
                        "impact_on_credit_report": "May misrepresent payment history",
                        "responsible_field": "date_last_payment",
                        "metro2_field_code": "Date of Last Payment (Base Segment, Field 22)"
                    })
            except (ValueError, AttributeError, IndexError) as e:
                violations.append({
                    **violation_base,
                    "violation_name": "Invalid Date Format",
                    "compliance_issue": "Invalid Date of Last Payment Format",
                    "issue_summary": f"Invalid date format: '{date_of_last_payment}'",
                    "impact_on_credit_report": "May cause data processing errors",
                    "responsible_field": "date_last_payment",
                    "metro2_field_code": "Date of Last Payment (Base Segment, Field 22)"
                })

        return violations












    # def validate_date_of_last_payment(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     date_of_last_payment = self.get_field_value(account, "date_of_last_payment")
    #     payment_status = self.get_field_value(account, "payment_status")
    #     violation_base = self._create_violation_base(account)
        
    #     # Flag missing date only for active accounts (e.g., not closed or paid)
    #     active_statuses = ["11", "Current", "61", "62", "63", "64", "65", "30 Days Past Due", 
    #                     "60 Days Past Due", "90 Days Past Due", "120 Days Past Due", "150 Days Past Due"]
        
    #     if (date_of_last_payment is None or date_of_last_payment == "N/A") and payment_status in active_statuses:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Date of Last Payment",
    #             "compliance_issue": "Date of Last Payment is Missing",
    #             "issue_summary": "The date of last payment is missing for an active account",
    #             "impact_on_credit_report": "May affect payment history accuracy",
    #             "responsible_field": "date_of_last_payment",
    #             "metro2_field_code": "Date of Last Payment (Base Segment, Field 22)"
    #         })
    #         violations.append(violation)
    #     elif date_of_last_payment is not None and date_of_last_payment != "N/A":
    #         try:
    #             if not isinstance(date_of_last_payment, str):
    #                 raise ValueError("Date of last payment must be a string")
    #             date_str = date_of_last_payment.split('T')[0] if 'T' in date_of_last_payment else date_of_last_payment
    #             last_payment_date = datetime.strptime(date_str, '%Y-%m-%d')
    #             current_date = datetime.now()
                
    #             if last_payment_date > current_date:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Future Last Payment Date",
    #                     "compliance_issue": "Date of Last Payment is in the Future",
    #                     "issue_summary": "The date of last payment cannot be a future date",
    #                     "impact_on_credit_report": "May misrepresent payment history",
    #                     "responsible_field": "date_of_last_payment",
    #                     "metro2_field_code": "Date of Last Payment (Base Segment, Field 22)"
    #                 })
    #                 violations.append(violation)
    #         except (ValueError, AttributeError, IndexError) as e:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Invalid Date Format",
    #                 "compliance_issue": "Invalid Date of Last Payment Format",
    #                 "issue_summary": f"The date of last payment '{date_of_last_payment}' is not in a valid format: {str(e)}",
    #                 "impact_on_credit_report": "May cause data processing errors",
    #                 "responsible_field": "date_of_last_payment",
    #                 "metro2_field_code": "Date of Last Payment (Base Segment, Field 22)"
    #             })
    #             violations.append(violation)
        
    #     return violations








    def validate_account_number(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []
        account_number = self.get_field_value(account, "account_number")
        violation_base = self._create_violation_base(account)
        
        # Normalize and validate in sequence
        normalized_num = account_number.strip() if isinstance(account_number, str) else account_number
        
        # 1. Missing Account Number Check
        if not normalized_num or str(normalized_num) in ["", "N/A", "-", "--"]:
            violations.append({
                **violation_base,
                "violation_name": "Missing Account Number",
                "compliance_issue": "Account Number is Missing",
                "issue_summary": "The account number field is missing from the Metro-2 file",
                "impact_on_credit_report": "Causes incomplete credit reporting, affecting account identification",
                "responsible_field": "account_number",
                "metro2_field_code": "Consumer Account Number (Base Segment, Field 7)"
            })
            return violations  # Critical failure, stop checks

        # 2. Leading/Trailing Spaces Check
        if account_number != normalized_num:
            violations.append({
                **violation_base,
                "violation_name": "Invalid Account Number Format",
                "compliance_issue": "Account Number Has Leading/Trailing Spaces",
                "issue_summary": "Account number contains unnecessary whitespace",
                "impact_on_credit_report": "Can cause processing errors in automated systems",
                "responsible_field": "account_number",
                "metro2_field_code": "Consumer Account Number (Base Segment, Field 7)"
            })

        # 3. Invalid Characters Check
        if not re.match(r"^[A-Za-z0-9\-]*$", normalized_num):
            violations.append({
                **violation_base,
                "violation_name": "Invalid Account Number Format",
                "compliance_issue": "Contains Invalid Characters",
                "issue_summary": "Account number contains non-alphanumeric/special characters",
                "impact_on_credit_report": "May prevent proper account matching",
                "responsible_field": "account_number",
                "metro2_field_code": "Consumer Account Number (Base Segment, Field 7)"
            })

        # 4. Length Validation
        clean_length = len(normalized_num)
        if clean_length < 4:
            violations.append({
                **violation_base,
                "violation_name": "Invalid Account Number Length",
                "compliance_issue": "Too Short (Min 4 Characters)",
                "issue_summary": f"Account number length {clean_length} < minimum required 4",
                "impact_on_credit_report": "Insufficient for unique account identification",
                "responsible_field": "account_number",
                "metro2_field_code": "Consumer Account Number (Base Segment, Field 7)"
            })
        elif clean_length > 30:
            violations.append({
                **violation_base,
                "violation_name": "Invalid Account Number Length",
                "compliance_issue": "Too Long (Max 30 Characters)",
                "issue_summary": f"Account number length {clean_length} > maximum allowed 30",
                "impact_on_credit_report": "Causes truncation in bureau systems",
                "responsible_field": "account_number",
                "metro2_field_code": "Consumer Account Number (Base Segment, Field 7)"
            })

        return violations








    # def validate_account_number(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     account_number = account.get("account_number", "N/A")
    #     violation_base = self._create_violation_base(account)
        
    #     if not account_number or account_number == "N/A":
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Account Number",
    #             "compliance_issue": "Account Number is Missing",
    #             "issue_summary": "The account number field is missing from the Metro-2 file",
    #             "impact_on_credit_report": "Causes incomplete credit reporting, affecting account identification",
    #             "responsible_field": "account_number",
    #             "metro2_field_code": "Consumer Account Number (Base Segment, Field 7)"
    #         })
    #         violations.append(violation)
    #     else:
    #         # Check for invalid characters
    #         if not re.match(r"^[A-Za-z0-9\-]*$", account_number):
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Invalid Account Number Format",
    #                 "compliance_issue": "Account Number Contains Invalid Characters",
    #                 "issue_summary": "Account number contains non-alphanumeric or special characters where not allowed",
    #                 "impact_on_credit_report": "May cause errors in linking the correct credit account to a consumer",
    #                 "responsible_field": "account_number",
    #                 "metro2_field_code": "Consumer Account Number (Base Segment, Field 7)"
    #             })
    #             violations.append(violation)
            
    #         # Check length
    #         if len(account_number) < 4:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Invalid Account Number Length",
    #                 "compliance_issue": "Account Number is Too Short",
    #                 "issue_summary": "Account number is shorter than the required minimum length",
    #                 "impact_on_credit_report": "Incorrectly identifies the consumer's account, potentially leading to mixed files",
    #                 "responsible_field": "account_number",
    #                 "metro2_field_code": "Consumer Account Number (Base Segment, Field 7)"
    #             })
    #             violations.append(violation)
    #         elif len(account_number) > 30:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Invalid Account Number Length",
    #                 "compliance_issue": "Account Number is Too Long",
    #                 "issue_summary": "Account number is longer than the allowed maximum length",
    #                 "impact_on_credit_report": "Incorrectly identifies the consumer's account, creating reporting inconsistencies",
    #                 "responsible_field": "account_number",
    #                 "metro2_field_code": "Consumer Account Number (Base Segment, Field 7)"
    #             })
    #             violations.append(violation)
            
    #         # Check for leading/trailing spaces
    #         if account_number != account_number.strip():
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Invalid Account Number Format",
    #                 "compliance_issue": "Account Number Has Leading or Trailing Spaces",
    #                 "issue_summary": "Account number contains unnecessary leading or trailing spaces",
    #                 "impact_on_credit_report": "Can cause processing errors when validating account numbers",
    #                 "responsible_field": "account_number",
    #                 "metro2_field_code": "Consumer Account Number (Base Segment, Field 7)"
    #             })
    #             violations.append(violation)
        
    #     return violations





    def validate_terms_frequency(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []
        terms_frequency = self.get_field_value(account, "terms_duration")
        account_type = self.get_field_value(account, "account_type")
        violation_base = self._create_violation_base(account)

        # Define account type sets
        installment_types = {
            "01", "09", "10", "11", "16", "17", "18", "23", "27", "29", "30",
            "Auto Loan (Secured)", "Student Loan", "Mortgage", "Installment Loan",
            "Debt Consolidation", "Government Secured Loan", "Government Unsecured Loan",
            "Secured Loan", "Timeshare Loan", "Appliance/Furniture Loan", "Recreational Vehicle Loan"
        }
        revolving_types = {
            "02", "03", "05", "07", "13", "Credit Card", "Line of Credit",
            "Home Equity Line of Credit (HELOC)", "Business Credit Card", "Revolving Account"
        }

        # 1. Missing Check for Installment Accounts
        if account_type in installment_types and terms_frequency in ["", "--", "-"]:
            violations.append({
                **violation_base,
                "violation_name": "Missing Terms Frequency",
                "compliance_issue": "Required Field Missing for Installment Account",
                "issue_summary": "Installment accounts must report terms frequency",
                "impact_on_credit_report": "Prevents accurate loan term calculations",
                "responsible_field": "terms_frequency",
                "metro2_field_code": "Terms Frequency (Base Segment, Field 14)"
            })
            return violations  # Critical failure, stop checks

        # Proceed only if terms_frequency exists
        if terms_frequency not in ["N/A", "", "--", "-"]:
            # 2. Valid Code Check
            if terms_frequency not in self.valid_terms_frequency:
                violations.append({
                    **violation_base,
                    "violation_name": "Invalid Terms Frequency Code",
                    "compliance_issue": f"Unrecognized Code: '{terms_frequency}'",
                    "issue_summary": "Terms frequency must use valid Metro-2 codes",
                    "impact_on_credit_report": "May distort repayment term analysis",
                    "responsible_field": "terms_frequency",
                    "metro2_field_code": "Terms Frequency (Base Segment, Field 14)"
                })
                return violations  # Invalid format blocks further checks

            # 3. Revolving Account Consistency
            if account_type in revolving_types and terms_frequency not in ["N/A", "", "-"]:
                violations.append({
                    **violation_base,
                    "violation_name": "Inconsistent Billing Cycle",
                    "compliance_issue": "Non-Monthly Terms for Revolving Account",
                    "issue_summary": "Revolving accounts should report monthly billing cycles",
                    "impact_on_credit_report": "Misrepresents credit utilization patterns",
                    "responsible_field": "terms_frequency",
                    "metro2_field_code": "Terms Frequency (Base Segment, Field 14)"
                })

            # 4. Single Payment Loan Validation
            if terms_frequency == "P":
                try:
                    terms_duration = int(self.get_field_value(account, "terms_duration"))
                    if terms_duration != 1:
                        violations.append({
                            **violation_base,
                            "violation_name": "Single Payment Term Mismatch",
                            "compliance_issue": "Invalid Duration for Single Payment",
                            "issue_summary": "Single payment loans must have 1-month duration",
                            "impact_on_credit_report": "Causes inconsistent term reporting",
                            "responsible_field": "terms_frequency",
                            "metro2_field_code": "Terms Frequency (Base Segment, Field 14)"
                        })
                except (ValueError, TypeError):
                    pass  # terms_duration validation handled elsewhere

            # 5. Deferred Payment Validation
            if terms_frequency == "D" and account_type != "09":
                violations.append({
                    **violation_base,
                    "violation_name": "Unexpected Deferred Status",
                    "compliance_issue": "Deferred Terms on Non-Student Loan",
                    "issue_summary": "Deferred status should only apply to student loans",
                    "impact_on_credit_report": "May mislead lenders about repayment status",
                    "responsible_field": "terms_frequency",
                    "metro2_field_code": "Terms Frequency (Base Segment, Field 14)"
                })

        return violations







    # def validate_terms_frequency(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     terms_frequency = account.get("terms_frequency", "N/A")
    #     account_type = self.get_field_value(account, "account_type")
    #     violation_base = self._create_violation_base(account)
        
    #     installment_types = ["01", "09", "10", "11", "16", "17", "18", "23", "27", "29", "30",
    #                        "Auto Loan (Secured)", "Student Loan", "Mortgage", "Installment Loan",
    #                        "Debt Consolidation", "Government Secured Loan", "Government Unsecured Loan",
    #                        "Secured Loan", "Timeshare Loan", "Appliance/Furniture Loan", "Recreational Vehicle Loan"]
        
    #     revolving_types = ["02", "03", "05", "07", "13", "Credit Card", "Line of Credit", 
    #                      "Home Equity Line of Credit (HELOC)", "Business Credit Card", "Revolving Account"]
        
    #     if terms_frequency == "N/A" and account_type in installment_types:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Terms Frequency",
    #             "compliance_issue": "Terms Frequency Missing for Installment Account",
    #             "issue_summary": "Installment accounts must report terms frequency",
    #             "impact_on_credit_report": "Causes incomplete credit reporting, affecting credit score calculations",
    #             "responsible_field": "terms_frequency",
    #             "metro2_field_code": "Terms Frequency (Base Segment, Field 14)"
    #         })
    #         violations.append(violation)
    #     elif terms_frequency != "N/A":
    #         # Check for valid code
    #         if terms_frequency not in self.valid_terms_frequency:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Invalid Terms Frequency",
    #                 "compliance_issue": f"Terms Frequency '{terms_frequency}' is Invalid",
    #                 "issue_summary": "Terms frequency must use valid Metro-2 codes",
    #                 "impact_on_credit_report": "May result in incorrect loan repayment term reporting",
    #                 "responsible_field": "terms_frequency",
    #                 "metro2_field_code": "Terms Frequency (Base Segment, Field 14)"
    #             })
    #             violations.append(violation)
            
    #         # Check for inconsistencies with account type
    #         if account_type in revolving_types and terms_frequency != "M":
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Inconsistent Terms Frequency",
    #                 "compliance_issue": "Incorrect Terms Frequency for Revolving Account",
    #                 "issue_summary": "Revolving accounts should have monthly terms frequency",
    #                 "impact_on_credit_report": "Incorrectly reports revolving account billing cycle, impacting credit utilization",
    #                 "responsible_field": "terms_frequency",
    #                 "metro2_field_code": "Terms Frequency (Base Segment, Field 14)"
    #             })
    #             violations.append(violation)
            
    #         # Check for single payment loan 
    #         if terms_frequency == "P" and account.get("terms_duration", "N/A") != "001":
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Inconsistent Terms",
    #                 "compliance_issue": "Single Payment Loan with Incorrect Terms Duration",
    #                 "issue_summary": "Single payment loans must have terms duration of 001",
    #                 "impact_on_credit_report": "Inconsistent terms reporting can affect credit score calculations",
    #                 "responsible_field": "terms_frequency",
    #                 "metro2_field_code": "Terms Frequency (Base Segment, Field 14)"
    #             })
    #             violations.append(violation)
            
    #         # Check for deferred loan
    #         if terms_frequency == "D" and account_type not in ["09", "Student Loan"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Suspicious Deferred Status",
    #                 "compliance_issue": "Deferred Terms Frequency on Non-Student Loan",
    #                 "issue_summary": "Deferred terms frequency is unusual for non-student loans",
    #                 "impact_on_credit_report": "May incorrectly report loan repayment obligations",
    #                 "responsible_field": "terms_frequency",
    #                 "metro2_field_code": "Terms Frequency (Base Segment, Field 14)"
    #             })
    #             violations.append(violation)
        
    #     return violations




    def validate_actual_payment_amount(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []
        actual_payment_amount = self.get_field_value(account, "payment_amount")
        scheduled_payment = self.get_field_value(account, "scheduled_monthly_payment")
        minimum_due = self.get_field_value(account, "minimum_due") or scheduled_payment
        account_status = self.get_field_value(account, "status")
        violation_base = self._create_violation_base(account)

        # 1. Missing Value Check
        if actual_payment_amount in ["N/A", "-", "-", None, ""]:
            violations.append({
                **violation_base,
                "violation_name": "Missing Actual Payment Amount",
                "compliance_issue": "Actual Payment Amount is Missing",
                "issue_summary": "Actual payment amount must be reported",
                "impact_on_credit_report": "Causes incomplete credit reporting, affecting payment history calculations",
                "responsible_field": "actual_payment_amount",
                "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
            })
            return violations  # Early exit for missing value

        # 2. Numeric Check
        try:
            payment = int(str(actual_payment_amount).replace('$', '').replace(',', '').strip())
        except (ValueError, TypeError):
            violations.append({
                **violation_base,
                "violation_name": "Invalid Payment Amount Format",
                "compliance_issue": "Actual Payment Amount Not Numeric",
                "issue_summary": "Actual payment amount must be a numeric value",
                "impact_on_credit_report": "May cause calculation errors in payment history",
                "responsible_field": "actual_payment_amount",
                "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
            })
            return violations  # Early exit for invalid format

        # 3. Negative Payment Check
        if payment < 0:
            violations.append({
                **violation_base,
                "violation_name": "Negative Payment Amount",
                "compliance_issue": "Actual Payment Amount is Negative",
                "issue_summary": "The actual payment amount cannot be negative",
                "impact_on_credit_report": "Incorrectly reports payment amounts, leading to reporting errors",
                "responsible_field": "actual_payment_amount",
                "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
            })
            return violations  # Early exit for negative value

        # # 4. Low Payment Amount for Installment Loans
        # account_type = self.get_field_value(account, "account_type")
        # installment_types = {
        #     "01", "09", "10", "11", "16", "17", "18", "23", "27", "29", "30",
        #     "Auto Loan (Secured)", "Student Loan", "Mortgage", "Installment Loan",
        #     "Debt Consolidation", "Government Secured Loan", "Government Unsecured Loan",
        #     "Secured Loan", "Timeshare Loan", "Appliance/Furniture Loan", "Recreational Vehicle Loan"
        # }
        # if scheduled_payment not in ["N/A", None, "", "-", "-"]:
        #     try:
        #         scheduled = float(str(scheduled_payment).replace('$', '').replace(',', '').strip())
        #         if account_type in installment_types and 0 < payment < scheduled * 0.5:
        #             violations.append({
        #                 **violation_base,
        #                 "violation_name": "Low Payment Amount",
        #                 "compliance_issue": "Actual Payment Amount Lower Than Minimum Due",
        #                 "issue_summary": "The actual payment amount should not be lower than the minimum due unless a partial payment is reported",
        #                 "impact_on_credit_report": "Incorrectly affects the reported minimum payment compliance",
        #                 "responsible_field": "actual_payment_amount",
        #                 "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
        #             })
        #     except (ValueError, TypeError):
        #         pass  # Ignore if scheduled payment is not a valid number

        # 5. Charge-Off Accounts Should Not Have Recent Payments
        if account_status in ["96", "97", "Charge-Off", "Account is in Charge-Off Status"] and payment > 0:
            date_of_last_payment = self.get_field_value(account, "date_of_last_payment")
            chargeoff_date = self.get_field_value(account, "chargeoff_date")
            if date_of_last_payment not in ["N/A", None, "", "-", "-"] and chargeoff_date not in ["N/A", None, "", "-", "-"]:
                try:
                    last_payment = datetime.strptime(date_of_last_payment.split('T')[0], '%Y-%m-%d')
                    co_date = datetime.strptime(chargeoff_date.split('T')[0], '%Y-%m-%d')
                    if last_payment < co_date:
                        violations.append({
                            **violation_base,
                            "violation_name": "Incorrect Payment for Charge-Off",
                            "compliance_issue": "Actual Payment Amount Incorrect for Charge-Off Account",
                            "issue_summary": "Charge-off accounts should not report pre-charge-off payments as current actual payment",
                            "impact_on_credit_report": "Incorrectly affects charge-off reporting and debt collection practices",
                            "responsible_field": "actual_payment_amount",
                            "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
                        })
                except (ValueError, TypeError):
                    pass  # Ignore if dates are invalid

        # 6. Bankruptcy Accounts Should Not Have Payments
        bankruptcy_status = self.get_field_value(account, "bankruptcy_status")
        if bankruptcy_status and payment > 0:
            violations.append({
                **violation_base,
                "violation_name": "Payment on Bankruptcy Account",
                "compliance_issue": "Actual Payment Amount Reported for Bankruptcy Account",
                "issue_summary": "Bankruptcy accounts should not report actual payment amount unless court-ordered payment was made",
                "impact_on_credit_report": "Incorrectly reports bankruptcy repayment amounts",
                "responsible_field": "actual_payment_amount",
                "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
            })

        # 7. Closed/Paid Accounts Should Not Have Recent Payments
        if account_status in ["13", "Paid or Closed Account"] and payment > 0:
            closed_date = self.get_field_value(account, "closed_date")
            date_of_last_payment = self.get_field_value(account, "date_of_last_payment")
            if closed_date not in ["N/A", None, "", "-", "-"] and date_of_last_payment not in ["N/A", None, "", "-", "-"]:
                try:
                    closed = datetime.strptime(closed_date.split('T')[0], '%Y-%m-%d')
                    last_payment = datetime.strptime(date_of_last_payment.split('T')[0], '%Y-%m-%d')
                    days_diff = abs((closed - last_payment).days)
                    if days_diff > 45:  # Allow some processing time
                        violations.append({
                            **violation_base,
                            "violation_name": "Incorrect Payment for Closed Account",
                            "compliance_issue": "Actual Payment Amount Incorrect for Paid Account",
                            "issue_summary": "Paid accounts should reflect the last payment made before closing",
                            "impact_on_credit_report": "Incorrectly reflects the final payment amount on a closed account",
                            "responsible_field": "actual_payment_amount",
                            "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
                        })
                except (ValueError, TypeError):
                    pass  # Ignore if dates are invalid

        return violations






    # def validate_actual_payment_amount(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     actual_payment_amount = self.get_field_value(account, "actual_payment_amount")
    #     scheduled_payment = account.get("monthly_payment", "N/A")
    #     minimum_due = account.get("minimum_due", "N/A") if "minimum_due" in account else scheduled_payment
    #     account_status = account.get("status")
    #     violation_base = self._create_violation_base(account)
        
    #     # Check for missing values
    #     if actual_payment_amount in ["N/A", "-", "—", None, ""]:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Actual Payment Amount",
    #             "compliance_issue": "Actual Payment Amount is Missing",
    #             "issue_summary": "Actual payment amount must be reported",
    #             "impact_on_credit_report": "Causes incomplete credit reporting, affecting payment history calculations",
    #             "responsible_field": "actual_payment_amount",
    #             "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
    #         })
    #         violations.append(violation)
    #         return violations  # Return early if value is missing
            
    #     # Check if value is numeric
    #     try:
    #         payment = float(actual_payment_amount)
    #     except (ValueError, TypeError):
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Invalid Payment Amount Format",
    #             "compliance_issue": "Actual Payment Amount Not Numeric",
    #             "issue_summary": "Actual payment amount must be a numeric value",
    #             "impact_on_credit_report": "May cause calculation errors in payment history",
    #             "responsible_field": "actual_payment_amount",
    #             "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
    #         })
    #         violations.append(violation)
    #         return violations  # Return early if format is invalid
            
    #     # Validate numeric payment amount
    #     if payment < 0:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Negative Payment Amount",
    #             "compliance_issue": "Actual Payment Amount is Negative",
    #             "issue_summary": "The actual payment amount cannot be negative",
    #             "impact_on_credit_report": "Incorrectly reports payment amounts, leading to reporting errors",
    #             "responsible_field": "actual_payment_amount",
    #             "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
    #         })
    #         violations.append(violation)
    #         return violations  # Return early if payment is negative
            
    #     # Check against scheduled payment
    #     if scheduled_payment != "N/A":
    #         try:
    #             scheduled = float(scheduled_payment)
    #             account_type = self.get_field_value(account, "account_type")
                
    #             # For installment loans, extremely low payments might indicate an issue
    #             installment_types = ["01", "09", "10", "11", "16", "17", "18", "23", "27", "29", "30",
    #                               "Auto Loan (Secured)", "Student Loan", "Mortgage", "Installment Loan",
    #                               "Debt Consolidation", "Government Secured Loan", "Government Unsecured Loan",
    #                               "Secured Loan", "Timeshare Loan", "Appliance/Furniture Loan", "Recreational Vehicle Loan"]
                                  
    #             if account_type in installment_types and payment < scheduled * 0.5 and payment > 0:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Low Payment Amount",
    #                     "compliance_issue": "Actual Payment Amount Lower Than Minimum Due",
    #                     "issue_summary": "The actual payment amount should not be lower than the minimum due unless a partial payment is reported",
    #                     "impact_on_credit_report": "Incorrectly affects the reported minimum payment compliance",
    #                     "responsible_field": "actual_payment_amount",
    #                     "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
    #                 })
    #                 violations.append(violation)
    #         except (ValueError, TypeError):
    #             pass
        
    #     # Check for charge-off accounts
    #     if account_status in ["96", "97", "Charge-Off", "Account is in Charge-Off Status"] and payment > 0:
    #         date_of_last_payment = self.get_field_value(account, "date_of_last_payment")
    #         chargeoff_date = account.get("chargeoff_date")
            
    #         if date_of_last_payment != "N/A" and chargeoff_date != "N/A":
    #             try:
    #                 last_payment = datetime.strptime(date_of_last_payment.split('T')[0], '%Y-%m-%d')
    #                 co_date = datetime.strptime(chargeoff_date.split('T')[0], '%Y-%m-%d')
                    
    #                 if last_payment < co_date:
    #                     violation = violation_base.copy()
    #                     violation.update({
    #                         "violation_name": "Incorrect Payment for Charge-Off",
    #                         "compliance_issue": "Actual Payment Amount Incorrect for Charge-Off Account",
    #                         "issue_summary": "Charge-off accounts should not report pre-charge-off payments as current actual payment",
    #                         "impact_on_credit_report": "Incorrectly affects charge-off reporting and debt collection practices",
    #                         "responsible_field": "actual_payment_amount",
    #                         "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
    #                     })
    #                     violations.append(violation)
    #             except ValueError:
    #                 pass
        
    #     # Check for bankruptcy accounts
    #     bankruptcy_status = account.get("bankruptcy_status")
    #     if bankruptcy_status and payment > 0:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Payment on Bankruptcy Account",
    #             "compliance_issue": "Actual Payment Amount Reported for Bankruptcy Account",
    #             "issue_summary": "Bankruptcy accounts should not report actual payment amount unless court-ordered payment was made",
    #             "impact_on_credit_report": "Incorrectly reports bankruptcy repayment amounts",
    #             "responsible_field": "actual_payment_amount",
    #             "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
    #         })
    #         violations.append(violation)
        
    #     # Check for closed/paid accounts
    #     if account_status in ["13", "Paid or Closed Account"] and payment > 0:
    #         closed_date = account.get("closed_date")
    #         date_of_last_payment = self.get_field_value(account, "date_of_last_payment")
            
    #         if closed_date != "N/A" and date_of_last_payment != "N/A":
    #             try:
    #                 closed = datetime.strptime(closed_date.split('T')[0], '%Y-%m-%d')
    #                 last_payment = datetime.strptime(date_of_last_payment.split('T')[0], '%Y-%m-%d')
                    
    #                 days_diff = abs((closed - last_payment).days)
    #                 if days_diff > 45:  # Allow some processing time
    #                     violation = violation_base.copy()
    #                     violation.update({
    #                         "violation_name": "Incorrect Payment for Closed Account",
    #                         "compliance_issue": "Actual Payment Amount Incorrect for Paid Account",
    #                         "issue_summary": "Paid accounts should reflect the last payment made before closing",
    #                         "impact_on_credit_report": "Incorrectly reflects the final payment amount on a closed account",
    #                         "responsible_field": "actual_payment_amount",
    #                         "metro2_field_code": "Actual Payment Amount (Base Segment, Field 16)"
    #                     })
    #                     violations.append(violation)
    #             except ValueError:
    #                 pass
                
    #     return violations

    # def validate_payment_status(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     # payment_status = self.get_field_value(account, "payment_status")
    #     # account_status = account.get("status")
    #     violation_base = self._create_violation_base(account)
        

    #     # # Get payment_status from accountHistories structure
    #     # payment_status = self.get_field_value(account, "payment_status")
    #     # account_status = account.get("account_status")

    # # Only validate for accountHistories records
    #     if account.get("violation_attribute") != "accountHistories":
    #         return violations  # Skip validation for publicRecords/inquiries
        
    # #     # Get payment_status from accountHistories structure only
    # #     payment_status = self.get_field_value(account, "payment_status")
    # #     account_status = account.get("account_status")  # Already in accountHistories context
        
    # #     violation_base = self._create_violation_base(account)


    #     # Map the payment status to standard code first
    #     mapped_status = self._map_payment_status(payment_status)
        
          
    #     if not payment_status or mapped_status == "N/A":
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Payment Status",
    #             "compliance_issue": "Payment Status is Missing",
    #             "issue_summary": "Payment status must be reported",
    #             "impact_on_credit_report": "Causes incomplete credit reporting, affecting credit score calculations",
    #             "responsible_field": "payment_status",
    #             "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #         })
    #         violations.append(violation)
    #     else:
    #         # Use the mapped status for all subsequent checks
    #         payment_status = mapped_status


    #         # Check consistency with account status
    #         if account_status in ["13", "Paid or Closed Account"] and payment_status not in ["13", "Paid", "Closed"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Inconsistent Payment Status",
    #                 "compliance_issue": "Payment Status Inconsistent with Account Status",
    #                 "issue_summary": "Closed accounts should have a corresponding payment status",
    #                 "impact_on_credit_report": "Creates inconsistencies between payment status and account status",
    #                 "responsible_field": "payment_status",
    #                 "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #             })
    #             violations.append(violation)
            
    #         # Check for charge-off accounts
    #         chargeoff_status = account.get("account_status") == "97" or payment_status in ["96", "97", "Charge-Off", "Account is in Charge-Off Status"]
    #         if chargeoff_status:
    #             date_of_first_delinquency = None
    #             payment_history = account.get("payment_history", {}).get("MonthlyPayStatus", [])
    #             for entry in sorted(payment_history, key=lambda x: x.get("date", "")):
    #                 if entry.get("status", "").upper() not in ["C", "U", " ", ""]:
    #                     date_of_first_delinquency = entry.get("date")
    #                     break

    #         if chargeoff_status:
    #             chargeoff_status = account.get("account_status") == "97" or payment_status in ["96", "97", "Charge-Off", "Account is in Charge-Off Status"]
    #             if chargeoff_status:
    #                 date_of_first_delinquency = None
    #                 payment_history = account.get("payment_history", {}).get("MonthlyPayStatus", [])
    #                 for entry in sorted(payment_history, key=lambda x: x.get("date", "")):
    #                     if entry.get("status", "").upper() not in ["C", "U", " ", ""]:
    #                         date_of_first_delinquency = entry.get("date")
    #                         break

    #             if not date_of_first_delinquency or date_of_first_delinquency == "N/A":
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Missing Delinquency for Charge-Off",
    #                     "compliance_issue": "Charge-Off Without Delinquency",
    #                     "issue_summary": "Charge-off accounts require prior delinquency",
    #                     "impact_on_credit_report": "An account cannot be charged off without prior delinquency",
    #                     "responsible_field": "payment_status",
    #                     "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                 })
    #                 violations.append(violation)
            
    #         # Check for bankruptcy accounts
    #         bankruptcy_status = account.get("bankruptcy_status", False)
    #         if bankruptcy_status and payment_status not in ["BK", "Bankruptcy"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Incorrect Bankruptcy Status",
    #                 "compliance_issue": "Bankruptcy Account Incorrect Payment Status",
    #                 "issue_summary": "Bankruptcy accounts should reflect the correct bankruptcy filing status",
    #                 "impact_on_credit_report": "Bankruptcy accounts should have the correct payment status",
    #                 "responsible_field": "payment_status",
    #                 "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #             })
    #             violations.append(violation)
            
    #         # Check for foreclosure accounts
    #         foreclosure_status = account.get("foreclosure_status", False)
    #         if foreclosure_status and payment_status not in ["94", "Foreclosure"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Incorrect Foreclosure Status",
    #                 "compliance_issue": "Foreclosure Account Incorrect Payment Status",
    #                 "issue_summary": "Foreclosure accounts should reflect foreclosure proceedings",
    #                 "impact_on_credit_report": "Foreclosure accounts should have the correct payment status",
    #                 "responsible_field": "payment_status",
    #                 "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #             })
    #             violations.append(violation)
            
    #         # Check payment status against payment history
    #         payment_history = account.get("payment_history", "N/A")
    #         if payment_history != "N/A" and len(payment_history) > 0:
    #             # current_history_status = payment_history.MonthlyPayStatus.status[0] consider date and its format
                
    #             # Current status check
    #             if payment_status in ["11", "Current"] and current_history_status in ["2", "3", "4", "5", "6", "7", "8", "9"]:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Inconsistent Payment Status",
    #                     "compliance_issue": "Payment Status Does Not Match Payment History",
    #                     "issue_summary": "Current payment status contradicts delinquent payment history",
    #                     "impact_on_credit_report": "Inconsistent payment data can lead to incorrect credit score calculations",
    #                     "responsible_field": "payment_status",
    #                     "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                 })
    #                 violations.append(violation)
                
    #             # Delinquent status check  
    #             if payment_status in ["61", "62", "63", "64", "65", "30 Days Past Due", "60 Days Past Due", "90 Days Past Due", "120 Days Past Due", "150 Days Past Due"]:
    #                 status_days = {"61": "30", "62": "60", "63": "90", "64": "120", "65": "150",
    #                              "30 Days Past Due": "30", "60 Days Past Due": "60", "90 Days Past Due": "90",
    #                              "120 Days Past Due": "120", "150 Days Past Due": "150"}
                    
    #                 reported_days = status_days.get(payment_status)
    #                 history_days = {"2": "30", "3": "60", "4": "90", "5": "120", "6": "150", "7": "180"}.get(current_history_status)
                    
    #                 if reported_days and history_days and reported_days != history_days:
    #                     violation = violation_base.copy()
    #                     violation.update({
    #                         "violation_name": "Mismatched Delinquency Status",
    #                         "compliance_issue": "Payment Status Does Not Match Payment History",
    #                         "issue_summary": f"Payment status shows {reported_days} days late but history shows {history_days} days late",
    #                         "impact_on_credit_report": "Inconsistent delinquency reporting can affect credit score accuracy",
    #                         "responsible_field": "payment_status",
    #                         "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                     })
    #                     violations.append(violation)
            
    #         # Check for paid accounts with issues
    #         if payment_status in ["13", "Paid", "Closed"] and account.get("balance", 0) > 0:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Balance on Paid Account",
    #                 "compliance_issue": "Paid Account Reported with Balance",
    #                 "issue_summary": "Paid accounts should not have a remaining balance",
    #                 "impact_on_redit_report": "A paid account should not have a due status or balance",
    #                 "responsible_field": "payment_status",
    #                 "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #             })
    #             violations.append(violation)

    #         # Check for re-aging violations
    #         if account.get("reaging_violation", False):
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Re-aged Account",
    #                 "compliance_issue": "Payment Status Updated to Re-age Debt",
    #                 "issue_summary": "Account status was changed to make old debt appear new",
    #                 "impact_on_credit_report": "Violates FCRA's debt re-aging rules and misleads credit scoring models",
    #                 "responsible_field": "payment_status",
    #                 "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #             })
    #             violations.append(violation)
                
    #     return violations





    def validate_payment_status(self, data: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []
        account_histories = data.get("report", {}).get("accountHistories", [])
        
        # 1. Data Structure Validation
        if not isinstance(account_histories, list):
            return [{
                "violation_name": "Data Structure Error",
                "compliance_issue": "Invalid accountHistories Format",
                "issue_summary": "The 'accountHistories' field must be a list of account dictionaries",
                "impact_on_credit_report": "Prevents proper account validation",
                "responsible_field": "report.accountHistories",
                "metro2_field_code": "N/A"
            }]

        # Status Sets for faster lookups
        PAID_STATUSES = {"Paid", "Closed"}
        CHARGE_OFF_STATUSES = {"Charge-Off", "Chargeoff or Collection"}
        BANKRUPTCY_STATUSES = {"Bankruptcy"}
        FORECLOSURE_STATUSES = {"Repossession or Foreclosure"}
        DELINQUENT_STATUSES = {
            "30 Days Late", "60 Days Late", "90 Days Late",
            "120 Days Late", "150 Days Late", "180 Days Late"
        }

        for account in account_histories:
            violation_base = self._create_violation_base(account)
            
            # 2. Missing Payment Status Check
            raw_status = self.get_field_value(account, "payment_status")
            payment_status = self._map_payment_status(raw_status)
            if not payment_status or payment_status in ["N/A", "", "-", "--"]:
                violations.append({
                    **violation_base,
                    "violation_name": "Missing Payment Status",
                    "compliance_issue": "Required Field Missing",
                    "issue_summary": "Payment status must be reported for all accounts",
                    "impact_on_credit_report": "Prevents accurate payment history analysis",
                    "responsible_field": "payment_status",
                    "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
                })
                continue  # Critical failure, skip remaining checks

            # 3. Account Status Consistency
            account_status = self.get_field_value(account, "account_status")
            if account_status in PAID_STATUSES and payment_status not in PAID_STATUSES:
                violations.append({
                    **violation_base,
                    "violation_name": "Status Inconsistency",
                    "compliance_issue": "Mismatched Account/Payment Status",
                    "issue_summary": "Closed/Paid accounts must have corresponding payment status",
                    "impact_on_credit_report": "Creates conflicting account state information",
                    "responsible_field": "payment_status",
                    "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
                })

            # 4. Charge-Off Validation
            if any(status in CHARGE_OFF_STATUSES for status in [account_status, payment_status]):
                first_delinq_date = self._get_first_delinquency_date(account)
                if not first_delinq_date or first_delinq_date == "N/A":
                    violations.append({
                        **violation_base,
                        "violation_name": "Invalid Charge-Off",
                        "compliance_issue": "Missing Prior Delinquency",
                        "issue_summary": "Charge-off requires documented delinquency history",
                        "impact_on_credit_report": "Violates charge-off reporting requirements",
                        "responsible_field": "payment_history.MonthlyPayStatus",
                        "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
                    })

            # 5. Bankruptcy Validation
            if self.get_field_value(account, "bankruptcy_status") and payment_status not in BANKRUPTCY_STATUSES:
                violations.append({
                    **violation_base,
                    "violation_name": "Invalid Bankruptcy Status",
                    "compliance_issue": "Mismatched Bankruptcy Reporting",
                    "issue_summary": "Bankruptcy accounts must reflect bankruptcy status",
                    "impact_on_credit_report": "Misrepresents bankruptcy protections",
                    "responsible_field": "payment_status",
                    "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
                })

            # 6. Foreclosure Validation
            if self.get_field_value(account, "foreclosure_status") and payment_status not in FORECLOSURE_STATUSES:
                violations.append({
                    **violation_base,
                    "violation_name": "Invalid Foreclosure Status",
                    "compliance_issue": "Mismatched Foreclosure Reporting",
                    "issue_summary": "Foreclosure accounts must reflect foreclosure status",
                    "impact_on_credit_report": "Misrepresents property status",
                    "responsible_field": "payment_status",
                    "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
                })

            # 7. Payment History Consistency
            latest_payment_status = self._get_latest_payment_status(account)
            if latest_payment_status and payment_status == "Current" and latest_payment_status in DELINQUENT_STATUSES:
                violations.append({
                    **violation_base,
                    "violation_name": "Status History Conflict",
                    "compliance_issue": "Current Status with Delinquent History",
                    "issue_summary": "Current status conflicts with recent delinquent history",
                    "impact_on_credit_report": "Misleads credit scoring models",
                    "responsible_field": "payment_status",
                    "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
                })

            # 8. Paid Account Validation
            if payment_status in PAID_STATUSES and int(self.get_field_value(account, "current_balance", 0)) > 0:
                violations.append({
                    **violation_base,
                    "violation_name": "Paid Account Balance",
                    "compliance_issue": "Balance on Closed Account",
                    "issue_summary": "Paid/Closed accounts must have $0 balance",
                    "impact_on_credit_report": "Incorrectly reports outstanding debts",
                    "responsible_field": "payment_status",
                    "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
                })

            # 9. Re-aging Check
            if account.get("reaging_violation"):
                violations.append({
                    **violation_base,
                    "violation_name": "Potential Re-aging",
                    "compliance_issue": "Unjustified Status Update",
                    "issue_summary": "Account status changed without proper justification",
                    "impact_on_credit_report": "Violates FCRA reporting standards",
                    "responsible_field": "payment_status",
                    "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
                })

        return violations

    # Helper methods
    def _get_first_delinquency_date(self, account: Dict[str, Any]) -> Optional[str]:
        payment_history = self.get_field_value(account, "payment_history", {}).get("MonthlyPayStatus", [])
        for entry in sorted(payment_history, key=lambda x: x.get("date", "")):
            status = self._map_payment_status(entry.get("status", ""))
            if status and status != "Current":
                return entry.get("date")
        return None

    def _get_latest_payment_status(self, account: Dict[str, Any]) -> Optional[str]:
        payment_history = self.get_field_value(account, "payment_history", {}).get("MonthlyPayStatus", [])
        if payment_history:
            latest = max(payment_history, key=lambda x: x.get("date", ""), default=None)
            return self._map_payment_status(latest.get("status")) if latest else None
        return None





    # def validate_payment_status(self, data: Dict[str, Any]) -> List[Dict[str, str]]:
    #     """
    #     Validates payment status for each account in accountHistories.

    #     Args:
    #         data: The entire report data dictionary.  This is expected
    #               to contain the 'report' key, and within that,
    #               'accountHistories' which is a list of account dictionaries.

    #     Returns:
    #         A list of violation dictionaries.  Returns an empty list
    #         if no violations are found.
    #     """
    #     violations = []
    #     # Ensure the expected structure exists in the input data
    #     account_histories = data.get("report", {}).get("accountHistories", [])

    #     if not isinstance(account_histories, list):
    #         #  Log this as an error
    #         logger.error("accountHistories is not a list")
    #         return [{"violation_name": "Data Error",
    #                  "compliance_issue": "accountHistories is not a list",
    #                  "issue_summary": "The 'accountHistories' field in the report should be a list of account dictionaries.",
    #                  "impact_on_credit_report": "Cannot validate account data."}]

    #     # Iterate through each account in accountHistories
    #     for account in account_histories:
    #         violation_base = self._create_violation_base(account)  # Create base *inside* the loop

    #         # Get payment_status and account_status from the current account
    #         payment_status = account.get("payment_status")
    #         account_status = account.get("account_status")
    #         mapped_status = self._map_payment_status(payment_status)

    #         if not payment_status or mapped_status == "N/A":
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Missing Payment Status",
    #                 "compliance_issue": "Payment Status is Missing",
    #                 "issue_summary": "Payment status must be reported",
    #                 "impact_on_credit_report": "Causes incomplete credit reporting, affecting credit score calculations",
    #                 "responsible_field": "payment_status",
    #                 "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #             })
    #             violations.append(violation)
    #         else:
    #             payment_status = mapped_status

    #             # Consistency check
    #             if account_status in ["Closed", "Paid"] and payment_status not in ["Paid", "Closed"]:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Inconsistent Payment Status",
    #                     "compliance_issue": "Payment Status Inconsistent with Account Status",
    #                     "issue_summary": "Closed/Paid accounts should have a corresponding payment status",
    #                     "impact_on_credit_report": "Creates inconsistencies between payment status and account status",
    #                     "responsible_field": "payment_status",
    #                     "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                 })
    #                 violations.append(violation)

    #             # Charge-off check
    #             chargeoff_statuses = ["Chargeoff or Collection"]
    #             chargeoff_account = account_status == "Charge-Off" or payment_status in chargeoff_statuses
    #             date_of_first_delinquency = None
    #             if chargeoff_account:
    #                 payment_history = account.get("payment_history", {}).get("MonthlyPayStatus", [])
    #                 sorted_history = sorted(payment_history, key=lambda x: x.get("date", ""))
    #                 for entry in sorted_history:
    #                     status = entry.get("status", "").upper()
    #                     mapped_history_status = self._map_payment_status(status)
    #                     if mapped_history_status not in ["Current", "Unknown", "No Data Provided"]:
    #                         date_of_first_delinquency = entry.get("date")
    #                         break

    #                 if not date_of_first_delinquency or date_of_first_delinquency == "N/A":
    #                     violation = violation_base.copy()
    #                     violation.update({
    #                         "violation_name": "Missing Delinquency for Charge-Off",
    #                         "compliance_issue": "Charge-Off Without Delinquency",
    #                         "issue_summary": "Charge-off accounts require prior delinquency",
    #                         "impact_on_credit_report": "An account cannot be charged off without prior delinquency",
    #                         "responsible_field": "payment_status",
    #                         "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                     })
    #                     violations.append(violation)

    #             # Bankruptcy check
    #             bankruptcy_status = account.get("bankruptcy_status", False)
    #             if bankruptcy_status and payment_status not in ["Bankruptcy"]:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Incorrect Bankruptcy Status",
    #                     "compliance_issue": "Bankruptcy Account Incorrect Payment Status",
    #                     "issue_summary": "Bankruptcy accounts should reflect the correct bankruptcy filing status",
    #                     "impact_on_credit_report": "Bankruptcy accounts should have the correct payment status",
    #                     "responsible_field": "payment_status",
    #                     "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                 })
    #                 violations.append(violation)

    #             # Foreclosure check
    #             foreclosure_status = account.get("foreclosure_status", False)
    #             if foreclosure_status and payment_status not in ["Repossession or Foreclosure"]:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Incorrect Foreclosure Status",
    #                     "compliance_issue": "Foreclosure Account Incorrect Payment Status",
    #                     "issue_summary": "Foreclosure accounts should reflect foreclosure proceedings",
    #                     "impact_on_credit_report": "Foreclosure accounts should have the correct payment status",
    #                     "responsible_field": "payment_status",
    #                     "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                 })
    #                 violations.append(violation)

    #             # Payment history check
    #             payment_history_data = account.get("payment_history", "N/A")
    #             if payment_history_data != "N/A" and payment_history_data:
    #                 monthly_pay_status = payment_history_data.get("MonthlyPayStatus", [])
    #                 if monthly_pay_status:
    #                     latest_entry = max(monthly_pay_status, key=lambda x: x.get("date", ""), default=None)
    #                     if latest_entry:
    #                         current_history_status = self._map_payment_status(latest_entry.get("status"))

    #                         if payment_status == "Current" and current_history_status not in ["Current", "--", "-", " ", "Unknown",
    #                                                                                        "No Data Provided"]:
    #                             violation = violation_base.copy()
    #                             violation.update({
    #                                 "violation_name": "Inconsistent Payment Status",
    #                                 "compliance_issue": "Payment Status Does Not Match Payment History",
    #                                 "issue_summary": "Current payment status contradicts delinquent payment history",
    #                                 "impact_on_credit_report": "Inconsistent payment data can lead to incorrect credit score calculations",
    #                                 "responsible_field": "payment_status",
    #                                 "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                             })
    #                             violations.append(violation)

    #                         # Delinquency check
    #                         delinquent_statuses = {
    #                             "30 Days Late": "30",
    #                             "60 Days Late": "60",
    #                             "90 Days Late": "90",
    #                             "120 Days Late": "120",
    #                             "150 Days Late": "150"
    #                         }
    #                         if payment_status in delinquent_statuses:
    #                             reported_days = delinquent_statuses.get(payment_status)
    #                             history_days = {
    #                                 "30 Days Late": "30",
    #                                 "60 Days Late": "60",
    #                                 "90 Days Late": "90",
    #                                 "120 Days Late": "120",
    #                                 "150 Days Late": "150",
    #                                 "180 Days Late": "180"
    #                             }.get(current_history_status)

    #                             if reported_days and history_days and reported_days != history_days:
    #                                 violation = violation_base.copy()
    #                                 violation.update({
    #                                     "violation_name": "Mismatched Delinquency Status",
    #                                     "compliance_issue": "Payment Status Does Not Match Payment History",
    #                                     "issue_summary": f"Payment status shows {reported_days} days late but history shows {history_days} days late",
    #                                     "impact_on_credit_report": "Inconsistent delinquency reporting can affect credit score accuracy",
    #                                     "responsible_field": "payment_status",
    #                                     "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                                 })
    #                                 violations.append(violation)

    #             # Balance on paid account
    #             if payment_status in ["Paid", "Closed"] and account.get("balance", 0) > 0:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Balance on Paid Account",
    #                     "compliance_issue": "Paid Account Reported with Balance",
    #                     "issue_summary": "Paid accounts should not have a remaining balance",
    #                     "impact_on_credit_report": "A paid account should not have a due status or balance",
    #                     "responsible_field": "payment_status",
    #                     "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                 })
    #                 violations.append(violation)

    #             # Re-aging
    #             if account.get("reaging_violation", False):
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Re-aged Account",
    #                     "compliance_issue": "Payment Status Updated to Re-age Debt",
    #                     "issue_summary": "Account status was changed to make old debt appear new",
    #                     "impact_on_credit_report": "Violates FCRA's debt re-aging rules and misleads credit scoring models",
    #                     "responsible_field": "payment_status",
    #                     "metro2_field_code": "Payment Rating (Base Segment, Field 17B)"
    #                 })
    #                 violations.append(violation)
    #     return violations






    
    # def validate_date_reported(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     date_last_reported = account.get("last_reported")
    #     violation_base = self._create_violation_base(account)

    #     # Check if the last reported date is missing or blank
    #     # if not date_last_reported or str(date_last_reported).strip() in ["", "N/A", "-", "--"]:
    #     if date_last_reported and date_last_reported not in ["-", "--", ""]:
    #             return violations  # Return empty violations if valid
    #             else:
    #         violations.append({
    #             **violation_base,
    #             "violation_name": "Missing Date Last Reported--",
    #             "compliance_issue": "Required Field Missing",
    #             "issue_summary": "Last reported date must be provided",
    #             "impact_on_credit_report": "Prevents accurate account status tracking",
    #             "responsible_field": "last_reported",
    #             "metro2_field_code": "Date of Last Activity (Base Segment, Field 18)"
    #         })

    #     return violations


    def validate_date_reported(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []

        # Get the date using consistent method
        date_last_reported = account.get("last_reported")
        account_open_date = account.get("date_opened")
        violation_base = self._create_violation_base(account)

        # Helper function for safe date parsing
        def parse_date(date_str: Any) -> Optional[datetime]:
            if date_str is None:
                return None
                
            # Convert to string and clean
            str_value = str(date_str).strip()
            if str_value in ["", "N/A", "-", "--"]:
                return None
                
            try:
                clean_str = str_value.split('T')[0]
                return datetime.strptime(clean_str, '%Y-%m-%d')
            except (ValueError, TypeError):
                return None

        # 1. Missing Date Check - FIXED: more precise check
        null_values = {"", "N/A", "-", "--"}
        if date_last_reported is None or (isinstance(date_last_reported, str) and date_last_reported.strip() in null_values):
            violations.append({
                **violation_base,
                "violation_name": "Missing Date Reported-------",
                "compliance_issue": "Date Reported is Missing",
                "issue_summary": "The date reported field is missing from the Metro-2 file",
                "impact_on_credit_report": "Creates incomplete reporting record, affecting data accuracy",
                "responsible_field": "last_reported",
                "metro2_field_code": "Date of Last Activity (Base Segment, Field 18)"
            })
            return violations  # Critical failure, stop checks

        # 2. Date Format Validation
        reported_dt = parse_date(date_last_reported)
        if not reported_dt:
            violations.append({
                **violation_base,
                "violation_name": "Invalid Date Format",
                "compliance_issue": "Invalid Date Reported Format",
                "issue_summary": f"The date reported '{date_last_reported}' is not in a valid format",
                "impact_on_credit_report": "May cause data processing errors",
                "responsible_field": "last_reported",
                "metro2_field_code": "Date of Last Activity (Base Segment, Field 18)"
            })
            return violations  # Stop further checks

        # Rest of your validation logic remains the same
        current_dt = datetime.now()

        # 3. Future Date Check
        if reported_dt > current_dt:
            violations.append({
                **violation_base,
                "violation_name": "Future Date Reported",
                "compliance_issue": "Date Reported is in the Future",
                "issue_summary": "The date reported cannot be a future date",
                "impact_on_credit_report": "Incorrectly suggests an account update later than it actually occurred",
                "responsible_field": "last_reported",
                "metro2_field_code": "Date of Last Activity (Base Segment, Field 18)"
            })

        # 4. Account Open Date Validation
        open_dt = parse_date(account_open_date)
        if open_dt and reported_dt < open_dt:
            violations.append({
                **violation_base,
                "violation_name": "Invalid Date Sequence",
                "compliance_issue": "Date Reported Before Account Open Date",
                "issue_summary": "The date reported cannot be earlier than the account open date",
                "impact_on_credit_report": "Incorrectly suggests an account update before it was opened, causing inconsistencies",
                "responsible_field": "last_reported",
                "metro2_field_code": "Date of Last Activity (Base Segment, Field 18)"
            })

        # 5. Stale Data Check
        stale_threshold = 90  # Days
        days_since_reported = (current_dt - reported_dt).days
        if days_since_reported > stale_threshold:
            violations.append({
                **violation_base,
                "violation_name": "Outdated Reporting",
                "compliance_issue": "Date Reported is Over 90 Days Old",
                "issue_summary": "Account information should be updated at least quarterly",
                "impact_on_credit_report": "Outdated account information may not reflect current status",
                "responsible_field": "last_reported",
                "metro2_field_code": "Date of Last Activity (Base Segment, Field 18)"
            })

        return violations











    # def validate_date_reported(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     # date_reported = account.get("last_reported", "N/A")
    #     # violation_base = self._create_violation_base(account)

    #     # Only validate for accountHistories records
    #     if account.get("violation_attribute") != "accountHistories":
    #         return violations  # Skip validation for publicRecords/inquiries

    #     # Get date_reported from accountHistories structure only
    #     date_reported = self.get_field_value(account, "last_reported")
    #     account_open_date = self.get_field_value(account, "date_opened")
    #     violation_base = self._create_violation_base(account)

        
    #     if not date_reported or date_reported == "N/A":
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Date Reported",
    #             "compliance_issue": "Date Reported is Missing",
    #             "issue_summary": "The date reported field is missing from the Metro-2 file",
    #             "impact_on_credit_report": "Creates incomplete reporting record, affecting data accuracy",
    #             "responsible_field": "last_reported",
    #             "metro2_field_code": "Date of Last Activity (Not explicitly defined, inferred from Payment History)"
    #         })
    #         violations.append(violation)
    #     else:
    #         try:
    #             reported_date = datetime.strptime(date_reported.split('T')[0], '%Y-%m-%d')
    #             current_date = datetime.now()
                
    #             # Check future date
    #             if reported_date > current_date:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Future Date Reported",
    #                     "compliance_issue": "Date Reported is in the Future",
    #                     "issue_summary": "The date reported cannot be a future date",
    #                     "impact_on_credit_report": "Incorrectly suggests an account update later than it actually occurred",
    #                     "responsible_field": "last_reported",
    #                     "metro2_field_code": "Date of Last Activity (Not explicitly defined, inferred from Payment History)"
    #                 })
    #                 violations.append(violation)
                
    #             # Check if reported before opened
    #             # account_open_date = self.get_field_value(account, "date_opened")
    #             if account_open_date and account_open_date != "N/A":
    #                 open_date = datetime.strptime(account_open_date.split('T')[0], '%Y-%m-%d')
    #                 if reported_date < open_date:
    #                     violation = violation_base.copy()
    #                     violation.update({
    #                         "violation_name": "Invalid Date Sequence",
    #                         "compliance_issue": "Date Reported Before Account Open Date",
    #                         "issue_summary": "The date reported cannot be earlier than the account open date",
    #                         "impact_on_credit_report": "Incorrectly suggests an account update before it was opened, causing inconsistencies",
    #                         "responsible_field": "last_reported",
    #                         "metro2_field_code": "Date of Last Activity (Not explicitly defined, inferred from Payment History)"
    #                     })
    #                     violations.append(violation)
                
    #             # Check for outdated reporting
    #             days_since_reported = (current_date - reported_date).days
    #             if days_since_reported > 90:
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": "Outdated Reporting",
    #                     "compliance_issue": "Date Reported is Over 90 Days Old",
    #                     "issue_summary": "Account information should be updated at least quarterly",
    #                     "impact_on_credit_report": "Outdated account information may not reflect current status",
    #                     "responsible_field": "last_reported",
    #                     "metro2_field_code": "Date of Last Activity (Not explicitly defined, inferred from Payment History)"
    #                 })
    #                 violations.append(violation)
                
    #         except ValueError:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Invalid Date Format",
    #                 "compliance_issue": "Invalid Date Reported Format",
    #                 "issue_summary": "The date reported is not in a valid format",
    #                 "impact_on_credit_report": "May cause data processing errors",
    #                 "responsible_field": "last_reported",
    #                 "metro2_field_code": "Date of Last Activity (Not explicitly defined, inferred from Payment History)"
    #             })
    #             violations.append(violation)
            
    #     return violations
    




    def validate_special_comment(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        violations = []
        special_comment = self.get_field_value(account, "comments")
        account_status = self.get_field_value(account, "account_status")
        payment_status = self.get_field_value(account, "payment_status")
        violation_base = self._create_violation_base(account)
        
        # Define null-like values
        NULL_VALUES = {"N/A", "", "-", "--"}
        
        # Only check if special comment is provided
        if special_comment is not None and str(special_comment).strip() not in NULL_VALUES:
            # Check for valid code
            if special_comment not in self.valid_special_comments:
                violations.append({
                    **violation_base,
                    "violation_name": "Invalid Special Comment",
                    "compliance_issue": f"Special Comment '{special_comment}' is Invalid",
                    "issue_summary": "Special comment must use valid Metro-2 codes",
                    "impact_on_credit_report": "May result in incorrect account notation",
                    "responsible_field": "comments",
                    "metro2_field_code": "Special Comment (Base Segment, Field 19)"
                })
            
            # Check consistency with account status
            if account_status in ["13", "Paid or Closed Account"] and special_comment == "D":
                violations.append({
                    **violation_base,
                    "violation_name": "Inconsistent Special Comment",
                    "compliance_issue": "Dispute Comment on Closed Account",
                    "issue_summary": "Closed accounts with dispute comment require investigation results",
                    "impact_on_credit_report": "May violate dispute handling regulations under FCRA",
                    "responsible_field": "comments",
                    "metro2_field_code": "Special Comment (Base Segment, Field 19)"
                })
            
            # Check for fraud indicator consistency
            fraud_indicator = self.get_field_value(account, "fraud_indicator") or self.get_field_value(account, "identity_theft_indicator")
            if fraud_indicator and special_comment != "M":
                violations.append({
                    **violation_base,
                    "violation_name": "Missing Fraud Comment",
                    "compliance_issue": "Fraudulent Account Without Proper Comment",
                    "issue_summary": "Accounts flagged as fraud should have 'Fraudulent Account' special comment",
                    "impact_on_credit_report": "Fraud status mismatch violates accurate reporting requirements",
                    "responsible_field": "comments",
                    "metro2_field_code": "Special Comment (Base Segment, Field 19)"
                })
            
            # Check for bankruptcy consistency
            bankruptcy_status = self.get_field_value(account, "bankruptcy_status")
            if bankruptcy_status and special_comment not in ["I", "T"]:
                violations.append({
                    **violation_base,
                    "violation_name": "Missing Bankruptcy Comment",
                    "compliance_issue": "Bankruptcy Status Mismatch",
                    "issue_summary": "Accounts in bankruptcy should be marked with appropriate bankruptcy comment",
                    "impact_on_credit_report": "Accounts in bankruptcy should include correct special comment",
                    "responsible_field": "comments",
                    "metro2_field_code": "Special Comment (Base Segment, Field 19)"
                })
            
            # Check for foreclosure consistency
            foreclosure_status = self.get_field_value(account, "foreclosure_status")
            if foreclosure_status and special_comment not in ["N", "O"]:
                violations.append({
                    **violation_base,
                    "violation_name": "Missing Foreclosure Comment",
                    "compliance_issue": "Foreclosure Status Mismatch",
                    "issue_summary": "Foreclosure accounts should be marked with appropriate comment",
                    "impact_on_credit_report": "Accounts in foreclosure should reflect 'Foreclosure Started' or 'Foreclosure Completed'",
                    "responsible_field": "comments",
                    "metro2_field_code": "Special Comment (Base Segment, Field 19)"
                })
            
            # Check for charge-off consistency
            if payment_status in ["96", "97", "Charge-Off", "Account is in Charge-Off Status"] and special_comment != "W":
                violations.append({
                    **violation_base,
                    "violation_name": "Missing Charge-Off Comment",
                    "compliance_issue": "Charge-Off Without Comment",
                    "issue_summary": "Charge-off accounts should include a 'Debt Charged-Off' comment",
                    "impact_on_credit_report": "Ensure charged-off accounts have correct special comment",
                    "responsible_field": "comments",
                    "metro2_field_code": "Special Comment (Base Segment, Field 19)"
                })
        else:
            # Check for required special comments
            if payment_status in ["96", "97", "Charge-Off", "Account is in Charge-Off Status"]:
                violations.append({
                    **violation_base,
                    "violation_name": "Missing Special Comment",
                    "compliance_issue": "Charge-Off Account Missing Special Comment",
                    "issue_summary": "Charge-off accounts require special comment code",
                    "impact_on_credit_report": "Required special comments are missing for charged-off accounts",
                    "responsible_field": "comments",
                    "metro2_field_code": "Special Comment (Base Segment, Field 19)"
                })
            
            if self.get_field_value(account, "dispute"):
                violations.append({
                    **violation_base,
                    "violation_name": "Missing Dispute Comment",
                    "compliance_issue": "Disputed Account Missing Special Comment",
                    "issue_summary": "Disputed accounts must be marked with 'Account in Dispute'",
                    "impact_on_credit_report": "Accounts in dispute should be marked with 'Account in Dispute' special comment",
                    "responsible_field": "comments",
                    "metro2_field_code": "Special Comment (Base Segment, Field 19)"
                })

        return violations











    # def validate_special_comment(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     violations = []
    #     special_comment = account.get("comments", "N/A")
    #     account_status = account.get("account_status")
    #     payment_status = self.get_field_value(account, "payment_status")
    #     violation_base = self._create_violation_base(account)
        
    #     # Only check if special comment is provided
    #     if special_comment != "N/A", "", "-", "--":
    #         # Check for valid code
    #         if special_comment not in self.valid_special_comments:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Invalid Special Comment",
    #                 "compliance_issue": f"Special Comment '{special_comment}' is Invalid",
    #                 "issue_summary": "Special comment must use valid Metro-2 codes",
    #                 "impact_on_credit_report": "May result in incorrect account notation",
    #                 "responsible_field": "special_comment",
    #                 "metro2_field_code": "Special Comment (Base Segment, Field 19)"
    #             })
    #             violations.append(violation)
            
    #         # Check consistency with account status
    #         if account_status in ["13", "Paid or Closed Account"] and special_comment == "D":
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Inconsistent Special Comment",
    #                 "compliance_issue": "Dispute Comment on Closed Account",
    #                 "issue_summary": "Closed accounts with dispute comment require investigation results",
    #                 "impact_on_credit_report": "May violate dispute handling regulations under FCRA",
    #                 "responsible_field": "special_comment",
    #                 "metro2_field_code": "Special Comment (Base Segment, Field 19)"
    #             })
    #             violations.append(violation)
            
    #         # Check for fraud indicator consistency
    #         fraud_indicator = account.get("fraud_indicator", False) or account.get("identity_theft_indicator", False)
    #         if fraud_indicator and special_comment != "M":
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Missing Fraud Comment",
    #                 "compliance_issue": "Fraudulent Account Without Proper Comment",
    #                 "issue_summary": "Accounts flagged as fraud should have 'Fraudulent Account' special comment",
    #                 "impact_on_credit_report": "Fraud status mismatch violates accurate reporting requirements",
    #                 "responsible_field": "special_comment",
    #                 "metro2_field_code": "Special Comment (Base Segment, Field 19)"
    #             })
    #             violations.append(violation)
            
    #         # Check for bankruptcy consistency
    #         bankruptcy_status = account.get("bankruptcy_status", False)
    #         if bankruptcy_status and special_comment not in ["I", "T"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Missing Bankruptcy Comment",
    #                 "compliance_issue": "Bankruptcy Status Mismatch",
    #                 "issue_summary": "Accounts in bankruptcy should be marked with appropriate bankruptcy comment",
    #                 "impact_on_credit_report": "Accounts in bankruptcy should include correct special comment",
    #                 "responsible_field": "special_comment",
    #                 "metro2_field_code": "Special Comment (Base Segment, Field 19)"
    #             })
    #             violations.append(violation)
            
    #         # Check for foreclosure consistency
    #         foreclosure_status = account.get("foreclosure_status", False)
    #         if foreclosure_status and special_comment not in ["N", "O"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Missing Foreclosure Comment",
    #                 "compliance_issue": "Foreclosure Status Mismatch",
    #                 "issue_summary": "Foreclosure accounts should be marked with appropriate comment",
    #                 "impact_on_credit_report": "Accounts in foreclosure should reflect 'Foreclosure Started' or 'Foreclosure Completed'",
    #                 "responsible_field": "special_comment",
    #                 "metro2_field_code": "Special Comment (Base Segment, Field 19)"
    #             })
    #             violations.append(violation)
            
    #         # Check for charge-off consistency
    #         if payment_status in ["96", "97", "Charge-Off", "Account is in Charge-Off Status"] and special_comment != "W":
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Missing Charge-Off Comment",
    #                 "compliance_issue": "Charge-Off Without Comment",
    #                 "issue_summary": "Charge-off accounts should include a 'Debt Charged-Off' comment",
    #                 "impact_on_credit_report": "Ensure charged-off accounts have correct special comment",
    #                 "responsible_field": "special_comment",
    #                 "metro2_field_code": "Special Comment (Base Segment, Field 19)"
    #             })
    #             violations.append(violation)
    #     else:
    #         # Check for required special comments
    #         if payment_status in ["96", "97", "Charge-Off", "Account is in Charge-Off Status"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Missing Special Comment",
    #                 "compliance_issue": "Charge-Off Account Missing Special Comment",
    #                 "issue_summary": "Charge-off accounts require special comment code",
    #                 "impact_on_credit_report": "Required special comments are missing for charged-off accounts",
    #                 "responsible_field": "special_comment",
    #                 "metro2_field_code": "Special Comment (Base Segment, Field 19)"
    #             })
    #             violations.append(violation)
            
    #         if account.get("dispute", False):
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Missing Dispute Comment",
    #                 "compliance_issue": "Disputed Account Missing Special Comment",
    #                 "issue_summary": "Disputed accounts must be marked with 'Account in Dispute'",
    #                 "impact_on_credit_report": "Accounts in dispute should be marked with 'Account in Dispute' special comment",
    #                 "responsible_field": "special_comment",
    #                 "metro2_field_code": "Special Comment (Base Segment, Field 19)"
    #             })
    #             violations.append(violation)

    #     return violations






    def validate_consumer_info(self, consumer_data: Dict[str, Any]) -> List[Dict[str, str]]:
        """Validate consumer personal information fields."""
        violations = []
        violation_base = self._create_violation_base(consumer_data)
        
        # Get bureau_code from account data (assuming it's available in consumer_data)
        bureau_code = self.get_field_value(consumer_data, "account_ownership") or "Individual"

        
        # Determine ECOA code from mapping
        ecoa_code = self._map_bureau_code_to_ecoa(bureau_code)
        consumer_data["ecoa_code"] = ecoa_code

        # 1. Required name fields
        surname = self.get_field_value(consumer_data, "surname")
        if not surname or str(surname).strip() in ["", "N/A", "-", "--"]:
            violations.append({
                **violation_base,
                "violation_name": "Missing Surname",
                "compliance_issue": "Surname is required in J1/J2 segment",
                "issue_summary": "Consumer surname must be reported",
                "impact_on_credit_report": "Incomplete consumer identification may cause reporting errors",
                "responsible_field": "surname",
                "metro2_field_code": "J1/J2 Segment"
            })
        
        first_name = self.get_field_value(consumer_data, "first_name")
        if not first_name or str(first_name).strip() in ["", "N/A", "-", "--"]:
            violations.append({
                **violation_base,
                "violation_name": "Missing First Name",
                "compliance_issue": "First name is required in J1/J2 segment",
                "issue_summary": "Consumer first name must be reported",
                "impact_on_credit_report": "Incomplete consumer identification may cause reporting errors",
                "responsible_field": "first_name",
                "metro2_field_code": "J1/J2 Segment"
            })

        # 2. SSN validation
        ssn = self.get_field_value(consumer_data, "ssn", "")
        if ssn:
            # Remove any hyphens or spaces for validation
            clean_ssn = str(ssn).replace("-", "").replace(" ", "").strip()
            if not (clean_ssn.isdigit() and len(clean_ssn) == 9):
                violations.append({
                    **violation_base,
                    "violation_name": "Invalid SSN Format",
                    "compliance_issue": "SSN must contain exactly 9 numeric digits",
                    "issue_summary": "Social Security Number format is invalid",
                    "impact_on_credit_report": "Incorrect SSN may cause consumer matching errors",
                    "responsible_field": "ssn",
                    "metro2_field_code": "J1/J2 Segment"
                })

        # 3. Date of Birth validation
        dob = self.get_field_value(consumer_data, "date_of_birth", "")
        if dob:
            # Handle different date formats
            try:
                if isinstance(dob, str):
                    # Check if it's already in MMDDYYYY format
                    if dob.isdigit() and len(dob) == 8:
                        pass  # Valid format
                    else:
                        # Try to parse as ISO date
                        date_str = dob.split('T')[0] if 'T' in dob else dob
                        parsed_date = datetime.strptime(date_str, '%Y-%m-%d')
                        # Verify it's a reasonable date (not future, not too old)
                        if parsed_date > datetime.now() or parsed_date.year < 1900:
                            raise ValueError("Date out of reasonable range")
                else:
                    raise ValueError("DOB must be a string")
            except (ValueError, TypeError):
                violations.append({
                    **violation_base,
                    "violation_name": "Invalid DOB Format",
                    "compliance_issue": "Date of birth must be in a valid format",
                    "issue_summary": f"Date of birth '{dob}' is not in a valid format",
                    "impact_on_credit_report": "Incorrect DOB may affect age-related credit calculations",
                    "responsible_field": "date_of_birth",
                    "metro2_field_code": "J1/J2 Segment"
                })

        # 4. ECOA Code validation
        valid_ecoa_codes = {"1", "2", "T", "W", "I", "M", "Z", "S", "C", "A"}
        if ecoa_code not in valid_ecoa_codes:
            violations.append({
                **violation_base,
                "violation_name": "Invalid ECOA Code",
                "compliance_issue": f"ECOA code '{ecoa_code}' is not valid",
                "issue_summary": f"ECOA code must be one of: {', '.join(sorted(valid_ecoa_codes))}",
                "impact_on_credit_report": "Incorrect ECOA code may misrepresent account responsibility",
                "responsible_field": "ecoa_code",
                "metro2_field_code": "J1/J2 Segment"
            })

        # 5. Consumer Information Indicator validation
        cii = self.get_field_value(consumer_data, "consumer_info_indicator", "")
        valid_cii = {"C", "K", "W", "Z", "Q", "B", "H", "O", "G", ""}
        if cii and cii not in valid_cii:
            violations.append({
                **violation_base,
                "violation_name": "Invalid Consumer Info Indicator",
                "compliance_issue": f"Consumer info indicator '{cii}' is not valid",
                "issue_summary": "Consumer info indicator must be one of: C,K,W,Z,Q,B,H,O,G or empty",
                "impact_on_credit_report": "Incorrect indicator may affect special handling requirements",
                "responsible_field": "consumer_info_indicator",
                "metro2_field_code": "J1/J2 Segment"
            })

        # 6. J2 segment address validation
        if self.get_field_value(consumer_data, "segment") == "J2":
            required_fields = {
                "address_1": "First Line of Address",
                "city": "City",
                "state": "State",
                "postal_code": "Postal/ZIP Code"
            }
            
            for field, display_name in required_fields.items():
                value = self.get_field_value(consumer_data, field)
                if not value or str(value).strip() in ["", "N/A", "-", "--"]:
                    violations.append({
                        **violation_base,
                        "violation_name": f"Missing {display_name}",
                        "compliance_issue": f"{display_name} is required in J2 segment",
                        "issue_summary": f"J2 segment must include {display_name.lower()}",
                        "impact_on_credit_report": "Incomplete address may prevent proper consumer identification",
                        "responsible_field": field,
                        "metro2_field_code": "J2 Segment"
                    })
                
        return violations





    # def validate_consumer_info(self, consumer_data: Dict[str, Any]) -> List[Dict[str, str]]:
    #     """Validate consumer personal information fields."""
    #     violations = []
    #     violation_base = self._create_violation_base(consumer_data)
        
    #     # Get bureau_code from account data (assuming it's available in consumer_data)
    #     bureau_code = consumer_data.get("bureau_code", "Individual")  # Default if missing
        
    #     # Determine ECOA code from mapping
    #     ecoa_code = self._map_bureau_code_to_ecoa(bureau_code)
    #     consumer_data["ecoa_code"] = ecoa_code

    #     # Required name fields
    #     if not consumer_data.get("surname"):
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Surname",
    #             "compliance_issue": "Surname is required in J1/J2 segment",
    #             "issue_summary": "Consumer surname must be reported",
    #             "impact_on_credit_report": "Incomplete consumer identification may cause reporting errors",
    #             "responsible_field": "surname",
    #             "metro2_field_code": "J1/J2 Segment"
    #         })
    #         violations.append(violation)
        
    #     if not consumer_data.get("first_name"):
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing First Name",
    #             "compliance_issue": "First name is required in J1/J2 segment",
    #             "issue_summary": "Consumer first name must be reported",
    #             "impact_on_credit_report": "Incomplete consumer identification may cause reporting errors",
    #             "responsible_field": "first_name",
    #             "metro2_field_code": "J1/J2 Segment"
    #         })
    #         violations.append(violation)

    #     # SSN validation
    #     ssn = consumer_data.get("ssn", "")
    #     if not (ssn.isdigit() and len(ssn) == 9):
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Invalid SSN Format",
    #             "compliance_issue": "SSN must contain exactly 9 numeric digits",
    #             "issue_summary": "Social Security Number format is invalid",
    #             "impact_on_credit_report": "Incorrect SSN may cause consumer matching errors",
    #             "responsible_field": "ssn",
    #             "metro2_field_code": "J1/J2 Segment"
    #         })
    #         violations.append(violation)

    #     # Date of Birth validation
    #     dob = consumer_data.get("date_of_birth", "")
    #     if not (dob.isdigit() and len(dob) == 8):
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Invalid DOB Format",
    #             "compliance_issue": "Date of birth must be in MMDDYYYY format",
    #             "issue_summary": "Date of birth format is invalid",
    #             "impact_on_credit_report": "Incorrect DOB may affect age-related credit calculations",
    #             "responsible_field": "date_of_birth",
    #             "metro2_field_code": "J1/J2 Segment"
    #         })
    #         violations.append(violation)

    #     # ECOA Code validation
    #     valid_ecoa_codes = {"1", "2", "T", "W", "I", "M", "Z", "S", "C", "A"}
    #     if ecoa_code not in valid_ecoa_codes:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Invalid ECOA Code",
    #             "compliance_issue": f"ECOA code '{ecoa_code}' is not valid",
    #             "issue_summary": f"ECOA code must be one of: {', '.join(sorted(valid_ecoa_codes))}",
    #             "impact_on_credit_report": "Incorrect ECOA code may misrepresent account responsibility",
    #             "responsible_field": "ecoa_code",
    #             "metro2_field_code": "J1/J2 Segment"
    #         })
    #         violations.append(violation)

    #     # Consumer Information Indicator validation
    #     cii = consumer_data.get("consumer_info_indicator", "")
    #     valid_cii = {"C", "K", "W", "Z", "Q", "B", "H", "O", "G", ""}
    #     if cii and cii not in valid_cii:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Invalid Consumer Info Indicator",
    #             "compliance_issue": f"Consumer info indicator '{cii}' is not valid",
    #             "issue_summary": "Consumer info indicator must be one of: C,K,W,Z,Q,B,H,O,G or empty",
    #             "impact_on_credit_report": "Incorrect indicator may affect special handling requirements",
    #             "responsible_field": "consumer_info_indicator",
    #             "metro2_field_code": "J1/J2 Segment"
    #         })
    #         violations.append(violation)

    #     # J2 segment address validation
    #     if consumer_data.get("segment") == "J2":
    #         required_fields = {
    #             "address_1": "First Line of Address",
    #             "city": "City",
    #             "state": "State",
    #             "postal_code": "Postal/ZIP Code"
    #         }
            
    #         for field, display_name in required_fields.items():
    #             if not consumer_data.get(field):
    #                 violation = violation_base.copy()
    #                 violation.update({
    #                     "violation_name": f"Missing {display_name}",
    #                     "compliance_issue": f"{display_name} is required in J2 segment",
    #                     "issue_summary": f"J2 segment must include {display_name.lower()}",
    #                     "impact_on_credit_report": "Incomplete address may prevent proper consumer identification",
    #                     "responsible_field": field,
    #                     "metro2_field_code": "J2 Segment"
    #                 })
    #                 violations.append(violation)

                
    #     return violations

    def validate_all(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        """Run all Metro-2 validations on an account with proper None handling."""
        violations = []
        
        # Wrap each validation in try-except and ensure list return
        validation_methods = [
            self.validate_account_type,
            self.validate_date_opened,
            self.validate_credit_limit,
            self.validate_payment_history,
            self.validate_terms_duration,
            self.validate_scheduled_payment,
            self.validate_current_balance,
            self.validate_amount_past_due_1,
            self.validate_amount_past_due,
            self.validate_highest_credit,
            # self.validate_date_of_first_delinquency,
            self.validate_delinquency_via_payment_history,
            self.validate_date_of_last_payment,
            self.validate_account_number,
            self.validate_terms_frequency,
            self.validate_actual_payment_amount,
            self.validate_payment_status,
            self.validate_date_reported,
            self.validate_special_comment,
            self.validate_consumer_info
        ]
        
        for method in validation_methods:
            try:
                result = method(account)
                if isinstance(result, list):
                    violations.extend(result)
                else:
                    logger.warning(f"Validation method {method.__name__} returned non-list: {type(result)}")
            except Exception as e:
                logger.error(f"Error in {method.__name__}: {str(e)}")
        
        return violations



class FCRAValidator:
    """Validates FCRA compliance based on documentation rules."""
    def __init__(self):
        self.reporting_limits = {
            "collections": 7,  # years
            "charge_offs": 7,  # years
            "late_payments": 7,  # years
            "tax_liens": 7,  # years
            "civil_judgments": 7,  # years
            "bankruptcies": 10,  # years for Chapter 7,11,12
            "paid_tax_liens": 7,  # years from payment date
            "civil_suits": 7  # years
        }


        self.ecoa_map = {
            "Individual": "1",
            "Joint": "2", 
            "Authorized User": "T",
            "Co-signer": "W",
            "Guarantor": "W",
            "Maker": "M",
            "Co-maker": "C",
            "Shared": "S",
            "Deceased": "Z",
            "Association": "A"
        }
        


    def __init__(self):
            # Field mapping for different possible field names
            self.field_mappings = {
                "account_type": ["account_type", "type_of_account", "account_category"],
                "payment_status": ["payment_status", "payment_rating", "account_status"],
                "credit_limit": ["credit_limit", "credit_line_amount", "max_credit"],
                "date_opened": ["opened_date", "date_opened", "account_opened_date"],
                "highest_credit": ["highest_credit", "highest_balance", "original_loan_amount", "max_amount"],
                "date_of_first_delinquency": ["date_of_first_delinquency", "first_delinquency_date", "initial_delinquency_date"],
                "date_of_last_payment": ["date_of_last_payment", "last_payment_date"],
                "actual_payment_amount": ["actual_payment_amount", "payment_amount", "last_payment_amount"]
            }



    def _map_bureau_code_to_ecoa(self, bureau_code: str) -> str:
        """Maps bureau_code to ECOA code with fallback"""
        return self.ecoa_map.get(bureau_code.strip(), "1")  # Default to '1' if unknown
    

    def _create_violation_base(self, account: Dict[str, Any]) -> Dict[str, Any]:
        """Create base violation dictionary with common fields."""
        violation_attribute = account.get("violation_attribute", "accountHistories")
        base = {
            # "id": str(uuid.uuid4()),  # Add dynamic ID
             "id": account.get("id", "N/A"), 
            "account_number": account.get("account_number", "N/A") if violation_attribute != "inquiries" else "N/A",
            "creditor_name": account.get("furnisher_name", account.get("creditor_name", "N/A")),
            "credit_bureau_id": account.get("credit_bureau_id", "N/A"),
            # "account_id": account.get("id", "N/A"),
            "violation_attribute": violation_attribute
        }
        
        if violation_attribute == "publicRecords":
            base["reference_number"] = account.get("reference_number", account.get("account_number", "N/A"))
            
        return base


    def get_field_value(self, account: Dict[str, Any], field_key: str, default_value=None) -> Any:
        """Get field value using possible field name variations, including nested fields."""
        possible_fields = self.field_mappings.get(field_key, [field_key])
        
        for field in possible_fields:
            # Handle nested fields (e.g. "account_history.payment_status")
            if '.' in field:
                keys = field.split('.')
                value = account
                for key in keys:
                    if isinstance(value, dict):
                        value = value.get(key, {})
                    else:
                        value = {}
                        break
                if value != {}:
                    return value
            # Check top-level fields
            elif field in account:
                return account[field]
            
            # Special handling for accountHistories structure
            if 'accountHistories' in account and isinstance(account['accountHistories'], list) and len(account['accountHistories']) > 0:
                account_history = account['accountHistories'][0]
                if field in account_history:
                    return account_history[field]
        
        return default_value  # Return the default value if field not found




    def validate_reporting_timeframes(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        """Check if account information exceeds FCRA reporting time limits."""
        violations = []
        current_date = datetime.now()
        violation_base = self._create_violation_base(account)

        # Define reporting limits if not already defined as class attribute
        self.reporting_limits = getattr(self, "reporting_limits", {
            "bankruptcies": 10,  # 10 years
            "collections": 7,    # 7 years
            "charge_offs": 7,    # 7 years
            "late_payments": 7,  # 7 years
            "delinquencies": 7   # 7 years
        })

        # Helper function for calculating years difference
        def years_difference(date_str: str) -> int:
            if not date_str or date_str == "N/A":
                return 0
            try:
                date_str = str(date_str).strip()
                date_str = date_str.split('T')[0] if 'T' in date_str else date_str
                date = datetime.strptime(date_str, '%Y-%m-%d')
                return (current_date - date).days / 365
            except (ValueError, TypeError, AttributeError):
                return 0

        # 1. Check Bankruptcy Reporting
        account_type = self.get_field_value(account, "account_type", "")
        bankruptcy_status = self.get_field_value(account, "bankruptcy_status", False)
        
        if "bankruptcy" in str(account_type).lower() or bankruptcy_status:
            filed_date = self.get_field_value(account, "date_opened")  # FIXED: was "opened_date"
            if filed_date and years_difference(filed_date) > self.reporting_limits["bankruptcies"]:
                violations.append({
                    **violation_base,
                    "violation_name": "Outdated Bankruptcy",
                    "compliance_issue": "Bankruptcy Reported Beyond Time Limit",
                    "issue_summary": "Bankruptcy information must be removed after 10 years",
                    "impact_on_credit_report": "May affect credit report accuracy",
                    "responsible_field": "date_opened",  # FIXED: field name
                    "legal_reference": "FCRA § 605(a)(1)",
                    "legal_explanation": "Bankruptcies cannot be reported after 10 years from filing date"
                })

        # 2. Check Collections Reporting
        status = self.get_field_value(account, "account_status")  # FIXED: was "status"
        payment_status = self.get_field_value(account, "payment_status")
        
        is_collection = ("collection" in str(account_type).lower() or 
                        status == "93" or 
                        payment_status == "93")
        
        if is_collection:
            placement_date = self.get_field_value(account, "date_opened")  # FIXED: was "opened_date"
            if placement_date and years_difference(placement_date) > self.reporting_limits["collections"]:
                violations.append({
                    **violation_base,
                    "violation_name": "Outdated Collection",
                    "compliance_issue": "Collection Account Beyond Time Limit",
                    "issue_summary": "Collection accounts must be removed after 7 years",
                    "impact_on_credit_report": "May affect credit score calculations",
                    "responsible_field": "date_opened",  # FIXED: field name
                    "legal_reference": "FCRA § 605(a)(4)",
                    "legal_explanation": "Collection accounts cannot be reported after 7 years"
                })

        # 3. Check Charge-off Reporting
        charge_off_statuses = ["96", "97", "Charge-Off", "Account is in Charge-Off Status"]
        if payment_status in charge_off_statuses or status in charge_off_statuses:
            # Try both possible field names for charge-off date
            dofd = self.get_field_value(account, "date_of_first_delinquency")
            chargeoff_date = self.get_field_value(account, "chargeoff_date")
            
            # Use the first valid date found
            charge_off_date = dofd if dofd and dofd != "N/A" else chargeoff_date
            
            if charge_off_date and years_difference(charge_off_date) > self.reporting_limits["charge_offs"]:
                violations.append({
                    **violation_base,
                    "violation_name": "Outdated Charge-off",
                    "compliance_issue": "Charge-off Beyond Time Limit",
                    "issue_summary": "Charge-offs must be removed after 7 years",
                    "impact_on_credit_report": "May affect credit score calculations",
                    "responsible_field": "date_of_first_delinquency",
                    "legal_reference": "FCRA § 605(a)(4)",
                    "legal_explanation": "Charge-offs cannot be reported after 7 years"
                })

        # 4. Check Late Payments
        # FIXED: Properly handle late_dates which might be in different formats
        late_dates = self.get_field_value(account, "late_dates", [])
        if not isinstance(late_dates, list):
            # Try to extract from payment history if available
            payment_history = self.get_field_value(account, "payment_history", {})
            if isinstance(payment_history, dict) and "MonthlyPayStatus" in payment_history:
                late_dates = []
                for entry in payment_history["MonthlyPayStatus"]:
                    status = entry.get("status", "")
                    if status and status not in ["", "C", "OK", "Current"]:
                        late_dates.append(entry.get("date"))
        
        for late_date in late_dates:
            if late_date and years_difference(late_date) > self.reporting_limits["late_payments"]:
                violations.append({
                    **violation_base,
                    "violation_name": "Outdated Late Payments",
                    "compliance_issue": "Late Payments Beyond Time Limit",
                    "issue_summary": "Late payments must be removed after 7 years",
                    "impact_on_credit_report": "May affect credit score calculations",
                    "responsible_field": "payment_history.MonthlyPayStatus",  # FIXED: field name
                    "legal_reference": "FCRA § 605(a)(5)",
                    "legal_explanation": "Late payments cannot be reported after 7 years"
                })
                break  # One violation is enough to flag the issue

        # 5. Check account delinquency timeframe
        delinquency_date = self.get_field_value(account, "date_of_first_delinquency")
        if delinquency_date and delinquency_date != "N/A" and years_difference(delinquency_date) > 7:
            violations.append({
                **violation_base,
                "violation_name": "Outdated Delinquency",
                "compliance_issue": "First Delinquency Beyond Time Limit",
                "issue_summary": "Accounts with delinquencies over 7 years old must be removed",
                "impact_on_credit_report": "May affect credit score calculations",
                "responsible_field": "date_of_first_delinquency",
                "legal_reference": "FCRA § 605(c)",
                "legal_explanation": "Delinquent information cannot be reported after 7 years"
            })

        return violations





    # def validate_reporting_timeframes(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     """Check if account information exceeds FCRA reporting time limits."""
    #     violations = []
    #     current_date = datetime.now()
    #     violation_base = self._create_violation_base(account)

    #     def years_difference(date_str: str) -> float:
    #         try:
    #             date = datetime.strptime(date_str.split('T')[0], '%Y-%m-%d')
    #             return (current_date - date).days / 365
    #         except:
    #             return 0

    #     if "bankruptcy" in str(account.get("account_type", "")).lower() or account.get("bankruptcy_status", False):
    #         filed_date = account.get("opened_date")
    #         if filed_date and years_difference(filed_date) > self.reporting_limits["bankruptcies"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Outdated Bankruptcy",
    #                 "compliance_issue": "Bankruptcy Reported Beyond Time Limit",
    #                 "issue_summary": "Bankruptcy information must be removed after 10 years",
    #                 "impact_on_credit_report": "May affect credit report accuracy",
    #                 "responsible_field": "opened_date",
    #                 "legal_reference": "FCRA § 605(a)(1)",
    #                 "legal_explanation": "Bankruptcies cannot be reported after 10 years from filing date"
    #             })
    #             violations.append(violation)

    #     # Check Collections Reporting
    #     if "collection" in str(account.get("account_type", "")).lower() or account.get("status") == "93" or account.get("payment_status") == "93":
    #         placement_date = account.get("opened_date")
    #         if placement_date and years_difference(placement_date) > self.reporting_limits["collections"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Outdated Collection",
    #                 "compliance_issue": "Collection Account Beyond Time Limit",
    #                 "issue_summary": "Collection accounts must be removed after 7 years",
    #                 "impact_on_credit_report": "May affect credit score calculations",
    #                 "responsible_field": "opened_date",
    #                 "legal_reference": "FCRA § 605(a)(4)",
    #                 "legal_explanation": "Collection accounts cannot be reported after 7 years"
    #             })
    #             violations.append(violation)

    #     # Check Charge-off Reporting
    #     payment_status = account.get("payment_status") or account.get("status")
    #     if payment_status in ["96", "97", "Charge-Off", "Account is in Charge-Off Status"]:
    #         charge_off_date = account.get("date_of_first_delinquency") or account.get("chargeoff_date")
    #         if charge_off_date and years_difference(charge_off_date) > self.reporting_limits["charge_offs"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Outdated Charge-off",
    #                 "compliance_issue": "Charge-off Beyond Time Limit",
    #                 "issue_summary": "Charge-offs must be removed after 7 years",
    #                 "impact_on_credit_report": "May affect credit score calculations",
    #                 "responsible_field": "date_of_first_delinquency",
    #                 "legal_reference": "FCRA § 605(a)(4)",
    #                 "legal_explanation": "Charge-offs cannot be reported after 7 years"
    #             })
    #             violations.append(violation)

    #     # Check Late Payments
    #     late_dates = account.get("late_dates", [])
    #     for late_date in late_dates:
    #         if years_difference(late_date) > self.reporting_limits["late_payments"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Outdated Late Payments",
    #                 "compliance_issue": "Late Payments Beyond Time Limit",
    #                 "issue_summary": "Late payments must be removed after 7 years",
    #                 "impact_on_credit_report": "May affect credit score calculations",
    #                 "responsible_field": "late_dates",
    #                 "legal_reference": "FCRA § 605(a)(5)",
    #                 "legal_explanation": "Late payments cannot be reported after 7 years"
    #             })
    #             violations.append(violation)
    #             break  # One violation is enough to flag the issue

    #     # Check account delinquency timeframe
    #     delinquency_date = account.get("date_of_first_delinquency")
    #     if delinquency_date and delinquency_date != "N/A" and years_difference(delinquency_date) > 7:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Outdated Delinquency",
    #             "compliance_issue": "First Delinquency Beyond Time Limit",
    #             "issue_summary": "Accounts with delinquencies over 7 years old must be removed",
    #             "impact_on_credit_report": "May affect credit score calculations",
    #             "responsible_field": "date_of_first_delinquency",
    #             "legal_reference": "FCRA § 605(c)",
    #             "legal_explanation": "Delinquent information cannot be reported after 7 years"
    #         })
    #         violations.append(violation)

    #     return violations





    def validate_dispute_handling(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        """Check if disputes are handled according to FCRA requirements."""
        violations = []
        violation_base = self._create_violation_base(account)
        
        # Helper function for date parsing
        def parse_date(date_str: Any) -> Optional[datetime]:
            if not date_str or str(date_str).strip() in ["", "N/A", "-", "--"]:
                return None
            try:
                clean_str = str(date_str).split('T')[0].strip()
                return datetime.strptime(clean_str, '%Y-%m-%d')
            except (ValueError, TypeError):
                return None
        
        # Get dispute status using consistent field access
        is_disputed = self.get_field_value(account, "disputed") or self.get_field_value(account, "dispute")
        
        if is_disputed:
            # 1. Check if dispute investigation results are present
            investigation_results = self.get_field_value(account, "investigation_results")
            if not investigation_results:
                violations.append({
                    **violation_base,
                    "violation_name": "Missing Dispute Investigation",
                    "compliance_issue": "No Investigation Results for Disputed Account",
                    "issue_summary": "FCRA requires thorough investigation of disputes",
                    "impact_on_credit_report": "May affect credit score calculations",
                    "responsible_field": "investigation_results",
                    "legal_reference": "FCRA § 611(a)(1)",
                    "legal_explanation": "Furnishers must investigate and respond to disputes within 30 days"
                })

            # 2. Check dispute resolution timeline
            dispute_date = parse_date(self.get_field_value(account, "dispute_date"))
            resolution_date = parse_date(self.get_field_value(account, "dispute_resolution_date"))
            
            if dispute_date and resolution_date:
                days_to_resolve = (resolution_date - dispute_date).days
                
                if days_to_resolve > 30:
                    violations.append({
                        **violation_base,
                        "violation_name": "Late Dispute Resolution",
                        "compliance_issue": "Dispute Resolution Exceeded 30 Days",
                        "issue_summary": "Disputes must be resolved within 30 days",
                        "impact_on_credit_report": "May affect credit score calculations",
                        "responsible_field": "dispute_resolution_date",
                        "legal_reference": "FCRA § 611(a)(1)",
                        "legal_explanation": "Dispute investigations must be completed within 30 days"
                    })
            
            # 3. Check for special comment for disputes
            special_comment = self.get_field_value(account, "special_comment")
            dispute_comments = {"D", "K", "L"}  # Valid dispute comment codes
            
            if not special_comment or special_comment not in dispute_comments:
                violations.append({
                    **violation_base,
                    "violation_name": "Missing Dispute Indicator",
                    "compliance_issue": "Disputed Account Missing Dispute Comment",
                    "issue_summary": "Disputed accounts must include a dispute indicator",
                    "impact_on_credit_report": "May affect credit score calculations",
                    "responsible_field": "comments",  # Using consistent field name
                    "legal_reference": "FCRA § 611(c)",
                    "legal_explanation": "Disputed information must be clearly indicated as disputed"
                })

        else:
            # 4. Check for dispute indicators on non-disputed accounts
            special_comment = self.get_field_value(account, "special_comment")
            dispute_comments = {"D", "K", "L"}  # Valid dispute comment codes
            
            if special_comment in dispute_comments:
                violations.append({
                    **violation_base,
                    "violation_name": "Inconsistent Dispute Status",
                    "compliance_issue": "Dispute Comment Without Dispute Flag",
                    "issue_summary": "Account has dispute comment but is not marked as disputed",
                    "impact_on_credit_report": "May affect credit score calculations",
                    "responsible_field": "disputed",  # Using consistent field name
                    "legal_reference": "FCRA § 611(c)",
                    "legal_explanation": "Dispute status must be consistent across all fields"
                })

        return violations






    # def validate_dispute_handling(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     """Check if disputes are handled according to FCRA requirements."""
    #     violations = []
    #     violation_base = self._create_violation_base(account)
        
    #     if account.get("disputed"):
    #         # Check if dispute investigation results are present
    #         if not account.get("investigation_results"):
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Missing Dispute Investigation",
    #                 "compliance_issue": "No Investigation Results for Disputed Account",
    #                 "issue_summary": "FCRA requires thorough investigation of disputes",
    #                 "impact_on_credit_report": "May affect credit score calculations",
    #                 "responsible_field": "investigation_results",
    #                 "legal_reference": "FCRA § 611(a)(1)",
    #                 "legal_explanation": "Furnishers must investigate and respond to disputes within 30 days"
    #             })
    #             violations.append(violation)

    #         # Check dispute resolution timeline
    #         dispute_date = account.get("dispute_date")
    #         resolution_date = account.get("dispute_resolution_date")
    #         if dispute_date and resolution_date:
    #             try:
    #                 dispute_start = datetime.strptime(dispute_date.split('T')[0], '%Y-%m-%d')
    #                 resolution = datetime.strptime(resolution_date.split('T')[0], '%Y-%m-%d')
    #                 days_to_resolve = (resolution - dispute_start).days
                    
    #                 if days_to_resolve > 30:
    #                     violation = violation_base.copy()
    #                     violation.update({
    #                         "violation_name": "Late Dispute Resolution",
    #                         "compliance_issue": "Dispute Resolution Exceeded 30 Days",
    #                         "issue_summary": "Disputes must be resolved within 30 days",
    #                         "impact_on_credit_report": "May affect credit score calculations",
    #                         "responsible_field": "dispute_resolution_date",
    #                         "legal_reference": "FCRA § 611(a)(1)",
    #                         "legal_explanation": "Dispute investigations must be completed within 30 days"
    #                     })
    #                     violations.append(violation)
    #             except:
    #                 pass
            
    #         # Check for special comment for disputes
    #         special_comment = account.get("special_comment", "N/A")
    #         if special_comment not in ["D", "K", "L"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Missing Dispute Indicator",
    #                 "compliance_issue": "Disputed Account Missing Dispute Comment",
    #                 "issue_summary": "Disputed accounts must include a dispute indicator",
    #                 "impact_on_credit_report": "May affect credit score calculations",
    #                 "responsible_field": "special_comment",
    #                 "legal_reference": "FCRA § 611(c)",
    #                 "legal_explanation": "Disputed information must be clearly indicated as disputed"
    #             })
    #             violations.append(violation)

    #     else:
    #         # Check for dispute indicators on non-disputed accounts
    #         special_comment = account.get("special_comment", "N/A")
    #         if special_comment in ["D", "K", "L"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Incorrect Dispute Status",
    #                 "compliance_issue": "Dispute Comment Without Dispute Flag",
    #                 "issue_summary": "Account has dispute comment but is not marked as disputed",
    #                 "impact_on_credit_report": "May affect credit score calculations",
    #                 "responsible_field": "special_comment",
    #                 "legal_reference": "FCRA § 611(c)",
    #                 "legal_explanation": "Dispute status must be consistent across all fields"
    #             })
    #             violations.append(violation)

    #     return violations




    def validate_accuracy(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        """Check for accuracy requirements under FCRA."""
        violations = []
        violation_base = self._create_violation_base(account)
        
        # Check for missing critical information
        critical_fields = [
            ("account_number", "Account Number"),
            ("date_opened", "Date Opened"),  # FIXED: was "opened_date"
            ("furnisher_name", "Creditor Name"),  # FIXED: was "creditor_name"
            ("account_type", "Account Type"),
            ("payment_status", "Payment Status")
        ]

        # 1. Check for missing critical fields
        for field, display_name in critical_fields:
            value = self.get_field_value(account, field)
            if value is None or (isinstance(value, str) and value.strip() in ["N/A", "-", "", "--"]):  # FIXED: comparison
                violations.append({
                    **violation_base,
                    "violation_name": f"Missing {display_name}",
                    "compliance_issue": f"Required Field {display_name} Missing",
                    "issue_summary": f"FCRA requires accurate reporting of {display_name}",
                    "impact_on_credit_report": "May affect credit score calculations",
                    "responsible_field": field,
                    "legal_reference": "FCRA § 623(a)(1)(A)",
                    "legal_explanation": "Furnishers must provide accurate information"
                })

        # 2. Check for logical inconsistencies
        closed_date = self.get_field_value(account, "closed_date")
        account_status = self.get_field_value(account, "account_status")  # FIXED: was "status"
        
        if closed_date and closed_date != "N/A" and account_status == "11":
            violations.append({
                **violation_base,
                "violation_name": "Status Inconsistency",
                "compliance_issue": "Closed Account Reported as Current",
                "issue_summary": "Account status conflicts with closed date",
                "impact_on_credit_report": "May affect credit score calculations",
                "responsible_field": "account_status",  # FIXED: was "status"
                "legal_reference": "FCRA § 623(a)(1)(A)",
                "legal_explanation": "Information must be accurate and consistent"
            })
        
        # 3. Check for credit limit consistency
        credit_limit = self.get_field_value(account, "credit_limit")
        highest_credit = self.get_field_value(account, "high_credit")  # FIXED: was "highest_credit"
        
        if credit_limit and credit_limit != "N/A":
            try:
                credit_limit_value = int(str(credit_limit).replace('$', '').replace(',', ''))  # FIXED: robust parsing
                
                if highest_credit and highest_credit != "N/A":
                    try:
                        highest_amount = int(str(highest_credit).replace('$', '').replace(',', ''))  # FIXED: robust parsing
                        if highest_amount > credit_limit_value * 1.5:  # Allow for authorized overlimit
                            violations.append({
                                **violation_base,
                                "violation_name": "Data Inconsistency",
                                "compliance_issue": "Highest Balance Exceeds Credit Limit",
                                "issue_summary": "Highest balance significantly exceeds reported credit limit",
                                "impact_on_credit_report": "May affect credit score calculations",
                                "responsible_field": "high_credit",  # FIXED: was "highest_credit"
                                "legal_reference": "FCRA § 623(a)(1)(A)",
                                "legal_explanation": "Furnishers must provide accurate information"
                            })
                    except (ValueError, TypeError):
                        pass
            except (ValueError, TypeError):
                pass

        # FIXED: Removed guard clause that was returning early
        
        # 4. Check payment consistency
        payment_status = self.get_field_value(account, "payment_status")
        current_balance = self.get_field_value(account, "balance")
        amount_past_due = self.get_field_value(account, "amount_past_due")
        
        delinquent_statuses = {
            "61", "62", "63", "64", "65", 
            "30 Days Past Due", "60 Days Past Due", "90 Days Past Due", 
            "120 Days Past Due", "150 Days Past Due"
        }
        
        if payment_status in delinquent_statuses:
            try:
                past_due_amount = int(str(amount_past_due).replace('$', '').replace(',', '')) if amount_past_due else 0
                if past_due_amount == 0:
                    violations.append({
                        **violation_base,
                        "violation_name": "Delinquency Data Inconsistency",
                        "compliance_issue": "Delinquent Account with Zero Past Due Amount",
                        "issue_summary": "Delinquent accounts must report past due amounts",
                        "impact_on_credit_report": "May affect credit score calculations",
                        "responsible_field": "past_due",
                        "legal_reference": "FCRA § 623(a)(1)(A)",
                        "legal_explanation": "Information must be accurate and consistent"
                    })
            except (ValueError, TypeError):
                pass

        return violations








    # def validate_accuracy(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     """Check for accuracy requirements under FCRA."""
    #     violations = []
    #     violation_base = self._create_violation_base(account)
        
    #     # Check for missing critical information
    #     critical_fields = [
    #         ("account_number", "Account Number"),
    #         ("opened_date", "Date Opened"),
    #         ("creditor_name", "Creditor Name"),
    #         ("account_type", "Account Type"),
    #         ("payment_status", "Payment Status")
    #     ]

    #     for field, display_name in critical_fields:
    #         if not account.get(field) or account.get(field) == ["N/A", "-", "", "--"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": f"Missing {display_name}",
    #                 "compliance_issue": f"Required Field {display_name} Missing",
    #                 "issue_summary": f"FCRA requires accurate reporting of {display_name}",
    #                 "impact_on_credit_report": "May affect credit score calculations",
    #                 "responsible_field": field,
    #                 "legal_reference": "FCRA § 623(a)(1)(A)",
    #                 "legal_explanation": "Furnishers must provide accurate information"
    #             })
    #             violations.append(violation)

    #     # Check for logical inconsistencies
    #     if account.get("closed_date") and account.get("closed_date") != "N/A" and account.get("status") == "11":
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Status Inconsistency",
    #             "compliance_issue": "Closed Account Reported as Current",
    #             "issue_summary": "Account status conflicts with closed date",
    #             "impact_on_credit_report": "May affect credit score calculations",
    #             "responsible_field": "status",
    #             "legal_reference": "FCRA § 623(a)(1)(A)",
    #             "legal_explanation": "Information must be accurate and consistent"
    #         })
    #         violations.append(violation)
        
    #     # Check for credit limit consistency
    #     if account.get("credit_limit") and account.get("credit_limit") != "N/A":
    #         try:
    #             credit_limit = float(account.get("credit_limit"))
    #             highest_credit = account.get("highest_credit")
                
    #             if highest_credit and highest_credit != "N/A":
    #                 try:
    #                     highest_amount = float(highest_credit)
    #                     if highest_amount > credit_limit * 1.5:  # Allow for authorized overlimit
    #                         violation = violation_base.copy()
    #                         violation.update({
    #                             "violation_name": "Data Inconsistency",
    #                             "compliance_issue": "Highest Balance Exceeds Credit Limit",
    #                             "issue_summary": "Highest balance significantly exceeds reported credit limit",
    #                             "impact_on_credit_report": "May affect credit score calculations",
    #                             "responsible_field": "highest_credit",
    #                             "legal_reference": "FCRA § 623(a)(1)(A)",
    #                             "legal_explanation": "Furnishers must provide accurate information"
    #                         })
    #                         violations.append(violation)
    #                 except ValueError:
    #                     pass
    #         except ValueError:
    #             pass
        

    #     # Only validate for accountHistories records
    #     if account.get("violation_attribute") != "accountHistories":
    #         return violations  # Skip validation for publicRecords/inquiries
            

    #     # Check payment consistency
    #     payment_status = account.get("payment_status")
    #     current_balance = account.get("balance")
    #     amount_past_due = account.get("past_due")
        
    #     if payment_status in ["61", "62", "63", "64", "65", "30 Days Past Due", "60 Days Past Due", "90 Days Past Due", "120 Days Past Due", "150 Days Past Due"] and amount_past_due == "0":
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Delinquency Data Inconsistency",
    #             "compliance_issue": "Delinquent Account with Zero Past Due Amount",
    #             "issue_summary": "Delinquent accounts must report past due amounts",
    #             "impact_on_credit_report": "May affect credit score calculations",
    #             "responsible_field": "past_due",
    #             "legal_reference": "FCRA § 623(a)(1)(A)",
    #             "legal_explanation": "Information must be accurate and consistent"
    #         })
    #         violations.append(violation)

    #     return violations



    def validate_identity_theft(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        """Check identity theft related requirements."""
        violations = []
        violation_base = self._create_violation_base(account)
        
        # Check for fraud indicators using consistent field access
        fraud_indicator = self.get_field_value(account, "fraud_indicator")
        identity_theft_indicator = self.get_field_value(account, "identity_theft_indicator")
        
        if fraud_indicator or identity_theft_indicator:
            # 1. Check if account is still being reported despite fraud indicator
            account_status = self.get_field_value(account, "account_status")  # Fixed field name
            blocked_statuses = {"deleted", "blocked", "suppressed"}
            
            if not account_status or account_status not in blocked_statuses:
                violations.append({
                    **violation_base,
                    "violation_name": "Unblocked Fraud Account",
                    "compliance_issue": "Fraudulent Account Not Blocked",
                    "issue_summary": "Accounts marked as fraudulent must be blocked",
                    "impact_on_credit_report": "May affect credit score calculations",
                    "responsible_field": "account_status",  # Fixed field name
                    "legal_reference": "FCRA § 605B",
                    "legal_explanation": "Information resulting from identity theft must be blocked"
                })

            # 2. Check if fraud documentation was provided
            fraud_documentation = self.get_field_value(account, "fraud_documentation")
            if not fraud_documentation:
                violations.append({
                    **violation_base,
                    "violation_name": "Missing Fraud Documentation",
                    "compliance_issue": "No Documentation for Fraud Claim",
                    "issue_summary": "Identity theft claims require supporting documentation",
                    "impact_on_credit_report": "May affect credit score calculations",
                    "responsible_field": "fraud_documentation",
                    "legal_reference": "FCRA § 609(e)",
                    "legal_explanation": "Consumers have right to identity theft documentation"
                })
            
            # 3. Check for special comment
            special_comment = self.get_field_value(account, "special_comment")
            if not special_comment or special_comment != "M":
                violations.append({
                    **violation_base,
                    "violation_name": "Missing Fraud Comment",
                    "compliance_issue": "Fraudulent Account Not Properly Marked",
                    "issue_summary": "Accounts confirmed as fraud must include fraud comment",
                    "impact_on_credit_report": "May affect credit score calculations",
                    "responsible_field": "comments",  # Fixed field name
                    "legal_reference": "FCRA § 605B",
                    "legal_explanation": "Fraudulent accounts must be correctly identified"
                })

        return violations





    # def validate_identity_theft(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     """Check identity theft related requirements."""
    #     violations = []
    #     violation_base = self._create_violation_base(account)
        
    #     if account.get("fraud_indicator") or account.get("identity_theft_indicator"):
    #         # Check if account is still being reported despite fraud indicator
    #         if account.get("status") not in ["deleted", "blocked", "suppressed"]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Unblocked Fraud Account",
    #                 "compliance_issue": "Fraudulent Account Not Blocked",
    #                 "issue_summary": "Accounts marked as fraudulent must be blocked",
    #                 "impact_on_credit_report": "May affect credit score calculations",
    #                 "responsible_field": "status",
    #                 "legal_reference": "FCRA § 605B",
    #                 "legal_explanation": "Information resulting from identity theft must be blocked"
    #             })
    #             violations.append(violation)

    #         # Check if fraud documentation was provided
    #         if not account.get("fraud_documentation"):
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Missing Fraud Documentation",
    #                 "compliance_issue": "No Documentation for Fraud Claim",
    #                 "issue_summary": "Identity theft claims require supporting documentation",
    #                 "impact_on_credit_report": "May affect credit score calculations",
    #                 "responsible_field": "fraud_documentation",
    #                 "legal_reference": "FCRA § 609(e)",
    #                 "legal_explanation": "Consumers have right to identity theft documentation"
    #             })
    #             violations.append(violation)
            
    #         # Check for special comment
    #         special_comment = account.get("special_comment", "N/A")
    #         if special_comment != "M":
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Missing Fraud Comment",
    #                 "compliance_issue": "Fraudulent Account Not Properly Marked",
    #                 "issue_summary": "Accounts confirmed as fraud must include fraud comment",
    #                 "impact_on_credit_report": "May affect credit score calculations",
    #                 "responsible_field": "special_comment",
    #                 "legal_reference": "FCRA § 605B",
    #                 "legal_explanation": "Fraudulent accounts must be correctly identified"
    #             })
    #             violations.append(violation)

    #     return violations



    def validate_consumer_disclosure(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        """Check consumer disclosure requirements."""
        violations = []
        violation_base = self._create_violation_base(account)
        
        # 1. Check adverse action requirements
        adverse_action_indicator = self.get_field_value(account, "adverse_action_indicator")
        if adverse_action_indicator:
            adverse_action_notice_date = self.get_field_value(account, "adverse_action_notice_date")
            if not adverse_action_notice_date:
                violations.append({
                    **violation_base,
                    "violation_name": "Missing Adverse Action Notice",
                    "compliance_issue": "No Adverse Action Notice Date",
                    "issue_summary": "Adverse actions require consumer notification",
                    "impact_on_credit_report": "May affect credit score calculations",
                    "responsible_field": "adverse_action_notice_date",
                    "legal_reference": "FCRA § 615(a)",
                    "legal_explanation": "Consumers must be notified of adverse actions"
                })

        # 2. Check dispute rights notification
        is_disputed = self.get_field_value(account, "disputed") or self.get_field_value(account, "dispute")
        dispute_rights_notice_date = self.get_field_value(account, "dispute_rights_notice_date")
        
        if is_disputed and not dispute_rights_notice_date:
            violations.append({
                **violation_base,
                "violation_name": "Missing Dispute Rights Notice",
                "compliance_issue": "No Dispute Rights Notification",
                "issue_summary": "Consumers must be notified of dispute rights",
                "impact_on_credit_report": "May affect credit score calculations",
                "responsible_field": "dispute_rights_notice_date",
                "legal_reference": "FCRA § 611(a)(6)",
                "legal_explanation": "Consumers must be informed of dispute investigation results"
            })
        
        # 3. Check for re-aging violations
        reaging_violation = self.get_field_value(account, "reaging_violation")
        if reaging_violation:
            violations.append({
                **violation_base,
                "violation_name": "Illegal Re-aging",
                "compliance_issue": "Account Improperly Re-aged",
                "issue_summary": "Debt has been re-aged in violation of FCRA",
                "impact_on_credit_report": "May affect credit score calculations",
                "responsible_field": "reaging_violation",
                "legal_reference": "FCRA § 623(a)(1)(A)",
                "legal_explanation": "Re-aging accounts to make them appear newer is prohibited"
            })

        return violations




    # def validate_consumer_disclosure(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     """Check consumer disclosure requirements."""
    #     violations = []
    #     violation_base = self._create_violation_base(account)
        
    #     # Check adverse action requirements
    #     if account.get("adverse_action_indicator"):
    #         if not account.get("adverse_action_notice_date"):
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Missing Adverse Action Notice",
    #                 "compliance_issue": "No Adverse Action Notice Date",
    #                 "issue_summary": "Adverse actions require consumer notification",
    #                 "impact_on_credit_report": "May affect credit score calculations",
    #                 "responsible_field": "adverse_action_notice_date",
    #                 "legal_reference": "FCRA § 615(a)",
    #                 "legal_explanation": "Consumers must be notified of adverse actions"
    #             })
    #             violations.append(violation)

    #     # Check dispute rights notification
    #     if account.get("disputed") and not account.get("dispute_rights_notice_date"):
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Missing Dispute Rights Notice",
    #             "compliance_issue": "No Dispute Rights Notification",
    #             "issue_summary": "Consumers must be notified of dispute rights",
    #             "impact_on_credit_report": "May affect credit score calculations",
    #             "responsible_field": "dispute_rights_notice_date",
    #             "legal_reference": "FCRA § 611(a)(6)",
    #             "legal_explanation": "Consumers must be informed of dispute investigation results"
    #         })
    #         violations.append(violation)
        
    #     # Check for re-aging violations
    #     if account.get("reaging_violation"):
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Illegal Re-aging",
    #             "compliance_issue": "Account Improperly Re-aged",
    #             "issue_summary": "Debt has been re-aged in violation of FCRA",
    #             "impact_on_credit_report": "May affect credit score calculations",
    #             "responsible_field": "reaging_violation",
    #             "legal_reference": "FCRA § 623(a)(1)(A)",
    #             "legal_explanation": "Re-aging accounts to make them appear newer is prohibited"
    #         })
    #         violations.append(violation)

    #     return violations




    def validate_permissible_purpose(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        """Check permissible purpose requirements for inquiries."""
        violations = []
        
        # Extract inquiries and account histories
        inquiries = self.get_field_value(account, "inquiries", [])
        account_histories = self.get_field_value(account, "accountHistories", [])
        
        # Bureau mapping for consistent identification
        bureau_map = {
            "TransUnion": 1,
            "Equifax": 2,
            "Experian": 3
        }
        reverse_bureau_map = {1: "TransUnion", 2: "Equifax", 3: "Experian"}
        
        # Helper function for date parsing
        def parse_date(date_str: Any) -> Optional[datetime]:
            if not date_str or str(date_str).strip() in ["", "N/A", "-", "--"]:
                return None
            try:
                clean_str = str(date_str).split('T')[0].strip()
                return datetime.strptime(clean_str, '%Y-%m-%d')
            except (ValueError, TypeError):
                return None
        
        # 1. Build account status map for efficient lookup
        account_status_map = {}
        
        for acc in account_histories:
            acc_id = self.get_field_value(acc, "id")
            account_number = self.get_field_value(acc, "account_number", "N/A")
            credit_contacts = self.get_field_value(acc, "credit_contact", [])
            
            # Extract creditor names and contact IDs
            creditor_names = []
            credit_contact_ids = []
            
            for contact in credit_contacts:
                name = self.get_field_value(contact, "creditor_name", "")
                if name:
                    creditor_names.append(name.strip().upper())
                
                contact_id = self.get_field_value(contact, "id")
                if contact_id:
                    credit_contact_ids.append(contact_id)
            
            # Get account close date (try multiple fields)
            close_date = (self.get_field_value(acc, "date_of_account_information") or 
                        self.get_field_value(acc, "last_reported") or 
                        self.get_field_value(acc, "closed_date"))
            
            credit_bureau_id = self.get_field_value(acc, "credit_bureau_id")
            account_status = self.get_field_value(acc, "account_status", "N/A")
            
            # Create account data dictionary
            account_data = {
                "account_number": account_number,
                "status": account_status,
                "close_date": close_date,
                "creditor_names": creditor_names,
                "credit_contact_ids": credit_contact_ids,
                "credit_bureau_id": credit_bureau_id,
            }
            
            # Map by account ID
            if acc_id:
                account_status_map[acc_id] = account_data
            
            # Map by credit contact IDs
            for contact_id in credit_contact_ids:
                if contact_id:
                    account_status_map[contact_id] = account_data
            
            # Map by creditor names
            for name in creditor_names:
                if name:
                    if name not in account_status_map:
                        account_status_map[name] = []
                    account_status_map[name].append(account_data)
        
        # 2. Process each inquiry
        for inquiry in inquiries:
            # Extract inquiry data using consistent field access
            inquiry_id = self.get_field_value(inquiry, "id")
            account_history_id = self.get_field_value(inquiry, "account_history_id")
            creditor_name = self.get_field_value(inquiry, "creditor_name", "Unknown").strip().upper()
            credit_bureau = self.get_field_value(inquiry, "credit_bureau", "Unknown")
            credit_bureau_id = bureau_map.get(credit_bureau, self.get_field_value(inquiry, "credit_bureau_id"))
            type_of_business = self.get_field_value(inquiry, "type_of_business", "N/A")
            date_of_inquiry = self.get_field_value(inquiry, "date_of_inquiry")
            
            # Get credit contact IDs from inquiry
            credit_contacts = self.get_field_value(inquiry, "credit_contact", [])
            inquiry_contact_ids = [self.get_field_value(contact, "id") for contact in credit_contacts if self.get_field_value(contact, "id")]
            
            # 3. Find matching account history
            matched_account = None
            
            # Try matching by account history ID
            if account_history_id and account_history_id in account_status_map:
                matched_account = account_status_map[account_history_id]
            
            # Try matching by credit contact IDs
            if not matched_account:
                for contact_id in inquiry_contact_ids:
                    if contact_id in account_status_map:
                        matched_account = account_status_map[contact_id]
                        break
            
            # Try matching by creditor name
            if not matched_account and creditor_name in account_status_map and account_status_map[creditor_name]:
                matched_account = account_status_map[creditor_name][0]  # Take first match
            
            # Ensure credit bureau ID matches
            if matched_account and matched_account.get("credit_bureau_id") != credit_bureau_id:
                matched_account = None
            
            # Update creditor name if matched
            if matched_account and creditor_name == "UNKNOWN" and matched_account["creditor_names"]:
                creditor_name = matched_account["creditor_names"][0]
            
            # 4. Create violation base for this inquiry
            violation_base = {
                "id": str(uuid.uuid4()),
                "account_number": matched_account.get("account_number", "N/A") if matched_account else "N/A",
                "creditor_name": creditor_name if creditor_name != "UNKNOWN" else "N/A",
                "credit_bureau_id": str(credit_bureau_id) if credit_bureau_id else "N/A",
                "account_id": str(inquiry_id) if inquiry_id else "N/A",
                "violation_attribute": "inquiries",
                "date_of_inquiry": date_of_inquiry or "N/A",
                "type_of_business": type_of_business,
                "bureau_name": credit_bureau if credit_bureau in bureau_map else reverse_bureau_map.get(credit_bureau_id, "Unknown")
            }
            
            # 5. Validation Scenarios
            
            # Scenario 1: Missing permissible purpose
            if not type_of_business or type_of_business in ["N/A", "-", ""]:
                violations.append({
                    **violation_base,
                    "violation_name": "Missing Permissible Purpose",
                    "compliance_issue": "No Permissible Purpose for Inquiry",
                    "issue_summary": "Each inquiry must have a permissible purpose",
                    "impact_on_credit_report": "May indicate unauthorized credit access",
                    "responsible_field": "type_of_business",
                    "legal_reference": "FCRA § 604(a)(3)",
                    "legal_explanation": "Credit reports may only be accessed with permissible purpose"
                })
            
            # Scenario 2: Inquiry older than 24 months
            inquiry_dt = parse_date(date_of_inquiry)
            if inquiry_dt:
                months_diff = (datetime.now() - inquiry_dt).days // 30
                if months_diff > 24:
                    violations.append({
                        **violation_base,
                        "violation_name": "Expired Inquiry Reporting",
                        "compliance_issue": "Inquiry Older Than 2 Years Still Reporting",
                        "issue_summary": "Inquiries must be purged after 2 years by law",
                        "impact_on_credit_report": "Incorrectly extends inquiry impact on credit score",
                        "responsible_field": "date_of_inquiry",
                        "legal_reference": "FCRA § 605(a)(5)",
                        "legal_explanation": "Inquiries must be removed after 2 years"
                    })
            
            # Scenario 3: Inquiry on closed account
            if matched_account:
                account_status = matched_account.get("status")
                close_date = matched_account.get("close_date")
                
                if account_status in ["Closed", "Paid", "13"] and close_date and inquiry_dt:
                    close_dt = parse_date(close_date)
                    if close_dt and inquiry_dt > close_dt:
                        violations.append({
                            **violation_base,
                            "violation_name": "Inquiry on Closed Account",
                            "compliance_issue": "Inquiry After Account Closure",
                            "issue_summary": "No permissible purpose once the account is closed",
                            "impact_on_credit_report": "May indicate unauthorized credit access",
                            "responsible_field": "date_of_inquiry",
                            "legal_reference": "FCRA § 611(a)",
                            "legal_explanation": "Inquiries on closed accounts violate permissible use restrictions"
                        })
            
            # Scenario 4: Inquiry from unknown source
            if not matched_account and creditor_name in ["UNKNOWN", "N/A", "-", ""]:
                violations.append({
                    **violation_base,
                    "violation_name": "Company Never Interacted With",
                    "compliance_issue": "Inquiry From Unknown Source",
                    "issue_summary": "No business or consumer-initiated interaction with this company",
                    "impact_on_credit_report": "May indicate unauthorized credit access",
                    "responsible_field": "creditor_name",
                    "legal_reference": "FCRA § 1681q, 604(a)(3), 1681(a)(4)",
                    "legal_explanation": "Inquiry lacks permissible purpose and violates privacy protections"
                })

        return violations






    # def validate_permissible_purpose(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     """Check permissible purpose requirements for inquiries."""
    #     violations = []
        
    #     # Extract inquiries from the inquiries array
    #     inquiries = account.get("inquiries", [])
        
    #     # Create a mapping of account histories by id and credit_contact_id
    #     account_status_map = {}
    #     account_histories = account.get("accountHistories", [])
    #     for acc in account_histories:
    #         acc_id = acc.get("id")
    #         account_number = acc.get("account_number", "N/A")
    #         credit_contacts = acc.get("credit_contact", [])
    #         creditor_names = [contact.get("creditor_name", "").strip().upper() for contact in credit_contacts]
    #         credit_contact_ids = [contact.get("id") for contact in credit_contacts]
            
    #         # Map by account id
    #         if acc_id:
    #             account_status_map[acc_id] = {
    #                 "account_number": account_number,
    #                 "status": acc.get("account_status", "N/A"),
    #                 "close_date": acc.get("date_last_active") or acc.get("last_reported"),
    #                 "creditor_names": creditor_names,
    #                 "credit_contact_ids": credit_contact_ids,
    #                 "credit_bureau_id": acc.get("credit_bureau_id"),
    #             }
            
    #         # Map by credit_contact_id
    #         for contact_id in credit_contact_ids:
    #             if contact_id:
    #                 account_status_map[contact_id] = {
    #                     "account_number": account_number,
    #                     "status": acc.get("account_status", "N/A"),
    #                     "close_date": acc.get("date_last_active") or acc.get("last_reported"),
    #                     "creditor_names": creditor_names,
    #                     "credit_contact_ids": credit_contact_ids,
    #                     "credit_bureau_id": acc.get("credit_bureau_id"),
    #                 }
            
    #         # Map by creditor name
    #         for name in creditor_names:
    #             if name:
    #                 if name not in account_status_map:
    #                     account_status_map[name] = []
    #                 account_status_map[name].append({
    #                     "account_number": account_number,
    #                     "status": acc.get("account_status", "N/A"),
    #                     "close_date": acc.get("date_last_active") or acc.get("last_reported"),
    #                     "credit_contact_ids": credit_contact_ids,
    #                     "credit_bureau_id": acc.get("credit_bureau_id"),
    #                 })
        
    #     # Map credit_bureau to credit_bureau_id
    #     bureau_map = {
    #         "TransUnion": 1,
    #         "Equifax": 2,
    #         "Experian": 3
    #     }
        
    #     for inquiry in inquiries:
    #         inquiry_id = inquiry.get("id")
    #         account_history_id = inquiry.get("account_history_id")
    #         creditor_name = inquiry.get("creditor_name", "Unknown").strip().upper()
    #         credit_bureau = inquiry.get("credit_bureau", "Unknown")
    #         credit_bureau_id = bureau_map.get(credit_bureau, inquiry.get("credit_bureau_id", "N/A"))
    #         type_of_business = inquiry.get("type_of_business", "N/A")
    #         date_of_inquiry = inquiry.get("date_of_inquiry")
            
    #         # Get credit_contact_ids from inquiry's credit_contact
    #         credit_contacts = inquiry.get("credit_contact", [])
    #         inquiry_contact_ids = [contact.get("id") for contact in credit_contacts]
            
    #         # Find matching account history
    #         matched_account = None
    #         if account_history_id and account_history_id in account_status_map:
    #             matched_account = account_status_map[account_history_id]
    #         else:
    #             for contact_id in inquiry_contact_ids:
    #                 if contact_id in account_status_map:
    #                     matched_account = account_status_map[contact_id]
    #                     break
    #             if not matched_account and creditor_name in account_status_map and account_status_map[creditor_name]:
    #                 matched_account = account_status_map[creditor_name][0]  # Take first match
            
    #         # Ensure credit_bureau_id matches between inquiry and account
    #         if matched_account and matched_account.get("credit_bureau_id") != credit_bureau_id:
    #             matched_account = None  # Reset if bureau mismatch
            
    #         # Update creditor_name if matched
    #         if matched_account and creditor_name == "UNKNOWN":
    #             creditor_name = matched_account["creditor_names"][0] if matched_account["creditor_names"] else "Unknown"
            
    #         violation_base = {
    #             "id": str(uuid.uuid4()),
    #             "account_number": matched_account.get("account_number", "N/A") if matched_account else "N/A",
    #             "creditor_name": creditor_name if creditor_name != "UNKNOWN" else "N/A",
    #             "credit_bureau_id": str(credit_bureau_id),
    #             "account_id": str(inquiry_id) or "N/A",
    #             "violation_attribute": "inquiries",
    #             "date_of_inquiry": date_of_inquiry or "N/A",
    #             "type_of_business": type_of_business,
    #             "bureau_name": credit_bureau if credit_bureau in bureau_map else {1: "TransUnion", 2: "Equifax", 3: "Experian"}.get(
    #                 credit_bureau_id, "Unknown"
    #             ),
    #         }

    #         # Scenario 1: Missing permissible purpose
    #         if type_of_business in ["N/A", "-", ""]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Missing Permissible Purpose",
    #                 "compliance_issue": "No Permissible Purpose for Inquiry",
    #                 "issue_summary": "Each inquiry must have a permissible purpose",
    #                 "impact_on_credit_report": "May indicate unauthorized credit access",
    #                 "responsible_field": "type_of_business",
    #                 "legal_reference": "FCRA § 604(a)(3)",
    #                 "legal_explanation": "Credit reports may only be accessed with permissible purpose",
    #             })
    #             violations.append(violation)

    #         # Scenario 2: Inquiry older than 24 months
    #         if date_of_inquiry and date_of_inquiry not in ["N/A", "-", ""]:
    #             try:
    #                 inquiry_dt = datetime.strptime(date_of_inquiry, '%Y-%m-%d')
    #                 months_diff = (datetime.now() - inquiry_dt).days // 30
    #                 if months_diff > 24:
    #                     violation = violation_base.copy()
    #                     violation.update({
    #                         "violation_name": "Expired Inquiry Reporting",
    #                         "compliance_issue": "Inquiry Older Than 2 Years Still Reporting",
    #                         "issue_summary": "Inquiries must be purged after 2 years by law",
    #                         "impact_on_credit_report": "Incorrectly extends inquiry impact on credit score",
    #                         "responsible_field": "date_of_inquiry",
    #                         "legal_reference": "FCRA § 605(a)(5)",
    #                         "legal_explanation": "Inquiries must be removed after 2 years",
    #                     })
    #                     violations.append(violation)
    #             except ValueError:
    #                 pass

    #         # Scenario 3: Inquiry on closed account
    #         if matched_account:
    #             account_status = matched_account.get("status")
    #             close_date = matched_account.get("close_date")
    #             if (account_status in ["Closed", "Paid"] and 
    #                 close_date and close_date != "N/A" and 
    #                 date_of_inquiry and date_of_inquiry != "N/A"):
    #                 try:
    #                     close_dt = datetime.strptime(close_date.split('T')[0], '%Y-%m-%d')
    #                     inquiry_dt = datetime.strptime(date_of_inquiry, '%Y-%m-%d')
    #                     if inquiry_dt > close_dt:
    #                         violation = violation_base.copy()
    #                         violation.update({
    #                             "violation_name": "Inquiry on Closed Account",
    #                             "compliance_issue": "Inquiry After Account Closure",
    #                             "issue_summary": "No permissible purpose once the account is closed",
    #                             "impact_on_credit_report": "May indicate unauthorized credit access",
    #                             "responsible_field": "date_of_inquiry",
    #                             "legal_reference": "FCRA § 611(a)",
    #                             "legal_explanation": "Inquiries on closed accounts violate permissible use restrictions",
    #                         })
    #                         violations.append(violation)
    #                 except ValueError:
    #                     pass

    #         # Scenario 4: Inquiry from unknown source
    #         if not matched_account and creditor_name in ["UNKNOWN", "N/A", "-", ""]:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Company Never Interacted With",
    #                 "compliance_issue": "Inquiry From Unknown Source",
    #                 "issue_summary": "No business or consumer-initiated interaction with this company",
    #                 "impact_on_credit_report": "May indicate unauthorized credit access",
    #                 "responsible_field": "creditor_name",
    #                 "legal_reference": "FCRA § 1681q, 604(a)(3), 1681(a)(4)",
    #                 "legal_explanation": "Inquiry lacks permissible purpose and violates privacy protections",
    #             })
    #             violations.append(violation)

    #     return violations
        


    def validate_dispute_removal(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        """Check for proper removal of disputed information."""
        violations = []
        violation_base = self._create_violation_base(account)
        
        # Get dispute status and investigation results using consistent field access
        is_disputed = self.get_field_value(account, "disputed") or self.get_field_value(account, "dispute")
        investigation_results = self.get_field_value(account, "investigation_results")
        
        # Check if account has unverifiable disputed information
        if is_disputed and investigation_results == "unverifiable":
            # Check account status and removal flag
            account_status = self.get_field_value(account, "account_status") or self.get_field_value(account, "status")
            is_removed = self.get_field_value(account, "removed")
            
            # Validate proper removal
            if account_status != "deleted" and is_removed is not True:
                violations.append({
                    **violation_base,
                    "violation_name": "Unverified Information Not Removed",
                    "compliance_issue": "Unverifiable Disputed Information Not Removed",
                    "issue_summary": "Unverifiable disputed information must be removed",
                    "impact_on_credit_report": "May affect credit score calculations",
                    "responsible_field": "account_status",  # Fixed field name
                    "legal_reference": "FCRA § 611(a)(5)",
                    "legal_explanation": "If disputed information cannot be verified, it must be removed"
                })
        
        return violations



    # def validate_dispute_removal(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
    #     """Check for proper removal of disputed information."""
    #     violations = []
    #     violation_base = self._create_violation_base(account)
        
    #     if account.get("disputed") and account.get("investigation_results") == "unverifiable":
    #         if account.get("status") != "deleted" and account.get("removed") != True:
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": "Unverified Information Not Removed",
    #                 "compliance_issue": "Unverifiable Disputed Information Not Removed",
    #                 "issue_summary": "Unverifiable disputed information must be removed",
    #                 "impact_on_credit_report": "May affect credit score calculations",
    #                 "responsible_field": "status",
    #                 "legal_reference": "FCRA § 611(a)(5)",
    #                 "legal_explanation": "If disputed information cannot be verified, it must be removed"
    #             })
    #             violations.append(violation)




    def validate_consumer_info(self, consumer_data: Dict[str, Any]) -> List[Dict[str, str]]:
        """Validate consumer personal information for FCRA compliance."""
        violations = []
        violation_base = self._create_violation_base(consumer_data)
        
        # Map bureau_code to ECOA
        bureau_code = self.get_field_value(consumer_data, "account_ownership") or "Individual"
        ecoa_code = self._map_bureau_code_to_ecoa(bureau_code)
        consumer_data["ecoa_code"] = ecoa_code

        # 1. Validate required identification fields
        required_fields = [
            ("surname", "Surname"),
            ("first_name", "First Name"),
            ("ssn", "Social Security Number"),
            ("date_of_birth", "Date of Birth")
        ]
        
        for field, display_name in required_fields:
            value = self.get_field_value(consumer_data, field)
            if not value or str(value).strip() in ["", "N/A", "-", "--"]:
                violations.append({
                    **violation_base,
                    "violation_name": f"Missing {display_name}",
                    "compliance_issue": f"FCRA requires accurate reporting of {display_name}",
                    "issue_summary": f"{display_name} is required for proper consumer identification",
                    "impact_on_credit_report": "May affect credit report accuracy and consumer matching",
                    "responsible_field": field,
                    "legal_reference": "FCRA § 623(a)(1)(A)",
                    "legal_explanation": "Furnishers must provide complete and accurate identifying information"
                })

        # 2. SSN validation
        ssn = self.get_field_value(consumer_data, "ssn", "")
        if ssn:
            # Remove any hyphens or spaces for validation
            clean_ssn = str(ssn).replace("-", "").replace(" ", "").strip()
            if not (clean_ssn.isdigit() and len(clean_ssn) == 9):
                violations.append({
                    **violation_base,
                    "violation_name": "Invalid SSN Format",
                    "compliance_issue": "SSN must contain exactly 9 numeric digits",
                    "issue_summary": "Incorrect SSN format may prevent proper consumer identification",
                    "impact_on_credit_report": "May cause incorrect consumer matching or mixed files",
                    "responsible_field": "ssn",
                    "legal_reference": "FCRA § 605(a)",
                    "legal_explanation": "Consumer identifying information must be accurate"
                })

        # 3. ECOA code validation
        valid_ecoa_codes = {"1", "2", "T", "W", "I", "M", "Z", "S", "C", "A"}
        if ecoa_code not in valid_ecoa_codes:
            violations.append({
                **violation_base,
                "violation_name": "Invalid ECOA Code",
                "compliance_issue": f"ECOA code '{ecoa_code}' is not valid",
                "issue_summary": f"ECOA code must be one of: {', '.join(sorted(valid_ecoa_codes))}",
                "impact_on_credit_report": "Incorrect ECOA code may misrepresent account responsibility",
                "responsible_field": "ecoa_code",
                "legal_reference": "FCRA § 623(a)(1)(A)",
                "legal_explanation": "Furnishers must provide accurate information"
            })
        
        return violations




    # def validate_consumer_info(self, consumer_data: Dict[str, Any]) -> List[Dict[str, str]]:
    #     """Validate consumer personal information for FCRA compliance."""
    #     violations = []
    #     violation_base = self._create_violation_base(consumer_data)
        
    #     # Map bureau_code to ECOA
    #     bureau_code = consumer_data.get("bureau_code", "Individual")
    #     ecoa_code = self._map_bureau_code_to_ecoa(bureau_code)
    #     consumer_data["ecoa_code"] = ecoa_code

    #     # Required identification fields
    #     required_fields = [
    #         ("surname", "Surname"),
    #         ("first_name", "First Name"),
    #         ("ssn", "Social Security Number"),
    #         ("date_of_birth", "Date of Birth")
    #     ]
        
    #     for field, display_name in required_fields:
    #         if not consumer_data.get(field):
    #             violation = violation_base.copy()
    #             violation.update({
    #                 "violation_name": f"Missing {display_name}",
    #                 "compliance_issue": f"FCRA requires accurate reporting of {display_name}",
    #                 "issue_summary": f"{display_name} is required for proper consumer identification",
    #                 "impact_on_credit_report": "May affect credit report accuracy and consumer matching",
    #                 "responsible_field": field,
    #                 "legal_reference": "FCRA § 623(a)(1)(A)",
    #                 "legal_explanation": "Furnishers must provide complete and accurate identifying information"
    #             })
    #             violations.append(violation)

    #     # SSN validation
    #     ssn = consumer_data.get("ssn", "")
    #     if ssn and not (ssn.isdigit() and len(ssn) == 9):
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Invalid SSN Format",
    #             "compliance_issue": "SSN must contain exactly 9 numeric digits",
    #             "issue_summary": "Incorrect SSN format may prevent proper consumer identification",
    #             "impact_on_credit_report": "May cause incorrect consumer matching or mixed files",
    #             "responsible_field": "ssn",
    #             "legal_reference": "FCRA § 605(a)",
    #             "legal_explanation": "Consumer identifying information must be accurate"
    #         })
    #         violations.append(violation)

    #     valid_ecoa_codes = {"1", "2", "T", "W", "I", "M", "Z", "S", "C", "A"}
    #     if ecoa_code not in valid_ecoa_codes:
    #         violation = violation_base.copy()
    #         violation.update({
    #             "violation_name": "Invalid ECOA Code",
    #             "compliance_issue": f"ECOA code '{ecoa_code}' is not valid",
    #             "issue_summary": f"ECOA code must be one of: {', '.join(sorted(valid_ecoa_codes))}",
    #             "impact_on_credit_report": "Incorrect ECOA code may misrepresent account responsibility",
    #             "responsible_field": "ecoa_code",
    #             "legal_reference": "FCRA § 623(a)(1)(A)",
    #             "legal_explanation": "Furnishers must provide accurate information"
    #         })
    #         violations.append(violation)
        
    #     return violations

    def validate_all(self, account: Dict[str, Any]) -> List[Dict[str, str]]:
        """Run all FCRA validations on an account."""
        violations = []
        violation_attribute = account.get("violation_attribute")
        
        if violation_attribute == "accountHistories":
            violations.extend(self.validate_accuracy(account))
            violations.extend(self.validate_reporting_timeframes(account))
            violations.extend(self.validate_dispute_handling(account))
            # Add other account history specific validations
            
        elif violation_attribute == "inquiries":
            violations.extend(self.validate_permissible_purpose(account))
            # Add other inquiry specific validations
            
        elif violation_attribute == "publicRecords":
            violations.extend(self.validate_reporting_timeframes(account))
            violations.extend(self.validate_dispute_handling(account))
            # Add other public record specific validations
            
        # Common validations for all types
        violations.extend(self.validate_identity_theft(account))
        violations.extend(self.validate_consumer_disclosure(account))
                

        # Handle consumer info validation separately
        if account.get("personalInformation"):
            try:
                consumer_violations = self.validate_consumer_info(account.get("personalInformation", {}))
                if consumer_violations:
                    violations.extend(consumer_violations)
            except Exception as e:
                logger.error(f"Error in validate_consumer_info: {str(e)}")

        return violations or []  # Always return a list, even if empty



def extract_account_fields(data):
    extracted_data = {
        "accountHistories": [],
        "creditScores": [],
        "inquiries": [],
        "publicRecords": [],
        "summary": [],
        "personalInformation": []
    }

    # Check if 'report' exists in the data and use it as the base
    report_data = data.get("report", {}) if isinstance(data, dict) else {}

    # Extract account histories
    if "accountHistories" in report_data:
        for account in report_data["accountHistories"]:
            account["violation_attribute"] = "accountHistories"   #Added this
            extracted_data["accountHistories"].append({
                "id": account.get("id"),  # Mandatory field
                "account_number": account.get("account_number"),
                "account_type": account.get("account_type"),
                "account_detail": account.get("portfolio_type"),
                "account_status": account.get("account_status"),
                "balance": account.get("current_balance"),
                "date_opened": account.get("date_opened"),
                "date_last_active": account.get("date_of_account_information"),
                "payment_history": account.get("payment_history"),
                "late_status": account.get("worst_payment_status"),
                "credit_bureau_id": account.get("credit_bureau_id"),
                "furnisher_name": account.get("furnisher_name"),
                "monthly_payment": account.get("scheduled_monthly_payment"),
                "high_credit": account.get("high_credit"),
                "credit_limit": account.get("credit_limit"),
                "credit_bureau_name": account.get("credit_bureau_name"),
                "past_due": account.get("amount_past_due"),
                "bureau_code": account.get("account_ownership"),
                "number_of_months": account.get("terms_duration"),
                "payment_status": account.get("payment_status"),
                "last_reported": account.get("last_reported"),
                "date_last_payment": account.get("date_of_last_payment"),
                "comments": account.get("special_comment")
            })

    # Extract credit scores
    if "creditScores" in report_data:
        for score in report_data["creditScores"]:
            extracted_data["creditScores"].append({
                "id": score.get("id"),  # Mandatory field
                "credit_score": score.get("credit_score"),
                "type": score.get("type"),
                "credit_bureau_id": score.get("credit_bureau_id"),
                "created_at": score.get("created_at"),
                "credit_reporting_agency": score.get("credit_reporting_agency", {}).get("name")
            })

    # Extract inquiries
    if "inquiries" in report_data:
        for inquiry in report_data["inquiries"]:
            extracted_data["inquiries"].append({
                "id": inquiry.get("id"),  # Mandatory field
                "creditor_name": inquiry.get("creditor_name"),  # Updated to match JSON
                "credit_bureau": inquiry.get("credit_bureau_id"),  # Updated to match JSON
                "date_of_inquiry": inquiry.get("inquiry_date"),  # Updated to match JSON
                "class_type": inquiry.get("class_type"),
                "type": inquiry.get("type"),
                "text": inquiry.get("text")
            })

    # Extract public records
    if "publicRecords" in report_data:
        for record in report_data["publicRecords"]:
            extracted_data["publicRecords"].append({
                "id": record.get("id"),  # Mandatory field
                "class_type": record.get("class_type"),
                "date_filed_reported": record.get("date_filed_reported"),
                "industry_type": record.get("industry_type"),
                "type": record.get("type"),
                "bureau_dispute_status": record.get("bureau_dispute_status"),
                "creditor_dispute_status": record.get("creditor_dispute_status"),
                "reference_number": record.get("reference_number"),
                "record_type": record.get("record_type"),
                "status": record.get("status"),
                "court_name": record.get("court_name"),
                "credit_bureau_id": record.get("credit_bureau_id"),
                "amount": record.get("amount")
            })

    # Extract summary
    if "summary" in report_data:
        for summary in report_data["summary"]:
            extracted_data["summary"].append({
                # "id": summary.get("id"),  # Mandatory field (though not present in JSON, included for consistency)
                "credit_bureau_id": summary.get("credit_bureau_id"),
                "total_accounts": summary.get("total_accounts"),
                "open_accounts": summary.get("open_accounts"),
                "closed_accounts": summary.get("closed_accounts"),
                "delinquent": summary.get("delinquent"),
                "derogatory": summary.get("derogatory"),
                "balances": summary.get("balances"),
                "payments": summary.get("payments"),
                "public_records": summary.get("public_records"),
                "inquiries": summary.get("inquiries"),
                "credit_reporting_agency": summary.get("credit_reporting_agency", {}).get("name")
            })

    # Extract personal information
    if "personalInformation" in report_data:
        for info in report_data["personalInformation"]:
            extracted_data["personalInformation"].append({
                # "id": info.get("id"),  # Mandatory field (though not present in JSON, included for consistency)
                "name": info.get("name"),
                "dob": info.get("dob"),
                "aka_name": info.get("aka_name"),
                "current_addresses": info.get("current_addresses"),
                "previous_addresses": info.get("previous_addresses"),
                "employers": info.get("employers"),
                "credit_bureau_id": info.get("credit_bureau_id"),
                "credit_reporting_agency": info.get("credit_reporting_agency", {}).get("name")
            })

    return extracted_data






def analyze_account(json_data):
    try:
        if not json_data or "report" not in json_data:
            return {"error": "No account data provided"}
        report_data = json_data["report"]
        result = detect_violations(report_data)
        return result
    except Exception as e:
        return {"error": f"Error detecting violations: {str(e)}"}


def has_meaningful_data(item: Dict[str, Any]) -> bool:
    return any(value is not None and value not in ("N/A", "--", "-") for value in item.values())


def detect_violations(account: Dict[str, Any]) -> Dict[str, Any]:
    """Detects both Metro-2 and FCRA violations for an account, processing only segments with data."""
    try:
        extracted_data = extract_account_fields(account)
        metro2_validator = Metro2Validator()
        fcra_validator = FCRAValidator()

        result = {
            "status": "success",
            "total_accounts_processed": 0,
            "violations_by_account": []
        }

        # Process accountHistories
        for acc in extracted_data["accountHistories"]:
            if has_meaningful_data(acc):
                try:
                    acc["violation_attribute"] = "accountHistories"
                    metro2_violations = metro2_validator.validate_all(acc) or []
                    fcra_violations = fcra_validator.validate_all(acc) or []
                    if metro2_violations or fcra_violations:  # Only include if there are violations
                        result["violations_by_account"].append({
                            "account_number": acc.get("account_number", "N/A"),
                            "credit_bureau_id": acc.get("credit_bureau_id", "N/A"),
                            "creditor_name": acc.get("furnisher_name", "N/A"),
                            "id": acc.get("id", "N/A"),
                            "violations": {
                                "metro2_violations": metro2_violations,
                                "fcra_violations": fcra_violations
                            }
                        })
                    result["total_accounts_processed"] += 1
                except Exception as e:
                    logger.error(f"Error processing account {acc.get('account_number', 'N/A')}: {str(e)}")
                    continue

        # Process inquiries
        for inquiry in extracted_data["inquiries"]:
            if has_meaningful_data(inquiry):
                inquiry["violation_attribute"] = "inquiries"
                fcra_violations = fcra_validator.validate_permissible_purpose({"inquiries": [inquiry]})
                if fcra_violations:
                    result["violations_by_account"].append({
                        "account_number": "N/A",
                        "credit_bureau_id": inquiry.get("credit_bureau_id", "N/A"),
                        "creditor_name": inquiry.get("creditor_name", "N/A"),
                        "id": inquiry.get("id", "N/A"),
                        "violations": {
                            "metro2_violations": [],
                            "fcra_violations": fcra_violations
                        }
                    })
                    result["total_accounts_processed"] += 1

        # Process publicRecords
        for record in extracted_data["publicRecords"]:
            if has_meaningful_data(record):
                record["violation_attribute"] = "publicRecords"
                metro2_violations = metro2_validator.validate_all(record)
                fcra_violations = fcra_validator.validate_all(record)
                if metro2_violations or fcra_violations:
                    result["violations_by_account"].append({
                        "account_number": record.get("account_number", "N/A"),
                        "credit_bureau_id": record.get("credit_bureau_id", "N/A"),
                        "creditor_name": record.get("creditor_name", "N/A"),
                        "reference_number": record.get("reference_number", "N/A"),
                        "id": record.get("id", "N/A"),
                        "violations": {
                            "metro2_violations": metro2_violations,
                            "fcra_violations": fcra_violations
                        }
                    })
                    result["total_accounts_processed"] += 1

        if result["total_accounts_processed"] == 0:
            result["status"] = "no_data"
            result["message"] = "No meaningful data found to process."

        return result
    except Exception as e:
        logger.error(f"Error in detect_violations: {str(e)}")
        return {
            "status": "error",
            "message": f"An error occurred while processing violations: {str(e)}"
        }


def load_data(file_content: str) -> Dict[str, Any]:
    """Load and validate JSON data."""
    try:
        data = json.loads(file_content)
        if not isinstance(data, dict):
            raise ValueError("JSON content is not a dictionary")
        return data
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON format: {e}")
    except Exception as e:
        raise ValueError(f"Error loading data: {e}")



def sort_accounts_by_credit_bureau(data: Dict[str, Any]) -> Dict[str, Any]:
    """Sort accounts by credit bureau."""
    credit_bureaus = {1: "TransUnion", 2: "Equifax", 3: "Experian"}
    sorted_data = {bureau: [] for bureau in credit_bureaus.values()}

    accounts = data.get("report", {}).get("accountHistories", [])

    if not accounts:
        return {"error": "No accounts found in the uploaded JSON file."}

    for account in accounts:
        bureau_id = account.get('credit_bureau_id')
        
        if bureau_id in credit_bureaus:
            bureau_name = credit_bureaus[bureau_id]
            sorted_data[bureau_name].append(account)
        else:
            logger.warning(f"Skipping account {account.get('account_number', 'N/A')} - Unknown credit_bureau_id: {bureau_id}")

    if not any(sorted_data.values()):
        return {"error": "No accounts matched the credit bureaus. Check `credit_bureau_id` values."}

    return sorted_data

# class DetectViolationsView(APIView):
# def post(self, request, *args, **kwargs):
# try:
# account = request.data.get("account")
# if not account:
# return Response({"error": "No account data provided"}, status=status.HTTP_400_BAD_REQUEST)

#         violations = detect_violations(account)
#         return Response(violations, status=status.HTTP_200_OK)
        
#     except Exception as e:
#         logger.error(f"Error in DetectViolationsView: {str(e)}")
#         return Response(
#             {"error": f"An unexpected error occurred: {str(e)}"}, 
#             status=status.HTTP_500_INTERNAL_SERVER_ERROR
#         )