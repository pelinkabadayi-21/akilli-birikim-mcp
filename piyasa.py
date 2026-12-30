"""İnternetten borsa, altın, döviz ve kripto verisi çeker ve yükselme potansiyeli puanı hesaplar.

Veri kaynağı: Yahoo Finance'in herkese açık grafik servisi (API anahtarı gerekmez).
Sadece Python'un kendi kütüphaneleri kullanılır (ek kurulum yok).
"""

# json: gelen veriyi çözmek, math: logaritma ve karekök, urllib: internetten veri çekmek için
import json
import math
import time
import urllib.request
# ThreadPoolExecutor: 14 varlığı aynı anda (paralel) indirip beklemeyi kısaltır
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import yollar

# İnternet olmadığında son veriyi göstermek için kaydedilen önbellek dosyası
ONBELLEK = yollar.veri("piyasa_onbellek.json")
# Yahoo Finance adresi: {sembol} yerine varlık sembolü konur; son 6 ayın günlük fiyatları istenir
URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sembol}?range=6mo&interval=1d"
# 1 ons = 31,1 gram (ons fiyatını gram fiyatına çevirmek için)
ONS_GRAM = 31.1034768

# (Sembol, görünen ad, grup, para birimi)
VARLIKLAR = [
    ("XU100.IS", "BIST 100 Endeksi", "Borsa", "TL"),
    ("THYAO.IS", "Türk Hava Yolları", "Borsa", "TL"),
    ("ASELS.IS", "Aselsan", "Borsa", "TL"),
    ("BIMAS.IS", "BİM Mağazalar", "Borsa", "TL"),
    ("KCHOL.IS", "Koç Holding", "Borsa", "TL"),
    ("TUPRS.IS", "Tüpraş", "Borsa", "TL"),
    ("USDTRY=X", "Dolar (USD/TL)", "Döviz", "TL"),
    ("EURTRY=X", "Euro (EUR/TL)", "Döviz", "TL"),
    ("GBPTRY=X", "Sterlin (GBP/TL)", "Döviz", "TL"),
    ("GC=F", "Altın (ons)", "Altın", "USD"),
    ("SI=F", "Gümüş (ons)", "Altın", "USD"),
    ("BTC-USD", "Bitcoin", "Kripto", "USD"),
    ("ETH-USD", "Ethereum", "Kripto", "USD"),
    ("SOL-USD", "Solana", "Kripto", "USD"),
]


def seri_cek(sembol, zaman_asimi=15):
    """Bir sembolün son 6 aylık günlük kapanışlarını [(gün, fiyat), ...] olarak döndürür."""
    # Tarayıcı gibi görünmek için User-Agent başlığı eklenir (yoksa sunucu isteği reddedebilir)
    istek = urllib.request.Request(
        URL.format(sembol=urllib.request.quote(sembol)),
        headers={"User-Agent": "Mozilla/5.0 (BirikimAsistani)"},
    )
    # İsteği gönder ve gelen JSON cevabı oku (15 saniyede cevap gelmezse hata verir)
    with urllib.request.urlopen(istek, timeout=zaman_asimi) as yanit:
        veri = json.load(yanit)
    # Cevabın içinden zaman damgalarını ve kapanış fiyatlarını al
    sonuc = veri["chart"]["result"][0]
    zamanlar = sonuc.get("timestamp") or []
    kapanislar = sonuc["indicators"]["quote"][0].get("close") or []
    seri = []
    # Fiyatı boş (None) olan günleri atla, zaman damgasını tarihe çevir
    for t, f in zip(zamanlar, kapanislar):
        if f is not None:
            gun = datetime.fromtimestamp(t, tz=timezone.utc).date().isoformat()
            seri.append((gun, float(f)))
    # Anlık fiyat genelde meta içinde daha güncel
    anlik = sonuc.get("meta", {}).get("regularMarketPrice")
    if anlik and seri:
        seri[-1] = (seri[-1][0], float(anlik))
    return seri


def _carp(seri_a, seri_b, katsayi=1.0):
    """İki seriyi aynı günlere göre çarpar (ör. ons altın USD x USD/TL)."""
    b = dict(seri_b)
    # son_b: tatil vb. nedenle o gün kur yoksa bir önceki günün kuru kullanılır
    son_b = None
    sonuc = []
    for gun, fa in seri_a:
        if gun in b:
            son_b = b[gun]
        if son_b is not None:
            sonuc.append((gun, fa * son_b * katsayi))
    return sonuc


