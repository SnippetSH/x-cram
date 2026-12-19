# 검증

문제 유형마다 통과해야 하는 방식 (기본 조합):

| 유형 | 방식 |
|---|---|
| `mcq`, `ox`, `short`, `calc`, `code` | `blind_solve`, `source_support` |
| `essay` | `blind_solve`, `rubric`, `source_support` |
| `solution_check`가 있으면 | + `recompute`(계산, 수식 정답 `answer.math`가 있는 문제) 또는 `execute`(그 밖) |
| `figures`가 있으면 | + `figure_check` |
| `sources`가 빈 예상 문제 (강의자료 없는 과목, 강의 범위 밖) | 위 조합에서 `source_support`를 뺀다 |
| 기출 (`origin.kind: "past"`) | 위 표 대신 `transcription`(원문 대조) + 정답을 확정했으면 `blind_solve` + 서술형이면 `rubric` + `sources`가 있으면 `source_support`. 판정도 다르다: [past.md](past.md) 5절 |

```bash
xcram verify status <과목 폴더>     # 문제별로 무엇이 남았는지
```

필요한 방식이 모두 통과하면 `status: "verified"`, 하나라도 탈락하면 `"flagged"`가 도구에 의해 붙는다.
문제 JSON의 `status`를 손으로 바꾸지 않는다. 내용이 바뀌면 그 문제의 기록은 자동으로 무효가 되고,
다음 `xcram build`나 `xcram verify` 명령에서 `status`가 `draft`로 돌아간다.
예외: `blind_solve`(유형·발문·보기·그림·정답·채점 기준)와 `transcription`(발문·보기·그림)은 그 부분이 그대로면 기록이 남는다.
해설이나 `sources`만 고쳤으면 `xcram verify status`에 남은 것(대개 `source_support`)만 다시 한다.

## 1. 기계가 하는 것 먼저

```bash
xcram verify recompute <과목 폴더>   # solution_check 스크립트 실행 (recompute와 execute 둘 다 이 명령이 한다)
```

## 2. 가리고 풀기 (`blind_solve`)

```bash
xcram verify prepare <과목 폴더>
```

`work/verify/blind/<id>.json`·`.png`에 정답·해설·출처를 뺀 문제가 생긴다.

**문제를 만든 맥락과 분리된 에이전트**에게 풀게 한다 (서브에이전트 또는 새 세션).
(Antigravity 등 읽기 전용/쓰기 가능 서브에이전트가 구분된 환경에서는 `work/verify/answers/<id>.json`을 직접 써야 하므로 `self` 등 쓰기 도구가 있는 서브에이전트를 사용한다.) 지시할 것:

- `work/verify/blind/`의 문제와 이미지, `work/summary/`(있으면), `work/extracted/lectures/`만 본다.
  강의자료가 없는 과목(기출만 정리)은 풀이 묶음에 `no_lectures: true`가 있다: 일반 지식으로 풀고, 아래의 "강의자료 밖 지식이 필요함"은 흠으로 치지 않는다.
  `questions/`, `work/verify/judge/`, `work/blueprint.json`은 보지 않는다.
- 문제마다 `work/verify/answers/<id>.json`을 쓴다:
  `{"answer": ..., "unit": "", "confidence": 0.0~1.0, "difficulty": 1~5, "issues": [], "reasoning": "..."}`
- `difficulty`: 강의를 한 번 공부한 학생에게 이 문제가 얼마나 어려운지. 자기가 쉽게 풀었는지가 아니라 풀이에 무엇이 필요했는지로,
  `prepare`가 찍어 주는 기준표(회상 · 바로 적용 · 응용 · 종합 · 심화)대로 매긴다.
- 풀면서 **답에 영향을 주는** 흠을 찾으면 `issues`에 적는다: 정답이 둘 이상이거나 없음, 조건 부족,
  답이 갈리는 모호한 표현, 그림과 글이 어긋남, 강의자료 밖 지식이 필요함. 흠이 없으면 빈 배열.
  답에 영향이 없는 의견은 `reasoning`에 적는다. **`issues`가 하나라도 있으면 답이 맞아도 그 문제는 탈락한다.**
- 그림이 잘렸거나 글자가 겹쳐 보이면 이미지를 확대(잘라서 다시 보기)해 확인한 뒤에만 흠으로 적는다.
  이미지가 축소되어 보일 때 가장자리 글자가 잘린 것처럼 보이는 일이 있다.
- `ox`의 답은 JSON 불리언(`true` / `false`)으로 쓴다.

서브에이전트를 쓸 수 없으면 사용자에게 알리고, 새 세션에서 이 단계만 돌리도록 안내한다.

```bash
xcram verify grade <과목 폴더>
```

객관식·OX·계산과 수식 정답(`answer.math`)이 있는 문제는 자동 채점된다. 수식은 SymPy로 동치를 본다
(같은 평면의 다른 방정식, 순서가 다른 해, 상수배인 방향 벡터도 통과). 푼 답을 식으로 읽지 못하면 "판정 필요"로 돌아오고,
판정 파일에 `mathcheck` 까닭이 있다. 직접 견줄 때는 `xcram mathcheck "<푼 답>" "<정답>"`.
"판정 필요"로 나온 것(단답 표기 차이, 서술, 코드)은
`work/verify/judge/<id>.json`의 정답과 푼 답을 비교해 기록한다:

