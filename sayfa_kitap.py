# Kaynak Kitabı sayfası: PDF kaynak kitabını hazırlama, indirme ve arşivleme

import uuid

import pandas as pd
import streamlit as st

from kaynak_kitabi import eksikler, pdf_uret, veri_topla
from ortak import oku, sb
from teknik_resim import BUCKET
from uyarilar import uyari_paneli


def hata_metni(e):
    return getattr(e, "message", None) or str(e)


def ekran():
    st.header("Kaynak Kitabı")
    st.caption(
        "Seçilen proje (ya da tek varyant) için kapak, ürün yapısı şeması, işaretli teknik resimler, "
        "kaynak listeleri, muayene sonuçları, kaynakçı belgeleri, WPS/WPQR bilgileri ve onay kayıtlarını "
        "içeren mavi-beyaz bir PDF sunum üretir. FAI, EN 15085 ve IRIS denetimlerinde kullanılabilecek "
        "bir kayıt dosyası ve dijital arşivdir."
    )
    kullanici = st.session_state["kullanici"]
    if kullanici["rol"] not in ("muhendis", "vekil"):
        st.info("Bu sayfayı yalnızca kaynak mühendisi ve vekili kullanabilir.")
        return

    try:
        projeler = oku("proje")
    except Exception:
        st.error("Projeler okunamadı. Tablo izinlerini kontrol edin.")
        return
    if not projeler:
        st.info("Önce bir proje oluşturun.")
        return
    etiket = {p["id"]: f"{p['kod']} — {p['ad']}" for p in projeler}
    pid = st.selectbox("Proje", list(etiket.keys()), format_func=lambda i: etiket[i], key="kitap_proje")
    proje = next(p for p in projeler if p["id"] == pid)

    try:
        ustler = sorted(
            sb().table("ust_komponent").select("*").eq("proje_id", pid).execute().data, key=lambda u: u["no"]
        )
    except Exception:
        ustler = []
    ust_id = 0
    if len(ustler) > 1:
        secenekler = [0] + [u["id"] for u in ustler]
        kapsam_adlari = {0: "Tüm proje (varyantlar bölüm bölüm; ortak alt gruplar bir kez)"}
        kapsam_adlari.update({u["id"]: f"Yalnızca {u['ad']} ({u['kod']})" for u in ustler})
        ust_id = st.selectbox("Kitabın kapsamı", secenekler, format_func=lambda i: kapsam_adlari[i], key=f"kitap_kapsam_{pid}")
    elif not ustler:
        st.warning("Bu projede henüz varyant (üst kaynaklı komponent) tanımlı değil; kitap boş olur.")

    uyari_paneli(pid)
    resimleri_ekle = st.checkbox("Teknik resimleri kitaba ekle", value=True, key=f"kitap_resim_{pid}")
    anahtar = f"kitap_{pid}_{ust_id}"

    if st.button("Kaynak kitabını hazırla", type="primary", key=f"kitap_hazirla_{anahtar}"):
        try:
            with st.spinner("Veriler toplanıyor ve kitap hazırlanıyor (teknik resim sayısına göre birkaç saniye sürebilir)..."):
                veri = veri_topla(pid, ust_id, resimleri_ekle)
                pdf = pdf_uret(veri, None, kullanici["ad_soyad"])
            st.session_state[anahtar] = {"veri": veri, "pdf": pdf}
        except Exception as e:
            st.error(f"Kitap hazırlanamadı: {hata_metni(e)}")

    hazir = st.session_state.get(anahtar)
    if hazir:
        v, pdf = hazir["veri"], hazir["pdf"]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Alt grup", len(v["gruplar"]))
        c2.metric("Kaynak sayısı", v["toplam_kaynak"])
        c3.metric("Toplam uzunluk (mm)", f"{v['toplam_uzunluk']:g}")
        c4.metric("PDF boyutu (MB)", f"{len(pdf) / 1048576:.1f}")
        notlar = eksikler(v)
        if notlar:
            with st.expander(f"⚠️ Kitapta eksik görünen / dikkat edilecek {len(notlar)} nokta", expanded=True):
                for n in notlar:
                    st.markdown(f"- {n}")
                st.caption(
                    "Bu liste yalnızca girilmemiş ya da bekleyen verileri gösterir; uygunluk kararı vermez. "
                    "Eksikleri tamamlayıp kitabı yeniden hazırlayabilirsiniz."
                )
        else:
            st.success("✅ Kitapta eksik görünen veri yok.")
        dosya_adi = f"kaynak_kitabi_{proje['kod']}" + (f"_{v['kapsam_metni'].split(': ')[-1].split(' (')[-1].rstrip(')')}" if ust_id else "")
        st.download_button(
            "PDF'i indir (önizleme, arşivlenmemiş)",
            data=pdf,
            file_name=f"{dosya_adi}_onizleme.pdf",
            mime="application/pdf",
            key=f"kitap_indir_{anahtar}",
        )

        st.markdown("**Arşive kaydet**")
        st.caption(
            "Arşive kaydedilen kitap, o günkü veri durumunun değişmez bir kopyasıdır (revizyon numaralı). "
            "Veriler sonradan değişse de arşivdeki kitap aynı kalır."
        )
        if st.button("Arşive kaydet (yeni revizyon)", key=f"kitap_arsivle_{anahtar}"):
            try:
                mevcut = (
                    sb()
                    .table("kaynak_kitabi")
                    .select("*")
                    .eq("proje_id", pid)
                    .eq("kapsam", v["kapsam_metni"])
                    .execute()
                    .data
                )
                revizyon = max([m["revizyon"] for m in mevcut], default=0) + 1
                arsiv_pdf = pdf_uret(v, revizyon, kullanici["ad_soyad"])
                yol = f"kitap/{pid}/{uuid.uuid4().hex}.pdf"
                sb().storage.from_(BUCKET).upload(yol, arsiv_pdf, {"content-type": "application/pdf"})
                sb().table("kaynak_kitabi").insert(
                    {
                        "proje_id": pid,
                        "ust_komponent_id": ust_id or None,
                        "kapsam": v["kapsam_metni"],
                        "revizyon": revizyon,
                        "dosya_yolu": yol,
                        "boyut_kb": round(len(arsiv_pdf) / 1024),
                        "ozet": f"{v['toplam_kaynak']} kaynak, {v['toplam_uzunluk']:g} mm, {len(v['gruplar'])} alt grup",
                    }
                ).execute()
                st.success(f"Arşive kaydedildi: {v['kapsam_metni']}, revizyon {revizyon}.")
                st.session_state[f"kitap_arsiv_pdf_{anahtar}"] = (revizyon, arsiv_pdf)
            except Exception as e:
                st.error(f"Arşive kaydedilemedi: {hata_metni(e)}")
        yeni = st.session_state.get(f"kitap_arsiv_pdf_{anahtar}")
        if yeni:
            st.download_button(
                f"Arşivlenen kitabı indir (Rev. {yeni[0]})",
                data=yeni[1],
                file_name=f"{dosya_adi}_rev{yeni[0]}.pdf",
                mime="application/pdf",
                key=f"kitap_indir_arsiv_{anahtar}",
            )

    # ---------------------------------------------------- arşivlenmiş kitaplar
    st.subheader("Arşivlenmiş kaynak kitapları")
    try:
        kayitlar = (
            sb()
            .table("kaynak_kitabi")
            .select("*")
            .eq("proje_id", pid)
            .order("zaman", desc=True)
            .execute()
            .data
        )
        kullanici_adlari = {k["id"]: k["ad_soyad"] for k in oku("kullanici")}
    except Exception:
        st.caption("Arşiv okunamadı (SQL çalıştırıldı mı?).")
        return
    if not kayitlar:
        st.caption("Bu projede henüz arşivlenmiş kitap yok.")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Kapsam": k["kapsam"],
                    "Revizyon": k["revizyon"],
                    "Tarih": (k["zaman"] or "")[:16].replace("T", " "),
                    "Hazırlayan": kullanici_adlari.get(k["olusturan_id"], ""),
                    "İçerik": k["ozet"],
                    "Boyut (KB)": k["boyut_kb"],
                }
                for k in kayitlar
            ]
        ),
        hide_index=True,
    )
    etiketler = {k["id"]: f"{k['kapsam']} — Rev. {k['revizyon']} ({(k['zaman'] or '')[:10]})" for k in kayitlar}
    secilen = st.selectbox("İndirilecek kitap", list(etiketler.keys()), format_func=lambda i: etiketler[i], key=f"kitap_arsiv_sec_{pid}")
    kayit = next(k for k in kayitlar if k["id"] == secilen)
    if st.button("İndirmeye hazırla", key=f"kitap_arsiv_hazirla_{pid}"):
        try:
            st.session_state[f"kitap_arsiv_veri_{secilen}"] = sb().storage.from_(BUCKET).download(kayit["dosya_yolu"])
        except Exception as e:
            st.error(f"Dosya okunamadı: {hata_metni(e)}")
    if f"kitap_arsiv_veri_{secilen}" in st.session_state:
        st.download_button(
            "PDF'i indir",
            data=st.session_state[f"kitap_arsiv_veri_{secilen}"],
            file_name=f"kaynak_kitabi_{proje['kod']}_rev{kayit['revizyon']}.pdf",
            mime="application/pdf",
            key=f"kitap_arsiv_indir_{secilen}",
        )
