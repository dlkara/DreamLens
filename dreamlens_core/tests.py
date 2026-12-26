import json
import os
import subprocess
import sys
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.core.cache import cache
from django.core.management import call_command
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import views
from .rate_limits import _client_ip
from .models import Diary, DreamType, Emotion, Interpretation, User

ANSWER = "[분류시작]분류[해몽시작]해몽 결과[키워드추출]돈, 집, 물[요약시작]요약"


class DiaryAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user('owner', password='pw', nickname='o')
        cls.other = User.objects.create_user('other', password='pw', nickname='x')
        cls.emotion = Emotion.objects.create(icon='😀', name='기쁨')
        cls.dream_type = DreamType.objects.get(type='good')
        cls.interpretation = Interpretation.objects.create(
            user=cls.owner, input_text='비밀 꿈', result='비밀 해몽', keywords='a, b', summary='s',
        )
        cls.diary = Diary.objects.create(
            user=cls.owner, interpretation=cls.interpretation,
            emotion=cls.emotion, dream_type=cls.dream_type,
        )

    def login(self, user):
        self.client.force_login(user, backend='dreamlens_core.backends.RateLimitedModelBackend')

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
        self.time = mock.patch('dreamlens_core.rate_limits.time.time', return_value=1_800_000_000).start()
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
        self.client.force_login(user, backend='dreamlens_core.backends.RateLimitedModelBackend')
        codes = [self.combine('용', REMOTE_ADDR=f'203.0.113.{n}').status_code for n in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])

    @override_settings(AI_GLOBAL_DAILY_LIMIT=2)
    def test_global_limit_covers_all_clients(self):
        codes = [self.combine('용', REMOTE_ADDR=f'203.0.113.{n}').status_code for n in range(3)]
        self.assertEqual(codes, [200, 200, 429])


PASSWORD = 'dream-Pass-91'


class ScriptInjectionTests(TestCase):
    payload = '</script><script>alert(1)</script>'

    def setUp(self):
        user = User.objects.create_user('writer', password='pw', nickname='w')
        interpretation = Interpretation.objects.create(
            user=user, input_text='</script><b>', result='r', keywords=self.payload,
        )
        Diary.objects.create(
            user=user, interpretation=interpretation,
            emotion=Emotion.objects.create(icon='😀', name=self.payload),
            dream_type=DreamType.objects.get(type='good'),
        )
        self.client.force_login(user, backend='dreamlens_core.backends.RateLimitedModelBackend')
        self.month = timezone.localdate().strftime('%Y%m')

    def test_report_escapes_keywords_and_emotions(self):
        response = self.client.get(reverse('report', args=[self.month]))
        self.assertNotContains(response, self.payload)
        self.assertContains(response, 'id="keywordsData"')

    def test_diary_list_escapes_dream_text(self):
        response = self.client.get(reverse('diary_list', args=[self.month]))
        self.assertNotContains(response, '</script><b>')
        self.assertContains(response, 'id="entriesByDayData"')

    def test_share_text_is_not_embedded_in_script(self):
        cache.clear()
        answer = '[분류시작]a[해몽시작]첫 줄\n둘째 줄\\[키워드추출];alert(1)//[요약시작]c'
        index = mock.Mock()
        index.search.return_value = ([[0.0]], [[0]])
        with (
            mock.patch.object(views, 'faiss_index', index),
            mock.patch.object(views, 'metadata', [{}]),
            mock.patch.object(views, 'get_embedding'),
            mock.patch.object(views, 'generate_llm_response', return_value=answer),
        ):
            response = self.client.post(reverse('dream_interpreter'), {'input_text': '꿈'})
        self.assertNotContains(response, "'첫 줄")
        self.assertContains(response, r'"\uccab \uc904\n\ub458\uc9f8 \uc904\\"')


