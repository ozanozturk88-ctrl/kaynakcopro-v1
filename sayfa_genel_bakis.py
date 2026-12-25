# Kaynakhaneye Genel Bakış (dashboard) sayfası

from collections import Counter
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from ilerleme import proje_ilerlemesi, zaman_cizelgesi
from ortak import MEKANIZASYON_ADI, TUR_ADI
from sayfa_prosedur import aralik, hiz_aralik
from uyarilar import uyari_paneli
from teknik_resim import proje_resimleri_goster
from testdurum import isik, ozet, ozet_metni, test_nr_metni, testleri_birlestir
from varyant import sayfalar_halinde

TABLOLAR = [
    "proje",
    "birlesim",
    "birlesim_prosedur",
    "birlesim_personel",
    "prosedur",
    "prosedur_wpqr",
    "wpqr",
    "wpqr_test",
    "personel",
    "personel_belgesi",
    "malzeme_grubu",
    "test_yontemi",
    "test_plani",
    "test_sonucu",
    "ust_komponent",
    "alt_komponent",
    "varyant_alt_komponent",
]
# Kimlik sütunu olmayan bağlantı tablolarının okuma sıralaması
SIRALAMA = {
    "birlesim_prosedur": ["birlesim_id", "prosedur_id"],
    "birlesim_personel": ["birlesim_id", "personel_id"],
    "prosedur_wpqr": ["prosedur_id", "wpqr_id"],
    "varyant_alt_komponent": ["ust_komponent_id", "alt_komponent_id"],
}
DURUMLAR = ["Taslak", "İncelemede", "Onaylandı", "Yürürlükte", "Geçersiz"]
DAYANAK_ADI = {
    "standart": "Standart",
    "musteri": "Müşteri isteği",
    "firma_prosedur": "Firma prosedürü",
}
BELGE_SIRASI = {
    "🔴 Süresi dolmuş": 0,
    "🟡 30 gün içinde bitiyor": 1,
    "⚪ Tarih yok": 2,
    "🟢 Geçerli": 3,
    "⚪ Belge yok": 4,
}


# ----------------------------------------------------------- yardımcılar
def sira_anahtari(k):
    sayi = (k.get("kaynak_no") or "")[1:]
    return int(sayi) if sayi.isdigit() else 0


def grupla(satirlar, anahtar):
    sonuc = {}
    for s in satirlar:
        sonuc.setdefault(s[anahtar], []).append(s)
    return sonuc


def hazirla():
    v = {t: sayfalar_halinde(t, SIRALAMA.get(t, ["id"])) for t in TABLOLAR}
    d = {}
    d["projeler"] = sorted(v["proje"], key=lambda p: p["kod"])
    d["proje"] = {p["id"]: p for p in v["proje"]}
    d["kaynaklar"] = v["birlesim"]
    d["kaynak"] = {k["id"]: k for k in v["birlesim"]}
    d["kaynak_of_proje"] = {
        pid: sorted(ks, key=sira_anahtari) for pid, ks in grupla(v["birlesim"], "proje_id").items()
    }
    d["prosedur"] = {p["id"]: p for p in v["prosedur"]}
    d["wpqr"] = {w["id"]: w for w in v["wpqr"]}
    d["personel"] = {p["id"]: p for p in v["personel"]}
    d["malzeme"] = {m["id"]: m["grup_kodu"] for m in v["malzeme_grubu"]}
    d["wps_of_kaynak"] = {b["birlesim_id"]: b["prosedur_id"] for b in v["birlesim_prosedur"]}
    d["wpqr_of_wps"] = {b["prosedur_id"]: b["wpqr_id"] for b in v["prosedur_wpqr"]}
    d["kaynak_of_wps"] = {}
    for kid, wid in d["wps_of_kaynak"].items():
        d["kaynak_of_wps"].setdefault(wid, []).append(kid)
    d["wps_of_wpqr"] = {}
    for wid, qid in d["wpqr_of_wps"].items():
        d["wps_of_wpqr"].setdefault(qid, []).append(wid)
    d["personel_of_kaynak"] = {}
    d["kaynak_of_personel"] = {}
    for b in v["birlesim_personel"]:
        d["personel_of_kaynak"].setdefault(b["birlesim_id"], []).append(b["personel_id"])
        d["kaynak_of_personel"].setdefault(b["personel_id"], []).append(b["birlesim_id"])
    d["belge_of_personel"] = grupla(v["personel_belgesi"], "personel_id")
    d["wpqr_testleri"] = grupla(v["wpqr_test"], "wpqr_id")
    yontem = {y["id"]: y["kod"] for y in v["test_yontemi"]}
    d["yontem"] = yontem
    d["seri_planlari"] = grupla([p for p in v["test_plani"] if p["plan_turu"] == "seri"], "proje_id")
    d["testler"] = testleri_birlestir(v["test_plani"], v["test_sonucu"], yontem)
    d["test_of_proje"] = grupla(d["testler"], "proje_id")
    d["test_of_kaynak"] = grupla(d["testler"], "kaynak_id")
    d["ilerleme"] = ilerlemeler(v)
    return d


