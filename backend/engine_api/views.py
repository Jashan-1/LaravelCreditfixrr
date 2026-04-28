# # import json
# # import logging
# # from django.http import JsonResponse
# # from django.views.decorators.csrf import csrf_exempt
# # from .utils import run_deep_analysis_pipeline

# # logger = logging.getLogger(__name__)

# # @csrf_exempt
# # def analyze_credit_report(request):
# #     """
# #     API Endpoint: Triggers the Multi-Agent Compliance Engine.
# #     POST Payload: {"user_id": 123, "user_type": "App\\Models\\User"}
# #     """
# #     if request.method != 'POST':
# #         return JsonResponse({'error': 'POST method required'}, status=405)
        
# #     try:
# #         data = json.loads(request.body)
# #         user_id = data.get('user_id')
# #         user_type = data.get('user_type')
        
# #         if not user_id:
# #             return JsonResponse({'error': 'Missing user_id'}, status=400)
            
# #         # Trigger the Orchestrator
# #         # This runs the fetch -> agent loop -> aggregation -> db save
# #         result = run_deep_analysis_pipeline(user_id, user_type)
        
# #         if result.get('error'):
# #             return JsonResponse(result, status=500)
            
# #         return JsonResponse({
# #             "status": "success",
# #             "message": "Deep analysis complete.",
# #             "data": result
# #         }, status=200)
        
# #     except json.JSONDecodeError:
# #         return JsonResponse({'error': 'Invalid JSON'}, status=400)
# #     except Exception as e:
# #         logger.error(f"Analysis Failed: {e}", exc_info=True)
# #         return JsonResponse({'error': str(e)}, status=500)




# # import json
# # import logging
# # from django.http import JsonResponse
# # from django.views.decorators.csrf import csrf_exempt
# # from django.views.decorators.http import require_http_methods
# # from .utils import run_deep_analysis_pipeline, get_inquiries_data

# # logger = logging.getLogger(__name__)

# # @csrf_exempt
# # @require_http_methods(["POST"])
# # def analyze_credit_report(request):
# #     """
# #     V3 Endpoint: Triggers Holistic Analysis.
# #     Payload: {
# #         "user_id": 123, 
# #         "user_type": "...", 
# #         "user_goals": {"target": "Mortgage", "timeline": "6 Months"}
# #     }
# #     """
# #     try:
# #         data = json.loads(request.body)
# #         user_id = data.get('user_id')
# #         user_type = data.get('user_type')
# #         user_goals = data.get('user_goals', {}) # New Parameter
        
# #         if not user_id:
# #             return JsonResponse({'error': 'Missing user_id'}, status=400)
        
# #         # Run the Enhanced Pipeline
# #         result = run_deep_analysis_pipeline(user_id, user_type, user_goals)
        
# #         if result.get('error'):
# #             return JsonResponse(result, status=500)
            
# #         return JsonResponse({
# #             "status": "success",
# #             "message": "Holistic V3 Analysis Complete",
# #             "data": result
# #         }, status=200)
        
# #     except json.JSONDecodeError:
# #         return JsonResponse({'error': 'Invalid JSON'}, status=400)
# #     except Exception as e:
# #         logger.error(f"Analysis Failed: {e}", exc_info=True)
# #         return JsonResponse({'error': str(e)}, status=500)


# # @csrf_exempt
# # @require_http_methods(["POST"])
# # def get_score_prediction(request):
# #     """
# #     Returns the pre-calculated score simulation from the latest snapshot.
# #     """
# #     try:
# #         data = json.loads(request.body)
# #         user_id = data.get('user_id')
        
# #         if not user_id:
# #             return JsonResponse({'error': 'Missing user_id'}, status=400)
            
# #         from .models import CreditProfileSnapshot
# #         snapshot = CreditProfileSnapshot.objects.filter(
# #             user_id=user_id
# #         ).order_by('-created_at').first()
        
# #         if not snapshot:
# #             return JsonResponse({'error': 'Run analysis first'}, status=404)
            
# #         # Extract the Python Engine results from the JSON
# #         score_data = snapshot.analysis_data.get('score_analysis', {})
        
# #         return JsonResponse({
# #             "status": "success",
# #             "data": score_data
# #         }, status=200)
        
# #     except Exception as e:
# #         logger.error(f"Score Pred Failed: {e}")
# #         return JsonResponse({'error': str(e)}, status=500)


# # @csrf_exempt
# # @require_http_methods(["GET"])
# # def get_dispute_ready_items(request, user_id):
# #     """
# #     Returns items flagged for dispute by the pipeline.
# #     """
# #     try:
# #         from .models import CreditProfileSnapshot
# #         snapshot = CreditProfileSnapshot.objects.filter(
# #             user_id=user_id
# #         ).order_by('-created_at').first()
        
# #         if not snapshot:
# #             return JsonResponse({'error': 'No analysis found'}, status=404)
            
# #         analysis = snapshot.analysis_data.get('accounts_analysis', {})
        
# #         # Filter logic
# #         dispute_ready = []
# #         for key, item in analysis.items():
# #             # Exclude MONITOR and KEEP_POSITIVE actions
# #             if item.get('action') not in ['MONITOR', 'KEEP_POSITIVE']:
# #                 dispute_ready.append(item)
                
