# WPS-PWPS dökümanları sayfası

import pandas as pd
import streamlit as st

from ortak import MEKANIZASYON_ADI, harita, oku, sb, secim

TUR_SECENEKLERI = ["pWPS", "WPS"]


def aralik(alt, ust):
    if alt is None and ust is None:
        return ""
    sol = "?" if alt is None else f"{alt:g}"
    sag = "?" if ust is None else f"{ust:g}"
    return f"{sol} – {sag}"


def aralik_hatasi(ad, alt, ust):
    if alt is not None and ust is not None and alt > ust:
        return f"{ad}: alt değer, üst değerden büyük olamaz."
    return None


def k_paneli():
    """Isı girdisi formülündeki katsayı (k): değeri kullanıcı girer."""
    try:
        satir = (
            sb().table("ayar").select("*").eq("anahtar", "isi_girdisi_k").execute().data
        )
    except Exception:
        st.error("Isı girdisi ayarı okunamadı. Tablo izinlerini kontrol edin.")
        return
    k = satir[0]["deger"] if satir else None
    k_durum = satir[0]["durum"] if satir else None

    with st.expander("Isı girdisi hesabı ve katsayı (k) ayarı", expanded=k is None):
        st.caption(
            "Formül: Q = k × U × I × 60 / (v × 1000)  [kJ/mm]  "
            "(U: gerilim V, I: akım A, v: hız mm/dk). "
            "Alt değer: en düşük U ve I ile en yüksek v. "
            "Üst değer: en yüksek U ve I ile en düşük v."
        )
        if k is None:
            st.warning(
                "Katsayı (k) girilmemiş, bu yüzden WPS ısı girdisi hesaplanmıyor. "
                "Değeri kendi lisanslı standardınızdan girin; programda standart değeri yoktur."
            )
        else:
            st.info(f"Kullanılan katsayı: k = {k:g} (durum: {k_durum}).")
            if k_durum == "DEMO":
                st.warning("k değeri DEMO: bu yüzden hesaplanan ısı girdisi değerleri de DEMO'dur.")

        if st.session_state["kullanici"]["rol"] == "muhendis":
            with st.form("k_formu", clear_on_submit=True):
                yeni_k = st.number_input("Yeni k değeri", value=None, min_value=0.0, max_value=1.0)
                dogrulandi = st.checkbox("Bu değeri kendi standardımdan doğruladım")
                kaydet_k = st.form_submit_button("k değerini kaydet")
            if kaydet_k:
                if yeni_k is None:
                    st.error("Bir k değeri girin.")
                else:
                    try:
                        sb().table("ayar").upsert(
                            {
                                "anahtar": "isi_girdisi_k",
                                "deger": yeni_k,
                                "aciklama": "WPS ısı girdisi formülündeki katsayı (kullanıcı girer)",
                                "durum": "Doğrulandı" if dogrulandi else "DEMO",
                            },
                            on_conflict="anahtar",
                        ).execute()
                        st.success("k değeri kaydedildi, tüm WPS ısı girdileri yeniden hesaplandı.")
                    except Exception:
                        st.error("k değeri kaydedilemedi.")
        else:
            st.caption("k değerini yalnızca kaynak mühendisi değiştirebilir.")


