"""
Remakes website/static/img/share-card.jpg, the fixed backup copy of the
site's link-preview picture.

The live picture is drawn by the site itself at /share-card.png (see
postcard.site_card_svg), with the current planet count and refresh date.
This JPEG is only sent if that drawing ever fails, so it's the same design
without the number and the date (a fixed picture can't keep them current).

Run it from the project folder after changing the site card's design
(it needs data/planets.db for the three planets' stamps, and Pillow:
pip install pillow, which only this tool uses):

    python tools/make_share_card.py
"""

import io
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from PIL import Image  # noqa: E402

from website import create_app, postcard  # noqa: E402

OUT = os.path.normpath(os.path.join(ROOT, "website", "static", "img", "share-card.jpg"))

app = create_app()
with app.app_context():
    png = postcard.svg_to_png(postcard.site_card_svg(postcard.site_card_planets(), None))
# A plain JPEG with no extra data in it, about 100 KB.
Image.open(io.BytesIO(png)).convert("RGB").save(OUT, "JPEG", quality=88, optimize=True, progressive=True)
print("Saved", OUT)
