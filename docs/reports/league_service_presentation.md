# League Service (Lig & Eşleştirme Servisi)
## Sunum Raporu (Akademik & Yönetici Özeti)

> **CENG-442 Yazılım Mimarisi ve Tasarımı Dersi Servis Raporu**  
> **Konu:** Rekabetçi Eşleştirme, ELO Derecelendirme ve Canlı WebSocket Sıralama Motoru

---

## 1. Servisin Rolü ve Değer Önerisi

**League Service**, Vibe uygulamasındaki oyunlaştırma ve rekabet dinamiğinin merkezidir. Kullanıcıların tarz mücadelelerine girmesini, adil rakiplerle eşleşmesini, sezonluk küresel liglerde yükselmesini ve kendi aralarında özel ligler kurmasını sağlar.

*   **ELO Bazlı Dereceli Eşleştirme (Ranked Queue):** Kullanıcıların benzer rütbedeki (RP) rakiplerle otomatik eşleşmesi.
*   **Haftalık Moda Savaşları (Battles):** İki kullanıcının kombinlerinin topluluk oyları üzerinden karşılaştırılması.
*   **Sezon Döngüsü Yönetimi (Seasons):** Sezonların açılması, lig kümelerinin kurulması, kullanıcıların rütbelerine göre kümelere yerleştirilmesi ve sezon kapanış ödüllerinin dağıtılması.
*   **Canlı Sıralama Arayüzü (Live Standings):** Kullanıcıların oylamalar devam ederken liglerindeki sıralamalarını anlık olarak takip edebilmesi.

---

## 2. Dereceli Mücadele ve ELO Güncelleme Akışı

Aşağıdaki süreç diyagramında, bir mücadelenin sonuçlanması ve arka plandaki servis entegrasyonları gösterilmiştir:

```mermaid
sequenceDiagram
    participant LS as League Service
    participant CS as Content Service
    participant US as User Service
    participant Client as WebSocket İstemcisi
    
    LS->>LS: resolve_matchup() tetiklenir
    LS->>CS: GET /posts/{id} (Her iki postun avg_rating değerini çek)
    CS-->>LS: Ortalama yıldız puanları (örneğin 4.2★ ve 3.8★)
    LS->>US: GET /internal/users?ids=... (Oyuncu RP ve lig bilgilerini al)
    US-->>LS: Oyuncu ELO/RP bilgileri
    LS->>LS: ELO Formülünü çalıştır (RP Değişimlerini Hesapla)
    LS->>US: POST /internal/users/{id}/award (Kazanana +RP/+XP, kaybedene -RP/+XP)
    LS->>US: POST /internal/users/{id}/notify (Eşleşme sonucu Push bildirimi gönder)
    LS->>LS: Lig Sıralamasını (Standings) yeniden hesapla ve veritabanına yaz
    LS->>Client: WS Broadcast {"type": "standing_update", "data": {...}}
```

---

## 3. Akıllı ELO Eşleştirme Kuralları

Basit bir "kazanana +25, kaybedene -10" puanlama sistemi yerine, Vibe **gerçek zamanlı ELO formülü** kullanır:
1.  **Rakip Gücü Etkisi:** Zayıf bir rakibi yenmek az puan kazandırırken, çok güçlü bir rakibi yenmek (upset) büyük miktarda RP kazandırır.
2.  **Yıldız Puanı Ağırlığı:** Sadece kimin kazandığı değil, topluluğun kombinlere verdiği yıldız puanları (1-5★) da etkilidir. 1★ alan bir "galibiyet" neredeyse hiç puan getirmezken, yüksek yıldızlı mağlubiyetlerde RP kaybı minimize edilir.
3.  **K-Faktör Kademesi:** Düşük rütbelerde (Iron, Bronze) hızlı yükselmek için K-Faktörü yüksek tutulur (K=32). Diamond seviyesinde ise lig sıralamasının stabil kalması için K-Faktörü düşürülür (K=10).

---

## 4. Canlı WebSocket Odaları

Kullanıcıların rekabet heyecanını anlık yaşayabilmesi için WebSocket teknolojisi entegre edilmiştir:
*   Her lig için ayrı bir canlı oda (`/ws/leagues/{id}`) oluşturulur.
*   Kullanıcıların oylama puanları değiştikçe veya bir maç sonuçlandığında, odaya bağlı tüm kullanıcılara sıralama güncellemeleri anlık olarak aktarılır.
*   WebSockets mimarisi sayesinde uygulama içindeki bekleme ekranlarında manuel yenileme (pull-to-refresh) ihtiyacı ortadan kalkar.

---

## 5. Diğer Servisler ile Entegrasyon

*   **Content Service:** Maçların galibini belirlemek için oylama verilerini anlık olarak Content Service'ten çeker.
*   **User Service:** Maç sonuçlarına göre oyuncuların küresel rütbe puanlarını (RP) ve XP'lerini User Service üzerinden günceller ve Expo Push API ile mobil bildirimleri tetikler.
*   **Username Hydration:** Lig üyelerinin veritabanındaki sadece ID'lerini saklar; sıralama tablosunu oluştururken User Service'ten kullanıcı adlarını batch olarak çekerek isimleri ekrana yansıtır.
