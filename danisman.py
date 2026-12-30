"""Birikim önerisi motoru.

Mantık:
1. Ayın geliri - gideri = net para.
2. Netten önce "yaşam payı" (harcamak için ayrılan para) ayrılır.
3. Kalan para birikime gider. Acil durum fonu hedefine ulaşılmadıysa önce oraya pay ayrılır.
4. Geri kalanı risk profiline göre varlık gruplarına (mevduat, altın, döviz, borsa, kripto)
   bölünür; piyasadaki yükselme potansiyeli puanları dağılımı hafifçe kaydırır.
5. Her grupta puanı en yüksek varlık önerilir.
"""

# Her risk profili için paranın gruplara nasıl bölüneceği. Düşük riskte çoğu mevduatta, yüksek riskte borsa/kripto ağırlıklı
# Risk profiline göre temel dağılım (yüzde)
TEMEL_DAGILIM = {
    "Düşük":  {"Mevduat/Fon": 50, "Altın": 30, "Döviz": 15, "Borsa": 5,  "Kripto": 0},
    "Orta":   {"Mevduat/Fon": 25, "Altın": 30, "Döviz": 15, "Borsa": 20, "Kripto": 10},
    "Yüksek": {"Mevduat/Fon": 10, "Altın": 20, "Döviz": 10, "Borsa": 35, "Kripto": 25},
}

# Raporda her grubun yanında görünen kısa açıklamalar
ACIKLAMALAR = {
    "Mevduat/Fon": "Vadeli mevduat veya para piyasası fonu (düşük risk, her an çekilebilir)",
    "Altın": "Gram altın / altın fonu (enflasyona karşı koruma)",
    "Döviz": "Döviz hesabı (TL değer kaybına karşı koruma)",
    "Borsa": "Hisse senedi veya BIST endeks fonu (uzun vadede yüksek getiri, dalgalı)",
    "Kripto": "Kripto para (çok yüksek risk, sadece kaybetmeyi göze alabileceğin miktar)",
}


PARA_BIRIMI = "TL"  # Ayarlar'daki para birimi seçimine göre uygulama değiştirir


# Para tutarlarını Türkçe biçimde yazar (binlik ayırıcı nokta, ondalık virgül)
def tl(sayi):
    """1234567.8 -> '1.234.567,80 TL'"""
    # Önce İngilizce biçimle yazdırıp sonra nokta ve virgülün yerini değiştiriyoruz
    s = f"{sayi:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{s} {PARA_BIRIMI}"


