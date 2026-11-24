"""Rebuild the fixtures with Pillow 12.2.0 and fontTools 4.59.1 on the host."""
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from PIL import Image, ImageDraw


directory = Path(__file__).resolve().parents[1] / 'probes/browser/render-pixels'
image = Image.new('RGB', (32, 32))
draw = ImageDraw.Draw(image)
for left, top, color in [(0, 0, 'red'), (16, 0, 'lime'), (0, 16, 'blue'), (16, 16, 'white')]:
    draw.rectangle((left, top, left + 15, top + 15), fill=color)
image.save(directory / 'tiles.jpg', quality=95, subsampling=0)
image.save(directory / 'tiles.png')
image.save(directory / 'tiles.webp', lossless=True)
image.save(directory / 'tiles.avif', quality=95, subsampling='4:4:4', max_threads=1)

font = FontBuilder(1000, isTTF=True)
font.setupGlyphOrder(['.notdef', 'A'])
font.setupCharacterMap({65: 'A'})
pen = TTGlyphPen(None)
pen.moveTo((0, 0))
pen.lineTo((0, 800))
pen.lineTo((800, 800))
pen.lineTo((800, 0))
pen.closePath()
font.setupGlyf({'.notdef': TTGlyphPen(None).glyph(), 'A': pen.glyph()})
font.setupHorizontalMetrics({name: (1000, 0) for name in ['.notdef', 'A']})
font.setupHorizontalHeader(ascent=800, descent=-200)
font.setupNameTable({'familyName': 'Pixel Probe', 'styleName': 'Regular'})
font.setupOS2()
font.setupPost()
font.font['head'].created = font.font['head'].modified = 3800000000
font.save(directory / 'latin-only.ttf')
