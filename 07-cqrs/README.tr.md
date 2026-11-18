# Aşama 7 - CQRS

> Aynı e-ticaret sipariş sistemi, yedinci kez uygulandı. Bu kez yazma modeli ile okuma modeli farklıdır ve
> fiziksel olarak ayrı iki SQLite veritabanında tutulur. Bir komut normalleştirilmiş yazma veritabanını
> değiştirir; bir projeksiyon yazmanın sonuçlarını denormalize okuma tablolarına kopyalar; bir sorgu ise
> asla bir yazma tablosu görmez. Genel HTTP API yine tam olarak on dokuz işlemdir.

```text
Mimari:       Tek dağıtılabilir birim ve iki veritabanı ile CQRS
Yazma deposu: sqlite:///./data/cqrs-write.db   (write_* tabloları)
Okuma deposu: sqlite:///./data/cqrs-read.db    (read_* tabloları)
Köprü:        app/projections.py - iki tarafı da içe aktaran tek modül
Tutarlılık:   Commit sonrası senkron projeksiyon; bayat okumalar gözlemlenebilir
Altyapı:      Python, FastAPI, SQLAlchemy, Pydantic ve SQLite dışında bir şey yok
Testler:      130 toplanan test (123 test fonksiyonu), tamamı çevrimdışı
```

Önceki aşama: [Aşama 6 - Mikroservisler](../06-microservices/README.tr.md)  
Sonraki aşama: [Aşama 8 - İleri Desenler](../08-advanced-patterns/README.tr.md)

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

Aşama 7'de değişen şey **özellik listesi değil**, model sayısıdır:

| Taraf | Sorumluluk | Depolama | Kod |
|---|---|---|---|
| Yazma | Değişmezleri uygula, stoğu ayır, ödeme al, gerçeği kaydet | `write_*` tabloları, normalleştirilmiş, yabancı anahtarlara izin verilir | `app/write/` |
| Okuma | GET isteklerini hazır şekillerle yanıtla | `read_*` tabloları, denormalize, ilişki yok | `app/read/` |
| Projeksiyon | Commit edilmiş yazma değişikliklerini okuma satırlarına çevir | Yalnızca okuma veritabanına yazar | `app/projections.py` |

Tek bir dağıtılabilir birim iki tarafı da sahiplenir. Bu önemlidir: bu aşama **model ayrımını**
izole eder, dağıtımı değil. Aşama 6 ağ sınırlarının bedelini zaten ödedi; Aşama 7 bilinçli olarak tek
süreç kalır, böylece tek yeni ödünleşim okuma/yazma ayrışmasıdır.

### İş yetenekleri, değişmeden

- `POST /api/v1/customers` - müşteri oluştur (ve bu aşamada hemen boş bir sepet);
- `PATCH /api/v1/customers/{id}` - ad, e-posta veya telefonu PATCH semantiğiyle değiştir;
- `POST/PATCH /api/v1/products...` - kataloğu ve stoğu yönet;
- sepet satırı ekleme/güncelleme/çıkarma;
- simüle gateway ile checkout (sonu `0002` ile biten kartlar reddedilir);
- iade ve stok geri verme ile sipariş iptali;
- `CONFIRMED -> SHIPPED -> DELIVERED` karşılama durum geçişleri;
- simüle e-postalar için bildirim okumaları.

### Bu aşamada yeni olan

1. **İki veritabanı, iki declarative base.** `WriteBase` ve `ReadBase` ayrı sınıflardır. Birinde
   `create_all()` çağırmak diğer tarafın tablolarından hiçbirini oluşturamaz.
2. **Komut ve sorgu nesneleri ayrıdır.** `CommandHandlers` ve `QueryHandlers` yalnızca
   `app/contracts.py` içindeki API'ye dönük DTO'ları paylaşır.
3. **Projeksiyon olayları.** Komutlar okuma tablolarına yazmak yerine
   `ProjectionEvent(aggregate, key)` kaydeder. Projeksiyoncu bunları yazma commit'inden sonra tüketir.
4. **Fan-out.** Bir ürün değişikliği, o ürünü içeren her sepeti yeniden projekte eder; çünkü okuma
   modelindeki sepet toplamları güncel fiyatı kullanır.
5. **Görünür tutarlılık penceresi.** `PROJECTIONS_ENABLED=false` yapın, bir şey yazın ve sorgu tarafı
   gerçekten göremez; `python -m app.rebuild` çalıştırana kadar.
6. **Çift yazma hatası.** Projeksiyoncu yazma commit'inden sonra başarısız olursa API
   `503 projection_error` döner. Yazma kalıcıdır, okuma modeli bayattır. Bu bilinçlidir ve test edilir.

### Kapsam sınırları

- tek süreç, tek HTTP katmanı, iki SQLite dosyası;
- broker yok, outbox tablosu yok, saga günlüğü yok, idempotency deposu yok;
- Redis yok, cache yok, Alembic yok, Docker yok, Kubernetes yok;
- diğer aşama dizinleriyle paylaşılan uygulama kodu yok;
- Aşamalar 1-6 ile aynı on dokuz işlem ve aynı hata zarfı.

---

## 2. Bu Mimari / Desen Hangi Problemi Çözer?

CRUD sistemi hem yazmak hem okumak için tek model kullanır. Bu, iki iş birbirini farklı yönlere çekmeye
başlayana kadar iyidir.

### Problem 1: yazma modeli ekranlar için değil, değişmezler için şekillenmiştir

Normalleştirilmiş yazma modelinde yabancı anahtarlar, benzersizlik kısıtları ve koşullu güncellemeler
vardır. Bir checkout sayfasına ise ürün adları, satır toplamları ve genel toplamı olan bir sepet gerekir.
Bunu yazma modelinden sunmak join'ler ve her istekte tekrar hesaplama demektir.

```python
# Yazma tarafı: bir komut için doğru, bir sayfa için hantal.
SELECT c.id, ci.quantity, p.name, p.price_cents
FROM write_carts c
JOIN write_cart_items ci ON ci.cart_id = c.id
JOIN write_products p ON p.id = ci.product_id
WHERE c.customer_id = ?
# ...ve sonra her satır toplamını Python'da yine hesapla.
```

Okuma modeli cevabı saklar:

```python
# Okuma tarafı: tek satır, tek JSON kolonu, tek toplam.
SELECT items_json, total_cents FROM read_cart_views WHERE customer_id = ?
```

### Problem 2: tek model iki erişim desenini optimize edemez

Yazmalar dar satırlardan, kısıtlardan ve işlemsel güncellemelerden fayda görür. Okumalar geniş satırlardan,
önceden hesaplanmış değerlerden, filtrelere göre ayarlanmış indekslerden ve join olmamasından fayda görür.
Tek bir tablo tasarımı, ikisi için de nadiren ideal olan bir uzlaşmadır.

### Problem 3: ölçekleme birbirine bağlıdır

Okumalar yazmalardan 100 kat fazlaysa, CRUD servisi okumaları karşılamak için yazma yolunu ölçekler.
CQRS ile okuma deposu, değişmez taşıyan yazma modeline dokunmadan değiştirilebilir, indekslenebilir veya
kopyalanabilir. Bu lab aslında bir şey ölçeklemez, ama eklem gerçektir: `Application.queries()` ve
`Application.commands()` farklı session factory'ler alır.

### Problem 4: bir "okuma" yanlışlıkla durumu değiştirir

Daha basit aşamalarda bazı GET'ler sepeti tembel tembel oluşturur. Bu pratiktir, ama okumanın yazma yan
etkisi olması demektir ve güvenli biçimde cache'lenemez veya tekrar oynatılamaz. Burada
`CreateCustomerCommand` sepeti hemen oluşturur, böylece `QueryHandlers.get_cart()` yalnızca okur.

### Problem 5: şema API'ye sızar

Kontrolcüler tabloları doğrudan sorguladığında her şema değişikliği bir API değişikliğine dönüşür. Bu
aşamada API, `app/contracts.py` içindeki DTO'ları serileştirir. Hem komut sonuçları hem sorgu sonuçları
aynı `CartRead`, `OrderRead` ve `ProductRead` şekillerini üretir; genel sözleşmenin aynı kalmasının
nedeni budur.

### Bu aşamanın önlemek için var olduğu anti-desen

> Komutun iki veritabanına da yazdığı ve sorgunun eline gelen herhangi bir tablodan okuduğu bir
> "CQRS" uygulaması. Bu iki tablodur, CQRS değildir. Sınırlar kodda ve testlerde zorlanmalıdır.

### CQRS somut olarak ne satın alır

- ekranlara göre, normalleşmeye değil, şekillenmiş okuma şekilleri;
- değişmezlerin yaşadığı tek bir yer;
- açık ve incelenebilir bir tutarlılık sınırı;
- kaynak gerçeğinden türetilmiş durumu yeniden inşa edebilme yetisi;
- ileride outbox, saga veya cache eklemek için doğal bir yer.

### CQRS somut olarak neye mal olur

- daha çok tip, daha çok dosya, daha çok test;
- bir tutarlılık penceresi ve ondan gelen hatalar;
- yazma modeli değiştiğinde doğru kalması gereken projeksiyon kodu;
- operasyonel bir kurtarma prosedürü (`python -m app.rebuild`);
- iki depo arasında ücretsiz bir transaction'ın olmaması.

---

## 3. Mimari Nedir?

```mermaid
flowchart LR
    Client["HTTP istemcisi"] --> API["FastAPI katmanı"]
    API -->|POST PATCH DELETE| CS["CommandScope"]
    API -->|GET| QS["QueryScope"]
    CS --> CH["CommandHandlers"]
    CH --> WM[("Yazma DB<br/>write_* tabloları")]
    CH -->|ProjectionEvent listesi| PR["Projector"]
    WM -->|değişen aggregate'leri yeniden yükle| PR
    PR --> RM[("Okuma DB<br/>read_* tabloları")]
    QS --> QH["QueryHandlers"]
    QH --> RM
    API -.->|DTO'lar| Client
```

### Tek cümlede iş akışı

Bir komut yazma veritabanını tek bir transaction içinde değiştirir, hangi aggregate'lerin değiştiğini
kaydeder, commit eder; ardından projeksiyoncu ilgili okuma görünümlerini yeniden yazar. Tüm GET istekleri
yalnızca bu görünümleri okur.

### Kurallar

