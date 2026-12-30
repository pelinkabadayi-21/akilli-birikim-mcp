"""Gelir/gider kayıtları ve ayarlar için SQLite veritabanı katmanı."""

# hashlib + secrets: PIN şifresini güvenli saklamak için, json: kategori listelerini metin olarak saklamak için
import hashlib
import json
import secrets
# sqlite3: Python'la birlikte gelen, tek dosyalık veritabanı
import sqlite3
from datetime import date

# yollar: veritabanı dosyasının nerede duracağını söyleyen yardımcı modülümüz
import yollar

# Veritabanı dosyası: birikim.db
VARSAYILAN_YOL = yollar.veri("birikim.db")

# Varsayılan gelir ve gider kategorileri (kullanıcı Ayarlar'dan değiştirebilir)
GELIR_KATEGORILERI = ["Maaş", "Burs", "Harçlık", "Ek iş", "Kira geliri", "Diğer"]
GIDER_KATEGORILERI = [
    "Kira", "Market", "Faturalar", "Ulaşım", "Eğitim", "Sağlık",
    "Eğlence", "Giyim", "Yeme-içme", "Abonelik", "Kredi/Borç", "Diğer",
]

# Program ilk açıldığında ayarlar tablosuna yazılan başlangıç değerleri
VARSAYILAN_AYARLAR = {
    "yasam_payi": "5000",        # Her ay elde tutulacak harçlık/yaşam parası (TL)
    "risk_profili": "Orta",      # Düşük / Orta / Yüksek
    "acil_durum_ay": "3",        # Acil durum fonu kaç aylık gider olsun
    "mevcut_acil_fon": "0",      # Şu an kenarda duran acil durum parası (TL)
    "ai_saglayici": "Gemini",    # Yapay zeka: Gemini / Groq / Claude
    "tema": "dark",              # dark / light / system
    "kullanici_adi": "",         # Panelde "Günaydın Pelin" gibi selamlama için
    "vurgu_rengi": "Mor",        # Mor / Mavi / Turkuaz / Yeşil / Turuncu / Pembe
    "yazi_boyutu": "Normal",     # Küçük / Normal / Büyük
    "acilis_sayfasi": "panel",   # panel / islem / piyasa / oneri
    "oto_guncelle": "0",         # 1: açılışta piyasa verilerini otomatik güncelle
    "para_birimi": "₺",          # ₺ / $ / €  (kendi kayıtların bu birimde girilir)
    "butce_limiti": "0",         # Aylık gider limiti, 0 = limit yok
    "hedef_adi": "",             # Birikim hedefi, ör. "Tatil"
    "hedef_tutar": "0",          # Hedef tutarı, 0 = hedef yok
    "hedef_biriken": "0",        # Şu ana kadar hedef için biriktirilen
    "yenileme_dk": "0",          # Piyasa verisi otomatik yenileme sıklığı (dakika), 0 = kapalı
    "pin": "",                   # Açılış şifresi: "tuz$özet" biçiminde, boş = şifre yok
    "gelir_kategorileri": json.dumps(GELIR_KATEGORILERI, ensure_ascii=False),
    "gider_kategorileri": json.dumps(GIDER_KATEGORILERI, ensure_ascii=False),
}


