# Testler (Tahribatlı-Tahribatsız) sayfası

from datetime import date

import pandas as pd
import streamlit as st

from ortak import harita, sb

DAYANAK_ADI = {
    "standart": "Standart",
    "musteri": "Müşteri isteği",
    "firma_prosedur": "Firma prosedürü",
}
SONUC_ISARETI = {"OK": "🟢 OK", "NOK": "🔴 NOK", "Yapılmadı": "🟡 Yapılmadı"}
SONUC_LISTESI = ["OK", "NOK", "Yapılmadı"]


def hata_metni(e):
    return getattr(e, "message", None) or str(e)


def sira_anahtari(k):
    sayi = (k.get("kaynak_no") or "")[1:]
    return int(sayi) if sayi.isdigit() else 0


def ekran():
    st.header("Testler (Tahribatlı-Tahribatsız)")
    st.caption(
        "TEST/DEMO sürümü. Test yöntemi listesi şimdilik DEMO'dur, gerçek liste standarttan gelecek. "
        "Test planını mühendis, vekil ve inspektör tanımlar; sonucu inspektör girer ve onaya sunar; "
        "onayı mühendis veya TAM yetkili vekil verir."
    )
    rol = st.session_state["kullanici"]["rol"]

    try:
        projeler = harita("proje", lambda s: f"{s['kod']} — {s['ad']}")
        yontemler = harita("test_yontemi", lambda s: s["kod"])
        kullanicilar = harita("kullanici", lambda s: s["ad_soyad"])
    except Exception:
        st.error("Veriler okunamadı. Tablo izinlerini kontrol edin.")
        return
    if not projeler:
        st.info("Önce Projeler sayfasından bir proje ekleyin.")
        return

    bekleyen_paneli(rol, projeler, yontemler, kullanicilar)

    sekme1, sekme2, sekme3 = st.tabs(
        [
            "1. Yeni proje devreye alma testleri",
            "2. Seri üretim test planı",
            "3. Yıllık kaynak test planı",
        ]
    )
    with sekme1:
        devreye_alma(projeler, yontemler, kullanicilar, rol)
    with sekme2:
        seri_plani(projeler, yontemler, rol)
    with sekme3:
        yillik_plan(yontemler, rol)


# ------------------------------------------------- bekleyen testler uyarısı
def bekleyen_paneli(rol, projeler, yontemler, kullanicilar):
    try:
        planlar = (
            sb().table("test_plani").select("*").eq("plan_turu", "devreye_alma").execute().data
        )
        if not planlar:
            return
        sonuclar = {
            s["plan_id"]: s
            for s in sb()
            .table("test_sonucu")
            .select("*")
            .in_("plan_id", [p["id"] for p in planlar])
            .execute()
            .data
        }
        kaynaklar = {k["id"]: k for k in sb().table("birlesim").select("*").execute().data}
    except Exception:
        return

    bekleyen = [p for p in planlar if sonuclar.get(p["id"], {}).get("sonuc") == "Yapılmadı"]
    onay_bekleyen = [
        p
        for p in planlar
        if sonuclar.get(p["id"], {}).get("sonuc") in ("OK", "NOK")
        and sonuclar[p["id"]]["durum"] == "İncelemede"
    ]

    if rol == "inspektor":
        if not bekleyen:
            st.success("✅ Yapılmayı bekleyen test yok.")
        else:
            st.warning(f"⚠️ Yapılmayı bekleyen {len(bekleyen)} test var.")
            with st.expander("Bekleyen testleri göster", expanded=True):
                satirlar = []
                for p in bekleyen:
                    s = sonuclar[p["id"]]
                    k = kaynaklar.get(p["kaynak_id"], {})
                    satirlar.append(
                        {
                            "Proje": projeler.get(p["proje_id"], "?"),
                            "Kaynak Nr": k.get("kaynak_no", "?"),
                            "Parça": k.get("parca", ""),
                            "Yöntem": yontemler.get(p["yontem_id"], "?"),
                            "Test Nr": s["test_no"],
                            "Kaynak": "Devreye alma",
                            "İsteyen": kullanicilar.get(p["olusturan_id"], ""),
                            "İstenme tarihi": (p["olusturma_zamani"] or "")[:10],
                            "Dayanak": DAYANAK_ADI.get(p["dayanak"], p["dayanak"]),
                        }
                    )
                st.dataframe(pd.DataFrame(satirlar), hide_index=True)
                st.caption(
                    "Yıllık plan ve seri üretim kaynaklı bekleyen testler, seriye devir adımı "
                    "eklendiğinde burada da görünecek."
                )
    else:
        if onay_bekleyen:
            st.warning(f"⚠️ Onayınızı bekleyen {len(onay_bekleyen)} test sonucu var.")
        if bekleyen:
            st.info(f"{len(bekleyen)} test inspektörün sonucunu bekliyor.")


