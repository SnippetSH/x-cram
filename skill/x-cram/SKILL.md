---
name: x-cram
description: 강의자료와 시험 자료(족보, 수강 후기)로 시험 대비 요약집과 예상 문제집 PDF를 만든다. 족보·기출 시험지를 원문 그대로 깔끔하게 다시 조판하고 정답과 해설을 붙이기도 한다. "이 과목 문제집 만들어줘", "족보 스타일로 예상 문제 뽑아줘", "시험 대비 자료 만들어줘", "족보 정리해줘", "기출에 해설 달아줘" 같은 요청과, 이미 만든 문제집의 문제를 고치거나 문제지 스타일을 바꾸는 요청에 쓴다.
argument-hint: "[과목 폴더] [workbook|csat|plain] [ko|en]"
---

# x-cram

강의자료 + 시험 단서 → 과목 파악 → 요약 → 스타일 분석 → 새 문제(JSON) → 검증 → Typst 문제집.

호출할 때 받은 인자(없을 수 있다): $ARGUMENTS
(치환을 지원하지 않는 에이전트에서 `$ARGUMENTS`가 그대로 보이면, 사용자가 `/x-cram` 뒤나 요청 문장에 적은 과목 폴더·스타일·언어를 인자로 해석한다.)

## 도구 실행

도구·템플릿·스키마는 모두 이 스킬 폴더 안에 있다. 사용자의 과목 폴더는 어디에 있어도 된다.

```bash
uv run --project "${CLAUDE_SKILL_DIR}" "${CLAUDE_SKILL_DIR}/tools/xcram.py" <명령> ...
```

이 문서와 참조 문서에서는 위 명령을 `xcram <명령>`으로 줄여 쓴다. 실제로 실행할 때는 줄이지 않은 꼴로 쓴다.
같은 일을 하는 짧은 입구가 스킬 폴더에 있다: `"${CLAUDE_SKILL_DIR}/xcram" <명령> ...` (macOS, Linux, Git Bash),
PowerShell·cmd는 `<스킬 폴더>\xcram.cmd <명령> ...`. 실행 권한이 없다고 나오면 앞에 `sh`를 붙이거나 위의 긴 꼴을 쓴다.
위 명령의 경로가 달러 기호로 시작하는 변수 꼴 그대로 보인다면(Antigravity 등 치환을 지원하지 않는 에이전트),
`uv run --project "<스킬 폴더>" "<스킬 폴더>/tools/xcram.py" <명령> ...`처럼 이 `SKILL.md`가 있는 폴더의 절대 경로로 바꿔 쓴다.
그 변수는 셸 환경변수가 아니므로 bash나 PowerShell에서 그대로 실행하면 실패한다.
- **Windows PowerShell**: `&&` 체이닝이나 `${...}` 문법 대신 세미콜론(`;`)과 절대 경로를 사용한다.
- **Windows 한글 출력**: 도구는 출력이 파이프로 나가면 UTF-8로 쓴다. PowerShell이 그것을 cp949로 읽어 한글이 깨지면 그 세션에서
  `[Console]::OutputEncoding = [Text.UTF8Encoding]::new()`를 한 번 실행한다. 받는 쪽이 cp949여야 하면 `XCRAM_OUTPUT_ENCODING=cp949`를 준다.
  환경변수를 손으로 바꿔 가며 다시 실행하지 않는다.
- **샌드박스 환경**: 첫 `uv run`에서 패키지 다운로드 때문에 네트워크가 막히면, `xcram doctor`나 `uv sync --project "<스킬 폴더>"`를 샌드박스 밖에서 한 번 실행해 의존성을 준비한다.

