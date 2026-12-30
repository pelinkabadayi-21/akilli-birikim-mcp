"""Kimlik doğrulama (OAuth 2.1): Claude, MCP'ye bağlanmadan önce kullanıcıyı buradaki giriş sayfasına gönderir.

Akış:
  1. Claude /mcp adresine gelir, sunucu "401: önce giriş yap" der.
  2. Claude kendini /register ile tanıtır, kullanıcıyı /authorize adresine yönlendirir.
  3. Kullanıcı /giris sayfasında adını ve şifresini yazar.
  4. Doğruysa Claude'a tek kullanımlık bir kod verilir; Claude bunu /token adresinde anahtarla (token) değiştirir.
  5. Claude artık her istekte bu anahtarı gönderir. Anahtarsız hiçbir araç çalışmaz.

/authorize, /token, /register ve PKCE denetimi resmi MCP kütüphanesindedir; bu dosya kütüphaneye
"kim girebilir" ve "anahtar geçerli mi" kurallarını verir.

Ücretsiz sunucu uyuyup uyanınca bellek ve disk sıfırlanır. Claude'un bağlantısı kopmasın diye anahtarlar
bir yere kaydedilmez, GIZLI_ANAHTAR ile imzalanır: imza doğruysa anahtarı biz vermişizdir.
"""

import base64
import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import urlencode, urlsplit

