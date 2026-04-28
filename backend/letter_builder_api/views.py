import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

# use absolute import across Django apps
from letter_api.utils.letters import process_accounts_with_crewai

logger = logging.getLogger(__name__)


class LetterBuilderView(APIView):
    def post(self, request, *args, **kwargs):
        payload = request.data
        if not payload:
            return Response({"error": "Empty payload"},
                          status=status.HTTP_400_BAD_REQUEST)
        try:
            result = process_accounts_with_crewai(payload)   # ← your engine
            if result.get("status") != "success":
                return Response({"error": result.get("message", "Engine failed")},
                              status=status.HTTP_422_UNPROCESSABLE_ENTITY)
            return Response(result, status=status.HTTP_200_OK)
        except Exception as exc:
            logger.exception("Engine crash")
            return Response({"error": str(exc)},
                          status=status.HTTP_500_INTERNAL_SERVER_ERROR)