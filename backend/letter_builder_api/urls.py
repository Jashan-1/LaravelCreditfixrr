from django.urls import path
from .views import LetterBuilderView

app_name = "letter_builder_api"

urlpatterns = [
    path("generate-letters/", LetterBuilderView.as_view(), name="generate-letters"),
]