# ------------------------------------------------ 1. devreye alma testleri
def devreye_alma(projeler, yontemler, kullanicilar, rol):
    pid = st.selectbox(
        "Proje seçin",
        list(projeler.keys()),
        format_func=lambda i: projeler[i],
        key="t_proje",
    )
    mesaj = st.container()

    def planlari_oku():
        return (
            sb()
            .table("test_plani")
            .select("*")
            .eq("plan_turu", "devreye_alma")
            .eq("proje_id", pid)
            .order("id")
            .execute()
            .data
        )

    def sonuclari_oku(planlar):
        if not planlar:
            return {}
        return {
            s["plan_id"]: s
            for s in sb()
            .table("test_sonucu")
            .select("*")
            .in_("plan_id", [p["id"] for p in planlar])
            .execute()
            .data
        }

    try:
        kaynaklar = sorted(
            sb().table("birlesim").select("*").eq("proje_id", pid).execute().data,
            key=sira_anahtari,
        )
        planlar = planlari_oku()
    except Exception:
        st.error("Kaynaklar ve testler okunamadı. Tablo izinlerini kontrol edin.")
        return
    kaynak_adlari = {k["id"]: f"{k['kaynak_no']} — {k['parca']}" for k in kaynaklar}
    kaynak_numaralari = {k["id"]: k["kaynak_no"] for k in kaynaklar}

    # ---------------------------------------------------------- test iste
    istek = False
    with st.expander("Test iste (devreye alma)"):
        if not kaynaklar:
            st.info("Bu projede henüz kaynak yok. Önce Proje Kaynak Haritası'ndan kaynak ekleyin.")
        else:
            with st.form("test_iste", clear_on_submit=True):
                sec_kaynaklar = st.multiselect(
                    "Kaynaklar", list(kaynak_adlari.keys()), format_func=lambda i: kaynak_adlari[i]
                )
                sec_yontemler = st.multiselect(
                    "Test yöntemleri", list(yontemler.keys()), format_func=lambda i: yontemler[i]
                )
                dayanak = st.selectbox(
                    "Dayanak", list(DAYANAK_ADI.keys()), format_func=lambda x: DAYANAK_ADI[x]
                )
                dayanak_notu = st.text_input("Dayanak notu (belge adı, madde vb.)")
                istek = st.form_submit_button("Testleri iste")
    if istek:
        if not sec_kaynaklar or not sec_yontemler:
            with mesaj:
                st.error("En az bir kaynak ve bir test yöntemi seçin.")
        else:
            var_olan = {(p["kaynak_id"], p["yontem_id"]) for p in planlar}
            yeni = [
                {
                    "plan_turu": "devreye_alma",
                    "proje_id": pid,
                    "kaynak_id": k,
                    "yontem_id": y,
                    "dayanak": dayanak,
                    "dayanak_notu": dayanak_notu.strip() or None,
                }
                for k in sec_kaynaklar
                for y in sec_yontemler
                if (k, y) not in var_olan
            ]
            atlanan = len(sec_kaynaklar) * len(sec_yontemler) - len(yeni)
            try:
                if yeni:
                    sb().table("test_plani").insert(yeni).execute()
                with mesaj:
                    st.success(f"{len(yeni)} test istendi (durum: Yapılmadı).")
                    if atlanan:
                        st.info(f"{atlanan} test zaten istenmiş olduğu için atlandı.")
            except Exception as e:
                with mesaj:
                    st.error(f"Testler istenemedi: {hata_metni(e)}")

    # ---------------------------------------------------- güncel durum
    try:
        planlar = planlari_oku()
        sonuclar = sonuclari_oku(planlar)
    except Exception:
        st.error("Test sonuçları okunamadı. Tablo izinlerini kontrol edin.")
        return

    def test_etiketi(p):
        s = sonuclar[p["id"]]
        return (
            f"{s['test_no']} — {kaynak_numaralari.get(p['kaynak_id'], '?')} — "
            f"{yontemler.get(p['yontem_id'], '?')} — {SONUC_ISARETI[s['sonuc']]}"
        )

    # ---------------------------------------------------- sonuç gir (inspektör)
    if rol == "inspektor":
        with st.expander("Sonuç gir (inspektör)", expanded=True):
            acik = [p for p in planlar if sonuclar.get(p["id"], {}).get("durum") == "Taslak"]
            if not acik:
                st.info("Sonuç girilecek (Taslak durumunda) test yok.")
            else:
                etiket = {sonuclar[p["id"]]["id"]: test_etiketi(p) for p in acik}
                st.markdown("**1) Testleri seçin ve sonucu girin**")
                tumu = st.checkbox("Tümünü seç", key=f"t_tumu_{pid}")
                secilen = st.multiselect(
                    "Testler",
                    list(etiket.keys()),
                    default=list(etiket.keys()) if tumu else [],
                    format_func=lambda i: etiket[i],
                    key=f"t_coklu_{pid}_{int(tumu)}",
                )
                with st.form(f"toplu_sonuc_{pid}"):
                    sonuc = st.selectbox("Sonuç (seçili tüm testlere uygulanır)", SONUC_LISTESI)
                    tarih = st.date_input("Test tarihi", value=None, format="DD.MM.YYYY")
                    not_metni = st.text_area("İnspektör notu (boş bırakırsanız mevcut not korunur)")
                    kaydet = st.form_submit_button("Seçili testlere uygula")
                if kaydet:
                    if not secilen:
                        st.error("En az bir test seçin.")
                    elif sonuc != "Yapılmadı" and tarih is None:
                        st.error("OK veya NOK için test tarihi girin.")
                    else:
                        degisiklik = {
                            "sonuc": sonuc,
                            "tarih": tarih.isoformat() if tarih else None,
                        }
                        if not_metni.strip():
                            degisiklik["not_metni"] = not_metni.strip()
                        try:
                            sb().table("test_sonucu").update(degisiklik).in_("id", secilen).execute()
                            st.success(f"{len(secilen)} teste sonuç uygulandı: {sonuc}")
                        except Exception as e:
                            st.error(f"Kaydedilemedi: {hata_metni(e)}")

                st.markdown("**2) Sonucu girilmiş testleri onaya sunun**")
                hazir = [
                    p
                    for p in acik
                    if sonuclar[p["id"]]["sonuc"] != "Yapılmadı"
                ]
                if not hazir:
                    st.info("Onaya sunulabilecek (sonucu OK veya NOK girilmiş) test yok.")
                else:
                    etiket2 = {sonuclar[p["id"]]["id"]: test_etiketi(p) for p in hazir}
                    tumu2 = st.checkbox("Tümünü seç", key=f"t_tumu2_{pid}")
                    secilen2 = st.multiselect(
                        "Onaya sunulacak testler",
                        list(etiket2.keys()),
                        default=list(etiket2.keys()) if tumu2 else [],
                        format_func=lambda i: etiket2[i],
                        key=f"t_coklu2_{pid}_{int(tumu2)}",
                    )
                    with st.form(f"toplu_sun_{pid}"):
                        gerekce = st.text_input("Gerekçe / not", value="Sonuç onaya sunuldu")
                        sun = st.form_submit_button("Seçilenleri onaya sun")
                    if sun:
                        if not secilen2:
                            st.error("En az bir test seçin.")
                        else:
                            basarili, hatalar = 0, []
                            for sid in secilen2:
                                try:
                                    sb().rpc(
                                        "durum_gecis",
                                        {
                                            "p_tablo": "test_sonucu",
                                            "p_id": sid,
                                            "p_yeni": "İncelemede",
                                            "p_gerekce": gerekce,
                                        },
                                    ).execute()
                                    basarili += 1
                                except Exception as e:
                                    hatalar.append(f"{etiket2[sid]}: {hata_metni(e)}")
                            if basarili:
                                st.success(f"{basarili} sonuç onaya sunuldu.")
                            for h in hatalar:
                                st.error(h)
                st.caption(
                    "VT ve makro rapor formları (Excel formatına göre) bu bölüme ayrıca eklenecek."
                )

    # ---------------------------------------------------------- onay (mühendis / vekil)
    if rol in ("muhendis", "vekil"):
        with st.expander("Onay bekleyen sonuçlar", expanded=True):
            bekleyen = [p for p in planlar if sonuclar.get(p["id"], {}).get("durum") == "İncelemede"]
            if not bekleyen:
                st.info("Onay bekleyen sonuç yok.")
            else:
                etiket = {sonuclar[p["id"]]["id"]: test_etiketi(p) for p in bekleyen}
                tumu = st.checkbox("Tümünü seç", key=f"o_tumu_{pid}")
                secilen = st.multiselect(
                    "Onaylanacak sonuçlar",
                    list(etiket.keys()),
                    default=list(etiket.keys()) if tumu else [],
                    format_func=lambda i: etiket[i],
                    key=f"o_coklu_{pid}_{int(tumu)}",
                )
                if secilen:
                    ozet_satirlari = []
                    for p in bekleyen:
                        s = sonuclar[p["id"]]
                        if s["id"] in secilen:
                            ozet_satirlari.append(
                                {
                                    "Test Nr": s["test_no"],
                                    "Sonuç": SONUC_ISARETI[s["sonuc"]],
                                    "Tarih": s["tarih"],
                                    "İnspektör notu": s["not_metni"] or "",
                                }
                            )
                    st.dataframe(pd.DataFrame(ozet_satirlari), hide_index=True)
                with st.form(f"onay_toplu_{pid}"):
                    gerekce = st.text_input("Mühendis açıklaması / gerekçe (zorunlu)")
                    onayla = st.form_submit_button("Seçilenleri onayla")
                if onayla:
                    if not secilen:
                        st.error("En az bir sonuç seçin.")
                    else:
                        basarili, hatalar = 0, []
                        for sid in secilen:
                            try:
                                sb().rpc(
                                    "durum_gecis",
                                    {
                                        "p_tablo": "test_sonucu",
                                        "p_id": sid,
                                        "p_yeni": "Onaylandı",
                                        "p_gerekce": gerekce,
                                    },
                                ).execute()
                                basarili += 1
                            except Exception as e:
                                hatalar.append(f"{etiket[sid]}: {hata_metni(e)}")
                        if basarili:
                            st.success(f"{basarili} sonuç onaylandı.")
                        for h in hatalar:
                            st.error(h)
                st.caption(
                    "Onay, sonucun kaydedildiği şekliyle kabul edildiği anlamına gelir. "
                    "NOK bir sonuç onaylansa da NOK kalır. Yazdığınız açıklama sonuç tablosunda "
                    "'Mühendis açıklaması' olarak görünür."
                )

    # ---------------------------------------------------------- özet ve liste
    try:
        planlar = planlari_oku()
        sonuclar = sonuclari_oku(planlar)
    except Exception:
        st.error("Test sonuçları okunamadı.")
        return

    st.subheader("Devreye alma testleri: durum")
    if not planlar:
        st.info("Bu proje için henüz devreye alma testi istenmedi.")
        return

    ok = sum(1 for p in planlar if sonuclar[p["id"]]["sonuc"] == "OK")
    nok = sum(1 for p in planlar if sonuclar[p["id"]]["sonuc"] == "NOK")
    yapilmadi = sum(1 for p in planlar if sonuclar[p["id"]]["sonuc"] == "Yapılmadı")
    onay_bekleyen = sum(
        1
        for p in planlar
        if sonuclar[p["id"]]["sonuc"] == "OK" and sonuclar[p["id"]]["durum"] != "Onaylandı"
    )
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("OK", ok)
    c2.metric("NOK", nok)
    c3.metric("Yapılmadı (beklemede)", yapilmadi)
    c4.metric("Onay bekleyen OK", onay_bekleyen)

    if nok:
        st.error(f"🔴 {nok} test NOK. Proje seriye devredilemez.")
    elif yapilmadi:
        st.warning(f"🟡 {yapilmadi} test henüz yapılmadı (beklemede).")
    elif onay_bekleyen:
        st.warning(f"🟡 {onay_bekleyen} OK sonuç onay bekliyor.")
    else:
        st.success("🟢 Tüm devreye alma testleri OK ve onaylı: proje seriye devredilebilir.")

    satirlar = []
    for p in sorted(
        planlar,
        key=lambda p: (
            sira_anahtari({"kaynak_no": kaynak_numaralari.get(p["kaynak_id"], "")}),
            p["id"],
        ),
    ):
        s = sonuclar[p["id"]]
        satirlar.append(
            {
                "Kaynak Nr": kaynak_numaralari.get(p["kaynak_id"], "?"),
                "Yöntem": yontemler.get(p["yontem_id"], "?"),
                "Dayanak": DAYANAK_ADI.get(p["dayanak"], p["dayanak"]),
                "Dayanak notu": p["dayanak_notu"] or "",
                "Test Nr": s["test_no"],
                "Sonuç": SONUC_ISARETI[s["sonuc"]],
                "Tarih": s["tarih"],
                "İnspektör": kullanicilar.get(s["inspektor_id"], ""),
                "İnspektör notu": s["not_metni"] or "",
                "Mühendis açıklaması": s.get("muhendis_aciklamasi") or "",
                "Onay durumu": s["durum"],
            }
        )
    st.dataframe(pd.DataFrame(satirlar), hide_index=True)


