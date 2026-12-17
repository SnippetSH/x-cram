// 본문 필드 하나만 해석해 본다. 문제가 컴파일되지 않을 때 build.py가
// 어느 필드가 틀렸는지 찾는 데 쓴다.
//
//   typst compile --root . --input text='$x^2' templates/field.typ out.pdf

#import "lib.typ": *

#set page(width: column-width, height: auto, margin: 6mm)
#markup(sys.inputs.text)
