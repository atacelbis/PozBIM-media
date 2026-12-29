#!/usr/bin/env python3
"""PozBIM X (Twitter) paylaşımı (@pozbim).

Kullanım:
  python scripts/x_paylas.py --kontrol                      # anahtarlar ve hesap kontrolü
  python scripts/x_paylas.py <metin.txt> [--gorsel <png>] [--alt "..."] [--deneme]

Instagram postuyla aynı klasörü kullanır: görsel <klasor>/<post>.png, metin ise
<klasor>/x.txt (X'te sınır 280 karakter, Instagram açıklaması sığmaz).
Görsel doğrudan X'e yüklenir; PozBIM-media'ya push gerekmez.
--deneme: ağa çıkmaz, yalnız metin uzunluğunu ve görseli denetler.

Ücret (X API kullandıkça öde, docs.x.com/x-api/getting-started/pricing, 23.12.2026):
gönderi 0,015 $, LİNKLİ gönderi 0,200 $. Bu yüzden metinde link / alan adı
(ör. pozbim.com) varsa betik durur; site adresi profildeki bağlantıda durur.
Gerçekten link isteniyorsa --link-izin.

Ortam (console.x.com > uygulama > Keys and tokens; uygulama izni Read and Write):
  X_API_KEY, X_API_SECRET          Consumer Keys (API Key and Secret)
  X_ACCESS_TOKEN, X_ACCESS_SECRET  Access Token and Secret (@pozbim hesabının kendisi)
OAuth 1.0a ile imzalanır; bu anahtarların süresi dolmaz.
"""
import argparse, base64, hashlib, hmac, json, os, re, secrets, sys, time, unicodedata
import urllib.parse, urllib.request
from pathlib import Path

API = "https://api.x.com/2"
SINIR = 280
GORSEL_SINIR = 5 * 1024 * 1024  # tweet_image: JPG, PNG, GIF, WEBP, en çok 5 MB
# X'in otomatik link yaptığı biçimler: http(s)://..., www...., ve bilinen uzantılı alan adları
LINK = re.compile(r"(https?://|www\.)\S+|\b[\w-]+(\.[\w-]+)*\.(com|net|org|io|co|tr|app|dev|ai|me|info|biz)\b",
                  re.IGNORECASE)


def anahtarlar():
    adlar = ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET")
    eksik = [a for a in adlar if not os.environ.get(a)]
    if eksik:
        sys.exit("Ortamda eksik: " + ", ".join(eksik))
    return [os.environ[a] for a in adlar]


def _q(s):
    return urllib.parse.quote(str(s), safe="~")


def oauth_basligi(yontem, url):
    """OAuth 1.0a HMAC-SHA1. JSON ve multipart gövdeler imzaya girmez."""
    ck, cs, at, ats = anahtarlar()
    o = {
        "oauth_consumer_key": ck,
        "oauth_nonce": secrets.token_hex(16),
        "oauth_signature_method": "HMAC-SHA1",
        "oauth_timestamp": str(int(time.time())),
        "oauth_token": at,
        "oauth_version": "1.0",
    }
    parca = urllib.parse.urlsplit(url)
    taban_url = f"{parca.scheme}://{parca.netloc}{parca.path}"
    param = dict(urllib.parse.parse_qsl(parca.query), **o)
    normal = "&".join(f"{_q(k)}={_q(v)}" for k, v in sorted(param.items()))
    taban = "&".join((yontem.upper(), _q(taban_url), _q(normal)))
    imza_anahtari = f"{_q(cs)}&{_q(ats)}".encode()
    o["oauth_signature"] = base64.b64encode(hmac.new(imza_anahtari, taban.encode(), hashlib.sha1).digest()).decode()
    return "OAuth " + ", ".join(f'{_q(k)}="{_q(v)}"' for k, v in sorted(o.items()))


def istek(yontem, yol, json_govde=None, ham=None, icerik_turu=None):
    url = f"{API}/{yol}"
    b = {"Authorization": oauth_basligi(yontem, url), "User-Agent": "pozbim-paylas/1.0"}
    govde = ham
    if json_govde is not None:
        govde = json.dumps(json_govde).encode()
        b["Content-Type"] = "application/json"
    elif icerik_turu:
        b["Content-Type"] = icerik_turu
    req = urllib.request.Request(url, data=govde, headers=b, method=yontem)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"X API hatası ({yontem} {yol}, {e.code}): {e.read().decode(errors='replace')}")


