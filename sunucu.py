"""Akıllı Birikim MCP sunucusu, web sürümü: internetten linkle bağlanılır ve önce giriş ister.

Çalıştırma:  python sunucu.py
Adresler:    /        tanıtım sayfası
             /mcp     Claude'a eklenen MCP adresi (girişsiz 401 döner)
             /giris   kullanıcı adı ve şifre sayfası

Ortam değişkenleri (Render'da render.yaml'dan gelir):
  HOCA_SIFRE, OGRENCI_SIFRE   "hoca" ve "ogrenci" kullanıcılarının şifreleri (en az 8 karakter)
  GIZLI_ANAHTAR               giriş anahtarlarını imzalayan rastgele metin (en az 32 karakter)
  DATABASE_URL                kayıtların saklandığı Postgres (isteğe bağlı, hesap.py'ye bak)

Üç tür MCP ögesi vardır:
  @sunucu.tool()      araç: yapay zekanın çağırdığı fonksiyon
  @sunucu.resource()  kaynak: okunabilen hazır veri
  @sunucu.prompt()    hazır istem: kullanıcının menüden seçtiği hazır soru
"""


import asyncio
import os
import sys
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import urlsplit

import uvicorn
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse

# Masaüstü uygulamasıyla aynı modüller
import danisman
import piyasa
import portfoy
import sayfalar
from giris import KAPSAM, Giris
from hesap import KayitHatasi, hesap_ac

UYARI = "Bu bilgiler geçmiş fiyatlara dayanan basit bir hesaplamadır, yatırım tavsiyesi değildir."

# Kaydedilmiş fiyatlar bu süreden eskiyse internetten yeniden çekilir
TAZELIK = timedelta(minutes=60)

# Simge -> raporlarda yazılış (masaüstü uygulamasındaki ile aynı)
PARA_BIRIMLERI = {"₺": "TL", "$": "$", "€": "€"}


# ---------------------------------------------------------------- Kurulum ayarları
def _ortam(ad, en_az):
    """Zorunlu ortam değişkenini okur; yoksa ya da kısaysa sunucu hiç açılmaz (şifresiz yayına çıkmasın)."""
    deger = os.environ.get(ad, "").strip()
    if len(deger) < en_az:
        sys.exit(f"HATA: {ad} ortam değişkeni en az {en_az} karakter olmalı.")
    return deger


PORT = int(os.environ.get("PORT", "8000"))
# Render, sitenin internet adresini RENDER_EXTERNAL_URL ile kendisi verir
TABAN_ADRES = (os.environ.get("RENDER_EXTERNAL_URL") or f"http://localhost:{PORT}").rstrip("/")

giris = Giris(
    gizli_anahtar=_ortam("GIZLI_ANAHTAR", 32),
    kullanicilar={"hoca": _ortam("HOCA_SIFRE", 8), "ogrenci": _ortam("OGRENCI_SIFRE", 8)},
    taban_adres=TABAN_ADRES,
)

# instructions: yapay zekaya sunucunun ne işe yaradığını ve kuralları anlatır
sunucu = MCPServer(
    "akilli-birikim",
    title="Akıllı Birikim",
    instructions=(
        "Kullanıcının kişisel gelir, gider ve birikim kayıtlarını yönetir. Türkçe yanıt ver. "
        "Rakamları sadece araçlardan al, fiyat ya da kayıt uydurma. Tutar veya tür belirsizse kayıt "
        "eklemeden önce sor. Silmeden önce ilgili listeleme aracıyla doğru kaydı bul ve kullanıcıdan onay al. "
        "Birikim önerisi verirken bunun yatırım tavsiyesi olmadığını belirt. "
        "Hesap boş başlar ve öneri sadece kullanıcının kendi yazdıklarına göre çıkar. Kayıt yoksa ya da araç "
        "'eksik_bilgiler' döndürürse kullanıcıya gelirlerini, giderlerini, elindeki birikimleri, her ay harcamak için "
        "ayırmak istediği parayı ve risk tercihini sor; cevabını kayitlarimi_gir ile tek seferde kaydet, sonra "
        "birikim_onerisi çağır. Söylemediği bir rakamı tahmin edip kaydetme. Aynı bilgiyi ikinci kez kaydetmemek "
        "için önce islemleri_listele ve birikimlerim ile neyin kayıtlı olduğuna bak."
    ),
    # Giriş yapılmadan hiçbir araç çalışmaz: kurallar giris.py içinde
    auth_server_provider=giris,
    auth=AuthSettings(
        issuer_url=TABAN_ADRES,
        resource_server_url=giris.mcp_adresi,
        validate_token_resource=True,
        required_scopes=[KAPSAM],
        client_registration_options=ClientRegistrationOptions(
            enabled=True, valid_scopes=[KAPSAM], default_scopes=[KAPSAM]),
    ),
)

# Araçların davranışını istemciye bildiren etiketler (ör. silme aracında istemci onay isteyebilir)
OKUR = ToolAnnotations(read_only_hint=True, open_world_hint=False)
INTERNETTEN_OKUR = ToolAnnotations(read_only_hint=True, open_world_hint=True)
EKLER = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
DEGISTIRIR = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False)

