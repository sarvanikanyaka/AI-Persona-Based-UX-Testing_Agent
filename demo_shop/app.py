"""Trinitra AI -- a realistic demo marketplace used as the test target.

Two versions are served from the same code:
  /demo/v1  -> ships with intentionally planted UX and accessibility issues
  /demo/v2  -> the same shop with those issues fixed

The list of planted issues lives in planted_issues.json and is used by the
dashboard to show how many of them the agent detected.
"""
import json
import re
from pathlib import Path

from fastapi import APIRouter, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from . import store

HERE = Path(__file__).parent
templates = Jinja2Templates(directory=str(HERE / "templates"))
router = APIRouter()

def _p(id, brand, name, price, mrp, rating, reviews, cat, photo, blurb, highlights):
    return {"id": id, "brand": brand, "name": name, "price": price, "mrp": mrp, "rating": rating, "reviews": reviews,
            "cat": cat, "photo": photo, "blurb": blurb, "highlights": highlights,
            "off": round(100 * (mrp - price) / mrp)}


# Photos are free-to-use images from Unsplash (unsplash.com/license). If they can't load
# (offline, blocked network), each product falls back to a local image.
PRODUCTS = {p["id"]: p for p in [
    _p(1, "Strider", "Men's White Low-Top Sneakers", 1899, 3499, 4.3, "2.1k", "Footwear", "photo-1544441892-794166f1e3be",
       "Clean low-top sneakers with a cushioned insole and a grippy rubber sole, made for all-day wear.",
       ["Cushioned memory-foam insole", "Synthetic leather upper", "Non-marking rubber sole", "Easy 7-day returns"]),
    _p(2, "Sonique", "Wireless Over-Ear Headphones", 2499, 5999, 4.4, "8.7k", "Electronics", "photo-1618366712010-f4ae9c647dcb",
       "Over-ear wireless headphones with active noise cancellation and up to 40 hours of battery.",
       ["Active noise cancellation", "40 hours of playback", "Fast charge: 10 min for 5 hours", "Built-in microphone"]),
    _p(3, "VoltPack", "20000 mAh Power Bank, 22.5W", 1299, 2499, 4.2, "15.3k", "Electronics", "photo-1760708825913-65a50b3dc39b",
       "High-capacity power bank that charges two devices at once, with USB-C fast charging.",
       ["20000 mAh capacity", "22.5W fast charging", "USB-C and two USB-A ports", "Charges a phone about 4 times"]),
    _p(4, "Pulse", "Smartwatch with AMOLED Display", 2999, 7999, 4.1, "6.4k", "Electronics", "photo-1624096104992-9b4fa3a279dd",
       "1.4-inch AMOLED smartwatch with heart-rate, sleep and SpO2 tracking and 7-day battery life.",
       ["1.4-inch AMOLED screen", "Heart-rate and SpO2 tracking", "7-day battery", "Water resistant (5 ATM)"]),
    _p(5, "Trailhide", "Leather Laptop Backpack", 2199, 4299, 4.5, "1.2k", "Bags", "photo-1622560480605-d83c853bc5c3",
       "Full-grain leather backpack with a padded 15.6-inch laptop sleeve.",
       ["Fits 15.6-inch laptops", "Full-grain leather", "Two front pockets", "Padded shoulder straps"]),
    _p(6, "Solano", "Brown Gradient Sunglasses", 899, 1999, 4.0, "940", "Accessories", "photo-1577803645773-f96470509666",
       "Lightweight frames with UV400 brown gradient lenses.",
       ["UV400 protection", "Lightweight acetate frame", "Includes hard case", "Unisex fit"]),
    _p(7, "Sonique", "Bluetooth Earbuds, 40h Playback", 1199, 2999, 4.2, "21.8k", "Electronics", "photo-1606220588913-b3aacb4d2f46",
       "True wireless earbuds with a pocket-size charging case and low-latency gaming mode.",
       ["40 hours with case", "Low-latency game mode", "IPX5 sweat resistant", "Touch controls"]),
    _p(8, "Basics Co.", "Men's White Crew-Neck T-Shirt", 399, 799, 4.3, "11.0k", "Clothing", "photo-1581655353564-df123a1eb820",
       "Soft 100% cotton crew-neck tee in a regular fit.",
       ["100% combed cotton", "Regular fit", "Machine washable", "Pre-shrunk fabric"]),
    _p(9, "Hydra", "Insulated Steel Water Bottle, 750 ml", 549, 999, 4.6, "4.5k", "Home", "photo-1602143407151-7111542de6e8",
       "Double-wall steel bottle that keeps drinks cold for 24 hours and hot for 12.",
       ["750 ml capacity", "Cold 24 h, hot 12 h", "Leak-proof lid", "BPA free"]),
    _p(10, "Trailhide", "Brown Leather Bifold Wallet", 699, 1499, 4.4, "2.6k", "Accessories", "photo-1624538000860-24716b9050f2",
       "Slim bifold wallet in genuine leather with RFID protection.",
       ["Genuine leather", "6 card slots", "RFID blocking", "Gift box included"]),
    _p(11, "Bluepeak", "Classic Blue Denim Jacket", 1799, 3999, 4.2, "1.9k", "Clothing", "photo-1611312449408-fcece27cdbb7",
       "Mid-wash denim jacket with button front and chest pockets.",
       ["Cotton denim", "Button closure", "Two chest pockets", "Regular fit"]),
    _p(12, "Boomer", "Portable Bluetooth Speaker", 1599, 3499, 4.3, "7.2k", "Electronics", "photo-1589003077984-894e133dabab",
       "Compact speaker with deep bass, 12-hour battery and IPX7 water resistance.",
       ["16W stereo sound", "12-hour battery", "IPX7 waterproof", "Pairs two speakers"]),
]}
CATEGORIES = ["Footwear", "Electronics", "Clothing", "Bags", "Accessories", "Home"]
CONVENIENCE_FEE = 149
EXPRESS_FEE = 99


