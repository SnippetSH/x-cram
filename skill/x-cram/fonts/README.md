# 글꼴

스킬에 묶여 있는 글꼴 (둘 다 SIL Open Font License 1.1, 원본 그대로):

| 폴더 | 글꼴 | 쓰이는 스타일 | 출처 |
|---|---|---|---|
| `pretendard/` | Pretendard (Regular, Bold) | `workbook`, `plain` | https://github.com/orioncactus/pretendard |
| `noto-serif-kr/` | Noto Serif KR (Regular, Bold) | `csat` | https://github.com/notofonts/noto-cjk |

각 폴더의 `OFL.txt`가 그 글꼴의 라이선스 전문이다. 글꼴을 다시 배포할 때는 이 파일을 함께 둔다.
이 글꼴들의 라이선스는 스킬의 다른 파일과 별개다.

## 다른 글꼴 쓰기

- 글꼴 파일(`.ttf` / `.otf` / `.ttc`)을 **과목 폴더의 `fonts/`** 에 넣으면 그 과목은 그 글꼴로 조판된다.
- 컴퓨터에 이미 깔린 글꼴은 `workbook.json`에 `"font": "글꼴 이름"`으로 적는다.
- `xcram fonts <과목 폴더>`가 글꼴 이름, 굵은 굵기·한글 유무, 스타일별로 실제 쓰일 글꼴을 알려준다.

남에게 받은 글꼴이나 재배포가 허용되지 않는 글꼴은 이 폴더(배포되는 스킬)에 넣지 말고 과목 폴더에 둔다.
