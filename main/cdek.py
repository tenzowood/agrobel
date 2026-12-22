"""Small, server-side CDEK API v2 client used by checkout and seller shipments."""
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings


class CdekError(Exception):
    pass


_token = ''
_token_expires_at = 0


def is_configured():
    return bool(settings.CDEK_CLIENT_ID and settings.CDEK_CLIENT_SECRET)


def normalize_phone(value):
    digits = re.sub(r'\D', '', value or '')
    if len(digits) == 10:
        digits = '7' + digits
    elif len(digits) == 11 and digits.startswith('8'):
        digits = '7' + digits[1:]
    return f'+{digits}'


def _base_url():
    return settings.CDEK_API_URL.rstrip('/')


def _request(path, *, method='GET', data=None, authenticated=True, query=None, raw=False):
    global _token, _token_expires_at
    if not is_configured():
        raise CdekError('Интеграция СДЭК ещё не настроена.')

    if authenticated and (not _token or _token_expires_at <= time.time() + 30):
        token_data = urlencode({
            'grant_type': 'client_credentials',
            'client_id': settings.CDEK_CLIENT_ID,
            'client_secret': settings.CDEK_CLIENT_SECRET,
        }).encode()
        token_request = Request(
            f'{_base_url()}/oauth/token', data=token_data, method='POST',
            headers={'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'},
        )
        token_result = _send(token_request)
        _token = token_result.get('access_token', '')
        if not _token:
            raise CdekError('СДЭК не выдал токен авторизации. Проверьте API-логин и пароль.')
        _token_expires_at = time.time() + int(token_result.get('expires_in', 3600))

    url = f'{_base_url()}/{path.lstrip('/')}'
    if query:
        url = f'{url}?{urlencode(query, doseq=True)}'
    is_widget_call = path.lstrip('/').startswith(('deliverypoints', 'calculator/tarifflist'))
    headers = {
        'Accept': 'application/pdf, application/json' if raw else 'application/json',
        'X-App-Name': 'widget_pvz' if is_widget_call else 'AgroBel',
        'X-App-Version': '3.0.0' if is_widget_call else '1.0',
    }
    body = None
    if authenticated:
        headers['Authorization'] = f'Bearer {_token}'
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    try:
        req = Request(url, data=body, method=method, headers=headers)
        with urlopen(req, timeout=20) as response:
            content = response.read()
    except HTTPError as exc:
        try:
            detail = exc.read().decode('utf-8', errors='replace')
            payload = json.loads(detail)
            errors = payload.get('errors') or []
            detail = '; '.join(item.get('message', str(item)) for item in errors) or payload.get('message', detail)
        except (ValueError, AttributeError):
            detail = 'СДЭК вернул ошибку запроса.'
        raise CdekError(detail[:1000]) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise CdekError('Не удалось связаться с API СДЭК. Проверьте подключение и повторите попытку.') from exc
    if raw:
        return content
    try:
        return json.loads(content.decode('utf-8')) if content else {}
    except (ValueError, UnicodeDecodeError) as exc:
        raise CdekError('СДЭК вернул ответ в неожиданном формате.') from exc


def _send(request):
    try:
        with urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode('utf-8'))
    except HTTPError as exc:
        raise CdekError('СДЭК отклонил авторизацию. Проверьте API-логин и пароль.') from exc
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        raise CdekError('Не удалось авторизоваться в API СДЭК.') from exc


def find_cities(query):
    return _request('location/cities', query={
        'city': query,
        'country_codes': 'RU',
        'size': 10,
        'page': 0,
    })


def delivery_points(city_code):
    return _request('deliverypoints', query={
        'city_code': city_code,
        'type': 'PVZ',
        'is_handout': 'true',
        'size': 100,
    })


def widget_request(action, values):
    """Proxy the read-only requests used by the official CDEK pickup-point widget."""
    params = {key: value for key, value in values.items() if key != 'action' and value not in ('', None)}
    if action == 'offices':
        return _request('deliverypoints', query=params)
    if action == 'byCoordinate':
        return _request('deliverypoints/byPolygons', query=params)
    if action == 'calculate':
        return _request('calculator/tarifflist', method='POST', data=params)
    raise CdekError('Неизвестный запрос виджета СДЭК.')


def order_info(order_uuid):
    return _request(f'orders/{order_uuid}')


def city_code_for_name(city_name):
    results = find_cities(city_name)
    if not isinstance(results, list):
        raise CdekError('Не удалось определить город отправления.')
    matches = [city for city in results if city.get('city', '').casefold() == city_name.casefold()]
    if not matches:
        raise CdekError(f'Город отправления «{city_name}» не найден в справочнике СДЭК.')
    if len(matches) > 1:
        ru_matches = [city for city in matches if city.get('country_code') == 'RU']
        matches = ru_matches or matches
    return matches[0].get('code')


def create_order(*, external_number, sender_city_code, sender_name, sender_phone,
                 recipient_name, recipient_phone, destination_city_code,
                 delivery_point, package, items):
    payload = {
        'type': 1,
        'number': external_number,
        'tariff_code': 136,
        'sender': {'name': sender_name, 'phones': [{'number': sender_phone}]},
        'recipient': {'name': recipient_name, 'phones': [{'number': recipient_phone}]},
        'from_location': {'code': int(sender_city_code)},
        'to_location': {'code': int(destination_city_code)},
        'delivery_point': delivery_point,
        'packages': [{
            'number': '1',
            'weight': package['weight'],
            'length': package['length'],
            'width': package['width'],
            'height': package['height'],
            'items': items,
        }],
    }
    result = _request('orders', method='POST', data=payload)
    return result.get('entity', {}), result


def create_barcode_job(order_uuid):
    return _request('print/barcodes', method='POST', data={
        'orders': [{'order_uuid': order_uuid}],
        'copy_count': 1,
        'format': 'A6',
        'lang': 'RUS',
    })


def download_barcode(print_uuid):
    return _request(f'print/barcodes/{print_uuid}.pdf', raw=True)
