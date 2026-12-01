# Proje Kaynak Haritası sayfası

import pandas as pd
import streamlit as st

from ortak import MEKANIZASYON_ADI, TUR_ADI, harita, oku, sb
from testdurum import test_nr_metni, testleri_yukle


def baglari_oku(tablo):
    return sb().table(tablo).select("*").execute().data


def baglari_guncelle(tablo, birlesim_id, alan, yeni, mevcut):
    """Bir kaynağın personel bağlarını, seçilen listeye göre ekler veya siler."""
    for i in set(mevcut) - set(yeni):
        sb().table(tablo).delete().eq("birlesim_id", birlesim_id).eq(alan, i).execute()
    for i in set(yeni) - set(mevcut):
        sb().table(tablo).insert({"birlesim_id": birlesim_id, alan: i}).execute()


def wps_ata(kaynak_id, prosedur_id):
    """Her kaynak tek WPS'e bağlıdır: eskisini siler, yenisini ekler."""
    sb().table("birlesim_prosedur").delete().eq("birlesim_id", kaynak_id).execute()
    if prosedur_id is not None:
        sb().table("birlesim_prosedur").insert(
            {"birlesim_id": kaynak_id, "prosedur_id": prosedur_id}
        ).execute()


def sira_anahtari(k):
    sayi = (k.get("kaynak_no") or "")[1:]
    return int(sayi) if sayi.isdigit() else 0


