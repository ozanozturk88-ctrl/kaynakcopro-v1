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
SONUC_LISTESI = ["Yapılmadı", "OK", "NOK"]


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
        sonuclar = {}
        if planlar:
            sonuclar = {
                s["plan_id"]: s
                for s in sb()
                .table("test_sonucu")
                .select("*")
                .in_("plan_id", [p["id"] for p in planlar])
                .execute()
                .data
            }
    except Exception:
        st.error("Test sonuçları okunamadı. Tablo izinlerini kontrol edin.")
        return

    # ---------------------------------------------------- sonuç gir
    if rol == "inspektor":
        with st.expander("Sonuç gir (inspektör)"):
            acik = [p for p in planlar if sonuclar.get(p["id"], {}).get("durum") == "Taslak"]
            if not acik:
                st.info("Sonuç girilecek (Taslak durumunda) test yok.")
            else:
                etiket = {}
                for p in acik:
                    s = sonuclar[p["id"]]
                    etiket[s["id"]] = (
                        f"{s['test_no']} — {kaynak_numaralari.get(p['kaynak_id'], '?')} — "
                        f"{yontemler.get(p['yontem_id'], '?')}"
                    )
                sid = st.selectbox(
                    "Test seçin",
                    list(etiket.keys()),
                    format_func=lambda i: etiket[i],
                    key="t_sonuc_sec",
                )
                cur = next(s for s in sonuclar.values() if s["id"] == sid)
                with st.form(f"sonuc_{sid}"):
                    sonuc = st.selectbox(
                        "Sonuç",
                        SONUC_LISTESI,
                        index=SONUC_LISTESI.index(cur["sonuc"]),
                        key=f"t_sonuc_{sid}",
                    )
                    tarih = st.date_input(
                        "Test tarihi",
                        value=date.fromisoformat(cur["tarih"]) if cur["tarih"] else None,
                        format="DD.MM.YYYY",
                        key=f"t_tarih_{sid}",
                    )
                    not_metni = st.text_area("Not", value=cur["not_metni"] or "", key=f"t_not_{sid}")
                    kaydet = st.form_submit_button("Sonucu kaydet")
                if kaydet:
                    if sonuc != "Yapılmadı" and tarih is None:
                        st.error("OK veya NOK için test tarihi girin.")
                    else:
                        try:
                            sb().table("test_sonucu").update(
                                {
                                    "sonuc": sonuc,
                                    "tarih": tarih.isoformat() if tarih else None,
                                    "not_metni": not_metni.strip() or None,
                                }
                            ).eq("id", sid).execute()
                            st.success("Sonuç kaydedildi. Onaya sunmak için aşağıdaki düğmeyi kullanın.")
                        except Exception as e:
                            st.error(f"Kaydedilemedi: {hata_metni(e)}")
                with st.form(f"sun_{sid}"):
                    gerekce = st.text_input(
                        "Gerekçe / not", value="Sonuç onaya sunuldu", key=f"t_sun_{sid}"
                    )
                    sun = st.form_submit_button("Onaya sun")
                if sun:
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
                        st.success("Sonuç onaya sunuldu.")
                    except Exception as e:
                        st.error(hata_metni(e))
                st.caption(
                    "VT ve makro rapor formları (Excel formatına göre) bu bölüme ayrıca eklenecek."
                )

    # ---------------------------------------------------------- onay
    if rol in ("muhendis", "vekil"):
        with st.expander("Onay bekleyen sonuçlar"):
            bekleyen = [p for p in planlar if sonuclar.get(p["id"], {}).get("durum") == "İncelemede"]
            if not bekleyen:
                st.info("Onay bekleyen sonuç yok.")
            else:
                etiket = {}
                for p in bekleyen:
                    s = sonuclar[p["id"]]
                    etiket[s["id"]] = (
                        f"{s['test_no']} — {kaynak_numaralari.get(p['kaynak_id'], '?')} — "
                        f"{yontemler.get(p['yontem_id'], '?')} — {SONUC_ISARETI[s['sonuc']]}"
                    )
                aid = st.selectbox(
                    "Sonuç seçin",
                    list(etiket.keys()),
                    format_func=lambda i: etiket[i],
                    key="t_onay_sec",
                )
                cur = next(s for s in sonuclar.values() if s["id"] == aid)
                st.write(
                    f"Sonuç: **{SONUC_ISARETI[cur['sonuc']]}**, tarih: {cur['tarih']}, "
                    f"not: {cur['not_metni'] or '-'}"
                )
                with st.form(f"onay_{aid}"):
                    gerekce = st.text_input("Gerekçe (zorunlu)", key=f"t_onay_g_{aid}")
                    onayla = st.form_submit_button("Onayla")
                if onayla:
                    try:
                        sb().rpc(
                            "durum_gecis",
                            {
                                "p_tablo": "test_sonucu",
                                "p_id": aid,
                                "p_yeni": "Onaylandı",
                                "p_gerekce": gerekce,
                            },
                        ).execute()
                        st.success("Sonuç onaylandı.")
                    except Exception as e:
                        st.error(hata_metni(e))
                st.caption(
                    "Onay, sonucun kaydedildiği şekliyle kabul edildiği anlamına gelir. "
                    "NOK bir sonuç onaylansa da NOK kalır."
                )

    # ---------------------------------------------------------- özet ve liste
    try:
        planlar = planlari_oku()
        sonuclar = {}
        if planlar:
            sonuclar = {
                s["plan_id"]: s
                for s in sb()
                .table("test_sonucu")
                .select("*")
                .in_("plan_id", [p["id"] for p in planlar])
                .execute()
                .data
            }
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
    for p in sorted(planlar, key=lambda p: (sira_anahtari({"kaynak_no": kaynak_numaralari.get(p["kaynak_id"], "")}), p["id"])):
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
                "Onay durumu": s["durum"],
                "Not": s["not_metni"] or "",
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