def _ver(v: str) -> str:
    return v if v in ("v1", "v2") else "v1"


def _cart(request: Request, v: str) -> list:
    try:
        return json.loads(request.cookies.get(f"cart_{v}", "[]"))
    except Exception:
        return []


def _co(request: Request, v: str) -> dict:
    try:
        return json.loads(request.cookies.get(f"co_{v}", "{}"))
    except Exception:
        return {}


def _ctx(request: Request, v: str, **kw):
    cart = _cart(request, v)
    items = [PRODUCTS[i] for i in cart if i in PRODUCTS]
    subtotal = sum(p["price"] for p in items)
    base = {"request": request, "v": v, "fixed": v == "v2", "base": f"/demo/{v}",
            "cart_count": len(items), "items": items, "subtotal": subtotal,
            "products": list(PRODUCTS.values()), "co": _co(request, v), "categories": CATEGORIES,
            "customer": store.customer_for(request.cookies.get(f"sess_{v}"), v),
            "mrp_total": sum(p["mrp"] for p in items)}
    base.update(kw)
    return base


PHOTO_DIR = HERE / "static" / "photos"


def _photo(p, w=600):
    """Use the downloaded copy if download_photos.py has been run, otherwise load from Unsplash."""
    if (PHOTO_DIR / f"p{p['id']}.jpg").exists():
        return f"/demo-static/photos/p{p['id']}.jpg"
    return f"https://images.unsplash.com/{p['photo']}?w={w}&q=75&auto=format&fit=crop"


def _render(name, request, v, status=200, **kw):
    return templates.TemplateResponse(request, name, _ctx(request, v, **kw), status_code=status)


def _redirect(url, cookies=None):
    r = RedirectResponse(url, status_code=303)
    for k, val in (cookies or {}).items():
        r.set_cookie(k, val, path="/")
    return r


def _money(n):
    return f"₹{n:,}"


templates.env.filters["money"] = _money
templates.env.globals["photo"] = lambda p, w=600: _photo(p, w)


# ---------------------------------------------------------------- browse
@router.get("/demo/{v}/", response_class=HTMLResponse)
@router.get("/demo/{v}", response_class=HTMLResponse)
def home(request: Request, v: str, cat: str = ""):
    v = _ver(v)
    shown = [p for p in PRODUCTS.values() if not cat or p["cat"] == cat]
    return _render("home.html", request, v, shown=shown, cat=cat)


@router.get("/demo/{v}/product/{pid}", response_class=HTMLResponse)
def product(request: Request, v: str, pid: int):
    v = _ver(v)
    if pid not in PRODUCTS:
        return _render("notfound.html", request, v, status=404)
    return _render("product.html", request, v, p=PRODUCTS[pid])


