// 문제집 본체. 문제 JSON을 직접 읽어 조판한다. 스타일(lib.typ)에 따라 판이 달라진다.
//
// 입력: mode = exam(문제편) | solutions(정답·해설편), style, lang, font

#import "lib.typ": *

#let mode = sys.inputs.at("mode", default: "exam")
#let wb = load-workbook()
// 글꼴은 빌드가 골라 쉼표로 이어 넘긴다 (앞의 것에 없는 글자는 뒤의 것으로 찍힌다).
#let font = sys.inputs.at("font", default: "Pretendard").split(",")
#let items = entries(wb)
#let mode-label = if mode == "solutions" { labels.solutions } else { labels.exam }
#let page-total = context counter(page).final().first()

#set document(title: wb.title + " — " + mode-label)

// ── csat: 첫 쪽 머리 ────────────────────────────────────────
#let csat-title = block(width: inner-width, {
  grid(
    columns: (1fr, auto, 1fr),
    align: horizon,
    align(left, box(stroke: 1pt, radius: 3pt, inset: (x: 9pt, y: 6pt), text(weight: "bold", size: 10.5pt, mode-label))),
    align(center, {
      if "subtitle" in wb { text(size: 8pt, wb.subtitle); linebreak() }
      text(size: 17pt, weight: "bold", tracking: 0.5pt, wb.title)
    }),
    align(right, table(
      columns: (auto, 24mm), stroke: 0.6pt, inset: (x: 5pt, y: 4pt), align: center + horizon,
      text(size: 8pt, labels.name), [], text(size: 8pt, labels.student-id), [],
    )),
  )
  v(5pt)
  line(length: 100%, stroke: 1.6pt)
  v(-9pt)
  line(length: 100%, stroke: 0.5pt)
})
#let title-clearance = 5mm

#set page(
  paper: "a4",
  margin: (x: style.margin-x, top: style.margin-top, bottom: style.margin-bottom),
  columns: style.columns,
  header: if style-name == "csat" {
    context if here().page() > 1 {
      set text(size: 8.5pt)
      grid(columns: (1fr, auto, 1fr), align: bottom,
        [], [#text(weight: "bold", wb.title) #h(0.5em) #mode-label], [])
      v(-6pt)
      line(length: 100%, stroke: 0.6pt)
    }
  },
  footer: if style-name == "csat" {
    context align(center, box(stroke: 0.6pt, inset: (x: 9pt, y: 3.5pt), text(size: 8.5pt, weight: "bold")[
      #counter(page).display() #h(0.4em) #text(weight: "regular")[/] #h(0.4em) #page-total
    ]))
  } else if style-name == "plain" {
    context align(center, text(size: 8pt, fill: luma(40%), counter(page).display("1 / 1", both: true)))
  } else {
    context align(center, text(size: 8pt, fill: luma(35%))[
      #wb.title · #mode-label #h(1em) #counter(page).display("1 / 1", both: true)
    ])
  },
  // csat: 두 단 사이의 세로선. 첫 쪽은 머리 아래에서 시작한다.
  background: if style.divider {
    context {
      let y0 = style.margin-top + if here().page() == 1 { measure(csat-title).height + title-clearance } else { 0mm }
      place(top + center, dy: y0, line(angle: 90deg, length: 297mm - y0 - style.margin-bottom, stroke: 0.5pt))
    }
  },
)
#set columns(gutter: style.gutter)
#show: base-text.with(font)

// ── 머리 ────────────────────────────────────────────────────
#if style-name == "csat" {
  place(top + center, float: true, scope: "parent", clearance: title-clearance, csat-title)
} else if style-name == "plain" {
  align(center, {
    text(size: 13.5pt, weight: "bold", wb.title)
    if mode == "solutions" { h(0.6em); text(size: 11pt, mode-label) }
    if "subtitle" in wb { linebreak(); v(-0.1em); text(size: 8.5pt, fill: luma(35%), wb.subtitle) }
  })
  v(2.2em)
} else {
  place(top + center, float: true, scope: "parent", clearance: 1.6em, block(
    width: 100%,
    inset: (bottom: 8pt),
    stroke: (bottom: 1.2pt),
    {
      text(size: 16pt, weight: "bold", wb.title)
      h(0.8em)
      text(size: 11pt, mode-label)
      if "subtitle" in wb {
        linebreak()
        v(-0.2em)
        text(size: 9pt, fill: luma(35%), wb.subtitle)
      }
    },
  ))
}

#if mode == "solutions" { answer-table(items) }

#for e in items {
  if e.first and style.sections { section-title(e.section) }
  if mode == "solutions" {
    solution(e.q, e.number, section: e.section)
  } else {
    question(e.q, e.number, section: e.section)
    // csat: 문제 사이의 빈 공간을 단 높이에 맞춰 벌린다 (풀이 공간)
    // (블록 사이의 기본 간격은 늘어나는 공백 옆에서 사라지므로 최소 간격을 따로 준다)
    if style.spread { v(1.5em); v(1fr) }
  }
}

#if style-name == "csat" and mode == "exam" {
  block(width: 100%, stroke: 0.6pt, inset: 8pt, breakable: false)[
    #text(weight: "bold")[\* #labels.check-title] \
    #text(size: 0.92em)[○ #labels.check-body]
  ]
}
