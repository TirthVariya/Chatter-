# Chatter 🌙

A private chat app. No phone number or email: your QR code is your identity.

## Run it
    pip install -r requirements.txt
    python app.py
Open http://127.0.0.1:5000

## How it works
1. **Sign up** with a name. Save the login QR (your secret key).
2. **Show my QR** (Account page) to a friend.
3. **Add friend**: scan their QR, then start chatting.

## Where things are
- `app.py`: server, database, QR codes
- `templates/`: pages
- `static/style.css`: theme colours (top of the file)
- `static/*.js`: chat and QR scanning