@router.post("/demo/{v}/cart/add")
def cart_add(request: Request, v: str, pid: int = Form(...)):
    v = _ver(v)
    cart = _cart(request, v) + [pid]
    return _redirect(f"/demo/{v}/cart", {f"cart_{v}": json.dumps(cart)})


@router.get("/demo/{v}/cart", response_class=HTMLResponse)
def cart(request: Request, v: str):
    v = _ver(v)
    return _render("cart.html", request, v)


# ---------------------------------------------------------------- checkout v1 (multi-step)
def _save_co(v, co, url):
    return _redirect(url, {f"co_{v}": json.dumps(co)})


@router.get("/demo/{v}/checkout", response_class=HTMLResponse)
def checkout_entry(request: Request, v: str):
    v = _ver(v)
    if v == "v1":
        return _redirect(f"/demo/{v}/checkout/address")
    return _render("checkout_single.html", request, v, errors={}, form={})


@router.get("/demo/{v}/checkout/address", response_class=HTMLResponse)
def address_get(request: Request, v: str):
    v = _ver(v)
    if v == "v2":
        return _redirect(f"/demo/{v}/checkout")
    return _render("checkout_address.html", request, v, error=None, step=1)


@router.post("/demo/{v}/checkout/address", response_class=HTMLResponse)
def address_post(request: Request, v: str, fullname: str = Form(""), addr: str = Form(""),
                 pin: str = Form(""), phone: str = Form("")):
    v = _ver(v)
    if not (fullname.strip() and addr.strip() and re.fullmatch(r"\d{6}", pin.strip())
            and re.fullmatch(r"\d{10}", re.sub(r"\D", "", phone))):
        return _render("checkout_address.html", request, v, error="Invalid input.", step=1, status=400)
    co = _co(request, v)
    co.update(fullname=fullname, addr=addr, pin=pin, phone=phone)
    return _save_co(v, co, f"/demo/{v}/checkout/shipping")


@router.get("/demo/{v}/checkout/shipping", response_class=HTMLResponse)
def shipping_get(request: Request, v: str):
    v = _ver(v)
    return _render("checkout_shipping.html", request, v, step=2)


@router.post("/demo/{v}/checkout/shipping")
def shipping_post(request: Request, v: str, ship: str = Form("standard")):
    v = _ver(v)
    co = _co(request, v)
    co["ship"] = ship
    return _save_co(v, co, f"/demo/{v}/checkout/payment")


@router.get("/demo/{v}/checkout/payment", response_class=HTMLResponse)
def payment_get(request: Request, v: str):
    v = _ver(v)
    return _render("checkout_payment.html", request, v, error=None, step=3)


@router.post("/demo/{v}/checkout/payment", response_class=HTMLResponse)
def payment_post(request: Request, v: str, card: str = Form(""), expiry: str = Form(""), cvv: str = Form("")):
    v = _ver(v)
    if not re.fullmatch(r"\d{16}", re.sub(r"\s", "", card)) or not re.fullmatch(r"\d{3}", cvv.strip()):
        return _render("checkout_payment.html", request, v, error="Invalid format.", step=3, status=400)
    if not re.fullmatch(r"\d{6}", expiry.strip()):  # v1 silently expects MMYYYY
        return _render("checkout_payment.html", request, v, error="Invalid format.", step=3, status=400)
    co = _co(request, v)
    co["card_last4"] = re.sub(r"\D", "", card)[-4:]
    return _save_co(v, co, f"/demo/{v}/checkout/review")


@router.get("/demo/{v}/checkout/review", response_class=HTMLResponse)
def review_get(request: Request, v: str):
    v = _ver(v)
    ctx = _ctx(request, v)
    ship_fee = EXPRESS_FEE if ctx["co"].get("ship") == "express" else 0
    total = ctx["subtotal"] + ship_fee + CONVENIENCE_FEE
    return _render("checkout_review.html", request, v, step=4, ship_fee=ship_fee,
                   fee=CONVENIENCE_FEE, total=total)


@router.post("/demo/{v}/checkout/review")
def review_post(request: Request, v: str):
    v = _ver(v)
    return _redirect(f"/demo/{v}/checkout/confirm")


@router.get("/demo/{v}/checkout/confirm", response_class=HTMLResponse)
def confirm_get(request: Request, v: str):
    v = _ver(v)
    return _render("checkout_confirm.html", request, v, step=5)


