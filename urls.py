# petuh/urls.py
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include
from django.contrib.auth import views as auth_views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('main.urls')),  # Путь для главной страницы
    path('news/', include('news.urls')),  # Путь для новостей
    path('accounts/', include('django.contrib.auth.urls')),
    path('auth/', include('main.urls')),
    # Стандартные маршруты для аутентификации
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)