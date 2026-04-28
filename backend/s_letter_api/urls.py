# s_letter_api/urls.py

from django.urls import path
from .views import generate_special_letter_view, generate_special_letter_view_v2

urlpatterns = [
    path('generate/', generate_special_letter_view, name='generate_special_letter'),
    path('v2/generate/', generate_special_letter_view_v2, name='generate_special_letter_v2'),
]