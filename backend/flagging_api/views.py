# from rest_framework.views import APIView
# from rest_framework.response import Response
# from rest_framework.parsers import MultiPartParser, FileUploadParser
# from rest_framework import status
# from django.http import JsonResponse
# from django.conf import settings
# import json
# import logging

# from .utils import (
#     load_data,
#     sort_accounts_by_credit_bureau,
#     extract_account_fields,
#     detect_violations
# )

# logger = logging.getLogger(__name__)

# class SortAccountsView(APIView):
#     parser_classes = [MultiPartParser, FileUploadParser]

#     def post(self, request, *args, **kwargs):
#         """Handle file upload and account sorting."""
#         try:
#             logger.info("Processing account sorting request")
            
#             if 'file' not in request.data:
#                 return Response({"error": "No file provided"}, status=status.HTTP_400_BAD_REQUEST)

#             file = request.data['file']
#             if not file.name:
#                 return Response({"error": "Empty file name"}, status=status.HTTP_400_BAD_REQUEST)

#             # Read and parse file
#             file_content = file.read().decode('utf-8')
#             data = load_data(file_content)

#             # Validate JSON structure
#             if not isinstance(data, dict) or "report" not in data or "accountHistories" not in data["report"]:
#                 return Response(
#                     {"error": "Invalid JSON structure. Expected 'report -> accountHistories'."},
#                     status=status.HTTP_400_BAD_REQUEST
#                 )

#             # Sort accounts
#             sorted_accounts = sort_accounts_by_credit_bureau(data)
            
#             if "error" in sorted_accounts:
#                 return Response({"error": sorted_accounts["error"]}, status=status.HTTP_400_BAD_REQUEST)

#             # Process accounts for each bureau
#             processed_data = {}
#             for bureau, accounts in sorted_accounts.items():
#                 if accounts:
#                     # Extract fields and detect violations for each account
#                     processed_accounts = []
#                     for account in accounts:
#                         account_data = extract_account_fields(account)
#                         violations = detect_violations(account)
#                         account_data["violations"] = violations
#                         processed_accounts.append(account_data)
#                     processed_data[bureau] = processed_accounts

#             if not processed_data:
#                 return Response(
#                     {"error": "No valid accounts found after processing."},
#                     status=status.HTTP_400_BAD_REQUEST
#                 )

#             return JsonResponse(processed_data, status=status.HTTP_200_OK)

#         except json.JSONDecodeError:
#             logger.error("Invalid JSON format in uploaded file")
#             return Response({"error": "Invalid JSON format"}, status=status.HTTP_400_BAD_REQUEST)
#         except ValueError as e:
#             logger.error(f"Value error: {str(e)}")
#             return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
#         except Exception as e:
#             logger.error(f"Unexpected error: {str(e)}")
#             return Response(
#                 {"error": f"An unexpected error occurred: {str(e)}"},
#                 status=status.HTTP_500_INTERNAL_SERVER_ERROR
#             )

# class DetectViolationsAPIView(APIView):
#     def post(self, request, *args, **kwargs):
#         """Handle violation detection for a single account."""
#         try:
#             logger.info("Processing violation detection request")
            
#             account = request.data.get("account")
#             if not account:
#                 return Response({"error": "No account data provided"}, status=status.HTTP_400_BAD_REQUEST)

#             # Detect violations
#             violations = detect_violations(account)
            
#             return Response(violations, status=status.HTTP_200_OK)

#         except Exception as e:
#             logger.error(f"Error in violation detection: {str(e)}")
#             return Response(
#                 {"error": f"An unexpected error occurred: {str(e)}"},
#                 status=status.HTTP_500_INTERNAL_SERVER_ERROR
#             )

#---------------------------------------------------------previous working one----------------------------------------------------------------------------------------------
# from rest_framework.views import APIView
# from rest_framework.response import Response
# from rest_framework.parsers import MultiPartParser, FileUploadParser
# from rest_framework import status
# from django.http import JsonResponse
# from django.conf import settings
# import json
# import logging

# from .utils import (
#     load_data,
#     sort_accounts_by_credit_bureau,
#     extract_account_fields,
#     detect_violations
# )

# logger = logging.getLogger(__name__)


# class SortAccountsView(APIView):
#     parser_classes = [MultiPartParser, FileUploadParser]

#     def post(self, request, *args, **kwargs):
#         try:
#             logger.info("Processing account sorting request")
            
#             if 'file' not in request.data:
#                 return Response({"error": "No file provided"}, status=status.HTTP_400_BAD_REQUEST)

#             file = request.data['file']
#             if not file.name:
#                 return Response({"error": "Empty file name"}, status=status.HTTP_400_BAD_REQUEST)

