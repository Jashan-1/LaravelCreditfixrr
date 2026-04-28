import json
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.db import connection
from .utils import calculate_single_paydown_target



@csrf_exempt
def paydown_calculator_view(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)

    try:
        payload = json.loads(request.body)
        user_id = payload.get('user_id')
        user_type = payload.get('user_type')
        target_account_id = payload.get('account_id')
        chosen_pct = payload.get('percentage')
        # New payload field: target_months (1-12)
        target_months = payload.get('target_months', 12) 

        # NEW: Handle Aggregate Calculation (detect by presence of total_credit_limit/balance)
        total_balance = payload.get('total_credit_balance')
        total_limit = payload.get('total_credit_limit')
        target_pct = payload.get('target_utilization_percentage')
        # Get Total Credit Usage if provided (e.g., 33.3)
        total_credit_usage = payload.get('total_credit_usage') or payload.get('current_utilization_pct')
        
        if total_balance is not None and total_limit is not None:
            # This is an aggregate calculation
            if not all([total_balance, total_limit, target_pct]):
                return JsonResponse({
                    'error': 'Missing required fields for aggregate calculation: total_credit_balance, total_credit_limit, target_utilization_percentage'
                }, status=400)
            
            months = payload.get('target_months', 12)
            
            result = calculate_single_paydown_target(
                total_balance, 
                total_limit, 
                target_pct, 
                "Total Credit Profile", 
                target_months=months,
                current_utilization_pct=total_credit_usage
            )
            
            # Check if calculation returned an error
            if result.get("error"):
                return JsonResponse({
                    "status": "success",
                    "data": {
                        "status": "fail",
                        "message": result.get("reason", "Aggregate calculation failed")
                    }
                })
            
            return JsonResponse({"status": "success", "data": result})

        # Individual account calculation
        if not all([user_id, user_type, target_account_id, chosen_pct]):
            return JsonResponse({'error': 'Missing required fields: user_id, user_type, account_id, percentage'}, status=400)

        # LIGHTNING FAST: Query the flat table directly using the Primary Key
        query = """
            SELECT furnisher_name, balance, credit_limit, high_credit, account_status
            FROM account_histories
            WHERE id = %s AND user_id = %s
            LIMIT 1
        """
        
        with connection.cursor() as cursor:
            cursor.execute(query, [target_account_id, user_id])
            row = cursor.fetchone()
            
            if not row:
                return JsonResponse({
                    "status": "success",
                    "data": {
                        "status": "fail",
                        "message": f"Account {target_account_id} not found for this user."
                    }
                })
            
            # Map columns to a dictionary
            acct = {
                "name": row[0],
                "balance": row[1],
                "limit": row[2] or row[3],  # Prioritize credit_limit, fallback to high_credit
                "status": (row[4] or "").lower()
            }

        # Validate Account Status
        if "open" not in acct["status"]:
            return JsonResponse({
                "status": "success",
                "data": {
                    "status": "fail",
                    "message": f"Account is {acct['status'].upper()}. Plans only for OPEN accounts."
                }
            })

        # Calculate with dynamic months
        res = calculate_single_paydown_target(
            acct["balance"], 
            acct["limit"], 
            chosen_pct, 
            acct["name"],
            target_months=target_months
        )

        # Check if calculation returned an error
        if res.get("error"):
            return JsonResponse({
                "status": "success",
                "data": {
                    "status": "fail",
                    "message": res.get("reason", "Calculation failed")
                }
            })

        return JsonResponse({"status": "success", "data": res})
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)


# @csrf_exempt
# def paydown_calculator_view(request):
#     if request.method != 'POST':
#         return JsonResponse({'error': 'POST required'}, status=405)

#     try:
#         payload = json.loads(request.body)
#         user_id = payload.get('user_id')
#         user_type = payload.get('user_type')
#         target_account_id = payload.get('account_id')  # The ID from the frontend
#         chosen_pct = payload.get('percentage')         # e.g., 10
#         credit_bureau = payload.get('credit_bureau')    # e.g., "transunion", "experian", "equifax"

#         if not all([user_id, user_type, target_account_id, chosen_pct]):
#             return JsonResponse({'error': 'Missing required fields: user_id, user_type, account_id, percentage'}, status=400)

#         # 1. Fetch latest report JSON blob
#         query = "SELECT account_history FROM identity_i_q_s WHERE user_id = %s AND user_type = %s ORDER BY created_at DESC LIMIT 1"
        
#         with connection.cursor() as cursor:
#             cursor.execute(query, [user_id, user_type])
#             row = cursor.fetchone()
#             if not row or not row[0]:
#                 return JsonResponse({'error': 'No report data'}, status=404)
            
#             history = row[0]
#             if isinstance(history, str): history = json.loads(history)

#         # 2. Find the specific account by ID and credit_bureau (if provided) within the flattened JSON
#         target_acct = None
#         valid_accounts = []  # Track accounts with valid data for suggestions
        
#         # Normalize credit_bureau for case-insensitive matching
#         bureau_filter = None
#         if credit_bureau:
#             bureau_filter = credit_bureau.lower()
        
#         for acct in flatten_list(history):
#             # Match account ID
#             account_id_matches = str(acct.get('id')) == str(target_account_id)
            
