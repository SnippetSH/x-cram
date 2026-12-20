# 그림 만들기

## 방법 고르기

좌표가 계산으로 정해지면 코드로, 배치가 자유로우면 SVG를 직접 쓴다.

| 그림 | `kind` | 방법 |
|---|---|---|
| 함수 그래프, 데이터 플롯, 파형 | `matplotlib` | 파이썬 소스. `xcram_fig`의 `pyplot`, `pt`, `save` |
| 회로 | `schemdraw` | 파이썬 소스. `xcram_fig.drawing`, `save` |
| 그래프·트리·상태도 | `graphviz` | `.dot` 소스 (`brew install graphviz` 필요. `xcram doctor`가 없다고 하면 `svg`로 직접 그린다) |
| 메모리 맵, 레지스터·스택 그림, 블록도, 모식도 | `svg` | SVG 직접 작성 |
| 원본 그대로 필요한 것 | `crop` | 강의자료 쪽 이미지에서 잘라 쓴다. 기출 시험지의 그림은 `xcram past crop`으로 PDF에서 고해상도로 잘라 단다 ([past.md](past.md)) |

표로 충분한 것(레지스터 값 목록 등)은 그림 대신 본문에 Typst `#table`을 쓴다.

## 선언 (문제 JSON)

```json
"figures": [{
  "id": "fig1", "kind": "matplotlib",
  "source": "assets/q-0007/fig1.py", "file": "assets/q-0007/fig1.svg",
  "where": "stem",
  "alt": "그림이 무엇을 보여주는지. 그림을 못 보는 사람이 문제를 풀 수 있을 만큼 구체적으로"
}]
```

- 수치는 소스에 박지 말고 문제의 `params`에서 읽는다 (`from xcram_fig import params`). 정답과 그림이 같은 값에서 나와야 한다.
- `where`: `stem`(문제) 또는 `explanation`(해설).
- 그림에 정답이 드러나지 않게 한다 (`stem` 그림).

## 파이썬 소스 쓰는 법

소스는 직접 실행하지 않는다. `xcram figure`가 돌리면서 출력 경로와 문제의 `params`를 넘긴다.

```python
# assets/q-0007/fig1.py — matplotlib
import numpy as np
from xcram_fig import params, pt, pyplot, save

plt = pyplot()                                   # 인쇄용 설정 (글자 8.5, 흑백 선)
fig, ax = plt.subplots(figsize=pt(200, 125))     # 폭 200pt, 높이 125pt
t = np.linspace(0, 5 * params["tau"], 300)
ax.plot(t, params["V"] * (1 - np.exp(-t / params["tau"])))
ax.set_xlabel("시간 (ms)")
save(fig)
```

```python
# schemdraw (회로)
import schemdraw.elements as elm
from xcram_fig import params, drawing, save

with drawing() as d:
    elm.SourceV().up().label(f"{params['V']} V")
    elm.Resistor().right().label("R")
save(d)
```

막대·선은 검정과 회색, 흰 채움으로 구분한다 (흑백 인쇄). 한글 라벨을 써도 된다.

## 직접 쓰는 SVG 규칙

- `viewBox="0 0 W H" width="Wpt" height="Hpt"` — 같은 숫자에 `pt`. 1 단위 = 1pt로 인쇄된다.
- 폭은 225 이하로 그린다. 그러면 세 스타일(2단 `workbook`·`csat`, 1단 `plain`) 어디에나 그대로 들어간다. 넘으면 2단에서 줄어들고 글자도 작아진다.
- 글자 `font-size="8.5"`, `font-family="sans-serif"`. 선 `stroke-width="1.1"`, 검정. 채움은 흰색·회색 계열 (흑백 인쇄).
- `<script>`, `<foreignObject>`, 외부 파일 참조 금지.
- 라벨은 선과 겹치지 않게 3pt 이상 띄운다.

## 만들고 확인하기

```bash
xcram figure <과목 폴더> q-0007      # 생성 + 규칙 검사 + 미리보기
xcram figure --lint path/to/fig.svg     # 파일 하나만 검사
```

1. 오류는 반드시 고친다. 주의(겹침·잘림·작은 글자)는 미리보기로 확인하고 판단한다.
2. `build/figures/<문제 id>-<그림 id>.png`를 **직접 열어 본다**: 라벨 겹침, 잘린 글자, 틀린 값, 정답 노출.
3. 고치고 다시. 세 번 해도 안 되면 그림 없이 풀 수 있게 문제를 바꾸거나, 문제를 빼고 이유를 알린다.

요약용 그림은 `assets/summary/`에 두고 `--lint`로 검사한다.