#             try:
#                 file_content = file.read().decode('utf-8')
#                 data = load_data(file_content)
#                 logger.info("File loaded successfully")
#             except UnicodeDecodeError:
#                 return Response({"error": "File must be UTF-8 encoded"}, status=status.HTTP_400_BAD_REQUEST)
#             except json.JSONDecodeError:
#                 return Response({"error": "Invalid JSON format"}, status=status.HTTP_400_BAD_REQUEST)
#             except Exception as e:
#                 logger.error(f"Error processing file: {str(e)}")
#                 return Response({"error": f"Error processing file: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)

#             if not isinstance(data, dict) or "report" not in data:
#                 logger.error("Invalid JSON structure: 'report' key missing")
#                 return Response(
#                     {"error": "Invalid JSON structure. Expected 'report' key."},
#                     status=status.HTTP_400_BAD_REQUEST
#                 )

#             # Detect violations for all accounts
#             violations_result = detect_violations({"report": data.get("report", {})})
            
#             # Sort accounts by bureau for the frontend display
#             sorted_accounts = sort_accounts_by_credit_bureau(data)
            
#             # Combine both results
#             response_data = {
#                 "status": "success",
#                 "violations": violations_result,
#                 "sorted_accounts": sorted_accounts
#             }
            
#             logger.info("Processing completed successfully")
#             return Response(response_data, status=status.HTTP_200_OK)

#         except Exception as e:
#             logger.error(f"Unexpected error in SortAccountsView: {str(e)}", exc_info=True)
#             return Response(
#                 {"error": f"An unexpected error occurred: {str(e)}"},
#                 status=status.HTTP_500_INTERNAL_SERVER_ERROR
#             )

# # class DetectViolationsAPIView(APIView):
# #     def post(self, request, *args, **kwargs):
# #         """Handle violation detection for a single account."""
# #         try:
# #             logger.info("Processing violation detection request")
            
# #             # Accept either direct account data or wrapped in report structure
# #             account = request.data.get("account")
# #             if not account:
# #                 # Try to get account from report structure
# #                 report_data = request.data.get("report", {})
# #                 if "accountHistories" in report_data and len(report_data["accountHistories"]) > 0:
# #                     account = report_data["accountHistories"][0]
            
# #             if not account:
# #                 return Response({"error": "No account data provided"}, status=status.HTTP_400_BAD_REQUEST)

# #             # Detect violations
# #             violations = detect_violations({"report": {"accountHistories": [account]}})
            
# #             return Response(violations, status=status.HTTP_200_OK)

# #         except Exception as e:
# #             logger.error(f"Error in violation detection: {str(e)}")
# #             return Response(
# #                 {"error": f"An unexpected error occurred: {str(e)}"},
# #                 status=status.HTTP_500_INTERNAL_SERVER_ERROR
# #             )



from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FileUploadParser
from rest_framework import status
from django.http import JsonResponse
from django.conf import settings
import json
import logging

from .utils import (
    load_data,
    sort_accounts_by_credit_bureau,
    extract_account_fields,
    detect_violations,
    normalize_empty_fields  # Add the normalization function
)

logger = logging.getLogger(__name__)

class SortAccountsView(APIView):
    parser_classes = [MultiPartParser, FileUploadParser]

    def post(self, request, *args, **kwargs):
        try:
            logger.info("Processing account sorting request")
            
            if 'file' not in request.data:
                return Response({"error": "No file provided"}, status=status.HTTP_400_BAD_REQUEST)

            file = request.data['file']
            if not file.name:
                return Response({"error": "Empty file name"}, status=status.HTTP_400_BAD_REQUEST)

            try:
                # Read and parse the file
                file_content = file.read().decode('utf-8')
                data = load_data(file_content)
                
                # Normalize empty fields in the entire JSON structure
                normalize_empty_fields(data)
                
                logger.info("File loaded and normalized successfully")
                
            except UnicodeDecodeError:
                return Response({"error": "File must be UTF-8 encoded"}, status=status.HTTP_400_BAD_REQUEST)
            except json.JSONDecodeError:
                return Response({"error": "Invalid JSON format"}, status=status.HTTP_400_BAD_REQUEST)
            except Exception as e:
                logger.error(f"Error processing file: {str(e)}")
                return Response({"error": f"Error processing file: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)

            if not isinstance(data, dict) or "report" not in data:
                logger.error("Invalid JSON structure: 'report' key missing")
                return Response(
                    {"error": "Invalid JSON structure. Expected 'report' key."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Detect violations using normalized data
            violations_result = detect_violations({"report": data.get("report", {})})
            
            # Sort accounts by bureau for the frontend display
            sorted_accounts = sort_accounts_by_credit_bureau(data)
            
            # Combine both results
            response_data = {
                "status": "success",
                "violations": violations_result,
                "sorted_accounts": sorted_accounts
            }
            
            logger.info("Processing completed successfully")
            return Response(response_data, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Unexpected error in SortAccountsView: {str(e)}", exc_info=True)
            return Response(
                {"error": f"An unexpected error occurred: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
