"""
테스트 전용 설정: python manage.py test --settings=dreamlens_project.test_settings

MySQL이나 .env 없이 메모리 SQLite에서 실행한다.
"""
import os

os.environ['DJANGO_SECRET_KEY'] = 'test-only-key'

from .settings import *  # noqa: E402,F401,F403

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    }
}

# 현재 마이그레이션에 Diary 등 일부 모델이 빠져 있어 모델 정의로 테이블을 만든다.
# 마이그레이션을 복구하면 이 설정은 제거한다.
MIGRATION_MODULES = {'dreamlens_core': None}

# 테스트 속도를 위해 빠른 해시를 사용한다. 운영 환경에서는 절대 사용하지 않는다.
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
