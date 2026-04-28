# s_letter_api/views.py

import json
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from .utils import process_special_letter_request
from .utils_v2 import process_special_letter_request_v2


@csrf_exempt
@require_http_methods(["POST"])
def generate_special_letter_view(request):
    """
    API view to generate a special complaint letter.
    """
    try:
        payload = json.loads(request.body)

        # Validate essential keys
        required_keys = ['user_info', 'previous_letter_summary', 'complaint_type']
        if not all(key in payload for key in required_keys):
            return JsonResponse({'status': 'error', 'message': 'Missing required keys in payload.'}, status=400)

        # Call the main processing function from utils.py
        result = process_special_letter_request(payload)

        if result.get("status") == "error":
            return JsonResponse(result, status=500)

        return JsonResponse(result, status=200)

    except json.JSONDecodeError:
        return JsonResponse({'status': 'error', 'message': 'Invalid JSON format.'}, status=400)
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': f'An unexpected error occurred: {str(e)}'}, status=500)


@csrf_exempt
@require_http_methods(["POST"])
def generate_special_letter_view_v2(request):
    """
    V2: Generate complaint letter from CreditProfileSnapshot analysis.

    Required: user_id, user_info, complaint_type.
    Optional:
      - items: list of items to target (accounts, inquiries, public records).
               Each item can have: item_id, item_type, furnisher_name, bureau,
               account_type, account_status.
               When provided, fetches 3-month historical context for chronological evidence.
      - language: letter language (default: English).
    """
    try:
        payload = json.loads(request.body)
        required_keys = ['user_id', 'user_info', 'complaint_type']
        if not all(key in payload for key in required_keys):
            return JsonResponse(
                {'status': 'error', 'message': 'Missing required keys: user_id, user_info, complaint_type.'},
                status=400,
            )
        result = process_special_letter_request_v2(payload)
        if result.get("status") == "error":
            return JsonResponse(result, status=500)
        return JsonResponse(result, status=200)
    except json.JSONDecodeError:
        return JsonResponse({'status': 'error', 'message': 'Invalid JSON format.'}, status=400)
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)