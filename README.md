# WaterWise 💧

### Yapay Zekâ Destekli Evsel Su Tüketimi Analizi ve Anomali Tespit Sistemi

WaterWise, evsel su tüketiminin analiz edilmesini, olağandışı tüketim davranışlarının tespit edilmesini ve kullanıcıların su tasarrufu konusunda bilinçlendirilmesini amaçlayan web tabanlı bir sosyal sorumluluk projesidir.

Sistem, geçmiş tüketim verilerinden normal kullanım alışkanlıklarını öğrenerek gece saatlerinde sürekli su akışı, beklenmedik yüksek tüketim ve alışılmışın dışındaki kullanım örüntülerini belirlemeyi hedeflemektedir.

## Projenin Amaçları

- Evsel su tüketimini günlük, haftalık ve aylık olarak analiz etmek.
- Kullanıcıların tüketim alışkanlıklarını görselleştirmek.
- Makine öğrenmesi ile olağandışı tüketim davranışlarını tespit etmek.
- Olası su israfı ve sürekli akış durumlarında kullanıcıları bilgilendirmek.
- Su tasarrufu farkındalığını artırmak.

## Kullanılan Teknolojiler

| Katman | Teknolojiler |
|---|---|
| Veri Analizi | Python, Pandas, NumPy |
| Yapay Zekâ | Scikit-learn, Isolation Forest |
| Backend | FastAPI, PostgreSQL |
| Frontend | React |
| Test | Pytest |
| Versiyon Kontrol | Git, GitHub |

## Yapay Zekâ Modülü

WaterWise'ın yapay zekâ modülü, HSB Living Lab Water Consumption Data (Anonymized) veri seti üzerinde geliştirilmiştir.

Veri seti 28 daireye ait su tüketim kayıtlarını içermektedir. Veri temizleme ve özellik mühendisliği işlemlerinin ardından normal tüketim profilleri oluşturulmuş ve Isolation Forest algoritmasıyla anomali tespit modeli eğitilmiştir.

Model; tüketim miktarı, saat bilgisi, geçmiş tüketim ortalamaları, gece kullanımı ve tüketim sürekliliği gibi özelliklerden yararlanır.

### Anomali Durumları

| Durum | Açıklama |
|---|---|
| Normal | Tüketim olağan kullanım örüntüsüne uygun |
| Şüpheli | Normal tüketimden belirli düzeyde sapma var |
| Anormal | Belirgin derecede olağandışı tüketim tespit edildi |

Anomali skorları kesin kaçak olasılığı değildir. Sistem, olası kaçak veya su israfı durumları için kullanıcıya uyarı sunar.

### Model Değerlendirmesi

Kontrollü sentetik anomali senaryolarında elde edilen tespit oranları:

| Senaryo | Tespit oranı |
|---|---|
| Gece sürekli akış | %100 |
| Olağandışı yüksek tüketim | %100 |
| Alışılmadık saatte tüketim | %97,7 |
| Kısa süreli tüketim artışı | %93,3 |

Bu sonuçlar sentetik test senaryolarına aittir; gerçek tesisat kaçaklarında aynı başarıyı garanti etmez.

Yapay zekâ modülünün 46 otomatik testi başarıyla tamamlanmıştır.

## Proje Yapısı

```text
WaterWise/
├── src/                    # Veri analizi ve AI modülü
├── models/                 # Eğitilmiş model ve tüketim profilleri
├── notebooks/              # Veri analizi ve deneyler
├── tests/                  # Otomatik testler
├── examples/               # Backend kullanım örneği
├── docs/                   # Teknik dokümantasyon
├── requirements-ai.txt     # AI bağımlılıkları
└── README.md
```

Backend ve frontend klasörleri ilgili geliştirme aşamalarında eklenecektir.

## Kurulum

Python 3.13 önerilir.

Depoyu bilgisayarınıza indirin:

```bash
git clone https://github.com/beyzaincehasan/WaterWise.git
cd WaterWise
```

Sanal ortam oluşturun:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

Bağımlılıkları yükleyin:

```powershell
pip install -r requirements-ai.txt
```

Testleri çalıştırın:

```powershell
python -m pytest tests -v
```

Örnek tahmin uygulamasını çalıştırın:

```powershell
python examples/backend_usage_example.py
```

**Veri notu:** Ham ve işlenmiş tüketim verileri GitHub deposunda bulunmamaktadır. Örnek tahmin uygulamasını gerçek veriyle çalıştırmak için gerekli veri dosyaları ayrıca temin edilmelidir.

## Uygulamayı Çalıştırma (`start.ps1`)

> ⚠️ **Uygulama her seferinde `start.ps1` betiğiyle başlatılmalıdır.** Cloudflare Tunnel her açılışta yeni bir adres (`https://xxxx.trycloudflare.com`) alır. Betik bu adresi `backend/.env` içine yazar; böylece uyarı maillerindeki yanıt linkleri telefondan ve farklı ağlardan da açılır. Backend/frontend elle başlatılırsa maildeki linkler eski adrese gider ve çalışmaz.

### İlk kurulum (bir kez)

