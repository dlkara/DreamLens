from django.db import migrations

DREAM_TYPES = ['good', 'bad', 'normal']
EMOTIONS = [
    ('😊', '기쁨 / 행복'),
    ('😄', '설렘 / 즐거움'),
    ('😐', '평온 / 무감정'),
    ('😟', '불안 / 걱정'),
    ('😨', '공포 / 두려움'),
    ('😢', '슬픔 / 외로움'),
    ('😠', '분노 / 짜증'),
    ('❓', '기억 안 남 / 복합적'),
]


def add_defaults(apps, schema_editor):
    """일기를 쓰려면 꿈 종류와 감정 선택지가 있어야 하므로 기본값을 넣는다."""
    DreamType = apps.get_model('dreamlens_core', 'DreamType')
    Emotion = apps.get_model('dreamlens_core', 'Emotion')
    for dream_type in DREAM_TYPES:
        DreamType.objects.get_or_create(type=dream_type)
    for icon, name in EMOTIONS:
        Emotion.objects.get_or_create(name=name, defaults={'icon': icon})


class Migration(migrations.Migration):

    dependencies = [
        ('dreamlens_core', '0003_delete_dreamdict'),
    ]

    operations = [
        # 되돌릴 때는 일기에서 사용 중일 수 있으므로 데이터를 지우지 않는다.
        migrations.RunPython(add_defaults, migrations.RunPython.noop),
    ]