1. `app/write/` asla `app/read/` içe aktarmaz.
2. `app/read/` asla `app/write/` içe aktarmaz.
3. `app/projections.py`, yazma ve okuma modellerini birleştiren tek üretim modülüdür.
4. Bir komut handler'ı commit etmez; `CommandScope.commit_and_project()` yazma transaction'ını sahiplenir.
5. Bir sorgu handler'ı asla commit etmez ve asla yazma session'ı açmaz.
6. API katmanı ORM satırlarını değil, DTO'ları serileştirir.
7. Her projeksiyon yalnızca yazma modelinden türetilebilir olmalıdır; yeniden inşayı mümkün kılan şey budur.

### Her parça neyi bilir

| Parça | Bildiği | Bilmediği |
|---|---|---|
| `CommandHandlers` | Yazma entity'leri, repository'ler, olaylar, ödeme portu | Okuma tabloları, HTTP, sorgu handler'ları |
| `QueryHandlers` | Okuma tabloları, DTO'lar | Yazma entity'leri, komutlar, HTTP |
| `Projector` | Hem yazma modelleri hem okuma tabloları | HTTP, FastAPI, iş kuralları |
| `CommandScope` | Transaction sınırı, projeksiyoncu, özellik bayrağı | HTTP durum kodları |
| Router'lar | DTO'lar, scope'lar | Tablolar, repository'ler, session'lar |

### Bilinçli basitleştirmeler

- Projeksiyoncu isteğin içinde senkron çalışır. Arka plan worker'ı veya günlük kuyruğu olabilir; satır
  içinde tutmak dersi tek bir stack trace'te gözlemlenebilir kılar.
- Projeksiyon olayları kalıcı outbox değil, bellek içi değerlerdir. Commit ile projeksiyon arasında süreç
  çökerse okuma modeli bayat kalır ve test seti bunu açıkça gösterir.
- Okuma deposu Elasticsearch veya materialized-view servisi değil SQLite'tır. Ders sınırın şeklidir,
  ürün değil.
- Yeniden inşa okuma şemasını silip yeniden oluşturur. Bu bir lab için kabul edilebilir; üretimde gölge
  görünüm ve takas kullanılırdı.

### WHY / WHAT / HOW / WHEN

| Soru | Cevap |
|---|---|
| **Neden (Why)** | Tek model, ödün vermeden hem değişmez-kusursuz hem ekran-şeklinde olamaz. |
| **Ne (What)** | İki model, iki depo, bir projeksiyoncu, tek bir paylaşılan DTO sözlüğü. |
| **Nasıl (How)** | Komutlar aggregate anahtarlarını kaydeder; commit sonrası projeksiyoncu bu aggregate'leri yeniden yükler ve okuma satırlarını yazar. |
| **Ne zaman (When)** | Okuma ağırlıklı sistemler, karmaşık listeleme/pano sorguları, bağımsız okuma ölçekleme veya okuma modelinin başka tüketiciler için yeniden inşa edilmesi gerektiğinde. |

---

## 4. Mimari Diyagramı

### Dağıtım görünümü

```mermaid
flowchart TB
    subgraph Process["Tek Python süreci - 07-cqrs"]
        HTTP["FastAPI /api/v1 + /health"]
        W["app/write/<br/>domain, repositories, commands, events"]
        P["app/projections.py<br/>köprü"]
        R["app/read/<br/>models, queries"]
        K["app/shared/<br/>money, errors, clock, pagination"]
        HTTP --> W
        HTTP --> R
        W --> P
        P --> R
        K --- W
        K --- R
        K --- HTTP
    end
    WDB[("cqrs-write.db<br/>normalleştirilmiş")]
    RDB[("cqrs-read.db<br/>denormalize")]
    W --> WDB
    P --> WDB
    P --> RDB
    R --> RDB
```

### Yazma isteği sırası

```mermaid
sequenceDiagram
    participant C as İstemci
    participant Route as Router
    participant Scope as CommandScope
    participant Cmd as CommandHandlers
    participant W as Yazma DB
    participant P as Projector
    participant R as Okuma DB

    C->>Route: POST /customers
    Route->>Scope: get_commands()
    Route->>Cmd: create_customer(...)
    Cmd->>W: INSERT customer + cart, flush
    Cmd-->>Route: CustomerView + kaydedilen olaylar
    Route->>Scope: commit_and_project()
    Scope->>W: COMMIT
    Scope->>P: apply(events)
    P->>W: değişen aggregate'leri yeniden yükle
    P->>R: okuma satırlarını UPSERT et, COMMIT
    Route-->>C: 201 CustomerRead
```

### Okuma isteği sırası

```mermaid
sequenceDiagram
    participant C as İstemci
    participant Route as Router
    participant Scope as QueryScope
    participant Q as QueryHandlers
    participant R as Okuma DB

    C->>Route: GET /customers/1/cart
    Route->>Scope: get_queries()
    Route->>Q: get_cart(1)
    Q->>R: SELECT read_customers, read_cart_views
    R-->>Q: satırlar
    Q-->>Route: CartView
    Route-->>C: 200 CartRead
    Note over Q,R: Yazma session'ı açılmaz. Commit verilmez.
```

### Projeksiyon fan-out'u

```mermaid
flowchart LR
    PE["PRODUCT olayı<br/>ürün 7 fiyatı değişti"] --> PP["read_products satırını projekte et"]
    PE --> OW["write_carts tablosunu<br/>write_cart_items ile birleştirerek sorgula"]
    OW --> C1["CART olayı müşteri 1"]
    OW --> C2["CART olayı müşteri 4"]
    C1 --> PC1["read_cart_views toplamını yeniden hesapla"]
    C2 --> PC2["read_cart_views toplamını yeniden hesapla"]
```

### Tutarlılık zaman çizelgesi

```mermaid
sequenceDiagram
    participant W as Yazma DB
    participant P as Projector
    participant R as Okuma DB
    participant C as İstemci

    C->>W: komut commit edildi
    W-->>C: yazma kalıcı
    Note over C,R: Bu pencerede bir GET eski görünümü döndürebilir
    C->>R: GET (bayat)
    R-->>C: eski CartRead
    W->>P: olaylar uygulandı
    P->>R: okuma satırları güncellendi
    C->>R: GET (taze)
    R-->>C: yeni CartRead
```

### Yeniden inşa akışı

```mermaid
flowchart TD
    A["python -m app.rebuild"] --> B["build_application(settings)"]
    B --> C["drop_read_schema(read_engine)"]
    C --> D["create_read_schema(read_engine)"]
    D --> E["collect_rebuild_events(write_factory)"]
    E --> F["Projector.apply(tüm olaylar)"]
    F --> G["Okuma modeli yeniden yazma modeliyle eşleşir"]
```

### Köprü, görsel olarak

```mermaid
flowchart TD
    WC["write/domain.py"] --> CMD["write/commands.py"]
    WM["write/models.py"] --> REPO["write/repositories.py"]
    CMD --> REPO
    CMD --> EV["write/events.py"]
    EV --> PJ["projections.py"]
    REPO --> PJ
    PJ --> RM["read/models.py"]
    RM --> Q["read/queries.py"]
    Q --> API["api/routers/*"]
    CMD --> API
```

---

## 5. Klasör Yapısı

```text
07-cqrs/
├── app/
│   ├── __init__.py
│   ├── main.py                    # create_app(), router'lar, lifespan
│   ├── config.py                  # WRITE_DATABASE_URL, READ_DATABASE_URL, PROJECTIONS_ENABLED
│   ├── contracts.py               # iki tarafın paylaştığı enum'lar ve API DTO'ları
│   ├── composition.py             # build_application, CommandScope, QueryScope, Application
│   ├── schema.py                  # yazma ve okuma şemaları için ayrı create/drop
│   ├── projections.py             # KÖPRÜ: Projector, yeniden inşa yardımcıları
│   ├── rebuild.py                 # python -m app.rebuild
│   ├── shared/
│   │   ├── clock.py               # Clock portu
│   │   ├── database.py            # UTC timestamp tipi, engine fabrikası, dizin oluşturma
│   │   ├── errors.py              # AppError ailesi, ProjectionError dahil
│   │   ├── health.py              # HealthProbe portu
│   │   ├── money.py               # Money ve Email value object'leri
│   │   ├── pagination.py          # PageResult
│   │   └── updates.py             # PATCH için UNSET işareti
│   ├── adapters/
│   │   ├── clock.py               # SystemClock
│   │   ├── health.py              # iki database session factory'sini yoklar
│   │   └── payments.py            # deterministik simüle gateway
│   ├── write/
│   │   ├── database.py            # WriteBase + register_models()
│   │   ├── domain.py              # Customer, Product, Cart, Order, Payment, Notification
│   │   ├── models.py              # write_* SQLAlchemy tabloları
│   │   ├── repositories.py        # load/save/flush; asla commit etmez
│   │   ├── commands.py            # CommandHandlers: tüm mutasyonlar
│   │   ├── events.py              # Aggregate ve ProjectionEvent
│   │   ├── notifications.py       # saf e-posta üretimi
│   │   └── payments.py            # PaymentGateway portu ve PaymentResult
│   ├── read/
│   │   ├── database.py            # ReadBase + register_models()
│   │   ├── models.py              # read_* denormalize tablolar
│   │   └── queries.py             # QueryHandlers: tüm GET'ler
│   └── api/
│       ├── dependencies.py        # get_commands, get_queries, get_application
│       ├── errors.py              # hata zarfı ve handler'lar, 503 dahil
│       ├── routers/               # customers, products, carts, orders, notifications, health
│       └── schemas/               # Pydantic istek/yanıt modelleri
├── tests/
│   ├── conftest.py                # iki bellek içi engine, deterministik portlar
│   ├── fakes.py                   # FakeClock, FakePaymentGateway, hatalı projeksiyoncu
│   ├── helpers.py                 # önceki aşamalarla paylaşılan HTTP yardımcıları
│   ├── api/                       # genel sözleşse uyum testleri
│   ├── domain/                    # yazma tarafı domain birimleri
│   ├── write/                     # komut handler testleri
│   ├── read/                      # sorgu handler testleri
│   ├── test_projections.py        # tutarlılık, fan-out, 503, yeniden inşa
│   ├── test_rebuild_cli.py        # yeni kurulum kurtarma regresyonu
│   └── test_architecture.py       # sınır korumaları
├── .env.example
├── pytest.ini
└── requirements.txt
```

### Klasörler neden böyle görünüyor?

Klasör adları mimarinin kendisidir. `app/write/` ve `app/read/` birbirinin katmanı değil, kardeştir.
"Yeni bir GET alanı nereye eklenir?" diyen geliştiricinin tek belirgin cevabı vardır. "Stok nerede
uygulanır?" diyenin de öyle. `app/projections.py` ikisinin üstünde durur, çünkü ikisini de bilmesi
gereken tek koddur.

