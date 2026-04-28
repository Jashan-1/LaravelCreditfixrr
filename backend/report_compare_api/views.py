
# # report_compare_api/views.py

# import json
# import logging
# from decimal import Decimal
# from datetime import datetime, date

# from django.http import JsonResponse
# from django.views.decorators.csrf import csrf_exempt

# # Import the orchestrator function
# from .utils import handle_comparison_query 

# logger = logging.getLogger(__name__)

# def json_serial(obj):
#     """JSON serializer for objects not serializable by default."""
#     if isinstance(obj, (datetime, date)):
#         return obj.isoformat()
#     if isinstance(obj, Decimal):
#         # Convert Decimal to float for JSON serialization
#         return float(obj)
#     raise TypeError(f"Type {type(obj)} not serializable")

# @csrf_exempt
# def compare_reports(request):
#     """
#     Handles user queries for Month-Over-Month credit report comparison.
#     """
#     if request.method != 'POST':
#         return JsonResponse({'error': 'Only POST requests are allowed'}, status=405)

#     try:
#         data = json.loads(request.body)
#         # --- Field has been removed ---
#         # question = data.get('question') 
#         user_id_raw = data.get('user_id')

#         # --- 1. Input Validation (Only user_id is required) ---
#         if user_id_raw is None:
#             return JsonResponse({'error': 'The "user_id" field is required.'}, status=400)
        
#         try:
#             user_id = int(user_id_raw)
#         except (ValueError, TypeError):
#             return JsonResponse({'error': 'The "user_id" must be a valid integer.'}, status=400)

#         # --- 2. Orchestrate Comparison Agents ---
#         # Call handle_comparison_query with only user_id
#         final_answer = handle_comparison_query(user_id) 

#         # --- 3. Return the Final Response ---
#         # 'question' field removed from the response
#         return JsonResponse({
#             'user_id': user_id,
#             'route_taken': 'PYTHON_COMPARISON',
#             'comparison_summary': final_answer.get('comparison_summary'),
#             'natural_answer': final_answer.get('natural_answer'),
#             'status': final_answer.get('status')
#         }, json_dumps_params={'default': json_serial})

#     except json.JSONDecodeError:
#         return JsonResponse({'error': 'Invalid JSON in request body'}, status=400)
#     except Exception as e:
#         logger.error(f"An unexpected error occurred in the compare_reports view: {e}", exc_info=True)
#         return JsonResponse({'error': 'An internal server error occurred.'}, status=500)

# report_compare_api/views.py

import json
import logging
from decimal import Decimal
from datetime import datetime, date

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

# Import the orchestrator function
from .utils import handle_comparison_query 

logger = logging.getLogger(__name__)

def json_serial(obj):
    """JSON serializer for objects not serializable by default."""
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        # Convert Decimal to float for JSON serialization
        return float(obj)
    raise TypeError(f"Type {type(obj)} not serializable")

@csrf_exempt
def compare_reports(request):
    """
    Handles user queries for Month-Over-Month credit report comparison.
    """
    if request.method != 'POST':
        return JsonResponse({'error': 'Only POST requests are allowed'}, status=405)

    try:
        data = json.loads(request.body)
        user_id_raw = data.get('user_id')
        user_type = data.get('user_type')   

        # --- 1. Input Validation (Only user_id is required) ---
        if user_id_raw is None or user_type is None: # <-- NEW: Check for both fields
            return JsonResponse({'error': 'Both "user_id" and "user_type" fields are required.'}, status=400)
        
        try:
            user_id = int(user_id_raw)
        except (ValueError, TypeError):
            return JsonResponse({'error': 'The "user_id" must be a valid integer.'}, status=400)

        # --- 2. Orchestrate Comparison Agents ---
        final_answer = handle_comparison_query(user_id, user_type)

        # --- 3. Return the Final Response (FLATTENED STRUCTURE) ---
        return JsonResponse({
            # Top-level fields required by the desired output
            'error': final_answer.get('error', True),
            'message': final_answer.get('message'),
            'data': final_answer.get('data'),
            
            # Additional fields to keep (or remove if desired)
            'user_id': user_id,
            'natural_answer': final_answer.get('natural_answer'),
            'status': final_answer.get('status') # This is useful for front-end control flow
            
            # Removed: comparison_summary, route_taken
        }, json_dumps_params={'default': json_serial})

    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON in request body'}, status=400)
    except Exception as e:
        logger.error(f"An unexpected error occurred in the compare_reports view: {e}", exc_info=True)
        return JsonResponse({'error': 'An internal server error occurred.'}, status=500)