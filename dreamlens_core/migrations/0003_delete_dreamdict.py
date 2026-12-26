from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('dreamlens_core', '0002_dreamtype_emotion_diary'),
    ]

    operations = [
        migrations.DeleteModel(
            name='DreamDict',
        ),
    ]
