# CLAUDE.md — AI Sales & Inventory Analyst (ERP) · Portföy Fikri #4

> Bu dosya Claude Code için proje brifidir. Her oturumun başında oku.
> Proje klasörü: `erp-ai-analyst`

---

## 1. Proje tek cümlede

ERP satış ve stok verisini her hafta kendiliğinden çeken, Power BI panosunu besleyen, **"ne oldu, neden oldu, ne yapmalı"** sorularını sayılarla yanıtlayan ve sonucu yöneticiye e-postayla gönderen bir **AI analist**.

**Demo hikâyesi (90 sn):** Pazartesi sabahı yönetici e-postasını açar. "Ciro %12 düştü. Düşüşün %70'i 3 müşteriden geliyor; en büyüğü ABC Ltd., 6 haftadır alım yapmıyor. 4 üründe 10 gün içinde stok bitme riski var." Kimse rapor hazırlamadı.

---

## 2. Neden bu proje (Upwork bağlamı)

- Portföy listesinde **25 ilanla** kalan fikirlerin en sık gelen iş türü: ham ERP verisini panoya ve rapora çevirme.
- Rakiplerin çoğu sadece pano yapar. Bu proje panonun üstüne üç katman ekler: **fiyat-hacim-karışım analizi**, **ML (tahmin + anomali)** ve **AI yorumu**.
- Kanıtladığı beceriler: Power BI, SQL Server, Python ETL, demand forecasting, anomaly detection, LLM reporting, n8n otomasyonu.

---

## 3. Kesin kurallar (asla esneme)

1. **Sadece sentetik veri.** Netsis'ten, işyerinden veya gerçek bir müşteriden tek satır bile kullanılmaz.
2. **Salt okunur analiz.** Sistem ERP'ye hiçbir şey yazmaz; sipariş açmaz, onay vermez, müşteriye e-posta göndermez. (Bu işler diğer proje olan #21 Order-to-Cash'in alanı; çakışma olmasın.) Tek çıktılar: analiz tabloları, Power BI, yöneticiye giden iç rapor e-postası.
3. **AI sayı uydurmaz.** Tüm rakamları Python hesaplar. LLM yalnızca hesaplanmış rakamlardan metin yazar. Metindeki her sayı hesaplanan değerle eşleşmezse rapor gönderilmez (bkz. A4 "sayı kapısı").
4. **Gizli bilgi yok.** API anahtarları ve bağlantı bilgileri yalnızca `.env` dosyasında. `.env` git'e girmez; `.env.example` girer.
5. **README ve repo'da kişisel iletişim bilgisi yok** (e-posta, telefon, site). Repo Upwork portföyünde gösterilecek.
6. **2 hafta sınırı.** Süre biterse A5 (ML) kısaltılır, A7 (paketleme) asla atlanmaz.

---

## 4. Teknoloji yığını