# Uygulamanın tüm veri okuma/yazma işleri bu sınıf üzerinden yapılır
class Veritabani:
    # Veritabanına bağlan; satırlara sütun adıyla erişebilmek için row_factory ayarlanır
    def __init__(self, yol=VARSAYILAN_YOL):
        self.baglanti = sqlite3.connect(yol)
        self.baglanti.row_factory = sqlite3.Row
        self._tablolari_olustur()

    # Tablolar yoksa oluşturur; varsa dokunmaz (IF NOT EXISTS)
    def _tablolari_olustur(self):
        c = self.baglanti
        # islemler tablosu: her gelir/gider kaydı bir satırdır. CHECK kuralları hatalı veri girilmesini engeller
        c.execute(
            """CREATE TABLE IF NOT EXISTS islemler (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tarih TEXT NOT NULL,
                tur TEXT NOT NULL CHECK (tur IN ('Gelir', 'Gider')),
                kategori TEXT NOT NULL,
                aciklama TEXT DEFAULT '',
                tutar REAL NOT NULL CHECK (tutar > 0)
            )"""
        )
        # ayarlar tablosu: anahtar-değer çiftleri (ör. tema=dark)
        c.execute("CREATE TABLE IF NOT EXISTS ayarlar (anahtar TEXT PRIMARY KEY, deger TEXT)")
        # varliklarim tablosu: kullanıcının elindeki altın, döviz, hisse vb.
        c.execute(
            """CREATE TABLE IF NOT EXISTS varliklarim (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kod TEXT NOT NULL,
                miktar REAL NOT NULL CHECK (miktar > 0),
                alis_fiyati REAL DEFAULT 0,
                tarih TEXT NOT NULL,
                aciklama TEXT DEFAULT ''
            )"""
        )
        # Eksik ayar varsa varsayılan değeriyle ekle (INSERT OR IGNORE: var olanı değiştirmez)
        for k, v in VARSAYILAN_AYARLAR.items():
            c.execute("INSERT OR IGNORE INTO ayarlar VALUES (?, ?)", (k, v))
        c.commit()

    # ---- İşlemler ----
    # Yeni gelir/gider kaydı ekler, önce girilen değerleri kontrol eder
    def islem_ekle(self, tur, kategori, tutar, tarih=None, aciklama=""):
        if tur not in ("Gelir", "Gider"):
            raise ValueError("Tür 'Gelir' ya da 'Gider' olmalı")
        tutar = float(tutar)
        if tutar <= 0:
            raise ValueError("Tutar sıfırdan büyük olmalı")
        tarih = tarih or date.today().isoformat()
        date.fromisoformat(tarih)  # biçim kontrolü (YYYY-AA-GG)
        # ? işaretli parametreli sorgu: SQL enjeksiyonuna karşı güvenli yazım
        cur = self.baglanti.execute(
            "INSERT INTO islemler (tarih, tur, kategori, aciklama, tutar) VALUES (?,?,?,?,?)",
            (tarih, tur, kategori.strip() or "Diğer", aciklama.strip(), tutar),
        )
        self.baglanti.commit()
        # Eklenen kaydın numarası (id) döndürülür
        return cur.lastrowid

    # Verilen numaralı işlemi siler
    def islem_sil(self, islem_id):
        self.baglanti.execute("DELETE FROM islemler WHERE id = ?", (islem_id,))
        self.baglanti.commit()

    def islemler(self, ay=None):
        """ay: 'YYYY-AA' biçiminde; None ise tüm kayıtlar."""
        # Tarihin ilk 7 karakteri (YYYY-AA) istenen aya eşit olan kayıtlar, en yeniden eskiye
        if ay:
            rows = self.baglanti.execute(
                "SELECT * FROM islemler WHERE substr(tarih,1,7)=? ORDER BY tarih DESC, id DESC", (ay,)
            )
        else:
            rows = self.baglanti.execute("SELECT * FROM islemler ORDER BY tarih DESC, id DESC")
        # Satırları sözlük listesine çevir
        return [dict(r) for r in rows]

    # Kaydı olan ayların listesi (ör. ["2026-12", "2026-11"]); ay seçim kutusunda kullanılır
    def aylar(self):
        rows = self.baglanti.execute(
            "SELECT DISTINCT substr(tarih,1,7) AS ay FROM islemler ORDER BY ay DESC"
        )
        return [r["ay"] for r in rows]

    # Bir ayın toplam geliri, gideri, neti ve kategorilere göre gider dağılımı
    def ay_ozeti(self, ay):
        gelir = gider = 0.0
        kategoriler = {}
        for r in self.islemler(ay):
            if r["tur"] == "Gelir":
                gelir += r["tutar"]
            else:
                gider += r["tutar"]
                # Giderleri kategori bazında topla (pasta grafiği için)
                kategoriler[r["kategori"]] = kategoriler.get(r["kategori"], 0) + r["tutar"]
        # Kategorileri büyükten küçüğe sıralı döndür
        return {"gelir": gelir, "gider": gider, "net": gelir - gider,
                "gider_kategorileri": dict(sorted(kategoriler.items(), key=lambda x: -x[1]))}

    # ---- Kategoriler (Ayarlar'dan düzenlenebilir)
    # Ayarlarda JSON metni olarak saklanan kategori listesini okur; bozuksa varsayılanı kullanır
    def kategoriler(self, tur):
        anahtar = "gelir_kategorileri" if tur == "Gelir" else "gider_kategorileri"
        try:
            liste = [k for k in json.loads(self.ayar(anahtar)) if str(k).strip()]
        except (TypeError, ValueError):
            liste = []
        return liste or list(GELIR_KATEGORILERI if tur == "Gelir" else GIDER_KATEGORILERI)

    # Kategori listesini JSON metnine çevirip ayarlara kaydeder
    def kategorileri_kaydet(self, tur, liste):
        anahtar = "gelir_kategorileri" if tur == "Gelir" else "gider_kategorileri"
        self.ayar_kaydet(anahtar, json.dumps(liste, ensure_ascii=False))

    # ---- Açılış şifresi (PIN). Şifrenin kendisi değil, tuzlanmış özeti saklanır.
    # PIN tanımlı mı?
    def pin_var_mi(self):
        return bool(self.ayar("pin"))

    # Boş PIN = şifreyi kaldır
    def pin_kaydet(self, pin):
        if not pin:
            self.ayar_kaydet("pin", "")
            return
        # Her kayıtta rastgele "tuz" üretilir; PBKDF2 ile 100.000 tur özet alınır (kaba kuvvete karşı)
        tuz = secrets.token_hex(8)
        ozet = hashlib.pbkdf2_hmac("sha256", pin.encode(), tuz.encode(), 100_000).hex()
        self.ayar_kaydet("pin", f"{tuz}${ozet}")

    # Girilen PIN'in özetini aynı tuzla tekrar hesaplayıp kayıtlı özetle karşılaştırır
    def pin_dogru_mu(self, pin):
        kayit = self.ayar("pin")
        if not kayit:
            return True
        tuz, ozet = kayit.split("$", 1)
        deneme = hashlib.pbkdf2_hmac("sha256", pin.encode(), tuz.encode(), 100_000).hex()
        # compare_digest: karşılaştırma süresinden ipucu sızmasını önler
        return secrets.compare_digest(deneme, ozet)

    # ---- Yedekleme
    # Tüm veritabanını seçilen dosyaya kopyalar (SQLite'ın kendi yedekleme fonksiyonuyla)
    def yedek_al(self, hedef_yol):
        hedef = sqlite3.connect(hedef_yol)
        with hedef:
            self.baglanti.backup(hedef)
        hedef.close()

    def yedekten_yukle(self, kaynak_yol):
        """Yedek dosyasını doğrular ve mevcut veritabanının üzerine yazar."""
        # Önce dosyanın gerçekten bu uygulamanın yedeği olduğu kontrol edilir
        kaynak = sqlite3.connect(kaynak_yol)
        try:
            tablolar = {r[0] for r in kaynak.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"islemler", "ayarlar"} <= tablolar:
                raise ValueError("Bu dosya bir Akıllı Birikim yedeği değil.")
            with self.baglanti:
                kaynak.backup(self.baglanti)
        finally:
            kaynak.close()
        self._tablolari_olustur()  # eski yedekte olmayan yeni ayarlar varsayılanla eklenir

    # ---- Birikimlerim (elindeki varlıklar)
    # Elindeki bir varlığı (ör. 5 gram altın) kaydeder
    def varlik_ekle(self, kod, miktar, alis_fiyati=0.0, tarih=None, aciklama=""):
        miktar = float(miktar)
        if miktar <= 0:
            raise ValueError("Miktar sıfırdan büyük olmalı")
        tarih = tarih or date.today().isoformat()
        date.fromisoformat(tarih)
        cur = self.baglanti.execute(
            "INSERT INTO varliklarim (kod, miktar, alis_fiyati, tarih, aciklama) VALUES (?,?,?,?,?)",
            (kod, miktar, max(float(alis_fiyati or 0), 0), tarih, aciklama.strip()))
        self.baglanti.commit()
        return cur.lastrowid

    # Verilen numaralı varlık kaydını siler
    def varlik_sil(self, varlik_id):
        self.baglanti.execute("DELETE FROM varliklarim WHERE id = ?", (varlik_id,))
        self.baglanti.commit()

    # Kayıtlı tüm varlıklar, en yeniden eskiye
    def varliklarim(self):
        return [dict(r) for r in self.baglanti.execute("SELECT * FROM varliklarim ORDER BY tarih DESC, id DESC")]

    # Tüm gelir/gider kayıtlarını siler (Ayarlar'daki "verileri sıfırla" için)
    def tum_islemleri_sil(self):
        self.baglanti.execute("DELETE FROM islemler")
        self.baglanti.commit()

    # ---- Ayarlar ----
    # Bir ayarın değerini okur; tabloda yoksa varsayılan değeri döndürür
    def ayar(self, anahtar):
        r = self.baglanti.execute("SELECT deger FROM ayarlar WHERE anahtar=?", (anahtar,)).fetchone()
        return r["deger"] if r else VARSAYILAN_AYARLAR.get(anahtar)

    # Bir ayarı kaydeder (varsa üzerine yazar)
    def ayar_kaydet(self, anahtar, deger):
        self.baglanti.execute("INSERT OR REPLACE INTO ayarlar VALUES (?, ?)", (anahtar, str(deger)))
        self.baglanti.commit()

    # Program kapanırken veritabanı bağlantısını kapatır
    def kapat(self):
        self.baglanti.close()
