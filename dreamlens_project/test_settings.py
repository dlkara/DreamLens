"""
테스트 전용 설정: python manage.py test --settings=dreamlens_project.test_settings

MySQL이나 .env 없이 메모리 SQLite에서 실행한다.
"""
import os

# 개발자의 .env 값이 테스트 결과에 영향을 주지 않도록 고정한다.
os.environ.update({
    'DJANGO_SECRET_KEY': 'test-only-key',
    'DJANGO_HTTPS': 'False',
    'DJANGO_ALLOWED_HOSTS': '',
    'TRUSTED_PROXY_COUNT': '0',
})

from .settings import *  # noqa: E402,F401,F403

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    }
}

# collectstatic 없이 실행할 수 있도록 기본 정적 파일 저장소를 사용한다.
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}

# 테스트 속도를 위해 빠른 해시를 사용한다. 운영 환경에서는 절대 사용하지 않는다.
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