---

## 6. Kullanılan Teknolojiler

| Teknoloji | Bu aşamadaki rolü |
|---|---|
| Python 3.12+ | Dil; entity'ler, DTO'lar ve olaylar için dataclass'lar |
| FastAPI | HTTP katmanı, dependency injection, OpenAPI üretimi |
| Pydantic / pydantic-settings | İstek doğrulama, yanıt serileştirme, ortam yapılandırması |
| SQLAlchemy 2.x | ORM, iki engine, iki declarative base, iki metadata nesnesi |
| SQLite | İki yerel dosya (testlerde iki bellek içi engine) |
| Pytest + TestClient | Çevrimdışı birim, API, projeksiyon ve mimari testleri |
| Alembic | **Kullanılmıyor** - iki şemayı da `create_all()` oluşturur |
| RabbitMQ | **Kullanılmıyor** - projeksiyon süreç içinde |
| Redis | **Kullanılmıyor** - Aşama 8 önbellekleme ekliyor |
| Docker / Compose / Kubernetes | **Kullanılmıyor** - tek süreç, iki dosya |

### Bilinçli olarak bulunmayan teknolojiler

- **Mesaj broker'ı.** Kalıcı outbox ve worker Aşama 8 malzemesidir. Burada olay listesi tek komut
  kapsamı süresince yaşar.
- **Okuma tarafı için ikinci bir framework.** İki taraf da SQLAlchemy kullanır, çünkü ders model
  ayrımıdır, çok dilli kalıcılık değil.
- **ORM seviyesinde otomatik senkronizasyon.** SQLAlchemy event listener'lar arka planda okuma satırı
  yazmaz; projeksiyon üzerinde adım adım ilerlenebilen görünür koddur.

---

## 7. Bu Teknolojileri Neden Seçtik?

### Tek veritabanında iki şema yerine iki declarative base neden?

Tek bir base, okuma tablosundan yazma tablosuna yabancı anahtar eklemeyi çok kolaylaştırır ve iki tarafı
sessizce yeniden bağlar. İki base sınırı yapısal kılar: `WriteBase.metadata.create_all()` tek bir
`read_*` tablosu oluşturamaz. İki engine bunu fiziksel kılar: bir sorgu handler'ı enjekte edilen session
üzerinden yazma bağlantısı açamaz.

### Broker yerine bellek içi projeksiyon olayları neden?

Çünkü öğretmek istediğimiz ödünleşim *yazma, okuma güncellenmeden önce commit eder* ve bu, süreç içi
projeksiyoncuyla bile gerçekleşir. Broker teslimat garantileri, sıralama soruları ve bir tüketici süreci
eklerdi. Aşama 8 kalıcı sürümü ekler; Aşama 7 hata modunu görünür ve ucuz tutar.

### Senkron projeksiyon neden?

Arka plan projeksiyoncu tutarlılık penceresini test setinde gizlerdi. Satır içinde çalıştırmak, tek bir
testin uyku veya yoklama olmadan "yazma commit edildi ama okuma bayat" iddiasını doğrulamasını sağlar.
Ayrıca `FailingProjector` ile `503 projection_error` yoluna ulaşılabilir.

### Sepet toplamları neden güncel fiyatlardan yeniden hesaplanıyor?

Mevcut genel API, sepet toplamını ürünün güncel fiyatıyla tanımlar. Projeksiyoncu sepete ürün eklenirken
fiyatı kopyalayıp saklasaydı, ürün fiyatı değiştiğinde bayat bir toplam kalırdı. Bu yüzden projeksiyoncu
bir `PRODUCT` olayını, o ürünü içeren her sepet için `CART` olayına yayar.

### Sepet neden hemen oluşturuluyor?

Çünkü sorgu tarafının asla yazmaması gerekir. Tembel oluşturulan bir sepet, `GET /cart` işleminin bir
komut kapsamı dışında yazma veritabanını değiştirmesini gerektirir ve okumaların saf olduğu iddiasını
bozar.

### `ProjectionError` neden 500 değil 503?

500, yazmanın başarısız olduğunu ve istemcinin yeniden deneyebileceğini düşündürür. Burada yazma
başarılı oldu; mutasyonu tekrar denemek çifte ödeme riski taşır. 503, "servis şu anda tutarlı bir cevap
veremiyor; okumayı sonra tekrar deneyin veya bir yeniden inşa çalıştırın" der.

### Değerlendirilen alternatifler

| Alternatif | Burada neden yok? |
|---|---|
| Tek model, tek veritabanı | Bu Aşamalar 1-6; model ayrımını öğretmiyor. |
| CQRS + event sourcing | Event sourcing neyin saklandığını değiştirir; Aşama 7 normal durum saklayan entity'ler kullanır. Aşama 8 karşılaştırır. |
| Tek veritabanında materialized view | Daha az kod, ama bağımsız okuma deposu yok ve akıl yürütülebilir açık bir projeksiyoncu yok. |
| Asenkron worker projeksiyonu | Gerçekçi, ama tutarlılık penceresini kuyruğun arkasına gizler. |
| Okuma deposu olarak arama motoru | Üretimde mükemmel, bu lab için aşırı. |
| `get_commands` içinde teardown sırasında commit | Starlette yanıtı bağımlılık teardown'undan önce gönderir; projeksiyon hatası "response already started" gibi yardımcı olmayan bir hataya dönüşür. Router'lar `commit_and_project()` çağrısını hâlâ çalışırken yapar. |

---

## 8. Önemli Kavramlar

### Komut, durumu değiştirme isteğidir

`CommandHandlers` metotları emredicidir: `create_customer`, `set_product_stock`, `add_cart_item`,
`checkout`, `cancel_order`, `update_order_status`. Yazma domain'i ile doğrular, repository'lerle değiştirir
ve DTO döndürür. Okuma veritabanına "ne olduğunu" sormaz.

### Sorgu, okumaya hazır cevap isteğidir

`QueryHandlers` metotları asla repository çağırmaz. `read_*` tablolarından seçer ve bir komutun döndürdüğü
aynı DTO'ları üretir. `get_cart()` üç tabloyu birleştirmek yerine birincil anahtar araması ve JSON kolonu
ayrıştırması yapar.

### Projeksiyon olayları komut değil, olgudur

```python
@dataclass(frozen=True, slots=True)
class ProjectionEvent:
    aggregate: Aggregate
    key: int
```

Olay, "müşteri 7'nin adını X yap" demez, "müşteri 7 değişti" der. Projeksiyoncu güncel durumu yeniden
yükler. Bu, yinelenen olayları zararsız kılar (`seen` bir partide tekrarları ayıklar) ve yeniden inşanın
aynı kod yolunu kullanmasını sağlar.

### Satır sürümü değil, aggregate anahtarı

Müşteriler, ürünler, siparişler ve bildirimler birincil anahtarlarını kullanır. Sepetler `customer_id`
ile anahtarlanır, çünkü bir müşterinin tam olarak bir sepeti vardır. Sürüm kolonu yoktur: bu lab aynı
aggregate'in iki komuttan eşzamanlı projekte edilmesini uygulamaz.

### Çift yazma açığı

```mermaid
sequenceDiagram
    participant Cmd as CommandScope
    participant W as Yazma DB
    participant P as Projector
    participant R as Okuma DB

    Cmd->>W: COMMIT (kalıcı)
    Note over Cmd,W: Bundan sonra geri alma yok
    Cmd->>P: apply(events)
    P--xCmd: hata fırlatır
    Cmd-->>API: ProjectionError -> 503
    Note over R: Hâlâ eski durumu gösterir
    API->>Ops: `python -m app.rebuild` çalıştır
    Ops->>R: sil, yeniden oluştur, yazma DB'den oynat
```

Dürüst tablo budur. Aşama 8'daki outbox, olayı durum değişikliğiyle aynı transaction'a yazarak açığı
kapatır.

### Yeniden inşa birinci sınıf bir işlemdir

`python -m app.rebuild` okuma şemasını siler, yeniden oluşturur, her yazma aggregate'ini toplar ve
projeksiyoncuyu yeniden çalıştırır. Idempotent'tir. Var olması sayesinde okuma veritabanı fed edilebilirdir:
onu kaybetmek veri kaybı değil, rahatsızlıktır.

### Bu aşamada WHY / WHAT / HOW / WHEN

| Soru | Cevap |
|---|---|
| **Neden** handler'lar ayrı? | Okuma, değişmez koduna dokunmadan optimize edilebilir ve ölçeklenebilir. |
| **Ne** kaynak gerçek? | Yalnızca yazma veritabanı. Her `read_*` satırı türetilmiştir. |
| **Nasıl** okuma modeli dürüst tutulur? | Commit sonrası olaylar, yeniden inşa aracı ve mimari korumalarla. |
| **Ne zaman** okuma modeli yanlış olabilir? | Commit ile projeksiyon arasındaki kısa pencerede veya bir hatanın yeniden inşa ile onarılmasına kadar. |

---

## 9. Bir İstek Uygulamadan Nasıl Geçer?

### HTTP hattı

```mermaid
flowchart TD
    A["İstek"] --> B["FastAPI yönlendirme + Pydantic doğrulama"]
    B --> C{"Metot"}
    C -->|GET| D["get_queries() -> QueryScope"]
    C -->|POST PATCH DELETE| E["get_commands() -> CommandScope"]
    D --> F["QueryHandlers -> read_* tabloları"]
    E --> G["CommandHandlers -> write_* tabloları"]
    G --> H["scope.commit_and_project()"]
    H --> I{"Projeksiyon tamam mı?"}
    I -->|evet| J["DTO -> JSON 2xx"]
    I -->|hayır| K["ProjectionError -> 503"]
    F --> J
    B -->|geçersiz payload| L["422 birleşik hata zarfı"]
```

### Okuma isteği: `GET /api/v1/customers/1/cart`

1. `get_queries()` salt-okunur bir `Session` açar.
2. `QueryHandlers.get_cart(1)`, müşterinin varlığını `read_customers` içinde kontrol eder.
3. `read_cart_views` tablosundan birincil anahtar `customer_id` ile seçer.
4. `items_json`, `CartItemView` nesnelerine ayrıştırılır.
5. `CartRead.from_view()` sent'leri `Decimal` string'lerine çevirir.
6. Session commit olmadan kapanır.

### Yazma isteği: `POST /api/v1/customers/1/cart/items`

