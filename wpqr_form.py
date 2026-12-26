# WPQR listesi: sütunlar, Excel'den okuma, Excel çıktısı ve veritabanı alanlarına dönüştürme.
# Program ısı girdisi HESAPLAMAZ; alt ve üst değer elle girilir.

import datetime as dt
import re
from io import BytesIO

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from wps_yukle import metin, sade

# (anahtar, Türkçe başlık, İngilizce başlık, ekran genişliği px, açılır liste)
SUTUNLAR = [
    ("pwps_no", "PWPS NO", "PWPS Nr", 110, None),
    ("yontem", "KAYNAK YÖNTEMİ", "welding method", 90, "yontem_tipi"),
    ("proses", "KAYNAK PROSES NUMARASI", "welding process number", 80, "proses"),
    ("wpqr_no", "WPQR NO", "WPQR Nr", 150, None),
    ("tarih", "UYG. TARİHİ", "implementation date", 85, None),
    ("standart", "STANDART NO", "STANDART Nr", 110, None),
    ("tip", "MALZEME TİPİ PLAKA / BORU", "material type plate or pipe", 80, None),
    ("birlesim", "BİRLEŞTİRME / DİKİŞ TÜRÜ", "joint type", 90, "birlesim_tipi"),
    ("pozisyon", "KAYNAK POZİSYONU", "welding position", 70, "pozisyon"),
    ("kal1", "ANA MLZ 1 KALINLIK", "base material thickness 1", 70, None),
    ("kal2", "ANA MLZ 2 KALINLIK", "base material thickness 2", 70, None),
    ("a_olcusu", "KAYNAK YÜKSEKLİĞİ (a)", "welding height", 70, None),
    ("cins", "ANA MALZEME CİNSİ", "base material type", 110, "cins"),
    ("grup", "ANA MALZEME GRUBU", "base material group", 90, "malzeme_grubu"),
    ("cap", "DOLGU METALİ ÇAPI", "filler metal diameter", 70, None),
    ("dolgu", "DOLGU METALİ GRUBU", "filler metal group", 130, "sinif"),
    ("gaz", "KORUYUCU GAZ TİPİ", "shielding gas type", 80, "gaz"),
    ("akim", "AKIM (A)", "current", 75, None),
    ("voltaj", "VOLTAJ (V)", "voltage", 70, None),
    ("tel_hizi", "TEL SÜRME HIZI", "wire feeding speed", 70, None),
    ("hiz", "HIZ (mm/sn)", "speed", 70, None),
    ("isi_alt", "ISI GİRDİSİ ALT (kJ/mm)", "heat input min", 80, None),
    ("isi_ust", "ISI GİRDİSİ ÜST (kJ/mm)", "heat input max", 80, None),
    ("a_kapsam", "KAYNAK YÜKSEKLİK KAPSAMI", "weld height scope", 100, None),
    ("kal_kapsam", "ANA MALZEME KALINLIK KAPSAMI", "base material thickness scope", 130, None),
    ("grup_kapsam", "ANA MALZEME GRUBU KAPSAM", "scope of basic material group", 100, None),
]


def sayilar(x):
    return [float(s.replace(",", ".")) for s in re.findall(r"\d+(?:[.,]\d+)?", str(x or ""))]


def aralik_oku(x):
    """'120-130' -> (120, 130); '10,9' -> (10.9, 10.9); 'NA' -> (None, None)."""
    s = sayilar(x)
    return (min(s), max(s)) if s else (None, None)


def tek_sayi(x):
    x = str(x or "").strip()
    return float(x.replace(",", ".")) if re.fullmatch(r"\d+([.,]\d+)?", x) else None


def tarih_iso(x):
    x = str(x or "").strip()
    if not x or x.upper() in ("NA", "N.A.", "-"):
        return None
    for bicim in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(x, bicim).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"Tarih '{x}' okunamadı; GG.AA.YYYY yazın.")