def metrikler(seri):
    """Fiyat serisinden değişim, oynaklık ve 0-100 arası yükselme potansiyeli puanı hesaplar."""
    # En az 25 günlük veri yoksa güvenilir hesap yapılamaz
    if len(seri) < 25:
        return None
    gunler = [datetime.fromisoformat(g) for g, _ in seri]
    fiyatlar = [f for _, f in seri]
    son = fiyatlar[-1]

    # n gün önceki (veya ona en yakın önceki) fiyatı bulan yardımcı fonksiyon
    def gun_once(n):
        hedef = gunler[-1].toordinal() - n
        for g, f in zip(reversed(gunler), reversed(fiyatlar)):
            if g.toordinal() <= hedef:
                return f
        return fiyatlar[0]

    # Günlük, aylık (30 gün) ve 3 aylık (90 gün) değişim oranları
    d1 = son / fiyatlar[-2] - 1
    d30 = son / gun_once(30) - 1
    d90 = son / gun_once(90) - 1

    # Günlük logaritmik getiriler; son 60 günün standart sapması oynaklığı (riski) verir
    getiriler = [math.log(fiyatlar[i] / fiyatlar[i - 1]) for i in range(1, len(fiyatlar))]
    son_getiri = getiriler[-60:]
    ort = sum(son_getiri) / len(son_getiri)
    std = math.sqrt(sum((r - ort) ** 2 for r in son_getiri) / max(len(son_getiri) - 1, 1))
    # Yıllık oynaklık: borsada yılda ~252 işlem günü olduğu için kök(252) ile çarpılır
    yillik_oynaklik = std * math.sqrt(252)
    aylik_oynaklik = max(std * math.sqrt(21), 0.005)

    # 20 ve 50 günlük hareketli ortalamalar (trend göstergesi)
    ort20 = sum(fiyatlar[-20:]) / 20
    ort50 = sum(fiyatlar[-50:]) / min(50, len(fiyatlar))

    # Momentum: son 1 ay ve son 3 ayın aylık ortalaması
    momentum = 0.5 * d30 + 0.5 * (d90 / 3)
    risk_ayarli = momentum / aylik_oynaklik          # Sharpe benzeri oran
    # Trend: fiyat ortalamaların üstündeyse artı, altındaysa eksi puan
    trend = 0.0
    if son > ort50:
        trend += 0.25
    if ort20 > ort50:
        trend += 0.25
    if son < ort50 and ort20 < ort50:
        trend -= 0.25
    # tanh fonksiyonu sonucu -1 ile +1 arasına sıkıştırır; böylece puan 0-100 arasında kalır
    puan = 50 + 50 * math.tanh(0.6 * risk_ayarli + trend)
    puan = max(0.0, min(100.0, puan))

    # Puanı kullanıcının anlayacağı bir sinyal metnine çevir
    if puan >= 70:
        sinyal = "Güçlü yükseliş"
    elif puan >= 55:
        sinyal = "Olumlu"
    elif puan >= 45:
        sinyal = "Nötr"
    elif puan >= 30:
        sinyal = "Zayıf"
    else:
        sinyal = "Düşüş trendi"

    # Arayüzde gösterilecek tüm değerler
    return {
        "fiyat": son, "gunluk": d1, "aylik": d30, "uc_aylik": d90,
        "oynaklik": yillik_oynaklik, "puan": round(puan, 1), "sinyal": sinyal,
    }


def piyasalari_guncelle():
    """Tüm varlıkları internetten çeker, TL karşılıklarını ekler, sonuçları önbelleğe yazar."""
    # Tüm sembolleri 8 iş parçacığıyla aynı anda indir
    with ThreadPoolExecutor(max_workers=8) as havuz:
        sonuclar = dict(zip(
            [v[0] for v in VARLIKLAR],
            havuz.map(_guvenli_cek, [v[0] for v in VARLIKLAR]),
        ))

    # Hiç veri gelmeyen semboller (arayüzde uyarı olarak gösterilir)
    hatalar = [s for s, seri in sonuclar.items() if not seri]
    # Dolar kuru: altın ve kriptoyu TL'ye çevirmek için gerekli
    usdtry = sonuclar.get("USDTRY=X") or []
    tablo = []

    # Her varlık için TL'ye çevirme ve puan hesabı
    for sembol, ad, grup, pb in VARLIKLAR:
        seri = sonuclar.get(sembol)
        if not seri:
            continue
        # Altın/gümüş: ons-USD fiyatını gram-TL'ye çevir (Türkiye'de alışılan birim)
        if sembol in ("GC=F", "SI=F") and usdtry:
            seri = _carp(seri, usdtry, 1 / ONS_GRAM)
            ad = "Gram Altın" if sembol == "GC=F" else "Gram Gümüş"
            pb = "TL"
        # Kripto: USD fiyatını TL'ye çevir
        elif grup == "Kripto" and usdtry:
            seri = _carp(seri, usdtry)
            pb = "TL"
        # Değişim, oynaklık ve puanı hesapla; tabloya ekle
        m = metrikler(seri)
        if m:
            m.update({"sembol": sembol, "ad": ad, "grup": grup, "para_birimi": pb})
            tablo.append(m)

    # Güncelleme zamanıyla birlikte sonucu önbelleğe yaz (veri geldiyse)
    veri = {"zaman": time.strftime("%d.%m.%Y %H:%M"), "varliklar": tablo, "hatalar": hatalar}
    if tablo:
        with open(ONBELLEK, "w", encoding="utf-8") as f:
            json.dump(veri, f, ensure_ascii=False, indent=1)
    return veri


# Bir sembol çekilemezse program çökmesin diye hatayı yakalayıp None döndürür
def _guvenli_cek(sembol):
    try:
        return seri_cek(sembol)
    except Exception:
        return None


def onbellekten_oku():
    """İnternet yoksa son kaydedilen piyasa verisini döndürür."""
    try:
        with open(ONBELLEK, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None
