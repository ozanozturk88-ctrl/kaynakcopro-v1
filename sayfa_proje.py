# Projeler sayfası

import pandas as pd
import streamlit as st

from ortak import oku, sb
from testdurum import isik, ozet, ozet_metni, testleri_yukle


def ekran():
    st.header("Projeler")
    rol = st.session_state["kullanici"]["rol"]

    kaydet = False
    if rol in ("muhendis", "vekil"):
        st.subheader("Yeni proje")
        with st.form("yeni_proje", clear_on_submit=True):
            kod = st.text_input("Proje kodu (benzersiz)")
            ad = st.text_input("Proje adı")
            musteri = st.text_input("Müşteri")
            kaydet = st.form_submit_button("Kaydet")
    if kaydet:
        if not kod.strip() or not ad.strip():
            st.error("Proje kodu ve proje adı zorunludur.")
        else:
            try:
                sb().table("proje").insert(
                    {
                        "kod": kod.strip(),
                        "ad": ad.strip(),
                        "musteri": musteri.strip() or None,
                    }
                ).execute()
                st.success("Proje kaydedildi (durum: Taslak, faz: Faz 0).")
            except Exception:
                st.error("Kaydedilemedi. Bu proje kodu zaten kullanılıyor olabilir.")

    st.subheader("Kayıtlı projeler")
    try:
        veri = oku("proje")
    except Exception:
        st.error("Projeler okunamadı. Tablo izinlerini kontrol edin.")
        return
    if not veri:
        st.info("Henüz proje yok.")
        return

    try:
        testler = testleri_yukle([x["id"] for x in veri])
    except Exception:
        testler = []
    proje_testleri = {}
    for t in testler:
        proje_testleri.setdefault(t["proje_id"], []).append(t)

    satirlar = []
    for x in veri:
        o = ozet(proje_testleri.get(x["id"], []))
        satirlar.append(
            {
                "Proje kodu": x["kod"],
                "Proje adı": x["ad"],
                "Müşteri": x["musteri"],
                "Faz": x["faz"],
                "Durum": x["durum"],
                "Devreye alma testleri": isik(o),
                "Test özeti": ozet_metni(o),
                "Oluşturma zamanı": x["olusturma_zamani"],
            }
        )
    st.dataframe(pd.DataFrame(satirlar), hide_index=True)
