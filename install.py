#!/usr/bin/env python3
"""x-cram과 x-tutor 스킬을 에이전트가 찾는 위치에 설치한다.

    uv run --no-project python install.py                 # 내 계정에 설치: 아래 에이전트 모두
    uv run --no-project python install.py --target NAME   # 한 에이전트용으로만 설치: claude | codex | antigravity (agy) | all(기본)
    uv run --no-project python install.py --project DIR   # 그 프로젝트에만 설치 (DIR/.claude/skills, DIR/.agents/skills)
    uv run --no-project python install.py --dest PATH     # 원하는 폴더에 설치 (PATH/x-cram, PATH/x-tutor)
    uv run --no-project python install.py --link          # 복사 대신 링크 (이 저장소를 고치면 바로 반영. 개발용)
    uv run --no-project python install.py --uninstall     # 지우기

설치되는 것은 skill/ 아래의 두 폴더다. 둘은 항상 같은 곳에 나란히 설치된다.
  x-cram    요약집·예상 문제집·기출 재조판. 도구·템플릿·스키마·글꼴이 모두 이 안에 있다
  x-tutor   질문에 답하는 튜터. 문서만 들어 있고 도구는 옆의 x-cram 폴더 것을 쓴다 (x-tutor는 x-cram에 기댄다. 튜터만 쓰더라도 둘 다 설치된다)

  --target                    설치 위치                      부르는 법
  claude                      ~/.claude/skills/<스킬>        /x-cram, /x-tutor
  antigravity, agy, agent     ~/.agents/skills/<스킬>        /x-cram, /x-tutor
  codex                       ~/.agents/skills/<스킬>        $x-cram, $x-tutor

에이전트가 사용자의 부탁으로 설치한다면: 자신이 위의 어느 에이전트인지 보고 그 --target을 고른다.
Claude Code가 아니고 .agents/skills를 읽는 에이전트면 agent, 확실하지 않으면 --target 없이(all) 설치한다.
사용자가 대상을 말했으면 그것을 따른다.

필요한 프로그램: uv (https://docs.astral.sh/uv/), typst (https://typst.app)
위 명령의 python은 uv가 알아서 준비한다. 파이썬이 이미 있으면 `python3 install.py`(Windows는 `python install.py`)로 실행해도 된다.
설치 뒤 `/x-cram` 을 부르면 스킬이 먼저 설치 상태를 점검한다. typst는 x-cram에만 필요하다 (x-tutor는 uv만 있으면 된다).
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "skill"
SKILLS = ("x-cram", "x-tutor")  # x-tutor는 옆에 설치된 x-cram의 도구를 쓴다. 둘을 떼어 설치하지 않는다
SKIP = shutil.ignore_patterns(".venv", "__pycache__", "*.pyc", ".DS_Store", "build", "output", ".xcram", "tests")

CLAUDE, AGENTS = ".claude", ".agents"
TARGETS = {
    "all": (CLAUDE, AGENTS),
    "claude": (CLAUDE,),
    **dict.fromkeys(("codex", "antigravity", "agy", "agent"), (AGENTS,)),
}
HOW_TO_CALL = {CLAUDE: "Claude Code에서 /x-cram, /x-tutor", AGENTS: "Antigravity에서 /x-cram, /x-tutor, Codex에서 $x-cram, $x-tutor"}


def targets(opts) -> list[Path]:
    """스킬 폴더들이 놓일 곳 (그 아래에 x-cram/, x-tutor/가 생긴다)."""
    if opts.dest:
        return [opts.dest.expanduser().resolve()]
    base = opts.project.expanduser().resolve() if opts.project else Path.home()
    return [base / folder / "skills" for folder in TARGETS[opts.target or "all"]]


def remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def main() -> int:
    ap = argparse.ArgumentParser(description="x-cram, x-tutor 스킬 설치")
    ap.add_argument("--target", choices=TARGETS, help="이 에이전트용으로만 설치 (기본 all: 모두)")
    ap.add_argument("--project", type=Path, help="이 프로젝트 폴더에만 설치")
    ap.add_argument("--dest", type=Path, help="이 폴더 아래에 x-cram/, x-tutor/ 로 설치")
    ap.add_argument("--link", action="store_true", help="복사 대신 심볼릭 링크")
    ap.add_argument("--uninstall", action="store_true", help="설치한 스킬 지우기")
    opts = ap.parse_args()
    if opts.dest and opts.target:
        ap.error("--dest는 설치할 폴더를 직접 정하므로 --target과 함께 쓸 수 없다")

    for name in SKILLS:
        if not (ROOT / name / "SKILL.md").is_file():
            sys.exit(f"오류  {ROOT / name} 에 SKILL.md가 없다")

    for parent in targets(opts):
        for name in SKILLS:
            src, target = ROOT / name, parent / name
            if opts.uninstall:
                if target.exists() or target.is_symlink():
                    remove(target)
                    print(f"지움    {target}")
                continue
            remove(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            if opts.link:
                target.symlink_to(src, target_is_directory=True)
                print(f"링크    {target} → {src}")
            else:
                shutil.copytree(src, target, ignore=SKIP)
                print(f"설치    {target}")
            launcher = target / "xcram"  # 짧은 실행 입구 (x-cram에만 있다). Windows에서 받은 저장소면 실행 권한이 빠져 있을 수 있다
            if launcher.is_file() and sys.platform != "win32":
                launcher.chmod(launcher.stat().st_mode | 0o111)

    if not opts.uninstall:
        missing = [name for name in ("uv", "typst") if shutil.which(name) is None]
        if missing:
            print(f"\n아직 없는 프로그램: {', '.join(missing)}")
            if "uv" in missing:
                print("  uv     https://docs.astral.sh/uv/getting-started/installation/  (두 스킬 모두 필요)")
            if "typst" in missing:
                print("  typst  macOS: brew install typst · Windows: winget install --id Typst.Typst · 그 밖: https://github.com/typst/typst/releases")
                print("         문제집을 조판하는 x-cram에만 필요하다. 튜터(x-tutor)만 쓸 거면 없어도 된다.")
        if not opts.dest:
            print("\n부르는 법: " + ", ".join(HOW_TO_CALL[folder] for folder in TARGETS[opts.target or "all"]))
        print("열려 있던 세션은 새로 시작해야 스킬이 보인다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