1. `get_commands()` bir yazma `Session`'ı açar.
2. `add_cart_item()` müşteriyi, sepeti ve ürünü yazma tablolarından yükler.
3. Domain kuralları uygunluğu ve toplu stoğu kontrol eder.
4. `CartRepository.save()` öğe koleksiyonunu farklandırır ve flush eder.
5. Bir `CART` olayı kaydedilir.
6. Router `scope.commit_and_project()` çağırır.
7. Projeksiyoncu `read_cart_views` satırını yeniden yazar.

### Checkout: `POST /api/v1/customers/1/orders`

```mermaid
sequenceDiagram
    participant C as İstemci
    participant H as CommandHandlers
    participant W as Yazma DB
    participant G as Ödeme gateway'i
    participant P as Projector
    participant R as Okuma DB

    C->>H: checkout(customer_id, card)
    H->>W: sepet + ürünleri yükle
    H->>W: dondurulmuş fiyatlarla INSERT order
    H->>W: her satır için koşullu UPDATE stock
    H->>W: INSERT pending payment
    H->>G: charge(total, card)
    alt onaylandı
        G-->>H: SUCCESS + referans
        H->>W: payment SUCCESS, order CONFIRMED, sepeti temizle
        H->>W: INSERT ORDER_CREATED bildirimi
    else reddedildi
        G-->>H: card_declined
        H->>W: payment FAILED, order PAYMENT_FAILED
        H->>W: stoğu serbest bırak, sepeti koru, bildirim yok
    end
    H-->>C: CheckoutResult
    C->>W: commit_and_project() ile COMMIT
    W->>P: olaylar
    P->>R: ürün, sepet, sipariş ve bildirim görünümleri
```

Sipariş satırının ödeme öncesinde eklenmesinin nedeni: reddedilen ödeme de kalıcı bir `PAYMENT_FAILED`
siparişi üretir, böylece istemci ne olduğunu inceleyebilir. Stok aynı yazma transaction'ında serbest
bırakılır ve alışverişçi başka bir kart deneyebilsin diye sepet korunur.

### İptal

`cancel_order()` siparişi yükler, `CONFIRMED` olduğunu kontrol eder, koşullu bir durum güncellemesi yapar,
her satır için stoğu geri koyar, gateway üzerinden iade eder, bir `ORDER_CANCELLED` bildirimi yazar ve
`ORDER`, `PRODUCT` ve `NOTIFICATION` olaylarını kaydeder.

### Sipariş listeleme

`GET /customers/{id}/orders`, `read_order_views` tablosundan oluşturulma zamanına göre sıralayarak okur,
saklanmış string durum değerine göre filtreler ve `items_json` öğesini ayrıştırır. Ürünlerle join gerekmez,
çünkü sipariş satırları değişmez anlık görüntülerdir.

---

## 10. Adım Adım İş Akışı

### Uygulama başlangıcı

```python
# app/main.py (alıntı)
def create_app(*, application=None, init_database_on_startup=True) -> FastAPI:
    core = application or build_application(get_settings())

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if init_database_on_startup:
            core.initialize()  # İKİ şemayı da ayrı ayrı oluşturur
        yield
    ...
```

`build_application()` iki ayar URL'sinden iki engine, iki session factory, bir projeksiyoncu, iki
veritabanını yoklayan bir health probe ve iki handler grubu oluşturur. Testler bunun yerine iki bellek
içi engine enjekte eder.

### Mutlu yol: checkout, adım adım

1. Müşteri oluştur -> `write_customers` ve `write_carts`; okuma tarafı müşteriyi ve boş sepeti alır.
2. Ürün oluştur -> `write_products`; okuma tarafı `read_products` satırını alır.
3. Öğe ekle -> `write_cart_items`; okuma sepet görünümü bir JSON satırı ve hesaplanmış toplam alır.
4. Checkout -> yazma tarafında sipariş, satırlar, ödeme, stok düşümü, sepet temizleme ve bildirim.
5. Projeksiyon -> `read_order_views`, `read_notifications`, yenilenmiş ürün ve sepet görünümleri.
6. GET order -> projeksiyon anlık görüntüsü; katalog sonradan değişse bile özgün fiyat korunur.

### Reddedilen ödeme

```mermaid
flowchart TD
    A["0002 ile biten kartla checkout"] --> B["Order PENDING"]
    B --> C["Stoğu ayır"]
    C --> D["Payment FAILED"]
    D --> E["Order PAYMENT_FAILED"]
    E --> F["Stoğu serbest bırak"]
    F --> G["Sepeti koru"]
    G --> H["Commit + projeksiyon"]
    H --> I["402 payment_declined"]
    I --> J["ORDER_CREATED bildirimi yok"]
```

Önemli özellik: `402`, bir exception olarak değil komutun döndürdüğü bir değer olarak gelir, çünkü yazma
transaction'ının başarısız ödeme ve siparişi commit etmesi gerekir.

### Stok yarışı

İki alışverişçi sepet doldururken güvenlidir, çünkü `reserve_stock()` koşullu bir
`UPDATE ... WHERE stock_quantity >= :quantity` kullanır. Etkilenen satır sayısı kazananı belirler.
Rezervasyon başarısız olursa komut `ConflictError` fırlatır, bağımlılık yazma işlemini geri alır ve
projeksiyon çalışmaz.

### Bayat okuma deneyi

```bash
# .env
PROJECTIONS_ENABLED=false
```

Bir müşteri oluşturun ve hemen `GET /api/v1/customers/{id}` yapın: okuma veritabanı 404 döner. Yazma
satırı vardır. Projeksiyonları tekrar açıp `python -m app.rebuild` çalıştırın; müşteri görünür.

### Projeksiyon hatası deneyi

Hata fırlatan bir projeksiyoncu enjekte edin (test seti `FailingProjector` ile bunu yapar):

```text
POST /customers  ->  503 { "error": { "code": "projection_error", ... } }
write_customers  ->  1 satır
read_customers   ->  0 satır
python -m app.rebuild  ->  iki taraf yeniden uzlaşır
```

### Durum geçişleri

Yalnızca `CONFIRMED -> SHIPPED` ve `SHIPPED -> DELIVERED` geçerlidir. İptal, yan etkileri olan ayrı bir
komuttur, jenerik bir durum düzenlemesi değildir. Yazma domain'i kuralların sahibidir; okuma modeli
yalnızca ortaya çıkan durumu gösterir.

---

## 11. Önemli Kod Dosyalarının Açıklaması

### `app/composition.py` - transaction sınırı

```python
def commit_and_project(self) -> None:
    self.session.commit()
    events = self.commands.take_events()
    if self.projections_enabled and events:
        try:
            self.projector.apply(events)
        except Exception as exc:
            raise ProjectionError(
                "Write committed but the read model could not be updated",
                details={"reason": "projection_failed", "events": len(events)},
            ) from exc
```

Bu satırların sırasını dikkatle okuyun. Aşama 7'nin bütün tutarlılık hikâyesi budur.

### `app/projections.py` - köprü ve fan-out

```python
elif event.aggregate is Aggregate.PRODUCT:
    self._project_product(write, read, event.key)
    for customer_id in self._cart_owners(write, event.key):
        queue.append(ProjectionEvent(Aggregate.CART, customer_id))
```

Bir fiyat değişikliği yalnızca ürün satırının güncellenmesi değildir. O ürünü kullanan her sepet toplamını
değiştirir.

### `app/write/commands.py` - değişmezlerin sahibi

```python
for line in lines:
    if not self.products.reserve_stock(line.product_id, line.quantity):
        raise ConflictError(...)
```

`_checkout_lines()` içindeki ön kontrol dostça bir hata mesajı verir; koşullu güncelleme ise asıl
garantidir. İkisini birbirine karıştırmayın.

### `app/read/queries.py` - ekrana göre şekillenmiş okuyucu

```python
def get_cart(self, customer_id: int) -> CartView:
    self._require_customer(customer_id)
    row = self.session.get(ReadCartViewModel, customer_id)
    ...
    return CartView(items=_parse_items(row.items_json, CartItemView), ...)
```

Tek birincil anahtar araması, tek JSON ayrıştırma, join yok.

### `app/api/dependencies.py` - tek katmanda iki scope

```python
def get_commands(...) -> Iterator[CommandScope]:
    scope = application.commands()
    try:
        yield scope
    except Exception:
        scope.rollback()
        raise
    finally:
        scope.close()
```

Router, `scope.commit_and_project()` çağrısını dönmeden önce yapar; böylece projeksiyon hataları, hata
handler'ının 503'e eşleyebileceği sıradan endpoint exception'ları olur.

### `app/schema.py` - bağımsız şemalar

```python
def create_schemas(write_engine: Engine, read_engine: Engine) -> None:
    create_write_schema(write_engine)
    create_read_schema(read_engine)
```

Her taraf kendi modelini kaydeder; bu modül doğrudan model sınıfı içe aktarmaz.

### `app/rebuild.py` - onarım aracı

`Application.rebuild_read_model()` etrafında on satırlık bir sarmalayıcı. Hem CLI giriş noktası olarak hem
de sahiplik bildirimi olarak var: okuma modeli türetilmiş veridir.

### `tests/test_rebuild_cli.py` - kurtarma regresyonu

Bu test geçici veritabanı URL'leri ayarlar, önbellekteki ayarları temizler, `app.rebuild.main()` çağırır ve
her iki önekli şema kümesinin oluşturulduğunu kontrol eder. Amacı, yalnızca API veritabanları önceden
başlattıktan sonra çalışan bir rebuild aracının önüne geçmektir.

### `tests/test_architecture.py` - sınır korumaları

Testler import'ları `ast` ile ayrıştırır ve iki metadata nesnesini inceler. Şu durumlarda başarısız olur:

- taraflardan biri diğerini içe aktarırsa;
- projeksiyoncudan başka bir modül yazma ve okuma kalıcılığını birleştirirse;
- bir GET komut scope'u, bir mutasyon ise sorgu scope'u alırsa;
- bir mutasyon router'ı commit ve projeksiyonu unutursa;
- bir handler doğrudan `commit()` çağırırsa;
- bir `read_*` tablosu yabancı anahtar kazanırsa.

### İlk nereye bakmalı?

1. Transaction sınırı için `app/composition.py`.
2. Tutarlılık için `app/projections.py`.
3. Ayrım için `app/write/commands.py` ve `app/read/queries.py`.
4. Hata modları için `tests/test_projections.py`.

---

## 12. Veritabanı Tasarımı

### İki veritabanı, iki metadata nesnesi

