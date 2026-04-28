from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

def flatten_list(nested_list_or_dict):
    """Yields dictionaries from potentially deep nested lists/dicts."""
    if isinstance(nested_list_or_dict, dict):
        list_keys = ['accounts', 'items', 'data', 'inquiries'] 
        for key in list_keys:
            if key in nested_list_or_dict:
                yield from flatten_list(nested_list_or_dict[key])
        if 'id' in nested_list_or_dict or 'furnisher_name' in nested_list_or_dict or 'inquiry_date' in nested_list_or_dict:
            yield nested_list_or_dict
        return
    if isinstance(nested_list_or_dict, list):
        for item in nested_list_or_dict:
            yield from flatten_list(item)
        return
    return

def clean_numeric_string(s):
    """Zero-overhead cleaner for currency strings."""
    if s is None or s == "" or s == "--":
        return None
    # Optimized string replacement
    s = str(s).translate({ord(i): None for i in '$, '})
    try:
        return Decimal(s)
    except (InvalidOperation, ValueError):
        return None


# def calculate_single_paydown_target(balance_val, limit_val, target_pct_input, furnisher_name, target_months=12):
#     """
#     Calculates payment targets for a specific percentage over a user-defined timeframe.
#     """
#     cleaned_balance = clean_numeric_string(balance_val)
#     if cleaned_balance is None:
#         return {"error": True, "reason": f"The Credit Balance for {furnisher_name} is missing or invalid."}
#     balance = cleaned_balance
    
#     cleaned_limit = clean_numeric_string(limit_val)
#     if cleaned_limit is None:
#         return {"error": True, "reason": f"The Credit Limit for {furnisher_name} is missing or invalid."}
#     limit = cleaned_limit
    
#     if balance <= 0 or limit <= 0:
#         return {"error": True, "reason": f"The Credit Balance or Credit Limit for {furnisher_name} must be greater than zero."}


# Total utilization:
#     Your Credit Utilization already meets the Paydown utilization target of {target_pct_input}%. No additional payment is needed.
    
#     # Financial targets
#     target_pct = Decimal(target_pct_input) / Decimal(100)
#     target_balance = (limit * target_pct).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
#     total_paydown = max(Decimal("0"), balance - target_balance)
    
#     # Calculate intervals based on target_months
#     # Standard: 4.33 weeks per month, 2.16 bi-weeks per month
#     months = Decimal(target_months)
    
#     monthly_payment = (total_paydown / months).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
#     # Bi-weekly is roughly every 2 weeks (26 periods a year / 12 months)
#     bi_weekly_payment = (total_paydown / (months * Decimal("2.1667"))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
#     # Weekly (52 weeks a year / 12 months)
#     weekly_payment = (total_paydown / (months * Decimal("4.3333"))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    
#     return {
#         "furnisher_name": furnisher_name,
#         "selected_target_pct": f"{target_pct_input}%",
#         "timeframe_months": target_months,
#         "limit": float(limit),
#         "current_balance": float(balance),
#         "target_balance": float(target_balance),
#         "payment_targets": {
#             "weekly": float(weekly_payment),
#             "bi_weekly": float(bi_weekly_payment),
#             "monthly": float(monthly_payment),
#             "total_to_pay": float(total_paydown)
#         },
#         "description": f"Pay down ${total_paydown:,.0f} over the next {target_months} months to reach {target_pct_input}% utilization. Your balance will drop from ${balance:,.0f} to ${target_balance:,.0f}."
#     }


from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