# #         return JsonResponse({
# #             "status": "success",
# #             "count": len(dispute_ready),
# #             "items": dispute_ready
# #         })
        
# #     except Exception as e:
# #         return JsonResponse({'error': str(e)}, status=500)


# # @csrf_exempt
# # @require_http_methods(["POST"])
# # def generate_dispute_letter(request):
# #     """
# #     Generates letter content. (Preserved functionality)
# #     """
# #     try:
# #         data = json.loads(request.body)
# #         user_id = data.get('user_id')
# #         account_key = data.get('account_key')
# #         method = data.get('dispute_method', 'FCRA')
        
# #         from .models import CreditProfileSnapshot
# #         snapshot = CreditProfileSnapshot.objects.filter(user_id=user_id).last()
        
# #         if not snapshot: return JsonResponse({'error': 'No data'}, status=404)
        
# #         # Simple template generation for immediate response
# #         # In a real app, this might call another LLM or use a template engine
# #         accounts = snapshot.analysis_data.get('accounts_analysis', {})
# #         target_account = accounts.get(account_key)
        
# #         if not target_account: 
# #             return JsonResponse({'error': 'Account not found'}, status=404)
            
# #         letter_body = f"""
# #         RE: Dispute for {target_account.get('furnisher')}
# #         Account Number: {target_account.get('details', {}).get('account_number')}
        
# #         To Whom It May Concern,
        
# #         I am writing to dispute the following errors:
# #         """
# #         for v in target_account.get('violations', []):
# #             letter_body += f"\n- {v.get('violation')} ({v.get('source')})"
            
# #         letter_body += "\n\nPlease correct or remove this information immediately."
        
# #         return JsonResponse({"status": "success", "letter": letter_body})
        
# #     except Exception as e:
# #         return JsonResponse({'error': str(e)}, status=500)

# # # (Other endpoints like generate_cfpb_complaint, get_action_plan 
# # # can remain similar to generate_dispute_letter, accessing the snapshot data)


# import json
# import logging
# from django.http import JsonResponse
# from django.views.decorators.csrf import csrf_exempt
# from django.views.decorators.http import require_http_methods
# from .utils import (
#     run_deep_analysis_pipeline,
#     get_inquiries_data,
# )
# from .violation_scanner import run_violation_flagging_pipeline

# logger = logging.getLogger(__name__)


# @csrf_exempt
# @require_http_methods(["POST"])
# def flag_violations_only(request):
#     """
#     Lightweight Violation Flagging Endpoint (V4 - Violations Only)
    
#     POST Payload: same as analyze_credit_report
#     {
#         "user_id": 123,
#         "user_type": "App\\Models\\User",
#         "user_goals": { ... }   # optional, ignored here
#     }
    
#     Returns: ONLY violations, counts, and basic metadata
#     """
#     try:
#         data = json.loads(request.body)
#         user_id = data.get('user_id')
#         user_type = data.get('user_type')
        
#         if not user_id:
#             return JsonResponse({'error': 'Missing user_id'}, status=400)
        
#         logger.info(f"Violation flagging started for user {user_id}")
        
#         # Run the violation-only pipeline
#         result = run_violation_flagging_pipeline(user_id, user_type)
        
#         if result.get('error'):
#             logger.error(f"Violation flagging error: {result['error']}")
#             return JsonResponse(result, status=500)
        
#         logger.info(f"Violation flagging completed for user {user_id}")
        
#         return JsonResponse({
#             "status": "success",
#             "message": "Violation scan complete",
#             "data": result
#         }, status=200)
        
#     except json.JSONDecodeError:
#         return JsonResponse({'error': 'Invalid JSON payload'}, status=400)
#     except Exception as e:
#         logger.error(f"Violation Flagging Failed: {e}", exc_info=True)
#         return JsonResponse({'error': str(e)}, status=500)

# @csrf_exempt
# @require_http_methods(["POST"])
# def analyze_credit_report(request):
#     """
#     API Endpoint: Triggers the Multi-Agent Compliance Engine.
    
#     POST Payload: 
#     {
#         "user_id": 123, 
#         "user_type": "App\\Models\\User",
#         "user_goals": {
#             "auto_loan": true,
#             "mortgage": false,
#             "credit_card": true
#         }
#     }
    
#     Returns: Comprehensive analysis with violations, strategy, score predictions
#     """
#     try:
#         data = json.loads(request.body)
#         user_id = data.get('user_id')
#         user_type = data.get('user_type')
#         user_goals = data.get('user_goals', {})
        
#         if not user_id:
#             return JsonResponse({'error': 'Missing user_id'}, status=400)
        
#         logger.info(f"Starting analysis for user {user_id} with goals: {user_goals}")
        
#         # Trigger the Enhanced Orchestrator
#         result = run_deep_analysis_pipeline(user_id, user_type, user_goals)
        
#         if result.get('error'):
#             logger.error(f"Analysis error for user {user_id}: {result['error']}")
#             return JsonResponse(result, status=500)
        
#         logger.info(f"Analysis completed successfully for user {user_id}")
        
#         return JsonResponse({
#             "status": "success",
#             "message": "Deep analysis complete with enhanced insights.",
#             "data": result
#         }, status=200)
        