| 명령 | 하는 일 |
|---|---|
| `xcram doctor` | 설치 점검: typst, 스타일별로 쓰일 글꼴 |
| `xcram init <폴더>` | 과목 폴더 뼈대 만들기 |
| `xcram extract <과목 폴더> [--rotate 파일:쪽=각도 …]` | 입력 자료 → 쪽별 글과 이미지. 스캔·읽을 수 없는 쪽 표시, 글 층이 있는 쪽 바로 세우기, 스캔 파일의 쪽 모음(`pages.png`)과 먼저 볼 쪽, `--rotate`로 방향 정하기(원래 모습에서 절대 각도), 2단 시험지를 단마다 자르기, 파일끼리 겹치는 쪽 알리기 |
| `xcram dupes <과목 폴더>` | 파일끼리 같은 쪽: 합본과 낱개 파일, 같은 시험의 다른 스캔, 강의자료에 섞인 시험지 |
| `xcram validate <과목 폴더>` | 스키마·참조 검사, 시험 단서 수준, 문제집 점검(없는 근거 쪽, 빈 해설, 배점 누락, 토픽 가중치와 어긋나는 문제 수, 기출 원문과 거의 같은 문제) |
| `xcram check <과목 폴더> [--typst]` | 과목 폴더 전체 점검을 한 번에: 카드·색인, 대조 기록, 연결, 문제·문제집(모든 세트), 시험 범위. 오류가 있으면 종료 코드 1. `--typst`는 조판까지 돌려 본다 |
| `xcram figure <과목 폴더> [id]` | 그림 생성·규칙 검사·미리보기 |
| `xcram build <과목 폴더> [--style S] [--all-styles] [--font 글꼴\|default] [--summary] [--set 이름]` | 문제편·해설편·요약집 PDF (`output/`에 모인다) |
| `xcram verify status\|prepare\|grade\|recompute\|record <과목 폴더> …` | 검증 |
| `xcram mathcheck "답" "정답" [--form F]` | 수식 답이 같은지 SymPy로 판정 (식, 해의 모임, 벡터, 방향, 방정식, 공간의 직선) |
| `xcram pool <과목 폴더>` | 이미 낸 문제를 토픽·각도별로 보기, 다음 회차와 다음 문제 id |
| `xcram similar <과목 폴더> [id]` | 서로 비슷한 문제, 시험 단서와 비슷한 문제 찾기. 언어가 다른 쌍은 읽고 판단할 후보로 보여준다 |
| `xcram draw <과목 폴더> [--count N] [--lectures 파일…] [--topics 토픽…] [--rounds 회차…] [--origin past\|made] [--scope 이름]` | 풀에서 뽑아 새 세트 만들기. 범위를 주면 그 안에서만 |
| `xcram scope <과목 폴더> [set 이름 파일[:쪽] … \| use 이름\|all]` | 시험 범위를 파일과 쪽 구간으로 정해 둔다. 정해 두면 `pool`이 범위 밖을 표시하고 `draw`가 범위 안에서만 뽑는다 (한 번만 벗어나려면 `--scope all`) |
| `xcram repeats <과목 폴더>` | 다른 시험끼리 비슷한 문항: 재출제, 수·이름만 바꾼 변형 후보 (시험 단서만 있으면 된다) |
| `xcram skeleton <과목 폴더> [시험 파일]` | 시험지 글에서 문항 번호·쪽·배점·소문항 표시를 끊은 뼈대. 시험 단서를 쓰기 전에 본다 |
| `xcram figures <과목 폴더>` | 같은 그림이 다른 자료에 또 나오는 곳 (강의 그림이 시험지에 실렸는지). 박힌 이미지는 잘 잡고, 선으로 그린 그림은 쪽의 그림 구성이 같을 때만 잡힌다 |
| `xcram past import\|status\|crop\|compare <과목 폴더> …` | 기출 재조판: 시험지 원문 문항을 문제 풀로 옮기기(`--style`), 진행 상황, 시험지 그림 자르기, 원문과 나란히 대조 |
| `xcram index\|search\|card\|page\|map\|weak\|stats\|link\|audit\|cite\|alias\|result\|review <과목 폴더> …` | 자료 찾아보기, 출제 집계, 약점·풀이 기록. 질문에 답하는 x-tutor 스킬이 쓴다 (이 스킬에서는 `xcram pool`이 약점을 보여주는 것만 쓴다. x-tutor로 카드를 만들어 둔 과목이면 `xcram stats`의 집계를 토픽 가중치의 재료로 쓸 수 있다) |
| `xcram styles` | 고를 수 있는 문제지 스타일 |
| `xcram fonts [과목 폴더]` | 글꼴 확인: 폴더에 든 글꼴 이름, 스타일별로 실제 쓰일 글꼴 |

