from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import PermissionDenied

from .rate_limits import check_login_limit, clear_login_limit


class RateLimitedModelBackend(ModelBackend):
    """
    비밀번호 로그인 시도 횟수를 제한한다.
    로그인 화면뿐 아니라 관리자 로그인에도 똑같이 적용되도록 인증 백엔드에서 처리한다.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if request is None or username is None or password is None:
            return super().authenticate(request, username=username, password=password, **kwargs)

        retry_after = check_login_limit(request, username)
        if retry_after:
            request.login_retry_after = retry_after  # 화면에서 안내 문구를 고를 때 사용
            raise PermissionDenied

        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user is not None:
            clear_login_limit(request, username)
        return user
