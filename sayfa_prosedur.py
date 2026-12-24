# WPS-PWPS dökümanları sayfası

import uuid
from io import BytesIO

import pandas as pd
import streamlit as st
from PIL import Image

from ortak import MEKANIZASYON_ADI, harita, oku, sb
from teknik_resim import BUCKET, resim_indir
from varyant import sayfalar_halinde
from wps_form import (
    EVET_HAYIR,
    PASO_ALANLARI,
    PASO_TIPI,
    excel_uret,
    genel_araliklar,
    isi_girdisi,
)

TUR_SECENEKLERI = ["pWPS", "WPS"]


def aralik(alt, ust):
    if alt is None and ust is None:
        return ""
    sol = "?" if alt is None else f"{round(alt, 3):g}"
    sag = "?" if ust is None else f"{round(ust, 3):g}"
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


DURUM_SIRASI = ["Taslak", "İncelemede", "Onaylandı", "Yürürlükte", "Geçersiz"]

# Formun metin alanları: bölüm -> (anahtar, ekranda başlık)
GENEL_ALANLAR = [
    ("uretici", "Üretici"),
    ("rev", "WPS Rev. No"),
    ("malzeme", "Malzeme"),
    ("malzeme_kapsam", "Malzeme kapsamı"),
    ("yontem", "Kaynak yöntemi"),
    ("plaka_boru", "Plaka veya boru"),
    ("boru_capi", "Boru çapı"),
    ("birlesim_tipi", "Birleştirme tipi"),
    ("pozisyon", "Kaynak pozisyonu"),
]
GAZ_ALANLARI = [
    ("gaz_sinif", "Koruyucu gaz sınıfı"),
    ("gaz_marka", "Koruyucu gaz markası"),
    ("altlik_gaz_sinif", "Altlık gazı sınıfı"),
    ("altlik_gaz_marka", "Altlık gazı markası"),
    ("flux_sinif", "Flux tipi"),
    ("flux_marka", "Flux markası"),
    ("gaz_debisi", "Gaz akış debisi (lt/dk)"),
    ("tungsten", "Tungsten elektrot tip / ebat"),
    ("paso_genisligi", "Max paso genişliği (mm)"),
    ("tel_mesafesi", "Tandem teller arası mesafe (mm)"),
    ("torc_acisi", "Torç açısı"),
    ("uzaklik", "İş parçasına uzaklık (mm)"),
    ("darbeli", "Darbeli akım detayları"),
    ("plazma", "Plazma kaynağı detayları"),
    ("hazirlik", "Kaynak ağzı hazırlama ve temizleme"),
    ("arkadan_yarma_notu", "Arkadan yarma açıklaması"),
    ("kok_destek_notu", "Kök destek açıklaması"),
]
ISIL_ALANLAR = [
    ("isil_sure", "Isıl işlem süresi"),
    ("isil_sicaklik", "Isıl işlem sıcaklığı"),
    ("isil_yontem", "Isıl işlem yöntemi"),
    ("isitma_sogutma", "Isıtma ve soğutma derecesi"),
    ("on_isitma", "Ön ısıtma sıcaklığı"),
    ("pasolar_arasi", "Max pasolar arası sıcaklık"),
    ("cev", "Ana malzeme max karbon eşdeğeri"),
    ("iwe_no", "Onaylayanın I.W.E. diploma no"),
]


def hata_metni(e):
    return getattr(e, "message", None) or str(e)


def k_degeri():
    satir = sb().table("ayar").select("*").eq("anahtar", "isi_girdisi_k").execute().data
    return satir[0]["deger"] if satir else None


def bildir(metin):
    st.session_state["wps_mesaj"] = metin
    st.session_state["wps_ver"] = st.session_state.get("wps_ver", 0) + 1
    st.rerun()


def paso_tablosu(p, form):
    pasolar = form.get("pasolar")
    if not pasolar:  # eski kayıtlar: mevcut aralıklardan tek paso
        pasolar = [
            {
                "ad": "Kök paso",
                "akim_min": p.get("akim_min_a"),
                "akim_max": p.get("akim_max_a"),
                "gerilim_min": p.get("gerilim_min_v"),
                "gerilim_max": p.get("gerilim_max_v"),
                "hiz_min": p.get("hiz_min_mm_dk"),
                "hiz_max": p.get("hiz_max_mm_dk"),
            }
        ]
    return pd.DataFrame(
        {
            a: pd.Series(
                [x.get(a) for x in pasolar], dtype="float64" if sayi else "object"
            )
            for a, _, sayi in PASO_ALANLARI
        }
    )


