# Aşama 1 — Katmanlı Mimari (Layered Architecture)

**FastAPI, SQLAlchemy, Pydantic ve SQLite** ile geliştirilmiş eğitim amaçlı bir E-Ticaret / Sipariş Yönetimi API'si.

Bu, Software Architecture Learning Lab'in ilk uygulamasıdır. Bilinçli olarak klasik bir **katmanlı mimari**
kullanır: en üstte HTTP router'ları, altında iş servisleri, onların altında repository'ler ve en altta ORM
modelleri.

Amaç en çok özelliği eklemek değil. Amaç, **kodun nereye ait olduğunu, hangi katmanın hangisine bağımlı
olabileceğini ve bu sınırlar ihlal edildiğinde ne olduğunu** anlamaktır.

---

## İçindekiler

1. [Ne İnşa Ediyoruz?](#1-ne-i̇nşa-ediyoruz)
2. [Bu Mimari / Desen Hangi Problemi Çözüyor?](#2-bu-mimari--desen-hangi-problemi-çözüyor)
3. [Mimari Nedir?](#3-mimari-nedir)
4. [Mimari Diyagramı](#4-mimari-diyagramı)
5. [Klasör Yapısı](#5-klasör-yapısı)
6. [Kullanılan Teknolojiler](#6-kullanılan-teknolojiler)
7. [Bu Teknolojileri Neden Seçtik?](#7-bu-teknolojileri-neden-seçtik)
8. [Önemli Kavramlar](#8-önemli-kavramlar)
9. [Bir İstek Uygulamadan Nasıl Geçer?](#9-bir-i̇stek-uygulamadan-nasıl-geçer)
10. [Adım Adım Çalışma Akışı](#10-adım-adım-çalışma-akışı)
11. [Önemli Kod Dosyalarının Açıklaması](#11-önemli-kod-dosyalarının-açıklaması)
12. [Veritabanı Tasarımı](#12-veritabanı-tasarımı)
13. [API Uç Noktaları ve Örnek İstekler](#13-api-uç-noktaları-ve-örnek-i̇stekler)
14. [Örnek Yanıtlar](#14-örnek-yanıtlar)
15. [Hata Yönetimi](#15-hata-yönetimi)
16. [Test Stratejisi](#16-test-stratejisi)
17. [Yerelde Nasıl Çalıştırılır?](#17-yerelde-nasıl-çalıştırılır)
18. [Sık Yapılan Hatalar](#18-sık-yapılan-hatalar)
19. [Avantajlar](#19-avantajlar)
20. [Dezavantajlar](#20-dezavantajlar)
21. [Bu Mimariyi Ne Zaman Kullanmalıyız?](#21-bu-mimariyi-ne-zaman-kullanmalıyız)
22. [Bu Mimariyi Ne Zaman KULLANMAMALIYIZ?](#22-bu-mimariyi-ne-zaman-kullanmamaliyiz)
23. [Önceki Uygulamalarla Karşılaştırma](#23-önceki-uygulamalarla-karşılaştırma)
24. [İleri Öğrenme Egzersizleri](#24-i̇leri-öğrenme-egzersizleri)

---

## 1. Ne İnşa Ediyoruz?

Şu iş yeteneklerine sahip bir sipariş yönetimi arka ucu:

| Yetenek | Ne yapar |
|---|---|
| Müşteriler | Müşteri oluşturma, okuma ve kısmi güncelleme. Her müşterinin bir sepeti vardır. |
| Ürünler | Ürün oluşturma, listeleme, arama, okuma ve güncelleme; yönetici olarak stok belirleme. |
| Sepet | Ürün ekleme, aynı ürünü birleştirme, adet değiştirme, ürün çıkarma, toplam hesaplama. |
| Ödeme (checkout) | Sepeti siparişe dönüştürme, fiyatları dondurma, stok ayırma ve ödemeyi simüle etme. |
| Ödemeler | Simüle sağlayıcı: onaylama veya reddetme, sağlayıcı referansını saklama, simüle iade. |
| Siparişler | Sipariş detayı, müşteri geçmişi, iptal, karşılama (fulfilment) durumu güncellemeleri. |
| Stok | Atomik stok ayırma, red/iptal sonrası stoğu geri verme, fazla satışı engelleme. |
| Bildirimler | Veritabanında saklanan ve API'den okunabilen simüle e-postalar. |

### Ödeme simülasyonu kuralı

**Gerçek bir ödeme sağlayıcısı yoktur.** Simüle sağlayıcı, sonu `0002` ile biten kart numaralarını reddeder,
diğerlerini onaylar:

```
4242 4242 4242 4242  -> onaylandı
4000 0000 0000 0002  -> reddedildi
```

Bu, ağ çağrısı olmadan tekrarlanabilir demo ve test sağlar.

### Kapsam sınırları (önemli)

Bu aşama bilinçli olarak kimlik doğrulama, yetkilendirme, gerçek e-posta, arka plan işleri, önbellekleme,
mesaj kuyruğu, migration veya birden fazla servis içermez. Bunlar, net bir amaca hizmet edecekleri sonraki
aşamalara aittir. Aşama 1, tek oturumda okunabilecek kadar küçük kalmalıdır.

---

## 2. Bu Mimari / Desen Hangi Problemi Çözüyor?

Katmanlı mimaride asıl soru şudur: **"Bu kod nereye gider?"**

Küçük bir uygulamada her şeyi route handler'a koymak caziptir:

```python
# BUNU YAPMAYIN — Aşama 1'in önlemek için var olduğu anti-pattern
@app.post("/orders")
def create_order(customer_id: int, payload: dict, db: Session = Depends(get_db)):
    cart = db.execute("SELECT ...").all()
    total = sum(item["price"] * item["quantity"] for item in cart)
    card = payload["card_number"]
    if card.endswith("0002"):
        return {"error": "declined"}
    db.execute("UPDATE products SET stock = stock - 1 ...")
    db.execute("INSERT INTO orders ...")
    send_email(customer_id, "Order created")
    db.commit()
    return {"ok": True}
```

Bu tam olarak bir kez çalışır — ta ki şunlara ihtiyaç duyana kadar:

- aynı use case'i bir arka plan worker'ından veya CLI'den çağırmak,
- checkout mantığını HTTP olmadan bir testte kullanmak,
- SQLite'tan PostgreSQL'e geçmek,
- e-postayı mesaj kuyruğuyla değiştirmek,
- tutarlı hatalar döndürmek,
- transaction'ın sahibinin kim olduğunu anlamak,
- veya iki isteğin aynı son ürünü satmasını engellemek.

Katmanlı mimari bu sorumlulukları açık katmanlara ayırır:

| Problem | Katmanlı cevap |
|---|---|
| HTTP detayları iş kurallarına karışmış | Router HTTP'yi ayrıştırır, service iş kurallarına karar verir |
| SQL kod tabanına dağılmış | Repository'ler sorguların sahibidir |
| İş mantığı HTTP olmadan test edilemiyor | Service testleri servisi doğrudan çağırır |
| Tutarsız istek/yanıt şekilleri | Pydantic şemaları DTO'ları tanımlar |
| Belirsiz transaction sınırları | `commit()` servislerin sorumluluğundadır |
| Ödeme/e-posta sağlayıcıları koda gömülü | Sağlayıcılar dependency injection ile verilir |

Her şeyi çözmez. Service katmanı hâlâ SQLAlchemy `Session`'ını bilir ve ORM modelleri iş nesneleridir.
Bu sınırlamalar tam olarak Clean Architecture ve Hexagonal Architecture'ın sonraki aşamalarda ele aldığı
konulardır.

---

## 3. Mimari Nedir?

### Katmanlar

| Katman | Konum | Sorumluluk | Bağımlı olabilir |
|---|---|---|---|
| API / Sunum | `app/api/` | HTTP yönlendirme, durum kodları, dependency wiring, hata çevirisi | Servisler, şemalar |
| Service / Uygulama | `app/services/` | Use case'ler, iş kuralları, orkestrasyon, transaction'lar | Repository'ler, modeller, şemalar, gateway |
| Repository / Kalıcılık | `app/repositories/` | SQLAlchemy sorguları, eager loading, atomik stok güncellemeleri | Modeller, session |
| Model / Veri | `app/models/` | Tablolar, ilişkiler, kısıtlar, türetilmiş okuma özellikleri | SQLAlchemy |
| DTO'lar | `app/schemas/` | İstek doğrulama ve yanıt serileştirme | Pydantic, enum'lar |

### Bağımlılık kuralı

Bağımlılıklar **aşağıya** doğrudur:

```
api  ->  services  ->  repositories  ->  models  ->  database
             \_____________________________/
                    schemas (DTOs)
```

- Bir repository asla bir service'i import etmez.
- Bir service asla FastAPI, `Request`, `HTTPException` veya `APIRouter` import etmez.
- Bir router asla SQL yazmaz ve asla transaction commit etmez.
- Modeller asla service veya router import etmez.

Bu, dil tarafından değil, konvansiyonla korunur. Import grafiği `grep` ile incelenebilecek kadar basittir;
disiplin dersin bir parçasıdır.

### Her katman ne bilir?

```
Router                HTTP'yi, Pydantic DTO'larını, servis metod imzalarını bilir
Service               use case'leri, repository'leri, ORM entity'lerini, transaction'ları bilir
Repository            SQLAlchemy sorgularını, entity'leri, Session'ı bilir
Model                 kolonları, kısıtları, ilişkileri bilir
NotificationService   e-posta metnini ve bildirim kalıcılığını bilir
SimulatedGateway      sahte ödeme kurallarını bilir
```

### Aşama 1'deki bilinçli basitleştirmeler

1. **ORM modelleri aynı zamanda iş entity'leridir.** Ayrı bir domain modeli yoktur.
2. **Pydantic şemaları aynı zamanda servis DTO'larıdır.** HTTP sözleşmesi ile servis girdisi aynı nesnedir.
3. **Servisler bir SQLAlchemy `Session` alır.** Commit etmek için buna ihtiyaçları vardır.
4. **Repository'ler somut sınıflardır, arayüz değildir.** Alt sınıflama olmadan değiştirilemezler.
5. **Bildirimler ve ödemeler siparişle aynı transaction içinde çalışır.** Simülasyon için pratiktir ama
   üretimde bir tasarım kokusudur; sonraki aşamalar bunu düzeltir.

Bu basitleştirmeleri soyutlamaların arkasına saklamak yerine görünür tutuyoruz. Aşama 2, domain'in framework
ve veritabanından bağımsız olması gerektiğinde neyin değiştiğini gösterecek.

---

## 4. Mimari Diyagramı

### Katman diyagramı

```mermaid
flowchart TB
    Client[HTTP client / Swagger UI] --> API

    subgraph API["API layer — app/api"]
        Routers[FastAPI routers]
        Deps[Dependency wiring<br/>deps.py]
        Errors[Exception → HTTP<br/>errors.py]
    end

    subgraph Services["Service layer — app/services"]
        CustomerS[CustomerService]
        ProductS[ProductService]
        CartS[CartService]
        OrderS[OrderService]
        NotifyS[NotificationService]
        Gateway[SimulatedPaymentGateway]
    end

    subgraph Repos["Repository layer — app/repositories"]
        CustomerR[CustomerRepository]
        ProductR[ProductRepository]
        CartR[CartRepository]
        OrderR[OrderRepository]
        PaymentR[PaymentRepository]
        NotifyR[NotificationRepository]
    end

    subgraph Data["Model layer — app/models"]
        Models[SQLAlchemy models<br/>constraints + relationships]
    end

    DB[(SQLite<br/>ecommerce.db)]

    API --> Services
    Services --> Repos
    Repos --> Models
    Models --> DB
    OrderS --> Gateway
    OrderS --> NotifyS

    Schemas[Pydantic schemas<br/>request / response DTOs] -.-> API
    Schemas -.-> Services
```

### Bağımlılık yönü

```mermaid
flowchart LR
    A[api] --> S[services]
    S --> R[repositories]
    R --> M[models]
    S -. uses .-> SC[schemas]
    A -. uses .-> SC
    A -. must not .-> R
    S -. must not .-> A
    R -. must not .-> S
```

Kesikli "must not" okları önemli olanlardır. Bunlardan birine ihtiyaç duyarsanız, muhtemelen bir sorumluluğu
yanlış katmana koymuşsunuzdur.

---

## 5. Klasör Yapısı

```text
01-layered-architecture/
├── app/
│   ├── __init__.py
│   ├── main.py                    # app factory, lifespan, router registration
│   ├── config.py                  # pydantic-settings: DATABASE_URL, environment
│   ├── database.py                # engine, SessionLocal, Base, get_db, init_db
│   ├── money.py                   # Decimal <-> integer cents helpers
│   │
│   ├── models/
│   │   ├── __init__.py            # imports every model so mappers configure
│   │   ├── base.py                # TimestampMixin + utc_now
│   │   ├── types.py               # UTCDateTime for SQLite
│   │   ├── enums.py               # OrderStatus, PaymentStatus, NotificationType
│   │   ├── customer.py
│   │   ├── product.py
│   │   ├── cart.py
│   │   ├── order.py
│   │   ├── payment.py
│   │   └── notification.py
│   │
│   ├── schemas/
│   │   ├── common.py              # Page[T], error envelope
│   │   ├── customer.py
│   │   ├── product.py
│   │   ├── cart.py
│   │   ├── payment.py
│   │   ├── order.py
│   │   └── notification.py
│   │
│   ├── repositories/
│   │   ├── customer_repository.py
│   │   ├── product_repository.py  # includes atomic stock UPDATEs
│   │   ├── cart_repository.py
│   │   ├── order_repository.py    # includes compare-and-set status changes
│   │   ├── payment_repository.py
│   │   └── notification_repository.py
│   │
│   ├── services/
│   │   ├── exceptions.py          # framework-independent business errors
│   │   ├── order_rules.py         # pure status transition rules
│   │   ├── payment_gateway.py     # simulated provider
│   │   ├── customer_service.py
│   │   ├── product_service.py
│   │   ├── cart_service.py
│   │   ├── order_service.py       # the checkout/cancel use cases
│   │   └── notification_service.py
│   │
│   └── api/
│       ├── deps.py                # composition root (manual DI)
│       ├── errors.py              # exception handlers
│       └── routers/
│           ├── customers.py
│           ├── products.py
│           ├── carts.py
│           ├── orders.py
│           ├── notifications.py
│           └── health.py
│
├── tests/
│   ├── conftest.py                # in-memory SQLite, TestClient, service fixtures
│   ├── helpers.py                 # HTTP test helpers
│   ├── unit/                      # money, rules, service tests, inventory
│   └── api/                       # HTTP-level tests
│
├── README.md                      # this file
├── README.tr.md                   # Turkish version
├── requirements.txt
├── pytest.ini
└── .env.example
```

---

## 6. Kullanılan Teknolojiler

| Teknoloji | Test edilen sürüm | Bu aşamadaki amacı |
|---|---|---|
| Python | 3.14.10 (hedef 3.12+) | Dil çalışma zamanı |
| FastAPI | 0.163.1 | HTTP framework, DI, OpenAPI dokümantasyonu |
| Uvicorn | 0.54.0 | ASGI sunucusu |
| SQLAlchemy | 2.1.8 | ORM, session'lar, repository'ler |
| SQLite | Python ile gelir | Sıfır kurulum gerektiren ilişkisel veritabanı |
| Pydantic | 2.14.3 | DTO'lar, doğrulama, serileştirme |
| pydantic-settings | 2.16.3 | Ortam değişkeni tabanlı konfigürasyon |
| email-validator | 2.4.0 | `EmailStr` doğrulaması |
| Pytest | 8.4.2 | Test çalıştırıcı |
| HTTPX / TestClient | 0.28.1 | Süreç içi HTTP testleri |

### Bilinçli olarak bulunmayan teknolojiler

| Teknoloji | Neden burada yok |
|---|---|
| Alembic | `create_all()` ilk aşamayı katmanlamaya odaklar. Şema evrimi dersin parçası olduğunda migration'lar zorunlu hale gelir. |
| PostgreSQL | Aynı SQLAlchemy kodu PostgreSQL ile de çalışır; SQLite kurulum sürtünmesini kaldırır. |
| Redis | Aşama 1'de çözülecek bir önbellekleme problemi yok. |
| RabbitMQ | Senkron bir monolitin henüz asenkron bir sınırı yok. |
| Docker | Lab'dan açıkça çıkarıldı; her şey yerel bir Python süreci olarak çalışır. |

---

## 7. Bu Teknolojileri Neden Seçtik?

**Flask veya Django yerine FastAPI**

- FastAPI kutudan çıktığı gibi tipli istek/yanıt modelleri ve dependency injection verir.
- `/docs` üzerindeki OpenAPI arayüzü, frontend yazmadan API'yi keşfetmeyi sağlar.
- Django, göstermek istediğimiz katmanlamayı gizleyen bir ORM, admin ve uygulama yapısı getirirdi.
- Flask, doğrulama, dokümantasyon ve DI'yi elle kurmamızı gerektirir; bu da gürültü ekler.

**Ham SQL yerine SQLAlchemy**

- Repository'ler gerçek SQL kavramlarını (transaction'lar, kısıtlar, `UPDATE ... WHERE`) hâlâ gösterir, ama
  ORM eşleme ve ilişkileri üstlenir.
- `Session`, "istek başına bir transaction" fikrini somutlaştırır.
- Aynı repository kodu, URL ve sürücü değiştirilerek PostgreSQL'e taşınabilir.

**Async yerine senkron SQLAlchemy**

Async, katmanlamadan bağımsız bir performans konusudur. `AsyncSession`, greenlet semantiği, async fixture'lar
ve async test istemcileri ekler; bunlar ilk aşamaya hâkim olurdu. Senkron endpoint'ler FastAPI'nin thread
pool'unda çalışır ve bu iş yükü için fazlasıyla yeterlidir. Sonraki bir aşama, somut bir gerekçe olduğunda
async'i getirebilir.

**PostgreSQL yerine SQLite**

- Kurulum, kimlik bilgisi, Docker yok.
- `PRAGMA` etkinleştirildiğinde foreign key'ler desteklenir (bunu her bağlantıda yapıyoruz).
- Temiz bir başlangıç istediğinizde veritabanı dosyasını silmek kolaydır.
- SQLite yazmaları serileştirir, bu yüzden eşzamanlılık demoları sınırlıdır. Bu burada kabul edilebilir;
  atomik `UPDATE ... WHERE stock >= :quantity` deseni yine de doğru şekilde gösterilir.

**Float yerine tam sayı kuruş (cents)**

İkili kayan noktada `0.1 + 0.2 != 0.3`. Fiyatlar tam olmalıdır. SQLite'ta ayrıca tam `DECIMAL` depolama
sınıfı yoktur, yani `129.90`'ı float olarak saklamak sessizce kayıplı olurdu. `12990` saklıyoruz ve API
sınırında `Decimal` sunuyoruz.

**DTO olarak Pydantic şemaları**

Küçük katmanlı bir uygulamada, HTTP doğrulaması ve servis girdisi için tek bir Pydantic modeli kullanmak,
henüz hiçbir şey öğretmeyecek bir eşleme katmanını kaldırır. Ödünleşim — servis API'sinin HTTP sözleşmesine
bağlı olması — [Dezavantajlar](#20-dezavantajlar) bölümünde belgelenmiştir ve Aşama 2'de düzeltilir.

**Dependency injection container yok**

`app/api/deps.py` içinde açık wiring okunabilir ve hata ayıklanabilirdir. Bir container nesne grafiğini
gizlerdi; oysa bir öğrencinin görmesi gereken tam olarak budur.

---

## 8. Önemli Kavramlar

### Sorumlulukların Ayrılığı (Separation of Concerns)

Her katman tek bir tür soruyu yanıtlar:

- **API:** "Bu istek hangi HTTP durum kodunu ve JSON şeklini üretmeli?"
- **Service:** "Bu işlem izinli mi ve birlikte ne olması gerekiyor?"
- **Repository:** "Bu aggregate'i nasıl yükler veya kaydederim?"
- **Model:** "Şema nedir ve veritabanı hangi değişmezleri (invariant) uygular?"

### Repository Deseni

Bir repository, kalıcılık detaylarını niyet anlatan metodların arkasına saklar:

```python
# app/repositories/product_repository.py
def try_decrement_stock(self, product_id: int, quantity: int) -> bool:
    statement = (
        update(Product)
        .where(
            Product.id == product_id,
            Product.is_active.is_(True),
            Product.stock_quantity >= quantity,
        )
        .values(stock_quantity=Product.stock_quantity - quantity)
        .execution_options(synchronize_session="fetch")
    )
    return self.db.execute(statement).rowcount == 1
```

Metod adı iş operasyonunu tanımlar. Çağıran, bunun koşullu bir `UPDATE` olduğunu bilmek zorunda değildir.
Burada **olmayanlara** dikkat edin: commit yok, ödeme yok, "stok azsa e-posta gönder" yok.

Bilinçli olarak **generic bir `BaseRepository[T]` yoktur**. Generic CRUD repository'leri `get_all`,
`update_any` gibi metodlara ve sızdıran soyutlamalara davet eder; ayrıca sorgu niyetini gizler. Somut
repository'ler daha uzundur ama daha nettir.

### Dependency Injection

FastAPI nesne grafiğini istek anında çözer:

```python
# app/api/deps.py
def get_order_service(
    db: Session = Depends(get_db),
    gateway: SimulatedPaymentGateway = Depends(get_payment_gateway),
) -> OrderService:
    return OrderService(
        db=db,
        customers=CustomerRepository(db),
        products=ProductRepository(db),
        carts=CartRepository(db),
        orders=OrderRepository(db),
        payments=PaymentRepository(db),
        notifications=NotificationService(
            NotificationRepository(db), CustomerRepository(db)
        ),
        gateway=gateway,
    )
```

Faydaları:

- Router'lar bağımlılıklarını kurmaz.
- Testler modül global'lerini patch'lemeden `get_db` veya `get_payment_gateway`'i override edebilir.
- Composition root tek dosyadır, yani nesne grafiği incelenmesi kolaydır.

### DTO'lar (Data Transfer Objects)

`CustomerCreate`, `CustomerUpdate`, `ProductRead`, `OrderRead` ve `Page[T]` DTO'lardır. Bunlar:

- girdiyi HTTP sınırında doğrular,
- çıktıyı tutarlı serileştirir,
- ORM entity'lerini JSON sözleşmesinin dışında tutar.

`Page[T]` generic bir Pydantic modelidir:

```python
class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int
```

### Service katmanı ve transaction sınırları

Transaction'ın sahibi servislerdir. Repository'ler `add()` / `execute()` çağırır ve `flush()` yapabilir, ama
asla `commit()` yapmaz. Örneğin checkout bir sipariş oluşturur, stok ayırır, ödeme oluşturur, sepeti
temizler ve bildirim yazar — hepsi tek transaction içinde, `OrderService.create` tarafından bir kez commit
edilir.

Servis `commit()` öncesi hata fırlatırsa, `get_db` session'ı kapatır ve SQLAlchemy rollback yapar. Ödeme
reddedilirse, servis red kaydını görebilmek için bilinçli olarak hata fırlatmadan önce commit eder; böylece
red, sipariş geçmişinde görünür.

### Atomik stok ayırma

Klasik hata check-then-act'tir:

```python
if product.stock_quantity >= quantity:      # iki istek de geçebilir
    product.stock_quantity -= quantity      # ikisi de düşer -> fazla satış
```

Hakem veritabanı olmalıdır:

```sql
UPDATE products
SET stock_quantity = stock_quantity - :quantity
WHERE id = :id
  AND is_active = 1
  AND stock_quantity >= :quantity;
```

`rowcount == 0` ise yarışı başkası kazandı. Servis tüm use case'i rollback eder.

### Fiyatları dondurma (snapshot)

`order_items` tablosu `product_name`, `unit_price_cents` ve `line_total_cents` saklar. Ürün fiyatı yarın
değişirse, geçmiş siparişler değişmemelidir. Ürün satırı bir *referanstır*, geçmiş fiyatların doğruluk
kaynağı değildir.

### Para birimi olarak minor unit

Veritabanı `price_cents` ve `total_cents` saklar. API `"129.90"` gibi `Decimal` değerler sunar. Dönüşüm
`app/money.py` içinde merkezileştirilmiştir; `to_cents` kesirli kuruşu reddeder.

### Hata çevirisi

Servisler framework'ten bağımsız istisnalar fırlatır:

```python
raise ConflictError(
    "Cart is empty",
    details={"reason": "empty_cart", "customer_id": customer_id},
)
```

Bir `ConflictError`'ın HTTP 409 olduğunu yalnızca `app/api/errors.py` bilir. Bu, servisi yeniden
kullanılabilir kılar ve HTTP sözlüğünü iş kodundan uzak tutar.

### Eager loading ve N+1 problemi

Bir sepeti serileştirirken her item kendi ürününe ihtiyaç duyar. Lazy loading her item için bir sorgu
çalıştırırdı. Repository tüm grafiği baştan yükler:

```python
select(Cart)
.options(selectinload(Cart.items).selectinload(CartItem.product))
.where(Cart.customer_id == customer_id)
```

Aynı fikir sipariş item'ları ve ödemeler için de geçerlidir.

### UTC zaman damgaları

SQLite'ın timezone farkındalıklı datetime tipi yoktur. `app/models/types.py`, naive UTC saklayan ve
timezone farkındalıklı UTC döndüren `UTCDateTime` tanımlar. Bu yüzden API zaman damgalarını tutarlı şekilde
`Z` ile serileştirir.

---

## 9. Bir İstek Uygulamadan Nasıl Geçer?

### Checkout: `POST /api/v1/customers/1/orders`

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant R as Order Router
    participant D as deps.py
    participant S as OrderService
    participant CR as CartRepository
    participant OR as OrderRepository
    participant PR as ProductRepository
    participant P as PaymentRepository
    participant G as SimulatedPaymentGateway
    participant N as NotificationService
    participant DB as SQLite

    C->>R: POST /customers/1/orders + payment DTO
    R->>D: Depends(get_order_service)
    D-->>R: OrderService + Session + repositories + gateway
    R->>S: create(customer_id=1, payload)
    S->>CR: get_by_customer(1)
    CR->>DB: SELECT cart + items + products
    DB-->>CR: rows
    CR-->>S: Cart aggregate

    S->>S: validate customer, cart, active products, stock
    S->>S: snapshot names/prices, compute total_cents
    S->>OR: add(order PENDING)
    S->>DB: flush (assign order id)

    loop each line
        S->>PR: try_decrement_stock(product_id, qty)
        PR->>DB: UPDATE ... WHERE stock >= qty
        DB-->>PR: rowcount 0 or 1
        PR-->>S: bool
    end

    S->>P: add(payment PENDING)
    S->>G: charge(amount, card, order ref)
    G-->>S: PaymentResult

    alt payment approved
        S->>S: payment SUCCESS, order CONFIRMED
        S->>CR: clear(cart)
        S->>N: notify_order_created()
        N->>DB: INSERT notification
        S->>DB: COMMIT
        S-->>R: Order
        R-->>C: 201 Created + OrderRead
    else payment declined
        S->>S: payment FAILED, order PAYMENT_FAILED
        S->>PR: restore stock
        S->>DB: COMMIT failure state
        S-->>R: raise PaymentDeclinedError
        R-->>C: 402 Payment Required + error envelope
    end
```

### Bir okuma isteği: `GET /api/v1/products?search=keyboard`

1. FastAPI query string'den `limit`, `offset`, `search` ve `is_active` değerlerini doğrular.
2. `get_product_service`, istek kapsamlı bir session ile `ProductService` kurar.
3. `ProductService.list`, `ProductRepository.list`'e devreder.
4. Repository sayfa için tek filtrelenmiş sorgu, toplam için bir `COUNT` sorgusu kurar.
5. Router her ORM `Product`'ı `ProductRead`'e çevirir ve `Page[ProductRead]` içine sarar.
6. Response model `Decimal` fiyatları string olarak serileştirir.

Router'ın iş kuralı içermediğine, servisin HTTP kavramı içermediğine dikkat edin.

### Bu mimarinin önlediği anti-pattern

Checkout mantığı router'da yaşasaydı, bir arka plan worker'ı onu kullanamazdı, bir servis testi HTTP
istemcisine ihtiyaç duyardı ve transaction sınırı framework kodunda gizlenirdi. Katmanlı versiyon biraz
daha uzundur, ama use case bir script'ten çağrılabilir:

```python
order = order_service.create(customer_id=1, payload=order_create)
```

Kazanç budur.

---

## 10. Adım Adım Çalışma Akışı

### Uygulama başlangıcı

1. `uvicorn app.main:app`, `app/main.py`'yi import eder.
2. `create_app()` logging'i yapılandırır, hata handler'larını kaydeder ve router'ları `/api/v1` altına ekler.
3. ASGI lifespan başlar ve `init_db()` çağırır.
4. `init_db()` her mapper'ın kayıtlı olması için `app.models`'u import eder, sonra
   `Base.metadata.create_all()` çalıştırır.
5. SQLite, `ecommerce.db` yoksa oluşturur.

### Mutlu yol checkout

1. İstemci müşteri oluşturur. `CustomerService` e-postayı normalize eder, benzersizliği kontrol eder,
   müşteriyi **ve boş sepetini** oluşturur, sonra commit eder.
2. İstemci ürün oluşturur. `ProductService` `"129.90"` değerini 12990 kuruşa çevirir ve commit eder.
3. İstemci sepete iki adet ekler. `CartService` ürünü ve güncel stoğu doğrular, gerekirse mevcut satırla
   birleştirir, commit eder ve sepeti eager-load edilmiş item'larla yeniden yükler.
4. İstemci sepeti kart numarasıyla checkout'a gönderir.
5. `OrderService.create` sepeti doğrular, fiyatları dondurur, `PENDING` sipariş oluşturur ve flush eder.
6. Her satır için `ProductRepository.try_decrement_stock` çağırır. Koşullu update fazla satışı engeller.
7. `PENDING` ödeme oluşturur, simüle gateway'i çağırır ve sonucu alır.
8. Onayda: ödeme `SUCCESS`, sipariş `CONFIRMED` olur, sepet temizlenir, simüle bildirim satırı eklenir ve
   tek `COMMIT` her şeyi kalıcı hale getirir.
9. Router `OrderRead`'i serileştirir ve `201` döndürür.

### Reddedilen ödeme

1–7 aynıdır. Gateway `card_declined` döndürür.

8. Ödeme `FAILED`, sipariş `PAYMENT_FAILED` olur, önceden ayrılan stok geri verilir ve başarısızlık durumu
   commit edilir.
9. Servis `PaymentDeclinedError` fırlatır.
10. `app/api/errors.py` bunu hata detaylarında `order_id` ve `reason` ile `402`'ye çevirir.
11. Sepet korunur, böylece müşteri başka bir kartla tekrar deneyebilir (tekrar deneme bir egzersizdir,
    endpoint değildir).

### İptal

1. `OrderService.cancel` siparişi yükler ve `CONFIRMED` olduğunu kontrol eder.
2. Compare-and-set update yapar: `UPDATE orders SET status='CANCELLED' WHERE id=:id AND
   status='CONFIRMED'`.
3. Update sıfır satır etkilerse, başka bir istek siparişi çoktan değiştirmiştir; `409` döndür.
4. Her sipariş item'ı için stok artırılır.
5. Simüle gateway ödemeyi iade eder ve durumu `REFUNDED` olur.
6. `ORDER_CANCELLED` bildirimi kaydedilir.
7. Commit; router güncel siparişi döndürür.

### Karşılama durumu

`PATCH /orders/{id}/status` yalnızca `CONFIRMED -> SHIPPED -> DELIVERED` geçişine izin verir. İptal bu
endpoint'ten yapılamaz çünkü finansal ve stok yan etkileri vardır; kendi use case'i vardır.

---

## 11. Önemli Kod Dosyalarının Açıklaması

| Dosya | Sorumluluk | Neden var |
|---|---|---|
| `app/main.py` | App factory, lifespan, router kaydı | Uygulama kurulumunu tek yerde tutar; testler DDL'i kapatabilir |
| `app/database.py` | Engine, session factory, `get_db`, `init_db` | Bağlantı ve transaction yaşam döngüsü için tek yer |
| `app/money.py` | Kuruş dönüşümü | Kayan nokta para hatalarını önler |
| `app/models/types.py` | `UTCDateTime` | SQLite timezone'u düşürür; bu tutarlı sözleşmeyi geri getirir |
| `app/models/*.py` | Tablolar, kısıtlar, ilişkiler | Veritabanı değişmezleri ve aggregate şekli |
| `app/schemas/*.py` | Doğrulama ve yanıt şekilleri | Kararlı HTTP sözleşmesi, generic sayfalama |
| `app/repositories/product_repository.py` | Ürün sorguları + atomik stok güncellemeleri | Fazla satışa dayanıklı SQL'i kapsüller |
| `app/repositories/order_repository.py` | Sipariş sorguları + compare-and-set durum | Eşzamanlı çift geçişi engeller |
| `app/services/order_service.py` | Checkout, iptal, durum, geçmiş | Çekirdek use case'ler ve transaction sınırı |
| `app/services/cart_service.py` | Sepet kuralları | Birleştirme, stok doğrulama, toplamlar |
| `app/services/exceptions.py` | İş hatası sözlüğü | Servislerde HTTP bağımlılığı yok |
| `app/services/order_rules.py` | Saf geçiş haritası | Veritabanı ve HTTP olmadan test edilebilir |
| `app/services/payment_gateway.py` | Simüle sağlayıcı | Deterministik onay/red davranışı |
| `app/services/notification_service.py` | Oluşturulan simüle e-postalar | API üzerinden gözlemlenebilir yan etkiler |
| `app/api/deps.py` | Composition root | Açık nesne grafiği ve test override noktaları |
| `app/api/errors.py` | İstisna → HTTP eşlemesi | Tutarlı hatalar, sızıntı yok |
| `app/api/routers/*.py` | HTTP çevirisi | İnce controller'lar |

### Session dependency'si

```python
def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```

`Session.close()` commit edilmemiş transaction'ı rollback eder. Checkout ortasında fırlatılan bir
`ConflictError`'ın arkasında kısmi sipariş bırakmamasının nedeni budur.

Session factory'de `expire_on_commit=False` ayarlıdır, böylece `commit()` öncesi yüklenen nesneler
commit sonrası da serileştirilebilir. Repository'ler yine de ilişkileri eager-load eder; serileştirme
sırasında beklenmedik sorguları önlemek için.

### Checkout transaction'ı

```python
try:
    order = Order(...)
    self.orders.add(order)
    self.db.flush()

    for product, quantity in lines:
        if not self.products.try_decrement_stock(product.id, quantity):
            raise ConflictError(...)

    payment = Payment(...)
    self.payments.add(payment)
    self.db.flush()

    result = self.gateway.charge(...)

    if not result.success:
        ...
        self.db.commit()
        raise PaymentDeclinedError(order_id=order.id, reason=reason)

    ...
    self.db.commit()
except PaymentDeclinedError:
    raise
except Exception:
    self.db.rollback()
    raise
```

Geniş `except Exception: rollback` küçük bir transaction korumasıdır. Başarısız bir use case'in session'ı
kirli bırakmamasını sağlar. Ödeme reddi dalı özeldir çünkü hata fırlatmadan önce başarısızlık kaydını
**commit eder**; bu yüzden rollback yapılmadan yeniden fırlatılır.

### Fazla satış koruması

`ProductRepository.try_decrement_stock` tek yetkili stok kontrolüdür. Servis ayrıca mevcut adedi içeren
anlaşılır bir hata mesajı üretmek için erken bir kontrol yapar, ama iki kazananı gerçekte engelleyen şey
veritabanı koşuludur.

### İptal koruması

```python
transitioned = self.orders.try_transition(
    order_id,
    expected=OrderStatus.CONFIRMED,
    target=OrderStatus.CANCELLED,
    cancelled_at=utc_now(),
)
if not transitioned:
    raise ConflictError(...)
```

Bu, version kolonu olmayan iyimser eşzamanlılıktır (optimistic concurrency): mevcut durum version'dır.
Aynı anda gelen iki iptalden yalnızca biri satırı değiştirebilir, böylece stok yalnızca bir kez geri
verilir.

### Neden generic repository yok?

Bir `BaseRepository[T]`, bu projedeki en önemli iki sorguyu gizlerdi: koşullu stok güncellemesi ve
compare-and-set durum geçişi. Somut repository'ler bu operasyonları görünür ve gözden geçirilebilir kılar.

---

## 12. Veritabanı Tasarımı

### ER diyagramı

```mermaid
erDiagram
    CUSTOMERS ||--|| CARTS : owns
    CARTS ||--o{ CART_ITEMS : contains
    PRODUCTS ||--o{ CART_ITEMS : referenced_by
    CUSTOMERS ||--o{ ORDERS : places
    ORDERS ||--|{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : snapshot_of
    ORDERS ||--o| PAYMENTS : paid_by
    CUSTOMERS ||--o{ NOTIFICATIONS : receives
    ORDERS ||--o{ NOTIFICATIONS : triggers

    CUSTOMERS {
        int id PK
        string name
        string email UK
        string phone
        datetime created_at
        datetime updated_at
    }
    PRODUCTS {
        int id PK
        string name
        text description
        int price_cents
        int stock_quantity
        bool is_active
        datetime created_at
        datetime updated_at
    }
    CARTS {
        int id PK
        int customer_id UK FK
        datetime created_at
        datetime updated_at
    }
    CART_ITEMS {
        int id PK
        int cart_id FK
        int product_id FK
        int quantity
    }
    ORDERS {
        int id PK
        int customer_id FK
        string status
        int total_cents
        datetime cancelled_at
        datetime created_at
        datetime updated_at
    }
    ORDER_ITEMS {
        int id PK
        int order_id FK
        int product_id FK
        string product_name
        int unit_price_cents
        int quantity
        int line_total_cents
    }
    PAYMENTS {
        int id PK
        int order_id FK
        int amount_cents
        string status
        string provider
        string provider_reference
        string failure_reason
    }
    NOTIFICATIONS {
        int id PK
        int customer_id FK
        int order_id FK
        string type
        string channel
        string recipient
        string subject
        text body
        string status
    }
```

### Tablolar ve kısıtlar

| Tablo | Önemli kolonlar | Kısıtlar / indeksler |
|---|---|---|
| `customers` | `name`, `email`, `phone` | `email` unique + index |
| `products` | `price_cents`, `stock_quantity`, `is_active` | `price_cents > 0`, `stock_quantity >= 0`, name index |
| `carts` | `customer_id` | `customer_id` unique; müşteri başına bir sepet |
| `cart_items` | `cart_id`, `product_id`, `quantity` | unique `(cart_id, product_id)`, `quantity > 0` |
| `orders` | `status`, `total_cents`, `cancelled_at` | `total_cents >= 0`, index `(customer_id, created_at)` |
| `order_items` | snapshot name/price/quantity | pozitif fiyat, adet ve satır toplamı; `order_id` index |
| `payments` | `status`, `provider_reference`, `failure_reason` | `amount_cents > 0`; `order_id` index |
| `notifications` | `type`, `recipient`, `subject`, `body`, `status` | customer index |

Foreign key'ler sahiplenilen satırlar için (cart item'lar, order item'lar, ödemeler, bildirimler)
`ON DELETE CASCADE`, geçmişin korunması gereken yerlerde (müşteriye referans veren siparişler, ürüne
referans veren order item'lar) `RESTRICT` kullanır. SQLite bu kısıtları yalnızca `PRAGMA foreign_keys=ON`
iken uygular; `app/database.py` bunu her bağlantıda etkinleştirir.

### Fiyatlar neden tam sayı?

- `price_cents = 12990` tamdır.
- `Decimal` yalnızca sınırda görünür (`ProductRead.price`, `OrderRead.total`).
- `price_cents > 0` check constraint'i kazara ücretsiz ürünleri önler.
- `line_total_cents` order item'larda saklanır, böylece yuvarlama kuralları sonradan değişse bile geçmiş
  toplamlar denetlenebilir olur.

### Order item'lar neden snapshot?

Bir sipariş tarihsel bir gerçektir. Ürün yeniden adlandırılsa, fiyatı değişse veya pasifleştirilse bile
sipariş, müşterinin gerçekte ne aldığını göstermeye devam etmelidir. Yalnızca `product_id` tutup okuma
anında join yapmak geçmişi yeniden yazardı.

### Sepet toplamı neden saklanmıyor?

Sepet toplamı güncel ürün fiyatlarına bağlıdır ve her fiyat değişiminde değişebilir. Saklamak, her fiyat
güncellemesinde geçersiz kılınması gereken ikinci bir doğruluk kaynağı yaratırdı. `Cart.total_cents` içinde
hesaplanır. Bu, Aşama 7'deki CQRS read model'leriyle bilinçli bir karşıtlıktır.

### Neden müşteri başına bir sepet?

`carts.customer_id` üzerindeki unique kısıt "müşterinin sepeti"ni belirsizlikten kurtarır. Sepet müşteriyle
birlikte oluşturulur, böylece `GET /cart` hiçbir zaman yazma yan etkisine ihtiyaç duymaz.

### Durum değerleri

`orders.status`: `PENDING`, `CONFIRMED`, `PAYMENT_FAILED`, `SHIPPED`, `DELIVERED`, `CANCELLED`.

`PENDING` yalnızca checkout transaction'ı içinde vardır; istemciler normalde `CONFIRMED` veya
`PAYMENT_FAILED` görür.

`payments.status`: `PENDING`, `SUCCESS`, `FAILED`, `REFUNDED`.

### Aşama 1'de migration yok

`create_all()` bir lab için pratiktir ama bir dağıtım stratejisi değildir: mevcut tabloları değiştiremez,
veri geri doldurmaz veya kod gibi gözden geçirilemez. README bunu bir sınırlama olarak belirtir ve Alembic
önerilen bir egzersizdir.

---

## 13. API Uç Noktaları ve Örnek İstekler

Temel URL: `http://127.0.0.1:8000/api/v1`

| Metod | Yol | Amaç | Başarı | Yaygın hatalar |
|---|---|---|---|---|
| `POST` | `/customers` | Müşteri + sepet oluştur | `201` | `409` aynı e-posta, `422` geçersiz girdi |
| `GET` | `/customers/{id}` | Müşteri oku | `200` | `404` |
| `PATCH` | `/customers/{id}` | Kısmi güncelleme | `200` | `404`, `409`, `422` |
| `POST` | `/products` | Ürün oluştur | `201` | `422` |
| `GET` | `/products` | Ürünleri listele/ara | `200` | `422` |
| `GET` | `/products/{id}` | Ürün oku | `200` | `404` |
| `PATCH` | `/products/{id}` | Ürün güncelle | `200` | `404`, `422` |
| `PATCH` | `/products/{id}/stock` | Mutlak stok belirle | `200` | `404`, `422` |
| `GET` | `/customers/{id}/cart` | Sepeti + toplamı oku | `200` | `404` |
| `POST` | `/customers/{id}/cart/items` | Ürün ekle veya birleştir | `200` | `404`, `409`, `422` |
| `PATCH` | `/customers/{id}/cart/items/{product_id}` | Adet belirle | `200` | `404`, `409`, `422` |
| `DELETE` | `/customers/{id}/cart/items/{product_id}` | Ürün çıkar | `200` | `404` |
| `POST` | `/customers/{id}/orders` | Checkout + ödeme | `201` | `402`, `404`, `409`, `422` |
| `GET` | `/customers/{id}/orders` | Sipariş geçmişi (sayfalı) | `200` | `404`, `422` |
| `GET` | `/orders/{id}` | Sipariş detayı | `200` | `404` |
| `POST` | `/orders/{id}/cancel` | İptal + stok + iade | `200` | `404`, `409` |
| `PATCH` | `/orders/{id}/status` | `SHIPPED` / `DELIVERED` | `200` | `404`, `409`, `422` |
| `GET` | `/customers/{id}/notifications` | Simüle e-postaları incele | `200` | `404` |
| `GET` | `/health` | Canlılık + DB kontrolü | `200` | — |

Etkileşimli dokümantasyon: <http://127.0.0.1:8000/docs>

### Örnek akış (bash / curl)

```bash
# 1. Müşteri (sepet otomatik oluşturulur)
curl -X POST http://127.0.0.1:8000/api/v1/customers \
  -H "Content-Type: application/json" \
  -d '{
        "name": "Ada Lovelace",
        "email": "ada@example.com",
        "phone": "+90 555 000 0000"
      }'

# 2. Ürün
curl -X POST http://127.0.0.1:8000/api/v1/products \
  -H "Content-Type: application/json" \
  -d '{
        "name": "Mechanical Keyboard",
        "description": "Hot-swappable switches",
        "price": "129.90",
        "stock_quantity": 10
      }'

# 3. Sepete iki adet ekle
curl -X POST http://127.0.0.1:8000/api/v1/customers/1/cart/items \
  -H "Content-Type: application/json" \
  -d '{"product_id": 1, "quantity": 2}'

# 4. Sepeti incele
curl http://127.0.0.1:8000/api/v1/customers/1/cart

# 5. Checkout — onaylanan kart
curl -X POST http://127.0.0.1:8000/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{
        "payment": {
          "card_number": "4242 4242 4242 4242",
          "card_holder": "Ada Lovelace"
        }
      }'

# 6. Reddedilen kart (yeni sepette) -> HTTP 402
curl -X POST http://127.0.0.1:8000/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{
        "payment": {
          "card_number": "4000 0000 0000 0002",
          "card_holder": "Ada Lovelace"
        }
      }'

# 7. Siparişi iptal et -> stok geri gelir + ödeme iade edilir
curl -X POST http://127.0.0.1:8000/api/v1/orders/1/cancel

# 8. Karşılama durumu
curl -X PATCH http://127.0.0.1:8000/api/v1/orders/1/status \
  -H "Content-Type: application/json" \
  -d '{"status": "SHIPPED"}'

# 9. Geçmiş ve bildirimler
curl "http://127.0.0.1:8000/api/v1/customers/1/orders?limit=20&offset=0"
curl "http://127.0.0.1:8000/api/v1/customers/1/orders?status=CANCELLED"
curl "http://127.0.0.1:8000/api/v1/customers/1/notifications"
```

Windows PowerShell'de `curl` alias'ı `Invoke-WebRequest` olduğu için `curl.exe` kullanın veya
`Invoke-RestMethod` tercih edin:

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/customers `
  -ContentType "application/json" `
  -Body '{"name":"Ada Lovelace","email":"ada@example.com"}'
```

### Filtre parametreleri

| Endpoint | Parametre | Varsayılan | Notlar |
|---|---|---|---|
| `GET /products` | `limit` | `20` | 1–100 |
| | `offset` | `0` | ≥ 0 |
| | `search` | — | büyük/küçük harf duyarsız isim araması |
| | `is_active` | tümü | `true` / `false` |
| `GET /customers/{id}/orders` | `limit`, `offset` | `20`, `0` | en yeniden eskiye |
| | `status` | tümü | `OrderStatus` değeri |
| `GET /customers/{id}/notifications` | `limit`, `offset` | `20`, `0` | en yeniden eskiye |

---

## 14. Örnek Yanıtlar

### `201 Created` — müşteri

```json
{
  "id": 1,
  "name": "Ada Lovelace",
  "email": "ada@example.com",
  "phone": "+90 555 000 0000",
  "created_at": "2026-11-15T18:14:51.455949Z",
  "updated_at": "2026-11-15T18:14:51.455954Z"
}
```

### `201 Created` — ürün

```json
{
  "id": 1,
  "name": "Mechanical Keyboard",
  "description": "Hot-swappable switches",
  "price": "129.90",
  "stock_quantity": 10,
  "is_active": true,
  "created_at": "2026-11-15T18:14:51.473427Z",
  "updated_at": "2026-11-15T18:14:51.473430Z"
}
```

### `200 OK` — sepet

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
  "created_at": "2026-11-15T18:14:51.456675Z",
  "updated_at": "2026-11-15T18:14:51.456678Z"
}
```

### `201 Created` — onaylanmış sipariş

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
    "provider_reference": "SIM-A3D621AF8B89",
    "failure_reason": null,
    "amount": "259.80",
    "created_at": "2026-11-15T18:14:51.517467Z"
  },
  "created_at": "2026-11-15T18:14:51.513877Z",
  "updated_at": "2026-11-15T18:14:51.519203Z",
  "cancelled_at": null
}
```

### `200 OK` — iptal edilmiş sipariş

```json
{
  "id": 1,
  "customer_id": 1,
  "status": "CANCELLED",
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
    "status": "REFUNDED",
    "provider": "simulated",
    "provider_reference": "SIM-A3D621AF8B89",
    "failure_reason": null,
    "amount": "259.80",
    "created_at": "2026-11-15T18:14:51.517467Z"
  },
  "created_at": "2026-11-15T18:14:51.513877Z",
  "updated_at": "2026-11-15T18:16:02.001724Z",
  "cancelled_at": "2026-11-15T18:16:02.001532Z"
}
```

### `200 OK` — sayfalı sipariş geçmişi

```json
{
  "items": [
    {
      "id": 2,
      "customer_id": 1,
      "status": "CONFIRMED",
      "total": "129.90",
      "items": [
        {
          "product_id": 1,
          "product_name": "Mechanical Keyboard",
          "quantity": 1,
          "unit_price": "129.90",
          "line_total": "129.90"
        }
      ],
      "payment": {
        "status": "SUCCESS",
        "provider": "simulated",
        "provider_reference": "SIM-8C1E42A90F30",
        "failure_reason": null,
        "amount": "129.90",
        "created_at": "2026-11-15T18:20:10.014221Z"
      },
      "created_at": "2026-11-15T18:20:10.011002Z",
      "updated_at": "2026-11-15T18:20:10.015441Z",
      "cancelled_at": null
    }
  ],
  "total": 2,
  "limit": 1,
  "offset": 1
}
```

### `402 Payment Required` — reddedilen ödeme

```json
{
  "error": {
    "code": "payment_declined",
    "message": "Payment was declined",
    "details": {
      "order_id": 2,
      "reason": "card_declined"
    }
  }
}
```

### `409 Conflict` — yetersiz stok

```json
{
  "error": {
    "code": "conflict",
    "message": "Only 1 unit(s) of 'Mechanical Keyboard' are available",
    "details": {
      "reason": "insufficient_stock",
      "product_id": 1,
      "requested": 2,
      "available": 1
    }
  }
}
```

### `200 OK` — simüle bildirimler
```json
{
  "items": [
    {
      "id": 2,
      "order_id": 1,
      "type": "ORDER_CANCELLED",
      "channel": "email",
      "recipient": "ada@example.com",
      "subject": "Your order #1 has been cancelled",
      "body": "Hello Ada Lovelace,\n\nYour order #1 has been cancelled.\nRefunded amount: 259.80\n\nThis is a simulated email from the layered architecture lab.",
      "status": "SENT",
      "created_at": "2026-11-15T18:16:02.001812Z"
    }
  ],
  "total": 2,
  "limit": 20,
  "offset": 0
}
```

---

## 15. Hata Yönetimi

### Her şey için tek zarf (envelope)

```json
{
  "error": {
    "code": "conflict",
    "message": "Cart is empty",
    "details": {
      "reason": "empty_cart",
      "customer_id": 1
    }
  }
}
```

- `code` kararlı, makine tarafından okunabilir bir tanımlayıcıdır.
- `message` insan tarafından okunabilir ve göstermesi güvenlidir.
- `details` yapılandırılmış bağlam taşır ve `null` olabilir.

### Eşleme tablosu

| İstisna / durum | HTTP | `error.code` |
|---|---|---|
| `NotFoundError` | `404` | `not_found` |
| `ConflictError` | `409` | `conflict` |
| `PaymentDeclinedError` | `402` | `payment_declined` |
| Pydantic `RequestValidationError` | `422` | `validation_error` |
| Veritabanı `IntegrityError` | `409` | `conflict` (`details.reason = constraint_violation`) |
| Bilinmeyen route / yanlış metod | `404` / `405` | `not_found` / `method_not_allowed` |
| Yakalanmamış istisna | `500` | FastAPI varsayılan yanıtı |

### Servisler neden `HTTPException` fırlatmıyor?

`HTTPException` bir FastAPI sınıfıdır. Onu service katmanına import etmek:

- iş mantığını bir worker veya CLI'dan kullanılamaz hale getirir,
- hata semantiğini HTTP'ye bağlar,
- unit testlerin iş davranışı yerine framework davranışı doğrulamasına yol açar.

Bunun yerine servisler `NotFoundError`, `ConflictError` ve `PaymentDeclinedError` fırlatır, tek bir dosya
bunları çevirir.

### Doğrulama hataları

FastAPI/Pydantic ayrıntılı doğrulama çıktısı üretir. Yalnızca faydalı alanları tutuyoruz:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": {
      "errors": [
        {
          "loc": ["body", "payment", "card_number"],
          "msg": "Value error, card_number must contain digits only",
          "type": "value_error"
        }
      ]
    }
  }
}
```

### Bilinçli olarak ele alınmayanlar

- **Yakalanmamış istisnalar** zarf içine sarılmaz. FastAPI varsayılan 500 yanıtını döndürür ve traceback'i
  loglar. Üretimde request ID ve izleme içeren bir catch-all handler eklenirdi, ama geliştirme sırasında
  hataları yutmak bug'ları gizler.
- **Kimlik doğrulama hataları** yoktur çünkü Aşama 1'de auth yoktur.
- **Idempotency** uygulanmamıştır. İki aynı `POST /orders` isteği iki sipariş oluşturur. Bu tam olarak
  Aşama 8'de ele alınan problemdir.

---

## 16. Test Stratejisi

### Test yerleşimi

```text
tests/
├── conftest.py                    # fresh in-memory DB, session factory, TestClient, services
├── helpers.py                     # create_customer / create_product / checkout ...
├── unit/
│   ├── test_money.py              # pure, no DB
│   ├── test_order_rules.py        # pure, no DB
│   ├── test_customer_service.py   # service + in-memory SQLite
│   ├── test_product_service.py
│   ├── test_cart_service.py
│   ├── test_inventory.py          # atomic conditional UPDATE behavior
│   └── test_order_service.py      # checkout, decline, cancel, status
└── api/
    ├── test_customers_api.py
    ├── test_products_api.py
    ├── test_carts_api.py
    ├── test_orders_api.py
    ├── test_notifications_api.py
    └── test_health_api.py
```

Mevcut test seti: **87 test**, hepsi geçiyor.

### Test veritabanı

Her test, tüm session'ların aynı veritabanını paylaşması için `StaticPool` kullanan yeni bir bellek içi
SQLite engine alır:

```python
test_engine = build_engine("sqlite://", poolclass=StaticPool)
Base.metadata.create_all(test_engine)
```

API testleri uygulamayı `create_app(init_database=False)` ile oluşturur ve `get_db`'yi override eder:

```python
application.dependency_overrides[get_db] = override_get_db
```

Bu sayede testler asla `ecommerce.db` dosyasını oluşturmaz veya değiştirmez.

### Burada gerçek unit test hangisi?

`test_money.py` ve `test_order_rules.py` gerçek unit testlerdir: veritabanı, HTTP, framework yok.

Service testleri gerçek bir veritabanı kullanır. Teknik olarak entegrasyon testleridir, ama hızlıdırlar ve
tek seferde tek katmanı test ederler. Bu, Aşama 1'in dürüst bir sınırlamasıdır: servisler somut
repository'lere ve bir SQLAlchemy `Session`'ına bağımlı olduğu için, bellek içi sahte bir repository
koyacak bir dikiş (seam) yoktur. Aşama 2, repository arayüzlerini getirir ve izole use-case testlerini
mümkün kılar.

### Testler neyi kanıtlıyor?

| Alan | Örnekler |
|---|---|
| Para güvenliği | tam dönüşüm, kesirli kuruşun reddi |
| Müşteri kuralları | e-posta normalizasyonu, kopya tespiti, kısmi güncelleme, telefon temizleme |
| Ürün kuralları | sayfalama, arama, aktiflik filtresi, stok belirleme |
| Sepet kuralları | birleştirme, adet değişimi, çıkarma, toplamlar, stok sınırları, fiyat değişimleri |
| Stok | koşullu düşürme, pasif ürün reddi, geri verme |
| Checkout | snapshot, stok ayırma, sepet temizleme, ödeme başarısı |
| Ödeme hatası | `PAYMENT_FAILED`, stok geri geldi, sepet korundu, bildirim yok |
| Fazla satış | son ürün için yarışan iki müşteri |
| İptal | stok bir kez geri geldi, iade, iptal bildirimi |
| Geçişler | geçerli karşılama yolu, geçersiz atlamalar, iptal kısıtları |
| API sözleşmesi | durum kodları, hata zarfı, doğrulama detayları, sayfalama |
| Gözlemlenebilirlik | API üzerinden okunabilen simüle bildirimler |

### Testleri çalıştırma

```bash
pytest
# veya ortamı aktive etmeden:
.\.venv\Scripts\python.exe -m pytest        # Windows
.venv/bin/python -m pytest                  # macOS / Linux
```

Faydalı varyantlar:

```bash
pytest tests/unit -q
pytest tests/api -q
pytest -k "checkout or cancel" -v
```

### Deprecation uyarısı hakkında bir not

Test edilen ortamda Starlette, `TestClient`'ın zamanla `httpx`'ten `httpx2`'ye geçmesi gerektiğine dair bir
uyarı verir. Test seti geçer; bu bir uygulama hatası değil, upstream bir geçiş bildirimidir.

---

## 17. Yerelde Nasıl Çalıştırılır?

### Gereksinimler

- Python 3.12 veya daha yenisi (3.14.10 ile test edildi)
- Docker yok, PostgreSQL yok, Redis yok, RabbitMQ yok

### Windows (PowerShell)

```powershell
cd 01-layered-architecture

python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt

copy .env.example .env

python -m uvicorn app.main:app --reload
```

PowerShell aktivasyon script'lerini engelliyorsa:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### macOS / Linux

```bash
cd 01-layered-architecture

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt

cp .env.example .env

python -m uvicorn app.main:app --reload
```

### Ne başlar?

| URL | Amaç |
|---|---|
| <http://127.0.0.1:8000/docs> | Swagger UI |
| <http://127.0.0.1:8000/redoc> | ReDoc |
| <http://127.0.0.1:8000/openapi.json> | OpenAPI şeması |
| <http://127.0.0.1:8000/health> | DB sağlık kontrolü |

İlk başlangıçta `init_db()` proje dizininde `ecommerce.db` oluşturur. Dosya gitignore'dadır.

### Veritabanını sıfırla

Sunucuyu durdurun, dosyayı silin, tekrar başlatın:

```powershell
Remove-Item ecommerce.db
python -m uvicorn app.main:app --reload
```

```bash
rm ecommerce.db
python -m uvicorn app.main:app --reload
```

### Konfigürasyon

`.env` isteğe bağlıdır; varsayılanlar kutudan çıktığı gibi çalışır.

```dotenv
DATABASE_URL=sqlite:///./ecommerce.db
ENVIRONMENT=development
LOG_LEVEL=INFO
```

Daha sonra PostgreSQL kullanmak için `DATABASE_URL`'i değiştirin ve bir sürücü kurun. Uygulama kodunun
değişmesi gerekmez çünkü tüm erişim SQLAlchemy üzerinden gider. (Bu iddiayı test etmek önerilen bir
egzersizdir.)

---

## 18. Sık Yapılan Hatalar

### 1. İş mantığını router'a koymak

```python
# yanlış: stok, ödeme ve e-posta kuralları HTTP katmanında
@router.post("/customers/{id}/orders")
def checkout(...):
    if not cart.items:
        raise HTTPException(400, "empty")
    ...
```

Kural bir worker'dan yeniden kullanılamaz ve her yeni transport kuralı kopyalar. Router'ları ince tutun.

### 2. Repository içinde commit etmek

Her repository metodu commit ederse, çok adımlı bir use case'in atomik sınırı kalmaz: stok ayırma
başarısızken sipariş kaydedilebilir. Commit'lerin sahibi servislerdir; repository'ler yalnızca transaction'a
katılır.

### 3. Check-then-update stok

```python
if product.stock_quantity >= qty:
    product.stock_quantity -= qty
```

İki eşzamanlı istek kontrolü birlikte geçebilir. Koşullu `UPDATE ... WHERE stock >= qty` kullanın ve
`rowcount` kontrol edin.

### 4. Para için float kullanmak

`0.1 + 0.2 != 0.3`. Tam sayı kuruş saklayın ve sınırda dönüştürün.

### 5. Fiyat snapshot'ını unutmak

Okuma anında `order_items`'ı `products`'a join etmek, fiyat değişiminden sonra geçmişi yeniden yazar. İsmi
ve fiyatı dondurun.

### 6. Sepet toplamını saklamak

Toplam güncel fiyatlara bağlıdır. Saklanan toplam her fiyat değişiminde geçersiz kılınmalıdır ve ikinci bir
doğruluk kaynağıdır. Hesaplayın.

### 7. Sepeti stok rezervasyonu sanmak

Sepete eklemek stok ayırsaydı, terk edilmiş sepetler stoğu sonsuza kadar kilitlerdi. Checkout'ta atomik
olarak ayırın.

### 8. Generic durum endpoint'inden iptal etmek

İptalin yan etkileri vardır: stok geri verme, iade, bildirim, zaman damgası. Kendi use case'ini ve kendi
endpoint'ini hak eder.

### 9. E-postayı veritabanı transaction'ı içinde göndermek

Bu aşama basitlik için bunu yapar: bildirim satırı aynı transaction'da yazılır. Üretimde bir SMTP/API
çağrısı sipariş commit edildikten sonra zaman aşımına uğrayabilir veya transaction rollback olurken
başarılı olabilir. Aşama 5 ve Aşama 8 bunu asenkron teslimat ve Outbox deseniyle değiştirir. Bunun bilinçli
bir koku olduğunu, en iyi uygulama olmadığını bilin.

### 10. Serileştirme sırasında lazy loading

`selectinload` olmadan, item'lı bir sipariş döndürmek request handler bittikten sonra her item için bir
sorgu tetikler. Aggregate'leri repository içinde eager-load edin.

### 11. Her istisnayı yakalayıp 500 döndürmek

Geniş bir `except Exception: return {"error": "something went wrong"}` bug'ları gizler ve logları
kaybeder. Bilinen iş hatalarını çevirin; bilinmeyen hataların geliştirme sırasında görünmesine izin verin.

### 12. Veritabanı hatalarını dışarı sızdırmak

Ham `IntegrityError` mesajlarını döndürmek tablo ve kolon adlarını sızdırır. Loglayın ve generic bir
conflict döndürün.

### 13. Generic CRUD repository yazmak

`BaseRepository[T]` zarif görünür, sonra `get_by_filters`, `exists_any` ve sızdıran sorgu nesneleriyle
büyür. Somut repository'ler niyeti ifade eder.

### 14. `create_all()`'ı migration aracı sanmak

Eksik tabloları oluşturur; mevcut olanları değiştirmez. Şema başka insanlara ulaşmadan önce Alembic
kullanın.

### 15. Idempotency'yi unutmak

Tekrarlanan bir `POST /orders` ikinci bir sipariş oluşturur ve iki kez ücret alır. Mevcut API'de
idempotency anahtarı yoktur. Bu bilinen bir boşluktur ve Aşama 8'de düzeltilir.

### 16. İstemci tarafı toplamlara güvenmek

İstemci toplamı asla göndermez; sunucu bunu snapshot'lardan ve güncel fiyatlardan hesaplar. Çağıranın
verdiği fiyat veya toplama asla güvenmeyin.

### 17. Aynı `Session`'ı thread'ler veya istekler arasında kullanmak

SQLAlchemy session'ları thread-safe değildir. İstek başına bir session, transaction'ları izole eder ve
beklenmedik istekler arası durumu önler.

---

## 19. Avantajlar

- **Anlaşılması kolay.** İstek yolu düz bir çizgidir: router → service → repository → model.
- **Net sahiplik.** HTTP kodu, iş kuralları ve SQL farklı dizinlerde yaşar.
- **Test edilebilir iş kuralları.** Servisler HTTP olmadan çağrılabilir; saf kurallar veritabanına hiç
  ihtiyaç duymaz.
- **Tutarlı API sözleşmesi.** Pydantic DTO'ları ve tek hata zarfı yanıtları öngörülebilir kılar.
- **Açık transaction'lar.** Use case başına bir commit bulunması ve akıl yürütülmesi kolaydır.
- **Pratikte değiştirilebilir altyapı.** SQLite'ı PostgreSQL ile değiştirmek, tüm erişim SQLAlchemy
  üzerinden olduğu için yeniden yazma değil konfigürasyon gerektirir.
- **Düşük tören (ceremony).** Container, mesaj broker'ı, çoklu servis, dağıtım topolojisi yok.
- **CRUD ağırlıklı ürünler için iyi varsayılan.** Çoğu iç araç ve MVP bu şekle uyar.
- **Mükemmel öğretim temeli.** Tarzın sınırlamaları görünür hale gelir; bu da Clean ve Hexagonal
  mimariyi motive eder.

---

## 20. Dezavantajlar

- **Servisler SQLAlchemy'ye bağımlı.** `Session` servis constructor'larında görünür, yani iş mantığı ORM'e
  bağlıdır ve saf fake'lerle test edilemez.
- **ORM modelleri aynı zamanda domain entity'leridir.** Veritabanı kaygıları (kolonlar, ilişkiler) ile iş
  kavramları aynı nesnelerdir.
- **DTO'lar HTTP şemalarıdır.** API sözleşmesini değiştirmek servis girdi tipini değiştirebilir.
- **Somut repository'ler.** Arayüz yoktur, bu yüzden ikame etmek alt sınıflama veya monkeypatching
  gerektirir.
- **Katman sızıntısı kolaydır.** Bir router'ın repository import etmesini hiçbir şey engellemez; yalnızca
  disiplin engeller.
- **Şişman service riski.** Use case'ler büyüdükçe servisler çok fazla bağımlılığı olan büyük
  orkestratörlere dönüşebilir.
- **Anemik domain modeli.** Davranışın çoğu servislerde yaşar; entity'ler büyük ölçüde birkaç hesaplanmış
  özellik taşıyan veri kaplarıdır.
- **Ödeme çağrısı transaction içinde çalışır.** Gerçek bir sağlayıcı çağrısı dual-write problemi
  yaratırdı.
- **Arka plan işleme yok.** Bildirimler ve iadeler senkron simülasyonlardır.
- **SQLite eşzamanlılık sınırları.** Yazmalar serileşir, bu yüzden gerçek paralel checkout davranışı
  yerelde gösterilemez.
- **Migration hikâyesi yok.** `create_all()` gelişen üretim şemaları için uygun değildir.

---

## 21. Bu Mimariyi Ne Zaman Kullanmalıyız?

Katmanlı mimari şu durumlarda güçlü bir seçimdir:

- uygulama **CRUD ağırlıklı bir iş sistemi** ise (admin panelleri, iç araçlar, sipariş yönetimi);
- ekip küçükse ve domain aşırı karmaşık değilse;
- **tek dağıtılabilir birim** ve basit bir operasyon hikâyesi istiyorsanız;
- use case'lerin çoğu istek/yanıt ise ve tek transaction'a rahatça sığıyorsa;
- veritabanı ilişkisel ise ve SQLAlchemy tarzı ORM erişimi kabul edilebilirse;
- hızlı katılım (onboarding) teorik saflıktan daha önemliyse;
- daha sonra Clean, Hexagonal veya modüler monolit formuna refactor edilebilecek bir temel istiyorsanız.

Gerçek dünya örnekleri: iç ERP modülleri, rezervasyon arka uçları, erken aşama SaaS ürünleri, tek bir
ilişkisel veritabanının önündeki API'ler.

---

## 22. Bu Mimariyi Ne Zaman KULLANMAMALIYIZ?

Şu durumlarda kaçının veya yeniden düşünün:

- domain, framework'ten bağımsız bir modelde yaşaması gereken **karmaşık değişmezler** içeriyorsa;
- aynı use case'lerle **birden fazla transport** (HTTP, gRPC, CLI, worker) desteklemeniz gerekiyorsa;
- aynı iş kuralları **birden fazla depolama teknolojisine** karşı çalışmalıysa;
- use case'leri **veritabanı olmadan** test etmek istiyorsanız;
- farklı alt alanların **farklı tutarlılık veya ölçekleme gereksinimleri** varsa;
- **asenkron işleme**, tekrar denemeler ve olay tabanlı entegrasyon gerekiyorsa;
- birden fazla ekibin **bağımsız dağıtımı** gerekiyorsa;
- service katmanı zaten düzinelerce bağımlılığı olan god-object'lere dönüşmeye başladıysa;
- domain ile altyapı arasında katı ayrım gerektiren düzenlemeye tabi bir ortamdaysanız.

Bu durumlarda Aşama 2 (Clean Architecture), Aşama 3 (Hexagonal), Aşama 4 (Modular Monolith) veya Aşama 6
(Microservices) daha iyi bir seçim olabilir — ve karşılaştırma aynı iş gereksinimlerine dayanacaktır.

---

## 23. Önceki Uygulamalarla Karşılaştırma

Bu ilk uygulamadır, dolayısıyla karşılaştırılacak önceki bir aşama yoktur. Faydalı karşılaştırma
**yapısız alternatifle** ve sonraki aşamaların tasarımı nerede değiştireceğiyle yapılır.

### Aşama 1 vs. "mimarisiz"

| Konu | Mimarisiz (mantık controller'larda) | Aşama 1 |
|---|---|---|
| İş kuralları | Endpoint'lere dağılmış | Servislerde merkezileşmiş |
| SQL | Handler'lar içinde satır içi | Repository'lerde |
| Yeniden kullanım | Endpoint'ler arası kopyala-yapıştır | Tek use-case metodu |
| Testler | Her şey için HTTP gerekir | Service testleri + saf unit testler |
| Transaction'lar | Örtük ve tutarsız | Use case başına bir commit |
| Hatalar | Ad-hoc sözlükler | Tek zarf + istisna eşlemesi |
| Değişim etkisi | Yüksek | Katmanla sınırlı |

### Aşama 2'de ne değişecek (önizleme, burada uygulanmadı)

| Aşama 1 | Clean Architecture yönü |
|---|---|
| Servisler `Session` import eder | Use case'ler repository arayüzlerine bağımlıdır |
| ORM modelleri entity'dir | Domain entity'lerinde SQLAlchemy yoktur |
| Pydantic şemaları servis girdisidir | Uygulama DTO'ları/command'ları ayrıdır |
| Somut repository'ler | Portlar/arayüzler ve adapter'lar |
| Service testleri SQLite gerektirir | Use case'ler bellek içi fake'lerle test edilebilir |
| Ödeme gateway'i somut bir sınıftır | Değiştirilebilir adapter'larla outbound port |

Aşama 1'in amacı, bu sınırlamaları soyutlamadan önce çalışan kodda hissetmektir. Her yerde arayüzlerle
başlasaydık, nedenlerini göremezdik.

---

## 24. İleri Öğrenme Egzersizleri

### Küçük değişiklikler

1. İptale bir `reason` alanı ekleyin ve siparişte saklayın.
2. Sepeti temizlemek için `DELETE /customers/{id}/cart` ekleyin.
3. Ürüne `min_stock` ekleyin ve eşiğin altındaki ürünleri raporlayın.
4. Ürünler için cursor pagination ekleyin ve offset pagination ile karşılaştırın.
5. Aramalı bir `GET /customers` list endpoint'i ekleyin.

### Daha derin değişiklikler

6. **Reddedilen ödemeyi tekrar deneme:** `PAYMENT_FAILED` siparişler için `POST /orders/{id}/pay`
   ekleyin. Önce stok, sepet durumu ve çift ödeme risklerini düşünün.
7. **Idempotency anahtarları:** `POST /orders`'ı `Idempotency-Key` header'ı ile idempotent yapın. Hangi
   depolama ve sona erme politikasına ihtiyacınız var?
8. **İyimser kilitleme:** Ürünlere `version` kolonu ekleyin ve düşürmeyi version kontrolüyle uygulayın.
   Koşullu `UPDATE` ile karşılaştırın.
9. **Alembic:** `create_all()`'ı ilk migration ile değiştirin, sonra ikinci bir migration ile bir kolon
   ekleyin.
10. **PostgreSQL:** Aynı testleri PostgreSQL'e karşı çalıştırın. Ne bozulur? Hangi SQLite davranışına
    kazara güveniyordunuz?
11. **Repository arayüzleri:** Repository'ler için protocol çıkarın ve `OrderService`'i bellek içi
    fake'lerle test edin. Bu, Aşama 2'ye köprüdür.
12. **Async SQLAlchemy:** Bir endpoint'i `AsyncSession`'a çevirin ve karmaşıklık, fixture'lar ve
    okunabilirlik üzerindeki etkisini ölçün.
13. **Kimlik doğrulama:** Müşteri kimliği ekleyin ve müşterinin yalnızca kendi siparişlerini okumasını
    sağlayın. Yetkilendirme nereye ait?
14. **Sözleşmeler:** Response şema snapshot'ları veya OpenAPI sözleşme testleri ekleyin.
15. **Gözlemlenebilirlik:** Request ID'leri, yapılandırılmış loglar ve ödeme redleri için bir metrik
    ekleyin.

### Mimari deneyleri

16. `SimulatedPaymentGateway`'i bir `Protocol` arkasına taşıyın ve `OrderService`'e dokunmadan onu
    değiştiren bir test yazın.
17. `NotificationService`'i bir port ve iki adapter'a ayırın: veritabanı simülasyonu ve yalnızca log.
    Serviste ne değişti?
18. Commit/rollback'i sahiplenen bir `UnitOfWork` getirin ve session'ı servislerden çıkarın.
19. `gateway.charge()` ile `commit()` arasında bir çökme simüle edin. Hangi veri kaybolur? Outbox veya
    Saga'nın neden gerektiğini yazın.
20. `pydeps` veya basit bir import parser ile projenin bağımlılık grafiğini çizin. Kazara yukarı yönlü
    bir bağımlılık bulun.

---

### İlk nereye bakmalı?

Yalnızca beş dosya okuyacaksanız, şunları okuyun:

1. `app/services/order_service.py` — çekirdek use case ve transaction sınırı.
2. `app/repositories/product_repository.py` — fazla satışa dayanıklı stok güncellemesi.
3. `app/api/deps.py` — açık nesne grafiği.
4. `app/models/order.py` — snapshot'lar, kısıtlar ve durum.
5. `tests/unit/test_order_service.py` — iş kurallarının nasıl doğrulandığı.

Sonra <http://127.0.0.1:8000/docs> adresini açın ve akışı uçtan uca çalıştırın.
