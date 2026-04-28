# importer/urls.py
from django.urls import path
from . import views

urlpatterns = [
    # Endpoint for processing one or more PDF files
    path('process-pdfs/', views.process_pdfs_view, name='process_pdfs'),
]