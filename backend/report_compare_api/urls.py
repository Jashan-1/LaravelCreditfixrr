# report_compare_api/urls.py

from django.urls import path
from . import views

urlpatterns = [
    path('compare/', views.compare_reports, name='compare_reports'),
]