@router.post("/demo/{v}/checkout/confirm")
def confirm_post(request: Request, v: str):
    v = _ver(v)
    ctx = _ctx(request, v)
    co = ctx["co"]
    ship_fee = EXPRESS_FEE if co.get("ship") == "express" else 0
    order_no = store.add_order(v, co, ctx["items"], ship_fee, CONVENIENCE_FEE, co.get("card_last4", ""))
    return _redirect(f"/demo/{v}/order/confirmed", {f"cart_{v}": "[]", f"last_order_{v}": order_no})


# ---------------------------------------------------------------- checkout v2 (single page)
def _expiry_ok(s: str) -> bool:
    s = s.strip().replace(" ", "")
    m = re.fullmatch(r"(\d{2})\s*/?\s*(\d{2}|\d{4})", s)
    return bool(m) and 1 <= int(m.group(1)) <= 12


@router.post("/demo/{v}/checkout", response_class=HTMLResponse)
def checkout_single_post(request: Request, v: str, fullname: str = Form(""), addr: str = Form(""),
                         pin: str = Form(""), phone: str = Form(""), ship: str = Form("standard"),
                         card: str = Form(""), expiry: str = Form(""), cvv: str = Form("")):
    v = _ver(v)
    form = dict(fullname=fullname, addr=addr, pin=pin, phone=phone, ship=ship, card=card, expiry=expiry, cvv=cvv)
    errors = {}
    if not fullname.strip():
        errors["fullname"] = "Enter the name of the person receiving the order."
    if not addr.strip():
        errors["addr"] = "Enter a delivery address."
    if not re.fullmatch(r"\d{6}", pin.strip()):
        errors["pin"] = "PIN code should be 6 digits, for example 560001."
    if not re.fullmatch(r"\d{10}", re.sub(r"\D", "", phone)):
        errors["phone"] = "Phone number should be 10 digits."
    if not re.fullmatch(r"\d{16}", re.sub(r"\s", "", card)):
        errors["card"] = "Card number should be 16 digits."
    if not _expiry_ok(expiry):
        errors["expiry"] = "Enter the expiry date as MM/YY, for example 08/27."
    if not re.fullmatch(r"\d{3}", cvv.strip()):
        errors["cvv"] = "CVV is the 3 digits on the back of your card."
    if errors:
        return _render("checkout_single.html", request, v, errors=errors, form=form, status=400)
    items = _ctx(request, v)["items"]
    ship_fee = EXPRESS_FEE if ship == "express" else 0
    order_no = store.add_order(v, form, items, ship_fee, 0, re.sub(r"\D", "", card)[-4:])
    return _redirect(f"/demo/{v}/order/confirmed", {f"cart_{v}": "[]", f"last_order_{v}": order_no})


@router.get("/demo/{v}/order/confirmed", response_class=HTMLResponse)
def confirmed(request: Request, v: str):
    v = _ver(v)
    return _render("confirmed.html", request, v, order_no=request.cookies.get(f"last_order_{v}", ""))


# ---------------------------------------------------------------- sign-up
@router.get("/demo/{v}/signup", response_class=HTMLResponse)
def signup_get(request: Request, v: str):
    v = _ver(v)
    return _render("signup.html", request, v, error=None, errors={}, form={})


@router.post("/demo/{v}/signup", response_class=HTMLResponse)
def signup_post(request: Request, v: str, name: str = Form(""), email: str = Form(""),
                password: str = Form(""), confirm: str = Form(""), terms: str = Form("")):
    v = _ver(v)
    form = dict(name=name, email=email)
    strong = len(password) >= 8 and re.search(r"\d", password) and re.search(r"[^A-Za-z0-9]", password)
    if v == "v1":
        if not (name and "@" in email and password and confirm and terms):
            return _render("signup.html", request, v, error="Error: form incomplete", errors={}, form=form, status=400)
        if not strong or password != confirm:
            return _render("signup.html", request, v, error="Error 422: Validation failed (pwd_policy)",
                           errors={}, form=form, status=400)
    else:
        errors = {}
        if not name.strip():
            errors["name"] = "Enter your name."
        if "@" not in email:
            errors["email"] = "Enter an email address like name@example.com."
        if not strong:
            errors["password"] = "Password needs at least 8 characters, a number and a symbol such as @ or #."
        elif password != confirm:
            errors["confirm"] = "The two passwords don't match."
        if not terms:
            errors["terms"] = "Please accept the terms to continue."
        if errors:
            return _render("signup.html", request, v, error=None, errors=errors, form=form, status=400)
    cid = store.add_customer(v, name, email, password)
    token = store.start_session(v, cid, "signup")
    return _redirect(f"/demo/{v}/welcome", {f"sess_{v}": token})


