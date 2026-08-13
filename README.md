# DreamLens

> AI 기반 꿈 해몽·기록·분석 웹 애플리케이션

사용자가 입력한 꿈을 LLM으로 해석하고, 꿈 일기와 월별 리포트를 통해 감정·꿈 유형·키워드를 기록하고 분석할 수 있는 Django 기반 웹 서비스입니다.

## 주요 기능

| 기능 | 설명 |
| --- | --- |
| AI 꿈 해몽 | 입력한 꿈 텍스트를 분석해 해몽, 키워드, 요약 결과 제공 |
| 유사 꿈 검색 | OpenAI Embedding과 FAISS를 활용한 의미 기반 유사 사례 검색 |
| 꿈 조합기 | 1~3개의 키워드를 조합해 새로운 꿈 해몽 생성 |
| 꿈 일기 | 로그인 사용자의 해몽 결과와 감정·꿈 유형 기록 |
| 월별 리포트 | 감정·꿈 유형 통계와 키워드 워드클라우드 제공 |
| 꿈 사전 | 분류별 꿈 키워드와 해몽 데이터 탐색 |

## Tech Stack

| Category | Stack |
| --- | --- |
| Backend | `Python` `Django 5.2` |
| Database | `MySQL` `Django ORM` |
| AI | `OpenAI API` `Embedding` `FAISS` |
| Frontend | `Django Template` `HTML` `CSS` `JavaScript` |
| Auth | `social-auth-app-django` |
| Deploy | `WhiteNoise` |
| Collaboration | `Git` `GitHub` `Notion` |

## My Role

**Team Lead · Planning · LLM Feature · Report**

- 스토리보드 작성 및 서비스 흐름 정립
- 꿈 조합기 LLM 로직 및 페이지 구현
- 월별 분석 리포트 구현
- 공통 헤더 구현
- 배포 및 일정 관리
- Git · Notion · 프로젝트 문서 관리

## Architecture

```text
User
  │
  ▼
Django Web Application
  ├─ Authentication
  ├─ Dream Interpretation / Combination
  │      ├─ OpenAI API
  │      └─ Embedding + FAISS
  ├─ Dream Diary
  ├─ Dream Dictionary
  └─ Monthly Report
          │
          ▼
        MySQL
```

## Implementation Details

### AI 해몽
- OpenAI API를 이용해 꿈 텍스트를 분석하고 해몽 결과를 생성합니다.
- 응답을 해몽, 키워드, 요약 등 서비스에서 사용하는 구조로 분리해 처리합니다.
- 한국어 해몽 서비스에 맞게 프롬프트를 설계하고 응답 형식을 제어합니다.

### 유사 꿈 검색
- 꿈 텍스트를 Embedding 벡터로 변환합니다.
- FAISS 인덱스를 이용해 의미적으로 가까운 꿈 데이터를 검색합니다.
- 검색된 유사 사례를 해몽 생성 과정에 활용할 수 있도록 구성했습니다.

### 꿈 일기 및 리포트
- 로그인 사용자의 해몽 결과를 꿈 일기로 저장합니다.
- 감정·꿈 유형별 월간 통계를 제공하고, 저장된 키워드로 워드클라우드를 생성합니다.
- 월 단위 탐색 흐름을 기준으로 일기장과 리포트 화면을 연결했습니다.

## Security & Engineering Notes

- API Key 및 DB 접속 정보는 `.env`로 분리해 저장소에 포함하지 않습니다.
- 로그인 사용자만 개인 기록 기능에 접근할 수 있도록 인증 흐름을 분리했습니다.
- 배포 환경에서 `DEBUG=False`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` 설정을 구분합니다.
- 한국어 서비스와 날짜 처리를 위해 `Asia/Seoul` 기준으로 동작합니다.

## Troubleshooting

| Issue | Cause | Resolution |
| --- | --- | --- |
| `NoReverseMatch` | URL name과 템플릿 참조 이름 불일치 | `urls.py`와 `{% url %}` 이름 통일 |
| 정적 파일 미반영 | `DEBUG=False` 환경에서 정적 파일 수집·서빙 설정 누락 | `STATIC_ROOT` 지정 후 `collectstatic` 적용 |
| FAISS 인덱스 로드 실패 | 인덱스 또는 메타데이터 파일 경로 불일치 | 실제 파일 위치와 상수 경로를 일치시키고 인덱스 재생성 |
| timezone 경고 | timezone 지원 상태에서 naive datetime 사용 | `USE_TZ=True` 유지 및 timezone-aware datetime 사용 |

## Project Structure

```text
DreamLens/
├─ manage.py
├─ dreamlens_project/
├─ dreamlens_core/
├─ templates/
├─ static/
├─ data/
├─ vectorDB/
└─ utils/
```

## Run

```bash
python -m venv .venv
source .venv/bin/activate   # macOS / Linux
pip install -r requirements.txt

python manage.py migrate
python manage.py runserver
```

환경변수 예시:

```env
DB_NAME=
DB_USER=
DB_PASSWORD=
DB_HOST=
DB_PORT=
OPENAI_API_KEY=
```

## Team

| Member | Main Contribution |
| --- | --- |
| **이현정** | 팀장, 서비스 흐름·스토리보드, 꿈 조합기, 분석 리포트, 공통 헤더, 배포·협업 관리 |
| 김지우 | 꿈 사전 데이터, AI 처리 흐름, 해몽 기능, 꿈 일기 |
| 안주경 | ERD·화면 흐름, 로그인·회원가입, 접근 제어, CSS |
