"""Small cache-backed request throttles for public and third-party-facing views."""
from functools import wraps
from hashlib import sha256

from django.core.cache import cache
from django.http import HttpResponse


def rate_limit(scope, *, limit, window):
    """Allow a bounded number of requests per client IP and scope per time window.

    The configured database cache is shared by workers using the same database.
    """
    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.user.is_authenticated:
                identity = f'user:{request.user.pk}'
            else:
                identity = f'ip:{request.META.get("REMOTE_ADDR", "unknown")}'
            digest = sha256(identity.encode('utf-8')).hexdigest()[:32]
            key = f'request-throttle:{scope}:{digest}'
            requests = cache.get(key, 0)
            if requests >= limit:
                response = HttpResponse('Too many requests. Please try again later.', status=429)
                response['Retry-After'] = str(window)
                return response
            if not cache.add(key, 1, timeout=window):
                try:
                    cache.incr(key)
                except ValueError:
                    cache.set(key, 1, timeout=window)
            return view(request, *args, **kwargs)
        return wrapped
    return decorate
