# # # engine_urls.py

# # from django.urls import path
# # from . import views

# # urlpatterns = [
# #     path('analyze-credit-report/', views.analyze_credit_report, name='analyze_credit_report'),
# # ]


# """
# URL Configuration for Enhanced Credit Analysis Engine

# Add these URL patterns to your Django urls.py file:
# """

# from django.urls import path
# from . import views

# urlpatterns = [
#     # Main Analysis Endpoint
#     path('analyze-credit-report/', 
#          views.analyze_credit_report, 
#          name='analyze_credit_report'),

#    path('flag-violations/', 
#          views.flag_violations_only, 
#          name='flag_violations_only'),
# ]

"""
URL Configuration for Multi-Agent Credit Analysis Engine V2
"""

from django.urls import path
from . import views

urlpatterns = [
    # Main multi-agent analysis endpoint
    path('v2/analyze-credit-report/', 
         views.analyze_credit_report, 
         name='analyze_credit_report'),

    path(
        'v2/analyze-public-records/',
        views.analyze_public_records,
        name='analyze_public_records',
    ),
    path(
        'v2/analyze-personal-info/',
        views.analyze_personal_info,
        name='analyze_personal_info',
    ),
    path(
        'v2/analyze-inquiries/',
        views.analyze_inquiries,
        name='analyze_inquiries',
    ),
    path(
        'v2/analyze-account-history/',
        views.analyze_account_history,
        name='analyze_account_history',
    ),
    path(
        'v2/analyze-status/<int:user_id>/',
        views.analyze_status,
        name='analyze_status',
    ),

    # Credit card recommendations endpoint
    path('v2/credit-recommendations/', 
         views.credit_recommendations, 
         name='credit_recommendations'),

    # System health and capacity
    path('v2/system-health/', 
         views.system_health, 
         name='system_health'),
]
