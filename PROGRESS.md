# PROGRESS

> Oturum başında: `git pull` → bu dosyayı oku → kaldığın yerden devam et.
> Her aşama ve oturum sonunda güncelle, commit et, push et.
> Hızlı genel bakış: [docs/PROJECT_MAP.md](docs/PROJECT_MAP.md) (görsel + ağaç); her aşama sonunda o da güncellenir.

**Son güncelleme:** 2026-12-16

## Aktif aşama
**A4 · "Neden" motoru + AI yorumu** — tamamlandı, gerçek Claude yorumu (claude-sonnet-5-5) sayı kapısından geçti ve `dw.AI_INSIGHTS`'ta. **A5 onayı bekleniyor.**

## Aşama durumu
| Aşama | Durum |
|---|---|
| A0 · Kurulum | ✅ Tamam |
| A1 · Sentetik veri üretici | ✅ Tamam |
| A2 · ETL + veri kalitesi | ✅ Tamam |
| A3 · Power BI (PBIP/TMDL/PBIR) | ✅ Tamam (son yerleşim düzeltmelerinin ekran görüntüsü görülmedi) |
| A4 · "Neden" motoru + AI yorumu | ✅ Tamam (onay bekliyor) |
| A5 · ML katmanı | — |
| A6 · Otomasyon (FastAPI + n8n) | — |
| A7 · Paketleme | — |

## Son yapılan
- **A4 `analyst.pvm`:** geçen hafta ↔ önceki 4 hafta ortalaması; PVM, en çok düşen müşteri/ürün/bölge, alımı kesen düzenli müşteriler, stok riski → tek JSON. ABC Ltd. (6 hafta, önceden 16.815 USD/hafta) ve West bulunuyor.
- **A4 `analyst.number_gate`:** metindeki her sayı, birimiyle birlikte hesaplanan değerlerle karşılaştırılır. Sınırı: doğru sayının yanlış isme/yöne bağlanmasını yakalamaz (açık +/− işareti hariç).
- **Müşteri-bölge kontrolü (`narrator.check_regions`):** ilk gerçek AI metni South müşterisini West'e bağladı, sayılar doğru olduğu için kapı yakalamadı. Artık bölge veride var ve yanlış eşleşme reddediliyor.
- **A4 `analyst.narrator`:** Claude en fazla 3 cümle + 3 aksiyon yazar; kapıdan geçmezse 1 tekrar, yine olmazsa (veya API yoksa) sabit kurallı "figures-only" metin yazılır ve log'a düşer. Hafta başına tek satır `dw.AI_INSIGHTS`.
- Sayfa 1'e "Recommended actions" kutusu eklendi.
- **A3-a model (TMDL)** `powerbi/ERPAnalyst.SemanticModel/`: 9 tablo (pbi görünümleri) + hesaplanmış `PVM Step` tablosu, 6 ilişki, en-US. Sunucu/veritabanı `SqlServer` / `SqlDatabase` parametrelerinde.
- **A3-c rapor (PBIR)** `powerbi/ERPAnalyst.Report/`: 1 Executive Summary · 2 Sales Breakdown (PVM şelalesi) · 3 Stock Risk · 4 Data Quality. JSON dosyaları Microsoft şemalarına uyuyor.
- **A3-b doğrulama:** `analyst.verify_powerbi`, açık Desktop'ın motoruna DAX sorgusu gönderip SQL hesabıyla karşılaştırır (`scripts/query_pbi.ps1`; Modeling MCP gerekmedi). Sonuç 31/31: `eval/powerbi_measure_check.md`.
- **PVM tanımı (A4 `pvm.py` aynısını kullanmalı):** geçen hafta ↔ önceki 4 haftanın ortalaması; fiyat = Σ(P1−P0)·Q1, hacim = (Q1−Q0)·ort. P0, karışım = kalan. Python karşılığı `pvm.price_volume_mix`.
- **`dw.AI_INSIGHTS` + `pbi.V_AI_INSIGHTS`** narrator tarafından doldurulur.
- 69 pytest testi geçiyor.

## Ölçülen rakamlar (seed 42, son hafta 16–22 Kasım 2026)
- Son hafta net ciro 125.274 USD: önceki 4 hafta ortalamasına göre **−%11,0**, önceki haftaya göre −%1,7, geçen yılın aynı haftasına göre −%23,1.
- Toplam yüklenen net ciro 13.702.201 USD; 147.840 satış satırı.
- Son hafta marj %30,0; stok riski olan ürün 5; stok devir hızı 9,2x; stokta kalma günü (tüm ürünler) 43,9; DQ sorunu 10 (risk altındaki tutar 2.662,65 USD).

## Sıradaki adım
1. Onaydan sonra A5: `forecast.py` (8 haftalık tahmin, geçen yılın aynı haftasıyla karşılaştırma, MAPE), `anomalies.py` (z-skor + IsolationForest), `eval/results.md` (precision / recall).
2. Ölçüler son düzeltmelerden sonra yeniden karşılaştırılmadı (kullanıcı istemedi); gerekirse `analyst.verify_powerbi`.

Biçim notu: `definition.pbir` 4.0 · report şeması 3.3.0 (yayımlanan en son; Desktop 3.4.0 yazıyor) · page 2.1.0 · visualContainer 2.13.0 ·
`definition.pbism` 4.2 · TMDL compatibilityLevel 1606 · tema Fluent2-CY26SU11.

## Açık sorunlar / notlar
- Power BI Desktop kurulu (2.160.1233.0).
- n8n kurulu değil (A6'dan önce).
- Bu PC'de 3 SQL Server örneği var; proje `localhost` (2022 Developer, 16.x) kullanıyor.
- `02_star_schema.sql` yeniden çalışırsa `dw.AI_INSIGHTS` sıfırlanır; narrator tekrar çalıştırılmalı. Panodaki kutu yalnızca `gate_passed = 1` satırları gösterir.
- Bu PC'de boş bellek düşük (~0,5 GB görüldü): SQL sorguları bellek bekleyebilir, Desktop yavaş açılabilir.
- ETL'in büyük kısmı FACT_STOCK_DAILY'nin (276 bin satır) yüklenmesi; şimdilik sorun değil.

## Yeni PC'de başlatma
```powershell
git clone https://github.com/burakOzden1/erp-ai-analyst.git
cd erp-ai-analyst
.\scripts\bootstrap.ps1        # .env yoksa .env.example'dan oluşturur
```
Önkoşullar: SQL Server 2022, ODBC Driver 18, `sqlcmd`, `uv`.