#     except json.JSONDecodeError:
#         return JsonResponse({'error': 'Invalid JSON payload'}, status=400)
#     except Exception as e:
#         logger.error(f"Analysis Failed: {e}", exc_info=True)
#         return JsonResponse({'error': str(e)}, status=500)


# @csrf_exempt
# @require_http_methods(["POST"])
# def get_score_prediction(request):
#     """
#     API Endpoint: Get score predictions for various scenarios.
    
#     POST Payload:
#     {
#         "user_id": 123,
#         "scenarios": ["Remove all collections", "Pay down to 30% utilization"]
#     }
    
#     Returns: Score predictions with FICO 8, Auto, and Mortgage scores
#     """
#     try:
#         data = json.loads(request.body)
#         user_id = data.get('user_id')
#         custom_scenarios = data.get('scenarios', [])
        
#         if not user_id:
#             return JsonResponse({'error': 'Missing user_id'}, status=400)
        
#         # Fetch latest analysis
#         from .models import CreditProfileSnapshot
        
#         try:
#             snapshot = CreditProfileSnapshot.objects.filter(
#                 user_id=user_id
#             ).order_by('-created_at').first()
            
#             if not snapshot:
#                 return JsonResponse({
#                     'error': 'No analysis found. Please run analyze_credit_report first.'
#                 }, status=404)
            
#             profile_data = snapshot.analysis_data
#             accounts = profile_data.get('accounts_analysis', {})
            
#             # Get score predictions
#             predictions = predict_score_scenarios(
#                 profile_data,
#                 [v['details'] for v in accounts.values()]
#             )
            
#             return JsonResponse({
#                 "status": "success",
#                 "data": predictions
#             }, status=200)
            
#         except Exception as e:
#             logger.error(f"Score prediction error: {e}")
#             return JsonResponse({'error': str(e)}, status=500)
        
#     except json.JSONDecodeError:
#         return JsonResponse({'error': 'Invalid JSON payload'}, status=400)
#     except Exception as e:
#         logger.error(f"Score Prediction Failed: {e}", exc_info=True)
#         return JsonResponse({'error': str(e)}, status=500)


# @csrf_exempt
# @require_http_methods(["GET"])
# def get_dispute_ready_items(request, user_id):
#     """
#     API Endpoint: Get list of items ready for dispute.
    
#     GET: /api/dispute-ready/<user_id>/
    
#     Returns: Prioritized list of disputable items with methods and templates
#     """
#     try:
#         from .models import CreditProfileSnapshot
        
#         snapshot = CreditProfileSnapshot.objects.filter(
#             user_id=user_id
#         ).order_by('-created_at').first()
        
#         if not snapshot:
#             return JsonResponse({
#                 'error': 'No analysis found. Please run analysis first.'
#             }, status=404)
        
#         accounts_analysis = snapshot.analysis_data.get('accounts_analysis', {})
        
#         # Filter for disputable items
#         dispute_ready = []
#         for key, account in accounts_analysis.items():
#             if account['action'] != 'MONITOR' and account['violations']:
#                 dispute_ready.append({
#                     "unique_key": key,
#                     "furnisher": account['furnisher'],
#                     "account_type": account['account_type'],
#                     "action": account['action'],
#                     "method": account['method'],
#                     "priority": account['priority'],
#                     "violations": account['violations'],
#                     "estimated_impact": account['estimated_points'],
#                     "disputability_strength": account['disputability_strength'],
#                     "reasoning": account['reasoning'],
#                     "round": account['round']
#                 })
        
#         # Sort by priority and impact
#         priority_order = {'critical': 0, 'high': 1, 'medium': 2, 'low': 3}
#         dispute_ready.sort(
#             key=lambda x: (priority_order.get(x['priority'], 4), -x['estimated_impact'])
#         )
        
#         return JsonResponse({
#             "status": "success",
#             "count": len(dispute_ready),
#             "items": dispute_ready
#         }, status=200)
        
#     except Exception as e:
#         logger.error(f"Failed to get dispute items: {e}", exc_info=True)
#         return JsonResponse({'error': str(e)}, status=500)


# @csrf_exempt
# @require_http_methods(["POST"])
# def generate_dispute_letter(request):
#     """
#     API Endpoint: Generate dispute letter for specific account.
    
#     POST Payload:
#     {
#         "user_id": 123,
#         "account_key": "Creditor:12345",
#         "dispute_method": "FCRA",
#         "custom_reasoning": "Optional custom text"
#     }
    
#     Returns: Generated dispute letter in various formats
#     """
#     try:
#         data = json.loads(request.body)
#         user_id = data.get('user_id')
#         account_key = data.get('account_key')
#         dispute_method = data.get('dispute_method', 'FCRA')
#         custom_reasoning = data.get('custom_reasoning')
        
#         if not user_id or not account_key:
#             return JsonResponse({
#                 'error': 'Missing required fields: user_id, account_key'
#             }, status=400)
        
#         from .models import CreditProfileSnapshot
        
#         snapshot = CreditProfileSnapshot.objects.filter(
#             user_id=user_id
#         ).order_by('-created_at').first()
        