## 먼저 할 것

1. `xcram doctor`를 돌린다. typst가 없다고 나오면 출력된 설치 방법을 사용자에게 알리고 멈춘다
   (사용자가 설치해 달라고 하면 그때 설치한다). `uv`가 없으면 https://docs.astral.sh/uv/ 의 설치 방법을 안내한다.
2. **과목 폴더**를 정한다. 인자로 받았으면 그것, 아니면 현재 폴더에 `input/`이 있으면 현재 폴더.
   둘 다 아니면 사용자에게 자료가 어디 있는지 묻고 `xcram init <폴더>`로 뼈대를 만든 뒤
   자료를 `input/lectures/`, `input/exams/`에 넣게 한다 (사용자가 파일을 건네주면 직접 넣는다).
   압축 파일은 과목 폴더 밖(임시 폴더)에서 풀고 자료 파일만 `input/` 아래로 옮긴다. 하위 폴더는 읽히지 않으므로 파일을 바로 아래에 두고,
   `__MACOSX/`, `._*`, `.DS_Store` 같은 운영체제 부속 파일은 넣지 않는다 (extract는 점으로 시작하는 파일을 건너뛴다).
3. **무슨 요청인지** 가린다.

| 요청 | 할 일 |
|---|---|
| 처음부터 만들기 (`questions/`가 비었거나 옮긴 기출뿐이다) | 아래 "만드는 순서" 전체. 기출만 있던 폴더면 첫 예상 문제집은 `workbook.json`(1회)이다. 기출 세트(`sets/past-*`)와 기출 문제는 그대로 둔다 |
| **이미 문제집이 있는 폴더에서 다시 "만들어줘"**, "한 회 더", "다른 문제로" | 새 회차를 만든다: [references/rounds.md](references/rounds.md). 기존 문제는 그대로 둔다 |
| "있는 문제로 섞어서", "N문제만 뽑아줘" | 풀에서 뽑기: [references/rounds.md](references/rounds.md)의 `xcram draw` |
| "5~8주차만", "중간고사 범위로", "이 단원만 모아서" | 범위를 골라 뽑기: [references/rounds.md](references/rounds.md)의 "범위 골라 뽑기" |
| "족보 정리해줘", "기출 깔끔하게 다시 조판해줘", "기출에 해설 달아줘", "기출 토픽별로 모아줘" | 기출 재조판: [references/past.md](references/past.md). 예상 문제를 만들지 않는다. 강의자료가 없어도 된다. 스타일은 아래처럼 정한다 (말하지 않았으면 묻는다) |
| "기출이랑 예상 문제 섞어서" | 기출을 옮긴 뒤(past.md) `xcram draw` |
| "너무 쉬워", "더 어렵게", "변별력 있게" (문제집이 있는 폴더) | 난이도를 올린 새 회차: [references/rounds.md](references/rounds.md)의 "난이도 바꾸기". 기존 문제는 그대로 둔다. 특정 문제만이면 [references/fix.md](references/fix.md) |
| "12번 고쳐줘", "7번 빼줘", 순서 바꾸기 | [references/fix.md](references/fix.md) |
| 스타일만 바꾸기 | `workbook.json`의 `style`을 고치고 `xcram build`. 문제와 검증 기록은 그대로다 |
| 글꼴 바꾸기, "이 글꼴로 해줘", "기본 글꼴로 돌려줘" | 아래 "글꼴". 문제와 검증 기록은 그대로다 |
| 자료가 추가됨 | 추출부터 다시. 이미 있는 산출물은 고쳐 쓴다. 토픽 지도를 다시 만들 때 이미 있는 문제(기출 포함)가 쓰는 토픽 id는 바꾸지 않는다 |
| 개념 설명, 기출 풀이 질문, 내 풀이 첨삭 ("이거 어떻게 풀어?") | 문제집을 만드는 일이 아니다. x-tutor 스킬로 답한다 (같은 과목 폴더를 쓴다) |
| 강의자료 없이 기출만 있는데 예상 문제를 원함 | "처음부터 만들기"를 **기출 전용**으로: 근거가 강의 쪽이 아니라 기출 문항이다 ([references/generate.md](references/generate.md) 5절). 기출 파일을 `input/lectures/`에 복사하지 않는다 |
| 기출을 정리해 둔 폴더에 강의자료를 더함 ("예상 문제 만들어줘" 포함) | 자료가 추가된 경우와 같이 하고, 기출 해설에 강의 근거를 채운다 ([references/past.md](references/past.md) 7절). 예상 문제를 원하면 이어서 "처음부터 만들기" |

