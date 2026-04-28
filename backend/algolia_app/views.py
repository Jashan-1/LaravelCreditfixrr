# report_compare_api/views.py

import json
import logging
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from .utils import ReportLinker 

logger = logging.getLogger(__name__)

@csrf_exempt
def link_report_items(request):
    """
    API Endpoint to link Accounts AND Inquiries from the latest report 
    to the previous month's report.
    """
    if request.method != 'POST':
        return JsonResponse({'error': 'Only POST requests are allowed'}, status=405)

    try:
        data = json.loads(request.body)
        user_id_raw = data.get('user_id')
        user_type = data.get('user_type')

        # 1. Validation matching utils.py style
        if user_id_raw is None or not user_type:
            return JsonResponse({'error': 'Both "user_id" and "user_type" are required.'}, status=400)

        try:
            user_id = int(user_id_raw)
        except (ValueError, TypeError):
            return JsonResponse({'error': 'The "user_id" must be a valid integer.'}, status=400)

        # 2. Run the Linker
        linker = ReportLinker(user_id, user_type)
        result = linker.process_linking()

        # 3. Handle specific error cases
        if result['status'] == 'error':
            return JsonResponse(result, status=400)
        
        return JsonResponse(result, status=200)

    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON body'}, status=400)
    except Exception as e:
        logger.error(f"Unexpected error in link_report_items: {e}", exc_info=True)
        return JsonResponse({'error': 'Internal server error'}, status=500)


@csrf_exempt
def preview_report_linking(request):
    """
    API Endpoint to visualize linking without saving changes.
    """
    if request.method != 'POST':
        return JsonResponse({'error': 'POST only'}, status=405)

    try:
        data = json.loads(request.body)
        user_id = int(data.get('user_id'))
        user_type = data.get('user_type')

        linker = ReportLinker(user_id, user_type)
        # PASS PREVIEW=TRUE
        result = linker.process_linking(preview=True) 

        return JsonResponse(result)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)