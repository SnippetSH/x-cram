# 문제 고치기

문제집 PDF는 고치지 않는다. JSON을 고치고 다시 빌드한다.

1. **문제 찾기.** 사용자가 번호로 말하면 `build/manifest.json`에서 id를 찾는다 (다른 세트의 번호라면 `build/<세트>/manifest.json`. 세트가 여럿이면 어느 것인지 확인한다). id(`q-0031`)로 말하면 그대로.
2. **그 파일 하나만 읽는다**: `questions/q-XXXX.json`. 다른 문제 파일은 열지 않는다.
3. **고친다.** 내용을 바꿨으면 `rev` +1. 본문은 Typst 마크업 ([authoring.md](authoring.md)).
   - 수치를 바꾸면 `params`, 본문, 정답, 해설을 함께 맞춘다. 그림은 `params`를 읽으므로 빌드 때 다시 만들어진다.
   - 손으로 쓴 SVG는 `assets/q-XXXX/`의 파일을 고친다.
4. **빌드.**
   ```bash
   xcram build <과목 폴더>
   ```
   그 문제만 다시 검사된다. `build/preview/q-XXXX.png`를 열어 확인한다.
5. **다시 검증.** 내용이 바뀌면 그 문제의 검증 기록은 무효가 된다. [verify.md](verify.md)를 그 문제에만 돌린다:
   ```bash
   xcram verify prepare <과목 폴더> q-XXXX
   ```
   오타·띄어쓰기처럼 뜻이 안 바뀌는 수정도 기록은 무효가 되므로 다시 통과시켜야 한다.
   해설·`sources`만 고쳤으면 가리고 풀기(`blind_solve`)와 원문 대조(`transcription`) 기록은 남는다. `xcram verify status`에 나오는 남은 것만 한다.
   고친 문제의 `status`는 다음 빌드에서 `draft`로 돌아간다 (손으로 바꾸지 않는다).

**더 어렵게 / 더 쉽게**: [generate.md](generate.md)의 "어렵게 만드는 법"으로 내용을 고치고 `difficulty`를 새로 매긴다.
내용이 바뀌었으므로 위 3~5대로 `rev` +1, 다시 검증한다. 난이도 표시(`difficulty`)만 고치는 것은 검증 기록에 영향이 없다.
문제집 전체가 쉽다는 말이면 고치지 말고 더 어려운 회차를 낸다 ([rounds.md](rounds.md)의 "난이도 바꾸기").

순서 바꾸기, 빼기, 섹션 옮기기는 `workbook.json`만 고친다. 문제 파일은 그대로 두고, 검증 기록도 유지된다.
문제를 새로 추가할 때는 [generate.md](generate.md)와 [authoring.md](authoring.md)를 따른다.

**글꼴 바꾸기**는 SKILL.md의 "글꼴"을 따른다.

**스타일 바꾸기**는 `workbook.json`의 `style`(`workbook` / `csat` / `plain`)만 고치고 빌드한다. 한 번만 다른 스타일로 뽑으려면 `xcram build <과목 폴더> --style csat`, 셋 다 보려면 `--all-styles`. `csat`의 머리·꼬리 글은 `workbook.json`의 `csat`으로 바꾼다 ([generate.md](generate.md) 3절). `csat`에서 풀이 공간을 늘리거나 줄이려면 문제의 `work`를 고친다 ([authoring.md](authoring.md)의 "계산량").