def pasolari_oku(df):
    pasolar = []
    for satir in df.to_dict("records"):
        paso = {}
        for a, _, sayi in PASO_ALANLARI:
            x = satir.get(a)
            if x is None or pd.isna(x) or str(x).strip() == "":
                paso[a] = None
            else:
                paso[a] = float(x) if sayi else str(x).strip()
        if any(v is not None for v in paso.values()):
            pasolar.append(paso)
    return pasolar


def cizim_yukle(pid, dosya):
    """Yüklenen çizimi PNG'ye çevirip depolar, dosya yolunu döner."""
    resim = Image.open(BytesIO(dosya.getvalue())).convert("RGB")
    resim.thumbnail((1400, 1400))
    cikti = BytesIO()
    resim.save(cikti, "PNG")
    yol = f"wps/{pid}/{uuid.uuid4().hex}.png"
    sb().storage.from_(BUCKET).upload(yol, cikti.getvalue(), {"content-type": "image/png"})
    return yol


def onaylayan_adi(p):
    if p["durum"] not in ("Onaylandı", "Yürürlükte"):
        return ""
    kayitlar = (
        sb().table("onay_kaydi").select("*")
        .eq("nesne_tablosu", "prosedur").eq("nesne_id", p["id"]).eq("yeni_durum", "Onaylandı")
        .execute().data
    )
    if not kayitlar:
        return ""
    son = max(kayitlar, key=lambda o: o.get("zaman") or "")
    kisi = sb().table("kullanici").select("*").eq("id", son.get("kullanici_id")).execute().data
    ad = kisi[0]["ad_soyad"] if kisi else ""
    return f"{ad} ({str(son.get('zaman') or '')[:10]})"


def yeni_prosedur(prosedurler):
    with st.expander("Yeni WPS / pWPS oluştur", expanded=not prosedurler):
        kaynaklar = {p["id"]: p for p in prosedurler}
        with st.form("yeni_prosedur", clear_on_submit=True):
            numara = st.text_input("Prosedür numarası (benzersiz)")
            tur = st.selectbox("Tür", TUR_SECENEKLERI)
            mek = st.selectbox(
                "Mekanizasyon", list(MEKANIZASYON_ADI), format_func=lambda x: MEKANIZASYON_ADI[x]
            )
            kopya = st.selectbox(
                "Mevcut bir prosedürden kopyala (isteğe bağlı)",
                [None] + list(kaynaklar),
                format_func=lambda i: "— boş form —" if i is None else kaynaklar[i]["numara"],
            )
            kaydet = st.form_submit_button("Oluştur")
        if not kaydet:
            return
        if not numara.strip():
            st.error("Prosedür numarası zorunludur.")
            return
        kayit = {"numara": numara.strip(), "tur": tur, "mekanizasyon": mek}
        if kopya:
            eski = kaynaklar[kopya]
            for alan in (
                "malzeme_grubu_id", "dolgu_malzemesi_id", "koruma_gazi_id",
                "kalinlik_min_mm", "kalinlik_max_mm", "akim_min_a", "akim_max_a",
                "gerilim_min_v", "gerilim_max_v", "hiz_min_mm_dk", "hiz_max_mm_dk",
            ):
                kayit[alan] = eski.get(alan)
            kayit["form"] = {
                k: v for k, v in (eski.get("form") or {}).items() if k not in ("rev", "iwe_no")
            }
        try:
            yeni = sb().table("prosedur").insert(kayit).execute().data[0]
        except Exception as e:
            st.error(f"Oluşturulamadı (numara kullanılıyor olabilir): {hata_metni(e)}")
            return
        st.session_state["wps_secili"] = yeni["id"]
        bildir(f"{yeni['numara']} oluşturuldu (Taslak). Aşağıdan formu doldurun.")


