# WPQR dökümanları sayfası: Excel görünümlü liste, Excel'den içe aktarma, Excel çıktısı

import re
import tempfile
import uuid
from pathlib import Path

import pandas as pd
import pypdfium2 as pdfium
import streamlit as st
import streamlit.components.v1 as components

from ortak import oku, sb
from sayfa_prosedur import listeler_oku
from teknik_resim import BUCKET, resim_indir
from varyant import sayfalar_halinde
from wpqr_form import SUTUNLAR, db_alanlari, excel_oku, excel_uret, satir_degerleri
from wps_yukle import numara_anahtari

# Bileşen klasörü çalışma anında oluşturulur (depoda klasör gerekmez)
_KLASOR = Path(tempfile.gettempdir()) / "kaynakcopro_wpqr_editor"
_KLASOR.mkdir(exist_ok=True)
(_KLASOR / "index.html").write_text(
    (Path(__file__).parent / "wpqr_editor.html").read_text(encoding="utf-8"), encoding="utf-8"
)
wpqr_editor = components.declare_component("wpqr_editor", path=str(_KLASOR))

EXCEL_TURU = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def hata_metni(e):
    return getattr(e, "message", None) or str(e)


def bildir(satirlar):
    st.session_state["wpqr_mesaj"] = satirlar
    st.session_state["wpqr_ver"] = st.session_state.get("wpqr_ver", 0) + 1
    st.rerun()


def idleri_bul():
    """Malzeme grubu ve gaz kayıtlarıyla eşleştirme (Genel Bakış bunları gösterir)."""
    gruplar = {s["grup_kodu"]: s["id"] for s in oku("malzeme_grubu")}
    gazlar = {str(s["sinif"]).replace(" ", ""): s["id"] for s in oku("koruma_gazi")}
    return gruplar, gazlar


def yaz(wid, v, gruplar, gazlar):
    """wid None ise yeni kayıt açar, değilse günceller."""
    kayit = db_alanlari(v)
    if kayit["liste"]["grup"] in gruplar:
        kayit["malzeme_grubu_id"] = gruplar[kayit["liste"]["grup"]]
    gaz = kayit["liste"]["gaz"].replace(" ", "")
    if gaz in gazlar:
        kayit["koruma_gazi_id"] = gazlar[gaz]
    if wid is None:
        sb().table("wpqr").insert(kayit).execute()
    elif not sb().table("wpqr").update(kayit).eq("id", wid).execute().data:
        raise ValueError("güncelleme yetkisi yok")


def listeler():
    l = listeler_oku()
    try:
        secenekler = sorted(oku("secenek"), key=lambda s: (s["sira"], s["id"]))
    except Exception:
        secenekler = []
    l["cins"] = [[s["deger"], ""] for s in secenekler if s["kategori"] == "malzeme_cinsi"]
    l["proses"] = [[str(y).split("(")[0].strip(), ""] for y in l["yontem"]]
    return l


def editor(wpqrlar, yazabilir):
    ver = st.session_state.get("wpqr_ver", 0)
    gelen = wpqr_editor(
        anahtar=f"{ver}_{len(wpqrlar)}",
        sutunlar=SUTUNLAR,
        listeler=listeler(),
        satirlar=[
            {"id": w["id"], "durum": w["durum"], "pdf": bool(w.get("pdf_yol")), "v": satir_degerleri(w)}
            for w in wpqrlar
        ],
        yazabilir=yazabilir,
        key=f"wpqr_editor_{ver}",
        default=None,
    )
    if not yazabilir or not gelen or gelen["nonce"] == st.session_state.get("wpqr_nonce"):
        return
    st.session_state["wpqr_nonce"] = gelen["nonce"]
    gruplar, gazlar = idleri_bul()
    hatalar, tamam = [], []
    for s in gelen["satirlar"]:
        if s["id"] is None and not any(str(x).strip() for x in s["v"].values()):
            continue
        ad = s["v"].get("wpqr_no") or "(WPQR NO boş satır)"
        try:
            yaz(s["id"], s["v"], gruplar, gazlar)
            tamam.append(ad)
        except Exception as e:
            hatalar.append(f"{ad}: {hata_metni(e)}")
    if hatalar:
        # Ekrandaki yazılanlar korunur; kaydedilenler için yeniden Kaydet güvenlidir
        for h in hatalar:
            st.error(h)
        if tamam:
            st.success(f"Kaydedilen: {', '.join(tamam)}. Sayfayı yenilemeden önce hatalı satırları not edin.")
        return
    bildir([f"{len(tamam)} WPQR kaydedildi."])