# ---- Ana fonksiyon: aylık özetten birikim önerisi üretir ----
def oneri_olustur(ozet, ayarlar, piyasa=None):
    """
    ozet: {"gelir", "gider", "gider_kategorileri"}
    ayarlar: {"yasam_payi", "risk_profili", "acil_durum_ay", "mevcut_acil_fon"}
    piyasa: piyasa.piyasalari_guncelle() çıktısındaki "varliklar" listesi (olmayabilir)
    """
    # Gerekli değerleri ayarlardan al (ayarlar metin olarak saklandığı için float'a çevrilir)
    gelir, gider = ozet["gelir"], ozet["gider"]
    yasam_payi = float(ayarlar["yasam_payi"])
    # Geçersiz bir risk profili gelirse "Orta" kabul edilir
    risk = ayarlar["risk_profili"] if ayarlar["risk_profili"] in TEMEL_DAGILIM else "Orta"
    # Acil durum fonu hedefi = aylık gider x kaç aylık isteniyorsa
    acil_hedef = float(ayarlar["acil_durum_ay"]) * gider
    mevcut_acil = float(ayarlar["mevcut_acil_fon"])

    # Net para: gelirden giderler düşülünce kalan
    net = gelir - gider
    # Sonuç sözlüğü: arayüz ve rapor bu sözlükteki değerleri gösterir
    sonuc = {
        "gelir": gelir, "gider": gider, "net": net, "yasam_payi": yasam_payi,
        "birikim": 0.0, "acil_fon_payi": 0.0, "acil_hedef": acil_hedef,
        "dagilim": [], "uyarilar": [], "ipuclari": [], "risk": risk,
    }

    # Gelir yoksa hesap yapılamaz
    if gelir <= 0:
        sonuc["uyarilar"].append("Bu ay için gelir girilmemiş. Önce gelirlerini ekle.")
        return sonuc

    # Tasarruf oranı ve harcama ipuçları
    # Tasarruf oranı: gelirin yüzde kaçı arta kalıyor
    oran = net / gelir
    sonuc["tasarruf_orani"] = oran
    kategoriler = ozet.get("gider_kategorileri", {})
    if kategoriler and gider > 0:
        # Kategoriler büyükten küçüğe sıralı geldiği için ilk eleman en büyük gider kalemidir
        en_buyuk, tutar = next(iter(kategoriler.items()))
        pay = tutar / gider
        if pay > 0.35:
            sonuc["ipuclari"].append(
                f"Giderlerinin %{pay*100:.0f}'i '{en_buyuk}' kalemine gidiyor. "
                f"Burada %10 kısarsan ayda {tl(tutar*0.10)} daha biriktirebilirsin."
            )
        # Keyfi harcama kalemlerinden biri gelirin %10'unu geçiyorsa ipucu ver
        for k in ("Eğlence", "Yeme-içme", "Abonelik", "Giyim"):
            if kategoriler.get(k, 0) > gelir * 0.10:
                sonuc["ipuclari"].append(
                    f"'{k}' harcaman gelirinin %10'unu geçiyor ({tl(kategoriler[k])}). Gözden geçirmeye değer."
                )
    if oran < 0.10:
        sonuc["ipuclari"].append("Uzmanlar gelirin en az %10-20'sini biriktirmeyi önerir (50/30/20 kuralı).")

    # Birikime kalan = net - yaşam payı
    birikim = net - yasam_payi
    # Giderler geliri aşıyorsa birikim yapılamaz
    if net <= 0:
        sonuc["uyarilar"].append(
            f"Giderlerin gelirini {tl(-net)} aşıyor. Bu ay birikim yapılamaz; önce harcamaları azaltmak gerek."
        )
        sonuc["yasam_payi"] = 0.0
        return sonuc
    # Net para yaşam payına yetmiyorsa yatırım önerisi yapılmaz
    if birikim <= 0:
        sonuc["uyarilar"].append(
            f"Kalan para ({tl(net)}) belirlediğin yaşam payından ({tl(yasam_payi)}) az. "
            f"Tamamını yaşam için ayırıyoruz, bu ay yatırım önerisi yok."
        )
        sonuc["yasam_payi"] = net
        return sonuc

    sonuc["birikim"] = birikim

    # Acil durum fonu: hedefe ulaşılmadıysa birikimin yarısı oraya
    # Acil fonda eksik kalan tutar (negatif olmaması için max ile 0'a sabitlenir)
    eksik = max(acil_hedef - mevcut_acil, 0)
    if eksik > 0:
        # Eksiğin tamamı ya da birikimin yarısı, hangisi küçükse
        acil = min(eksik, birikim * 0.5)
        sonuc["acil_fon_payi"] = acil
        sonuc["ipuclari"].append(
            f"Acil durum fonun hedefin ({tl(acil_hedef)}) altında; eksik {tl(eksik)}. "
            f"Bu ay {tl(acil)} acil fona ayrıldı."
        )
    # Acil fondan arta kalan para yatırıma ayrılır
    yatirilabilir = birikim - sonuc["acil_fon_payi"]

    # Grup puanları: her grubun en iyi varlığı + grup ortalaması
    gruplar = {}
    # Piyasa verilerini gruplara ayır (Altın, Döviz, Borsa, Kripto...)
    for v in piyasa or []:
        gruplar.setdefault(v["grup"], []).append(v)
    for liste in gruplar.values():
        # Her grubu puana göre büyükten küçüğe sırala; ilk eleman grubun en iyisi olur
        liste.sort(key=lambda v: -v["puan"])

    # Her grubun piyasa puanına göre ayarlanmış ağırlığı
    agirliklar = {}
    for grup, yuzde in TEMEL_DAGILIM[risk].items():
        # Yüzdesi 0 olan grup (ör. düşük riskte kripto) hiç önerilmez
        if yuzde == 0:
            continue
        if grup in gruplar:
            ort_puan = sum(v["puan"] for v in gruplar[grup]) / len(gruplar[grup])
            # Puan 50 ise ağırlık değişmez; 100 ise 1.5 katı, 0 ise yarısı
            agirliklar[grup] = yuzde * (0.5 + ort_puan / 100)
        else:
            # Bu grup için piyasa verisi yoksa temel yüzde aynen kullanılır
            agirliklar[grup] = yuzde
    # Ağırlıkları toplam 100 olacak şekilde normalize etmek için toplamı al
    toplam = sum(agirliklar.values())

    # Her grubun payını hesapla, büyük paydan küçüğe sırala
    for grup, a in sorted(agirliklar.items(), key=lambda x: -x[1]):
        tutar = yatirilabilir * a / toplam
        satir = {"grup": grup, "yuzde": a / toplam * 100, "tutar": tutar,
                 "aciklama": ACIKLAMALAR[grup], "oneri": None}
        # Grubun en yüksek puanlı varlığını öner
        if grup in gruplar:
            en_iyi = gruplar[grup][0]
            satir["oneri"] = en_iyi
            # Altın ve dövizde kaç gram / kaç birim alınabileceğini de hesapla
            if en_iyi["fiyat"] > 0 and grup in ("Altın", "Döviz"):
                satir["miktar"] = tutar / en_iyi["fiyat"]
        sonuc["dagilim"].append(satir)

    # Piyasa verisi hiç yoksa kullanıcıya bildir
    if not piyasa:
        sonuc["uyarilar"].append(
            "Piyasa verisi yok; dağılım sadece risk profiline göre yapıldı. "
            "'Piyasalar' sekmesinden verileri güncelleyebilirsin."
        )
    return sonuc


