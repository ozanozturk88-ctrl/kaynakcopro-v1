# Proje Kaynak Haritası sayfası

import pandas as pd
import streamlit as st

from ortak import MEKANIZASYON_ADI, TUR_ADI, harita, oku, sb
from teknik_resim import teknik_resim_bolumu
from testdurum import isik, ozet, ozet_metni, test_nr_metni, testleri_yukle
from uyarilar import uyari_paneli
from varyant import sayfalar_halinde, uzunluk_toplami, varyant_baglari, varyant_gruplari

KATEGORILER = ["kaynak_yontemi", "malzeme_cinsi", "robot_markasi", "makine_markasi"]


def hata_metni(e):
    return getattr(e, "message", None) or str(e)


def bildir(tur, metin):
    """Mesajı saklayıp sayfayı yeniler; böylece tablolar güncel görünür."""
    st.session_state["harita_mesaj"] = (tur, metin)
    st.rerun()


def sira_no(k):
    sayi = (k.get("kaynak_no") or "")[1:]
    return int(sayi) if sayi.isdigit() else 0


def sira_anahtari(k):
    return (k.get("alt_komponent_id") or 0, sira_no(k))


def deger_sec(secim, elle):
    """Elle yazılan değer varsa onu, yoksa listeden seçileni verir."""
    elle = (elle or "").strip()
    return elle or secim