#         if not snapshot:
#             return JsonResponse({
#                 'error': 'No analysis found. Please run analysis first.'
#             }, status=404)
        
#         accounts_analysis = snapshot.analysis_data.get('accounts_analysis', {})
#         account = accounts_analysis.get(account_key)
        
#         if not account:
#             return JsonResponse({
#                 'error': f'Account {account_key} not found in analysis'
#             }, status=404)
        
#         # Generate letter based on violations and method
#         letter_content = generate_letter_content(
#             account,
#             dispute_method,
#             custom_reasoning,
#             snapshot.analysis_data.get('personal_info_summary', {})
#         )
        
#         return JsonResponse({
#             "status": "success",
#             "letter": letter_content
#         }, status=200)
        
#     except json.JSONDecodeError:
#         return JsonResponse({'error': 'Invalid JSON payload'}, status=400)
#     except Exception as e:
#         logger.error(f"Letter generation failed: {e}", exc_info=True)
#         return JsonResponse({'error': str(e)}, status=500)


# @csrf_exempt
# @require_http_methods(["POST"])
# def generate_cfpb_complaint(request):
#     """
#     API Endpoint: Generate CFPB complaint for furnisher violations.
    
#     POST Payload:
#     {
#         "user_id": 123,
#         "account_key": "Creditor:12345",
#         "violation_type": "Inaccurate Reporting"
#     }
    
#     Returns: CFPB complaint template
#     """
#     try:
#         data = json.loads(request.body)
#         user_id = data.get('user_id')
#         account_key = data.get('account_key')
#         violation_type = data.get('violation_type', 'Inaccurate Reporting')
        
#         if not user_id or not account_key:
#             return JsonResponse({
#                 'error': 'Missing required fields'
#             }, status=400)
        
#         from .models import CreditProfileSnapshot
        
#         snapshot = CreditProfileSnapshot.objects.filter(
#             user_id=user_id
#         ).order_by('-created_at').first()
        
#         if not snapshot:
#             return JsonResponse({
#                 'error': 'No analysis found'
#             }, status=404)
        
#         accounts_analysis = snapshot.analysis_data.get('accounts_analysis', {})
#         account = accounts_analysis.get(account_key)
        
#         if not account:
#             return JsonResponse({
#                 'error': 'Account not found'
#             }, status=404)
        
#         # Generate CFPB complaint
#         complaint = generate_cfpb_complaint_content(account, violation_type)
        
#         return JsonResponse({
#             "status": "success",
#             "complaint": complaint
#         }, status=200)
        
#     except json.JSONDecodeError:
#         return JsonResponse({'error': 'Invalid JSON'}, status=400)
#     except Exception as e:
#         logger.error(f"CFPB complaint generation failed: {e}", exc_info=True)
#         return JsonResponse({'error': str(e)}, status=500)


# @csrf_exempt
# @require_http_methods(["GET"])
# def get_action_plan(request, user_id):
#     """
#     API Endpoint: Get sequenced action plan for credit repair.
    
#     GET: /api/action-plan/<user_id>/
    
#     Returns: Timeline-based action plan with priorities
#     """
#     try:
#         from .models import CreditProfileSnapshot
        
#         snapshot = CreditProfileSnapshot.objects.filter(
#             user_id=user_id
#         ).order_by('-created_at').first()
        
#         if not snapshot:
#             return JsonResponse({
#                 'error': 'No analysis found'
#             }, status=404)
        
#         action_plan = snapshot.analysis_data.get('action_plan', {})
        
#         return JsonResponse({
#             "status": "success",
#             "action_plan": action_plan
#         }, status=200)
        
#     except Exception as e:
#         logger.error(f"Failed to get action plan: {e}", exc_info=True)
#         return JsonResponse({'error': str(e)}, status=500)


# @csrf_exempt
# @require_http_methods(["POST"])
# def analyze_inquiries(request):
#     """
#     API Endpoint: Analyze credit inquiries for violations.
    
#     POST Payload:
#     {
#         "user_id": 123
#     }
    
#     Returns: Inquiry analysis with unauthorized and obsolete inquiries
#     """
#     try:
#         data = json.loads(request.body)
#         user_id = data.get('user_id')
        
#         if not user_id:
#             return JsonResponse({'error': 'Missing user_id'}, status=400)
        
#         from django.db import connection
        
#         # Fetch report
#         with connection.cursor() as c:
#             c.execute("""
#                 SELECT * FROM identity_i_q_s 
#                 WHERE user_id = %s 
#                 ORDER BY created_at DESC 
#                 LIMIT 1
#             """, [user_id])
#             row = c.fetchone()
            
#             if not row:
#                 return JsonResponse({'error': 'No report found'}, status=404)
            
#             cols = [col[0] for col in c.description]
#             report = dict(zip(cols, row))
        
#         # Get inquiries and analyze
#         inquiries_data = get_inquiries_data(report)
        
