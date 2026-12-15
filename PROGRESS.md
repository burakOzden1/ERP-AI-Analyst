# PROGRESS

> Oturum başında: `git pull` → bu dosyayı oku → kaldığın yerden devam et.
> Her aşama ve oturum sonunda güncelle, commit et, push et.
> Hızlı genel bakış: [docs/PROJECT_MAP.md](docs/PROJECT_MAP.md) (görsel + ağaç); her aşama sonunda o da güncellenir.

**Son güncelleme:** 2026-12-15

## Aktif aşama
**A3 · Power BI** — model (TMDL) + 1. sayfa (Yönetici özeti) yazıldı, **kullanıcının Desktop'ta açıp kontrol etmesi bekleniyor**.

## Aşama durumu
| Aşama | Durum |
|---|---|
| A0 · Kurulum | ✅ Tamam |
| A1 · Sentetik veri üretici | ✅ Tamam |
| A2 · ETL + veri kalitesi | ✅ Tamam |
| A3 · Power BI (PBIP/TMDL/PBIR) | 🟡 Model + 1. sayfa hazır, Desktop kontrolü bekliyor |
| A4 · "Neden" motoru + AI yorumu | — |
| A5 · ML katmanı | — |
| A6 · Otomasyon (FastAPI + n8n) | — |
| A7 · Paketleme | — |

## Son yapılan
- **A3-a model (TMDL)** `powerbi/ERPAnalyst.SemanticModel/`: 9 tablo (pbi görünümlerine Import), 6 ilişki, `Date` tarih tablosu, en-US, otomatik tarih tabloları kapalı. Sunucu/veritabanı `SqlServer` / `SqlDatabase` parametrelerinde.
- **DAX ölçüleri** klasörlerde: Sales (ciro, brüt kâr, marj %, LW / önceki hafta / 4 hafta ort. / geçen yıl farkları, 26 haftalık trend), Stock (stok adedi/değeri, stokta kalma günü, devir hızı, riskli ürün sayısı), Data Quality, AI Insights. Rapor haftası = son satışın haftası.
- **A3-c rapor (PBIR)** `powerbi/ERPAnalyst.Report/`: tema + 1. sayfa "Executive Summary" (6 KPI kartı, 26 haftalık ciro çizgisi, AI yorum kutusu). 15 JSON dosyası Microsoft'un yayımlanmış PBIR şemalarıyla doğrulandı (0 hata).
- **`dw.AI_INSIGHTS` + `pbi.V_AI_INSIGHTS`**: A4'ün yazacağı tablo şimdiden var; panodaki kutu boşsa yer tutucu metin gösteriyor.
- **A3-b hazırlığı:** `analyst.check_measures` ölçüleri SQL'den bağımsız hesaplıyor (Desktop'taki kartlarla karşılaştırmak için). `tests/test_powerbi.py`: görsellerdeki her alan modelde var mı, DAX referansları, görünümler, ilişkiler. 29 test geçiyor.
- `powerbi/CHECKLIST.md`: açma, Refresh, kimlik bilgisi ve beklenen değerler.

## Ölçülen rakamlar (seed 42, son hafta 16–22 Kasım 2026)
- Son hafta net ciro 125.274 USD: önceki 4 hafta ortalamasına göre **−%11,0**, önceki haftaya göre −%1,7, geçen yılın aynı haftasına göre −%23,1.
- Toplam yüklenen net ciro 13.702.201 USD; 147.840 satış satırı.
- Son hafta marj %30,0; stok riski olan ürün 5; stok devir hızı 9,2x; stokta kalma günü (tüm ürünler) 43,9; DQ sorunu 10 (risk altındaki tutar 2.662,65 USD).

## Sıradaki adım
1. Kullanıcı `powerbi/ERPAnalyst.pbip`'i Desktop'ta açar → Refresh → kartları `CHECKLIST.md` / `uv run python -m analyst.check_measures` ile karşılaştırır.
2. Açılıyorsa: A3-b (Power BI Modeling MCP ile DAX sorgusu ↔ SQL karşılaştırması) ve sayfa 2–4 (Satış kırılımı + PVM şelalesi, Stok riski, Veri kalitesi).
3. Açılmayan görsel olursa basitleştir veya `CHECKLIST.md` "Added by hand" bölümüne yaz.

Biçim notu: `definition.pbir` 4.0 · report şeması 3.3.0 (yayımlanan en son; Desktop 3.4.0 yazıyor) · page 2.1.0 · visualContainer 2.13.0 ·
`definition.pbism` 4.2 · TMDL compatibilityLevel 1606 · tema Fluent2-CY26SU11.

## Açık sorunlar / notlar
- Power BI Desktop kurulu (2.160.1233.0).
- n8n kurulu değil (A6'dan önce).
- Bu PC'de 3 SQL Server örneği var; proje `localhost` (2022 Developer, 16.x) kullanıyor.
- `dw.AI_INSIGHTS` boş; A4 dolduracak. Panodaki kutu yalnızca `gate_passed = 1` satırları gösterir.
- Bu PC'de boş bellek düşük (~0,5 GB görüldü): SQL sorguları bellek bekleyebilir, Desktop yavaş açılabilir.
- ETL'in büyük kısmı FACT_STOCK_DAILY'nin (276 bin satır) yüklenmesi; şimdilik sorun değil.

## Yeni PC'de başlatma
```powershell
git clone https://github.com/burakOzden1/erp-ai-analyst.git
cd erp-ai-analyst
.\scripts\bootstrap.ps1        # .env yoksa .env.example'dan oluşturur
```
Önkoşullar: SQL Server 2022, ODBC Driver 18, `sqlcmd`, `uv`.
