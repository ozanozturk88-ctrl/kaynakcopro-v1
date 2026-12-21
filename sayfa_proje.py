# Projeler sayfası

import pandas as pd
import streamlit as st

from ortak import oku, sb
from testdurum import isik, ozet, ozet_metni, testleri_yukle
from uyarilar import uyari_paneli
from proje_sil import proje_sil_bolumu


def hata_metni(e):
    return getattr(e, "message", None) or str(e)


def bildir(tur, metin):
    """Mesajı saklayıp sayfayı yeniler; böylece tablolar güncel görünür."""
    st.session_state["proje_mesaj"] = (tur, metin)
    st.rerun()


def ekran():
    st.header("Projeler")
    rol = st.session_state["kullanici"]["rol"]
    yazabilir = rol in ("muhendis", "vekil")

    mesaj = st.container()
    if "proje_mesaj" in st.session_state:
        tur, metin = st.session_state.pop("proje_mesaj")
        with mesaj:
            getattr(st, tur)(metin)

    # ------------------------------------------------------------ yeni proje
    kaydet = False
    if yazabilir:
        with st.expander("Yeni proje oluştur"):
            st.caption("Proje kodu (P-0000001 gibi) sistem tarafından otomatik ve benzersiz verilir.")
            with st.form("yeni_proje", clear_on_submit=True):
                ad = st.text_input("Proje adı (örnek: ETR600 tren koltuğu)")
                musteri = st.text_input("Müşteri")
                kaydet = st.form_submit_button("Projeyi oluştur")
    if kaydet:
        if not ad.strip():
            with mesaj:
                st.error("Proje adı zorunludur.")
        else:
            sonuc = None
            try:
                yanit = (
                    sb()
                    .table("proje")
                    .insert({"ad": ad.strip(), "musteri": musteri.strip() or None})
                    .execute()
                )
                kod = yanit.data[0]["kod"]
                sonuc = (
                    "success",
                    f"Proje oluşturuldu. Proje kodu: {kod}. Aşağıdaki 'Proje yapısı' bölümünden "
                    "üst kaynaklı komponenti ve alt kaynaklı grupları tanımlayın.",
                )
            except Exception as e:
                with mesaj:
                    st.error(f"Kaydedilemedi: {hata_metni(e)}")
            if sonuc:
                bildir(*sonuc)

    # ------------------------------------------------------------ liste
        uyari_paneli()
    st.subheader("Kayıtlı projeler")
    try:
        veri = oku("proje")
        ust = oku("ust_komponent")
        alt = oku("alt_komponent")
        kaynaklar = oku("birlesim")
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

    ust_of_proje = {}
    for u in ust:
        ust_of_proje.setdefault(u["proje_id"], []).append(u)
    alt_of_ust = {}
    for x in alt:
        alt_of_ust.setdefault(x["ust_komponent_id"], []).append(x)
    kaynak_sayisi = {}
    for k in kaynaklar:
        kaynak_sayisi[k["proje_id"]] = kaynak_sayisi.get(k["proje_id"], 0) + 1

    satirlar = []
    for x in veri:
        o = ozet(proje_testleri.get(x["id"], []))
        ustler = ust_of_proje.get(x["id"], [])
        alt_sayisi = sum(len(alt_of_ust.get(u["id"], [])) for u in ustler)
        satirlar.append(
            {
                "Proje kodu": x["kod"],
                "Proje adı": x["ad"],
                "Müşteri": x["musteri"],
                "Üst komponent": len(ustler),
                "Alt grup": alt_sayisi,
                "Kaynak": kaynak_sayisi.get(x["id"], 0),
                "Faz": x["faz"],
                "Durum": x["durum"],
                "Devreye alma testleri": isik(o),
                "Test özeti": ozet_metni(o),
            }
        )
    st.dataframe(pd.DataFrame(satirlar), hide_index=True)
        proje_sil_bolumu(veri, rol)

    # ------------------------------------------------------ proje yapısı
    st.subheader("Proje yapısı: üst kaynaklı komponentler ve alt kaynaklı gruplar")
    etiketler = {x["id"]: f"{x['kod']} — {x['ad']}" for x in veri}
    pid = st.selectbox(
        "Proje seçin",
        list(etiketler.keys()),
        format_func=lambda i: etiketler[i],
        key="yapi_proje",
    )
    ustler = sorted(ust_of_proje.get(pid, []), key=lambda u: u["no"])
    kaynak_of_alt = {}
    for k in kaynaklar:
        if k.get("alt_komponent_id") is not None:
            kaynak_of_alt[k["alt_komponent_id"]] = kaynak_of_alt.get(k["alt_komponent_id"], 0) + 1

    if not ustler:
        st.info("Bu projede henüz üst kaynaklı komponent tanımlanmamış.")
    for u in ustler:
        altlar = sorted(alt_of_ust.get(u["id"], []), key=lambda x: x["no"])
        with st.expander(f"{u['no']}. {u['ad']} — kod: {u['kod']} — {len(altlar)} alt grup", expanded=True):
            if altlar:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "No": x["no"],
                                "Alt grup": x["ad"],
                                "Kod": x["kod"],
                                "Kaynak sayısı": kaynak_of_alt.get(x["id"], 0),
                            }
                            for x in altlar
                        ]
                    ),
                    hide_index=True,
                )

    if not yazabilir:
        st.caption("Proje yapısını yalnızca mühendis ve vekil düzenleyebilir.")
        return

    # ------------------------------------------------ yeni üst komponent
    ust_kaydet = False
    with st.expander("Yeni üst kaynaklı komponent ekle"):
        n = st.selectbox(
            "Bu üst kaynaklı komponente ait kaç kaynaklı alt grup var?",
            list(range(1, 101)),
            key=f"uk_n_{pid}",
        )
        with st.form(f"ust_form_{pid}_{n}", clear_on_submit=True):
            c1, c2 = st.columns(2)
            ust_ad = c1.text_input("Üst kaynaklı komponent adı (örnek: X projesi koltuğu)")
            ust_kod = c2.text_input("Üst komponent kodu (örnek: d12345)")
            st.markdown("**Alt kaynaklı grupların adı ve kodu** (örnek: Arkalık – a1234)")
            alt_girdileri = []
            for i in range(1, n + 1):
                a1, a2 = st.columns(2)
                alt_girdileri.append(
                    (
                        a1.text_input(f"{i}. alt grup adı", key=f"uk_ad_{pid}_{n}_{i}"),
                        a2.text_input(f"{i}. alt grup kodu", key=f"uk_kod_{pid}_{n}_{i}"),
                    )
                )
            ust_kaydet = st.form_submit_button("Üst komponenti ve alt grupları kaydet")
    if ust_kaydet:
        if not ust_ad.strip() or not ust_kod.strip():
            st.error("Üst komponentin adı ve kodu zorunludur.")
        elif any(not a.strip() or not k.strip() for a, k in alt_girdileri):
            st.error("Tüm alt grupların adını ve kodunu yazın.")
        else:
            sonuc = None
            try:
                yeni = (
                    sb()
                    .table("ust_komponent")
                    .insert({"proje_id": pid, "ad": ust_ad.strip(), "kod": ust_kod.strip()})
                    .execute()
                    .data[0]
                )
                sb().table("alt_komponent").insert(
                    [
                        {
                            "ust_komponent_id": yeni["id"],
                            "no": i,
                            "ad": a.strip(),
                            "kod": k.strip(),
                        }
                        for i, (a, k) in enumerate(alt_girdileri, start=1)
                    ]
                ).execute()
                sonuc = (
                    "success",
                    f"'{ust_ad.strip()}' ve {len(alt_girdileri)} alt grup kaydedildi. "
                    "Kaynakları Proje Kaynak Haritası sayfasından ekleyin.",
                )
            except Exception as e:
                st.error(f"Kaydedilemedi (kodlar aynı projede tekrar edemez): {hata_metni(e)}")
            if sonuc:
                bildir(*sonuc)

    # ------------------------------------------ ad ve kod düzenle
    if ustler:
        dz_kaydet = False
        with st.expander("Ad ve kod düzenle / alt grup ekle"):
            ust_etiketleri = {u["id"]: f"{u['no']}. {u['ad']} ({u['kod']})" for u in ustler}
            uid = st.selectbox(
                "Üst kaynaklı komponent",
                list(ust_etiketleri.keys()),
                format_func=lambda i: ust_etiketleri[i],
                key=f"dz_ust_{pid}",
            )
            secili_ust = next(u for u in ustler if u["id"] == uid)
            mevcutlar = sorted(alt_of_ust.get(uid, []), key=lambda x: x["no"])
            with st.form(f"dz_form_{uid}"):
                d1, d2 = st.columns(2)
                yeni_ust_ad = d1.text_input("Üst komponent adı", value=secili_ust["ad"], key=f"dz_uad_{uid}")
                yeni_ust_kod = d2.text_input("Üst komponent kodu", value=secili_ust["kod"], key=f"dz_ukod_{uid}")
                yeni_alt = {}
                for x in mevcutlar:
                    e1, e2 = st.columns(2)
                    yeni_alt[x["id"]] = (
                        e1.text_input(f"{x['no']}. alt grup adı", value=x["ad"], key=f"dz_ad_{x['id']}"),
                        e2.text_input(f"{x['no']}. alt grup kodu", value=x["kod"], key=f"dz_kod_{x['id']}"),
                    )
                f1, f2 = st.columns(2)
                ek_ad = f1.text_input("Yeni alt grup adı (isteğe bağlı)", key=f"dz_ekad_{uid}")
                ek_kod = f2.text_input("Yeni alt grup kodu", key=f"dz_ekkod_{uid}")
                dz_kaydet = st.form_submit_button("Değişiklikleri kaydet")
        if dz_kaydet:
            sonuc = None
            try:
                if (yeni_ust_ad.strip(), yeni_ust_kod.strip()) != (secili_ust["ad"], secili_ust["kod"]):
                    if yeni_ust_ad.strip() and yeni_ust_kod.strip():
                        sb().table("ust_komponent").update(
                            {"ad": yeni_ust_ad.strip(), "kod": yeni_ust_kod.strip()}
                        ).eq("id", uid).execute()
                degisen = 0
                for x in mevcutlar:
                    ad_y, kod_y = yeni_alt[x["id"]]
                    if ad_y.strip() and kod_y.strip() and (ad_y.strip(), kod_y.strip()) != (x["ad"], x["kod"]):
                        sb().table("alt_komponent").update(
                            {"ad": ad_y.strip(), "kod": kod_y.strip()}
                        ).eq("id", x["id"]).execute()
                        degisen += 1
                eklenen = 0
                if ek_ad.strip() or ek_kod.strip():
                    if not (ek_ad.strip() and ek_kod.strip()):
                        raise ValueError("Yeni alt grup için hem ad hem kod yazın.")
                    sonraki = max([x["no"] for x in mevcutlar], default=0) + 1
                    sb().table("alt_komponent").insert(
                        {"ust_komponent_id": uid, "no": sonraki, "ad": ek_ad.strip(), "kod": ek_kod.strip()}
                    ).execute()
                    eklenen = 1
                sonuc = ("success", f"Güncellendi: {degisen} alt grup değişti, {eklenen} alt grup eklendi.")
            except Exception as e:
                st.error(f"Güncellenemedi: {hata_metni(e)}")
            if sonuc:
                bildir(*sonuc)
