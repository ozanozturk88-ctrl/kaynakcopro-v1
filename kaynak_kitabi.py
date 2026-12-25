# Kaynak kitabı: seçilen proje (ya da tek varyant) için mavi-beyaz kurumsal PDF sunum üretir.
# Veri toplama (Supabase) ve PDF çizimi (reportlab) ayrı fonksiyonlardadır.

import io
import os
from datetime import date, datetime

import reportlab
from reportlab.lib.colors import HexColor, white
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from ortak import MEKANIZASYON_ADI, TUR_ADI, sb
from teknik_resim import isaretleri_ciz, resim_indir
from varyant import sayfalar_halinde, uzunluk_toplami, varyant_baglari, varyant_gruplari

# ------------------------------------------------------------------ görünüm
W, H = 960, 540  # 16:9 sunum sayfası (pt)
MARJ = 30
LACIVERT = HexColor("#0B2E6B")
MAVI = HexColor("#1F5FBF")
ACIK = HexColor("#E8F0FB")
ORTA = HexColor("#B7CCEE")
METIN = HexColor("#1E293B")
GRI = HexColor("#64748B")
YESIL = HexColor("#0F7B3F")
KIRMIZI = HexColor("#B42318")
GOVDE_UST = H - 74
GOVDE_ALT = 42

_FONT_HAZIR = False


def yazi_tipleri():
    """reportlab ile gelen Vera yazı tipi Türkçe karakterleri içerir; ek kurulum gerekmez."""
    global _FONT_HAZIR
    if _FONT_HAZIR:
        return
    klasor = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
    pdfmetrics.registerFont(TTFont("Vera", os.path.join(klasor, "Vera.ttf")))
    pdfmetrics.registerFont(TTFont("VeraBd", os.path.join(klasor, "VeraBd.ttf")))
    _FONT_HAZIR = True


_DEGISIM = {"⚠️": "!", "⚠": "!", "→": "->", "✅": "", "🟢": "", "🔴": "", "🟡": "", "🟠": "", "·": "-", "–": "-", "—": "-"}


def g(metin):
    """Yazı tipinde olmayan karakterleri (emoji, ok vb.) güvenli karşılıklarla değiştirir."""
    yazi_tipleri()
    metin = "" if metin is None else str(metin)
    for a, b in _DEGISIM.items():
        metin = metin.replace(a, b)
    harita = pdfmetrics.getFont("Vera").face.charToGlyph
    return "".join(ch if (ord(ch) in harita or ch in "\n") else "?" for ch in metin)


def tr_sayi(x, ondalik=None):
    if x is None or x == "":
        return ""
    x = float(x)
    if ondalik is None:
        ondalik = 0 if x == int(x) else 1
    s = f"{x:,.{ondalik}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def mm_sn(x):
    """Veritabanındaki mm/dk hızını mm/sn'ye çevirir."""
    return None if x is None else round(x / 60, 2)


def aralik(a, b, birim=""):
    if a is None and b is None:
        return ""
    metin = f"{a:g}-{b:g}" if (a is not None and b is not None) else f"{(a if a is not None else b):g}"
    return metin + (f" {birim}" if birim else "")


def simdi():
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("Europe/Istanbul"))
    except Exception:
        return datetime.now()


# ------------------------------------------------------------- veri toplama
def parcali_oku(tablo, alan, idler, esit=None, kume=100):
    """URL çok uzamasın diye kimlik listesini parçalara bölerek okur."""
    idler = list(dict.fromkeys(idler))
    sonuc = []
    for i in range(0, len(idler), kume):
        sorgu = sb().table(tablo).select("*").in_(alan, idler[i : i + kume])
        for k, v in (esit or {}).items():
            sorgu = sorgu.eq(k, v)
        sonuc.extend(sorgu.execute().data)
    return sonuc


