"""OpenAI 호출과 로그인 시도 횟수 제한"""
import hashlib
import ipaddress
import time

from django.conf import settings
from django.core.cache import cache

HOUR = 60 * 60
DAY = 24 * HOUR


def _client_ip(request):
    ip = request.META.get('REMOTE_ADDR', '')

    # 오른쪽 끝에서부터 신뢰하는 프록시 수만큼만 믿는다. 그보다 왼쪽 값은 위조할 수 있다.
    proxies = settings.TRUSTED_PROXY_COUNT
    if proxies > 0:
        forwarded = [v.strip() for v in request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')]
        if len(forwarded) >= proxies:
            ip = forwarded[-proxies]

    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return 'unknown'
    # IPv6는 한 사용자가 /64 대역 전체를 쓸 수 있으므로 대역 단위로 묶는다.
    if address.version == 6:
        return str(ipaddress.ip_network((address, 64), strict=False).network_address)
    return str(address)


def _key(name, window):
    return f'limit:{name}:{window}:{int(time.time()) // window}'


def _hit(name, limit, window):
    """횟수를 1 늘리고, 한도를 넘었으면 다시 시도할 수 있을 때까지 남은 초를 반환한다."""
    key = _key(name, window)
    cache.add(key, 0, timeout=window)
    if cache.incr(key) > limit:
        return window - int(time.time()) % window
    return 0


def check_ai_limit(request):
    """
    OpenAI 호출 직전에 부른다.
    호출해도 되면 0, 한도를 넘었으면 다시 시도할 수 있을 때까지 남은 초를 반환한다.
    """
    if request.user.is_authenticated:
        limits, client = settings.AI_RATE_LIMITS['user'], f'user:{request.user.pk}'
    else:
        limits, client = settings.AI_RATE_LIMITS['anonymous'], f'ip:{_client_ip(request)}'

    # 개인 한도에 걸린 요청이 전체 한도까지 소모하지 않도록 전체 한도는 마지막에 센다.
    return (
        _hit(client, limits['hour'], HOUR)
        or _hit(client, limits['day'], DAY)
        or _hit('global', settings.AI_GLOBAL_DAILY_LIMIT, DAY)
    )


def _login_keys(request, username):
    ip = _client_ip(request)
    # 대소문자만 바꿔 제한을 피하지 못하게 하고, 긴 입력이 캐시 키가 되지 않도록 해시한다.
    account = hashlib.sha256(username.strip().casefold().encode('utf-8', 'replace')).hexdigest()
    return f'login:{ip}:{account}', f'login-ip:{ip}'


def check_login_limit(request, username):
    """
    비밀번호를 확인하기 직전에 부른다. 동시에 여러 번 시도해도 한도를 넘지 못하도록 먼저 센다.
    시도해도 되면 0, 한도를 넘었으면 다시 시도할 수 있을 때까지 남은 초를 반환한다.
    """
    account_key, ip_key = _login_keys(request, username)
    window = settings.LOGIN_LIMIT_WINDOW
    return (
        _hit(account_key, settings.LOGIN_MAX_FAILURES, window)
        or _hit(ip_key, settings.LOGIN_MAX_FAILURES_PER_IP, window)
    )


def clear_login_limit(request, username):
    """로그인에 성공하면 계정의 실패 횟수를 지우고, IP 집계에서는 이번 시도만 뺀다."""
    account_key, ip_key = _login_keys(request, username)
    window = settings.LOGIN_LIMIT_WINDOW
    cache.delete(_key(account_key, window))
    try:
        cache.decr(_key(ip_key, window))
    except ValueError:
        pass  # 확인하는 사이에 집계 시간이 바뀐 경우
