# x-cram (개발 저장소)

강의자료 + 시험 단서 → 요약집과 예상 문제집을 만드는 에이전트 스킬의 소스.

- 배포되는 것은 `skill/x-cram/` 폴더 하나다. 스킬이 동작하는 데 필요한 것은 전부 그 안에 둔다.
  저장소의 다른 파일(`DESIGN.md`, `courses/`, 이 파일)을 스킬 문서에서 가리키지 않는다.
- 스킬의 입구는 `skill/x-cram/SKILL.md`, 단계별 절차는 `skill/x-cram/references/`.
- 도구는 스킬 폴더와 과목 폴더를 따로 다룬다. 과목 폴더는 어디에 있어도 되고, 템플릿은 빌드할 때
  과목 폴더의 `.xcram/`으로 복사된다 (Typst는 루트 밖의 파일을 읽지 못한다).
- 설계 배경은 `DESIGN.md`. 사용법은 `README.md`.

## 개발할 때

```bash
X=skill/x-cram
uv run --project $X $X/tools/xcram.py doctor
uv run --project $X $X/tools/xcram.py build courses/microprocessor --all-styles
python3 install.py --link        # ~/.claude/skills/x-cram 을 이 저장소로 링크
```

- 템플릿(`templates/*.typ`)을 고치면 세 스타일(`workbook`, `csat`, `plain`)을 모두 렌더해서 본다.
- 스킬 문서를 고치면, 이 저장소를 모르는 에이전트가 그 문서만 읽고 따라 할 수 있는지 확인한다.
- `courses/`는 실제 자료로 돌려 보는 곳이다. 강의자료와 족보가 들어가므로 git이 무시한다. 추적되는 파일(스킬 문서, 예시, 이 문서들)에 남의 강의자료·후기 원문이나 사람 이름을 옮겨 적지 않는다.