def ekran():
    st.header("WPS-PWPS dökümanları")
    st.caption(
        "TEST/DEMO sürümü: gerçek standart değeri girmeyin. Aralıkları mühendis girer; "
        "program WPQR değerinden WPS aralığı hesaplamaz. Bir WPS tek WPQR'a dayanır. "
        "WPS ısı girdisi, girdiğiniz aralıklardan otomatik hesaplanır."
    )

    k_paneli()

    try:
        malzemeler = harita("malzeme_grubu", lambda s: f"{s['grup_kodu']} [{s['durum']}]")
        dolgular = harita(
            "dolgu_malzemesi",
            lambda s: f"{s['sinif']}" + (f", ⌀{s['cap_mm']} mm" if s["cap_mm"] is not None else ""),
        )
        gazlar = harita("koruma_gazi", lambda s: s["sinif"])
        wpqr_kayitlari = {w["id"]: w for w in oku("wpqr")}
    except Exception:
        st.error("Seçim listeleri okunamadı. Tablo izinlerini kontrol edin.")
        return
    wpqr_adlari = {i: w["numara"] for i, w in wpqr_kayitlari.items()}

    # ------------------------------------------------------ yeni prosedür
    st.subheader("Yeni prosedür")
    with st.form("yeni_prosedur", clear_on_submit=True):
        numara = st.text_input("Prosedür numarası (benzersiz)")
        tur = st.selectbox("Tür", TUR_SECENEKLERI)
        mek = st.selectbox(
            "Mekanizasyon",
            list(MEKANIZASYON_ADI.keys()),
            format_func=lambda x: MEKANIZASYON_ADI[x],
        )
        malzeme_id = secim("Malzeme grubu", malzemeler, "p_malzeme")
        dolgu_id = secim("Dolgu malzemesi", dolgular, "p_dolgu")
        gaz_id = secim("Koruyucu gaz", gazlar, "p_gaz")
        wpqr_id = secim("Dayanak WPQR (en fazla bir)", wpqr_adlari, "p_wpqr")

        st.markdown("**Aralıklar (alt – üst)**")
        s1, s2 = st.columns(2)
        kal_min = s1.number_input("Kalınlık alt (mm)", value=None, min_value=0.0)
        kal_max = s2.number_input("Kalınlık üst (mm)", value=None, min_value=0.0)
        a1, a2 = st.columns(2)
        akim_min = a1.number_input("Akım alt (A)", value=None, min_value=0.0)
        akim_max = a2.number_input("Akım üst (A)", value=None, min_value=0.0)
        g1, g2 = st.columns(2)
        ger_min = g1.number_input("Gerilim alt (V)", value=None, min_value=0.0)
        ger_max = g2.number_input("Gerilim üst (V)", value=None, min_value=0.0)
        h1, h2 = st.columns(2)
        hiz_min = h1.number_input("Hız alt (mm/dk)", value=None, min_value=0.0)
        hiz_max = h2.number_input("Hız üst (mm/dk)", value=None, min_value=0.0)
        kaydet = st.form_submit_button("Prosedürü kaydet")

    if kaydet:
        hatalar = [
            h
            for h in (
                aralik_hatasi("Kalınlık", kal_min, kal_max),
                aralik_hatasi("Akım", akim_min, akim_max),
                aralik_hatasi("Gerilim", ger_min, ger_max),
                aralik_hatasi("Hız", hiz_min, hiz_max),
            )
            if h
        ]
        if not numara.strip():
            st.error("Prosedür numarası zorunludur.")
        elif hatalar:
            for h in hatalar:
                st.error(h)
        else:
            try:
                yanit = (
                    sb()
                    .table("prosedur")
                    .insert(
                        {
                            "numara": numara.strip(),
                            "tur": tur,
                            "mekanizasyon": mek,
                            "malzeme_grubu_id": malzeme_id,
                            "dolgu_malzemesi_id": dolgu_id,
                            "koruma_gazi_id": gaz_id,
                            "kalinlik_min_mm": kal_min,
                            "kalinlik_max_mm": kal_max,
                            "akim_min_a": akim_min,
                            "akim_max_a": akim_max,
                            "gerilim_min_v": ger_min,
                            "gerilim_max_v": ger_max,
                            "hiz_min_mm_dk": hiz_min,
                            "hiz_max_mm_dk": hiz_max,
                        }
                    )
                    .execute()
                )
                yeni = yanit.data[0]
                st.success("Prosedür kaydedildi (durum: Taslak).")
                isi = aralik(yeni.get("isi_girdisi_min_kj_mm"), yeni.get("isi_girdisi_max_kj_mm"))
                if isi:
                    st.info(f"Hesaplanan ısı girdisi: {isi} kJ/mm")
                if wpqr_id is not None:
                    try:
                        sb().table("prosedur_wpqr").insert(
                            {"prosedur_id": yeni["id"], "wpqr_id": wpqr_id}
                        ).execute()
                        st.success("Dayanak WPQR bağlandı.")
                    except Exception:
                        st.error(
                            "Prosedür kaydedildi ama dayanak WPQR bağlanamadı. "
                            "Aşağıdaki bölümden tekrar deneyin."
                        )
            except Exception:
                st.error("Kaydedilemedi. Bu prosedür numarası zaten kullanılıyor olabilir.")

    # ------------------------------------------------------ dayanak WPQR
    try:
        prosedurler = oku("prosedur")
    except Exception:
        st.error("Prosedürler okunamadı. Tablo izinlerini kontrol edin.")
        return

    st.subheader("Dayanak WPQR'ı bağla veya değiştir")
    if not prosedurler or not wpqr_adlari:
        st.info("Bağlamak için en az bir prosedür ve bir WPQR gerekir.")
    else:
        prosedur_adlari = {p["id"]: f"{p['numara']} ({p['tur']})" for p in prosedurler}
        with st.form("bagla", clear_on_submit=True):
            bp = st.selectbox(
                "Prosedür",
                list(prosedur_adlari.keys()),
                format_func=lambda i: prosedur_adlari[i],
            )
            bw = st.selectbox(
                "Dayanak WPQR",
                list(wpqr_adlari.keys()),
                format_func=lambda i: wpqr_adlari[i],
            )
            bagla = st.form_submit_button("Bağla (varsa eskisini değiştirir)")
        if bagla:
            try:
                sb().table("prosedur_wpqr").delete().eq("prosedur_id", bp).execute()
                sb().table("prosedur_wpqr").insert(
                    {"prosedur_id": bp, "wpqr_id": bw}
                ).execute()
                st.success("Dayanak WPQR bağlandı.")
            except Exception:
                st.error("Bağlanamadı. Tablo izinlerini kontrol edin.")

    # ---------------------------------------------------------- liste
    st.subheader("Kayıtlı prosedürler")
    if not prosedurler:
        st.info("Henüz prosedür yok.")
        return
    try:
        prosedurler = oku("prosedur")
        baglar = {
            b["prosedur_id"]: b["wpqr_id"]
            for b in sb().table("prosedur_wpqr").select("*").execute().data
        }
    except Exception:
        st.error("Dayanak WPQR bağlantıları okunamadı.")
        baglar = {}

    satirlar = []
    for p in prosedurler:
        w = wpqr_kayitlari.get(baglar.get(p["id"]))
        satirlar.append(
            {
                "Numara": p["numara"],
                "Tür": p["tur"],
                "Mekanizasyon": MEKANIZASYON_ADI.get(p["mekanizasyon"], p["mekanizasyon"]),
                "Malzeme grubu": malzemeler.get(p["malzeme_grubu_id"], ""),
                "Kalınlık (mm)": aralik(p["kalinlik_min_mm"], p["kalinlik_max_mm"]),
                "Dolgu": dolgular.get(p["dolgu_malzemesi_id"], ""),
                "Gaz": gazlar.get(p["koruma_gazi_id"], ""),
                "Akım (A)": aralik(p["akim_min_a"], p["akim_max_a"]),
                "Gerilim (V)": aralik(p["gerilim_min_v"], p["gerilim_max_v"]),
                "Hız (mm/dk)": aralik(p["hiz_min_mm_dk"], p["hiz_max_mm_dk"]),
                "Isı girdisi (kJ/mm)": aralik(
                    p.get("isi_girdisi_min_kj_mm"), p.get("isi_girdisi_max_kj_mm")
                ),
                "Dayanak WPQR": w["numara"] if w else "",
                "WPQR akım (A)": aralik(w.get("akim_min_a"), w.get("akim_max_a")) if w else "",
                "WPQR gerilim (V)": aralik(w.get("gerilim_min_v"), w.get("gerilim_max_v")) if w else "",
                "WPQR hız (mm/dk)": aralik(w.get("hiz_min_mm_dk"), w.get("hiz_max_mm_dk")) if w else "",
                "WPQR ısı girdisi (kJ/mm)": aralik(
                    w.get("isi_girdisi_min_kj_mm"), w.get("isi_girdisi_max_kj_mm")
                ) if w else "",
                "Durum": p["durum"],
            }
        )
    st.dataframe(pd.DataFrame(satirlar), hide_index=True)
