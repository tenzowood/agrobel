from decimal import Decimal, InvalidOperation
from uuid import uuid4

from django.conf import settings
from django.utils import timezone
from yookassa import Configuration, Payment


class PaymentConfigurationError(Exception):
    pass


class NonTestShopError(Exception):
    pass


def configure_yookassa():
    if not settings.YOOKASSA_SHOP_ID or not settings.YOOKASSA_SECRET_KEY:
        raise PaymentConfigurationError('Set YOOKASSA_SHOP_ID and YOOKASSA_SECRET_KEY in .env.')
    Configuration.account_id = settings.YOOKASSA_SHOP_ID
    Configuration.secret_key = settings.YOOKASSA_SECRET_KEY


def create_yookassa_payment(order, return_url):
    configure_yookassa()
    payment = Payment.create(
        {
            'amount': {'value': f'{order.total:.2f}', 'currency': 'RUB'},
            'capture': True,
            'confirmation': {'type': 'redirect', 'return_url': return_url},
            'description': f'AgroBEL order #{order.pk}',
            'metadata': {'order_id': str(order.pk)},
        },
        str(uuid4()),
    )
    if not getattr(payment, 'test', False):
        try:
            Payment.cancel(payment.id, str(uuid4()))
        finally:
            raise NonTestShopError('The configured YooKassa shop is not a test shop.')
    return payment


def sync_yookassa_payment(order):
    if not order.payment_id:
        return False
    configure_yookassa()
    payment = Payment.find_one(order.payment_id)
    if payment.id != order.payment_id or not getattr(payment, 'test', False):
        return False

    try:
        amount_matches = (
            Decimal(str(payment.amount.value)) == order.total
            and payment.amount.currency == 'RUB'
        )
    except (AttributeError, InvalidOperation, TypeError):
        amount_matches = False

    metadata = getattr(payment, 'metadata', None) or {}
    order_id = metadata.get('order_id') if hasattr(metadata, 'get') else None
    if not order_id or str(order_id) != str(order.pk):
        return False

    if payment.status == 'succeeded' and payment.paid and amount_matches:
        if order.payment_status != 'paid':
            order.payment_status = 'paid'
            order.paid_at = timezone.now()
            if order.status == 'pending':
                order.status = 'confirmed'
            order.save(update_fields=('payment_status', 'paid_at', 'status', 'updated_at'))
        return True

    if payment.status == 'canceled' and order.payment_status != 'paid':
        order.payment_status = 'failed'
        order.save(update_fields=('payment_status', 'updated_at'))
    return False
