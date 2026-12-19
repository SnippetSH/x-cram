# 문제 만들기

읽을 것: `work/topic_map.json`, `work/style_profile.json`, `work/summary/`, `work/exam_evidence.json`,
그리고 [authoring.md](authoring.md)(문제 JSON 쓰는 법). 스키마는 스킬 폴더의 `schema/question.schema.json`, 완성된 예시는 `examples/demo/questions/`.

## 1. 블루프린트 → `work/blueprint.json`

```json
{
  "total": 20,
  "lang": "ko",
  "slots": [
    { "topic": "bit-banding", "type": "calc", "origin": "variant", "modeled_on": ["2022-2-mid-5"], "angle": "별칭 주소 → 원래 비트 역산" }
  ]
}
```

- 토픽별 문항 수는 `weight`에 비례. A/B/C 배분은 단서 수준을 따른다.
- 문항 수가 토픽 수보다 적으면 `weight`가 높은 토픽부터 하나씩 배정한다. 문제가 없는 토픽이 생기는 것은 괜찮다 (요약집이 덮는다).
- 유형 분포는 `style_profile.json`의 `types`를 따른다. 사용자가 비율을 말했으면 그것이 먼저이니 `types`부터 고친다 ([analyze.md](analyze.md)의 "유형 비율". 새 회차에서 말했으면 [rounds.md](rounds.md)).
  `slots`를 다 채우면 유형별 개수를 세어 비율과 맞는지 본다 (20문제에 60 : 40이면 12 : 8).
- `origin` 정하기:
  - `variant`: 원문 문항(`fidelity: full`)의 조건·수치·방향을 바꾼다. 원문을 그대로 베끼지 않는다.
    바탕으로 고른 문항이 요지만 등록돼 있으면(`outline`) 먼저 쪽 이미지를 보고 원문을 전사해 `full`로 바꾼다.
    그 원문 문항이 이미 기출로 옮겨져 있으면(`xcram pool`에 "기출"로 나온다) `variant_of`에 그 기출의 id를 적는다.
    원문을 그대로 싣는 것은 `past`다 ([past.md](past.md)). 예상 문제집에 섞을 때는 새로 쓰지 말고 `draw`로 섞는다.
  - `reconstructed`: 한 줄 단서(`recalled`)를 온전한 문제로 되살린다. 빠진 지문·코드·수치는 강의자료에서 채운다.
  - `new`: 단서가 안 물어본 각도. `detail` 단서는 최소 한 문제로 만든다.
  - `fusion`: 두 토픽을 엮는다.
- 같은 토픽에서 여러 문제를 낼 때는 `angle`이 겹치지 않게 한다.
- **약점 기록**(`work/weak_points.json`: x-tutor가 학생의 실수를 확인해 쌓은 것. `xcram pool`에 `!`로 나온다)이 있으면
  (약점에 적힌 토픽 이름이 지도에 없어도, 같이 적힌 강의 쪽을 다루는 토픽 아래에 나온다. 그래도 토픽을 못 찾은 약점은 맨 아래에 따로 나오니 내용을 보고 토픽을 고른다)
  그 토픽에 자리를 더 준다: 약점 하나에 문항 하나씩, 전체의 1/4까지. 늘어난 만큼은 가중치가 낮은 토픽에서 줄인다.
  그 자리의 `angle`은 틀린 지점을 직접 묻게 잡고(`what`이 "byte offset에 32를 곱하는 것을 빠뜨림"이면 그 곱을 해야 풀리는 문제),
  자리에 `"weak": "w-01"`을 적어 둔다. 여러 번 틀린 것(`seen`)부터 넣는다.

## 2. 문제 작성 → `questions/q-XXXX.json`

