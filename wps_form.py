# WPS formu: paso hesapları ve forma uygun Excel çıktısı.
# Programda standart değeri yoktur; tüm değerleri (k dahil) kullanıcı girer.

import re
from io import BytesIO

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.units import pixels_to_EMU
from PIL import Image

# Paso tablosu: (anahtar, ekranda başlık, sayı mı)
PASO_ALANLARI = [
    ("ad", "Paso ve proses", False),
    ("sinif", "Dolgu sınıfı", False),
    ("ebat", "Tel çapı (mm)", True),
    ("marka", "Dolgu markası", False),
    ("akim_min", "Amper alt", True),
    ("akim_max", "Amper üst", True),
    ("gerilim_min", "Volt alt", True),
    ("gerilim_max", "Volt üst", True),
    ("akim_turu", "Akım türü / kutup", False),
    ("hiz_min", "Hız alt (mm/sn)", True),
    ("hiz_max", "Hız üst (mm/sn)", True),
]
EVET_HAYIR = ["Evet", "Hayır"]
PASO_TIPI = ["Düz paso", "Dalgalı paso"]


def form_mm_sn(form):
    """Hızları mm/sn olan form kopyası döner. Eski kayıtlar mm/dk tutuyordu."""
    if form.get("hiz_birimi") == "mm/sn":
        return form
    pasolar = [dict(p) for p in form.get("pasolar") or []]
    for p in pasolar:
        for a in ("hiz_min", "hiz_max"):
            # 30'dan küçük değerler zaten mm/sn olarak yazılmıştır
            if p.get(a) is not None and p[a] >= 30:
                p[a] = round(p[a] / 60, 2)
    return {**form, "pasolar": pasolar, "hiz_birimi": "mm/sn"}


def _biri(paso, ilk, yedek):
    return paso.get(ilk) if paso.get(ilk) is not None else paso.get(yedek)


def isi_girdisi(paso, k):
    """(alt, üst) kJ/mm. Q = k·U·I / (v·1000), v mm/sn (1 sn'de ilerlenen mm).

    Alt: en düşük U, I ve en yüksek v; üst: tersi. Tek değer girildiyse
    iki uçta da o değer kullanılır.
    """

    def q(u, i, v):
        if None in (k, u, i, v) or not v:
            return None
        return k * u * i / (v * 1000)

    return (
        q(_biri(paso, "gerilim_min", "gerilim_max"), _biri(paso, "akim_min", "akim_max"),
          _biri(paso, "hiz_max", "hiz_min")),
        q(_biri(paso, "gerilim_max", "gerilim_min"), _biri(paso, "akim_max", "akim_min"),
          _biri(paso, "hiz_min", "hiz_max")),
    )


def olculer(form):
    """t1, t2 ve a ölçüsünden (kalınlık alt, üst, a alt, a üst); boşsa None."""

    def sayilar(*degerler):
        return [float(x.replace(",", ".")) for d in degerler for x in re.findall(r"\d+(?:[.,]\d+)?", str(d or ""))]

    t, a = sayilar(form.get("t1"), form.get("t2")), sayilar(form.get("a_olcusu"))
    return (min(t, default=None), max(t, default=None), min(a, default=None), max(a, default=None))


def genel_araliklar(pasolar):
    """Tüm pasoların en düşük / en yüksek değerleri (prosedür tablosuna yazılır).

    Girdi hızı mm/sn'dir; veritabanı sütunu mm/dk tuttuğu için 60 ile çarpılır.
    """
    sonuc = {}
    for alan, sutun_alt, sutun_ust, carpan in (
        ("akim", "akim_min_a", "akim_max_a", 1),
        ("gerilim", "gerilim_min_v", "gerilim_max_v", 1),
        ("hiz", "hiz_min_mm_dk", "hiz_max_mm_dk", 60),
    ):
        degerler = [
            p[a] for p in pasolar for a in (f"{alan}_min", f"{alan}_max") if p.get(a) is not None
        ]
        sonuc[sutun_alt] = round(min(degerler) * carpan, 2) if degerler else None
        sonuc[sutun_ust] = round(max(degerler) * carpan, 2) if degerler else None
    return sonuc


