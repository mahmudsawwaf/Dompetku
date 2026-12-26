"""Pintu masuk untuk Vercel. Di laptop, jalankan `python -m dompetku`."""

from flask import Flask

from dompetku.web import create_app, load_services

# Vercel mengenali aplikasi Flask bernama `app`. Permintaannya langsung
# diteruskan ke kode kita di dompetku/web.py.
app = Flask(__name__)
app.wsgi_app = create_app(load_services)
