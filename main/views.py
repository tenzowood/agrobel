from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.contrib import messages
from django.conf import settings
from django.urls import reverse
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.views import PasswordChangeView
from .forms import CustomLoginForm, ArticleForm, BindEmailForm, EmailVerificationCodeForm, ProfileUpdateForm, RegistrationForm   # Добавляем форму для объявления
from django.contrib.auth.decorators import login_required
from .models import Article  # пока хуета не нужная
from django.core.exceptions import ValidationError
from .models import Profile, CartItem, Order, OrderItem, Conversation, Message, CdekShipment
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.db.models import Q, Sum
from django.views.decorators.http import require_POST, require_http_methods
from django.views.decorators.csrf import csrf_exempt
from news.models import Article as MarketArticle
import re
import logging
import json
import hashlib
import hmac
import secrets
import time
from .payments import create_yookassa_payment, sync_yookassa_payment
from . import cdek
from .security import rate_limit

logger = logging.getLogger(__name__)


class AccountSettingsView(PasswordChangeView):
    template_name = 'main/account_settings.html'
    success_url = '/settings/'

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields['old_password'].widget.attrs.update({'autocomplete': 'current-password', 'placeholder': 'Текущий пароль'})
        form.fields['new_password1'].widget.attrs.update({'autocomplete': 'new-password', 'placeholder': 'Не менее 8 символов'})
        form.fields['new_password2'].widget.attrs.update({'autocomplete': 'new-password', 'placeholder': 'Повторите новый пароль'})
        return form

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, 'Пароль успешно изменён.')
        return response





def index(request):
    return render(request, 'main/index.html')


@login_required
def profile(request):
    profile_data, _ = Profile.objects.get_or_create(user=request.user)
    cart_count = CartItem.objects.filter(user=request.user).aggregate(total=Sum('quantity'))['total'] or 0
    conversation_filter = Q(buyer=request.user) | Q(seller=request.user)
    return render(request, 'main/profile.html', {
        'profile_data': profile_data,
        'cart_count': cart_count,
        'order_count': Order.objects.filter(user=request.user).count(),
        'sales_count': Order.objects.filter(items__seller=request.user).distinct().count(),
        'orders': Order.objects.filter(user=request.user).prefetch_related('items')[:3],
        'conversation_count': Conversation.objects.filter(conversation_filter).count(),
        'unread_count': Message.objects.filter(
            Q(conversation__seller=request.user) | Q(conversation__buyer=request.user),
            is_read=False,
        ).exclude(sender=request.user).count(),
    })


ORDER_TRACKING_STEPS = [
    ('confirmed', 'Заказ оформлен'),
    ('processing', 'Собирается продавцом'),
    ('shipped', 'Передан в доставку'),
    ('delivered', 'Получен'),
]
ORDER_STATUS_PROGRESS = {'pending': -1, 'confirmed': 0, 'processing': 1, 'shipped': 2, 'delivered': 3}


@login_required
def order_list(request):
    orders = list(Order.objects.filter(user=request.user).prefetch_related('items').order_by('-created_at'))
    for order in orders:
        order.progress_index = ORDER_STATUS_PROGRESS.get(order.status, -1)
        order.is_sent = order.status in ('shipped', 'delivered')
    return render(request, 'main/orders.html', {'orders': orders})


@login_required
def seller_orders(request):
    orders = list(
        Order.objects.filter(items__seller=request.user)
        .select_related('user')
        .prefetch_related('items')
        .distinct()
        .order_by('-created_at')
    )
    for order in orders:
        order.seller_items = [item for item in order.items.all() if item.seller_id == request.user.id]
        for item in order.seller_items:
            item.seller_line_total = item.unit_price * item.quantity
        order.seller_total = sum(item.unit_price * item.quantity for item in order.seller_items)
        order.seller_shipment = CdekShipment.objects.filter(order=order, seller=request.user).first()
    return render(request, 'main/seller_orders.html', {
        'orders': orders,
        'cdek_enabled': cdek.is_configured(),
        'profile_data': Profile.objects.filter(user=request.user).first(),
    })


@login_required
def order_detail(request, pk):
    order = get_object_or_404(
        Order.objects.prefetch_related('items', 'cdek_shipments__seller'),
        pk=pk,
        user=request.user,
    )
    order.progress_index = ORDER_STATUS_PROGRESS.get(order.status, -1)
    order.is_sent = order.status in ('shipped', 'delivered')
    return render(request, 'main/order_detail.html', {
        'order': order,
        'tracking_steps': ORDER_TRACKING_STEPS,
    })


@login_required
def payment_return(request, pk):
    order = get_object_or_404(Order, pk=pk, user=request.user, payment_method='online')
    try:
        is_paid = sync_yookassa_payment(order)
    except Exception:
        logger.exception('Unable to verify YooKassa payment for order %s', order.pk)
        is_paid = False
    if is_paid:
        messages.success(request, "\u041e\u043f\u043b\u0430\u0442\u0430 \u043f\u0440\u043e\u0448\u043b\u0430.")
    elif order.payment_status == 'failed':
        messages.error(request, "\u041f\u043b\u0430\u0442\u0451\u0436 \u043d\u0435 \u043f\u0440\u043e\u0448\u0451\u043b. \u041c\u043e\u0436\u043d\u043e \u043f\u043e\u0432\u0442\u043e\u0440\u0438\u0442\u044c \u043e\u043f\u043b\u0430\u0442\u0443.")
    else:
        messages.info(request, "\u0421\u0442\u0430\u0442\u0443\u0441 \u043f\u043b\u0430\u0442\u0435\u0436\u0430 \u043f\u043e\u043a\u0430 \u043d\u0435 \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0451\u043d. \u041e\u0431\u043d\u043e\u0432\u0438\u0442\u0435 \u0441\u0442\u0440\u0430\u043d\u0438\u0446\u0443 \u0447\u0443\u0442\u044c \u043f\u043e\u0437\u0436\u0435.")
    return redirect('main:order_detail', pk=order.pk)


