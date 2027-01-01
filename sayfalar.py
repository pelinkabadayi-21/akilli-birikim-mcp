"""Tarayıcıda açılan iki sayfa: tanıtım sayfası (/) ve giriş sayfası (/giris)."""

from html import escape

_CSS = """
:root{--zemin:#f6f5fb;--kart:#fff;--yazi:#1d1b2e;--soluk:#5f5b78;--cizgi:#dedbea;--vurgu:#5b3fd6;--hata:#b3261e}
@media(prefers-color-scheme:dark){:root{--zemin:#14121f;--kart:#1e1b2e;--yazi:#eeecf8;--soluk:#aaa5c4;--cizgi:#38344f;--vurgu:#a995ff;--hata:#ff9d94}}
*{box-sizing:border-box}body{margin:0;background:var(--zemin);color:var(--yazi);font:16px/1.6 "Segoe UI",system-ui,sans-serif}
main{max-width:680px;margin:0 auto;padding:48px 16px}main.dar{max-width:400px}
h1{font-size:28px;line-height:1.25;margin:0 0 8px}h2{font-size:19px;margin:32px 0 8px}p{margin:0 0 12px}.soluk{color:var(--soluk)}
.kart{background:var(--kart);border:1px solid var(--cizgi);border-radius:12px;padding:20px;margin:20px 0}
.adres{display:flex;gap:8px;flex-wrap:wrap}.adres code{flex:1 1 260px;padding:10px 12px;border:1px solid var(--cizgi);border-radius:8px;overflow-wrap:anywhere}
code{font-family:Consolas,ui-monospace,monospace;font-size:15px}
label{display:block;margin:14px 0 4px;font-weight:600}input{width:100%;padding:10px 12px;font:inherit;color:inherit;background:transparent;border:1px solid var(--cizgi);border-radius:8px}
button{padding:10px 18px;font:inherit;font-weight:600;color:var(--kart);background:var(--vurgu);border:0;border-radius:8px;cursor:pointer}form button{width:100%;margin-top:20px}
:focus-visible{outline:3px solid var(--vurgu);outline-offset:2px}.hata{color:var(--hata);font-weight:600}li{margin:4px 0}a{color:var(--vurgu)}
"""


def _sayfa(baslik, govde, dar=False):
    return (f'<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8"><title>{escape(baslik)}</title>'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><style>{_CSS}</style></head>'
            f'<body><main{" class=dar" if dar else ""}>{govde}</main></body></html>')


def tanitim(mcp_adresi, araclar):
    liste = "".join(f"<li><strong>{escape(baslik)}</strong> <code>{escape(ad)}</code></li>" for ad, baslik in araclar)
    a = escape(mcp_adresi)
    return _sayfa("Akıllı Birikim MCP", f"""
<h1>Akıllı Birikim MCP sunucusu</h1>
<p class="soluk">Gelir ve giderlerini Claude'a yazarak yönet, piyasayı sor, birikim önerisi al.</p>
<div class="kart"><p>Claude'a eklenecek adres:</p>
<div class="adres"><code id="adres">{a}</code><button id="kopyala" type="button">Kopyala</button></div></div>
<h2>Nasıl bağlanılır?</h2>
<ol><li>Claude'da <a href="https://claude.ai/customize/connectors">bağlayıcılar sayfasını</a> aç.</li>
<li><strong>Add</strong>, sonra <strong>Add custom connector</strong> seç ve yukarıdaki adresi yapıştır.</li>
<li>Bağlanırken açılan giriş sayfasında sana verilen kullanıcı adı ve şifreyi yaz.</li>
<li>Sohbette kendi bilgilerini yaz ve öneri iste. Hesabın boş başlar, öneri sadece senin yazdıklarına göre çıkar.</li></ol>
<div class="kart"><p>Örnek mesaj (rakamları kendine göre değiştir):</p>
<p style="margin:0">"Maaşım 40.000, kiram 12.000, markete 6.000 harcıyorum. 3 çeyrek altınım ve 200 dolarım var.
Ayda 5.000 lira harcamak için kalsın, riskim orta. Kaydet ve nasıl birikim yapacağımı söyle."</p></div>
<h2>Araçlar</h2><ul>{liste}</ul>
<p class="soluk">Yazdıkların hesabına özel saklanır, diğer hesaplar göremez; sunucuyu yöneten kişi teknik olarak erişebilir.
Eğitim amaçlıdır, yatırım tavsiyesi değildir.</p>
<script>document.getElementById("kopyala").onclick=async e=>{{const b=e.target;try{{await navigator.clipboard.writeText(document.getElementById("adres").textContent);b.textContent="Kopyalandı"}}catch{{b.textContent="Elle seçip kopyala"}}}}</script>""")


def giris(istek_metni, donus_sunucusu, hata="", kullanici=""):
    uyari = f'<p class="hata" role="alert">{escape(hata)}</p>' if hata else ""
    return _sayfa("Giriş yap · Akıllı Birikim", f"""
<h1>Giriş yap</h1>
<p class="soluk">Girişten sonra <strong>{escape(donus_sunucusu)}</strong> bu hesaptaki kayıtları okuyup değiştirebilecek.</p>
<div class="kart">{uyari}<form method="post" action="/giris">
<input type="hidden" name="istek" value="{escape(istek_metni)}">
<label for="k">Kullanıcı adı</label><input id="k" name="kullanici" value="{escape(kullanici)}" autocomplete="username" autocapitalize="none" required autofocus>
<label for="s">Şifre</label><input id="s" name="sifre" type="password" autocomplete="current-password" required>
<button>Giriş yap ve bağlan</button></form></div>""", dar=True)


def gecersiz_giris():
    return _sayfa("Giriş süresi doldu", """<h1>Bu giriş bağlantısı geçerli değil</h1>
<p>Süresi dolmuş olabilir. Claude'a dönüp bağlayıcıda tekrar <strong>Connect</strong> düğmesine bas.</p>""", dar=True)