def durum_paneli(p, yazabilir):
    st.markdown(f"**Onay durumu:** {p['durum']}")
    sira = DURUM_SIRASI.index(p["durum"]) if p["durum"] in DURUM_SIRASI else None
    if not yazabilir or sira is None or sira + 1 >= len(DURUM_SIRASI):
        return
    hedef = DURUM_SIRASI[sira + 1]
    with st.form(f"durum_{p['id']}_{p['durum']}", clear_on_submit=True):
        gerekce = st.text_input("Gerekçe (zorunlu)")
        gecir = st.form_submit_button(f"'{hedef}' durumuna geçir")
    if not gecir:
        return
    if not gerekce.strip():
        st.error("Gerekçe zorunludur.")
        return
    try:
        sb().rpc(
            "durum_gecis",
            {"p_tablo": "prosedur", "p_id": p["id"], "p_yeni": hedef, "p_gerekce": gerekce.strip()},
        ).execute()
    except Exception as e:
        st.error(f"Geçiş yapılamadı: {hata_metni(e)}")
        return
    bildir(f"{p['numara']}: durum '{hedef}' oldu.")


def form_duzenle(p, form, listeler, wpqr_id, k, kilitli):
    malzemeler, dolgular, gazlar, wpqr_adlari = listeler
    ver = st.session_state.get("wps_ver", 0)
    a = f"{p['id']}_{ver}"

    def metin_alanlari(alanlar):
        sutunlar = st.columns(2)
        sonuc = {}
        for i, (anahtar, baslik) in enumerate(alanlar):
            varsayilan = form.get(anahtar) or ""
            if anahtar == "yontem" and not varsayilan:
                varsayilan = "135-ROBOT" if p["mekanizasyon"] == "robot" else "135-MANUEL"
            sonuc[anahtar] = sutunlar[i % 2].text_input(
                baslik, value=varsayilan, key=f"{anahtar}_{a}", disabled=kilitli
            )
        return sonuc

    def liste(sutun, baslik, secenekler, deger, anahtar):
        idler = [None] + list(secenekler)
        return sutun.selectbox(
            baslik,
            idler,
            index=idler.index(deger) if deger in idler else 0,
            format_func=lambda i: "— seçilmedi —" if i is None else secenekler[i],
            key=f"{anahtar}_{a}",
            disabled=kilitli,
        )

    def radyo(baslik, secenekler, anahtar):
        deger = form.get(anahtar)
        return st.radio(
            baslik,
            secenekler,
            index=secenekler.index(deger) if deger in secenekler else None,
            horizontal=True,
            key=f"{anahtar}_{a}",
            disabled=kilitli,
        )

    with st.form(f"wps_{a}"):
        t1, t2, t3, t4, t5 = st.tabs(
            ["1. Genel bilgiler", "2. Çizimler", "3. Paso parametreleri", "4. Gaz ve teknik", "5. Isıl işlem ve onay"]
        )
        with t1:
            c1, c2 = st.columns(2)
            tur = c1.selectbox(
                "Tür", TUR_SECENEKLERI, index=TUR_SECENEKLERI.index(p["tur"]), key=f"tur_{a}", disabled=kilitli
            )
            wpqr = liste(c2, "Dayanak WPQR (en fazla bir)", wpqr_adlari, wpqr_id, "wpqr")
            malzeme_id = liste(c1, "Malzeme grubu", malzemeler, p.get("malzeme_grubu_id"), "malzeme_id")
            dolgu_id = liste(c2, "Dolgu malzemesi (kayıt)", dolgular, p.get("dolgu_malzemesi_id"), "dolgu_id")
            gaz_id = liste(c1, "Koruyucu gaz (kayıt)", gazlar, p.get("koruma_gazi_id"), "gaz_id")
            genel = metin_alanlari(GENEL_ALANLAR)
            kalinlik_metni = st.text_area(
                "Kalınlık kapsamı (formda görünecek metin)",
                value=form.get("kalinlik_metni") or "",
                key=f"kalinlik_metni_{a}",
                disabled=kilitli,
            )
            s1, s2 = st.columns(2)
            kal_min = s1.number_input(
                "Kalınlık alt (mm)", value=p.get("kalinlik_min_mm"), min_value=0.0, key=f"kmin_{a}", disabled=kilitli
            )
            kal_max = s2.number_input(
                "Kalınlık üst (mm)", value=p.get("kalinlik_max_mm"), min_value=0.0, key=f"kmax_{a}", disabled=kilitli
            )
        with t2:
            yuklenen = {}
            for anahtar, baslik in (("cizim_agiz", "Kaynak ağzı çizimi"), ("cizim_sira", "Kaynak sırası çizimi")):
                st.markdown(f"**{baslik}**")
                if form.get(anahtar):
                    try:
                        st.image(resim_indir(form[anahtar]), width=350)
                    except Exception:
                        st.warning("Kayıtlı çizim okunamadı.")
                else:
                    st.caption("Henüz çizim yüklenmedi.")
                yuklenen[anahtar] = st.file_uploader(
                    f"{baslik}: yeni dosya",
                    type=["png", "jpg", "jpeg", "tif", "tiff", "bmp"],
                    key=f"{anahtar}_{a}",
                    disabled=kilitli,
                )
        with t3:
            st.caption(
                "Her paso bir satır. Yeni paso için tablonun altındaki boş satırı kullanın. "
                "Hız birimi mm/dk'dır. Isı girdisi kaydettikten sonra hesaplanır."
            )
            tablo = st.data_editor(
                paso_tablosu(p, form),
                num_rows="fixed" if kilitli else "dynamic",
                hide_index=True,
                key=f"paso_{a}",
                disabled=kilitli,
                column_config={
                    an: (st.column_config.NumberColumn if sayi else st.column_config.TextColumn)(bas)
                    for an, bas, sayi in PASO_ALANLARI
                },
            )
        with t4:
            gaz = metin_alanlari(GAZ_ALANLARI)
            paso_tipi = radyo("Paso özelliği", PASO_TIPI, "paso_tipi")
            yarma = radyo("Arkadan yarma", EVET_HAYIR, "arkadan_yarma")
            destek = radyo("Kök destek parçası", EVET_HAYIR, "kok_destek")
        with t5:
            isil = metin_alanlari(ISIL_ALANLAR)
        kaydet = st.form_submit_button("Formu kaydet", type="primary", disabled=kilitli)

    if not kaydet:
        return
    pasolar = pasolari_oku(tablo)
    hatalar = [aralik_hatasi("Kalınlık", kal_min, kal_max)]
    for i, x in enumerate(pasolar, start=1):
        for ad, alan in (("Akım", "akim"), ("Gerilim", "gerilim"), ("Hız", "hiz")):
            hatalar.append(aralik_hatasi(f"{i}. paso {ad}", x[f"{alan}_min"], x[f"{alan}_max"]))
    hatalar = [h for h in hatalar if h]
    if hatalar:
        for h in hatalar:
            st.error(h)
        return

    yeni_form = dict(form)
    yeni_form.update({**genel, **gaz, **isil})
    yeni_form.update(
        kalinlik_metni=kalinlik_metni,
        pasolar=pasolar,
        paso_tipi=paso_tipi,
        arkadan_yarma=yarma,
        kok_destek=destek,
    )
    try:
        for anahtar, dosya in yuklenen.items():
            if dosya is not None:
                yeni_form[anahtar] = cizim_yukle(p["id"], dosya)
        sonuc = (
            sb().table("prosedur")
            .update(
                {
                    "tur": tur,
                    "malzeme_grubu_id": malzeme_id,
                    "dolgu_malzemesi_id": dolgu_id,
                    "koruma_gazi_id": gaz_id,
                    "kalinlik_min_mm": kal_min,
                    "kalinlik_max_mm": kal_max,
                    "form": yeni_form,
                    **genel_araliklar(pasolar),
                }
            )
            .eq("id", p["id"])
            .execute()
            .data
        )
        if not sonuc:
            st.error("Kaydedilemedi: bu işlem için yetkiniz yok.")
            return
        if wpqr != wpqr_id:
            sb().table("prosedur_wpqr").delete().eq("prosedur_id", p["id"]).execute()
            if wpqr is not None:
                sb().table("prosedur_wpqr").insert({"prosedur_id": p["id"], "wpqr_id": wpqr}).execute()
    except Exception as e:
        st.error(f"Kaydedilemedi: {hata_metni(e)}")
        return
    bildir("Form kaydedildi.")