def ice_aktarma(wpqrlar):
    with st.expander("📥 Dolu WPQR listesini sürükleyip bırakın (Excel)"):
        sayac = st.session_state.get("wpqr_yukle", 0)
        dosyalar = st.file_uploader(
            "WPQR listesi (.xlsx / .xlsm)", type=["xlsx", "xlsm"], accept_multiple_files=True,
            key=f"wpqr_dosya_{sayac}",
        )
        if not dosyalar:
            return
        satirlar = []
        for d in dosyalar:
            try:
                okunan, uyarilar = excel_oku(d.getvalue())
            except Exception as e:
                st.error(f"{d.name}: okunamadı ({hata_metni(e)}).")
                continue
            if not okunan:
                st.error(f"{d.name}: 'WPQR NO' başlıklı dolu satır bulunamadı.")
            for u in uyarilar:
                st.warning(f"{d.name} — {u}")
            satirlar += okunan
        if not satirlar:
            return
        mevcut = {numara_anahtari(w["numara"]): w for w in wpqrlar}
        guncelle = st.checkbox(
            "Kayıtlı WPQR'ları da dosyadaki bilgilerle güncelle (boş açılmış kayıtlar her durumda doldurulur)",
            key=f"wpqr_gunc_{sayac}",
        )
        plan, gorulen, onizleme = [], set(), []
        for v in satirlar:
            a = numara_anahtari(v["wpqr_no"])
            w = mevcut.get(a)
            if a in gorulen:
                islem = "atlanacak: dosyada ikinci kez geçiyor"
            elif w is None:
                islem = "yeni eklenecek"
                plan.append((None, v))
            elif w["durum"] not in ("Taslak", "İncelemede"):
                islem = "atlanacak: onaylı kayıt"
            elif guncelle or not w.get("liste"):
                islem = "güncellenecek"
                # Dosyada boş olan hücre kayıtlı bilgiyi silmez
                eski = satir_degerleri(w)
                plan.append((w["id"], {k: x or eski.get(k, "") for k, x in v.items()}))
            else:
                islem = "atlanacak: zaten kayıtlı"
            gorulen.add(a)
            onizleme.append({"WPQR NO": v["wpqr_no"], "PWPS": v["pwps_no"], "Malzeme": v["cins"], "İşlem": islem})
        st.dataframe(pd.DataFrame(onizleme), hide_index=True)
        if plan and st.button(f"{len(plan)} WPQR'ı içe aktar", type="primary"):
            gruplar, gazlar = idleri_bul()
            sonuc, tamam = [], 0
            for wid, v in plan:
                try:
                    yaz(wid, v, gruplar, gazlar)
                    tamam += 1
                except Exception as e:
                    sonuc.append(f"{v['wpqr_no']}: aktarılamadı ({hata_metni(e)})")
            st.session_state["wpqr_yukle"] = sayac + 1
            bildir([f"{tamam} WPQR içe aktarıldı."] + sonuc)


# ------------------------------------------------------------ PDF belgeleri
def pdf_kaydet(wid, dosya):
    veri = dosya.getvalue()
    if not veri.startswith(b"%PDF"):
        raise ValueError("Dosya bir PDF değil.")
    if len(veri) > 50 * 1024 * 1024:
        raise ValueError("Dosya 50 MB sınırını aşıyor.")
    yol = f"wpqr/{wid}/{uuid.uuid4().hex}.pdf"
    sb().storage.from_(BUCKET).upload(yol, veri, {"content-type": "application/pdf"})
    if not sb().table("wpqr").update({"pdf_yol": yol}).eq("id", wid).execute().data:
        sb().storage.from_(BUCKET).remove([yol])
        raise ValueError("Güncelleme yetkisi yok.")


def dosyadan_wpqr(dosya_adi, wpqrlar):
    """Dosya adında WPQR numarası geçiyorsa kaydın kimliğini döner."""

    def duz(x):
        return re.sub(r"[/\\_]", "-", numara_anahtari(x))

    ad = duz(Path(dosya_adi).stem)
    bulunan = [
        w for w in wpqrlar
        if re.search(rf"(?<![A-Z0-9]){re.escape(duz(w['numara']))}(?![0-9])", ad)
    ]
    return max(bulunan, key=lambda w: len(w["numara"]))["id"] if bulunan else None


