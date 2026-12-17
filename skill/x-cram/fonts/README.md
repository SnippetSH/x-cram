# 글꼴

스킬에 묶여 있는 글꼴 (모두 원본 그대로):

| 폴더 | 글꼴 | 쓰이는 스타일 | 라이선스 | 출처 |
|---|---|---|---|---|
| `pretendard/` | Pretendard (Regular, Bold) | `workbook`, `plain` | SIL OFL 1.1 (`OFL.txt`) | https://github.com/orioncactus/pretendard |
| `chosun-sinmyeongjo/` | 조선신명조 (Regular) | `csat` | 조선일보 전용서체 안내 (`LICENSE.txt`) | 조선일보사 |
| `chosun-gulgeunmyeongjo/` | 조선굵은명조 (Regular) | `csat`의 굵은 글씨와 큰 제목 | 조선일보 전용서체 안내 (`LICENSE.txt`) | 조선일보사 |
| `noto-serif-kr/` | Noto Serif KR (Regular, Bold) | `csat`에서 조선 글꼴에 없는 글자 | SIL OFL 1.1 (`OFL.txt`) | https://github.com/notofonts/noto-cjk |

각 폴더의 라이선스 파일은 글꼴을 다시 배포할 때 함께 둔다.
조선신명조와 조선굵은명조는 무료로 배포할 수 있지만 **대가를 받거나 고쳐서 팔 수 없고, 배포된 형태 그대로 써야 한다.** 글꼴 파일을 변환하거나 글자를 덜어 내지 않는다. 조선신명조에는 굵은 굵기가 없어서 굵은 글씨는 조선굵은명조로 찍는다.
이 글꼴들의 라이선스는 스킬의 다른 파일과 별개다.

## 다른 글꼴 쓰기

- 글꼴 파일(`.ttf` / `.otf` / `.ttc`)을 **과목 폴더의 `fonts/`** 에 넣으면 그 과목은 그 글꼴로 조판된다.
- 컴퓨터에 이미 깔린 글꼴은 `workbook.json`에 `"font": "글꼴 이름"`으로 적는다.
- `xcram fonts <과목 폴더>`가 글꼴 이름, 굵은 굵기·한글 유무, 스타일별로 실제 쓰일 글꼴을 알려준다.

남에게 받은 글꼴이나 재배포가 허용되지 않는 글꼴은 이 폴더(배포되는 스킬)에 넣지 말고 과목 폴더에 둔다.
