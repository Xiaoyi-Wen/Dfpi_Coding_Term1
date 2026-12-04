"""把 web/lib/fonts/ 里的 DM Serif Display（TTF）转成网页能直接用的字形轮廓 JSON，
给 web/lib/town_style.js 的 makeText3D() 做立体字（three.js 的 ExtrudeGeometry）。

用法：python scripts/make_font_outlines.py
输出：web/lib/fonts/DMSerifDisplay.outlines.json
      { unitsPerEm, ascender, descender, glyphs: { 字: { adv: 宽度, d: "M x y Q x y x y L x y Z ..." } } }
只转招牌会用到的字符（ASCII + 几个常用符号）。字体是 OFL 许可，转换后的文件同样按 OFL（见同文件夹 OFL.txt）。
"""
import json
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent          # 6_News_Town/
FONTS = ROOT / "web" / "lib" / "fonts"
SRC = FONTS / "DMSerifDisplay-Regular.ttf"
OUT = FONTS / "DMSerifDisplay.outlines.json"
CHARS = [chr(c) for c in range(32, 127)] + list("·–—’‘“”éèàçü")


def main():
    font = TTFont(SRC)
    cmap = font.getBestCmap()
    gs = font.getGlyphSet()
    glyphs = {}
    for ch in CHARS:
        name = cmap.get(ord(ch))
        if not name:
            continue
        pen = SVGPathPen(gs, ntos=lambda v: f"{v:g}")
        gs[name].draw(pen)
        glyphs[ch] = {"adv": gs[name].width, "d": pen.getCommands()}
    hhea = font["hhea"]
    data = {"unitsPerEm": font["head"].unitsPerEm, "ascender": hhea.ascent, "descender": hhea.descent,
            "capHeight": getattr(font["OS/2"], "sCapHeight", 0), "glyphs": glyphs}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    print(f"{len(glyphs)} 个字形 → {OUT.relative_to(ROOT)}（{OUT.stat().st_size // 1024} KB）")


if __name__ == "__main__":
    main()
