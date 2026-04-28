


# import json
# import logging

# from django.http import JsonResponse
# from django.db import connection
# from django.views.decorators.csrf import csrf_exempt

# from .utils import get_database_schema, generate_sql_query, generate_natural_language_answer

# logger = logging.getLogger(__name__)

# @csrf_exempt
# def ask_ai(request):
#     if request.method != 'POST':
#         return JsonResponse({'error': 'Only POST requests allowed'}, status=405)

#     try:
#         data = json.loads(request.body)
#         logger.info(f"Received data: {data}")
        
#         question = data.get('question')
#         user_id = data.get('user_id') # Get the user_id from the request

#         # --- Validation for required fields ---
#         if not question:
#             return JsonResponse({'error': 'Question field is required'}, status=400)
#         if not user_id:
#             return JsonResponse({'error': 'user_id field is required'}, status=400)

#         # 1. Get the secure, hardcoded schema
#         schema_info = get_database_schema()
        
#         # 2. Generate SQL, passing the user_id for security
#         sql_query = generate_sql_query(question, schema_info, user_id)
#         logger.info(f"Generated SQL query for user {user_id}: {sql_query}")
        
#         # --- Security Check: Ensure it's a SELECT query ---
#         if not sql_query.strip().upper().startswith('SELECT'):
#             logger.warning(f"Attempted non-SELECT query by user {user_id}: {sql_query}")
#             return JsonResponse({'error': 'Invalid query generated. Only SELECT statements are allowed.'}, status=400)

#         # 3. Execute the query
#         try:
#             with connection.cursor() as cursor:
#                 cursor.execute(sql_query)
#                 columns = [desc[0] for desc in cursor.description]
#                 results = cursor.fetchall()
#         except Exception as sqle:
#             logger.error(f"SQL Execution Error: {sqle}")
#             return JsonResponse({'error': f"SQL Execution Error: {str(sqle)}"}, status=400)

#         formatted_results = [dict(zip(columns, row)) for row in results]

#         # 4. Generate natural language answer
#         natural_answer = generate_natural_language_answer(question, sql_query, formatted_results)

#         return JsonResponse({
#             'question': question,
#             'user_id': user_id,
#             'sql_query': sql_query,
#             'results': formatted_results,
#             'natural_answer': natural_answer
#         })

#     except json.JSONDecodeError:
#         return JsonResponse({'error': 'Invalid JSON'}, status=400)
#     except Exception as e:
#         logger.error(f"Unexpected error in ask_ai view: {e}")
#         return JsonResponse({'error': str(e)}, status=400)

#---------------------------------------------------------------------
# import json
# import logging
# from decimal import Decimal
# from datetime import datetime, date

# from django.http import JsonResponse
# from django.db import connection
# from django.views.decorators.csrf import csrf_exempt

# from .utils import get_database_schema, generate_sql_query, generate_natural_language_answer

# logger = logging.getLogger(__name__)

# def json_serial(obj):
#     """JSON serializer for objects not serializable by default"""
#     if isinstance(obj, (datetime, date)):
#         return obj.isoformat()
#     if isinstance(obj, Decimal):
#         return float(obj)
#     raise TypeError(f"Type {type(obj)} not serializable")

# @csrf_exempt
# def ask_ai(request):
#     if request.method != 'POST':
#         return JsonResponse({'error': 'Only POST requests allowed'}, status=405)

#     try:
#         data = json.loads(request.body)
#         logger.info(f"Received data: {data}")
        
#         question = data.get('question')
#         user_id = data.get('user_id')

#         # Validation
#         if not question:
#             return JsonResponse({'error': 'Question field is required'}, status=400)
#         if not user_id:
#             return JsonResponse({'error': 'user_id field is required'}, status=400)

#         # 1. Get schema with JSON path support
#         schema_info = get_database_schema()
        
#         # 2. Generate SQL with JSON path extraction
#         sql_query = generate_sql_query(question, schema_info, user_id)
#         logger.info(f"Generated SQL query for user {user_id}: {sql_query}")
        
#         # Security check
#         query_upper = sql_query.strip().upper()
#         if not query_upper.startswith('SELECT'):
#             logger.warning(f"Attempted non-SELECT query by user {user_id}: {sql_query}")
#             return JsonResponse({'error': 'Invalid query generated. Only SELECT statements are allowed.'}, status=400)
        
