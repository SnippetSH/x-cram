"""그림 스크립트가 쓰는 도우미.

그림 스크립트(`assets/q-XXXX/fig1.py`)는 직접 실행하지 않고 figure.py가 돌린다.
figure.py가 출력 경로와 문제의 `params`를 환경변수로 넘긴다.

matplotlib:

    from xcram_fig import params, pyplot, pt, save
    plt = pyplot()
    fig, ax = plt.subplots(figsize=pt(200, 130))   # 폭 200pt, 높이 130pt
    ax.plot(...)
    save(fig)

schemdraw (회로):

    from xcram_fig import params, drawing, save
    import schemdraw.elements as elm
    with drawing() as d:
        elm.Resistor().label(f"R = {params['R_ohm'] / 1000:g} kΩ")
    save(d)

수치는 스크립트에 박아 넣지 말고 `params`에서 읽는다. 그래야 문제의 숫자를 바꾸면 그림도 따라 바뀐다.

확인 스크립트(`solution_check`)에서는 문제의 정답도 읽을 수 있다:

    from xcram_fig import params, answer
    got = int(params["base"], 16) + 4 * params["type"]
    assert f"0x{got:08X}" in answer["text"], hex(got)
"""

from __future__ import annotations

import json
import os

OUT = os.environ.get("XCRAM_OUT", "figure.svg")
params: dict = json.loads(os.environ.get("XCRAM_PARAMS", "{}"))
answer: dict = json.loads(os.environ.get("XCRAM_ANSWER", "{}"))  # 확인 스크립트에서만 채워진다

FONT_SIZE = 8.5  # 본문 9.5pt보다 한 단계 작게
LINE_WIDTH = 1.1
MAX_WIDTH_PT = int(os.environ.get("XCRAM_MAX_WIDTH", "225"))  # 그림이 들어갈 수 있는 폭


def pt(width: float, height: float) -> tuple[float, float]:
    """pt 단위 크기를 matplotlib figsize(인치)로 바꾼다."""
    return (width / 72, height / 72)


def pyplot():
    """인쇄용으로 설정한 matplotlib.pyplot. 글자는 SVG 텍스트로 남아 문제집 글꼴로 찍힌다."""
    import warnings

    import matplotlib

    matplotlib.use("svg")
    import matplotlib.pyplot as plt

    # 한글 글리프가 없다는 경고는 무시한다. 글자는 Typst가 그린다.
    warnings.filterwarnings("ignore", message=".*Glyph.*missing from.*")
    plt.rcParams.update({
        "svg.fonttype": "none",
        "svg.hashsalt": "xcram",  # 요소 id를 실행할 때마다 같게
        "font.size": FONT_SIZE,
        "axes.linewidth": 0.8,
        "lines.linewidth": LINE_WIDTH,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "grid.linewidth": 0.3,
        "grid.color": "0.6",
        "axes.prop_cycle": matplotlib.cycler(color=["black", "0.45"], linestyle=["-", "--"]),
        "legend.frameon": False,
        "axes.unicode_minus": False,
    })
    return plt


def drawing(**config):
    """인쇄용으로 설정한 schemdraw.Drawing."""
    import schemdraw

    schemdraw.use("svg")
    d = schemdraw.Drawing(show=False)
    d.config(**{"unit": 2, "fontsize": FONT_SIZE, "lw": LINE_WIDTH, **config})
    return d


def save(obj) -> None:
    """matplotlib Figure 또는 schemdraw Drawing을 SVG로 저장한다."""
    if hasattr(obj, "savefig"):
        obj.savefig(OUT, format="svg", bbox_inches="tight", pad_inches=0.03, metadata={"Date": None})
    elif hasattr(obj, "save"):
        obj.save(OUT)
    else:
        raise TypeError(f"저장할 수 없는 객체: {type(obj).__name__}")
