# Vibe App: Mikroservis Tabanlı Sosyal Moda Ligi Platformu
## Genel Sistem Sunum Raporu (Akademik & Yönetici Özeti)

> **CENG-442 Yazılım Mimarisi ve Tasarımı Dersi Sunum Raporu**  
> **Hazırlayan:** Geliştirme Ekibi  
> **Konu:** Mikroservis Mimarisi ile Ölçeklenebilir Sosyal Moda ve Mücadele Platformu (Vibe)

---

## 1. Proje Vizyonu ve Değer Önerisi

**Vibe**, modern genç kuşağın moda ve giyim tarzı ilgisini rekabetçi ve sosyal bir oyunlaştırma (gamification) modeliyle birleştiren yeni nesil bir sosyal platformdur. Kullanıcılar kendi tarzlarını yansıtan kombin videolarını paylaşır, haftalık konsept temalarına (vibe) katılır ve topluluk puanlamalarıyla yükselerek liglerde yarışırlar.

*   **TikTok-Style Video Akışı:** Kullanıcıların kombinlerini dinamik videolarla sergilediği görsel odağı yüksek akış.
*   **Haftalık "Vibe" Mücadeleleri:** "Streetwear", "Old Money", "Clean Girl" gibi haftalık temalar etrafında şekillenen topluluk etkinlikleri.
*   **Lig ve Rütbe Sistemi:** Iron'dan Diamond'a kadar uzanan lig katmanları ve ELO bazlı eşleştirme motoru.
*   **Akıllı Gardırop Önerileri:** Outfit Transformer yapay zeka modeliyle kişiselleştirilmiş gardırop asistanı.

---

## 2. Genel Sistem Mimarisi

Sistem, bağımsız ölçeklenebilirlik, veri izolasyonu ve yüksek hata toleransı sağlamak üzere tasarlanmış **5 bağımsız mikroservisten** oluşmaktadır. Tüm dış istekler tek bir akıllı kapı (API Gateway) üzerinden alınır ve iç ağda yönlendirilir.

```mermaid
graph TD
    Client[React Native Mobil Uygulama] -->|HTTP / WebSockets| Gateway[Nginx API Gateway :8000]
    
    subgraph Mikroservis Katmanı (Docker Ağı)
        Gateway -->|:8001 /auth /users| UserService[User Service]
        Gateway -->|:8002 /posts /ratings| ContentService[Content Service]
        Gateway -->|:8003 /leagues /seasons| LeagueService[League Service]
        Gateway -->|:8004 /swipe /ai| AIService[AI Service]
    end

    subgraph Veri Depolama Katmanı (İzole Veritabanları)
        UserService -->|SQLite WAL| UserDB[(user.db)]
        ContentService -->|SQLite WAL| ContentDB[(content.db)]
        LeagueService -->|SQLite WAL| LeagueDB[(league.db)]
        AIService -->|SQLite WAL| AIDB[(ai.db)]
        AIService -->|Cache-Aside| Redis[(Redis Cache)]
    end

    subgraph GPU Ağır İş yükü (ML Helper)
        AIService -->|REST API :8010| GPUHelper[ML Backend Helper]
        GPUHelper -->|Outfit Transformer| Checkpoints[Model Checkpoints]
    end
```

---

## 3. Servislerin Rolleri ve Dağılımı

| Servis | Port | Temel Sorumluluk Alanları | Veritabanı |
| :--- | :--- | :--- | :--- |
| **Gateway** | 8000 | İstek yönlendirme, Hız sınırlama (Rate Limiting), Güvenlik başlıkları, WebSocket geçişi. | Nginx Bellek |
| **User Service** | 8001 | Kimlik Doğrulama (JWT), Takipçi Grafiği, Deneyimi (XP), Seviye/Rütbe Kaydı, Bildirimler ve Anlık WebSocket. | `user.db` |
| **Content Service** | 8002 | Kombin videolarının yüklenmesi, Yıldızlı oylama sistemi, Haftalık konsept (Vibe) yönetimi. | `content.db` |
| **League Service** | 8003 | Lig oluşturma, Sezon döngüsü, ELO puanlı eşleştirme, Canlı sıralama güncellemeleri (WebSocket). | `league.db` |
| **AI Service** | 8004 | Beğeni/Kaydetme akışı (Swipe), Kullanıcı Stil Profili oluşturma, Gardırop uyumluluk ve tamamlama önerileri. | `ai.db` |