class RegisterTests(TestCase):
    def register(self, **changes):
        data = {'username': 'dreamer', 'password': PASSWORD, 'password2': PASSWORD, 'nickname': '닉', **changes}
        return self.client.post(reverse('register_user'), data)

    def test_valid_registration(self):
        response = self.register(birth='2000-01-02', gender='여자')
        self.assertRedirects(response, reverse('login'))
        user = User.objects.get(username='dreamer')
        self.assertTrue(user.check_password(PASSWORD))
        self.assertEqual((user.nickname, str(user.birth), user.gender), ('닉', '2000-01-02', '여자'))

    def test_invalid_input_creates_no_account(self):
        User.objects.create_user('taken', password=PASSWORD, nickname='t')
        cases = {
            'password': [{'password': p, 'password2': p} for p in ('1', '12345678', 'password', 'dreamer1')],
            'password2': [{'password2': 'different'}],
            'username': [{'username': u} for u in ('abc', 'bad <x>', 'taken', '')],
            'nickname': [{'nickname': ''}, {'nickname': 'n' * 51}],
            'birth': [{'birth': 'xx'}],
            'gender': [{'gender': '<b>'}],
        }
        for field, changes_list in cases.items():
            for changes in changes_list:
                with self.subTest(changes=changes):
                    response = self.register(**changes)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(field, response.context['form'].errors)
        self.assertEqual(User.objects.count(), 1)

    def test_login_after_registration_goes_to_main(self):
        referer = 'http://testserver' + reverse('register_user')
        response = self.client.get(reverse('login'), HTTP_REFERER=referer)
        self.assertEqual(response.context['next'], reverse('index'))


class MyPageTests(TestCase):
    new = 'other-Pass-82'

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user('member', password=PASSWORD, nickname='전')
        self.login()

    def login(self):
        self.client.force_login(self.user, backend='dreamlens_core.backends.RateLimitedModelBackend')

    def save(self, **data):
        response = self.client.post(reverse('mypage'), {'nickname': '후', **data})
        self.user.refresh_from_db()
        return response

    def test_profile_can_change_without_password(self):
        self.assertRedirects(self.save(birth='2000-01-02'), reverse('mypage'))
        self.assertEqual((self.user.nickname, str(self.user.birth)), ('후', '2000-01-02'))
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_password_change_needs_current_password(self):
        for current in ('', 'wrong'):
            with self.subTest(current=current):
                response = self.save(current_password=current, password=self.new, password2=self.new)
                self.assertIn('current_password', response.context['form'].errors)
                self.assertTrue(self.user.check_password(PASSWORD))
                self.assertEqual(self.user.nickname, '전')

    def test_weak_or_mismatched_password_is_rejected(self):
        for field, a, b in (('password', '1', '1'), ('password2', self.new, 'x'), ('password2', '', 'x')):
            with self.subTest(a=a, b=b):
                response = self.save(current_password=PASSWORD, password=a, password2=b)
                self.assertIn(field, response.context['form'].errors)
                self.assertTrue(self.user.check_password(PASSWORD))

    def test_password_change_keeps_only_current_session(self):
        other = self.client_class()
        other.force_login(self.user, backend='dreamlens_core.backends.RateLimitedModelBackend')
        response = self.save(current_password=PASSWORD, password=self.new, password2=self.new)
        self.assertRedirects(response, reverse('mypage'))
        self.assertTrue(self.user.check_password(self.new))
        self.assertEqual(other.get(reverse('mypage')).status_code, 302)

    def test_social_user_can_set_first_password(self):
        self.user.set_unusable_password()
        self.user.save()
        self.login()
        self.assertNotContains(self.client.get(reverse('mypage')), 'current_password')
        self.save(password=self.new, password2=self.new)
        self.assertTrue(self.user.check_password(self.new))

    @override_settings(LOGIN_MAX_FAILURES=2)
    def test_current_password_guessing_is_limited(self):
        for _ in range(2):
            self.save(current_password='wrong', password=self.new, password2=self.new)
        response = self.save(current_password=PASSWORD, password=self.new, password2=self.new)
        self.assertContains(response, '여러 번 틀렸습니다')
        self.assertTrue(self.user.check_password(PASSWORD))


