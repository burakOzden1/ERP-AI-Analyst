# PROGRESS

> Oturum başında: `git pull` → bu dosyayı oku → kaldığın yerden devam et.
> Her aşama ve oturum sonunda güncelle, commit et, push et.
> Hızlı genel bakış: [docs/PROJECT_MAP.md](docs/PROJECT_MAP.md) (görsel + ağaç); her aşama sonunda o da güncellenir.

**Son güncelleme:** 2026-12-15

## Aktif aşama
**A2 · ETL + veri kalitesi** — tamamlandı, **kullanıcı kontrolü / A3 onayı bekleniyor**.

## Aşama durumu
| Aşama | Durum |
|---|---|
| A0 · Kurulum | ✅ Tamam |
| A1 · Sentetik veri üretici | ✅ Tamam |
| A2 · ETL + veri kalitesi | ✅ Tamam (onay bekliyor) |
| A3 · Power BI (PBIP/TMDL/PBIR) | — |
| A4 · "Neden" motoru + AI yorumu | — |
| A5 · ML katmanı | — |
| A6 · Otomasyon (FastAPI + n8n) | — |
| A7 · Paketleme | — |

## Son yapılan
- **Veri tarihi sabitlendi:** varsayılan bitiş 2026-11-22 (her PC'de aynı veri). Güncel hafta için `--end-date latest`.
- **A2 yıldız şema** (`sql/02_star_schema.sql`, şema `dw`): DIM_DATE (2024–2026 tam yıllar), DIM_REGION, DIM_CUSTOMER, DIM_PRODUCT, FACT_SALES (satır bazında), FACT_STOCK_DAILY (ürün × gün kapanış stoğu, değeri, stoksuz bayrağı), DQ_ISSUES, ETL_RUN. Bilinmeyen kayıtlar için -1 "Unknown" üyesi.
- **`analyst.etl`**: ERP'yi yalnızca okur; 4 kalite kontrolü (mükerrer fatura, negatif miktar, eksik fiyat, yetim kayıt) → `dw.DQ_ISSUES` (yapılan işlem + etkilenen tutar). Yerleştirilen 10 hatanın 10'u yakalanıyor, yanlış alarm 0.
- **Mutabakat:** kaynak satır = yüklenen + iptal + dışlanan; ciro ve kapanış stoğu da kontrol ediliyor, tutmazsa yükleme durur. Yükleme tek transaction.
- **Power BI görünümleri** (`sql/03_views_powerbi.sql`, şema `pbi`): V_DATE, V_REGION, V_CUSTOMER, V_PRODUCT, V_SALES, V_STOCK_DAILY, V_DQ_ISSUES, V_ETL_RUN.
- **A1 düzeltmesi:** üreticinin stok politikası çok kaba olduğu için ürünlerin çoğu haftalarca stoksuz kalıyordu. Artık son 28 günün talebine göre güvenlik stoklu sipariş noktası var: doğal stoksuz gün oranı %0,34. Yerleştirilen 3 stock-out 20–26 gün.
- 23 pytest testi geçiyor. Tam akış (`bootstrap.ps1`) bu PC'de ~2,5 dk.

## Ölçülen rakamlar (seed 42, son hafta 16–22 Kasım 2026)
- Son hafta net ciro 125.274 USD: önceki 4 hafta ortalamasına göre **−%11,0**, önceki haftaya göre −%1,7, geçen yılın aynı haftasına göre −%23,1.
- Toplam yüklenen net ciro 13.702.201 USD; 147.840 satış satırı.

## Sıradaki adım
**Power BI Desktop hazır:** 2.160.1233.0 (Kasım 2026). PBIP ve PBIR bu sürümde genel kullanımda (önizleme ayarı gerekmiyor).
Test kaydından okunan biçim (A3 bunlara uyacak): `definition.pbir` 4.0 · report şeması 3.4.0 · page şeması 2.1.0 ·
`definition.pbism` 4.2 · TMDL compatibilityLevel 1606 · tema Fluent2-CY26SU11 · `.platform` şeması 2.0.0.
Kararlar: model kültürü `en-US` (Desktop varsayılanı tr-TR), otomatik tarih tabloları kapalı (`DIM_DATE` var).
A3 · Power BI (PBIP/TMDL/PBIR): önce Microsoft'un güncel PBIP/TMDL/PBIR dokümantasyonu kontrol edilecek, sonra A3-a model (TMDL) ve 1. sayfa.

## Açık sorunlar / notlar
- Power BI Desktop kurulu (2.160.1233.0).
- n8n kurulu değil (A6'dan önce).
- Bu PC'de 3 SQL Server örneği var; proje `localhost` (2022 Developer, 16.x) kullanıyor.
- `ai_insights` tablosu A4'te gelecek; A3'teki AI yorum kutusu ona bağlanacak.
- ETL'in büyük kısmı FACT_STOCK_DAILY'nin (276 bin satır) yüklenmesi; şimdilik sorun değil.

## Yeni PC'de başlatma
```powershell
git clone https://github.com/burakOzden1/erp-ai-analyst.git
cd erp-ai-analyst
.\scripts\bootstrap.ps1        # .env yoksa .env.example'dan oluşturur
```
Önkoşullar: SQL Server 2022, ODBC Driver 18, `sqlcmd`, `uv`.
