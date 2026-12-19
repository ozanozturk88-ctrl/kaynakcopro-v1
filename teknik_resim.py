# Teknik resim yükleme ve kaynak konumlarını resim üzerinde (W1, W2...) işaretleme

import io
import uuid

import pandas as pd
import streamlit as st
from PIL import Image, ImageDraw, ImageFont

from ortak import sb

try:
    from streamlit_image_coordinates import streamlit_image_coordinates
except Exception:  # kütüphane yüklenmemişse yalnızca görüntüleme çalışır
    streamlit_image_coordinates = None

BUCKET = "teknik-resimler"
ONIZLEME_MAX = 2600  # önizleme görüntüsünün en uzun kenarı (piksel)
Image.MAX_IMAGE_PIXELS = 400_000_000  # A0 gibi büyük çizimler için sınırı yükselt


def hata_metni(e):
    return getattr(e, "message", None) or str(e)


# ------------------------------------------------------------ görüntü işleme
def onizleme_olustur(veri):
    """TIF/PNG/JPG dosyasından tarayıcıda gösterilebilir bir PNG önizleme üretir.

    Büyük çizimler bellek şişmesin diye şerit şerit küçültülür.
    (png_baytlari, onizleme_genislik, onizleme_yukseklik, orijinal_genislik, orijinal_yukseklik)
    """
    img = Image.open(io.BytesIO(veri))
    try:
        img.seek(0)  # çok sayfalı TIF'te ilk sayfa
    except EOFError:
        pass
    w, h = img.size
    olcek = min(1.0, ONIZLEME_MAX / max(w, h))
    hw, hh = max(1, round(w * olcek)), max(1, round(h * olcek))
    cikti = Image.new("RGB", (hw, hh), "white")
    serit = 256
    y = 0
    while y < h:
        y2 = min(h, y + serit)
        parca = img.crop((0, y, w, y2))
        if parca.mode not in ("1", "L", "RGB"):
            parca = parca.convert("RGB")
        parca = parca.convert("RGB")
        ty, ty2 = round(y * olcek), round(y2 * olcek)
        if olcek < 1:
            parca = parca.resize((hw, max(1, ty2 - ty)), Image.BOX)
        cikti.paste(parca, (0, ty))
        y = y2
    tampon = io.BytesIO()
    cikti.save(tampon, "PNG", optimize=True)
    return tampon.getvalue(), hw, hh, w, h


def _yazi_tipi(boyut):
    for ad in ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(ad, boyut)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=boyut)
    except TypeError:
        return ImageFont.load_default()