# ------------------------------------------------------------ Excel çıktısı
INCE = Side(style="thin", color="000000")
CERCEVE = Border(left=INCE, right=INCE, top=INCE, bottom=INCE)
BANT = PatternFill("solid", fgColor="C6D9F1")
GENISLIK = [30, 26, 23, 32, 11, 11, 9, 9, 22, 11, 11, 9, 9]


def _sayi(x):
    return "" if x is None else x


class _Sayfa:
    def __init__(self, ws):
        self.ws = ws

    def yaz(self, alan, deger="", kalin=False, boyut=10, sol=False, bant=False, bicim=None):
        ws = self.ws
        ilk = alan.split(":")[0]
        hucre = ws[ilk]
        hucre.value = deger
        # Kullanıcı metni "=" ile başlasa bile formül sayılmasın
        if isinstance(deger, str):
            hucre.data_type = "s"
        hucre.font = Font(name="Arial", size=boyut, bold=kalin)
        hucre.alignment = Alignment(
            horizontal="left" if sol else "center", vertical="center", wrap_text=True
        )
        if bicim:
            hucre.number_format = bicim
        araliklar = ws[alan] if ":" in alan else ((ws[alan],),)
        for satir in araliklar:
            for c in satir:
                c.border = CERCEVE
                if bant:
                    c.fill = BANT
        if ":" in alan:
            ws.merge_cells(alan)

    def resim(self, veri, sutun, sutun_sayisi, satir, satir_sayisi):
        """Resmi verilen kutuya oranını bozmadan, ortalayarak yerleştirir."""
        if not veri:
            return
        kutu_g = sum(GENISLIK[sutun : sutun + sutun_sayisi]) * 7
        kutu_y = satir_sayisi * 20
        g, y = Image.open(BytesIO(veri)).size
        oran = min((kutu_g - 16) / g, (kutu_y - 16) / y)
        g, y = int(g * oran), int(y * oran)
        sol = (kutu_g - g) / 2
        s = sutun
        while sol >= GENISLIK[s] * 7:
            sol -= GENISLIK[s] * 7
            s += 1
        ust = int((kutu_y - y) / 2)
        resim = XLImage(BytesIO(veri))
        resim.anchor = OneCellAnchor(
            _from=AnchorMarker(
                col=s,
                colOff=pixels_to_EMU(int(sol)),
                row=satir - 1 + ust // 20,
                rowOff=pixels_to_EMU(ust % 20),
            ),
            ext=XDRPositiveSize2D(pixels_to_EMU(g), pixels_to_EMU(y)),
        )
        self.ws.add_image(resim)