#             # Match credit_bureau if provided (case-insensitive)
#             bureau_matches = True
#             if bureau_filter:
#                 acct_bureau = (acct.get('credit_bureau') or "").lower()
#                 bureau_matches = acct_bureau == bureau_filter
            
#             # If both match, we found our target account
#             if account_id_matches and bureau_matches:
#                 target_acct = acct
#                 break
            
#             # Also collect accounts with valid balance/limit for suggestions
#             acct_balance = acct.get('balance')
#             acct_limit = acct.get('credit_limit') or acct.get('high_credit')
#             if (acct_balance and acct_balance != "--" and 
#                 acct_limit and acct_limit != "--" and
#                 isinstance(acct.get('id'), (int, str))):
#                 valid_accounts.append({
#                     'id': acct.get('id'),
#                     'name': acct.get('furnisher_name', 'Unknown'),
#                     'bureau': acct.get('credit_bureau', 'Unknown'),
#                     'balance': acct_balance,
#                     'limit': acct_limit
#                 })
        
#         if not target_acct:
#             bureau_msg = f" with credit_bureau '{credit_bureau}'" if credit_bureau else ""
#             return JsonResponse({
#                 'error': f'Account ID {target_account_id}{bureau_msg} not found in report history'
#             }, status=404)

#         # 3. Calculate and return only the selected target
#         limit = target_acct.get('credit_limit') or target_acct.get('high_credit')
#         balance = target_acct.get('balance')
#         name = target_acct.get('furnisher_name', 'Unknown')

#         # Debug logging
#         import logging
#         logger = logging.getLogger(__name__)
#         bureau_info = f", Bureau: {target_acct.get('credit_bureau', 'N/A')}" if target_acct.get('credit_bureau') else ""
#         logger.info(f"Account found: {name}, Balance: {balance}, Limit: {limit}, Account ID: {target_account_id}{bureau_info}")
        
#         # Pre-validate balance and limit before calculation
#         if balance in [None, "", "--", "-"] or limit in [None, "", "--", "-"]:
#             suggestion = ""
#             if valid_accounts:
#                 bureau_hint = f" ({valid_accounts[0].get('bureau', 'N/A')})" if valid_accounts[0].get('bureau') else ""
#                 suggestion = f" Try using account ID {valid_accounts[0]['id']} ({valid_accounts[0]['name']}{bureau_hint}) which has valid data."
#             bureau_msg = f" from {credit_bureau}" if credit_bureau else ""
#             return JsonResponse({
#                 'status': 'fail', 
#                 'reason': f"Account {target_account_id} ({name}{bureau_msg}) has invalid balance or limit values. Balance: '{balance}', Limit: '{limit}'.{suggestion}"
#             }, status=400)

#         result = calculate_single_paydown_target(balance, limit, chosen_pct, name)

#         if result.get("error"):
#             logger.warning(f"Calculation error: {result.get('reason')}")
#             return JsonResponse({'status': 'fail', 'reason': result["reason"]}, status=400)

#         return JsonResponse({"status": "success", "data": result})

#     except Exception as e:
#         return JsonResponse({'status': 'error', 'message': str(e)}, status=500)










# import json
# from django.http import JsonResponse
# from django.views.decorators.csrf import csrf_exempt
# from django.db import connection
# from .utils import calculate_single_paydown_target

# @csrf_exempt
# def paydown_calculator_view(request):
#     if request.method != 'POST':
#         return JsonResponse({'error': 'POST required'}, status=405)

#     try:
#         payload = json.loads(request.body)
#         user_id = payload.get('user_id')
#         target_account_id = payload.get('account_id')
#         chosen_pct = payload.get('percentage')

#         if not all([user_id, target_account_id, chosen_pct]):
#             return JsonResponse({'error': 'Missing required fields'}, status=400)

#         # LIGHTNING FAST: Query the flat table directly using the Primary Key
#         query = """
#             SELECT furnisher_name, balance, credit_limit, high_credit, account_status
#             FROM account_histories
#             WHERE id = %s AND user_id = %s
#             LIMIT 1
#         """
        
#         with connection.cursor() as cursor:
#             cursor.execute(query, [target_account_id, user_id])
#             row = cursor.fetchone()
            
#             if not row:
#                 return JsonResponse({
#                     "status": "fail", 
#                     "reason": f"Account {target_account_id} not found for this user."
#                 }, status=404)
            
#             # Map columns to a dictionary
#             acct = {
#                 "name": row[0],
#                 "balance": row[1],
#                 "limit": row[2] or row[3], # Prioritize credit_limit, fallback to high_credit
#                 "status": (row[4] or "").lower()
#             }

#         # Validate Account Status
#         if "open" not in acct["status"]:
#             return JsonResponse({
#                 "status": "fail", 
#                 "reason": f"Account is {acct['status'].upper()}. Plans only for OPEN accounts."
#             }, status=400)

#         # Calculation using existing logic
#         result = calculate_single_paydown_target(acct["balance"], acct["limit"], chosen_pct, acct["name"])

#         if result.get("error"):
#             return JsonResponse({"status": "fail", "reason": result["reason"]}, status=200)

#         return JsonResponse({"status": "success", "data": result})

#     except Exception as e:
#         return JsonResponse({'status': 'error', 'message': str(e)}, status=500)