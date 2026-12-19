# 자료 읽어 들이기

입력: `<과목 폴더>/input/lectures/`, `input/exams/` (족보 PDF, 후기 화면, 메모 무엇이든). 시험 자료는 없어도 된다.

## 1. 추출

```bash
xcram extract <과목 폴더>
```

`work/extracted/<분류>/<파일>/all.txt`(전체 글, `=== p.N ===`로 쪽 구분)와 쪽 이미지 `pNNN.png`가 생긴다.

- 강의자료는 `all.txt`를 처음부터 끝까지 읽는다.
- "글이 적은 쪽"으로 표시된 쪽과 그림·표·코드가 핵심인 쪽은 `pNNN.png`를 직접 본다.
  제목만 있는 표지·간지 쪽은 건너뛰어도 된다. 글에 예제 코드나 표가 통째로 빠져 있는 쪽(제목과 "Examples"만 있는 쪽)은 반드시 본다.
- 시험 자료는 **모든 쪽의 이미지를 본다.** 그림, 표, 배점, 손글씨 답이 글 추출에서 빠진다.
- 이미지 파일(후기 화면 등)은 추출되지 않으니 직접 본다.

### 스캔본, 누운 쪽, 2단 시험지

OCR은 하지 않는다 (수식이 깨진다). 글 층이 없는 쪽은 이미지를 보고 옮긴다. `extract`가 그 일을 돕는다:

| 출력 | 뜻과 할 일 |
|---|---|
| 스캔 쪽 (글 층이 없는 쪽 …) | 쪽 이미지를 보고 옮긴다. `xcram skeleton`도 이 쪽들의 이미지 목록을 보여준다. 시험 자료·풀이의 쪽 이미지는 200ppi라 첨자까지 읽힌다. 그래도 작으면 잘라서 확대해 본다 |
| 스캔 쪽 (글 층이 있지만 OCR 글) | 스캐너가 붙인 글이다. 수식·기호는 믿지 말고 이미지와 견준다 |
| 글 층을 읽을 수 없는 쪽 | 옛 PDF처럼 글꼴에 글자 정보가 없어 기호만 뽑힌 쪽이다. 스캔과 같이 쪽 이미지를 보고 옮긴다. `skeleton`은 이 쪽의 글을 문항으로 끊지 않는다 |
| 돌려 세운 쪽: p.3(90°, 글줄 방향) | 글 층이 있는 쪽을 글줄 방향대로 세웠다. 맞다 |
| 방향 확인 → 쪽 모음 `pages.png` | 스캔은 스스로 돌리지 않는다. 스캔이나 읽을 수 없는 쪽이 든 파일마다 쪽을 작게 모은 이미지가 생긴다. **모두 열어** 누운 쪽·거꾸로 선 쪽을 찾는다. "먼저 볼 쪽"(빨간 테두리, CHECK)은 다른 시험지와 가로세로가 반대인 쪽이라 옆으로 스캔했을 가능성이 크다 |
| 방향 고치기 | `xcram extract <과목 폴더> --rotate <파일>:<쪽>=<각도>`. 각도는 **PDF를 열면 보이는 원래 모습에서** 시계 방향으로 돌릴 절대 각도(0·90·180·270)라 몇 번 실행해도 결과가 같다. 쪽은 `1-4`, `2,5`도 된다. 먼저 볼 쪽이 맞게 서 있으면 `=0`으로 확정한다. `=auto`는 정한 것을 지운다. 정한 방향은 `work/extracted/rotations.json`에 남아 다시 뽑아도 쓰인다 |
| 2단 쪽 → `pNNN-L.png`, `pNNN-R.png` | 단 사이의 빈 띠를 찾아 왼쪽 단·오른쪽 단을 따로 잘라 두었다. 문항 순서는 왼쪽 단 위→아래, 그다음 오른쪽 단이다. `all.txt`의 글도 그 순서로 늘어놓았다. 2단인데 알아보지 못한 쪽(단 사이를 가로지르는 그림·긴 줄이 있는 쪽)은 쪽 이미지에서 순서를 직접 정한다 |
| 파일끼리 겹치는 쪽 | 아래 |

