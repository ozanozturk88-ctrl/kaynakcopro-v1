# Eksik tanım uyarıları: alt grubu girilmiş ama kaynakları tanımlanmamış projeler

import pandas as pd
import streamlit as st

from ortak import sb


def kaynakli_alt_gruplar():
    """Hiç değilse bir kaynağı olan alt grupların kimlikleri (1000'er satırlık sayfalarla okunur)."""
    idler = set()
    baslangic = 0
    while True:
        parca = (
            sb()
            .table("birlesim")
            .select("alt_komponent_id")
            .order("id")
            .range(baslangic, baslangic + 999)
            .execute()
            .data
        )
        idler.update(k["alt_komponent_id"] for k in parca if k.get("alt_komponent_id") is not None)
        if len(parca) < 1000:
            break
        baslangic += 1000
    return idler


def eksik_kaynakli_gruplar(proje_id=None):
    """Alt grubu olup hiç kaynağı tanımlanmamış alt grupları listeler."""
    sorgu = sb().table("ust_komponent").select("*")
    if proje_id is not None:
        sorgu = sorgu.eq("proje_id", proje_id)
    ustler = sorgu.execute().data
    if not ustler:
        return []
    altlar = (
        sb()
        .table("alt_komponent")
        .select("*")
        .in_("ust_komponent_id", [u["id"] for u in ustler])
        .execute()
        .data
    )
    if not altlar:
        return []
    kaynakli = kaynakli_alt_gruplar()
    projeler = {p["id"]: p for p in sb().table("proje").select("*").execute().data}
    ust_haritasi = {u["id"]: u for u in ustler}
    satirlar = []
    for x in sorted(altlar, key=lambda x: (x["ust_komponent_id"], x["no"])):
        if x["id"] in kaynakli:
            continue
        u = ust_haritasi[x["ust_komponent_id"]]
        p = projeler.get(u["proje_id"], {})
        satirlar.append(
            {
                "proje_id": u["proje_id"],
                "Proje": f"{p.get('kod', '?')} — {p.get('ad', '')}",
                "Üst komponent": f"{u['no']}. {u['ad']}",
                "Alt grup": f"{x['no']}-{x['ad']}-{x['kod']}",
            }
        )
    return satirlar


def uyari_paneli(proje_id=None):
    """Kaynağı tanımlanmamış alt grup varsa uyarı gösterir (proje_id verilirse yalnızca o proje)."""
    try:
        satirlar = eksik_kaynakli_gruplar(proje_id)
    except Exception:
        return
    if not satirlar:
        return
    proje_sayisi = len({s["proje_id"] for s in satirlar})
    if proje_id is None:
        st.warning(
            f"⚠️ {len(satirlar)} alt grupta kaynak tanımlanmamış ({proje_sayisi} projede). "
            "Kaynakları Proje Kaynak Haritası sayfasından tanımlayın."
        )
    else:
        st.warning(
            f"⚠️ Bu projede {len(satirlar)} alt grubun kaynağı tanımlanmamış. "
            "Aşağıdan alt grubu seçip kaynak sayısını girin."
        )
    with st.expander("Kaynağı tanımlanmamış alt grupları göster"):
        st.dataframe(pd.DataFrame(satirlar).drop(columns=["proje_id"]), hide_index=True)
