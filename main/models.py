from django.db import models
from django.contrib.auth.models import User  # Импортируем модель пользователя

class Article(models.Model):
    title = models.CharField(max_length=200)  # название объявления
    content = models.TextField()  # описание объявления
    image = models.ImageField(upload_to='articles/', blank=True, null=True)  # Фото (необязательно)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='main_articles')  # владелец поста (для связи в т.ч)

    created_at = models.DateTimeField(auto_now_add=True)  # Время создания объявления

    def __str__(self):
        return self.title


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    phone_number = models.CharField(max_length=15, blank=True, null=True)
    delivery_address = models.CharField(max_length=255, blank=True, null=True)
    birth_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=100, blank=True, null=True)


    def __str__(self):
        return f"Profile of {self.user.username}"



class CartItem(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    product = models.ForeignKey('news.Article', on_delete=models.CASCADE, null=True, blank=True, related_name='cart_items')
    product_name = models.CharField(max_length=255)
    product_price = models.DecimalField(max_digits=14, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=('user', 'product'), condition=models.Q(product__isnull=False),
            name='unique_user_cart_product',
        )]

    def total_price(self):
        return self.product_price * self.quantity


class Order(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Новый заказ'),
        ('confirmed', 'Подтверждён'),
        ('processing', 'Собирается'),
        ('shipped', 'Отправлен'),
        ('delivered', 'Доставлен'),
        ('cancelled', 'Отменён'),
    ]
    PAYMENT_CHOICES = [('on_delivery', 'При получении'), ('online', 'Онлайн')]
    DELIVERY_CHOICES = [('russian_post', 'Почта России'), ('cdek', 'СДЭК'), ('pickup', 'Самовывоз')]
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='orders')
    total = models.DecimalField(max_digits=16, decimal_places=2)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_CHOICES)
    payment_status = models.CharField(max_length=20, choices=[('pending', 'Pending'), ('paid', 'Paid'), ('failed', 'Failed')], default='pending')
    payment_id = models.CharField(max_length=100, blank=True, default='')
    paid_at = models.DateTimeField(null=True, blank=True)
    recipient_name = models.CharField(max_length=150, default='')
    recipient_phone = models.CharField(max_length=30, default='')
    delivery_address = models.CharField(max_length=255, default='')
    delivery_method = models.CharField(max_length=20, choices=DELIVERY_CHOICES, default='russian_post')
    delivery_city = models.CharField(max_length=120, blank=True, default='')
    cdek_city_code = models.CharField(max_length=20, blank=True, default='')
    cdek_point_code = models.CharField(max_length=20, blank=True, default='')
    cdek_point_name = models.CharField(max_length=160, blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    tracking_number = models.CharField(max_length=100, blank=True, verbose_name='Трек-номер')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Заказ №{self.pk}'


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    seller = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='sales_order_items',
    )
    product_name = models.CharField(max_length=255)
    unit_price = models.DecimalField(max_digits=14, decimal_places=2)
    quantity = models.PositiveIntegerField()


class CdekShipment(models.Model):
    STATUS_CHOICES = [
        ('creating', 'Создаётся'),
        ('created', 'Создано в СДЭК'),
        ('failed', 'Ошибка создания'),
    ]
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='cdek_shipments')
    seller = models.ForeignKey(User, on_delete=models.PROTECT, related_name='cdek_shipments')
    sender_city = models.CharField(max_length=120)
    sender_phone = models.CharField(max_length=30)
    weight_grams = models.PositiveIntegerField()
    length_cm = models.PositiveSmallIntegerField()
    width_cm = models.PositiveSmallIntegerField()
    height_cm = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='creating')
    cdek_uuid = models.CharField(max_length=64, blank=True, default='')
    cdek_number = models.CharField(max_length=32, blank=True, default='')
    barcode_print_uuid = models.CharField(max_length=64, blank=True, default='')
    error_message = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('order', 'seller'), name='unique_cdek_shipment_order_seller')]

    def __str__(self):
        return f'CDEK shipment for order #{self.order_id}, seller #{self.seller_id}'


class Conversation(models.Model):
    buyer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='buyer_conversations')
    seller = models.ForeignKey(User, on_delete=models.CASCADE, related_name='seller_conversations')
    article = models.ForeignKey('news.Article', on_delete=models.SET_NULL, null=True, blank=True, related_name='conversations')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-updated_at',)
        constraints = [models.UniqueConstraint(fields=('buyer', 'seller', 'article'), name='unique_market_conversation')]

    def __str__(self):
        return f'Диалог {self.buyer} — {self.seller}'


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name='messages')
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sent_market_messages')
    body = models.TextField(max_length=5000)
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ('created_at',)

    def __str__(self):
        return f'Сообщение #{self.pk}'


    #
