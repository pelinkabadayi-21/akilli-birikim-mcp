"""Birikimlerim: elindeki varlıkların (altın, döviz, hisse, kripto, nakit) güncel değeri ve riski.

Fiyatlar piyasa.py'nin çektiği verilerden gelir (hepsi TL). Hesaplar arayüzden bağımsızdır.
"""

# ---- Desteklenen varlık türleri ----
# kod: (görünen ad, piyasa sembolü, 1 birimin piyasa fiyatına çarpanı, birim, grup)
# Çeyrek/yarım/tam altın 22 ayar sikkelerin has altın karşılığıyla yaklaşık hesaplanır.
VARLIK_TURLERI = {
    "gram_altin":  ("Gram Altın", "GC=F", 1.0, "gram", "Altın"),
    "ceyrek":      ("Çeyrek Altın", "GC=F", 1.75 * 0.916, "adet", "Altın"),
    "yarim":       ("Yarım Altın", "GC=F", 3.50 * 0.916, "adet", "Altın"),
    "tam":         ("Tam Altın", "GC=F", 7.00 * 0.916, "adet", "Altın"),
    "bilezik22":   ("22 Ayar Bilezik", "GC=F", 0.916, "gram", "Altın"),
    "gram_gumus":  ("Gram Gümüş", "SI=F", 1.0, "gram", "Altın"),
    "usd":         ("Dolar", "USDTRY=X", 1.0, "$", "Döviz"),
    "eur":         ("Euro", "EURTRY=X", 1.0, "€", "Döviz"),
    "gbp":         ("Sterlin", "GBPTRY=X", 1.0, "£", "Döviz"),
    "btc":         ("Bitcoin", "BTC-USD", 1.0, "BTC", "Kripto"),
    "eth":         ("Ethereum", "ETH-USD", 1.0, "ETH", "Kripto"),
    "sol":         ("Solana", "SOL-USD", 1.0, "SOL", "Kripto"),
    "xu100":       ("BIST 100 Endeksi", "XU100.IS", 1.0, "pay", "Borsa"),
    "thyao":       ("Türk Hava Yolları", "THYAO.IS", 1.0, "lot", "Borsa"),
    "asels":       ("Aselsan", "ASELS.IS", 1.0, "lot", "Borsa"),
    "bimas":       ("BİM Mağazalar", "BIMAS.IS", 1.0, "lot", "Borsa"),
    "kchol":       ("Koç Holding", "KCHOL.IS", 1.0, "lot", "Borsa"),
    "tuprs":       ("Tüpraş", "TUPRS.IS", 1.0, "lot", "Borsa"),
    "nakit":       ("Nakit / Mevduat", None, 1.0, "₺", "Mevduat/Fon"),
}


# Varlık kodundan görünen adı bulur (ör. "usd" -> "Dolar"); bilinmeyen kodda kodun kendisini döndürür
def tur_adi(kod):
    return VARLIK_TURLERI.get(kod, (kod,))[0]


def _risk(m):
    """Piyasa metriklerinden değer kaybı riski: (seviye, neden listesi). m yoksa bilinmiyor."""
    # Fiyat verisi gelmemişse risk hesaplanamaz
    if m is None:
        return "Bilinmiyor", ["Fiyat verisi yok"]
    nedenler = []
    # puan: 0-100 arası trend puanı, oynaklik: yıllık fiyat dalgalanması, aylik: son 1 aydaki değişim oranı
    puan, oyn, aylik = m.get("puan", 50), m.get("oynaklik", 0), m.get("aylik", 0)
    # 1) Trend puanına bak: düşükse fiyat düşüşte demektir
    if puan < 30:
        nedenler.append(f"düşüş trendinde (puan {puan:.0f})")
    elif puan < 45:
        nedenler.append(f"zayıf seyir (puan {puan:.0f})")
    # 2) Oynaklığa bak: fiyat ne kadar sert iniş çıkış yapıyor
    if oyn > 0.60:
        nedenler.append(f"çok oynak (yıllık %{oyn*100:.0f})")
    elif oyn > 0.35:
        nedenler.append(f"oynak (yıllık %{oyn*100:.0f})")
    # 3) Son bir ayda %5'ten fazla düştüyse bunu da neden olarak yaz
    if aylik < -0.05:
        nedenler.append(f"son 1 ayda %{aylik*100:.1f}".replace(".", ","))
    # Nedenlere göre genel risk seviyesini belirle
    if puan < 30 or oyn > 0.60 or (puan < 45 and aylik < -0.05):
        seviye = "Yüksek"
    elif nedenler:
        seviye = "Orta"
    else:
        seviye = "Düşük"
    return seviye, nedenler


