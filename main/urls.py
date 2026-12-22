# main/urls.py
from django.urls import path
from . import views
from django.contrib.auth import views as auth_views
from .views import registration_view, cart_view
from .security import rate_limit

app_name = 'main'

urlpatterns = [
    path('', views.index, name='home'),  # Это путь с именем 'home'
    path('about/', views.about, name='about'),
    path('contacts/', views.contacts, name='contacts'),
    path('login/', views.user_login, name='login'),
    path('registration/', views.registration_view, name='register'),  # Путь регистрации
    path('profile/', views.profile, name='profile'),
    path('settings/', views.AccountSettingsView.as_view(), name='account_settings'),
    path('orders/', views.order_list, name='order_list'),
    path('orders/<int:pk>/', views.order_detail, name='order_detail'),
    path('sales/', views.seller_orders, name='seller_orders'),
    path('shipping/cdek/cities/', views.cdek_city_search, name='cdek_cities'),
    path('shipping/cdek/points/', views.cdek_point_list, name='cdek_points'),
    path('shipping/cdek/widget-service/', views.cdek_widget_service, name='cdek_widget_service'),
    path('sales/orders/<int:pk>/cdek/', views.create_cdek_shipment, name='create_cdek_shipment'),
    path('sales/shipping/<int:pk>/refresh/', views.refresh_cdek_shipment, name='refresh_cdek_shipment'),
    path('sales/shipping/<int:pk>/barcode/', views.cdek_shipment_barcode, name='cdek_shipment_barcode'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('create/', views.create, name='article-create'),
    path('bind_email/', views.bind_email, name='bind_email'),
    path('profile/update/', views.update_profile, name='update_profile'),
    path('cart/', cart_view, name='cart'),
    path('cart/add/<int:pk>/', views.cart_add, name='cart_add'),
    path('cart/quantity/<int:pk>/', views.cart_change, name='cart_change'),
    path('cart/remove/<int:pk>/', views.cart_remove, name='cart_remove'),
    path('checkout/', views.checkout, name='checkout'),
    path('orders/<int:pk>/pay/', views.retry_payment, name='retry_payment'),
    path('payment/return/<int:pk>/', views.payment_return, name='payment_return'),
    path('payment/yookassa/webhook/', views.yookassa_webhook, name='yookassa_webhook'),
    path('messages/', views.inbox, name='inbox'),
    path('messages/<int:pk>/', views.conversation_detail, name='conversation_detail'),
    path('messages/seller/<int:pk>/', views.message_seller, name='message_seller'),
    path('password-reset/', rate_limit('password-reset', limit=5, window=3600)(auth_views.PasswordResetView.as_view(template_name='registration/password_reset_form.html', email_template_name='registration/password_reset_email.txt', subject_template_name='registration/password_reset_subject.txt', success_url='/password-reset/done/')), name='password_reset'),
    path('password-reset/done/', auth_views.PasswordResetDoneView.as_view(template_name='registration/password_reset_done.html'), name='password_reset_done'),
    path('reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(template_name='registration/password_reset_confirm.html', success_url='/reset/done/'), name='password_reset_confirm'),
    path('reset/done/', auth_views.PasswordResetCompleteView.as_view(template_name='registration/password_reset_complete.html'), name='password_reset_complete'),
]

#