## 시작할 때 정하는 것

| 항목 | 정하는 법 | 적는 곳 |
|---|---|---|
| 문제지 스타일 | **사용자가 말하지 않았으면 묻는다** (아래 세 가지) | `workbook.json`의 `style` |
| 언어 | 사용자가 말했으면 그대로. 말하지 않았으면 **지시를 쓴 언어**를 따른다 (아래). 묻지 않는다 | `workbook.json`의 `lang`, `course_profile.json`의 `output_lang` |
| 문항 수 | 말하지 않았으면: 시험 단서에 문항 수가 있으면 그 1.5~2배, 없으면 20 | `work/blueprint.json` |
| 기출 처리 수준 | 말하지 않았으면 `standard`: 모든 기출 문항을 번호·쪽·배점·유형·요지로 등록하고 원문은 쓰는 문항만 전사한다. "대표 문항만"이면 `quick`, "전부 옮겨"·"원문 다"면 `full`. 묻지 않는다. 자세한 것은 [references/ingest.md](references/ingest.md) 2절 | `work/course_profile.json`의 `exam_coverage` |
| 유형 비율 | **사용자가 말했으면 그대로** (족보보다 먼저다). 말하지 않았으면 시험 단서의 비율, 유형을 알 단서가 없으면 객관식 60 : 서술·단답 등 직접 쓰는 문제 40. 묻지 않는다. 자세한 것은 [references/analyze.md](references/analyze.md)의 "유형 비율" | `work/style_profile.json`의 `types` |
| 난이도 | 사용자가 말했으면 그대로: "쉽게"·"기본 위주"면 `easy`, "어렵게"·"변별력 있게"·"고난도도"면 `hard`(기출보다 어렵게). 말하지 않았으면 `standard`(5단계 중 4 이상이 40%). 기출이 그보다 어려우면 기출에 맞춘다. 묻지 않는다. 자세한 것은 [references/analyze.md](references/analyze.md)의 "난이도" | `work/style_profile.json`의 `difficulty` |

스타일 세 가지 (`xcram styles`):

| `style` | 생김새 |
|---|---|
| `workbook` | 2단 문제집. 섹션 제목, 풀이 공간, 문제마다 id 표시. 공부용으로 무난하다 |
| `csat` | 한국 모의고사(수능) 형식. 시험 이름·영역·쪽 번호가 든 머리와 빗금 쪽수 칸, 2단에 가운데 세로선, 명조 계열, 배점은 발문 끝, 한 단에 최대 3문제(계산 문제 2개, 긴 계산 1개)만 놓고 나머지는 풀이 공간으로 비운다. 문제편 끝에 "확인 사항" 상자(답안 기입 확인 안내)가 저절로 붙는다 |
| `plain` | 1단 나열. 제목 아래로 문제만 차례로 놓인다. 대학 기출 시험지 꼴 |

스타일은 조판만 바꾼다. 나중에 바꿔도 문제를 다시 만들거나 검증할 필요가 없으므로,
사용자가 고르기 어려워하면 `xcram build <과목 폴더> --all-styles`로 셋 다 뽑아 보여주고 고르게 한다.

언어를 정하는 순서:

1. 사용자가 언어를 말했으면(`en` 인자, "영어로", "in Korean" 등) 그대로.
2. 아니면 지시(`/x-cram` 뒤에 적은 글, 또는 요청 문장)가 쓰인 언어. 영어 문장이면 `en`, 한국어 문장이면 `ko`.
   용어만 영어인 한국어 문장("mux 위주로 문제집 만들어줘")은 `ko`다.