def ilerlemeler(v):
    """Her proje için ilerleme yüzdesi ve aşamaları."""
    ustler = grupla(v["ust_komponent"], "proje_id")
    altlar = grupla(v["alt_komponent"], "ust_komponent_id")
    kaynaklar = grupla(v["birlesim"], "proje_id")
    planlar = grupla(v["test_plani"], "proje_id")
    sonuclar = {s["plan_id"]: s for s in v["test_sonucu"]}
    wpsli = {b["birlesim_id"] for b in v["birlesim_prosedur"]}
    personelli = {b["birlesim_id"] for b in v["birlesim_personel"]}
    sonuc = {}
    for p in v["proje"]:
        us = ustler.get(p["id"], [])
        idler = {u["id"] for u in us}
        sonuc[p["id"]] = proje_ilerlemesi(
            p,
            us,
            [x for i in idler for x in altlar.get(i, [])],
            [b for b in v["varyant_alt_komponent"] if b["ust_komponent_id"] in idler],
            kaynaklar.get(p["id"], []),
            wpsli,
            personelli,
            planlar.get(p["id"], []),
            sonuclar,
        )
    return sonuc


def personel_idleri(d, ks):
    s = set()
    for k in ks:
        s.update(d["personel_of_kaynak"].get(k["id"], []))
    return sorted(s)


def wps_idleri(d, ks):
    return sorted({d["wps_of_kaynak"][k["id"]] for k in ks if k["id"] in d["wps_of_kaynak"]})


def kaynak_etiketi(d, k):
    p = d["proje"].get(k["proje_id"])
    return f"{p['kod'] if p else '?'} / {k.get('parca', '')}-{k['kaynak_no']}"


def makine_ozeti(k):
    parcalar = []
    if k.get("robot_adi"):
        kabin = f" (Kabin {k['kabin_no']})" if k.get("kabin_no") else ""
        parcalar.append(f"Robot: {k['robot_adi']}{kabin}")
    if k.get("kaynak_makine_adi") or k.get("makine_no"):
        no = f" ({k['makine_no']})" if k.get("makine_no") else ""
        parcalar.append(f"Makine: {k.get('kaynak_makine_adi') or '?'}{no}")
    return " · ".join(parcalar)


def belge_durumu(tarih_metni):
    if not tarih_metni:
        return "⚪ Tarih yok"
    bitis = date.fromisoformat(tarih_metni)
    bugun = date.today()
    if bitis < bugun:
        return "🔴 Süresi dolmuş"
    if bitis <= bugun + timedelta(days=30):
        return "🟡 30 gün içinde bitiyor"
    return "🟢 Geçerli"


def personel_belge_durumu(belgeler):
    if not belgeler:
        return "⚪ Belge yok", None
    durumlar = [belge_durumu(b["gecerlilik_tarihi"]) for b in belgeler]
    en_kotu = min(durumlar, key=lambda x: BELGE_SIRASI[x])
    bitisler = [b["gecerlilik_tarihi"] for b in belgeler if b["gecerlilik_tarihi"]]
    return en_kotu, (min(bitisler) if bitisler else None)


