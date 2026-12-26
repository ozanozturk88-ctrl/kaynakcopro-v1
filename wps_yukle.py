# Hazır WPS Excel dosyalarını okur (formdaki başlıklardan tanır).
# Yalnızca dosyada yazanı aktarır; uygunluk denetimi yapmaz.

import posixpath
import re
import zipfile
from io import BytesIO
from xml.etree import ElementTree as ET

import openpyxl
import reportlab
from openpyxl.cell.rich_text import CellRichText, TextBlock
from PIL import Image, ImageDraw, ImageFont

NS = {
    "x": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
EMU = 9525  # 1 piksel


def sade(metin):
    """Karşılaştırma için: küçük harf, Türkçe karaktersiz, tek boşluk."""
    m = str(metin or "").replace("İ", "i").replace("I", "i").lower()
    m = m.translate(str.maketrans("ışğüöç", "isguoc"))
    return " ".join(m.split())


def metin(deger):
    if deger is None:
        return ""
    if isinstance(deger, CellRichText):
        parcalar = []
        for x in deger:
            yazi = x.text if isinstance(x, TextBlock) else str(x)
            # Üst simge olarak yazılmış 0 / o derece işaretidir (60°, 250 °C)
            if isinstance(x, TextBlock) and x.font and x.font.vertAlign == "superscript":
                yazi = {"0": "°", "o": "°", "C0": "°C", "0C": "°C"}.get(yazi.strip(), yazi)
            parcalar.append(yazi)
        deger = "".join(parcalar)
    if isinstance(deger, float) and deger.is_integer():
        deger = int(deger)
    return str(deger).strip()


def numara_anahtari(n):
    return re.sub(r"\s+", "", str(n or "")).upper()


def wpqr_bul(yazilan, kayitlar):
    """Dosyadaki WPQR numarasını kayıtlarla eşler. kayitlar: {id: numara}."""
    aranan = [numara_anahtari(yazilan)]
    ekli = re.match(r"^(.*)/(rev\.?)?\d{1,2}$", aranan[0], re.I)
    if ekli:
        aranan.append(ekli.group(1))
    for a in aranan:
        for i, n in kayitlar.items():
            if a and numara_anahtari(n) == a:
                return i
    return None


def wpqr_numarasi(yazilan):
    """Yeni WPQR kaydı için numara: sondaki ' / rev' kısmı atılır."""
    return re.sub(r"\s+/\s*(rev\.?\s*)?\d{0,2}\s*$", "", yazilan, flags=re.I).strip()


class _Sayfa:
    def __init__(self, ws):
        self.ws = ws
        self.hucreler = [
            (c.row, c.column, c.value) for r in ws.iter_rows(max_col=13) for c in r if c.value is not None
        ]

    def bul(self, *anahtarlar, sutun=None, sonra=0):
        for r, c, v in self.hucreler:
            if r > sonra and (sutun is None or c in sutun) and any(a in sade(v) for a in anahtarlar):
                return r, c
        return None

    def sagi(self, konum):
        """Etiket hücresinin sağındaki ilk dolu hücre."""
        if not konum:
            return ""
        for r, c, v in self.hucreler:
            if r == konum[0] and c > konum[1]:
                return metin(v)
        return ""

    def deger(self, satir, sutun):
        return metin(self.ws.cell(satir, sutun).value)


# ---------------------------------------------------------------- çizim katmanı
def _cizim_nesneleri(z, sayfa_yolu):
    """Sayfadaki resim, şekil ve çizgileri döner."""

    def iliskiler(yol):
        rel = posixpath.join(posixpath.dirname(yol), "_rels", posixpath.basename(yol) + ".rels")
        if rel not in z.namelist():
            return {}
        sonuc = {}
        for x in ET.fromstring(z.read(rel)):
            hedef = x.get("Target")
            tam = hedef.lstrip("/") if hedef.startswith("/") else posixpath.normpath(
                posixpath.join(posixpath.dirname(yol), hedef)
            )
            sonuc[x.get("Id")] = (x.get("Type"), tam)
        return sonuc

    nesneler = []
    for tur, yol in iliskiler(sayfa_yolu).values():
        if not tur.endswith("/drawing"):
            continue
        medya = iliskiler(yol)
        for capa in ET.fromstring(z.read(yol)):
            bas = capa.find("x:from", NS)
            if bas is None:
                continue

            def nokta(e):
                return tuple(int(e.findtext(f"x:{a}", "0", NS)) for a in ("col", "colOff", "row", "rowOff"))

            son = capa.find("x:to", NS)
            boy = capa.find("x:ext", NS)
            for ad in ("pic", "sp", "cxnSp"):
                for e in capa.findall(f"x:{ad}", NS):
                    n = {
                        "tur": ad,
                        "bas": nokta(bas),
                        "son": nokta(son) if son is not None else None,
                        "boy": (int(boy.get("cx")), int(boy.get("cy"))) if boy is not None else None,
                        "eleman": e,
                    }
                    if ad == "pic":
                        blip = e.find(".//a:blip", NS)
                        bag = medya.get(blip.get(R + "embed")) if blip is not None else None
                        n["veri"] = z.read(bag[1]) if bag else None
                    nesneler.append(n)
    return nesneler


def _dolu_mu(n):
    dolgu = n["eleman"].find("x:spPr/a:solidFill", NS)
    if dolgu is None:
        return False
    for renk in dolgu:
        deger = (renk.get("val") or "").lower()
        if deger.startswith("accent") or deger in ("tx1", "dk1", "tx2", "dk2", "black"):
            return True
        if renk.tag.endswith("srgbClr") and deger != "ffffff":
            return True
    return False


def _olcek(ws):
    genislik = {}
    for d in ws.column_dimensions.values():
        if d.width and d.min:
            for i in range(d.min, (d.max or d.min) + 1):
                genislik[i] = d.width
    varsayilan = ws.sheet_format.defaultRowHeight or 15

    def x(sutun):  # 0 tabanlı sütunun sol kenarı (piksel)
        return sum(genislik.get(i, 8.43) * 7 + 5 for i in range(1, sutun + 1))

    def y(satir):
        return sum(
            ((ws.row_dimensions[i].height if i in ws.row_dimensions else None) or varsayilan) * 4 / 3
            for i in range(1, satir + 1)
        )

    return x, y


def _kutu(n, x, y):
    c, co, r, ro = n["bas"]
    x0, y0 = x(c) + co / EMU, y(r) + ro / EMU
    if n["son"]:
        c, co, r, ro = n["son"]
        return x0, y0, x(c) + co / EMU, y(r) + ro / EMU
    return x0, y0, x0 + n["boy"][0] / EMU, y0 + n["boy"][1] / EMU


def _birlestir_cizim(nesneler, ws, satirlar, sutunlar, uyarilar):
    """Bir hücre bölgesindeki resim, ok ve yazıları tek PNG yapar."""
    x, y = _olcek(ws)
    secilen = []
    for n in nesneler:
        x0, y0, x1, y1 = _kutu(n, x, y)
        orta_x, orta_y = (x0 + x1) / 2, (y0 + y1) / 2
        if y(satirlar[0]) <= orta_y <= y(satirlar[1]) and x(sutunlar[0]) <= orta_x <= x(sutunlar[1]):
            secilen.append((n, (x0, y0, x1, y1)))
    if not any(n["tur"] == "pic" for n, _ in secilen):
        return None
    sol = min(k[0] for _, k in secilen) - 8
    ust = min(k[1] for _, k in secilen) - 8
    g = int(max(k[2] for _, k in secilen) - sol + 8)
    h = int(max(k[3] for _, k in secilen) - ust + 8)
    K = 2  # netlik için iki kat
    tuval = Image.new("RGB", (g * K, h * K), "white")
    cizim = ImageDraw.Draw(tuval)
    yazi = ImageFont.truetype(posixpath.join(posixpath.dirname(reportlab.__file__), "fonts", "Vera.ttf"), 13 * K)
    for n, (x0, y0, x1, y1) in sorted(secilen, key=lambda s: s[0]["tur"] != "pic"):
        p = [int((x0 - sol) * K), int((y0 - ust) * K), int((x1 - sol) * K), int((y1 - ust) * K)]
        if n["tur"] == "pic":
            try:
                resim = Image.open(BytesIO(n["veri"])).convert("RGBA")
                resim = resim.resize((max(p[2] - p[0], 1), max(p[3] - p[1], 1)))
                tuval.paste(resim, (p[0], p[1]), resim)
            except Exception:
                uyarilar.append("Çizimdeki bir resim türü okunamadı; çizimi kontrol edin.")
        elif n["tur"] == "cxnSp":
            don = n["eleman"].find("x:spPr/a:xfrm", NS)
            yatay = don is not None and don.get("flipH") == "1"
            dikey = don is not None and don.get("flipV") == "1"
            a = (p[2] if yatay else p[0], p[3] if dikey else p[1])
            b = (p[0] if yatay else p[2], p[1] if dikey else p[3])
            cizim.line([a, b], fill="black", width=K)
            for uc, diger, etiket in ((a, b, "headEnd"), (b, a, "tailEnd")):
                ok = n["eleman"].find(f"x:spPr/a:ln/a:{etiket}", NS)
                if ok is None or ok.get("type") in (None, "none"):
                    continue
                dx, dy = diger[0] - uc[0], diger[1] - uc[1]
                boy = (dx * dx + dy * dy) ** 0.5 or 1
                ux, uy = dx / boy, dy / boy
                cizim.polygon(
                    [uc,
                     (uc[0] + 9 * K * ux - 4 * K * uy, uc[1] + 9 * K * uy + 4 * K * ux),
                     (uc[0] + 9 * K * ux + 4 * K * uy, uc[1] + 9 * K * uy - 4 * K * ux)],
                    fill="black",
                )
        else:
            satir = "".join(t.text or "" for t in n["eleman"].iter("{%s}t" % NS["a"])).strip()
            if satir:
                cizim.text((p[0] + 4 * K, p[1] + 2 * K), satir, fill="black", font=yazi)
    cikti = BytesIO()
    tuval.save(cikti, "PNG")
    return cikti.getvalue()


# ---------------------------------------------------------------- okuma
def _sayfa_oku(ws, nesneler):
    s = _Sayfa(ws)
    no = s.bul("wps no", sutun=(1, 2, 3))
    param = s.bul("run and welding", "paso ve kaynak")
    if not no or not param:
        return None
    uyarilar = []
    f = {}
    numara_rev = s.sagi(no)
    parca = re.match(r"^(.*?)\s+/\s*(\S*)$", numara_rev)
    numara, f["rev"] = (parca.group(1), parca.group(2)) if parca else (numara_rev, "")
    for anahtar, etiketler in (
        ("uretici", ("manufacturer",)),
        ("malzeme_kapsam", ("malzeme kapsam", "specification range")),
        ("malzeme", ("malzeme/material", "malzeme / material")),
        ("yontem", ("welding process(es)",)),
        ("plaka_boru", ("plate or pipe",)),
        ("boru_capi", ("pipe diameter",)),
        ("kalinlik_metni", ("thickness range",)),
        ("birlesim_tipi", ("joint type",)),
        ("pozisyon", ("welding position",)),
    ):
        f[anahtar] = s.sagi(s.bul(*etiketler, sutun=(1,)))
    wpqr = s.sagi(s.bul("wpqr no", sutun=(1,)))
    grup = s.sagi(s.bul("malzeme grubu/", "malzeme grubu /", sutun=(1,)))
    kapsam = grup or f.get("malzeme_kapsam") or ""
    f["grup"] = ", ".join(
        g.replace(",", ".") for g in re.findall(r"(?<![\d.,])\d{1,2}[.,]\d(?!\d)", kapsam)
    )
    kalinlik = s.sagi(s.bul("ana malzeme kalinligi", sutun=(1,))).split(" / ")
    f["t1"], f["t2"] = kalinlik[0], kalinlik[1] if len(kalinlik) > 1 else ""
    f["a_olcusu"] = s.sagi(s.bul("kaynak yuksekligi", sutun=(1,)))
    mek = sade(s.sagi(s.bul("mekanizasyon", sutun=(1,))))
    for k in ("grup", "t1", "t2", "a_olcusu"):
        if f[k] == "N.A.":
            f[k] = ""

    # ---- paso satırları
    ilgili = s.bul("related information", "ilgili bilgiler")
    bitis = ilgili[0] if ilgili else ws.max_row + 1
    ilk = (s.bul("run and welding") or param)[0] + 1
    pasolar = []
    alanlar = ["ad", "sinif", "ebat", "marka", "akim_min", "akim_max",
               "gerilim_min", "gerilim_max", "akim_turu", "hiz_min", "hiz_max"]
    sayisal = {"ebat", "akim_min", "akim_max", "gerilim_min", "gerilim_max", "hiz_min", "hiz_max"}
    for r in range(ilk, bitis):
        paso = {}
        for c, a in enumerate(alanlar, start=1):
            v = s.deger(r, c)
            if a in sayisal:
                try:
                    paso[a] = float(v.replace(",", ".")) if v else None
                except ValueError:
                    paso[a] = None
                    uyarilar.append(f"{r}. satırdaki '{v}' sayı olarak okunamadı.")
            else:
                paso[a] = " ".join(v.split()) or None
        if any(x is not None for x in paso.values()):
            pasolar.append(paso)
    f["pasolar"] = pasolar
    if not pasolar:
        uyarilar.append("Paso satırı bulunamadı.")

    # ---- alt bölüm
    def satir_of(*etiketler):
        k = s.bul(*etiketler, sutun=(1,), sonra=param[0])
        return k[0] if k else None

    gaz, flux = satir_of("designation gas", "gaz ozellikleri"), satir_of("flux")
    for onek, r in (("gaz", gaz), ("flux", flux)):
        if r:
            f[f"{onek}_sinif"], f[f"{onek}_marka"] = s.deger(r, 3), s.deger(r, 4)
    if gaz:
        f["altlik_gaz_sinif"], f["altlik_gaz_marka"] = s.deger(gaz + 1, 3), s.deger(gaz + 1, 4)
    for anahtar, etiketler in (
        ("paso_genisligi", ("max width",)),
        ("tel_mesafesi", ("distance between wires",)),
        ("torc_acisi", ("torch angle",)),
        ("uzaklik", ("contact tube",)),
        ("darbeli", ("pulse welding",)),
        ("plazma", ("plasma welding",)),
        ("pasolar_arasi", ("interpass",)),
        ("on_isitma", ("preheat",)),
        ("cev", ("max. cev", "karbon esdegeri")),
    ):
        f[anahtar] = s.sagi(s.bul(*etiketler, sutun=(5,), sonra=param[0]))
    r = satir_of("tungsten")
    if r:
        f["tungsten"] = s.deger(r, 2)
    r = satir_of("gas flow rate", "gaz akis")
    if r:
        f["gaz_debisi"] = s.deger(r, 3)
    yarma, destek = satir_of("back gauging", "arkadan yarma"), satir_of("kok destek")
    for anahtar, r in (("arkadan_yarma_notu", yarma), ("kok_destek_notu", destek),
                       ("hazirlik", satir_of("method of prep", "kaynak agizinin", "kaynak agzinin"))):
        if r:
            f[anahtar] = s.deger(r, 3)
    isil = satir_of("heat treatment", "isil islem")
    if isil:
        for anahtar, c in (("isil_sure", 2), ("isil_sicaklik", 3), ("isil_yontem", 4)):
            f[anahtar] = s.deger(isil + 1, c) or s.deger(isil + 2, c)
    f["isitma_sogutma"] = s.sagi(s.bul("heating and cooling", sutun=(1,), sonra=param[0]))

    # ---- kutucuklar: şekil dolgusu ya da ■ işareti
    def isaretli(r, c):
        if r is None:
            return False
        if "■" in s.deger(r, c).split("\n")[0]:
            return True
        return any(
            n["tur"] == "sp" and n["bas"][2] == r - 1 and _dolu_mu(n)
            and (n["bas"][0] <= 2 if c == 2 else n["bas"][0] >= 9)
            for n in nesneler
        )

    f["gaz_koruma_sec"] = isaretli(gaz, 2)
    f["gaz_altlik_sec"] = isaretli(gaz and gaz + 1, 2)
    f["flux_koruma_sec"] = isaretli(flux, 2)
    f["flux_altlik_sec"] = isaretli(flux and flux + 1, 2)
    f["paso_tipi"] = "Düz paso" if isaretli(gaz, 10) else "Dalgalı paso" if isaretli(gaz and gaz + 1, 10) else None

    def evet_hayir(r):
        if r is None:
            return None
        hucre = s.deger(r, 2)
        if "■" in hucre:
            return "Evet" if "■ " in hucre.split("\n")[0] else "Hayır"
        if isaretli(r, 2):
            return "Evet"
        return "Hayır" if isaretli(r + 1, 2) else None

    f["arkadan_yarma"], f["kok_destek"] = evet_hayir(yarma), evet_hayir(destek)

    # ---- çizimler
    baslik = s.bul("joint design")
    sira = s.bul("welding sequences")
    parametre = s.bul("parameters", "kaynak parametreleri")
    agiz_png = sira_png = None
    if baslik and sira and parametre:
        bolge = (baslik[0], parametre[0] - 1)
        agiz_png = _birlestir_cizim(nesneler, ws, bolge, (0, sira[1] - 1), uyarilar)
        sira_png = _birlestir_cizim(nesneler, ws, bolge, (sira[1] - 1, 13), uyarilar)

    baslik_metni = " ".join(metin(v) for r, c, v in s.hucreler if r <= 3)
    return {
        "sayfa": ws.title,
        "numara": numara.strip(),
        "tur": "pWPS" if re.search(r"\bpWPS\b", baslik_metni) or "pwps" in sade(numara) else "WPS",
        "mekanizasyon": "robot" if "robot" in (mek or sade(f.get("yontem"))) else "elde_torclu",
        "wpqr_no": wpqr,
        "form": f,
        "cizim_agiz": agiz_png,
        "cizim_sira": sira_png,
        "uyarilar": uyarilar,
    }


def dosya_oku(veri):
    """Bir Excel dosyasındaki tüm WPS sayfalarını okur."""
    wb = openpyxl.load_workbook(BytesIO(veri), data_only=True, rich_text=True)
    sonuc = []
    with zipfile.ZipFile(BytesIO(veri)) as z:
        kitap = ET.fromstring(z.read("xl/workbook.xml"))
        rel = {x.get("Id"): x.get("Target") for x in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        yollar = {}
        for sh in kitap.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheet"):
            hedef = rel[sh.get(R + "id")]
            yollar[sh.get("name")] = hedef.lstrip("/") if hedef.startswith("/") else "xl/" + hedef
        for ws in wb.worksheets:
            if ws.sheet_state != "visible":
                continue
            kayit = _sayfa_oku(ws, _cizim_nesneleri(z, yollar[ws.title]))
            if kayit:
                sonuc.append(kayit)
    return sonuc
