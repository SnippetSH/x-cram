// 요약집에서 쓰는 부품. 토픽 파일(work/summary/NN-이름.typ) 첫 줄에서 불러온다:
//
//   #import "/.xcram/summary-lib.typ": *
//   #topic("Bit-banding", grade: "A")
//   ...

#let lang = sys.inputs.at("lang", default: "ko")

#let labels = (
  ko: (key: "핵심", trap: "주의", asked: "출제", title: "요약"),
  en: (key: "Key", trap: "Watch out", asked: "Asked", title: "Summary"),
).at(lang)

// 토픽 제목. grade는 A(여러 단서가 가리킴) / B(단서 하나) / C(단서 없음).
#let topic(title, grade: none) = block(width: 100%, sticky: true, above: 1.4em, below: 0.9em, inset: (bottom: 3pt), stroke: (bottom: 0.8pt), {
  text(weight: "bold", size: 11pt, title)
  if grade != none {
    h(0.5em)
    box(inset: (x: 4pt, y: 1.5pt), radius: 2pt, fill: if grade == "A" { black } else if grade == "B" { luma(45%) } else { luma(75%) }, text(size: 7pt, weight: "bold", fill: white, grade))
  }
})

// 강의자료 출처. #src("Lecture_4", 12, 13)
#let src(file, ..pages) = text(size: 6.5pt, fill: luma(45%))[\[#file p.#pages.pos().map(str).join(",")\]]

// 이 내용을 물은 시험 단서. #ev("2022-2-mid-3")
#let ev(..ids) = box(inset: (x: 3pt, y: 1pt), radius: 2pt, stroke: 0.4pt + luma(40%), text(size: 6.5pt)[#labels.asked: #ids.pos().join(", ")])

#let callout(label, body, paint) = block(width: 100%, inset: (left: 7pt, rest: 4pt), stroke: (left: 2pt + paint), fill: luma(96%), above: 0.8em, below: 0.8em)[
  #text(weight: "bold", size: 8pt, label) #h(0.3em) #body
]

// 꼭 외울 것
#let key(body) = callout(labels.key, body, black)

// 헷갈리기 쉬운 것, 함정
#let trap(body) = callout(labels.trap, body, luma(50%))

// 그림. 경로는 과목 폴더 기준. #fig("assets/summary/memory-map.svg", caption: [...])
#let fig(path, caption: none, width: auto) = block(width: 100%, above: 0.9em, below: 0.9em, align(center, {
  image("/" + path, width: width)
  if caption != none { v(-0.2em); text(size: 7.5pt, fill: luma(30%), caption) }
}))
