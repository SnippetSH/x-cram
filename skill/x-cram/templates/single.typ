// 문제 1개만 조판한다. 문제별 문법 검사, 미리보기 PNG, 정답을 가린 풀이용 이미지에 쓴다.
// 고른 스타일의 단 너비와 같은 폭으로 그리므로 줄바꿈이 문제집과 같다.
//
// 입력: qid, part = both | question, style, lang, font

#import "lib.typ": *

#let qid = sys.inputs.at("qid")
#let wb = load-workbook()
// 글꼴은 빌드가 골라 쉼표로 이어 넘긴다 (앞의 것에 없는 글자는 뒤의 것으로 찍힌다).
#let font = sys.inputs.at("font", default: "Pretendard").split(",")
#let q = load-question(qid)

// 문제집에 들어 있으면 그 번호를, 아니면 "–"를 쓴다.
#let found = entries(wb).filter(e => e.q.id == qid)
#let number = if found.len() > 0 { found.first().number } else { "–" }
#let tag = if found.len() > 0 { found.first().tag }

#set page(width: column-width + 12mm, height: auto, margin: 6mm)
#show: base-text.with(font)

#question(q, number, tag: tag)
#if sys.inputs.at("part", default: "both") == "both" {
  line(length: 100%, stroke: (dash: "dashed", thickness: 0.5pt, paint: luma(50%)))
  v(0.6em)
  solution(q, number)
}