```bash
xcram verify record <과목 폴더> q-0004 blind_solve pass --note "채점 기준 3개 모두 충족"
```

**어려운 문제(난이도 4 이상)에서 흠 지적 없이 답만 다르면** 자동으로 탈락시키지 않고 판정으로 돌린다.
어려운 문제는 푼 쪽이 틀리는 일이 흔해서, 답이 다르다고 바로 빼면 쉬운 문제만 남는다.
`work/verify/judge/<id>.json`의 `solver_reasoning`을 읽고 어디서 갈렸는지 찾는다:

- 문제 탓(조건 부족, 모호한 표현, 정답이 틀림, 강의자료 밖 지식): 아래 4대로 고치거나 `fail`로 기록한다.
- 푼 쪽의 실수(계산 실수, 조건을 놓침)이고 문제에 흠이 없으면: 다른 에이전트에게 한 번 더 풀린다
  (`xcram verify prepare <과목 폴더> <id>` → 풀기 → `xcram verify grade <과목 폴더> <id>`). 맞으면 통과로 남는다.
  두 번째도 다르면 문제를 의심하고 `fail`로 기록한다. 직접 `pass`로 기록하지 않는다.

`grade`와 `status` 끝에 **난이도** 줄이 나온다: 목표 분포, 적은 난이도, 푼 쪽의 체감 난이도.
"적은 것보다 2 이상 쉽게 풀린 문제"는 어렵게 다시 쓰거나([generate.md](generate.md)의 "어렵게 만드는 법". 내용이 바뀌므로 다시 검증)
난이도를 낮춰 적는다(검증 기록은 남는다). 낮춰 적어서 분포가 목표에 못 미치면 `validate`가 알린다.

`prepare`를 인자 없이 다시 돌리면, 이미 푼 답이 있고 내용이 그대로인 문제는 건드리지 않고 새로 풀 문제만 낸다.
문제 id를 적으면 그 문제는 무조건 다시 낸다 (예전 답은 지워진다).

**푼 쪽의 지적이 틀렸거나 답에 영향이 없을 때**: 지적을 직접 확인한다 (그림이면 확대해서 본다).
문제에 실제로 흠이 없으면 고치지 않고 기각 사유를 남긴다:

```bash
xcram verify record <과목 폴더> q-0002 blind_solve pass --note "지적 기각: 눈금 라벨은 잘리지 않음 (확대해서 확인). 답은 정답과 일치"
```

지적이 맞으면 문제를 고친다 (아래 4).

서술형 판정 기준: 가리고 푼 답이 채점 기준의 배점 70% 이상을 채우면 통과. 못 채웠다면
푼 쪽의 실력 문제가 아니라 **문제가 무엇을 요구하는지 불분명한 것**으로 본다.

## 3. 에이전트가 판정하는 것

각각 확인하고 `record`로 남긴다. `fail`에는 `--note`가 필수이며 그 문제의 `flag_reason`이 된다.

**문제를 쓴 에이전트가 아닌 별도 에이전트에게 맡기는 것을 권한다** (가리고 푸는 에이전트와도 다른 에이전트).
문제 파일, 인용한 강의자료 쪽, 렌더된 그림을 주고 아래 세 가지를 문제별 통과/탈락과 이유로 받아 `record`한다.
"통과시킬 이유"가 아니라 "흠"을 찾으라고 지시한다. 별도 에이전트 없이 직접 판정했다면 마지막 보고에 그 사실을 밝힌다.

- **`source_support`**: `sources`에 적힌 쪽(`work/extracted/lectures/<파일>/all.txt`의 해당 쪽, 필요하면 이미지)을
  다시 읽고, 정답과 해설의 주장, 객관식 보기 각각의 참·거짓이 그 쪽 내용으로 뒷받침되는지 본다.
  기억이나 상식으로 판정하지 않는다.
- **`rubric`**: 모범답안이 채점 기준을 모두 채우는지, 기준마다 강의자료 근거가 있는지, 배점 합이 맞는지.
- **`figure_check`**: `build/figures/<id>-<그림>.png`를 열어 `alt`·문제 내용과 일치하는지, 읽을 수 있는지,
  정답이 드러나지 않는지.

## 4. 탈락한 문제

`status`로 탈락 이유를 확인하고 하나를 고른다.

- 문제를 고친다 → 내용이 바뀌었으므로 처음부터 다시 검증한다 (`rev` +1).
- 정답이 틀렸던 것이면 정답·해설을 고친다 → 다시 검증.
- 고칠 수 없으면 `workbook.json`에서 뺀다 (파일은 남겨둔다).

같은 문제를 두 번 고쳐도 통과하지 못하면 빼고 사용자에게 알린다.
끝나면 `xcram build <과목 폴더>`. "검증 필요"와 "검증 탈락"이 0이어야 한다.

스타일을 바꾸거나 `workbook.json`의 순서를 바꾸는 것은 문제 내용이 아니므로 검증 기록에 영향이 없다.