#         # Additional security: block dangerous keywords
#         dangerous_keywords = ['DROP', 'DELETE', 'UPDATE', 'INSERT', 'ALTER', 'CREATE', 'TRUNCATE', 'GRANT', 'REVOKE']
#         for keyword in dangerous_keywords:
#             if keyword in query_upper:
#                 logger.warning(f"Dangerous keyword '{keyword}' detected in query by user {user_id}")
#                 return JsonResponse({'error': f'Query contains forbidden keyword: {keyword}'}, status=400)

#         # 3. Execute the query
#         try:
#             with connection.cursor() as cursor:
#                 # Add LIMIT if not present (safety measure)
#                 limited_query = sql_query
#                 if 'LIMIT' not in query_upper:
#                     limited_query = f"{sql_query.rstrip(';')} LIMIT 200"
                
#                 cursor.execute(limited_query)
#                 columns = [desc[0] for desc in cursor.description]
#                 results = cursor.fetchall()
                
#                 logger.info(f"Query returned {len(results)} rows")
                
#         except Exception as sqle:
#             logger.error(f"SQL Execution Error: {sqle}")
#             return JsonResponse({'error': f"SQL Execution Error: {str(sqle)}"}, status=400)

#         # Format results
#         formatted_results = [dict(zip(columns, row)) for row in results]

#         # 4. Generate natural language answer
#         try:
#             natural_answer = generate_natural_language_answer(question, sql_query, formatted_results)
#         except Exception as e:
#             logger.error(f"Error generating natural language answer: {e}")
#             natural_answer = f"Query executed successfully and returned {len(formatted_results)} results."

#         return JsonResponse({
#             'question': question,
#             'user_id': user_id,
#             'sql_query': sql_query,
#             'results': formatted_results,
#             'natural_answer': natural_answer,
#             'result_count': len(formatted_results)
#         }, json_dumps_params={'default': json_serial})

#     except json.JSONDecodeError:
#         return JsonResponse({'error': 'Invalid JSON in request body'}, status=400)
#     except Exception as e:
#         logger.error(f"Unexpected error in ask_ai view: {e}", exc_info=True)
#         return JsonResponse({'error': f'Internal server error: {str(e)}'}, status=500)






# # views.py
# import json
# import logging
# from decimal import Decimal
# from datetime import datetime, date

# from django.http import JsonResponse
# from django.views.decorators.csrf import csrf_exempt

# # Ensure these agent functions are imported from your utils/agents file
# from .utils import (
#     run_seeker_agent,
#     run_guardian_agent,
#     run_communicator_agent,
#     handle_user_query,
#     run_search_agent,
#     run_router_agent
# )

# logger = logging.getLogger(__name__)

# def json_serial(obj):
#     """JSON serializer for objects not serializable by default."""
#     if isinstance(obj, (datetime, date)):
#         return obj.isoformat()
#     if isinstance(obj, Decimal):
#         return float(obj)
#     raise TypeError(f"Type {type(obj)} not serializable")

# @csrf_exempt
# def ask_ai(request):
#     """
#     Handles user queries by orchestrating a 3-agent AI system with a retry loop.
#     """
#     if request.method != 'POST':
#         return JsonResponse({'error': 'Only POST requests are allowed'}, status=405)

#     try:
#         data = json.loads(request.body)
#         question = data.get('question')
#         user_id_raw = data.get('user_id')

#         # --- 1. Input Validation ---
#         if not question:
#             return JsonResponse({'error': 'The "question" field is required.'}, status=400)
#         if user_id_raw is None:
#             return JsonResponse({'error': 'The "user_id" field is required.'}, status=400)
        
#         try:
#             user_id = int(user_id_raw)
#         except (ValueError, TypeError):
#             return JsonResponse({'error': 'The "user_id" must be a valid integer.'}, status=400)

#         # --- 2. Multi-Agent Orchestration with Retry Loop ---
#         max_retries = 2
#         attempt = 0
#         previous_attempt_info = None
#         final_result = None
#         sql_query = "" # Initialize to hold the last attempted query

#         while attempt < max_retries:
#             logger.info(f"AI Agent - Attempt {attempt + 1}/{max_retries} for user {user_id}")
            
#             # --- Agent 1: Seeker ---
#             # Generates the SQL query. On retries, it receives feedback from the Guardian.
#             sql_query = run_seeker_agent(question, user_id, previous_attempt_info)
#             logger.info(f"Seeker Agent generated SQL: {sql_query}")

#             # --- Agent 2: Guardian ---
#             # Executes the query and validates the outcome.
#             execution_result = run_guardian_agent(sql_query)
#             logger.info(f"Guardian Agent result: {execution_result['status']}")
            
#             if execution_result["status"] == "high_confidence":
#                 final_result = execution_result
#                 break  # Success! Exit the retry loop.
            
