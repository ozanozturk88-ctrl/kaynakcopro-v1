# WPS-PWPS dökümanları sayfası

import base64
import json
import re
import uuid
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from ortak import MEKANIZASYON_ADI, harita, oku, sb
from teknik_resim import BUCKET, resim_indir
from uyum import gruplar, kontrol, uygun_mu
from varyant import sayfalar_halinde
from wps_form import (
    PASO_ALANLARI,
    excel_uret,
    form_mm_sn,
    genel_araliklar,
    olculer,
)
from wps_yukle import dosya_oku, numara_anahtari, wpqr_bul, wpqr_numarasi

wps_editor = components.declare_component(
    "wps_editor", path=str(Path(__file__).parent / "wps_editor")
)

TUR_SECENEKLERI = ["pWPS", "WPS"]


def aralik(alt, ust):
    if alt is None and ust is None:
        return ""
    sol = "?" if alt is None else f"{round(alt, 3):g}"
    sag = "?" if ust is None else f"{round(ust, 3):g}"
    return f"{sol} – {sag}"


def hiz_aralik(alt, ust):
    """Veritabanındaki mm/dk değerlerini mm/sn olarak gösterir."""
    return aralik(*(None if x is None else round(x / 60, 2) for x in (alt, ust)))


def listeler_oku():
    """Açılır listeler; kaynak yöntemleri Kaynak Haritası'ndaki listeden gelir."""
    listeler = json.loads(
        (Path(__file__).parent / "wps_listeler.json").read_text(encoding="utf-8")
    )
    try:
        secenekler = sorted(oku("secenek"), key=lambda s: (s["sira"], s["id"]))
        yontemler = [s["deger"] for s in secenekler if s["kategori"] == "kaynak_yontemi"]
    except Exception:
        yontemler = []
    listeler["yontem"] = yontemler or listeler["yontem_yedek"]
    return listeler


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
            "Formül: Q = k × U × I / (v × 1000)  [kJ/mm]  "
            "(U: gerilim V, I: akım A, v: ilerleme hızı mm/sn). "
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
                yeni_k = st.text_input("Yeni k değeri (0 ile 1 arası; virgül ya da nokta)")
                dogrulandi = st.checkbox("Bu değeri kendi standardımdan doğruladım")
                kaydet_k = st.form_submit_button("k değerini kaydet")
            if kaydet_k:
                try:
                    yeni_k = float(yeni_k.strip().replace(",", "."))
                except ValueError:
                    yeni_k = None
                if yeni_k is None or not 0 < yeni_k <= 1:
                    st.error("k için 0 ile 1 arasında bir sayı girin.")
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
                        st.success("k değeri kaydedildi.")
                    except Exception as e:
                        st.error(f"k değeri kaydedilemedi: {getattr(e, 'message', None) or e}")
        else:
            st.caption("k değerini yalnızca kaynak mühendisi değiştirebilir.")


DURUM_SIRASI = ["Taslak", "İncelemede", "Onaylandı", "Yürürlükte", "Geçersiz"]

def hata_metni(e):
    return getattr(e, "message", None) or str(e)


def k_degeri():
    satir = sb().table("ayar").select("*").eq("anahtar", "isi_girdisi_k").execute().data
    return satir[0]["deger"] if satir else None


def bildir(metin):
    st.session_state["wps_mesaj"] = metin
    # Durum değişince listedeki etiket de değişir; açık prosedür seçili kalsın
    if "wps_son" in st.session_state:
        st.session_state.setdefault("wps_sonraki", st.session_state["wps_son"])
    st.session_state["wps_ver"] = st.session_state.get("wps_ver", 0) + 1
    st.rerun()


def sayiya(x, ad):
    if x is None or str(x).strip() == "":
        return None
    try:
        deger = float(str(x).strip().replace(",", "."))
    except ValueError:
        raise ValueError(f"{ad}: '{x}' sayı değil.")
    if deger < 0:
        raise ValueError(f"{ad}: eksi değer olamaz.")
    return deger


def pasolari_oku(satirlar):
    pasolar = []
    for i, satir in enumerate(satirlar, start=1):
        paso = {}
        for a, baslik, sayi in PASO_ALANLARI:
            x = satir.get(a)
            if sayi:
                paso[a] = sayiya(x, f"{i}. paso {baslik}")
            else:
                paso[a] = str(x or "").strip() or None
        if any(v is not None for v in paso.values()):
            pasolar.append(paso)
    return pasolar


