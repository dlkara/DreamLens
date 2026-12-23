import os
import subprocess
import sys
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from . import views
from .ai_limits import _client_ip
from .models import Diary, DreamType, Emotion, Interpretation, User

ANSWER = "[분류시작]분류[해몽시작]해몽 결과[키워드추출]돈, 집, 물[요약시작]요약"


class DiaryAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user('owner', password='pw', nickname='o')
        cls.other = User.objects.create_user('other', password='pw', nickname='x')
        cls.emotion = Emotion.objects.create(icon='😀', name='기쁨')
        cls.dream_type = DreamType.objects.create(type='good')
        cls.interpretation = Interpretation.objects.create(
            user=cls.owner, input_text='비밀 꿈', result='비밀 해몽', keywords='a, b', summary='s',
        )
        cls.diary = Diary.objects.create(
            user=cls.owner, interpretation=cls.interpretation,
            emotion=cls.emotion, dream_type=cls.dream_type,
        )

    def login(self, user):
        self.client.force_login(user, backend='django.contrib.auth.backends.ModelBackend')

    def write_data(self, **changes):
        return {
            'interpret_pk': self.interpretation.pk, 'date': '2026-01-01',
            'dream_type': self.dream_type.pk, 'emotion': self.emotion.pk, **changes,
        }

    def test_anonymous_cannot_delete(self):
        response = self.client.post(reverse('diary_delete'), {'pk': self.diary.pk})
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('diary_delete')}")
        self.assertTrue(Diary.objects.filter(pk=self.diary.pk).exists())

    def test_other_user_cannot_delete(self):
        self.login(self.other)
        response = self.client.post(reverse('diary_delete'), {'pk': self.diary.pk})
        self.assertContains(response, '삭제 실패')
        self.assertTrue(Diary.objects.filter(pk=self.diary.pk).exists())

    def test_owner_can_delete(self):
        self.login(self.owner)
        response = self.client.post(reverse('diary_delete'), {'pk': self.diary.pk})
        self.assertContains(response, '삭제 성공')
        self.assertFalse(Diary.objects.filter(pk=self.diary.pk).exists())

    def test_delete_handles_bad_requests(self):
        self.login(self.owner)
        self.assertEqual(self.client.get(reverse('diary_delete')).status_code, 200)
        for data in ({}, {'pk': ''}, {'pk': 'abc'}):
            with self.subTest(data=data):
                self.assertContains(self.client.post(reverse('diary_delete'), data), '삭제 실패')
        self.assertTrue(Diary.objects.filter(pk=self.diary.pk).exists())

    def test_other_user_cannot_read_interpretation(self):
        self.login(self.other)
        response = self.client.post(reverse('diary_write'), {'interpret_pk': self.interpretation.pk})
        self.assertNotContains(response, '비밀', status_code=404)

    def test_other_user_cannot_attach_interpretation(self):
        self.login(self.other)
        response = self.client.post(reverse('diary_writeOk'), self.write_data())
        self.assertEqual(response.status_code, 404)
        self.assertFalse(Diary.objects.filter(user=self.other).exists())

    def test_anonymous_cannot_write(self):
        for name in ('diary_write', 'diary_writeOk'):
            with self.subTest(name=name):
                response = self.client.post(reverse(name), self.write_data())
                self.assertRedirects(response, f"{reverse('login')}?next={reverse(name)}")
        self.assertEqual(Diary.objects.count(), 1)

    def test_owner_can_write(self):
        self.login(self.owner)
        response = self.client.post(reverse('diary_write'), {'interpret_pk': self.interpretation.pk})
        self.assertContains(response, '비밀 해몽')
        response = self.client.post(reverse('diary_writeOk'), self.write_data())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Diary.objects.filter(interpretation=self.interpretation).count(), 2)

    def test_write_handles_bad_requests(self):
        self.login(self.owner)
        self.assertEqual(self.client.get(reverse('diary_writeOk')).status_code, 200)
        for pk in ('', 'abc', '999999'):
            with self.subTest(pk=pk):
                response = self.client.post(reverse('diary_writeOk'), self.write_data(interpret_pk=pk))
                self.assertEqual(response.status_code, 404)
        # 입력 오류가 있으면 저장하지 않고 작성 화면을 다시 보여준다.
        response = self.client.post(reverse('diary_writeOk'), self.write_data(emotion=''))
        self.assertTemplateUsed(response, 'diary-write.html')
        self.assertTrue(response.context['form'].errors)
        self.assertEqual(Diary.objects.count(), 1)


