# algolia_app/urls.py

from django.urls import path
from .views import link_report_items, preview_report_linking

urlpatterns = [
    # Endpoint: POST /api/link-accounts/
    path('link-accounts/', link_report_items, name='link_report_items'),
    # Endpoint: POST /api/preview-linking/
    path('preview-linking/', preview_report_linking, name='preview_report_linking'),
]