# Testler (Tahribatlı-Tahribatsız) sayfası

from datetime import date

import pandas as pd
import streamlit as st

from ortak import harita, oku, sb

DAYANAK_ADI = {
    "standart": "Standart",
    "musteri": "Müşteri isteği",
    "firma_prosedur": "Firma prosedürü",
}
SONUC_ISARETI = {"OK": "🟢 OK", "NOK": "🔴 NOK", "Yapılmadı": "🟡 Yapılmadı"}
SONUC_LISTESI = ["OK", "NOK", "Yapılmadı"]
TUM_FREKANSLAR = [
    "%100",
    "Vardiya başında 1 parça",
    "Vardiyada 1 parça",
    "Vardiyada 3 parça",
    "Yılda 1 kez",
]


def hata_metni(e):
    return getattr(e, "message", None) or str(e)


def kaynak_sirasi(k):
    sayi = (k.get("kaynak_no") or "")[1:]
    return (k.get("alt_komponent_id") or 0, int(sayi) if sayi.isdigit() else 0)


def kaynak_etiketi(k):
    """Kaynak numarası her alt grupta 1'den başladığı için grup adıyla birlikte yazılır."""
    return f"{k.get('parca') or ''}-{k.get('kaynak_no') or '?'}"


def onay_bekleyen_tablosu(projeler, yontemler, kullanicilar):
    """Tüm projelerde onay bekleyen sonuçları listeler; buradan doğrudan onaylanabilir ya da reddedilebilir."""
    if "oq_mesaj" in st.session_state:
        tur, metin = st.session_state.pop("oq_mesaj")
        getattr(st, tur)(metin)
    try:
        sonuclar = sb().table("test_sonucu").select("*").eq("durum", "İncelemede").execute().data
        if not sonuclar:
            st.success("✅ Onay bekleyen test yok.")
            return
        planlar = {
            p["id"]: p
            for p in sb()
            .table("test_plani")
            .select("*")
            .in_("id", [s["plan_id"] for s in sonuclar])
            .execute()
            .data
        }
        kaynaklar = {k["id"]: k for k in sb().table("birlesim").select("*").execute().data}
    except Exception:
        st.error("Onay bekleyen testler okunamadı. Tablo izinlerini kontrol edin.")
        return
    satirlar = []
    idler = []
    etiket = {}
    for s in sorted(sonuclar, key=lambda s: s["test_no"]):
        p = planlar.get(s["plan_id"], {})
        k = kaynaklar.get(p.get("kaynak_id"))
        satirlar.append(
            {
                "Proje": projeler.get(p.get("proje_id"), "?"),
                "Alt grup / Kaynak": kaynak_etiketi(k) if k else "?",
                "Yöntem": yontemler.get(p.get("yontem_id"), "?"),
                "Test Nr": s["test_no"],
                "Sonuç": SONUC_ISARETI[s["sonuc"]],
                "Tarih": s["tarih"],
                "İnspektör": kullanicilar.get(s["inspektor_id"], ""),
                "İnspektör notu": s["not_metni"] or "",
            }
        )
        idler.append(s["id"])
        etiket[s["id"]] = f"{s['test_no']} — {yontemler.get(p.get('yontem_id'), '?')}"

    st.markdown(f"**Tüm projelerde onay bekleyen {len(satirlar)} sonuç**")
    tum = st.checkbox("Tümünü seç", key="oq_tumu")
    df = pd.DataFrame(satirlar)
    df.insert(0, "Seç", bool(tum))
    duzenlenen = st.data_editor(
        df,
        hide_index=True,
        disabled=[c for c in df.columns if c != "Seç"],
        column_config={"Seç": st.column_config.CheckboxColumn("Seç")},
        key=f"oq_editor_{int(tum)}_{len(satirlar)}",
    )
    secili = [idler[i] for i, v in enumerate(duzenlenen["Seç"].tolist()) if v]
    st.caption(f"Seçili: {len(secili)} sonuç. Satırları tikleyip aşağıdan doğrudan onaylayabilir ya da reddedebilirsiniz.")
    with st.form("oq_form"):
        gerekce = st.text_input("Mühendis açıklaması / gerekçe (onay ve red için zorunlu)")
        k1, k2 = st.columns(2)
        onayla = k1.form_submit_button("Seçilenleri onayla")
        reddet = k2.form_submit_button("Seçilenleri reddet")
    if onayla or reddet:
        if not secili:
            st.error("Önce tablodan en az bir sonuç seçin.")
            return
        yeni_durum = "Onaylandı" if onayla else "Reddedildi"
        basarili, hatalar = 0, []
        for sid in secili:
            try:
                sb().rpc(
                    "durum_gecis",
                    {
                        "p_tablo": "test_sonucu",
                        "p_id": sid,
                        "p_yeni": yeni_durum,
                        "p_gerekce": gerekce,
                    },
                ).execute()
                basarili += 1
            except Exception as e:
                hatalar.append(f"{etiket[sid]}: {hata_metni(e)}")
        if hatalar:
            for h in hatalar:
                st.error(h)
        if basarili:
            fiil = "onaylandı" if onayla else "reddedildi ve gerekçesiyle inspektöre geri gönderildi"
            st.session_state["oq_mesaj"] = ("success", f"{basarili} sonuç {fiil}.")
            st.rerun()