# ---- Öneri sonucunu düz metin rapora çevirir (kaydet / kopyala için) ----
def rapor_metni(s, ay):
    """Öneri sonucunu okunabilir bir metne çevirir."""
    # Başlık ve gelir-gider özeti
    satirlar = [f"BİRİKİM RAPORU - {ay}", "=" * 44]
    satirlar += [
        f"Toplam gelir          : {tl(s['gelir'])}",
        f"Toplam gider          : {tl(s['gider'])}",
        f"Kalan (net)           : {tl(s['net'])}",
    ]
    if "tasarruf_orani" in s:
        satirlar.append(f"Tasarruf oranı        : %{s['tasarruf_orani']*100:.1f}")
    satirlar.append(f"Yaşam için ayrılan    : {tl(s['yasam_payi'])}")
    satirlar.append(f"Birikime ayrılan      : {tl(s['birikim'])}")
    if s["acil_fon_payi"]:
        satirlar.append(f"  - Acil durum fonuna : {tl(s['acil_fon_payi'])}")
    satirlar.append("")

    # Uyarılar
    for u in s["uyarilar"]:
        satirlar.append(f"(!) {u}")
    if s["uyarilar"]:
        satirlar.append("")

    # Yatırım dağılımı: her grup için yüzde, tutar ve öne çıkan varlık
    if s["dagilim"]:
        satirlar.append(f"YATIRIM DAĞILIMI  (Risk profili: {s['risk']})")
        satirlar.append("-" * 44)
        for d in s["dagilim"]:
            satirlar.append(f"* {d['grup']:<12} %{d['yuzde']:5.1f}   {tl(d['tutar'])}")
            satirlar.append(f"    {d['aciklama']}")
            o = d.get("oneri")
            if o:
                ek = ""
                if d.get("miktar"):
                    birim = "gram" if d["grup"] == "Altın" else "birim"
                    ek = f" -> yaklaşık {d['miktar']:.2f} {birim}"
                satirlar.append(
                    f"    Öne çıkan: {o['ad']} (puan {o['puan']:.0f}/100, {o['sinyal']}, "
                    f"1 ay %{o['aylik']*100:+.1f}){ek}"
                )
                # Puanı düşük (45 altı) grupta temkinli olmayı öner
                if o["puan"] < 45:
                    satirlar.append(
                        "    Bu grupta sinyaller zayıf: tek seferde almak yerine kademeli al "
                        "ya da bu payı bir süre mevduatta beklet."
                    )
        satirlar.append("")

    # İpuçları
    if s["ipuclari"]:
        satirlar.append("İPUÇLARI")
        satirlar.append("-" * 44)
        for i in s["ipuclari"]:
            satirlar.append(f"- {i}")
        satirlar.append("")

    # Yasal uyarı notu
    satirlar.append(
        "Not: Bu öneriler geçmiş fiyat hareketlerine dayanan basit bir hesaplamadır, "
        "yatırım tavsiyesi değildir. Geçmiş performans geleceği garanti etmez."
    )
    # Tüm satırları alt alta birleştirip tek metin yap
    return "\n".join(satirlar)
