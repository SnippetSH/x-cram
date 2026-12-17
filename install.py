#!/usr/bin/env python3
"""x-cram 스킬을 에이전트가 찾는 위치에 설치한다.

    uv run --no-project python install.py                 # 내 계정에 설치: 아래 에이전트 모두
    uv run --no-project python install.py --target NAME   # 한 에이전트용으로만 설치: claude | codex | antigravity (agy) | all(기본)
    uv run --no-project python install.py --project DIR   # 그 프로젝트에만 설치 (DIR/.claude/skills, DIR/.agents/skills)
    uv run --no-project python install.py --dest PATH     # 원하는 폴더에 설치 (PATH/x-cram)
    uv run --no-project python install.py --link          # 복사 대신 링크 (이 저장소를 고치면 바로 반영. 개발용)
    uv run --no-project python install.py --uninstall     # 지우기

설치되는 것은 skill/x-cram 폴더 하나다. 도구·템플릿·스키마가 모두 그 안에 있다.

  --target                    설치 위치                  부르는 법
  claude                      ~/.claude/skills/x-cram    /x-cram
  antigravity, agy, agent     ~/.agents/skills/x-cram    /x-cram
  codex                       ~/.agents/skills/x-cram    $x-cram

에이전트가 사용자의 부탁으로 설치한다면: 자신이 위의 어느 에이전트인지 보고 그 --target을 고른다.
Claude Code가 아니고 .agents/skills를 읽는 에이전트면 agent, 확실하지 않으면 --target 없이(all) 설치한다.
사용자가 대상을 말했으면 그것을 따른다.

필요한 프로그램: uv (https://docs.astral.sh/uv/), typst (https://typst.app)
위 명령의 python은 uv가 알아서 준비한다. 파이썬이 이미 있으면 `python3 install.py`(Windows는 `python install.py`)로 실행해도 된다.
설치 뒤 `/x-cram` 을 부르면 스킬이 먼저 설치 상태를 점검한다.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent / "skill" / "x-cram"
SKIP = shutil.ignore_patterns(".venv", "__pycache__", "*.pyc", ".DS_Store", "build", ".xcram")

CLAUDE, AGENTS = ".claude", ".agents"
TARGETS = {
    "all": (CLAUDE, AGENTS),
    "claude": (CLAUDE,),
    **dict.fromkeys(("codex", "antigravity", "agy", "agent"), (AGENTS,)),
}
HOW_TO_CALL = {CLAUDE: "Claude Code에서 /x-cram", AGENTS: "Antigravity에서 /x-cram, Codex에서 $x-cram"}


def targets(opts) -> list[Path]:
    if opts.dest:
        return [opts.dest.expanduser().resolve() / "x-cram"]
    base = opts.project.expanduser().resolve() if opts.project else Path.home()
    return [base / folder / "skills" / "x-cram" for folder in TARGETS[opts.target or "all"]]


def remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def main() -> int:
    ap = argparse.ArgumentParser(description="x-cram 스킬 설치")
    ap.add_argument("--target", choices=TARGETS, help="이 에이전트용으로만 설치 (기본 all: 모두)")
    ap.add_argument("--project", type=Path, help="이 프로젝트 폴더에만 설치")
    ap.add_argument("--dest", type=Path, help="이 폴더 아래에 x-cram/ 으로 설치")
    ap.add_argument("--link", action="store_true", help="복사 대신 심볼릭 링크")
    ap.add_argument("--uninstall", action="store_true", help="설치한 스킬 지우기")
    opts = ap.parse_args()
    if opts.dest and opts.target:
        ap.error("--dest는 설치할 폴더를 직접 정하므로 --target과 함께 쓸 수 없다")

    if not (SRC / "SKILL.md").is_file():
        sys.exit(f"오류  {SRC} 에 SKILL.md가 없다")

    for target in targets(opts):
        if opts.uninstall:
            if target.exists() or target.is_symlink():
                remove(target)
                print(f"지움    {target}")
            continue
        remove(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        if opts.link:
            target.symlink_to(SRC, target_is_directory=True)
            print(f"링크    {target} → {SRC}")
        else:
            shutil.copytree(SRC, target, ignore=SKIP)
            print(f"설치    {target}")

    if not opts.uninstall:
        missing = [name for name in ("uv", "typst") if shutil.which(name) is None]
        if missing:
            print(f"\n아직 없는 프로그램: {', '.join(missing)}")
            print("  uv     https://docs.astral.sh/uv/getting-started/installation/")
            print("  typst  macOS: brew install typst · Windows: winget install --id Typst.Typst · 그 밖: https://github.com/typst/typst/releases")
        if not opts.dest:
            print("\n부르는 법: " + ", ".join(HOW_TO_CALL[folder] for folder in TARGETS[opts.target or "all"]))
        print("열려 있던 세션은 새로 시작해야 스킬이 보인다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
