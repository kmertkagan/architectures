# Aşama 8 - İleri Desenler

> Aynı e-ticaret sipariş sistemi, sekizinci kez uygulandı. Bu kez Aşama 5'in olay odaklı modüler
> monoliti dört desenle sertleştirildi: işlemsel outbox, dayanıklı checkout saga'sı, HTTP istek
> idempotency'si ve cache-aside Redis önbellekleme. Genel HTTP API yine tam olarak on dört yolda on dokuz
> işlemdir; OpenAPI artık değiştirici işlemlerde isteğe bağlı `Idempotency-Key` başlığını da belgeliyor.

```text
Mimari:       olay odaklı modüler monolit, dört altyapı deseniyle sertleştirilmiş
Veritabanı:   sqlite:///./data/advanced.db   (tek dosya, modül önekli iş tabloları)
Altyapı:      outbox_messages, processed_events, saga_instances, idempotency_records
Teslimat:     en az bir kez; tüketiciler (event_id, consumer) ile tekrar eden teslimatı ayıklar
Varsayılan:   bellek içi olay bus'ı ve bellek içi önbellek - broker veya Redis gerekmez
İsteğe bağlı: BROKER_BACKEND=rabbitmq (pika), CACHE_BACKEND=redis (redis)
Testler:      189 test geçti, zararsız 1 Starlette/httpx kullanımdan kaldırma uyarısı
Ölçülen boyut: 90 uygulama .py / 5.625 boş olmayan satır; 29 test .py / 2.825 boş olmayan satır
```

Önceki aşama: [Aşama 7 - CQRS](../07-cqrs/README.tr.md)  
Sonraki aşama: yok - bu laboratuvarın son aşaması.

---

## İçindekiler