```powershell
# 1. Backend bağımlılıkları (yukarıdaki venv içinde)
.\venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 2. Frontend bağımlılıkları (Node.js gerekir)
cd frontend; npm install; cd ..

# 3. Cloudflare Tunnel
winget install Cloudflare.cloudflared

# 4. Ayar dosyası: kopyalayıp SMTP (Gmail uygulama şifresi) bilgilerini doldurun
copy backend\.env.example backend\.env

# 5. Veritabanı: veriyi yükleyin ve daire e-posta adreslerini tanımlayın
.\venv\Scripts\python.exe backend\scripts\load_data.py --csv data\HSB_Living_Lab_Water_Consumption_Anonymized.csv
.\venv\Scripts\python.exe backend\scripts\seed_contacts.py
```

### Her çalıştırmada

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

Betik sırasıyla tüneli açar, yeni adresi `backend/.env` dosyasına (`APP_BASE_URL`, `CORS_ORIGINS`) yazar, backend'i (8000) ve frontend'i (5173) başlatır ve uygulamanın public adresini ekrana yazar. **Ctrl+C** ile üçü birlikte kapanır. Loglar `.run-logs/` klasöründedir.

- Sadece bu bilgisayarda, tünelsiz çalıştırmak için: `.\start.ps1 -Local`
- Tünel adresi kullanılırken bilgisayar açık kalmalıdır; adresi bilen herkes paneli açabilir.

## Backend Entegrasyonu

Eğitilmiş modelin FastAPI backend'e bağlanması için `docs/backend_integration.md` belgesi hazırlanmıştır.

### Uyarı, Bildirim ve Teknik Ekip Eskalasyon Akışı

1. Anomali tespit edildiğinde skor ve tüketim oranına göre `low` / `medium` / `high` riskli bir **Alert** oluşturulur (1 saat içindeki tekrarlar tek uyarıda birleştirilir).
2. `medium` ve `high` riskli uyarılarda ev sahibine benzersiz `/respond/{token}` bağlantısı içeren e-posta (SMTP / mock) ve SMS (`MockSmsProvider`) gönderilir.
3. Ev sahibi yanıt seçenekleri:
   - `no_issue` → `resolved_false_alarm`
   - `resolved` → `resolved_by_user`
   - `need_technician` → `escalated` ve otomatik `ServiceRequest` kaydı açılır.
4. `RESPONSE_TIMEOUT_MINUTES` (varsayılan `30` dk) içinde yanıt gelmezse 1 kez hatırlatma gönderilir; `high` riskli uyarılarda hatırlatma sonrası da yanıt gelmezse otomatik eskalasyon uygulanır.

**Yeni `.env` ayarları (`backend/.env.example`):** `APP_BASE_URL`, `RESPONSE_TIMEOUT_MINUTES`, `ALERT_DEDUP_WINDOW_MINUTES`, `ALERT_MEDIUM_SCORE_THRESHOLD`, `ALERT_HIGH_SCORE_THRESHOLD`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `FROM_EMAIL` (SMTP boş bırakılırsa mock moda düşer).

**Yeni Endpoint'ler (`/api/v1`):**
- `GET /api/v1/alerts`, `GET /api/v1/alerts/{id}`
- `GET /api/v1/respond/{token}`, `POST /api/v1/respond/{token}`
- `GET /api/v1/service-requests`, `PATCH /api/v1/service-requests/{id}`
- `POST /api/v1/alerts/test-trigger?apartment_id=...` (yalnızca `DEBUG=True`)

### Otomatik Tarayıcı ve Canlı Veri Simülasyonu (`/api/v1/scanner`)

Tüm daireleri periyodik olarak tarayan arka plan döngüsü (`ENABLE_ANOMALY_SCANNER`) açıldığında her turda tüm daireler değerlendirilir:
- `Şüpheli` / `Anormal` durumlarda uyarı oluşturulur veya 1 saatlik pencere içinde birleştirilir.
- Daire `Normal`'e döndüğünde bekleyen açık uyarılar `resolved_auto_normal` olarak kapatılır ve mail gönderilmez.
- `DEMO_SIMULATION=True` iken sanal saat her turda `SIM_STEP_HOURS` kadar ilerler ve veri seti sonunda başa sarar.
- Endpoint'ler: `GET /api/v1/scanner/status`, `POST /api/v1/scanner/run-once`, `POST /api/v1/scanner/start`, `POST /api/v1/scanner/stop`.

Temel kullanım:

```python
from src.predict import load_detector, predict_anomaly

detector = load_detector()

result = predict_anomaly(
    apartment_id="APT_011",
    records=records,
    target_timestamp=target_timestamp,
    history_start=history_start,
    detector=detector,
)

print(result["status"])
print(result["anomaly_score"])
print(result["message"])
```

Tahmin fonksiyonu, ideal olarak önceki 28 güne ait ham tüketim kayıtlarıyla kullanılmalıdır.

## Web Uygulaması

Planlanan temel sayfalar:

1. Dashboard
2. Tüketim Analizi
3. Kullanım Dağılımı
4. Anomali ve Uyarılar
5. Tasarruf Raporu

## Ekip ve Görev Dağılımı

| Sorumlu | Görev |
|---|---|
| Beyza | Veri analizi, özellik mühendisliği, makine öğrenmesi ve anomali tespiti |
| Gaye | FastAPI backend, PostgreSQL veritabanı ve AI entegrasyonu |
| Alperen | React frontend, dashboard ve veri görselleştirme |



---

**WaterWise — Her damla değerlidir. 💧**