3. 판단할 문장이 없으면(폴더 경로·스타일 이름뿐이거나 인자가 없음) 그 대화에서 사용자가 쓰는 언어, 그것도 없으면 `ko`.

이미 `workbook.json`에 `lang`이 있는 폴더(새 회차, 고치기, 뽑기)는 사용자가 바꾸라고 하지 않는 한 그 언어를 유지한다.
기출 재조판은 발문·보기만 예외다: 기출 본문은 번역하지 않고 시험지 언어 그대로 싣고, 틀·라벨·해설은 위에서 정한 언어로 쓴다 ([references/past.md](references/past.md)).
강의자료나 시험 단서의 언어는 문제집 언어를 정하지 않는다. 영어 족보라도 한국어로 지시했으면 한국어로 만든다.
2·3번으로 정했으면, 끝낼 때 어떤 언어로 만들었는지와 바꾸는 법(예: "영어로 바꿔줘")을 한 줄로 알린다.

## 글꼴

말이 없으면 스킬에 묶인 글꼴을 쓴다: `workbook`·`plain`은 Pretendard(고딕), `csat`는 조선신명조(명조. 굵은 글씨와 큰 제목은 조선굵은명조, 없는 글자는 Noto Serif KR).
사용자가 다른 글꼴을 원하면:

| 사용자가 준 것 | 할 일 |
|---|---|
| 글꼴 **파일** (`.ttf` / `.otf` / `.ttc`) | 과목 폴더의 `fonts/`에 넣는다. 그것만으로 그 과목의 모든 스타일이 그 글꼴로 조판된다 |
| 컴퓨터에 깔린 글꼴의 **이름** ("맑은 고딕으로") | `workbook.json`에 `"font": "Malgun Gothic"`처럼 글꼴 이름(family)을 적는다 |
| 스타일마다 다르게, 또는 여러 글꼴 중 하나만 | `workbook.json`의 `font`에 쓸 글꼴 이름을 적는다. `font`가 `fonts/` 폴더보다 먼저다 |
| 기본 글꼴로 돌아가기 (`fonts/`에 글꼴이 있어도) | `workbook.json`에 `"font": "default"`. 글꼴 파일은 지우지 않는다 |
| 이번 한 번만 다른 글꼴로 뽑아 보기 | `xcram build <과목 폴더> --font "글꼴 이름"` 또는 `--font default`. `workbook.json`은 그대로다. 같은 이름의 PDF를 덮어쓰니 견줘 볼 PDF는 미리 옮겨 둔다 |

그다음 반드시 확인한다:

```bash
xcram fonts <과목 폴더>     # 폴더에 든 글꼴의 이름, 굵은 굵기·한글 유무, 스타일별로 실제 쓰일 글꼴
xcram build <과목 폴더>     # 빌드 완료 줄에 쓰인 글꼴이 찍힌다
```

- `font`에는 파일 이름이 아니라 `xcram fonts`가 보여주는 **글꼴 이름**을 적는다. 없는 이름이면 빌드가 멈추고 알려준다.
- 그 글꼴에 한글이 없으면 한글만 묶인 글꼴로 찍힌다 (영문 글꼴을 골라도 깨지지 않는다). `xcram fonts`가 "한글 없음"으로 알려주면 사용자에게 그렇게 된다고 말한다.
- 굵은 굵기 파일이 없는 글꼴은 제목·문제 번호의 굵은 글씨가 보통 굵기로 찍힌다. "굵은 굵기 없음"이 나오면 사용자에게 Bold 파일도 달라고 하거나 그대로 갈지 묻는다.
- 사용자가 준 글꼴 파일은 과목 폴더에만 둔다. 스킬 폴더의 `fonts/`에 넣지 않는다 (재배포해도 되는 글꼴인지 알 수 없다).
- 글꼴을 바꾼 뒤에는 `build/preview/`의 미리보기 하나를 열어 실제로 바뀌었는지 본다.
- 글꼴을 견주려고 세트를 따로 만들지 않는다. `--font`로 뽑는다.

