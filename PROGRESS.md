# PROGRESS

> Oturum başında: `git pull` → bu dosyayı oku → kaldığın yerden devam et.
> Her aşama ve oturum sonunda güncelle, commit et, push et.
> Hızlı genel bakış: [docs/PROJECT_MAP.md](docs/PROJECT_MAP.md) (görsel + ağaç); her aşama sonunda o da güncellenir.

**Son güncelleme:** 2026-12-22

## Aktif aşama
**A7 · Paketleme** — README, mimari şema, ölçümler, demo senaryosu ve Upwork metni hazır. **Kullanıcıda:** 4 Power BI ekran görüntüsü, demo videosu, repoyu public yapmak.

## Aşama durumu
| Aşama | Durum |
|---|---|
| A0 · Kurulum | ✅ Tamam |
| A1 · Sentetik veri üretici | ✅ Tamam |
| A2 · ETL + veri kalitesi | ✅ Tamam |
| A3 · Power BI (PBIP/TMDL/PBIR) | ✅ Tamam (son yerleşim düzeltmelerinin ekran görüntüsü görülmedi) |
| A4 · "Neden" motoru + AI yorumu | ✅ Tamam |
| A5 · ML katmanı | ✅ Tamam |
| A6 · Otomasyon (FastAPI + n8n) | ✅ Tamam |
| A7 · Paketleme | ⏳ Metinler hazır; ekran görüntüleri ve video kullanıcıda |

