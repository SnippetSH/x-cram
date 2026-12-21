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

// ── csat: 머리와 꼬리 ───────────────────────────────────────
// 수능·모의평가 문제지 꼴. 본문 흐름과 상관없이 종이의 정해진 자리에 찍는다 (page의 background).
//   첫 쪽    시험 이름 / 둥근 칸(교시·회차) + 큰 제목(과목) + 쪽 번호 / 가로선
//   다음 쪽  작은 제목 + 쪽 번호(짝수 쪽은 왼쪽, 홀수 쪽은 오른쪽) / 가로선
//   꼬리     빗금 칸(현재 쪽 / 전체 쪽), 그 아래 안내 한 줄
// workbook.json의 "csat"(area, subject, session, note)이 있으면 그것으로, 없으면 title·subtitle로 채운다.

#let head = wb.at("csat", default: (:))
#let first-rule = 38mm // 첫 쪽 가로선의 높이
#let next-rule = 25mm // 다음 쪽부터

// 폭을 넘는 글은 넘치지 않을 만큼만 줄인다. body: 배율 → 내용
#let fit(width, body) = context {
  let natural = measure(body(1)).width
  body(calc.min(1, width / natural))
}

#let csat-title(main-size, sub-size, width) = fit(width, k => {
  set text(weight: "bold") // 조선신명조면 base-text의 규칙에 따라 조선굵은명조로 찍힌다
  // 제목은 본문의 굵은 글씨보다 더 무겁게 보이도록 획을 조금 덧댄다
  let heavy(size, body) = text(size: size * k, stroke: 0.022em + black, body)
  if "area" in head {
    heavy(main-size, head.area)
    if "subject" in head { heavy(sub-size, [ (#head.subject)]) }
  } else {
    heavy(main-size, head.at("subject", default: wb.title))
  }
})

// 시험 이름 줄. 큰 제목이 title 그대로면 겹치므로 subtitle을 올린다.
#let paper-label = if mode == "solutions" { labels.solutions } else { labels.exam-paper }
#let names-exam = "area" in head or "subject" in head
#let top-line = if names-exam {
  wb.title + " " + paper-label
} else { wb.at("subtitle", default: none) }

#let foot-line = {
  let note = if "note" in head { head.note } else if names-exam { wb.at("subtitle", default: none) }
  let counts = (labels.counts)(items.len(), items.map(e => e.q.at("points", default: 0)).sum(default: 0))
  (note, counts, if mode == "solutions" { labels.solutions }).filter(x => x != none).join([ · ])
}

#let csat-frame = context {
  let n = counter(page).get().first()
  let first = n == 1
  let rule = if first { first-rule } else { next-rule }
  let right-edge = 210mm - style.margin-x
  // 세로 가운데가 y에 오도록 본문 폭의 칸에 놓는다
  let row(y, where, body) = place(top + left, dx: style.margin-x, dy: y - 6mm, box(width: inner-width, height: 12mm, align(where + horizon, body)))
  let page-number = text(size: 18pt, weight: "bold", str(n))

  if first {
    if top-line != none { row(18.1mm, center, fit(inner-width, k => text(size: 12.2pt * k, top-line))) }
    row(28.8mm, left, box(width: 22mm, height: 9mm, stroke: 0.5pt, radius: 4.5mm, align(center + horizon, fit(18mm, k =>
      text(size: 10.5pt * k, weight: "bold", head.at("session", default: paper-label))))))
    row(28.8mm, center, csat-title(22pt, 16.5pt, inner-width - 52mm))
    row(28.8mm, right, page-number)
  } else {
    row(19.5mm, center, csat-title(15.5pt, 11.5pt, inner-width - 30mm))
    row(19.5mm, if calc.even(n) { left } else { right }, page-number)
  }
  place(top + left, line(start: (style.margin-x, rule), end: (right-edge, rule), stroke: 0.7pt))
  place(top + left, line(start: (105mm, rule), end: (105mm, 297mm - style.margin-bottom), stroke: 0.5pt))

  place(top + left, dx: 96mm, dy: 276.5mm, box(width: 18mm, height: 7mm, stroke: 0.4pt, {
    set text(size: 8pt, weight: "bold")
    place(line(start: (0mm, 7mm), end: (18mm, 0mm), stroke: 0.4pt))
    place(top + left, dx: 1.5mm, dy: 0.9mm, str(n))
    place(bottom + right, dx: -1.5mm, dy: -0.9mm, page-total)
  }))
  row(288.2mm, center, fit(inner-width, k => text(size: 7.5pt * k, fill: luma(30%), foot-line)))
}

#set page(
  paper: "a4",
  margin: (x: style.margin-x, top: style.margin-top, bottom: style.margin-bottom),
  columns: style.columns,
  // csat의 머리·꼬리는 background에 있다
  footer: if style-name == "plain" {
    context align(center, text(size: 8pt, fill: luma(40%), counter(page).display("1 / 1", both: true)))
  } else if style-name != "csat" {
    context align(center, text(size: 8pt, fill: luma(35%))[
      #wb.title · #mode-label #h(1em) #counter(page).display("1 / 1", both: true)
    ])
  },
  background: if style-name == "csat" { csat-frame },
)
#set columns(gutter: style.gutter)
#show: base-text.with(font)

// ── 머리 ────────────────────────────────────────────────────
#if style-name == "csat" {
  // 첫 쪽은 머리가 더 높으므로 그만큼 본문을 내린다
  place(top + center, float: true, scope: "parent", clearance: 0pt, block(height: first-rule - next-rule, width: 100%))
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

#if mode == "exam" and style.per-column != none {
  // 단마다 문제 수를 제한하고, 남는 높이를 문제 사이에 고루 벌린다 (풀이 공간).
  // (블록 사이의 기본 간격은 늘어나는 공백 옆에서 사라지므로 최소 간격을 따로 준다)
  let min-gap = 1.5 * style.size
  let room(i) = 297mm - style.margin-top - style.margin-bottom - if i < style.columns { first-rule - next-rule } else { 0mm }
  // 단보다 긴 문제는 조각으로 나뉘어 다음 단으로 이어지고, 이어지는 단 끝에 "(다음 단에 계속)"이 찍힌다.
  context {
    let packed = pack-columns(items, room, min-gap)
    for f in packed.fits [#metadata(f) <fit>]
    for (i, col) in packed.cols.enumerate() {
      if i > 0 { colbreak() }
      for p in col {
        let e = p.e
        if p.from == none {
          question(e.q, e.number, section: e.section, tag: e.tag)
        } else {
          question-piece(e.q, e.number, stem-groups(e.q.stem), p.from, p.to, section: e.section, tag: e.tag,
            spread: if p.spread { min-gap })
        }
        if p.cont {
          v(1fr)
          continue-note
        } else {
          v(min-gap)
          v(1fr)
        }
      }
    }
  }
} else {
  for e in items {
    if e.first and style.sections { section-title(e.section) }
    if mode == "solutions" {
      solution(e.q, e.number, section: e.section)
    } else {
      question(e.q, e.number, section: e.section, tag: e.tag)
    }
  }
}

#if style-name == "csat" and mode == "exam" {
  block(width: 100%, stroke: 0.6pt, inset: 8pt, breakable: false)[
    #text(weight: "bold")[\* #labels.check-title] \
    #text(size: 0.92em)[○ #labels.check-body]
  ]
}
