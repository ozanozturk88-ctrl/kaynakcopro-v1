# Varyant (üst kaynaklı komponent) yardımcıları.
# Bir projenin birden çok varyantı olabilir; varyantlar arasında ortak alt gruplar bulunabilir.
# Ortak alt grup, aynı kodu taşıyan alt gruptur (ad aynı olsa da kod farklıysa ayrı komponenttir).

import streamlit as st

from ortak import sb


def sayfalar_halinde(tablo, siralama, esit=None):
    """1000 satır sınırını aşan tablolar için tüm satırları sayfa sayfa okur."""
    satirlar = []
    baslangic = 0
    while True:
        sorgu = sb().table(tablo).select("*")
        for alan, deger in (esit or {}).items():
            sorgu = sorgu.eq(alan, deger)
        for s in siralama:
            sorgu = sorgu.order(s)
        parca = sorgu.range(baslangic, baslangic + 999).execute().data
        satirlar.extend(parca)
        if len(parca) < 1000:
            return satirlar
        baslangic += 1000


def varyant_baglari(ust_idleri):
    """Varyant ile alt grup bağlantıları. Tablo yoksa boş liste döner (eski yapıya düşer)."""
    if not ust_idleri:
        return []
    try:
        return (
            sb()
            .table("varyant_alt_komponent")
            .select("*")
            .in_("ust_komponent_id", list(ust_idleri))
            .execute()
            .data
        )
    except Exception:
        return []


def varyant_gruplari(ustler, altlar, baglar, ust_id=0):
    """Seçili varyantın alt gruplarını (ortak olanlar dahil) sırasıyla verir.

    ust_id=0 ise projedeki tüm alt grupları (her biri bir kez) verir.
    Her kayıt bir kopyadır ve şu ek alanları taşır:
    _varyantlar (bulunduğu varyant kimlikleri), _ortak (birden çok varyantta mı), _etiket.
    Varyant seçiliyken "no" o varyanttaki sırasıdır.
    """
    ust_ad = {u["id"]: u["ad"] for u in ustler}
    ust_sira = {u["id"]: u["no"] for u in ustler}
    varyantlar_of = {}
    no_of = {}
    if baglar:
        for b in baglar:
            varyantlar_of.setdefault(b["alt_komponent_id"], []).append(b["ust_komponent_id"])
            no_of[(b["ust_komponent_id"], b["alt_komponent_id"])] = b["no"]
    else:  # bağlantı tablosu yoksa her alt grup yalnızca sahibi varyanttadır
        for x in altlar:
            varyantlar_of[x["id"]] = [x["ust_komponent_id"]]
            no_of[(x["ust_komponent_id"], x["id"])] = x["no"]

    sonuc = []
    for x in altlar:
        vs = sorted(
            varyantlar_of.get(x["id"], [x["ust_komponent_id"]]),
            key=lambda v: ust_sira.get(v, 0),
        )
        if ust_id and ust_id not in vs:
            continue
        kopya = dict(x)
        kopya["_varyantlar"] = vs
        kopya["_ortak"] = len(vs) > 1
        if ust_id:
            kopya["no"] = no_of.get((ust_id, x["id"]), x["no"])
            kopya["_etiket"] = (
                f"{kopya['no']}-{x['ad']}-{x['kod']}" + (" · ortak" if kopya["_ortak"] else "")
            )
        else:
            adlar = ", ".join(ust_ad.get(v, "?") for v in vs)
            kopya["_etiket"] = f"{x['ad']}-{x['kod']} ({adlar})"
        sonuc.append(kopya)

    if ust_id:
        return sorted(sonuc, key=lambda k: (k["no"], k["id"]))
    return sorted(
        sonuc, key=lambda k: (ust_sira.get(k["_varyantlar"][0], 0), k["no"], k["id"])
    )


def varyant_secici(ustler, anahtar, tum_secenegi=False, etiket="Varyant"):
    """Birden çok varyant varsa seçici gösterir. Tek varyant varsa seçici göstermez."""
    sirali = sorted(ustler, key=lambda u: u["no"])
    if len(sirali) <= 1:
        return sirali[0]["id"] if sirali else 0
    secenekler = ([0] if tum_secenegi else []) + [u["id"] for u in sirali]
    adlar = {0: "Tüm varyantlar"}
    adlar.update({u["id"]: f"{u['no']}. {u['ad']} — {u['kod']}" for u in sirali})
    return st.selectbox(etiket, secenekler, format_func=lambda i: adlar[i], key=anahtar)


def varyant_altlari(pid, ustler, altlar):
    """Testler sayfası için: varyant seçtirir ve seçilen varyantın alt gruplarını verir."""
    uid = varyant_secici(
        ustler, f"v_sec_{pid}", tum_secenegi=True, etiket="Varyant (testi istenecek ürün)"
    )
    baglar = varyant_baglari([u["id"] for u in ustler])
    return varyant_gruplari(ustler, altlar, baglar, uid)


def uzunluk_toplami(kaynaklar):
    return sum(
        float(k["kaynak_uzunlugu_mm"]) for k in kaynaklar if k.get("kaynak_uzunlugu_mm") is not None
    )
