# Yedek Al sayfası (yalnızca kaynak mühendisi)

import io
import zipfile
from datetime import datetime, timezone

import pandas as pd
import streamlit as st

from ortak import sb

TABLOLAR = [
    "proje",
    "ust_komponent",
    "alt_komponent",
    "birlesim",
    "birlesim_prosedur",
    "birlesim_personel",
    "prosedur",
    "prosedur_wpqr",
    "wpqr",
    "wpqr_test",
    "personel",
    "personel_belgesi",
    "malzeme_grubu",
    "dolgu_malzemesi",
    "koruma_gazi",
    "kullanici",
    "vekil_yetki",
    "yetkinlik_kriteri",
    "vekil_yetkinlik",
    "onay_kaydi",
    "test_yontemi",
    "test_plani",
    "test_sonucu",
    "ayar",
]

# "id" sütunu olmayan tablolar için sıralama anahtarları
SIRALAMA = {
    "birlesim_prosedur": ["birlesim_id", "prosedur_id"],
    "birlesim_personel": ["birlesim_id", "personel_id"],
    "prosedur_wpqr": ["prosedur_id", "wpqr_id"],
    "vekil_yetki": ["kullanici_id"],
    "kullanici": ["id"],
    "ayar": ["anahtar"],
}

OKU_BENI = """KaynakCoPro V1.0 yedeği
Alınma zamanı (UTC): {zaman}

Bu dosyada her tablo ayrı bir CSV dosyasıdır (UTF-8, Excel'de Türkçe karakterler doğru açılır).

Önemli:
- Giriş hesapları (e-posta ve şifreler) bu yedeğe dahil değildir. Supabase'de Authentication bölümünden ayrıca yeniden oluşturulur.
- Veritabanı yapısı (tablolar, kurallar, izinler) bu yedekte yoktur; SQL kurulum betiğinde ayrıca saklanır.
- Bu dosya tüm proje, personel ve test verilerini içerir. Güvenli bir yerde saklayın; herkese açık bir GitHub deposuna yüklemeyin.
"""


def tabloyu_oku(tablo):
    anahtarlar = SIRALAMA.get(tablo, ["id"])
    satirlar = []
    baslangic = 0
    while True:
        sorgu = sb().table(tablo).select("*")
        for a in anahtarlar:
            sorgu = sorgu.order(a)
        parca = sorgu.range(baslangic, baslangic + 999).execute().data
        satirlar.extend(parca)
        if len(parca) < 1000:
            break
        baslangic += 1000
    return satirlar


def yedek_hazirla():
    tampon = io.BytesIO()
    ozet = []
    zaman = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        for tablo in TABLOLAR:
            try:
                satirlar = tabloyu_oku(tablo)
            except Exception:
                ozet.append({"Tablo": tablo, "Kayıt sayısı": None, "Durum": "⚠️ Okunamadı (tablo yok ya da izin yok)"})
                continue
            df = pd.DataFrame(satirlar)
            z.writestr(f"{tablo}.csv", df.to_csv(index=False).encode("utf-8-sig"))
            ozet.append({"Tablo": tablo, "Kayıt sayısı": len(satirlar), "Durum": "✅ Yedeklendi"})
        z.writestr("OKU_BENI.txt", OKU_BENI.format(zaman=zaman).encode("utf-8"))
    return tampon.getvalue(), pd.DataFrame(ozet), zaman


def ekran():
    st.header("Yedek Al")
    rol = st.session_state["kullanici"]["rol"]
    if rol != "muhendis":
        st.info("Bu sayfayı yalnızca kaynak mühendisi kullanabilir.")
        return

    st.caption(
        "Tüm tablolardaki verileri tek bir ZIP dosyası olarak indirir (her tablo ayrı CSV). "
        "Bilgisayarınıza program kurmanız gerekmez."
    )
    st.warning(
        "Yedek dosyası tüm proje, personel ve test verilerini içerir. Güvenli bir yerde saklayın; "
        "herkese açık GitHub deposuna yüklemeyin."
    )

    if st.button("Yedeği hazırla"):
        with st.spinner("Tablolar okunuyor..."):
            veri, ozet, zaman = yedek_hazirla()
        st.session_state["yedek"] = (veri, ozet, zaman)

    if "yedek" in st.session_state:
        veri, ozet, zaman = st.session_state["yedek"]
        st.success(f"Yedek hazır ({zaman} UTC).")
        st.dataframe(ozet, hide_index=True)
        damga = zaman.replace(" ", "_").replace(":", "-")
        st.download_button(
            "Yedeği indir (ZIP)",
            data=veri,
            file_name=f"kaynakcopro_yedek_{damga}.zip",
            mime="application/zip",
        )
        if ozet["Kayıt sayısı"].isna().any():
            st.warning(
                "Bazı tablolar okunamadı. Henüz oluşturulmamış bir tablo olabilir; "
                "olmayan tablolar için bu uyarı beklenen bir durumdur."
            )
