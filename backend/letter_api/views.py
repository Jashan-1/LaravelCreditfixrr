# import json
# import asyncio
# from django.http import JsonResponse
# from django.views.decorators.csrf import csrf_exempt
# from django.views.decorators.http import require_http_methods
# from django.utils.decorators import method_decorator
# from django.views import View
# from .utils import credit_dispute_workflow
# import traceback

# @method_decorator(csrf_exempt, name='dispatch')
# class CreditDisputeView(View):
#     """Handle credit dispute letter generation requests"""
    
#     async def post(self, request):
#         try:
#             data = json.loads(request.body)
            
#             # More flexible validation
#             if not data.get('raw_report') and not data.get('accounts'):
#                 return JsonResponse({
#                     'status': 'error',
#                     'message': 'Missing credit report data'
#                 }, status=400)
                
#             # Prepare workflow payload
#             workflow_payload = {
#                 'raw_report': data.get('raw_report'),
#                 'accounts': data.get('accounts'),  # Still support both formats
#                 'user_info': data.get('user_info', {}),
#                 'previous_letters': data.get('previous_letters', {})
#             }
            
#             result = await credit_dispute_workflow.process_credit_reports(workflow_payload)
#             return JsonResponse(result, status=200)
#         except json.JSONDecodeError:
#             return JsonResponse({
#                 'status': 'error',
#                 'message': 'Invalid JSON data'
#             }, status=400)
#         except Exception as e:
#             return JsonResponse({
#                 'status': 'error',
#                 'message': f'An error occurred: {str(e)}'
#             }, status=500)

# @csrf_exempt
# @require_http_methods(["GET"])
# def health_check(request):
#     """Health check endpoint"""
#     return JsonResponse({
#         'status': 'healthy',
#         'service': 'credit-dispute-api',
#         'timestamp': datetime.now().isoformat()
#     })

# @csrf_exempt
# @require_http_methods(["GET"])
# def bureau_info(request):
#     """Get available credit bureau information"""
#     from .utils import BUREAU_MAPPING, BUREAU_ADDRESSES
    
#     bureau_info = {}
#     for bureau_id, bureau_name in BUREAU_MAPPING.items():
#         bureau_info[bureau_id] = {
#             'name': bureau_name,
#             'address': BUREAU_ADDRESSES.get(bureau_name, 'Address not available')
#         }
    
#     return JsonResponse({
#         'status': 'success',
#         'bureaus': bureau_info
#     })

# # Async view wrapper for Django
# def async_view(view_func):
#     """Decorator to handle async views in Django"""
#     def wrapper(request, *args, **kwargs):
#         loop = asyncio.new_event_loop()
#         asyncio.set_event_loop(loop)
#         try:
#             return loop.run_until_complete(view_func(request, *args, **kwargs))
#         finally:
#             loop.close()
#     return wrapper

# # Apply async wrapper to the main view
# credit_dispute_view = async_view(CreditDisputeView.as_view())



# # views.py
# import json
# from django.http import JsonResponse
# from django.views.decorators.csrf import csrf_exempt
# from .utils import process_accounts_with_crewai # Import the main function from utils

# # --- Health Check Endpoint ---

# def health_check(request):
#     """
#     A simple health check endpoint for the API.
#     """
#     return JsonResponse({"status": "ok"})

# # --- Generate Dispute Letters Endpoint ---

# @csrf_exempt # Use this decorator for simplicity, but consider proper CSRF handling in production
# def generate_dispute_letters(request):
#     """
#     Receives a JSON payload with credit account data and generates
#     dispute letters using a CrewAI multi-agent system.
#     """
#     if request.method == 'POST':
#         try:
#             payload = json.loads(request.body)
            
#             # Process the payload using the CrewAI system
#             generated_letters = process_accounts_with_crewai(payload)
            
#             return JsonResponse({
#                 "status": "success",
#                 "message": "Dispute letters generated successfully.",
#                 "letters": generated_letters
#             })
#         except json.JSONDecodeError:
#             return JsonResponse({
#                 "status": "error",
#                 "message": "Invalid JSON payload."
#             }, status=400)
#         except ValueError as e:
#             return JsonResponse({
#                 "status": "error",
#                 "message": str(e)
#             }, status=500)
#         except Exception as e:
#             # Catch any other unexpected errors during CrewAI processing
#             return JsonResponse({
#                 "status": "error",
#                 "message": f"An unexpected error occurred during letter generation: {e}"
#             }, status=500)
#     else:
#         return JsonResponse({
#             "status": "error",
#             "message": "Only POST requests are supported for this endpoint."
#         }, status=405)





