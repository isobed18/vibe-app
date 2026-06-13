# Vibe App: Genel Sistem Teknik Raporu
## Dağıtık Sistem Mimarisi ve Yazılım Tasarım Raporu

---

## 1. Mimari Tasarım Kararları ve İlkeler

Vibe Platformu, yüksek kullanıcı trafiği, video akışı ve yapay zeka çıkarım (inference) süreçlerinin getirdiği yükleri yönetebilmek amacıyla **mikroservis mimari modeli** ile tasarlanmıştır. Tasarım aşamasında uygulanan temel ilkeler şunlardır:

*   **Sıkı Veri İzolasyonu (Strict Data Isolation):** Her mikroservis kendi fiziksel veritabanından sorumludur. Servisler arası veri bütünlüğü sağlamak amacıyla veritabanı seviyesinde ortak `Foreign Key` kullanılmamış, referanslar `UUID String` bazlı tutulmuştur.
*   **Hafif Konteyner Ayak İzi (Lightweight Containers):** CPU/GPU yoğun yapay zeka modelleri (FASHN, FashionSigLIP, Outfit Transformer) ana mikroservis görüntülerine dahil edilmemiş; harici bir GPU Helper (`ml_backend.py`) katmanı oluşturulmuştur.
*   **Sıfır İletişim Darboğazı (Zero-auth Bottlenecks):** Kimlik doğrulama işlemi için her istekte `user-service`'e sorulması (introspection) engellenmiş; asimetrik doğrulama sunan paylaşımlı gizli anahtarlı (Shared Secret) JWT token mimarisi seçilmiştir.

---

## 2. API Gateway Katmanı (Nginx)

Nginx Gateway (`:8000`), istemci ile servisler arasında duran tek akıllı giriş noktasıdır. Konfigürasyonu (`nginx.conf`) üzerinde şu kritik teknikler kurgulanmıştır:

### A. Dinamik Servis Keşfi ve Yük Dengeleme (Dynamic DNS SD & LB)
Nginx'in statik `upstream` tanımlarının dışına çıkılarak, ölçeklenen servislerin IP'lerini dinamik olarak algılaması sağlanmıştır:
```nginx
resolver 127.0.0.11 valid=5s ipv6=off;
# ...
location ~ ^/(swipe|ai|recommend) {
    set $ai_backend ai-service:8004;
    proxy_pass http://$ai_backend;
}
```
Docker'ın gömülü DNS sunucusu (`127.0.0.11`) tanımlanmış ve `valid=5s` ile Nginx'in her 5 saniyede bir alan adını yeniden çözmesi sağlanmıştır. Bu sayede `ai-service` 4 replikaya çıkarıldığında, Nginx docker-compose DNS'inden dönen 4 farklı IP adresi arasında otomatik round-robin yük dengelemesi gerçekleştirir.

### B. Ağ Geçidi Güvenliği ve Yol Bloklama (Internal Block)
Mikroservisler arası kullanılan `/internal/` API yolları (örneğin kullanıcıya XP tanımlama, bildirim gönderme veya gardırop verisi dışa aktarma) JWT korumasına sahip değildir. Bu endpoint'lerin dış dünyadan çağrılmasını engellemek amacıyla ağ geçidi seviyesinde engelleme uygulanmıştır:
```nginx
location ~ (/internal/|/callback$) {
    default_type application/json;
    return 403 '{"detail":"Forbidden: internal endpoint"}';
}
```
Bu kural sayesinde, sadece Docker iç köprü ağındaki (bridge network) servisler birbirlerinin `/internal/` uç noktalarını çağırabilir.

### C. Gelişmiş Hız Sınırlama (Rate Limiting Bypass)
CI/CD koşucuları (GitHub Actions) ve yerel test scriptlerinin rate limit'e takılarak başarısız olmasını engellemek için dinamik hız sınırlama muafiyeti kurgulanmıştır:
```nginx
geo $rl_exempt {
    default          0;
    127.0.0.1        1;
    10.0.0.0/8       1;
    172.16.0.0/12    1;   # Docker köprü ağı (GitHub Actions dahil)
    192.168.0.0/16   1;
}
map $rl_exempt $rl_key {
    0  $binary_remote_addr;
    1  "";
}
limit_req_zone $rl_key zone=auth_limit:10m rate=10r/m;
```
Muaf olan IP'ler için `$rl_key` boş değer döndürür. Nginx, anahtarı boş olan istekler için limit hesaplaması yapmaz. Dış ağdan gelen talepler ise 4 farklı rate-limit bölgesine tabi tutulur:
*   `auth_limit` (Giriş/Kayıt): 10 req/min (burst=5)
*   `api_limit` (Genel API): 120 req/min (burst=20)
*   `upload_limit` (Video Yükleme): 20 req/min (burst=3)
*   `swipe_limit` (AI Swipe): 60 req/min (burst=10)

---

## 3. Veritabanı Mimarisi ve Concurrency (SQLite WAL)

Sistemde her servis için ayrı bir SQLite veritabanı dosyası (`user.db`, `content.db`, `league.db`, `ai.db`) kullanılır. SQLite'ın tek yazıcı kilitlenme (single-writer locking) darboğazını aşmak için SQLAlchemy bağlantı event'i seviyesinde **Write-Ahead Logging (WAL)** modu aktifleştirilmiştir:

```python
@event.listens_for(engine, "connect")
def _set_wal(dbapi_conn, _):
    dbapi_conn.execute("PRAGMA journal_mode=WAL")
    dbapi_conn.execute("PRAGMA synchronous=NORMAL")
    dbapi_conn.execute("PRAGMA foreign_keys=ON")
```

*   `journal_mode=WAL`: Okuyucuların (Readers) yazıcıları (Writers) engellemesini veya tam tersini önler. Eşzamanlı okuma ve yazma işlemlerini yüksek performansta destekler.
*   `synchronous=NORMAL`: Veritabanı disk senkronizasyonunu hafifleterek disk IO yükünü azaltır (Elektrik kesintisinde veri kaybı riski olsa da test/demo sistemlerinde performansı katlar).

---

## 4. Servisler Arası Dayanıklılık (Resilience)

İç HTTP çağrıları `httpx` kütüphanesiyle yönetilir. AI servisinin inter-service katmanında (`ai_svc/core/http_client.py`) **Circuit Breaker** (Devre Kesici) ve **Exponential Backoff with Jitter** (Sapmalı Üstel Geri Çekilme) desenleri entegre edilmiştir.

### A. Devre Kesici (Circuit Breaker) Yapısı
Bir iç servis çöktüğünde veya geç yanıt verdiğinde istek yığınlarının (thread-pool) tükenmesini engellemek için tasarlanmıştır:
*   **Failure Threshold:** 5 ardışık hata alındığında devre **AÇIK (OPEN)** konumuna gelir.
*   **Cool-down (OPEN_SECONDS):** Devre 15 saniye açık kalır ve bu süreçte gelen tüm istekler doğrudan `CircuitOpenError` fırlatılarak reddedilir (Fail-Fast).
*   **Half-Open Probe:** 15 saniye sonra devre "Yarı Açık" duruma gelir ve sadece tek bir test isteğinin geçmesine izin verir. Başarılı olursa devre **KAPALI (CLOSED)** durumuna geri döner; başarısız olursa tekrar 15 saniye açılır.

### B. Jitter'lı Üstel Geri Çekilme (Exponential Backoff with Jitter)
Ağdaki geçici paket kayıpları veya anlık CPU tepe noktalarında isteklerin tekrar denenmesini sağlar. İstemcilerin sunucuya aynı anda hücum etmesini (Thundering Herd problemi) önlemek amacıyla bekleme süresine rastgelelik eklenir:
$$\text{Bekleme Süresi} = \text{backoff\_base} \times 2^{\text{attempt}} \times (0.7 + \text{random} \times 0.6)$$
GET istekleri (idempotent oldukları için) 5xx ve ağ hatalarında otomatik tekrarlanırken, POST istekleri sadece bağlantı kurulamadığında (Connection Error) tekrarlanır.

---

## 5. İzleme ve Gözlemlenebilirlik (Prometheus Metrikleri)

FastAPI uygulamalarına entegre edilen özel bir middleware (`core/metrics.py`) ile Prometheus metrik veri üretimi sağlanmıştır. Yol etiketlerindeki değişken parametrelerin (örneğin `/posts/uuid-1234` ve `/posts/uuid-5678`) Prometheus veritabanında **kardinalite patlamasına** (High Cardinality) yol açmaması için Starlette route template eşleştirmesi yapılmıştır:

```python
def _route_template(request: Request) -> str:
    for route in request.app.routes:
        match, _ = route.matches(request.scope)
        if match == Match.FULL:
            return getattr(route, "path", request.url.path)
    return "unmatched"
```

Uç noktada üretilen metrikler şunlardır:
1.  `vibe_http_requests_total{service, method, path, status}` (Counter)
2.  `vibe_http_request_duration_seconds{service, method, path}` (Histogram - milisaniye kovalarıyla)
3.  `vibe_http_requests_in_progress{service}` (Gauge)

Prometheus sunucusu, scaled AI servisi replikalarını Docker DNS servisi keşif entegrasyonu yardımıyla dinamik olarak bulur ve metriklerini çeker.

---

## 6. Dağıtık Önbellekleme (Cache-Aside Pattern)

Yapay zeka çıkarımları (Outfit Transformer CIR ve CP skorları) ağır matematiksel işlemler gerektirdiğinden, sonuçlar **Redis önbelleğinde** saklanır:
*   Önbellek stratejisi olarak **Cache-Aside** (Önbellek Kenarı) modeli seçilmiştir. Uygulama önce Redis'e bakar; veri varsa döner (Hit), yoksa (Miss) ML Yardımcısına gider, gelen sonucu Redis'e yazar.
*   **Graceful Degradation:** Redis sunucusu çökerse veya erişilemez duruma gelirse AI servisi hata vermez; önbelleksiz (uncached) olarak ML asistanına doğrudan gitmeye devam eder.
