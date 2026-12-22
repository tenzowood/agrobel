from django.db import models
from django.contrib.auth.models import User
from django.urls import reverse

class Article(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='news_articles')  # Уникальное имя обратной связи
    title = models.CharField(max_length=200)
    anons = models.CharField(max_length=500)
    full_text = models.TextField()
    date = models.DateTimeField(auto_now_add=True)
    price = models.IntegerField()
    city = models.CharField(max_length=100)
    currency = models.CharField(max_length=3, choices=[('RUB', '₽')], default='RUB')
    view_count = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f'Объявление: {self.title}'

    def get_absolute_url(self):
        return reverse('news-detail', kwargs={'pk': self.pk})


class ArticleImage(models.Model):
    article = models.ForeignKey(Article, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField(upload_to='listings/%Y/%m/')
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('uploaded_at', 'pk')

    def __str__(self):
        return f'Фото объявления: {self.article.title}'


class SellerFollow(models.Model):
    seller = models.ForeignKey(User, on_delete=models.CASCADE, related_name='seller_followers')
    follower = models.ForeignKey(User, on_delete=models.CASCADE, related_name='seller_follows')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('seller', 'follower'), name='unique_seller_follower')]


class SellerReview(models.Model):
    seller = models.ForeignKey(User, on_delete=models.CASCADE, related_name='received_reviews')
    author = models.ForeignKey(User, on_delete=models.CASCADE, related_name='written_reviews')
    rating = models.PositiveSmallIntegerField()
    text = models.TextField(max_length=1500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)
        constraints = [
            models.UniqueConstraint(fields=('seller', 'author'), name='unique_review_per_seller_author'),
            models.CheckConstraint(condition=models.Q(rating__gte=1, rating__lte=5), name='seller_review_rating_1_5'),
        ]