def satir_sec(df, anahtar, etiket_sutunu, sutunlar=None):
    """Tabloda satıra tıklayarak seçim yapılır. Eski Streamlit sürümlerinde listeden seçime düşer."""
    try:
        olay = st.dataframe(
            df,
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            column_config=sutunlar,
            key=f"tablo_{anahtar}",
        )
        secilen = olay.selection.rows
        return secilen[0] if secilen else None
    except TypeError:
        st.dataframe(df, hide_index=True)
        return st.selectbox(
            "Ayrıntı için seçin",
            [None] + list(range(len(df))),
            format_func=lambda i: "— seçin —" if i is None else str(df.iloc[i][etiket_sutunu]),
            key=f"sec_{anahtar}",
        )


def durum_grafigi(baslik, sayilar):
    st.caption(baslik)
    st.bar_chart(pd.DataFrame({"Adet": [sayilar.get(x, 0) for x in DURUMLAR]}, index=DURUMLAR))


# ---------------------------------------------------------------- ekran
def ekran():
    st.header("Kaynakhaneye Genel Bakış")
    st.caption(
        "TEST/DEMO sürümü. Tablolarda bir satıra tıklayarak ayrıntıyı görün. "
        "Işıklar: 🟢 hazır / geçerli, 🟡 bekleyen veya yaklaşan, 🔴 sorunlu, ⚪ bilgi yok."
    )
    try:
        d = hazirla()
    except Exception:
        st.error("Veriler okunamadı. Tablo izinlerini kontrol edin.")
        return
    uyari_paneli()
    s1, s2, s3, s4 = st.tabs(
        [
            "Projelere genel bakış",
            "Personele genel bakış",
            "WPQR'a genel bakış",
            "WPS'e genel bakış",
        ]
    )
    with s1:
        sekme_projeler(d)
    with s2:
        sekme_personel(d)
    with s3:
        sekme_wpqr(d)
    with s4:
        sekme_wps(d)


# ------------------------------------------------------------- projeler
def sekme_projeler(d):
    genel = ozet(d["testler"])
    c = st.columns(6)
    c[0].metric("Proje", len(d["projeler"]))
    c[1].metric("Kaynak", len(d["kaynaklar"]))
    c[2].metric("Test OK", genel["ok"])
    c[3].metric("Test NOK", genel["nok"])
    c[4].metric("Test Yapılmadı", genel["yapilmadi"])
    c[5].metric("Onay bekleyen OK", genel["onay_bekleyen"])

    if not d["projeler"]:
        st.info("Henüz proje yok.")
        return
    satirlar = []
    for p in d["projeler"]:
        ks = d["kaynak_of_proje"].get(p["id"], [])
        o = ozet(d["test_of_proje"].get(p["id"], []))
        satirlar.append(
            {
                "Proje Kodu": p["kod"],
                "Proje Adı": p["ad"],
                "Müşteri": p["musteri"],
                "İlerleme": d["ilerleme"][p["id"]]["yuzde"],
                "Durum": p["durum"],
                "Kaynak": len(ks),
                "Personel": len(personel_idleri(d, ks)),
                "WPS": len(wps_idleri(d, ks)),
                "Devreye alma testleri": ozet_metni(o),
                "Test durumu": isik(o),
            }
        )
    idx = satir_sec(
        pd.DataFrame(satirlar),
        "proje",
        "Proje Kodu",
        {
            "İlerleme": st.column_config.ProgressColumn(
                "İlerleme", min_value=0, max_value=100, format="%d%%"
            )
        },
    )
    if idx is None:
        st.info("Ayrıntıyı görmek için tablodan bir projeye tıklayın.")
        return
    proje_detayi(d, d["projeler"][idx])


def proje_detayi(d, p):
    st.divider()
    st.subheader(f"{p['kod']} — {p['ad']}")
    st.caption(f"Müşteri: {p['musteri'] or '-'} · Durum: {p['durum']}")
    zaman_cizelgesi(d["ilerleme"][p["id"]])

    ks = d["kaynak_of_proje"].get(p["id"], [])
    ts = d["test_of_proje"].get(p["id"], [])
    o = ozet(ts)
    pers = personel_idleri(d, ks)
    wpsler = wps_idleri(d, ks)
    wpqrler = {d["wpqr_of_wps"][w] for w in wpsler if w in d["wpqr_of_wps"]}
    robotlar = sorted({k["robot_adi"] for k in ks if k.get("robot_adi")})

    c = st.columns(6)
    c[0].metric("Kaynak sayısı", len(ks))
    c[1].metric("Devreye alma testleri", isik(o))
    c[2].metric("Personel", len(pers))
    c[3].metric("WPS", len(wpsler))
    c[4].metric("WPQR", len(wpqrler))
    c[5].metric("Robot", len(robotlar))
    st.caption(ozet_metni(o))
    proje_resimleri_goster(p["id"])
    st.markdown("**Kaynaklar**")
    if not ks:
        st.info("Bu projede henüz kaynak yok.")
    else:
        satirlar = []
        for k in ks:
            wps = d["prosedur"].get(d["wps_of_kaynak"].get(k["id"]))
            wpqr = d["wpqr"].get(d["wpqr_of_wps"].get(wps["id"])) if wps else None
            satirlar.append(
                {
                    "Kaynak Nr": k["kaynak_no"],
                    "Parça": k["parca"],
                    "Birleşim tipi": k["birlesim_tipi"],
                    "Mekanizasyon": MEKANIZASYON_ADI.get(k["mekanizasyon"], k["mekanizasyon"]),
                    "WPS Nr": wps["numara"] if wps else "",
                    "WPQR Nr": wpqr["numara"] if wpqr else "",
                    "Test Nr": test_nr_metni(d["test_of_kaynak"].get(k["id"], [])),
                }
            )
        st.dataframe(pd.DataFrame(satirlar), hide_index=True)

    st.markdown("**Testler**")
    if ts:
        satirlar = []
        for t in sorted(ts, key=lambda t: t["test_no"]):
            k = d["kaynak"].get(t["kaynak_id"], {})
            satirlar.append(
                {
                    "Kaynak Nr": f"{k.get('parca', '')}-{k.get('kaynak_no', '?')}",
                    "Yöntem": t["yontem"],
                    "Dayanak": DAYANAK_ADI.get(t["dayanak"], t["dayanak"]),
                    "Test Nr": t["test_no"],
                    "Sonuç": {"OK": "🟢 OK", "NOK": "🔴 NOK", "Yapılmadı": "🟡 Yapılmadı"}[t["sonuc"]],
                    "Tarih": t["tarih"],
                    "Onay durumu": t["durum"],
                }
            )
        st.dataframe(pd.DataFrame(satirlar), hide_index=True)
    else:
        st.info("Bu proje için devreye alma testi istenmemiş.")
    seri = d["seri_planlari"].get(p["id"], [])
    if seri:
        st.caption("Seri üretim test planı")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Yöntem": d["yontem"].get(s["yontem_id"], "?"),
                        "Sıklık": s["siklik"],
                        "Dayanak": DAYANAK_ADI.get(s["dayanak"], s["dayanak"]),
                        "Dayanak notu": s["dayanak_notu"] or "",
                    }
                    for s in seri
                ]
            ),
            hide_index=True,
        )

    st.markdown("**Çalışan personel (kaynakçılar, operatörler)**")
    if not pers:
        st.info("Bu projedeki kaynaklara henüz personel atanmamış.")
    else:
        satirlar = []
        for pid in pers:
            kisi = d["personel"].get(pid, {})
            atanan = [
                f"{k['parca']}-{k['kaynak_no']}" for k in ks if pid in d["personel_of_kaynak"].get(k["id"], [])
            ]
            durum, _ = personel_belge_durumu(d["belge_of_personel"].get(pid, []))
            satirlar.append(
                {
                    "Ad soyad": kisi.get("ad_soyad", "?"),
                    "Tür": TUR_ADI.get(kisi.get("tur"), kisi.get("tur")),
                    "Çalıştığı kaynaklar": ", ".join(atanan),
                    "Belge durumu": durum,
                }
            )
        st.dataframe(pd.DataFrame(satirlar), hide_index=True)

    st.markdown("**Robotlar ve makineler**")
    if not ks:
        st.info("Kaynak yok.")
    else:
        satirlar = [
            {
                "Kaynak Nr": k["kaynak_no"],
                "Mekanizasyon": MEKANIZASYON_ADI.get(k["mekanizasyon"], k["mekanizasyon"]),
                "Robot Adı": k.get("robot_adi") or "",
                "Kabin Nr": k.get("kabin_no") or "",
                "Kaynak Makine Adı": k.get("kaynak_makine_adi") or "",
                "Makine Nr": k.get("makine_no") or "",
                "Makine Job Nr": k.get("makine_job_no") or "",
                "Akım Modu Adı": k.get("akim_modu_adi") or "",
            }
            for k in ks
        ]
        st.dataframe(pd.DataFrame(satirlar), hide_index=True)
        manuel = sum(1 for k in ks if k["mekanizasyon"] == "elde_torclu")
        st.caption(f"Robotlu kaynak: {len(ks) - manuel} · Elde torçlu (manuel) kaynak: {manuel}")

    st.markdown("**WPS ve WPQR'lar**")
    if not wpsler:
        st.info("Bu projedeki kaynaklara henüz WPS bağlanmamış.")
    else:
        satirlar = []
        for wid in wpsler:
            wps = d["prosedur"][wid]
            wpqr = d["wpqr"].get(d["wpqr_of_wps"].get(wid))
            kullananlar = [
                f"{k['parca']}-{k['kaynak_no']}" for k in ks if d["wps_of_kaynak"].get(k["id"]) == wid
            ]
            satirlar.append(
                {
                    "WPS Nr": wps["numara"],
                    "Tür": wps["tur"],
                    "WPS durumu": wps["durum"],
                    "Dayanak WPQR": wpqr["numara"] if wpqr else "",
                    "WPQR durumu": wpqr["durum"] if wpqr else "",
                    "Kullanıldığı kaynaklar": ", ".join(kullananlar),
                }
            )
        st.dataframe(pd.DataFrame(satirlar), hide_index=True)


# ------------------------------------------------------------- personel
def sekme_personel(d):
    personel = sorted(d["personel"].values(), key=lambda p: p["ad_soyad"])
    if not personel:
        st.info("Henüz personel yok.")
        return
    aktif = [p for p in personel if p["aktif"]]
    durumlar = {
        p["id"]: personel_belge_durumu(d["belge_of_personel"].get(p["id"], [])) for p in personel
    }
    dolmus = sum(1 for p in aktif if durumlar[p["id"]][0] == "🔴 Süresi dolmuş")
    yaklasan = sum(1 for p in aktif if durumlar[p["id"]][0] == "🟡 30 gün içinde bitiyor")

    c = st.columns(6)
    c[0].metric("Aktif personel", len(aktif))
    c[1].metric("Kaynakçı", sum(1 for p in aktif if p["tur"] == "kaynakci"))
    c[2].metric("Robot operatörü/ayarcı", sum(1 for p in aktif if p["tur"] == "robot_operator_ayarci"))
    c[3].metric("İnspektör", sum(1 for p in aktif if p["tur"] == "inspektor"))
    c[4].metric("Belgesi dolmuş", dolmus)
    c[5].metric("Belgesi 30 gün içinde bitecek", yaklasan)

    sayilar = Counter(durumlar[p["id"]][0] for p in aktif)
    st.caption("Aktif personelin belge durumu")
    st.bar_chart(
        pd.DataFrame(
            {"Kişi": [sayilar.get(x, 0) for x in BELGE_SIRASI]}, index=list(BELGE_SIRASI)
        )
    )

    satirlar = []
    for p in personel:
        kaynak_idleri = d["kaynak_of_personel"].get(p["id"], [])
        projeler = {d["kaynak"][k]["proje_id"] for k in kaynak_idleri if k in d["kaynak"]}
        durum, bitis = durumlar[p["id"]]
        satirlar.append(
            {
                "Ad soyad": p["ad_soyad"],
                "Tür": TUR_ADI.get(p["tur"], p["tur"]),
                "Aktif": "Evet" if p["aktif"] else "Hayır",
                "Belge sayısı": len(d["belge_of_personel"].get(p["id"], [])),
                "En yakın bitiş": bitis,
                "Belge durumu": durum,
                "Proje": len(projeler),
                "Kaynak": len(kaynak_idleri),
            }
        )
    idx = satir_sec(pd.DataFrame(satirlar), "personel", "Ad soyad")
    if idx is None:
        st.info("Ayrıntıyı görmek için tablodan bir kişiye tıklayın.")
        return
    personel_detayi(d, personel[idx])


def personel_detayi(d, p):
    st.divider()
    st.subheader(p["ad_soyad"])
    st.caption(f"{TUR_ADI.get(p['tur'], p['tur'])} · {'Aktif' if p['aktif'] else 'Pasif'}")

    st.markdown("**Belgeler**")
    belgeler = d["belge_of_personel"].get(p["id"], [])
    if not belgeler:
        st.info("Bu personel için belge kaydı yok.")
    else:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Belge türü": b["belge_turu"],
                        "Kapsam": b["kapsam"],
                        "Veriliş": b["verilis_tarihi"],
                        "Geçerlilik": b["gecerlilik_tarihi"],
                        "Durum": belge_durumu(b["gecerlilik_tarihi"]),
                    }
                    for b in belgeler
                ]
            ),
            hide_index=True,
        )

    st.markdown("**Çalıştığı kaynaklar**")
    kaynak_idleri = d["kaynak_of_personel"].get(p["id"], [])
    if not kaynak_idleri:
        st.info("Bu personel henüz hiçbir kaynağa atanmamış.")
        return
    satirlar = []
    for kid in kaynak_idleri:
        k = d["kaynak"].get(kid)
        if not k:
            continue
        wps = d["prosedur"].get(d["wps_of_kaynak"].get(kid))
        satirlar.append(
            {
                "Proje / Kaynak": kaynak_etiketi(d, k),
                "Parça": k["parca"],
                "Mekanizasyon": MEKANIZASYON_ADI.get(k["mekanizasyon"], k["mekanizasyon"]),
                "WPS Nr": wps["numara"] if wps else "",
                "Robot / makine": makine_ozeti(k),
            }
        )
    st.dataframe(pd.DataFrame(satirlar), hide_index=True)


# ----------------------------------------------------------------- WPQR
def sekme_wpqr(d):
    liste = sorted(d["wpqr"].values(), key=lambda w: w["numara"])
    if not liste:
        st.info("Henüz WPQR yok.")
        return
    sayilar = Counter(w["durum"] for w in liste)
    wpsiz = sum(1 for w in liste if not d["wps_of_wpqr"].get(w["id"]))

    c = st.columns(5)
    c[0].metric("Toplam WPQR", len(liste))
    c[1].metric("Taslak", sayilar.get("Taslak", 0))
    c[2].metric("İncelemede", sayilar.get("İncelemede", 0))
    c[3].metric("Onaylandı", sayilar.get("Onaylandı", 0))
    c[4].metric("WPS'e dayanak olmayan", wpsiz)
    durum_grafigi("WPQR durum dağılımı", sayilar)

    satirlar = []
    for w in liste:
        wpsler = d["wps_of_wpqr"].get(w["id"], [])
        kaynak_sayisi = sum(len(d["kaynak_of_wps"].get(x, [])) for x in wpsler)
        satirlar.append(
            {
                "Numara": w["numara"],
                "Proses": w["proses"],
                "Malzeme grubu": d["malzeme"].get(w["malzeme_grubu_id"], ""),
                "Kalınlık (mm)": w["kalinlik_mm"],
                "Akım (A)": aralik(w.get("akim_min_a"), w.get("akim_max_a")),
                "Gerilim (V)": aralik(w.get("gerilim_min_v"), w.get("gerilim_max_v")),
                "Hız (mm/sn)": hiz_aralik(w.get("hiz_min_mm_dk"), w.get("hiz_max_mm_dk")),
                "Isı girdisi (kJ/mm)": aralik(
                    w.get("isi_girdisi_min_kj_mm"), w.get("isi_girdisi_max_kj_mm")
                ),
                "Tarih": w["tarih"],
                "Durum": w["durum"],
                "WPS sayısı": len(wpsler),
                "Kaynak sayısı": kaynak_sayisi,
            }
        )
    idx = satir_sec(pd.DataFrame(satirlar), "wpqr", "Numara")
    if idx is None:
        st.info("Ayrıntıyı görmek için tablodan bir WPQR'a tıklayın.")
        return
    wpqr_detayi(d, liste[idx])


def wpqr_detayi(d, w):
    st.divider()
    st.subheader(f"{w['numara']}")
    st.caption(f"Proses: {w['proses']} · Durum: {w['durum']} · Tarih: {w['tarih'] or '-'}")
    if w.get("sonuc_ozeti"):
        st.write(f"Sonuç özeti: {w['sonuc_ozeti']}")

    st.markdown("**Dayanak olduğu WPS'ler**")
    wpsler = d["wps_of_wpqr"].get(w["id"], [])
    if not wpsler:
        st.info("Bu WPQR henüz hiçbir WPS'in dayanağı değil.")
    else:
        satirlar = []
        for wid in wpsler:
            wps = d["prosedur"].get(wid)
            if not wps:
                continue
            satirlar.append(
                {
                    "WPS Nr": wps["numara"],
                    "Tür": wps["tur"],
                    "Durum": wps["durum"],
                    "Kullanıldığı kaynak sayısı": len(d["kaynak_of_wps"].get(wid, [])),
                }
            )
        st.dataframe(pd.DataFrame(satirlar), hide_index=True)

    st.markdown("**Bu WPQR'ın WPS'lerini kullanan kaynaklar**")
    kaynak_idleri = [k for x in wpsler for k in d["kaynak_of_wps"].get(x, [])]
    if not kaynak_idleri:
        st.info("Henüz kullanan kaynak yok.")
    else:
        satirlar = []
        for kid in kaynak_idleri:
            k = d["kaynak"].get(kid)
            if not k:
                continue
            satirlar.append(
                {
                    "Proje / Kaynak": kaynak_etiketi(d, k),
                    "Parça": k["parca"],
                    "WPS Nr": d["prosedur"][d["wps_of_kaynak"][kid]]["numara"],
                    "Robot / makine": makine_ozeti(k),
                }
            )
        st.dataframe(pd.DataFrame(satirlar), hide_index=True)

    st.markdown("**WPQR testleri**")
    testler = d["wpqr_testleri"].get(w["id"], [])
    if not testler:
        st.info("Bu WPQR için test kaydı yok.")
    else:
        st.dataframe(
            pd.DataFrame(
                [{"Test türü": t["test_turu"], "Sonuç": t["sonuc"]} for t in testler]
            ),
            hide_index=True,
        )


# ------------------------------------------------------------------ WPS
def sekme_wps(d):
    liste = sorted(d["prosedur"].values(), key=lambda p: p["numara"])
    if not liste:
        st.info("Henüz WPS / pWPS yok.")
        return
    sayilar = Counter(p["durum"] for p in liste)
    wpqrsiz = sum(1 for p in liste if p["id"] not in d["wpqr_of_wps"])
    kullanilmayan = sum(1 for p in liste if not d["kaynak_of_wps"].get(p["id"]))

    c = st.columns(5)
    c[0].metric("Toplam", len(liste))
    c[1].metric("pWPS", sum(1 for p in liste if p["tur"] == "pWPS"))
    c[2].metric("WPS", sum(1 for p in liste if p["tur"] == "WPS"))
    c[3].metric("Dayanak WPQR'ı yok", wpqrsiz)
    c[4].metric("Kaynakta kullanılmayan", kullanilmayan)
    if wpqrsiz:
        st.warning(f"🟡 {wpqrsiz} prosedürün dayanak WPQR'ı bağlanmamış.")
    durum_grafigi("WPS / pWPS durum dağılımı", sayilar)

    satirlar = []
    for p in liste:
        wpqr = d["wpqr"].get(d["wpqr_of_wps"].get(p["id"]))
        satirlar.append(
            {
                "Numara": p["numara"],
                "Tür": p["tur"],
                "Mekanizasyon": MEKANIZASYON_ADI.get(p["mekanizasyon"], p["mekanizasyon"]),
                "Malzeme grubu": d["malzeme"].get(p["malzeme_grubu_id"], ""),
                "Kalınlık (mm)": aralik(p["kalinlik_min_mm"], p["kalinlik_max_mm"]),
                "Akım (A)": aralik(p["akim_min_a"], p["akim_max_a"]),
                "Gerilim (V)": aralik(p["gerilim_min_v"], p["gerilim_max_v"]),
                "Hız (mm/sn)": hiz_aralik(p["hiz_min_mm_dk"], p["hiz_max_mm_dk"]),
                "Isı girdisi (kJ/mm)": aralik(
                    p.get("isi_girdisi_min_kj_mm"), p.get("isi_girdisi_max_kj_mm")
                ),
                "Dayanak WPQR": wpqr["numara"] if wpqr else "⚠️ yok",
                "Kaynak sayısı": len(d["kaynak_of_wps"].get(p["id"], [])),
                "Durum": p["durum"],
            }
        )
    idx = satir_sec(pd.DataFrame(satirlar), "wps", "Numara")
    if idx is None:
        st.info("Ayrıntıyı görmek için tablodan bir WPS'e tıklayın.")
        return
    wps_detayi(d, liste[idx])