def excel_uret(v):
    """v: prosedur, form, wpqr_no, k, cizim_agiz, cizim_sira (bayt), onaylayan."""
    p, f = v["prosedur"], form_mm_sn(v["form"])
    m = lambda anahtar: f.get(anahtar) or "N.A."
    wb = Workbook()
    ws = wb.active
    ws.title = "".join(c for c in p["numara"] if c not in "[]:*?/\\'")[:31] or "WPS"
    for i, g in enumerate(GENISLIK, start=1):
        ws.column_dimensions[get_column_letter(i)].width = g
    s = _Sayfa(ws)

    s.yaz("A1:A3", "")
    ek = {"Onaylandı": "", "Yürürlükte": "", "Geçersiz": " — GEÇERSİZ"}.get(
        p["durum"], " — TASLAK (onaylanmamış)"
    )
    baslik = "WPS" if p["tur"] == "WPS" else "pWPS"
    s.yaz(
        "B1:M3",
        f"{baslik}{ek}\nWELDING PROCEDURE SPECIFICATION acc. to EN ISO 15609-1",
        kalin=True,
        boyut=16,
    )
    s.yaz("A4:M4", "", bant=True)

    bilgiler = [
        ("Üretici / Manufacturer", f.get("uretici") or ""),
        ("WPS No / Rev. No", f"{f.get('numara_goster') or p['numara']} / {f.get('rev') or '0'}"),
        ("WPQR No / Rev. No", v["wpqr_no"] or ""),
        ("Malzeme / Material Specification", f.get("malzeme") or ""),
        ("Malzeme Grubu / Material Group", f.get("grup") or f.get("malzeme_kapsam") or ""),
        ("Mekanizasyon / Mechanization", "Robot" if p.get("mekanizasyon") == "robot" else "Manuel"),
        ("Kaynak Yöntemleri / Welding Process(es)", f.get("yontem") or ""),
        ("Plaka veya Boru / Plate or Pipe", f.get("plaka_boru") or ""),
        ("Boru Çapı / Pipe Diameter", m("boru_capi")),
        ("Ana Malzeme Kalınlığı (mm) / Base Material Thickness",
         " / ".join(str(x) for x in (f.get("t1"), f.get("t2")) if x)),
        ("Kaynak Yüksekliği a (mm) / Weld Height", f.get("a_olcusu") or ""),
        ("Kalınlık Kapsamı (mm) / Thickness Range", f.get("kalinlik_metni") or ""),
        ("Birleştirme Tipi / Joint Type", f.get("birlesim_tipi") or ""),
        ("Kaynak Pozisyonu / Welding Position", f.get("pozisyon") or ""),
    ]
    r = 5
    for etiket, deger in bilgiler:
        s.yaz(f"A{r}:C{r}", etiket, kalin=True, sol=True)
        s.yaz(f"D{r}:M{r}", deger)
        if "\n" in str(deger):
            ws.row_dimensions[r].height = 15 * (str(deger).count("\n") + 1)
        r += 1

    s.yaz(f"A19:M19", "Kaynak Hazırlık Detayları / Weld Preparation Details (sketch)", kalin=True, bant=True)
    s.yaz("A20:D20", "Kaynak Ağzı / Joint Design", kalin=True)
    s.yaz("E20:M20", "Kaynak Sırası / Welding Sequences", kalin=True)
    s.yaz("A21:D40", "")
    s.yaz("E21:M40", "")
    s.resim(v.get("cizim_agiz"), 0, 4, 21, 20)
    s.resim(v.get("cizim_sira"), 4, 9, 21, 20)

    s.yaz("A41:M41", "Kaynak Parametreleri / Parameters", kalin=True, bant=True)
    s.yaz("A42", "Paso ve Kaynak Prosesi", kalin=True)
    s.yaz("A43", "Run and Welding Process")
    s.yaz("B42:D42", "Dolgu Metali / Filler Metal", kalin=True)
    for hucre, metin in (("B43", "Sınıf / Class"), ("C43", "Ebat / Size (mm)"), ("D43", "Marka / Trade Name")):
        s.yaz(hucre, metin)
    for alan, ust, alt in (
        ("E:F", "Amper (A)", "Current"),
        ("G:H", "Voltaj (V)", "Voltage"),
        ("J:K", "Hız (mm/sn)", "Travel Speed (mm/s)"),
        ("L:M", "Isı Girdisi (kJ/mm)", "Heat Input"),
    ):
        a, b = alan.split(":")
        s.yaz(f"{a}42:{b}42", ust, kalin=True)
        s.yaz(f"{a}43:{b}43", alt)
    s.yaz("I42", "Akım Türü / Kutuplama", kalin=True)
    s.yaz("I43", "Type of Current / Polarity")

    r = 44
    for paso in f.get("pasolar") or [{}]:
        alt, ust = isi_girdisi(paso, v["k"])
        sutunlar = [
            paso.get("ad"), paso.get("sinif"), paso.get("ebat"), paso.get("marka"),
            paso.get("akim_min"), paso.get("akim_max"),
            paso.get("gerilim_min"), paso.get("gerilim_max"),
            paso.get("akim_turu"), paso.get("hiz_min"), paso.get("hiz_max"),
        ]
        for i, deger in enumerate(sutunlar, start=1):
            s.yaz(f"{get_column_letter(i)}{r}", _sayi(deger), bicim="0.0" if i == 3 else None)
        s.yaz(f"L{r}", _sayi(alt), bicim="0.00")
        s.yaz(f"M{r}", _sayi(ust), bicim="0.00")
        ws.row_dimensions[r].height = 30
        r += 1

    def satir(yukseklik=28):
        nonlocal r
        ws.row_dimensions[r].height = yukseklik
        r += 1
        return r - 1

    def kutu(secili, metin):
        return f"{'■' if secili else '□'}  {metin}"

    n = satir(16)
    s.yaz(f"A{n}:M{n}", "İlgili Bilgiler / Related Information", kalin=True, bant=True)
    n = satir(16)
    s.yaz(f"A{n}", "")
    s.yaz(f"B{n}", "Shielding / Backing", kalin=True)
    s.yaz(f"C{n}", "Sınıf / Class", kalin=True)
    s.yaz(f"D{n}", "Marka Adı / Trade Name", kalin=True)
    s.yaz(f"E{n}:M{n}", "")

    # Gaz, flux ve tungsten: solda ürün, sağda paso bilgileri
    def cift(sol_etiket, alt_satirlar, sag_etiket, sag_degerler):
        ilk = satir()
        son = satir()
        s.yaz(f"A{ilk}:A{son}", sol_etiket, kalin=True)
        for no, (b, c, d) in zip((ilk, son), alt_satirlar):
            s.yaz(f"B{no}", b, sol=True)
            s.yaz(f"C{no}", c)
            s.yaz(f"D{no}", d)
        s.yaz(f"E{ilk}:I{son}", sag_etiket, kalin=True)
        if len(sag_degerler) == 1:
            s.yaz(f"J{ilk}:M{son}", sag_degerler[0])
        else:
            s.yaz(f"J{ilk}:M{ilk}", sag_degerler[0], sol=True)
            s.yaz(f"J{son}:M{son}", sag_degerler[1], sol=True)

    tip = f.get("paso_tipi")
    cift(
        "Gaz Özellikleri\nDesignation Gas",
        [
            (kutu(f.get("gaz_koruma_sec", bool(f.get("gaz_sinif"))), "Koruma / Shielding"), m("gaz_sinif"), m("gaz_marka")),
            (kutu(f.get("gaz_altlik_sec", bool(f.get("altlik_gaz_sinif"))), "Altlık / Backing"), m("altlik_gaz_sinif"), m("altlik_gaz_marka")),
        ],
        "Paso Özellikleri\nPass Information",
        [kutu(tip == "Düz paso", "Düz Paso / Stringer Bead"), kutu(tip == "Dalgalı paso", "Dalgalı Paso / Weave Bead")],
    )
    cift(
        "Flux Tipi\nFlux Type",
        [
            (kutu(f.get("flux_koruma_sec"), "Koruma / Shielding"), m("flux_sinif"), m("flux_marka")),
            (kutu(f.get("flux_altlik_sec"), "Altlık / Backing"), "N.A.", "N.A."),
        ],
        "Max Paso Genişliği (mm)\nMax Width of Run",
        [m("paso_genisligi")],
    )

    def uclu(sol, b, c, d, sag, deger, yukseklik=36):
        n = satir(yukseklik)
        s.yaz(f"A{n}", sol, kalin=True)
        if d is None:
            s.yaz(f"B{n}", b)
            s.yaz(f"C{n}:D{n}", c)
        else:
            s.yaz(f"B{n}", b)
            s.yaz(f"C{n}", c)
            s.yaz(f"D{n}", d)
        s.yaz(f"E{n}:I{n}", sag, kalin=True)
        s.yaz(f"J{n}:M{n}", deger)

    def evet_hayir(anahtar):
        deger = f.get(anahtar)
        return f"{kutu(deger == 'Evet', 'Evet / Yes')}\n{kutu(deger == 'Hayır', 'Hayır / No')}"

    uclu("Tungsten Elek. Tip / Ebat\nTungsten Elec. Type / Size", m("tungsten"), "N.A.", "N.A.",
         "Tandem Teller Arası Mesafe (mm)\nDistance Between Wires", m("tel_mesafesi"))
    uclu("Gaz Akış Debisi (lt/dk)\nGas Flow Rate (lt/min)", "", m("gaz_debisi"), None,
         "Torç Açısı\nTorch Angle", m("torc_acisi"))
    n = satir(10)
    s.yaz(f"A{n}:M{n}", "", bant=True)
    uclu("Arkadan Yarma\nBack Gouging", evet_hayir("arkadan_yarma"), m("arkadan_yarma_notu"), None,
         "İş Parçasına Uzaklık\nDistance Contact Tube / Work Piece", m("uzaklik"))
    uclu("Kök Destek Parçası\nBacking", evet_hayir("kok_destek"), m("kok_destek_notu"), None,
         "Darbeli Akım Detayları\nPulse Welding Details", m("darbeli"))
    uclu("Kaynak Ağzının Hazırlanması\nMethod of Prep. and Cleaning", "İşleme / Taşlama\nMachining / Grinding",
         m("hazirlik"), None, "Plazma Kaynağı Detayları\nPlasma Welding Details", m("plazma"))
    n = satir(10)
    s.yaz(f"A{n}:M{n}", "", bant=True)

    ilk, orta, son = satir(), satir(), satir()
    s.yaz(f"A{ilk}:A{orta}", "Kaynak Sonrası Isıl İşlem\nPost Weld Heat Treatment", kalin=True)
    for h, metin in (("B", "Time"), ("C", "Temperature"), ("D", "Method")):
        s.yaz(f"{h}{ilk}", metin, kalin=True)
    s.yaz(f"B{orta}", m("isil_sure"))
    s.yaz(f"C{orta}", m("isil_sicaklik"))
    s.yaz(f"D{orta}", m("isil_yontem"))
    s.yaz(f"A{son}", "Isıtma ve Soğutma Derecesi\nHeating and Cooling Rates", kalin=True)
    s.yaz(f"B{son}:D{son}", m("isitma_sogutma"))
    for no, etiket, anahtar in (
        (ilk, "Max. Pasolar Arası Sıcaklık\nMax Interpass Temp.", "pasolar_arasi"),
        (orta, "Ön Isıtma Sıcaklığı\nPreheat Temp.", "on_isitma"),
        (son, "Ana Malzeme Max Karbon Eşdeğeri\nBase Material Max. CEV", "cev"),
    ):
        s.yaz(f"E{no}:I{no}", etiket, kalin=True)
        s.yaz(f"J{no}:M{no}", m(anahtar))

    n = satir(75)
    s.yaz(
        f"A{n}:M{n}",
        f"Approved by / Onay: {v.get('onaylayan') or ''}\nI.W.E. Dipl. No: {f.get('iwe_no') or ''}\n\nİmza / Signature:",
        kalin=True,
    )
    n = satir(14)
    ws[f"A{n}"] = "KaynakCoPro V1.0 — TEST/DEMO çıktısı"
    ws[f"A{n}"].font = Font(name="Arial", size=8, italic=True)

    ws.print_area = f"A1:M{n}"
    ws.page_setup.paperSize = 9
    ws.page_setup.orientation = "portrait"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.print_options.horizontalCentered = True
    for kenar in ("left", "right", "top", "bottom"):
        setattr(ws.page_margins, kenar, 0.3)
    cikti = BytesIO()
    wb.save(cikti)
    return cikti.getvalue()
