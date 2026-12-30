# Akıllı Birikim MCP sunucusu (linkle bağlanan, girişli)

Akıllı Birikim'in internette çalışan MCP sürümü. Bir plugin değildir: Claude'a **link ile** eklenen bir MCP sunucusudur.
Bağlanmadan önce **giriş ister**, giriş yapılmadan hiçbir araç çalışmaz.

| Ödev şartı | Karşılığı |
|---|---|
| Claude MCP tool olacak, plugin olmayacak | `sunucu.py` içinde 12 MCP aracı |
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
4. Sohbette "Bu ayki gelir gider özetimi göster" yaz.

## Hocaya ne göndereceksin?

> MCP sunucum: https://....onrender.com
> Kullanıcı adı: hoca, şifre: (HOCA_SIFRE)
> Sayfa ilk açılışta bir dakika kadar sürebilir; açıldıktan sonra içindeki adımlarla Claude'a eklenir.

## Bilinmesi gerekenler

- **Uyku:** Ücretsiz sunucu 15 dakika kullanılmazsa uyur, uyanması yaklaşık bir dakika sürer. Claude o kadar beklemez;
  bağlanmadan veya sunumdan önce ana sayfayı tarayıcıda açıp uyandır.
- **Veriler örnektir:** Her kullanıcının ayrı örnek kaydı vardır. Sunucu uyuyunca eklenenler silinir ve örnekler geri gelir.
  Masaüstü uygulamandaki gerçek kayıtlar buraya gitmez.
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
| `ornek_veri.py` | Her kullanıcıya ayrı veritabanı ve örnek kayıtlar |
| `veritabani.py`, `piyasa.py`, `portfoy.py`, `danisman.py` | Masaüstü uygulamasıyla aynı modüller |
| `yollar.py`, `requirements.txt`, `render.yaml` | Veri klasörü, gerekli paketler, yayın ayarları |

> Eğitim amaçlıdır, yatırım tavsiyesi değildir.
