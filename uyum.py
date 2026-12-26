# WPS ile WPQR uygunluk karşılaştırması. Yardımcı bir süzgeçtir; kararı mühendis verir.

import json
import re
from pathlib import Path

from wps_form import form_mm_sn, isi_girdisi
from wpqr_form import satir_degerleri, sayilar

KURAL = json.loads((Path(__file__).parent / "uyum_kurallari.json").read_text(encoding="utf-8"))
BOS = ("", "NA", "N.A.", "-")


def duz(x):
    return re.sub(r"\s+", "", str(x or "")).upper().replace(",", ".")


def kod(x):
    """'BW(Alın)' -> 'BW'"""
    return duz(re.sub(r"\(.*?\)", "", str(x or "")))


def tip(x):
    x = duz(x)
    if x.startswith(("PL", "PLATE", "PLAKA", "LEVHA")) or x == "P":
        return "Plaka"
    if x.startswith(("T", "BORU", "PIPE")):
        return "Boru"
    return x


def gruplar(x):
    return [g.replace(",", ".") for g in re.findall(r"(?<![\d.,])\d{1,2}[.,]\d(?!\d)", str(x or ""))]


def kapsar(wpqr_grubu, wps_grubu):
    sira = KURAL["grup_sirasi"]
    if wpqr_grubu in sira and wps_grubu in sira:
        return sira.index(wps_grubu) <= sira.index(wpqr_grubu)
    return wpqr_grubu == wps_grubu


def grup_kapsamda(metin, grup):
    """'1*-1*', '1.1-1.3', '1.1, 1.2' yazımlarını okur."""
    sira = KURAL["grup_sirasi"]
    if any(grup.split(".")[0] == a for a in re.findall(r"(\d{1,2})\*", metin)):
        return True
    for a, b in re.findall(r"(\d{1,2}[.,]\d)\s*-\s*(\d{1,2}[.,]\d)", metin):
        a, b = a.replace(",", "."), b.replace(",", ".")
        if a in sira and b in sira and grup in sira and sira.index(a) <= sira.index(grup) <= sira.index(b):
            return True
    return grup in gruplar(metin)


def sinirlar(metin):
    """'1,05 ≤ t ≤ 1,95' -> (1.05, 1.95); '≥3' -> (3, sonsuz); okunamazsa None."""
    s = sayilar(metin)
    if not s:
        return None
    if len(s) == 1:
        if "≥" in metin or ">" in metin:
            return s[0], float("inf")
        if "≤" in metin or "<" in metin:
            return 0, s[0]
        return s[0], s[0]
    return min(s), max(s)


def _araligi_yaz(a, b):
    degerler = [x for x in (a, b) if x is not None]
    if not degerler:
        return ""
    return " - ".join(dict.fromkeys(f"{round(x, 3):g}" for x in degerler))


def kontrol(p, w, k):
    """[(kriter, WPS değeri, WPQR değeri, uygun mu, açıklama)] listesi döner.

    Eksik bilgi "uygun" sayılmaz.
    """
    f = form_mm_sn(p.get("form") or {})
    v = satir_degerleri(w)
    pasolar = f.get("pasolar") or []
    sonuc = []

    def ekle(ad, wps, wpqr, uygun=None):
        wps, wpqr = str(wps or ""), str(wpqr or "")
        eksik = wps.strip() in BOS or wpqr.strip() in BOS
        aciklama = "" if not eksik else "bilgi eksik"
        sonuc.append((ad, wps, wpqr, bool(uygun) and not eksik, aciklama))

    yontem = "ROBOT" if p["mekanizasyon"] == "robot" else "MANUEL"
    ekle("Kaynak yöntemi", yontem, v["yontem"], duz(v["yontem"]) == yontem)

    proses = re.search(r"\d{3}", str(f.get("yontem") or ""))
    proses = proses.group() if proses else ""
    ekle("Proses numarası", proses, v["proses"], proses in re.findall(r"\d{3}", v["proses"]))

    # Isı girdisi: WPS aralığı, WPQR alt/üst değerinin toleranslı aralığında olmalı
    t = KURAL["isi_toleransi"]
    isiler = [x for paso in pasolar for x in isi_girdisi(paso, k) if x is not None]
    lo, hi = w.get("isi_girdisi_min_kj_mm"), w.get("isi_girdisi_max_kj_mm")
    lo, hi = (lo if lo is not None else hi), (hi if hi is not None else lo)
    wps_isi = _araligi_yaz(min(isiler), max(isiler)) if isiler else ""
    ekle(
        f"Isı girdisi (±%{t * 100:g})",
        wps_isi,
        "" if lo is None else f"{_araligi_yaz(lo, hi)} (kabul {lo * (1 - t):.3f} - {hi * (1 + t):.3f})",
        bool(isiler) and lo is not None
        and min(isiler) >= lo * (1 - t) - 1e-9 and max(isiler) <= hi * (1 + t) + 1e-9,
    )

    wps_g, wpqr_g = gruplar(f.get("grup")), gruplar(v["grup"])
    ekle("Malzeme grubu", ", ".join(wps_g), ", ".join(wpqr_g),
         all(any(kapsar(q, g) for q in wpqr_g) for g in wps_g))
    ekle("Malzeme grubu kapsamı", ", ".join(wps_g), v["grup_kapsam"],
         all(grup_kapsamda(v["grup_kapsam"], g) for g in wps_g))
    ekle("Malzeme tipi", tip(f.get("plaka_boru")), tip(v["tip"]), tip(f.get("plaka_boru")) == tip(v["tip"]))
    ekle("Birleştirme tipi", kod(f.get("birlesim_tipi")), kod(v["birlesim"]),
         kod(f.get("birlesim_tipi")) == kod(v["birlesim"]))
    ekle("Kaynak pozisyonu", kod(f.get("pozisyon")), kod(v["pozisyon"]),
         kod(f.get("pozisyon")) == kod(v["pozisyon"]))

    def kapsamda(ad, alt, ust, metin):
        alt, ust = (alt if alt is not None else ust), (ust if ust is not None else alt)
        s = sinirlar(metin)
        ekle(ad, _araligi_yaz(alt, ust), metin,
             s is not None and alt is not None and s[0] - 1e-9 <= alt and ust <= s[1] + 1e-9)

    def sayi(x):
        s = sayilar(x)
        return s[0] if s else None

    a_alt, a_ust = sayi(f.get("a_min")), sayi(f.get("a_max"))
    # Alın birleşimde a ölçüsü aranmaz
    if kod(f.get("birlesim_tipi")) == "BW" and a_alt is None and a_ust is None:
        sonuc.append(("Kaynak yüksekliği (a)", "", v["a_kapsam"], True, "alın birleşimde aranmaz"))
    else:
        kapsamda("Kaynak yüksekliği (a)", a_alt, a_ust, v["a_kapsam"])
    kapsamda("Ana malzeme kalınlığı", p.get("kalinlik_min_mm"), p.get("kalinlik_max_mm"), v["kal_kapsam"])

    siniflar = list(dict.fromkeys(x["sinif"] for x in pasolar if x.get("sinif")))
    wpqr_dolgu = duz(v["dolgu"])
    ekle("Dolgu metali grubu", ", ".join(siniflar), v["dolgu"],
         all(any(duz(par) in wpqr_dolgu for par in s.split("/") if duz(par)) for s in siniflar))
    ekle("Koruyucu gaz", f.get("gaz_sinif"), v["gaz"], kod(f.get("gaz_sinif")) == kod(v["gaz"]))
    return sonuc


def uygun_mu(p, w, k):
    return all(satir[3] for satir in kontrol(p, w, k))
