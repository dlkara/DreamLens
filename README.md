# DreamLens

> AI 기반 꿈 해몽·기록·분석 웹 애플리케이션

사용자가 입력한 꿈을 LLM으로 해석하고, 꿈 일기와 월별 리포트를 통해 감정·꿈 유형·키워드를 기록하고 분석할 수 있는 Django 기반 웹 서비스입니다.

## 주요 기능

| 기능 | 설명 |
| --- | --- |
| AI 꿈 해몽 | 꿈 텍스트를 분석해 해몽, 키워드, 요약 결과 제공 |
| 유사 꿈 검색 | OpenAI Embedding과 FAISS를 활용한 의미 기반 유사 사례 검색 |
| 꿈 조합기 | 1~3개의 키워드를 조합해 새로운 꿈 해몽 생성 |
| 꿈 일기 | 로그인 사용자의 해몽 결과와 감정·꿈 유형 기록 |
| 월별 리포트 | 감정·꿈 유형 통계 및 키워드 워드클라우드 제공 |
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

## Engineering Notes

- API Key 및 DB 접속 정보는 `.env`로 분리해 저장소에 포함하지 않습니다.
- OpenAI Embedding과 FAISS를 결합해 입력 꿈과 의미적으로 유사한 데이터를 검색합니다.
- 로그인 사용자만 개인 기록 기능에 접근할 수 있도록 인증 흐름을 분리했습니다.
- 한국어 서비스와 일기 날짜 처리를 위해 `Asia/Seoul` 기준으로 동작합니다.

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

환경변수는 실제 Secret 대신 변수명만 설정합니다.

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
