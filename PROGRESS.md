# PROGRESS

> Oturum başında: `git pull` → bu dosyayı oku → kaldığın yerden devam et.
> Her aşama ve oturum sonunda güncelle, commit et, push et.

**Son güncelleme:** 2026-11-26

## Aktif aşama
**A1 · Sentetik veri üretici** — tamamlandı, **kullanıcı kontrolü / A2 onayı bekleniyor**.

## Aşama durumu
| Aşama | Durum |
|---|---|
| A0 · Kurulum | ✅ Tamam |
| A1 · Sentetik veri üretici | ✅ Tamam (onay bekliyor) |
| A2 · ETL + veri kalitesi | — |
| A3 · Power BI (PBIP/TMDL/PBIR) | — |
| A4 · "Neden" motoru + AI yorumu | — |
| A5 · ML katmanı | — |
| A6 · Otomasyon (FastAPI + n8n) | — |
| A7 · Paketleme | — |

## Son yapılan
- A1: `sql/01_source_schema.sql` — `erp` şemasında 8 kaynak tablo, adlar BÜYÜK HARF (REGIONS, SALES_REPS, CUSTOMERS, PRODUCTS, PRODUCT_PRICE_HISTORY, SALES_INVOICE_HEADER, SALES_INVOICE_LINE, STOCK_MOVEMENTS). Fatura tablolarında bilinçli olarak FK yok.
- `analyst.generate_data`: seed 42, 104 hafta (bitiş = son tam haftanın pazarı), 300 müşteri, 400 ürün; ~147 bin fatura satırı, ~13,4 M USD ciro. Üretim ~2 sn, SQL yükleme ~23 sn.
- Stok günlük simüle ediliyor (yeniden sipariş noktası politikası); stok yoksa satış kesiliyor → kayıp satış.
- `eval/planted_events.csv`: 21 olay (churn, fiyat artışı, 3 stock-out, kampanya, bölge düşüşü, 4 stok riski, 10 veri hatası); etki büyüklükleri üretilen veriden ölçülüyor.
- Kararlar: para birimi yalnızca USD (`currency_code` kolonu ileride çoklu para için hazır); 4 veri hatası türü.
- 11 pytest testi geçiyor (tekrar üretilebilirlik, olaylar, stok asla negatif değil, satış = stok çıkışı).
- `bootstrap.ps1` sqlcmd argüman hatası düzeltildi; tam akış bu PC'de çalıştı.

## Sıradaki adım
A2 · ETL + veri kalitesi: `sql/02_star_schema.sql` (dim_date, dim_customer, dim_product, dim_region, fact_sales, fact_stock_daily, dq_issues), `etl.py`, `sql/03_views_powerbi.sql`.

## Açık sorunlar / notlar
- Power BI Desktop bu PC'de bulunamadı (A3'ten önce kurulmalı; Store sürümü önerilir).
- n8n kurulu değil (A6'dan önce).
- Bu PC'de 3 SQL Server örneği var; proje `localhost` (2022 Developer, 16.x) kullanıyor.
- Veri bitiş tarihi bugünden türetiliyor; farklı haftada çalıştırılırsa tarihler kayar ve `planted_events.csv` değişir. Sabitlemek için: `--end-date 2026-11-22`.
- Ölçülen demo rakamları (seed 42): son hafta geçen yılın aynı haftasına göre −%21, son 4 hafta ortalamasına göre −%8. Demo metni bu gerçek rakamlarla yazılacak.

## Yeni PC'de başlatma
```powershell
git clone https://github.com/burakOzden1/erp-ai-analyst.git
cd erp-ai-analyst
.\scripts\bootstrap.ps1        # .env yoksa .env.example'dan oluşturur
```
Önkoşullar: SQL Server 2022, ODBC Driver 18, `sqlcmd`, `uv`.
