import base64, hashlib, io, os, secrets, sqlite3

import cv2
import numpy as np
from markupsafe import escape
from PIL import Image, ImageOps
from flask import Flask, abort, g, jsonify, redirect, render_template, request, session

app = Flask(__name__)
KEY = os.path.join(app.root_path, ".secret")
if not os.path.exists(KEY):
    with open(KEY, "w") as f:
        f.write(secrets.token_hex(32))
app.secret_key = os.environ.get("SECRET_KEY") or open(KEY).read()
app.config.update(SESSION_COOKIE_SAMESITE="Lax", MAX_CONTENT_LENGTH=15 * 1024 * 1024)
DB = os.path.join(app.root_path, "qrchat.db")


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close(_):
    if "db" in g:
        g.db.close()


with sqlite3.connect(DB) as c:
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, code TEXT UNIQUE, key TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS contacts(a INT, b INT, PRIMARY KEY(a,b));
    CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, sender INT, receiver INT, body TEXT,
        ts TEXT DEFAULT CURRENT_TIMESTAMP);""")
    have = {row[1] for row in c.execute("PRAGMA table_info(users)")}
    for col, kind in (("bio", "TEXT DEFAULT ''"), ("photo", "BLOB")):
        if col not in have:
            c.execute(f"ALTER TABLE users ADD COLUMN {col} {kind}")


def csrf():
    return session.setdefault("csrf", secrets.token_hex(16))


app.jinja_env.globals["csrf"] = csrf


@app.before_request
def check_csrf():
    if request.method == "POST":
        sent = request.form.get("csrf") or request.headers.get("X-CSRF")
        if not sent or sent != session.get("csrf"):
            abort(400)


# ---------- QR codes and login keys ----------

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def make_qr(text):
    img = cv2.QRCodeEncoder_create().encode(text)
    img = cv2.copyMakeBorder(img, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)
    img = cv2.resize(img, None, fx=10, fy=10, interpolation=cv2.INTER_NEAREST)
    return "data:image/png;base64," + base64.b64encode(cv2.imencode(".png", img)[1]).decode()


def unique(prefix, size):
    """Random value whose QR OpenCV can read back (about 2% of codes fail)."""
    while True:
        value = secrets.token_urlsafe(size)
        png = base64.b64decode(make_qr(prefix + value).split(",")[1])
        img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
        if cv2.QRCodeDetector().detectAndDecode(img)[0] == prefix + value:
            return value


def variants(gray):
    """Retries for photos and tight screenshots."""
    for side in (None, 800, 500, 1100):
        img = gray
        if side:
            k = side / max(gray.shape)
            img = cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        img = cv2.copyMakeBorder(img, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255)
        yield img
        yield cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]


def read_qr():
    try:
        img = Image.open(request.files["img"].stream)
        if img.width * img.height > 25_000_000:
            return ""
        gray = np.array(img.convert("L"))
    except (KeyError, OSError, ValueError):
        return ""
    for v in variants(gray):
        for detector in (cv2.QRCodeDetector(), cv2.QRCodeDetectorAruco()):
            try:
                text = detector.detectAndDecode(v)[0]
            except cv2.error:
                continue
            if text:
                return text
    return ""


def new_login(uid):
    token = unique("CHAT-LOGIN:", 24)
    with db() as c:
        c.execute("UPDATE users SET key=? WHERE id=?", (digest(token), uid))
    session.clear()
    session.update(uid=uid, key=digest(token))
    return render_template("card.html", qr=make_qr("CHAT-LOGIN:" + token))


def me():
    user = db().execute("SELECT * FROM users WHERE id=? AND key=?",
                        (session.get("uid"), session.get("key"))).fetchone()
    if not user:
        abort(redirect("/login"))
    return user


def read_photo():
    """256px square JPEG, or None if missing or not an image."""
    f = request.files.get("photo")
    if not f or not f.filename:
        return None
    try:
        img = Image.open(f.stream)
        if img.width * img.height > 25_000_000:
            return None
        img = ImageOps.fit(ImageOps.exif_transpose(img).convert("RGB"), (256, 256))
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


def save_profile(uid, name):
    bio = request.form.get("bio", "").strip()[:150]
    with db() as c:
        c.execute("UPDATE users SET name=?, bio=?, photo=COALESCE(?, photo) WHERE id=?",
                  (name, bio, read_photo(), uid))


# ---------- Pages ----------

@app.route("/account", methods=["GET", "POST"])
def account():
    user = me()
    if request.method == "POST":
        save_profile(user["id"], request.form.get("name", "").strip()[:30] or user["name"])
        return redirect("/account")
    return render_template("account.html", user=user, qr=make_qr("CHAT-ID:" + user["code"]))


@app.get("/avatar/<int:uid>")
def avatar(uid):
    mine = me()["id"]
    if uid != mine and not db().execute("SELECT 1 FROM contacts WHERE a=? AND b=?", (mine, uid)).fetchone():
        abort(403)
    user = db().execute("SELECT name,photo FROM users WHERE id=?", (uid,)).fetchone()
    if user["photo"]:
        return user["photo"], {"Content-Type": "image/jpeg"}
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96"><rect width="96" height="96" fill="#dbe4ff"/>'
           '<text x="48" y="62" font-size="40" font-family="sans-serif" text-anchor="middle" fill="#2b3a8c">'
           f'{escape(user["name"][:1].upper())}</text></svg>')
    return svg, {"Content-Type": "image/svg+xml"}


# ---------- Sign up, sign in, sign out ----------

@app.post("/register")
def register():
    name = request.form.get("name", "").strip()[:30]
    if not name:
        return redirect("/login")
    with db() as c:
        uid = c.execute("INSERT INTO users(name,code) VALUES(?,?)", (name, unique("CHAT-ID:", 12))).lastrowid
    save_profile(uid, name)
    return new_login(uid)


@app.get("/login")
def login_page():
    return render_template("login.html")


@app.post("/login")
def login():
    text = read_qr()
    token = text.removeprefix("CHAT-LOGIN:") if text.startswith("CHAT-LOGIN:") else ""
    user = token and db().execute("SELECT * FROM users WHERE key=?", (digest(token),)).fetchone()
    if not user:
        error = ("Could not read a QR. Use a sharp, straight image." if not text
                 else "That is a contact QR. Use your login QR." if text.startswith("CHAT-ID:")
                 else "Login QR is old or from another server.")
        return jsonify(error=error), 400
    session.clear()
    session.update(uid=user["id"], key=user["key"])
    return jsonify(ok=True)


@app.post("/rotate")
def rotate():
    return new_login(me()["id"])


@app.post("/logout")
def logout():
    session.clear()
    return redirect("/login")


@app.get("/")
def home():
    user = me()
    return render_template("chat.html", user=user)


@app.get("/api/users")
def users():
    rows = db().execute("""SELECT u.id,u.name,u.code,u.bio FROM contacts c JOIN users u ON u.id=c.b
                           WHERE c.a=? ORDER BY u.name""", (me()["id"],))
    return jsonify([dict(r) for r in rows])


@app.post("/api/contacts")
def add_contact():
    uid = me()["id"]
    text = read_qr()
    peer = db().execute("SELECT id FROM users WHERE code=?", (text.removeprefix("CHAT-ID:"),)).fetchone()
    error = ("Could not read a QR. Use a sharp, straight image." if not text
             else "That is a login QR. Never share it; ask for the contact QR (My QR)." if text.startswith("CHAT-LOGIN:")
             else "Unknown QR. Friend must use this same server." if not text.startswith("CHAT-ID:") or not peer
             else "That is your own QR. Scan your friend's." if peer["id"] == uid
             else "")
    if error:
        return jsonify(error=error), 400
    with db() as c:
        c.executemany("INSERT OR IGNORE INTO contacts VALUES(?,?)", [(uid, peer["id"]), (peer["id"], uid)])
    return jsonify(id=peer["id"])


# ---------- Messages ----------

@app.route("/api/messages/<int:peer>", methods=["GET", "POST"])
def messages(peer):
    uid = me()["id"]
    if not db().execute("SELECT 1 FROM contacts WHERE a=? AND b=?", (uid, peer)).fetchone():
        abort(403)
    if request.method == "POST":
        body = str((request.get_json(silent=True) or {}).get("body", "")).strip()
        if not body or len(body) > 2000:
            abort(400)
        with db() as c:
            c.execute("INSERT INTO messages(sender,receiver,body) VALUES(?,?,?)", (uid, peer, body))
        return "", 201
    rows = db().execute(
        """SELECT id,body,ts,sender=? AS mine FROM messages
           WHERE id>? AND ((sender=? AND receiver=?) OR (sender=? AND receiver=?)) ORDER BY id""",
        (uid, request.args.get("after", 0, int), uid, peer, peer, uid))
    return jsonify([dict(r) for r in rows])


if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), debug=os.environ.get("FLASK_DEBUG") == "1")
