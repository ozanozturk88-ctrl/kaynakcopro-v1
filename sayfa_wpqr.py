# WPQR dökümanları sayfası

import pandas as pd
import streamlit as st

from ortak import harita, oku, sb, secim
from sayfa_prosedur import aralik, aralik_hatasi, hiz_aralik


def ekran():
    st.header("WPQR dökümanları")
    st.caption(
        "TEST/DEMO sürümü: gerçek standart değeri girmeyin. "
        "Test türü listesi standarttan gelecek; şimdilik serbest yazıdır. "
        "WPQR ısı girdisi elle girilir, program hesaplamaz."
    )

    try:
        malzemeler = harita("malzeme_grubu", lambda s: f"{s['grup_kodu']} [{s['durum']}]")
        dolgular = harita(
            "dolgu_malzemesi",
            lambda s: f"{s['sinif']}" + (f", ⌀{s['cap_mm']} mm" if s["cap_mm"] is not None else ""),
        )
        gazlar = harita("koruma_gazi", lambda s: s["sinif"])
    except Exception:
        st.error("Seçim listeleri okunamadı. Tablo izinlerini kontrol edin.")
        return

    st.subheader("Yeni WPQR")
    with st.form("yeni_wpqr", clear_on_submit=True):
        numara = st.text_input("WPQR numarası (benzersiz)")
        proses = st.text_input("Proses", value="135")
        malzeme_id = secim("Malzeme grubu", malzemeler, "w_malzeme")
        kalinlik = st.number_input("Kalınlık (mm)", value=None, min_value=0.0)
        dolgu_id = secim("Dolgu malzemesi", dolgular, "w_dolgu")
        gaz_id = secim("Koruyucu gaz", gazlar, "w_gaz")

        st.markdown("**Test sırasında kullanılan değerler (alt – üst)**")
        a1, a2 = st.columns(2)
        akim_min = a1.number_input("Akım alt (A)", value=None, min_value=0.0)
        akim_max = a2.number_input("Akım üst (A)", value=None, min_value=0.0)
        g1, g2 = st.columns(2)
        ger_min = g1.number_input("Gerilim alt (V)", value=None, min_value=0.0)
        ger_max = g2.number_input("Gerilim üst (V)", value=None, min_value=0.0)
        h1, h2 = st.columns(2)
        hiz_min = h1.number_input("Hız alt (mm/sn)", value=None, min_value=0.0)
        hiz_max = h2.number_input("Hız üst (mm/sn)", value=None, min_value=0.0)
        i1, i2 = st.columns(2)
        isi_min = i1.number_input("Isı girdisi alt (kJ/mm), elle", value=None, min_value=0.0)
        isi_max = i2.number_input("Isı girdisi üst (kJ/mm), elle", value=None, min_value=0.0)

        tarih = st.date_input("Tarih", value=None, format="DD.MM.YYYY")
        ozet = st.text_area("Sonuç özeti")
        kaydet = st.form_submit_button("WPQR'ı kaydet")
    if kaydet:
        hatalar = [
            h
            for h in (
                aralik_hatasi("Akım", akim_min, akim_max),
                aralik_hatasi("Gerilim", ger_min, ger_max),
                aralik_hatasi("Hız", hiz_min, hiz_max),
                aralik_hatasi("Isı girdisi", isi_min, isi_max),
            )
            if h
        ]
        if not numara.strip():
            st.error("WPQR numarası zorunludur.")
        elif hatalar:
            for h in hatalar:
                st.error(h)
        else:
            try:
                sb().table("wpqr").insert(
                    {
                        "numara": numara.strip(),
                        "proses": proses.strip() or "135",
                        "malzeme_grubu_id": malzeme_id,
                        "kalinlik_mm": kalinlik,
                        "dolgu_malzemesi_id": dolgu_id,
                        "koruma_gazi_id": gaz_id,
                        "akim_min_a": akim_min,
                        "akim_max_a": akim_max,
                        "gerilim_min_v": ger_min,
                        "gerilim_max_v": ger_max,
                        "hiz_min_mm_dk": None if hiz_min is None else round(hiz_min * 60, 2),
                        "hiz_max_mm_dk": None if hiz_max is None else round(hiz_max * 60, 2),
                        "isi_girdisi_min_kj_mm": isi_min,
                        "isi_girdisi_max_kj_mm": isi_max,
                        "tarih": tarih.isoformat() if tarih else None,
                        "sonuc_ozeti": ozet.strip() or None,
                    }
                ).execute()
                st.success("WPQR kaydedildi (durum: Taslak).")
            except Exception:
                st.error("Kaydedilemedi. Bu WPQR numarası zaten kullanılıyor olabilir.")

    st.subheader("Kayıtlı WPQR'lar")
    try:
        wpqrlar = oku("wpqr")
    except Exception:
        st.error("WPQR kayıtları okunamadı. Tablo izinlerini kontrol edin.")
        return
    if not wpqrlar:
        st.info("Henüz WPQR yok.")
        return

    satirlar = []
    for w in wpqrlar:
        satirlar.append(
            {
                "Numara": w["numara"],
                "Proses": w["proses"],
                "Malzeme grubu": malzemeler.get(w["malzeme_grubu_id"], ""),
                "Kalınlık (mm)": w["kalinlik_mm"],
                "Dolgu": dolgular.get(w["dolgu_malzemesi_id"], ""),
                "Gaz": gazlar.get(w["koruma_gazi_id"], ""),
                "Akım (A)": aralik(w.get("akim_min_a"), w.get("akim_max_a")),
                "Gerilim (V)": aralik(w.get("gerilim_min_v"), w.get("gerilim_max_v")),
                "Hız (mm/sn)": hiz_aralik(w.get("hiz_min_mm_dk"), w.get("hiz_max_mm_dk")),
                "Isı girdisi (kJ/mm)": aralik(
                    w.get("isi_girdisi_min_kj_mm"), w.get("isi_girdisi_max_kj_mm")
                ),
                "Tarih": w["tarih"],
                "Sonuç özeti": w["sonuc_ozeti"],
                "Durum": w["durum"],
            }
        )
    st.dataframe(pd.DataFrame(satirlar), hide_index=True)

    st.subheader("Testler")
    numaralar = {w["id"]: w["numara"] for w in wpqrlar}
    wid = st.selectbox(
        "WPQR seçin",
        list(numaralar.keys()),
        format_func=lambda i: numaralar[i],
        key="test_wpqr",
    )
    with st.form("yeni_test", clear_on_submit=True):
        test_turu = st.text_input("Test türü")
        sonuc = st.text_input("Sonuç")
        test_kaydet = st.form_submit_button("Testi kaydet")
    if test_kaydet:
        if not test_turu.strip():
            st.error("Test türü zorunludur.")
        else:
            try:
                sb().table("wpqr_test").insert(
                    {
                        "wpqr_id": wid,
                        "test_turu": test_turu.strip(),
                        "sonuc": sonuc.strip() or None,
                    }
                ).execute()
                st.success("Test kaydedildi.")
            except Exception:
                st.error("Test kaydedilemedi.")

    try:
        testler = (
            sb().table("wpqr_test").select("*").eq("wpqr_id", wid).order("id").execute().data
        )
    except Exception:
        st.error("Testler okunamadı. Tablo izinlerini kontrol edin.")
        return
    if not testler:
        st.info("Bu WPQR için test kaydı yok.")
        return
    tdf = pd.DataFrame(testler)[["test_turu", "sonuc"]]
    tdf.columns = ["Test türü", "Sonuç"]
    st.dataframe(tdf, hide_index=True)
