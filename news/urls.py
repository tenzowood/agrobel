from django.urls import path
from . import views

urlpatterns = [
    path('seller/<str:username>/', views.public_profile, name='seller-profile'),
    path('seller/<str:username>/follow/', views.follow_seller, name='seller-follow'),
    path('seller/<str:username>/review/', views.review_seller, name='seller-review'),
    path('', views.news_home, name='news_home'),
    path('create/', views.create, name='create'),
    path('news/<int:pk>/detail/', views.NewsDetailView.as_view(), name='news-detail'),
    path('<int:pk>/update/', views.NewsUpdateView.as_view(), name='news-update'),
    path('<int:pk>/delete/', views.NewsDeleteView.as_view(), name='news-delete'),
    path('<int:pk>/buy/', views.NewsBuyView.as_view(), name='news-buy'),
    path('checkout/', views.NewsCheckoutView.as_view(), name='news-checkout'),
]