1. [Ne İnşa Ediyoruz?](#1-ne-nşa-ediyoruz)
2. [Bu Mimari / Desen Hangi Problemi Çözer?](#2-bu-mimari--desen-hangi-problemi-çözer)
3. [Mimari Nedir?](#3-mimari-nedir)
4. [Mimari Diyagramı](#4-mimari-diyagramı)
5. [Klasör Yapısı](#5-klasör-yapısı)
6. [Kullanılan Teknolojiler](#6-kullanılan-teknolojiler)
7. [Bu Teknolojileri Neden Seçtik?](#7-bu-teknolojileri-neden-seçtik)
8. [Önemli Kavramlar](#8-önemli-kavramlar)
9. [Bir İstek Uygulamadan Nasıl Geçer?](#9-bir-istek-uygulamadan-nasıl-geçer)
10. [Adım Adım İş Akışı](#10-adım-adım-iş-akışı)
11. [Önemli Kod Dosyalarının Açıklaması](#11-önemli-kod-dosyalarının-açıklaması)
12. [Veritabanı Tasarımı](#12-veritabanı-tasarımı)
13. [API Uç Noktaları ve Örnek İstekler](#13-api-uç-noktaları-ve-örnek-istekler)
14. [Örnek Yanıtlar](#14-örnek-yanıtlar)
15. [Hata Yönetimi](#15-hata-yönetimi)
16. [Test Stratejisi](#16-test-stratejisi)
17. [Yerel Olarak Nasıl Çalıştırılır?](#17-yerel-olarak-nasıl-çalıştırılır)
18. [Yaygın Hatalar](#18-yaygın-hatalar)
19. [Avantajlar](#19-avantajlar)
20. [Dezavantajlar](#20-dezavantajlar)
21. [Bu Mimari Ne Zaman Kullanılmalı?](#21-bu-mimari-ne-zaman-kullanılmalı)
22. [Bu Mimari Ne Zaman KULLANILMAMALI?](#22-bu-mimari-ne-zaman-kullanılmamalı)
23. [Önceki Uygulamalarla Karşılaştırma](#23-önceki-uygulamalarla-karşılaştırma)
24. [İleri Seviye Öğrenme Egzersizleri](#24-ileri-seviye-öğrenme-egzersizleri)

---

## 1. Ne İnşa Ediyoruz?

Diğer tüm aşamalarla aynı iş sistemi: müşteriler, ürünler, sepetler, checkout, simüle ödemeler, simüle
e-posta bildirimleri, stok kontrolü ve sipariş karşılama durumu.

Aşama 8'de değişen şey **özellik listesi değil**, arkasındaki mekanizmaların güvenilirliğidir. Bu aşama
Aşama 5'in olay odaklı modüler monolitinden başlar ve dört zayıf noktayı sertleştirir:

| Desen | Giderdiği Aşama 5 zayıflığı | Nerede yaşar |
|---|---|---|
| İşlemsel outbox | Commit'den sonra broker arızası olayı kaybederdi | `app/outbox/`, `AppScope.commit()` |
| Dayanıklı checkout saga'sı | Checkout ilerlemesi yalnızca bir istek yığınında vardı; çökme iş akışını kaybederdi | `app/saga/`, `SagaOrdering` |
| HTTP istek idempotency'si | Yeniden denen bir POST ikinci bir müşteri ya da ikinci bir tahsilat oluşturabilirdi | `app/infrastructure.py`, `app/idempotency/` |
| Cache-aside GET önbelleği | Her GET aynı veritabanı işini tekrarlardı | `app/infrastructure.py`, `app/cache/` |

Bu dört desen **altyapıdır**, yeni iş özelliği değil. Modüller aynı sözleşmeleri, router'lar aynı
DTO'ları, istemciler aynı URL'leri korur. Aşamalar 1-7'ye karşı çalışan bir istemci, kod değiştirmeden
Aşama 8'e karşı da çalışır.

### İş yetenekleri, değişmeden

- `POST /api/v1/customers` - müşteri oluştur ve boş bir sepet aç;
- `PATCH /api/v1/customers/{id}` - ad, e-posta veya telefonu PATCH semantiğiyle değiştir;
- `POST/PATCH /api/v1/products...` - kataloğu ve stoğu yönet;
- sepet satırı ekleme/güncelleme/çıkarma;
- simüle gateway ile checkout (sonu `0002` ile biten kartlar reddedilir);
- iade ve stok geri verme ile sipariş iptali;
- `CONFIRMED -> SHIPPED -> DELIVERED` karşılama durum geçişleri;
- simüle e-postalar için bildirim okumaları.

### Bu aşamada yeni olan

1. **Her gerçek için bir olay satırı, veriyle birlikte commit edilir.** `AppScope.commit()`,
   `session.commit()` çağrısından önce `flush_events_to_outbox()` çağırır. Broker kapalı olsa bile olay
   kalıcıdır.
2. **Yeniden deneyen bir relay.** `OutboxRelay` commit edilmiş satırları yayınlar, hataları kaydeder ve
   tek bir bozuk satırın grubun geri kalanını engellemesine izin vermez. `OUTBOX_RELAY_MODE=sync` her
   HTTP commit'inden sonra kuyruğu boşaltır; `worker` modu satırları `python -m app.relay` için bırakır.
3. **Tüketici idempotency'si.** `NotificationEventConsumer`, `processed_events` işaretini bildirimle aynı
   transaction içinde yazar; böylece en az bir kez teslimat tekrarlanan e-posta üretmez.
4. **Dayanıklı saga.** Checkout, açıkça tanımlanmış bir telafi yolu olan dört ayrı commit adımıdır.
   `SAGA_PAUSE_AFTER=CHARGE_PAYMENT` çökmeyi simüle eder; `python -m app.recover` satırdan devam eder.
5. **Anahtarlanmış değiştirici işlemler.** `Idempotency-Key`, yeniden denen isteğin 402 reddi de dahil
   olmak üzere özgün yanıtı tekrar oynatmasını sağlar, ikinci kez tahsilat yapılmaz. Anahtarın başka bir
   istek için kullanılması 409 döner.
6. **Cache-aside GET'ler.** Yalnızca `GET /api/v1/...` yanıtları önbelleğe alınır; `X-Cache: HIT/MISS`,
   varsayılan 30 saniyelik TTL ve başarılı değişikliklerden sonra temkinli önek geçersizleştirme vardır.
7. **Daha zengin bir sağlık kontrolü.** `/health` artık tek bir `ok` bayrağı yerine `database`, `cache`,
   `outbox_relay` ve `environment` bilgilerini bildirir.

### Kapsam sınırları

- tek Python süreci, tek HTTP katmanı, tek SQLite dosyası;
- iş tablolarında modül önekleri (`customers_`, `catalog_`, `notifications_`, `ordering_`);
- yabancı anahtarı olmayan, birbirine bağlı olmayan dört altyapı tablosu;
- varsayılan olarak bellek adaptörleri: RabbitMQ ve Redis gerekmez;
- pika ve redis yalnızca kendi adaptörlerinin içinde kullanılan isteğe bağlı bağımlılıklardır;
- Alembic yok - `create_all()` başlangıçta tüm şemayı oluşturur;
- önceki aşamalarla aynı on dokuz işlem, aynı DTO şekilleri ve aynı hata zarfı.

---

## 2. Bu Mimari / Desen Hangi Problemi Çözer?

Aşama 5 modülleri ayırmış ve olayları yayınlamıştı. Ancak yalnızca bir şeyler ters gittiğinde ortaya
çıkan dört boşluğu vardı. Bu aşama her birini belirli ve test edilebilir bir mekanizmayla kapatır.

### Problem 1: commit'den sonra yayınlamak çift yazmadır

Aşama 5'te bir servis iş verisini commit eder, ardından olayı istek sonlandırmada yayınlardı. Broker
erişilemezse sipariş vardır, bildirim yoktur.

```python
# Phase 5 shape: two operations, no shared guarantee.
session.commit()          # the order is now durable
publisher.publish(event)  # this can fail - the fact is gone
```

Zaten gerçekleşmiş bir commit için geri alma yoktur. Outbox olayı veriye dönüştürür:

```python
# Phase 8 shape: one commit carries both.
self.flush_events_to_outbox()   # outbox_messages row added in this transaction
self.session.commit()           # data and fact become durable together
```

Teslimat daha sonra yine başarısız olabilir, ancak bu artık kaybolmuş bir gerçek değil, bekleyen satırlar
üzerinde yeniden denenebilir bir sorgudur.

### Problem 2: çok adımlı iş akışının hafızası yoktur

Aşama 5'te checkout stoğu ayırır, sipariş oluşturur ve tek istek içinde tahsilat yapardı. Tahsilattan
sonra, yanıttan önce bir çökme, iş akışının nerede durduğuna dair kalıcı bir kayıt bırakmazdı. Aşama 6'da
telafiler vardı, ama karar bir yığın çerçevesinde yaşıyordu.

```text
Tahsilattan sonra, yanıttan önce çökme:
  stok ayrıldı mı?        evet, ama hangi satırları hatırlayan var?
  sipariş oluşturuldu mu? evet, ama hangi id ile?
  ödeme alındı mı?        evet, ama hangi sağlayıcı referansıyla?
  yeniden denemek güvenli mi? hayır - yeniden tahsilat olabilir
```

Saga bu yanıtları `saga_instances.payload_json` içinde saklar. Kurtarma, ölü isteği değil satırı okur ve
kayıtlı gateway referansıyla onaylar ya da uydurma bir ödeme oluşturmadan telafi eder.

### Problem 3: yeniden denen değiştirici işlem, ikinci değiştirici işlemdir

Ağ istemcileri yeniden dener. Idempotency anahtarı olmadan "ilk POST sunucuya ulaşmadı" ile "ilk POST
başarılıydı ama yanıt kayboldu" durumlarını ayırt edemezler. Checkout'u yeniden denemek karttan iki kez
para çekebilir; müşteri oluşturmayı yeniden denemek yinelenen e-posta hatası verebilir veya ikinci bir
kayıt oluşturabilir.

```text
POST /customers {"email": "ada@example.com"}  -> 201 (response lost)
POST /customers {"email": "ada@example.com"}  -> 409 duplicate
# İstemci ilk denemenin başarılı olup olmadığını bilmez.
```

`Idempotency-Key: create-ada` ile ikinci istek tanınır ve kayıtlı 201 yanıtı tekrar oynatılır. Parmak
izinde yöntem, yol ve ham gövde bulunur; aynı anahtar bir değiştirici işlemi sessizce başka bir işlemle
değiştiremez.

### Problem 4: tekrarlanan okumalar aynı işi tekrarlar

Ürün ve sepet GET'leri SQLite'da ucuzdur, ancak gerçek bir sistemde trafiğin baskın olduğu istekler
bunlardır. Bunları önbellekten sunmak sorguyu önler ve tam olarak aynı serileştirilmiş baytları döndürür.
Bedeli geçersizleştirmedir: bir ürün güncellemesi ürün ve sepet ailelerini atmalı, aksi halde alışveriş
yapan kişi dünün fiyatını görür.

### Bu aşamanın engellemeyi amaçladığı anti-desenler

> Başarılı bir commit'den sonra olay yayınlayıp buna "olay odaklı güvenilirlik" demek.  
> Dağıtık bir iş akışını yerel değişkenlerde tutup buna "saga" demek.  
> Idempotency anahtarı olmadan bir POST'u yeniden denemek ve buna "istemci dayanıklılığı" demek.  
> Geçersizleştirme politikası olmadan GET'leri önbelleğe alıp buna "performans" demek.

### Somut olarak ne kazandırıyor, neye mal oluyor?

Bu dört desen dayanıklı durumla dört soruyu yanıtlar: "Bu gerçek hayatta kaldı mı?" sorusunun yanıtı
`outbox_messages` üzerinde bir sorgu, "checkout nerede durdu?" sorusunun yanıtı bir `saga_instances`
satırı, "bu istek çalıştı mı?" sorusunun yanıtı bir idempotency araması ve "bu okuma daha ucuz olabilir
mi?" sorusunun yanıtı `X-Cache: HIT`'tir. Bedeli ise dört yeni tablo ve iki isteğe bağlı bağımlılık;
idempotent tüketiciler gerektiren en az bir kez teslimat; adımlar değiştikçe doğru tutulması gereken
telafi kodu; anahtar yönetimi ve bilinçli olarak temkinli, bazen gereksiz yere israf eden
geçersizleştirmedir.

### NEDEN / NE / NASIL / NE ZAMAN

| Soru | Yanıt |
|---|---|
| **NEDEN** | Çünkü commit-sonrası-yayın, bellek içi iş akışı durumu, anahtarsız yeniden denemeler ve önbelleğe alınmamış okumalar olağan üretim koşullarında başarısız olur. |
| **NE** | Aşama 5 monolitinin üzerine, tek bir genel işlemi bile değiştirmeden eklenen dört kenar/altyapı deseni. |
| **NASIL** | Veri ve outbox satırları birlikte commit edilir; bir relay yeniden dener; bir saga satırı kurtarmayı yönetir; middleware anahtarlı istekleri tekrar oynatır ve güvenli GET'leri önbelleğe alır. |
| **NE ZAMAN** | Hata modları gözlemlenebilir ve kurtarılabilir olmalıyken - mutlu yol zaten iyi görünse bile. |

---

## 3. Mimari Nedir?

```mermaid
flowchart LR
    Client[HTTP istemcisi] --> MW[AdvancedPatternsMiddleware]
    MW -->|önbellekte GET HIT| Client
    MW -->|Idempotency-Key tekrarı| Client
    MW -->|GET MISS / değiştirici istek| API[FastAPI router'ları]
    API --> Scope[AppScope<br/>tek session, tek transaction]
    Scope --> Mods[Modül sözleşmeleri<br/>customers catalog ordering notifications]
    Mods --> DB[(advanced.db<br/>iş tabloları)]
    Scope -->|commit öncesi flush_events_to_outbox| OB[(outbox_messages)]
    Scope -->|commit| DB
    Scope --> Relay[OutboxRelay]
    OB --> Relay
    Relay --> Bus[EventPublisher<br/>varsayılan bellek / isteğe bağlı RabbitMQ]
    Bus --> Cons[NotificationEventConsumer]
    Cons --> PE[(processed_events)]
    Cons --> DB
    MW --> IDEM[(idempotency_records)]
    MW --> CACHE[(cache<br/>varsayılan bellek / isteğe bağlı Redis)]
```

### İş akışı tek cümlede

Bir istek ya önbellekteki bir GET'i ya da anahtarlanmış bir değiştirici işlemi tekrar oynatır; ya da
outbox satırlarının iş verisiyle birlikte commit edildiği kapsamlı bir transaction'a girer. Ayrı bir
mekanizma bu satırları yayınlar, dayanıklı bir saga kesintiye uğrayan checkout'ları sürdürür ve başarılı
değişiklikler ilgili GET ailelerini önbellekten atar.

### Kurallar

1. Bir modül başka bir modülü yalnızca `contract` üzerinden içe aktarabilir.
2. Modüller `app.outbox`, `app.saga`, `app.cache`, `app.idempotency` veya `app.infrastructure` içe aktaramaz.
3. Yalnızca `app/api/errors.py` saga kodunu içe aktarabilir; `SagaPaused` durumunu 503'e çevirmek için.
4. Yalnızca `app/cache/redis_cache.py` `redis`'i, yalnızca `app/messaging/rabbitmq.py` `pika`'yı içe
   aktarabilir.
5. Modül servisleri hiçbir zaman `commit()` çağırmaz; transaction'ı istek kapsamı, bir saga adımı veya
   bir tüketici sahiplenir.
6. `AppScope.commit()`, outbox satırlarını `session.commit()`'ten önce yazmalıdır - bir mimari testi bu iki
   çağrının kaynak metindeki sırasını kontrol eder.
7. Toplu saga kurtarma süreç düzeyinde bir sorumluluktur: `recover_all()` yalnızca CLI, kompozisyon kökü
   ve orkestratör tarafından çağrılır.
8. Altyapı tablolarının açık adları vardır ve yabancı anahtarları yoktur; iş tabloları modül önekini korur.

### Her parça neyi bilir?

| Parça | Bilir | Bilmez |
|---|---|---|
| Modül servisleri | İş kuralları, repository'ler, olay sözlüğü | HTTP, outbox, saga, önbellek, idempotency |
| `SagaOrdering` | Checkout'ın bir iş akışı olduğunu; gerisi delege edilir | Router'lar, HTTP durum kodları, kurtarma CLI'si |
| `CheckoutSaga` | Dayanıklı adımlar, telafiler, gateway portu | FastAPI, önbellek, idempotency anahtarları |
| `AppScope` | Transaction, toplayıcı, outbox, relay modu | İş kuralları, HTTP yanıtları |
| `OutboxRelay` | Commit edilmiş satırlar ve bir publisher portu | İş tabloları, tüketicilerin tekrar ayıklaması |
| `NotificationEventConsumer` | Olay DTO'ları, bildirim servisi, işlenmiş işaretleri | Broker onayları, HTTP |
| `AdvancedPatternsMiddleware` | Önbellek anahtarları, parmak izleri, yanıt baytları | Domain nesneleri, SQLAlchemy session'ları |
| Router'lar | DTO'lar ve scope'lar | Tablolar, repository'ler, session'lar |

### Bilinçli sadeleştirmeler

Her şey tek bir SQLite dosyasını paylaşır: outbox ve saga, fiziksel veritabanları değil *sınırları*
modeller (bkz. 23. bölüm). Varsayılan bus bellek içinde senkron teslimat yapar, ancak yine ayrı bir
tüketici transaction'ı kullanır; RabbitMQ gerçekçi asenkron yoldur. Relay talebe bağlı olarak sınırlı
bir grubu boşaltır - zamanlayıcı, lider seçimi veya dead-letter exchange yoktur - ve bozuk bir satırı
başarısız bir deneme olarak kaydeder. Önbellek TTL süresi tembel olarak sona erer, idempotency
kayıtlarında sona erme politikası yoktur ve kurtarma bir supervisor yerine CLI ile tetiklenir; böylece
her ders kolayca gözlemlenebilir kalır.

### NEDEN / NE / NASIL / NE ZAMAN

| Soru | Yanıt |
|---|---|
| **NEDEN** | Aşama 5'in modüler sınırını korurken hataları kurtarılabilir kılmak. |
| **NE** | Tek süreç, tek veritabanı, dört altyapı ekleme noktası ve bellek varsayılanları. |
| **NASIL** | Kompozisyon portları bağlar; middleware HTTP'yi sarar; outbox ve saga satırları dayanıklı durumu taşır. |
| **NE ZAMAN** | Aynı sistem broker kesintilerine, süreç çökmelerine, yeniden denemelere ve tekrarlanan okumalara dayanmalıyken. |

---

## 4. Mimari Diyagramı

### Checkout sırası

```mermaid
sequenceDiagram
    participant C as İstemci
    participant MW as Middleware
    participant API as Router
    participant SC as AppScope
    participant SG as CheckoutSaga
    participant DB as advanced.db
    participant GW as Ödeme gateway'i
    participant REL as OutboxRelay
    participant CO as Bildirim tüketicisi

    C->>MW: POST /customers/1/orders + isteğe bağlı Idempotency-Key
    MW->>MW: fingerprint = method + path + raw body
    alt aynı fingerprint ile kayıtlı anahtar
        MW-->>C: kayıtlı 201 / 402 yanıtı (yeni iş yok)
    else yeni anahtar veya anahtar yok
        MW->>API: istek
        API->>SC: scope.ordering.checkout(...)
        SC->>SG: execute(customer_id, card)
        SG->>DB: INSERT saga RUNNING + ayrılan satır gerçekleri
        SG->>DB: COMMIT 1. adım RESERVE_STOCK
        SG->>DB: INSERT sipariş + bekleyen ödeme, COMMIT 2. adım CREATE_ORDER
        SG->>GW: charge(total, card)
        GW-->>SG: SUCCESS + referans veya ret
        SG->>DB: COMMIT 3. adım CHARGE_PAYMENT (kart saklanmaz)
        alt onaylandı
            SG->>DB: siparişi onayla, sepeti boşalt, OrderPlaced ekle, 4. adım, COMMIT
            SG-->>API: CheckoutResult(declined=False)
        else reddedildi
            SG->>DB: telafi: stoğu bırak, PAYMENT_FAILED, COMPENSATED
            SG-->>API: CheckoutResult(declined=True)
        end
        API->>SC: scope.commit()
        SC->>DB: toplayıcı olaylarını COMMIT öncesi outbox'a yaz
        SC->>DB: COMMIT
        opt OUTBOX_RELAY_MODE=sync
            SC->>REL: publish_pending()
            REL->>DB: bekleyen satırları oku, satır başına yayınla, PUBLISHED işaretle
            REL->>CO: OrderPlaced / OrderCancelled
            CO->>DB: bildirim + processed_events tek transaction'da
        end
        API-->>MW: 201 veya 402
        MW->>MW: yanıtı (<500) sakla ve GET ailelerini geçersizleştir
        MW-->>C: yanıt
    end
```

Aynı diyagram bir duraklamayı da açıklar: `SAGA_PAUSE_AFTER=CHARGE_PAYMENT` ile 3. adım commit edilir,
satır `PAUSED` olarak işaretlenir ve `SagaPaused` onaydan önce isteği sonlandırır. API bunu 503'e çevirir;
`python -m app.recover` kayıtlı gateway sonucundan devam eder.

### Saga durum diyagramı

```mermaid
stateDiagram-v2
    [*] --> RUNNING: saga satırı oluşturuldu
    RUNNING --> RUNNING: RESERVE_STOCK commit edildi
    RUNNING --> RUNNING: CREATE_ORDER commit edildi
    RUNNING --> RUNNING: CHARGE_PAYMENT commit edildi
    RUNNING --> PAUSED: SAGA_PAUSE_AFTER commit edilmiş bir adımla eşleşti
    PAUSED --> COMPLETED: başarılı tahsilattan sonra kurtarma
    PAUSED --> COMPENSATING: başarılı tahsilattan önce kurtarma
    RUNNING --> COMPLETED: CONFIRM_ORDER commit edildi
    RUNNING --> COMPENSATING: ret, stok hatası veya gateway istisnası
    COMPENSATING --> COMPENSATED: stok bırakıldı, ödeme/sipariş sonuçlandırıldı
    COMPENSATING --> FAILED: telafinin kendisi başarısız oldu
    COMPENSATED --> [*]
    COMPLETED --> [*]
    FAILED --> [*]
```

### Outbox akışı

```mermaid
flowchart LR
    A[İş değişikliği<br/>sipariş / iptal] --> B[EventCollector.add]
    B --> C["AppScope.commit(): flush_events_to_outbox()"]
    C --> D[(outbox_messages<br/>status=PENDING)]
    D --> E[session.commit<br/>veri + olay atomik]
    E --> F{relay modu}
    F -->|sync| G[HTTP commit'inden sonra OutboxRelay]
    F -->|worker| H[python -m app.relay]
    G --> I[from_message(json.loads(payload_json))]
    H --> I
    I --> J[publisher.publish]
    J -->|başarı| K[status=PUBLISHED, published_at]
    J -->|hata| L[attempts += 1, last_error,<br/>hâlâ PENDING]
    L --> I
```

---

## 5. Klasör Yapısı

```text
08-advanced-patterns/
├── app/
│   ├── __init__.py
│   ├── main.py                    # create_app(), middleware, OpenAPI başlığı, lifespan
│   ├── config.py                  # Settings: broker, önbellek, relay modu, saga duraklaması
│   ├── composition.py             # build_application, AppScope, Application, SagaOrdering bağlantıları
│   ├── infrastructure.py          # AdvancedPatternsMiddleware: kenarda önbellek + idempotency
│   ├── schema.py                  # register_models() ve tek Base için create/drop
│   ├── relay.py                   # python -m app.relay
│   ├── recover.py                 # python -m app.recover
│   ├── worker.py                  # python -m app.worker (yalnızca gerçek broker)
│   ├── shared/
│   │   ├── clock.py               # Clock portu
│   │   ├── database.py            # Base, UTCDateTime, TimestampMixin, SQLite engine
│   │   ├── errors.py              # AppError ailesi + IdempotencyConflictError
│   │   ├── health.py              # HealthProbe portu
│   │   ├── money.py               # Money ve Email value object'leri
│   │   ├── pagination.py          # PageResult
│   │   └── updates.py             # PATCH için UNSET işareti
│   ├── adapters/
│   │   ├── clock.py               # SystemClock
│   │   ├── health.py              # SELECT 1 kontrolü
│   │   ├── payments.py            # deterministik simüle gateway
│   │   └── notification_events.py # dayanıklı tüketici + işlenmiş olay işareti
│   ├── modules/
│   │   ├── customers/             # contract, domain, models, repository, service
│   │   ├── catalog/               # contract, domain, models, repository, service
│   │   ├── ordering/              # contract, domain, models, repository, service, rules, payments
│   │   └── notifications/         # contract, domain, models, repository, service
│   ├── messaging/
│   │   ├── events.py              # donmuş olay DTO'ları, to_message/from_message, EventCollector
│   │   ├── broker.py              # EventPublisher/EventSubscriber protokolleri
│   │   ├── models.py              # ProcessedEventModel + repository
│   │   ├── memory.py              # deterministik bellek içi bus (varsayılan)
│   │   └── rabbitmq.py            # isteğe bağlı pika adaptörü
│   ├── outbox/
│   │   ├── models.py              # outbox_messages tablosu
│   │   ├── repository.py          # add/pending/mark_published/mark_failed (commit yok)
│   │   └── relay.py               # OutboxRelay: satır başına bir commit
│   ├── saga/
│   │   ├── models.py              # saga_instances tablosu, SagaStatus
│   │   ├── repository.py          # create/get/record_step/mark/find_recoverable
│   │   ├── orchestrator.py        # CheckoutSaga, telafi, kurtarma, SagaPaused
│   │   └── ordering.py            # Ordering sözleşmesi üzerine SagaOrdering adaptörü
│   ├── idempotency/
│   │   ├── models.py              # idempotency_records tablosu
│   │   └── store.py               # lookup/store, base64 yanıt gövdeleri
│   ├── cache/
│   │   ├── ports.py               # Cache protokolü, NullCache
│   │   ├── memory.py              # TTL ve önek geçersizleştirme ile InMemoryCache
│   │   ├── redis_cache.py         # isteğe bağlı RedisCache adaptörü
│   │   └── invalidation.py        # cache_key ve invalidation_prefixes
│   └── api/
│       ├── dependencies.py        # get_scope: istek çevresinde commit veya rollback
│       ├── errors.py              # tek hata zarfı; saga'yı bilen tek API modülü
│       ├── routers/               # customers, products, carts, orders, notifications, health
│       └── schemas/               # Pydantic istek/yanıt modelleri
├── tests/
│   ├── conftest.py                # bellek içi SQLite, sahte saat/gateway, TestClient
│   ├── fakes.py                   # FakeClock, FakePaymentGateway, FailingEventPublisher
│   ├── helpers.py                 # önceki aşamalarla paylaşılan HTTP yardımcıları
│   ├── test_outbox.py             # outbox yayınlama/yeniden deneme/zehirli satır, tüketici ayıklaması
│   ├── test_saga.py               # dayanıklı adımlar, ret, duraklama/kurtarma, telafi
│   ├── test_cache.py              # HIT/MISS, geçersizleştirme, devre dışı ve TTL davranışı
│   ├── test_idempotency.py        # tekrar oynatma, çakışma, reddin tekrarı, GET dışlanması
│   ├── test_messaging.py          # Aşama 5 olay/tüketici testlerinin kopyası
│   ├── test_architecture.py       # modül, framework ve Aşama 8 sınır korumaları
│   ├── api/                       # kopyalanan genel sözleşme testleri
│   ├── domain/                    # kopyalanan saf domain testleri
│   └── modules/                   # kopyalanan modül servis testleri
├── .env.example
├── pytest.ini
└── requirements.txt
```

### Klasörler neden böyle görünüyor?

Her desen, bir model, repository/store ve worker içeren küçük bir dizin alır: teslimat `app/outbox/'da,
iş akışı durumu `app/saga/'da, tekrarlanan okumalar `app/cache/'da. Önbellekleme ve idempotency
`app/infrastructure.py`'yi paylaşır, çünkü ikisi de tek middleware içindeki HTTP kaygılarıdır;
`app/composition.py` hepsini bilen tek yerdir.

---

## 6. Kullanılan Teknolojiler

| Teknoloji | Bu aşamadaki rolü |
|---|---|
| Python 3.12+ | Dil; varlıklar, DTO'lar, olaylar ve yapılandırma için dataclass'lar |
| FastAPI | HTTP katmanı, middleware, bağımlılık enjeksiyonu, OpenAPI üretimi |
| Pydantic / pydantic-settings | İstek doğrulama, yanıt serileştirme, ortam yapılandırması |
| SQLAlchemy 2.x | ORM; modül önekli iş tabloları ve dört altyapı tablosu olan tek engine |
| SQLite | Tek yerel dosya, `data/advanced.db` (testlerde bellek içi engine'ler) |
| Pytest + TestClient | Çevrimdışı birim, API, middleware, saga, outbox ve mimari testleri |
| pika | İsteğe bağlı RabbitMQ publisher/tüketici adaptörü |
| redis | İsteğe bağlı önbellek adaptörü, tembel olarak içe aktarılır |
| Alembic | **Kullanılmıyor** - şemayı `create_all()` oluşturur |

### Bilinçli olarak isteğe bağlı teknolojiler

- **RabbitMQ.** Bellek bus'ı deterministiktir ve kurulum gerektirmez. `BROKER_BACKEND=rabbitmq`
  ayarlayıp `python -m app.worker`'ı yalnızca gerçekten bir broker istediğinizde çalıştırın.
- **Redis.** Varsayılan olarak `CACHE_BACKEND=memory` kullanılır. `CACHE_BACKEND=redis` aynı `Cache`
  portunu kullanır; bağlantı hataları önbellek kaçırmasına dönüşür.
- **İkinci bir veritabanı.** Aşama 7'nin aksine okuma ve yazma bölünmez; önbellekleme tek okuma
  optimizasyonudur.

---

## 7. Bu Teknolojileri Neden Seçtik?

- **Modül önekli tek SQLite dosyası?** Aşama 8 dayanıklılıkla ilgilidir, fiziksel dağıtımla değil. Tek
  dosya laboratuvarı çevrimdışı ve incelenebilir tutar; önekler (`customers_`, `catalog_`,
  `notifications_`, `ordering_`) modül sahipliğini korur ve testler modüller arası veya altyapıya
  yönelik yabancı anahtarları reddeder.
- **Olay, ORM ilişkisi yerine JSON metin?** Outbox satırı teldeki bir gerçektir. `to_message(event)`
  `payload_json`'ı yazar; `from_message(json.loads(...))` onu yeniden kurar. Relay'in domain nesnesine
  ihtiyacı yoktur, gerçek bir broker aynı baytları okuyabilir ve benzersiz `event_id` yinelemeleri kısıt
  hatasına çevirir.
- **Her outbox satırı ayrı ayrı commit edilsin mi?** Tüm grup tek transaction'da olsaydı tek bozuk satır
  diğer teslimatları geri alırdı. `OutboxRelay` grubu anlık görüntü alır, satır başına commit eder,
  `attempts += 1` ve `last_error` kaydeder ve zehirli satırı geri kalanı bloke etmeden atlar.
- **Tek veritabanı atomik olabilecekken neden saga?** Bilinçli olarak dağıtık hata modlarını ortaya
  çıkarmak için. Tek ACID transaction daha basittir ve geçerli bir alternatif olarak not edilir; saga,
  katılımcılar tek transaction yöneticisi paylaşmadığında ayrı yerel commit'leri, kaydedilmiş gerçekleri,
  telafileri ve kurtarmayı gösterir.
- **Yükte kart numarası yok mu?** Yük satır anlık görüntülerini, müşteri gerçeklerini, sipariş id'sini ve
  gateway sonucunu tutar; ham kart gateway çağrısında kalır. Kalıcı kılmak güvenlik yükümdür ve "asla
  yeniden tahsilat yok" iddiasını kanıtlamayı zorlaştırır - bir test `payload_json`'da bulunmadığını
  doğrular.
- **Yalnızca anahtar değil, parmak izi mi?** İstemciler hata yapar.
  `sha256(method + "\n" + path + "\n" + raw_body)` kaydı tek istekle sınırlar; aynı anahtar farklı
  gövdeyle `409 idempotency_conflict` döner. Yalnızca 500'den küçük yanıtlar saklanır, böylece gerçek
  bir sunucu hatası yeniden denenebilir.
- **Yanıt gövdeleri için base64 mi?** Tek metin kolonu keyfi baytları kodlama tahmin etmeden, ASCII dışı
  JSON da dahil olmak üzere olduğu gibi tutmalıdır; `content_type` yanında saklanır, böylece tekrar
  oynatma medya türünü korur.
- **Nesneler yerine bayt önbelleği mi?** Middleware uç noktanın ürettiği şeyi birebir saklar; `X-Cache:
  HIT` ile isabet yeniden serileştirme gerektirmez ve bayt bayt aynıdır. `get`/`set`/`delete_prefix` portu
  bellek ve Redis'in aynı sözleşmeyi uygulamasını sağlar.
- **Temkinli geçersizleştirme mi?** Bir değiştirici yol müşteri id'sini taşımayabilir, bu yüzden
  `invalidation_prefixes()` `GET|/api/v1/customers/` gibi geniş aileleri atar. Ekstra kaçırma ucuzdur,
  bayat sepet ucuz değildir. Temizleme yalnızca 500'den küçük yanıttan sonra çalışır, böylece geri alınmış
  bir değişiklik hiçbir şeyi atmaz.

### Değerlendirilen alternatifler

| Alternatif | Burada neden tercih edilmedi? |
|---|---|
| Commit'den sonra doğrudan yayınlama (Aşama 5) | Commit sonrası broker arızası olayı kaybeder; giderilmeye çalışılan boşluk tam olarak budur. |
| Checkout için veritabanı transaction'ına güvenmek | Telafi ve kurtarma derslerini gizlerdi. |
| İş akışı ilerlemesini Python belleğinde tutmak | Süreç ölümü onu yok eder; saga satırının bütün amacı budur. |
| Idempotency'yi her servis metodunun içine koymak | Mantığı her handler'da tekrarlar ve tam HTTP yanıtını tekrar oynatamaz. |
| Write-through önbellek | Cache-aside veritabanını otoriter tutar ve okuma ağırlıklı trafiğe uyar. |
| Redis'i varsayılan yapmak | Altyapı gerektirir; bellek modu her testi ve varsayılan çalıştırmayı çevrimdışı tutar. |
| Yalnızca otomatik önbellek sona ermesi | TTL tek başına bir değişiklikten sonra 30 saniyeye kadar bayat veri bırakır. |

---

## 8. Önemli Kavramlar

### Entegrasyon olayı bir komut değil, bir gerçektir

```python
@dataclass(frozen=True, slots=True)
class OrderPlaced:
    event_id: str
    occurred_at: datetime
    order_id: int
    customer_id: int
    customer_name: str
    recipient: str
    amount_cents: int
    items: tuple[OrderLinePayload, ...] = ()
```

Olay "bu sipariş verildi" der, "lütfen bir e-posta gönder" demez. Serileştirilebilir, commit'den önce
outbox'a kopyalanır ve relay tarafından JSON'dan yeniden kurulur. Bu laboratuvarda yalnızca `order.placed`
ve `order.cancelled` olayları vardır.

### Toplayıcı boşaltılır, yeniden kullanılmaz

`EventCollector` istek kapsamındadır. `flush_events_to_outbox()`, listeyi temizleyen `drain()` çağrısını
yapar; böylece sonraki bir commit yinelenen satır yazamaz. Bir saga adımı olayını aynı kanca üzerinden
zaten yazmış olabilir; boşaltma bunu güvenli kılar.

### İşlemsel outbox: tek commit, iki kalıcı gerçek

```python
def commit(self) -> None:
    self.flush_events_to_outbox()   # INSERT outbox_messages in this transaction
    self.session.commit()           # business data and event rows agree
    if self.settings.outbox_relay_mode.lower() == "sync":
        self.relay.publish_pending(limit=self.settings.outbox_batch_size)
```

Yayınlama *commit'den sonra* gerçekleşir. Bu bilinçlidir: bir yayınlama hatası tam da satır hayatta kaldığı
için yeniden denenebilir. Garanti en az bir kezdir, asla tam bir kez değil.

### Tüketici idempotency'si: işaret ve etki tek transaction'da

```python
if processed.exists(event.event_id, CONSUMER_NAME):
    return
service.send_order_created(email)
processed.add(event.event_id, CONSUMER_NAME, clock.now())
session.commit()
```

Bir çökme, işareti bildirimi olmadan bırakamaz; yeniden teslim edilen bir olay ikinci bir e-posta
oluşturamaz. İşaret `(event_id, "notifications")` bazındadır, böylece gelecekteki bir tüketici aynı olayı
bağımsız olarak işleyebilir.

### Saga, dayanıklı bir durum makinesidir

```python
RESERVE_STOCK = "RESERVE_STOCK"
CREATE_ORDER = "CREATE_ORDER"
CHARGE_PAYMENT = "CHARGE_PAYMENT"
CONFIRM_ORDER = "CONFIRM_ORDER"
```

Her adım, toplanan olayları aynı transaction içinde outbox'a da yazan bir `on_commit` kancasıyla ayrı
ayrı commit eder. `payload_json["steps"]` neyin yapıldığını kaydeder; `current_step`, `status`,
`failure_reason` ve `completed_at` yaşam döngüsünü anlatır. Bir adım, harekete geçmeden önce kendi kayıtlı
gerçeklerini kontrol eder; bu da yeniden denemeyi ve kurtarmayı güvenli kılar.

### Telafi geri alma değildir

`_compensate()`, tam olarak ayrılan satırları bırakır, başarısız ödeme ve siparişleri işaretler, yalnızca
başarılı bir gateway referansı varsa iade yapar ve kendi adımını kaydeder. Tek bir transaction içinde
çalışır, ancak veritabanı commit edilmiş bir tahsilatı geri alamaz - bu sıradan iş kodudur.

### Duraklama ve kurtarma

`SAGA_PAUSE_AFTER=CHARGE_PAYMENT`, o adım commit edildikten hemen sonra sagayı `PAUSED` olarak işaretler
ve `SagaPaused` fırlatır; API bunu `saga_id`, adım ve kurtarma komutuyla 503'e çevirir.
`python -m app.recover`, `application.recover_sagas()` çağrısını yapar ve yalnızca sonlandırılmamış
satırları sürdürür: tahsilat başarılıysa kayıtlı referansla onaylar, aksi halde telafi eder. İkinci
çalıştırma hiçbir şeyi değiştirmez.

### Idempotency bir taşıma katmanı kaygısıdır

Middleware yöntem + yol + ham gövdenin parmak izini `idempotency_records` içine alır. Eşleşen bir kayıt,
402 reddi de dahil olmak üzere kayıtlı durum kodunu, gövdeyi ve içerik türünü tekrar oynatır; çakışan bir
parmak izi 409 döner. 5xx yanıtları hiçbir zaman saklanmaz ve GET'ler idempotency'yi tamamen atlar.

### Cache-aside en iyi çabadır

Anahtarlar `GET|/path|query` biçimindedir. Bir isabet, hiçbir istek kapsamı oluşturulmadan devreyi kısa
devre eder; bir kaçırma uç noktayı çağırır, 30 saniyelik TTL ile 200 gövdesini saklar ve `X-Cache: MISS`
döner. Önbellek hataları günlüğe yazılır ve kaçırmaya veya işlemsizliğe dönüşür; bozuk bir önbellek,
sağlıklı bir isteği 500'e çevirmemelidir.

### Bu aşamada NEDEN / NE / NASIL / NE ZAMAN

| Soru | Yanıt |
|---|---|
| **NEDEN** dört desen ayrı? | Her biri farklı bir hatayı giderir; hiçbiri diğerinin yerine geçmez. |
| **NE** otoriterdir? | Durum için iş tabloları, bekleyen gerçekler için outbox satırları, iş akışı ilerlemesi için saga satırları, tekrar oynatılabilir yanıtlar için idempotency satırları. |
| **NASIL** garantiler ifade edilir? | Aynı transaction'a eklemeler, satır başına yeniden denemeler, dayanıklı adım gerçekleri, parmak izli yanıtlar ve önek temizleme. |
| **NE ZAMAN** "yeterince iyi" yeterince iyi değildir? | Broker kapalı olabilir, süreç ölebilir, istemci yeniden deneyebilir veya bir GET pahalı olabilir. |

---

## 9. Bir İstek Uygulamadan Nasıl Geçer?

### HTTP hattı

```mermaid
flowchart TD
    A[İstek] --> MW{AdvancedPatternsMiddleware}
    MW -->|önbelleğe alınabilir GET, isabet| Z[200 + X-Cache: HIT]
    MW -->|önbelleğe alınabilir GET, kaçırma| B[FastAPI yönlendirme + Pydantic doğrulama]
    MW -->|tekrar oynatılabilir anahtarlı değiştirici istek| Y[kayıtlı yanıt]
    MW -->|diğer her şey| B
    B --> C{Yöntem}
    C -->|GET| D["get_scope() -> AppScope"]
    C -->|POST PATCH DELETE| D
    D --> F[Modül sözleşmesi çağrıları]
    F --> G[yalnızca checkout için CheckoutSaga]
    F --> H[advanced.db içindeki iş tabloları]
    G --> H
    D --> I["scope.commit(): önce outbox satırları, sonra COMMIT"]
    I --> J{sync relay modu mu?}
    J -->|evet| K[OutboxRelay bekleyen satırları yayınlar]
    J -->|hayır| L[satırlar python -m app.relay için kalır]
    B -->|geçersiz yük| M[422 birleşik hata zarfı]
    H -->|istisna| N[scope.rollback() -> hata işleyici]
```

### Önbelleğe alınmış bir GET: `GET /api/v1/products?limit=10`

1. `_is_cacheable_get()`, `GET` yöntemini ve `/api/v1/` önekini kontrol eder. Sağlık ve dokümanlar
   dışlanır.
2. Anahtar `GET|/api/v1/products|limit=10` olur.
3. `CACHE_ENABLED=true` ve geçerli bir kayıt varsa middleware baytlarını `X-Cache: HIT` ile döner. Hiçbir
   `AppScope` açılmaz.
4. Aksi halde `call_next()` router'ı çalıştırır; yanıt gövdesi tamponlanır.
5. 200 gövdesi `CACHE_TTL_SECONDS` ile saklanır ve `X-Cache: MISS` ile döner.
6. 200 olmayan GET'ler olduğu gibi geçer.

### Anahtarlanmış bir değiştirici istek: `POST /api/v1/customers`

1. İsteğe bağlı başlık okunur. Varsa ham gövde yöntem ve yol ile birlikte özetlenir.
2. `IdempotencyStore.lookup()` kendi kısa session'ını açar. Eşleşen bir kayıt hemen tekrar oynatılır;
   farklı bir parmak izi `IdempotencyConflictError` fırlatır ve middleware bunu ortak 409 zarfına çevirir.
3. Tekrar oynatma yoksa `call_next()`, `get_scope()` üzerinden bir `AppScope` açar.
4. Router bir modül sözleşmesini çağırır; modül servisleri repository'ler üzerinden commit etmeden
   değiştirir.
5. Başarıda `get_scope()`, `scope.commit()` çağrısını yapar: önce outbox satırları, sonra ortak commit,
   ardından isteğe bağlı sync relay boşaltması.
6. Middleware 500'den küçük her yanıtı saklar ve etkilenen GET öneklerini geçersizleştirir. Bir 5xx
   değiştirilmeden döner ve hiçbir zaman saklanmaz.

### Checkout: `POST /api/v1/customers/1/orders`

1. `SagaOrdering.checkout()`, `CheckoutSaga.execute()`'a delege eder. Diğer tüm sipariş işlemleri
   doğrudan `OrderingService`'e gider; sipariş modülü saga kodunu hiçbir zaman içe aktarmaz.
2. Saga sepeti doğrular, satır fiyatlarını `saga_instances.payload_json` içine anlık görüntü olarak alır
   ve bir `RUNNING` satırı oluşturur. Ham kart numarası hiçbir zaman saklanmaz.
3. `RESERVE_STOCK` koşullu güncellemeler kullanır ve commit'den önce ayrılan her satırı kaydeder. Yolun
   ortasında bir hata olsa bile tam olarak neyin bırakılacağı bilinir.
4. `CREATE_ORDER` bir sipariş ve bekleyen bir ödeme ekler, dayanıklı id'ler almak için commit eder.
5. `CHARGE_PAYMENT` iki commit arasında gateway'i çağırır ve başarıyı, referansı veya hatayı commit'den
   önce adım verisine kaydeder.
6. `CONFIRM_ORDER` ödemeyi başarılı işaretler, siparişi onaylar, sepeti boşaltır, `OrderPlaced` olayını
   ekler ve commit eder. Olay, `on_commit` kancasıyla aynı transaction içinde outbox'a yazılır.
7. Router `CheckoutResult`'u 201'e, bir ret durumunda 402 zarfına çevirir.
8. `get_scope()` yine `scope.commit()` çağırır. Saga olaylarını aynı kanca üzerinden zaten boşalttığı için
   bu son commit yinelenen bir outbox satırı eklemez.

### Reddedilen checkout

Sonu `0002` ile biten bir kart `charged=true, success=false` kaydeder, o adımı commit eder, ardından
telafi eder: stok bırakılır, ödeme ve sipariş `FAILED`/`PAYMENT_FAILED` olur, sepet korunur, saga
`failure_reason=card_declined` ile `COMPENSATED` durumuna geçer, `OrderPlaced` yayınlanmaz ve router 402
döner.

### İptal ve karşılama

`cancel_order()` ve `update_order_status()` hâlâ düz sipariş modülü işlemleridir. İptal gateway üzerinden
iade yapar, stoğu geri getirir, bir `OrderCancelled` olayı kaydeder ve ortak commit'den önce onu outbox'a
commit eder. Bildirim tüketicisi bu olayı da `OrderPlaced` gibi tekrar ayıklar.

---

## 10. Adım Adım İş Akışı

### Uygulama başlangıcı

`create_app()` tek bir engine, session fabrikası, publisher, önbellek adaptörü, `IdempotencyStore`,
relay ve modül servisleri kümesi oluşturur; bir lifespan kancası `advanced.db` üzerinde `create_all()`'ı
çalıştırmak için `initialize()` çağırır, ardından `_with_idempotency_header()` isteğe bağlı başlığı
belgeler ve `AdvancedPatternsMiddleware` kurulur. Varsayılan bellek bus'ı bildirim tüketicisini
`OrderPlaced` ve `OrderCancelled`'a abone eder; testler bellek içi engine, sahte saat ve sahte gateway
enjekte eder.

### Mutlu yol checkout, adım adım

Müşteri oluşturun (`customers_accounts` ve boş bir sepet), ürün oluşturun (pozitif fiyat, negatif olmayan
stok), iki adet ekleyin (miktar kontrolüyle), ardından checkout yapın. Checkout saga satırını ve dört
commit edilmiş adımı, başarılı ödemeyi, onaylanmış siparişi, boş sepeti, bir `OrderPlaced` outbox satırını
ve tüketici bildirimini yazar. `sync` modunda satır yanıttan önce `PUBLISHED` olur; `worker` modunda
`python -m app.relay`'i bekler. Sonraki sipariş GET'i dondurulmuş fiyatları, bildirim GET'i e-postayı
gösterir.

### Outbox teslimatı, adım adım

`OutboxRepository.add()`, çevreleyen commit'in iş değişikliğiyle birlikte kalıcı kıldığı bir `PENDING`
satırı flush eder. `OutboxRelay.publish_pending(limit)` en eski bekleyen satırları okur; her satır için
`payload_json`'ı ayrıştırır, yayınlar ve kendi commit'iyle `PUBLISHED` işaretler. Herhangi bir istisnada
geri alır, `attempts`'i artırır, `last_error`'ı kaydeder ve devam eder. Tüketici `processed_events`'i
kontrol eder ve işaretini bildirimle aynı transaction'da yazar.

### Duraklama ve kurtarma, adım adım

```mermaid
sequenceDiagram
    participant C as İstemci
    participant API as API
    participant SG as CheckoutSaga
    participant DB as saga_instances
    participant CLI as python -m app.recover

    C->>API: SAGA_PAUSE_AFTER=CHARGE_PAYMENT ile POST checkout
    API->>SG: execute(...)
    SG->>DB: gateway referansıyla CHARGE_PAYMENT commit
    SG->>DB: status=PAUSED, current_step=CHARGE_PAYMENT
    SG-->>API: SagaPaused(saga_id, step) fırlat
    API-->>C: 503 saga_paused + kurtarma komutu
    CLI->>DB: find_recoverable()
    CLI->>SG: recover(saga_id)
    alt tahsilat başarılı
        SG->>DB: kayıtlı referansla onayla, status=COMPLETED
    else başarılı tahsilat yok
        SG->>DB: telafi et, status=COMPENSATED
    end
```

Kurtarma idempotenttir: ikinci çalıştırma sonlandırılmamış satır bulamaz ve hiçbir şeyi değiştirmez. Bir
test, gateway'den tam bir kez ücret alındığını ve tekrarlanan kurtarmanın `updated_at`'i bile
değiştirmediğini doğrular.

### Kenar deneyleri, birer satırda

```text
POST /customers + Idempotency-Key: create-ada  -> 201, bir müşteri ve bir idempotency satırı
aynı anahtar + aynı gövde                      -> 201, bayt bayt aynı tekrar, hâlâ tek müşteri
aynı anahtar + farklı gövde                     -> 409 idempotency_conflict
GET /products                                  -> 200 X-Cache: MISS, ardından X-Cache: HIT
PATCH /products/1/stock                        -> 200, ürün ve sepet önekleri atıldı
GET /products                                  -> 200 X-Cache: MISS, taze stok
CACHE_ENABLED=false                            -> başlık yok, önbelleğe kayıt yok
```

Anahtarlı bir checkout reddi, gateway'e ikinci kez başvurmadan 402 yanıtını tekrar oynatır.

---

## 11. Önemli Kod Dosyalarının Açıklaması

### `app/composition.py` - transaction sınırı

```python
def flush_events_to_outbox(self) -> None:
    for event in self.events.drain():
        self.outbox.add(event, self.clock.now())

def commit(self) -> None:
    self.flush_events_to_outbox()
    self.session.commit()
    if self.settings.outbox_relay_mode.lower() == "sync":
        self.relay.publish_pending(limit=self.settings.outbox_batch_size)
```

Bu satırların sırası bütün garantidir. `tests/test_architecture.py`, bu dosyada `self.outbox.add(`
çağrısının `self.session.commit()`'ten önce geldiğini doğrular. Commit edilmemiş bir kapsamı kapatmak
session'ı geri alır, böylece fırlatılan bir hata yarım bir adım bırakamaz.

### `app/saga/ordering.py` - checkout'ın yükseltildiği yer

```python
class SagaOrdering(Ordering):
    def __init__(self, delegate: Ordering, saga: CheckoutSaga) -> None:
        self._delegate = delegate
        self._saga = saga

    def checkout(self, customer_id, *, card_number, card_holder) -> CheckoutResult:
        return self._saga.execute(customer_id, card_number=card_number, card_holder=card_holder)
```

Diğer her şey düz `OrderingService`'e delege edilir. `Application.scope()` bu takası yapar, böylece modül
iş akışından habersiz kalır. Bir test, `scope.ordering.delegate`'in istek session'ını diğer modül
servisleriyle paylaştığını kontrol eder.

### `app/saga/orchestrator.py` - dayanıklı adımlar

```python
def _commit(self) -> None:
    if self.on_commit is not None:
        self.on_commit()          # events -> outbox in this step's transaction
    self.session.commit()

def _maybe_pause(self, saga, step) -> None:
    if self.pause_after != step:
        return
    self.sagas.mark(saga, SagaStatus.PAUSED)
    self._commit()
    raise SagaPaused(saga.saga_id, step)
```

`recover()`, kartı yeniden istemek yerine kayıtlı adım gerçeklerini inceler. `CHARGE_PAYMENT.success`
doğruysa kayıtlı referansla `_confirm_order()` çağrısını yapar; adım yoksa veya başarısızsa telafi eder.
"Asla yeniden ücret alınmayacak" iddiasını doğru kılan satır budur.

### `app/outbox/relay.py` - sıra başı bloke olmadan yeniden deneme

```python
batch = [(m.id, m.payload_json) for m in self.repository.pending(limit)]
for message_id, payload in batch:
    try:
        event = from_message(json.loads(payload))
        self.publisher.publish(event)
        self.repository.mark_published(message_id, self.clock.now())
        self.repository.session.commit()
    except Exception as exc:
        self._record_failure(message_id, exc)
        continue
```

Grup anlık görüntü olarak alınır, çünkü bir geri alma ORM örneklerinin süresini doldurur. Her satır
bağımsız bir commit alır.

### `app/adapters/notification_events.py` - idempotent tüketici

```python
with self.session_factory() as session:
    processed = ProcessedEventRepository(session)
    if processed.exists(event.event_id, CONSUMER_NAME):
        return
    service = NotificationService(NotificationRepository(session), self.clock)
    getattr(service, sender)(email)
    processed.add(event.event_id, CONSUMER_NAME, self.clock.now())
    session.commit()
```

Tüketici transaction'ını modül değil adaptör sahiplenir. Bu, servislerin hiçbir zaman commit etmediği
modüler monolit kuralını korur.

### `app/infrastructure.py` - kenar middleware'i

```python
def _request_hash(method: str, path: str, body: bytes) -> str:
    digest = hashlib.sha256()
    digest.update(method.upper().encode("utf-8")); digest.update(b"\n")
    digest.update(path.encode("utf-8")); digest.update(b"\n")
    digest.update(body)
    return digest.hexdigest()
```

`_dispatch_get()` önbellek isabetlerini ve kaçırmalarını, `_dispatch_mutation()` tekrar oynatma, kayıt ve
geçersizleştirmeyi yönetir. `read_response_body()` bir akış yanıtını tamponlar ve yineleyicisini geri
kurar, böylece özgün yanıt kullanılabilir kalır. Middleware istisnaları FastAPI işleyicilerini atlar; bu
yüzden bir çakışma doğrudan ortak zarf biçiminde oluşturulur.

### `app/cache/invalidation.py` ve `app/idempotency/store.py`

`invalidation_prefixes()`, temkinli aileler döner: bir ürün değişikliği `GET|/api/v1/products` ve
`GET|/api/v1/customers/` öneklerini atar, çünkü sepetler ürün verisi barındırır; sipariş değişiklikleri
`GET|/api/v1/orders/` öneklerini atar; sağlık ve dokümanlar boş liste döner. `IdempotencyStore` kendi
session'larını açar, gövdeleri base64 ile kodlar ve `lookup()` çağrısını atlayan iki yeniden denemeyi
birincil anahtarla çözümler. Kaybeden taraf yalnızca parmak izi aynıysa sessiz kalır.

### `app/main.py` - isteğe bağlı başlığın belgelenmesi

`_with_idempotency_header()`, `/openapi.json` içindeki her POST, PUT, PATCH ve DELETE işlemine isteğe
bağlı bir `Idempotency-Key` parametresi ekler. Bu yalnızca belgelendirme amaçlıdır; davranışı middleware
uygular. GET ve `/health` etkilenmez.

### `app/relay.py`, `app/recover.py`, `app/worker.py` - üç CLI

- `python -m app.relay` bir grubu boşaltır ve kaç satırın yayınlandığını, kaçının kaldığını yazdırır.
- `python -m app.recover` sonlandırılmamış sagaları sürdürür ve değişen satır sayısını yazdırır.
- `python -m app.worker` yalnızca `BROKER_BACKEND=rabbitmq` için kullanılır; bellek modunda net bir
  iletiyle çıkar, çünkü tüketici zaten API sürecinin içinde çalışır.

### `tests/test_architecture.py` - sınır korumaları

Bu testler içe aktarmaları `ast` ile ayrıştırır ve SQLAlchemy metadata'sını inceler. Şu durumlarda
başarısız olurlar:

- bir modül gelişmiş altyapıyı veya bir broker adaptörünü içe aktarırsa;
- `app/cache/redis_cache.py` dışındaki bir modül `redis`'i içe aktarırsa;
- `app/messaging/rabbitmq.py` dışındaki bir modül `pika`'yı içe aktarırsa;
- `errors.py` dışındaki bir API veya adaptör modülü saga kodunu içe aktarırsa;
- kompozisyonda `outbox.add()` çağrısı `session.commit()`'ten önce gelmezse;
- bir altyapı tablosu yabancı anahtar kazanırsa veya yanlış adlandırılırsa;
- orkestratör, kompozisyon kökü veya kurtarma CLI'si dışında bir `recover_all()` çağrısı görünürse;
- bir iş tablosu modül önekini kaybederse veya modüller arası bir yabancı anahtar ortaya çıkarsa.

### Nereye bakmalısınız?

1. Transaction ve relay sahipliği için `app/composition.py`.
2. Adımlar, telafi ve kurtarma için `app/saga/orchestrator.py`.
3. En az bir kez teslimat için `app/outbox/relay.py` ve `app/adapters/notification_events.py`.
4. Önbellekleme ve idempotency için `app/infrastructure.py`.
5. Hata modları için `tests/test_outbox.py`, `test_saga.py`, `test_cache.py` ve `test_idempotency.py`.

---

## 12. Veritabanı Tasarımı

### Tek veritabanı, tek metadata nesnesi

```mermaid
erDiagram
    CUSTOMERS_ACCOUNTS ||--o| ORDERING_CARTS : "düz id"
    ORDERING_CARTS ||--o{ ORDERING_CART_ITEMS : içerir
    ORDERING_ORDERS ||--o{ ORDERING_ORDER_ITEMS : içerir
    ORDERING_ORDERS ||--o| ORDERING_PAYMENTS : sahip
    CATALOG_PRODUCTS ||--o{ ORDERING_CART_ITEMS : "düz id"
    CUSTOMERS_ACCOUNTS ||--o{ NOTIFICATIONS_ENTRIES : "düz id"
    OUTBOX_MESSAGES {
        string event_id UK
        string status
    }
    PROCESSED_EVENTS {
        string event_id
        string consumer
    }
    SAGA_INSTANCES {
        string saga_id UK
        string current_step
    }
    IDEMPOTENCY_RECORDS {
        string key PK
        string request_hash
    }
```

İş tablolarının yanındaki ilişkiler mantıksaldır. `ordering_carts.customer_id` gibi modüller arası
referanslar **düz tamsayıdır**; yalnızca bir modülün içindeki dört alt tabloda gerçek yabancı anahtarlar
vardır. Altyapı kutularının iş tablolarına hiçbir bağlantı çizgisi yoktur.

### İş tabloları (`data/advanced.db`)

| Tablo | Amaç | Dikkate değer kısıtlar |
|---|---|---|
| `customers_accounts` | müşterinin doğruluk kaynağı | benzersiz, küçük harfe çevrilmiş `email` |
| `catalog_products` | katalog ve stok | `price_cents > 0`, `stock_quantity >= 0` |
| `ordering_carts` | müşteri başına bir sepet | benzersiz `customer_id` |
| `ordering_cart_items` | sepet satırları | benzersiz `(cart_id, product_id)`, `quantity > 0` |
| `ordering_orders` | sipariş başlıkları ve durum | `total_cents >= 0`, müşteri/oluşturma tarihine göre dizinli |
| `ordering_order_items` | dondurulmuş ad ve fiyat anlık görüntüleri | pozitif fiyat, miktar ve satır toplamı |
| `ordering_payments` | sipariş başına bir ödeme | `amount_cents > 0`, siparişe FK |
| `notifications_entries` | simüle e-posta kayıtları | düz müşteri/sipariş id'leri, müşteriye göre dizinli |

### Altyapı tabloları (aynı dosya, bilinçli olarak bağlantısız)

| Tablo | Temel gerçekler | Neden yabancı anahtar yok? |
|---|---|---|
| `outbox_messages` | `event_id` benzersiz, `event_type`, `payload_json`, `status`, `attempts`, `published_at`, `last_error` | Satır, tekrar oynatılabilir bir tel gerçektir; tüketicilerden sonra da, önce de var olabilir. |
| `processed_events` | benzersiz `(event_id, consumer)` | İşaret tüketiciye aittir, bir iş aggregate'ine değil. |
| `saga_instances` | `saga_id` benzersiz, `status`, `current_step`, `customer_id`, `order_id`, `payload_json`, `failure_reason`, `completed_at` | Kurtarma, iş satırları düzenlense veya temizlense bile çalışmalıdır. |
| `idempotency_records` | `key` birincil anahtar, `method`, `path`, `request_hash`, `status_code`, base64 `response_body`, `content_type`, `completed_at` | HTTP tekrarı, domain yaşam döngüsünden bağımsız bir kenar kaygısıdır. |

Outbox satırındaki benzersizlik kısıtı, yinelenen bir gerçeği engeller. İşlenmiş olay kısıtı, tüketici
tekrar ayıklamasının veritabanı düzeyindeki güvencesidir. Idempotency birincil anahtarı eşzamanlı yeniden
denemeleri çözümler. Bu tabloların hiçbiri bir iş satırına işaret etmez.

### Bir saga yükünün içinde ne var?

```json
{
  "customer_name": "Ada Lovelace",
  "recipient": "ada@example.com",
  "lines": [
    {"product_id": 1, "product_name": "Mechanical Keyboard",
     "unit_price_cents": 12990, "quantity": 2}
  ],
  "amount_cents": 25980,
  "steps": {
    "RESERVE_STOCK": {"reserved": true, "reserved_lines": [{"product_id": 1, "quantity": 2}]},
    "CREATE_ORDER": {"order_created": true, "order_id": 7, "amount_cents": 25980},
    "CHARGE_PAYMENT": {"charged": true, "success": true, "reference": "SIM-FAKE-0001"}
  }
}
```

`card_number` yok, CVV yok ve yalnızca bellekte var olan bir gerçek yok. Gateway referansı, kurtarmanın
ikinci bir tahsilat olmadan onayı tamamlamasını sağlar.

### Para ve zaman damgaları

Para her yerde tamsayı kuruş olarak saklanır ve `"129.90"` gibi ondalık dizgelerle serileştirilir.
`UTCDateTime`, SQLite'da naive UTC saklar ve Python'a saat dilimi bilinçli UTC olarak döner. `created_at`
ve `updated_at`, `TimestampMixin`'den gelir; enjekte edilen `Clock` testleri deterministik kılar.

### Migrasyonlar

Yok. `create_schema()`, `register_models()` ve `Base.metadata.create_all()` çağrısını yapar. `data/`
dizini `.gitkeep` ile depoya dahildir ve uygulama tarafından oluşturulmaz; veritabanı URL'ini farklı bir
göreli yola değiştirirseniz dizini siz oluşturun. Şema evrimi Alembic gerektirir; bu bilinçli olarak
kapsam dışıdır.

---

## 13. API Uç Noktaları ve Örnek İstekler

Genel yüzey değişmedi: **14 yolda 19 işlem**.

| Yöntem | Yol | Kapsam | Anlamı |
|---|---|---|---|
| POST | `/api/v1/customers` | komut | müşteri ve boş sepet oluştur |
| GET | `/api/v1/customers/{id}` | sorgu | müşteriyi oku |
| PATCH | `/api/v1/customers/{id}` | komut | kısmi güncelleme |
| POST | `/api/v1/products` | komut | ürün oluştur |
| GET | `/api/v1/products` | sorgu | sayfalı liste, `search`, `is_active` |
| GET | `/api/v1/products/{id}` | sorgu | ürünü oku |
| PATCH | `/api/v1/products/{id}` | komut | kısmi güncelleme |
| PATCH | `/api/v1/products/{id}/stock` | komut | mutlak stoğu ayarla |
| GET | `/api/v1/customers/{id}/cart` | sorgu | toplamlarıyla sepet |
| POST | `/api/v1/customers/{id}/cart/items` | komut | satır ekle veya birleştir |
| PATCH | `/api/v1/customers/{id}/cart/items/{product_id}` | komut | satır miktarını ayarla |
| DELETE | `/api/v1/customers/{id}/cart/items/{product_id}` | komut | satırı kaldır |
| POST | `/api/v1/customers/{id}/orders` | komut | checkout; ret durumunda 402 |
| GET | `/api/v1/customers/{id}/orders` | sorgu | sipariş listesi, `status` filtresi |
| GET | `/api/v1/orders/{id}` | sorgu | siparişi oku |
| POST | `/api/v1/orders/{id}/cancel` | komut | iptal, iade, stoğu geri getir |
| PATCH | `/api/v1/orders/{id}/status` | komut | karşılama durum geçişi |
| GET | `/api/v1/customers/{id}/notifications` | sorgu | bildirim listesi |
| GET | `/health` | yoklama | veritabanı, önbellek, relay modu, ortam |

Her değiştirici işlem OpenAPI'da isteğe bağlı bir `Idempotency-Key` başlığını kabul eder. Bu başlık
hiçbir zaman zorunlu değildir: istemciler güvenli yeniden denemeye ihtiyaç duyduklarında kullanır.

### Örnek akış (PowerShell / curl)

```powershell
# Idempotency anahtarıyla müşteri oluşturun; tekrarlanırsa 201 yanıtı oynatılır
curl -s -X POST localhost:8000/api/v1/customers `
  -H 'Content-Type: application/json' -H 'Idempotency-Key: create-ada' `
  -d '{"name":"Ada Lovelace","email":"ada@example.com"}'

# Ürün oluşturun ve iki adet ekleyin
curl -s -X POST localhost:8000/api/v1/products -H 'Content-Type: application/json' `
  -d '{"name":"Mechanical Keyboard","description":"A noisy keyboard","price":"129.90","stock_quantity":10}'
curl -s -X POST localhost:8000/api/v1/customers/1/cart/items -H 'Content-Type: application/json' `
  -d '{"product_id":1,"quantity":2}'

# İlk GET kaçırır, ikincisi isabet eder; simüle e-postayı okuyun
curl -s -i localhost:8000/api/v1/customers/1/cart
curl -s -i localhost:8000/api/v1/customers/1/cart
curl -s localhost:8000/api/v1/customers/1/notifications

# Anahtarla checkout; saga dört adımı commit eder
curl -s -X POST localhost:8000/api/v1/customers/1/orders `
  -H 'Content-Type: application/json' -H 'Idempotency-Key: checkout-ada-1' `
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'

# Reddedilen kart: stok bırakılır, sepet korunur, 402 tekrar için saklanır
curl -s -i -X POST localhost:8000/api/v1/customers/1/orders `
  -H 'Content-Type: application/json' -H 'Idempotency-Key: checkout-declined' `
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'

# Aynı anahtar, farklı gövde: 409 idempotency_conflict
curl -s -i -X POST localhost:8000/api/v1/customers `
  -H 'Content-Type: application/json' -H 'Idempotency-Key: create-ada' `
  -d '{"name":"Grace Hopper","email":"grace@example.com"}'

curl -s localhost:8000/health
```

### Duraklatılmış bir saga'yı simüle etmek

```dotenv
# .env
SAGA_PAUSE_AFTER=CHARGE_PAYMENT
```

Yeniden başlattıktan sonra bir checkout, bir `saga_id` ile 503 döner. İkinci bir terminalden devam edin:

```powershell
.\.venv\Scripts\python.exe -m app.recover
.\.venv\Scripts\python.exe -m app.relay
```

İlk komut sagayı tamamlar veya telafi eder; ikincisi bekleyen kalan outbox satırlarını yayınlar.

### Filtre parametreleri

- `GET /products`: `limit` (1-100), `offset`, `search`, `is_active`;
- `GET /customers/{id}/orders`: `limit`, `offset`, `status`;
- `GET /customers/{id}/notifications`: `limit`, `offset`.

Tüm liste yanıtları `items`, `total`, `limit` ve `offset` alanlarını kullanır.

---

## 14. Örnek Yanıtlar

### `201 Created` - müşteri

```json
{
  "id": 1,
  "name": "Ada Lovelace",
  "email": "ada@example.com",
  "phone": null,
  "created_at": "2026-01-01T12:00:00Z",
  "updated_at": "2026-01-01T12:00:00Z"
}
```

Aynı anahtar ve gövde için tekrar oynatılan yanıt bayt bayt aynıdır.

### `200 OK` - `X-Cache` başlıklı sepet

```http
HTTP/1.1 200 OK
x-cache: MISS
content-type: application/json
```

```json
{
  "id": 1,
  "customer_id": 1,
  "items": [
    {
      "product_id": 1,
      "product_name": "Mechanical Keyboard",
      "quantity": 2,
      "unit_price": "129.90",
      "line_total": "259.80"
    }
  ],
  "total": "259.80",
  "created_at": "2026-01-01T12:00:00Z",
  "updated_at": "2026-01-01T12:00:30Z"
}
```

İkinci aynı GET, aynı JSON gövdesini ve `x-cache: HIT` başlığını döner.

### `201 Created` - onaylanmış sipariş

```json
{
  "id": 1,
  "customer_id": 1,
  "status": "CONFIRMED",
  "total": "259.80",
  "items": [
    {
      "product_id": 1,
      "product_name": "Mechanical Keyboard",
      "quantity": 2,
      "unit_price": "129.90",
      "line_total": "259.80"
    }
  ],
  "payment": {
    "status": "SUCCESS",
    "provider": "simulated",
    "provider_reference": "SIM-FAKE-0001",
    "failure_reason": null,
    "amount": "259.80",
    "created_at": "2026-01-01T12:01:00Z"
  },
  "created_at": "2026-01-01T12:01:00Z",
  "updated_at": "2026-01-01T12:01:00Z",
  "cancelled_at": null
}
```

### `402 Payment Required` - reddedilen ödeme

```json
{
  "error": {
    "code": "payment_declined",
    "message": "Payment was declined",
    "details": { "order_id": 2, "reason": "card_declined" }
  }
}
```

Saga `COMPENSATED`, sipariş `PAYMENT_FAILED`, stok geri geldi ve sepet sağlam kaldı. Bir
`Idempotency-Key` ile bu isteğin tekrar oynatılması aynı 402 yanıtını döner ve gateway'e yeniden
başvurulmaz.

### `409 Conflict` - idempotency anahtarının farklı bir istekle kullanılması

```json
{
  "error": {
    "code": "idempotency_conflict",
    "message": "Idempotency key was reused with a different request",
    "details": { "key": "create-ada" }
  }
}
```

Bu zarfı middleware'in kendisi üretir, çünkü middleware istisnaları FastAPI'nin istisna işleyicilerini
atlar.

### `503 Service Unavailable` - duraklatılmış saga

```json
{
  "error": {
    "code": "saga_paused",
    "message": "Checkout paused after a committed saga step",
    "details": {
      "saga_id": "b1f0c9e4a2d34d1b8b6e6f3c9a7d1234",
      "step": "CHARGE_PAYMENT",
      "recover": "python -m app.recover"
    }
  }
}
```

Bir 503, işin kaybolduğu anlamına gelmez. Adım kalıcıdır; kurtarma komutunu çalıştırın.

### `200 OK` - sağlık

```json
{
  "status": "ok",
  "database": "ok",
  "cache": "memory",
  "outbox_relay": "sync",
  "environment": "development"
}
```

Gerçek arka uçlarla değerler sırasıyla `redis` ve `worker` olur.

---

## 15. Hata Yönetimi

### Her katmanda tek zarf

Beklenen her iş hatası, `app/shared/errors.py` içindeki bir `AppError` alt sınıfıdır ve
`app/api/errors.py` içinde `{"error": {"code", "message", "details"}}` biçimine çevrilir. Modüller
FastAPI'yi hiçbir zaman içe aktarmaz.

| Hata | HTTP | Anlamı |
|---|---|---|
| `NotFoundError` | 404 | Kaynak yok |
| `ConflictError` | 409 | Yinelenen e-posta, boş sepet, yetersiz stok, eşzamanlı güncelleme |
| `BusinessRuleViolation` | 409 | Geçersiz domain geçişi veya sepet durumu |
| `ValidationError` | 422 | Value object bir değeri reddetti |
| `RequestValidationError` | 422 | Pydantic yükü reddetti |
| `IntegrityError` | 409 | Veritabanı kısıtı bir yarışı kazandı |
| `IdempotencyConflictError` | 409 | Aynı anahtar, farklı yöntem/yol/gövde |
| `SagaPaused` | 503 | Commit edilmiş bir adım yapılandırılmış duraklama noktasına ulaştı |
| ret | 402 | Checkout `CheckoutResult(declined=True)` döndürdü |

### Eşlemenin arkasındaki tasarım kararları

- **Ret bir istisna değil, bir değerdir.** İstisna fırlatmak, commit edilmiş başarısız siparişi, ödemeyi
  ve telafiyi geri alırdı. Saga `CheckoutResult(declined=True, reason=...)` döner, router commit yapar ve
  ardından değeri 402'ye çevirir.
- **Duraklama 500 değil 503'tür.** 500, yeniden tahsilata yol açabilecek kör bir yeniden denemeye davet
  eder; `saga_paused` iş akışının sağlam ama bitmemiş olduğunu `saga_id`, adım ve kurtarma komutuyla söyler.
- **5xx idempotency için asla saklanmaz.** `if response.status_code >= 500: return response` anahtarı
  kullanılmamış bırakır, böylece yeniden deneme bir hatayı sonsuza kadar oynatmak yerine gerçekten çalışır.
- **Middleware hataları kendini eşler.** `IdempotencyConflictError` FastAPI handler'larının dışında
  fırlatılır; `_conflict_response()` aynı zarfı doğrudan oluşturur ve sınıf bilinçli olarak `AppError`'dan
  türemez.
- **PATCH, `UNSET` işaretini kullanır.** Şemalar `model_fields_set`'i inceler; yalnızca gönderilen alanlar
  servise ulaşır, boş PATCH 422 döner.

### Hata testleri neyi sabitliyor?

- yinelenen e-posta -> `reason=email_already_exists` ile 409;
- eksik kaynaklar -> 404;
- yetersiz stok -> mevcut miktarla 409;
- geçersiz durum geçişi -> izin verilen durumlarla 409;
- ödeme reddi -> sipariş id'si ve `card_declined` ile 402;
- yeniden kullanılan idempotency anahtarı -> `details` içinde anahtarla 409;
- bilinmeyen yollar ve yöntemler -> aynı `{"error": ...}` şekli.

---

## 16. Test Stratejisi

### Dört yeni hata modu, dört yeni katman gerektirir

```mermaid
flowchart TB
    L1["Domain ve modül birimleri<br/>önceki aşamalardan kopyalandı"]
    L2["API eşlik testleri<br/>19 işlem, hata zarfı, OpenAPI başlığı"]
    L3["Outbox testleri<br/>yayınlama, yeniden deneme, zehirli satır, tüketici ayıklaması"]
    L4["Saga testleri<br/>adımlar, ret, duraklama, kurtarma, telafi"]
    L5["Middleware testleri<br/>önbellek HIT/MISS, geçersizleştirme, idempotent tekrar"]
    L6["Mimari korumalar<br/>içe aktarmalar, commit'ler, metadata, tablo adları"]
    L1 --> L2 --> L3 --> L4 --> L5 --> L6
```

### Sayılar

| Ölçüm | Değer |
|---|---|
| Test fonksiyonları / toplanan testler | 189 |
| Test dosyaları (yardımcılar dahil) | 29 |
| Test satırları (boş olmayan) | 2.825 |
| Uygulama Python dosyaları | 90 |
| Uygulama satırları (boş olmayan) | 5.625 |
| Genel API işlemleri | 19 |
| Beklenen sonuç | `189 passed, 1 warning` |

Bu tek uyarı, Starlette'in `TestClient` ile `httpx` kullanımına ilişkin kullanımdan kaldırma
uyarısıdır (`httpx2` önerilir). Zararsızdır ve diğer aşamalarda da görünür.

### Test dosyaları

**Aşama 8'de yeni**

- `tests/test_outbox.py` - yayınlama ve işaretleme, başarısız yayınmanın yeniden denenmesi, zehirli
  satırın grubu engellememesi, yeniden teslimatın tek bildirim ve tek işlenmiş olay işareti oluşturması,
  olay JSON'u gidiş-dönüşü.
- `tests/test_cache.py` - ilk GET'te MISS, sonra HIT; değişikliğin ürün ve sepet GET'lerini geçersiz
  kılması; devre dışı önbelleğin ne kaydettiği ne de sunduğu; `NullCache`; TTL sona ermesi; geçersizleştirme
  önekleri.
- `tests/test_idempotency.py` - aynı anahtar/gövde tekrarı, aynı anahtar/farklı gövde 409, reddedilen
  checkout'ın ikinci tahsilat olmadan tekrar oynatılması, GET'lerin hiçbir zaman idempotency kaydı
  oluşturmaması.
- `tests/test_saga.py` - her adımın kaydedilmesi, yükte kart bulunmaması, ret telafisi, tahsilattan
  sonra duraklatmanın yeniden ücret almadan sürdürülmesi, kurtarma idempotencesi, gateway istisnasında
  stoğun geri gelmesi, ayrıca bir HTTP düzeyi testi: `SAGA_PAUSE_AFTER=CHARGE_PAYMENT`,
  `code=saga_paused` ile 503 döner, saga satırı `PAUSED` olur ve `application.recover_sagas()` (yani
  `python -m app.recover`'ın kullandığı yol) siparişi onaylar.
- `tests/test_architecture.py` - Aşama 5'in tüm modül korumaları artık Aşama 8'in altyapı ekleme
  noktaları.

**Önceki aşamalardan kopyalanan**

- `tests/api/` - değişmemiş genel sözleşme seti; on dokuz işlem ve belgelenmiş 402 yanıtıyla
  `test_openapi_contract.py` dahil;
- `tests/domain/` - saf para, e-posta, sepet, ürün ve sipariş kuralları;
- `tests/modules/` - müşteri, katalog, bildirim ve sipariş servis davranışları;
- `tests/test_messaging.py` - olay sözlüğü, bellek içi broker ve bildirim tüketici akışı;
- `tests/conftest.py`, `tests/fakes.py`, `tests/helpers.py` - fixture'lar ve paylaşılan HTTP yardımcıları.

### Fixture'lar

`tests/conftest.py` her test için `StaticPool` ile taze bir bellek içi SQLite engine oluşturur:

```python
@pytest.fixture()
def engine() -> Iterator[Engine]:
    test_engine = build_engine("sqlite://", poolclass=StaticPool)
    create_schema(test_engine)
    try:
        yield test_engine
    finally:
        drop_schema(test_engine)
        test_engine.dispose()
```

`application`, `FakeClock` ve `FakePaymentGateway`'i bağlar; `client`, uygulamayı
`init_database_on_startup=False` ile oluşturur, böylece testler asla `data/advanced.db`'ye, RabbitMQ'ya
veya Redis'e dokunmaz. Önbellek ve idempotency testleri gerçek `Application` bağlantısını kullanır:
`create_app` middleware'i kaydeder ve testler `application.cache`'i ve `idempotency_records` tablosunu
doğrudan inceler.

### Test setini çalıştırma

```powershell
cd 08-advanced-patterns
.\.venv\Scripts\python.exe -m pytest -q
```

Beklenen:

```text
189 passed, 1 warning in ~7s
```

### Bilinçli olarak test edilmeyenler

Gerçek bir broker veya Redis sunucusu (adaptörler portlar ve sahte nesneler üzerinden çalıştırılır),
servisler arası HTTP veya ağ bölünmeleri, dead-letter exchange'ler, idempotency kayıtlarının sona ermesi,
önbellek stampede koruması ve testlerin zaten kapsadığı koşullu SQL güncellemelerinin ötesinde yük veya
performans karşılaştırmaları.

---

## 17. Yerel Olarak Nasıl Çalıştırılır?

### Ön koşullar

- Python 3.12 veya üzeri;
- broker veya Redis sunucusu gerekmez - varsayılan olarak bellek adaptörleri kullanılır.

### Kurulum

```powershell
cd 08-advanced-patterns
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`pika` ve `redis`, `requirements.txt` içinde listelenir ancak tembel olarak içe aktarılır; yalnızca
kurulu olmaları harici bir servis başlatmaz.

### Test

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Beklenen: `189 passed, 1 warning`.

### API'yi başlatma

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

`data/` dizini `.gitkeep` ile depoda tutulur; uygulama ilk başlangıçta içinde `data/advanced.db`'yi
oluşturur. On dokuz işlemi ve değiştirici işlemlerdeki isteğe bağlı `Idempotency-Key` parametresini
görmek için `http://localhost:8000/docs` adresini açın.

### Yapılandırma

Varsayılanları geçersiz kılmak için `.env.example` dosyasını `.env`'ye kopyalayın:

```dotenv
DATABASE_URL=sqlite:///./data/advanced.db
BROKER_BACKEND=memory                 # rabbitmq needs a broker you provide
CACHE_BACKEND=memory                  # redis needs a server you provide
CACHE_ENABLED=true
CACHE_TTL_SECONDS=30
OUTBOX_RELAY_MODE=sync                # worker leaves rows for app.relay
OUTBOX_BATCH_SIZE=50
SAGA_PAUSE_AFTER=                     # e.g. CHARGE_PAYMENT to simulate a crash
```

Normal çalıştırmalarda `SAGA_PAUSE_AFTER`'ı boş bırakın; o adımdan sonra bir çökmeyi simüle etmek için
`CHARGE_PAYMENT`'a ayarlayın.

### İlk beş dakikanız

```bash
curl -s localhost:8000/health
curl -s -X POST localhost:8000/api/v1/customers -H 'Content-Type: application/json' -H 'Idempotency-Key: create-ada' -d '{"name":"Ada Lovelace","email":"ada@example.com"}'
curl -s -X POST localhost:8000/api/v1/products -H 'Content-Type: application/json' -d '{"name":"Mouse","price":"19.99","stock_quantity":5}'
curl -s -X POST localhost:8000/api/v1/customers/1/cart/items -H 'Content-Type: application/json' -d '{"product_id":1,"quantity":1}'
curl -s -i localhost:8000/api/v1/customers/1/cart
curl -s -X POST localhost:8000/api/v1/customers/1/orders -H 'Content-Type: application/json' -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'
curl -s localhost:8000/api/v1/customers/1/notifications
```

Tabloları herhangi bir SQLite tarayıcısıyla inceleyin veya `sqlite3` CLI mevcutsa PowerShell'den:

```powershell
sqlite3 data\advanced.db "SELECT event_id,event_type,status,attempts FROM outbox_messages;"
sqlite3 data\advanced.db "SELECT saga_id,status,current_step FROM saga_instances;"
```

### Komut satırı araçları

```powershell
# worker modunda veya bir çökmede kalan bekleyen outbox satırlarını yayınla
.\.venv\Scripts\python.exe -m app.relay

# Sonlandırılmamış checkout sagalarını sürdür veya telafi et
.\.venv\Scripts\python.exe -m app.recover

# Yalnızca BROKER_BACKEND=rabbitmq ve sizin sağladığınız bir broker ile
.\.venv\Scripts\python.exe -m app.worker
```

`python -m app.relay`, yayınlanan ve hâlâ bekleyen satır sayılarını yazdırır. `python -m app.recover`,
kaç sagayı değiştirdiğini yazdırır. İkisi de eksik bir şemayı önce oluşturur, böylece API hiç başlatılmamış
ken de çalışırlar.

24. bölüm yukarıda anlatılan her anahtar için somut deneyler listeler.

### Sorun giderme

| Belirti | Olası neden |
|---|---|
| `data/advanced.db` oluşturulmadı | Göreli SQLite yolları aşama dizininden çözülür; uvicorn'u orada başlatın ve `data/` dizininin mevcut olduğundan emin olun. |
| Bildirimler hiç görünmüyor | Relay modu `worker`; `python -m app.relay` çalıştırın. |
| Tabloda yinelenen bildirim | Tüketicinin `processed_events` işaretini aynı transaction içinde yazdığını kontrol edin. |
| `503 saga_paused` | Beklenen çökme simülasyonu; `python -m app.recover` çalıştırın. |
| `409 idempotency_conflict` | Anahtar daha önce farklı bir yöntem, yol veya gövde için kullanılmış. |
| `X-Cache` başlığı yok | Önbellek devre dışı, API dışı yol, GET dışı yöntem veya 200 dışı bir yanıt. |
| `python -m app.worker` hemen çıkıyor | `BROKER_BACKEND`, `rabbitmq` değil; bellek tüketicisi API'nin içinde. |

---

## 18. Yaygın Hatalar

1. **Outbox satırını yazmadan önce commit etmek.** `session.commit()` ve ardından `outbox.add()` çağrısı
   çift yazma hatasını yeniden yaratır. Repository hiçbir zaman commit etmez; `AppScope.commit()` sıraya
   sahiptir ve bir test bunu kontrol eder.
2. **Outbox'ın tam bir kez teslimat sağladığını varsaymak.** En az bir kez teslimat sağlar. Relay yayınlayıp
   satırı işaretlemeden önce çökebilir, bu yüzden tüketici tekrarı ayıklamalıdır; `processed_events`
   işareti isteğe bağlı değildir.
3. **Bildirimi ve işlenmiş işaretini ayrı transaction'larda yazmak.** İkisi arasında bir çökme e-postayı
   yineler veya işareti kaybeder. İki yazma da tek bir tüketici transaction'ına aittir.
4. **Kart numarasını "kurtarma kolaylığı için" saklamak.** Güvenlik yükümdür ve gereksizdir: saga gateway
   referansını saklar. Bir test kart dizgesinin yükte olmadığını doğrular.
5. **Saga kurtarmasında yeniden ücret almak.** Kurtarma commit edilmiş `CHARGE_PAYMENT` adımını okur;
   başarılı tahsilat yoksa telafi eder. Asla uydurma bir ödeme oluşturmaz.
6. **`SagaPaused`'ı yeniden denenecek bir hata saymak.** Adım zaten commit edilmiştir; yeniden denemek stoğu
   tekrar ayırır. Kurtarma komutuyla 503 döner ve mevcut saga sürdürülür.
7. **Olay toplayıcıyı boşaltmayı unutmak.** Saga adımı ile son kapsam commit'i aynı kancayı paylaşır.
   `drain()` olmadan sonraki commit yinelenen satır yazar ve benzersizlik kısıtı başarıyı 500'e çevirir.
8. **5xx idempotency yanıtlarını saklamak.** Geçici kesinti kalıcı tekrar oynatılan hata olur. Yalnızca
   500'den küçük yanıtlar kalıcı sonuçlardır.
9. **Anahtarı tek parmak izi olarak kullanmak.** Anahtarları istemci seçer; yöntem, yol ve gövde olmadan
   tek token alakasız isteği oynatabilir.
10. **Sağlığı, dokümanları veya 200 dışı GET'leri önbelleğe almak.** Yalnızca 200 yanıtlı
    `GET /api/v1/...` önbelleğe alınır.
11. **Başarısız değişikliklerde geçersizleştirme yapmak.** Geri alınan değişiklik hiçbir şeyi değiştirmez;
    5xx'te atmak iyi önbellek okumalarını yok eder.
12. **Testlerde Redis'e veya RabbitMQ'ya bağımlı olmak.** İsteğe bağlıdırlar; tembel içe aktarma ve bellek
    varsayılanları testleri çevrimdışı tutar.
13. **Altyapı tablolarına yabancı anahtar eklemek.** Outbox, işaret, saga ve idempotency satırları bağımsız
    tekrar oynatılır ve temizlenir; yabancı anahtarlar ömürlerini iş satırlarına bağlardı.
14. **Saga'yı bir modüle eklemek.** Yalnızca `SagaOrdering` ve kompozisyon bilir; API `SagaPaused`'ı yalnızca
    hata çeviricisinde adlandırır.

---

## 19. Avantajlar

- **Gerçekler broker kesintilerinde hayatta kalır.** Commit edilmiş outbox satırı sorgulanabilir; relay her
  kesintiden sonra yeniden dener, çökme bildirimi sessizce kaybetmez.
- **Checkout ilerlemesi süreç ölümünde hayatta kalır.** Saga satırı ayrılan her birimi, oluşturulan siparişi
  ve gateway yanıtını kaydeder; kurtarma deterministik ve idempotenttir.
- **Hata modları açıktır.** Retler, duraklamalar, telafi, zehirli satırlar ve anahtar çakışmalarının adı,
  testi ve operatörün yığın izi olmadan okuyabileceği HTTP yanıtı vardır.
- **Yeniden denemeler istemciler için güvenlidir.** İsteğe bağlı başlık değiştirici işlemi tekrar
  oynatılabilir kılar; 402 durumu reddedilen bir checkout'ın bile ikinci tahsilat olmadan denenebildiğini
  kanıtlar.
- **İkinci model olmadan okumalar ucuzlar.** Cache-aside tekrarlanan sorguları önlerken veritabanı otoriter
  ve API değişmemiş kalır; projeksiyon veya yeniden inşa gerekmez.
- **Harici sistemler isteğe bağlı kalır.** Bellek varsayılanları çalıştırmayı ve testleri çevrimdışı tutar;
  RabbitMQ veya Redis geçişi yapılandırma ve adaptör değişikliğidir, yeniden yazma değil.
- **Sınırlar uygulanabilir kalır.** Mimari testleri içe aktarmaları, transaction sırasını, tablo adlarını ve
  yabancı anahtarları kontrol eder; kazara bağlaşımlar derlemeyi başarısız kılar.

---

## 20. Dezavantajlar

- **Daha fazla tablo ve kod.** Doksan uygulama dosyası aynı on dokuz işlemi gerçekleştirir; dört altyapı
  tablosu ve birkaç adaptör anlaşılmalı ve işletilmelidir.
- **En az bir kez, tam bir kez değildir.** Her tüketicinin idempotent olması gerekir; yinelenen teslimat
  olağanüstü değil, normaldir.
- **Saga mantığı inceliklidir.** Telafi sırası, kısmi ayırmalar ve kurtarma dallarının yanlış yapılması
  kolaydır; kod tek transaction'dan uzundur.
- **Tek veritabanı daha basit olabilirdi.** Checkout tek ACID transaction ile atomik olurdu; saga, gerçek
  dağıtık sistemlerin ihtiyaç duyduğu şekli öğretmek için bilinçli olarak kullanılır.
- **Idempotency depolama sorumluluğu yaratır.** Anahtarların ömür kuralları ve istemci disiplini gerekir;
  sona erme olmadan tablo sonsuza kadar büyür.
- **Önbellek geçersizleştirme kalıcı vergidir.** Her yeni değiştirici işlem etkilenen GET aileleri açısından
  gözden geçirilmelidir; geniş önekler kaçırma israf eder, dar önekler bayat veri sunar.
- **İşlemler hâlâ elle yapılır.** Relay ve kurtarma elle çağrılır; üretimde zamanlama, izleme ve dead-letter
  yönetimi gerekir.
- **Gerçek ölçekleme gösterisi yok.** Tek süreç ve tek dosya bağımsız ölçeklemeyi kanıtlamaz; eklem
  noktaları gerçektir, dağıtım egzersizi değildir.

---

## 21. Bu Mimari Ne Zaman Kullanılmalı?

- **Bir olay kaybolmamalıysa** - commit sonrası broker kesintisinde veya çökmede bir iş gerçeği hayatta
  kalmalıysa outbox kullanın.
- **İş akışı sınırları aşıyorsa** - katılımcılar tek transaction paylaşamıyorsa (başka servis, ödeme
  gateway'i veya ayrı veritabanı) saga kullanın.
- **İstemciler değiştirici işlemleri yeniden deniyorsa** - checkout ve ödeme uç noktalarında istek
  idempotency'si kullanın, özellikle yeniden deneme para hareket ettirebiliyorsa.
- **Okumalar baskınsa ve pahalıysa** - aynı GET'ler tekrarlanıyorsa ve sınırlı bayatlık kabul edilebilirse
  cache-aside kullanın.
- **Hatalar açıklanabilir olmalıysa** - dayanıklı satırlar "bir şeyler ters gitti" ifadesini "bu saga şu
  adımda durakladı" ifadesine çevirir.

Somut kontrol listesi: veriyi ve olayı atomik kılan transaction'ı adlandırabilir misiniz? Her tüketici
idempotent mi? Saga, özgün istek olmadan kurtarmaya yetecek gerçeği saklıyor mu? Hangi değiştirici işlemler
anahtarlanıyor ve ne kadar süre tutuluyor? Her değiştirici işlem hangi GET ailelerini geçersizleştiriyor?
CLI'ları kim çalıştırıyor ve ne zaman çalıştıracaklarını nasıl biliyorlar? Testler yalnızca mutlu yolu
değil, hata yollarını da doğruluyor mu?

---

## 22. Bu Mimari Ne Zaman KULLANILMAMALI?

- **Tek yerel transaction yeterliyse** - tüm iş tek veritabanına sığıyorsa ve harici yan etki yoksa saga
  güvenlik eklemeden kod ekler.
- **Hacim çok küçükse** - bir avuç kullanıcı ve ucuz sorgular idempotency depolamasını veya önbelleği
  haklı çıkarmaz.
- **Ekip mekanizmayı işletemiyorsa** - relay'ler, kurtarma ve zehirli satırlar izleme ve runbook ister;
  sahipsiz altyapı olay kaynağı olur.
- **Güçlü okuma-sonrası-yazma zorunluysa** - cache-aside bayatlık penceresi bırakır; önbelleği atlayın veya
  read-your-writes işleme ekleyin.
- **Domain günlük olarak değişiyorsa** - saga adımları ve geçersizleştirme kuralları her iş değişikliğini
  takip etmelidir.
- **Mesaj bus'ının modelleme sorununu çözmesini istiyorsanız** - outbox teslimatı güvenilir kılar; hangi
  olayların var olacağına veya bir gerçeğin kime ait olduğuna karar vermez.

> Bu desenler bedava yükseltmeler değildir. Her biri, belirli bir hatanın dayanıklı durum ve operasyonel
> işi haklı çıkaracak kadar pahalı olduğuna dair bir bahistir. Aşama 8 bu tür dört bahsi açıkça yapar ve
> hata modlarını testlerde görünür kılar.

---

## 23. Önceki Uygulamalarla Karşılaştırma

### Aynı sistem, sekiz kez

| # | Aşama | Dağıtılabilir | Veritabanı | Test | Ana ders |
|---:|---|---:|---:|---:|---|
| 1 | Katmanlı | 1 | 1 | 87 | Teknik katmanlar |
| 2 | Clean | 1 | 1 | 118 | Bağımlılık tersine çevirme |
| 3 | Hexagonal | 1 | 1 | 161 | Portlar ve adaptörler |
| 4 | Modüler monolit | 1 | 1 | 138 | Uygulanan modül sözleşmeleri |
| 5 | Olay odaklı | 1 + worker | 1 | 159 | Asenkron bildirim |
| 6 | Mikroservisler | 6 | 5 | 111 | Bağımsız dağıtılabilirler |
| 7 | CQRS | 1 | 2 | 130 | Ayrı okuma ve yazma modelleri |
| 8 | İleri Desenler | 1 + isteğe bağlı CLI'lar | 1 | 189 | Outbox, saga, idempotency, önbellekleme |

Test sayıları sıralama değildir. Kapsamın nasıl dağıldığını gösterir, kaliteyi değil.

### Ölçülen boyut

| Ölçüm | Aşama 7 CQRS | Aşama 8 İleri Desenler |
|---|---:|---:|
| Uygulama `.py` dosyaları | 51 | 90 |
| Uygulama satırları (boş olmayan) | 3.619 | 5.625 |
| Test `.py` dosyaları | 25 | 29 |
| Test satırları (boş olmayan) | 1.846 | 2.825 |
| Testler (toplanan) | 130 | 189 |
| Veritabanları | 2 | 1 |
| Dağıtılabilirler | 1 | 1 + üç CLI |

Aşama 8 tek veritabanına döner ancak dört altyapı ekleme noktası ekler. Ek satırlar çoğunlukla
orkestratör, middleware, adaptörler ve hata yollarını kanıtlayan testlerdir.

### Aşama 5'e karşı Aşama 8: yayınlama

| Yön | Aşama 5 doğrudan yayınlama | Aşama 8 outbox |
|---|---|---|
| Olay depolama | Commit'den sonra boşaltılan bellek içi toplayıcı | Aynı transaction içinde `outbox_messages` satırı |
| Commit sonrası broker arızası | Bildirim kaybolur | Satır `PENDING` kalır, relay yeniden dener |
| Teslimat garantisi | En iyi çaba | En az bir kez |
| Yinelenen teslimat | Ele alınmaz | `processed_events` işaretleri |
| Gözlem | Günlük satırı | Sorgulanabilir `status`, `attempts`, `last_error` |

Aşama 5 boşluğu dürüstçe ortaya koymuştu; Aşama 8 sessiz kaybı yeniden denenebilir teslimatla değiştirir.

### İş akışı ve okumalar, Aşama 6 ve 7'ye karşı

Aşama 6, dayanıklı bir günlük olmadan HTTP orkestrasyonu ve telafiler kullanmıştı; tahsilat ile yerel
commit arasındaki bir çökme, siparişi olmayan bir tahsilat bırakabilirdi. Aşama 8 telafi sözlüğünü korur,
her adımı `saga_instances` içinde kalıcı kılar, bir duraklama noktası sunar ve yeniden ücret almadan
kurtarır. Aşama 7 okuma ve yazmayı iki veritabanındaki iki modele bölmüştü; Aşama 8 tek modeli bir
önbelleğin arkasında tutar. CQRS okuma satırı yeniden inşa yordamı olan türetilmiş veridir, önbelleğe
alınmış yanıt ise TTL'li bir bayt kopyasıdır. İkisi de bayatlığı kabul eder, ancak farklı sorunları
çözer: sorgu şekli ile sorgu maliyeti.

### Idempotency, anahtarsız yeniden denemeye karşı

| Soru | Düz yeniden deneme | `Idempotency-Key` ile |
|---|---|---|
| Yinelenen müşteri oluşabilir mi? | Evet | Hayır, ilk yanıt tekrar oynatılır |
| Reddedilen checkout yeniden denendi | Kart değiştirilirse yeniden tahsilat yapılır | 402 tekrar oynatılır, ikinci tahsilat yok |
| İstemci başarı ile kayıp yanıtı ayırt edebilir mi? | Hayır | Evet, saklanan yanıt cevaptır |
| Maliyet | Yok | Anahtarlı her değiştirici işlem için bir satır |

### Teslimat garantilerinin karşılaştırması

| Aşama | Garanti | Hata modu |
|---|---|---|
| 5 | Pratikte en fazla bir kez | Commit sonrası olay kaybı |
| 6 | HTTP üzerinde en iyi çaba | Dayanıklı iş akışı durumu yok |
| 7 | Commit sonrası projeksiyon | Bayat okuma, 503, yeniden inşa gerekir |
| 8 | Tekrar ayıklamayla en az bir kez | Yinelenen teslimat, zehirli satırlar, bayat önbellek |

### Ne iyileşti, ne zorlaştı

İyileşenler: broker kesintisi artık bir olayı kaybetmiyor; checkout duraklatılıp dayanıklı gerçeklerden
sürdürülebiliyor; yinelenen değiştirici işlemler tekrar oynatılıyor; sıcak GET'ler görünür bir `X-Cache`
başlığıyla sunuluyor; durum `/health` ve CLI'lar üzerinden incelenebiliyor. Zorlaşanlar: dört yeni tablo
ve iki isteğe bağlı bağımlılık; bakımı gereken telafi ve kurtarma kodu; istemcilerin ve operatörlerin
yönetmesi gereken anahtarlar; her yeni değiştirici işlem için geçersizleştirme kuralları.

### Dürüst sonuç

Aşama 8 mutlu yolu daha hızlı veya daha kısa yapmaz. Bir dizi kötü günü kurtarılabilir kılar. Genel API
bilinçli olarak aynı kaldı: mimarileri adil karşılaştırmanın tek yolu sözleşmeyi sabit tutup arkasında
olanı değiştirmektir.

---

## 24. İleri Seviye Öğrenme Egzersizleri

1. **Relay modunu değiştirin.** `OUTBOX_RELAY_MODE=worker` ayarlayın, yeniden başlatın, checkout yapın,
   `outbox_messages`'ı inceleyin, ardından `python -m app.relay` çalıştırın. `sync` ile tekrarlayın ve
   bildirimin ne zaman görünür olduğunu karşılaştırın.
2. **Zehirli bir outbox satırı ekleyin.** `payload_json="{not valid json"` değeriyle bir `outbox_messages`
   satırı ekleyin, relay'i çalıştırın ve ondan sonraki geçerli satırın hâlâ yayınlandığını, zehirli
   satırın ise bir denemeyle `PENDING` kaldığını doğrulayın. `tests/test_outbox.py` bunu zaten yapar.
3. **Gerçek bir checkout'ı duraklatın.** `SAGA_PAUSE_AFTER=CHARGE_PAYMENT` ayarlayın, bir sepet oluşturun,
   checkout yapın ve 503'teki `saga_id`'yi not edin. `python -m app.recover` çalıştırın, ardından
   `GET /orders/{id}` yapın ve tek bir tahsilat olduğunu doğrulayın.
4. **Tahsilattan önce duraklatın.** `SAGA_PAUSE_AFTER=CREATE_ORDER` ayarlayın, kurtarın ve uydurma bir
   ödeme oluşturulmadığını doğrulayın: saga `COMPENSATED` olur ve stok geri gelir.
5. **İki kez kurtarın.** Başarılı bir kurtarmadan sonra `python -m app.recover`'ı yeniden çalıştırın.
   Sıfır değişiklik bildirmeli ve `updated_at`'i değiştirmemelidir.
6. **Önbelleği devre dışı bırakın.** `CACHE_ENABLED=false` ayarlayın, bir GET'i iki kez tekrarlayın ve
   `X-Cache` başlığı ile önbellek kaydı olmadığını doğrulayın. Geri açın ve önce MISS, sonra HIT gözlemleyin.
7. **Redis kullanın.** Sizin sağladığınız bir Redis sunucusuyla `CACHE_BACKEND=redis` ayarlayın, HIT/MISS
   deneyini tekrarlayın ve Redis'i durdurup isteklerin 500 yerine kaçırmaya dönüştüğünü doğrulayın.
8. **Bir idempotency anahtarını yeniden kullanın.** Aynı anahtarı farklı bir gövdeyle gönderin ve 409
   zarfını okuyun. Ardından özgün gövdeyi tekrar gönderin ve özgün yanıtın hâlâ oynatıldığını doğrulayın.
9. **Reddedilen bir checkout'ı tekrar oynatın.** `0002` kartı ve bir anahtarla checkout yapın, aynı isteği
   tekrarlayın ve `fake_gateway.charges` veya sağlayıcı günlüğünde tek bir çağrı olduğunu doğrulayın.
10. **Anahtarla bir 5xx deneyin.** Hata veren bir handler enjekte edin, hiçbir idempotency kaydı yazılmadığını
    gözlemleyin, sonra handler'ı düzeltip aynı anahtarla yeniden deneyin.
11. **Outbox'ı genişletin.** Üçüncü bir olay türü ekleyin, `EVENT_TYPES` içinde kaydedin ve relay'in bunu
    komut handler'larında hiçbir değişiklik olmadan yayınlayabildiğini kanıtlayın.
12. **Zehirli satırlar için dead-letter ekleyin.** Üç denemeden sonra başarısız satırı bir dead-letter
    tablosuna taşıyın ve ana relay'in onu sonsuza kadar yeniden denemesi gerekip gerekmediğine karar verin.
13. **Beşinci bir saga adımı ekleyin.** Onaydan sonra kendi commit'i ve telafi hikâyesi olan bir `SEND_EMAIL`
    adımı yerleştirin. Durum diyagramını ve testleri güncelleyin.
14. **Kurtarmayı otomatikleştirin.** Elle çalıştırılan CLI'yı, kurtarılabilir sagaları yoklayan küçük bir
    döngüyle değiştirin. İki worker'ın aynı satırı kurtarmasını neyin engellediğini açıklayın.
15. **Idempotency sona ermesi ekleyin.** `idempotency_records` için bir saklama süresi belirleyin ve bir
    istemci satır temizlendikten sonra bir anahtarı tekrar oynattığında ne olacağını tasarlayın.
16. **Bir geçersizleştirme önekini daraltın.** Geniş `GET|/api/v1/customers/` temizliğini, sahibine özel
    anahtarlarla değiştirin. Kaçınılmaz olarak oluşturacağınız bayat sepeti yakalayan testi yazın.
17. **Önbellek etkinliğini ölçün.** `InMemoryCache.stats`'ı enstrümanlayın, karışık bir GET/değiştirici
    iş yükü çalıştırın ve isabet oranını temizleme sayısına göre bildirin.
18. **Bir transaction için savunma yapın.** Bu sistem için Aşama 5'i öneren kısa bir tasarım notu yazın ve
    fikrinizi değiştirecek kanıtları - broker güvenilirliği, yeniden deneme oranı, iş akışı boyutu -
    adlandırın.

---

## Özet

Aşama 8 bir özellik eklemez. Hatanın hafızasını ekler.

```text
commit, sonra yayınla           ->  olay satırı veriyle birlikte commit edilir
yığın çerçevesinde iş akışı      ->  adım ve telafileri olan dayanıklı saga
POST'un kör yeniden denemesi     ->  parmak izli yanıt tekrarı
tüm işi tekrarlayan GET          ->  HIT/MISS ve geçersizleştirme ile cache-aside
süreç ölümü bağlamı kaybeder    ->  python -m app.relay / python -m app.recover
```

Getirdiği şeyler:

```text
idempotent tüketicilerle en az bir kez teslimat
duraklatılabilen, incelenebilen ve sürdürülebilen checkout
isteğe bağlı anahtarla güvenle yeniden denenebilen değiştirici işlemler
genel sözleşmeyi değiştirmeden ucuza sunulan önbellekli GET'ler
hem mutlu yolları hem hata yollarını kapsayan 189 çevrimdışı test
```

Fatura da görünür:

```text
dört altyapı tablosu ve iki isteğe bağlı harici sistem
her yeni adımı takip etmesi gereken telafi kodu
her yeni değiştirici işlemi takip etmesi gereken önbellek geçersizleştirmesi
operasyonel sahiplik gerektiren anahtarlar ve relay satırları
```

> İleri desenler, çalışan bir sistemin süsleri değildir. Bunlar yalnızca bir şeyler ters gittiğinde
> sorulan soruların yanıtlarıdır: olay nerede, iş akışı nerede durdu, bu istek zaten çalıştı mı ve bu
> yanıt işi yeniden yapmadan sunulabilir mi? Aşama 8, "API ne yapar?" sorusunu her önceki aşamayla
> aynı tutar ve yalnızca baskı altındaki yanıtların kalitesini değiştirir.

---

## Buradan Başlayın

⬅️ [Aşama 7 - CQRS](../07-cqrs/README.tr.md)  •  [Laboratuvar Ana Sayfası](../README.tr.md)  •  [English](README.md)

**Sonraki:** yok - laboratuvarın son aşamasına ulaştınız.