# letter_api/views.py

import json
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from datetime import datetime

# Import the main processing function from each of your utils files
from .utils.letters import process_accounts_with_crewai
from .utils.letters_v2 import process_accounts_with_crewai_v2
from .utils.summaries import generate_summaries_from_letters
from .utils.email import generate_email_from_summaries
from .utils.pi_letter import process_personal_info_letters
from .utils.pi_letter_v2 import process_pi_letters

from .utils.pfd import process_negotiation_strategy, process_pay_for_delete_letter
from .utils.translator import translate_batch_content
from .utils.retry import rewrite_dispute_letter

import logging
logger = logging.getLogger(__name__)

# --- Root/Index Endpoint ---
@csrf_exempt
def root(request):
    """Root endpoint that provides API information."""
    return JsonResponse({
        "status": "ok",
        "message": "Creditfixrr AI System API",
        "version": "1.0",
        "timestamp": datetime.now().isoformat(),
        "endpoints": {
            "health": "/ai/api/letter-api/health",
            "generate_dispute_letters": "/ai/api/letter-api/generate-dispute-letters",
            "generate_summaries": "/ai/api/letter-api/generate-summaries",
            "generate_email": "/ai/api/letter-api/generate-email",
            "generate_personal_info_letters": "/ai/api/letter-api/generate-personal-info-letters",
            "generate_negotiation_strategy": "/ai/api/letter-api/generate-negotiation-strategy",
            "generate_pay_for_delete_letter": "/ai/api/letter-api/generate-pay-for-delete-letter",
            "generate_personal_info_letters_v2": "/ai/api/letter-api/v2/generate-personal-info-letters"
        }
    })

# --- Health Check Endpoint ---
@csrf_exempt
def health_check(request):
    """A simple health check endpoint."""
    return JsonResponse({
        "status": "ok",
        "timestamp": datetime.now().isoformat()
    })

# --- API Endpoint for Part 1: Generate Letters ---
@csrf_exempt
def generate_dispute_letters(request):
    """
    Receives a raw credit data payload, analyzes violations,
    and generates dispute letters.
    """
    if request.method == 'POST':
        try:
            payload = json.loads(request.body)
            # Call the function from utils_part1.py
            results = process_accounts_with_crewai(payload)
            return JsonResponse(results)
        except json.JSONDecodeError:
            return JsonResponse({"status": "error", "message": "Invalid JSON payload."}, status=400)
        except Exception as e:
            return JsonResponse({"status": "error", "message": f"An error occurred: {e}"}, status=500)
    return JsonResponse({"status": "error", "message": "Only POST requests are supported."}, status=405)

# --- API Endpoint for Part 2: Generate Summaries ---
@csrf_exempt
def generate_summaries(request):
    """
    Receives the generated letters payload and creates a summary for each letter.
    """
    if request.method == 'POST':
        try:
            payload = json.loads(request.body)
            # Call the function from utils_part2.py
            results = generate_summaries_from_letters(payload)
            return JsonResponse(results)
        except json.JSONDecodeError:
            return JsonResponse({"status": "error", "message": "Invalid JSON payload."}, status=400)
        except Exception as e:
            return JsonResponse({"status": "error", "message": f"An error occurred: {e}"}, status=500)
    return JsonResponse({"status": "error", "message": "Only POST requests are supported."}, status=405)

# --- API Endpoint for Part 3: Generate Email ---
@csrf_exempt
def generate_email(request):
    """
    Receives the generated summaries payload and creates a consolidated email.
    """
    if request.method == 'POST':
        try:
            payload = json.loads(request.body)
            # Call the function from utils_part3.py
            results = generate_email_from_summaries(payload)
            return JsonResponse(results)
        except json.JSONDecodeError:
            return JsonResponse({"status": "error", "message": "Invalid JSON payload."}, status=400)
        except Exception as e:
            return JsonResponse({"status": "error", "message": f"An error occurred: {e}"}, status=500)
    return JsonResponse({"status": "error", "message": "Only POST requests are supported."}, status=405)