def isaretleri_ciz(png_baytlari, isaretler, vurgulu=None, genislik=None):
    """Önizleme üzerine kaynak işaretlerini (W1, W2...) çizer.

    isaretler: [{"x": 0-1, "y": 0-1, "etiket": "W1"}]; vurgulu: öne çıkarılacak etiket.
    """
    img = Image.open(io.BytesIO(png_baytlari)).convert("RGB")
    if genislik and img.width != genislik:
        oran = genislik / img.width
        img = img.resize((genislik, max(1, round(img.height * oran))), Image.LANCZOS)
    cizim = ImageDraw.Draw(img)
    yaricap = max(7, img.width // 150)
    font = _yazi_tipi(max(14, img.width // 55))
    for it in isaretler:
        x, y = it["x"] * img.width, it["y"] * img.height
        renk = (0, 110, 230) if it["etiket"] == vurgulu else (220, 30, 30)
        cizim.ellipse(
            [x - yaricap, y - yaricap, x + yaricap, y + yaricap],
            fill=renk,
            outline=(255, 255, 255),
            width=2,
        )
        kutu = cizim.textbbox((0, 0), it["etiket"], font=font)
        tw, th = kutu[2] - kutu[0], kutu[3] - kutu[1]
        tx, ty = x + yaricap + 3, y - yaricap - th - 6
        tx = min(max(0, tx), img.width - tw - 8)
        ty = min(max(0, ty), img.height - th - 8)
        cizim.rectangle([tx - 3, ty - 3, tx + tw + 3, ty + th + 5], fill=(255, 255, 255), outline=renk, width=2)
        cizim.text((tx, ty), it["etiket"], fill=renk, font=font)
    return img


# --------------------------------------------------------------- depolama
def resim_indir(yol):
    """Dosyayı Supabase Storage'dan indirir; oturum başına küçük bir önbellekte tutar."""
    onbellek = st.session_state.setdefault("tr_onbellek", {})
    if yol not in onbellek:
        if len(onbellek) >= 6:
            onbellek.pop(next(iter(onbellek)))
        onbellek[yol] = sb().storage.from_(BUCKET).download(yol)
    return onbellek[yol]


def resmi_yukle(g, dosya, revizyon, aciklama):
    veri = dosya.getvalue()
    png, hw, hh, w, h = onizleme_olustur(veri)
    kimlik = uuid.uuid4().hex
    uzanti = dosya.name.rsplit(".", 1)[-1].lower() if "." in dosya.name else "bin"
    goruntu_yol = f"alt_{g['id']}/{kimlik}_onizleme.png"
    orijinal_yol = f"alt_{g['id']}/{kimlik}.{uzanti}"
    depo = sb().storage.from_(BUCKET)
    depo.upload(goruntu_yol, png, {"content-type": "image/png"})
    uyari = None
    try:
        depo.upload(orijinal_yol, veri, {"content-type": dosya.type or "application/octet-stream"})
    except Exception:
        orijinal_yol = None
        uyari = (
            "Orijinal dosya depolanamadı (dosya boyutu sınırı olabilir); yalnızca önizleme kaydedildi."
        )
    sb().table("teknik_resim").insert(
        {
            "alt_komponent_id": g["id"],
            "dosya_adi": dosya.name,
            "orijinal_yol": orijinal_yol,
            "goruntu_yol": goruntu_yol,
            "genislik": w,
            "yukseklik": h,
            "revizyon": revizyon.strip() or None,
            "aciklama": aciklama.strip() or None,
        }
    ).execute()
    return uyari


# --------------------------------------------------------------- sayfa bölümü
def teknik_resim_bolumu(g, kaynaklar, yazabilir):
    """Seçili alt grubun teknik resimlerini ve kaynak konumlarını gösterir/yönetir."""
    gid = g["id"]
    st.subheader(f"Teknik resim ve kaynak konumları — {g['no']}-{g['ad']}-{g['kod']}")

    if "tr_mesaj" in st.session_state:
        tur, metin = st.session_state.pop("tr_mesaj")
        getattr(st, tur)(metin)

    try:
        resimler = (
            sb()
            .table("teknik_resim")
            .select("*")
            .eq("alt_komponent_id", gid)
            .order("id")
            .execute()
            .data
        )
    except Exception:
        st.error("Teknik resimler okunamadı (SQL çalıştırıldı mı?).")
        return

    sayac = st.session_state.get(f"tr_yukleme_{gid}", 0)
    if yazabilir:
        with st.expander("Yeni teknik resim yükle", expanded=not resimler):
            dosya = st.file_uploader(
                "Teknik resim (TIF / TIFF, PNG, JPG)",
                type=["tif", "tiff", "png", "jpg", "jpeg"],
                key=f"tr_dosya_{gid}_{sayac}",
            )
            c1, c2 = st.columns(2)
            revizyon = c1.text_input("Resim revizyonu (örnek: A)", key=f"tr_rev_{gid}_{sayac}")
            aciklama = c2.text_input(
                "Açıklama (örnek: Oturak montaj resmi)", key=f"tr_ack_{gid}_{sayac}"
            )
            if st.button("Teknik resmi yükle", key=f"tr_yukle_{gid}_{sayac}"):
                if dosya is None:
                    st.error("Önce bir dosya seçin.")
                else:
                    try:
                        with st.spinner("Resim işleniyor ve yükleniyor..."):
                            uyari = resmi_yukle(g, dosya, revizyon, aciklama)
                        st.session_state[f"tr_yukleme_{gid}"] = sayac + 1
                        st.session_state["tr_mesaj"] = (
                            ("warning", uyari) if uyari else ("success", "Teknik resim yüklendi.")
                        )
                        st.rerun()
                    except Exception as e:
                        st.error(f"Resim yüklenemedi: {hata_metni(e)}")
            st.caption(
                "Ücretsiz planda dosya başına yaklaşık 50 MB sınırı vardır. Çok sayfalı TIF'te "
                "ilk sayfa kullanılır."
            )

    if not resimler:
        st.info("Bu alt grup için henüz teknik resim yüklenmemiş.")
        return

    etiketler = {
        r["id"]: f"{r['dosya_adi']}"
        + (f" — rev. {r['revizyon']}" if r["revizyon"] else "")
        + (f" — {r['aciklama']}" if r["aciklama"] else "")
        for r in resimler
    }
    rid = st.selectbox(
        "Teknik resim",
        list(etiketler.keys()),
        format_func=lambda i: etiketler[i],
        index=len(etiketler) - 1,
        key=f"tr_sec_{gid}",
    )
    resim = next(r for r in resimler if r["id"] == rid)

    try:
        png = resim_indir(resim["goruntu_yol"])
        isaret_satirlari = (
            sb().table("kaynak_isareti").select("*").eq("resim_id", rid).execute().data
        )
    except Exception as e:
        st.error(f"Resim okunamadı: {hata_metni(e)}")
        return
    isaretler = {i["birlesim_id"]: i for i in isaret_satirlari}
    no_of = {k["id"]: k["kaynak_no"] for k in kaynaklar}
    sirali = sorted(
        kaynaklar,
        key=lambda k: int(k["kaynak_no"][1:]) if (k["kaynak_no"] or "")[1:].isdigit() else 0,
    )

    genislik = st.slider(
        "Görüntü genişliği (piksel)", 600, 1800, 1100, 100, key=f"tr_gen_{gid}"
    )

    secili_no = None
    if yazabilir and sirali:
        anahtar = f"tr_kaynak_{rid}"
        if f"tr_sonraki_{rid}" in st.session_state:
            st.session_state[anahtar] = st.session_state.pop(f"tr_sonraki_{rid}")
        if anahtar not in st.session_state:
            ilk = next((k["id"] for k in sirali if k["id"] not in isaretler), sirali[0]["id"])
            st.session_state[anahtar] = ilk
        secili_kaynak = st.selectbox(
            "Konumu işaretlenecek kaynak",
            [k["id"] for k in sirali],
            format_func=lambda i: f"{no_of[i]} {'✅ işaretli' if i in isaretler else '⬜ işaretsiz'}",
            key=anahtar,
        )
        secili_no = no_of.get(secili_kaynak)
    elif yazabilir:
        st.warning("⚠️ Bu alt grupta kaynak tanımlanmamış. Önce kaynak sayısını girin.")

    liste = [
        {"x": float(isaretler[k["id"]]["x"]), "y": float(isaretler[k["id"]]["y"]), "etiket": k["kaynak_no"]}
        for k in sirali
        if k["id"] in isaretler
    ]
    goruntu = isaretleri_ciz(png, liste, vurgulu=secili_no, genislik=genislik)

    if yazabilir and sirali and streamlit_image_coordinates is not None:
        st.caption(
            "Resimde seçili kaynağın bulunduğu yere tıklayın. İşaret oraya konur ve sıradaki "
            "işaretsiz kaynağa geçilir. Mavi işaret seçili kaynağı gösterir."
        )
        tik = streamlit_image_coordinates(
            goruntu, key=f"tr_tik_{rid}", width=genislik, png_compression_level=3
        )
        if tik:
            tik_kimligi = (tik.get("x"), tik.get("y"), tik.get("unix_time"))
            if st.session_state.get(f"tr_son_tik_{rid}") != tik_kimligi:
                st.session_state[f"tr_son_tik_{rid}"] = tik_kimligi
                x = min(max(tik["x"] / tik["width"], 0.0), 1.0)
                y = min(max(tik["y"] / tik["height"], 0.0), 1.0)
                try:
                    sb().table("kaynak_isareti").upsert(
                        {"birlesim_id": secili_kaynak, "resim_id": rid, "x": x, "y": y},
                        on_conflict="birlesim_id",
                    ).execute()
                except Exception as e:
                    st.error(f"İşaret kaydedilemedi: {hata_metni(e)}")
                else:
                    sirada = [k["id"] for k in sirali]
                    sonrakiler = [
                        i for i in sirada[sirada.index(secili_kaynak) + 1 :] if i not in isaretler
                    ] or [i for i in sirada if i not in isaretler and i != secili_kaynak]
                    st.session_state[f"tr_sonraki_{rid}"] = (
                        sonrakiler[0] if sonrakiler else secili_kaynak
                    )
                    st.rerun()
    else:
        if yazabilir and streamlit_image_coordinates is None:
            st.warning(
                "İşaretleme kütüphanesi yüklü değil. requirements.txt dosyasına "
                "streamlit-image-coordinates satırını ekleyin."
            )
        st.image(goruntu, width=genislik)

    # ------------------------------------------------ durum tablosu
    isaretli_sayi = sum(1 for k in sirali if k["id"] in isaretler)
    st.markdown(f"**{isaretli_sayi} / {len(sirali)} kaynak bu resimde işaretli**")
    if sirali and isaretli_sayi < len(sirali):
        eksik_no = ", ".join(k["kaynak_no"] for k in sirali if k["id"] not in isaretler)
        st.caption(f"İşaretlenmemiş kaynaklar: {eksik_no}")

    if yazabilir and isaretler:
        with st.expander("İşaretleri sil"):
            silinecek = st.multiselect(
                "Konumu silinecek kaynaklar",
                [k["id"] for k in sirali if k["id"] in isaretler],
                format_func=lambda i: no_of[i],
                key=f"tr_sil_isaret_{rid}",
            )
            if st.button("Seçili işaretleri sil", key=f"tr_sil_isaret_btn_{rid}"):
                if not silinecek:
                    st.error("En az bir kaynak seçin.")
                else:
                    try:
                        sb().table("kaynak_isareti").delete().in_("birlesim_id", silinecek).execute()
                        st.session_state["tr_mesaj"] = ("success", f"{len(silinecek)} işaret silindi.")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Silinemedi: {hata_metni(e)}")

    # ------------------------------------------------ arşiv: indirme, silme
    with st.expander("Arşiv: orijinal dosya ve resim silme"):
        if resim["orijinal_yol"]:
            if st.button("Orijinal dosyayı indirmeye hazırla", key=f"tr_hazirla_{rid}"):
                try:
                    st.session_state[f"tr_orijinal_{rid}"] = resim_indir(resim["orijinal_yol"])
                except Exception as e:
                    st.error(f"Orijinal dosya okunamadı: {hata_metni(e)}")
            if f"tr_orijinal_{rid}" in st.session_state:
                st.download_button(
                    "Orijinal dosyayı indir",
                    data=st.session_state[f"tr_orijinal_{rid}"],
                    file_name=resim["dosya_adi"],
                    key=f"tr_indir_{rid}",
                )
        else:
            st.caption("Bu resim için yalnızca önizleme kayıtlı (orijinal dosya depolanamadı).")
        st.caption(
            f"Boyut: {resim['genislik']} × {resim['yukseklik']} piksel · "
            f"Yüklenme: {(resim['yuklenme_zamani'] or '')[:10]}"
        )
        if yazabilir:
            onay = st.checkbox(
                "Bu teknik resmi ve üzerindeki tüm işaretleri silmek istediğimi onaylıyorum",
                key=f"tr_sil_onay_{rid}",
            )
            if st.button("Teknik resmi sil", key=f"tr_sil_{rid}", disabled=not onay):
                try:
                    yollar = [y for y in (resim["goruntu_yol"], resim["orijinal_yol"]) if y]
                    sb().storage.from_(BUCKET).remove(yollar)
                    sb().table("teknik_resim").delete().eq("id", rid).execute()
                    st.session_state.get("tr_onbellek", {}).pop(resim["goruntu_yol"], None)
                    st.session_state["tr_mesaj"] = ("success", "Teknik resim silindi.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Silinemedi: {hata_metni(e)}")
