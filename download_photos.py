"""Download the demo shop's product photos once, so the shop shows real images
even without internet during the presentation.

    .venv\\Scripts\\python download_photos.py
"""
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from demo_shop.app import PHOTO_DIR, PRODUCTS  # noqa: E402

PHOTO_DIR.mkdir(parents=True, exist_ok=True)
ok = 0
for p in PRODUCTS.values():
    url = f"https://images.unsplash.com/{p['photo']}?w=900&q=78&auto=format&fit=crop&fm=jpg"
    dest = PHOTO_DIR / f"p{p['id']}.jpg"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
            if not r.headers.get("Content-Type", "").startswith("image/") or len(data) < 5000:
                raise ValueError("the network returned a web page instead of an image")
        dest.write_bytes(data)
        ok += 1
        print(f"  saved  {p['brand']} {p['name']}")
    except Exception as e:
        print(f"  failed {p['brand']} {p['name']}: {str(e)[:90]}")
print(f"\n{ok} of {len(PRODUCTS)} photos saved to {PHOTO_DIR}.")
if ok < len(PRODUCTS):
    print("Products without a saved photo will load it from the internet, or show a plain placeholder.")