```mermaid
erDiagram
    WRITE_CUSTOMERS ||--o| WRITE_CARTS : has
    WRITE_CUSTOMERS ||--o{ WRITE_ORDERS : places
    WRITE_CUSTOMERS ||--o{ WRITE_NOTIFICATIONS : receives
    WRITE_CARTS ||--o{ WRITE_CART_ITEMS : contains
    WRITE_PRODUCTS ||--o{ WRITE_CART_ITEMS : referenced_by
    WRITE_ORDERS ||--o{ WRITE_ORDER_ITEMS : contains
    WRITE_ORDERS ||--o| WRITE_PAYMENTS : has

    READ_CUSTOMERS {
        int id PK
    }
    READ_PRODUCTS {
        int id PK
        int price_cents
        int stock_quantity
    }
    READ_CART_VIEWS {
        int customer_id PK
        text items_json
        int total_cents
    }
    READ_ORDER_VIEWS {
        int id PK
        text items_json
        text payment_status
    }
    READ_NOTIFICATIONS {
        int id PK
        int customer_id
    }
```

### Yazma tabloları (`cqrs-write.db`)

| Tablo | Amaç | Dikkate değer kısıtlar |
|---|---|---|
| `write_customers` | müşteriler için kaynak gerçek | benzersiz küçük harf `email` |
| `write_products` | katalog için kaynak gerçek | `price_cents > 0`, `stock_quantity >= 0` |
| `write_carts` | müşteri başına bir sepet | benzersiz `customer_id`, müşteriye FK |
| `write_cart_items` | sepet satırları | benzersiz `(cart_id, product_id)`, `quantity > 0` |
| `write_orders` | sipariş başlıkları ve durum | müşteriye FK, müşteri/zaman göre indeksli |
| `write_order_items` | dondurulmuş ad ve fiyat anlık görüntüleri | pozitif fiyat ve adet |
| `write_payments` | sipariş başına bir ödeme | benzersiz `order_id`, tutar > 0 |
| `write_notifications` | simüle e-posta kayıtları | FK müşteri, nullable FK sipariş |

Stok düz bir tam sayıdır. Fazla satışı koşullu güncellemeler engeller; bu lab için rezervasyon defteri
gerekmez.

### Okuma tabloları (`cqrs-read.db`)

| Tablo | Amaç | Şekil |
|---|---|---|
| `read_customers` | müşteri GET'leri | projekte edilmiş müşteri kolonlarının düz kopyası |
| `read_products` | ürün GET'leri ve liste filtreleri | `name` üzerinde indeksli düz kopya |
| `read_cart_views` | sepet GET'leri | `items_json`, `item_count`, önceden hesaplanmış `total_cents` |
| `read_order_views` | sipariş GET ve listesi | `items_json` + düz ödeme kolonları |
| `read_notifications` | bildirim listesi | müşteri ve zamana göre indeksli düz satır |

Okuma tarafında bilinçli olarak **yabancı anahtar ve ilişki yoktur**. Okuma satırı önbelleğe alınmış bir
cevaptır, değişmez uygulama noktası değil.

### Sipariş satırları fiyatı neden kopyalar?

Checkout'tan sonra bir ürünün fiyatı değişirse, geçmiş bir sipariş değişmemelidir. Yazma modeli adı ve
birim fiyatı `write_order_items` içine snapshot'lar, projeksiyoncu da bu anlık görüntüleri `items_json`
içine kopyalar. Sepet ise bunun tersidir: bilinçli olarak güncel fiyatları kullanır, dolayısıyla fan-out
gerekir.

### Para ve zaman damgaları

Para her yerde tam sayı sent olarak saklanır. `Money.from_amount()` iki ondalık basamaktan fazlasını
reddeder. `UTCDateTime`, SQLite'ta naive UTC saklar ama Python'a her zaman timezone-aware UTC döndürür.
API JSON'u `"129.90"` gibi string'ler gösterir.

### Migration yok

`create_all()` başlangıçta iki şemayı da oluşturur; `rebuild_read_model()` yalnızca okuma şemasını silip
yeniden kurar. Alembic, şema evriminin ders olduğu bir aşamaya aittir.

---

## 13. API Uç Noktaları ve Örnek İstekler

Genel yüzey değişmedi: 14 yolda 19 işlem.

| Metot | Yol | Scope | Anlamı |
|---|---|---|---|
| POST | `/api/v1/customers` | komut | müşteri ve boş sepet oluştur |
| GET | `/api/v1/customers/{id}` | sorgu | müşteriyi okuma DB'den oku |
| PATCH | `/api/v1/customers/{id}` | komut | kısmi güncelleme |
| POST | `/api/v1/products` | komut | ürün oluştur |
| GET | `/api/v1/products` | sorgu | sayfalı liste, `search`, `is_active` |
| GET | `/api/v1/products/{id}` | sorgu | ürün oku |
| PATCH | `/api/v1/products/{id}` | komut | kısmi güncelleme |
| PATCH | `/api/v1/products/{id}/stock` | komut | mutlak stok belirle |
| GET | `/api/v1/customers/{id}/cart` | sorgu | projekte edilmiş sepet ve toplamlar |
| POST | `/api/v1/customers/{id}/cart/items` | komut | satır ekle veya birleştir |
| PATCH | `/api/v1/customers/{id}/cart/items/{product_id}` | komut | satır adedini belirle |
| DELETE | `/api/v1/customers/{id}/cart/items/{product_id}` | komut | satırı çıkar |
| POST | `/api/v1/customers/{id}/orders` | komut | checkout; redde 402 |
| GET | `/api/v1/customers/{id}/orders` | sorgu | projekte edilmiş sipariş listesi, `status` filtresi |
| GET | `/api/v1/orders/{id}` | sorgu | projekte edilmiş sipariş |
| POST | `/api/v1/orders/{id}/cancel` | komut | iptal, iade, stok geri verme |
| PATCH | `/api/v1/orders/{id}/status` | komut | karşılama geçişi |
| GET | `/api/v1/customers/{id}/notifications` | sorgu | projekte edilmiş bildirim listesi |
| GET | `/health` | probe | iki veritabanını da kontrol eder |

### Örnek akış (bash / curl)

```bash
# 1. Müşteri oluştur (boş sepet de projekte edilir)
curl -s -X POST localhost:8000/api/v1/customers \
  -H 'Content-Type: application/json' \
  -d '{"name":"Ada Lovelace","email":"ada@example.com"}'

# 2. Ürün oluştur
curl -s -X POST localhost:8000/api/v1/products \
  -H 'Content-Type: application/json' \
  -d '{"name":"Mechanical Keyboard","price":"129.90","stock_quantity":10}'

# 3. İki adet ekle
curl -s -X POST localhost:8000/api/v1/customers/1/cart/items \
  -H 'Content-Type: application/json' \
  -d '{"product_id":1,"quantity":2}'

# 4. Sepeti OKUMA veritabanından oku
curl -s localhost:8000/api/v1/customers/1/cart

# 5. Checkout yap
curl -s -X POST localhost:8000/api/v1/customers/1/orders \
  -H 'Content-Type: application/json' \
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'

# 6. Simüle e-postayı OKUMA veritabanından oku
curl -s localhost:8000/api/v1/customers/1/notifications

# 7. Reddı göster (stok serbest bırakılır, sepet korunur)
curl -s -i -X POST localhost:8000/api/v1/customers/1/orders \
  -H 'Content-Type: application/json' \
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'

# 8. Bayat okuma modelini onar
cd 07-cqrs && .venv/Scripts/python.exe -m app.rebuild
```

### Filtre parametreleri

- `GET /products`: `limit` (1-100), `offset`, `search` (ad içinde büyük/küçük harf duyarsız alt dizi), `is_active`;
- `GET /customers/{id}/orders`: `limit`, `offset`, `status`;
- `GET /customers/{id}/notifications`: `limit`, `offset`.

Tüm liste yanıtları aynı zarfı kullanır: `items`, `total`, `limit`, `offset`.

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

### `200 OK` - satırlı projekte edilmiş sepet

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

### `503 Service Unavailable` - projeksiyon hatası

```json
{
  "error": {
    "code": "projection_error",
    "message": "Write committed but the read model could not be updated",
    "details": { "reason": "projection_failed", "events": 2, "error": "read database unavailable" }
  }
}
```

### `200 OK` - health

```json
{
  "status": "ok",
  "database": "ok",
  "read_database": "ok",
  "environment": "development"
}
```

### `404 Not Found` - bulunamayan projekte müşteri

```json
{
  "error": {
    "code": "not_found",
    "message": "Customer 999 was not found",
    "details": { "resource": "customer", "id": 999 }
  }
}
```

---

## 15. Hata Yönetimi

### İki tarafı da kapsayan tek zarf

Beklenen her hata, `app/shared/errors.py` içindeki bir `AppError` alt sınıfıdır. `app/api/errors.py` bunu tek
bir JSON şekline eşler. Uygulama FastAPI içe aktarmaz.

| Hata | HTTP | Anlamı |
|---|---|---|
| `NotFoundError` | 404 | Kaynak **cevap veren tarafta** yok |
| `ConflictError` | 409 | Yinelenen e-posta, boş sepet, yetersiz stok, eşzamanlı güncelleme |
| `BusinessRuleViolation` | 409 | Geçersiz domain geçişi veya sepet durumu |
| `ValidationError` | 422 | Value object değeri reddetti |
| `RequestValidationError` | 422 | Pydantic payload'ı reddetti |
| `IntegrityError` | 409 | Veritabanı kısıtı bir yarışı kazandı |
| `ProjectionError` | 503 | Yazma commit edildi, okuma modeli bayat |
| red | 402 | Checkout, `CheckoutResult(declined=True)` döndürdü |

### 404 bir tutarlılık sinyali olabilir

`QueryHandlers`, müşterileri `read_customers` içinde arar. Projeksiyonlar kapalıysa, yazma veritabanında
var olan bir müşteri GET'te meşru olarak 404 üretir. Bu okuma tarafının hatası değildir: görmediği bir
durum hakkında cevap veremez.

### Red neden bir değer?

Reddedilen checkout'un bir `PAYMENT_FAILED` siparişi ve ödemesini commit etmesi gerekir. Exception
fırlatmak bunları geri alırdı. Komut `CheckoutResult(order=..., declined=True, reason=...)` döndürür,
router commit eder ve ancak ondan sonra değeri 402 yanıtına eşler.

### Projeksiyon hatası neden geri alma değil?

Projeksiyoncu çalıştığında `session.commit()` çoktan dönmüştür. Projeksiyon çağrısını bir
`ProjectionError` içine sarmak tek dürüst cevaptır. Ayrıntılar olay sayısını ve temel mesajı içerir; operatör
yeniden deneme ile yeniden inşa arasında karar verebilir.

### PATCH semantiği

`UNSET` işareti "gönderilmedi" ile "null olarak gönderildi"yi ayırır. API şemaları `model_fields_set`
alanını inceler; yalnızca istemcinin gerçekten gönderdiği alanlar komuta ulaşır. Boş PATCH bir 422'dir.

### Hata testleri neyi sabitliyor?

- yinelenen e-posta -> `reason=email_already_exists` ile 409;
- eksik öğeler -> 404;
- yetersiz stok -> mevcut adetle 409;
- geçersiz durum geçişi -> izin verilen durumlarla 409;
- projeksiyon hatası -> `projection_error` ile 503;
- bilinmeyen yollar -> iş hatalarıyla aynı `{"error": ...}` zarfı.

---

## 16. Test Stratejisi

### İki veritabanı, test edilecek iki şey demektir

Bir test hem komutların yazma modelini değiştirdiğini hem de sorguların projekte edilmiş sonucu gördüğünü
kanıtlamalıdır. Üçüncü bir katman sınırların hâlâ var olduğunu kanıtlar.

```mermaid
flowchart TB
    L1["Domain birimleri<br/>entity'ler, value object'ler, durum kuralları"]
    L2["Komut testleri<br/>olaylar, geri alma, yazma değişmezleri"]
    L3["Sorgu testleri<br/>okuma şekilleri, sayfalama, 404'ler"]
    L4["API uyum testleri<br/>19 işlem, hata zarfı"]
    L5["Projeksiyon ve yeniden inşa testleri<br/>bayat okuma, fan-out, 503, kurtarma"]
    L6["Mimari korumalar<br/>import'lar, scope'lar, commit'ler, metadata"]
    L1 --> L2 --> L3 --> L4 --> L5 --> L6
```

### Sayılar

| Metrik | Değer |
|---|---|
| Test fonksiyonları | 123 |
| Toplanan testler (parametreleştirme dahil) | 130 |
| Test dosyaları (yardımcılar dahil) | 25 |
| Test satırları | 2.415 |
| Test satırları (boş olmayan) | 1.846 |
| Üretim Python dosyaları | 51 |
| Üretim Python satırları | 4.401 |
| Boş olmayan üretim satırları | 3.619 |
| Genel API işlemleri | 19 |

### Katmanlar

1. **Domain** (`tests/domain/`): para, e-posta, sepet birleştirme, ürün değişmezleri, sipariş durum
   kuralları, ödeme durum makinesi. I/O yok.
2. **Komutlar** (`tests/write/`): her handler, yayılan olaylar, `take_events()` boşaltma, geri alma,
   redde başarısız sipariş commit'i, iade ve stok geri verme.
3. **Sorgular** (`tests/read/`): projekte edilmiş DTO'lar, JSON öğe ayrıştırma, liste filtreleri,
   sayfalamadan önceki toplam.
4. **API** (`tests/api/`): Aşama 5 API testleri değişmeden yeniden kullanıldı. Bir yol veya durum kodu
   değişirse bunlar başarısız olur. OpenAPI testi tam on dokuz işlemi sabitler.
5. **Projeksiyonlar** (`tests/test_projections.py`): sepete fan-out, tekilleştirme, gitmiş yazma satırı
   için silme, `PROJECTIONS_ENABLED=false` ile bayat okuma, idempotent yeniden inşa, düşmüş okuma şemasının
   kurtarılması ve hatalı projeksiyoncuyla `503 projection_error`. Ayrı bir CLI regresyonu
   (`tests/test_rebuild_cli.py`), `python -m app.rebuild` komutunu yepyeni geçici veritabanı dosyalarına
   karşı çalıştırır; kurtarmanın API hiç başlamadan da işe yaradığını kanıtlar.
6. **Mimari** (`tests/test_architecture.py`): bölüm 11'de anlatılan AST ve metadata kontrolleri.

### Fixture'lar

`tests/conftest.py`, `StaticPool` ile iki ayrı bellek içi SQLite engine oluşturur:

```python
@pytest.fixture()
def write_engine() -> Iterator[Engine]:
    engine = build_engine("sqlite://", poolclass=StaticPool)
    create_write_schema(engine)
    ...

@pytest.fixture()
def read_engine() -> Iterator[Engine]:
    engine = build_engine("sqlite://", poolclass=StaticPool)
    create_read_schema(engine)
    ...
```

Tek engine içinde iki şema yerine iki engine kullanmak, testlerde yanlışlıkla taraf ötesi sorguyu
imkânsız kılar.

### Test setini çalıştırmak

```powershell
cd 07-cqrs
.\.venv\Scripts\python.exe -m pytest -q
```

Beklenen:

```text
130 passed, 1 warning in ~9s
```

Uyarı, yüklü test client'ın Starlette `httpx2` kullanımı uyarısıdır. Zararsızdır ve diğer aşamalarda da
görünür.

### Bilinçli olarak test edilmeyenler

- gerçek RabbitMQ, Redis, servisler arası HTTP, Docker veya koşullu SQL güncellemeleri ötesinde eşzamanlılık;
- kalıcı outbox (Aşama 8);
- performans veya yük; fan-out sorgusu bilinçli olarak basit tutuldu.

---

## 17. Yerel Olarak Nasıl Çalıştırılır?

### Ön koşullar

- Python 3.12 veya üzeri (lab 3.14 üzerinde doğrulandı);
- broker yok, Redis yok, Docker yok.

### Kurulum

```powershell
cd 07-cqrs
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Başlatma

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

İlk açılış `data/cqrs-write.db` ve `data/cqrs-read.db` dosyalarını oluşturur. `http://localhost:8000/docs`
adresini açın.

### Yapılandırma

Varsayılanları değiştirmek isterseniz `.env.example` dosyasını `.env` olarak kopyalayın:

```dotenv
WRITE_DATABASE_URL=sqlite:///./data/cqrs-write.db
READ_DATABASE_URL=sqlite:///./data/cqrs-read.db
PROJECTIONS_ENABLED=true
ENVIRONMENT=development
LOG_LEVEL=INFO
```

### İlk beş dakikanız

```bash
curl -s localhost:8000/health
curl -s -X POST localhost:8000/api/v1/customers -H 'Content-Type: application/json' -d '{"name":"Ada Lovelace","email":"ada@example.com"}'
curl -s -X POST localhost:8000/api/v1/products -H 'Content-Type: application/json' -d '{"name":"Mouse","price":"19.99","stock_quantity":5}'
curl -s -X POST localhost:8000/api/v1/customers/1/cart/items -H 'Content-Type: application/json' -d '{"product_id":1,"quantity":1}'
curl -s localhost:8000/api/v1/customers/1/cart
```

### Bayat okuma deneyi

1. `.env` içinde `PROJECTIONS_ENABLED=false` yapın.
2. Sunucuyu yeniden başlatın ve başka bir müşteri oluşturun.
3. `GET /api/v1/customers/{id}` 404 döner. Satırın yazma veritabanında olduğunu görmek için
   `data/cqrs-write.db` dosyasına bakın.
4. `true` değerini geri getirin, yeniden başlatın ve `python -m app.rebuild` çalıştırın.
5. Aynı GET artık 200 döner.

### Yeniden inşa komutu

```powershell
.\.venv\Scripts\python.exe -m app.rebuild
```

Çıktı iki veritabanını ve oynatılan yazma aggregate sayısını gösterir. Araç eksik şemaları önce oluşturur,
bu yüzden API hiç başlatılmadıysa da çalışır.

### Sorun giderme

| Belirti | Olası neden |
|---|---|
| `read_*` tabloları yok | Başlangıç çalışmadı veya tabloları sildiniz; yeniden başlatın veya rebuild çalıştırın. |
| POST hemen sonrası GET 404 | Projeksiyonlar kapalı veya başarısız; `/health` kontrol edin ve rebuild çalıştırın. |
| `503 projection_error` | Commit sonrası projeksiyoncu hata verdi; yazma güvende. Mutasyonu tekrar denemeyin. |
| Checkout'ta 409 | Stoğu başka bir istek aldı; okuma ürün görünümünü kontrol edin. |
| Veritabanı dosyaları oluşmadı | Göreli SQLite yolları aşama dizinine göre çözülür. |

---

## 18. Yaygın Hatalar

### 1. İki tabloya "CQRS" demek

Komutlar iki veritabanına da yazıyor ve sorgular eline gelen tablodan okuyorsa ortada CQRS değil,
çoğaltma vardır. Import korumaları ve scope ayrımı bunu önlemek için vardır.

### 2. Sorgunun yazmasına izin vermek

Tembel oluşturulan sepet klasik kaymadır. GET'i saf tutmak için sepeti `CreateCustomerCommand` içinde
oluşturun.

### 3. Projeksiyoncuyu isteğe bağlı temizlik sanmak

Okuma modeli bir ürün yüzeyidir. Projeksiyon başarısız olursa kullanıcılar bayat veri görür. Bu yüzden API
sessizce yok saymak yerine 503 döner.

### 4. 503 sonrası tüm mutasyonu yeniden denemek

Yazma zaten commit edildi. Okumayı tekrar deneyin veya bir rebuild çalıştırın. Checkout'u tekrar denemek
çifte ödeme yapabilir.

### 5. Ürün fiyatını sepete sonsuza kadar kopyalamak

Bu API'de sepet toplamları güncel fiyatları kullanır. Ürün olayları etkilenen sepetlere yayılmalıdır. Sipariş
satırları ise anlık görüntüdür ve asla değişmemelidir.

### 6. Okuma tablolarına yabancı anahtar koymak

Okuma satırları önbelleğe alınmış cevaplardır. Yabancı anahtarlar fed edilebilir depoyu kaynak gerçeğe
bağlar ve bağımsız evrimleşmeyi engeller.

### 7. İki taraf için tek `DeclarativeBase` kullanmak

Bu, taraf ötesi ilişkileri davet eder. Bu lab `WriteBase` ve `ReadBase` dosyasını bilinçli olarak ayrı tutar.

### 8. Yeniden inşanın idempotent olmasını unutmak

Silmek ve oynatmak her seferinde aynı okuma modelini üretmelidir. Ekleyen bir rebuild hatadır.

### 9. Olayların kalıcı olduğunu varsaymak

Olay listesi burada tek komut kapsamında bellek içinde yaşar. Aşama 8 bunu outbox ile değiştirir. O zamana
kadar commit sonrası bir çökme bayat okuma deposu bırakır.