## Son yapılan
- **Docker paketi:** `docker-compose.yml` (db: SQL Server 2022 Developer · app: servis, ilk açılışta demo verisini yükler · n8n 2.50.14: iki akışı `http://app:8000` ile kendisi içe aktarır), `Dockerfile` (python 3.12 bookworm + ODBC 18 + sqlcmd + uv 0.9.5), `docker/entrypoint.sh`, `docker/n8n-init.sh`, `scripts/docker-up.ps1` (.env + rastgele SA parolası + bekleme). Portlar yalnız 127.0.0.1; `DB_HOST_PORT`/`API_HOST_PORT`/`N8N_HOST_PORT` ile değişir.
- **Docker testi (bu PC, temiz klon, boş volume):** 208 sn'de hazır; sayılar yerel kurulumla aynı; konteynerde 92 test geçti; n8n → app erişimi, günlük (6 uyarı) ve haftalık çalışma OK. Test sonrası konteyner/volume silindi, imajlar duruyor. PowerShell 5.1 stderr sorunu betikte çözüldü.
- **A7 README:** problem → ne yapar → mimari ([docs/architecture.png](docs/architecture.png), kaynağı .svg) → ölçülen sonuçlar → AI'ın dürüst tutulması → ekran görüntüleri → kurulum.
- **A7 `analyst.benchmark`:** haftalık + günlük çalışmayı 3'er kez ölçer → `eval/run_times.md`. 2026-12-21: haftalık medyan 72 sn (68–100), günlük 61 sn (57–70); sürenin ~%70'i ETL. Bellek doluyken 137–222 sn görüldü (README'de yazıyor). Elle rapor süresi ölçülmedi, karşılaştırma iddiası yok.
- **A7 `evaluate`:** veri hatası yakalama da ölçülüyor: her seed'de 10/10, fazladan bulgu 0. 92 test geçiyor.
- **A7 metinler:** [docs/demo_script.md](docs/demo_script.md) (90 sn), [docs/upwork_portfolio.md](docs/upwork_portfolio.md) (portföy + Project Catalog taslağı; fiyatlar kullanıcıda).
- **A6 gerçek test:** n8n (yerel, `npm install -g n8n`) + Gmail OAuth (Google Cloud'da kendi OAuth istemcisi, Gmail API açık). Haftalık ve günlük akış elle çalıştırıldı, iki e-posta da geldi. İlk denemede "Forbidden": Gmail API projede kapalıydı.
- **A6 `analyst.pipeline` + `analyst.api`:** `POST /run-weekly` ve `POST /run-daily-alerts`; hazır e-posta (konu + HTML) döner, göndermeyi n8n yapar. Aynı anda tek çalışma (409). Giriş yok, bu yüzden yalnızca 127.0.0.1.
- **A6 `analyst.report_email`:** haftalık rapor ve günlük uyarı e-postası. Günlük uyarı yalnızca "şimdi sipariş ver" ürünleri ve süren düşüşler için; yoksa e-posta yok. Aynı uyarı, sürdükçe her gün tekrarlanır (bilinçli sadelik).
- **A6 n8n:** `weekly_report.json` (Pzt 08:00), `daily_alerts.json` (Sal–Cmt 08:00). Çalışma başarısız olursa "failed" e-postası gider. n8n 2.50 ile denendi (Gmail düğümü hariç). **n8n'den dışa aktarılan dosyayı commit etme: adresin içinde kalır.**
- **Yarım hafta düzeltmesi:** veri hafta ortasında biterse rapor, tahmin ve anomali son *tam* haftayı kullanır (önceden ETL haftayı Pazar'a tamamlıyordu). Power BI `Report Week Index` de aynı kuralda; **Desktop'ta henüz görülmedi.**
- **Bellek:** `analyst/__init__.py` matematik kütüphanelerini 2 iş parçacığıyla sınırlar; 1,6 GB → 0,36 GB.
- **A5 `analyst.forecast`:** tüm ürünler için tek LightGBM modeli, 8 hafta; stoksuz haftalar düşük talep sayılmaz. → `dw.FORECAST_WEEKLY`, `dw.STOCK_OUTLOOK` (bitiş tarihi, 10 gün altı risk, "şimdi sipariş ver").
- **A5 `analyst.anomalies`:** müşteri/ürün/kategori/bölge; z-skor + IsolationForest → `dw.ANOMALIES` (Power BI'da henüz gösterilmiyor; A6 uyarıları kullanacak).
- **A5 `analyst.evaluate`:** ayarlar seed 1–4'te seçildi ve donduruldu, seed 42 sınav. **Eşikleri seed 42'ye bakarak değiştirme.** Sonuç: `eval/results.md`.
- Power BI sayfa 3: tahmin çizgisi ve "Runs out on" sütunu (model 11 pbi tablosu, 9 ilişki). **Desktop'ta henüz açılıp görülmedi.**
- `dw.DIM_DATE` tahmin haftalarını da kapsıyor (2027 sonuna kadar).
- **A4 `analyst.pvm`:** geçen hafta ↔ önceki 4 hafta ortalaması; PVM, en çok düşen müşteri/ürün/bölge, alımı kesen düzenli müşteriler, stok riski → tek JSON. ABC Ltd. (6 hafta, önceden 16.815 USD/hafta) ve West bulunuyor.
- **A4 `analyst.number_gate`:** metindeki her sayı, birimiyle birlikte hesaplanan değerlerle karşılaştırılır. Sınırı: doğru sayının yanlış isme/yöne bağlanmasını yakalamaz (açık +/− işareti hariç).
- **Müşteri-bölge kontrolü (`narrator.check_regions`):** ilk gerçek AI metni South müşterisini West'e bağladı, sayılar doğru olduğu için kapı yakalamadı. Artık bölge veride var ve yanlış eşleşme reddediliyor.
- **A4 `analyst.narrator`:** Claude en fazla 3 cümle + 3 aksiyon yazar; kapıdan geçmezse 1 tekrar, yine olmazsa (veya API yoksa) sabit kurallı "figures-only" metin yazılır ve log'a düşer. Hafta başına tek satır `dw.AI_INSIGHTS`.
- Sayfa 1'e "Recommended actions" kutusu eklendi.
- **A3-a model (TMDL)** `powerbi/ERPAnalyst.SemanticModel/`: A3'te 9 tablo (pbi görünümleri) + hesaplanmış `PVM Step` tablosu, 6 ilişki, en-US. Sunucu/veritabanı `SqlServer` / `SqlDatabase` parametrelerinde.
- **A3-c rapor (PBIR)** `powerbi/ERPAnalyst.Report/`: 1 Executive Summary · 2 Sales Breakdown (PVM şelalesi) · 3 Stock Risk · 4 Data Quality. JSON dosyaları Microsoft şemalarına uyuyor.
- **A3-b doğrulama:** `analyst.verify_powerbi`, açık Desktop'ın motoruna DAX sorgusu gönderip SQL hesabıyla karşılaştırır (`scripts/query_pbi.ps1`; Modeling MCP gerekmedi). Sonuç 31/31: `eval/powerbi_measure_check.md`.
- **PVM tanımı (A4 `pvm.py` aynısını kullanmalı):** geçen hafta ↔ önceki 4 haftanın ortalaması; fiyat = Σ(P1−P0)·Q1, hacim = (Q1−Q0)·ort. P0, karışım = kalan. Python karşılığı `pvm.price_volume_mix`.
- **`dw.AI_INSIGHTS` + `pbi.V_AI_INSIGHTS`** narrator tarafından doldurulur.
- 90 pytest testi geçiyor.

## Ölçülen rakamlar (seed 42, son hafta 16–22 Kasım 2026)
- Son hafta net ciro 125.274 USD: önceki 4 hafta ortalamasına göre **−%11,0**, önceki haftaya göre −%1,7, geçen yılın aynı haftasına göre −%23,1.
- Toplam yüklenen net ciro 13.702.201 USD; 147.840 satış satırı.
- Son hafta marj %30,0; stok riski olan ürün 5; stok devir hızı 9,2x; stokta kalma günü (tüm ürünler) 43,9; DQ sorunu 10 (risk altındaki tutar 2.662,65 USD).

- Tahmin (son 24 hafta): haftalık WAPE **%36,6**; geçen yılın aynı haftası %46,8; 4 hafta ortalaması %39,2. Haftalık MAPE %102 (az satan ürünler şişiriyor); 8 haftalık toplam MAPE'de model referanstan iyi değil (%83,7 / %83,2).
- Anomali: 6/6 olay, 14 alarm, 8 yanlış (isabet %43). Seed 2 ve 4'te birer stok bitişi kaçtı. Stok riski 4/4.

- Çalışma süresi (bu PC): günlük akış 47–65 sn (4 ölçüm), bunun 35–47 sn'si ETL. Haftalık akış ~7 sn daha uzun olmalı; ölçülen iki haftalık çalışma bellek sıkışıkken 137 ve 222 sn sürdü. "<1 dk" iddiasını A7'de ölçmeden yazma.

## Sıradaki adım
1. Kullanıcı Power BI'da Refresh sonrası 4 sayfanın görüntüsünü `docs/screenshots/` altına koyar: `pbi_1_summary.png`, `pbi_2_breakdown.png`, `pbi_3_stock.png`, `pbi_4_quality.png` (README bunlara bağlı). Bu, A5/A6 Power BI değişikliklerinin (Report Week Index, tahmin çizgisi, Runs out on) ilk görsel kontrolü olur.
2. Kullanıcı başka bir PC'de Docker kurulumunu dener: `git clone` → `.\scripts\docker-up.ps1` → n8n'de hesap + Gmail → Execute.
3. Demo videosu (docs/demo_script.md), Upwork'e yükleme, repoyu public yapma: kullanıcıda.
4. İki n8n akışı Active olmalı (n8n ve servis açık; PC kapalıysa 08:00 çalışmaz).
2. Ölçüler son düzeltmelerden sonra yeniden karşılaştırılmadı (kullanıcı istemedi); gerekirse `analyst.verify_powerbi`.

Biçim notu: `definition.pbir` 4.0 · report şeması 3.3.0 (yayımlanan en son; Desktop 3.4.0 yazıyor) · page 2.1.0 · visualContainer 2.13.0 ·
`definition.pbism` 4.2 · TMDL compatibilityLevel 1606 · tema Fluent2-CY26SU11.

## Açık sorunlar / notlar
- Sınır: fiyat artışını hiçbir anomali dedektörü aramıyor (PVM fiyat etkisini hesaplıyor).
- Power BI Desktop kurulu (2.161.732.0).
- n8n bu PC'de kurulu (`npm install -g n8n`, başlatmak: `n8n`). `npx n8n` kilit hatası verdi (ECOMPROMISED). Gmail için Google Cloud'da Gmail API **açık** olmalı, yoksa "Forbidden".
- Bu PC'de 3 SQL Server örneği var; proje `localhost` (2022 Developer, 16.x) kullanıyor.
- `02_star_schema.sql` yeniden çalışırsa `dw.AI_INSIGHTS` ve ML tabloları sıfırlanır; narrator, forecast ve anomalies tekrar çalıştırılmalı. Panodaki kutu yalnızca `gate_passed = 1` satırları gösterir.
- Bu PC'de boş bellek düşük (~0,5 GB görüldü): SQL sorguları bellek bekleyebilir, Desktop yavaş açılabilir.
- ETL'in büyük kısmı FACT_STOCK_DAILY'nin (276 bin satır) yüklenmesi; şimdilik sorun değil.

## Yeni PC'de başlatma
```powershell
git clone https://github.com/burakOzden1/erp-ai-analyst.git
cd erp-ai-analyst
.\scripts\bootstrap.ps1        # .env yoksa .env.example'dan oluşturur
```
Önkoşullar: SQL Server 2022, ODBC Driver 18, `sqlcmd`, `uv`.