def degerle(kayitlar, piyasa_varliklari):
    """kayitlar: veritabanından [{id, kod, miktar, alis_fiyati, tarih, aciklama}].
    Her kayda güncel fiyat, değer, kâr/zarar ve risk ekler; toplamları döndürür."""
    # Piyasa verilerini sembole göre sözlüğe çevir: hızlı arama için ("GC=F" -> fiyat bilgisi)
    fiyatlar = {v["sembol"]: v for v in (piyasa_varliklari or []) if v.get("sembol")}
    satirlar = []
    # Toplamlar için sayaçlar (hepsi TL)
    toplam = maliyet_toplam = maliyetli_deger = gunluk_degisim = 0.0
    eksik = 0
    # Her varlık grubunun (Altın, Döviz, Borsa...) toplam değeri
    gruplar = {}
    # Kullanıcının kaydettiği her varlığı tek tek değerle
    for k in kayitlar:
        # Varlık türünün bilgilerini al (bilinmeyen türse varsayılan değerler kullanılır)
        ad, sembol, carpan, birim, grup = VARLIK_TURLERI.get(k["kod"], (k["kod"], None, 1.0, "", "Diğer"))
        # Bu varlığın güncel piyasa verisi (nakitte sembol olmadığı için None)
        m = fiyatlar.get(sembol) if sembol else None
        if sembol is None:                      # nakit: değeri miktarın kendisi
            birim_fiyat, risk, nedenler, gunluk = 1.0, "Düşük", [], 0.0
        elif m:
            birim_fiyat = m["fiyat"] * carpan
            risk, nedenler = _risk(m)
            gunluk = m.get("gunluk", 0.0)
        else:
            birim_fiyat, gunluk = None, 0.0
            risk, nedenler = _risk(None)
            eksik += 1
        # Güncel değer = birim fiyat x miktar
        deger = birim_fiyat * k["miktar"] if birim_fiyat is not None else None
        # Alış fiyatı girilmişse maliyet ve kâr/zarar hesaplanabilir
        alis = k.get("alis_fiyati") or 0
        maliyet = alis * k["miktar"] if alis else None
        kar = (deger - maliyet) if (deger is not None and maliyet) else None
        # Değeri bilinen varlıkları genel toplamlara ekle
        if deger is not None:
            toplam += deger
            gruplar[grup] = gruplar.get(grup, 0) + deger
            # Bugünkü değişimin TL karşılığı: bugünkü değer - dünkü değer
            gunluk_degisim += deger - deger / (1 + gunluk) if gunluk > -1 else 0
            if maliyet:
                maliyet_toplam += maliyet
                maliyetli_deger += deger
        # Arayüzde tabloda gösterilecek satırı hazırla (kaydın kendi alanları + hesaplanan alanlar)
        satirlar.append({**k, "ad": ad, "birim": birim, "grup": grup, "birim_fiyat": birim_fiyat,
                         "deger": deger, "maliyet": maliyet, "kar": kar,
                         "kar_orani": (kar / maliyet) if (kar is not None and maliyet) else None,
                         "risk": risk, "nedenler": nedenler,
                         "aylik": m.get("aylik") if m else None, "puan": m.get("puan") if m else None})
    # Çeşitlendirme uyarısı: birikimin %60'tan fazlası tek gruptaysa kullanıcıyı uyar
    uyarilar = []
    for g, d in sorted(gruplar.items(), key=lambda x: -x[1]):
        if toplam and d / toplam > 0.6 and len(kayitlar) > 1:
            uyarilar.append(f"Birikiminin %{d/toplam*100:.0f}'i tek bir grupta ({g}). Dağıtmak riski azaltır.")
    # Sonuçları arayüzün kullanacağı tek bir sözlük olarak döndür
    return {
        "satirlar": satirlar, "toplam": toplam, "maliyet": maliyet_toplam,
        "kar": (maliyetli_deger - maliyet_toplam) if maliyet_toplam else None,
        "kar_orani": ((maliyetli_deger - maliyet_toplam) / maliyet_toplam) if maliyet_toplam else None,
        "gunluk": gunluk_degisim, "gruplar": gruplar, "eksik_fiyat": eksik, "uyarilar": uyarilar,
    }