# ------------------------------------------------- 2. seri üretim planı
def seri_plani(projeler, yontemler, rol):
    pid = st.selectbox(
        "Proje seçin",
        list(projeler.keys()),
        format_func=lambda i: projeler[i],
        key="s_proje",
    )
    mesaj = st.container()
    kaydet = False
    with st.expander("Seri üretim testi tanımla"):
        with st.form("seri_form", clear_on_submit=True):
            yontem = st.selectbox(
                "Test yöntemi", list(yontemler.keys()), format_func=lambda i: yontemler[i]
            )
            siklik = st.text_input("Sıklık / frekans (örnek: %100)")
            dayanak = st.selectbox(
                "Dayanak", list(DAYANAK_ADI.keys()), format_func=lambda x: DAYANAK_ADI[x]
            )
            dayanak_notu = st.text_input("Dayanak notu (belge adı, madde vb.)")
            aciklama = st.text_area("Açıklama")
            kaydet = st.form_submit_button("Kaydet")
    if kaydet:
        if not siklik.strip():
            with mesaj:
                st.error("Sıklık / frekans zorunludur.")
        else:
            try:
                sb().table("test_plani").insert(
                    {
                        "plan_turu": "seri",
                        "proje_id": pid,
                        "yontem_id": yontem,
                        "siklik": siklik.strip(),
                        "dayanak": dayanak,
                        "dayanak_notu": dayanak_notu.strip() or None,
                        "aciklama": aciklama.strip() or None,
                    }
                ).execute()
                with mesaj:
                    st.success("Seri üretim testi tanımlandı.")
            except Exception as e:
                with mesaj:
                    st.error(f"Kaydedilemedi: {hata_metni(e)}")

    try:
        planlar = (
            sb()
            .table("test_plani")
            .select("*")
            .eq("plan_turu", "seri")
            .eq("proje_id", pid)
            .order("id")
            .execute()
            .data
        )
    except Exception:
        st.error("Plan okunamadı. Tablo izinlerini kontrol edin.")
        return
    st.subheader("Bu projenin seri üretim test planı")
    if not planlar:
        st.info("Bu proje için seri üretim testi tanımlanmamış.")
        return
    satirlar = [
        {
            "Yöntem": yontemler.get(p["yontem_id"], "?"),
            "Sıklık": p["siklik"],
            "Dayanak": DAYANAK_ADI.get(p["dayanak"], p["dayanak"]),
            "Dayanak notu": p["dayanak_notu"] or "",
            "Açıklama": p["aciklama"] or "",
        }
        for p in planlar
    ]
    st.dataframe(pd.DataFrame(satirlar), hide_index=True)
    satir_sil_bolumu(planlar, yontemler, "s")


