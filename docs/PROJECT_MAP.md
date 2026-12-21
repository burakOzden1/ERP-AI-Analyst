# ERP AI Analyst · proje haritası

> Başka projeden döndüğünde ilk bakacağın yer. Her aşama sonunda PROGRESS.md ile birlikte güncellenir.
> **Son güncelleme:** 2026-12-21 · **Durum:** A0–A6 bitti; A7 metinleri hazır, ekran görüntüleri ve video bekliyor

![Proje haritası](project_map.svg)

**Tek cümlede:** Sahte bir toptancının satış ve stok verisinden her pazartesi kendiliğinden
"ne oldu, neden oldu, ne yapmalı" raporu çıkaran bir AI analist. Amaç: Upwork portföyü.

**Demo hikâyesi:** Pazartesi sabahı yönetici e-postayı açar: "Ciro %11 düştü, en büyük sebep
ABC Ltd. 6 haftadır alım yapmıyor; 4 üründe stok 10 gün içinde bitiyor." Kimse rapor hazırlamadı.

---

## 1. Ne yapıyoruz? (amaç ağacı)

```
AI Analist
├── ① VERİ            sahte ama gerçekçi bir ERP                         ✅ A1
│   ├── 300 müşteri, 400 ürün, 4 bölge, 2 yıl, ~150 bin fatura satırı
│   └── bilerek gizlenen 21 olay → "sistem bunları bulabilecek mi?" sınavı
│       ├── ABC Ltd. alımı kesti (churn)
│       ├── Soft Drinks'e %15 zam → satış düştü
│       ├── 3 üründe tedarik gecikmesi → stok bitti (20–26 gün)
│       ├── Snacks'te 1 haftalık kampanya
│       ├── West bölgesinde ani düşüş
│       ├── 4 üründe stok 10 gün içinde bitecek
│       └── 10 veri hatası (negatif miktar, mükerrer fatura, boş fiyat, yetim kayıt)
│
├── ② TEMİZLİK         ham veriyi analiz edilebilir hale getir               ✅ A2
│   ├── yıldız şema (satış + günlük stok; etrafında tarih/müşteri/ürün/bölge)
│   ├── 4 kalite kontrolü → 10 hatanın 10'u yakalandı, yanlış alarm 0
│   └── mutabakat: hiçbir satır / kuruş kaybolmuyor, tutmazsa yükleme durur
│
├── ③ PANO             Power BI, 4 sayfa                                    ✅ A3
│   ├── Yönetici özeti (KPI + AI yorum kutusu)          ✅
│   ├── Satış kırılımı (ürün/müşteri/bölge, fiyat-hacim-karışım şelalesi)
│   ├── Stok riski
│   └── Veri kalitesi
│
├── ④ "NEDEN" MOTORU   rakamı açıkla                                        ✅ A4
│   ├── PVM: ciro farkı = fiyat etkisi + hacim etkisi + karışım etkisi
│   ├── Claude: hesaplanmış rakamlardan 3 cümle yorum + 3 aksiyon
│   └── SAYI KAPISI: yorumdaki her sayı Python'un hesabıyla eşleşmeli
│
├── ⑤ ML               geleceği tahmin et, tuhaflığı yakala                 ✅ A5
│   ├── 8 haftalık talep tahmini → stok kaç günde biter (hata: geçen yıl yöntemine göre %22 az)
│   ├── anomali tespiti (müşteri / ürün / kategori / bölge)
│   └── ÖLÇÜM: gizli 6 olayın 6'sı bulundu; 14 alarmın 8'i yanlış
│
├── ⑥ OTOMASYON        kimse dokunmadan çalışsın                            ✅ A6
│   ├── FastAPI: /run-weekly, /run-daily-alerts
│   └── n8n: her pazartesi 08:00 → rapor → Gmail (sadece test adresine); Sal–Cmt kritik uyarılar
│
└── ⑦ PAKETLEME        portföye koy (atlanamaz)                             ⏳ A7
    ├── README, mimari şema, ölçülmüş sonuçlar
    ├── 90 sn demo videosu senaryosu
    └── Upwork portföy metni + Project Catalog paketi
```

