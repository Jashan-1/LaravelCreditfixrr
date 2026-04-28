from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from .utils import analyze_credit_report
import logging
import json

logger = logging.getLogger(__name__)

class CreditAnalysisView(APIView):
    """
    API endpoint for analyzing credit reports and generating insights/recommendations.
    
    Accepts POST requests with credit report data in the request body.
    Returns analysis results including insights and recommendations.
    """
    
    def post(self, request, *args, **kwargs):
        """
        Process credit report data and return analysis.
        
        Request Body:
            credit_report: JSON object containing credit report data
        
        Returns:
            JSON response with analysis results or error message
        """
        try:
            # Handle both direct JSON and file upload
            if 'file' in request.FILES:
                file = request.FILES['file']
                credit_report = json.load(file)
            else:
                credit_report = request.data.get('credit_report')
            
            if not credit_report:
                return Response(
                    {"status": "error", "message": "Credit report data is required"},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            # Process the credit report
            analysis_result = analyze_credit_report(credit_report)
            
            if analysis_result['status'] == 'error':
                return Response(
                    analysis_result,
                    status=status.HTTP_422_UNPROCESSABLE_ENTITY
                )
                
            return Response(analysis_result, status=status.HTTP_200_OK)
            
        except Exception as e:
            logger.error(f"Error in CreditAnalysisView: {str(e)}")
            return Response(
                {"status": "error", "message": "Internal server error"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )