# API Gateway (Nginx Ağ Geçidi)
## Sunum Raporu (Akademik & Yönetici Özeti)

> **CENG-442 Yazılım Mimarisi ve Tasarımı Dersi Servis Raporu**  
> **Konu:** API Gateway, Trafik Yönlendirme, Güvenlik Sıkılaştırma ve Hız Sınırlama (Rate Limiting)

---

## 1. Servisin Rolü ve Değer Önerisi

**API Gateway**, Vibe platformunun dış dünyaya açılan kapısı ve koruyucusudur. Nginx (v1.27) teknolojisi üzerine kurgulanan bu katman, istemci (React Native) ile arka uçtaki mikroservisler arasında bir kalkan görevi görür.

*   **Tek Giriş Noktası (Unified Entrypoint):** Mobil uygulama arka uçta çalışan 4 farklı servisin IP'sini veya portunu bilmez. Tüm istekleri `http://localhost:8000` adresine gönderir; Gateway isteği doğru servise yönlendirir.
*   **Güvenlik Sıkılaştırma (Hardening):** Clickjacking, XSS ve MIME tipi koklama (MIME-sniffing) gibi yaygın web saldırılarını engelleyen HTTP güvenlik başlıklarını merkezi olarak ekler.
*   **Brute-Force ve DDoS Koruması (Rate Limiting):** Kötü niyetli kişilerin giriş uç noktalarını (login) taramasını veya sisteme aşırı video yükleyerek diskleri doldurmasını engellemek için hız sınırları tanımlar.
*   **Büyük Dosya ve Bağlantı Yönetimi:** Büyük kombin videolarının (200MB'a kadar) güvenli şekilde yüklenmesini koordine eder ve WebSocket bağlantılarının kopmadan canlı kalmasını sağlar.

---

## 2. API Gateway Trafik Dağıtım Şeması

Aşağıdaki şemada API Gateway katmanının gelen HTTP ve WebSocket isteklerini regex kurallarına göre arka uç servislerine nasıl dağıttığı özetlenmiştir:

```mermaid
graph TD
    Client[React Native Mobil Uygulama] -->|Port 8000| Gateway[Nginx API Gateway]
    
    subgraph İstek Sınıflandırma ve Dağıtım
        Gateway -->|/auth, /users, /follows| UserService[User Service :8001]
        Gateway -->|/posts, /ratings, /vibes| ContentService[Content Service :8002]
        Gateway -->|/leagues, /seasons, /battles| LeagueService[League Service :8003]
        Gateway -->|/swipe, /ai, /recommend| AIService[AI Service :8004]
        Gateway -->|/ws/leagues/*| WSLeague[League WS Connection]
        Gateway -->|/ws/notifications| WSNotif[Notification WS Connection]
    end
    
    subgraph Güvenlik Filtreleri
        Gateway -.->|/internal/* veya /callback| Block[403 Forbidden Dön]
    end
```

---

## 3. Güvenlik ve Hız Sınırları (Rate Limiting)

Gateway, uygulamanın kararlılığını korumak için 4 farklı hız sınırı bölgesine sahiptir:
1.  **Kimlik Doğrulama Limiti (auth_limit):** Kayıt olma ve giriş yapma işlemleri dakikada maksimum **10 istek** ile sınırlandırılmıştır. Brute-force şifre kırma girişimlerini engeller.
2.  **Genel API Limiti (api_limit):** Profil çekme, lig listeleme gibi standart işlemler dakikada maksimum **120 istek** ile sınırlandırılmıştır.
3.  **Video Yükleme Limiti (upload_limit):** Ağ bant genişliğini korumak için video yükleme uç noktası dakikada maksimum **20 istek** ile sınırlandırılmıştır.
4.  **Swipe Limiti (swipe_limit):** AI swipe akışı dakikada maksimum **60 istek** ile sınırlandırılmıştır.

---

## 4. Akıllı İç Ağ Koruması (Internal Routing Shield)

Sistemdeki en büyük güvenlik risklerinden biri, mikroservislerin kendi aralarında kullandıkları ve şifresiz/JWT'siz çalışan iç ağ API'leridir (örneğin kullanıcıya doğrudan XP/RP ekleyen `/internal/users/{id}/award` ucu).
*   API Gateway, gelen istek yolunda (URL Path) `/internal/` veya `/callback` kelimelerini tespit ettiğinde isteği doğrudan **403 Forbidden** ile reddeder.
*   Bu sayede, kötü niyetli bir kullanıcı dışarıdan elindeki JWT ile dahi olsa iç servis API'lerine kesinlikle erişemez. Bu uç noktalara sadece Docker iç sanal ağı üzerinden servisler birbirleriyle doğrudan konuşurken erişilebilir.

---

## 5. Sıfır Kesintiyle Ölçeklenme (Dynamic Load Balancing)

Gateway, Docker iç DNS'i ile entegre çalışır. Arka uçtaki AI Servis replika sayısı artırıldığında, Nginx üzerinde hiçbir konfigürasyon değişikliği veya sunucu yeniden başlatma (restart) işlemi yapılması gerekmez. Nginx, DNS üzerinden IP adreslerini dinamik olarak öğrenir ve yükü otomatik olarak eşit şekilde dağıtır.