## 2. Veri nereden nereye akıyor?

| Adım | Ne yapar | Nerede |
|---|---|---|
| `generate_data.py` | Sahte ERP verisini ve gizli olayları üretir | → `erp` şeması |
| `erp` | Ham ERP: 8 tablo (BÜYÜK HARF adlar). **Sadece okunur.** | SQL Server |
| `etl.py` | Temizler, kalite kontrolü yapar, yıldız şemaya yükler | `erp` → `dw` |
| `dw` | Yıldız şema + `DQ_ISSUES` (hatalar) + `ETL_RUN` (yükleme kaydı) | SQL Server |
| `pbi` | Power BI'ın okuduğu görünümler (vitrin) | SQL Server |
| Power BI | 4 sayfalık pano | `powerbi/` (A3) |
| `pvm` · `forecast` · `anomalies` | Neden düştü? Ne zaman biter? Ne tuhaf? | `dw` (A4–A5) |
| `narrator` | Claude yorum yazar, sayı kapısı kontrol eder → `ai_insights` | A4 |
| n8n | Her pazartesi raporu e-postayla gönderir | A6 |

Hepsi tek veritabanında (`ERPAnalyst`), üç ayrı şemada: **erp** = ham, **dw** = analiz, **pbi** = vitrin.

## 3. Dosya ağacı

```
ERP-AI-Analyst/
├── CLAUDE.md               proje brifi (kurallar + aşamalar)
├── PROGRESS.md             devir defteri: nerede kaldık, sırada ne var
├── README.md               portföy sayfası: problem, mimari, ölçülen sonuçlar, kurulum
├── pyproject.toml, uv.lock Python 3.12 bağımlılıkları
├── .env.example            ayar şablonu (gerçek .env git'e girmez)
├── docker-compose.yml      Docker: db (SQL Server) + app (servis) + n8n, portlar yalnız bu PC'de
├── Dockerfile              servis imajı: Python + ODBC 18 + sqlcmd
├── docker/                 konteyner başlatma betikleri (ilk açılışta veri yükleme, n8n akış içe aktarma)
│
├── scripts/
│   ├── query_pbi.ps1       açık Power BI modeline DAX sorgusu (salt okunur)
│   ├── docker-up.ps1       ★ YENİ PC'DE TEK KOMUT (Docker): .env + parola → konteynerler → hazır olana kadar bekle
│   └── bootstrap.ps1       Docker'sız kurulum: kur → şema → veri → ETL → tahmin → anomali
│
├── sql/
│   ├── 01_source_schema.sql   erp.* : 8 ham ERP tablosu
│   ├── 02_star_schema.sql     dw.*  : DIM_*, FACT_SALES, FACT_STOCK_DAILY, DQ_ISSUES, ETL_RUN, AI_INSIGHTS,
│   │                          FORECAST_WEEKLY, STOCK_OUTLOOK, ANOMALIES
│   └── 03_views_powerbi.sql   pbi.* : Power BI'ın okuduğu 11 görünüm
│
├── src/analyst/
│   ├── config.py           .env'den bağlantı ayarları
│   ├── check_db.py         SQL Server bağlantı testi
│   ├── generate_data.py    ★ sahte veri + gizli olaylar (seed 42, bitiş 22.11.2026)
│   ├── etl.py              ★ erp → dw, kalite kontrolleri, mutabakat
│   ├── check_measures.py   Power BI ölçülerinin SQL'den beklenen değerleri
│   ├── pvm.py              ★ neden motoru: fiyat/hacim/karışım, kim düştü, kim alımı kesti
│   ├── number_gate.py      ★ sayı kapısı: hesaplanmamış sayı rapora giremez
│   ├── narrator.py         ★ Claude yorumu + 3 aksiyon → dw.AI_INSIGHTS
│   ├── report_email.py    ★ haftalık rapor + günlük uyarı e-postası (HTML)
│   ├── pipeline.py        ★ tüm adımlar sırayla: ETL → tahmin → anomali → neden → yorum → e-posta
│   ├── api.py             ★ n8n'in çağırdığı servis (/run-weekly, /run-daily-alerts)
│   ├── history.py         ML için haftalık satış + stok geçmişi
│   ├── forecast.py        ★ 8 haftalık tahmin + stok bitiş tarihi
│   ├── anomalies.py       ★ olağandışı haftalar (z-skor + IsolationForest)
│   ├── evaluate.py        ★ sınav: gizli olayların kaçı bulundu → eval/results.md
│   └── verify_powerbi.py   açık Desktop'taki DAX ölçüleri ↔ SQL karşılaştırması
│
├── eval/
│   ├── planted_events.csv  cevap anahtarı: gizlenen 21 olay
│   ├── results.md         ★ ölçülen sonuçlar (tahmin hatası, yakalama oranı)
│   └── powerbi_measure_check.md  DAX ↔ SQL sonucu (31/31)
│
├── tests/                  90 test (hepsi geçiyor)
│
├── docs/
│   ├── PROJECT_MAP.md      bu dosya
│   └── project_map.svg     tek bakışta görsel
│
├── powerbi/
│   ├── ERPAnalyst.pbip     ★ Desktop'ta bunu aç
│   ├── ERPAnalyst.SemanticModel/  model (TMDL): tablolar, ilişkiler, DAX ölçüleri
│   ├── ERPAnalyst.Report/         rapor (PBIR): tema + sayfalar
│   └── CHECKLIST.md        Desktop'ta açınca kontrol listesi + beklenen değerler
│
└── n8n/
    ├── README.md           ★ kurulum adımları (Gmail'i burada bağlarsın)
    ├── weekly_report.json  Pazartesi 08:00
    └── daily_alerts.json   Salı–Cumartesi 08:00, sadece kritikse
```