def db_alanlari(v):
    """Liste satırından veritabanı sütunlarını üretir."""
    v = {a: str(v.get(a) or "").strip() for a, *_ in SUTUNLAR}
    if not v["wpqr_no"]:
        raise ValueError("WPQR NO boş olamaz.")
    akim, gerilim, hiz = aralik_oku(v["akim"]), aralik_oku(v["voltaj"]), aralik_oku(v["hiz"])
    isi_alt, isi_ust = tek_sayi(v["isi_alt"]), tek_sayi(v["isi_ust"])
    for ad, x, s in (("Isı girdisi alt", v["isi_alt"], isi_alt), ("Isı girdisi üst", v["isi_ust"], isi_ust)):
        if s is None and x.upper() not in ("", "NA", "N.A.", "-"):
            raise ValueError(f"{ad}: '{x}' sayı değil.")
    if isi_alt is not None and isi_ust is not None and isi_alt > isi_ust:
        raise ValueError("Isı girdisinde alt değer üst değerden büyük olamaz.")
    return {
        "numara": v["wpqr_no"],
        "proses": v["proses"] or "135",
        "tarih": tarih_iso(v["tarih"]),
        "kalinlik_mm": tek_sayi(v["kal1"]),
        "akim_min_a": akim[0],
        "akim_max_a": akim[1],
        "gerilim_min_v": gerilim[0],
        "gerilim_max_v": gerilim[1],
        "hiz_min_mm_dk": None if hiz[0] is None else round(hiz[0] * 60, 2),
        "hiz_max_mm_dk": None if hiz[1] is None else round(hiz[1] * 60, 2),
        "isi_girdisi_min_kj_mm": isi_alt,
        "isi_girdisi_max_kj_mm": isi_ust,
        "liste": v,
    }


def satir_degerleri(w):
    """Kayıttan ekrandaki satır. Eski kayıtlarda değerler sütunlardan doldurulur."""
    liste = w.get("liste") or {}
    if liste:
        return {a: liste.get(a, "") for a, *_ in SUTUNLAR}

    def yaz(x):
        return "" if x is None else f"{round(x, 3):g}".replace(".", ",")

    def araligi(a, b, bolen=1):
        a, b = (None if x is None else x / bolen for x in (a, b))
        if a is None and b is None:
            return ""
        return yaz(a if a is not None else b) if a == b or None in (a, b) else f"{yaz(a)}-{yaz(b)}"

    v = {a: "" for a, *_ in SUTUNLAR}
    tarih = w.get("tarih")
    v.update(
        wpqr_no=w["numara"],
        proses=w.get("proses") or "",
        tarih=".".join(reversed(str(tarih)[:10].split("-"))) if tarih else "",
        kal1=yaz(w.get("kalinlik_mm")),
        akim=araligi(w.get("akim_min_a"), w.get("akim_max_a")),
        voltaj=araligi(w.get("gerilim_min_v"), w.get("gerilim_max_v")),
        hiz=araligi(w.get("hiz_min_mm_dk"), w.get("hiz_max_mm_dk"), 60),
        isi_alt=yaz(w.get("isi_girdisi_min_kj_mm")),
        isi_ust=yaz(w.get("isi_girdisi_max_kj_mm")),
    )
    return v


# ------------------------------------------------------------ Excel'den okuma
# Sıra önemlidir: daha özel başlık önce aranır
BASLIK_ANAHTARLARI = [
    ("pwps_no", "pwps no"), ("wpqr_no", "wpqr no"), ("proses", "proses numarasi"),
    ("yontem", "welding method"), ("tarih", "uyg.tarihi"), ("tarih", "implementation"),
    ("standart", "standart"), ("tip", "malzeme tipi"), ("birlesim", "birlestirme"),
    ("pozisyon", "pozisyon"), ("kal1", "mlz 1"), ("kal2", "mlz 2"),
    ("kal_kapsam", "kalinlik kapsami"), ("grup_kapsam", "grubu kapsam"),
    ("a_kapsam", "height scope"), ("a_olcusu", "welding height"), ("cins", "malzeme cinsi"),
    ("grup", "malzeme grubu"), ("cap", "metali capi"), ("dolgu", "metali grubu"),
    ("gaz", "gaz"), ("akim", "current"), ("voltaj", "voltaj"), ("tel_hizi", "tel surme"),
    ("isi", "isi girdisi"), ("hiz", "speed"), ("hiz", "hiz"),
]


def _normallestir(anahtar, x):
    if anahtar in ("birlesim", "pozisyon", "gaz"):
        kisa = re.sub(r"\s*\(.*?\)\s*$", "", x).strip()
        return kisa.replace(" ", "") if anahtar == "gaz" else kisa
    if anahtar == "grup":
        e = re.fullmatch(r"\s*(\d{1,2})[.,](\d)\s*(\(.*\))?\s*", x)
        return f"{e.group(1)}.{e.group(2)}" if e else x
    return x


