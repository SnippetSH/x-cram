# 문제 JSON 쓰는 법

스키마: 스킬 폴더의 `schema/question.schema.json`. 완성된 예시: `examples/demo/questions/`.
문제 1개 = `questions/q-XXXX.json` 파일 1개. 파일 이름과 `id`가 같아야 한다.

## 필드

```json
{
  "id": "q-0012",
  "topic": "bit-banding",
  "angle": "bit-band alias 주소 계산 (peripheral region)",
  "round": 1,
  "type": "short",
  "difficulty": 2,
  "points": 5,
  "stem": "발문 (Typst 마크업)",
  "answer": { "text": "`0x42006094`", "accept": ["0x42006094"] },
  "explanation": "해설 (Typst 마크업)",
  "sources": [{ "file": "Lecture_4.pdf", "page": 21 }],
  "origin": { "kind": "variant", "modeled_on": ["2022-2-mid-6"] },
  "status": "draft",
  "rev": 1
}
```

| 필드 | 내용 |
|---|---|
| `topic` | `topic_map.json`의 토픽 id |
| `angle` | 이 토픽을 어떤 각도로 물었는지 한 줄 ("alias 주소 → word 주소와 bit 번호 역산"). 다음 회차가 겹치지 않게 고르는 데 쓰이므로 **항상 적는다** |
| `round` | 이 문제를 만든 회차. 처음이면 1 |
| `variant_of` | (선택) 수치·조건만 바꾼 변형이면 원래 문제의 id |
| `points` | 배점. 시험 단서의 배점 체계를 따른다 (기출은 시험지에 배점이 없으면 생략) |
| `sources` | 정답의 근거가 되는 강의자료 쪽. 하나 이상. 파일 이름은 `input/lectures/`의 것 그대로 (기출은 근거가 없으면 빈 배열) |
| `origin.kind` | `variant` / `reconstructed` / `new` / `fusion` ([generate.md](generate.md)), 기출을 원문 그대로 옮긴 것은 `past` ([past.md](past.md). `number`, `label`, `answer_from`이 더 붙는다) |
| `origin.modeled_on` | 바탕이 된 시험 단서 id (`exam_evidence.json`에 있는 것만) |
| `status` | 새로 쓸 때는 `"draft"`. `verified` / `flagged`는 검증 도구가 붙인다 |
| `rev` | 1에서 시작. 내용을 고칠 때마다 +1 |
| `space` | (선택) 풀이 공간 높이 cm. 없으면 유형별 기본값 |
| `work` | 손으로 푸는 계산량: `none` / `calc` / `long`. 아래 "계산량" 참고 |
| `params` | (선택) 그림과 정답이 함께 의존하는 수치 |
| `solution_check` | (선택) `params`에서 정답을 다시 계산하는 스크립트 경로 |
| `figures` | (선택) [figure.md](figure.md) |

문제 번호는 적지 않는다. `workbook.json`의 순서로 매겨진다.

### 계산량 (`work`)

`csat` 스타일은 이 값으로 한 단(한 쪽의 왼쪽 또는 오른쪽 반)에 놓는 문제 수를 정하고, 남는 자리를 풀이 공간으로 비운다.

| `work` | 한 단에 | 이런 문제 |
|---|---|---|
| `none` | 최대 3개 | 개념, 참·거짓, 용어, 서술. 종이에 계산할 것이 없다 |
| `calc` | 최대 2개 | 식 몇 줄이나 짧은 추적이면 끝난다 (주소 계산, 값 대입, 짧은 코드 실행) |
| `long` | 1개 | 여러 단계의 유도·적분·연립, 표를 채우는 긴 추적 |

- 유형이 아니라 **실제로 풀 때 쓸 자리**로 판단한다. `mcq`나 `short`라도 계산해야 풀리면 `calc`나 `long`을 적는다.
- 없으면 `calc` 유형은 `calc`(`difficulty`가 4 이상이면 `long`), 나머지는 `none`으로 본다. 이것과 다를 때는 꼭 적는다.
- 한 단에 섞이면 가장 엄한 제한을 따른다. 문제 순서는 바뀌지 않는다.
- 검증과 상관없는 값이다. 나중에 고쳐도 다시 검증하지 않고 `rev`도 올리지 않는다.

## 유형별 정답

| `type` | `answer` | 그 밖에 필요한 것 |
|---|---|---|
| `mcq` 객관식 | `{"choice": 3}` (1부터 셈). 복수 정답은 `{"choice": [2, 4]}` | `choices`: 보기 배열 (2~10개) |
| `ox` 참·거짓 | `{"ox": true}` (true = O/참) | |
| `short` 단답·빈칸 | `{"text": "정답", "accept": ["다른 표기", ...]}` | |
| `calc` 계산 | `{"value": 6.32, "unit": "V", "tolerance": 0.01}` (`tolerance`는 허용 상대 오차) | `params`, `solution_check` 권장 |
| `essay` 서술 | `{"model": "모범답안"}` | `rubric`: `[{"points": 2, "criterion": "..."}]`, 합 = `points` |
| `code` 코드 작성 | `{"model": "모범답안 코드와 설명"}` | |

- 소문항 (a), (b), (c)가 있는 문제는 `essay`로 쓰고 소문항마다 `rubric` 항목을 둔다.
- `short`의 `accept`에는 표기만 다른 정답을 넣는다 (`0x7`, `7`). 자동 채점이 공백·기호·대소문자 차이는 무시한다.
  `accept`에 없는 표기는 맞아도 "판정 필요"로 돌아가 손이 가므로 넉넉히 적는다: 16진수 구분자(`0x4001_0050` / `0x40010050`),
  단위 유무, 같은 뜻의 말("bit 7" / "7번 비트"), 순서가 상관없는 답의 다른 순서.