@csrf_exempt
def generate_personal_info_letters(request):
    """
    Receives a payload with user info and credit bureau data, identifies
    discrepancies, and generates personal information dispute letters.
    """
    if request.method == 'POST':
        try:
            payload = json.loads(request.body)
            # Call the function from utils/personal_info.py
            results = process_personal_info_letters(payload)
            return JsonResponse(results)
        except json.JSONDecodeError:
            return JsonResponse({"status": "error", "message": "Invalid JSON payload."}, status=400)
        except Exception as e:
            return JsonResponse({"status": "error", "message": f"An error occurred: {e}"}, status=500)
    return JsonResponse({"status": "error", "message": "Only POST requests are supported."}, status=405)


# --- API Endpoint for Pay-for-Delete Strategy ---
@csrf_exempt
def generate_negotiation_strategy(request):
    """
    Receives collection account data and returns a negotiation
    strategy and suggested offer amounts.
    """
    if request.method == 'POST':
        try:
            payload = json.loads(request.body)
            results = process_negotiation_strategy(payload) 
            return JsonResponse(results)
        except Exception as e:
            # ✅ This will now log the full traceback to your console
            logger.error(f"An error occurred in generate_negotiation_strategy: {e}", exc_info=True)
            return JsonResponse({"status": "error", "message": f"An error occurred: {e}"}, status=500)
    return JsonResponse({"status": "error", "message": "Only POST requests are supported."}, status=405)

# --- API Endpoint for Pay-for-Delete Letter ---
@csrf_exempt
def generate_pay_for_delete_letter(request):
    """
    Receives account data and final offer amounts to generate
    the pay-for-delete proposal letter.
    """
    if request.method == 'POST':
        try:
            payload = json.loads(request.body)
            # This function will call a new CrewAI agent to draft the letter
            results = process_pay_for_delete_letter(payload) 
            return JsonResponse(results)
        except Exception as e:
            return JsonResponse({"status": "error", "message": f"An error occurred: {e}"}, status=500)
    return JsonResponse({"status": "error", "message": "Only POST requests are supported."}, status=405)




# --- API Endpoint for Translation ---
@csrf_exempt
def generate_translation(request):
    """
    Receives JSON payload with text or dicts of text, translates to target language.
    """
    if request.method == 'POST':
        try:
            payload = json.loads(request.body)
            # Call the new batch function
            results = translate_batch_content(payload)
            return JsonResponse(results)
        except json.JSONDecodeError:
            return JsonResponse({"status": "error", "message": "Invalid JSON payload."}, status=400)
        except Exception as e:
            return JsonResponse({"status": "error", "message": f"An error occurred: {e}"}, status=500)
    return JsonResponse({"status": "error", "message": "Only POST requests are supported."}, status=405)


# --- API Endpoint for V2 Letter Generation (uses pre-flagged violations from analysis) ---
@csrf_exempt
def generate_letter_v2(request):
    """
    V2: Receives payload with account details (id, credit_bureau_id, furnisher_name,
    account_number, date_opened). Matches to CreditProfileSnapshot analysis,
    uses pre-flagged violations (skips violation analysis), and generates letters.
    Input/output payload format same as generate_dispute_letters.
    """
    if request.method == "POST":
        try:
            payload = json.loads(request.body)
            results = process_accounts_with_crewai_v2(payload)
            return JsonResponse(results)
        except json.JSONDecodeError:
            return JsonResponse({"status": "error", "message": "Invalid JSON payload."}, status=400)
        except Exception as e:
            logger.error(f"V2 letter generation error: {e}", exc_info=True)
            return JsonResponse({"status": "error", "message": str(e)}, status=500)
    return JsonResponse({"status": "error", "message": "Only POST requests are supported."}, status=405)