@csrf_exempt
@require_POST
@rate_limit('yookassa-webhook', limit=60, window=60)
def yookassa_webhook(request):
    try:
        declared_size = int(request.META.get('CONTENT_LENGTH') or 0)
    except (TypeError, ValueError):
        return HttpResponseBadRequest('Invalid Content-Length')
    if declared_size > 65536:
        return HttpResponseBadRequest('Webhook body too large')
    if len(request.body) > 65536:
        return HttpResponseBadRequest('Webhook body too large')
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return HttpResponseBadRequest('Invalid JSON')
    event = payload.get('event')
    payment_id = (payload.get('object') or {}).get('id')
    if event not in ('payment.succeeded', 'payment.canceled') or not payment_id:
        return HttpResponse(status=200)
    order = Order.objects.filter(payment_id=payment_id, payment_method='online').first()
    if not order:
        return HttpResponse(status=200)
    try:
        sync_yookassa_payment(order)
    except Exception:
        logger.exception('Unable to process YooKassa webhook for order %s', order.pk)
        return HttpResponse(status=500)
    return HttpResponse(status=200)


@login_required
@require_POST
@rate_limit('payment-retry', limit=5, window=60)
def retry_payment(request, pk):
    order = get_object_or_404(Order, pk=pk, user=request.user, payment_method='online')
    if order.payment_status == 'paid':
        return redirect('main:order_detail', pk=order.pk)
    if order.payment_status != 'failed':
        messages.info(request, "\u0414\u043b\u044f \u044d\u0442\u043e\u0433\u043e \u0437\u0430\u043a\u0430\u0437\u0430 \u043d\u0435\u0442 \u043d\u0435\u043e\u0431\u0445\u043e\u0434\u0438\u043c\u043e\u0441\u0442\u0438 \u043f\u043e\u0432\u0442\u043e\u0440\u044f\u0442\u044c \u043e\u043f\u043b\u0430\u0442\u0443.")
        return redirect('main:order_detail', pk=order.pk)
    return_url = request.build_absolute_uri(reverse('main:payment_return', args=(order.pk,)))
    try:
        payment = create_yookassa_payment(order, return_url)
    except Exception:
        logger.exception('Unable to retry YooKassa payment for order %s', order.pk)
        messages.error(request, "\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u0441\u043e\u0437\u0434\u0430\u0442\u044c \u043f\u043b\u0430\u0442\u0451\u0436. \u041f\u043e\u043f\u0440\u043e\u0431\u0443\u0439\u0442\u0435 \u043f\u043e\u0437\u0436\u0435.")
        return redirect('main:order_detail', pk=order.pk)
    order.payment_id = payment.id
    order.payment_status = 'pending'
    order.save(update_fields=('payment_id', 'payment_status', 'updated_at'))
    return redirect(payment.confirmation.confirmation_url)


@login_required
def inbox(request):
    conversations = list(Conversation.objects.filter(Q(buyer=request.user) | Q(seller=request.user))
        .select_related('buyer', 'seller', 'article').order_by('-updated_at'))
    unread_count = Message.objects.filter(conversation__in=conversations, is_read=False).exclude(sender=request.user).count()
    for conversation in conversations:
        conversation.last_message = conversation.messages.order_by('-created_at').first()
        conversation.unread_count = conversation.messages.filter(is_read=False).exclude(sender=request.user).count()
    return render(request, 'main/inbox.html', {'conversations': conversations, 'unread_count': unread_count})


@login_required
@require_POST
@rate_limit('message-seller', limit=20, window=60)
def message_seller(request, pk):
    article = get_object_or_404(MarketArticle.objects.select_related('user'), pk=pk)
    if request.user == article.user:
        messages.info(request, 'Это ваше предложение.')
        return redirect('news-detail', pk=article.pk)
    conversation, _ = Conversation.objects.get_or_create(
        buyer=request.user, seller=article.user, article=article)
    return redirect('main:conversation_detail', pk=conversation.pk)


