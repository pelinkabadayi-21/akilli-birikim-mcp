"""Her kullanıcının kendi kayıtlarını açar ve saklar.

Yeni hesap boş başlar; içinde sadece kişinin kendi yazdıkları bulunur. Kullanıcılar birbirini göremez.

Render'ın ücretsiz sunucusu uyuyunca diskindeki dosyalar silinir. Bu yüzden DATABASE_URL varsa (render.yaml verir)
kişinin SQLite veritabanı bir bütün olarak Postgres'te saklanır:
    Postgres'ten oku  ->  bellekte aç, işlemi yap  ->  değiştiyse geri yaz
Böylece veritabani.py masaüstü uygulamasındakiyle aynı kalır. DATABASE_URL yoksa (ör. kendi bilgisayarında
denerken) diskteki birikim_<kullanıcı>.db dosyası kullanılır.
"""

import os
import threading
from contextlib import contextmanager

import psycopg

import yollar
from veritabani import Veritabani

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
_kilit = threading.Lock()
_tablo_hazir = False


# Kayıtların saklandığı yere ulaşılamayınca verilen hata
class KayitHatasi(Exception):
    pass


@contextmanager
def hesap_ac(kullanici):
    """with hesap_ac("hoca") as db: ...   Blok hatayla biterse Postgres'teki kayıtlar değişmez."""
    if not DATABASE_URL:
        db = Veritabani(yollar.veri(f"birikim_{kullanici}.db"))
        try:
            yield db
        finally:
            db.kapat()
        return
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=8) as pg:
            _tabloyu_hazirla(pg)
            # Aynı hesaba aynı anda gelen iki istek sıraya girer, biri diğerinin kaydını ezmez
            pg.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (kullanici,))
            satir = pg.execute("SELECT veri FROM hesaplar WHERE kullanici = %s", (kullanici,)).fetchone()
            db = _bellekte_ac(satir[0] if satir else None)
            try:
                once = db.baglanti.total_changes
                yield db
                if db.baglanti.total_changes != once:
                    pg.execute(
                        "INSERT INTO hesaplar (kullanici, veri) VALUES (%s, %s) "
                        "ON CONFLICT (kullanici) DO UPDATE SET veri = EXCLUDED.veri, degisme = now()",
                        (kullanici, db.baglanti.serialize()))
            finally:
                db.kapat()
    except psycopg.Error as e:
        raise KayitHatasi("Kayıtların saklandığı veritabanına ulaşılamadı. Biraz sonra tekrar dene.") from e


def _bellekte_ac(veri):
    db = Veritabani(":memory:")
    if veri:
        db.baglanti.deserialize(bytes(veri))
        db._tablolari_olustur()  # eski kayıtta olmayan yeni ayarlar varsayılanla eklenir
    return db


def _tabloyu_hazirla(pg):
    global _tablo_hazir
    with _kilit:
        if not _tablo_hazir:
            pg.execute("CREATE TABLE IF NOT EXISTS hesaplar "
                       "(kullanici TEXT PRIMARY KEY, veri BYTEA NOT NULL, degisme TIMESTAMPTZ NOT NULL DEFAULT now())")
            pg.commit()
            _tablo_hazir = True