def ekran():
    st.header("Proje Kaynak Haritası")
    st.caption(
        "TEST/DEMO sürümü. Her kaynak (W1, W2, W3...) tek bir WPS'e bağlıdır; WPQR, "
        "o WPS'in dayanak WPQR'ından gelir. Bir parçada birden fazla kaynak olabilir. "
        "Test Nr yanındaki ışık: 🟢 OK, 🔴 NOK, 🟡 Yapılmadı."
    )
    rol = st.session_state["kullanici"]["rol"]
    yazabilir = rol in ("muhendis", "vekil")

    try:
        projeler = harita("proje", lambda s: f"{s['kod']} — {s['ad']}")
        prosedurler = oku("prosedur")
        personeller = harita(
            "personel", lambda s: f"{s['ad_soyad']} ({TUR_ADI.get(s['tur'], s['tur'])})"
        )
        wpqr_numaralari = harita("wpqr", lambda s: s["numara"])
        prosedur_wpqr = {
            b["prosedur_id"]: b["wpqr_id"] for b in baglari_oku("prosedur_wpqr")
        }
    except Exception:
        st.error("Veriler okunamadı. Tablo izinlerini kontrol edin.")
        return
    if not projeler:
        st.info("Önce Projeler sayfasından bir proje ekleyin.")
        return

    prosedur_numaralari = {p["id"]: p["numara"] for p in prosedurler}
    prosedur_etiketleri = {p["id"]: f"{p['numara']} ({p['tur']})" for p in prosedurler}

    pid = st.selectbox(
        "Proje seçin",
        list(projeler.keys()),
        format_func=lambda i: projeler[i],
        key="harita_proje",
    )

    def kaynaklari_oku():
        satirlar = (
            sb().table("birlesim").select("*").eq("proje_id", pid).order("id").execute().data
        )
        return sorted(satirlar, key=sira_anahtari)

    try:
        kaynaklar = kaynaklari_oku()
        wps_baglari = {b["birlesim_id"]: b["prosedur_id"] for b in baglari_oku("birlesim_prosedur")}
        per_baglari = baglari_oku("birlesim_personel")
    except Exception:
        st.error("Kaynaklar okunamadı. Tablo izinlerini kontrol edin.")
        return

    mesaj = st.container()

    # ---------------------------------------------------- yeni kaynak
    kaydet = False
    if yazabilir:
        with st.expander("Yeni kaynak ekle"):
            with st.form("yeni_kaynak", clear_on_submit=True):
                st.caption("Kaynak numarası (W1, W2...) otomatik verilir.")
                parca = st.text_input("Parça")
                tip = st.text_input("Birleşim tipi")
                kalinlik = st.number_input("Kalınlık (mm)", value=None, min_value=0.0)
                pozisyon = st.text_input("Pozisyon")
                mek = st.selectbox(
                    "Mekanizasyon seviyesi",
                    list(MEKANIZASYON_ADI.keys()),
                    format_func=lambda x: MEKANIZASYON_ADI[x],
                )
                kalite = st.text_input("Kalite seviyesi")
                yeni_wps = st.selectbox(
                    "WPS",
                    [None] + list(prosedur_etiketleri.keys()),
                    format_func=lambda i: "— seçilmedi —" if i is None else prosedur_etiketleri[i],
                )
                st.markdown("**Makine bilgileri**")
                job = st.text_input("Makine Job Nr")
                akim_modu = st.text_input("Akım modu adı")
                robot = st.text_input("Robot adı")
                kabin = st.text_input("Kabin Nr")
                makine_adi = st.text_input("Kaynak makine adı")
                makine_no = st.text_input("Makine Nr")
                yeni_per = st.multiselect(
                    "Çalışacak personel",
                    list(personeller.keys()),
                    format_func=lambda i: personeller[i],
                )
                kaydet = st.form_submit_button("Kaynağı kaydet")

    if kaydet:
        if not parca.strip():
            with mesaj:
                st.error("Parça adı zorunludur.")
        else:
            try:
                yanit = (
                    sb()
                    .table("birlesim")
                    .insert(
                        {
                            "proje_id": pid,
                            "parca": parca.strip(),
                            "birlesim_tipi": tip.strip() or None,
                            "kalinlik_mm": kalinlik,
                            "pozisyon": pozisyon.strip() or None,
                            "mekanizasyon": mek,
                            "kalite_seviyesi": kalite.strip() or None,
                            "makine_job_no": job.strip() or None,
                            "akim_modu_adi": akim_modu.strip() or None,
                            "robot_adi": robot.strip() or None,
                            "kabin_no": kabin.strip() or None,
                            "kaynak_makine_adi": makine_adi.strip() or None,
                            "makine_no": makine_no.strip() or None,
                        }
                    )
                    .execute()
                )
                yeni = yanit.data[0]
                with mesaj:
                    st.success(f"Kaynak kaydedildi: {yeni['kaynak_no']}")
                try:
                    wps_ata(yeni["id"], yeni_wps)
                    baglari_guncelle("birlesim_personel", yeni["id"], "personel_id", yeni_per, [])
                except Exception:
                    with mesaj:
                        st.error(
                            "Kaynak kaydedildi ama WPS veya personel bağlantısı kurulamadı. "
                            "Aşağıdaki düzenleme bölümünden tekrar deneyin."
                        )
            except Exception:
                with mesaj:
                    st.error("Kaydedilemedi.")

    # ---------------------------------------------------- kaynağı düzenle
    duzenle_kaydet = False
    if yazabilir and kaynaklar:
        with st.expander("Kaynağı düzenle"):
            etiketler = {k["id"]: f"{k['kaynak_no']} — {k['parca']}" for k in kaynaklar}
            kid = st.selectbox(
                "Kaynak seçin",
                list(etiketler.keys()),
                format_func=lambda i: etiketler[i],
                key="duzenle_sec",
            )
            k = next(x for x in kaynaklar if x["id"] == kid)
            mevcut_per = [x["personel_id"] for x in per_baglari if x["birlesim_id"] == kid]
            mek_listesi = list(MEKANIZASYON_ADI.keys())
            wps_secenekleri = [None] + list(prosedur_etiketleri.keys())
            mevcut_wps = wps_baglari.get(kid)
            with st.form(f"duzenle_{kid}"):
                e_parca = st.text_input("Parça", value=k["parca"] or "", key=f"e_parca_{kid}")
                e_tip = st.text_input("Birleşim tipi", value=k["birlesim_tipi"] or "", key=f"e_tip_{kid}")
                e_kalinlik = st.number_input(
                    "Kalınlık (mm)",
                    value=None if k["kalinlik_mm"] is None else float(k["kalinlik_mm"]),
                    min_value=0.0,
                    key=f"e_kal_{kid}",
                )
                e_poz = st.text_input("Pozisyon", value=k["pozisyon"] or "", key=f"e_poz_{kid}")
                e_mek = st.selectbox(
                    "Mekanizasyon seviyesi",
                    mek_listesi,
                    index=mek_listesi.index(k["mekanizasyon"]) if k["mekanizasyon"] in mek_listesi else 0,
                    format_func=lambda x: MEKANIZASYON_ADI[x],
                    key=f"e_mek_{kid}",
                )
                e_kalite = st.text_input("Kalite seviyesi", value=k["kalite_seviyesi"] or "", key=f"e_kalite_{kid}")
                e_wps = st.selectbox(
                    "WPS",
                    wps_secenekleri,
                    index=wps_secenekleri.index(mevcut_wps) if mevcut_wps in wps_secenekleri else 0,
                    format_func=lambda i: "— seçilmedi —" if i is None else prosedur_etiketleri[i],
                    key=f"e_wps_{kid}",
                )
                st.markdown("**Makine bilgileri**")
                e_job = st.text_input("Makine Job Nr", value=k["makine_job_no"] or "", key=f"e_job_{kid}")
                e_akim = st.text_input("Akım modu adı", value=k["akim_modu_adi"] or "", key=f"e_akim_{kid}")
                e_robot = st.text_input("Robot adı", value=k["robot_adi"] or "", key=f"e_robot_{kid}")
                e_kabin = st.text_input("Kabin Nr", value=k["kabin_no"] or "", key=f"e_kabin_{kid}")
                e_makine = st.text_input("Kaynak makine adı", value=k["kaynak_makine_adi"] or "", key=f"e_makine_{kid}")
                e_makine_no = st.text_input("Makine Nr", value=k["makine_no"] or "", key=f"e_mno_{kid}")
                e_per = st.multiselect(
                    "Çalışacak personel",
                    list(personeller.keys()),
                    default=[i for i in mevcut_per if i in personeller],
                    format_func=lambda i: personeller[i],
                    key=f"e_per_{kid}",
                )
                duzenle_kaydet = st.form_submit_button("Değişiklikleri kaydet")

    if duzenle_kaydet:
        if not e_parca.strip():
            with mesaj:
                st.error("Parça adı zorunludur.")
        else:
            try:
                sb().table("birlesim").update(
                    {
                        "parca": e_parca.strip(),
                        "birlesim_tipi": e_tip.strip() or None,
                        "kalinlik_mm": e_kalinlik,
                        "pozisyon": e_poz.strip() or None,
                        "mekanizasyon": e_mek,
                        "kalite_seviyesi": e_kalite.strip() or None,
                        "makine_job_no": e_job.strip() or None,
                        "akim_modu_adi": e_akim.strip() or None,
                        "robot_adi": e_robot.strip() or None,
                        "kabin_no": e_kabin.strip() or None,
                        "kaynak_makine_adi": e_makine.strip() or None,
                        "makine_no": e_makine_no.strip() or None,
                    }
                ).eq("id", kid).execute()
                wps_ata(kid, e_wps)
                baglari_guncelle("birlesim_personel", kid, "personel_id", e_per, mevcut_per)
                with mesaj:
                    st.success(f"{k['kaynak_no']} güncellendi.")
            except Exception:
                with mesaj:
                    st.error("Güncellenemedi. Tablo izinlerini kontrol edin.")
    elif not yazabilir:
        st.caption("Bu bölümde yalnızca görüntüleme yetkiniz var.")

    # ---------------------------------------------------------- harita
    try:
        kaynaklar = kaynaklari_oku()
        wps_baglari = {b["birlesim_id"]: b["prosedur_id"] for b in baglari_oku("birlesim_prosedur")}
        per_baglari = baglari_oku("birlesim_personel")
    except Exception:
        st.error("Kaynaklar okunamadı. Tablo izinlerini kontrol edin.")
        return

    st.subheader("Kaynak haritası")
    if not kaynaklar:
        st.metric("Bu projedeki kaynak sayısı", 0)
        st.info("Bu projede henüz kaynak yok.")
        return
    st.metric("Bu projedeki kaynak sayısı", len(kaynaklar))

    test_metinleri = {}
    try:
        testler_kaynak = {}
        for t in testleri_yukle([pid]):
            testler_kaynak.setdefault(t["kaynak_id"], []).append(t)
        test_metinleri = {kid: test_nr_metni(ts) for kid, ts in testler_kaynak.items()}
    except Exception:
        st.warning("Test bilgileri okunamadı.")

    harita_satirlari = []
    detay_satirlari = []
    for k in kaynaklar:
        wps_id = wps_baglari.get(k["id"])
        wpqr_id = prosedur_wpqr.get(wps_id)
        harita_satirlari.append(
            {
                "Kaynak Nr": k["kaynak_no"],
                "WPS Nr": prosedur_numaralari.get(wps_id, ""),
                "WPQR Nr": wpqr_numaralari.get(wpqr_id, ""),
                "Makine Job Nr": k["makine_job_no"] or "",
                "Akım Modu Adı": k["akim_modu_adi"] or "",
                "Robot Adı": k["robot_adi"] or "",
                "Kabin Nr": k["kabin_no"] or "",
                "Kaynak Makine Adı": k["kaynak_makine_adi"] or "",
                "Makine Nr": k["makine_no"] or "",
                "Test Nr": test_metinleri.get(k["id"], ""),
            }
        )
        per_ids = [x["personel_id"] for x in per_baglari if x["birlesim_id"] == k["id"]]
        detay_satirlari.append(
            {
                "Kaynak Nr": k["kaynak_no"],
                "Parça": k["parca"],
                "Birleşim tipi": k["birlesim_tipi"],
                "Kalınlık (mm)": k["kalinlik_mm"],
                "Pozisyon": k["pozisyon"],
                "Mekanizasyon": MEKANIZASYON_ADI.get(k["mekanizasyon"], k["mekanizasyon"]),
                "Kalite seviyesi": k["kalite_seviyesi"],
                "Personel": ", ".join(personeller.get(i, "?") for i in per_ids),
            }
        )
    st.dataframe(pd.DataFrame(harita_satirlari), hide_index=True)

    st.subheader("Kaynak ayrıntıları")
    st.dataframe(pd.DataFrame(detay_satirlari), hide_index=True)