#         # Simple inquiry analysis (since analyze_inquiries function doesn't exist in utils)
#         analysis = {
#             "total_inquiries": len(inquiries_data),
#             "last_6_months": len([inq for inq in inquiries_data if inq.get('date')]),
#             "last_12_months": len([inq for inq in inquiries_data if inq.get('date')]),
#             "unauthorized_possible": [],
#             "obsolete": [],
#             "score_impact": "low" if len(inquiries_data) < 6 else "medium",
#             "estimated_points_lost": min(len(inquiries_data) * 2, 10),
#             "recommendations": [
#                 "Dispute unauthorized inquiries",
#                 "Limit new credit applications"
#             ] if len(inquiries_data) > 6 else []
#         }
        
#         return JsonResponse({
#             "status": "success",
#             "analysis": analysis
#         }, status=200)
        
#     except json.JSONDecodeError:
#         return JsonResponse({'error': 'Invalid JSON'}, status=400)
#     except Exception as e:
#         logger.error(f"Inquiry analysis failed: {e}", exc_info=True)
#         return JsonResponse({'error': str(e)}, status=500)


# # ==========================================
# # HELPER FUNCTIONS
# # ==========================================

# def generate_letter_content(account, dispute_method, custom_reasoning, personal_info):
#     """Generate dispute letter content based on violations and method."""
    
#     from datetime import datetime
    
#     # Letter header
#     letter = {
#         "date": datetime.now().strftime("%B %d, %Y"),
#         "method": dispute_method,
#         "subject": f"Dispute Regarding Account: {account['furnisher']}",
#         "account_info": {
#             "furnisher": account['furnisher'],
#             "account_type": account['account_type'],
#             "status": account['status']
#         }
#     }
    
#     # Build violation summary
#     violation_list = []
#     for v in account['violations']:
#         violation_list.append(f"- {v['violation']} (Source: {v['source']}, Severity: {v['severity']})")
    
#     violations_text = "\n".join(violation_list)
    
#     # Generate body based on method
#     if dispute_method == "FCRA":
#         body = f"""Dear Sir/Madam,

# I am writing to dispute inaccurate information appearing on my credit report regarding the account with {account['furnisher']}.

# VIOLATIONS IDENTIFIED:
# {violations_text}

# Under the Fair Credit Reporting Act (15 U.S.C. § 1681), you are required to conduct a reasonable investigation and verify the accuracy of the information reported. The above violations demonstrate that this account is being reported inaccurately and/or incompletely.

# REQUESTED ACTION:
# I respectfully request that you:
# 1. Conduct a thorough investigation of this account
# 2. Correct or remove all inaccurate information
# 3. Provide me with written confirmation of the results

# {custom_reasoning if custom_reasoning else ''}

# Please respond within 30 days as required by law.

# Sincerely,
# {personal_info.get('name', '[Your Name]')}"""

#     elif dispute_method == "FDCPA":
#         body = f"""Dear Sir/Madam,

# This letter is to formally dispute the collection account reported by {account['furnisher']}.

# VIOLATIONS IDENTIFIED:
# {violations_text}

# Under the Fair Debt Collection Practices Act (15 U.S.C. § 1692g), I am exercising my right to dispute this debt and request validation.

# I demand that you:
# 1. Provide verification of this debt including the original creditor
# 2. Provide proof of your authority to collect this debt
# 3. Cease all collection activities until validation is provided
# 4. Remove this account from my credit report if validation cannot be provided

# {custom_reasoning if custom_reasoning else ''}

# Please respond within 30 days.

# Sincerely,
# {personal_info.get('name', '[Your Name]')}"""

#     elif dispute_method == "GOODWILL":
#         body = f"""Dear {account['furnisher']} Customer Service,

# I am writing to request a goodwill adjustment to my credit report regarding account {account.get('account_number', '[Account Number]')}.

# I have been a customer in good standing and the issues identified were due to [circumstances]. I have since resolved these matters and maintained positive payment history.

# ACCOUNT STATUS:
# {violations_text}

# I respectfully request that you consider removing the negative information as a gesture of goodwill. This would greatly assist me in [state goal: purchasing a home, securing better employment, etc.].

# {custom_reasoning if custom_reasoning else ''}

# I appreciate your consideration and look forward to continuing our positive relationship.

# Sincerely,
# {personal_info.get('name', '[Your Name]')}"""

#     else:  # Generic dispute
#         body = f"""Dear Sir/Madam,

# I am disputing information on my credit report regarding {account['furnisher']}.

# ISSUES IDENTIFIED:
# {violations_text}

# STRATEGY: {account['reasoning']}

# {custom_reasoning if custom_reasoning else ''}

# Please investigate and correct these items.

# Sincerely,
# {personal_info.get('name', '[Your Name]')}"""

#     letter['body'] = body
#     letter['violations'] = account['violations']
#     letter['estimated_impact'] = account['estimated_points']
#     letter['priority'] = account['priority']
    
#     return letter


# def generate_cfpb_complaint_content(account, violation_type):
#     """Generate CFPB complaint content."""
    
#     from datetime import datetime
    
#     # Build violation details
#     violation_details = []
#     for v in account['violations']:
#         violation_details.append(f"{v['source']}: {v['violation']}")
    
#     violations_text = "\n".join(violation_details)
    
#     complaint = {
#         "date": datetime.now().strftime("%B %d, %Y"),
#         "company": account['furnisher'],
#         "product": "Credit reporting, credit repair services, or other personal consumer reports",
#         "sub_product": "Credit reporting",
#         "issue": violation_type,
#         "narrative": f"""I am filing this complaint regarding inaccurate information being reported by {account['furnisher']} on my credit report.

