# Akıllı Birikim MCP sunucusu (linkle bağlanan, girişli)

Akıllı Birikim'in internette çalışan MCP sürümü. Bir plugin değildir: Claude'a **link ile** eklenen bir MCP sunucusudur.
Bağlanmadan önce **giriş ister**, giriş yapılmadan hiçbir araç çalışmaz.

| Ödev şartı | Karşılığı |
|---|---|
| Claude MCP tool olacak, plugin olmayacak | `sunucu.py` içinde 13 MCP aracı |
| Önce kimlik doğrulama, sonra bağlantı | `giris.py`: OAuth 2.1 girişi, kullanıcı adı ve şifre |
| Hocanın da açabileceği link | Render'da yayın: `https://....onrender.com` |

## Yayına alma (yaklaşık 10 dakika, ücretsiz)

**1. GitHub'a yükle**
1. <https://github.com/new> sayfasında `akilli-birikim-mcp` adında **Public** bir depo aç.
2. Açılan sayfada **uploading an existing file** bağlantısına tıkla.
3. Zip'ten çıkan klasörün **içindeki** dosyaları sürükle ve **Commit changes** de. (Şifreler dosyalarda yoktur.)

**2. Render'da yayınla**
1. <https://render.com> sitesine **GitHub ile** giriş yap.
2. **New > Blueprint** seç ve depoyu bağla. Render, `render.yaml` dosyasını kendisi okur.
3. Senden iki şifre ister, en az 8 karakterlik iki farklı şifre belirle:
   `HOCA_SIFRE` (hocaya vereceğin) ve `OGRENCI_SIFRE` (senin). Başka yerde kullandığın bir şifreyi yazma.
4. Onayla ve birkaç dakika bekle. Üstte `https://....onrender.com` adresin görünür.

**3. Claude'a ekle ve dene**
1. <https://claude.ai/customize/connectors> sayfasında **Add > Add custom connector** seç.
2. Adresinin sonuna `/mcp` ekleyip yapıştır: `https://....onrender.com/mcp`
3. Açılan giriş sayfasında `ogrenci` ve şifreni yaz.
4. Hesabın boş başlar. Kendi bilgilerini yaz ve öneri iste (rakamları değiştir):

> Maaşım 40.000, kiram 12.000, markete 6.000 harcıyorum. 3 çeyrek altınım ve 200 dolarım var.
> Ayda 5.000 lira harcamak için kalsın, riskim orta. Kaydet ve nasıl birikim yapacağımı söyle.

## Yayındaki sürümü güncelleme

1. GitHub'da deponu aç, **Add file > Upload files** de, değişen dosyaları sürükle ve **Commit changes** de.
   Aynı adlı dosyaların yerine yenisi geçer.
2. Render birkaç dakikada kendisi günceller. `render.yaml` değiştiyse yeni kaynakları da (ör. veritabanı) kendisi açar.
3. Yeni araçlar Claude'da görünmezse bağlayıcıyı **Disconnect** edip tekrar bağla.

## Öneri nasıl hesaplanıyor?

1. Gelirden gider çıkarılır, yaşam payı ayrılır, gerekiyorsa acil durum fonuna pay verilir.
2. Risk tercihi ve piyasa puanlarıyla hedef dağılım bulunur (ör. altın %24, borsa %26).
3. Elindeki birikimlere bakılır: bir grupta zaten çok varsa bu ayın parası eksik olan gruplara gider.

Gelir yazılmadan öneri çıkmaz; Claude eksik bilgileri sorar.

## Hocaya ne göndereceksin?

> MCP sunucum: https://....onrender.com
> Kullanıcı adı: hoca, şifre: (HOCA_SIFRE)
> Sayfa ilk açılışta bir dakika kadar sürebilir; açıldıktan sonra içindeki adımlarla Claude'a eklenir.

## Bilinmesi gerekenler

- **Uyku:** Ücretsiz sunucu 15 dakika kullanılmazsa uyur, uyanması yaklaşık bir dakika sürer. Claude o kadar beklemez;
  bağlanmadan veya sunumdan önce ana sayfayı tarayıcıda açıp uyandır.
- **Kayıtlar:** `hoca` ve `ogrenci` hesapları ayrıdır ve boş başlar. Yazılanlar Render'daki Postgres veritabanında
  saklanır, sunucu uyusa da silinmez. Render hesabının sahibi olarak bu veritabanına teknik olarak erişebilirsin.
- **30 gün sınırı:** Render'ın ücretsiz veritabanı, kurulduktan 30 gün sonra kapanır ve 14 gün sonra silinir.
- Masaüstü uygulamandaki kayıtlar buraya gitmez.
- Ücretsiz Claude hesabına tek bir özel bağlayıcı eklenebilir.
- Şifreyi değiştirmek için Render'da **Environment** bölümünü kullan; o kullanıcının eski bağlantıları kapanır.

## Giriş nasıl çalışıyor? (sunum için)

```
Claude  ->  /mcp         "401: önce giriş yap"
Claude  ->  /register    kendini tanıtır
Kişi    ->  /giris       kullanıcı adı ve şifre
Sunucu  ->  Claude       tek kullanımlık kod
Claude  ->  /token       kodu 1 saatlik anahtarla değiştirir
Claude  ->  /mcp         anahtarla bağlanır, araçlar çalışır
```

- Şifre Claude'a gitmez, sadece bizim giriş sayfamıza yazılır.
- Anahtarlar imzalıdır, değiştirilirse geçersiz olur. Girişten sonra sadece Claude'un adresine
  (veya kişinin kendi bilgisayarına) dönülür.
- 20 yanlış denemeden sonra o kullanıcı 10 dakika bekletilir.

## Dosyalar

| Dosya | Görevi |
|---|---|
| `sunucu.py` | MCP araçları ve web adresleri |
| `giris.py` | Kimlik doğrulama (OAuth) |
| `sayfalar.py` | Tanıtım ve giriş sayfaları |
| `hesap.py` | Her kullanıcının kendi kayıtlarını açar ve saklar |
| `veritabani.py`, `piyasa.py`, `portfoy.py`, `danisman.py` | Masaüstü uygulamasıyla aynı modüller |
| `yollar.py`, `requirements.txt`, `render.yaml` | Veri klasörü, gerekli paketler, yayın ayarları |

> Eğitim amaçlıdır, yatırım tavsiyesi değildir.
