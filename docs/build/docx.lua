-- Word 版：重點文字轉粗體，注意事項方塊轉引用區塊
function Span(el)
  if el.classes:includes('warn') then return pandoc.Strong(el.content) end
end
function Div(el)
  if el.classes:includes('warn') then return pandoc.BlockQuote(el.content) end
end
function Image(el)
  el.classes = {}
  el.attributes.width = el.src:match('scr%-phone') and '7cm' or '16cm'
  return el
end