# ACCOUNT INFORMATION:
# - Furnisher: {account['furnisher']}
# - Account Type: {account['account_type']}
# - Status: {account['status']}

# VIOLATIONS IDENTIFIED:
# {violations_text}

# IMPACT:
# This inaccurate reporting is causing me significant harm:
# - Estimated credit score impact: {account['estimated_points']} points
# - Severity: {account['priority']} priority
# - Disputability Assessment: {account['disputability_strength']}

# ACTIONS TAKEN:
# - Dispute Round: {account['round']}
# - Previous dispute attempts may have been made

# REQUESTED RESOLUTION:
# {account['reasoning']}

# I request that the CFPB investigate this matter and ensure that {account['furnisher']} complies with federal credit reporting laws including the Fair Credit Reporting Act (FCRA), Fair Debt Collection Practices Act (FDCPA), and other applicable regulations.

# I am prepared to provide additional documentation as needed.""",
#         "desired_resolution": account['action'],
#         "company_response_requested": True
#     }
    
#     return complaint


"""
Enhanced Views with Multi-Agent Integration
"""

import json
import logging
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .violation_scanner import (
    run_multi_agent_analysis,
    start_progressive_multi_agent_analysis,
    build_status_payload,
    run_single_category_refresh,
    analyze_system_capacity,
    key_manager,
)
from .models import CreditProfileSnapshot

logger = logging.getLogger(__name__)


@csrf_exempt
@require_http_methods(["POST"])
def analyze_credit_report(request):
    """
    V2 Multi-Agent Analysis Endpoint
    
    Features:
    - Specialized agents for accounts, inquiries, public records
    - State-specific law enforcement
    - Coordinator for cross-referencing
    - Month-over-month comparison
    - Comprehensive violation detection
    
    POST Payload:
    {
        "user_id": 123,
        "user_type": "App\\Models\\User"  # Optional
    }
    
    Response:
    {
        "status": "success",
        "data": {
            "analysis_metadata": {...},
            "summary": {...},
            "detailed_results": [...],
            "coordinator_report": {...},
            "usage_details": {...}
        }
    }
    """
    try:
        data = json.loads(request.body)
        user_id = data.get('user_id')
        
        if not user_id:
            return JsonResponse({'error': 'Missing user_id'}, status=400)
        
        # Progressive multi-agent analysis (background category jobs + polling)
        result = start_progressive_multi_agent_analysis(user_id)
        
        if result.get('error'):
            status = 404 if 'No credit report' in str(result.get('error', '')) else 500
            return JsonResponse(result, status=status)
        
        return JsonResponse({
            "status": "accepted",
            "message": result.get("message", "Analysis started"),
            "data": result,
        }, status=200)
        
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.error(f"Analysis failed: {e}", exc_info=True)
        return JsonResponse({'error': str(e)}, status=500)


def _analyze_category_post(request, category_key: str):
    """Shared handler for v2/analyze-<category>/ POST { user_id }."""
    try:
        data = json.loads(request.body)
        user_id = data.get("user_id")
        if not user_id:
            return JsonResponse({"error": "Missing user_id"}, status=400)
        result = run_single_category_refresh(int(user_id), category_key)
        if not isinstance(result, dict):
            return JsonResponse({"error": "Unexpected response"}, status=500)
        http_st = int(result.pop("http_status", 200))
        if result.get("error"):
            return JsonResponse(result, status=http_st)
        return JsonResponse({"status": "success", "data": result}, status=200)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)
    except Exception as e:
        logger.error(f"Category analysis failed: {e}", exc_info=True)
        return JsonResponse({"error": str(e)}, status=500)


@csrf_exempt
@require_http_methods(["POST"])
def analyze_public_records(request):
    return _analyze_category_post(request, "public_records")


@csrf_exempt
@require_http_methods(["POST"])
def analyze_personal_info(request):
    return _analyze_category_post(request, "personal_info")


@csrf_exempt
@require_http_methods(["POST"])
def analyze_inquiries(request):
    return _analyze_category_post(request, "inquiries")


@csrf_exempt
@require_http_methods(["POST"])
def analyze_account_history(request):
    return _analyze_category_post(request, "account_history")


@csrf_exempt
@require_http_methods(["GET"])
def analyze_status(request, user_id):
    """Poll progressive analysis state and completed section payloads."""
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid user_id"}, status=400)
    payload = build_status_payload(uid)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Unexpected response"}, status=500)
    http_st = int(payload.pop("http_status", 200))
    if payload.get("error"):
        return JsonResponse(payload, status=http_st)
    return JsonResponse({"status": "success", "data": payload}, status=http_st)