def veri_topla(pid, ust_id=0, resimleri_ekle=True):
    """Kitabın ihtiyaç duyduğu tüm veriyi okur. ust_id=0: tüm proje, aksi halde tek varyant."""
    proje = sb().table("proje").select("*").eq("id", pid).execute().data[0]
    ustler = sorted(
        sb().table("ust_komponent").select("*").eq("proje_id", pid).execute().data,
        key=lambda u: u["no"],
    )
    ust_idleri = [u["id"] for u in ustler]
    altlar = parcali_oku("alt_komponent", "ust_komponent_id", ust_idleri)
    baglar = varyant_baglari(ust_idleri)
    kaynaklar_hepsi = sayfalar_halinde("birlesim", ["id"], {"proje_id": pid})

    kapsam_ustler = [u for u in ustler if (not ust_id or u["id"] == ust_id)]
    kisa = {u["id"]: f"V{i}" for i, u in enumerate(ustler, start=1)}
    gruplar, gorulen = [], set()
    varyant_gruplari_map = {}
    for u in kapsam_ustler:
        liste = varyant_gruplari(ustler, altlar, baglar, u["id"])
        varyant_gruplari_map[u["id"]] = liste
        for gr in liste:
            if gr["id"] in gorulen:
                continue
            gorulen.add(gr["id"])
            gr["_ilk_varyant"] = u["id"]
            gruplar.append(gr)

    grup_idleri = {gr["id"] for gr in gruplar}
    kaynaklar = [k for k in kaynaklar_hepsi if k.get("alt_komponent_id") in grup_idleri]
    grupsuz = [k for k in kaynaklar_hepsi if k.get("alt_komponent_id") is None] if not ust_id else []
    kaynaklar_tum = kaynaklar + grupsuz
    kaynak_of_alt = {}
    for k in kaynaklar:
        kaynak_of_alt.setdefault(k["alt_komponent_id"], []).append(k)

    def sira(k):
        s = (k.get("kaynak_no") or "")[1:]
        return int(s) if s.isdigit() else 0

    for lst in kaynak_of_alt.values():
        lst.sort(key=sira)
    grupsuz.sort(key=sira)
    kaynak_idleri = [k["id"] for k in kaynaklar_tum]

    # WPS / WPQR
    wps_bag = parcali_oku("birlesim_prosedur", "birlesim_id", kaynak_idleri)
    wps_of_kaynak = {b["birlesim_id"]: b["prosedur_id"] for b in wps_bag}
    wps_idleri = sorted(set(wps_of_kaynak.values()))
    prosedurler = {p["id"]: p for p in parcali_oku("prosedur", "id", wps_idleri)}
    pw = parcali_oku("prosedur_wpqr", "prosedur_id", wps_idleri)
    wpqr_of_wps = {b["prosedur_id"]: b["wpqr_id"] for b in pw}
    wpqr_idleri = sorted(set(wpqr_of_wps.values()))
    wpqrler = {w["id"]: w for w in parcali_oku("wpqr", "id", wpqr_idleri)}
    wpqr_testleri = parcali_oku("wpqr_test", "wpqr_id", wpqr_idleri)
    malzeme = {m["id"]: m for m in sayfalar_halinde("malzeme_grubu", ["id"])}
    dolgu = {m["id"]: m for m in sayfalar_halinde("dolgu_malzemesi", ["id"])}
    gaz = {m["id"]: m for m in sayfalar_halinde("koruma_gazi", ["id"])}

    # personel ve belgeler
    per_bag = parcali_oku("birlesim_personel", "birlesim_id", kaynak_idleri)
    personel_of_kaynak = {}
    for b in per_bag:
        personel_of_kaynak.setdefault(b["birlesim_id"], []).append(b["personel_id"])
    per_idleri = sorted({b["personel_id"] for b in per_bag})
    personel = {p["id"]: p for p in parcali_oku("personel", "id", per_idleri)}
    belgeler = parcali_oku("personel_belgesi", "personel_id", per_idleri)

    # testler
    planlar = [
        p
        for p in sayfalar_halinde("test_plani", ["id"], {"proje_id": pid})
        if p["plan_turu"] == "devreye_alma" and p["kaynak_id"] in set(kaynak_idleri)
    ]
    sonuclar = {s["plan_id"]: s for s in parcali_oku("test_sonucu", "plan_id", [p["id"] for p in planlar])}
    yontem = {y["id"]: y["kod"] for y in sayfalar_halinde("test_yontemi", ["id"])}
    kullanici = {u["id"]: u for u in sayfalar_halinde("kullanici", ["id"])}

    # onay kayıtları (kim, ne zaman, neyi onayladı)
    onay = []
    for tablo, idler in (
        ("test_sonucu", [s["id"] for s in sonuclar.values()]),
        ("prosedur", wps_idleri),
        ("wpqr", wpqr_idleri),
    ):
        onay += parcali_oku("onay_kaydi", "nesne_id", idler, esit={"nesne_tablosu": tablo})
    onay.sort(key=lambda o: (o["zaman"] or ""))

    # teknik resimler
    resimler = []
    if resimleri_ekle and grup_idleri:
        satirlar = parcali_oku("teknik_resim", "alt_komponent_id", list(grup_idleri))
        isaretler = parcali_oku("kaynak_isareti", "resim_id", [r["id"] for r in satirlar])
        isaret_of = {}
        for i in isaretler:
            isaret_of.setdefault(i["resim_id"], {})[i["birlesim_id"]] = i
        for r in sorted(satirlar, key=lambda r: r["id"]):
            try:
                png = resim_indir(r["goruntu_yol"])
            except Exception:
                png = None
            resimler.append({**r, "_png": png, "_isaretler": isaret_of.get(r["id"], {})})

    # özetler
    muhendisler = [u for u in kullanici.values() if u["rol"] == "muhendis" and u.get("aktif", True)]
    inspektor_idleri = sorted({s["inspektor_id"] for s in sonuclar.values() if s.get("inspektor_id")})
    grup_ozet = {
        gr["id"]: (len(kaynak_of_alt.get(gr["id"], [])), uzunluk_toplami(kaynak_of_alt.get(gr["id"], [])))
        for gr in gruplar
    }
    return {
        "proje": proje,
        "ust_id": ust_id,
        "ustler": ustler,
        "kapsam_ustler": kapsam_ustler,
        "kisa": kisa,
        "kapsam_metni": "Tüm proje"
        if not ust_id
        else "Varyant: " + next(f"{u['ad']} ({u['kod']})" for u in ustler if u["id"] == ust_id),
        "gruplar": gruplar,
        "varyant_gruplari": varyant_gruplari_map,
        "grup_ozet": grup_ozet,
        "kaynak_of_alt": kaynak_of_alt,
        "grupsuz": grupsuz,
        "kaynaklar": kaynaklar_tum,
        "wps_of_kaynak": wps_of_kaynak,
        "prosedurler": prosedurler,
        "wpqr_of_wps": wpqr_of_wps,
        "wpqrler": wpqrler,
        "wpqr_testleri": wpqr_testleri,
        "malzeme": malzeme,
        "dolgu": dolgu,
        "gaz": gaz,
        "personel_of_kaynak": personel_of_kaynak,
        "personel": personel,
        "belgeler": belgeler,
        "planlar": planlar,
        "sonuclar": sonuclar,
        "yontem": yontem,
        "kullanici": kullanici,
        "onay": onay,
        "resimler": resimler,
        "muhendis": muhendisler[0]["ad_soyad"] if muhendisler else "",
        "inspektorler": [kullanici[i]["ad_soyad"] for i in inspektor_idleri if i in kullanici],
        "toplam_kaynak": len(kaynaklar_tum),
        "toplam_uzunluk": uzunluk_toplami(kaynaklar_tum),
    }


