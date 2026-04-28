# from django.urls import path
# from . views import DetectViolationsAPIView

# urlpatterns = [
#     path('detect-violations/', DetectViolationsAPIView.as_view(), name='detect-violations'),
# ]


from django.urls import path
from .views import SortAccountsView #DetectViolationsAPIView

urlpatterns = [
    path('sort-accounts/', SortAccountsView.as_view(), name='sort-accounts'),
    # path('detect-violations/', DetectViolationsAPIView.as_view(), name='detect-violations'),
]