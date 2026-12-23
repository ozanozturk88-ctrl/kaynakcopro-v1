# Proje silme (yalnızca kaynak mühendisi)

import pandas as pd
import streamlit as st

from ortak import oku, sb

BUCKET = "teknik-resimler"


def hata_metni(e):
    return getattr(e, "message", None) or str(e)


def proje_sil_bolumu(projeler, rol):
    """Projeler sayfasında, yalnızca kaynak mühendisine görünen proje silme bölümü."""
    if rol != "muhendis" or not projeler:
        return

    with st.expander("🗑️ Projeyi sil (yalnızca kaynak mühendisi)"):
        st.error(
            "Proje silme GERİ ALINAMAZ. Silmeden önce Yedek Al sayfasından yedek almanızı öneririm."
        )
        etiket = {p["id"]: f"{p['kod']} — {p['ad']}" for p in projeler}
        pid = st.selectbox(
            "Silinecek proje",
            list(etiket.keys()),
            format_func=lambda i: etiket[i],
            key="sil_proje",
        )
        proje = next(p for p in projeler if p["id"] == pid)

        try:
            ozet = sb().rpc("proje_sil_ozet", {"p_proje_id": pid}).execute().data
        except Exception as e:
            st.error(f"Silinecekler okunamadı (SQL çalıştırıldı mı?): {hata_metni(e)}")
            return

        st.markdown(
            f"**{proje['kod']} — {proje['ad']}** projesiyle birlikte şunlar kalıcı olarak silinir:\n"
            f"- {ozet['ust']} üst komponent, {ozet['alt']} alt grup\n"
            f"- {ozet['kaynak']} kaynak ve bunların WPS/personel atamaları\n"
            f"- {ozet['devreye_alma']} devreye alma testi (sonuçlarıyla), "
            f"{ozet['seri']} seri üretim plan satırı\n"
                        f"- {ozet['resim']} teknik resim (orijinal dosyalar dahil) ve resimlerdeki işaretler\n"
            f"- {ozet.get('kitap', 0)} arşivlenmiş kaynak kitabı (PDF)"
        )
        st.caption(
            "Silinmeyenler: onay kayıtları (kim, ne zaman, ne onayladı) arşivde kalır; WPS, WPQR ve "
            "personel kayıtları projeye bağlı olmadığı için silinmez; silme işlemi ayrıca kaydedilir."
        )

        kod_girdi = st.text_input(
            f"Onay için proje kodunu aynen yazın: {proje['kod']}", key=f"sil_kod_{pid}"
        )
        gerekce = st.text_input("Silme gerekçesi (zorunlu)", key=f"sil_ger_{pid}")
        anladim = st.checkbox(
            "Bu işlemin geri alınamayacağını anladım; gerekiyorsa önce yedek aldım.",
            key=f"sil_anladim_{pid}",
        )
        uygun = kod_girdi.strip() == proje["kod"] and gerekce.strip() != "" and anladim
        if st.button(
            "Projeyi kalıcı olarak sil",
            type="primary",
            disabled=not uygun,
            key=f"sil_btn_{pid}",
        ):
            try:
                sonuc = (
                    sb()
                    .rpc("proje_sil", {"p_proje_id": pid, "p_gerekce": gerekce.strip()})
                    .execute()
                    .data
                )
            except Exception as e:
                st.error(f"Proje silinemedi: {hata_metni(e)}")
                return
            yollar = (sonuc or {}).get("yollar") or []
            uyari = None
            if yollar:
                try:
                    sb().storage.from_(BUCKET).remove(yollar)
                except Exception as e:
                    uyari = (
                        "Proje silindi ancak bazı resim dosyaları depolamadan silinemedi: "
                        f"{hata_metni(e)}"
                    )
            st.session_state.pop("tr_onbellek", None)
            metin = f"{proje['kod']} projesi ve bağlı tüm kayıtlar silindi."
            st.session_state["proje_mesaj"] = (
                ("warning", f"{metin} {uyari}") if uyari else ("success", metin)
            )
            st.rerun()

        # ------------------------------------------------ silme kaydı
        st.markdown("**Silinen projelerin kaydı**")
        try:
            kayitlar = (
                sb()
                .table("silme_kaydi")
                .select("*")
                .order("zaman", desc=True)
                .limit(20)
                .execute()
                .data
            )
            adlar = {k["id"]: k["ad_soyad"] for k in oku("kullanici")}
        except Exception:
            st.caption("Silme kaydı okunamadı.")
            return
        if not kayitlar:
            st.caption("Henüz silinmiş proje yok.")
        else:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Tarih": (k["zaman"] or "")[:16].replace("T", " "),
                            "Proje kodu": k["proje_kodu"],
                            "Proje adı": k["proje_adi"],
                            "Müşteri": k["musteri"],
                            "Silinenler": k["ozet"],
                            "Gerekçe": k["gerekce"],
                            "Silen": adlar.get(k["silen_id"], ""),
                        }
                        for k in kayitlar
                    ]
                ),
                hide_index=True,
            )
