from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include

from main import views as main_views
from main.security import rate_limit
from django.contrib.auth import views as auth_views


urlpatterns = [
    path('admin/', admin.site.urls),

    # Переадресуем стандартный адрес входа на нашу форму
    path('accounts/login/', main_views.user_login, name='accounts-login'),

    # Основные маршруты
    path('', include('main.urls')),

    # Новости
    path('news/', include('news.urls')),

    # Остальные стандартные маршруты Django Auth
    path('accounts/password_reset/', rate_limit('password-reset', limit=5, window=3600)(auth_views.PasswordResetView.as_view()), name='password_reset'),
    path('accounts/', include('django.contrib.auth.urls')),

    # Дополнительные маршруты
]

if settings.DEBUG:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT
    )