@csrf_exempt
def generate_personal_info_letters_v2(request):
    """
    V2: Receives payload with user info, month, and year. 
    Fetches pre-flagged PI violations from CreditProfileSnapshot,
    and generates personal information dispute letters.
    """
    if request.method == "POST":
        try:
            payload = json.loads(request.body)
            results = process_pi_letters(payload)
            return JsonResponse(results)
        except json.JSONDecodeError:
            return JsonResponse({"status": "error", "message": "Invalid JSON payload."}, status=400)
        except Exception as e:
            logger.error(f"V2 PI letter generation error: {e}", exc_info=True)
            return JsonResponse({"status": "error", "message": str(e)}, status=500)
    return JsonResponse({"status": "error", "message": "Only POST requests are supported."}, status=405)


# --- NEW API Endpoint for Re-Try / Rewrite ---
@csrf_exempt
def regenerate_letter(request):
    """
    Receives letter content and style preferences to rewrite the letter
    with specific tone and citation rules (Plain, Professional, Legal).
    """
    if request.method == 'POST':
        try:
            payload = json.loads(request.body)
            
            # Validation
            if 'letter_preview' not in payload:
                return JsonResponse({"status": "error", "message": "Missing 'letter_preview' in payload"}, status=400)

            results = rewrite_dispute_letter(payload)
            
            if results.get("status") == "error":
                return JsonResponse(results, status=500)
                
            return JsonResponse(results)
            
        except json.JSONDecodeError:
            return JsonResponse({"status": "error", "message": "Invalid JSON payload."}, status=400)
        except Exception as e:
            return JsonResponse({"status": "error", "message": f"An error occurred: {e}"}, status=500)
    return JsonResponse({"status": "error", "message": "Only POST requests are supported."}, status=405)

    


# # --- NEW API Endpoint for Phone Script ---
# @csrf_exempt
# def generate_phone_script(request):
#     """
#     Receives account data and a negotiation strategy to generate
#     a phone script for the user.
#     """
#     if request.method == 'POST':
#         try:
#             payload = json.loads(request.body)
#             results = generate_phone_script_for_negotiation(payload) 
#             return JsonResponse(results)
#         except json.JSONDecodeError:
#             return JsonResponse({"status": "error", "message": "Invalid JSON payload."}, status=400)
#         except ValueError as e:
#             return JsonResponse({"status": "error", "message": str(e)}, status=400)
#         except Exception as e:
#             return JsonResponse({"status": "error", "message": f"An unexpected error occurred: {e}"}, status=500)
#     return JsonResponse({"status": "error", "message": "Only POST requests are supported."}, status=405)



# import json
# from django.http import JsonResponse
# from django.views.decorators.csrf import csrf_exempt
# from .utils import process_accounts_with_crewai # Import the main function from utils
# from datetime import datetime # Import datetime for health_check timestamp

# # --- Health Check Endpoint ---
# @csrf_exempt # Apply csrf_exempt if you're not handling CSRF tokens for this endpoint
# def health_check(request):
#     """
#     A simple health check endpoint for the API.
#     """
#     return JsonResponse({
#         "status": "ok",
#         "timestamp": datetime.now().isoformat()
#     })

# # --- Generate Dispute Letters Endpoint ---

# @csrf_exempt # Use this decorator for simplicity, but consider proper CSRF handling in production
# def generate_dispute_letters(request):
#     """
#     Receives a JSON payload with credit account data and generates
#     dispute letters using a CrewAI multi-agent system.
#     """
#     if request.method == 'POST':
#         try:
#             payload = json.loads(request.body)
            
#             # Process the payload using the CrewAI system
#             # process_accounts_with_crewai now returns a dictionary with all results
#             results_from_crewai = process_accounts_with_crewai(payload)
            
#             # Return the comprehensive results directly from utils.py
#             # This makes the API response more informative for the frontend
#             return JsonResponse(results_from_crewai)
            
#         except json.JSONDecodeError:
#             return JsonResponse({
#                 "status": "error",
#                 "message": "Invalid JSON payload."
#             }, status=400)
#         except ValueError as e:
#             return JsonResponse({
#                 "status": "error",
#                 "message": str(e)
#             }, status=500)
#         except Exception as e:
#             # Catch any other unexpected errors during CrewAI processing
#             return JsonResponse({
#                 "status": "error",
#                 "message": f"An unexpected error occurred during letter generation: {e}"
#             }, status=500)
#     else:
#         return JsonResponse({
#             "status": "error",
#             "message": "Only POST requests are supported for this endpoint."
#         }, status=405)

