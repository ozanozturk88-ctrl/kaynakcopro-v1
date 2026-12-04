# Proje Kaynak Haritası sayfası

import pandas as pd
import streamlit as st

from ortak import MEKANIZASYON_ADI, TUR_ADI, harita, oku, sb
from testdurum import isik, ozet, ozet_metni, test_nr_metni, testleri_yukle


def hata_metni(e):
    return getattr(e, "message", None) or str(e)


def bildir(tur, metin):
    """Mesajı saklayıp sayfayı yeniler; böylece tablolar güncel görünür."""
    st.session_state["harita_mesaj"] = (tur, metin)
    st.rerun()


def baglari_oku(tablo):
    return sb().table(tablo).select("*").execute().data


def sira_anahtari(k):
    sayi = (k.get("kaynak_no") or "")[1:]
    return int(sayi) if sayi.isdigit() else 0


def ekran():
    st.header("Proje Kaynak Haritası")
    st.caption(
        "TEST/DEMO sürümü. Sıra: proje → üst kaynaklı komponent → alt kaynaklı grup → kaynaklar. "
        "Kaynakları tikleyerek tek seferde birden çok kaynağa aynı bilgiyi girebilirsiniz. "
        "Her kaynak tek bir WPS'e bağlıdır; WPQR, o WPS'in dayanak WPQR'ından gelir. "
        "Test Nr yanındaki ışık: 🟢 OK, 🔴 NOK, 🟡 Yapılmadı."
    )
    rol = st.session_state["kullanici"]["rol"]
    yazabilir = rol in ("muhendis", "vekil")

    mesaj = st.container()
    if "harita_mesaj" in st.session_state:
        tur, metin = st.session_state.pop("harita_mesaj")
        with mesaj:
            getattr(st, tur)(metin)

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

    try:
        ustler = sorted(
            sb().table("ust_komponent").select("*").eq("proje_id", pid).execute().data,
            key=lambda u: u["no"],
        )
        altlar = []
        if ustler:
            altlar = (
                sb()
                .table("alt_komponent")
                .select("*")
                .in_("ust_komponent_id", [u["id"] for u in ustler])
                .execute()
                .data
            )
        kaynaklar = sorted(
            sb().table("birlesim").select("*").eq("proje_id", pid).execute().data,
            key=sira_anahtari,
        )
        wps_baglari = {b["birlesim_id"]: b["prosedur_id"] for b in baglari_oku("birlesim_prosedur")}
        per_baglari = baglari_oku("birlesim_personel")
    except Exception:
        st.error("Proje yapısı ve kaynaklar okunamadı. Tablo izinlerini kontrol edin.")
        return

    try:
        testler_kaynak = {}
        for t in testleri_yukle([pid]):
            testler_kaynak.setdefault(t["kaynak_id"], []).append(t)
    except Exception:
        testler_kaynak = {}
        st.warning("Test bilgileri okunamadı.")

    ust_adlari = {u["id"]: u["ad"] for u in ustler}
    alt_ust = {x["id"]: x["ust_komponent_id"] for x in altlar}
    alt_adlari = {x["id"]: x["ad"] for x in altlar}

    def alt_etiketi(x):
        return f"{x['no']}-{x['ad']}-{x['kod']}"

    grup_etiketleri = {
        x["id"]: f"{ust_adlari[x['ust_komponent_id']]} › {alt_etiketi(x)}"
        for x in sorted(altlar, key=lambda x: (x["ust_komponent_id"], x["no"]))
    }
    grupsuz = [k for k in kaynaklar if k.get("alt_komponent_id") is None]

    ust_secenekleri = [u["id"] for u in ustler] + ([0] if grupsuz else [])
    if not ust_secenekleri:
        st.info(
            "Bu projede henüz üst kaynaklı komponent yok. Projeler sayfasındaki "
            "'Proje yapısı' bölümünden üst komponenti ve alt grupları tanımlayın."
        )
        return
    ust_etiketleri = {u["id"]: f"{u['no']}. {u['ad']} — {u['kod']}" for u in ustler}
    ust_etiketleri[0] = "Grupsuz kaynaklar (eski kayıtlar)"
    uid = st.selectbox(
        "Üst kaynaklı komponent",
        ust_secenekleri,
        format_func=lambda i: ust_etiketleri[i],
        key=f"h_ust_{pid}",
    )

    def personel_metni(k):
        ids = [x["personel_id"] for x in per_baglari if x["birlesim_id"] == k["id"]]
        return ", ".join(personeller.get(i, "?") for i in ids)

    def harita_satirlari(ks, grup_sutunu=False):
        satirlar = []
        for k in ks:
            wps_id = wps_baglari.get(k["id"])
            wpqr_id = prosedur_wpqr.get(wps_id)
            satir = {}
            if grup_sutunu:
                satir["Alt grup"] = alt_adlari.get(k.get("alt_komponent_id"), "")
            satir.update(
                {
                    "Kaynak Nr": k["kaynak_no"],
                    "WPS Nr": prosedur_numaralari.get(wps_id, ""),
                    "WPQR Nr": wpqr_numaralari.get(wpqr_id, ""),
                    "Makine Job Nr": k["makine_job_no"] or "",
                    "Akım Modu Adı": k["akim_modu_adi"] or "",
                    "Robot (marka-model)": k["robot_adi"] or "",
                    "Kabin Nr": k["kabin_no"] or "",
                    "Kaynak Makinesi (marka-model)": k["kaynak_makine_adi"] or "",
                    "Seri / Makine Nr": k["makine_no"] or "",
                    "Test Nr": test_nr_metni(testler_kaynak.get(k["id"], [])),
                }
            )
            satirlar.append(satir)
        return satirlar

    # ----------------------------------------------- alt gruplar ve seçim
    g = None
    gid = None
    if uid != 0:
        bu_altlar = sorted(
            [x for x in altlar if x["ust_komponent_id"] == uid], key=lambda x: x["no"]
        )
        if not bu_altlar:
            st.info("Bu üst komponentin alt grubu yok. Projeler sayfasından alt grup ekleyin.")
            return
        kaynak_of_alt = {}
        for k in kaynaklar:
            kaynak_of_alt.setdefault(k.get("alt_komponent_id"), []).append(k)
        satirlar = []
        for x in bu_altlar:
            ks = kaynak_of_alt.get(x["id"], [])
            o = ozet([t for k in ks for t in testler_kaynak.get(k["id"], [])])
            satirlar.append(
                {
                    "No": x["no"],
                    "Alt grup": x["ad"],
                    "Kod": x["kod"],
                    "Kaynak sayısı": len(ks),
                    "Test durumu": isik(o),
                    "Test özeti": ozet_metni(o),
                }
            )
        st.subheader("Alt kaynaklı gruplar")
        st.dataframe(pd.DataFrame(satirlar), hide_index=True)

        gid = st.selectbox(
            "Alt kaynaklı grup seçin",
            [x["id"] for x in bu_altlar],
            format_func=lambda i: alt_etiketi(next(x for x in bu_altlar if x["id"] == i)),
            key=f"h_alt_{uid}",
        )
        g = next(x for x in bu_altlar if x["id"] == gid)
        hedef = kaynak_of_alt.get(gid, [])
        baslik = alt_etiketi(g)
        anahtar = str(gid)
    else:
        hedef = grupsuz
        baslik = "Grupsuz kaynaklar"
        anahtar = "grupsuz"
        st.info(
            "Bu kaynaklar eski kayıtlardır ve henüz bir alt gruba bağlı değil. Kaynakları seçip "
            "'Alt grup (taşı)' alanından bir alt grup atayın."
        )

    # ------------------------------------------- kaynak sayısını belirle
    if yazabilir and g is not None:
        st.subheader(f"Kaynak sayısı — {baslik}")
        s1, s2 = st.columns([2, 1])
        yeni_sayi = s1.number_input(
            "Bu alt grupta kaç adet kaynak var?",
            min_value=0,
            max_value=500,
            value=len(hedef),
            step=1,
            key=f"h_say_{gid}",
        )
        s2.write("")
        uygula = s2.button("Kaynak sayısını uygula", key=f"h_say_btn_{gid}")
        if uygula:
            eksik = int(yeni_sayi) - len(hedef)
            if eksik > 0:
                sonuc = None
                try:
                    baslangic = max([sira_anahtari(k) for k in kaynaklar], default=0) + 1
                    son_ici = max([k.get("grup_ici_no") or 0 for k in hedef], default=0)
                    sb().table("birlesim").insert(
                        [
                            {
                                "proje_id": pid,
                                "alt_komponent_id": gid,
                                "parca": g["ad"],
                                "grup_ici_no": son_ici + i + 1,
                                "kaynak_no": f"W{baslangic + i}",
                            }
                            for i in range(eksik)
                        ]
                    ).execute()
                    sonuc = ("success", f"{eksik} kaynak eklendi. Şimdi seçip bilgilerini girin.")
                except Exception as e:
                    st.error(f"Kaynaklar oluşturulamadı: {hata_metni(e)}")
                if sonuc:
                    bildir(*sonuc)
            elif eksik < 0:
                st.warning(
                    "Girilen sayı mevcut kaynak sayısından küçük. Kaynak silme bu ekrandan yapılmaz."
                )
            else:
                st.info("Kaynak sayısı zaten bu kadar.")

    # ---------------------------------------- kaynakları seç ve toplu gir
    st.subheader(f"Kaynaklar — {baslik}")
    secili_idler = []
    if not hedef:
        st.info("Bu grupta henüz kaynak yok." + (" Yukarıdan kaynak sayısını girin." if yazabilir else ""))
    else:
        secim_satirlari = [
            {
                "Sıra": k.get("grup_ici_no") or i,
                "Kaynak Nr": k["kaynak_no"],
                "Yöntem": k.get("kaynak_yontemi") or "",
                "Mekanizasyon": MEKANIZASYON_ADI.get(k["mekanizasyon"], "") if k["mekanizasyon"] else "",
                "Birleşim tipi": k["birlesim_tipi"] or "",
                "Kalınlık (mm)": k["kalinlik_mm"],
                "Malzeme cinsi": k.get("malzeme_cinsi") or "",
                "Personel": personel_metni(k),
            }
            for i, k in enumerate(hedef, start=1)
        ]
        df = pd.DataFrame(secim_satirlari)
        if yazabilir:
            tum = st.checkbox("Tümünü seç", key=f"h_tum_{anahtar}")
            df.insert(0, "Seç", bool(tum))
            duzenlenen = st.data_editor(
                df,
                hide_index=True,
                disabled=[c for c in df.columns if c != "Seç"],
                column_config={"Seç": st.column_config.CheckboxColumn("Seç")},
                key=f"h_editor_{anahtar}_{int(tum)}",
            )
            secili_idler = [
                hedef[i]["id"] for i, s in enumerate(duzenlenen["Seç"].tolist()) if s
            ]
        else:
            st.dataframe(df, hide_index=True)
            st.caption("Bu bölümde yalnızca görüntüleme yetkiniz var.")

    toplu_kaydet = False
    if yazabilir and hedef:
        st.markdown(
            f"**Seçili {len(secili_idler)} kaynağa toplu bilgi girişi** "
            "(boş bırakılan alanlar değişmez; dolu alanlar seçili tüm kaynaklara yazılır)"
        )
        with st.form(f"h_toplu_{anahtar}", clear_on_submit=True):
            a1, a2 = st.columns(2)
            yontem = a1.text_input("Kaynak yöntemi (proses, örnek: 135)", key=f"tb_yontem_{anahtar}")
            mek = a2.selectbox(
                "Mekanizasyon",
                [None] + list(MEKANIZASYON_ADI.keys()),
                format_func=lambda x: "— değiştirme —" if x is None else MEKANIZASYON_ADI[x],
                key=f"tb_mek_{anahtar}",
            )
            b1, b2, b3 = st.columns(3)
            tip = b1.text_input("Birleşim tipi", key=f"tb_tip_{anahtar}")
            kalinlik = b2.number_input("Malzeme kalınlığı (mm)", value=None, min_value=0.0, key=f"tb_kal_{anahtar}")
            malzeme = b3.text_input("Malzeme cinsi", key=f"tb_malz_{anahtar}")
            c1, c2 = st.columns(2)
            robot = c1.text_input("Kaynak robotu marka-modeli", key=f"tb_robot_{anahtar}")
            makine = c2.text_input("Kaynak makinesi marka-modeli", key=f"tb_makine_{anahtar}")
            d1, d2 = st.columns(2)
            seri = d1.text_input("Seri no", key=f"tb_seri_{anahtar}")
            kabin = d2.text_input("Kabin no", key=f"tb_kabin_{anahtar}")
            wps = st.selectbox(
                "WPS",
                [None] + list(prosedur_etiketleri.keys()),
                format_func=lambda i: "— değiştirme —" if i is None else prosedur_etiketleri[i],
                key=f"tb_wps_{anahtar}",
            )
            personel = st.multiselect(
                "Kaynakçı / kaynak ayarcısı (boş bırakırsanız değişmez, doluysa seçili kaynakların personeli bununla değişir)",
                list(personeller.keys()),
                format_func=lambda i: personeller[i],
                key=f"tb_per_{anahtar}",
            )
            st.markdown("Ek alanlar (isteğe bağlı)")
            e1, e2, e3, e4 = st.columns(4)
            job = e1.text_input("Makine Job Nr", key=f"tb_job_{anahtar}")
            akim = e2.text_input("Akım modu adı", key=f"tb_akim_{anahtar}")
            pozisyon = e3.text_input("Pozisyon", key=f"tb_poz_{anahtar}")
            kalite = e4.text_input("Kalite seviyesi", key=f"tb_kalite_{anahtar}")
            tasi = st.selectbox(
                "Alt grup (taşı)",
                [None] + list(grup_etiketleri.keys()),
                format_func=lambda i: "— değiştirme —" if i is None else grup_etiketleri[i],
                key=f"tb_tasi_{anahtar}",
            )
            toplu_kaydet = st.form_submit_button("Seçili kaynaklara uygula")

    if toplu_kaydet:
        if not secili_idler:
            st.error("Önce tablodan en az bir kaynak seçin (Seç sütunu veya Tümünü seç).")
        else:
            degisiklik = {}
            for alan, deger in (
                ("kaynak_yontemi", yontem),
                ("birlesim_tipi", tip),
                ("malzeme_cinsi", malzeme),
                ("robot_adi", robot),
                ("kaynak_makine_adi", makine),
                ("makine_no", seri),
                ("kabin_no", kabin),
                ("makine_job_no", job),
                ("akim_modu_adi", akim),
                ("pozisyon", pozisyon),
                ("kalite_seviyesi", kalite),
            ):
                if deger.strip():
                    degisiklik[alan] = deger.strip()
            if kalinlik is not None:
                degisiklik["kalinlik_mm"] = kalinlik
            if mek:
                degisiklik["mekanizasyon"] = mek
            if tasi:
                degisiklik["alt_komponent_id"] = tasi
                degisiklik["parca"] = alt_adlari[tasi]
                degisiklik["grup_ici_no"] = None
            if not degisiklik and wps is None and not personel:
                st.error("Hiçbir alan doldurulmadı.")
            else:
                sonuc = None
                try:
                    if degisiklik:
                        sb().table("birlesim").update(degisiklik).in_("id", secili_idler).execute()
                    if wps is not None:
                        sb().table("birlesim_prosedur").delete().in_("birlesim_id", secili_idler).execute()
                        sb().table("birlesim_prosedur").insert(
                            [{"birlesim_id": i, "prosedur_id": wps} for i in secili_idler]
                        ).execute()
                    if personel:
                        sb().table("birlesim_personel").delete().in_("birlesim_id", secili_idler).execute()
                        sb().table("birlesim_personel").insert(
                            [
                                {"birlesim_id": i, "personel_id": p}
                                for i in secili_idler
                                for p in personel
                            ]
                        ).execute()
                    sonuc = ("success", f"{len(secili_idler)} kaynağa bilgi uygulandı.")
                except Exception as e:
                    st.error(f"Uygulanamadı: {hata_metni(e)}")
                if sonuc:
                    bildir(*sonuc)

    # ---------------------------------------------------------- harita
    st.subheader(f"Kaynak haritası — {baslik}")
    st.metric("Kaynak sayısı", len(hedef))
    if hedef:
        st.dataframe(pd.DataFrame(harita_satirlari(hedef)), hide_index=True)

    if uid != 0:
        tum_kaynaklar = sorted(
            [k for k in kaynaklar if alt_ust.get(k.get("alt_komponent_id")) == uid],
            key=sira_anahtari,
        )
        with st.expander(f"Üst komponentin tüm kaynak haritası ({len(tum_kaynaklar)} kaynak)"):
            if tum_kaynaklar:
                st.dataframe(
                    pd.DataFrame(harita_satirlari(tum_kaynaklar, grup_sutunu=True)),
                    hide_index=True,
                )
            else:
                st.info("Bu üst komponentte henüz kaynak yok.")
