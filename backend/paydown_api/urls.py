from django.urls import path
from .views import paydown_calculator_view

urlpatterns = [
    # Example: POST /api/paydown/calculate/
    path('calculate/', paydown_calculator_view, name='calculate_paydown'),
]