from mcp.server.auth.provider import (
    AccessToken, AuthorizationCode, AuthorizeError, RefreshToken, RegistrationError, TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

KAPSAM = "birikim"                  # Claude'un istediği yetkinin adı
GIRIS_SURESI = 10 * 60              # giriş sayfası 10 dakika açık kalabilir
KOD_SURESI = 5 * 60                 # tek kullanımlık kodun ömrü
ERISIM_SURESI = 60 * 60             # erişim anahtarı 1 saat; Claude kendisi yeniler
YENILEME_SURESI = 90 * 24 * 60 * 60  # 90 gün sonra tekrar giriş istenir
DENEME_SINIRI, DENEME_ARALIGI = 20, 10 * 60  # bir kullanıcı için 10 dakikada en fazla 20 yanlış şifre

# Giriş sonrası sadece bu adreslere dönülür: Claude ve bilgisayardaki test araçları
CLAUDE_ADRESLERI = {"https://claude.ai/api/mcp/auth_callback", "https://claude.com/api/mcp/auth_callback"}


def izinli_adres(adres):
    p = urlsplit(str(adres))
    return str(adres) in CLAUDE_ADRESLERI or (p.scheme == "http" and p.hostname in ("localhost", "127.0.0.1"))


class Giris:
    """MCP kütüphanesinin beklediği OAuth sağlayıcısı."""

    def __init__(self, gizli_anahtar, kullanicilar, taban_adres):
        self._gizli = gizli_anahtar.encode()
        self._kullanicilar = kullanicilar            # {"hoca": "şifre", ...}
        self._taban = taban_adres
        self.mcp_adresi = f"{taban_adres}/mcp"
        self._kullanilmis = {}                       # tek kullanımlık anahtarlar: {kimlik: bitiş zamanı}
        self._yanlislar = {}                         # {kullanıcı: [yanlış deneme zamanları]}

    # ---- İmzalı anahtar üretme ve okuma ----
    def _imza(self, metin):
        return base64.urlsafe_b64encode(hmac.new(self._gizli, metin.encode(), hashlib.sha256).digest()).decode().rstrip("=")

    def _imzala(self, tur, sure, **veri):
        veri.update(tur=tur, id=secrets.token_urlsafe(16))
        if sure:
            veri["bitis"] = int(time.time()) + sure
        govde = base64.urlsafe_b64encode(json.dumps(veri, separators=(",", ":")).encode()).decode().rstrip("=")
        return f"{govde}.{self._imza(govde)}"

    def _coz(self, tur, metin):
        """İmza doğru, tür doğru ve süre dolmamışsa içindeki veriyi, değilse None döndürür."""
        govde, _, imza = (metin or "").partition(".")
        # Önce imza denetlenir; imzasız içerik hiç okunmaz
        if not hmac.compare_digest(self._imza(govde).encode(), imza.encode()):
            return None
        veri = json.loads(base64.urlsafe_b64decode(govde + "=" * (-len(govde) % 4)))
        if veri["tur"] != tur or ("bitis" in veri and veri["bitis"] < time.time()):
            return None
        # Şifre değiştirilirse o kullanıcının eski anahtarları geçersiz olur
        if "kisi" in veri and veri.get("iz") != self._sifre_izi(veri["kisi"]):
            return None
        return veri

    def _sifre_izi(self, kisi):
        sifre = self._kullanicilar.get(kisi)
        return self._imza(f"sifre:{kisi}:{sifre}")[:12] if sifre else None

    def _tek_kullan(self, veri):
        """Aynı anahtar ikinci kez kullanılırsa False döndürür."""
        simdi = time.time()
        self._kullanilmis = {k: b for k, b in self._kullanilmis.items() if b > simdi}
        if veri["id"] in self._kullanilmis:
            return False
        self._kullanilmis[veri["id"]] = veri["bitis"]
        return True

    # ---- Claude'un kendini tanıtması ----
    async def register_client(self, client_info: OAuthClientInformationFull):
        if not client_info.redirect_uris or not all(izinli_adres(u) for u in client_info.redirect_uris):
            raise RegistrationError("invalid_redirect_uri", "Bu sunucuya sadece Claude bağlanabilir.")
        # İstemci bilgisi bir yere kaydedilmez, imzalanıp kimliğin içine konur
        kimlik = self._imzala("istemci", None, adresler=[str(u) for u in client_info.redirect_uris],
                              ad=(client_info.client_name or "")[:60], yontem=client_info.token_endpoint_auth_method,
                              kapsam=client_info.scope)
        client_info.client_id = kimlik
        if client_info.client_secret:
            client_info.client_secret = self._imza("istemci-sirri:" + kimlik)

    async def get_client(self, client_id):
        v = self._coz("istemci", client_id)
        if v is None:
            return None
        return OAuthClientInformationFull(
            client_id=client_id, client_name=v["ad"], redirect_uris=v["adresler"], scope=v["kapsam"],
            token_endpoint_auth_method=v["yontem"],
            client_secret=None if v["yontem"] == "none" else self._imza("istemci-sirri:" + client_id))

    # ---- Giriş ----
    async def authorize(self, client, params):
        kaynak = (params.resource or self.mcp_adresi).rstrip("/")
        if kaynak != self.mcp_adresi:
            raise AuthorizeError("invalid_target", "Bu giriş başka bir sunucu için istenmiş.")
        istek = self._imzala(
            "giris", GIRIS_SURESI, istemci=client.client_id, adres=str(params.redirect_uri),
            adres_acik=params.redirect_uri_provided_explicitly, state=params.state,
            pkce=params.code_challenge, kapsam=params.scopes or [KAPSAM])
        return f"{self._taban}/giris?{urlencode({'istek': istek})}"

    def giris_istegi(self, istek):
        return self._coz("giris", istek)

    def cok_deneme(self, kisi):
        sinir = time.time() - DENEME_ARALIGI
        self._yanlislar[kisi] = [t for t in self._yanlislar.get(kisi, []) if t > sinir]
        return len(self._yanlislar[kisi]) >= DENEME_SINIRI

    def sifre_dogru(self, kisi, sifre):
        dogru = self._kullanicilar.get(kisi)
        # Kullanıcı yoksa da karşılaştırma yapılır ki geçen süreden kullanıcı adı tahmin edilemesin
        tamam = hmac.compare_digest((dogru or secrets.token_hex(8)).encode(), sifre.encode())
        if dogru and not tamam:
            self._yanlislar.setdefault(kisi, []).append(time.time())
        return bool(dogru) and tamam

    def izin_ver(self, istek, kisi):
        """Şifre doğruysa çağrılır: tek kullanımlık kodla birlikte Claude'a dönüş adresini verir."""
        kod = self._imzala("kod", KOD_SURESI, kisi=kisi, iz=self._sifre_izi(kisi),
                           **{a: istek[a] for a in ("istemci", "adres", "adres_acik", "pkce", "kapsam")})
        return construct_redirect_uri(istek["adres"], code=kod, state=istek["state"], iss=self._taban)

    # ---- Kodu anahtarla değiştirme ----
    async def load_authorization_code(self, client, authorization_code):
        v = self._coz("kod", authorization_code)
        if v is None or v["istemci"] != client.client_id or v["id"] in self._kullanilmis:
            return None
        return AuthorizationCode(
            code=authorization_code, scopes=v["kapsam"], expires_at=v["bitis"], client_id=v["istemci"],
            code_challenge=v["pkce"], redirect_uri=v["adres"], redirect_uri_provided_explicitly=v["adres_acik"],
            resource=self.mcp_adresi, subject=v["kisi"])

    async def exchange_authorization_code(self, client, authorization_code):
        return self._anahtar_ver(client, self._coz("kod", authorization_code.code), authorization_code.scopes)

    async def load_refresh_token(self, client, refresh_token):
        v = self._coz("yenileme", refresh_token)
        if v is None or v["istemci"] != client.client_id or v["id"] in self._kullanilmis:
            return None
        return RefreshToken(token=refresh_token, client_id=v["istemci"], scopes=v["kapsam"], expires_at=v["bitis"],
                            resource=self.mcp_adresi, subject=v["kisi"])

    async def exchange_refresh_token(self, client, refresh_token, scopes):
        return self._anahtar_ver(client, self._coz("yenileme", refresh_token.token), scopes or refresh_token.scopes)

    def _anahtar_ver(self, client, v, kapsam):
        if v is None or not self._tek_kullan(v):
            raise TokenError("invalid_grant", "Bu kod kullanılmış ya da süresi dolmuş.")
        ortak = {"kisi": v["kisi"], "iz": v["iz"], "istemci": client.client_id, "kapsam": kapsam}
        return OAuthToken(access_token=self._imzala("erisim", ERISIM_SURESI, **ortak), expires_in=ERISIM_SURESI,
                          refresh_token=self._imzala("yenileme", YENILEME_SURESI, **ortak), scope=" ".join(kapsam))

    # ---- Her istekte anahtar denetimi ----
    async def load_access_token(self, token):
        v = self._coz("erisim", token)
        if v is None:
            return None
        return AccessToken(token=token, client_id=v["istemci"], scopes=v["kapsam"], expires_at=v["bitis"],
                           resource=self.mcp_adresi, subject=v["kisi"])

    async def revoke_token(self, token):
        """Kütüphanenin arayüzü istiyor; iptal adresi (/revoke) bu sunucuda kapalı."""
