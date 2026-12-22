# Projeler sayfası

import pandas as pd
import streamlit as st

from ortak import oku, sb
from proje_sil import proje_sil_bolumu
from testdurum import isik, ozet, ozet_metni, testleri_yukle
from uyarilar import uyari_paneli
from varyant import (
    sayfalar_halinde,
    uzunluk_toplami,
    varyant_baglari,
    varyant_gruplari,
)


def hata_metni(e):
    return getattr(e, "message", None) or str(e)


def bildir(tur, metin):
    """Mesajı saklayıp sayfayı yeniler; böylece tablolar güncel görünür."""
    st.session_state["proje_mesaj"] = (tur, metin)
    st.rerun()


def varyant_metni(n):
    return "Farklı varyant yok (tek ürün)" if n == 1 else f"{n} farklı varyant"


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
                varyant_sayisi = st.selectbox(
                    "Bu proje kaç farklı varyanta sahip üründen oluşuyor?",
                    list(range(1, 31)),
                    format_func=varyant_metni,
                )
                st.caption(
                    "Örnek: projede 3 farklı varyant varsa, her varyantta farklı sayıda kaynaklı alt "
                    "komponent olabilir. Varyantlar arasında ortak alt komponentler de olabilir "
                    "(aynı koda sahip alt grup ortaktır). Varyantları proje oluşturduktan sonra "
                    "'Proje yapısı' bölümünden tanımlarsınız."
                )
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
                    .insert(
                        {
                            "ad": ad.strip(),
                            "musteri": musteri.strip() or None,
                            "varyant_sayisi": varyant_sayisi,
                        }
                    )
                    .execute()
                )
                kod = yanit.data[0]["kod"]
                sonuc = (
                    "success",
                    f"Proje oluşturuldu. Proje kodu: {kod}. Aşağıdaki 'Proje yapısı' bölümünden "
                    "varyantları (üst kaynaklı komponentleri) ve alt kaynaklı grupları tanımlayın.",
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
        kaynaklar = sayfalar_halinde("birlesim", ["id"])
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
    ust_proje = {u["id"]: u["proje_id"] for u in ust}
    alt_sayisi = {}
    for x in alt:
        p = ust_proje.get(x["ust_komponent_id"])
        alt_sayisi[p] = alt_sayisi.get(p, 0) + 1
    kaynak_of_proje = {}
    for k in kaynaklar:
        kaynak_of_proje.setdefault(k["proje_id"], []).append(k)

    satirlar = []
    for x in veri:
        o = ozet(proje_testleri.get(x["id"], []))
        ks = kaynak_of_proje.get(x["id"], [])
        beklenen = x.get("varyant_sayisi") or 1
        tanimli = len(ust_of_proje.get(x["id"], []))
        satirlar.append(
            {
                "Proje kodu": x["kod"],
                "Proje adı": x["ad"],
                "Müşteri": x["musteri"],
                "Varyant (tanımlı / beklenen)": f"{tanimli} / {beklenen}"
                + (" ⚠️" if tanimli < beklenen else ""),
                "Alt grup": alt_sayisi.get(x["id"], 0),
                "Kaynak": len(ks),
                "Toplam uzunluk (mm)": uzunluk_toplami(ks) or None,
                "Faz": x["faz"],
                "Durum": x["durum"],
                "Devreye alma testleri": isik(o),
                "Test özeti": ozet_metni(o),
            }
        )
    st.dataframe(pd.DataFrame(satirlar), hide_index=True)

    proje_sil_bolumu(veri, rol)

    # ------------------------------------------------------ proje yapısı
    st.subheader("Proje yapısı: varyantlar ve alt kaynaklı gruplar")
    etiketler = {x["id"]: f"{x['kod']} — {x['ad']}" for x in veri}
    pid = st.selectbox(
        "Proje seçin",
        list(etiketler.keys()),
        format_func=lambda i: etiketler[i],
        key="yapi_proje",
    )
    proje = next(x for x in veri if x["id"] == pid)
    ustler = sorted(ust_of_proje.get(pid, []), key=lambda u: u["no"])
    ust_idleri = {u["id"] for u in ustler}
    altlar_proje = [a for a in alt if a["ust_komponent_id"] in ust_idleri]
    baglar_proje = varyant_baglari(list(ust_idleri))
    kaynak_of_alt = {}
    for k in kaynak_of_proje.get(pid, []):
        if k.get("alt_komponent_id") is not None:
            kaynak_of_alt.setdefault(k["alt_komponent_id"], []).append(k)
    ust_ad = {u["id"]: u["ad"] for u in ustler}
    beklenen = proje.get("varyant_sayisi") or 1

    if len(ustler) < beklenen:
        st.warning(
            f"⚠️ Bu proje {varyant_metni(beklenen).lower()} olarak tanımlandı; "
            f"{len(ustler)} varyant girilmiş. {beklenen - len(ustler)} varyant daha ekleyin."
        )
    elif len(ustler) > beklenen:
        st.info(
            f"Tanımlı varyant sayısı ({len(ustler)}) beklenenden ({beklenen}) fazla. "
            "Gerekirse beklenen sayıyı aşağıdan güncelleyin."
        )

    if not ustler:
        st.info("Bu projede henüz varyant (üst kaynaklı komponent) tanımlanmamış.")
    for u in ustler:
        gruplar = varyant_gruplari(ustler, altlar_proje, baglar_proje, u["id"])
        kaynak_sayisi = sum(len(kaynak_of_alt.get(g["id"], [])) for g in gruplar)
        uzunluk = sum(uzunluk_toplami(kaynak_of_alt.get(g["id"], [])) for g in gruplar)
        baslik = (
            f"{u['no']}. {u['ad']} — kod: {u['kod']} — {len(gruplar)} alt grup · "
            f"{kaynak_sayisi} kaynak · {uzunluk:g} mm"
        )
        with st.expander(baslik, expanded=True):
            if gruplar:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "No": g["no"],
                                "Alt grup": g["ad"],
                                "Kod": g["kod"],
                                "Kaynak sayısı": len(kaynak_of_alt.get(g["id"], [])),
                                "Toplam uzunluk (mm)": uzunluk_toplami(kaynak_of_alt.get(g["id"], []))
                                or None,
                                "Ortak olduğu varyantlar": ", ".join(
                                    ust_ad.get(v, "?") for v in g["_varyantlar"] if v != u["id"]
                                ),
                            }
                            for g in gruplar
                        ]
                    ),
                    hide_index=True,
                )
            else:
                st.warning("⚠️ Bu varyantta henüz alt grup yok.")

    if not yazabilir:
        st.caption("Proje yapısını yalnızca mühendis ve vekil düzenleyebilir.")
        return

    # ------------------------------------------ beklenen varyant sayısı
    with st.expander("Projenin varyant sayısını güncelle"):
        yeni_sayi = st.selectbox(
            "Bu proje kaç farklı varyanta sahip üründen oluşuyor?",
            list(range(1, 31)),
            index=beklenen - 1,
            format_func=varyant_metni,
            key=f"vs_{pid}",
        )
        if st.button("Varyant sayısını güncelle", key=f"vs_btn_{pid}"):
            try:
                sb().table("proje").update({"varyant_sayisi": yeni_sayi}).eq("id", pid).execute()
                bildir("success", "Varyant sayısı güncellendi.")
            except Exception as e:
                st.error(f"Güncellenemedi: {hata_metni(e)}")

    # ------------------------------------------------ yeni varyant
    tum_gruplar = varyant_gruplari(ustler, altlar_proje, baglar_proje, 0)
    ortak_etiketi = {g["id"]: f"{g['ad']} — {g['kod']}" for g in tum_gruplar}
    mevcut_kodlar = {g["kod"] for g in tum_gruplar}
    ust_kaydet = False
    with st.expander("Yeni varyant (üst kaynaklı komponent) ekle"):
        st.caption(
            "Farklı varyantı olmayan projede tek ürün için bir kez doldurun. Varyantta, başka bir "
            "varyantta zaten tanımlı ortak bir alt grup varsa listeden seçin (ortak olduğu kodundan "
            "anlaşılır: ad aynı olsa da kod farklıysa ayrı komponenttir). Yoksa yeni alt grubun adını "
            "ve kodunu yazın."
        )
        n = st.selectbox(
            "Bu varyantın kaç kaynaklı alt grubu var?",
            list(range(1, 101)),
            key=f"uk_n_{pid}",
        )
        with st.form(f"ust_form_{pid}_{n}", clear_on_submit=True):
            c1, c2 = st.columns(2)
            ust_ad_girdi = c1.text_input("Varyantın adı (örnek: Koltuk varyant 1)")
            ust_kod_girdi = c2.text_input("Varyantın kodu (örnek: d12345)")
            st.markdown("**Alt kaynaklı gruplar**")
            alt_girdileri = []
            for i in range(1, n + 1):
                a1, a2, a3 = st.columns([2, 2, 2])
                ortak = a1.selectbox(
                    f"{i}. alt grup: ortak olan (varsa)",
                    [None] + list(ortak_etiketi.keys()),
                    format_func=lambda x: "— yeni alt grup —" if x is None else ortak_etiketi[x],
                    key=f"uk_ortak_{pid}_{n}_{i}",
                )
                alt_girdileri.append(
                    (
                        ortak,
                        a2.text_input(f"{i}. yeni alt grup adı", key=f"uk_ad_{pid}_{n}_{i}"),
                        a3.text_input(f"{i}. yeni alt grup kodu", key=f"uk_kod_{pid}_{n}_{i}"),
                    )
                )
            ust_kaydet = st.form_submit_button("Varyantı ve alt grupları kaydet")
    if ust_kaydet:
        hata = None
        yeni_kodlar = []
        secilen_ortaklar = [o for o, _, _ in alt_girdileri if o]
        if not ust_ad_girdi.strip() or not ust_kod_girdi.strip():
            hata = "Varyantın adı ve kodu zorunludur."
        elif len(set(secilen_ortaklar)) != len(secilen_ortaklar):
            hata = "Aynı ortak alt grubu iki kez seçtiniz."
        else:
            for i, (ortak, a, k) in enumerate(alt_girdileri, start=1):
                if ortak:
                    continue
                if not a.strip() or not k.strip():
                    hata = f"{i}. satırda ortak bir alt grup seçin ya da yeni alt grubun adını ve kodunu yazın."
                    break
                if k.strip() in mevcut_kodlar or k.strip() in yeni_kodlar:
                    hata = (
                        f"'{k.strip()}' kodu bu projede zaten var. Aynı komponent ise {i}. satırda "
                        "ortak alt grup olarak seçin, farklı komponent ise farklı bir kod verin."
                    )
                    break
                yeni_kodlar.append(k.strip())
        if hata:
            st.error(hata)
        else:
            sonuc = None
            try:
                yeni = (
                    sb()
                    .table("ust_komponent")
                    .insert({"proje_id": pid, "ad": ust_ad_girdi.strip(), "kod": ust_kod_girdi.strip()})
                    .execute()
                    .data[0]
                )
                yeni_altlar = [
                    {"ust_komponent_id": yeni["id"], "no": i, "ad": a.strip(), "kod": k.strip()}
                    for i, (o, a, k) in enumerate(alt_girdileri, start=1)
                    if not o
                ]
                if yeni_altlar:
                    sb().table("alt_komponent").insert(yeni_altlar).execute()
                ortak_baglar = [
                    {"ust_komponent_id": yeni["id"], "alt_komponent_id": o, "no": i}
                    for i, (o, _, _) in enumerate(alt_girdileri, start=1)
                    if o
                ]
                if ortak_baglar:
                    sb().table("varyant_alt_komponent").insert(ortak_baglar).execute()
                sonuc = (
                    "success",
                    f"'{ust_ad_girdi.strip()}' varyantı kaydedildi: {len(yeni_altlar)} yeni alt grup, "
                    f"{len(ortak_baglar)} ortak alt grup. Kaynakları Proje Kaynak Haritası "
                    "sayfasından ekleyin.",
                )
            except Exception as e:
                st.error(f"Kaydedilemedi: {hata_metni(e)}")
            if sonuc:
                bildir(*sonuc)

    # ------------------------------------------ ad ve kod düzenle / alt grup ekle
    if ustler:
        dz_kaydet = False
        with st.expander("Varyant ve alt grup adı/kodu düzenle, alt grup ekle"):
            ust_etiketleri = {u["id"]: f"{u['no']}. {u['ad']} ({u['kod']})" for u in ustler}
            uid = st.selectbox(
                "Varyant",
                list(ust_etiketleri.keys()),
                format_func=lambda i: ust_etiketleri[i],
                key=f"dz_ust_{pid}",
            )
            secili_ust = next(u for u in ustler if u["id"] == uid)
            mevcutlar = varyant_gruplari(ustler, altlar_proje, baglar_proje, uid)
            bu_varyanta_eklenebilir = [g for g in tum_gruplar if uid not in g["_varyantlar"]]
            ek_etiketi = {g["id"]: f"{g['ad']} — {g['kod']}" for g in bu_varyanta_eklenebilir}
            with st.form(f"dz_form_{uid}"):
                d1, d2 = st.columns(2)
                yeni_ust_ad = d1.text_input("Varyant adı", value=secili_ust["ad"], key=f"dz_uad_{uid}")
                yeni_ust_kod = d2.text_input("Varyant kodu", value=secili_ust["kod"], key=f"dz_ukod_{uid}")
                yeni_alt = {}
                for x in mevcutlar:
                    e1, e2 = st.columns(2)
                    ortak_not = " (ortak: tüm varyantlarda değişir)" if x["_ortak"] else ""
                    yeni_alt[x["id"]] = (
                        e1.text_input(
                            f"{x['no']}. alt grup adı{ortak_not}", value=x["ad"], key=f"dz_ad_{uid}_{x['id']}"
                        ),
                        e2.text_input(
                            f"{x['no']}. alt grup kodu", value=x["kod"], key=f"dz_kod_{uid}_{x['id']}"
                        ),
                    )
                st.markdown("**Bu varyanta alt grup ekle**")
                f0, f1, f2 = st.columns(3)
                ek_ortak = f0.selectbox(
                    "Ortak olan (varsa)",
                    [None] + list(ek_etiketi.keys()),
                    format_func=lambda x: "— yeni alt grup —" if x is None else ek_etiketi[x],
                    key=f"dz_ekortak_{uid}",
                )
                ek_ad = f1.text_input("Yeni alt grup adı", key=f"dz_ekad_{uid}")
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
                if ek_ortak or ek_ad.strip() or ek_kod.strip():
                    sonraki = max(
                        [x["no"] for x in mevcutlar]
                        + [a["no"] for a in altlar_proje if a["ust_komponent_id"] == uid],
                        default=0,
                    ) + 1
                    if ek_ortak:
                        sb().table("varyant_alt_komponent").insert(
                            {"ust_komponent_id": uid, "alt_komponent_id": ek_ortak, "no": sonraki}
                        ).execute()
                        eklenen = 1
                    else:
                        if not (ek_ad.strip() and ek_kod.strip()):
                            raise ValueError("Yeni alt grup için hem ad hem kod yazın.")
                        sb().table("alt_komponent").insert(
                            {
                                "ust_komponent_id": uid,
                                "no": sonraki,
                                "ad": ek_ad.strip(),
                                "kod": ek_kod.strip(),
                            }
                        ).execute()
                        eklenen = 1
                sonuc = ("success", f"Güncellendi: {degisen} alt grup değişti, {eklenen} alt grup eklendi.")
            except Exception as e:
                st.error(f"Güncellenemedi (kodlar projede tekrar edemez): {hata_metni(e)}")
            if sonuc:
                bildir(*sonuc)