def toplu_pdf(wpqrlar):
    if not wpqrlar:
        return
    with st.expander("📎 WPQR PDF'lerini toplu yükle"):
        sayac = st.session_state.get("wpqr_pdf_sayac", 0)
        dosyalar = st.file_uploader(
            "PDF dosyaları (dosya adında WPQR numarası geçerse kendiliğinden eşleşir)",
            type=["pdf"], accept_multiple_files=True, key=f"wpqr_pdfler_{sayac}",
        )
        if not dosyalar:
            return
        adlar = {w["id"]: w["numara"] + (" (PDF var, değişecek)" if w.get("pdf_yol") else "") for w in wpqrlar}
        secenekler = [None] + list(adlar)
        eslesen = []
        for i, d in enumerate(dosyalar):
            wid = st.selectbox(
                f"{d.name} →",
                secenekler,
                index=secenekler.index(dosyadan_wpqr(d.name, wpqrlar)),
                format_func=lambda x: "— yükleme —" if x is None else adlar[x],
                key=f"wpqr_pdf_es_{sayac}_{i}",
            )
            if wid is not None:
                eslesen.append((wid, d))
        if len({w for w, _ in eslesen}) != len(eslesen):
            st.error("Aynı WPQR için birden çok dosya seçilmiş.")
            return
        if eslesen and st.button(f"{len(eslesen)} PDF'i yükle", type="primary"):
            sonuc, tamam = [], 0
            for wid, d in eslesen:
                try:
                    pdf_kaydet(wid, d)
                    tamam += 1
                except Exception as e:
                    sonuc.append(f"{d.name}: yüklenemedi ({hata_metni(e)})")
            st.session_state["wpqr_pdf_sayac"] = sayac + 1
            bildir([f"{tamam} PDF yüklendi."] + sonuc)


def pdf_sekmesi(w, yazabilir):
    if yazabilir:
        ver = st.session_state.get("wpqr_ver", 0)
        dosya = st.file_uploader(
            "PDF yükle" if not w.get("pdf_yol") else "Yeni PDF ile değiştir",
            type=["pdf"], key=f"wpqr_pdf_{w['id']}_{ver}",
        )
        if dosya is not None and st.button("PDF'i kaydet", key=f"wpqr_pdf_kaydet_{w['id']}"):
            try:
                pdf_kaydet(w["id"], dosya)
            except Exception as e:
                st.error(f"Yüklenemedi: {hata_metni(e)}")
            else:
                bildir([f"{w['numara']}: PDF yüklendi."])
    if not w.get("pdf_yol"):
        st.info("Bu WPQR için PDF yüklenmemiş.")
        return
    if not st.toggle("👁️ PDF'i görüntüle", key=f"wpqr_gor_{w['id']}"):
        return
    try:
        veri = resim_indir(w["pdf_yol"])
        st.download_button(
            "PDF'i indir", veri, file_name=re.sub(r"[/\\]", "-", w["numara"]) + ".pdf",
            mime="application/pdf", key=f"wpqr_indir_{w['id']}",
        )
        belge = pdfium.PdfDocument(veri)
        for i in range(min(len(belge), 15)):
            st.image(belge[i].render(scale=1.6).to_pil(), width="stretch")
        if len(belge) > 15:
            st.caption(f"İlk 15 sayfa gösteriliyor (toplam {len(belge)}). Tamamı için indirin.")
    except Exception as e:
        st.error(f"PDF açılamadı: {hata_metni(e)}")


# ------------------------------------------------------------ onay ve silme
# işlem: (gereken durum, yeni durum)
GECISLER = {"İncelemeye gönder": ("Taslak", "İncelemede"), "Onayla": ("İncelemede", "Onaylandı")}


def onay_silme(wpqrlar):
    st.subheader("Onay ve silme")
    muhendis = st.session_state["kullanici"]["rol"] == "muhendis"
    ver = st.session_state.get("wpqr_ver", 0)
    kayitlar = {w["id"]: w for w in wpqrlar}
    with st.form(f"wpqr_islem_{ver}"):
        secili = st.multiselect(
            "WPQR seçin", list(kayitlar),
            format_func=lambda i: f"{kayitlar[i]['numara']} — {kayitlar[i]['durum']}",
        )
        hepsi = st.checkbox("İşleme uygun tüm WPQR'ları seç (onay işlemleri için)")
        islem = st.radio("İşlem", list(GECISLER) + (["Sil"] if muhendis else []), horizontal=True, index=None)
        gerekce = st.text_input("Gerekçe (zorunlu)")
        sil_onay = st.checkbox("Silme işleminin geri alınamayacağını onaylıyorum")
        uygula = st.form_submit_button("Uygula")
    if not uygula:
        return
    if hepsi and islem in GECISLER:
        secili = [i for i, w in kayitlar.items() if w["durum"] == GECISLER[islem][0]]
    if not secili or islem is None or not gerekce.strip():
        st.error("WPQR (uygun kayıt), işlem ve gerekçe gereklidir.")
        return
    if islem == "Sil" and not sil_onay:
        st.error("Silmek için onay kutusunu işaretleyin.")
        return
    bagli = {
        b["wpqr_id"] for b in sayfalar_halinde("prosedur_wpqr", ["prosedur_id", "wpqr_id"])
    }
    tamam, sorunlar = [], []
    for i in secili:
        w = kayitlar[i]
        try:
            if islem == "Sil":
                if i in bagli:
                    raise ValueError("bir WPS'e bağlı; silinemez")
                sb().rpc("wpqr_sil", {"p_id": str(i), "p_gerekce": gerekce.strip()}).execute()
                if w.get("pdf_yol"):
                    try:
                        sb().storage.from_(BUCKET).remove([w["pdf_yol"]])
                    except Exception:
                        pass  # kayıt silindi; dosya depoda kalsa da kullanılmaz
            else:
                gereken, hedef = GECISLER[islem]
                if w["durum"] != gereken:
                    raise ValueError(f"durumu '{w['durum']}'; bu işlem '{gereken}' için")
                sb().rpc(
                    "durum_gecis",
                    {"p_tablo": "wpqr", "p_id": i, "p_yeni": hedef, "p_gerekce": gerekce.strip()},
                ).execute()
            tamam.append(w["numara"])
        except Exception as e:
            sorunlar.append(f"{w['numara']}: {hata_metni(e)}")
    mesaj = [f"{islem}: {len(tamam)} WPQR ({', '.join(tamam)})."] if tamam else []
    if tamam:
        bildir(mesaj + [f"⚠️ {x}" for x in sorunlar])
    for x in sorunlar:
        st.error(x)