def ekran():
    st.header("Proje Kaynak Haritası")
    st.caption(
        "TEST/DEMO sürümü. Sıra: proje → varyant (üst kaynaklı komponent) → alt kaynaklı grup → "
        "kaynaklar. Kaynak numaraları (W1, W2...) her alt grupta 1'den başlar. Varyantlar arasında "
        "ortak alt gruplar (aynı kod) tek kayıttır: bir kez tanımlanır, her iki varyantta görünür. "
        "Kaynakları tikleyerek tek seferde birden çok kaynağa aynı bilgiyi girebilirsiniz. Her kaynak "
        "tek bir WPS'e bağlıdır; WPQR, o WPS'in dayanak WPQR'ından gelir. Test Nr yanındaki ışık: "
        "🟢 OK, 🔴 NOK, 🟡 Yapılmadı."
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
            b["prosedur_id"]: b["wpqr_id"]
            for b in sayfalar_halinde("prosedur_wpqr", ["prosedur_id", "wpqr_id"])
        }
    except Exception:
        st.error("Veriler okunamadı. Tablo izinlerini kontrol edin.")
        return
    if not projeler:
        st.info("Önce Projeler sayfasından bir proje ekleyin.")
        return

    prosedur_numaralari = {p["id"]: p["numara"] for p in prosedurler}
    # Kaynağa yalnızca onaylı (ya da yürürlükteki) ve WPQR bağlı WPS atanabilir
    prosedur_etiketleri = {
        p["id"]: f"{p['numara']} · {MEKANIZASYON_ADI.get(p['mekanizasyon'], '?')} ({p['durum']})"
        for p in sorted(prosedurler, key=lambda x: x["numara"])
        if p["tur"] == "WPS"
        and p["durum"] in ("Onaylandı", "Yürürlükte")
        and p["id"] in prosedur_wpqr
    }

    # seçenek listeleri (kaynak yöntemi, malzeme cinsi, marka listeleri)
    secenekler = {kat: [] for kat in KATEGORILER}
    try:
        for s in sorted(oku("secenek"), key=lambda s: (s["sira"], s["id"])):
            if s["kategori"] in secenekler:
                secenekler[s["kategori"]].append(s["deger"])
    except Exception:
        st.caption("Seçenek listeleri okunamadı (SQL çalıştırıldı mı?). Değerler elle yazılabilir.")

    pid = st.selectbox(
        "Proje seçin",
        list(projeler.keys()),
        format_func=lambda i: projeler[i],
        key="harita_proje",
    )
    uyari_paneli(pid)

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
        baglar = varyant_baglari([u["id"] for u in ustler])
        kaynaklar = sorted(
            sayfalar_halinde("birlesim", ["id"], {"proje_id": pid}),
            key=sira_anahtari,
        )
        wps_baglari = {
            b["birlesim_id"]: b["prosedur_id"]
            for b in sayfalar_halinde("birlesim_prosedur", ["birlesim_id", "prosedur_id"])
        }
        per_baglari = sayfalar_halinde("birlesim_personel", ["birlesim_id", "personel_id"])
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

    mek_farkli = sum(
        1 for k in kaynaklar
        if k["mekanizasyon"] and wps_baglari.get(k["id"]) is not None
        and any(
            p["id"] == wps_baglari[k["id"]] and p["mekanizasyon"] != k["mekanizasyon"]
            for p in prosedurler
        )
    )
    if mek_farkli:
        st.warning(f"{mek_farkli} kaynakta WPS'in mekanizasyonu (robot/manuel) kaynakla uyuşmuyor.")
    onaysiz = sum(
        1 for k in kaynaklar
        if wps_baglari.get(k["id"]) is not None and wps_baglari[k["id"]] not in prosedur_etiketleri
    )
    if onaysiz:
        st.warning(
            f"{onaysiz} kaynakta onaysız, geçersiz ya da WPQR'sız bir prosedür atanmış. "
            "Onaylı bir WPS seçip yeniden atayın."
        )

    ust_ad = {u["id"]: u["ad"] for u in ustler}
    alt_adlari = {x["id"]: x["ad"] for x in altlar}
    # Aynı adlı farklı alt gruplar (örnek: Oturak o123 / Oturak o1234) karışmasın diye kod da yazılır
    parca_adlari = {x["id"]: f"{x['ad']} ({x['kod']})" for x in altlar}
    tum_gruplar = varyant_gruplari(ustler, altlar, baglar, 0)
    grup_etiketleri = {x["id"]: x["_etiket"] for x in tum_gruplar}
    kaynak_of_alt = {}
    for k in kaynaklar:
        kaynak_of_alt.setdefault(k.get("alt_komponent_id"), []).append(k)
    grupsuz = kaynak_of_alt.get(None, [])

    def alt_etiketi(x):
        return f"{x['no']}-{x['ad']}-{x['kod']}"

    def diger_varyantlar(x, uid):
        return ", ".join(ust_ad.get(v, "?") for v in x["_varyantlar"] if v != uid)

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

    def ozellik_satirlari(ks):
        satirlar = []
        for k in ks:
            wps_id = wps_baglari.get(k["id"])
            wpqr_id = prosedur_wpqr.get(wps_id)
            satirlar.append(
                {
                    "Kaynak Nr": k["kaynak_no"],
                    "Kaynak yöntemi": k.get("kaynak_yontemi") or "",
                    "Mekanizasyon": MEKANIZASYON_ADI.get(k["mekanizasyon"], "") if k["mekanizasyon"] else "",
                    "Birleşim tipi": k["birlesim_tipi"] or "",
                    "Kalınlık (mm)": k["kalinlik_mm"],
                    "Uzunluk (mm)": k.get("kaynak_uzunlugu_mm"),
                    "Malzeme cinsi": k.get("malzeme_cinsi") or "",
                    "WPS Nr": prosedur_numaralari.get(wps_id, ""),
                    "WPQR Nr": wpqr_numaralari.get(wpqr_id, ""),
                    "Robot (marka-model)": k["robot_adi"] or "",
                    "Kaynak makinesi (marka-model)": k["kaynak_makine_adi"] or "",
                    "Seri no": k["makine_no"] or "",
                    "Kabin no": k["kabin_no"] or "",
                    "Makine Job Nr": k["makine_job_no"] or "",
                    "Akım modu": k["akim_modu_adi"] or "",
                    "Personel": personel_metni(k),
                    "Test Nr": test_nr_metni(testler_kaynak.get(k["id"], [])),
                }
            )
        return satirlar

    m1, m2 = st.columns(2)
    m1.metric("Projedeki toplam kaynak sayısı", len(kaynaklar))
    m2.metric("Projedeki toplam kaynak uzunluğu (mm)", f"{uzunluk_toplami(kaynaklar):g}")

    # ------------------------------------------- varyant bazlı özet
    if ustler:
        with st.expander("Varyant bazlı kaynak sayısı ve uzunluğu", expanded=len(ustler) > 1):
            ozet_satirlari = []
            for u in ustler:
                gruplar = varyant_gruplari(ustler, altlar, baglar, u["id"])
                ks = [k for g in gruplar for k in kaynak_of_alt.get(g["id"], [])]
                ozet_satirlari.append(
                    {
                        "Varyant": f"{u['no']}. {u['ad']} ({u['kod']})",
                        "Alt grup": len(gruplar),
                        "Kaynak sayısı": len(ks),
                        "Toplam kaynak uzunluğu (mm)": uzunluk_toplami(ks) or None,
                    }
                )
            st.dataframe(pd.DataFrame(ozet_satirlari), hide_index=True)
            st.caption(
                "Ortak alt gruplar her varyantın toplamında ayrı ayrı sayılır; proje toplamında bir kez sayılır."
            )

    # ------------------------------ projenin tüm alt gruplarını görüntüle
    tum_goster = st.checkbox(
        "Bu projeye ait tüm varyantları, alt grupları ve kaynakları görüntüle", key=f"h_tumgor_{pid}"
    )
    if tum_goster:
        st.subheader("Projenin tüm varyantları, alt grupları ve kaynak haritası")
        if not ustler and not grupsuz:
            st.info("Bu projede henüz varyant ya da kaynak yok.")
        for u in ustler:
            st.markdown(f"**{u['no']}. {u['ad']} — {u['kod']}**")
            for x in varyant_gruplari(ustler, altlar, baglar, u["id"]):
                ks = sorted(kaynak_of_alt.get(x["id"], []), key=sira_no)
                with st.expander(
                    f"{alt_etiketi(x)} — {len(ks)} kaynak · {uzunluk_toplami(ks):g} mm", expanded=True
                ):
                    if ks:
                        st.dataframe(pd.DataFrame(ozellik_satirlari(ks)), hide_index=True)
                    else:
                        st.warning("⚠️ Bu alt grupta henüz kaynak tanımlanmamış.")
        if grupsuz:
            with st.expander(f"Grupsuz kaynaklar (eski kayıtlar) — {len(grupsuz)} kaynak", expanded=True):
                st.dataframe(pd.DataFrame(ozellik_satirlari(grupsuz)), hide_index=True)
        st.divider()

    ust_secenekleri = [u["id"] for u in ustler] + ([0] if grupsuz else [])
    if not ust_secenekleri:
        st.info(
            "Bu projede henüz varyant (üst kaynaklı komponent) yok. Projeler sayfasındaki "
            "'Proje yapısı' bölümünden varyantı ve alt grupları tanımlayın."
        )
        return
    ust_etiketleri = {u["id"]: f"{u['no']}. {u['ad']} — {u['kod']}" for u in ustler}
    ust_etiketleri[0] = "Grupsuz kaynaklar (eski kayıtlar)"
    uid = st.selectbox(
        "Varyant (üst kaynaklı komponent)",
        ust_secenekleri,
        format_func=lambda i: ust_etiketleri[i],
        key=f"h_ust_{pid}",
    )

    # ----------------------------------------------- alt gruplar ve seçim
    g = None
    gid = None
    bu_altlar = []
    if uid != 0:
        bu_altlar = varyant_gruplari(ustler, altlar, baglar, uid)
        if not bu_altlar:
            st.info("Bu varyantın alt grubu yok. Projeler sayfasından alt grup ekleyin.")
            return
        satirlar = []
        for x in bu_altlar:
            ks = kaynak_of_alt.get(x["id"], [])
            o = ozet([t for k in ks for t in testler_kaynak.get(k["id"], [])])
            satirlar.append(
                {
                    "No": x["no"],
                    "Alt grup": x["ad"],
                    "Kod": x["kod"],
                    "Ortak olduğu varyantlar": diger_varyantlar(x, uid),
                    "Kaynak sayısı": len(ks),
                    "Toplam uzunluk (mm)": uzunluk_toplami(ks) or None,
                    "Uyarı": "⚠️ Kaynak tanımlı değil" if not ks else "",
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
        hedef = sorted(kaynak_of_alt.get(gid, []), key=sira_no)
        baslik = alt_etiketi(g)
        anahtar = str(gid)
        if g["_ortak"]:
            st.info(
                f"Bu alt grup ortaktır ({diger_varyantlar(g, uid)} varyantında da bulunur). Kaynakları "
                "ve testleri tek kayıttır; burada yapılan değişiklik tüm varyantlarda geçerlidir."
            )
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
                    son_no = max([sira_no(k) for k in hedef], default=0)
                    sb().table("birlesim").insert(
                        [
                            {
                                "proje_id": pid,
                                "alt_komponent_id": gid,
                                "parca": parca_adlari[gid],
                                "grup_ici_no": son_no + i + 1,
                                "kaynak_no": f"W{son_no + i + 1}",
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
        st.warning(
            "⚠️ Bu grupta henüz kaynak tanımlanmamış." + (" Yukarıdan kaynak sayısını girin." if yazabilir else "")
        )
    else:
        secim_satirlari = [
            {
                "Kaynak Nr": k["kaynak_no"],
                "Kaynak yöntemi": k.get("kaynak_yontemi") or "",
                "Mekanizasyon": MEKANIZASYON_ADI.get(k["mekanizasyon"], "") if k["mekanizasyon"] else "",
                "Birleşim tipi": k["birlesim_tipi"] or "",
                "Kalınlık (mm)": k["kalinlik_mm"],
                "Uzunluk (mm)": k.get("kaynak_uzunlugu_mm"),
                "Malzeme cinsi": k.get("malzeme_cinsi") or "",
                "Personel": personel_metni(k),
            }
            for k in hedef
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
        yok = "— değiştirme —"
        with st.form(f"h_toplu_{anahtar}", clear_on_submit=True):
            st.caption("Listede olmayan değerleri 'elle yaz' kutusuna yazabilirsiniz; elle yazılan değer önceliklidir.")
            a1, a2, a3 = st.columns([2, 2, 2])
            yontem_sec = a1.selectbox(
                "Kaynak yöntemi (listeden)",
                [None] + secenekler["kaynak_yontemi"],
                format_func=lambda x: yok if x is None else x,
                key=f"tb_yontem_{anahtar}",
            )
            yontem_elle = a2.text_input("Kaynak yöntemi (elle yaz)", key=f"tb_yontem_e_{anahtar}")
            mek = a3.selectbox(
                "Mekanizasyon",
                [None] + list(MEKANIZASYON_ADI.keys()),
                format_func=lambda x: yok if x is None else MEKANIZASYON_ADI[x],
                key=f"tb_mek_{anahtar}",
            )
            b1, b2, b3, b4 = st.columns([2, 1, 2, 2])
            tip = b1.text_input("Birleşim tipi", key=f"tb_tip_{anahtar}")
            kalinlik = b2.number_input("Kalınlık (mm)", value=None, min_value=0.0, key=f"tb_kal_{anahtar}")
            malzeme_sec = b3.selectbox(
                "Malzeme cinsi (listeden)",
                [None] + secenekler["malzeme_cinsi"],
                format_func=lambda x: yok if x is None else x,
                key=f"tb_malz_{anahtar}",
            )
            malzeme_elle = b4.text_input("Malzeme cinsi (elle yaz)", key=f"tb_malz_e_{anahtar}")
            uzunluk = st.number_input(
                "Kaynak uzunluğu (mm)", value=None, min_value=0.0, key=f"tb_uz_{anahtar}"
            )
            c1, c2, c3 = st.columns(3)
            robot_sec = c1.selectbox(
                "Kaynak robotu markası (listeden)",
                [None] + secenekler["robot_markasi"],
                format_func=lambda x: yok if x is None else x,
                key=f"tb_robot_{anahtar}",
            )
            robot_elle = c2.text_input("Robot markası (elle yaz)", key=f"tb_robot_e_{anahtar}")
            robot_model = c3.text_input("Robot modeli", key=f"tb_robot_m_{anahtar}")
            d1, d2, d3 = st.columns(3)
            makine_sec = d1.selectbox(
                "Kaynak makinesi markası (listeden)",
                [None] + secenekler["makine_markasi"],
                format_func=lambda x: yok if x is None else x,
                key=f"tb_makine_{anahtar}",
            )
            makine_elle = d2.text_input("Makine markası (elle yaz)", key=f"tb_makine_e_{anahtar}")
            makine_model = d3.text_input("Makine modeli", key=f"tb_makine_m_{anahtar}")
            e1, e2 = st.columns(2)
            seri = e1.text_input("Seri no", key=f"tb_seri_{anahtar}")
            kabin = e2.text_input("Kabin no", key=f"tb_kabin_{anahtar}")
            # Robot kaynağa robot WPS'i, manuel kaynağa manuel WPS'i
            prosedur_mek = {p["id"]: p["mekanizasyon"] for p in prosedurler}
            secili_mek = {
                k["mekanizasyon"] for k in hedef if k["id"] in secili_idler and k["mekanizasyon"]
            }
            wps_secenekleri = [
                i for i in prosedur_etiketleri
                if len(secili_mek) != 1 or prosedur_mek[i] in secili_mek
            ]
            if len(secili_mek) > 1:
                st.warning("Seçili kaynaklarda hem robot hem manuel var; WPS'i ayrı ayrı atayın.")
            elif secili_mek and not wps_secenekleri:
                st.warning("Bu mekanizasyona uygun onaylı WPS yok.")
            wps = st.selectbox(
                "WPS (onaylı ve mekanizasyonu uygun olanlar; atanınca yürürlüğe girer)",
                [None] + wps_secenekleri,
                format_func=lambda i: yok if i is None else prosedur_etiketleri[i],
                key=f"tb_wps_{anahtar}",
            )
            personel = st.multiselect(
                "Kaynakçı / kaynak ayarcısı (boş bırakırsanız değişmez, doluysa seçili kaynakların personeli bununla değişir)",
                list(personeller.keys()),
                format_func=lambda i: personeller[i],
                key=f"tb_per_{anahtar}",
            )
            st.markdown("Ek alanlar (isteğe bağlı)")
            f1, f2, f3, f4 = st.columns(4)
            job = f1.text_input("Makine Job Nr", key=f"tb_job_{anahtar}")
            akim = f2.text_input("Akım modu adı", key=f"tb_akim_{anahtar}")
            pozisyon = f3.text_input("Pozisyon", key=f"tb_poz_{anahtar}")
            kalite = f4.text_input("Kalite seviyesi", key=f"tb_kalite_{anahtar}")
            tasi = st.selectbox(
                "Alt grup (taşı; kaynaklar hedef grupta yeniden numaralanır)",
                [None] + list(grup_etiketleri.keys()),
                format_func=lambda i: yok if i is None else grup_etiketleri[i],
                key=f"tb_tasi_{anahtar}",
            )
            listeye_ekle = st.checkbox(
                "Elle yazdığım yöntem, malzeme ve marka değerlerini seçenek listesine de ekle",
                value=True,
                key=f"tb_ekle_{anahtar}",
            )
            toplu_kaydet = st.form_submit_button("Seçili kaynaklara uygula")

    if toplu_kaydet:
        if not secili_idler:
            st.error("Önce tablodan en az bir kaynak seçin (Seç sütunu veya Tümünü seç).")
        else:
            yontem = deger_sec(yontem_sec, yontem_elle)
            malzeme = deger_sec(malzeme_sec, malzeme_elle)
            robot_marka = deger_sec(robot_sec, robot_elle)
            makine_marka = deger_sec(makine_sec, makine_elle)
            robot = " ".join(x for x in (robot_marka, robot_model.strip()) if x)
            makine = " ".join(x for x in (makine_marka, makine_model.strip()) if x)

            degisiklik = {}
            for alan, deger in (
                ("kaynak_yontemi", yontem),
                ("birlesim_tipi", tip.strip()),
                ("malzeme_cinsi", malzeme),
                ("robot_adi", robot),
                ("kaynak_makine_adi", makine),
                ("makine_no", seri.strip()),
                ("kabin_no", kabin.strip()),
                ("makine_job_no", job.strip()),
                ("akim_modu_adi", akim.strip()),
                ("pozisyon", pozisyon.strip()),
                ("kalite_seviyesi", kalite.strip()),
            ):
                if deger:
                    degisiklik[alan] = deger
            if kalinlik is not None:
                degisiklik["kalinlik_mm"] = kalinlik
            if uzunluk is not None:
                degisiklik["kaynak_uzunlugu_mm"] = uzunluk
            if mek:
                degisiklik["mekanizasyon"] = mek
            if not degisiklik and wps is None and not personel and not tasi:
                st.error("Hiçbir alan doldurulmadı.")
            else:
                sonuc = None
                try:
                    if wps is not None:
                        uyumsuz = [
                            k["kaynak_no"] for k in hedef
                            if k["id"] in secili_idler and (mek or k["mekanizasyon"])
                            and (mek or k["mekanizasyon"]) != prosedur_mek[wps]
                        ]
                        if uyumsuz:
                            raise ValueError(
                                f"WPS mekanizasyonu uyuşmuyor: {', '.join(map(str, uyumsuz))}. "
                                "Hiçbir değişiklik yapılmadı."
                            )
                    if degisiklik:
                        sb().table("birlesim").update(degisiklik).in_("id", secili_idler).execute()
                    if wps is not None:  # mekanizasyon yazıldıktan sonra atanır
                        sb().rpc(
                            "kaynak_wps_ata",
                            {"p_kaynaklar": [str(i) for i in secili_idler], "p_wps": str(wps)},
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
                    if tasi:
                        hedef_grup = kaynak_of_alt.get(tasi, [])
                        sonraki = max([sira_no(k) for k in hedef_grup], default=0) + 1
                        for i, kid in enumerate(secili_idler):
                            sb().table("birlesim").update(
                                {
                                    "alt_komponent_id": tasi,
                                    "parca": parca_adlari[tasi],
                                    "kaynak_no": f"W{sonraki + i}",
                                    "grup_ici_no": sonraki + i,
                                }
                            ).eq("id", kid).execute()
                    if listeye_ekle:
                        for kategori, elle in (
                            ("kaynak_yontemi", yontem_elle),
                            ("malzeme_cinsi", malzeme_elle),
                            ("robot_markasi", robot_elle),
                            ("makine_markasi", makine_elle),
                        ):
                            elle = elle.strip()
                            if elle and elle not in secenekler[kategori]:
                                try:
                                    sb().table("secenek").insert(
                                        {"kategori": kategori, "deger": elle, "sira": 1000}
                                    ).execute()
                                except Exception:
                                    pass
                    sonuc = ("success", f"{len(secili_idler)} kaynağa bilgi uygulandı.")
                except Exception as e:
                    st.error(f"Uygulanamadı: {hata_metni(e)}")
                if sonuc:
                    bildir(*sonuc)

    # ------------------------------------------------ teknik resim
    if g is not None:
        teknik_resim_bolumu(g, hedef, yazabilir)

    # ---------------------------------------------------------- harita
    st.subheader(f"Kaynak haritası — {baslik}")
    h1, h2 = st.columns(2)
    h1.metric("Bu alt gruptaki kaynak sayısı", len(hedef))
    h2.metric("Bu alt gruptaki toplam kaynak uzunluğu (mm)", f"{uzunluk_toplami(hedef):g}")
    if hedef:
        st.dataframe(pd.DataFrame(harita_satirlari(hedef)), hide_index=True)

    if uid != 0:
        tum_kaynaklar = [k for x in bu_altlar for k in sorted(kaynak_of_alt.get(x["id"], []), key=sira_no)]
        with st.expander(f"Varyantın tüm kaynak haritası ({len(tum_kaynaklar)} kaynak)"):
            if tum_kaynaklar:
                st.dataframe(
                    pd.DataFrame(harita_satirlari(tum_kaynaklar, grup_sutunu=True)),
                    hide_index=True,
                )
            else:
                st.info("Bu varyantta henüz kaynak yok.")