@override_settings(
    AI_DREAM_MAX_LENGTH=20,
    AI_KEYWORD_MAX_LENGTH=5,
    AI_RATE_LIMITS={'anonymous': {'hour': 2, 'day': 3}, 'user': {'hour': 3, 'day': 10}},
    AI_GLOBAL_DAILY_LIMIT=100,
)
class AiLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

        # 시간 경계에서 테스트가 흔들리지 않도록 시각을 고정한다.
        self.time = mock.patch('dreamlens_core.ai_limits.time.time', return_value=1_800_000_000).start()
        self.openai = mock.patch.object(views, 'openai').start()
        index = mock.Mock()
        index.search.return_value = ([[0.0]], [[0]])
        mock.patch.object(views, 'faiss_index', index).start()
        mock.patch.object(views, 'metadata', [{'꿈': '꿈', '해몽': '해몽'}]).start()
        self.addCleanup(mock.patch.stopall)

        self.chat = self.openai.chat.completions.create
        self.chat.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=ANSWER))]
        )
        self.embed = self.openai.embeddings.create
        self.embed.return_value = SimpleNamespace(data=[SimpleNamespace(embedding=[0.0])])

    def interpret(self, text='꿈', **extra):
        return self.client.post(reverse('dream_interpreter'), {'input_text': text}, **extra)

    def combine(self, *keywords, **extra):
        data = {f'kw{i}': k for i, k in enumerate(keywords, 1)}
        return self.client.post(reverse('dream_combiner'), data, **extra)

    def test_normal_requests_work(self):
        self.assertContains(self.interpret('가' * 20), '해몽 결과')
        self.assertContains(self.combine('돼지', '용'), '해몽 결과')
        for call in self.chat.call_args_list:
            self.assertEqual(call.kwargs['max_tokens'], settings.AI_MAX_OUTPUT_TOKENS)

    def test_too_long_input_never_reaches_openai(self):
        self.assertContains(self.interpret('가' * 21), '20자 이내', status_code=400)
        self.assertNotIn('saved_dream', self.client.session)
        self.assertContains(self.combine('용', '가' * 6), '5자 이내', status_code=400)
        self.embed.assert_not_called()
        self.chat.assert_not_called()

    def test_line_break_counts_as_one_character(self):
        self.assertEqual(self.interpret('가' * 10 + '\r\n' + '나' * 9).status_code, 200)

    def test_missing_input_does_not_use_quota(self):
        for _ in range(5):
            response = self.client.post(reverse('dream_interpreter'), {})
            self.assertContains(response, '꿈 내용을 입력해주세요')
        self.assertEqual(self.interpret().status_code, 200)

    def test_anonymous_limit_is_shared_by_both_features(self):
        self.interpret()
        self.combine('용')
        calls = self.chat.call_count
        for response in (self.interpret(), self.combine('용')):
            self.assertContains(response, '이용 한도를 초과', status_code=429)
            self.assertGreater(int(response['Retry-After']), 0)
        self.assertEqual(self.chat.call_count, calls)
        self.assertEqual(self.embed.call_count, 1)

    def test_clearing_cookies_does_not_reset_limit(self):
        for _ in range(2):
            self.combine('용')
        self.client.cookies.clear()
        self.assertEqual(self.combine('용').status_code, 429)
        self.assertEqual(self.combine('용', REMOTE_ADDR='203.0.113.9').status_code, 200)

    def test_hourly_limit_resets_but_daily_limit_remains(self):
        for _ in range(2):
            self.combine('용')
        self.assertEqual(self.combine('용').status_code, 429)
        self.time.return_value += 3600
        self.assertEqual(self.combine('용').status_code, 200)
        self.assertEqual(self.combine('용').status_code, 429)

    def test_logged_in_user_is_limited_across_ips(self):
        user = User.objects.create_user('u', password='pw', nickname='u')
        self.client.force_login(user, backend='django.contrib.auth.backends.ModelBackend')
        codes = [self.combine('용', REMOTE_ADDR=f'203.0.113.{n}').status_code for n in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])

    @override_settings(AI_GLOBAL_DAILY_LIMIT=2)
    def test_global_limit_covers_all_clients(self):
        codes = [self.combine('용', REMOTE_ADDR=f'203.0.113.{n}').status_code for n in range(3)]
        self.assertEqual(codes, [200, 200, 429])


class ClientIpTests(SimpleTestCase):
    def ip(self, remote, forwarded=None):
        extra = {'HTTP_X_FORWARDED_FOR': forwarded} if forwarded else {}
        return _client_ip(RequestFactory().get('/', REMOTE_ADDR=remote, **extra))

    @override_settings(TRUSTED_PROXY_COUNT=0)
    def test_forwarded_header_is_ignored_by_default(self):
        self.assertEqual(self.ip('203.0.113.1', '1.2.3.4'), '203.0.113.1')

    @override_settings(TRUSTED_PROXY_COUNT=1)
    def test_only_value_added_by_trusted_proxy_is_used(self):
        self.assertEqual(self.ip('10.0.0.1', '1.2.3.4, 203.0.113.1'), '203.0.113.1')

    @override_settings(TRUSTED_PROXY_COUNT=0)
    def test_ipv6_is_grouped_by_64(self):
        self.assertEqual(self.ip('2001:db8::1'), self.ip('2001:db8::ffff'))


class NotFoundTests(SimpleTestCase):
    def test_missing_static_file_returns_404(self):
        self.assertEqual(self.client.get('/static/none.css').status_code, 404)


class SettingsTests(SimpleTestCase):
    def load(self, **env):
        """새 프로세스에서 settings를 불러온다. .env 파일의 값은 읽지 않게 한다."""
        code = (
            "import dotenv; dotenv.load_dotenv = lambda *a, **k: None\n"
            "from dreamlens_project import settings; print(settings.DEBUG)"
        )
        base = {k: v for k, v in os.environ.items() if not k.startswith('DJANGO_')}
        return subprocess.run(
            [sys.executable, '-c', code], cwd=settings.BASE_DIR,
            env={**base, 'PYTHONUTF8': '1', **env}, capture_output=True, encoding='utf-8',
        )

    def test_secret_key_is_required(self):
        result = self.load()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('DJANGO_SECRET_KEY', result.stderr)

    def test_debug_is_off_unless_enabled(self):
        for value, expected in ((None, 'False'), ('False', 'False'), ('True', 'True')):
            with self.subTest(value=value):
                env = {} if value is None else {'DJANGO_DEBUG': value}
                self.assertEqual(self.load(DJANGO_SECRET_KEY='x', **env).stdout.strip(), expected)