def seri_plana_ekle(proje_id, ciftler):
    """%100 işaretlenen kaynak + yöntem çiftlerini seri üretim test planına ekler.

    ciftler: (kaynak_id, yontem_id, dayanak, dayanak_notu) listesi. Zaten ekli olanlar atlanır.
    Eklenen satır sayısını döndürür.
    """
    mevcut = {
        (p["kaynak_id"], p["yontem_id"])
        for p in sb()
        .table("test_plani")
        .select("*")
        .eq("plan_turu", "seri")
        .eq("proje_id", proje_id)
        .execute()
        .data
        if p["kaynak_id"] is not None
    }
    yeni = []
    for kaynak_id, yontem_id, dayanak, dayanak_notu in ciftler:
        if (kaynak_id, yontem_id) in mevcut:
            continue
        mevcut.add((kaynak_id, yontem_id))
        yeni.append(
            {
                "plan_turu": "seri",
                "proje_id": proje_id,
                "kaynak_id": kaynak_id,
                "yontem_id": yontem_id,
                "siklik": "%100",
                "dayanak": dayanak,
                "dayanak_notu": dayanak_notu,
                "aciklama": "Devreye alma testinde %100 olarak işaretlendi (otomatik).",
            }
        )
    if yeni:
        sb().table("test_plani").insert(yeni).execute()
    return len(yeni)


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
        yontem_frekanslari = {
            y["id"]: (y.get("frekans_secenekleri") or TUM_FREKANSLAR) for y in oku("test_yontemi")
        }
    except Exception:
        st.error("Veriler okunamadı. Tablo izinlerini kontrol edin.")
        return
    if not projeler:
        st.info("Önce Projeler sayfasından bir proje ekleyin.")
        return

    bekleyen_paneli(rol, projeler, yontemler, kullanicilar)

    sekme1, sekme2, sekme3, sekme4 = st.tabs(
        [
            "1. Yeni proje devreye alma testleri",
            "2. Seri üretim test planı",
            "3. Yıllık kaynak test planı",
            "4. Reddedilenler",
        ]
    )
    with sekme1:
        devreye_alma(projeler, yontemler, yontem_frekanslari, kullanicilar, rol)
    with sekme2:
        seri_plani(projeler, yontemler, rol)
    with sekme3:
        yillik_plan(yontemler, rol)
    with sekme4:
        reddedilenler(projeler, yontemler, kullanicilar, rol)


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

    def sonucu_var(p):
        return sonuclar.get(p["id"], {}).get("sonuc") in ("OK", "NOK")

    bekleyen = [p for p in planlar if sonuclar.get(p["id"], {}).get("sonuc") == "Yapılmadı"]
    sunulmamis = [p for p in planlar if sonucu_var(p) and sonuclar[p["id"]]["durum"] == "Taslak"]
    onay_bekleyen = [
        p for p in planlar if sonucu_var(p) and sonuclar[p["id"]]["durum"] == "İncelemede"
    ]
    reddedilen = [p for p in planlar if sonuclar.get(p["id"], {}).get("durum") == "Reddedildi"]

    if rol == "inspektor":
        if reddedilen:
            st.error(
                f"🟠 {len(reddedilen)} test sonucu mühendis tarafından reddedildi. "
                "'4. Reddedilenler' sekmesinde gerekçeyi okuyup düzeltin ve yeniden onaya sunun."
            )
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
                            "Alt grup / Kaynak": kaynak_etiketi(k) if k else "?",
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
        if sunulmamis:
            st.warning(
                f"⚠️ Sonucu girilmiş ama onaya sunulmamış {len(sunulmamis)} test var. "
                "'Sonuç gir' bölümünün 2. adımından onaya sunun; mühendis ancak onaya sunulanları görür."
            )
    else:
        if reddedilen:
            st.info(f"{len(reddedilen)} reddedilen sonuç inspektörün düzeltmesini bekliyor.")
        if onay_bekleyen:
            st.warning(f"⚠️ Onayınızı bekleyen {len(onay_bekleyen)} test sonucu var.")
        if sunulmamis:
            st.info(
                f"{len(sunulmamis)} sonuç inspektör tarafından henüz onaya sunulmadı "
                "(onayınıza gelmedi)."
            )
        if bekleyen:
            st.info(f"{len(bekleyen)} test inspektörün sonucunu bekliyor.")