def agirlikli_uzunluk(metin):
    """X'in sayımına yakın: Latin / Türkçe harf 1, emoji ve CJK 2, link 23."""
    metin = unicodedata.normalize("NFC", metin)
    metin = LINK.sub("x" * 23, metin)
    n = 0
    for ch in metin:
        c = ord(ch)
        if 0xFE00 <= c <= 0xFE0F or c == 0x200D:  # emoji seçici / birleştirici sayılmaz
            continue
        bir = c <= 0x10FF or 0x2000 <= c <= 0x200D or 0x2010 <= c <= 0x201F or 0x2032 <= c <= 0x2037
        n += 1 if bir else 2
    return n


def metin_denetle(metin, link_izin):
    if not metin:
        sys.exit("Metin boş.")
    if LINK.search(metin) and not link_izin:
        sys.exit(f"Metinde link / alan adı var ({LINK.search(metin).group(0)}): linkli gönderi 0,20 $, "
                 "linksiz 0,015 $. Adresi çıkarın ya da --link-izin verin.")
    n = agirlikli_uzunluk(metin)
    if n > SINIR:
        sys.exit(f"Metin {n} karakter, X sınırı {SINIR}.")
    return n


def gorsel_yukle(png, alt):
    veri = Path(png).read_bytes()
    if len(veri) > GORSEL_SINIR:
        sys.exit(f"Görsel {len(veri) / 1e6:.1f} MB, sınır 5 MB.")
    sinir = "pozbim" + secrets.token_hex(12)
    ad = Path(png).name
    tur = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}.get(
        Path(png).suffix.lower(), "application/octet-stream")
    govde = (
        f"--{sinir}\r\nContent-Disposition: form-data; name=\"media_category\"\r\n\r\ntweet_image\r\n"
        f"--{sinir}\r\nContent-Disposition: form-data; name=\"media\"; filename=\"{ad}\"\r\n"
        f"Content-Type: {tur}\r\n\r\n"
    ).encode() + veri + f"\r\n--{sinir}--\r\n".encode()
    yanit = istek("POST", "media/upload", ham=govde, icerik_turu=f"multipart/form-data; boundary={sinir}")
    mid = yanit.get("data", {}).get("id") or yanit.get("media_id_string")
    if not mid:
        sys.exit(f"Görsel yüklendi ama kimlik dönmedi: {yanit}")
    if alt:
        istek("POST", "media/metadata", {"id": mid, "metadata": {"alt_text": {"text": alt[:1000]}}})
    return mid


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("metin", nargs="?", help="metin dosyası (ör. <klasor>/x.txt)")
    p.add_argument("--gorsel", help="eklenecek görsel (png / jpg)")
    p.add_argument("--alt", help="görselin alternatif metni (erişilebilirlik, +0,005 $)")
    p.add_argument("--yanit", help="bu gönderi kimliğine yanıt olarak paylaş (zincir için)")
    p.add_argument("--link-izin", action="store_true", help="linkli gönderiye izin ver (0,20 $)")
    p.add_argument("--deneme", action="store_true", help="ağa çıkmadan denetle")
    p.add_argument("--kontrol", action="store_true", help="anahtar ve hesap kontrolü")
    a = p.parse_args()

    if a.kontrol:
        me = istek("GET", "users/me").get("data", {})
        print(json.dumps({"id": me.get("id"), "kullanici": me.get("username"), "ad": me.get("name")},
                         ensure_ascii=False))
        return
    if not a.metin:
        p.error("metin dosyası gerekli")

    metin = Path(a.metin).read_text(encoding="utf-8").strip()
    n = metin_denetle(metin, a.link_izin)
    if a.gorsel and not Path(a.gorsel).is_file():
        sys.exit(f"Görsel yok: {a.gorsel}")
    if a.deneme:
        boyut = Path(a.gorsel).stat().st_size if a.gorsel else 0
        if boyut > GORSEL_SINIR:
            sys.exit(f"Görsel {boyut / 1e6:.1f} MB, sınır 5 MB.")
        print(json.dumps({"deneme": True, "karakter": n, "sinir": SINIR, "gorsel": a.gorsel,
                          "gorsel_kb": round(boyut / 1024)}, ensure_ascii=False))
        return

    govde = {"text": metin}
    if a.gorsel:
        govde["media"] = {"media_ids": [gorsel_yukle(a.gorsel, a.alt)]}
    if a.yanit:
        govde["reply"] = {"in_reply_to_tweet_id": a.yanit}
    gonderi = istek("POST", "tweets", govde).get("data", {})
    gid = gonderi.get("id")
    print(json.dumps({"id": gid, "link": f"https://x.com/pozbim/status/{gid}", "karakter": n},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