# Araç parametrelerinin açıklamalı türleri: yapay zeka parametreye ne yazacağını buradan anlar
Ay = Annotated[str | None, Field(description="YYYY-AA biçiminde ay, ör. 2026-12. Boşsa bu ay.")]
Tarih = Annotated[str | None, Field(description="YYYY-AA-GG biçiminde tarih. Boşsa bugün.")]
Tur = Literal["Gelir", "Gider"]
Risk = Literal["Düşük", "Orta", "Yüksek"]
Tutar = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Negatifsiz = Annotated[float, Field(ge=0, allow_inf_nan=False)]
VarlikKodu = Literal[tuple(portfoy.VARLIK_TURLERI)]


# ---------------------------------------------------------------- Yardımcılar
@contextmanager
def veritabani():
    """Giriş yapan kullanıcının kayıtlarını açar, iş bitince kapatır. Kullanıcı adı, Claude'un gönderdiği
    imzalı anahtardan okunur; yapay zeka ya da istemci başka birinin adını yazamaz."""
    anahtar = get_access_token()
    if anahtar is None or not anahtar.subject:
        raise ToolError("Önce giriş yapılmalı.")
    try:
        with hesap_ac(anahtar.subject) as db:
            yield db
    # Modüllerin verdiği Türkçe hata mesajlarını yapay zekanın okuyabileceği hataya çevir
    except (ValueError, KayitHatasi) as e:
        raise ToolError(str(e)) from e


# Ayı doğrular; boşsa bu ayı döndürür
def _ay(ay):
    if not ay:
        return date.today().strftime("%Y-%m")
    try:
        return datetime.strptime(ay, "%Y-%m").strftime("%Y-%m")
    except ValueError:
        raise ToolError(f"Ay YYYY-AA biçiminde olmalı (ör. 2026-12), gelen: {ay}") from None