def ekran():
    st.header("WPQR dökümanları")
    st.caption(
        "TEST/DEMO sürümü: gerçek standart değeri girmeyin. Isı girdisi elle girilir, program "
        "hesaplamaz. Hız birimi mm/sn. Aralıklar '120-130' biçiminde yazılır."
    )
    # Kutu her zaman çizilir: mesaj kaybolunca alttaki açılır bölümler kapanmasın
    mesajlar = st.container()
    for satir in st.session_state.pop("wpqr_mesaj", []):
        mesajlar.success(satir)
    yazabilir = st.session_state["kullanici"]["rol"] in ("muhendis", "vekil")
    try:
        wpqrlar = sorted(oku("wpqr"), key=lambda w: w["id"])
    except Exception:
        st.error("WPQR kayıtları okunamadı. Tablo izinlerini kontrol edin.")
        return
    if wpqrlar and "liste" not in wpqrlar[0]:
        st.error("Veritabanında 'liste' sütunu yok. Önce wpqr_liste.sql dosyasını çalıştırın.")
        return
    if yazabilir:
        ice_aktarma(wpqrlar)
        toplu_pdf(wpqrlar)
    editor(wpqrlar, yazabilir)

    c1, c2 = st.columns(2)
    c1.download_button(
        "Listeyi Excel olarak indir", excel_uret([satir_degerleri(w) for w in wpqrlar]),
        file_name="WPQR_Listesi.xlsx", mime=EXCEL_TURU,
    )
    c2.download_button("Boş şablonu indir", excel_uret([]), file_name="WPQR_Sablon.xlsx", mime=EXCEL_TURU)
    if not wpqrlar:
        return

    if yazabilir:
        onay_silme(wpqrlar)

    st.subheader("Belge ve testler")
    kayitlar = {w["id"]: w for w in wpqrlar}
    if st.session_state.get("test_wpqr") not in kayitlar:
        st.session_state.pop("test_wpqr", None)
    wid = st.selectbox(
        "WPQR seçin", list(kayitlar), format_func=lambda i: kayitlar[i]["numara"], key="test_wpqr"
    )
    pdf, t_test = st.tabs(["📄 PDF belgesi", "Testler"])
    with pdf:
        pdf_sekmesi(kayitlar[wid], yazabilir)
    with t_test:
        testler_bolumu(wid)


def testler_bolumu(wid):
    with st.form(f"yeni_test_{wid}", clear_on_submit=True):
        test_turu = st.text_input("Test türü")
        sonuc = st.text_input("Sonuç")
        test_kaydet = st.form_submit_button("Testi kaydet")
    if test_kaydet:
        if not test_turu.strip():
            st.error("Test türü zorunludur.")
        else:
            try:
                sb().table("wpqr_test").insert(
                    {
                        "wpqr_id": wid,
                        "test_turu": test_turu.strip(),
                        "sonuc": sonuc.strip() or None,
                    }
                ).execute()
                st.success("Test kaydedildi.")
            except Exception:
                st.error("Test kaydedilemedi.")

    try:
        testler = (
            sb().table("wpqr_test").select("*").eq("wpqr_id", wid).order("id").execute().data
        )
    except Exception:
        st.error("Testler okunamadı. Tablo izinlerini kontrol edin.")
        return
    if not testler:
        st.info("Bu WPQR için test kaydı yok.")
        return
    tdf = pd.DataFrame(testler)[["test_turu", "sonuc"]]
    tdf.columns = ["Test türü", "Sonuç"]
    st.dataframe(tdf, hide_index=True)