def calculate_single_paydown_target(balance_val, limit_val, target_pct_input, furnisher_name, target_months=12, current_utilization_pct=None):
    """
    Calculates payment targets with a check to see if the target is already met.
    If current_utilization_pct is provided, uses it; otherwise calculates from balance/limit.
    """
    cleaned_balance = clean_numeric_string(balance_val)
    if cleaned_balance is None:
        return {"error": True, "reason": f"The Credit Balance for {furnisher_name} is missing or invalid."}
    balance = cleaned_balance
    
    cleaned_limit = clean_numeric_string(limit_val)
    if cleaned_limit is None:
        return {"error": True, "reason": f"The Credit Limit for {furnisher_name} is missing or invalid."}
    limit = cleaned_limit
    
    # Validation for zero or negative values
    if balance <= 0 or limit <= 0:
        return {"error": True, "reason": f"The Credit Balance or Credit Limit for {furnisher_name} must be greater than zero."}
    
    # 1. Calculate Current Utilization % (use provided value if available, otherwise calculate)
    if current_utilization_pct is not None:
        current_util_pct = Decimal(current_utilization_pct)
    else:
        current_util_pct = (balance / limit) * 100

    # 2. Check if the user already meets or beats the target
    if current_util_pct <= Decimal(target_pct_input):
        return {
            "status": "success",
            "is_target_met": True,
            "furnisher_name": furnisher_name,
            "message": f"Your Credit Utilization already meets the Paydown utilization target of {target_pct_input}%. No additional payment is needed."
        }

    # 3. Proceed with standard calculations if target is NOT met
    target_pct = Decimal(target_pct_input) / Decimal(100)
    target_balance = (limit * target_pct).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    total_paydown = max(Decimal("0"), balance - target_balance)
    
    months = Decimal(target_months)
    
    # Interval calculations
    monthly_payment = (total_paydown / months).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    bi_weekly_payment = (total_paydown / (months * Decimal("2.1667"))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    weekly_payment = (total_paydown / (months * Decimal("4.3333"))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    
    return {
        "status": "success",
        "is_target_met": False,
        "furnisher_name": furnisher_name,
        "selected_target_pct": f"{target_pct_input}%",
        "timeframe_months": target_months,
        "limit": float(limit),
        "current_balance": float(balance),
        "target_balance": float(target_balance),
        "payment_targets": {
            "weekly": float(weekly_payment),
            "bi_weekly": float(bi_weekly_payment),
            "monthly": float(monthly_payment),
            "total_to_pay": float(total_paydown)
        },
        "description": f"Pay down ${total_paydown:,.0f} over the next {target_months} months to reach {target_pct_input}% utilization. Your balance will drop from ${balance:,.0f} to ${target_balance:,.0f}."
    }


# def calculate_single_paydown_target(balance_val, limit_val, target_pct_input, furnisher_name):
#     """
#     Calculates the specific payment targets for a single selected percentage.
#     """
#     # Clean and validate balance
#     cleaned_balance = clean_numeric_string(balance_val)
#     if cleaned_balance is None:
#         return {"error": True, "reason": f"Balance field for {furnisher_name} is empty or invalid (received: '{balance_val}')."}
#     balance = cleaned_balance  # Already a Decimal from clean_numeric_string
    
#     # Clean and validate limit
#     cleaned_limit = clean_numeric_string(limit_val)
#     if cleaned_limit is None:
#         return {"error": True, "reason": f"Credit Limit/High Credit for {furnisher_name} is empty or invalid (received: '{limit_val}')."}
#     limit = cleaned_limit  # Already a Decimal from clean_numeric_string
    
#     # Validate that values are positive
#     if balance <= 0:
#         return {"error": True, "reason": f"Current balance for {furnisher_name} is already $0 or negative."}
#     if limit <= 0:
#         return {"error": True, "reason": f"Credit limit for {furnisher_name} is $0 or invalid, cannot calculate utilization."}
    
#     target_pct = Decimal(target_pct_input) / Decimal(100)

#     # Calculate what the balance SHOULD be (Target Balance)
#     target_balance = (limit * target_pct).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    
#     # Calculate total amount needed to pay down
#     total_paydown = max(Decimal("0"), balance - target_balance)
    
#     return {
#         "furnisher_name": furnisher_name,
#         "selected_target_pct": f"{target_pct_input}%",
#         "limit": float(limit),
#         "current_balance": float(balance),
#         "target_balance": float(target_balance),
#         "payment_targets": {
#             "weekly": float((total_paydown / 52).quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
#             "monthly": float((total_paydown / 12).quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
#             "yearly_total": float(total_paydown)
#         },
#         "description": f"To reach {target_pct_input}% you need to pay down ${total_paydown:,.0f} (target balance ${target_balance:,.0f})."
#     }