@login_required
@rate_limit('conversation-message', limit=30, window=60)
def conversation_detail(request, pk):
    conversation = get_object_or_404(
        Conversation.objects.select_related('buyer', 'seller', 'article').filter(
            Q(buyer=request.user) | Q(seller=request.user)), pk=pk)
    if request.method == 'POST':
        body = request.POST.get('body', '').strip()
        if not body:
            messages.error(request, 'Напишите сообщение перед отправкой.')
        elif len(body) > 5000:
            messages.error(request, 'Сообщение слишком длинное (максимум 5000 символов).')
        else:
            Message.objects.create(conversation=conversation, sender=request.user, body=body)
            conversation.save()
            if re.search(r'(?<!\d)(?:\+?\d[\s().-]*){10,19}(?!\d)', body):
                messages.warning(
                    request,
                    'Похоже, вы отправляете номер телефона или карты. Продолжайте общение на площадке, не сообщайте данные карты и коды из СМС, не переводите предоплату незнакомцам.',
                )
            return redirect('main:conversation_detail', pk=conversation.pk)
    else:
        conversation.messages.filter(is_read=False).exclude(sender=request.user).update(is_read=True)
    conversation_messages = conversation.messages.select_related('sender').all()
    partner = conversation.seller if request.user == conversation.buyer else conversation.buyer
    return render(request, 'main/conversation.html', {
        'conversation': conversation, 'conversation_messages': conversation_messages, 'partner': partner,
    })


@rate_limit('login', limit=12, window=900)
def user_login(request):
    if request.method == 'POST':
        form = CustomLoginForm(request=request, data=request.POST)

        if form.is_valid():
            user = form.get_user()
            login(request, user)
            return redirect('main:home')

    else:
        form = CustomLoginForm(request=request)

    return render(request, 'main/login.html', {
        'form': form,
        'design_test': True
    })


def register(request):
    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Вы успешно зарегистрировались! Теперь вы можете войти.")
            return redirect('login')
        else:

            pass
    else:
        form = UserCreationForm()

    return render(request, 'registration/register.html', {'form': form})


def about(request):
    return render(request, 'main/about.html')


def contacts(request):
    return render(request, 'main/contacts.html')

def create(request):
    return redirect('create')


@rate_limit('bind-email', limit=20, window=3600)
@login_required
def bind_email(request):
    session_key = 'pending_email_verification'
    pending = request.session.get(session_key)
    action = request.POST.get('action') if request.method == 'POST' else None
    email_form = BindEmailForm(
        request.POST if action == 'send_code' else None,
        initial={'email': pending.get('email', '') if pending else ''},
    )
    code_form = EmailVerificationCodeForm(request.POST if action == 'verify_code' else None)

    if request.method == 'POST' and action == 'send_code':
        if email_form.is_valid():
            if not request.user.check_password(email_form.cleaned_data['current_password']):
                email_form.add_error('current_password', 'Текущий пароль указан неверно.')
            else:
                new_email = email_form.cleaned_data['email']
                if request.user.email and request.user.email.casefold() == new_email.casefold():
                    messages.error(request, 'Этот email уже привязан к вашему аккаунту.')
                elif User.objects.filter(email__iexact=new_email).exclude(pk=request.user.pk).exists():
                    messages.error(request, 'Этот email уже используется другим аккаунтом.')
                elif pending and time.time() - pending.get('sent_at', 0) < 60:
                    wait_seconds = max(1, 60 - int(time.time() - pending.get('sent_at', 0)))
                    messages.warning(request, f'Повторно отправить код можно через {wait_seconds} сек.')
                else:
                    code = f'{secrets.randbelow(1_000_000):06d}'
                    request.session[session_key] = {
                        'email': new_email,
                        'code_hash': hashlib.sha256(code.encode('ascii')).hexdigest(),
                        'sent_at': time.time(),
                        'attempts': 0,
                    }
                    try:
                        send_mail(
                            'Код подтверждения email — Агробел',
                            f'Код для привязки адреса {new_email}: {code}\n\n'
                            'Введите его на странице настроек аккаунта. Код действует 10 минут. '
                            'Если вы не запрашивали привязку, проигнорируйте это письмо.',
                            settings.DEFAULT_FROM_EMAIL, [new_email], fail_silently=False,
                        )
                    except Exception:
                        request.session.pop(session_key, None)
                        logger.exception('Could not send an email verification code')
                        messages.error(request, 'Не удалось отправить письмо. Проверьте адрес и попробуйте позже.')
                    else:
                        pending = request.session[session_key]
                        code_form = EmailVerificationCodeForm()
                        messages.success(request, f'Код отправлен на {new_email}. Проверьте входящие и папку «Спам».')
        else:
            messages.error(request, 'Проверьте введённые данные.')

    elif request.method == 'POST' and action == 'verify_code':
        pending = request.session.get(session_key)
        if not pending:
            messages.error(request, 'Запросите новый код подтверждения.')
        elif time.time() - pending.get('sent_at', 0) >= 600:
            request.session.pop(session_key, None)
            messages.error(request, 'Срок действия кода истёк. Запросите новый код.')
        elif pending.get('attempts', 0) >= 5:
            request.session.pop(session_key, None)
            messages.error(request, 'Исчерпаны попытки ввода. Запросите новый код.')
        elif code_form.is_valid():
            pending['attempts'] = pending.get('attempts', 0) + 1
            request.session[session_key] = pending
            submitted_hash = hashlib.sha256(code_form.cleaned_data['code'].encode('ascii')).hexdigest()
            if hmac.compare_digest(submitted_hash, pending['code_hash']):
                new_email = pending['email']
                if User.objects.filter(email__iexact=new_email).exclude(pk=request.user.pk).exists():
                    request.session.pop(session_key, None)
                    messages.error(request, 'Этот email уже привязан к другому аккаунту. Запросите код для другого адреса.')
                else:
                    request.user.email = new_email
                    request.user.save(update_fields=['email'])
                    request.session.pop(session_key, None)
                    messages.success(request, 'Email подтверждён и привязан к аккаунту.')
                    return redirect('main:profile')
            elif pending['attempts'] >= 5:
                request.session.pop(session_key, None)
                messages.error(request, 'Код неверный. Попытки закончились. Запросите новый код.')
            else:
                messages.error(request, 'Код неверный. Проверьте письмо и попробуйте ещё раз.')
        else:
            messages.error(request, 'Введите шестизначный код из письма.')
    elif request.method == 'POST' and action == 'resend_code':
        pending = request.session.get(session_key)
        if not pending:
            messages.error(request, 'Начните регистрацию и запросите код подтверждения.')
        elif time.time() - pending.get('sent_at', 0) < 60:
            messages.warning(request, 'Повторно отправить код можно через 60 секунд.')
        else:
            code = f'{secrets.randbelow(1_000_000):06d}'
            refreshed = {
                **pending,
                'code_hash': hashlib.sha256(code.encode('ascii')).hexdigest(),
                'sent_at': time.time(),
                'attempts': 0,
            }
            try:
                send_mail(
                    'Новый код регистрации — Агробел',
                    f'Новый код подтверждения регистрации: {code}\n\nКод действует 10 минут.',
                    settings.DEFAULT_FROM_EMAIL, [pending['email']], fail_silently=False,
                )
            except Exception:
                logger.exception('Could not resend a registration verification code')
                messages.error(request, 'Не удалось отправить письмо. Попробуйте позже.')
            else:
                request.session[session_key] = refreshed
                messages.success(request, f'Новый код отправлен на {pending["email"]}.')
    elif request.method == 'POST':
        messages.error(request, 'Неизвестное действие. Обновите страницу и попробуйте снова.')

    pending = request.session.get(session_key)
    return render(request, 'main/bind_email.html', {
        'form': email_form, 'code_form': code_form,
        'pending_email': pending.get('email') if pending else '',
    })