@router.get("/demo/{v}/welcome", response_class=HTMLResponse)
def welcome(request: Request, v: str):
    v = _ver(v)
    return _render("welcome.html", request, v)


# ---------------------------------------------------------------- log in / log out
def _login_ok(v, cust, method, nxt=""):
    token = store.start_session(v, cust["id"], method)
    return _redirect(nxt if nxt.startswith(f"/demo/{v}") else f"/demo/{v}/", {f"sess_{v}": token})


@router.get("/demo/{v}/login", response_class=HTMLResponse)
def login_get(request: Request, v: str, next: str = ""):
    v = _ver(v)
    return _render("login.html", request, v, error=None, email="", nxt=next)


@router.post("/demo/{v}/login", response_class=HTMLResponse)
def login_post(request: Request, v: str, email: str = Form(""), password: str = Form(""), next: str = Form("")):
    v = _ver(v)
    cust = store.login_password(v, email, password)
    if not cust:
        return _render("login.html", request, v, error="That email and password don't match an account.",
                       email=email, nxt=next, status=400)
    return _login_ok(v, cust, "password", next)


@router.get("/demo/{v}/login/code", response_class=HTMLResponse)
def otp_get(request: Request, v: str):
    v = _ver(v)
    return _render("login_code.html", request, v, stage="email", email="", error=None)


@router.post("/demo/{v}/login/code", response_class=HTMLResponse)
def otp_post(request: Request, v: str, email: str = Form(""), code: str = Form(""), stage: str = Form("email")):
    v = _ver(v)
    if stage == "email":
        if "@" not in email:
            return _render("login_code.html", request, v, stage="email", email=email,
                           error="Enter the email address you signed up with.", status=400)
        store.send_otp(v, email)   # same message either way, so nobody can check which emails have accounts
        return _render("login_code.html", request, v, stage="code", email=email, error=None, sent=True)
    cust, err = store.verify_otp(v, email, code)
    if not cust:
        return _render("login_code.html", request, v, stage="code", email=email, error=err, status=400)
    return _login_ok(v, cust, "otp")


@router.get("/demo/{v}/logout")
def logout(request: Request, v: str):
    v = _ver(v)
    store.end_session(request.cookies.get(f"sess_{v}"))
    r = RedirectResponse(f"/demo/{v}/", status_code=303)
    r.delete_cookie(f"sess_{v}", path="/")
    return r


# ---------------------------------------------------------------- contact
@router.get("/demo/{v}/contact", response_class=HTMLResponse)
def contact_get(request: Request, v: str):
    v = _ver(v)
    return _render("contact.html", request, v, error=None)


@router.post("/demo/{v}/contact", response_class=HTMLResponse)
def contact_post(request: Request, v: str, email: str = Form(""), topic: str = Form(""), message: str = Form("")):
    v = _ver(v)
    if "@" not in email or not topic or len(message.strip()) < 5:
        msg = "Submission rejected." if v == "v1" else "Please fill in your email, pick a topic and write a short message."
        return _render("contact.html", request, v, error=msg, status=400)
    ticket = store.add_message(v, email, topic, message)
    return _redirect(f"/demo/{v}/contact/sent", {f"last_ticket_{v}": ticket})


@router.get("/demo/{v}/contact/sent", response_class=HTMLResponse)
def contact_sent(request: Request, v: str):
    v = _ver(v)
    return _render("contact_sent.html", request, v, ticket=request.cookies.get(f"last_ticket_{v}", ""))


# ---------------------------------------------------------------- help
@router.get("/demo/{v}/help", response_class=HTMLResponse)
def help_page(request: Request, v: str):
    v = _ver(v)
    if v == "v1":  # planted dead end
        return HTMLResponse("<html><head><title>404</title></head><body><h1>404 Not Found</h1>"
                            "<p>nginx</p></body></html>", status_code=404)
    return _render("help.html", request, v)