**합본과 낱개 파일**: 끝에 "파일끼리 겹치는 쪽"이 나오면 (`xcram dupes <과목 폴더>`로 다시 볼 수 있다) 같은 시험지가 두 번 들어 있는 것이다.
글이 있으면 글로, 아니면 쪽 이미지의 인쇄 잉크로 견준다. 학생 필기나 표시가 더해진 합본, 다시 스캔한 시험지도 같은 쪽으로 잡힌다.
방향이 다르게 들어간 쪽은 방향을 정한 뒤(위의 `--rotate`) 잡힌다.

- "A 전체가 B p.3-6에 들어 있다 (합본)": 시험 단서의 출처(`sources`)에는 낱개 파일 A만 쓰고, 합본 B에서는 낱개에 없는 쪽만 쓴다.
- "(필기·표시가 더해진 쪽이 있다)": 깨끗한 쪽을 원문으로 옮긴다. 필기는 시험지 원문이 아니다 (풀이 참고로만 본다).
- "A = B: 같은 시험지다": 하나만 출처로 쓴다. 강의자료 쪽에 시험지가 들어 있었으면 `input/exams/`로 옮기고 강의자료에서는 뺀다.
- 같은 문항을 두 출처로 두 번 적으면 출제 횟수가 부풀고(`stats`, `repeats`) 기출을 옮길 때 같은 문항이 두 번 들어간다.
  `xcram check`는 **같은 쪽이 시험 단서에서 두 출처로 모두 쓰였을 때만** 문항 id를 짚어 알린다. 합본에서 낱개에 없는 쪽만 쓴 것은 괜찮다.

## 2. 시험 단서 → `work/exam_evidence.json`

스키마: 스킬 폴더의 `schema/exam_evidence.schema.json`. 시험 자료가 하나도 없으면
`{"sources": [], "items": [], "hints": []}`로 만든다.
글이 뽑히는 시험지(PDF)는 `xcram skeleton <과목 폴더>`가 문항 번호·쪽·배점·소문항 표시를 끊어 준다 (`--json`: `items`에 옮겨 붙일 꼴).
글에서 번호만 보고 끊은 뼈대라 2단 시험지는 순서가 섞이고 그림·수식은 빠진다. 쪽 이미지와 견줘 원문을 맞춘 뒤에 쓴다. 꼴:

```json
{
  "sources": [
    { "id": "paper-2022-2-mid", "kind": "exam_paper", "file": "input/exams/mid-2022.pdf",
      "exam": { "year": 2022, "semester": "2", "name": "중간고사" } },
    { "id": "rev-2023-2-mid", "kind": "review", "file": "input/exams/reviews.jpg",
      "exam": { "year": 2023, "semester": "2", "name": "중간고사" }, "credibility": { "upvotes": 59 } }
  ],
  "items": [
    { "id": "2022-2-mid-6", "source": "paper-2022-2-mid", "fidelity": "full", "number": "6", "page": 2,
      "type": "short", "points": 10, "text": "(시험지의 문장 그대로)", "given": ["code"],
      "answer": { "status": "inferred", "text": "0x22000204", "confidence": 0.85 }, "keywords": ["bit-band"] },
    { "id": "2023-2-mid-r5", "source": "rev-2023-2-mid", "fidelity": "recalled",
      "text": "Bit band 주소 계산하기", "keywords": ["bit-band"] }
  ],
  "hints": [
    { "id": "h-01", "source": "rev-2023-2-mid", "about": "scope", "text": "슬라이드 내용과 수업에서 말로 설명한 내용이 나온다" },
    { "id": "h-02", "source": "rev-2023-2-mid", "about": "topic_weight", "effect": "up", "text": "어셈블리 비중이 큼", "keywords": ["assembly"] }
  ]
}
```

- 실제 시험지의 문항 → `items`, `fidelity: "full"`. 소문항이 있으면 문항 하나로 두고 `text`에 다 적는다. 소문항은 **줄마다 하나씩, 시험지의 표시 그대로 줄머리에** 둔다 (`a. …`, `(2) …`, `ㄴ. …`). 강의 쪽 카드가 `문항 id#소문항`으로 소문항을 가리킨다.
  객관식 보기는 `choices`에 따로 적고(보기 기호는 빼고) `text`에는 넣지 않는다. 시험지 번호는 `number`에, 쪽은 `page`에.
  기출을 재조판할 시험지는 문항의 영역 `region`도 적고, 번호·배점 머리말은 `text`에서 빼 `number`·`points`로 옮긴다 ([past.md](past.md) 1절).