| Katman | Araç |
|---|---|
| Kaynak veritabanı | SQL Server 2022 Developer/Express (yerel) |
| Ortam | Python 3.12, `uv` |
| Veri | pandas, SQLAlchemy + pyodbc (ODBC Driver 18), Faker |
| ML | statsforecast (AutoETS) veya LightGBM, scikit-learn (IsolationForest) |
| AI | Anthropic Claude API (`anthropic` SDK), yapılandırılmış JSON girdi |
| Servis | FastAPI (n8n'in tetikleyeceği uç noktalar) |
| Pano | Power BI Project (PBIP): model TMDL, rapor PBIR (JSON) — dosyaları sen yazarsın, ben Desktop'ta açarım |
| Model doğrulama | Microsoft Power BI Modeling MCP (önizleme; yalnızca model/DAX, sayfaları değiştiremez) |
| Otomasyon | n8n (zamanlayıcı + Gmail) |
| Test | pytest |

> Emin olmadığın bir kütüphane sürümü veya API detayı varsa tahmin etme; dokümantasyona bak ya da bana sor.

---

## 5. Klasör yapısı (hedef)

```
erp-ai-analyst/
├── CLAUDE.md
├── README.md
├── .env.example
├── pyproject.toml
├── sql/
│   ├── 01_source_schema.sql      # ERP benzeri kaynak tablolar
│   ├── 02_star_schema.sql        # dim_* / fact_* tabloları
│   └── 03_views_powerbi.sql      # Power BI'ın okuyacağı görünümler
├── src/analyst/
│   ├── generate_data.py          # sentetik veri + bilinçli yerleştirilen olaylar
│   ├── etl.py                    # kaynak → yıldız şema + veri kalite kontrolleri
│   ├── pvm.py                    # fiyat-hacim-karışım ve kırılım analizi
│   ├── forecast.py               # talep tahmini + stok bitiş riski
│   ├── anomalies.py              # anomali tespiti
│   ├── narrator.py               # Claude ile yorum + sayı kapısı
│   ├── report_email.py           # HTML e-posta gövdesi
│   └── api.py                    # FastAPI: /run-weekly, /run-daily-alerts
├── powerbi/
│   ├── ERPAnalyst.pbip           # Desktop'ta açılan proje dosyası
│   ├── ERPAnalyst.SemanticModel/ # TMDL: tablolar, ilişkiler, DAX ölçüleri
│   ├── ERPAnalyst.Report/        # PBIR: sayfalar, görseller, tema (JSON)
│   └── CHECKLIST.md              # Desktop'ta açınca kontrol edeceklerim
├── n8n/
│   └── weekly_report.json        # dışa aktarılmış akış
├── eval/
│   └── results.md                # ölçülen sonuçlar
├── tests/
└── docs/
    ├── architecture.png
    └── demo_script.md
```

---

## 6. Veri tasarımı

**Kaynak (ERP benzeri) tablolar:** müşteri (cari), ürün (stok kartı), satış faturası başlık + satır, günlük stok hareketi, bölge, satış temsilcisi. Kolon adları İngilizce ve anlaşılır olsun (Upwork müşterisi okuyacak).

**Hacim:** 2 yıl günlük veri, ~300 müşteri, ~400 ürün, 4 bölge, ~150 bin fatura satırı. Gerçekçi sezonsallık (ay, hafta günü) ve ürün yaşam döngüsü.

**Bilinçli yerleştirilen olaylar (ground truth):** Sistem bunları bulabiliyor mu diye ölçeceğiz. `eval/planted_events.csv` dosyasına yaz:
- büyük bir müşterinin alımı kesmesi (churn)
- bir ürün grubunda fiyat artışı → hacim düşüşü
- stok bitişi (stock-out) → kayıp satış
- tek seferlik kampanya sıçraması
- bir bölgede ani düşüş
- 2–3 veri hatası (negatif miktar, mükerrer fatura) → kalite kontrolü yakalamalı

---

## 7. Aşamalar (her aşama sonunda DUR, özet ver, onayımı bekle)

### HAFTA 1 — Veri, pano, "neden" motoru

**A0 · Kurulum**
- `uv` projesi, klasör yapısı, `.env.example`, `.gitignore`, git init.
- SQL Server bağlantı testi scripti (`python -m analyst.check_db`).
- Bana kontrol etmem gereken komutları ver (SQL Server, ODBC sürücüsü, Power BI Desktop, n8n).

**A1 · Sentetik veri üretici**
- Önce kaynak şemayı göster, **onayımı bekle**, sonra kodla.
- `generate_data.py`: tekrar üretilebilir (sabit seed), parametreli.
- Yerleştirilen olayları `eval/planted_events.csv`'ye yaz.

**A2 · ETL + veri kalitesi**
- Kaynak → yıldız şema: `dim_date`, `dim_customer`, `dim_product`, `dim_region`, `fact_sales`, `fact_stock_daily`.
- Kalite kontrolleri: negatif miktar, mükerrer fatura, yetim kayıt, eksik fiyat. Sonuç `dq_issues` tablosuna.
- Power BI görünümleri (`03_views_powerbi.sql`).

**A3 · Power BI — dosya olarak sen kuracaksın (PBIP / TMDL / PBIR)**
- Yöntem: Raporu elle tıklayarak değil, Power BI Project (PBIP) metin dosyaları olarak üret. Ben yalnızca Desktop'ta açıp kontrol edeceğim.
- Başlamadan önce Microsoft'un güncel PBIP, TMDL ve PBIR dokümantasyonunu ve şemalarını kontrol et; format detayını tahmin etme.
- **A3-a · Model (TMDL):** SQL Server görünümlerine bağlı tablolar, ilişkiler (yıldız şema), tarih tablosu işaretlemesi ve DAX ölçüleri: ciro, brüt kâr, marj %, geçen hafta/yıl farkı, stok devir hızı, stokta kalma günü (days of cover). Ölçüleri bir klasörde (display folder) grupla.
- **A3-b · Doğrulama:** Ben modeli Desktop'ta açınca Power BI Modeling MCP ile bağlan, her ölçüyü bir DAX sorgusuyla çalıştır ve sonucu SQL'deki aynı hesapla karşılaştır. Uyuşmazlık varsa düzelt. (MCP kurulumunu benim yapmam gereken adımlarla anlat; MCP yoksa bu adımı SQL karşılaştırma scriptiyle yap.)
- **A3-c · Rapor (PBIR):** Tema + 4 sayfa:
  1. Yönetici özeti (KPI kartları + AI yorum kutusu)
  2. Satış kırılımı (ürün / müşteri / bölge, PVM şelale grafiği)
  3. Stok riski (bitme riski tablosu, tahmin çizgisi)
  4. Veri kalitesi
- Önce **1. sayfayı** yap, açıp kontrol etmemi bekle; açılıyorsa kalan 3 sayfaya geç. Desktop'ta açılmayan bir görsel olursa onu basitleştir veya `CHECKLIST.md`'ye "elle eklenecek" diye yaz; tüm raporu riske atma.
- AI yorumları `ai_insights` tablosundan okunacak; böylece Power BI'da da görünür.
- Her değişiklik git'e ayrı commit olarak girsin (README'de "pano da AI ajanıyla, sürüm kontrollü kuruldu" diyeceğiz).

