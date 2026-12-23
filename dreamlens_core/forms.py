from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from .models import Diary, DreamType, Emotion
from django.utils import timezone

class DreamForm(forms.Form):
    dream = forms.CharField(
        label="꿈 내용을 입력하세요",
        widget=forms.Textarea(attrs={"rows": 5, "placeholder": "예: 나는 강아지를 업고 있었어"})
    )

User = get_user_model()

GENDER_CHOICES = [('', '선택 안 함'), ('남자', '남자'), ('여자', '여자'), ('기타', '기타')]


def password_field(placeholder, autocomplete, **kwargs):
    return forms.CharField(
        strip=False,
        max_length=128,
        widget=forms.PasswordInput(attrs={
            'class': 'form-input', 'placeholder': placeholder, 'autocomplete': autocomplete,
        }),
        **kwargs,
    )


class ProfileForm(forms.ModelForm):
    """회원가입과 마이페이지가 함께 쓰는 입력 항목"""
    birth = forms.DateField(
        required=False,
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-input'}, format='%Y-%m-%d'),
        error_messages={'invalid': "생년월일 형식이 올바르지 않습니다 (예: 2000-01-01)"},
    )
    gender = forms.ChoiceField(
        required=False,
        choices=GENDER_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = User
        fields = ['nickname', 'birth', 'gender']
        widgets = {
            'nickname': forms.TextInput(attrs={
                'class': 'form-input', 'placeholder': '닉네임을 입력하세요',
            }),
        }

    def __init__(self, *args, **kwargs):
        # 템플릿의 label과 JavaScript가 필드 이름을 그대로 id로 사용한다.
        kwargs.setdefault('auto_id', '%s')
        super().__init__(*args, **kwargs)

    def check_new_password(self, cleaned_data, user):
        password = cleaned_data.get('password')
        password2 = cleaned_data.get('password2')
        if password != password2:
            # 자체 오류(빈 값 등)가 이미 있으면 중복해서 표시하지 않는다.
            if 'password' not in self.errors and 'password2' not in self.errors:
                self.add_error('password2', "비밀번호가 일치하지 않습니다")
        elif password:
            try:
                validate_password(password, user)
            except forms.ValidationError as error:
                self.add_error('password', error)

    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data.get('password'):
            user.set_password(self.cleaned_data['password'])
        if commit:
            user.save()
        return user


class RegisterForm(ProfileForm):
    password = password_field('비밀번호를 입력하세요 (8자 이상)', 'new-password')
    password2 = password_field('비밀번호를 다시 입력하세요', 'new-password')

    class Meta(ProfileForm.Meta):
        fields = ['username', *ProfileForm.Meta.fields]
        widgets = {
            **ProfileForm.Meta.widgets,
            'username': forms.TextInput(attrs={
                'class': 'form-input', 'placeholder': '아이디 (4자 이상)',
                'minlength': 4, 'autocomplete': 'username',
            }),
        }
        error_messages = {'username': {'unique': "이미 사용 중인 아이디입니다"}}

    def clean_username(self):
        username = self.cleaned_data['username']
        if len(username) < 4:
            raise forms.ValidationError("아이디는 4자 이상이어야 합니다")
        return username

    def clean(self):
        cleaned_data = super().clean()
        self.check_new_password(cleaned_data, User(username=cleaned_data.get('username', '')))
        return cleaned_data


class MyPageForm(ProfileForm):
    current_password = password_field('현재 비밀번호를 입력하세요', 'current-password', required=False)
    password = password_field('새 비밀번호를 입력하세요 (8자 이상)', 'new-password', required=False)
    password2 = password_field('새 비밀번호를 다시 입력하세요', 'new-password', required=False)

    def __init__(self, *args, request, **kwargs):
        super().__init__(*args, **kwargs)
        self.request = request
        # 소셜 로그인으로만 가입한 사용자는 현재 비밀번호가 없다.
        if not self.instance.has_usable_password():
            del self.fields['current_password']

    def clean(self):
        cleaned_data = super().clean()
        if not (cleaned_data.get('password') or cleaned_data.get('password2')):
            return cleaned_data

        self.check_new_password(cleaned_data, self.instance)
        if 'current_password' in self.fields and not self.errors:
            # 로그인과 같은 시도 제한이 적용되도록 authenticate로 확인한다.
            user = authenticate(
                self.request,
                username=self.instance.get_username(),
                password=cleaned_data.get('current_password'),
            )
            if user is None:
                if getattr(self.request, 'login_retry_after', 0):
                    message = "비밀번호를 여러 번 틀렸습니다. 잠시 후 다시 시도해주세요."
                else:
                    message = "현재 비밀번호가 올바르지 않습니다"
                self.add_error('current_password', message)
        return cleaned_data


# ------------------------------------------
# dreamtype, emotion select 만들기
# ------------------------------------------
class DiaryForm(forms.ModelForm):
    """
    Diary 모델을 기반으로 한 폼.
    ForeignKey로 연결된 DreamType과 Emotion은 자동으로 Select 박스로 렌더링
    """
    # DB에서 선택지를 가져와 '선택하기' 옵션을 추가합니다.
    dream_type = forms.ModelChoiceField(
        queryset=DreamType.objects.all(),
        empty_label="선택하세요",
        widget=forms.Select(attrs={'class': 'form-select'}),
        label="꿈 종류"
    )
    emotion = forms.ModelChoiceField(
        queryset=Emotion.objects.all(),
        empty_label="선택하세요",
        widget=forms.Select(attrs={'class': 'form-select'}),
        label="꿈 감정"
    )

    class Meta:
        model = Diary
        # 폼에서 사용자에게 직접 입력받을 필드들을 지정합니다.
        fields = ['date', 'dream_type', 'emotion']

        widgets = {
            'date': forms.DateInput(
                attrs={'type': 'date', 'class': 'form-control'},
                # 오늘 날짜를 기본값으로 설정
                format='%Y-%m-%d'
            ),
        }
        labels = {
            'date': '날짜 선택',
        }

    def __init__(self, *args, **kwargs):
        super(DiaryForm, self).__init__(*args, **kwargs)
        # 폼이 처음 로드될 때 오늘 날짜를 기본값으로 설정
        if 'initial' not in kwargs:
            self.fields['date'].initial =timezone.localdate()