@csrf_exempt
@require_http_methods(["POST"])
def flag_violations_v2(request):
    """
    Lightweight version of Multi-Agent Analysis for Violation Scanner App
    Returns data reshaped for the specific frontend
    """
    try:
        data = json.loads(request.body)
        user_id = data.get('user_id')
        
        if not user_id:
            return JsonResponse({'error': 'Missing user_id'}, status=400)
        
        # Run the full pipeline
        result = run_multi_agent_analysis(user_id)
        
        if result.get('error'):
            return JsonResponse(result, status=500)
        
        # Reshape the data for violation_scanner_app.py — include all item types and new metadata
        def _reshape_item(item, idx):
            res = item.get('result', {})
            furnisher = item.get('furnisher', 'Unknown')
            item_type = item.get('item_type', 'account')
            base = {
                "item_id": res.get('item_id') or item.get('item_id') or f"item_{idx}",
                "account_name": res.get('account_name') or furnisher,
                "account_type": res.get('account_type', 'Unknown'),
                "bureau": res.get('bureau', 'N/A'),
                "status": res.get('status', 'N/A'),
                "item_type": item_type,
                "furnisher": furnisher,
                "violation_count": res.get('total_count', 0),
                "violations": res.get('violations', []),
                "disputability_strength": res.get('disputability_strength', 'low'),
                "ai_guided_insight": res.get('ai_guided_insight', ''),
                "potential_score_impact": res.get('potential_score_impact', 0),
                "is_obsolete": res.get('is_obsolete', False),
            }
            if item_type == 'inquiry':
                base["tied_to_account"] = res.get('tied_to_account', False)
            return base

        reshaped_accounts = {}
        reshaped_inquiries = {}
        reshaped_public_records = {}
        for idx, item in enumerate(result.get('detailed_results', [])):
            shaped = _reshape_item(item, idx)
            key = f"{shaped['account_name']}_{idx}"
            it = item.get('item_type', 'account')
            if it == 'account':
                reshaped_accounts[key] = shaped
            elif it == 'inquiry':
                reshaped_inquiries[key] = shaped
            else:
                reshaped_public_records[key] = shaped

        def _obsolete_count(items):
            return sum(1 for r in items.values() if r.get('is_obsolete'))

        summary = result.get('summary', {})
        v2_summary = {
            "total_violations": summary.get('total_violations', 0),
            "accounts_with_violations": len([r for r in reshaped_accounts.values() if r.get('violation_count', 0) > 0]),
            "inquiries_with_violations": len([r for r in reshaped_inquiries.values() if r.get('violation_count', 0) > 0]),
            "public_records_with_violations": len([r for r in reshaped_public_records.values() if r.get('violation_count', 0) > 0]),
            "items_with_violations": summary.get('items_with_violations', 0),
            "obsolete_accounts": _obsolete_count(reshaped_accounts) + _obsolete_count(reshaped_inquiries) + _obsolete_count(reshaped_public_records),
            "high_severity_count": summary.get('high_priority_violations', 0),
            "state": result.get('analysis_metadata', {}).get('state', 'Unknown')
        }

        v2_data = {
            "summary": v2_summary,
            "accounts": reshaped_accounts,
            "inquiries": reshaped_inquiries,
            "public_records": reshaped_public_records,
            "coordinator_report": result.get('coordinator_report', {}),
            "usage_details": result.get('usage_details', {}),
            "analysis_metadata": result.get('analysis_metadata', {})
        }
        
        return JsonResponse({
            "status": "success",
            "message": "Violation scan complete",
            "data": v2_data
        }, status=200)
        
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.error(f"Violation scan failed: {e}", exc_info=True)
        return JsonResponse({'error': str(e)}, status=500)


@csrf_exempt
@require_http_methods(["POST"])
def batch_analyze_users(request):
    """
    Batch analyze multiple users
    
    POST Payload:
    {
        "user_ids": [123, 456, 789]
    }
    
    Returns results for all users
    """
    try:
        data = json.loads(request.body)
        user_ids = data.get('user_ids', [])
        
        if not user_ids:
            return JsonResponse({'error': 'Missing user_ids'}, status=400)
        
        results = {}
        errors = {}
        
        from concurrent.futures import ThreadPoolExecutor, as_completed
        
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {
                executor.submit(run_multi_agent_analysis, uid): uid 
                for uid in user_ids
            }
            
            for future in as_completed(futures):
                uid = futures[future]
                try:
                    result = future.result(timeout=60)
                    if result.get('error'):
                        errors[uid] = result['error']
                    else:
                        results[uid] = result
                except Exception as e:
                    errors[uid] = str(e)
        
        return JsonResponse({
            "status": "completed",
            "successful": len(results),
            "failed": len(errors),
            "results": results,
            "errors": errors
        }, status=200)
        
    except Exception as e:
        logger.error(f"Batch analysis failed: {e}", exc_info=True)
        return JsonResponse({'error': str(e)}, status=500)


@csrf_exempt
@require_http_methods(["GET"])
def get_analysis_by_user(request, user_id):
    """
    Get latest analysis for a user
    
    GET /api/analysis/{user_id}/
    
    Returns: Latest analysis snapshot with coordinator report
    """
    try:
        snapshot = CreditProfileSnapshot.objects.filter(
            user_id=user_id,
            deleted_at__isnull=True
        ).order_by('-created_at').first()
        
        if not snapshot:
            return JsonResponse({'error': 'No analysis found'}, status=404)
        
        return JsonResponse({
            "status": "success",
            "data": snapshot.analysis_data,
            "created_at": snapshot.created_at.isoformat(),
            "total_violations": snapshot.analysis_data.get('summary', {}).get('total_violations', 0)
        }, status=200)
        
    except Exception as e:
        logger.error(f"Fetch failed: {e}")
        return JsonResponse({'error': str(e)}, status=500)