@override_settings(LOGIN_MAX_FAILURES=3, LOGIN_MAX_FAILURES_PER_IP=5)
class LoginTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser('admin1', password=PASSWORD, nickname='a')

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.time = mock.patch('dreamlens_core.rate_limits.time.time', return_value=1_800_000_000).start()
        self.addCleanup(mock.patch.stopall)

    def login(self, username='admin1', password='wrong', url='login', **extra):
        return self.client.post(reverse(url), {'username': username, 'password': password}, **extra)

    def test_repeated_failures_are_blocked_until_window_ends(self):
        self.assertEqual([self.login().status_code for _ in range(4)], [200, 200, 200, 429])
        response = self.login(password=PASSWORD)
        self.assertContains(response, '로그인 시도가 너무 많습니다', status_code=429)
        self.assertGreater(int(response['Retry-After']), 0)
        self.time.return_value += settings.LOGIN_LIMIT_WINDOW
        self.assertEqual(self.login(password=PASSWORD).status_code, 302)

    def test_other_ip_can_still_log_in(self):
        for _ in range(4):
            self.login()
        self.assertEqual(self.login(password=PASSWORD, REMOTE_ADDR='203.0.113.9').status_code, 302)

    def test_username_case_does_not_bypass_limit(self):
        codes = [self.login(username=u).status_code for u in ('admin1', 'ADMIN1', 'Admin1', 'aDMIN1')]
        self.assertEqual(codes[-1], 429)

    def test_many_accounts_from_one_ip_are_blocked(self):
        codes = [self.login(username=f'user{n}').status_code for n in range(6)]
        self.assertEqual(codes, [200] * 5 + [429])

    def test_success_does_not_count_as_failure(self):
        for _ in range(8):
            self.assertEqual(self.login(password=PASSWORD).status_code, 302)
        for _ in range(2):
            self.login()
        self.login(password=PASSWORD)
        self.assertEqual([self.login().status_code for _ in range(2)], [200, 200])

    def test_admin_login_is_limited_too(self):
        for _ in range(3):
            self.login(url='admin:login')
        self.assertEqual(self.login(password=PASSWORD, url='admin:login').status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_logout_needs_post(self):
        self.login(password=PASSWORD)
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)
        self.assertIn('_auth_user_id', self.client.session)
        self.assertRedirects(self.client.post(reverse('logout')), '/')
        self.assertNotIn('_auth_user_id', self.client.session)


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


@override_settings(
    SOCIAL_AUTH_GOOGLE_OAUTH2_KEY='google-id', SOCIAL_AUTH_GOOGLE_OAUTH2_SECRET='s',
    SOCIAL_AUTH_KAKAO_KEY='kakao-id', SOCIAL_AUTH_NAVER_KEY='naver-id', SOCIAL_AUTH_NAVER_SECRET='s',
)
class SocialLoginTests(TestCase):
    """제공자 서버의 응답만 가짜로 바꾸고 로그인 시작부터 완료까지 확인한다."""
    profiles = {
        'google-oauth2': ('google.GoogleOAuth2', 'google-id', {
            'sub': '1', 'email': 'g@example.com', 'email_verified': True, 'name': 'G User',
        }),
        'kakao': ('kakao.KakaoOAuth2', 'kakao-id', {'id': 2, 'properties': {'nickname': '카카오'}}),
        'naver': ('naver.NaverOAuth2', 'naver-id', {'id': '3', 'email': 'n@example.com', 'username': '네이버'}),
    }

    def test_login_flow(self):
        for name, (path, client_id, profile) in self.profiles.items():
            with self.subTest(name=name):
                client = self.client_class()
                response = client.post(reverse('social:begin', args=[name]), {'next': reverse('mypage')})
                self.assertEqual(response.status_code, 302)
                query = parse_qs(urlsplit(response['Location']).query)
                self.assertEqual(query['client_id'], [client_id])
                state = query.get('state') or parse_qs(urlsplit(query['redirect_uri'][0]).query)['redirect_state']

                backend = f'social_core.backends.{path}'
                token = {'access_token': 'token', 'token_type': 'bearer'}
                with (
                    mock.patch(f'{backend}.request_access_token', return_value=token),
                    mock.patch(f'{backend}.user_data', return_value=profile),
                ):
                    response = client.get(
                        reverse('social:complete', args=[name]),
                        {'code': 'c', 'state': state[0], 'redirect_state': state[0]},
                    )
                self.assertRedirects(response, reverse('mypage'))
        self.assertEqual(User.objects.count(), 3)

    def test_login_page_starts_social_login_with_post(self):
        self.assertEqual(self.client.get(reverse('social:begin', args=['naver'])).status_code, 405)
        response = self.client.get(reverse('login'))
        for name in self.profiles:
            self.assertContains(response, f'formaction="{reverse("social:begin", args=[name])}"')