# Tarihi doğrular; boşsa bugünü döndürür
def _tarih(tarih):
    if not tarih:
        return date.today().isoformat()
    try:
        return datetime.strptime(tarih, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ToolError(f"Tarih YYYY-AA-GG biçiminde olmalı (ör. 2026-12-28), gelen: {tarih}") from None


# Metin olarak saklanan ayarı sayıya çevirir; bozuksa 0
def _sayi(db, anahtar):
    try:
        return max(float(db.ayar(anahtar) or 0), 0)
    except ValueError:
        return 0.0


def _y(sayi, basamak=2):
    """Sonuçlar okunaklı olsun diye sayıları yuvarlar; None ise dokunmaz."""
    return None if sayi is None else round(sayi, basamak)


def _yuzde(oran):
    """0.0523 -> 5.23"""
    return None if oran is None else round(oran * 100, 2)


def _eksikler(db, ozet):
    """Kişinin henüz yazmadığı bilgiler. Yapay zeka bunları kullanıcıya sorar."""
    eksik = []
    if not ozet["gelir"]:
        eksik.append("bu ayın gelirleri")
    if not ozet["gider"]:
        eksik.append("bu ayın giderleri")
    if not db.varliklarim():
        eksik.append("eldeki birikimler (altın, döviz, hisse, kripto, nakit; hiç yoksa sorun değil)")
    if not db.ayar("secildi_yasam_payi"):
        eksik.append("her ay harcamak için ayrılacak para (yaşam payı)")
    if not db.ayar("secildi_risk_profili"):
        eksik.append("risk tercihi (Düşük, Orta, Yüksek)")
    return eksik


def _ayar_yaz(db, verilen):
    """Ayarları kaydeder ve kişinin bunları kendisinin seçtiğini not eder. Eski ve yeni değerleri döndürür."""
    degisen = {}
    for k, v in verilen.items():
        # Masaüstü uygulaması gibi tam sayıları ".0" olmadan sakla (5000.0 -> 5000)
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        degisen[k] = {"eski": db.ayar(k), "yeni": str(v).strip()}
        db.ayar_kaydet(k, str(v).strip())
        db.ayar_kaydet(f"secildi_{k}", "1")
    return degisen


def _kategori_bul(db, tur, kategori):
    """Kategoriyi kullanıcının listesinde bulur; yoksa yapay zekaya seçenekleri söyler."""
    liste = db.kategoriler(tur)
    eslesen = next((k for k in liste if _ayni(k, kategori)), None)
    if eslesen is None:
        raise ToolError(f"'{kategori}' diye bir {tur.lower()} kategorisi yok. Seçenekler: {', '.join(liste)}")
    return eslesen


def _piyasa_oku(yenile=False):
    """Piyasa verisini döndürür: (veri, uyarılar). Kayıtlı veri tazeyse onu, değilse internettekini kullanır."""
    kayitli = piyasa.onbellekten_oku()
    if kayitli and not yenile:
        try:
            yas = datetime.now() - datetime.strptime(kayitli["zaman"], "%d.%m.%Y %H:%M")
            if timedelta(minutes=-1) <= yas < TAZELIK:
                return _tl_olanlar(kayitli)
        except (KeyError, ValueError):
            pass  # zaman bilgisi bozuksa yeniden çek
    try:
        yeni = piyasa.piyasalari_guncelle()
    except OSError:  # ör. önbellek dosyasına yazılamadı
        yeni = {"varliklar": []}
    if yeni["varliklar"]:
        return _tl_olanlar(yeni)
    if kayitli:
        veri, uyarilar = _tl_olanlar(kayitli)
        return veri, [f"İnternetten fiyat alınamadı, {kayitli.get('zaman', '?')} tarihli kayıtlı veri kullanıldı."] + uyarilar
    return {"zaman": None, "varliklar": []}, ["İnternetten fiyat alınamadı ve kayıtlı veri de yok."]


def _tl_olanlar(veri):
    """Dolar kuru alınamazsa altın ve kripto dolar fiyatıyla kalır. Bunlar TL sanılmasın diye çıkarılır."""
    tl = [v for v in veri["varliklar"] if v.get("para_birimi") == "TL"]
    gelen = {v["sembol"] for v in tl}
    eksik = [ad for sembol, ad, _, _ in piyasa.VARLIKLAR if sembol not in gelen]
    uyarilar = [f"Fiyatı alınamayanlar: {', '.join(eksik)}"] if eksik else []
    return {"zaman": veri.get("zaman"), "varliklar": tl}, uyarilar


# ---------------------------------------------------------------- Gelir & Gider
@sunucu.tool(title="Aylık özet", annotations=OKUR)
def aylik_ozet(ay: Ay = None) -> dict:
    """Bir ayın toplam gelirini, giderini, kalanını, kategorilere göre harcamalarını, bütçe ve birikim hedefi durumunu verir."""
    ay = _ay(ay)
    with veritabani() as db:
        o = db.ay_ozeti(ay)
        limit, hedef, biriken = (_sayi(db, a) for a in ("butce_limiti", "hedef_tutar", "hedef_biriken"))
        sonuc = {
            "ay": ay, "para_birimi": db.ayar("para_birimi"),
            "gelir": _y(o["gelir"]), "gider": _y(o["gider"]), "kalan": _y(o["net"]),
            "tasarruf_orani_yuzde": _yuzde(o["net"] / o["gelir"]) if o["gelir"] else None,
            "gider_kategorileri": {k: _y(v) for k, v in o["gider_kategorileri"].items()},
        }
        if limit:
            sonuc["butce"] = {"limit": limit, "kalan": _y(limit - o["gider"]),
                              "kullanilan_yuzde": _yuzde(o["gider"] / limit), "asildi": o["gider"] > limit}
        if hedef:
            sonuc["hedef"] = {"ad": db.ayar("hedef_adi") or "Birikim hedefi", "tutar": hedef, "biriken": biriken,
                              "kalan": _y(max(hedef - biriken, 0)), "tamamlanan_yuzde": _yuzde(biriken / hedef)}
        eksik = _eksikler(db, o)
        if eksik:
            sonuc["eksik_bilgiler"] = eksik
        return sonuc


@sunucu.tool(title="İşlemleri listele", annotations=OKUR)
def islemleri_listele(
    ay: Ay = None,
    tur: Annotated[Tur | None, Field(description="Sadece gelirler ya da giderler. Boşsa ikisi de.")] = None,
    kategori: Annotated[str | None, Field(description="Sadece bu kategori. Boşsa hepsi.")] = None,
) -> dict:
    """Bir ayın gelir ve gider kayıtlarını numaralarıyla (id) listeler. Silinecek kaydı bulmak için de kullanılır."""
    ay = _ay(ay)
    with veritabani() as db:
        kayitlar = [k for k in db.islemler(ay)
                    if (not tur or k["tur"] == tur) and (not kategori or _ayni(k["kategori"], kategori))]
        return {"ay": ay, "para_birimi": db.ayar("para_birimi"), "adet": len(kayitlar), "kayitlar": kayitlar,
                "kayit_olan_aylar": db.aylar()}


# Büyük/küçük harf farkını yok sayarak karşılaştırır; i, ı, I ve İ aynı harf sayılır ("KIRA" = "Kira")
def _ayni(a, b):
    def sade(s):
        return s.strip().replace("I", "i").replace("İ", "i").replace("ı", "i").lower()
    return sade(a) == sade(b)


@sunucu.tool(title="Gelir / gider ekle", annotations=EKLER)
def islem_ekle(
    tur: Tur,
    kategori: Annotated[str, Field(description="kategorileri_listele aracındaki kategorilerden biri.")],
    tutar: Tutar,
    tarih: Tarih = None,
    aciklama: str = "",
) -> dict:
    """Yeni bir gelir ya da gider kaydı ekler."""
    tarih = _tarih(tarih)
    with veritabani() as db:
        eslesen = _kategori_bul(db, tur, kategori)
        kayit_id = db.islem_ekle(tur, eslesen, tutar, tarih, aciklama)
        o = db.ay_ozeti(tarih[:7])
        return {"eklenen": {"id": kayit_id, "tarih": tarih, "tur": tur, "kategori": eslesen,
                            "tutar": tutar, "aciklama": aciklama.strip()},
                "ayin_yeni_durumu": {"ay": tarih[:7], "gelir": _y(o["gelir"]), "gider": _y(o["gider"]), "kalan": _y(o["net"])}}


@sunucu.tool(title="Gelir / gider sil", annotations=DEGISTIRIR)
def islem_sil(islem_id: Annotated[int, Field(description="islemleri_listele aracındaki id")]) -> dict:
    """Tek bir gelir/gider kaydını kalıcı olarak siler. Önce kullanıcıdan onay al."""
    with veritabani() as db:
        kayit = next((k for k in db.islemler() if k["id"] == islem_id), None)
        if kayit is None:
            raise ToolError(f"{islem_id} numaralı kayıt bulunamadı.")
        db.islem_sil(islem_id)
        return {"silinen": kayit}


@sunucu.tool(title="Kategorileri listele", annotations=OKUR)
def kategorileri_listele() -> dict:
    """Kullanılabilecek gelir ve gider kategorilerini verir."""
    with veritabani() as db:
        return {"gelir": db.kategoriler("Gelir"), "gider": db.kategoriler("Gider")}


# ---------------------------------------------------------------- Piyasalar
@sunucu.tool(title="Piyasa durumu", annotations=INTERNETTEN_OKUR)
def piyasa_durumu(
    grup: Annotated[Literal["Borsa", "Altın", "Döviz", "Kripto"] | None, Field(description="Boşsa hepsi.")] = None,
    yenile: Annotated[bool, Field(description="True ise kayıtlı fiyat yeni olsa bile internetten tekrar çeker.")] = False,
) -> dict:
    """Borsa, altın, döviz ve kripto fiyatlarını (TL), değişimlerini ve 0-100 arası yükselme potansiyeli puanını verir.
    Puan: 50 nötr, 70 üstü güçlü yükseliş, 30 altı düşüş trendi. Fiyatlar en fazla bir saatte bir yenilenir."""
    veri, uyarilar = _piyasa_oku(yenile)
    secilen = [v for v in veri["varliklar"] if not grup or v["grup"] == grup]
    return {
        "guncelleme": veri["zaman"], "uyarilar": uyarilar,
        "varliklar": [
            {"ad": v["ad"], "grup": v["grup"], "fiyat_tl": _y(v["fiyat"], 4), "gunluk_yuzde": _yuzde(v["gunluk"]),
             "aylik_yuzde": _yuzde(v["aylik"]), "uc_aylik_yuzde": _yuzde(v["uc_aylik"]),
             "yillik_oynaklik_yuzde": _yuzde(v["oynaklik"]), "puan": v["puan"], "sinyal": v["sinyal"]}
            for v in sorted(secilen, key=lambda v: -v["puan"])],
        "not": UYARI,
    }


# ---------------------------------------------------------------- Birikimlerim
@sunucu.tool(title="Birikimlerim", annotations=INTERNETTEN_OKUR)
def birikimlerim() -> dict:
    """Kullanıcının elindeki altın, döviz, hisse, kripto ve nakdin güncel TL değerini, kâr/zararını ve değer kaybı riskini hesaplar."""
    with veritabani() as db:
        kayitlar = db.varliklarim()
    if not kayitlar:
        return {"toplam_deger_tl": 0, "varliklar": [], "uyarilar": ["Henüz kayıtlı birikim yok."]}
    veri, uyarilar = _piyasa_oku()
    d = portfoy.degerle(kayitlar, veri["varliklar"])
    if d["eksik_fiyat"]:
        uyarilar.append(f"{d['eksik_fiyat']} varlığın fiyatı yok, toplama katılmadı.")
    return {
        "fiyat_zamani": veri["zaman"],
        "toplam_deger_tl": _y(d["toplam"]), "gunluk_degisim_tl": _y(d["gunluk"]),
        # Kâr/zarar sadece alış fiyatı girilmiş varlıklar için hesaplanabilir
        "kar_zarar_tl": _y(d["kar"]), "kar_zarar_yuzde": _yuzde(d["kar_orani"]),
        "grup_dagilimi_tl": {g: _y(t) for g, t in d["gruplar"].items()},
        "varliklar": [
            {"id": s["id"], "ad": s["ad"], "miktar": s["miktar"], "birim": s["birim"], "tarih": s["tarih"],
             "aciklama": s["aciklama"], "alis_fiyati_tl": s["alis_fiyati"] or None,
             "birim_fiyat_tl": _y(s["birim_fiyat"], 4), "deger_tl": _y(s["deger"]),
             "kar_zarar_tl": _y(s["kar"]), "kar_zarar_yuzde": _yuzde(s["kar_orani"]),
             "risk": s["risk"], "risk_nedenleri": s["nedenler"]}
            for s in d["satirlar"]],
        "uyarilar": uyarilar + d["uyarilar"], "not": UYARI,
    }


@sunucu.tool(title="Birikim ekle", annotations=EKLER)
def varlik_ekle(
    kod: Annotated[VarlikKodu, Field(description="Varlık kodu: " + ", ".join(
        f"{k}={v[0]} ({v[3]})" for k, v in portfoy.VARLIK_TURLERI.items()))],
    miktar: Tutar,
    alis_fiyati_tl: Annotated[float, Field(ge=0, allow_inf_nan=False, description="1 birimin TL alış fiyatı. Bilinmiyorsa 0.")] = 0,
    tarih: Tarih = None,
    aciklama: str = "",
) -> dict:
    """Kullanıcının elindeki bir varlığı (ör. 5 gram altın) birikimlerine kaydeder. Gerçek alım satım yapmaz."""
    tarih = _tarih(tarih)
    with veritabani() as db:
        varlik_id = db.varlik_ekle(kod, miktar, alis_fiyati_tl, tarih, aciklama)
    return {"eklenen": {"id": varlik_id, "ad": portfoy.tur_adi(kod), "miktar": miktar,
                        "birim": portfoy.VARLIK_TURLERI[kod][3], "alis_fiyati_tl": alis_fiyati_tl or None, "tarih": tarih}}


@sunucu.tool(title="Birikim sil", annotations=DEGISTIRIR)
def varlik_sil(varlik_id: Annotated[int, Field(description="birikimlerim aracındaki id")]) -> dict:
    """Tek bir birikim kaydını kalıcı olarak siler. Önce kullanıcıdan onay al."""
    with veritabani() as db:
        kayit = next((k for k in db.varliklarim() if k["id"] == varlik_id), None)
        if kayit is None:
            raise ToolError(f"{varlik_id} numaralı birikim bulunamadı.")
        db.varlik_sil(varlik_id)
    return {"silinen": {**kayit, "ad": portfoy.tur_adi(kayit["kod"])}}


# ---------------------------------------------------------------- Hepsini tek seferde girme
class Islem(BaseModel):
    """Toplu girişteki tek bir gelir ya da gider."""
    kategori: str = Field(description="Gelir: Maaş, Burs, Harçlık, Ek iş, Kira geliri, Diğer. Gider: Kira, Market, "
                          "Faturalar, Ulaşım, Eğitim, Sağlık, Eğlence, Giyim, Yeme-içme, Abonelik, Kredi/Borç, Diğer.")
    tutar: Tutar
    tarih: Tarih = None
    aciklama: str = ""


class Birikim(BaseModel):
    """Toplu girişteki tek bir varlık."""
    kod: VarlikKodu = Field(description="varlik_ekle aracındaki varlık kodu, ör. gram_altin, ceyrek, usd, nakit")
    miktar: Tutar
    alis_fiyati_tl: Negatifsiz = Field(0, description="1 birimin TL alış fiyatı. Bilinmiyorsa 0.")


@sunucu.tool(title="Kayıtlarımı gir", annotations=EKLER)
def kayitlarimi_gir(
    gelirler: list[Islem] = [],
    giderler: list[Islem] = [],
    birikimler: Annotated[list[Birikim], Field(description="Kişinin elinde şu an bulunan varlıklar.")] = [],
    yasam_payi: Annotated[Negatifsiz | None, Field(description="Her ay harcamak için ayrılacak tutar.")] = None,
    risk_profili: Risk | None = None,
    mevcut_acil_fon: Annotated[Negatifsiz | None, Field(
        description="Acil durum için kenarda tutulan para. Aynı parayı birikimlere nakit olarak da yazma.")] = None,
) -> dict:
    """Kişinin gelirlerini, giderlerini, elindeki birikimleri ve tercihlerini tek seferde kaydeder. Mevcut kayıtlara
    ekler, onları silmez. Sadece kullanıcının söylediği rakamları yaz. Bir satır hatalıysa hiçbiri kaydedilmez."""
    ayarlar = {k: v for k, v in {"yasam_payi": yasam_payi, "risk_profili": risk_profili,
                                 "mevcut_acil_fon": mevcut_acil_fon}.items() if v is not None}
    if not (gelirler or giderler or birikimler or ayarlar):
        raise ToolError("Kaydedilecek en az bir bilgi ver.")
    with veritabani() as db:
        # Önce hepsini denetle, sonra yaz: yarısı kaydedilmiş bir liste oluşmasın
        satirlar = [(tur, _kategori_bul(db, tur, i.kategori), i.tutar, _tarih(i.tarih), i.aciklama)
                    for tur, liste in (("Gelir", gelirler), ("Gider", giderler)) for i in liste]
        for satir in satirlar:
            db.islem_ekle(*satir)
        for b in birikimler:
            db.varlik_ekle(b.kod, b.miktar, b.alis_fiyati_tl)
        _ayar_yaz(db, ayarlar)
        ay = _ay(None)
        o = db.ay_ozeti(ay)
        return {"eklenen": {"gelir": len(gelirler), "gider": len(giderler), "birikim": len(birikimler),
                            "ayarlar": ayarlar},
                "bu_ay": {"ay": ay, "gelir": _y(o["gelir"]), "gider": _y(o["gider"]), "kalan": _y(o["net"])},
                "eksik_bilgiler": _eksikler(db, o)}


# ---------------------------------------------------------------- Birikim önerisi
def _birikime_gore_ayarla(sonuc, varliklar):
    """Yatırılacak parayı, kişinin elindekilerle birlikte hedef dağılıma yaklaşacak şekilde paylaştırır.

    Örnek: hedefte altın %30 ama birikimin çoğu zaten altınsa, bu ayın parası az olan gruplara gider.
    """
    yatirilacak = sum(d["tutar"] for d in sonuc["dagilim"])
    toplam = varliklar["toplam"] + yatirilacak
    for d in sonuc["dagilim"]:
        d["hedef"] = d["yuzde"]
        d["eksik"] = max(toplam * d["yuzde"] / 100 - varliklar["gruplar"].get(d["grup"], 0), 0)
    eksik_toplam = sum(d["eksik"] for d in sonuc["dagilim"])
    for d in sonuc["dagilim"]:
        d["yuzde"] = d["eksik"] / eksik_toplam * 100
        yeni = yatirilacak * d["eksik"] / eksik_toplam
        if d.get("miktar"):
            d["miktar"] *= yeni / d["tutar"]
        d["tutar"] = yeni


def _birikim_bolumu(sonuc, varliklar):
    """Rapora eklenen 'elindeki birikimler' bölümü."""
    hedefler = {d["grup"]: d["hedef"] for d in sonuc["dagilim"]}
    satirlar = [f"ELİNDEKİ BİRİKİMLER  (toplam {danisman.tl(varliklar['toplam'])})", "-" * 44]
    for grup in sorted(set(varliklar["gruplar"]) | set(hedefler), key=lambda g: -varliklar["gruplar"].get(g, 0)):
        tutar = varliklar["gruplar"].get(grup, 0)
        satir = f"* {grup:<12} {danisman.tl(tutar)}  (şu an %{tutar / varliklar['toplam'] * 100:.0f}"
        satirlar.append(satir + (f", hedef %{hedefler.get(grup, 0):.0f})" if hedefler else ")"))
    if hedefler:
        satirlar.append("Bu ayın parası, elindekilerle birlikte hedefe yaklaşacak şekilde paylaştırıldı.")
        fazla = [d["grup"] for d in sonuc["dagilim"] if d["tutar"] < 0.01]
        if fazla:
            satirlar.append(f"Zaten yeterince olduğu için bu ay eklenmeyenler: {', '.join(fazla)}")
    satirlar += [f"(!) {u}" for u in varliklar["uyarilar"]]
    return satirlar


def _oneri_raporu(ay, **gecici):
    """Kayıtlı ayarlarla (varsa geçici değerlerle) öneri raporunu hazırlar."""
    ay = _ay(ay)
    with veritabani() as db:
        ayarlar = {a: _sayi(db, a) for a in ("yasam_payi", "acil_durum_ay", "mevcut_acil_fon")}
        ayarlar["risk_profili"] = db.ayar("risk_profili")
        ozet, simge = db.ay_ozeti(ay), db.ayar("para_birimi")
        eksik, kayitlar = _eksikler(db, ozet), db.varliklarim()
        secilmeyen = [(a, ad) for a, ad in (("yasam_payi", "yaşam payı"), ("risk_profili", "risk profili"))
                      if not db.ayar(f"secildi_{a}") and gecici.get(a) is None]
    # Gelir yazılmadan öneri çıkmaz; uydurma rakamla rapor vermek yerine neyin sorulacağı söylenir
    if not ozet["gelir"]:
        return (f"{ay} ayı için gelir yazılmamış, bu yüzden öneri hazırlanamadı.\n"
                f"Kullanıcıya şunları sor: {'; '.join(eksik)}.\n"
                "Cevabını kayitlarimi_gir ile kaydedip öneriyi tekrar iste.")
    # Kullanıcı "yüksek riskle dene" gibi bir şey dediyse sadece bu hesapta kullanılır, kaydedilmez
    ayarlar.update({k: v for k, v in gecici.items() if v is not None})
    danisman.PARA_BIRIMI = PARA_BIRIMLERI.get(simge, "TL")
    veri, uyarilar = _piyasa_oku()
    sonuc = danisman.oneri_olustur(ozet, ayarlar, veri["varliklar"])
    # Fiyatlar TL olduğu için, kayıtlar $ ya da € ise "kaç gram alınır" hesabı yanlış olur; gösterme
    if danisman.PARA_BIRIMI != "TL":
        for d in sonuc["dagilim"]:
            d.pop("miktar", None)
    # Kişinin elindeki birikimleri de hesaba kat (fiyatlar TL olduğu için sadece TL hesaplarda)
    bolum = []
    if kayitlar and danisman.PARA_BIRIMI == "TL":
        varliklar = portfoy.degerle(kayitlar, veri["varliklar"])
        if varliklar["toplam"] > 0:
            if sonuc["dagilim"]:
                _birikime_gore_ayarla(sonuc, varliklar)
            bolum = _birikim_bolumu(sonuc, varliklar)
            sonuc["dagilim"] = [d for d in sorted(sonuc["dagilim"], key=lambda d: -d["tutar"]) if d["tutar"] >= 0.01]
        if varliklar["eksik_fiyat"]:
            bolum.append(f"(!) {varliklar['eksik_fiyat']} varlığın fiyatı alınamadı, hesaba katılmadı.")
    rapor = danisman.rapor_metni(sonuc, ay)
    if bolum:
        rapor += "\n\n" + "\n".join(bolum)
    if not ozet["gider"]:
        rapor += "\n\n(!) Bu ay için hiç gider yazılmamış. Giderler eklenince öneri değişir."
    if secilmeyen:
        degerler = ", ".join(f"{ad}: {ayarlar[a]:g} TL" if a == "yasam_payi" and danisman.PARA_BIRIMI == "TL"
                             else f"{ad}: {ayarlar[a]}" for a, ad in secilmeyen)
        rapor += f"\n\n(!) Kullanıcı seçmediği için varsayılan kullanıldı ({degerler}). Kendi tercihini sor."
    if uyarilar:
        rapor += "\n\nPiyasa verisi: " + " ".join(uyarilar)
    return rapor


@sunucu.tool(title="Birikim önerisi", annotations=INTERNETTEN_OKUR)
def birikim_onerisi(
    ay: Ay = None,
    risk_profili: Annotated[Risk | None, Field(description="Boşsa kayıtlı ayar.")] = None,
    yasam_payi: Annotated[Negatifsiz | None, Field(description="Harcamak için ayrılacak tutar. Boşsa kayıtlı ayar.")] = None,
    acil_durum_ay: Annotated[Negatifsiz | None, Field(description="Acil fon kaç aylık gider olsun. Boşsa kayıtlı ayar.")] = None,
    mevcut_acil_fon: Annotated[Negatifsiz | None, Field(description="Kenarda duran acil fon. Boşsa kayıtlı ayar.")] = None,
) -> str:
    """Kişinin kendi yazdığı gelir, gider ve birikimlere göre öneri raporu hazırlar: kalan paradan yaşam payını ve acil
    durum fonunu ayırır, gerisini elindeki birikimleri de hesaba katıp mevduat, altın, döviz, borsa ve kriptoya dağıtır.
    Verilen değerler sadece bu hesapta kullanılır, ayarlara kaydedilmez."""
    return _oneri_raporu(ay, risk_profili=risk_profili, yasam_payi=yasam_payi,
                         acil_durum_ay=acil_durum_ay, mevcut_acil_fon=mevcut_acil_fon)


# ---------------------------------------------------------------- Ayarlar
# Yapay zekanın görüp değiştirebileceği ayarlar. PIN ve görünüm ayarları bilerek burada yok.
ACIK_AYARLAR = ("yasam_payi", "risk_profili", "acil_durum_ay", "mevcut_acil_fon", "butce_limiti",
                "hedef_adi", "hedef_tutar", "hedef_biriken")


@sunucu.tool(title="Ayarları göster", annotations=OKUR)
def ayarlari_goster() -> dict:
    """Yaşam payı, risk profili, acil durum fonu, bütçe limiti ve birikim hedefi ayarlarını gösterir."""
    with veritabani() as db:
        return {"para_birimi": db.ayar("para_birimi"), **{a: db.ayar(a) for a in ACIK_AYARLAR}}


@sunucu.tool(title="Ayarları değiştir", annotations=DEGISTIRIR)
def ayarlari_degistir(
    yasam_payi: Annotated[Negatifsiz | None, Field(description="Her ay harcamak için ayrılan tutar")] = None,
    risk_profili: Risk | None = None,
    acil_durum_ay: Annotated[Negatifsiz | None, Field(description="Acil fon hedefi kaç aylık gider olsun")] = None,
    mevcut_acil_fon: Negatifsiz | None = None,
    butce_limiti: Annotated[Negatifsiz | None, Field(description="Aylık gider limiti, 0 = limit yok")] = None,
    hedef_adi: Annotated[str | None, Field(description="Birikim hedefinin adı, ör. Tatil")] = None,
    hedef_tutar: Annotated[Negatifsiz | None, Field(description="Hedef tutarı, 0 = hedef yok")] = None,
    hedef_biriken: Annotated[Negatifsiz | None, Field(description="Hedef için şu ana kadar biriken toplam")] = None,
) -> dict:
    """Sadece verilen ayarları kalıcı olarak değiştirir, diğerlerine dokunmaz."""
    verilen = {"yasam_payi": yasam_payi, "risk_profili": risk_profili, "acil_durum_ay": acil_durum_ay,
               "mevcut_acil_fon": mevcut_acil_fon, "butce_limiti": butce_limiti, "hedef_adi": hedef_adi,
               "hedef_tutar": hedef_tutar, "hedef_biriken": hedef_biriken}
    verilen = {k: v for k, v in verilen.items() if v is not None}
    if not verilen:
        raise ToolError("Değiştirilecek en az bir ayar ver.")
    with veritabani() as db:
        degisen = _ayar_yaz(db, verilen)
    return {"degisen": degisen}


# ---------------------------------------------------------------- Kaynak ve hazır istemler
@sunucu.resource("birikim://rapor/bu-ay", title="Bu ayın birikim raporu", mime_type="text/plain")
def bu_ay_raporu() -> str:
    """Bu ayın gelir-gider özeti ve birikim önerisi (kayıtlı ayarlarla)."""
    return _oneri_raporu(None)


@sunucu.prompt(title="Kayıtlarımı gir ve öneri al")
def basla() -> str:
    """Gelir, gider ve birikimleri sorar, kaydeder ve bunlara göre öneri verir."""
    return ("Kendi bilgilerime göre birikim önerisi almak istiyorum. Önce kayıtlı bir şeyim var mı bak. Yoksa bana "
            "gelirlerimi, giderlerimi, elimdeki birikimleri, her ay harcamak için ayırmak istediğim parayı ve risk "
            "tercihimi sor. Cevabımı kayitlarimi_gir ile kaydet, sonra birikim_onerisi ile öneriyi göster ve sade anlat.")


@sunucu.prompt(title="Bu ayı yorumla")
def ayi_yorumla() -> str:
    """Bu ayın harcamalarını ve birikim önerisini yorumlatır, eylem planı ister."""
    # Masaüstündeki "Yapay zekaya yorumlat" butonunun karşılığı. Burada API anahtarı gerekmez,
    # çünkü yorumu sunucuyu kullanan yapay zekanın kendisi yapar.
    return (
        "aylik_ozet, birikim_onerisi ve piyasa_durumu araçlarını kullanarak bu ayımı değerlendir: "
        "1) harcama alışkanlıklarımı kısaca yorumla, 2) önerilen dağılımın mantıklı olup olmadığını söyle, "
        "3) öne çıkan varlıkları riskleriyle anlat, 4) 3-5 maddelik somut bir eylem planı ver. "
        "Sadece araçlardan gelen rakamları kullan, sade yaz ve bunun yatırım tavsiyesi olmadığını belirt."
    )


@sunucu.prompt(title="Birikimimin riskini incele")
def riski_incele() -> str:
    """Eldeki varlıkların kâr/zarar ve değer kaybı riskini yorumlatır."""
    return ("birikimlerim aracını kullanarak elimdeki varlıkları incele. Kâr ve zararı özetle, değer kaybı riski "
            "yüksek olanları nedenleriyle açıkla ve dağılımın dengeli olup olmadığını söyle. "
            "Bunun yatırım tavsiyesi olmadığını belirt.")


# ---------------------------------------------------------------- Web sayfaları
# Sayfalar başka sitelerin içine gömülemesin ve giriş bağlantısı dışarı sızmasın
BASLIKLAR = {"X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
             "X-Content-Type-Options": "nosniff"}


def _html(metin, durum=200):
    return HTMLResponse(metin, status_code=durum, headers=BASLIKLAR)


@sunucu.custom_route("/", methods=["GET"])
async def ana_sayfa(istek):
    araclar = [(t.name, t.title or t.name) for t in await sunucu.list_tools()]
    return _html(sayfalar.tanitim(giris.mcp_adresi, araclar))


# Render sunucunun ayakta olup olmadığını buradan denetler
@sunucu.custom_route("/saglik", methods=["GET"])
async def saglik(istek):
    return PlainTextResponse("ok")


@sunucu.custom_route("/giris", methods=["GET", "POST"])
async def giris_sayfasi(istek):
    form = await istek.form() if istek.method == "POST" else istek.query_params
    metin = str(form.get("istek", ""))
    bilgi = giris.giris_istegi(metin)
    if bilgi is None:
        return _html(sayfalar.gecersiz_giris(), 400)
    donus = urlsplit(bilgi["adres"]).hostname
    if istek.method == "GET":
        return _html(sayfalar.giris(metin, donus))

    kisi = str(form.get("kullanici", "")).strip().lower()
    if giris.cok_deneme(kisi):
        return _html(sayfalar.giris(metin, donus, "Çok fazla yanlış deneme oldu. 10 dakika sonra tekrar dene.", kisi), 429)
    if not giris.sifre_dogru(kisi, str(form.get("sifre", ""))):
        await asyncio.sleep(0.5)  # art arda şifre denemeyi yavaşlatır
        return _html(sayfalar.giris(metin, donus, "Kullanıcı adı ya da şifre yanlış.", kisi), 401)
    # 303: tarayıcı şifreyi bir sonraki adrese taşımadan Claude'a döner
    return RedirectResponse(giris.izin_ver(bilgi, kisi), status_code=303, headers=BASLIKLAR)


# stateless: her istek tek başına yeterlidir, sunucu uyuyup uyansa da Claude'un bağlantısı bozulmaz
uygulama = sunucu.streamable_http_app(
    stateless_http=True, json_response=True,
    transport_security=TransportSecuritySettings(
        allowed_hosts=[urlsplit(TABAN_ADRES).netloc],
        allowed_origins=[TABAN_ADRES, "https://claude.ai", "https://claude.com"]),
)

if __name__ == "__main__":
    uvicorn.run(uygulama, host="0.0.0.0", port=PORT, access_log=False)
