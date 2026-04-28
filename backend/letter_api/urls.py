# from django.urls import path
# from . import views

# app_name = 'credit_dispute'

# urlpatterns = [
#     path('generate-dispute-letters/', views.generate_dispute_letters, name='generate_dispute_letters'),
#     path('health/', views.health_check, name='health_check'),
#     # path('bureaus/', views.bureau_info, name='bureau_info'),
# ]


# letter_api/urls.py

from django.urls import path
from . import views

app_name = 'letter_api'

urlpatterns = [
    path('health', views.health_check, name='health_check'),
    
    # Each path now correctly points to its own unique view function
    path('generate-dispute-letters', views.generate_dispute_letters, name='generate_dispute_letters'),
    path('generate-summaries', views.generate_summaries, name='generate_summaries'),
    path('generate-email', views.generate_email, name='generate_email'),
    path('generate-personal-info-letters', views.generate_personal_info_letters, name='generate_personal_info_letters'),
    path('generate-negotiation-strategy', views.generate_negotiation_strategy, name='generate_negotiation_strategy'),
    path('generate-pay-for-delete-letter', views.generate_pay_for_delete_letter, name='generate_pay_for_delete_letter'),
    path('generate-translation', views.generate_translation, name='generate_translation'),
    path('regenerate-letter', views.regenerate_letter, name='regenerate_letter'),
    path('v2/generate-dispute-letters', views.generate_letter_v2, name='generate_letter_v2'),
    path('v2/generate-personal-info-letters', views.generate_personal_info_letters_v2, name='generate_personal_info_letters_v2'),
    # path('generate-phone-script', views.generate_phone_script, name='generate_phone_script'),
]