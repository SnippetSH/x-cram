// 요약집 본체. work/summary/ 의 토픽 파일을 이름순으로 이어 붙인다.
// 파일 목록은 build.py가 --input topics=a.typ,b.typ 으로 넘긴다.

#import "lib.typ": base-text
#import "summary-lib.typ": labels

// 제목은 빌드가 넘긴다 (문제를 만들기 전이라 workbook.json이 없을 수 있다).
#let wb = (title: sys.inputs.at("title", default: ""))
#let font = sys.inputs.at("font", default: "Pretendard").split(",")
#let topics = sys.inputs.at("topics", default: "").split(",").filter(t => t != "")

#set document(title: wb.title + " — " + labels.title)
#set page(
  paper: "a4",
  margin: (x: 15mm, top: 16mm, bottom: 18mm),
  columns: 2,
  footer: context align(center, text(size: 8pt, fill: luma(35%))[
    #wb.title · #labels.title #h(1em) #counter(page).display("1 / 1", both: true)
  ]),
)
#set columns(gutter: 8mm)
#show: base-text.with(font)
#set text(size: 9pt)
#set table(stroke: 0.4pt + luma(55%), inset: 4pt)
#show table.cell.where(y: 0): set text(weight: "bold")

#place(top + center, float: true, scope: "parent", clearance: 1.4em, block(width: 100%, inset: (bottom: 8pt), stroke: (bottom: 1.2pt), {
  text(size: 16pt, weight: "bold", wb.title)
  h(0.8em)
  text(size: 11pt, labels.title)
}))

#for t in topics {
  include "/work/summary/" + t
}