# ----------------------------------------------- 3. yıllık kaynak test planı
def yillik_plan(yontemler, rol):
    yil = st.number_input(
        "Yıl", min_value=2000, max_value=2100, value=date.today().year, step=1, key="y_yil"
    )
    mesaj = st.container()
    kaydet = False
    with st.expander("Yıllık plana test ekle"):
        with st.form("yillik_form", clear_on_submit=True):
            kapsam = st.text_input("Kapsam (hangi kaynaklı parça / proses / WPS)")
            yontem = st.selectbox(
                "Test yöntemi", list(yontemler.keys()), format_func=lambda i: yontemler[i]
            )
            siklik = st.text_input("Sıklık (örnek: yılda 2 kez)")
            dayanak = st.selectbox(
                "Dayanak",
                list(DAYANAK_ADI.keys()),
                index=2,
                format_func=lambda x: DAYANAK_ADI[x],
            )
            dayanak_notu = st.text_input("Dayanak notu (firma prosedür no, madde vb.)")
            aciklama = st.text_area("Açıklama")
            kaydet = st.form_submit_button("Kaydet")
    if kaydet:
        if not kapsam.strip() or not siklik.strip():
            with mesaj:
                st.error("Kapsam ve sıklık zorunludur.")
        else:
            try:
                sb().table("test_plani").insert(
                    {
                        "plan_turu": "yillik",
                        "yil": int(yil),
                        "kapsam": kapsam.strip(),
                        "yontem_id": yontem,
                        "siklik": siklik.strip(),
                        "dayanak": dayanak,
                        "dayanak_notu": dayanak_notu.strip() or None,
                        "aciklama": aciklama.strip() or None,
                    }
                ).execute()
                with mesaj:
                    st.success("Yıllık plana eklendi.")
            except Exception as e:
                with mesaj:
                    st.error(f"Kaydedilemedi: {hata_metni(e)}")

    try:
        planlar = (
            sb()
            .table("test_plani")
            .select("*")
            .eq("plan_turu", "yillik")
            .eq("yil", int(yil))
            .order("id")
            .execute()
            .data
        )
    except Exception:
        st.error("Plan okunamadı. Tablo izinlerini kontrol edin.")
        return
    st.subheader(f"{int(yil)} yılı kaynak test planı")
    if not planlar:
        st.info("Bu yıl için plan satırı yok.")
        return
    satirlar = [
        {
            "Kapsam": p["kapsam"],
            "Yöntem": yontemler.get(p["yontem_id"], "?"),
            "Sıklık": p["siklik"],
            "Dayanak": DAYANAK_ADI.get(p["dayanak"], p["dayanak"]),
            "Dayanak notu": p["dayanak_notu"] or "",
            "Açıklama": p["aciklama"] or "",
        }
        for p in planlar
    ]
    st.dataframe(pd.DataFrame(satirlar), hide_index=True)
    satir_sil_bolumu(planlar, yontemler, "y")


def satir_sil_bolumu(planlar, yontemler, onek):
    with st.expander("Plan satırı sil"):
        etiket = {
            p["id"]: f"{yontemler.get(p['yontem_id'], '?')} — {p['siklik'] or ''} — {p['kapsam'] or ''}"
            for p in planlar
        }
        sid = st.selectbox(
            "Satır seçin",
            list(etiket.keys()),
            format_func=lambda i: etiket[i],
            key=f"{onek}_sil_sec",
        )
        if st.button("Seçili satırı sil", key=f"{onek}_sil"):
            try:
                yanit = sb().table("test_plani").delete().eq("id", sid).execute()
                if yanit.data:
                    st.success("Satır silindi. Listeyi yenilemek için sayfada bir yere tıklayın.")
                else:
                    st.error("Silinemedi. Bu satırı silme yetkiniz olmayabilir.")
            except Exception as e:
                st.error(f"Silinemedi: {hata_metni(e)}")
