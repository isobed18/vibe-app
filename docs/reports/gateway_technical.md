# API Gateway (Nginx Ağ Geçidi)
## Teknik Derinlik ve Geliştirici Raporu

---

## 1. Yönlendirme ve Regex Kural Sıralaması (Route Matching Order)

Nginx Gateway (`nginx.conf`), istemci isteklerini URL kalıplarına göre arka uç servislerine proxy eder. Nginx'te düzenli ifade (regular expression) içeren konum blokları (`location ~`) tanımlanma sırasına göre değerlendirilir ve **ilk eşleşen kural kazanır**.

Bu durum mimaride kritik bir yönlendirme bug'ına sebep olmuş ve düzeltilmiştir:
*   **Hatalı Durum:** `/feed/battles` (League Service) kuralı, genel `/posts|feed|uploads` (Content Service) kuralından sonra tanımlanmıştı. Bu yüzden `/feed/battles` adresine gelen istekler Content Service'e yönlendiriliyor ve `404 Not Found` hatası alınıyordu.
*   **Çözüm (Doğru Sıralama):** `/feed/battles` bloğu, genel içerik kurallarının yukarısına taşınmıştır:

```nginx
# 1. Öncelikli Kural (League Service)
location ~ ^/feed/battles {
    set $league_backend league-service:8003;
    proxy_pass http://$league_backend;
}

# 2. Genel İçerik Kuralı (Content Service)
location ~ ^/(posts|ratings|vibes|feed|uploads) {
    set $content_backend content-service:8002;
    proxy_pass http://$content_backend;
}
```

---

## 2. Nginx add_header Bildirgesi Kısıtlaması (The add_header Gotcha)

Nginx mimarisinde en çok yapılan hatalardan biri `add_header` komutunun kalıtım (inheritance) davranışıdır:
> [!IMPORTANT]
> Nginx'te bir alt konum (location) bloğu içinde en az bir adet `add_header` komutu kullanılırsa, sunucu (server) seviyesindeki **TÜM üst add_header komutları ezilir ve geçersiz kalır**.

Örneğin, sunucu düzeyinde güvenlik başlıkları eklenmişken, `/health` bloğunda sadece `add_header Content-Type application/json` yazılırsa, o uç noktada tüm güvenlik başlıkları (X-Frame-Options, X-Content-Type-Options vb.) silinir.

### Çözüm Desenleri:
1.  **Düz Dönüşlerde `default_type` Kullanımı:** `/health` gibi doğrudan gövde dönülen (inline return) yerlerde `add_header` yerine `default_type` tercih edilmiştir:
    ```nginx
    location = /health {
        access_log off;
        default_type application/json;
        return 200 '{"status":"ok","gateway":"nginx"}';
    }
    ```
2.  **Yönlendirmelerde Kalıtımı Korumak:** Proxy blokları içerisinde özel başlık eklenecekse, sunucu düzeyindeki güvenlik başlıkları ya tekrar edilmeli ya da proxy hedefine `proxy_set_header` ile aktarılmalıdır.

---

## 3. WebSocket Şeffaf Yönlendirme Yapılandırması (Transparent WS Proxy)

Uygulamanın lig sıralamaları ve anlık bildirim kanalları WebSocket protokolünü kullanır. Nginx'in TCP bağlantısını kesmeden HTTP/1.1 Upgrade başlıklarını arka uca şeffafça iletmesi sağlanmıştır:

```nginx
location ~ ^/ws/leagues {
    set $league_backend league-service:8003;
    proxy_pass http://$league_backend;
    proxy_http_version 1.1;
    proxy_set_header   Upgrade           $http_upgrade;
    proxy_set_header   Connection        "upgrade";
    proxy_set_header   Host              $host;
    proxy_read_timeout 86400s;  # 24 saat boyunca bağlantıyı açık tut
    proxy_send_timeout 86400s;
}
```

*   `proxy_http_version 1.1`: WebSocket el sıkışması (handshake) için HTTP/1.1 zorunludur.
*   `Upgrade` ve `Connection` başlıkları: İstemcinin bağlantıyı yükseltme isteğini FastAPI/Uvicorn sunucusuna aynen iletir.
*   `proxy_read_timeout 86400s`: Nginx'in hareketsiz kalan soketi kapatma süresi 24 saate çıkarılarak mobil istemcilerin sürekli kopup tekrar bağlanması (reconnection storm) engellenmiştir.

---

## 4. Dinamik DNS Çözümleme ve Load Balancing Kararlılığı

Nginx varsayılan olarak konfigürasyon yüklenirken (startup) upstream alan adlarının IP'lerini çözer ve önbelleğe alır. Mikroservisler dinamik olarak ölçeklendiğinde veya yeniden başlatıldığında IP'ler değişir ve Nginx eski IP'lere istek göndermeye çalışarak `502 Bad Gateway` hataları üretir.

Bu kısıtlamayı aşmak için alan adları doğrudan `proxy_pass` satırına yazılmamış, değişken tanımlanarak atanmıştır:
```nginx
resolver 127.0.0.11 valid=5s ipv6=off;
# ...
set $ai_backend ai-service:8004;
proxy_pass http://$ai_backend;
```
*   `resolver 127.0.0.11`: Docker'ın dahili DNS sunucusu.
*   `valid=5s`: Nginx önbelleğindeki IP adreslerinin ömrünü 5 saniye ile sınırlar.
*   Değişken Kullanımı: `proxy_pass` hedefinde değişken kullanıldığında Nginx, konfigürasyon açılışındaki önbelleğe bakmaz ve resolver aracılığıyla her istekte DNS sorgusu atar. Bu sayede sıfır kesintiyle dinamik yük dengeleme sağlanır.

---

## 5. Güvenlik Başlıkları Yapılandırması

Tüm yanıtlara merkezi olarak eklenen HTTP güvenlik başlıkları ve teknik amaçları şunlardır:

| Başlık (Header) | Değer | Teknik Amaç |
| :--- | :--- | :--- |
| `X-Frame-Options` | `DENY` | Clickjacking (Arayüz Kopyalama) saldırılarını engellemek için sayfanın iframe içinde gösterilmesini yasaklar. |
| `X-Content-Type-Options` | `nosniff` | Tarayıcıların dosya içeriklerine bakarak MIME tipini tahmin etmesini (sniffing) önler, XSS riskini azaltır. |
| `X-XSS-Protection` | `1; mode=block` | Tarayıcının dahili XSS filtresini aktif hale getirir ve yansıtılan XSS tespit edilirse sayfayı bloke eder. |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | Dış bağlantılara giderken yönlendiren adresi (Referrer) gizleyerek hassas bilgilerin sızmasını önler. |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=()` | Uygulama bağlamında gereksiz tarayıcı izinlerini/donanım erişimlerini tamamen kapatır. |
