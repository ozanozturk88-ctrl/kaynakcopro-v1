# Eksik tanım uyarıları: kaynağı tanımlanmamış alt gruplar ve eksik varyantlar

import pandas as pd
import streamlit as st

from ortak import sb
from varyant import sayfalar_halinde


def kaynakli_alt_gruplar():
    """Hiç değilse bir kaynağı olan alt grupların kimlikleri."""
    satirlar = sayfalar_halinde("birlesim", ["id"])
    return {k["alt_komponent_id"] for k in satirlar if k.get("alt_komponent_id") is not None}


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
                "Varyant": f"{u['no']}. {u['ad']}",
                "Alt grup": f"{x['no']}-{x['ad']}-{x['kod']}",
            }
        )
    return satirlar


def eksik_varyantlar(proje_id=None):
    """Beklenen varyant sayısından az varyant tanımlanmış projeleri listeler."""
    sorgu = sb().table("proje").select("*")
    if proje_id is not None:
        sorgu = sorgu.eq("id", proje_id)
    projeler = sorgu.execute().data
    sayilar = {}
    for u in sayfalar_halinde("ust_komponent", ["id"]):
        sayilar[u["proje_id"]] = sayilar.get(u["proje_id"], 0) + 1
    satirlar = []
    for p in projeler:
        beklenen = p.get("varyant_sayisi") or 1
        tanimli = sayilar.get(p["id"], 0)
        if tanimli < beklenen:
            satirlar.append(
                {
                    "Proje": f"{p['kod']} — {p['ad']}",
                    "Beklenen varyant": beklenen,
                    "Tanımlı varyant": tanimli,
                    "Eksik": beklenen - tanimli,
                }
            )
    return satirlar


def uyari_paneli(proje_id=None):
    """Eksik tanımlar varsa uyarı gösterir (proje_id verilirse yalnızca o proje)."""
    try:
        eksik_v = eksik_varyantlar(proje_id)
    except Exception:
        eksik_v = []
    if eksik_v:
        toplam = sum(s["Eksik"] for s in eksik_v)
        if proje_id is None:
            st.warning(
                f"⚠️ {len(eksik_v)} projede toplam {toplam} varyant henüz tanımlanmamış. "
                "Projeler sayfasındaki 'Proje yapısı' bölümünden varyantları ekleyin."
            )
        else:
            st.warning(
                f"⚠️ Bu proje {eksik_v[0]['Beklenen varyant']} varyantlı olarak tanımlandı; "
                f"{eksik_v[0]['Tanımlı varyant']} varyant girilmiş."
            )
        with st.expander("Eksik varyantları göster"):
            st.dataframe(pd.DataFrame(eksik_v), hide_index=True)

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
