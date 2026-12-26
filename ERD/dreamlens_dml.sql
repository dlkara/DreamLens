-- 참고용입니다. 이 데이터는 python manage.py migrate가 자동으로 넣습니다.
INSERT INTO dreamlens_core_dreamtype(type)
VALUES ('good'), ('bad'), ('normal');


INSERT INTO dreamlens_db.dreamlens_core_emotion(icon, name)
VALUES ('😊', '기쁨 / 행복'),
       ('😄', '설렘 / 즐거움'),
       ('😐', '평온 / 무감정'),
       ('😟', '불안 / 걱정'),
       ('😨', '공포 / 두려움'),
       ('😢', '슬픔 / 외로움'),
       ('😠', '분노 / 짜증'),
       ('❓', '기억 안 남 / 복합적')
;