---

## 4. Uygulanan Mikroservis Teknikleri

Sistemde endüstri standardı **mikroservis tasarım şablonları (design patterns)** uygulanmıştır:

1.  **API Gateway Şablonu:** İstemci, mikroservislerin iç adreslerini bilmez. Tek nokta (Nginx :8000) üzerinden tüm işlemler yürütülür. Dışarıya kapalı iç servis yolları (`/internal/`) ağ seviyesinde bloke edilir.
2.  **Servis Başına Veritabanı (Database-per-Service):** Hiçbir servis diğerinin veritabanına doğrudan bağlanamaz. Veri bütünlüğü servisler arası HTTP çağrıları ile yönetilir. Ortak `Foreign Key` ilişkileri yerine `String UUID` referansları kullanılır.
3.  **Paylaşımlı Anahtarlı JWT Yetkilendirme (Shared-Secret JWT):** User Service tarafından üretilen JWT, paylaşılan gizli anahtar yardımıyla her servis tarafından kendi içinde doğrulanır. Bu sayede her istekte User Service'e sorma zorunluluğu ortadan kalkar (Bottleneck engelleme).
4.  **Hata İzolasyonu ve Devre Kesici (Circuit Breaker):** AI Servisi ile ML Yardımcısı veya diğer servisler arasındaki iletişimde, çöken servislerin tüm sistemi kilitlemesini engellemek için **Circuit Breaker** (Devre Kesici) mekanizması uygulanmıştır. Hata eşiği aşılınca istekler hemen reddedilir (Fail-Fast) ve sistem ayakta kalır.
5.  **Dinamik Servis Keşfi ve Yük Dengeleme:** Docker DNS çözücüsü (`127.0.0.11`) Nginx ile entegre edilmiştir. Ölçeklenen AI servis replikalarına gelen istekler Nginx tarafından dinamik DNS sorgusuyla round-robin olarak dağıtılır.
6.  **Gözlemlenebilirlik (Observability):** Tüm servisler `/metrics` uç noktası üzerinden gerçek zamanlı Prometheus metrikleri üretir. Yanıt süreleri, istek sayıları ve hata oranları Grafana panolarında görselleştirilebilir.

---

## 5. Teknoloji Yığını (Tech Stack)

*   **Arka Uç (Backend):** Python 3.11, FastAPI, Uvicorn, SQLAlchemy 2.0.
*   **Önbellek ve Ağ Geçidi:** Redis, Nginx.
*   **Veri Depolama:** SQLite (WAL modunda eşzamanlı yazma/okuma desteği).
*   **Konteyner Kurgusu:** Docker, Docker Compose.
*   **Yapay Zeka Modelleri:** Outfit Transformer (CVPR 2022), FashionCLIP, FashionSigLIP, Qwen2.5-VL (LMM).
*   **Sürekli Entegrasyon (CI):** GitHub Actions, Ruff Linter, PyTest Integration Tests.

---

## 6. Proje Durumu ve Başarı Kriterleri

*   **Test Kapsamı:** Tüm entegrasyon senaryoları (`test_auth_flow`, `test_battle_flow`, `test_gateway_routes`) simüle edilmiş Docker compose ortamında test edilmektedir.
*   **Güvenlik:** Nginx seviyesinde sıkılaştırılmış güvenlik başlıkları (X-Frame-Options, CSP, nosniff vb.) ve auth endpoint'lerinde kısıtlayıcı rate-limiters aktiftir.
*   **Yapay Zeka Hazırlığı:** Görüntü bazlı gardırop asistanı ve video tabanlı konsept doğrulama (vibe check) altyapısı çalışır durumdadır. Ağır GPU yükü, mikroservislerin hafif yapısını bozmamak amacıyla harici bir ML sunucusuna aktarılmıştır.