# ------------------------------------------------ 1. devreye alma testleri
def devreye_alma(projeler, yontemler, yontem_frekanslari, kullanicilar, rol):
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
        kaynaklar_tum = sorted(
            sb().table("birlesim").select("*").eq("proje_id", pid).execute().data,
            key=kaynak_sirasi,
        )
        ustler = sb().table("ust_komponent").select("*").eq("proje_id", pid).execute().data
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
        planlar_tum = planlari_oku()
    except Exception:
        st.error("Kaynaklar ve testler okunamadı. Tablo izinlerini kontrol edin.")
        return
    ust_adlari = {u["id"]: u["ad"] for u in ustler}
    grup_etiketleri = {}
    if any(k.get("alt_komponent_id") is None for k in kaynaklar_tum):
        grup_etiketleri[0] = "Grupsuz kaynaklar (eski kayıtlar)"
    for x in sorted(altlar, key=lambda x: (x["ust_komponent_id"], x["no"])):
        grup_etiketleri[x["id"]] = (
            f"{ust_adlari[x['ust_komponent_id']]} › {x['no']}-{x['ad']}-{x['kod']}"
        )
    kaynak_numaralari = {k["id"]: kaynak_etiketi(k) for k in kaynaklar_tum}

    st.markdown("**Alt kaynaklı grup seçimi**")
    st.caption(
        "Testler alt gruplar sırayla yapıldığı için işlemler seçtiğiniz alt gruplara göre listelenir. "
        "Dilerseniz projenin tüm alt gruplarını birlikte seçebilirsiniz."
    )
    tum_gruplar = st.checkbox("Bu projeye ait tüm alt grupları seç", key=f"g_tum_{pid}")
    secili_gruplar = st.multiselect(
        "Alt kaynaklı grup(lar)",
        list(grup_etiketleri.keys()),
        default=list(grup_etiketleri.keys()) if tum_gruplar else [],
        format_func=lambda i: grup_etiketleri[i],
        key=f"g_sec_{pid}_{int(tum_gruplar)}",
    )
    if grup_etiketleri and not secili_gruplar:
        st.info("Test istemek, sonuç girmek ya da onaylamak için bir veya birkaç alt grup seçin.")
    secili_set = set(secili_gruplar)
    kaynaklar = [k for k in kaynaklar_tum if (k.get("alt_komponent_id") or 0) in secili_set]
    secili_kaynak_idleri = {k["id"] for k in kaynaklar}
    kaynak_adlari = {k["id"]: kaynak_etiketi(k) for k in kaynaklar}

    yontem_filtresi = st.multiselect(
        "Test yöntemi filtresi (boş bırakırsanız tüm yöntemler)",
        list(yontemler.keys()),
        format_func=lambda i: yontemler[i],
        key=f"y_filtre_{pid}",
    )
    st.caption(
        "İpucu: yalnızca VT ya da yalnızca MAKRO gibi bir yöntem seçip aşağıdaki 'Tümünü seç' "
        "kutusunu işaretlerseniz, o yöntemin tüm testleri seçilir."
    )

    def filtrele(liste):
        return [
            p
            for p in liste
            if p["kaynak_id"] in secili_kaynak_idleri
            and (not yontem_filtresi or p["yontem_id"] in yontem_filtresi)
        ]

    planlar = filtrele(planlar_tum)

    # ---------------------------------------------------------- test iste
    istek = False
    with st.expander("Test iste (devreye alma)"):
        if not kaynaklar:
            st.info(
                "Seçili alt gruplarda kaynak yok. Yukarıdan alt grup seçin ya da önce "
                "Proje Kaynak Haritası'ndan kaynak ekleyin."
            )
        else:
            tum_k = st.checkbox("Seçili alt grupların tüm kaynaklarını seç", key=f"ti_tumk_{pid}")
            sec_kaynaklar = st.multiselect(
                "Kaynaklar",
                list(kaynak_adlari.keys()),
                default=list(kaynak_adlari.keys()) if tum_k else [],
                format_func=lambda i: kaynak_adlari[i],
                key=f"ti_kaynak_{pid}_{int(tum_k)}_{len(kaynak_adlari)}",
            )
            sec_yontemler = st.multiselect(
                "Test yöntemleri",
                list(yontemler.keys()),
                format_func=lambda i: yontemler[i],
                key=f"ti_yontem_{pid}",
            )
            with st.form(f"test_iste_{pid}"):
                st.caption(
                    "Seçilen her test devreye alma testi olarak istenir. Aşağıda her yöntem için, "
                    "ek olarak seri üretimdeki frekansı ayrı seçebilirsiniz (isteğe bağlı). "
                    "%100 seçilen test seri üretim test planına otomatik eklenir."
                )
                frekanslar = {}
                for y in sec_yontemler:
                    secenekler = ["Belirlenmedi"] + list(yontem_frekanslari.get(y, TUM_FREKANSLAR))
                    frekanslar[y] = st.selectbox(
                        f"{yontemler[y]} frekansı", secenekler, key=f"ti_fr_{pid}_{y}"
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

            def frekans_degeri(y):
                return None if frekanslar[y] == "Belirlenmedi" else frekanslar[y]

            var_olan = {(p["kaynak_id"], p["yontem_id"]): p for p in planlar}
            yeni = [
                {
                    "plan_turu": "devreye_alma",
                    "proje_id": pid,
                    "kaynak_id": k,
                    "yontem_id": y,
                    "dayanak": dayanak,
                    "dayanak_notu": dayanak_notu.strip() or None,
                    "siklik": frekans_degeri(y),
                }
                for k in sec_kaynaklar
                for y in sec_yontemler
                if (k, y) not in var_olan
            ]
            atlanan = len(sec_kaynaklar) * len(sec_yontemler) - len(yeni)
            try:
                if yeni:
                    sb().table("test_plani").insert(yeni).execute()
                guncellenen = 0
                for (k, y), p in var_olan.items():
                    if (
                        k in sec_kaynaklar
                        and y in sec_yontemler
                        and frekans_degeri(y)
                        and p["siklik"] != frekans_degeri(y)
                    ):
                        sb().table("test_plani").update({"siklik": frekans_degeri(y)}).eq(
                            "id", p["id"]
                        ).execute()
                        guncellenen += 1
                seri_ciftleri = [
                    (k, y, dayanak, dayanak_notu.strip() or None)
                    for k in sec_kaynaklar
                    for y in sec_yontemler
                    if frekanslar[y] == "%100"
                ]
                seri_eklenen = seri_plana_ekle(pid, seri_ciftleri) if seri_ciftleri else 0
                with mesaj:
                    st.success(f"{len(yeni)} test istendi (durum: Yapılmadı).")
                    if atlanan:
                        st.info(f"{atlanan} test zaten istenmiş olduğu için atlandı.")
                    if guncellenen:
                        st.info(f"{guncellenen} mevcut testin frekansı güncellendi.")
                    if seri_ciftleri:
                        st.info(f"{seri_eklenen} kaynak/test seri üretim test planına eklendi (%100).")
            except Exception as e:
                with mesaj:
                    st.error(f"Testler istenemedi: {hata_metni(e)}")

    # ---------------------------------------------------- güncel durum
    try:
        planlar_tum = planlari_oku()
        planlar = filtrele(planlar_tum)
        sonuclar = sonuclari_oku(planlar_tum)
    except Exception:
        st.error("Test sonuçları okunamadı. Tablo izinlerini kontrol edin.")
        return

    def test_etiketi(p):
        s = sonuclar[p["id"]]
        etiket = (
            f"{s['test_no']} — {kaynak_numaralari.get(p['kaynak_id'], '?')} — "
            f"{yontemler.get(p['yontem_id'], '?')} — {SONUC_ISARETI[s['sonuc']]}"
        )
        if s["durum"] == "Reddedildi":
            etiket += " — 🟠 reddedildi"
        return etiket

    # ---------------------------------------------------- sonuç gir (inspektör)
    if rol == "inspektor":
        with st.expander("Sonuç gir (inspektör)", expanded=True):
            acik = [
                p
                for p in planlar
                if sonuclar.get(p["id"], {}).get("durum") in ("Taslak", "Reddedildi")
            ]
            if not acik:
                st.info("Seçili alt gruplarda sonuç girilecek (Taslak ya da reddedilmiş) test yok.")
            else:
                etiket = {sonuclar[p["id"]]["id"]: test_etiketi(p) for p in acik}
                st.markdown("**1) Testleri seçin ve sonucu girin**")
                tumu = st.checkbox("Tümünü seç", key=f"t_tumu_{pid}")
                secilen = st.multiselect(
                    "Testler",
                    list(etiket.keys()),
                    default=list(etiket.keys()) if tumu else [],
                    format_func=lambda i: etiket[i],
                    key=f"t_coklu_{pid}_{int(tumu)}_{len(etiket)}",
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
                        key=f"t_coklu2_{pid}_{int(tumu2)}_{len(etiket2)}",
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
            if st.button("Onay bekleyen testleri görüntüle", key=f"onay_gor_{pid}"):
                st.session_state["onay_gor_acik"] = not st.session_state.get("onay_gor_acik", False)
            if st.session_state.get("onay_gor_acik"):
                onay_bekleyen_tablosu(projeler, yontemler, kullanicilar)
                st.divider()
            bekleyen = [p for p in planlar if sonuclar.get(p["id"], {}).get("durum") == "İncelemede"]
            if not bekleyen:
                st.info("Seçili alt gruplarda onay bekleyen sonuç yok.")
            else:
                etiket = {sonuclar[p["id"]]["id"]: test_etiketi(p) for p in bekleyen}
                tumu = st.checkbox("Tümünü seç", key=f"o_tumu_{pid}")
                secilen = st.multiselect(
                    "Onaylanacak sonuçlar",
                    list(etiket.keys()),
                    default=list(etiket.keys()) if tumu else [],
                    format_func=lambda i: etiket[i],
                    key=f"o_coklu_{pid}_{int(tumu)}_{len(etiket)}",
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
                    gerekce = st.text_input("Mühendis açıklaması / gerekçe (onay ve red için zorunlu)")
                    k1, k2 = st.columns(2)
                    onayla = k1.form_submit_button("Seçilenleri onayla")
                    reddet = k2.form_submit_button("Seçilenleri reddet")
                if onayla or reddet:
                    if not secilen:
                        st.error("En az bir sonuç seçin.")
                    else:
                        yeni_durum = "Onaylandı" if onayla else "Reddedildi"
                        basarili, hatalar = 0, []
                        for sid in secilen:
                            try:
                                sb().rpc(
                                    "durum_gecis",
                                    {
                                        "p_tablo": "test_sonucu",
                                        "p_id": sid,
                                        "p_yeni": yeni_durum,
                                        "p_gerekce": gerekce,
                                    },
                                ).execute()
                                basarili += 1
                            except Exception as e:
                                hatalar.append(f"{etiket[sid]}: {hata_metni(e)}")
                        if basarili:
                            if onayla:
                                st.success(f"{basarili} sonuç onaylandı.")
                            else:
                                st.success(
                                    f"{basarili} sonuç reddedildi ve gerekçesiyle inspektöre geri gönderildi."
                                )
                        for h in hatalar:
                            st.error(h)
                st.caption(
                    "Onay, sonucun kaydedildiği şekliyle kabul edildiği anlamına gelir. "
                    "NOK bir sonuç onaylansa da NOK kalır. Reddedilen sonuç, yazdığınız gerekçeyle "
                    "inspektöre döner. Açıklama sonuç tablosunda 'Mühendis açıklaması' olarak görünür."
                )

    # ---------------------------------------------------------- frekans işaretle
    if planlar and rol in ("muhendis", "vekil", "inspektor"):
        with st.expander("Test frekansı işaretle (mühendis / inspektör)"):
            etiket_f = {
                p["id"]: (
                    f"{sonuclar[p['id']]['test_no']} — {kaynak_numaralari.get(p['kaynak_id'], '?')} — "
                    f"{yontemler.get(p['yontem_id'], '?')} — frekans: {p['siklik'] or '-'}"
                )
                for p in planlar
            }
            tumu_f = st.checkbox("Tümünü seç", key=f"f_tumu_{pid}")
            sec_f = st.multiselect(
                "Testler",
                list(etiket_f.keys()),
                default=list(etiket_f.keys()) if tumu_f else [],
                format_func=lambda i: etiket_f[i],
                key=f"f_coklu_{pid}_{int(tumu_f)}_{len(etiket_f)}",
            )
            secili = [p for p in planlar if p["id"] in sec_f]
            ortak = None
            for p in secili:
                izin = set(yontem_frekanslari.get(p["yontem_id"], TUM_FREKANSLAR))
                ortak = izin if ortak is None else ortak & izin
            secenekler = [f for f in TUM_FREKANSLAR if ortak is None or f in ortak]
            isaretle = False
            if secili and not secenekler:
                st.warning(
                    "Seçili testlerin ortak bir frekans seçeneği yok. "
                    "Farklı yöntemleri ayrı ayrı işaretleyin."
                )
            else:
                with st.form(f"frekans_{pid}"):
                    frekans = st.selectbox("Frekans", secenekler)
                    isaretle = st.form_submit_button("Frekansı işaretle")
            if isaretle:
                if not sec_f:
                    st.error("En az bir test seçin.")
                else:
                    try:
                        sb().table("test_plani").update({"siklik": frekans}).in_("id", sec_f).execute()
                        mesaj_f = f"{len(sec_f)} teste frekans işaretlendi: {frekans}."
                        if frekans == "%100":
                            eklenen = seri_plana_ekle(
                                pid,
                                [
                                    (p["kaynak_id"], p["yontem_id"], p["dayanak"], p["dayanak_notu"])
                                    for p in secili
                                ],
                            )
                            mesaj_f += f" {eklenen} kaynak/test seri üretim test planına eklendi."
                        st.success(mesaj_f)
                    except Exception as e:
                        st.error(f"İşaretlenemedi: {hata_metni(e)}")
            st.caption(
                "%100 seçilen her kaynak ve test, 'Seri üretim test planı' sekmesine otomatik eklenir. "
                "Diğer frekanslar şimdilik yalnızca bu testin kaydında tutulur."
            )

    # ---------------------------------------------------------- özet ve liste
    try:
        planlar_hepsi = planlari_oku()
        sonuclar = sonuclari_oku(planlar_hepsi)
    except Exception:
        st.error("Test sonuçları okunamadı.")
        return

    st.subheader("Devreye alma testleri: proje geneli durum")
    if not planlar_hepsi:
        st.info("Bu proje için henüz devreye alma testi istenmedi.")
        return

    planlar = planlar_hepsi
    ok = sum(1 for p in planlar if sonuclar[p["id"]]["sonuc"] == "OK")
    nok = sum(1 for p in planlar if sonuclar[p["id"]]["sonuc"] == "NOK")
    yapilmadi = sum(1 for p in planlar if sonuclar[p["id"]]["sonuc"] == "Yapılmadı")
    sunulmamis = sum(
        1
        for p in planlar
        if sonuclar[p["id"]]["sonuc"] in ("OK", "NOK") and sonuclar[p["id"]]["durum"] == "Taslak"
    )
    onay_bekleyen = sum(
        1
        for p in planlar
        if sonuclar[p["id"]]["sonuc"] in ("OK", "NOK")
        and sonuclar[p["id"]]["durum"] == "İncelemede"
    )
    reddedilen = sum(1 for p in planlar if sonuclar[p["id"]]["durum"] == "Reddedildi")
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("OK", ok)
    c2.metric("NOK", nok)
    c3.metric("Yapılmadı (beklemede)", yapilmadi)
    c4.metric("Onaya sunulmadı", sunulmamis)
    c5.metric("Mühendis onayı bekleyen", onay_bekleyen)
    c6.metric("Reddedildi", reddedilen)

    if nok:
        st.error(f"🔴 {nok} test NOK. Proje seriye devredilemez.")
    elif reddedilen:
        st.warning(f"🟠 {reddedilen} sonuç reddedildi, inspektör düzeltecek.")
    elif yapilmadi:
        st.warning(f"🟡 {yapilmadi} test henüz yapılmadı (beklemede).")
    elif sunulmamis:
        st.warning(
            f"🟡 {sunulmamis} sonuç girilmiş ama inspektör tarafından henüz onaya sunulmadı."
        )
    elif onay_bekleyen:
        st.warning(f"🟡 {onay_bekleyen} sonuç mühendis onayını bekliyor.")
    else:
        st.success("🟢 Tüm devreye alma testleri OK ve onaylı: proje seriye devredilebilir.")

    planlar = filtrele(planlar_hepsi)
    st.markdown("**Seçili alt gruplardaki testler**")
    if not planlar:
        st.info("Seçili alt gruplar için test istenmemiş (ya da alt grup seçilmemiş).")
        return
    satirlar = []
    for p in sorted(
        planlar,
        key=lambda p: (kaynak_numaralari.get(p["kaynak_id"], ""), p["id"]),
    ):
        s = sonuclar[p["id"]]
        satirlar.append(
            {
                "Alt grup / Kaynak": kaynak_numaralari.get(p["kaynak_id"], "?"),
                "Yöntem": yontemler.get(p["yontem_id"], "?"),
                "Dayanak": DAYANAK_ADI.get(p["dayanak"], p["dayanak"]),
                "Dayanak notu": p["dayanak_notu"] or "",
                "Frekans": p["siklik"] or "",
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


# ------------------------------------------------------ 4. reddedilenler
def reddedilenler(projeler, yontemler, kullanicilar, rol):
    st.subheader("Reddedilen test sonuçları")
    st.caption(
        "Mühendis tarafından gerekçesiyle reddedilen sonuçlar. İnspektör gerekçeyi okur, "
        "sonucu düzeltir ve yeniden onaya sunar."
    )
    try:
        sonuclar = sb().table("test_sonucu").select("*").eq("durum", "Reddedildi").execute().data
        if not sonuclar:
            st.success("✅ Reddedilen test yok.")
            return
        planlar = {
            p["id"]: p
            for p in sb()
            .table("test_plani")
            .select("*")
            .in_("id", [s["plan_id"] for s in sonuclar])
            .execute()
            .data
        }
        kaynaklar = {k["id"]: k for k in sb().table("birlesim").select("*").execute().data}
    except Exception:
        st.error("Reddedilen testler okunamadı. Tablo izinlerini kontrol edin.")
        return

    def kaynak_metni(p):
        k = kaynaklar.get(p["kaynak_id"])
        return kaynak_etiketi(k) if k else "?"

    satirlar = []
    etiket = {}
    for s in sorted(sonuclar, key=lambda s: s["test_no"]):
        p = planlar.get(s["plan_id"], {})
        proje = projeler.get(p.get("proje_id"), "?")
        satirlar.append(
            {
                "Proje": proje,
                "Alt grup / Kaynak": kaynak_metni(p),
                "Yöntem": yontemler.get(p.get("yontem_id"), "?"),
                "Test Nr": s["test_no"],
                "Sonuç": SONUC_ISARETI[s["sonuc"]],
                "Tarih": s["tarih"],
                "İnspektör notu": s["not_metni"] or "",
                "Mühendisin red gerekçesi": s.get("muhendis_aciklamasi") or "",
                "Reddedilme tarihi": (s["guncelleme"] or "")[:10],
            }
        )
        etiket[s["id"]] = (
            f"{s['test_no']} — {kaynak_metni(p)} — {yontemler.get(p.get('yontem_id'), '?')} "
            f"— {SONUC_ISARETI[s['sonuc']]}"
        )
    st.dataframe(pd.DataFrame(satirlar), hide_index=True)

    if rol != "inspektor":
        st.caption("Düzeltme ve yeniden onaya sunma işlemini inspektör yapar.")
        return

    st.markdown("**Düzelt ve yeniden onaya sun**")
    tumu = st.checkbox("Tümünü seç", key="r_tumu")
    secilen = st.multiselect(
        "Düzeltilecek testler",
        list(etiket.keys()),
        default=list(etiket.keys()) if tumu else [],
        format_func=lambda i: etiket[i],
        key=f"r_coklu_{int(tumu)}",
    )
    with st.form("r_duzelt"):
        sonuc = st.selectbox(
            "Yeni sonuç",
            [None, "OK", "NOK"],
            format_func=lambda x: "— değiştirme —" if x is None else x,
        )
        tarih = st.date_input("Yeni test tarihi (isteğe bağlı)", value=None, format="DD.MM.YYYY")
        not_metni = st.text_area("Düzeltme notu (isteğe bağlı)")
        kaydet = st.form_submit_button("Seçili testlere uygula")
    if kaydet:
        degisiklik = {}
        if sonuc:
            degisiklik["sonuc"] = sonuc
        if tarih:
            degisiklik["tarih"] = tarih.isoformat()
        if not_metni.strip():
            degisiklik["not_metni"] = not_metni.strip()
        if not secilen:
            st.error("En az bir test seçin.")
        elif not degisiklik:
            st.error("Hiçbir alan doldurulmadı.")
        else:
            try:
                sb().table("test_sonucu").update(degisiklik).in_("id", secilen).execute()
                st.success(f"{len(secilen)} teste düzeltme uygulandı. Şimdi yeniden onaya sunun.")
            except Exception as e:
                st.error(f"Kaydedilemedi: {hata_metni(e)}")

    with st.form("r_sun"):
        gerekce = st.text_input("Gerekçe / not", value="Düzeltilerek yeniden sunuldu")
        sun = st.form_submit_button("Seçilenleri yeniden onaya sun")
    if sun:
        if not secilen:
            st.error("En az bir test seçin.")
        else:
            basarili, hatalar = 0, []
            for sid in secilen:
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
                    hatalar.append(f"{etiket[sid]}: {hata_metni(e)}")
            if basarili:
                st.success(f"{basarili} sonuç yeniden onaya sunuldu.")
            for h in hatalar:
                st.error(h)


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
    try:
        kaynaklar = {
            k["id"]: k for k in sb().table("birlesim").select("*").eq("proje_id", pid).execute().data
        }
    except Exception:
        kaynaklar = {}
    satirlar = [
        {
            "Alt grup / Kaynak": kaynak_etiketi(kaynaklar[p["kaynak_id"]])
            if p["kaynak_id"] in kaynaklar
            else "",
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
