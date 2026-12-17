# x-cram

[English](README.en.md)

강의자료와 시험 자료(족보, 수강 후기)를 넣으면 시험 대비용 **요약집**과 **예상 문제집**을 PDF로 만드는 에이전트 스킬.
Claude Code, Antigravity, Codex 등 에이전트 기반 AI로 사용 가능.

## 기능

가. 족보에 나온 내용을 중심으로 강의자료를 압축하여 **요약집**을 만든다.

나. 족보의 문제 유형, 말투, 배점을 분석하여 이와 비슷한 **새 문제**를 만들고, 정답과 해설을 함께 붙인다.

다. 족보가 없어도 사용할 수 있으며, 수강 후기 몇 줄만 있어도 이를 단서로 삼고, 아무것도 없으면 강의자료에서 비중이 큰 내용을 기준으로 출제한다.

라. 만든 문제는 **검증**을 통과해야 문제집에 "검증됨"으로 실린다.

마. 문제지 스타일은 2단 문제집, 모의고사(수능) 형식, 1단 나열 중에서 고를 수 있다.

바. 다시 실행하면 이전에 만든 문제와 겹치지 않는 **새 회차**를 만든다. 이미 만든 문제를 섞어 다른 세트를 뽑을 수도 있다.

사. 결과물은 `workbook.pdf`(문제), `solutions.pdf`(정답·해설), `summary.pdf`(요약집) 세 가지이다.

## 문제지 스타일

같은 문제라도 아래 세 가지 스타일 중 하나로 조판할 수 있다. 나중에 스타일만 바꾸어도 문제는 그대로 유지된다.
(예시 이미지는 각 문제지의 첫 페이지 윗부분만 잘라낸 것)

가. **2단 문제집** (`workbook`): 시중 문제집처럼 2단으로 나누고, 주제별 제목과 풀이 공간을 둔다. 문제마다 고유 번호가 붙어 있어 평소에 공부하면서 쓰기 좋다.

<img src="docs/images/style-workbook.png" width="640" alt="2단 문제집 스타일 예시">

나. **모의고사 형식** (`csat`): 수능 문제지처럼 머리글과 가운데 세로선을 넣고, 명조체로 조판한다. 한 단에 최대 3문제(계산 문제는 2문제, 긴 계산은 1문제)만 두어 풀이 공간이 넉넉하며, 실전처럼 풀어 볼 때 알맞다.

<img src="docs/images/style-csat.png" width="640" alt="모의고사 형식 스타일 예시">

다. **1단 나열** (`plain`): 꾸밈없이 제목 아래에 문제만 차례로 나열한다. 대학 기출 시험지와 비슷한 모양이다.

<img src="docs/images/style-plain.png" width="640" alt="1단 나열 스타일 예시">

## 동작 방식

가. 과목 폴더에 자료를 넣고 스킬을 실행하면 에이전트가 아래 순서대로 작업한다.

```
마프/
└── input/
    ├── lectures/    강의자료 (PDF 권장)
    └── exams/       족보, 수강 후기 화면, 메모 (없어도 됨)
```

| 단계 | 작업 내용 |
|---|---|
| 1. 읽기 | 강의자료와 시험 자료를 페이지 단위로 읽는다. 족보 문항과 후기에서 언급된 내용을 "시험 단서"로 정리하고, 과목의 성격(암기·계산·코드 비중)을 파악한다 |
| 2. 분석 | 단서를 강의자료의 주제와 연결하여 주제별 출제 가능성을 매긴다. 그 비중에 맞추어 요약을 쓰고, 시험의 유형·말투·배점을 추려낸다 |
| 3. 출제 | 주제 비중과 시험 스타일에 맞추어 새 문제를 쓴다. 문제마다 근거가 되는 강의자료 페이지를 표시하고, 그림이 필요하면 SVG로 그린다 |
| 4. 검증 | 다른 에이전트가 정답을 보지 않고 문제를 다시 풀어 본 뒤, 정답과 해설이 강의자료로 뒷받침되는지 확인한다. 계산 문제는 스크립트로 한 번 더 계산하고, 통과하지 못한 문제는 고치거나 뺀다 |
| 5. 조판 | [Typst](https://typst.app)로 문제를 조판하여 PDF를 만든다 |

나. 문제는 한 문제당 JSON 파일 하나로 저장된다. 따라서 한두 문제만 고치면 그 문제만 다시 검증하고,
문제지 스타일이나 글꼴을 바꿀 때도 조판만 다시 한다.

다. 작업은 에이전트와 스크립트가 나누어 맡는다.

- **에이전트 담당**: 과목 파악, 요약, 문제 작성, 근거 확인. 사용하는 모델에 따라 품질이 달라짐.
- **스크립트 담당**: 자료 추출, 형식 검사, 채점, 검증 기록, 조판. 누가 실행하여도 결과가 같음.

## 설치

가. 먼저 아래 두 프로그램을 설치한다.

| 프로그램 | macOS | Windows |
|---|---|---|
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | `curl -LsSf https://astral.sh/uv/install.sh \| sh` | `winget install --id astral-sh.uv` |
| [Typst](https://typst.app/open-source/#download) | `brew install typst` | `winget install --id Typst.Typst` |

(Linux는 해당 사이트 설치 참고. 설치한 뒤에는 터미널을 새로 열어야 명령이 잡힌다)

나. 그다음 이 저장소를 내려받고 설치 스크립트를 실행한다.

```bash
git clone https://github.com/SnippetSH/x-cram
cd x-cram
uv run --no-project python install.py
```

에이전트에게 이 저장소의 링크를 주고 "이 스킬 설치해줘"라고 해도 된다.

다. 설치 스크립트를 실행하면 스킬 폴더가 `~/.claude/skills/x-cram`(Claude Code)과 `~/.agents/skills/x-cram`(Antigravity·Codex)에 복사된다.
필요한 도구와 글꼴이 모두 그 폴더 안에 들어 있으므로, 설치가 끝나면 저장소는 지워도 된다.

라. 그 밖의 명령

| 용도 | 명령 |
|---|---|
| 특정 에이전트용으로만 설치 | `uv run --no-project python install.py --target claude` (또는 `codex`, `antigravity`) |
| 특정 프로젝트에만 설치 | `uv run --no-project python install.py --project <폴더>` |
| 삭제 | `uv run --no-project python install.py --uninstall` |

마. 설치가 끝나면 Claude Code와 Antigravity에서는 `/x-cram`으로 실행한다.
Codex에서는 `$x-cram`으로 명시 호출하거나, "x-cram 스킬을 써서 `<dir>` 폴더의 자료로 문제집 만들어줘"처럼 요청한다.

## 라이선스

[Apache License 2.0](LICENSE). 단, 다음은 각자의 라이선스를 따른다.

- `skill/x-cram/fonts/`의 글꼴: [글꼴별 라이선스](skill/x-cram/fonts/README.md)
- 설치할 때 받는 라이브러리(PyMuPDF 등): 라이선스를 따로 확인할 것