## 만드는 순서

각 단계를 시작할 때 해당 참조 문서를 읽는다. 산출물이 이미 있는 단계는 건너뛴다 (사용자가 "다시"라고 하면 다시 한다).

| 단계 | 참조 문서 | 산출물 |
|---|---|---|
| 1. 읽어 들이기 | [references/ingest.md](references/ingest.md) | `work/extracted/`, `work/exam_evidence.json`, `work/course_profile.json` |
| 2. 분석 | [references/analyze.md](references/analyze.md) | `work/topic_map.json`, `work/summary/*.typ`, `work/style_profile.json` |
| 3. 문제 만들기 | [references/generate.md](references/generate.md), [references/authoring.md](references/authoring.md) | `work/blueprint.json`, `questions/q-*.json`, `workbook.json` |
| 3-1. 그림 | [references/figure.md](references/figure.md) | `assets/` |
| 4. 검증 | [references/verify.md](references/verify.md) | `work/verify_ledger.json`, 문제의 `status` |
| 5. 빌드 | `xcram build <과목 폴더>`. "말투" 줄이 나오면 끝말만 고쳐 다시 빌드한다 ([references/authoring.md](references/authoring.md)의 "쓰고 나서") | `output/<과목>_mock1_<스타일>_problems.pdf`, `..._solutions.pdf`, `<과목>_summary.pdf` (아래 "파일 이름") |

끊지 말고 끝까지 간다. 사용자에게 꼭 물어야 하는 것은 과목 폴더(모를 때)와 스타일(말하지 않았을 때)뿐이다.

## 과목 폴더

```
<과목 폴더>/
├── input/lectures/        강의자료 (PDF 권장)
├── input/exams/           족보, 후기 화면, 메모 (없어도 된다)
├── input/solutions/       교수 풀이, 모범답안, 채점 기준 (없어도 된다. 기출 정답의 근거, x-tutor의 풀이 방식)
├── work/                  분석 산출물, 검증 기록. x-tutor가 쓰는 색인(index/)과 약점 기록(weak_points.json)도 여기 있다
├── questions/q-0001.json  문제 1개 = 파일 1개
├── assets/q-0001/         그 문제의 그림과 확인 스크립트
├── workbook.json          제목, 스타일, 언어, 문제 순서 (1회)
├── sets/2.json            다른 세트: 다음 회차, 풀에서 뽑은 조합
├── output/                완성된 PDF가 모두 여기 모인다 (세트·스타일이 달라도 한 폴더)
├── build/                 미리보기, 번호 대응표, 캐시 (직접 고치지 않는다)
└── .xcram/                템플릿 사본 (빌드가 관리한다. 고치지 않는다)
```

## 파일 이름

`output/`의 PDF는 `<과목>_<세트>_<스타일>_problems.pdf` / `..._solutions.pdf`, 요약집은 `<과목>_summary.pdf`다.

- `<과목>`: `work/course_profile.json`의 `slug`. 자료를 읽어 들일 때 과목의 영어 이름을 소문자·숫자·하이픈으로 정해 적는다 (`microprocessor`, `circuit-theory`).
  없으면 과목 폴더 이름이 영문이면 그것, 아니면 `xcram`.
- `<세트>`: `workbook.json`은 `mock1`, `sets/2.json`처럼 이름이 숫자인 세트는 `mock2`… (예상 문제 회차), 나머지는 세트 이름 그대로
  (`past-2022-2-mid`, `past-all`, `draw1`, `week5-8`). PDF는 세트와 상관없이 모두 `output/` 바로 아래에 있고, 세트의 미리보기와 번호 대응표는 `build/<세트>/`에 있다 (기본 세트는 `build/`).

## 규칙

