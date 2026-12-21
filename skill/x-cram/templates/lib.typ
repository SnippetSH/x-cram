// x-cram 공통 조판 함수.
// 과목 폴더가 Typst 루트다: /workbook.json, /questions/q-0001.json, /assets/...
// 빌드가 이 파일들을 과목 폴더의 .xcram/ 에 복사해 놓고 컴파일한다. 여기서 고치지 말고 스킬의 templates/ 를 고친다.

#let circled = ("①", "②", "③", "④", "⑤", "⑥", "⑦", "⑧", "⑨", "⑩")

// ── 언어 ────────────────────────────────────────────────────
// workbook.json의 "lang"(ko | en, 기본 ko). 문제 본문은 JSON에 적힌 그대로 나오고,
// 여기서는 템플릿이 찍는 라벨만 바꾼다.

#let lang = sys.inputs.at("lang", default: "ko")

#let labels = (
  ko: (
    exam: "문제", solutions: "정답 및 해설", answer: "정답", model: "모범답안", rubric: "채점 기준",
    source: "출처", based: "바탕", essay: "서술", see: "해설 참고", explanation: "해설", blank: "답:", o: "O", x: "X",
    points: p => [\[#p;점\]], paren-points: p => [(#p;점)],
    origin: (variant: "변형", reconstructed: "복원", new: "신규", fusion: "융합", past: "기출"),
    answer-from: (given: "시험지 정답", inferred: "추정 정답", unknown: "정답 미확정"),
    no-source: "강의자료 근거 없음", out-of-scope: "강의 범위 밖",
    exam-paper: "문제지", counts: (n, p) => [#{n}문항 #{p}점], check-title: "확인 사항",
    check-body: "답안지의 해당란에 필요한 내용을 정확히 기입(표기)했는지 확인하시오.",
    continued-column: "(다음 단에 계속)", continued-page: "(다음 쪽에 계속)",
  ),
  en: (
    exam: "Problems", solutions: "Answers & Explanations", answer: "Answer", model: "Model answer", rubric: "Rubric",
    source: "Source", based: "Based on", essay: "Essay", see: "see below", explanation: "Explanation", blank: "Answer:", o: "T", x: "F",
    points: p => [\[#p pts\]], paren-points: p => [(#p points)],
    origin: (variant: "variant", reconstructed: "reconstructed", new: "new", fusion: "fusion", past: "past exam"),
    answer-from: (given: "official answer", inferred: "inferred answer", unknown: "answer not confirmed"),
    no-source: "no lecture source", out-of-scope: "outside lecture scope",
    exam-paper: "Problems", counts: (n, p) => [#n problems, #p points], check-title: "Before you hand in",
    check-body: "Check that every answer is written in the right place.",
    continued-column: "(continued in the next column)", continued-page: "(continued on the next page)",
  ),
).at(lang)

// 보기 기호: 한국어 ①②③, 영어 (A)(B)(C)
#let mark(i) = if lang == "en" { "(" + "ABCDEFGHIJ".at(i) + ")" } else { circled.at(i) }

// ── 스타일 ──────────────────────────────────────────────────
// workbook.json의 "style" 또는 빌드의 --style.
//   workbook  2단 문제집. 섹션 제목, 풀이 공간, 문제 id 표시
//   csat      모의고사 형식. 2단 + 가운데 세로선, 명조 계열, 배점은 발문 끝, 문제가 단을 채우도록 벌어짐
//   plain     1단 나열. 제목 아래로 문제만 차례로 (대학 기출 시험지 꼴)

#let style-name = sys.inputs.at("style", default: "workbook")

#let styles = (
  workbook: (
    columns: 2, margin-x: 15mm, margin-top: 16mm, margin-bottom: 18mm, gutter: 8mm,
    size: 9.5pt, leading: 0.7em, number-size: 9.5pt, number-width: 1.7em, gap: 2.2em,
    points: "start", ids: true, sections: true, per-column: none,
    answer-line: true, space-scale: 1, code-fill: luma(96%), code-stroke: none, highlight: true,
  ),
  csat: (
    columns: 2, margin-x: 15mm, margin-top: 28mm, margin-bottom: 26mm, gutter: 7mm,
    size: 10pt, leading: 0.82em, number-size: 11pt, number-width: 1.9em, gap: 2em,
    points: "end", ids: false, sections: false, per-column: ("none": 3, calc: 2, long: 1),
    answer-line: false, space-scale: 0, code-fill: none, code-stroke: 0.5pt + black, highlight: false,
  ),
  plain: (
    columns: 1, margin-x: 25mm, margin-top: 24mm, margin-bottom: 24mm, gutter: 0mm,
    size: 10.5pt, leading: 0.95em, number-size: 10.5pt, number-width: 2em, gap: 2.8em,
    points: "paren", ids: false, sections: false, per-column: none,
    answer-line: false, space-scale: 0.2, code-fill: none, code-stroke: 0.5pt + luma(35%), highlight: false,
  ),
)

#let style = styles.at(style-name)

#let inner-width = 210mm - 2 * style.margin-x
#let column-width = (inner-width - style.gutter * (style.columns - 1)) / style.columns

// ── 본문 마크업 ─────────────────────────────────────────────

// JSON 본문에서 쓸 수 있는 도우미. 예: "... 값은 #blank 이다."
#let blank = box(width: 3.5em, stroke: (bottom: 0.5pt), outset: (bottom: 1.5pt))
#let markup-scope = (blank: blank)

#let markup(s) = eval(s, mode: "markup", scope: markup-scope)

// ── 데이터 읽기 ─────────────────────────────────────────────

// 문제집 구성 파일. 기본은 /workbook.json, 다른 세트를 빌드할 때는 /sets/<이름>.json
#let load-workbook() = json(sys.inputs.at("workbook", default: "/workbook.json"))

#let load-question(id) = json("/questions/" + id + ".json")

#let is-past(q) = q.origin.kind == "past"

// 문제집 순서대로 (번호, 섹션 제목, 섹션 첫 문제 여부, 문제, 출처 표시)를 펼친다.
// numbering이 original이면 기출은 시험지의 원래 번호를, show_origin이면 기출 옆에 출처를 찍는다.
#let entries(wb) = {
  let out = ()
  let n = 0
  let original = wb.at("numbering", default: "sequential") == "original"
  let show-origin = wb.at("show_origin", default: false)
  for sec in wb.sections {
    let first = true
    for id in sec.questions {
      n += 1
      let q = load-question(id)
      let number = if original and is-past(q) { q.origin.number } else { n }
      let tag = if show-origin and is-past(q) { q.origin.label }
      out.push((number: number, section: sec.title, first: first, q: q, tag: tag))
      first = false
    }
  }
  out
}

// ── 부품 ────────────────────────────────────────────────────

#let id-tag(q) = text(size: 6pt, fill: luma(55%), font: "DejaVu Sans Mono", q.id)

// 기출 출처 표시: [2022-2 중간고사 6번]
#let origin-tag(label) = text(size: 0.78em, fill: luma(38%))[\[#label\]]

// width가 없으면 SVG에 적힌 크기 그대로(1 단위 = 1pt) 넣고, 단보다 넓을 때만 줄인다.
// 그래야 그림마다 글자 크기가 같다.
#let figure-image(path, f) = layout(size => {
  if "width" in f {
    image(path, width: f.width * 100%, alt: f.alt)
  } else {
    let natural = image(path, alt: f.alt)
    if measure(natural).width > size.width { image(path, width: 100%, alt: f.alt) } else { natural }
  }
})

#let figures(q, where) = {
  for f in q.at("figures", default: ()).filter(f => f.where == where) {
    block(width: 100%, above: 0.9em, below: 0.9em, align(center, figure-image("/" + f.file, f)))
  }
}