@csrf_exempt
@require_http_methods(["GET"])
def get_month_over_month(request, user_id):
    """
    Compare current vs previous month's analysis
    
    GET /api/month-over-month/{user_id}/
    
    Returns: Comparison showing changes in violations, scores, etc.
    """
    try:
        snapshots = CreditProfileSnapshot.objects.filter(
            user_id=user_id,
            deleted_at__isnull=True
        ).order_by('-created_at')[:2]
        
        if len(snapshots) < 2:
            return JsonResponse({
                'error': 'Need at least 2 analysis snapshots for comparison'
            }, status=404)
        
        current = snapshots[0]
        previous = snapshots[1]
        
        current_summary = current.analysis_summary or {}
        previous_summary = previous.analysis_summary or {}
        
        comparison = {
            "current_month": {
                "date": current.created_at.isoformat(),
                "total_violations": current_summary.get('total_violations', 0),
                "high_priority": current_summary.get('high_priority_count', 0),
                "score_estimate": current_summary.get('score_estimates', {})
            },
            "previous_month": {
                "date": previous.created_at.isoformat(),
                "total_violations": previous_summary.get('total_violations', 0),
                "high_priority": previous_summary.get('high_priority_count', 0),
                "score_estimate": previous_summary.get('score_estimates', {})
            },
            "changes": {
                "violations_change": (
                    current_summary.get('total_violations', 0) - 
                    previous_summary.get('total_violations', 0)
                ),
                "high_priority_change": (
                    current_summary.get('high_priority_count', 0) - 
                    previous_summary.get('high_priority_count', 0)
                ),
                "trend": "improving" if (
                    current_summary.get('total_violations', 0) < 
                    previous_summary.get('total_violations', 0)
                ) else "declining" if (
                    current_summary.get('total_violations', 0) > 
                    previous_summary.get('total_violations', 0)
                ) else "stable"
            },
            "coordinator_insights": current.analysis_data.get(
                'coordinator_report', {}
            ).get('month_over_month_changes', {})
        }
        
        return JsonResponse({
            "status": "success",
            "comparison": comparison
        }, status=200)
        
    except Exception as e:
        logger.error(f"Comparison failed: {e}")
        return JsonResponse({'error': str(e)}, status=500)


@csrf_exempt
@require_http_methods(["GET"])
def get_dispute_recommendations(request, user_id):
    """
    Get prioritized dispute recommendations from coordinator
    
    GET /api/dispute-recommendations/{user_id}/
    
    Returns: Prioritized list of items to dispute with strategy
    """
    try:
        snapshot = CreditProfileSnapshot.objects.filter(
            user_id=user_id,
            deleted_at__isnull=True
        ).order_by('-created_at').first()
        
        if not snapshot:
            return JsonResponse({'error': 'No analysis found'}, status=404)
        
        coordinator_report = snapshot.analysis_data.get('coordinator_report', {})
        
        recommendations = {
            "immediate_actions": coordinator_report.get('priority_actions', {}).get('immediate', []),
            "short_term": coordinator_report.get('priority_actions', {}).get('short_term', []),
            "long_term": coordinator_report.get('priority_actions', {}).get('long_term', []),
            "score_improvement_estimate": coordinator_report.get('cumulative_score_estimate', {}),
            "patterns_detected": coordinator_report.get('patterns_detected', []),
            "total_violations": snapshot.analysis_data.get('summary', {}).get('total_violations', 0)
        }
        
        return JsonResponse({
            "status": "success",
            "recommendations": recommendations
        }, status=200)
        
    except Exception as e:
        logger.error(f"Recommendations fetch failed: {e}")
        return JsonResponse({'error': str(e)}, status=500)


@csrf_exempt
@require_http_methods(["POST"])
def credit_recommendations(request):
    """
    Credit Card Recommendations Endpoint
    
    POST Payload: credit.json format (list of credit card groups)
    
    Returns: Credit card keep/evaluate recommendations with factors and scoring
    """
    try:
        from .credit_recommendations import generate_credit_recommendations
        
        data = json.loads(request.body)
        
        # Generate recommendations using the credit recommendations module
        result = generate_credit_recommendations(data)
        
        if result.get('status') == 'error':
            return JsonResponse(result, status=500)
        
        return JsonResponse(result, status=200)
        
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON payload'}, status=400)
    except Exception as e:
        logger.error(f"Credit recommendations failed: {e}", exc_info=True)
        return JsonResponse({'error': str(e)}, status=500)


@csrf_exempt
@require_http_methods(["GET"])
def system_health(request):
    """
    Get system health and capacity metrics
    
    GET /api/system-health/
    
    Returns: API key health, capacity metrics, usage stats
    """
    try:
        stats = key_manager.get_stats()
        capacity_report = analyze_system_capacity()
        
        return JsonResponse({
            "status": "healthy",
            "api_key_stats": stats,
            "capacity_report": capacity_report,
            "ready_for_1000_users": stats["healthy_keys"] >= 5
        }, status=200)
        
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return JsonResponse({'error': str(e)}, status=500)