@login_required
def update_profile(request):
    try:
        profile = Profile.objects.get(user=request.user)
    except Profile.DoesNotExist:
        profile = Profile(user=request.user)
        profile.save()

    if request.method == 'POST':
        form = ProfileUpdateForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            return redirect('main:profile')
    else:
        form = ProfileUpdateForm(instance=profile)

    return render(request, 'main/update_profile.html', {'form': form})


@rate_limit('registration', limit=8, window=3600)
def registration_view(request):
    session_key = 'pending_registration'
    pending = request.session.get(session_key)
    action = request.POST.get('action') if request.method == 'POST' else None
    form = RegistrationForm(request.POST if action == 'send_code' else None)
    code_form = EmailVerificationCodeForm(request.POST if action == 'verify_code' else None)

    if request.method == 'POST' and action == 'send_code':
        if form.is_valid():
            if pending and time.time() - pending.get('sent_at', 0) < 60:
                messages.warning(request, 'Повторно отправить код можно через 60 секунд.')
            else:
                new_user = form.save(commit=False)
                new_user.set_password(form.cleaned_data['password'])
                user_data = {
                    'username': new_user.username,
                    'email': form.cleaned_data['email'],
                    'first_name': new_user.first_name,
                    'last_name': new_user.last_name,
                    'password_hash': new_user.password,
                }
                code = f'{secrets.randbelow(1_000_000):06d}'
                pending = {
                    **user_data,
                    'code_hash': hashlib.sha256(code.encode('ascii')).hexdigest(),
                    'sent_at': time.time(),
                    'attempts': 0,
                }
                request.session[session_key] = pending
                try:
                    send_mail(
                        'Код регистрации — Агробел',
                        f'Код подтверждения регистрации: {code}\n\n'
                        'Код действует 10 минут. Если вы не создавали аккаунт, проигнорируйте это письмо.',
                        settings.DEFAULT_FROM_EMAIL, [pending['email']], fail_silently=False,
                    )
                except Exception:
                    request.session.pop(session_key, None)
                    logger.exception('Could not send a registration verification code')
                    messages.error(request, 'Не удалось отправить письмо. Попробуйте позже.')
                    pending = None
                else:
                    form = RegistrationForm(initial={
                        'username': new_user.username, 'email': pending['email'],
                        'first_name': new_user.first_name, 'last_name': new_user.last_name,
                    })
                    code_form = EmailVerificationCodeForm()
                    messages.success(request, f'Код отправлен на {pending["email"]}.')

    elif request.method == 'POST' and action == 'verify_code':
        pending = request.session.get(session_key)
        if not pending:
            messages.error(request, 'Начните регистрацию и запросите код подтверждения.')
        elif time.time() - pending.get('sent_at', 0) >= 600:
            request.session.pop(session_key, None)
            pending = None
            messages.error(request, 'Срок действия кода истёк. Заполните форму и запросите новый код.')
        elif pending.get('attempts', 0) >= 5:
            request.session.pop(session_key, None)
            pending = None
            messages.error(request, 'Попытки ввода закончились. Начните регистрацию заново.')
        elif code_form.is_valid():
            pending['attempts'] = pending.get('attempts', 0) + 1
            request.session[session_key] = pending
            submitted_hash = hashlib.sha256(code_form.cleaned_data['code'].encode('ascii')).hexdigest()
            if hmac.compare_digest(submitted_hash, pending['code_hash']):
                if User.objects.filter(username__iexact=pending['username']).exists():
                    request.session.pop(session_key, None)
                    messages.error(request, 'Это имя пользователя уже занято. Начните регистрацию заново.')
                elif User.objects.filter(email__iexact=pending['email']).exists():
                    request.session.pop(session_key, None)
                    messages.error(request, 'Этот email уже используется. Войдите или восстановите пароль.')
                else:
                    user = User(
                        username=pending['username'], email=pending['email'],
                        first_name=pending['first_name'], last_name=pending['last_name'],
                        password=pending['password_hash'],
                    )
                    user.save()
                    request.session.pop(session_key, None)
                    messages.success(request, 'Email подтверждён. Теперь войдите в аккаунт.')
                    return redirect('main:login')
            elif pending['attempts'] >= 5:
                request.session.pop(session_key, None)
                pending = None
                messages.error(request, 'Код неверный. Попытки закончились. Начните регистрацию заново.')
            else:
                messages.error(request, 'Код неверный. Проверьте письмо и попробуйте ещё раз.')
        else:
            messages.error(request, 'Введите шестизначный код из письма.')
    elif request.method == 'POST':
        messages.error(request, 'Неизвестное действие. Обновите страницу и попробуйте снова.')

    pending = request.session.get(session_key)
    return render(request, 'main/register.html', {
        'form': form,
        'code_form': code_form,
        'pending_email': pending.get('email') if pending else '',
    })