def dosya_yukle(yol, veri, tur):
    sb().storage.from_(BUCKET).upload(yol, veri, {"content-type": tur})
    return yol


def veri_adresi(yol):
    try:
        return "data:image/png;base64," + base64.b64encode(resim_indir(yol)).decode()
    except Exception:
        return None


def form_duzenle(p, form, listeler, wpqr_id, k, kilitli):
    """Excel görünümlü form. Kaydet'e basılınca veriyi yazar."""
    malzemeler, wpqr_adlari = listeler
    ver = st.session_state.get("wps_ver", 0)
    baslangic = dict(form)
    if not baslangic.get("pasolar"):  # eski kayıtlar: mevcut aralıklardan tek paso
        baslangic["pasolar"] = [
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
        baslangic.pop("hiz_birimi", None)
    baslangic = form_mm_sn(baslangic)
    baslangic = dict(baslangic)
    baslangic["mekanizasyon"] = "Robot" if p["mekanizasyon"] == "robot" else "Manuel"
    baslangic["yontem"] = re.sub(r"\s*-\s*(ROBOT|MANUEL)\s*$", "", str(baslangic.get("yontem") or ""), flags=re.I)

    def yaz_sayi(x):
        return "" if x is None else f"{x:g}"

    if "t1" not in baslangic:
        baslangic["t1"] = yaz_sayi(p.get("kalinlik_min_mm"))
        baslangic["t2"] = yaz_sayi(p.get("kalinlik_max_mm"))
    if "a_olcusu" not in baslangic:
        baslangic["a_olcusu"] = "-".join(
            dict.fromkeys(str(x) for x in (form.get("a_min"), form.get("a_max")) if x)
        )
    if not baslangic.get("grup"):
        baslangic["grup"] = ", ".join(gruplar(baslangic.get("malzeme_kapsam")))
    gelen = wps_editor(
        anahtar=f"{p['id']}_{ver}_{p['durum']}",
        numara=gorunen_numara(p),
        tur=p["tur"],
        form=baslangic,
        kilitli=kilitli,
        k=k,
        listeler=listeler_oku(),
        ek="ROBOT" if p["mekanizasyon"] == "robot" else "MANUEL",
        wpqr_id=wpqr_id,
        wpqrlar=sorted(wpqr_adlari.items(), key=lambda x: x[1]),
        malzeme_id=p.get("malzeme_grubu_id"),
        malzemeler=list(malzemeler.items()),
        kal_min=p.get("kalinlik_min_mm"),
        kal_max=p.get("kalinlik_max_mm"),
        onaylayan=onaylayan_adi(p),
        resimler={
            c: veri_adresi(form[c]) for c in ("cizim_agiz", "cizim_sira") if form.get(c)
        },
        key=f"editor_{p['id']}_{ver}",
        default=None,
    )
    if kilitli or not gelen or gelen["nonce"] == st.session_state.get("wps_nonce"):
        return
    st.session_state["wps_nonce"] = gelen["nonce"]
    try:
        yeni_form = dict(gelen["form"])
        pasolar = pasolari_oku(yeni_form.get("pasolar") or [])
        yeni_form["pasolar"] = pasolar
        yeni_form["hiz_birimi"] = "mm/sn"
        kal_min, kal_max, a_min, a_max = olculer(yeni_form)
        yeni_form["a_min"], yeni_form["a_max"] = a_min, a_max
        mek = "robot" if yeni_form.get("mekanizasyon") == "Robot" else "elde_torclu"
        hatalar = []
        for i, x in enumerate(pasolar, start=1):
            for ad, alan in (("Akım", "akim"), ("Gerilim", "gerilim"), ("Hız", "hiz")):
                hatalar.append(aralik_hatasi(f"{i}. paso {ad}", x[f"{alan}_min"], x[f"{alan}_max"]))
        hatalar = [h for h in hatalar if h]
        if hatalar:
            raise ValueError(" ".join(hatalar))
        for anahtar, adres in (gelen.get("resimler") or {}).items():
            if anahtar in ("cizim_agiz", "cizim_sira"):
                veri = base64.b64decode(adres.split(",", 1)[1])
                yeni_form[anahtar] = dosya_yukle(
                    f"wps/{p['id']}/{uuid.uuid4().hex}.png", veri, "image/png"
                )
        sonuc = (
            sb().table("prosedur")
            .update(
                {
                    "tur": gelen["tur"],
                    "mekanizasyon": mek,
                    "malzeme_grubu_id": next(
                        (i for i, ad in malzemeler.items() if ad.split(" [")[0] == yeni_form.get("grup")),
                        gelen["malzeme_id"],
                    ),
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
            raise ValueError("Bu işlem için yetkiniz yok.")
        if gelen["wpqr_id"] != wpqr_id:
            sb().table("prosedur_wpqr").delete().eq("prosedur_id", p["id"]).execute()
            if gelen["wpqr_id"] is not None:
                sb().table("prosedur_wpqr").insert(
                    {"prosedur_id": p["id"], "wpqr_id": gelen["wpqr_id"]}
                ).execute()
    except Exception as e:
        st.error(f"Kaydedilemedi: {hata_metni(e)} Düzeltip yeniden Kaydet'e basın.")
        return
    bildir("Form kaydedildi.")


# Dosyadaki birimden mm/sn'ye çarpan
HIZ_BIRIMI = {"mm/sn": 1.0, "mm/dk": 1 / 60, "cm/dk": 1 / 6}


def ice_aktar(kayit, carpan, wpqr_adlari, wpqr_ac, asil):
    """Okunan tek bir WPS'i kaydeder; sonuç cümlesini döner."""
    form = dict(kayit["form"])
    form["hiz_birimi"] = "mm/sn"
    form["a_min"], form["a_max"] = olculer(form)[2:]
    form["pasolar"] = [dict(x) for x in form["pasolar"]]
    for paso in form["pasolar"]:
        for a in ("hiz_min", "hiz_max"):
            if paso.get(a) is not None:
                paso[a] = round(paso[a] * carpan, 2)
    yeni = (
        sb().table("prosedur")
        .insert(
            {
                "numara": kayit["numara"],
                "tur": kayit["tur"],
                "mekanizasyon": kayit["mekanizasyon"],
                "form": form,
                "kalinlik_min_mm": olculer(form)[0],
                "kalinlik_max_mm": olculer(form)[1],
                **genel_araliklar(form["pasolar"]),
            }
        )
        .execute()
        .data[0]
    )
    notlar = []
    try:
        for anahtar in ("cizim_agiz", "cizim_sira"):
            if kayit[anahtar]:
                form[anahtar] = dosya_yukle(
                    f"wps/{yeni['id']}/{uuid.uuid4().hex}.png", kayit[anahtar], "image/png"
                )
        sb().table("prosedur").update({"form": form}).eq("id", yeni["id"]).execute()
    except Exception as e:
        notlar.append(f"çizim depolanamadı ({hata_metni(e)})")
    try:
        form["asil_dosya"] = dosya_yukle(
            f"wps/{yeni['id']}/asil_{uuid.uuid4().hex}.xlsx",
            asil,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        sb().table("prosedur").update({"form": form}).eq("id", yeni["id"]).execute()
    except Exception as e:
        notlar.append(f"asıl dosya arşivlenemedi ({hata_metni(e)})")

    yazilan = kayit["wpqr_no"]
    if yazilan and numara_anahtari(yazilan) not in ("N.A.", "-"):
        wid = wpqr_bul(yazilan, wpqr_adlari)
        try:
            if wid is None and wpqr_ac:
                proses = re.search(r"\d{3}", form.get("yontem") or "")
                wpqr = (
                    sb().table("wpqr")
                    .insert(
                        {
                            "numara": wpqr_numarasi(yazilan),
                            "proses": proses.group() if proses else "135",
                            "sonuc_ozeti": f"{kayit['numara']} dosyasından açıldı; bilgileri doldurulacak.",
                        }
                    )
                    .execute()
                    .data[0]
                )
                wid = wpqr["id"]
                wpqr_adlari[wid] = wpqr["numara"]
                notlar.append(f"yeni WPQR kaydı açıldı: {wpqr['numara']}")
            if wid is None:
                notlar.append(f"WPQR '{yazilan}' kayıtlarda yok, bağlanmadı")
            else:
                sb().table("prosedur_wpqr").insert({"prosedur_id": yeni["id"], "wpqr_id": wid}).execute()
                notlar.append(f"WPQR bağlandı: {wpqr_adlari[wid]}")
        except Exception as e:
            notlar.append(f"WPQR bağlanamadı ({hata_metni(e)})")
    else:
        notlar.append("dosyada WPQR numarası yok")
    return f"{kayit['numara']}: aktarıldı; " + "; ".join(notlar) + "."


def hazir_wps_yukle(prosedurler, wpqr_adlari):
    with st.expander("Hazır WPS dosyası yükle (Excel)"):
        st.caption(
            "Bu formdaki düzende .xlsx / .xlsm dosyaları tanınır; birden çok dosya seçebilirsiniz. "
            "PDF ve taranmış belge okunmaz. Aktarılan her WPS 'Taslak' olarak açılır."
        )
        sayac = st.session_state.get("wps_yukle_sayac", 0)
        dosyalar = st.file_uploader(
            "WPS dosyaları", type=["xlsx", "xlsm"], accept_multiple_files=True, key=f"wps_dosya_{sayac}"
        )
        for satir in st.session_state.get("wps_aktarim", []):
            st.write(satir)
        if not dosyalar:
            return
        mevcut = {numara_anahtari(p["numara"]) for p in prosedurler}
        hazir = []
        for i, d in enumerate(dosyalar):
            try:
                kayitlar = dosya_oku(d.getvalue())
            except Exception as e:
                st.error(f"{d.name}: okunamadı ({hata_metni(e)}).")
                continue
            if not kayitlar:
                st.error(f"{d.name}: WPS formu tanınmadı ('WPS No' ve paso tablosu bulunamadı).")
            for j, x in enumerate(kayitlar):
                st.markdown(f"**{x['numara'] or '(numara yok)'}** — {d.name}, sayfa {x['sayfa']}")
                wid = wpqr_bul(x["wpqr_no"], wpqr_adlari)
                eslesme = (
                    f"kayıtlarda bulundu ({wpqr_adlari[wid]})" if wid else "kayıtlarda yok"
                )
                st.write(
                    f"WPQR: {x['wpqr_no'] or '-'} → {eslesme} · {len(x['form']['pasolar'])} paso · "
                    f"Çizim: {sum(1 for c in ('cizim_agiz', 'cizim_sira') if x[c])} adet"
                )
                for u in x["uyarilar"]:
                    st.warning(u)
                if not x["numara"]:
                    st.error("WPS numarası boş; aktarılmayacak.")
                    continue
                if numara_anahtari(x["numara"]) in mevcut:
                    st.info("Bu numara zaten kayıtlı; aktarılmayacak.")
                    continue
                mevcut.add(numara_anahtari(x["numara"]))
                hizlar = [
                    p[a] for p in x["form"]["pasolar"] for a in ("hiz_min", "hiz_max") if p[a] is not None
                ]
                birim = "mm/sn"
                if hizlar:
                    supheli = max(hizlar) < 30
                    birim = st.selectbox(
                        f"Dosyadaki hız değerleri ({min(hizlar):g} – {max(hizlar):g}) hangi birimde?",
                        list(HIZ_BIRIMI),
                        index=0 if supheli else 1,
                        key=f"birim_{sayac}_{i}_{j}",
                    )
                    if supheli:
                        st.caption("Değerler küçük olduğu için mm/sn önerildi; kontrol edin.")
                hazir.append((x, HIZ_BIRIMI[birim], d.getvalue()))
        if not hazir:
            return
        ac = st.checkbox(
            "Kayıtlarda olmayan WPQR numaraları için Taslak WPQR kaydı aç ve bağla",
            value=True,
            key=f"wpqr_ac_{sayac}",
        )
        if st.button(f"{len(hazir)} WPS'i içe aktar", type="primary"):
            sonuclar = []
            adlar = dict(wpqr_adlari)
            for x, carpan, asil in hazir:
                try:
                    sonuclar.append(ice_aktar(x, carpan, adlar, ac, asil))
                except Exception as e:
                    sonuclar.append(f"{x['numara']}: aktarılamadı ({hata_metni(e)}).")
            st.session_state["wps_aktarim"] = sonuclar
            st.session_state["wps_yukle_sayac"] = sayac + 1
            bildir("İçe aktarma tamamlandı; ayrıntı 'Hazır WPS dosyası yükle' bölümünde.")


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
                k: v for k, v in (eski.get("form") or {}).items() if k not in ("rev", "iwe_no", "asil_dosya", "numara_goster", "revizyon_gerekcesi")
            }
        try:
            yeni = sb().table("prosedur").insert(kayit).execute().data[0]
        except Exception as e:
            st.error(f"Oluşturulamadı (numara kullanılıyor olabilir): {hata_metni(e)}")
            return
        st.session_state["wps_sonraki"] = yeni["id"]
        bildir(f"{yeni['numara']} oluşturuldu (Taslak). Aşağıdan formu doldurun.")


DUZENLENEBILIR = ("Taslak", "İncelemede")


def eski_revizyon_durumu(p, prosedurler):
    """Aynı WPS'in eski revizyonları ve bunlara atanmış kaynak sayısı."""
    eskiler = [
        x for x in prosedurler if x["id"] < p["id"] and gorunen_numara(x) == gorunen_numara(p)
    ]
    idler = {x["id"] for x in eskiler}
    if not idler:
        return eskiler, 0
    baglar = sayfalar_halinde("birlesim_prosedur", ["birlesim_id", "prosedur_id"])
    return eskiler, sum(1 for b in baglar if b["prosedur_id"] in idler)


def durum_degistir(pid, hedef, gerekce):
    sb().rpc(
        "durum_gecis",
        {"p_tablo": "prosedur", "p_id": pid, "p_yeni": hedef, "p_gerekce": gerekce},
    ).execute()


def kaynaklari_tasi(p, eskiler, gerekce, gecersiz_yap):
    """Kaynakları yeni revizyona bağlar; istenirse eskiyi Geçersiz yapar. Sonuç cümlesi döner."""
    try:
        adet = sb().rpc("revizyon_uygula", {"p_yeni": str(p["id"]), "p_gerekce": gerekce}).execute().data
    except Exception as e:
        return f"Kaynaklar taşınamadı (wps_revizyon.sql çalıştırıldı mı?): {hata_metni(e)}"
    metin = f"{adet} kaynak yeni revizyona bağlandı."
    if gecersiz_yap:
        for x in eskiler:
            if x["durum"] != "Yürürlükte":
                continue
            try:
                durum_degistir(x["id"], "Geçersiz", gerekce)
                metin += f" {x['numara']} Geçersiz yapıldı."
            except Exception as e:
                metin += f" {x['numara']} Geçersiz yapılamadı: {hata_metni(e)}"
    return metin


def durum_paneli(p, yazabilir, prosedurler, wpqr_id, sorun=0):
    st.markdown(f"**Onay durumu:** {p['durum']}")
    sira = DURUM_SIRASI.index(p["durum"]) if p["durum"] in DURUM_SIRASI else None
    if not yazabilir or sira is None:
        return
    eskiler, bagli = eski_revizyon_durumu(p, prosedurler)
    if p["tur"] != "WPS":
        bagli = 0  # pWPS kaynaklara atanmaz

    # Onaylı revizyon, ama kaynaklar hâlâ eskisinde
    if p["durum"] in ("Onaylandı", "Yürürlükte") and bagli:
        with st.form(f"tasi_{p['id']}"):
            st.warning(
                f"{bagli} kaynak hâlâ eski revizyona atanmış. Yeni revizyon bu kaynakların "
                "tümü için geçerli olsun mu?"
            )
            gerekce = st.text_input("Gerekçe (zorunlu)", key=f"tasi_ger_{p['id']}")
            gecersiz = st.checkbox("Eski revizyon Geçersiz yapılsın", value=True, key=f"tasi_gec_{p['id']}")
            tasi = st.form_submit_button("Evet, tümüne uygula")
        if tasi:
            if not gerekce.strip():
                st.error("Gerekçe zorunludur.")
            else:
                bildir(kaynaklari_tasi(p, eskiler, gerekce.strip(), gecersiz))

    if sira + 1 >= len(DURUM_SIRASI):
        return
    hedef = DURUM_SIRASI[sira + 1]
    if hedef == "Yürürlükte":
        if p["tur"] == "WPS":
            st.info("WPS, Kaynak Haritası'nda bir kaynağa atandığında kendiliğinden yürürlüğe girer.")
        return
    if hedef == "Onaylandı" and p["tur"] == "WPS" and wpqr_id is None:
        st.error(
            "Bu WPS'e WPQR bağlanmadığı için onaylanamaz. Formdaki 'WPQR No' alanından "
            "seçip Kaydet'e basın."
        )
        return
    sor = hedef == "Onaylandı" and bagli > 0
    with st.form(f"durum_{p['id']}_{p['durum']}"):
        cevap, gecersiz = None, False
        if sor:
            cevap = st.radio(
                f"Yeni revizyon, eski revizyona atanmış {bagli} kaynağın tümü için geçerli olsun mu?",
                ["Evet", "Hayır"],
                index=None,
                horizontal=True,
            )
            gecersiz = st.checkbox("Cevap Evet ise eski revizyon Geçersiz yapılsın", value=True)
        uyumsuz_onay = True
        if hedef == "Onaylandı" and p["tur"] == "WPS" and sorun:
            uyumsuz_onay = st.checkbox(
                f"WPQR ile uyuşmayan {sorun} kriteri inceledim, yine de onaylıyorum"
            )
        gerekce = st.text_input("Gerekçe (zorunlu)")
        gecir = st.form_submit_button(f"'{hedef}' durumuna geçir")
    if not gecir:
        return
    if not gerekce.strip():
        st.error("Gerekçe zorunludur.")
        return
    if not uyumsuz_onay:
        st.error("Onaylamak için uyuşmayan kriterleri incelediğinizi işaretleyin.")
        return
    if sor and cevap is None:
        st.error("Kaynaklar için Evet ya da Hayır seçin.")
        return
    try:
        durum_degistir(p["id"], hedef, gerekce.strip())
    except Exception as e:
        st.error(f"Geçiş yapılamadı: {hata_metni(e)}")
        return
    metin = f"{p['numara']}: durum '{hedef}' oldu."
    if cevap == "Evet":
        metin += " " + kaynaklari_tasi(p, eskiler, gerekce.strip(), gecersiz)
    elif hedef == "Onaylandı":
        # Onaydan önce atanmış kaynağı varsa (eski kayıtlar) doğrudan yürürlüğe girer
        try:
            if sb().table("birlesim_prosedur").select("*").eq("prosedur_id", p["id"]).execute().data:
                durum_degistir(p["id"], "Yürürlükte", "Kaynağa atanmış WPS onaylandı")
                metin += " Kaynağa atanmış olduğu için yürürlüğe girdi."
        except Exception as e:
            metin += f" Yürürlüğe alınamadı: {hata_metni(e)}"
    bildir(metin)


def gorunen_numara(p):
    return (p.get("form") or {}).get("numara_goster") or p["numara"]


def revizyon_bolumu(p, prosedurler, wpqr_id):
    """Kilitli bir prosedürden yeni Taslak revizyon açar; eskisi aynen kalır."""
    form = p.get("form") or {}
    temel = gorunen_numara(p)
    kayitli = {x["numara"] for x in prosedurler}
    eski_rev = str(form.get("rev") or "0").strip()
    no = int(eski_rev) + 1 if eski_rev.isdigit() else 1
    while f"{temel}-R{no}" in kayitli:
        no += 1
    st.info(
        f"Bu prosedür '{p['durum']}' durumunda, form kilitli. Değiştirmek için yeni revizyon açın; "
        "bu kayıt aynen saklanır."
    )
    with st.form(f"revizyon_{p['id']}"):
        gerekce = st.text_input("Revizyon gerekçesi (zorunlu)")
        ac = st.form_submit_button(f"Rev. {no} olarak yeni Taslak aç")
    if not ac:
        return
    if not gerekce.strip():
        st.error("Revizyon gerekçesi zorunludur.")
        return
    yeni_form = {k: v for k, v in form.items() if k not in ("iwe_no", "asil_dosya")}
    yeni_form.update(numara_goster=temel, rev=str(no), revizyon_gerekcesi=gerekce.strip())
    kayit = {
        a: p.get(a)
        for a in (
            "tur", "mekanizasyon", "malzeme_grubu_id", "dolgu_malzemesi_id", "koruma_gazi_id",
            "kalinlik_min_mm", "kalinlik_max_mm", "akim_min_a", "akim_max_a",
            "gerilim_min_v", "gerilim_max_v", "hiz_min_mm_dk", "hiz_max_mm_dk",
        )
    }
    kayit.update(numara=f"{temel}-R{no}", form=yeni_form)
    try:
        yeni = sb().table("prosedur").insert(kayit).execute().data[0]
        if wpqr_id is not None:
            sb().table("prosedur_wpqr").insert({"prosedur_id": yeni["id"], "wpqr_id": wpqr_id}).execute()
    except Exception as e:
        st.error(f"Revizyon açılamadı: {hata_metni(e)}")
        return
    # Açılır listenin seçimi, liste çizilmeden önce (sonraki turda) değiştirilir
    st.session_state["wps_sonraki"] = yeni["id"]
    bildir(f"{temel} Rev. {no} açıldı (Taslak).")


def sil_bolumu(p, prosedurler):
    """Yürürlüğe girmemiş ve kaynağa bağlanmamış prosedürü siler (yalnızca mühendis)."""
    if st.session_state["kullanici"]["rol"] != "muhendis":
        return
    if not st.toggle("🗑️ Bu prosedürü silmek istiyorum", key=f"wps_sil_ac_{p['id']}"):
        return
    with st.container(border=True):
        if p["durum"] not in ("Taslak", "İncelemede", "Onaylandı"):
            st.info("Yürürlüğe girmiş prosedür silinemez.")
            return
        bagli = sb().table("birlesim_prosedur").select("*").eq("prosedur_id", p["id"]).execute().data
        if bagli:
            st.info(f"Bu prosedür projelerde {len(bagli)} kaynağa bağlı; silinemez.")
            return
        st.warning(f"{p['numara']} kalıcı olarak silinecek. Bu işlem geri alınamaz.")
        with st.form(f"wps_sil_form_{p['id']}"):
            gerekce = st.text_input("Silme gerekçesi (zorunlu)")
            onay = st.checkbox("Silmek istediğimi onaylıyorum")
            sil = st.form_submit_button("Kalıcı olarak sil")
        if not sil:
            return
        if not (onay and gerekce.strip()):
            st.error("Gerekçe yazın ve onay kutusunu işaretleyin.")
            return
        try:
            sb().rpc("prosedur_sil", {"p_id": str(p["id"]), "p_gerekce": gerekce.strip()}).execute()
        except Exception as e:
            st.error(f"Silinemedi (wps_duzeltme.sql çalıştırıldı mı?): {hata_metni(e)}")
            return
        # Başka revizyonların da kullandığı çizimler korunur
        anahtarlar = ("cizim_agiz", "cizim_sira", "asil_dosya")
        kullanilan = {
            (x.get("form") or {}).get(a) for x in prosedurler if x["id"] != p["id"] for a in anahtarlar
        }
        yollar = [(p.get("form") or {}).get(a) for a in anahtarlar]
        yollar = [y for y in yollar if y and y not in kullanilan]
        if yollar:
            try:
                sb().storage.from_(BUCKET).remove(yollar)
            except Exception:
                pass  # kayıt silindi; artık dosya depoda kalsa da kullanılmaz
        bildir(f"{p['numara']} silindi.")


def uyum_bolumu(p, w, k, baslik="WPS – WPQR karşılaştırması"):
    """Bağlı WPQR'ın özelliklerini WPS değerleriyle yan yana gösterir."""
    satirlar = kontrol(p, w, k)
    sorun = sum(1 for s in satirlar if not s[3])
    st.markdown(f"**{baslik}:** {w['numara']} (WPQR durumu: {w.get('durum') or '-'})")
    if sorun:
        st.warning(f"{sorun} kriter uyuşmuyor ya da bilgisi eksik. Aşağıdan inceleyin.")
    else:
        st.success("Tüm kriterler uyuşuyor. Son kararı inceleyerek siz verin.")
    st.dataframe(
        pd.DataFrame(
            [
                {"": "✅" if ok else "❌", "Kriter": ad, "WPS": a, "WPQR": b, "Not": n}
                for ad, a, b, ok, n in satirlar
            ]
        ),
        hide_index=True,
        width="stretch",
        height=36 * (len(satirlar) + 1),
    )
    return sorun


def cikti_bolumu(p, form, wpqr_no, k):
    st.markdown("**Çıktı**")
    if form.get("asil_dosya") and st.button("Yüklenen asıl dosyayı getir", key=f"asil_{p['id']}"):
        try:
            st.download_button(
                "Asıl dosyayı indir",
                sb().storage.from_(BUCKET).download(form["asil_dosya"]),
                file_name=f"{p['numara']}_asil.xlsx",
                key=f"asil_indir_{p['id']}",
            )
        except Exception as e:
            st.error(f"Dosya alınamadı: {hata_metni(e)}")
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
        wpqrlar = {w["id"]: w for w in oku("wpqr")}
        wpqr_adlari = {i: w["numara"] for i, w in wpqrlar.items()}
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
        hazir_wps_yukle(prosedurler, wpqr_adlari)
    if not prosedurler:
        st.info("Henüz prosedür yok.")
        return

    st.subheader("Kayıtlı prosedürler")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Numara": gorunen_numara(p),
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
    sonraki = st.session_state.pop("wps_sonraki", None)
    if sonraki in etiketler:
        st.session_state["wps_secili"] = sonraki
    if st.session_state.get("wps_secili") not in etiketler:
        st.session_state.pop("wps_secili", None)
    pid = st.selectbox(
        "Açılacak prosedür", list(etiketler), format_func=lambda i: etiketler[i], key="wps_secili"
    )
    st.session_state["wps_son"] = pid
    p = next(x for x in prosedurler if x["id"] == pid)
    form = p["form"] or {}
    wpqr_id = baglar.get(pid)
    kilitli = not yazabilir or p["durum"] not in DUZENLENEBILIR
    if p["durum"] not in DUZENLENEBILIR:
        if yazabilir:
            revizyon_bolumu(p, prosedurler, wpqr_id)
        else:
            st.info("Bu prosedür onaylanmış durumda; form kilitli.")

    if k is None:
        st.warning("k katsayısı girilmediği için ısı girdisi hesaplanmıyor.")
    # WPQR listesinde yalnızca uygun olanlar (ve halen bağlı olan) sunulur
    uygunlar = {i: w["numara"] for i, w in wpqrlar.items() if uygun_mu(p, w, k)}
    secilebilir = dict(uygunlar)
    if wpqr_id in wpqr_adlari:
        secilebilir[wpqr_id] = wpqr_adlari[wpqr_id]
    if not kilitli:
        if wpqr_id in uygunlar:
            pass  # bağlı WPQR uygun; karşılaştırma formun altında
        elif uygunlar:
            st.success(
                f"Bu WPS'e uygun WPQR: {', '.join(uygunlar.values())}. Formdaki 'WPQR No' "
                "alanından seçip Kaydet'e basın."
            )
        else:
            st.warning(
                "Bu WPS değerlerine uygun WPQR bulunamadı. Formun altında en yakın WPQR ile "
                "farklar gösteriliyor. (Değişiklikten sonra önce Kaydet'e basın.)"
            )
            if wpqrlar:
                with st.expander("Neden uygun değil?"):
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {
                                    "WPQR": w["numara"],
                                    "Uyuşmayan ya da eksik": ", ".join(
                                        s[0] for s in kontrol(p, w, k) if not s[3]
                                    ),
                                }
                                for w in wpqrlar.values()
                            ]
                        ),
                        hide_index=True,
                    )
    form_duzenle(p, form, (malzemeler, secilebilir), wpqr_id, k, kilitli)
    sorun = uyum_bolumu(p, wpqrlar[wpqr_id], k) if wpqr_id in wpqrlar else 0
    if wpqr_id not in wpqrlar and not uygunlar and wpqrlar and not kilitli:
        en_yakin = min(wpqrlar.values(), key=lambda w: sum(not s[3] for s in kontrol(p, w, k)))
        uyum_bolumu(p, en_yakin, k, "En yakın WPQR (bağlı değil)")
    durum_paneli(p, yazabilir, prosedurler, wpqr_id, sorun)
    cikti_bolumu(p, form, wpqr_adlari.get(wpqr_id, ""), k)
    if yazabilir:
        sil_bolumu(p, prosedurler)