### 10. CQRS ile event sourcing'ı karıştırmak

CQRS okumayı yazmadan ayırır. Event sourcing ise yazmaların nasıl saklandığını değiştirir. Bu aşama normal
durum saklayan entity'ler kullanır.

### 11. Projeksiyonları aşırı kullanmak

İki alanlık bir arama tablosu ayrı bir model gerektirmez. CQRS'yi yalnızca okuma karmaşıklığı haklı
çıkardığında uygulayın.

### 12. Yalnızca yazma tarafını test etmek

En tehlikeli hata, komutun başarılı olup okuma tarafının sessizce eski değeri korumasıdır. Projeksiyon
testleri tam olarak bunun için vardır.

### 13. Arayüzde tutarlılık penceresini yok saymak

İstemcilerin döndürme göstergesi, read-your-writes ipucu veya sürüm belirteci gerekebilir. Okumanın anında
taze olduğunu varsaymak yalnızca teknik değil, ürün hatasıdır.

### 14. Süreç içi projeksiyoncuyu mesaj otobüsü sanmak

Broker yok, yeniden deneme yok, süreçler arası sıralama garantisi yok. Dokümantasyonda ve olay incelemelerinde
kesin konuşun.

---

## 19. Avantajlar

### Okuma şekilleri ekranlarla eşleşir

`GET /cart` bir satır ve bir JSON ayrıştırmasıdır. `GET /orders` için ürün join'i gerekmez. Okuma modeli
cevaptan geriye doğru tasarlanmıştır.

### Değişmezlerin sahibi bellidir

Stok, durum ve benzersizliği yalnızca yazma modeli uygular. Görüntü hatasını düzeltmek için okuma satırını
"ayarlamaya" çekici bir gerekçe kalmaz.

### Tutarlılık açıktır

Commit-sonrası-projeksiyon sırası tek bir metotta görünür. Testler okumanın ne zaman bayat olabileceğini ve
projeksiyon başarısız olursa ne olduğunu tam olarak gösterir.

### Okuma deposu fed edilebilir

`python -m app.rebuild` onu yeniden oluşturur. Bu güçlü bir operasyonel özelliktir: türetilmiş veri
atılabilir, yeniden şekillendirilebilir ve oynatılabilir.

### Bağımsız evrim

Yeni bir pano `read_daily_sales` tablosu ve yeni bir projeksiyon ekleyebilir; tek bir yazma handler'ını
değiştirmek zorunda kalmaz.

### Sonraki aşamalar için doğal köprü

Outbox, saga, idempotency anahtarları ve Redis cache; komutlar, olaylar ve sorgular zaten ayrıldığı için
bariz ekleme noktalarına sahiptir.

---

## 20. Dezavantajlar

### İki model bakımı

Her yeni alan yazma kolonu, okuma kolonu, projeksiyon ataması ve DTO güncellemesi gerektirebilir. Aşama,
aynı on dokuz işlem için 51 üretim dosyasına sahiptir.

### Nihai tutarlılık

Commit ile projeksiyon arasında bir GET eski değeri döndürebilir. Bazı kullanıcılar bunu kabul edilemez
bulur; bazı ürünler açık read-your-writes işlemesi ister.

### Çift yazma açığı gerçektir

Olay listesi kalıcı değildir. Commit ile projeksiyon arasında çökme, yeniden inşa gerektirir; burada bu
elle yapılan bir işlemdir.

### Daha çok hata modu

Projeksiyon hataları, bayat satırlar, fan-out hataları ve rebuild sıralaması artık yanlış gidebilecek
şeylerdir.

### Daha geniş test yüzeyi

Komutlar, sorgular ve köprü; değişmeyen API setinin üstüne ek test ister.

### Bu lab'da otomatik okuma ölçekleme yok

Eklem var, ama tek süreç ve iki yerel SQLite dosyası gerçek bağımsız ölçeklemeyi göstermez. Bu bir kod
değil, dağıtım egzersizi olurdu.

### Basit CRUD için aşırı

Okumalar küçük bir veri kümesinde basit join'lerse CQRS, faydasız bir karmaşıklıktır.

---

## 21. Bu Mimari Ne Zaman Kullanılmalı?

### Okuma ağırlıklı iş yükleri

Okumalar yazmalardan çok fazlaysa, o okumalara göre optimize edilmiş bir okuma modeli ekstra mekanizmanın
bedelini öder.

### Karmaşık sorgu ve pano gereksinimleri

Birden fazla filtre, önceden hesaplanmış toplamlar ve aggregate'ler arası görünümler, normalleştirilmiş
yazma modelinden her istekte türetmesi acı verici şeylerdir.

### Açık bir tutarlılık sınırı değerliyse

Ürün "cevap bir an eski olabilir"i kabul edebiliyor ve bunu açıkça gösterebiliyorsa CQRS uygundur.

### Bağımsız okuma evrimi

Aynı verinin farklı şekillerine ihtiyacı olan birden çok tüketici varsa, her biri kendi projeksiyonunu
alabilir.

### Event sourcing veya outbox'a geçiş

CQRS, Aşama 8'in dayanıklılık mekanizmasından önce komut, olay ve projeksiyon sözlüğünü tanıtır.

### Somut bir kontrol listesi

- Her okuma satırı yazma deposundan yeniden inşa edilebiliyor mu?
- Yeniden inşayı çalıştırabilecek bir operatör var mı?
- Okuma modeli bayatken API'nin ne döndüreceğine karar verdiniz mi?
- Fiyat değişimi gibi ürün yan etkileri projeksiyon fan-out'una dahil mi?
- Testleriniz yalnızca komut sonucunu değil, iki tarafı da doğruluyor mu?

---

## 22. Bu Mimari Ne Zaman KULLANILMAMALI?

### Sistem küçük ve okumalar basitse

Tek bir model ve indeksler; anlamak, test etmek ve çalıştırmak daha kolaydır.

### Güçlü read-after-write tutarlılığı gerekiyorsa

Kullanıcı yazdığını çok sonraki ilk GET'te, hiçbir istisna olmadan görmek zorundaysa, senkron tek depolu
model daha basittir. Bu lab pencereyi daraltır ama kaldıramaz.

### Ekip türetilmiş veriyi işletmeye hazır değilse

Bayat görünümler, yeniden inşalar ve projeksiyon hataları izleme ve runbook ister.

### Yazma modeli sürekli değişiyorsa

Her yazma değişikliği projeksiyon değişikliği gerektirebilir. Erken aşama bir domain'de bu vergi yüksektir.

### Event sourcing isteyip buna CQRS diyorsanız

İkisi farklı problemleri çözer. Hangisine ihtiyacınız olduğuna karar verin.

### Özgeçmiş için ekliyorsanız

Ekstra model yüzeyi gerçek bir maliyettir. Ölçülebilir bir şey satın almalıdır.

### Dürüst özet

> CQRS, CRUD'un daha iyi hali değildir. Okumaların bağımsız olarak şekillendirilebilmesi, geliştirilebilmesi
> ve ölçeklenebilmesi için ikinci bir modelin bedelini ödeme kararıdır. Aşama 7 ödemeyi gösterir; Aşama 8
> outbox, idempotency, saga ve önbelleklemeyle dayanıklılık borcunu ödemeye başlar.

---

## 23. Önceki Uygulamalarla Karşılaştırma

### Aynı sistem, yedi kez

| # | Aşama | Dağıtılabilir birim | Veritabanı | Test | Ana ders |
|---:|---|---:|---:|---:|---|
| 1 | Katmanlı | 1 | 1 | 87 | Teknik katmanlar |
| 2 | Clean | 1 | 1 | 118 | Bağımlılık tersine çevirme |
| 3 | Hexagonal | 1 | 1 | 161 | Portlar ve adapter'lar |
| 4 | Modüler Monolit | 1 | 1 | 138 | Zorlanmış modül sözleşmeleri |
| 5 | Olay Tabanlı | 1 + worker | 1 | 159 | Asenkron bildirim |
| 6 | Mikroservisler | 6 | 5 | 111 | Bağımsız dağıtılabilir birimler |
| 7 | CQRS | 1 | 2 | 130 | Ayrı okuma ve yazma modelleri |

Test sayıları sıralama değildir. Kapsamın nasıl dağıldığını gösterir, kaliteyi değil.

### Ölçülen boyut: Aşama 6 ile Aşama 7

| Metrik | Aşama 6 Mikroservisler | Aşama 7 CQRS |
|---|---:|---:|
| Uygulama dosyaları | 86 | 51 |
| Uygulama satırları (toplam) | 6.691 | 4.401 |
| Uygulama satırları (boş olmayan) | 5.375 | 3.619 |
| Test dosyaları | 18 | 25 |
| Test satırları (toplam) | 2.638 | 2.415 |
| Test satırları (boş olmayan) | 2.079 | 1.846 |
| Testler (toplanan) | 111 | 130 |
| Veritabanı | 5 | 2 |
| Dağıtılabilir birim | 6 | 1 |

Aşama 7, tek dağıtılabilir birim olduğu için Aşama 6'dan daha az uygulama dosyasına sahiptir; ama tutarlılık
ve sınırlar özel kapsam istediği için daha çok test dosyası vardır.

### Katmanlı vs Clean vs Hexagonal (özet)

Katmanlı mimari kodu teknik role göre gruplar ve üst katmanların alt katmanlara bağımlı olmasına izin verir.
Clean mimari bağımlılıkları tersine çevirir, böylece iş kuralları framework içe aktarmaz. Hexagonal aynı
tersine çevirmeyi port ve adapter olarak ifade eder, alternatif sürücüleri ve adapter'ları açık hale getirir.
Aşama 7 bu dersleri yazma tarafında korur: `app/write/domain.py` framework'lerden bağımsızdır ve ödeme
gateway'i bir porttur.

### Modüler Monolit vs Mikroservisler (özet)

Modüler monolit yetenek sınırlarını tek süreç ve tek transaction içinde uygular. Mikroservisler bu sınırları
ağ ve veri sınırlarına dönüştürür; bağımsız dağıtım kazandırır, dağıtık transaction maliyeti çıkarır.
Aşama 7 bu ekseni değiştirmez; her tarafın veriyi nasıl modellendiğini değiştirir.

### Senkron vs asenkron

