# Test durumu yardımcıları: Proje Kaynak Haritası, Projeler ve Genel Bakış sayfaları ortak kullanır

from ortak import sb

SONUC_ISARETI = {"OK": "🟢 OK", "NOK": "🔴 NOK", "Yapılmadı": "🟡 Yapılmadı"}
ONAYLI_DURUMLAR = ("Onaylandı", "Yürürlükte")


def testleri_birlestir(planlar, sonuclar, yontem_kodlari):
    """Devreye alma planlarını sonuç satırlarıyla birleştirir."""
    sonuc_haritasi = {s["plan_id"]: s for s in sonuclar}
    testler = []
    for p in planlar:
        if p["plan_turu"] != "devreye_alma":
            continue
        s = sonuc_haritasi.get(p["id"])
        if s is None:
            continue
        testler.append(
            {
                "proje_id": p["proje_id"],
                "kaynak_id": p["kaynak_id"],
                "yontem": yontem_kodlari.get(p["yontem_id"], "?"),
                "dayanak": p["dayanak"],
                "dayanak_notu": p["dayanak_notu"],
                "test_no": s["test_no"],
                "sonuc": s["sonuc"],
                "durum": s["durum"],
                "tarih": s["tarih"],
                "not": s["not_metni"],
            }
        )
    return testler


def testleri_yukle(proje_idleri=None):
    """Devreye alma testlerini yükler. proje_idleri verilirse yalnızca o projelerinkini getirir."""
    sorgu = sb().table("test_plani").select("*").eq("plan_turu", "devreye_alma")
    if proje_idleri is not None:
        if not proje_idleri:
            return []
        sorgu = sorgu.in_("proje_id", list(proje_idleri))
    planlar = sorgu.execute().data
    if not planlar:
        return []
    sonuclar = (
        sb()
        .table("test_sonucu")
        .select("*")
        .in_("plan_id", [p["id"] for p in planlar])
        .execute()
        .data
    )
    yontemler = {y["id"]: y["kod"] for y in sb().table("test_yontemi").select("*").execute().data}
    return testleri_birlestir(planlar, sonuclar, yontemler)


def ozet(testler):
    sonuclu = [t for t in testler if t["sonuc"] in ("OK", "NOK")]
    return {
        "toplam": len(testler),
        "ok": sum(1 for t in testler if t["sonuc"] == "OK"),
        "nok": sum(1 for t in testler if t["sonuc"] == "NOK"),
        "yapilmadi": sum(1 for t in testler if t["sonuc"] == "Yapılmadı"),
        # Sonucu girilmiş ama inspektör henüz onaya sunmamış (Taslak)
        "onaya_sunulmamis": sum(1 for t in sonuclu if t["durum"] == "Taslak"),
        # Onaya sunulmuş, mühendis onayını bekliyor (İncelemede)
        "onay_bekleyen": sum(1 for t in sonuclu if t["durum"] == "İncelemede"),
        # Mühendis reddetti, inspektör düzeltecek (Reddedildi)
        "reddedilen": sum(1 for t in testler if t["durum"] == "Reddedildi"),
    }


def isik(o):
    if o["toplam"] == 0:
        return "⚪ Test yok"
    if o["nok"]:
        return "🔴 NOK var"
    if o["reddedilen"]:
        return "🟠 Reddedildi"
    if o["yapilmadi"]:
        return "🟡 Yapılmadı"
    if o["onaya_sunulmamis"]:
        return "🟡 Onaya sunulmadı"
    if o["onay_bekleyen"]:
        return "🟡 Onay bekliyor"
    return "🟢 Hazır"


def ozet_metni(o):
    if o["toplam"] == 0:
        return "Test istenmedi"
    metin = f"{o['ok']} OK · {o['nok']} NOK · {o['yapilmadi']} Yapılmadı"
    if o["onaya_sunulmamis"]:
        metin += f" · {o['onaya_sunulmamis']} onaya sunulmadı"
    if o["onay_bekleyen"]:
        metin += f" · {o['onay_bekleyen']} onay bekliyor"
    if o["reddedilen"]:
        metin += f" · {o['reddedilen']} reddedildi"
    return metin


def test_nr_metni(testler):
    """Bir kaynağın testlerini 'T-0001 (VT) 🟢 OK' biçiminde, virgülle ayırarak yazar."""
    return ", ".join(
        f"{t['test_no']} ({t['yontem']}) {SONUC_ISARETI[t['sonuc']]}"
        for t in sorted(testler, key=lambda t: t["test_no"])
    )
