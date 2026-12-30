"""Her kullanıcıya kendi veritabanını verir ve ilk girişte örnek kayıtlarla doldurur.

İnternetteki sunucuda gerçek kişisel kayıt bulunmaz; buradaki rakamların hepsi uydurma örnektir.
"""

import threading
from datetime import date, timedelta

import yollar
from veritabani import Veritabani

_kilit = threading.Lock()

# (gün, tür, kategori, tutar, açıklama)
ORNEK_ISLEMLER = [
    (1, "Gelir", "Maaş", 42000, "Örnek maaş"),
    (2, "Gider", "Kira", 14000, ""),
    (4, "Gider", "Market", 3200, "Haftalık alışveriş"),
    (6, "Gider", "Faturalar", 1850, "Elektrik ve internet"),
    (9, "Gider", "Ulaşım", 900, "Akbil"),
    (12, "Gider", "Yeme-içme", 1400, ""),
    (15, "Gelir", "Ek iş", 5000, "Özel ders"),
    (18, "Gider", "Market", 2750, ""),
    (21, "Gider", "Eğlence", 800, "Sinema"),
    (24, "Gider", "Abonelik", 350, ""),
]
# (kod, miktar, TL alış fiyatı): alış fiyatı bilerek boş, kâr/zarar uydurulmasın
ORNEK_VARLIKLAR = [("gram_altin", 5, 0), ("usd", 200, 0), ("nakit", 10000, 0)]


def _doldur(db):
    bugun = date.today()
    bu_ay = bugun.replace(day=1)
    gecen_ay = (bu_ay - timedelta(days=1)).replace(day=1)
    for ay in (gecen_ay, bu_ay):
        for gun, tur, kategori, tutar, aciklama in ORNEK_ISLEMLER:
            tarih = ay.replace(day=gun)
            # Gelecekteki günlere kayıt ekleme; ayın başında da özet boş kalmasın diye maaş hep eklenir
            if tarih <= bugun:
                db.islem_ekle(tur, kategori, tutar, tarih.isoformat(), aciklama)
    for kod, miktar, alis in ORNEK_VARLIKLAR:
        db.varlik_ekle(kod, miktar, alis, aciklama="Örnek")
    for anahtar, deger in {"butce_limiti": 30000, "hedef_adi": "Tatil", "hedef_tutar": 30000,
                           "hedef_biriken": 4500, "mevcut_acil_fon": 20000}.items():
        db.ayar_kaydet(anahtar, deger)
    db.ayar_kaydet("ornek_yuklendi", "1")


def kullanici_veritabani(kullanici):
    """Giriş yapan kullanıcının kendi veritabanını açar. Kullanıcılar birbirinin kayıtlarını göremez."""
    # Kilit: aynı anda gelen iki istek örnek kayıtları iki kez yüklemesin
    with _kilit:
        db = Veritabani(yollar.veri(f"birikim_{kullanici}.db"))
        if not db.ayar("ornek_yuklendi"):
            _doldur(db)
    return db