class MigrationTests(TestCase):
    def test_models_and_migrations_match(self):
        call_command('makemigrations', check=True, dry_run=True, verbosity=0)

    def test_default_choices_exist_after_migrate(self):
        self.assertEqual(set(DreamType.objects.values_list('type', flat=True)), {'good', 'bad', 'normal'})
        self.assertEqual(Emotion.objects.count(), 8)


class DiaryListColorTests(TestCase):
    def test_color_follows_dream_type(self):
        user = User.objects.create_user('u', password='pw', nickname='u')
        self.client.force_login(user, backend='dreamlens_core.backends.RateLimitedModelBackend')
        url = reverse('diary_list', args=[timezone.localdate().strftime('%Y%m')])
        for name in ('good', 'bad', 'normal'):
            with self.subTest(name=name):
                Diary.objects.all().delete()
                Diary.objects.create(user=user, dream_type=DreamType.objects.get(type=name))
                cells = [c for week in self.client.get(url).context['month_days'] for c in week]
                colors = [k for c in cells for k in ('good', 'bad', 'normal') if c[f'is_{k}']]
                self.assertEqual(colors, [name])


class NotFoundTests(SimpleTestCase):
    def test_missing_static_file_returns_404(self):
        self.assertEqual(self.client.get('/static/none.css').status_code, 404)


class SettingsTests(SimpleTestCase):
    def load(self, **env):
        """새 프로세스에서 settings를 불러온다. .env 파일의 값은 읽지 않게 한다."""
        code = (
            "import dotenv; dotenv.load_dotenv = lambda *a, **k: None\n"
            "import json; from dreamlens_project import settings as s; "
            "print(json.dumps({k: getattr(s, k) for k in dir(s) if k.isupper()}, default=str))"
        )
        ignored = ('DJANGO_', 'TRUSTED_PROXY_COUNT', 'NAVER_')
        base = {k: v for k, v in os.environ.items() if not k.startswith(ignored)}
        return subprocess.run(
            [sys.executable, '-c', code], cwd=settings.BASE_DIR,
            env={**base, 'PYTHONUTF8': '1', **env}, capture_output=True, encoding='utf-8',
        )

    def test_secret_key_is_required(self):
        result = self.load()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('DJANGO_SECRET_KEY', result.stderr)

    def test_debug_is_off_unless_enabled(self):
        for value, expected in (('', False), ('False', False), ('True', True)):
            with self.subTest(value=value):
                self.assertIs(self.values(DJANGO_DEBUG=value)['DEBUG'], expected)

    def values(self, **env):
        result = self.load(DJANGO_SECRET_KEY='x', **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_https_is_on_by_default_in_production(self):
        values = self.values()
        for name in ('SECURE_SSL_REDIRECT', 'SESSION_COOKIE_SECURE', 'CSRF_COOKIE_SECURE'):
            self.assertIs(values[name], True)
        self.assertGreater(values['SECURE_HSTS_SECONDS'], 0)
        # 프록시가 없으면 위조할 수 있는 헤더를 믿지 않는다.
        self.assertNotIn('SECURE_PROXY_SSL_HEADER', values)

    def test_https_can_be_turned_off(self):
        for env in ({'DJANGO_DEBUG': 'True'}, {'DJANGO_HTTPS': 'False'}):
            with self.subTest(env=env):
                values = self.values(**env)
                self.assertIs(values['SECURE_SSL_REDIRECT'], False)
                self.assertEqual(values['SECURE_HSTS_SECONDS'], 0)

    def test_deploy_values_come_from_environment(self):
        values = self.values(
            DJANGO_ALLOWED_HOSTS='a.example, b.example', TRUSTED_PROXY_COUNT='1', NAVER_CLIENT_ID='naver-id',
        )
        self.assertEqual(values['ALLOWED_HOSTS'], ['a.example', 'b.example'])
        self.assertEqual(values['SECURE_PROXY_SSL_HEADER'], ['HTTP_X_FORWARDED_PROTO', 'https'])
        self.assertEqual(values['SOCIAL_AUTH_NAVER_KEY'], 'naver-id')
