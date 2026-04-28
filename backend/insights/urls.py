"""
URL configuration for insights project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path
from django.urls import include
from django.conf import settings
from django.conf.urls.static import static
from letter_api import views as letter_views

# urlpatterns = [
#     path('admin/', admin.site.urls),
#     path('api/insights/', include('insights_api.urls')),
#     path('api/flagging/', include('flagging_api.urls')),
#     path('letter-api/', include('letter_api.urls')),
#     path('api/s-letter/', include('s_letter_api.urls')),
# ]

urlpatterns = [
    path('', letter_views.root, name='root'),  # Root endpoint
    path('admin/', admin.site.urls),
    path('ai/api/insights/', include('insights_api.urls')),
    path('ai/api/flagging/', include('flagging_api.urls')),
    # path('ai/api/credit-dispute/', include('letter_api.urls')),
    path('ai/api/letter-api/', include('letter_api.urls')),
    path('ai/api/s-letter/', include('s_letter_api.urls')),
    path('ai/api/letter-builder-api/', include('letter_builder_api.urls')),
    path('ai/api/ask-ai/', include('ask_ai_api.urls')),
    path('ai/api/importer/', include('importer_api.urls')),
    path('ai/api/report-compare/', include('report_compare_api.urls')),
    path('ai/api/paydown/', include('paydown_api.urls')),
    path('ai/api/engine/', include('engine_api.urls')),
    path('ai/api/algolia/', include('algolia_app.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