- 주소나 16진수 값을 묻는 문제는 `calc`가 아니라 `short`로 쓴다.
- `params`의 16진수 값은 문자열로 넣고(`"0x42000A0C"`) 스크립트에서 `int(값, 16)`으로 읽는다.
- `solution_check` 스크립트는 `xcram verify recompute`가 실행한다. 문제의 `params`와 `answer`를 읽을 수 있다.
  - `calc`: `params`로 답을 다시 계산해 **마지막 줄에 숫자만** 출력한다. 도구가 `answer.value`와 대조한다.
    예시: `examples/demo/assets/q-0003/check.py`
  - 그 밖의 유형: `params`로 답을 다시 계산하고 `answer`와 비교해 다르면 `assert`로 실패한다. 조용히 끝나면 통과.

    ```python
    from xcram_fig import params, answer
    got = int(params["alias_base"], 16) + int(params["byte_offset"], 16) * 32 + params["bit"] * 4
    assert f"0x{got:08X}" in answer["text"], hex(got)      # 기대값을 스크립트에 박아 넣지 않는다
    ```
  - 스크립트는 되도록 해설과 **다른 길로** 계산한다 (64-bit 덧셈이면 carry 규칙을 따라가는 대신 큰 정수로 한 번에 더해 상위 word를 꺼낸다).
    해설과 같은 규칙을 그대로 옮긴 스크립트는 같은 실수를 같이 한다.

## Typst 마크업

`stem`, `choices[]`, `explanation`, `answer.text`, `answer.unit`, `answer.model`, `rubric[].criterion`은
**Typst 마크업**이다. LaTeX가 아니다. 틀리면 빌드가 문제 id와 필드 이름으로 짚어 준다.

**수식** `$...$`

| 쓰고 싶은 것 | Typst | JSON 문자열 안에서 |
|---|---|---|
| 분수 | `$1/2$`, `$(a + b)/c$` | 그대로 |
| 지수, 아래첨자 | `$2^20$`, `$e^(-t slash tau)$`, `$V_C$` | 그대로 |
| 그리스 문자, 기호 | `$tau$`, `$times$`, `$approx$`, `$<=$` | 그대로 |
| 단위·낱말 | `$t = 2 "ms"$` | `$t = 2 \"ms\"$` |
| 변수 둘의 곱 | `$R C$` (띄운다) | 그대로 |

- 수식 안에서 글자를 붙여 쓰면 하나의 이름으로 읽혀 오류가 난다: `$RC$` ✗ → `$R C$` ✓
- 수식 안의 `/`는 분수가 된다. 나눗셈 기호를 그대로 보이려면 `slash`.

**글자**

- `*굵게*`, `_기울임_`.
- `~`는 줄바꿈 없는 공백으로 찍힌다. 범위는 `0–31`(en dash)로 쓴다.
- 글자 그대로의 `* _ # $ @ < [ ]`가 필요하면 앞에 `\`를 붙인다 (JSON에서는 `\\*`).
  빈칸 표시 `[ 1 ]`은 `\\[ 1 \\]`.
- **식별자, 주소, 명령어는 백틱으로 감싼다**: `` `exc_tab_entry` ``, `` `0x20000000` ``, `` `.org` ``.
  감싸지 않으면 `_`가 기울임으로, `<reg>`가 라벨로, `#`이 함수 호출로 해석된다.
- 빈칸 밑줄은 `#blank`.

**코드 블록**

JSON 문자열 안에서 빈 줄로 띄운 뒤 백틱 세 개로 감싼다. 줄바꿈은 `\n`, 역슬래시는 `\\`.

```json
"stem": "다음 코드를 실행한 뒤 r1의 값을 쓰시오.\n\n```asm\nLDR   r0, =0xA1B2C3D4\nREV16 r1, r0\n```"
```

**발문의 첫 문단은 그것만으로 완결된 문장으로 쓴다.** `csat` 스타일은 배점을 첫 문단 끝에 붙인다.
코드·표·조건 목록은 빈 줄(`\n\n`) 뒤에 둔다.
학생이 채울 빈 칸만 있는 열을 `#table`로 만들지 않는다 (특히 csat에서 빈 열이 어색하게 찍힌다). 채울 것은 소문항 목록(a. b. c.)으로 묻는다.

**표**: `#table(columns: 3, [주소], [값], [설명], [`0x00`], [`0x20004000`], [MSP 초기값])`

## 쓰고 나서

```bash
xcram build <과목 폴더>
```

- 오류가 나면 짚어 준 필드를 고친다.
- "주의"는 읽고 판단한다 (`~` 사용, 영어 문제집에 섞인 한글, 채점 기준 합계 불일치 등). `~` 검사는 요약 파일에도 적용된다.
- `build/preview/q-XXXX.png`를 열어 수식·코드·그림이 의도대로 나왔는지 본다. 문법 오류 없이도
  `*`나 `_`가 서식으로 먹어 글자가 사라지는 일이 있다.
- 해설편의 쪽 나눔은 조판이 맡는다. 단 높이의 절반이 안 되는 해설은 번호·정답 줄부터 출처까지 한 단에 통째로 놓이고,
  긴 해설은 나뉘되 번호·정답 줄이 홀로 남거나 출처 줄만 다음 단으로 넘어가지 않는다. 쪽 나눔을 맞추려고 해설 문장을 늘리거나 줄이지 않는다.