def wps_detayi(d, p):
    st.divider()
    st.subheader(f"{p['numara']} ({p['tur']})")
    st.caption(
        f"{MEKANIZASYON_ADI.get(p['mekanizasyon'], p['mekanizasyon'])} · "
        f"Malzeme grubu: {d['malzeme'].get(p['malzeme_grubu_id'], '-')} · Durum: {p['durum']}"
    )

    wpqr = d["wpqr"].get(d["wpqr_of_wps"].get(p["id"]))
    st.markdown("**WPS aralıkları ve dayanak WPQR**")
    if wpqr is None:
        st.warning("Bu prosedürün dayanak WPQR'ı bağlanmamış.")

    def w_aralik(alt, ust, goster=aralik):
        return goster(wpqr.get(alt), wpqr.get(ust)) if wpqr else "—"

    kalinlik = ""
    if wpqr is not None and wpqr["kalinlik_mm"] is not None:
        kalinlik = f"{wpqr['kalinlik_mm']:g}"
    satirlar = [
        {
            "Parametre": "Akım (A)",
            "WPS aralığı": aralik(p["akim_min_a"], p["akim_max_a"]),
            "WPQR (test)": w_aralik("akim_min_a", "akim_max_a"),
        },
        {
            "Parametre": "Gerilim (V)",
            "WPS aralığı": aralik(p["gerilim_min_v"], p["gerilim_max_v"]),
            "WPQR (test)": w_aralik("gerilim_min_v", "gerilim_max_v"),
        },
        {
            "Parametre": "Hız (mm/sn)",
            "WPS aralığı": hiz_aralik(p["hiz_min_mm_dk"], p["hiz_max_mm_dk"]),
            "WPQR (test)": w_aralik("hiz_min_mm_dk", "hiz_max_mm_dk", hiz_aralik),
        },
        {
            "Parametre": "Isı girdisi (kJ/mm)",
            "WPS aralığı": aralik(p.get("isi_girdisi_min_kj_mm"), p.get("isi_girdisi_max_kj_mm")),
            "WPQR (test)": w_aralik("isi_girdisi_min_kj_mm", "isi_girdisi_max_kj_mm"),
        },
        {
            "Parametre": "Kalınlık (mm)",
            "WPS aralığı": aralik(p["kalinlik_min_mm"], p["kalinlik_max_mm"]),
            "WPQR (test)": kalinlik,
        },
    ]
    st.dataframe(pd.DataFrame(satirlar), hide_index=True)
    st.caption(
        f"Dayanak WPQR: {wpqr['numara'] if wpqr else '-'}. "
        "Karşılaştırmayı mühendis yapar; program uygunluk kararı vermez."
    )

    st.markdown("**Bu WPS'i kullanan kaynaklar**")
    kaynak_idleri = d["kaynak_of_wps"].get(p["id"], [])
    if not kaynak_idleri:
        st.info("Bu WPS henüz hiçbir kaynakta kullanılmıyor.")
        return
    satirlar = []
    for kid in kaynak_idleri:
        k = d["kaynak"].get(kid)
        if not k:
            continue
        kisiler = [
            d["personel"][i]["ad_soyad"]
            for i in d["personel_of_kaynak"].get(kid, [])
            if i in d["personel"]
        ]
        satirlar.append(
            {
                "Proje / Kaynak": kaynak_etiketi(d, k),
                "Parça": k["parca"],
                "Mekanizasyon": MEKANIZASYON_ADI.get(k["mekanizasyon"], k["mekanizasyon"]),
                "Robot / makine": makine_ozeti(k),
                "Personel": ", ".join(kisiler),
            }
        )
    st.dataframe(pd.DataFrame(satirlar), hide_index=True)