## 4. Asla esnemeyen kurallar

1. **Sadece sahte veri.** İşyerinden / Netsis'ten tek satır yok.
2. **ERP'ye yazma yok.** Sipariş, onay, müşteriye mail yok (o iş #21 Order-to-Cash projesinin).
3. **AI sayı uydurmaz.** Rakam Python'dan, cümle Claude'dan.
4. **Gizli bilgi yok.** Anahtarlar sadece `.env`'de; repoda kişisel iletişim bilgisi yok.

## 5. Önemli rakamlar (seed 42, son hafta 16–22 Kasım 2026)

| | |
|---|---|
| Son hafta net ciro | 125.274 USD |
| Önceki 4 hafta ortalamasına göre | **−%11,0** |
| Önceki haftaya göre | −%1,7 |
| Geçen yılın aynı haftasına göre | −%23,1 |
| Toplam yüklenen ciro (2 yıl) | 13,7 M USD · 147.840 satış satırı |
| Veri kalitesi | 10 gizli hatanın 10'u yakalandı |
| Tahmin hatası (haftalık WAPE) | %36,6 · geçen yılın aynı haftası yöntemi %46,8 |
| Anomali | 6 olayın 6'sı bulundu · 14 alarm, isabet %43 |
| Stok bitme riski | gizlenen 4 ürünün 4'ü |

## 6. Hızlı komutlar

```powershell
.\scripts\docker-up.ps1                     # Docker ile her şeyi kur ve başlat (yeni PC)
.\scripts\bootstrap.ps1                     # Docker'sız kurulum
uv run pytest -q                            # testler
uv run python -m analyst.check_db           # SQL Server bağlantısı
uv run python -m analyst.generate_data      # sadece veriyi yeniden üret
uv run python -m analyst.etl                # sadece ETL
uv run python -m analyst.forecast           # tahmin + stok bitiş tarihi
uv run python -m analyst.anomalies          # anomaliler
uv run python -m analyst.api                # n8n'in çağırdığı servis (açık kalsın)
uv run python -m analyst.pipeline daily --out alerts.html   # e-postayı dosyaya yaz
uv run python -m analyst.evaluate           # sınavı yeniden ölç (~3 dk)
```
