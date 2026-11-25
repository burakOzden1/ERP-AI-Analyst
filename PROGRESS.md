# PROGRESS

> Oturum başında: `git pull` → bu dosyayı oku → kaldığın yerden devam et.
> Her aşama ve oturum sonunda güncelle, commit et, push et.

**Son güncelleme:** 2026-11-25

## Aktif aşama
**A1 · Sentetik veri üretici** — kaynak şema önerildi, **onay bekleniyor** (kod yazılmadı).

## Aşama durumu
| Aşama | Durum |
|---|---|
| A0 · Kurulum | ✅ Tamam |
| A1 · Sentetik veri üretici | ⏳ Şema onayı bekleniyor |
| A2 · ETL + veri kalitesi | — |
| A3 · Power BI (PBIP/TMDL/PBIR) | — |
| A4 · "Neden" motoru + AI yorumu | — |
| A5 · ML katmanı | — |
| A6 · Otomasyon (FastAPI + n8n) | — |
| A7 · Paketleme | — |

## Son yapılan
- A0: `uv` projesi (Python 3.12), klasör yapısı, `.env.example`, `.gitignore`, git.
- `analyst.check_db`: SQL Server bağlantı testi; `--create` ile `ERPAnalyst` veritabanını açar.
- `scripts/bootstrap.ps1`: yeni PC'de tek komutla kurulum (uv sync → DB → SQL şemaları → veri → ETL; henüz olmayan adımlar atlanır).
- GitHub private repo bağlandı: `burakOzden1/erp-ai-analyst`.

## Sıradaki adım
A1 kaynak şemasının onayı. Açık sorular:
1. Şema ve kolonlar uygun mu? (regions, sales_reps, customers, products, product_price_history, sales_invoice_header/line, stock_movements)
2. Veri hatası sayısı: 4 (negatif miktar, mükerrer fatura, eksik fiyat, yetim satır) mı, 3 mü?
3. Para birimi: USD mi?

Onaydan sonra: `sql/01_source_schema.sql` + `src/analyst/generate_data.py` + `eval/planted_events.csv`.

## Açık sorunlar / notlar
- Power BI Desktop bu PC'de bulunamadı (A3'ten önce kurulmalı; Store sürümü önerilir).
- n8n kurulu değil (A6'dan önce).
- Bu PC'de 3 SQL Server örneği var; proje `localhost` (2022 Developer, 16.x) kullanıyor.

## Yeni PC'de başlatma
```powershell
git clone https://github.com/burakOzden1/erp-ai-analyst.git
cd erp-ai-analyst
.\scripts\bootstrap.ps1        # .env yoksa .env.example'dan oluşturur
```
Önkoşullar: SQL Server 2022, ODBC Driver 18, `sqlcmd`, `uv`.
