from django.contrib import admin
from .models import Order, OrderItem, Conversation, Message


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('seller', 'product_name', 'unit_price', 'quantity')


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'recipient_name', 'delivery_method', 'total', 'status', 'payment_status', 'tracking_number', 'created_at')
    list_filter = ('status', 'payment_method', 'payment_status', 'created_at')
    list_editable = ('status', 'tracking_number')
    search_fields = ('user__username', 'user__email', 'recipient_name', 'recipient_phone', 'tracking_number')
    readonly_fields = ('user', 'total', 'payment_method', 'payment_status', 'payment_id', 'paid_at', 'created_at', 'updated_at')
    fieldsets = (
        ('Заказ', {'fields': ('user', 'total', 'status', 'created_at', 'updated_at')}),
        ('Получатель', {'fields': ('recipient_name', 'recipient_phone', 'delivery_address')}),
        ('Доставка и оплата', {'fields': ('delivery_method', 'tracking_number', 'payment_method', 'payment_status', 'payment_id', 'paid_at')}),
    )
    inlines = (OrderItemInline,)


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    readonly_fields = ('sender', 'body', 'created_at')


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ('id', 'buyer', 'seller', 'article', 'updated_at')
    list_filter = ('created_at', 'updated_at')
    search_fields = ('buyer__username', 'seller__username', 'article__title')
    inlines = (MessageInline,)