- 문제 1개 = 파일 1개. id는 `q-0001`부터 빈 번호 없이.
- `angle`(이 토픽을 어떤 각도로 묻는지 한 줄)과 `round`(처음이면 1)를 적는다. 블루프린트의 `angle`을 그대로 옮기면 된다.
- 본문은 Typst 마크업, 언어는 블루프린트의 `lang`. 용어는 강의자료 표기를 따른다.
- **시험지의 말투와 형식을 따른다**: `style_profile.json`의 `patterns`와 `exemplars`로 지정된 단서를 다시 읽고 쓴다.
- `sources`: 정답의 근거가 되는 강의자료 쪽. **근거 쪽을 대지 못하는 문제는 만들지 않는다** (강의자료가 없는 과목은 5절).
- `origin.modeled_on`: 바탕이 된 단서 id.
- `explanation`: 정답인 이유와, 객관식이면 오답 보기가 왜 틀린지.
- 서술형은 `answer.model`(모범답안)과 `rubric`(배점 합 = `points`).
- 계산 문제는 수치를 `params`에 두고, 정답을 다시 계산하는 `solution_check` 스크립트를 쓴다
  (마지막 줄에 숫자만 출력. 예: 스킬 폴더의 `examples/demo/assets/q-0003/check.py`).
- 답이 수 하나가 아닌 수학 문제(정확한 무리수·분수, 함수식, 벡터, 평면·직선의 방정식, 해 여럿)는 `answer.math`에 식을 적는다.
  채점이 수식 동치로 된다 ([authoring.md](authoring.md)의 "수식 정답").
- 코드는 raw 블록으로: JSON 문자열 안에 줄바꿈 `\n`과 함께 ```` ```asm ... ``` ````.
- 그림이 필요하면 `figures`에 선언하고 [figure.md](figure.md) 절차로 만든다.
- 새 문제의 `status`는 `"draft"`, `rev`는 1. `verified`는 검증 도구만 붙인다.

피할 것: 원문 문항과 사실상 같은 문제, 문제끼리 같은 것을 묻는 중복, 강의자료에 없는 지식이 필요한 문제,
"모두 고르시오"인데 정답이 하나뿐인 것처럼 발문과 정답 형식이 어긋나는 문제.

## 3. 문제집 구성 → `workbook.json`

```json
{
  "title": "마이크로프로세서응용 중간고사 대비",
  "subtitle": "Lecture 2~6 예상 문제",
  "lang": "ko",
  "style": "workbook",
  "sections": [{ "title": "1. Memory Systems", "questions": ["q-0001", "q-0002"] }]
}
```

- `style`: 사용자가 고른 것 (`workbook` / `csat` / `plain`). `lang`: `ko` 또는 `en`.
- 섹션은 토픽 묶음 순서(강의 순서)로. 섹션 제목은 `workbook` 스타일에서만 보이지만 항상 적는다.
- `csat`: `csat` 스타일의 머리·꼬리에 찍을 말. `style`이 `csat`이면 적는다 (다른 스타일은 무시한다).
  `"csat": { "area": "공학 영역", "subject": "회로이론", "session": "제1회" }`
  - `area`, `subject`: 큰 제목. "공학 영역 (회로이론)"으로 찍힌다. 이때 `title`은 그 위의 작은 줄에 "… 문제지"로 올라가므로 시험 이름으로 쓴다.
  - `session`: 첫 쪽 왼쪽의 둥근 칸 (6자 안쪽). 없으면 "문제지". 사용자나 시험 단서에 없는 교시를 지어내지 않는다.
  - `note`: 꼬리의 안내 한 줄. 없으면 `subtitle`. 문항 수와 총점은 저절로 붙는다.
  - 통째로 없으면 `title`이 큰 제목, `subtitle`이 그 위의 작은 줄이 된다.
- `title`, `subtitle`, `csat`은 마크업이 아니라 글자 그대로 찍힌다.

## 4. 빌드해서 확인

```bash
xcram build <과목 폴더>
```