**A4 · "Neden" motoru + AI yorumu**
- `pvm.py`: haftalık ciro farkını **fiyat, hacim ve karışım etkisine** böl; en çok etki eden müşteri/ürün/bölgeyi sırala. Tamamen deterministik Python.
- `narrator.py`: hesaplanan özeti JSON olarak Claude'a ver; Claude en fazla 3 cümle yorum + 3 aksiyon önerisi yazsın (İngilizce, yönetici dili).
- **Sayı kapısı:** Yorumdaki her sayı JSON'daki değerlerle karşılaştırılır. Uyuşmazlık varsa bir kez yeniden dene; yine olmazsa yalnızca rakam tablosu gönderilir ve log'a düşer.
- Sonuç `ai_insights` tablosuna yazılır.

### HAFTA 2 — ML, otomasyon, paketleme

**A5 · ML katmanı** *(süre biterse kısaltılabilir)*
- `forecast.py`: ürün bazında 8 haftalık talep tahmini. Basit bir referansla (geçen yılın aynı haftası) karşılaştır; MAPE'yi raporla. Stok / tahmini talep = stok bitiş günü.
- `anomalies.py`: müşteri ve ürün bazında haftalık anomali tespiti (kural tabanlı z-skor + IsolationForest).
- **Ölçüm:** Yerleştirilen olayların kaçını yakaladık (precision / recall) → `eval/results.md`.