@login_required
def cart_view(request):
    CartItem.objects.filter(user=request.user, product__user=request.user).delete()
    items = CartItem.objects.filter(user=request.user).select_related('product', 'product__user').order_by('id')
    for item in items:
        if item.product_id and (item.product_price != item.product.price or item.product_name != item.product.title):
            item.product_price = item.product.price
            item.product_name = item.product.title
            item.save(update_fields=('product_price', 'product_name'))
    total = sum((item.total_price() for item in items), 0)
    quantity_total = sum(item.quantity for item in items)
    cdek_sender_city = next((item.product.city for item in items if item.product_id), 'Белгород')
    profile_data = Profile.objects.filter(user=request.user).first()
    return render(request, 'main/cart.html', {
        'cart_items': items, 'total_price': total, 'profile_data': profile_data,
        'cart_quantity_total': quantity_total,
        'online_payment_enabled': bool(settings.YOOKASSA_SHOP_ID and settings.YOOKASSA_SECRET_KEY),
        'cdek_enabled': cdek.is_configured(),
        'cdek_map_enabled': bool(cdek.is_configured() and settings.CDEK_YANDEX_API_KEY),
        'cdek_widget_api_key': settings.CDEK_YANDEX_API_KEY,
        'cdek_sender_city': cdek_sender_city,
    })


@rate_limit('cdek-cities', limit=30, window=60)
@login_required
def cdek_city_search(request):
    query = request.GET.get('q', '').strip()
    if len(query) < 2:
        return JsonResponse({'results': []})
    try:
        cities = cdek.find_cities(query)
    except cdek.CdekError as exc:
        return JsonResponse({'error': str(exc)}, status=503)
    results = []
    for city in cities if isinstance(cities, list) else []:
        if city.get('country_code') != 'RU':
            continue
        results.append({
            'code': str(city.get('code', '')),
            'city': city.get('city', ''),
            'region': city.get('region', ''),
            'sub_region': city.get('sub_region', ''),
        })
    return JsonResponse({'results': results[:10]})


@rate_limit('cdek-points', limit=30, window=60)
@login_required
def cdek_point_list(request):
    city_code = request.GET.get('city_code', '').strip()
    if not city_code.isdigit():
        return JsonResponse({'error': 'Сначала выберите город из подсказок.'}, status=400)
    try:
        points = cdek.delivery_points(city_code)
    except cdek.CdekError as exc:
        return JsonResponse({'error': str(exc)}, status=503)
    results = []
    for point in points if isinstance(points, list) else []:
        if point.get('is_handout') is False:
            continue
        results.append({
            'code': str(point.get('code', '')),
            'name': point.get('name') or point.get('code', 'Пункт СДЭК'),
            'address': point.get('location', {}).get('address') or point.get('address', ''),
            'work_time': point.get('work_time', ''),
            'city_code': str(point.get('city_code') or city_code),
        })
    return JsonResponse({'results': results})


@login_required
@require_http_methods(['GET', 'POST'])
@rate_limit('cdek-widget', limit=30, window=60)
def cdek_widget_service(request):
    action = request.GET.get('action') or request.POST.get('action')
    if action not in {'offices', 'calculate', 'byCoordinate'}:
        return JsonResponse({'message': 'Unknown CDEK widget action'}, status=400)
    if request.method == 'GET':
        values = request.GET.dict()
    else:
        try:
            values = json.loads(request.body.decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError):
            values = request.POST.dict()
        if not isinstance(values, dict):
            return JsonResponse({'message': 'Invalid request data'}, status=400)
    try:
        result = cdek.widget_request(action, values)
        return JsonResponse(result, safe=not isinstance(result, list))
    except cdek.CdekError as exc:
        return JsonResponse({'message': str(exc)}, status=502)