- 출처의 `exam.name`은 사용자 언어(`output_lang`)로 적는다 ("중간고사" / "Midterm").
- 후기에 적힌 문제 예시 → `items`, `fidelity: "recalled"`.
- 시험 전체에 대한 언급 → `hints` (`topic_weight` / `detail` / `format` / `style` / `scope` / `stability`).
- `text`는 **원문 그대로**. 다듬거나 보태지 않는다. 뽑힌 글에서 위첨자·꺾쇠가 `?`로 바뀐 것(`r(t)=?t,t?,t??`)은 원문이 아니다.
  쪽 이미지를 보고 `⟨t, t², t³⟩`처럼 바로잡는다 (`validate`가 깨진 흔적을 알린다. 비슷한 문제 찾기와 변형이 이 글을 쓴다). 그림·코드가 주어진 문제는 `given`에 표시한다.
  시험지에 찍힌 코드와 표는 원문의 일부다. 글 추출에서 빠졌으면 쪽 이미지를 보고 `text`에 그대로 옮겨 적는다. 그림은 글로 풀어 쓰지 않고 `given`에만 표시한다.
- 이번 문제집의 범위가 아닌 시험(중간고사 대비인데 기말고사 후기)의 문제 예시와 언급도 그대로 옮긴다. 토픽 가중치에는 쓰지 않고 스타일 참고로 쓴다.
- id는 `<연도>-<학기>-<시험>-<번호>` 꼴 (`2022-2-mid-3`, 후기는 `2023-2-final-r1`), hints는 `h-01`부터.
- 출처마다 신뢰도(추천 수)가 보이면 `credibility`에 적는다.
- 시험 정보(`exam`)는 출처에 붙는다. 후기 화면 한 장에 여러 시험(2023 중간, 2024 기말 …)의 후기가 섞여 있으면
  시험마다 출처를 따로 만들고 모두 같은 `file`을 가리키게 한다 (`rev-2023-2-mid`, `rev-2024-2-final`). 문항과 언급은 해당 시험의 출처에 단다.
  같은 시험의 후기가 여러 글이면 추천 수가 글마다 다르므로 글마다 출처를 나눈다 (`rev-2023-2-final-a`, `rev-2023-2-final-b`). 문항 id는 시험 단위로 이어 매긴다 (`2023-2-final-r1`…).

**정답**: 자료에 정답이 있으면 `answer.status: "given"`. 교수 풀이·모범답안(`input/solutions/`. `xcram extract`가 함께 뽑는다)에 있는 정답도 `given`이다. 없으면 강의자료로 직접 풀어 `"inferred"`와
`confidence`를 적고, 못 풀면 `"none"` (받은 강의자료의 범위 밖 문항은 `"none"`으로 둔다). 주어진 정답이 풀이와 다르면 `disagrees_with_given: true`.

```bash
xcram validate <과목 폴더>     # 단서 수준(papers / recalled / hints / none)이 출력된다
```

## 3. 과목 파악 → `work/course_profile.json`

자료를 본 근거로 적는다. 형식:

```json
{
  "course": "마이크로프로세서응용",
  "slug": "microprocessor",
  "output_lang": "ko",
  "source_lang": "en",
  "nature": { "memorization": 0.4, "calculation": 0.2, "code": 0.4, "figure_dependent": 0.2 },
  "evidence_level": { "중간고사": "papers", "기말고사": "recalled" },
  "scope": "이번 문제집이 다루는 시험과 범위 (예: 중간고사, Lecture 2~6)",
  "verification": { "mcq": ["blind_solve", "source_support"] },
  "figure_tools": ["svg", "matplotlib"],
  "evidence": ["판단 근거를 한 줄씩"]
}
```

- `slug`: 과목의 영어 이름을 소문자·숫자·하이픈으로 (PDF 파일 이름 앞에 붙는다. SKILL.md의 "파일 이름").
- `nature`는 하나로 분류하지 말고 비율로.
- `verification`은 기본 조합([verify.md](verify.md))과 다르게 하고 싶은 유형만 적는다. 없어도 된다.
- `scope`: 받은 강의자료가 어느 시험 범위인지 판단한다. 범위 밖 시험의 단서는 스타일 참고로만 쓴다.
