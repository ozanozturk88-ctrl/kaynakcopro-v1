# Proje ilerleme yüzdesi ve zaman çizelgesi (eski "Faz" kavramının yerine)
# Hesap yalnızca kayıtların girilip girilmediğine bakar; uygunluk kararı vermez.

import streamlit as st

from testdurum import ONAYLI_DURUMLAR

ACILIS_PAYI = 5
# (aşama adı, yüzde payı)
ASAMALAR = [
    ("Ürün yapısı tanımlandı", 10),       # %15
    ("Kaynak haritası tanımlandı", 25),   # %40
    ("WPS ve kaynakçı/ayarcı atandı", 10),  # %50
    ("Devreye alma testleri istendi", 25),  # %75
    ("Testler OK ve onaylı", 25),         # %100
]
# Bir kaynağın haritada "tanımlı" sayılması için dolu olması gereken alanlar
TEMEL_ALANLAR = ["kaynak_yontemi", "birlesim_tipi", "kalinlik_mm", "malzeme_cinsi"]


def _oran(pay, payda):
    return pay / payda if payda else 0.0


def proje_ilerlemesi(proje, ustler, altlar, baglar, kaynaklar, wpsli, personelli, planlar, sonuclar):
    """Tek bir projenin ilerlemesini hesaplar.

    ustler, altlar, kaynaklar, planlar: yalnızca bu projeye ait satırlar.
    baglar: varyant_alt_komponent satırları. wpsli / personelli: WPS'i / personeli
    atanmış kaynak kimlikleri. sonuclar: {plan_id: test_sonucu satırı}.
    """
    # 1) Ürün yapısı: beklenen her varyantta en az bir alt grup
    dolu = {x["ust_komponent_id"] for x in altlar}
    dolu |= {b["ust_komponent_id"] for b in baglar}
    beklenen = max(proje.get("varyant_sayisi") or 1, len(ustler))
    dolu_varyant = sum(1 for u in ustler if u["id"] in dolu)
    f_yapi = _oran(dolu_varyant, beklenen)

    # 2-3) Kaynak haritası ve atamalar: her alt grup eşit ağırlıkta
    grup_kaynaklari = {x["id"]: [] for x in altlar}
    for k in kaynaklar:
        if k.get("alt_komponent_id") in grup_kaynaklari:
            grup_kaynaklari[k["alt_komponent_id"]].append(k)

    def tanimli(k):
        return all(k.get(a) not in (None, "") for a in TEMEL_ALANLAR)

    def atanmis(k):
        return k["id"] in wpsli and k["id"] in personelli

    n = len(grup_kaynaklari)
    f_harita = _oran(sum(_oran(sum(map(tanimli, ks)), len(ks)) for ks in grup_kaynaklari.values()), n)
    f_atama = _oran(sum(_oran(sum(map(atanmis, ks)), len(ks)) for ks in grup_kaynaklari.values()), n)

    # 4) Testler istendi: devreye alma testi istenen alt grup oranı
    devreye = [p for p in planlar if p["plan_turu"] == "devreye_alma"]
    testli_kaynak = {p["kaynak_id"] for p in devreye}
    testli_grup = sum(
        1 for ks in grup_kaynaklari.values() if any(k["id"] in testli_kaynak for k in ks)
    )
    f_istek = _oran(testli_grup, n)

    # 5) Testler tamam: OK ve onaylı olanlar
    satirlar = [sonuclar.get(p["id"]) for p in devreye]
    onayli_ok = sum(
        1 for s in satirlar if s and s["sonuc"] == "OK" and s["durum"] in ONAYLI_DURUMLAR
    )
    nok = sum(1 for s in satirlar if s and s["sonuc"] == "NOK")
    red = sum(1 for s in satirlar if s and s["durum"] == "Reddedildi")
    # Testi istenmemiş alt grup varsa proje %100 olamaz
    f_test = _oran(onayli_ok, len(devreye)) * f_istek

    oranlar = [f_yapi, f_harita, f_atama, f_istek, f_test]
    ayrintilar = [
        f"{dolu_varyant} / {beklenen} varyantın alt grupları girilmiş",
        f"{sum(map(tanimli, kaynaklar))} / {len(kaynaklar)} kaynağın temel bilgileri dolu · "
        f"{sum(1 for ks in grup_kaynaklari.values() if ks)} / {n} alt grupta kaynak var",
        f"{sum(map(atanmis, kaynaklar))} / {len(kaynaklar)} kaynakta hem WPS hem personel var",
        f"{testli_grup} / {n} alt grup için test istenmiş ({len(devreye)} test)",
        f"{onayli_ok} / {len(devreye)} test OK ve onaylı",
    ]
    asamalar = [
        {"ad": ad, "pay": pay, "oran": f, "ayrinti": a}
        for (ad, pay), f, a in zip(ASAMALAR, oranlar, ayrintilar)
    ]
    # Aşağı yuvarlanır: her şey tamamlanmadan %100 görünmez
    yuzde = int(ACILIS_PAYI + sum(a["pay"] * a["oran"] for a in asamalar) + 1e-9)
    return {"yuzde": yuzde, "asamalar": asamalar, "nok": nok, "red": red}


def zaman_cizelgesi(sonuc):
    """Proje ayrıntısında ilerleme çubuğu ve aşama listesi."""
    yuzde = sonuc["yuzde"]
    st.progress(yuzde / 100, text=f"Proje ilerlemesi: %{yuzde}")
    if sonuc["nok"]:
        st.error(f"🔴 {sonuc['nok']} test NOK. Bu testler ilerlemeye sayılmaz.")
    if sonuc["red"]:
        st.error(f"🔴 {sonuc['red']} test sonucu reddedildi; inspektörün düzeltmesi bekleniyor.")

    satirlar = [f"✅ **Proje açıldı** · %{ACILIS_PAYI}"]
    hedef = ACILIS_PAYI
    for a in sonuc["asamalar"]:
        hedef += a["pay"]
        if a["oran"] >= 1 - 1e-9:
            isaret, durum = "✅", "tamamlandı"
        elif a["oran"] > 0:
            isaret, durum = "🟡", "devam ediyor"
        else:
            isaret, durum = "⚪", "bekliyor"
        satirlar.append(f"{isaret} **{a['ad']}** · %{hedef} · {durum}  \n{a['ayrinti']}")
    st.markdown("\n\n│\n\n".join(satirlar))