@login_required
@require_POST
@rate_limit('cdek-create-shipment', limit=10, window=60)
def create_cdek_shipment(request, pk):
    order = get_object_or_404(
        Order.objects.prefetch_related('items'),
        pk=pk, items__seller=request.user, delivery_method='cdek',
    )
    if order.status == 'cancelled':
        messages.error(request, 'Нельзя создать отправление для отменённого заказа.')
        return redirect('main:seller_orders')
    if order.payment_method == 'online' and order.payment_status != 'paid':
        messages.error(request, 'Сначала дождитесь подтверждения онлайн-оплаты.')
        return redirect('main:seller_orders')
    if not cdek.is_configured():
        messages.error(request, 'Добавьте CDEK_CLIENT_ID и CDEK_CLIENT_SECRET в .env.')
        return redirect('main:seller_orders')

    sender_city = request.POST.get('sender_city', '').strip()
    sender_phone = request.POST.get('sender_phone', '').strip()
    digits = re.sub(r'\D', '', sender_phone)
    sender_phone = cdek.normalize_phone(sender_phone)
    try:
        weight = int(request.POST.get('weight_grams', ''))
        length = int(request.POST.get('length_cm', ''))
        width = int(request.POST.get('width_cm', ''))
        height = int(request.POST.get('height_cm', ''))
    except (TypeError, ValueError):
        messages.error(request, 'Заполните вес и габариты посылки целыми числами.')
        return redirect('main:seller_orders')
    if not sender_city or len(sender_city) > 120 or not 10 <= len(digits) <= 15:
        messages.error(request, 'Укажите город отправления и действующий телефон отправителя.')
        return redirect('main:seller_orders')
    if not (1 <= weight <= 30000 and 1 <= length <= 150 and 1 <= width <= 150 and 1 <= height <= 150):
        messages.error(request, 'Проверьте вес (до 30 кг) и размеры посылки (до 150 см каждый).')
        return redirect('main:seller_orders')

    shipment, shipment_created = CdekShipment.objects.get_or_create(
        order=order, seller=request.user,
        defaults={
            'sender_city': sender_city, 'sender_phone': sender_phone,
            'weight_grams': weight, 'length_cm': length, 'width_cm': width, 'height_cm': height,
        },
    )
    if shipment.status == 'created' and shipment.cdek_uuid:
        messages.info(request, 'Отправление СДЭК уже создано.')
        return redirect('main:seller_orders')
    if shipment.status == 'creating' and not shipment_created:
        messages.info(request, 'Отправление уже отправляется в СДЭК. Обновите страницу через несколько секунд.')
        return redirect('main:seller_orders')
    shipment.sender_city = sender_city
    shipment.sender_phone = sender_phone
    shipment.weight_grams = weight
    shipment.length_cm = length
    shipment.width_cm = width
    shipment.height_cm = height
    shipment.status = 'creating'
    shipment.error_message = ''
    shipment.save()

    try:
        sender_city_code = cdek.city_code_for_name(sender_city)
        seller_items = [item for item in order.items.all() if item.seller_id == request.user.id]
        unit_count = max(sum(item.quantity for item in seller_items), 1)
        unit_weight = max(weight // unit_count, 1)
        api_items = [{
            'name': item.product_name[:255],
            'ware_key': f'AG-{order.pk}-{item.pk}',
            'payment': {'value': float(item.unit_price) if order.payment_method != 'online' else 0},
            'cost': float(item.unit_price),
            'weight': unit_weight,
            'amount': item.quantity,
        } for item in seller_items]
        entity, response = cdek.create_order(
            external_number=f'AGROBEL-{order.pk}-{request.user.pk}',
            sender_city_code=sender_city_code,
            sender_name=request.user.get_full_name() or request.user.username,
            sender_phone=sender_phone,
            recipient_name=order.recipient_name,
            recipient_phone=cdek.normalize_phone(order.recipient_phone),
            destination_city_code=order.cdek_city_code,
            delivery_point=order.cdek_point_code,
            package={'weight': weight, 'length': length, 'width': width, 'height': height},
            items=api_items,
        )
        uuid = entity.get('uuid')
        api_errors = [err.get('message', '') for req in response.get('requests', []) for err in req.get('errors', [])]
        if api_errors:
            raise cdek.CdekError('; '.join(api_errors))
        if not uuid:
            raise cdek.CdekError('СДЭК не вернул идентификатор отправления.')
        shipment.cdek_uuid = uuid
        shipment.cdek_number = str(entity.get('cdek_number') or '')
        shipment.status = 'created'
        shipment.save(update_fields=('cdek_uuid', 'cdek_number', 'status', 'updated_at'))
        if shipment.cdek_number:
            order.tracking_number = shipment.cdek_number
            order.save(update_fields=('tracking_number', 'updated_at'))
        messages.success(request, 'Отправление создано в СДЭК. Можно сформировать штрихкод и отнести посылку в пункт приёма.')
    except cdek.CdekError as exc:
        shipment.status = 'failed'
        shipment.error_message = str(exc)[:2000]
        shipment.save(update_fields=('status', 'error_message', 'updated_at'))
        messages.error(request, f'СДЭК не создал отправление: {exc}')
    return redirect('main:seller_orders')


@login_required
@require_POST
@rate_limit('cdek-refresh-shipment', limit=20, window=60)
def refresh_cdek_shipment(request, pk):
    shipment = get_object_or_404(CdekShipment, pk=pk, seller=request.user, status='created')
    try:
        response = cdek.order_info(shipment.cdek_uuid)
        entity = response.get('entity') or {}
        number = str(entity.get('cdek_number') or '')
        if number:
            shipment.cdek_number = number
            shipment.save(update_fields=('cdek_number', 'updated_at'))
            shipment.order.tracking_number = number
            shipment.order.save(update_fields=('tracking_number', 'updated_at'))
            messages.success(request, 'Номер отправления СДЭК обновлён.')
        else:
            messages.info(request, 'СДЭК ещё обрабатывает заказ. Попробуйте обновить через минуту.')
    except cdek.CdekError as exc:
        messages.error(request, f'Не удалось обновить статус СДЭК: {exc}')
    return redirect('main:seller_orders')


@login_required
@require_POST
@rate_limit('cdek-shipment-barcode', limit=10, window=60)
def cdek_shipment_barcode(request, pk):
    shipment = get_object_or_404(CdekShipment, pk=pk, seller=request.user, status='created')
    try:
        if not shipment.barcode_print_uuid:
            result = cdek.create_barcode_job(shipment.cdek_uuid)
            entity = result.get('entity') or {}
            requests_with_uuid = result.get('requests') or []
            print_uuid = entity.get('uuid') or next((row.get('request_uuid') for row in requests_with_uuid if row.get('request_uuid')), '')
            if not print_uuid:
                errors = [err.get('message', '') for row in requests_with_uuid for err in row.get('errors', [])]
                raise cdek.CdekError('; '.join(errors) or 'СДЭК пока не сформировал запрос на печать.')
            shipment.barcode_print_uuid = print_uuid
            shipment.save(update_fields=('barcode_print_uuid', 'updated_at'))
        pdf = cdek.download_barcode(shipment.barcode_print_uuid)
        if not pdf.startswith(b'%PDF'):
            messages.info(request, 'Этикетка ещё формируется в СДЭК. Подождите немного и нажмите скачать ещё раз.')
            return redirect('main:seller_orders')
        response = HttpResponse(pdf, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="agrobel-cdek-{shipment.order_id}.pdf"'
        return response
    except cdek.CdekError as exc:
        messages.error(request, f'Не удалось получить штрихкод СДЭК: {exc}')
        return redirect('main:seller_orders')


@login_required
@require_POST
def cart_add(request, pk):
    product = get_object_or_404(MarketArticle, pk=pk)
    if product.user_id == request.user.id:
        messages.error(request, 'Нельзя добавить в корзину собственное объявление.')
        return redirect('news-detail', pk=product.pk)
    item, created = CartItem.objects.get_or_create(
        user=request.user, product=product,
        defaults={'product_name': product.title, 'product_price': product.price, 'quantity': 1},
    )
    if not created:
        if item.quantity >= 99:
            messages.info(request, 'В корзине уже максимальное количество этого товара.')
            return redirect('main:cart')
        item.quantity += 1
        item.save(update_fields=['quantity'])
    messages.success(request, 'Товар добавлен в корзину.')
    return redirect('main:cart')


@login_required
@require_POST
def cart_change(request, pk):
    item = get_object_or_404(CartItem, pk=pk, user=request.user)
    if item.product_id and item.product.user_id == request.user.id:
        item.delete()
        messages.info(request, 'Собственное объявление удалено из корзины.')
        return redirect('main:cart')
    change = request.POST.get('change')
    if change == 'increase':
        if item.quantity < 99:
            item.quantity += 1
            item.save(update_fields=['quantity'])
        else:
            messages.info(request, 'Можно добавить не более 99 штук.')
    elif change == 'decrease' and item.quantity > 1:
        item.quantity -= 1
        item.save(update_fields=['quantity'])
    return redirect('main:cart')


@login_required
@require_POST
def cart_remove(request, pk):
    get_object_or_404(CartItem, pk=pk, user=request.user).delete()
    messages.success(request, 'Товар удалён из корзины.')
    return redirect('main:cart')


@login_required
@require_POST
@rate_limit('checkout', limit=10, window=60)
def checkout(request):
    CartItem.objects.filter(user=request.user, product__user=request.user).delete()
    items = list(CartItem.objects.filter(user=request.user).exclude(product__user=request.user))
    if not items:
        messages.error(request, 'Корзина пуста.')
        return redirect('main:cart')
    stale_items = []
    for item in items:
        if not item.product_id or item.product.user_id == request.user.id:
            continue
        if item.product_price != item.product.price or item.product_name != item.product.title:
            item.product_price = item.product.price
            item.product_name = item.product.title
            item.save(update_fields=('product_price', 'product_name'))
            stale_items.append(item.product.title)
    if stale_items:
        messages.info(request, 'Продавец изменил цену или название товара. Проверьте обновлённую корзину и оформите заказ ещё раз.')
        return redirect('main:cart')
    payment_method = request.POST.get('payment_method', 'on_delivery')
    if payment_method not in dict(Order.PAYMENT_CHOICES):
        messages.error(request, "\u0412\u044b\u0431\u0435\u0440\u0438\u0442\u0435 \u0441\u043f\u043e\u0441\u043e\u0431 \u043e\u043f\u043b\u0430\u0442\u044b.")
        return redirect('main:cart')
    is_online = payment_method == 'online'
    if is_online and not (settings.YOOKASSA_SHOP_ID and settings.YOOKASSA_SECRET_KEY):
        messages.error(request, "\u0414\u043e\u0431\u0430\u0432\u044c\u0442\u0435 \u0442\u0435\u0441\u0442\u043e\u0432\u044b\u0435 \u043a\u043b\u044e\u0447\u0438 \u042eKassa \u0432 .env.")
        return redirect('main:cart')
    recipient_name = request.POST.get('recipient_name', '').strip()
    recipient_phone = request.POST.get('recipient_phone', '').strip()
    delivery_address = request.POST.get('delivery_address', '').strip()
    delivery_method = request.POST.get('delivery_method', '')
    delivery_city = request.POST.get('cdek_city_name', '').strip()
    cdek_city_code = request.POST.get('cdek_city_code', '').strip()
    cdek_point_code = request.POST.get('cdek_point_code', '').strip()
    cdek_point_name = request.POST.get('cdek_point_name', '').strip()
    phone_digits = re.sub(r'\D', '', recipient_phone)
    if len(recipient_name) < 2 or len(recipient_name) > 150:
        messages.error(request, 'Укажите имя и фамилию получателя.')
        return redirect('main:cart')
    if not 10 <= len(phone_digits) <= 15:
        messages.error(request, 'Проверьте номер телефона получателя.')
        return redirect('main:cart')
    if delivery_method not in dict(Order.DELIVERY_CHOICES):
        messages.error(request, 'Выберите способ доставки.')
        return redirect('main:cart')
    if delivery_method == 'cdek':
        if not cdek.is_configured():
            messages.error(request, 'Выбор ПВЗ СДЭК временно недоступен: настройте API-учётную запись СДЭК.')
            return redirect('main:cart')
        if not (delivery_city and cdek_city_code.isdigit() and cdek_point_code and cdek_point_name):
            messages.error(request, 'Выберите город и пункт выдачи СДЭК.')
            return redirect('main:cart')
        if len(cdek_point_code) > 20 or len(cdek_point_name) > 160:
            messages.error(request, 'Выбран некорректный пункт СДЭК.')
            return redirect('main:cart')
        try:
            available_cities = cdek.find_cities(delivery_city)
            matching_city = next((city for city in available_cities if str(city.get('code')) == cdek_city_code and city.get('city', '').casefold() == delivery_city.casefold() and city.get('country_code') == 'RU'), None) if isinstance(available_cities, list) else None
            if not matching_city:
                messages.error(request, 'Город СДЭК не совпал со справочником. Выберите город заново.')
                return redirect('main:cart')
            available_points = cdek.delivery_points(cdek_city_code)
        except cdek.CdekError as exc:
            messages.error(request, str(exc))
            return redirect('main:cart')
        selected_point = next((p for p in available_points if str(p.get('code')) == cdek_point_code), None) if isinstance(available_points, list) else None
        if not selected_point:
            messages.error(request, 'Выбранный ПВЗ уже недоступен. Выберите другой пункт.')
            return redirect('main:cart')
        point_location = selected_point.get('location') or {}
        delivery_address = point_location.get('address') or selected_point.get('address', '')
        cdek_point_name = selected_point.get('name') or cdek_point_name
    elif not delivery_address or len(delivery_address) > 255:
        messages.error(request, 'Укажите адрес доставки.')
        return redirect('main:cart')
    total = sum((item.total_price() for item in items), 0)
    payment = None
    try:
        with transaction.atomic():
            order = Order.objects.create(
                user=request.user,
                total=total,
                payment_method=payment_method,
                status='pending' if is_online else 'confirmed',
                recipient_name=recipient_name,
                recipient_phone=recipient_phone,
                delivery_address=delivery_address,
                delivery_method=delivery_method,
                delivery_city=delivery_city if delivery_method == 'cdek' else '',
                cdek_city_code=cdek_city_code if delivery_method == 'cdek' else '',
                cdek_point_code=cdek_point_code if delivery_method == 'cdek' else '',
                cdek_point_name=cdek_point_name if delivery_method == 'cdek' else '',
            )
            OrderItem.objects.bulk_create([
                OrderItem(
                    order=order,
                    seller=i.product.user if i.product_id else None,
                    product_name=i.product_name,
                    unit_price=i.product_price,
                    quantity=i.quantity,
                )
                for i in items
            ])
            if is_online:
                return_url = request.build_absolute_uri(reverse('main:payment_return', args=(order.pk,)))
                payment = create_yookassa_payment(order, return_url)
                order.payment_id = payment.id
                order.save(update_fields=('payment_id',))
            CartItem.objects.filter(user=request.user).delete()
    except Exception:
        logger.exception('Unable to create checkout order/payment for user %s', request.user.pk)
        if is_online:
            messages.error(request, "\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u0441\u043e\u0437\u0434\u0430\u0442\u044c \u043f\u043b\u0430\u0442\u0451\u0436. \u041f\u0440\u043e\u0432\u0435\u0440\u044c\u0442\u0435 \u0442\u0435\u0441\u0442\u043e\u0432\u044b\u0435 \u043a\u043b\u044e\u0447\u0438 \u042eKassa \u0432 .env.")
            return redirect('main:cart')
        raise

    if is_online:
        return redirect(payment.confirmation.confirmation_url)
    return render(request, 'main/order_success.html', {'order': order})
#