def excel_oku(veri):
    """(satırlar, uyarılar). Başlık satırı 'WPQR NO' sütunundan bulunur."""
    wb = openpyxl.load_workbook(BytesIO(veri), data_only=True)
    satirlar, uyarilar = [], []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        baslik = next(
            (r for r in range(1, min(ws.max_row, 30) + 1)
             if any("wpqr no" in sade(c.value) for c in ws[r])),
            None,
        )
        if baslik is None:
            continue
        sutun = {}
        for c in ws[baslik]:
            ad = sade(c.value)
            if not ad:
                continue
            for anahtar, parca in BASLIK_ANAHTARLARI:
                if parca in ad and anahtar not in sutun:
                    sutun[anahtar] = c.column
                    break
        eksik = [b for a, b, *_ in SUTUNLAR if a not in sutun and not a.startswith("isi_")]
        if eksik:
            uyarilar.append(f"{ws.title}: bulunamayan sütunlar: {', '.join(eksik)}")
        for r in range(baslik + 1, ws.max_row + 1):
            v = {}
            for anahtar, c in sutun.items():
                deger = ws.cell(r, c).value
                if isinstance(deger, (dt.date, dt.datetime)):
                    x = deger.strftime("%d.%m.%Y")
                elif isinstance(deger, float):
                    x = f"{round(deger, 4):g}".replace(".", ",")
                else:
                    x = " ".join(metin(deger).split())
                v[anahtar] = _normallestir(anahtar, x)
            isi = v.pop("isi", "")
            if isi:
                s = sayilar(isi)
                if s:
                    v["isi_alt"], v["isi_ust"] = (f"{x:g}".replace(".", ",") for x in (min(s), max(s)))
                else:
                    v["isi_alt"] = v["isi_ust"] = isi
            if not v.get("wpqr_no"):
                if any(v.values()):
                    uyarilar.append(f"{ws.title}, {r}. satır: WPQR NO boş, atlandı.")
                continue
            satirlar.append({a: v.get(a, "") for a, *_ in SUTUNLAR})
    return satirlar, uyarilar


# ------------------------------------------------------------ Excel çıktısı
INCE = Side(style="thin", color="000000")
CERCEVE = Border(left=INCE, right=INCE, top=INCE, bottom=INCE)


def excel_uret(satirlar):
    """satirlar: satir_degerleri sözlükleri. Boş listeyle boş şablon üretir."""
    # Excel'de alt ve üst ısı girdisi tek hücrededir: "0,13-0,15"
    sutunlar = [("sira", "SIRA NO", "Nr", 50, None)]
    for s in SUTUNLAR:
        if s[0] == "isi_alt":
            sutunlar.append(("isi", "ISI GİRDİSİ KJ/MM", "heat input", 90, None))
        elif s[0] != "isi_ust":
            sutunlar.append(s)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "WPQR-WPS"
    son = get_column_letter(len(sutunlar))

    def yaz(alan, deger, renk=None, kalin=True, boyut=10):
        h = ws[alan.split(":")[0]]
        h.value = deger
        if isinstance(deger, str):
            h.data_type = "s"  # "=" ile başlayan metin formül sayılmasın
        h.font = Font(name="Arial", size=boyut, bold=kalin)
        h.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for satir in ws[alan] if ":" in alan else ((h,),):
            for c in satir:
                c.border = CERCEVE
                if renk:
                    c.fill = PatternFill("solid", fgColor=renk)
        if ":" in alan:
            ws.merge_cells(alan)

    bugun = dt.date.today().strftime("%d.%m.%Y")
    yaz("A1:B2", "")
    yaz("C1:E2", f"Tarih / Date\n{bugun}")
    yaz(f"F1:{son}2", "WPQR List.  (KaynakCoPro TEST/DEMO)", boyut=16)
    kapsam = next(i for i, s in enumerate(sutunlar, start=1) if s[0] == "a_kapsam")
    yaz(f"A3:{get_column_letter(kapsam - 1)}3", "WPQR KÜNYE BİLGİSİ (wpqr general information)", "C6D9F1")
    yaz(f"{get_column_letter(kapsam)}3:{son}3", "WPQR KAPSAM ARALIKLARI (wpqr coverage)", "FDE9D9")
    for i, (anahtar, tr, en, genislik, _) in enumerate(sutunlar, start=1):
        harf = get_column_letter(i)
        ws.column_dimensions[harf].width = genislik / 6.5
        yaz(f"{harf}4", f"{tr}\n({en})", "D9D9D9", boyut=9)
    ws.row_dimensions[4].height = 62
    for r, v in enumerate(satirlar, start=5):
        for i, (anahtar, *_) in enumerate(sutunlar, start=1):
            if anahtar == "sira":
                deger = r - 4
            elif anahtar == "isi":
                deger = "-".join(x for x in (v.get("isi_alt"), v.get("isi_ust")) if x)
            else:
                deger = v.get(anahtar) or ""
            yaz(f"{get_column_letter(i)}{r}", deger, kalin=False, boyut=9)
    ws.freeze_panes = "A5"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = 8  # A3
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = "1:4"
    cikti = BytesIO()
    wb.save(cikti)
    return cikti.getvalue()
