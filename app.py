# KaynakCoPro V1.0 - TEST/DEMO sürümü
# Ana dosya: giriş kontrolü ve sayfa menüsü. Her sayfa kendi dosyasındadır.

import streamlit as st

st.set_page_config(page_title="KaynakCoPro V1.0 (DEMO)", page_icon="🔧", layout="wide")

import sayfa_birlesim
import sayfa_genel_bakis
import sayfa_kitap
import sayfa_kullanici
import sayfa_personel
import sayfa_proje
import sayfa_prosedur
import sayfa_testler
import sayfa_wpqr
import sayfa_yedek
from ortak import ROL_ADI, giris_ekrani, sb

# Menüye yeni sayfa eklemek için buraya bir satır eklenir.
SAYFALAR = {
    "Kaynakhaneye Genel Bakış": sayfa_genel_bakis.ekran,
    "Projeler": sayfa_proje.ekran,
    "Proje Kaynak Haritası": sayfa_birlesim.ekran,
    "WPS-PWPS dökümanları": sayfa_prosedur.ekran,
    "WPQR dökümanları": sayfa_wpqr.ekran,
    "WQT ve Personel dökümanları": sayfa_personel.ekran,
    "Testler (Tahribatlı-Tahribatsız)": sayfa_testler.ekran,
    "Kaynak Kitabı": sayfa_kitap.ekran,
    "Kullanıcılar": sayfa_kullanici.ekran,
    "Yedek Al": sayfa_yedek.ekran,
}


# Menü altına yazılan kısa açıklama ve "nasıl kullanılır" taslak talimatı.
# Talimatlar taslaktır; ileride ayrıntılandırılacak.
MENU_BILGI = {
    "Kaynakhaneye Genel Bakış": (
        "Proje, personel, WPQR ve WPS durumunu tek bakışta görün.",
        "1. Üstteki sekmelerden konuyu seçin.\n2. Tabloda bir satıra tıklayın, ayrıntısı altında açılır.\n"
        "3. Işıklar: 🟢 hazır, 🟡 bekliyor, 🔴 sorunlu, ⚪ bilgi yok.",
    ),
    "Projeler": (
        "Projeleri görün, yeni proje ekleyin, test durumunu izleyin.",
        "1. 'Yeni proje' bölümünden proje ekleyin.\n2. Listede her projenin devreye alma test ışığına bakın.",
    ),
    "Proje Kaynak Haritası": (
        "Projenin kaynaklarını (W1, W2...), WPS/WPQR ve makine bilgilerini yönetin.",
        "1. Proje seçin.\n2. 'Yeni kaynak ekle' ile kaynak ekleyin.\n3. 'Kaynağı düzenle' ile bilgileri değiştirin.\n"
        "4. Test Nr yanındaki ışık test sonucunu gösterir.",
    ),
    "WPS-PWPS dökümanları": (
        "pWPS ve WPS kayıtlarını, parametre aralıklarını ve ısı girdisini yönetin.",
        "1. Gerekirse üstteki bölümden k katsayısını girin (yalnızca mühendis).\n"
        "2. 'Yeni prosedür' ile kayıt ekleyin; ısı girdisi otomatik hesaplanır.\n3. Dayanak WPQR'ı bağlayın.",
    ),
    "WPQR dökümanları": (
        "WPQR kayıtlarını ve test sonuçlarını yönetin.",
        "1. 'Yeni WPQR' ile kayıt ekleyin (ısı girdisi elle girilir).\n2. Alttaki bölümden WPQR'a test sonucu ekleyin.",
    ),
    "WQT ve Personel dökümanları": (
        "Personeli ve belge geçerlilik tarihlerini yönetin.",
        "1. 'Yeni personel' ile kişi ekleyin.\n2. Kişiyi seçip belgesini ekleyin.\n"
        "3. Geçerlilik durumu belge tarihine göre otomatik görünür.",
    ),
    "Testler (Tahribatlı-Tahribatsız)": (
        "Devreye alma, seri üretim ve yıllık testleri planlayın; sonuçları girin ve onaylayın.",
        "1. Mühendis: 'Test iste' ile testleri isteyin.\n2. İnspektör: sonucu girin (Tümünü seç ile toplu) ve onaya sunun.\n"
        "3. Mühendis: 'Onay bekleyen sonuçlar'dan açıklama yazarak onaylayın ya da reddedin.\n"
        "4. İnspektör: reddedilenleri '4. Reddedilenler' sekmesinde düzeltip yeniden sunar.",
    ),
    "Kaynak Kitabı": (
        "Seçilen proje için PDF kaynak kitabı hazırlayın ve arşivleyin.",
        "1. Proje (ve gerekirse varyant) seçin.\n2. 'Kaynak kitabını hazırla'ya basın; eksik noktaları kontrol edin.\n"
        "3. PDF'i indirin ya da 'Arşive kaydet' ile revizyonlu kopyasını saklayın.",
    ),
    "Kullanıcılar": (
        "Kullanıcıları ve rollerini görüntüleyin.",
        "Bu sayfa yalnızca görüntüleme içindir; kullanıcı yönetimi sonraki adımda eklenecek.",
    ),
    "Yedek Al": (
        "Tüm verileri ZIP dosyası olarak indirin (yalnızca kaynak mühendisi).",
        "1. 'Yedeği hazırla' düğmesine basın.\n2. Tablo özetini kontrol edin.\n"
        "3. 'Yedeği indir (ZIP)' ile dosyayı güvenli bir yere kaydedin.",
    ),
}


def menuler(rol):
    """Her rolün göreceği menüler. Menüyü gizlemek kullanım kolaylığıdır; gerçek erişim
    kısıtı veritabanı izinleriyle ayrıca yazılır."""
    if rol == "muhendis":
        return list(SAYFALAR.keys())
    if rol == "vekil":
        return [a for a in SAYFALAR if a != "Yedek Al"]
    if rol == "inspektor":
        return ["Testler (Tahribatlı-Tahribatsız)", "Proje Kaynak Haritası"]
    # İleride: "uretim" rolü yalnızca onaylı WPS ve makine job numaralarını görecek.
    return []


def ana():
    if "kullanici" not in st.session_state:
        giris_ekrani()
        return

    k = st.session_state["kullanici"]
    adlar = menuler(k["rol"])
    if not adlar:
        st.warning("Bu rol için tanımlı bir menü yok. Kaynak mühendisine başvurun.")
        return
    with st.sidebar:
        st.markdown(f"**{k['ad_soyad']}**")
        st.caption(ROL_ADI.get(k["rol"], k["rol"]))
        st.caption("TEST/DEMO sürümü")
        try:
            sayfa = st.radio(
                "Sayfa", adlar, captions=[MENU_BILGI.get(a, ("", ""))[0] for a in adlar]
            )
        except TypeError:
            sayfa = st.radio("Sayfa", adlar)
        with st.expander("ℹ️ Bu sayfa nasıl kullanılır?"):
            st.markdown(MENU_BILGI.get(sayfa, ("", "Kullanım talimatı ileride eklenecek."))[1])
            st.caption("Kullanım talimatı taslaktır; ileride ayrıntılandırılacak.")
        if st.button("Çıkış"):
            try:
                sb().auth.sign_out()
            except Exception:
                pass
            st.session_state.clear()
            st.rerun()

    SAYFALAR[sayfa]()


ana()