# ----------------------------------------------------------------- PDF çizim
class Kitap:
    def __init__(self, veri, revizyon=None, hazirlayan=""):
        yazi_tipleri()
        self.v = veri
        self.rev = revizyon
        self.hazirlayan = hazirlayan
        self.tampon = io.BytesIO()
        self.c = canvas.Canvas(self.tampon, pagesize=(W, H))
        self.c.setTitle(g(f"Kaynak Kitabı - {veri['proje']['kod']}"))
        self.c.setAuthor("KaynakCoPro V1.0")
        self.sayfa_no = 0
        self.tarih = simdi()

    # -- ortak çerçeve
    def yeni_sayfa(self, baslik, alt_baslik=""):
        if self.sayfa_no:
            self.c.showPage()
        self.sayfa_no += 1
        c = self.c
        c.setFillColor(LACIVERT)
        c.rect(0, H - 56, W, 56, stroke=0, fill=1)
        c.setFillColor(MAVI)
        c.rect(0, H - 60, W, 4, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont("VeraBd", 17)
        c.drawString(MARJ, H - 36, g(self._sigdir(baslik, "VeraBd", 17, W - 2 * MARJ - 160)[0]))
        c.setFont("Vera", 9)
        c.drawRightString(W - MARJ, H - 36, g(self.v["proje"]["kod"]))
        if alt_baslik:
            c.setFillColor(GRI)
            c.setFont("Vera", 9.5)
            c.drawString(MARJ, H - 74 + 6, g(self._sigdir(alt_baslik, "Vera", 9.5, W - 2 * MARJ)[0]))
        self._alt_bilgi()

    def _alt_bilgi(self):
        c = self.c
        c.setStrokeColor(ORTA)
        c.setLineWidth(0.6)
        c.line(MARJ, 30, W - MARJ, 30)
        c.setFillColor(GRI)
        c.setFont("Vera", 7.5)
        rev = f"Rev. {self.rev}" if self.rev else "Önizleme (arşivlenmemiş)"
        c.drawString(MARJ, 18, g(f"{self.v['proje']['ad']}  |  {self.v['proje']['kod']}  |  {self.v['kapsam_metni']}  |  {rev}"))
        c.drawRightString(W - MARJ, 18, g(f"Sayfa {self.sayfa_no}"))

    @staticmethod
    def _sigdir(metin, font, boyut, genislik):
        s = simpleSplit(g(metin), font, boyut, genislik)
        return s or [""]

    # -- kapak
    def kapak(self):
        c, v = self.c, self.v
        self.sayfa_no += 1
        c.setFillColor(LACIVERT)
        c.rect(0, 0, 290, H, stroke=0, fill=1)
        c.setFillColor(MAVI)
        c.rect(290, 0, 6, H, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont("VeraBd", 30)
        c.drawString(28, H - 90, g("KAYNAK"))
        c.drawString(28, H - 126, g("KİTABI"))
        c.setFillColor(ORTA)
        c.rect(28, H - 142, 70, 3, stroke=0, fill=1)
        c.setFillColor(white)
        y = H - 178
        c.setFont("VeraBd", 14)
        for satir in self._sigdir(v["proje"]["ad"], "VeraBd", 14, 235)[:4]:
            c.drawString(28, y, g(satir))
            y -= 19
        c.setFont("Vera", 10.5)
        c.setFillColor(ORTA)
        c.drawString(28, y - 4, g(v["proje"]["kod"]))
        c.drawString(28, y - 20, g(v["kapsam_metni"]))
        c.setFillColor(white)
        c.setFont("Vera", 9)
        rev = f"Revizyon {self.rev}" if self.rev else "Önizleme (arşivlenmemiş)"
        c.drawString(28, 74, g(rev))
        c.drawString(28, 60, g(self.tarih.strftime("%d.%m.%Y %H:%M")))
        c.setFillColor(ORTA)
        c.setFont("Vera", 7.5)
        c.drawString(28, 30, g("KaynakCoPro V1.0 (TEST/DEMO) tarafından üretilmiştir"))

        # bilgi kartları
        kartlar = [
            ("Müşteri", v["proje"].get("musteri") or "-"),
            ("Proje adı", v["proje"]["ad"]),
            ("Proje kodu", v["proje"]["kod"]),
            ("Tarih", self.tarih.strftime("%d.%m.%Y")),
            ("Kaynak mühendisi", v["muhendis"] or "-"),
            ("Muayeneyi yapan inspektör", ", ".join(v["inspektorler"]) or "-"),
            ("Kaynak sayısı", tr_sayi(v["toplam_kaynak"])),
            ("Toplam kaynak uzunluğu", f"{tr_sayi(v['toplam_uzunluk'])} mm"),
        ]
        x0, y0, kw, kh, bosluk = 322, H - 40, 296, 46, 10
        for i, (etiket, deger) in enumerate(kartlar):
            x = x0 + (i % 2) * (kw + bosluk)
            y = y0 - (i // 2) * (kh + bosluk)
            c.setFillColor(ACIK)
            c.roundRect(x, y - kh, kw, kh, 6, stroke=0, fill=1)
            c.setFillColor(MAVI)
            c.rect(x, y - kh, 4, kh, stroke=0, fill=1)
            c.setFillColor(GRI)
            c.setFont("Vera", 8)
            c.drawString(x + 14, y - 15, g(etiket))
            c.setFillColor(LACIVERT)
            c.setFont("VeraBd", 11.5)
            satir = self._sigdir(deger, "VeraBd", 11.5, kw - 24)[0]
            c.drawString(x + 14, y - 33, g(satir))
        sema_ust = y0 - 4 * (kh + bosluk) - 6
        c.setFillColor(LACIVERT)
        c.setFont("VeraBd", 10)
        c.drawString(x0, sema_ust, g("Ürün yapısı: varyantlar ve alt kaynaklı gruplar"))
        self.sema(x0, 44, 2 * kw + bosluk, sema_ust - 44 - 12)

    def sema(self, x, y, w, h):
        """Proje → varyant → alt grup ağacı (y: alt kenar, h: yükseklik)."""
        c, v = self.c, self.v
        ustler = v["kapsam_ustler"]
        n = max(1, len(ustler))
        ust = y + h
        pw = min(320, w * 0.6)
        c.setFillColor(LACIVERT)
        c.roundRect(x + (w - pw) / 2, ust - 24, pw, 24, 5, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont("VeraBd", 9.5)
        c.drawCentredString(x + w / 2, ust - 16, g(self._kisalt(f"{v['proje']['kod']}  {v['proje']['ad']}", "VeraBd", 9.5, pw - 12)))
        bosluk = 10
        kolon_w = min(230, (w - bosluk * (n - 1)) / n)
        toplam_w = kolon_w * n + bosluk * (n - 1)
        bx = x + (w - toplam_w) / 2
        baslik_y = ust - 24 - 18
        satir_sayisi = max([len(v["varyant_gruplari"].get(u["id"], [])) for u in ustler] + [1])
        kalan = baslik_y - 22 - y - 4
        kutu_h = max(13, min(30, kalan / satir_sayisi - 3))
        iki_satir = kutu_h >= 22
        yazi = 7.5 if iki_satir else 6.8
        c.setStrokeColor(ORTA)
        c.setLineWidth(1)
        bus_y = ust - 24 - 9
        c.line(bx + kolon_w / 2, bus_y, bx + kolon_w * (n - 1) + bosluk * (n - 1) + kolon_w / 2, bus_y)
        c.line(x + w / 2, ust - 24, x + w / 2, bus_y)
        for i, u in enumerate(ustler):
            cx = bx + i * (kolon_w + bosluk)
            c.line(cx + kolon_w / 2, bus_y, cx + kolon_w / 2, baslik_y)
            c.setFillColor(MAVI)
            c.roundRect(cx, baslik_y - 22, kolon_w, 22, 4, stroke=0, fill=1)
            c.setFillColor(white)
            c.setFont("VeraBd", 8.5)
            c.drawCentredString(
                cx + kolon_w / 2, baslik_y - 14,
                g(self._kisalt(f"{v['kisa'][u['id']]}  {u['ad']} ({u['kod']})", "VeraBd", 8.5, kolon_w - 8)),
            )
            gy = baslik_y - 22 - 5
            for gr in v["varyant_gruplari"].get(u["id"], []):
                adet, uz = v["grup_ozet"].get(gr["id"], (0, 0))
                ortak = gr["_ortak"]
                c.setFillColor(white if ortak else ACIK)
                c.setStrokeColor(MAVI if ortak else ORTA)
                c.setLineWidth(1.1 if ortak else 0.6)
                c.setDash(3, 2) if ortak else c.setDash()
                c.roundRect(cx + 10, gy - kutu_h, kolon_w - 10, kutu_h, 3, stroke=1, fill=1)
                c.setDash()
                c.setStrokeColor(ORTA)
                c.setLineWidth(0.8)
                c.line(cx + 4, gy - kutu_h / 2, cx + 10, gy - kutu_h / 2)
                c.setFillColor(LACIVERT)
                c.setFont("VeraBd", yazi)
                ad = f"{gr['no']}-{gr['ad']}-{gr['kod']}"
                rozet = ""
                if ortak:
                    rozet = " [ortak " + ",".join(v["kisa"].get(t, "?") for t in gr["_varyantlar"]) + "]"
                if iki_satir:
                    c.drawString(cx + 15, gy - 11, g(self._kisalt(ad, "VeraBd", yazi, kolon_w - 22)))
                    c.setFont("Vera", yazi - 0.5)
                    c.setFillColor(GRI)
                    c.drawString(cx + 15, gy - 21, g(self._kisalt(f"{adet} kaynak - {tr_sayi(uz)} mm{rozet}", "Vera", yazi - 0.5, kolon_w - 22)))
                else:
                    c.drawString(cx + 15, gy - kutu_h / 2 - 2.3, g(self._kisalt(f"{ad}  ({adet} k.){rozet}", "VeraBd", yazi, kolon_w - 22)))
                gy -= kutu_h + 3

    @staticmethod
    def _kisalt(metin, font, boyut, genislik):
        metin = g(metin)
        if pdfmetrics.stringWidth(metin, font, boyut) <= genislik:
            return metin
        while metin and pdfmetrics.stringWidth(metin + "...", font, boyut) > genislik:
            metin = metin[:-1]
        return metin + "..."

    # -- tablo (sayfalara bölünür)
    def tablo(self, baslik, alt_baslik, basliklar, satirlar, genislikler, boyut=8, renk=None, bos="Kayıt yok."):
        self.yeni_sayfa(baslik, alt_baslik)
        c = self.c
        toplam = sum(genislikler)
        olcek = (W - 2 * MARJ) / toplam if toplam > (W - 2 * MARJ) else 1
        gen = [w * olcek for w in genislikler]
        satir_h = boyut + 2.6

        def baslik_ciz(y):
            c.setFillColor(MAVI)
            c.rect(MARJ, y - 18, sum(gen), 18, stroke=0, fill=1)
            c.setFillColor(white)
            c.setFont("VeraBd", boyut)
            x = MARJ
            for b, w in zip(basliklar, gen):
                c.drawString(x + 4, y - 12, g(self._kisalt(b, "VeraBd", boyut, w - 6)))
                x += w
            return y - 18

        y = baslik_ciz(GOVDE_UST - 8)
        if not satirlar:
            c.setFillColor(GRI)
            c.setFont("Vera", 9)
            c.drawString(MARJ + 4, y - 16, g(bos))
            return
        for i, satir in enumerate(satirlar):
            hucreler = [self._sigdir(str(h if h is not None else ""), "Vera", boyut, w - 8) for h, w in zip(satir, gen)]
            h_yuk = max(len(s) for s in hucreler) * satir_h + 5
            if y - h_yuk < GOVDE_ALT + 4:
                self.yeni_sayfa(baslik + " (devam)", alt_baslik)
                y = baslik_ciz(GOVDE_UST - 8)
            if i % 2 == 0:
                c.setFillColor(ACIK)
                c.rect(MARJ, y - h_yuk, sum(gen), h_yuk, stroke=0, fill=1)
            x = MARJ
            for k, (s, w) in enumerate(zip(hucreler, gen)):
                deger = str(satir[k] if satir[k] is not None else "")
                renkli = renk(k, deger) if renk else None
                c.setFillColor(renkli or METIN)
                c.setFont("VeraBd" if renkli else "Vera", boyut)
                yy = y - boyut - 2
                for parca in s:
                    c.drawString(x + 4, yy, g(parca))
                    yy -= satir_h
                x += w
            c.setStrokeColor(ORTA)
            c.setLineWidth(0.4)
            c.line(MARJ, y - h_yuk, MARJ + sum(gen), y - h_yuk)
            y -= h_yuk

    # -- resim sayfası
    def resim_sayfasi(self, baslik, alt_baslik, r, kaynaklar):
        self.yeni_sayfa(baslik, alt_baslik)
        c = self.c
        etiketli = [
            {"x": float(r["_isaretler"][k["id"]]["x"]), "y": float(r["_isaretler"][k["id"]]["y"]), "etiket": k["kaynak_no"]}
            for k in kaynaklar
            if k["id"] in r["_isaretler"]
        ]
        alan_x, alan_y, alan_w, alan_h = MARJ, GOVDE_ALT + 24, W - 2 * MARJ, GOVDE_UST - GOVDE_ALT - 24 - 6
        if r["_png"]:
            img = isaretleri_ciz(r["_png"], etiketli, genislik=1900)
            oran = min(alan_w / img.width, alan_h / img.height)
            dw, dh = img.width * oran, img.height * oran
            ix, iy = alan_x + (alan_w - dw) / 2, alan_y + (alan_h - dh) / 2 + 2
            c.setStrokeColor(ORTA)
            c.setLineWidth(0.8)
            c.rect(ix - 1, iy - 1, dw + 2, dh + 2, stroke=1, fill=0)
            tampon = io.BytesIO()
            img.quantize(colors=96).save(tampon, "PNG", optimize=True)
            tampon.seek(0)
            c.drawImage(ImageReader(tampon), ix, iy, dw, dh)
        else:
            c.setFillColor(GRI)
            c.setFont("Vera", 11)
            c.drawString(MARJ, GOVDE_UST - 40, g("Teknik resim dosyası okunamadı."))
        isaretli = len(etiketli)
        c.setFillColor(LACIVERT)
        c.setFont("VeraBd", 9)
        notlar = f"{isaretli} / {len(kaynaklar)} kaynak resim üzerinde işaretli."
        eksik = [k["kaynak_no"] for k in kaynaklar if k["id"] not in r["_isaretler"]]
        if eksik:
            notlar += " İşaretlenmemiş: " + ", ".join(eksik[:25]) + (" ..." if len(eksik) > 25 else "")
        c.drawString(MARJ, GOVDE_ALT + 8, g(self._kisalt(notlar, "VeraBd", 9, W - 2 * MARJ)))

    def bitir(self):
        self.c.showPage()
        self.c.save()
        return self.tampon.getvalue()


def _sonuc_rengi(k, deger):
    return {"OK": YESIL, "NOK": KIRMIZI}.get(deger)


def eksikler(v):
    """Kitapta eksik görünen noktaları listeler (uygunluk kararı değil, yalnızca eksik veri bildirimi)."""
    liste = []
    bugun = date.today()
    for gr in v["gruplar"]:
        ks = v["kaynak_of_alt"].get(gr["id"], [])
        ad = f"{gr['ad']}-{gr['kod']}"
        if not ks:
            liste.append(f"{ad}: kaynak tanımlanmamış.")
            continue
        resimler = [r for r in v["resimler"] if r["alt_komponent_id"] == gr["id"] and r["_png"]]
        if not resimler:
            liste.append(f"{ad}: teknik resim yüklenmemiş.")
        else:
            isaretli = set()
            for r in resimler:
                isaretli |= set(r["_isaretler"])
            yok = [k["kaynak_no"] for k in ks if k["id"] not in isaretli]
            if yok:
                liste.append(f"{ad}: resimde işaretlenmemiş kaynaklar: {', '.join(yok[:12])}{' ...' if len(yok) > 12 else ''}.")
        for etiket, kosul in (
            ("uzunluğu girilmemiş", lambda k: k.get("kaynak_uzunlugu_mm") is None),
            ("WPS bağlanmamış", lambda k: k["id"] not in v["wps_of_kaynak"]),
            ("kaynakçı/ayarcı atanmamış", lambda k: not v["personel_of_kaynak"].get(k["id"])),
        ):
            yok = [k["kaynak_no"] for k in ks if kosul(k)]
            if yok:
                liste.append(f"{ad}: {len(yok)} kaynağın {etiket} ({', '.join(yok[:8])}{' ...' if len(yok) > 8 else ''}).")
        testli = {p["kaynak_id"] for p in v["planlar"]}
        yok = [k["kaynak_no"] for k in ks if k["id"] not in testli]
        if yok:
            liste.append(f"{ad}: {len(yok)} kaynak için devreye alma testi istenmemiş.")
    nok = sum(1 for s in v["sonuclar"].values() if s["sonuc"] == "NOK")
    yapilmadi = sum(1 for s in v["sonuclar"].values() if s["sonuc"] == "Yapılmadı")
    onaysiz = sum(1 for s in v["sonuclar"].values() if s["sonuc"] in ("OK", "NOK") and s["durum"] not in ("Onaylandı", "Yürürlükte"))
    if nok:
        liste.append(f"{nok} test sonucu NOK.")
    if yapilmadi:
        liste.append(f"{yapilmadi} test henüz yapılmadı.")
    if onaysiz:
        liste.append(f"{onaysiz} test sonucu mühendis onayı almamış.")
    belge_bitmis = [
        v["personel"][b["personel_id"]]["ad_soyad"]
        for b in v["belgeler"]
        if b.get("gecerlilik_tarihi") and date.fromisoformat(str(b["gecerlilik_tarihi"])[:10]) < bugun and b["personel_id"] in v["personel"]
    ]
    if belge_bitmis:
        liste.append("Süresi dolmuş belgesi olan personel: " + ", ".join(sorted(set(belge_bitmis))) + ".")
    return liste


def pdf_uret(veri, revizyon=None, hazirlayan=""):
    """Toplanan veriden kaynak kitabı PDF'ini (bayt) üretir."""
    kt = Kitap(veri, revizyon, hazirlayan)
    v = veri
    kt.kapak()

    # ---- kitap özeti
    ozet_satirlari = []
    for u in v["kapsam_ustler"]:
        gr = v["varyant_gruplari"].get(u["id"], [])
        adet = sum(v["grup_ozet"].get(x["id"], (0, 0))[0] for x in gr)
        uz = sum(v["grup_ozet"].get(x["id"], (0, 0))[1] for x in gr)
        ozet_satirlari.append([f"{v['kisa'][u['id']]}  {u['ad']} ({u['kod']})", len(gr), adet, tr_sayi(uz)])
    toplam_s = [["Proje toplamı (ortak alt gruplar bir kez)", len(v["gruplar"]), v["toplam_kaynak"], tr_sayi(v["toplam_uzunluk"])]]
    kt.tablo("Kitap özeti", f"Kapsam: {v['kapsam_metni']}", ["Varyant", "Alt grup", "Kaynak sayısı", "Toplam uzunluk (mm)"],
             ozet_satirlari + toplam_s, [420, 120, 150, 180], boyut=9)
    # test özeti, aynı sayfanın altına değil ayrı küçük sayfa
    sonuc_say = {"OK": 0, "NOK": 0, "Yapılmadı": 0}
    onayli = 0
    for s in v["sonuclar"].values():
        sonuc_say[s["sonuc"]] = sonuc_say.get(s["sonuc"], 0) + 1
        if s["durum"] in ("Onaylandı", "Yürürlükte"):
            onayli += 1
    kt.tablo("Muayene durumu özeti", f"Kapsam: {v['kapsam_metni']} - devreye alma testleri",
             ["Toplam test", "OK", "NOK", "Yapılmadı", "Onaylı (mühendis onayı verilmiş)"],
             [[len(v["planlar"]), sonuc_say["OK"], sonuc_say["NOK"], sonuc_say["Yapılmadı"], onayli]],
             [150, 120, 120, 120, 300], boyut=10)

    # ---- alt gruplar: teknik resim, kaynak listesi, muayene sonuçları
    def kaynak_satiri(k):
        wps = v["prosedurler"].get(v["wps_of_kaynak"].get(k["id"]))
        wpqr = v["wpqrler"].get(v["wpqr_of_wps"].get(wps["id"])) if wps else None
        kisiler = ", ".join(v["personel"].get(p, {}).get("ad_soyad", "?") for p in v["personel_of_kaynak"].get(k["id"], []))
        donanim = []
        if k.get("robot_adi"):
            donanim.append(f"Robot: {k['robot_adi']}")
        if k.get("kaynak_makine_adi"):
            donanim.append(f"Makine: {k['kaynak_makine_adi']}")
        if k.get("kabin_no"):
            donanim.append(f"Kabin {k['kabin_no']}")
        if k.get("makine_job_no"):
            donanim.append(f"Job {k['makine_job_no']}")
        return [
            k["kaynak_no"], k.get("kaynak_yontemi") or "", MEKANIZASYON_ADI.get(k.get("mekanizasyon"), "") if k.get("mekanizasyon") else "",
            k.get("birlesim_tipi") or "", tr_sayi(k.get("kalinlik_mm"), 1) if k.get("kalinlik_mm") is not None else "",
            tr_sayi(k.get("kaynak_uzunlugu_mm")) if k.get("kaynak_uzunlugu_mm") is not None else "",
            k.get("malzeme_cinsi") or "", wps["numara"] if wps else "", wpqr["numara"] if wpqr else "",
            "; ".join(donanim), kisiler,
        ]

    kaynak_bas = ["Kaynak", "Yöntem", "Mekaniz.", "Birleşim tipi", "Kalınlık", "Uzunluk", "Malzeme cinsi", "WPS", "WPQR", "Robot / makine", "Kaynakçı / ayarcı"]
    kaynak_gen = [42, 130, 56, 70, 46, 48, 130, 62, 62, 130, 120]

    def test_satirlari(kaynak_listesi):
        idler = {k["id"] for k in kaynak_listesi}
        no_of = {k["id"]: k["kaynak_no"] for k in kaynak_listesi}
        satirlar = []
        for p in sorted(v["planlar"], key=lambda p: (v["sonuclar"].get(p["id"], {}).get("test_no") or "")):
            if p["kaynak_id"] not in idler or p["id"] not in v["sonuclar"]:
                continue
            s = v["sonuclar"][p["id"]]
            satirlar.append([
                s["test_no"], no_of[p["kaynak_id"]], v["yontem"].get(p["yontem_id"], "?"), s["sonuc"], str(s["tarih"] or ""),
                v["kullanici"].get(s.get("inspektor_id"), {}).get("ad_soyad", ""), s.get("not_metni") or "", s["durum"],
                s.get("muhendis_aciklamasi") or "", p.get("siklik") or "",
            ])
        return satirlar

    test_bas = ["Test Nr", "Kaynak", "Yöntem", "Sonuç", "Tarih", "İnspektör", "İnspektör notu", "Onay", "Mühendis açıklaması", "Frekans"]
    test_gen = [50, 44, 52, 52, 62, 100, 170, 70, 220, 80]

    resim_of_alt = {}
    for r in v["resimler"]:
        resim_of_alt.setdefault(r["alt_komponent_id"], []).append(r)

    for gr in v["gruplar"]:
        ks = v["kaynak_of_alt"].get(gr["id"], [])
        adet, uz = v["grup_ozet"][gr["id"]]
        varyant_ad = ", ".join(v["kisa"].get(t, "?") for t in gr["_varyantlar"])
        yol = f"{v['kisa'].get(gr['_ilk_varyant'], '')} > {gr['no']}-{gr['ad']}-{gr['kod']}"
        ortak = f"  |  Ortak alt grup: {varyant_ad}" if gr["_ortak"] else ""
        alt = f"{adet} kaynak  |  Toplam uzunluk {tr_sayi(uz)} mm{ortak}"
        resimler = resim_of_alt.get(gr["id"], [])
        if resimler:
            for r in resimler:
                rev = f" - Rev. {r['revizyon']}" if r.get("revizyon") else ""
                kt.resim_sayfasi(f"{yol}  |  Teknik resim{rev}", alt, r, ks)
        else:
            kt.yeni_sayfa(f"{yol}  |  Teknik resim", alt)
            kt.c.setFillColor(GRI)
            kt.c.setFont("Vera", 12)
            kt.c.drawString(MARJ, GOVDE_UST - 50, g("Bu alt grup için teknik resim yüklenmemiş."))
        kt.tablo(f"{yol}  |  Kaynak listesi", alt, kaynak_bas, [kaynak_satiri(k) for k in ks], kaynak_gen, boyut=7.5,
                 bos="Bu alt grupta kaynak tanımlanmamış.")
        kt.tablo(f"{yol}  |  Muayene raporları ve sonuçları", alt, test_bas, test_satirlari(ks), test_gen, boyut=7.5,
                 renk=lambda k, d: _sonuc_rengi(k, d) if k == 3 else None, bos="Bu alt grup için devreye alma testi istenmemiş.")

    if v["grupsuz"]:
        kt.tablo("Gruba bağlı olmayan kaynaklar (eski kayıtlar)", v["kapsam_metni"], kaynak_bas,
                 [kaynak_satiri(k) for k in v["grupsuz"]], kaynak_gen, boyut=7.5)
        kt.tablo("Gruba bağlı olmayan kaynaklar | Muayene sonuçları", v["kapsam_metni"], test_bas,
                 test_satirlari(v["grupsuz"]), test_gen, boyut=7.5, renk=lambda k, d: _sonuc_rengi(k, d) if k == 3 else None)

    # ---- kaynakçılar ve belgeleri (WQT)
    bugun = date.today()
    calistigi = {}
    grup_of_kaynak = {k["id"]: gr for gr in v["gruplar"] for k in v["kaynak_of_alt"].get(gr["id"], [])}
    for kid, plist in v["personel_of_kaynak"].items():
        for pid in plist:
            calistigi.setdefault(pid, set()).add(kid)
    belge_of = {}
    for b in v["belgeler"]:
        belge_of.setdefault(b["personel_id"], []).append(b)

    def belge_durumu(b):
        gec = b.get("gecerlilik_tarihi")
        if not gec:
            return "Geçerlilik tarihi yok"
        d = date.fromisoformat(str(gec)[:10])
        if d < bugun:
            return "Süresi dolmuş"
        if (d - bugun).days <= 30:
            return "30 gün içinde dolacak"
        return "Geçerli"

    per_satirlari = []
    for pid, kisi in sorted(v["personel"].items(), key=lambda t: t[1]["ad_soyad"]):
        gruplar_adi = sorted({grup_of_kaynak[k]["ad"] + "-" + grup_of_kaynak[k]["kod"] for k in calistigi.get(pid, []) if k in grup_of_kaynak})
        belgeler = belge_of.get(pid) or [None]
        for i, b in enumerate(belgeler):
            per_satirlari.append([
                kisi["ad_soyad"] if i == 0 else "", TUR_ADI.get(kisi["tur"], kisi["tur"]) if i == 0 else "",
                len(calistigi.get(pid, [])) if i == 0 else "", ", ".join(gruplar_adi) if i == 0 else "",
                b["belge_turu"] if b else "Belge kaydı yok", (b.get("kapsam") or "") if b else "",
                str(b.get("verilis_tarihi") or "") if b else "", str(b.get("gecerlilik_tarihi") or "") if b else "",
                belge_durumu(b) if b else "",
            ])
    kt.tablo("Kaynakçılar / operatörler ve belgeleri (WQT)", f"Belge durumu {bugun.strftime('%d.%m.%Y')} tarihine göredir",
             ["Ad soyad", "Tür", "Kaynak sayısı", "Çalıştığı alt gruplar", "Belge türü", "Kapsam", "Veriliş", "Geçerlilik", "Belge durumu"],
             per_satirlari, [120, 85, 62, 150, 110, 140, 62, 62, 100], boyut=7.5,
             renk=lambda k, d: (KIRMIZI if d.startswith(("Süresi", "Belge kaydı", "Geçerlilik tarihi yok")) else None) if k == 8 else None,
             bos="Bu kapsamdaki kaynaklara personel atanmamış.")

    # ---- WPS / WPQR
    def adi(sozluk, kimlik, alan):
        return (sozluk.get(kimlik) or {}).get(alan, "") if kimlik else ""

    wps_satirlari = []
    for p in sorted(v["prosedurler"].values(), key=lambda p: p["numara"]):
        wps_satirlari.append([
            p["numara"], p["tur"], MEKANIZASYON_ADI.get(p["mekanizasyon"], p["mekanizasyon"]), adi(v["malzeme"], p.get("malzeme_grubu_id"), "grup_kodu"),
            aralik(p.get("kalinlik_min_mm"), p.get("kalinlik_max_mm"), "mm"),
            (lambda d: f"{d.get('sinif', '')} {tr_sayi(d.get('cap_mm'), 1) if d.get('cap_mm') is not None else ''}".strip())(v["dolgu"].get(p.get("dolgu_malzemesi_id")) or {}),
            adi(v["gaz"], p.get("koruma_gazi_id"), "sinif"),
            aralik(p.get("akim_min_a"), p.get("akim_max_a"), "A"), aralik(p.get("gerilim_min_v"), p.get("gerilim_max_v"), "V"),
            aralik(mm_sn(p.get("hiz_min_mm_dk")), mm_sn(p.get("hiz_max_mm_dk")), "mm/sn"),
            aralik(p.get("isi_girdisi_min_kj_mm"), p.get("isi_girdisi_max_kj_mm"), "kJ/mm"), p["durum"],
        ])
    kt.tablo("WPS / pWPS bilgileri", "Bu kitaptaki kaynaklarda kullanılan prosedürler",
             ["Numara", "Tür", "Mekaniz.", "Malz. grubu", "Kalınlık", "Dolgu", "Gaz", "Akım", "Gerilim", "Hız", "Isı girdisi", "Durum"],
             wps_satirlari, [72, 40, 60, 66, 66, 100, 76, 70, 70, 80, 86, 62], boyut=7.5, bos="Kaynaklara WPS bağlanmamış.")

    wpqr_satirlari = []
    for w in sorted(v["wpqrler"].values(), key=lambda w: w["numara"]):
        wpqr_satirlari.append([
            w["numara"], w.get("proses") or "", adi(v["malzeme"], w.get("malzeme_grubu_id"), "grup_kodu"),
            tr_sayi(w.get("kalinlik_mm"), 1) if w.get("kalinlik_mm") is not None else "",
            (lambda d: f"{d.get('sinif', '')} {tr_sayi(d.get('cap_mm'), 1) if d.get('cap_mm') is not None else ''}".strip())(v["dolgu"].get(w.get("dolgu_malzemesi_id")) or {}),
            adi(v["gaz"], w.get("koruma_gazi_id"), "sinif"),
            aralik(w.get("akim_min_a"), w.get("akim_max_a"), "A"), aralik(w.get("gerilim_min_v"), w.get("gerilim_max_v"), "V"),
            aralik(mm_sn(w.get("hiz_min_mm_dk")), mm_sn(w.get("hiz_max_mm_dk")), "mm/sn"),
            aralik(w.get("isi_girdisi_min_kj_mm"), w.get("isi_girdisi_max_kj_mm"), "kJ/mm"),
            str(w.get("tarih") or ""), w.get("sonuc_ozeti") or "", w["durum"],
        ])
    kt.tablo("WPQR bilgileri", "Kullanılan WPS'lerin dayanak WPQR kayıtları",
             ["Numara", "Proses", "Malz. grubu", "Kalınlık", "Dolgu", "Gaz", "Akım", "Gerilim", "Hız", "Isı girdisi", "Tarih", "Sonuç özeti", "Durum"],
             wpqr_satirlari, [68, 40, 62, 46, 90, 66, 68, 68, 74, 78, 56, 90, 56], boyut=7.2, bos="Dayanak WPQR bulunamadı.")

    no_wpqr = {w["id"]: w["numara"] for w in v["wpqrler"].values()}
    kt.tablo("WPQR test sonuçları", "Dayanak WPQR kayıtlarına bağlı test sonuçları", ["WPQR", "Test türü", "Sonuç"],
             [[no_wpqr.get(t["wpqr_id"], "?"), t["test_turu"], t.get("sonuc") or ""] for t in sorted(v["wpqr_testleri"], key=lambda t: (no_wpqr.get(t["wpqr_id"], ""), t["id"]))],
             [160, 300, 400], boyut=8.5, bos="WPQR test sonucu girilmemiş.")

    # ---- onay kayıtları (izlenebilirlik)
    ad_of = lambda uid: v["kullanici"].get(uid, {}).get("ad_soyad", "")
    test_no_of = {s["id"]: s["test_no"] for s in v["sonuclar"].values()}
    onay_satirlari = []
    for o in v["onay"]:
        if o["nesne_tablosu"] == "test_sonucu":
            nesne = f"Test {test_no_of.get(o['nesne_id'], o['nesne_id'])}"
        elif o["nesne_tablosu"] == "prosedur":
            nesne = f"WPS {v['prosedurler'].get(o['nesne_id'], {}).get('numara', o['nesne_id'])}"
        else:
            nesne = f"WPQR {v['wpqrler'].get(o['nesne_id'], {}).get('numara', o['nesne_id'])}"
        onay_satirlari.append([str(o["zaman"] or "")[:16].replace("T", " "), nesne, f"{o.get('eski_durum') or '-'} -> {o['yeni_durum']}",
                               ad_of(o.get("kullanici_id")), o.get("gerekce") or ""])
    kt.tablo("Onay ve değişiklik kayıtları (izlenebilirlik)", "Kim, ne zaman, neyi, hangi gerekçeyle onayladı",
             ["Zaman", "Kayıt", "Durum geçişi", "Kim", "Gerekçe"], onay_satirlari, [100, 140, 170, 130, 360], boyut=7.5,
             bos="Onay kaydı bulunmuyor.")

    # ---- imza sayfası
    kt.yeni_sayfa("Hazırlama ve onay", f"Bu kitap {kt.tarih.strftime('%d.%m.%Y %H:%M')} tarihindeki veri durumunu gösterir")
    c = kt.c
    kutular = [("Hazırlayan", hazirlayan or "-"), ("Kaynak mühendisi", v["muhendis"] or "-"), ("Muayeneyi yapan inspektör", ", ".join(v["inspektorler"]) or "-")]
    bw = (W - 2 * MARJ - 40) / 3
    for i, (etiket, ad) in enumerate(kutular):
        x = MARJ + i * (bw + 20)
        c.setFillColor(ACIK)
        c.roundRect(x, GOVDE_UST - 220, bw, 190, 8, stroke=0, fill=1)
        c.setFillColor(MAVI)
        c.rect(x, GOVDE_UST - 36, bw, 6, stroke=0, fill=1)
        c.setFillColor(GRI)
        c.setFont("Vera", 9)
        c.drawString(x + 14, GOVDE_UST - 56, g(etiket))
        c.setFillColor(LACIVERT)
        c.setFont("VeraBd", 12)
        c.drawString(x + 14, GOVDE_UST - 76, g(kt._kisalt(ad, "VeraBd", 12, bw - 28)))
        c.setStrokeColor(GRI)
        c.setLineWidth(0.6)
        c.line(x + 14, GOVDE_UST - 160, x + bw - 14, GOVDE_UST - 160)
        c.setFillColor(GRI)
        c.setFont("Vera", 8)
        c.drawString(x + 14, GOVDE_UST - 172, g("İmza / Tarih"))
    c.setFillColor(GRI)
    c.setFont("Vera", 8.5)
    c.drawString(MARJ, GOVDE_UST - 250, g("Not: KaynakCoPro V1.0 bir TEST/DEMO sürümüdür. Standart değerleri programda bulunmaz; tablolardaki değerler kullanıcı girişidir."))
    return kt.bitir()