// 보기 길이에 따라 한 줄 / 3단 / 2단 / 세로로 배치한다.
#let choices-block(q) = layout(size => {
  let marks = q.choices.enumerate().map(((i, c)) => (mark(i), markup(c)))
  let gap = 0.8em.to-absolute()
  let widest = calc.max(..marks.map(((m, c)) => measure([#m#h(0.35em)#c]).width))
  let n = marks.len()
  let fits(k) = k <= n and widest * k + gap * (k - 1) <= size.width
  let cols = (n, 3, 2).find(fits)
  if cols == none { cols = 1 }
  grid(
    columns: (1fr,) * cols,
    column-gutter: gap,
    row-gutter: 0.8em,
    ..marks.map(((m, c)) => grid(columns: (auto, 1fr), column-gutter: 0.35em, m, c))
  )
})

#let answer-space(q) = {
  let default = (calc: 3.5, essay: 5, code: 5).at(q.type, default: 0)
  let cm = q.at("space", default: default) * style.space-scale
  if q.type == "ox" {
    align(right)[( #h(0.6em) #labels.o #h(0.6em) / #h(0.6em) #labels.x #h(0.6em) )]
  } else if q.type == "short" and style.answer-line {
    align(right)[#labels.blank #box(width: 9em, stroke: (bottom: 0.5pt), outset: (bottom: 1.5pt))]
  }
  if cm > 0 { v(cm * 1cm) }
}

// 배점이 없는 기출은 아무것도 찍지 않는다.
#let points-tag(q) = if "points" not in q { none } else if style.points == "paren" { (labels.paren-points)(q.points) } else { (labels.points)(q.points) }

// ── 문제 (문제편) ───────────────────────────────────────────

// 한 단의 높이 (csat 첫 쪽은 머리가 더 높아 이보다 낮다)
#let column-room = 297mm - style.margin-top - style.margin-bottom

// 지금 조판 중인 문제 id. 넘침 알림(<fit>)에 붙인다.
#let current-question = state("xcram-question", none)

// 발문 앞부분: 첫 문단 + 배점 + 나머지.
// 배점 위치: 발문 앞(workbook, plain) 또는 발문 끝(csat).
// 발문이 여러 문단이면(코드·표가 뒤따르면) 첫 문단 끝에 붙인다.
#let stem-head(q, s) = {
  if style.points != "end" {
    if "points" in q [#points-tag(q)#h(0.3em)]
    markup(s)
  } else {
    let parts = s.split("\n\n")
    markup(parts.first())
    if "points" in q [#h(0.3em)#box(points-tag(q))] // 배점이 줄 끝에서 쪼개지지 않게
    if parts.len() > 1 {
      parbreak()
      markup(parts.slice(1).join("\n\n"))
    }
  }
}

// 발문 뒤: 그림, 보기, 풀이 공간, 출처·id 표시
#let question-tail(q, tag) = {
  figures(q, "stem")
  if q.type == "mcq" {
    v(0.3em)
    choices-block(q)
  }
  answer-space(q)
  if tag != none or style.ids {
    align(right, {
      if tag != none { origin-tag(tag) }
      if tag != none and style.ids { h(0.6em) }
      if style.ids { id-tag(q) }
    })
  }
}

#let question-grid(number, body) = grid(
  columns: (style.number-width, 1fr),
  if number != none { text(weight: "bold", size: style.number-size)[#number.] },
  body,
)

// 빌드가 번호 ↔ id ↔ 쪽수 대응표를 뽑을 때 읽는다.
#let question-mark(q, number, section) = {
  current-question.update(q.id)
  context [#metadata((id: q.id, number: number, section: section, page: here().page())) <q>]
}

// ── 긴 문제 나누기 ──
// 단보다 긴 문제는 발문의 문단 경계에서만 끊는다. 코드 블록 안의 빈 줄, $·괄호의 짝이 안 맞는 곳에서는 끊지 않는다.
// 코드·표·목록·수식 문단은 앞 문단에 붙인다 (설명과 그 자료가 갈라지지 않게). 그림·보기·풀이 공간은 마지막 조각에 붙는다.
#let stem-groups(s) = {
  let paras = ()
  let cur = ()
  let fence = false
  for line in s.split("\n") {
    if line.trim().starts-with("```") { fence = not fence }
    if not fence and line.trim() == "" {
      if cur.len() > 0 { paras.push(cur.join("\n")); cur = () }
    } else { cur.push(line) }
  }
  if cur.len() > 0 { paras.push(cur.join("\n")) }
  // 코드(`...`, ```...```) 안의 $·괄호는 세지 않는다 (예: `lw $2, 0($1)`)
  let count(p, c) = {
    let t = p.replace(regex("```[\\s\\S]*?```|`[^`\n]*`"), "")
    t.matches(c).len() - t.matches("\\" + c).len()
  }
  let balanced(p) = calc.rem(count(p, "$"), 2) == 0 and (("(", ")"), ("[", "]"), ("{", "}")).all(((a, b)) => count(p, a) == count(p, b))
  let glue(p) = ("```", "#", "- ", "+ ", "$").any(m => p.starts-with(m))
  let groups = ()
  let open = false // 앞 조각의 짝이 아직 안 맞았다
  for p in paras {
    if groups.len() > 0 and (open or glue(p)) {
      groups.at(-1) = groups.last() + "\n\n" + p
    } else { groups.push(p) }
    open = not balanced(groups.last())
  }
  groups
}

// 소문항 머리: (a) (1) a. 1) (가) 가. ㄱ.
#let part-head = regex("^\\s*(\\([a-zA-Z0-9]{1,2}\\)|[a-zA-Z0-9]{1,2}\\)|[a-z]\\.\\s|\\([가-힣]\\)|[가-힣ㄱ-ㅎ]\\.\\s)")
#let is-part(g) = g.starts-with(part-head)

// 소문항 조각 수 (stem-groups 가운데 소문항 머리로 시작하는 것)
#let part-count(groups) = groups.filter(is-part).len()

// 발문 조각 from..to (끝 제외). 첫 조각에만 번호가 붙고, 마지막 조각에 그림·보기·풀이 공간이 붙는다.
// spread: 길이를 주면 이 단 안의 소문항 사이에 그만큼 + 남는 높이(1fr)를 둔다 (첫 소문항 앞에는 두지 않는다).
// 조각마다 따로 grid로 찍으므로 1fr이 단 안에서 늘어난다.
#let question-piece(q, number, groups, from, to, section: none, tag: none, spread: none) = {
  if from == 0 { question-mark(q, number, section) }
  for i in range(from, to) {
    if spread != none and i > from and is-part(groups.at(i)) and groups.slice(0, i).any(is-part) {
      v(spread)
      v(1fr)
    }
    question-grid(if i == 0 { number }, block(width: 100%, breakable: false, {
      if i == 0 { stem-head(q, groups.first()) } else { markup(groups.at(i)) }
      if i == groups.len() - 1 { question-tail(q, tag) }
    }))
  }
}

// 단을 넘는 문제를 이어 놓을 때 그 단 끝에 찍는 표시.
// (단 번호로 셈하지 않고 찍힌 자리로 정한다: 종이 가운데보다 오른쪽이면 마지막 단)
#let continue-note = context {
  let next-page = style.columns == 1 or here().position().x > 105mm
  align(right, text(size: 0.9em, if next-page { labels.continued-page } else { labels.continued-column }))
}

// 문제 하나. 한 단에 들어가면 쪼개지지 않는 블록이고, 단보다 길면 문단 경계에서 다음 단으로 이어진다
// (csat 문제편은 이 함수 대신 pack-columns가 나눈 조각을 놓는다).
#let question(q, number, section: none, tag: none) = context {
  let whole = question-grid(number, { stem-head(q, q.stem); question-tail(q, tag) })
  if measure(width: column-width, whole).height <= column-room {
    block(width: 100%, breakable: false, below: style.gap, { question-mark(q, number, section); whole })
  } else {
    let groups = stem-groups(q.stem)
    [#metadata((kind: "split", id: q.id, columns: none)) <fit>]
    block(width: 100%, breakable: true, below: style.gap, question-piece(q, number, groups, 0, groups.len(), section: section, tag: tag))
  }
}

// ── 단 채우기 (csat 문제편) ─────────────────────────────────
// 한 단에 놓는 문제 수를 계산량(work)에 따라 제한한다. 섞여 있으면 가장 엄한 제한을 따른다.

// 문제의 계산량: 문제 JSON의 work. 없으면 유형과 난이도로 짐작한다.
#let work-of(q) = q.at("work", default: if q.type != "calc" { "none" } else if q.at("difficulty", default: 3) >= 4 { "long" } else { "calc" })

// 문제를 순서대로 단에 나눠 담는다. room: 단 번호(0부터) → 쓸 수 있는 높이, gap: 문제 사이 최소 간격.
// context 안에서 부른다 (높이를 잰다). (cols: 단마다 조각 목록, fits: 넘침 알림)을 돌려준다. 조각: (e, from, to, cont)
//   from이 none이면 문제 전체, 아니면 발문 조각 from..to (stem-groups). cont: 문제가 다음 단으로 이어진다.
// 단 하나보다 긴 문제는 새 단 맨 위에서 시작해 문단 경계에서 다음 단으로 잇는다. 끝 조각이 놓인 단에는
// 계산량 제한과 높이가 허락하면 뒤 문제가 함께 놓인다. 조각은 쓰는 단들에 고르게 나누고, 단에 남는 높이는
// 소문항 사이에 나눠 둔다 (spread). 소문항이 3개 이상인데 그렇게 해도 마지막 단에 자리가 거의 없으면 단을 하나 더 쓴다.
#let split-min-free = 0.25 // 마지막 단에 이만큼(단 높이 비율)도 안 남으면 한 단 더
#let pack-columns(items, room, gap) = {
  let cols = ()
  let fits = () // 넘침 알림 (빌드가 <fit>으로 읽는다)
  let cur = ()
  let (cap, used) = (calc.inf, 0pt)
  for e in items {
    let limit = style.per-column.at(work-of(e.q))
    let h = measure(width: column-width, question(e.q, e.number, tag: e.tag)).height + gap
    let fresh = cols.len() + if cur.len() > 0 { 1 } else { 0 } // 새 단에서 시작하면 그 단 번호
    if h <= room(fresh) {
      if cur.len() > 0 and (cur.len() + 1 > calc.min(cap, limit) or used + h > room(cols.len())) {
        cols.push(cur)
        (cur, cap, used) = ((), calc.inf, 0pt)
      }
      cur.push((e: e, from: none, to: none, cont: false, spread: false))
      cap = calc.min(cap, limit)
      used += h
      continue
    }
    // 단보다 길다: 새 단에서 시작해 조각으로 나눈다
    if cur.len() > 0 {
      cols.push(cur)
      (cur, cap, used) = ((), calc.inf, 0pt)
    }
    let groups = stem-groups(e.q.stem)
    let n = groups.len()
    let piece-h(a, b) = measure(width: column-width, question-piece(e.q, e.number, groups, a, b, tag: e.tag)).height
    let note-h = measure(width: column-width, continue-note).height + gap
    let first = cols.len()
    // 단마다 높이 limit(none이면 단 높이) 이하로 앞에서부터 채운다 → (from, to) 목록. 한 단에 한 조각은 반드시 놓는다.
    let fill(limit) = {
      let out = ()
      let from = 0
      while from < n {
        let r = if limit == none { room(first + out.len()) } else { calc.min(limit, room(first + out.len())) }
        let to = from + 1
        while to < n and piece-h(from, to + 1) + (if to + 1 < n { note-h } else { gap }) <= r { to += 1 }
        out.push((from, to))
        from = to
      }
      out
    }
    let greedy = fill(none)
    // 소문항이 3개 이상인데 마지막 단에 남는 자리가 split-min-free보다 적으면 단을 하나 더 쓴다
    let (lf, lt) = greedy.last()
    let last-room = room(first + greedy.len() - 1)
    let free = last-room - piece-h(lf, lt) - gap
    let target = greedy.len() + if part-count(groups) >= 3 and free < split-min-free * last-room and n > greedy.len() { 1 } else { 0 }
    // 그 단 수 안에서 가장 높은 단이 가장 낮아지게 나눈다 (조각이 단마다 고르게 놓인다)
    let (lo, hi) = (0pt, calc.max(..range(target).map(i => room(first + i))))
    for _ in range(14) {
      let mid = (lo + hi) / 2
      if fill(mid).len() <= target { hi = mid } else { lo = mid }
    }
    let spans = fill(hi)
    for (i, (from, to)) in spans.enumerate() {
      let r = room(first + i)
      if piece-h(from, to) > r - (if to < n { note-h } else { 0pt }) {
        fits.push((kind: "block", id: e.q.id, ratio: piece-h(from, to) / r))
      }
      if to < n {
        cols.push(((e: e, from: from, to: to, cont: true, spread: true),))
      } else {
        cur = ((e: e, from: from, to: to, cont: false, spread: true),)
        (cap, used) = (limit, piece-h(from, to) + gap)
      }
    }
    let spans = spans.len()
    fits.push((kind: "split", id: e.q.id, columns: spans, ratio: h / room(fresh)))
  }
  if cur.len() > 0 { cols.push(cur) }
  (cols: cols, fits: fits)
}

// ── 정답·해설 (해설편) ──────────────────────────────────────

#let answer-short(q) = {
  let a = q.answer
  if q.type == "mcq" {
    let picks = if type(a.choice) == array { a.choice } else { (a.choice,) }
    picks.map(i => mark(i - 1)).join(", ")
  } else if q.type == "ox" {
    if a.ox { labels.o } else { labels.x }
  } else if q.type == "short" {
    markup(a.text)
  } else if q.type == "calc" {
    if "text" in a { markup(a.text) } else [#str(a.value)]
    if "unit" in a [#h(0.2em)#markup(a.unit)]
  } else {
    [#labels.essay]
  }
}

// 시험 문항 id → 읽을 수 있는 출처 ("2022-2 중간고사 6번"). 빌드가 work/exam_evidence.json에서 만들어 .xcram/에 둔다.
#let evidence-labels = json("/.xcram/evidence-labels.json").at(lang, default: (:))

// 강의자료 출처(파일별로 쪽을 묶는다)와, 바탕이 된 시험 단서가 있으면 그 id를 적는다.
// "복원"은 한 줄짜리 기억에서 되살린 문제라 실제 출제와 다를 수 있다는 표시다.
// 기출은 시험 이름과 정답의 출처(시험지 정답 / 추정 / 미확정)를 적는다. 강의 근거가 없으면 그렇다고 적는다.
#let sources-line(q) = text(size: 7pt, fill: luma(40%))[
  #let files = q.sources.map(s => s.file).dedup()
  #if files.len() > 0 [
    #labels.source: #files.map(f => [#f.replace(regex("\\.[A-Za-z]+$"), "") p.#q.sources.filter(s => s.file == f).map(s => str(s.page)).join(", ")]).join("; ")
  ] else if q.origin.at("no_lecture_source", default: false) [#labels.out-of-scope] else [#labels.no-source]
  #if is-past(q) [
    #h(0.6em) #labels.origin.past: #q.origin.label · #labels.answer-from.at(q.origin.answer_from)
  ] else {
    let based = q.origin.at("modeled_on", default: ()).map(id => evidence-labels.at(id, default: id))
    if based.len() > 0 [
      #h(0.6em) #labels.based: #based.join(", ") (#labels.origin.at(q.origin.kind))
    ]
  }
]

// 기출의 정답이 시험지에 있던 것이 아니면 정답 옆에 작게 밝힌다.
#let answer-note(q) = if is-past(q) and q.origin.answer_from != "given" {
  text(size: 0.8em, fill: luma(38%))[(#labels.answer-from.at(q.origin.answer_from))]
}

// 해설 문단 나누기. 코드 블록이 있거나 문단마다 $·괄호의 짝이 맞지 않으면(문단 경계가 수식·함수 안이면) 나누지 않는다.
#let split-paragraphs(s) = {
  if s.contains("```") { return none }
  let parts = s.split("\n\n").filter(p => p.trim() != "")
  if parts.len() < 2 { return none }
  let count(p, c) = p.matches(c).len() - p.matches("\\" + c).len()
  for p in parts {
    if calc.rem(count(p, "$"), 2) != 0 { return none }
    for (a, b) in (("(", ")"), ("[", "]"), ("{", "}")) {
      if count(p, a) != count(p, b) { return none }
    }
  }
  parts
}

// 해설 하나. 단 높이의 절반이 안 되는 해설은 통째로 한 단에 놓는다 (번호·정답 줄, 본문, 출처가 갈라지지 않게).
// 그보다 길면 나누되, 번호·정답 줄은 다음 내용과 붙이고 출처 줄은 해설의 마지막 문단과 붙인다.
#let solution-keep-ratio = 0.5

#let solution(q, number, section: none) = {
  let tag = if style.ids { id-tag(q) }
  let essay = q.type in ("essay", "code")
  let head = grid(
    columns: (style.number-width, 1fr),
    text(weight: "bold", size: style.number-size)[#number.],
    if essay {
      [*#labels.model* #h(0.3em) #answer-note(q) #h(1fr) #tag]
    } else {
      [*#labels.answer* #h(0.3em) #answer-short(q) #h(0.3em) #answer-note(q) #h(1fr) #tag]
    },
  )
  let before-explanation = {
    if essay {
      block(above: 0.8em, inset: (left: 0.8em), stroke: (left: 1.5pt + luma(70%)), markup(q.answer.model))
    }
    if "rubric" in q {
      block(above: 0.8em)[
        *#labels.rubric*
        #for r in q.rubric [
          - #(labels.paren-points)(r.points) #markup(r.criterion)
        ]
      ]
      // 채점 기준(목록) 바로 뒤에서는 해설이 그 목록에 이어진 것처럼 보이므로 라벨을 단다
      block(above: 0.9em, below: 0.5em)[*#labels.explanation*]
    }
  }
  let above = if "rubric" in q { 0.5em } else { 0.8em }
  let tail = { figures(q, "explanation"); sources-line(q) }
  let indent(body) = block(width: 100%, above: 0.8em, inset: (left: style.number-width), body)
  let whole = {
    head
    indent({
      before-explanation
      block(above: above, markup(q.explanation))
      tail
    })
  }
  // 빌드가 번호 ↔ id ↔ 쪽수 대응표를 뽑을 때 읽는다. 해설이 다음 단으로 밀려도 같이 가도록 블록 안에 둔다.
  let mark = context [#metadata((id: q.id, number: number, section: section, page: here().page())) <q>]
  context {
    let room = 297mm - style.margin-top - style.margin-bottom
    let height = measure(width: column-width, whole).height
    if height <= room * solution-keep-ratio {
      block(width: 100%, below: 1.8em, breakable: false, { mark; whole })
    } else {
      let parts = split-paragraphs(q.explanation)
      block(width: 100%, below: 1.8em, {
        block(sticky: true, below: 0pt, { mark; head })
        indent({
          before-explanation
          if parts == none {
            block(above: above, markup(q.explanation))
            block(breakable: false, tail)
          } else {
            block(above: above, markup(parts.slice(0, -1).join("\n\n")))
            block(breakable: false, { markup(parts.last()); tail })
          }
        })
      })
    }
  }
}

// 해설편 맨 앞의 빠른 정답표. 칸에 안 들어갈 만큼 긴 답은 본문 해설로 돌린다
// (서술형은 "서술", 나머지는 "해설 참고"). 정답 미확정 표시 ?는 어느 쪽이든 남긴다.
#let answer-table(items) = block(width: 100%, below: 1.6em, layout(size => {
  let cells = items.map(e => {
    let unsure = if is-past(e.q) and e.q.origin.answer_from == "unknown" [?]
    let num = text(weight: "bold")[#e.number]
    let full = [#num #h(0.4em) #answer-short(e.q)#unsure]
    if measure(full).width > calc.min(size.width * 0.3, 120pt) {
      [#num #h(0.4em) #(if e.q.type in ("essay", "code") { labels.essay } else { labels.see })#unsure]
    } else { full }
  })
  let widest = calc.max(..cells.map(c => measure(c).width)) + 12pt
  let cols = calc.clamp(calc.floor(size.width / widest), 2, 8)
  table(
    columns: (1fr,) * cols,
    align: center + horizon,
    stroke: 0.4pt + luma(60%),
    inset: 5pt,
    ..cells
  )
}))

#let section-title(title) = block(
  width: 100%,
  sticky: true,
  above: 0.4em,
  below: 1.4em,
  inset: (bottom: 4pt),
  stroke: (bottom: 0.8pt),
  text(weight: "bold", size: 10.5pt, title),
)

// ── 코드 블록 ───────────────────────────────────────────────
// 가장 긴 줄이 폭을 넘으면 글자를 code-min-scale배까지 줄인다. 그래도 넘치면 긴 줄만 접되,
// 접힌 뒷부분은 그 줄의 들여쓰기보다 두 칸 더 들여 원래 한 줄이었음을 보인다.
// 줄였거나 접었으면 넘침 알림(<fit>)을 남긴다.
#let code-min-scale = 0.8
#let code-size = style.size * 0.84
#let code-inset = 6pt

#let code-block(it) = layout(size => {
  let inner = size.width - 2 * code-inset
  let lines = it.text.split("\n")
  // 고정폭 글꼴이므로 칸 수로 잰다 (한글 등 넓은 글자는 2칸, 탭은 4칸)
  let cols(l) = l.codepoints().map(c => if c == "\t" { 4 } else if c.to-unicode() >= 0x1100 { 2 } else { 1 }).sum(default: 0)
  let widest = calc.max(0, ..lines.map(cols))
  let cw = measure(text(font: "DejaVu Sans Mono", size: code-size, "0")).width
  let natural = widest * cw
  let k = if natural > inner { calc.max(code-min-scale, inner / natural) } else { 1 }
  let wrap = natural * k > inner + 0.01pt
  block(width: 100%, inset: code-inset, fill: style.code-fill, stroke: style.code-stroke, radius: 2pt, {
    // raw 자신의 글자 크기는 바깥 규칙으로 이미 정해졌으므로 줄(raw.line)에서 바꾼다
    show raw.line: set text(size: k * code-size)
    show raw.line: l => if not wrap { l } else {
      let lead = l.text.len() - l.text.trim(at: start).len()
      show regex("/\\*|\\*/|->|<=|>=|!=|==|&&|\\|\\|"): box // 두 글자 기호 가운데서 접지 않는다
      box(width: 100%, par(linebreaks: "simple", hanging-indent: (lead + 2) * 0.602em, l.body)) // DejaVu Sans Mono 한 글자 = 0.602em
    }
    it
  })
  if k < 1 {
    let fit = calc.floor(inner / (cw * code-min-scale))
    context [#metadata((kind: "code", id: current-question.get(), chars: widest, fit: fit, scale: k, wrapped: wrap)) <fit>]
  }
})

// ── 문서 공통 설정 ──────────────────────────────────────────

// 굵은 굵기가 따로 없는 묶인 글꼴 → 굵은 글씨에 대신 쓸 글꼴
#let bold-pairs = ("조선신명조": "조선굵은명조")
#let bold-font(font) = if font.first() in bold-pairs { (bold-pairs.at(font.first()),) + font }

#let base-text(font, body) = {
  set text(font: font, size: style.size, lang: lang)
  let bold = bold-font(font)
  show strong: set text(font: bold) if bold != none
  show text.where(weight: "bold"): set text(font: bold) if bold != none
  set par(justify: false, leading: style.leading)
  set list(indent: 0.3em, body-indent: 0.4em)
  set raw(theme: none) if not style.highlight
  show raw: set text(font: "DejaVu Sans Mono", size: code-size)
  show raw.where(block: true): code-block
  body
}