#             # If low confidence or error, prepare for the next attempt
#             attempt += 1
#             previous_attempt_info = {
#                 "query": sql_query,
#                 "reason": execution_result["reason"]
#             }
#             logger.warning(f"Retry needed for user {user_id}. Reason: {execution_result['reason']}")

#         # --- 3. Process Final Result & Generate Response ---
#         if final_result and final_result["status"] == "high_confidence":
#             # --- Agent 3: Communicator ---
#             # Generates the natural language answer from the successful results.
#             natural_answer = run_communicator_agent(
#                 question,
#                 sql_query,
#                 final_result["data"]
#             )
            
#             return JsonResponse({
#                 'question': question,
#                 'user_id': user_id,
#                 'sql_query': sql_query,
#                 'results': final_result["data"],
#                 'natural_answer': natural_answer,
#                 'status': 'success'
#             }, json_dumps_params={'default': json_serial})
#         else:
#             # This block runs if all retries have been exhausted.
#             last_reason = previous_attempt_info['reason'] if previous_attempt_info else ""

#             # --- NEW LOGIC: Handle "zero results" as a valid answer ---
#             if "returned no results" in last_reason:
#                 logger.info(f"All agent attempts returned no results for user {user_id}. Interpreting as a valid 'none' answer.")
                
#                 # Call the Communicator with the empty result set
#                 natural_answer = run_communicator_agent(
#                     question,
#                     sql_query,  # The last query that was attempted
#                     []          # An empty list, indicating nothing was found
#                 )

#                 return JsonResponse({
#                     'question': question,
#                     'user_id': user_id,
#                     'sql_query': sql_query,
#                     'results': [],
#                     'natural_answer': natural_answer,
#                     'status': 'success_no_data' # A new status for clarity on the frontend
#                 }, json_dumps_params={'default': json_serial})

#     except json.JSONDecodeError:
#         return JsonResponse({'error': 'Invalid JSON in request body'}, status=400)
#     except Exception as e:
#         logger.error(f"An unexpected error occurred in the ask_ai view: {e}", exc_info=True)
#         return JsonResponse({'error': f'An internal server error occurred.'}, status=500)


# views.py

import json
import logging
from decimal import Decimal
from datetime import datetime, date

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

# THIS IS THE CORRECTED IMPORT BLOCK
from .utils import (
    run_router_agent,
    run_search_agent,
    handle_user_query
)

logger = logging.getLogger(__name__)

def json_serial(obj):
    """JSON serializer for objects not serializable by default."""
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Type {type(obj)} not serializable")

@csrf_exempt
def ask_ai(request):
    """
    Handles user queries by first routing them to the appropriate agent
    (Database Query or Gemini Search).
    """
    if request.method != 'POST':
        return JsonResponse({'error': 'Only POST requests are allowed'}, status=405)

    try:
        data = json.loads(request.body)
        question = data.get('question')
        user_id_raw = data.get('user_id')

        # --- 1. Input Validation ---
        if not question:
            return JsonResponse({'error': 'The "question" field is required.'}, status=400)
        if user_id_raw is None:
            return JsonResponse({'error': 'The "user_id" field is required.'}, status=400)
        
        try:
            user_id = int(user_id_raw)
        except (ValueError, TypeError):
            return JsonResponse({'error': 'The "user_id" must be a valid integer.'}, status=400)

        # --- 2. Route the Query ---
        route = run_router_agent(question)
        final_answer = {}

        # --- 3. Delegate to the Correct Agent System ---
        if route == "DATABASE_QUERY":
            logger.info(f"Routing to DATABASE_QUERY for user {user_id}")
            final_answer = handle_user_query(question, user_id)
        
        elif route == "INTERNET_SEARCH":
            logger.info(f"Routing to INTERNET_SEARCH for user {user_id}")
            final_answer = run_search_agent(question)
        
        else: # Fallback
            logger.warning(f"Router returned unknown route: '{route}'. Defaulting to DATABASE_QUERY.")
            final_answer = handle_user_query(question, user_id)

        # --- 4. Return the Final Response ---
        return JsonResponse({
            'question': question,
            'user_id': user_id,
            'route_taken': route,
            'sql_query': final_answer.get('sql_query'),
            'results': final_answer.get('results'),
            'natural_answer': final_answer.get('natural_answer'),
            'status': final_answer.get('status')
        }, json_dumps_params={'default': json_serial})

    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON in request body'}, status=400)
    except Exception as e:
        logger.error(f"An unexpected error occurred in the ask_ai view: {e}", exc_info=True)
        return JsonResponse({'error': 'An internal server error occurred.'}, status=500)