문법 오류는 문제 id와 필드로 짚어준다. 통과하면 `build/preview/q-XXXX.png`를 **모두** 열어
수식·코드·그림이 의도대로 나왔는지 본다. `xcram similar <과목 폴더>`로 서로 겹치는 문제가 없는지도 본다.
수학 문제는 글이 짧아 글자 유사도로는 잘 안 잡히므로 `similar`가 식의 꼴도 견준다: 수를 가린 식이 같고 묻는 말(곡률, 접평면 …)도 같으면
"식의 꼴이 같다"로 나온다. 시험 문항은 소문항마다 따로 견준다. 계수만 바꾼 문제면 `variant`로 적고 `modeled_on`에 그 문항을 단다.

시험 단서와 문제집의 언어가 다르면(영어 족보 → 한국어 문제집) 원문을 번역만 한 문제도 글 유사도로는 잡히지 않는다.
`similar`가 "언어가 달라 글로 비교하지 못한 시험 단서"로 보여주는 쌍을 **모두** 읽고,
조건·수치·방향 가운데 바뀐 것이 없으면 번역일 뿐이므로 다시 쓴다.
이 목록은 `origin.modeled_on`으로 만들어지므로 바탕이 된 단서는 빠짐없이 적는다.

그다음 [verify.md](verify.md).

## 5. 강의자료가 없는 과목 (기출 전용)

`input/lectures/`가 비어 있고 시험 문항(`exam_evidence.json`의 `items`)만 있으면 기출 전용이다. 따로 켜는 설정은 없다.
**기출 파일을 `input/lectures/`에 복사해 근거로 쓰지 않는다** (같은 파일이 두 번 읽히고 출처 구분이 틀어진다. `extract`가 중복으로 알린다).

근거가 강의 쪽 대신 기출 문항이다. `sources`는 빈 배열로 두고, `validate`가 아래를 본다:

| `origin.kind` | 근거 | 지키지 않으면 |
|---|---|---|
| `variant`, `reconstructed` | `modeled_on`에 적은 시험 문항 (원문이든 기억이든) | 오류 |
| `new`, `fusion` | 토픽 지도에서 그 토픽의 `evidence`에 든 시험 문항. 기출에 나온 토픽 안에서만 새 각도·결합을 낸다 | 오류 |

- 토픽 지도는 시험 문항으로 만든다: [past.md](past.md)의 "강의자료 없는 토픽 지도". 토픽마다 `evidence`에 그 토픽을 물은 문항 id를 빠짐없이 넣는다.
- 바탕이 된 문항이 있으면 `new`·`fusion`이어도 `modeled_on`에 적는다. 해설편 출처 줄에 "강의자료 근거 없음 · 바탕: 2022-2 중간고사 6번 (변형)"처럼 찍힌다.
- 해설은 일반 지식으로 쓰되 기출 문항이 쓴 표기·용어·풀이 방식을 따른다. 교수 풀이(`input/solutions/`)가 있으면 그 단계를 따른다.
- 같은 토픽에서 문항 수를 늘릴 때는 기출이 물은 각도(`asked_as`)를 바꾼다: 조건·수치·묻는 방향, 소문항 구성, 계산과 개념 설명의 비중.
  기출에 없는 단원·개념으로 넓히지 않는다 (시험 범위를 벗어날 수 있다).
- 검증: 대조할 강의 쪽이 없으므로 `source_support`는 하지 않는다. 가리고 풀기는 일반 지식으로 푼다 (`prepare`가 안내한다).
  기출을 그대로 옮긴 꼴이 아닌지는 `similar`와 `validate`의 원문 유사도로 본다.
- 요약집은 "기출 기반 공식·개념 정리"로 쓴다: [analyze.md](analyze.md) 2절의 "강의자료가 없으면".
- 나중에 강의자료를 넣으면 [past.md](past.md) 7절대로 기출과 예상 문제 모두에 강의 근거를 채운다.
  그때까지 `sources`가 빈 예상 문제는 `validate`가 오류로 알린다.