**A6 · Otomasyon**
- `api.py`: `POST /run-weekly` (ETL → PVM → tahmin → anomali → yorum → e-posta HTML'i) ve `POST /run-daily-alerts` (yalnızca kritik anomali/stok uyarısı).
- n8n akışı: her pazartesi 08:00 → `/run-weekly` → Gmail ile **yalnızca benim test adresime** gönder. Günlük uyarı akışı da aynı şekilde.
- Akışı `n8n/weekly_report.json` olarak dışa aktar.

**A7 · Paketleme (atlanamaz)**
- README: problem → çözüm → mimari şema → ölçülen sonuçlar → kurulum → ekran görüntüleri.
- `eval/results.md`: tahmin hatası, anomali yakalama oranı, "elle rapor ~2 saat → otomatik <1 dk" gibi ölçülmüş rakamlar (uydurma yok; ölçemediğini yazma).
- `docs/demo_script.md`: 90 saniyelik video senaryosu.
- Upwork portföy metni (başlık + 2–3 cümle açıklama + beceri etiketleri) ve Project Catalog paket taslağı (İngilizce; iletişim bilgisi içermez).

---

## 8. Senin yapmayacakların, benim elle yapacaklarım

- SQL Server, ODBC Driver 18, Power BI Desktop ve n8n kurulumu
- Power BI Desktop'ta `.pbip` dosyasını açıp `CHECKLIST.md`'ye göre kontrol etmek, gerekirse küçük rötuşlar
- Power BI Modeling MCP'yi kurmak (sen adımları vereceksin)
- Claude API anahtarını `.env`'ye, Gmail bağlantısını n8n'e kendim girmek (sen anahtar isteme, görme)
- Demo videosunu kaydetmek

---

## 9. Bitti tanımı

- [ ] Tek komutla veri üretiliyor ve yıldız şema doluyor
- [ ] Power BI 4 sayfa çalışıyor, AI yorumu panoda görünüyor
- [ ] Haftalık e-posta n8n ile otomatik gidiyor
- [ ] Sayı kapısı testi geçiyor (pytest)
- [ ] `eval/results.md` gerçek ölçümlerle dolu
- [ ] README + demo videosu + Upwork portföy metni hazır

---

## 10. Benimle nasıl çalışacaksın

- Açıklamalar **Türkçe ve kısa**. Önce "neden", sonra "nasıl"; mümkünse günlük hayattan bir benzetme.
- Kod, yorum satırları, README ve rapor metinleri **İngilizce**.
- Her aşama sonunda: (1) ne yaptın, 3–5 madde, (2) nasıl test ederim, tek komut, (3) **sözlük**: "Kavram → kısa benzetmeli açıklama", önceki aşamalardakiyle birikimli.
- Hata olursa: ne oldu, neden oldu, ne yaptın; tek paragraf.
- Portföy demosu: gereğinden karmaşık mimari kurma, ama "üretime yakın" temizlikte olsun (tip ipuçları, kısa docstring'ler, anlamlı isimler, testler).

---

## 10b. Çoklu bilgisayar düzeni (her PC'den devam edebilmek için)

- Repo GitHub'da **private** tutulur; portföye eklerken public yapılır.
- Git'e girmez: `.env`, veritabanı dosyaları, `.pbip` önbelleği (`.pbi/cache.abf`, `localSettings.json`), sanal ortam. Bunları `.gitignore`'a ekle.
- Veri kopyalanmaz, her PC'de tek komutla yeniden üretilir: `scripts/bootstrap.ps1` (uv sync → SQL şemaları → sentetik veri → ETL).
- `PROGRESS.md`: aktif aşama, son yapılan, sıradaki adım, açık sorunlar. **Her aşama ve her oturum sonunda** güncelle, commit et ve push et.
- Oturum başında önce `git pull` yap, sonra `PROGRESS.md`'yi oku ve kaldığın yerden devam et.

## 11. İlk adım

1. Bu dosyayı oku ve projeyi 3 cümleyle özetle.
2. A0'ı yap ve bilgisayarımda kontrol etmem gereken komutları ver.
3. A1 için kaynak şemayı göster ve **onayımı bekle**.
