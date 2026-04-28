from django.urls import path
from .views import CreditAnalysisView

urlpatterns = [
    path('credit-analysis/', CreditAnalysisView.as_view(), name='credit-analysis'),
]