| Yön | Aşamalar 1-6 senkron yazma | Aşama 7 senkron projeksiyon | Aşama 5 asenkron bildirim |
|---|---|---|---|
| Çağıran sonucu ne zaman görür? | Hemen | Yazma hemen, okuma projeksiyondan sonra | Hemen, e-posta sonra |
| Commit sonrası hata | Tek depoda nadir | Okuma bayat, 503, rebuild | Outbox olmadan olay kaybolabilir |
| Test determinizmi | Yüksek | Yüksek (projeksiyon satır içinde) | Orta |
| Operasyonel mekanizma | Az | Bir rebuild komutu | Broker ve worker |

Aşama 7 kodda senkrondur, ama yazma commit'inden sonra okuma deposu güncellendiği için semantikte nihai
tutarlılık getirir.

### Kuyruk vs olay otobüsü (özet)

Kuyruk bir iş öğesini tek tüketiciye teslim eder; olay otobüsü bir olguyu istediği kadar tüketiciye yayınlar.
Bu aşamadaki projeksiyon olayları sözlük olarak otobüse daha yakındır (aggregate'ler hakkında olgular), ama
doğrudan süreç içi çağrıyla teslim edilir. Aşama 8, komut handler'larını değiştirmeden bunları kalıcı yayınlanmış
olaylara dönüştürebilir.

### CQRS vs CRUD

| Soru | CRUD | CQRS (bu aşama) |
|---|---|---|
| Modeller | Tek | Yazma modeli + okuma modeli |
| Depolama | Tek şema | İki şema, iki veritabanı |
| Okuma yolu | İstekte join ve hesaplama | Önceden şekillenmiş satırlar, join yok |
| Tutarlılık | Tek transaction | Commit, sonra projeksiyon |
| Hata modu | Geçersiz durum reddedilir | Okuma yazmanın gerisinde kalabilir |
| Kurtarma | Geri alma | Projeksiyonu yeniden dene veya rebuild |
| En uygun olduğu yer | Düz CRUD | Karmaşık okumalar, okuma ağırlıklı trafik |

CQRS, event sourcing, broker veya mikroservis gerektirmez. Bu aşama bunu tek süreç ve durum saklayan
entity'lerle kanıtlar.

### CQRS vs Event Sourcing

CQRS **nasıl okuduğunuzu** yazmaktan ayırır. Event sourcing **neyi sakladığınızı** değiştirir: yazma modeli
append-only olay akışına dönüşür ve durum olayların katlanmasıyla türetilir.

| Yön | CQRS (Aşama 7) | Event Sourcing |
|---|---|---|
| Kaynak gerçek | `write_*` tablolarındaki güncel durum | Append-only olay günlüğü |
| Yeniden inşa | Güncel durumu okuma görünümlerine kopyala | Tüm olay geçmişini oynat |
| Tarihsel sorular | Saklanan anlık görüntülerle cevaplanır | Doğal olarak cevaplanır |
| Karmaşıklık | Orta | Yüksek (şema/sürüm evrimi) |
| Birleşim | Tek başına kullanılabilir | Genellikle CQRS ile eşleştirilir |

Bunlar bağımsızdır: event sourcing olmadan CQRS bu aşamadır; ayrı okuma modelleri olmadan event sourcing de
mümkündür. Aşama 8 birleşimi açıklar.

### Saga vs veritabanı transaction'ı (özet)

Veritabanı transaction'ı tek depoda atomiklik sağlar: geri alma her şeyi bozar. Saga, paylaşılan geri alma
olmadığı için bir dizi yerel işlemi telafilerle koordine eder. Aşama 7 checkout'u tek yazma transaction'ında
tutar, bu yüzden saga gerekmez. Aşama 8, dış etkiler ve outbox bu transaction'a katılamadığı için bir saga
getirir.

### Outbox vs doğrudan yayınlama (özet)

Doğrudan yayınlama (burada commit sonrası doğrudan projeksiyon), yazma kalıcı olduktan sonra başarısız
olabilir. Outbox olayı durum değişikliğiyle aynı transaction'da yazar ve worker sonradan yayınlar; "olay
hayatta kaldı mı?" sorgulanabilir bir olguya dönüşür. Aşama 7 açığı bilinçli gösterir; Aşama 8 kapatır.

### Aşama 6'ya göre gerçekten iyileşenler

- altı dağıtılabilir birim ve beş veritabanı yerine tek dağıtılabilir birim ve iki veritabanı;
- okumalar normalize tablolar yerine istemciler için şekillendirildi;
- açık kurtarma komutu olan, yeniden inşa edilebilir okuma modeli;
- tutarlılık ödünleşimleri görünür ve test edilebilir hale geldi.

### Aşama 6'dan zorlaşanlar

- yazma ve okuma ayrı modeller olduğu için değişiklikler iki düzenleme gerektirebilir;
- bayatlık olağanüstü değil, normal bir durum;
- `ProjectionError` adlı yeni bir hata sınıfının istemcilere ve operatörlere anlatılması gerekiyor.

### Dürüst sonuç

Aşama 7 sistemi soyut olarak "daha iyi" yapmaz. Belirli bir takas yapar: ucuzça sorgulanabilen ve
yeniden şekillendirilebilen okuma modelleri karşılığında bir tutarlılık penceresi kabul edersiniz.

---

## 24. İleri Seviye Öğrenme Egzersizleri

1. **Projeksiyonu kuyrukla asenkron yapın.** `Projector.apply()` yerine olayları tüketen bir worker koyun.
   Okuma modelini beklemek zorunda kaldığınızda test setinin nasıl değiştiğini ölçün.
2. **Kalıcı outbox ekleyin.** Olayları aynı transaction'da bir `write_outbox` tablosuna yazın ve oradan
   projekte edin. Commit sonrası çökmede olayın kaybolmadığını kanıtlayın.
3. **Projeksiyon kontrol noktası ekleyin.** Okuma veritabanında işlenen son olay ID'sini saklayın;
   projeksiyonu sıfırdan başlamak yerine sürdürülebilir yapın.
4. **Tek bir uç noktada read-your-writes ekleyin.** Checkout sonrası istemci beklenen sürümü veya sipariş
   ID'sini geçebilsin; okuma görünümü yakalayana kadar bloklayın.
5. **Yeni bir okuma görünümü ekleyin.** Günlük toplamları olan `read_daily_sales` tablosu ve bir
   projeksiyon oluşturun. Hiçbir komut handler'ını değiştirmeyin.
6. **Fan-out'u bilinçli bozun.** Üründen sepete fan-out'u kaldırın ve sepet toplamı testinin başarısız
   olduğunu izleyin. Geri getirin ve hatayı bir paragrafta açıklayın.
7. **Sürüm kolonu getirin.** Yazma aggregate'lerine ve okuma satırlarına `version` ekleyin; mevcut okuma
   sürümünden eski projeksiyon olaylarını yok sayın.
8. **Rebuild'i çevrimiçi yapın.** Eski şemanın yanında yeni bir okuma şeması oluşturun, doldurun, sonra
   canlı tabloları düşürmek yerine adları atomik takas edin.
9. **Sorguların önüne cache koyun.** Aşama 8'de Redis'i `QueryHandlers` önüne yerleştirin; hangi olayın
   hangi anahtarı geçersiz kıldığını tanımlayın.
10. **CQRS'yi materialized view ile karşılaştırın.** Aynı sepet okumasını yazma veritabanında tek bir SQL
    view ile gerçekleyin ve ödünleşimleri listeleyin.
11. **Eşzamanlı projeksiyonu test edin.** Hızlıca iki komut gönderin ve son okuma modelinin son yazma
    modeliyle eşleştiğini doğrulayın.
12. **Zehirli olay ekleyin.** Bir projeksiyonun her seferinde hata vermesini sağlayın ve dead-letter yolu
    tasarlayın.
13. **Tutarlılık penceresini ölçün.** Commit ve projeksiyon zaman damgalarını enstrümanlayın; 1.000 komut
    üzerinde dağılımı yazdırın.
14. **Okuma deposunu bölün.** `read_notifications` tablosunu ikinci bir engine'e taşıyın ve hangi kodun
    değiştiğini gösterin.
15. **CQRS aleyhine tartışın.** Bu sistem için Aşama 4'ü öneren kısa bir tasarım notu yazın ve fikrinizi
    değiştirecek kanıtları adlandırın.
16. **Event sourcing ile birleştirin.** Yazma aggregate'lerini olay akışları olarak saklayın ve yeniden
    inşada hem yazma anlık görüntüsünü hem okuma görünümlerini olaylardan türetin.
17. **Hata tablosunu çizin.** Testleri okumadan önce iki deponun hangi yollardan ayrışabileceğini listeleyin;
    sonra hangilerinin bu aşamada zaten kapsandığına bakın.
18. **API sürümü ekleyin.** `/api/v1` bozulmadan daha zengin bir okuma DTO'suyla `/api/v2/cart` tanıtın.

---

## Özet

Aşama 7, yanıltıcı derecede basit bir sorunun cevabını değiştirir: *model ne için?*

```text
Komutlar ve sorgular için tek model  ->  gerçek için yazma modeli, ekranlar için okuma modeli
Tek veritabanı                       ->  farklı şekillere sahip iki veritabanı
Her GET'te join                      ->  önceden hesaplanmış okuma satırları
Tek kurtarma yolu olarak geri alma   ->  projeksiyon yeniden denemesi ve rebuild
Örtük tutarlılık                     ->  açık, test edilebilir bir tutarlılık penceresi
```

Getirdiği şeyler:

```text
cevaptan geriye doğru tasarlanmış okuma şekilleri
iş değişmezleri için tek ve tartışmasız bir ev
türetilmiş veri için idempotent kurtarma komutu
Aşama 8'in outbox ve saga'sı için doğal ekleme noktası
önceki her aşamayla aynı on dokuz genel işlem
```

Faturayı da görünür kılar:

```text
bakımı gereken iki model
okumanın yazmanın gerisinde kaldığı bir pencere
"yazma başardı, okuma başarmadı" anlamına gelen bir 503
operatörlerin bilmesi gereken bir rebuild komutu
```

> CQRS, CRUD'un bir yükseltmesi değildir. Okumaların bağımsız olarak şekillendirilebilmesi, evrilmesi ve
> ölçeklenmesi için ikinci bir modelin bedelini ödeme kararıdır. Aşama 7 ödemeyi gösterir; Aşama 8 outbox,
> idempotency, saga ve önbelleklemeyle dayanıklılık borcunu ödemeye başlar.

---

## Buradan Başlayın

⬅️ [Aşama 6 - Mikroservisler](../06-microservices/README.tr.md)  •  [Laboratuvar Ana Sayfası](../README.tr.md)  •  [English](README.md)

**Sonraki:** [Aşama 8 - İleri Desenler](../08-advanced-patterns/README.tr.md).
