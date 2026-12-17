// 그림 하나만 그린다. 그림 미리보기 PNG에 쓴다.
// SVG 안의 글자는 문서 글꼴로 대체되므로 문제집과 같은 글꼴을 지정한다.
#set page(width: auto, height: auto, margin: 4pt, fill: white)
#set text(font: sys.inputs.at("font", default: "Pretendard").split(","))
#image("/" + sys.inputs.path)