def cikti_bolumu(p, form, wpqr_no, k):
    st.markdown("**Çıktı**")
    anahtar = f"wps_excel_{p['id']}"
    if st.button("Excel çıktısını hazırla", key=f"haz_{p['id']}"):
        try:
            cizimler = {
                c: (resim_indir(form[c]) if form.get(c) else None) for c in ("cizim_agiz", "cizim_sira")
            }
            st.session_state[anahtar] = excel_uret(
                {
                    "prosedur": p,
                    "form": form,
                    "wpqr_no": wpqr_no,
                    "k": k,
                    "onaylayan": onaylayan_adi(p),
                    **cizimler,
                }
            )
        except Exception as e:
            st.error(f"Çıktı hazırlanamadı: {hata_metni(e)}")
    if anahtar in st.session_state:
        st.download_button(
            "Excel dosyasını indir",
            st.session_state[anahtar],
            file_name=f"{p['numara'].strip()}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key=f"indir_{p['id']}",
        )
        st.caption("Kayıttan sonra değişiklik yaptıysanız çıktıyı yeniden hazırlayın.")


def ekran():
    st.header("WPS-PWPS dökümanları")
    st.caption(
        "TEST/DEMO sürümü: gerçek standart değeri girmeyin. Aralıkları mühendis girer; "
        "program WPQR değerinden WPS aralığı hesaplamaz. Bir WPS tek WPQR'a dayanır."
    )
    if "wps_mesaj" in st.session_state:
        st.success(st.session_state.pop("wps_mesaj"))
    k_paneli()
    yazabilir = st.session_state["kullanici"]["rol"] in ("muhendis", "vekil")

    try:
        malzemeler = harita("malzeme_grubu", lambda s: f"{s['grup_kodu']} [{s['durum']}]")
        dolgular = harita(
            "dolgu_malzemesi",
            lambda s: f"{s['sinif']}" + (f", ⌀{s['cap_mm']} mm" if s["cap_mm"] is not None else ""),
        )
        gazlar = harita("koruma_gazi", lambda s: s["sinif"])
        wpqr_adlari = {w["id"]: w["numara"] for w in oku("wpqr")}
        prosedurler = sorted(oku("prosedur"), key=lambda p: p["numara"])
        baglar = {
            b["prosedur_id"]: b["wpqr_id"]
            for b in sayfalar_halinde("prosedur_wpqr", ["prosedur_id", "wpqr_id"])
        }
        k = k_degeri()
    except Exception:
        st.error("Veriler okunamadı. Tablo izinlerini kontrol edin.")
        return
    if prosedurler and "form" not in prosedurler[0]:
        st.error("Veritabanında 'form' sütunu yok. Önce SQL'i Supabase SQL Editor'de çalıştırın.")
        return

    if yazabilir:
        yeni_prosedur(prosedurler)
    if not prosedurler:
        st.info("Henüz prosedür yok.")
        return

    st.subheader("Kayıtlı prosedürler")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Numara": p["numara"],
                    "Rev": (p["form"] or {}).get("rev") or "0",
                    "Tür": p["tur"],
                    "Mekanizasyon": MEKANIZASYON_ADI.get(p["mekanizasyon"], p["mekanizasyon"]),
                    "Malzeme": (p["form"] or {}).get("malzeme") or "",
                    "Dayanak WPQR": wpqr_adlari.get(baglar.get(p["id"]), ""),
                    "Isı girdisi (kJ/mm)": aralik(
                        p.get("isi_girdisi_min_kj_mm"), p.get("isi_girdisi_max_kj_mm")
                    ),
                    "Durum": p["durum"],
                }
                for p in prosedurler
            ]
        ),
        hide_index=True,
    )

    st.subheader("WPS formu")
    etiketler = {p["id"]: f"{p['numara']} ({p['tur']}) — {p['durum']}" for p in prosedurler}
    if st.session_state.get("wps_secili") not in etiketler:
        st.session_state.pop("wps_secili", None)
    pid = st.selectbox(
        "Açılacak prosedür", list(etiketler), format_func=lambda i: etiketler[i], key="wps_secili"
    )
    p = next(x for x in prosedurler if x["id"] == pid)
    form = p["form"] or {}
    wpqr_id = baglar.get(pid)
    kilitli = not yazabilir or p["durum"] != "Taslak"
    if p["durum"] != "Taslak":
        st.info("Bu prosedür Taslak durumunda değil; form kilitli. Değişiklik için kopyasından yeni bir revizyon oluşturun.")

    form_duzenle(p, form, (malzemeler, dolgular, gazlar, wpqr_adlari), wpqr_id, k, kilitli)

    if form.get("pasolar"):
        st.markdown("**Paso ısı girdileri (kJ/mm)**")
        if k is None:
            st.warning("k katsayısı girilmediği için ısı girdisi hesaplanmıyor.")
        st.dataframe(
            pd.DataFrame(
                [
                    {"Paso": x.get("ad") or f"{i}. paso", "Isı girdisi": aralik(*isi_girdisi(x, k))
                     if None not in isi_girdisi(x, k) else ""}
                    for i, x in enumerate(form["pasolar"], start=1)
                ]
            ),
            hide_index=True,
        )
    durum_paneli(p, yazabilir)
    cikti_bolumu(p, form, wpqr_adlari.get(wpqr_id, ""), k)