- **`build/`, `output/`, `.xcram/`은 고치지 않는다.** 문제집을 바꾸려면 `questions/`, `assets/`, `workbook.json`을 고치고 다시 빌드한다.
- **문제 번호는 JSON에 없다.** 순서는 `workbook.json`(또는 `sets/<이름>.json`)이 정한다. 사용자가 "12번"이라고 하면 `build/manifest.json`(세트는 `build/<이름>/manifest.json`)에서 id를 찾는다.
- **문제는 지우지 않는다.** 다시 만들 때도 기존 문제 파일을 덮어쓰지 않고 새 id로 더한다.
- **문제의 `status`는 검증 도구가 붙인다.** 손으로 `verified`로 바꾸지 않는다.
- **강의자료에 근거가 없는 내용은 쓰지 않는다.** 요약의 모든 항목과 모든 문제는 강의자료의 (파일, 쪽)을 단다.
  근거는 답을 이끄는 데 쓰는 **사실**이다. 그 사실을 엮는 추론은 학생이 할 일이므로, 여러 쪽을 엮어야 풀리는 문제도 쓰는 쪽을 모두 `sources`에 달면 된다
  (슬라이드 한 장에서 답이 바로 보이는 문제만 내지 않는다). 예외는 둘이다:
  - 기출(`origin.kind: "past"`): 강의 범위 밖이거나 강의자료가 없으면 `sources`를 비우고, 해설편에 그렇게 찍힌다.
  - 강의자료가 없는 과목(기출 전용): 근거가 기출 문항이다. 예상 문제는 기출 문항을 바탕으로 하거나 기출에 나온 토픽 안에서만 내고,
    요약은 `#ev`로 기출 문항을 단다 ([references/generate.md](references/generate.md) 5절). 강의자료가 생기면 강의 근거로 바꾼다.
- **기출은 문장을 고치지 않는다.** 표기(수식·코드·표)만 바꾸고, 흠은 해설에 "출제 메모"로 적는다.
- 고친 뒤에는 빌드한다. 미리보기(`build/preview/q-XXXX.png`)는 검증이 끝나고 마지막으로 빌드한 뒤에 한 번 연다 (이미 끝난 문제집에서 한두 문제만 고쳤으면 그 문제만).
- 스키마는 스킬 폴더의 `schema/`, 완성된 예시는 `examples/demo/`에 있다.

## 마지막 보고에 넣을 것

- 만든 PDF의 위치: `output/` 폴더의 **절대 경로**와 파일 이름 (빌드 출력의 `PDF` 줄에 찍힌다)
- 과목을 어떻게 파악했는지: 성격, 시험 단서 수준(`papers` / `recalled` / `hints` / `none`), 범위
- 가중치가 높은 토픽 몇 개와 그 근거
- 검증에서 탈락해 고쳤거나 뺀 문제
- **검증을 다 하지 못했으면 그 사실을 맨 앞에 적는다**: 가리고 풀기(`blind_solve`)를 하지 않았거나(서브에이전트가 없는 환경 등) 빌드 출력에 "검증 필요"가 남았으면 몇 문제인지와 이유. 계산 재확인(`recompute`)만으로는 문제가 풀리는지, 정답이 하나인지 확인되지 않는다
- 기출 처리 수준(`quick` / `standard` / `full`)과 등록한 문항 수 (원문 전사 몇 개, 요지 몇 개)
- 난이도 수준(`easy` / `standard` / `hard`)과 분포: 기출을 매긴 분포, 적은 난이도, 가리고 푼 쪽의 체감 난이도 (`xcram verify status` 끝에 나온다). 목표를 채웠는지는 체감으로 판단한다.
  체감이 낮아 다시 쓴 문제와 다시 쓰기 횟수(두 번까지), `hard`면 그림을 읽어야 풀리는 문제 수와 기출의 몫(`figure_share`), 5단계 수와 목표
- 기본값으로 정한 것(언어, 문항 수, 유형 비율, 난이도)과 확신이 낮은 것 (족보 정답을 추정한 문항, 근거 쪽의 사실만으로는 답이 정해지지 않아 일반 지식에 기댄 문제)
- 스타일은 `workbook.json`의 `style`만 바꿔 다시 빌드하면 된다는 것
- 다시 부르면 겹치지 않는 새 회차가 만들어지고, 있는 문제를 섞어 뽑을 수도 있다는 것
