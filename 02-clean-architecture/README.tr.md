# Aşama 2 — Clean Architecture (Temiz Mimari)

**FastAPI, SQLAlchemy, Pydantic ve SQLite** ile geliştirilmiş eğitim amaçlı bir E-Ticaret / Sipariş Yönetimi API'si.

Bu, Software Architecture Learning Lab'in ikinci uygulamasıdır. Aşama 1 kodu teknik katmanlara göre
düzenliyordu: router → service → repository → model. Aşama 2 aynı özellikleri ve aynı HTTP sözleşmesini
korur, ancak kodu **domain'e olan uzaklığa** göre yeniden düzenler:

```text
presentation  →  application  →  domain
                       ↑
                infrastructure (adapter'lar)
```

Domain, FastAPI, SQLAlchemy veya Pydantic hakkında hiçbir şey bilmez. Use case'ler domain'i ve kendi
port'larını bilir. Framework'ler ve veritabanı kenarda yaşar. Bir test bu kuralı zorlar, böylece diyagram
sessizce yalana dönüşemez.

Amaç daha fazla özellik değil. Amaç, **bağımlılıkların tersine çevrilmesinin** ne kazandırdığını hissetmek:
framework değişimlerine dayanan iş kuralları ve veritabanı olmadan test edilebilen use case'ler.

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

| Yetenek | Davranış |
|---|---|
| Müşteriler | Oluşturma, okuma, kısmi güncelleme. Her müşterinin bir sepeti vardır. |
| Ürünler | Oluşturma, listeleme, arama, okuma, güncelleme, stok belirleme. |
| Sepet | Ekleme, birleştirme, adet değiştirme, çıkarma, güncel fiyatlardan toplam hesaplama. |
| Ödeme (checkout) | Sepeti siparişe dönüştürme, fiyatları dondurma, stok ayırma, ödemeyi simüle etme. |
| Ödemeler | Simüle sağlayıcı: onaylama, reddetme, referans saklama, iptalde iade. |
| Siparişler | Detay, geçmiş, iptal, karşılama (fulfilment) durum geçişleri. |
| Stok | Atomik rezervasyon, red/iptal sonrası geri verme, fazla satışı engelleme. |
| Bildirimler | Kaydedilen ve API'den görülebilen simüle e-postalar. |

### Ortak iş kuralları

Bu kurallar Aşama 1 ile birebir aynıdır. Aynı tutmak, karşılaştırmayı adil kılan şeydir.

1. **Para kesindir.** Tam sayı kuruş olarak saklanır, `Decimal` olarak sunulur.
2. **Sipariş geçmişi değişmezdir.** Sipariş satırları ürün adını ve birim fiyatını dondurur.
3. **Sepet niyettir, rezervasyon değildir.** Stok yalnızca checkout sırasında ayrılır.
4. **Fazla satış imkânsızdır.** Stok rezervasyonu depolama katmanında atomiktir.
5. **Reddedilen ödeme stok tüketmemelidir.** Hata bildirilmeden önce stok geri verilir.
6. **İptal bir kez olur.** Stoğu geri verir ve başarılı ödemeyi tam olarak bir kez iade eder.
7. **Karşılama bir durum makinesidir.** `CONFIRMED → SHIPPED → DELIVERED`; iptal, stok ve finansal yan
   etkileri olduğu için ayrı bir use case'tir.
8. **Fiyatları ve toplamları istemci vermez.** Sunucu hesaplar.

### Ödeme simülasyonu kuralı

Gerçek bir ödeme geçidi yoktur. Sonu `0002` ile biten her kart reddedilir; diğerleri onaylanır:

```text
4242 4242 4242 4242  -> onaylandı
4000 0000 0000 0002  -> reddedildi
```

### Kapsam sınırları

Bilinçli olarak yok:

- kimlik doğrulama ve yetkilendirme,
- Docker / Compose / Kubernetes,
- gerçek ödeme veya e-posta sağlayıcısı,
- Alembic migration'ları (şema `create_all()` ile oluşturulur),
- yatay ölçekleme, cache, mesaj aracıları.

Bunlar sonraki aşamalara aittir. Bu aşama tek bir dersi izole eder: **domain'i teslim ve kalıcılıktan
bağımsız tutmak**.

---

## 2. Bu Mimari / Desen Hangi Problemi Çözüyor?

Aşama 1'in katmanlı mimarisi katmanlar konusunda dürüsttür, ama bağımlılıklar konusunda değildir. Bir
service SQLAlchemy'nin `Session`'ını import eder, transaction'ları commit eder ve bazen ORM nesnelerini
doğrudan döndürür. Bu üç tür bağlaşım yaratır.

### Problem 1: iş kuralı veritabanı kütüphanesine bağımlıdır

Aşama 1'deki bir service kabaca şöyle görünür:

```python
from sqlalchemy.orm import Session
from app.models.order import Order

class OrderService:
    def __init__(self, db: Session, ...):
        self.db = db

    def create(self, customer_id: int, payload: OrderCreate) -> Order:
        # iş kuralları ve SQLAlchemy tek metotta karışmış
        ...
        self.db.commit()
        return order
```

Sonuçları:

- kural bir veritabanı oturumu olmadan çalıştırılamaz;
- unit test'ler SQLite ve ORM gerektirir;
- ORM'yi değiştirmek iş kodunu düzenlemek demektir;
- service framework'ü import eder, yani bağımlılık yönü **dışarı** bakar.

### Problem 2: HTTP sözleşmesi ve kalıcılık modeli aynı nesne olur

Bir router bir ORM modelini döndürdüğünde ve Pydantic onu `from_attributes=True` ile serileştirdiğinde,
API şekli veritabanı kolonları tarafından tanımlanır. Bir kolonun adını değiştirmek veya bir ilişkiyi
değiştirmek kazara genel API'yi değiştirir. Veritabanı kaygıları sözleşmeye sızar.

### Problem 3: açık bir transaction sınırı yoktur

Repository'ler commit ederse, tek bir iş operasyonu kazara birkaç transaction üretebilir. Yarı yolda bir
hata tutarsız durum bırakır. Aşama 1 bunu çoğunlukla gelenekle, tasarımla değil, önlemiştir.

### Bu aşamanın önlemek için var olduğu anti-pattern

```python
# BUNU YAPMAYIN: domain framework'ü ve ORM'yi import ediyor
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.infrastructure.persistence.models import OrderModel

def cancel_order(db: Session, order_id: int) -> OrderModel:
    row = db.get(OrderModel, order_id)
    if row.status != "CONFIRMED":
        raise HTTPException(status_code=409)
    row.status = "CANCELLED"
    db.commit()
    return row
```

Her şey tek fonksiyonda: HTTP, SQL, transaction ve iş kuralı. Kural bir CLI'dan veya bir worker'dan
yeniden kullanılamaz ve çalışan bir veritabanı olmadan test edilemez.

### Clean Architecture neyi değiştirir

| Kaygı | Aşama 1 | Aşama 2 |
|---|---|---|
| İş kuralları | ORM modelleri ve service'ler üzerindeki metotlar | Domain entity'leri ve value object'leri |
| Orkestrasyon | `Session` import eden service sınıfları | Port'lara bağlı use case sınıfları |
| Kalıcılık | Repository'ler ORM nesneleri döndürür | Repository'ler satırları domain entity'lerine eşler |
| HTTP DTO'ları | Pydantic şemaları service DTO'su olarak da kullanılır | Pydantic şemaları yalnızca HTTP sınırında |
| Transaction | Service `session.commit()` çağırır | Use case `UnitOfWork.commit()` çağırır |
| Hatalar | Service exception'ları API'de eşlenir | Domain/application hataları presentation'da eşlenir |
| Testler | Testlerin çoğu veritabanı gerektirir | Domain testleri saf; use case testleri fake kullanır |

Mesele Aşama 1'in yanlış olduğu değil. Aşama 1 başlaması daha ucuzdur ve CRUD için tamamen yeterlidir.
Mesele şu: domain uzun ömürlü olduğunda veya birkaç teslim mekanizmasını desteklemesi gerektiğinde bu
bağlaşım pahalı hale gelir.

---

## 3. Mimari Nedir?

Clean Architecture, tek kuralı olan eş merkezli katmanlar kümesidir: **kaynak kod bağımlılıkları içe
bakar.** İç katmandaki hiçbir şey dış katmandan söz etmez.

### Katmanlar

| Katman | İçerir | Şunlara bağımlı olabilir |
|---|---|---|
| **Domain** | Entity'ler, value object'ler, enum'lar, domain hataları, durum kuralları | Standart kütüphane ve kendisi dışında hiçbir şey |
| **Application** | Use case'ler, command'lar, port'lar (`Protocol`), `UnitOfWork`, `PageResult` | Domain |
| **Infrastructure** | SQLAlchemy modelleri, mapper'lar, repository'ler, UnitOfWork, ödeme geçidi, e-posta gönderici, saat, sağlık yoklayıcı | Application port'ları, domain entity'leri |
| **Presentation** | FastAPI router'ları, Pydantic şemaları, bağımlılık bağlama, hata işleyicileri | Application use case'leri, domain entity'leri |
| **Composition root** | `Container`, `build_container()`, `create_app()` | Her şey; tüm somut tipleri bilmesine izin verilen tek yer |

### Bağımlılık kuralı

```text
presentation ──▶ application ──▶ domain
      │                ▲
      └──▶ composition│
                      │
infrastructure ───────┘   (application'ın sahip olduğu port'ları uygular)
```

- `domain` yalnızca `app.domain.*` import eder.
- `application` yalnızca `app.domain.*`, `app.application.*` ve standart kütüphaneyi import eder.
- `infrastructure` domain entity'lerini ve application port'larını import eder; bu port'ları **uygular**.
- `presentation` use case'leri ve domain entity'lerini import eder; asla SQL yazmaz.
- `composition.py` somut adapter'ları use case'lere bağlar.
- `tests/test_architecture.py` import'ları ayrıştırır ve ihlallerde başarısız olur.

### Her katman ne bilir

**Domain**

- `Money` kesin ve negatif olmayan bir kuruş tutarıdır.
- `Email` kendini oluşturulma anında bir kez normalize eder.
- `Cart.add_product()` kullanılabilirliği ve stok sınırlarını zorlar.
- `Order.cancel()` ve `Order.transition_to()` durum makinesini zorlar.
- Domain hataları bir `code`, bir mesaj ve yapılandırılmış `details` taşır.

**Application**

- İş operasyonu başına bir sınıf: `CreateCustomerUseCase`, `CheckoutOrderUseCase`, …
- Command'lar değişmez dataclass'lardır. `UNSET`, "alan gönderilmedi" ile "alan null gönderildi"yi ayırır.
- Port'lar `typing.Protocol` tanımlarıdır: repository'ler, `UnitOfWork`, `PaymentGateway`,
  `NotificationSender`, `Clock`, `HealthProbe`.
- Bir use case orkestre eder: yükle → domain'e sor → kalıcı kıl → commit et → domain nesnesi döndür.

**Infrastructure**

- `models.py`: aptal SQLAlchemy satırları. İş metodu yok.
- `mappers.py`: satır ↔ domain çevirisi.
- `repositories.py`: SQL, eager loading, atomik stok güncellemeleri, compare-and-set durum güncellemeleri.
- `unit_of_work.py`: tüm repository'lerin paylaştığı tek oturum ve tek transaction.
- `payments.py`, `notifications.py`, `clock.py`, `health.py`: simüle ve sistem adapter'ları.

**Presentation**

- Pydantic modelleri HTTP girdisini doğrular ve çıktıyı serileştirir.
- `from_entity()` classmethod'ları domain nesnelerini HTTP DTO'larına açıkça eşler.
- Router'lar HTTP'yi command'a çevirir ve tam olarak bir use case çağırır.
- `errors.py`, hem domain sözlüğünü hem HTTP durum kodlarını bilen tek modüldür.

### Bilinçli basitleştirmeler

| Basitleştirme | Neden | Üretim sistemi ne yapardı |
|---|---|---|
| Migration yerine `create_all()` | Şema evrimi bu aşamanın dersi değil | Alembic ile sürümlü migration'lar |
| Senkron FastAPI endpoint'leri | Use case'leri düz Python olarak tutar | Async endpoint'ler ve async port'lar |
| Simüle ödeme ve e-posta | Tekrarlanabilir testler ve demolar | Sağlayıcı SDK'ları, token'lar, retry'lar, idempotency anahtarları |
| Tek süreç, tek SQLite dosyası | Sıfır altyapı | PostgreSQL, connection pooling, replikalar |
| Kimlik doğrulama yok | Mimari karşılaştırmayı değiştirmeyen gürültü | Kenarda OAuth2 / JWT |
| Bildirimin sipariş transaction'ı içinde kaydı | Laboratuvarı görülebilir tutar | Outbox + relay, çünkü ağ I/O'su DB transaction'ı içinde olmamalı |

Bunlar en iyi uygulamalar değil, basitleştirmeler olarak etiketlenmiştir.

### WHY / WHAT / HOW / WHEN

| Soru | Bu aşamanın cevabı |
|---|---|
| **WHY** | İş kuralları FastAPI, SQLAlchemy veya SQLite'a bağımlı olmasın diye bağımlılıkları tersine çevirmek. |
| **WHAT** | Framework'ten bağımsız bir domain ve application çekirdeği; port'ları dış adapter'lar uygular. |
| **HOW** | `domain` içinde entity'ler + value object'ler; `application` içinde use case'ler + `Protocol` port'ları; dışarıda SQLAlchemy ve FastAPI adapter'ları; bir composition root bunları bağlar; bir import testi kuralı zorlar. |
| **WHEN** | Domain önemsiz değilse, birden fazla teslim mekanizması olasıysa veya veritabanına bağımlı testlerin maliyeti acıtmaya başladıysa. |

---

## 4. Mimari Diyagramı

### Eş merkezli katmanlar

```mermaid
flowchart TB
    subgraph Outer["Frameworks & Drivers"]
        F1[FastAPI]
        F2[SQLAlchemy]
        F3[SQLite]
    end

    subgraph Adapters["Interface Adapters"]
        A1[Routers & Pydantic schemas]
        A2[Repositories & mappers]
        A3[Payment & email adapters]
    end

    subgraph App["Application"]
        U1[Use cases]
        U2[Commands & PageResult]
        U3[Ports / UnitOfWork]
    end

    subgraph Core["Domain"]
        D1[Entities]
        D2[Value objects]
        D3[Rules & domain errors]
    end

    Outer --> Adapters
    Adapters --> App
    App --> Core
```

Oklar **izin verilen kaynak kod bağımlılıklarını** gösterir, çalışma zamanı çağrılarını değil. Çalışma
zamanında bir istek içe akar ve sonuçlar dışa akar, ama merkezdeki kod dışarıdan kodu asla import etmez.

### Bağımlılık kuralı ayrıntıda

```mermaid
flowchart LR
    P[Presentation] --> A[Application]
    A --> D[Domain]
    I[Infrastructure] -. implements ports .-> A
    I --> D
    C[Composition root] --> P
    C --> A
    C --> I
```

- Presentation, application'a (use case'ler) ve eşleme için domain tiplerine bağımlıdır.
- Application yalnızca domain'e bağımlıdır.
- Infrastructure, application **port'larına** ve domain entity'lerine bağımlıdır.
- Composition, somut adapter'ları örnekleyen tek yerdir.
- Noktalı ok tersine çevirmedir: arayüzün sahibi application'dır, uygulamayı infrastructure sağlar.

### Port'lar ve adapter'lar

```mermaid
flowchart LR
    subgraph Driving["Driving adapter"]
        HTTP[FastAPI routers]
    end

    subgraph Core["Application core"]
        UC[Use cases]
        P[[Ports]]
        UC --> P
    end

    subgraph Driven["Driven adapters"]
        SQL[(SQLAlchemy repositories)]
        PAY[Simulated payment gateway]
        MAIL[Simulated notification sender]
        CLOCK[System clock]
    end

    HTTP --> UC
    P -. implemented by .-> SQL
    P -. implemented by .-> PAY
    P -. implemented by .-> MAIL
    P -. implemented by .-> CLOCK
```

HTTP bir **driving** adapter'dır (bir use case'i başlatır). Repository'ler, geçit ve gönderici **driven**
adapter'lardır (use case onları çağırır). Bu simetri, Aşama 3'ün açık hale getirdiği derstir.

### Modül düzeyinde görünüm

```mermaid
flowchart TB
    main[app/main.py<br/>create_app]
    comp[app/composition.py<br/>build_container]
    deps[presentation/api/deps.py<br/>FastAPI dependency wiring]
    routers[presentation/api/routers]
    schemas[presentation/api/schemas]
    errors[presentation/api/errors.py]
    ucs[application/use_cases]
    ports[application/ports.py]
    domain[domain/entities + value_objects + rules]
    repos[infrastructure/persistence/repositories.py]
    uow[infrastructure/persistence/unit_of_work.py]
    adapters[infrastructure/payments.py<br/>notifications.py<br/>clock.py<br/>health.py]

    main --> comp
    main --> deps
    main --> routers
    routers --> schemas
    routers --> ucs
    deps --> ucs
    deps --> comp
    deps --> uow
    ucs --> ports
    ucs --> domain
    repos -. implements .-> ports
    uow --> repos
    adapters -. implements .-> ports
    errors --> domain
    errors --> ucs
```

---

## 5. Klasör Yapısı

```text
02-clean-architecture/
├── app/
│   ├── domain/                         # merkez: framework yok
│   │   ├── entities/
│   │   │   ├── customer.py             # yeniden adlandır / e-posta değiştir / telefon değiştir
│   │   │   ├── product.py              # fiyat, stok ve kullanılabilirlik değişmezleri
│   │   │   ├── cart.py                 # birleştirme, stok sınırları, türetilmiş toplam
│   │   │   ├── order.py                # donmuş satırlar, durum makinesi, iptal
│   │   │   ├── payment.py              # pending / success / failed / refunded
│   │   │   └── notification.py
│   │   ├── enums.py                    # sipariş, ödeme ve bildirim durumları
│   │   ├── exceptions.py               # DomainError, ValidationError, BusinessRuleViolation
│   │   ├── rules.py                    # izin verilen sipariş durumu geçişleri
│   │   ├── value_objects.py            # Money, Email
│   │   └── __init__.py
│   │
│   ├── application/                    # orkestrasyon ve sözleşmeler
│   │   ├── commands.py                 # değişmez girdiler + UNSET sentinel'i
│   │   ├── common.py                   # PageResult[T]
│   │   ├── exceptions.py               # NotFoundError, ConflictError, PaymentDeclinedError
│   │   ├── ports.py                    # repository / UoW / geçit / gönderici / saat Protocol'leri
│   │   ├── use_cases/
│   │   │   ├── base.py                 # UseCase(uow, clock)
│   │   │   ├── customers.py
│   │   │   ├── products.py
│   │   │   ├── carts.py
│   │   │   ├── orders.py               # checkout, iptal, geçmiş, durum
│   │   │   └── notifications.py
│   │   └── __init__.py
│   │
│   ├── infrastructure/                 # adapter'lar
│   │   ├── persistence/
│   │   │   ├── models.py               # yalnızca SQLAlchemy satırları
│   │   │   ├── mappers.py              # satır <-> domain
│   │   │   ├── repositories.py         # SQL, eager loading, atomik güncellemeler
│   │   │   └── unit_of_work.py         # tek oturum, tek transaction
│   │   ├── clock.py                    # SystemClock
│   │   ├── database.py                 # engine, SQLite pragma'ları, create_all
│   │   ├── health.py                   # DatabaseHealthProbe
│   │   ├── notifications.py            # SimulatedEmailSender
│   │   ├── payments.py                 # SimulatedPaymentGateway
│   │   └── __init__.py
│   │
│   ├── presentation/                   # teslim mekanizması
│   │   └── api/
│   │       ├── routers/
│   │       │   ├── customers.py
│   │       │   ├── products.py
│   │       │   ├── carts.py
│   │       │   ├── orders.py
│   │       │   ├── notifications.py
│   │       │   └── health.py
│   │       ├── schemas/
│   │       │   ├── common.py           # Page[T], hata zarfı
│   │       │   ├── customer.py         # to_command() + from_entity()
│   │       │   ├── product.py
│   │       │   ├── cart.py
│   │       │   ├── order.py
│   │       │   ├── payment.py
│   │       │   └── notification.py
│   │       ├── deps.py                 # istek başına use case fabrikaları
│   │       └── errors.py               # exception -> HTTP zarfı
│   │   └── __init__.py
│   │
│   ├── composition.py                  # Container + build_container()
│   ├── config.py                       # pydantic-settings
│   ├── main.py                         # create_app()
│   └── __init__.py
│
├── tests/
│   ├── domain/                         # 35 saf test
│   ├── application/                    # 38 fake'li use case testi
│   ├── infrastructure/                 # 8 SQLAlchemy entegrasyon testi
│   ├── api/                            # 34 HTTP sözleşme testi
│   ├── fakes.py                        # bellek içi UoW, repository'ler, geçit, gönderici
│   ├── helpers.py
│   ├── conftest.py
│   └── test_architecture.py            # 3 import kuralı koruması
│
├── .env.example
├── pytest.ini
├── requirements.txt
├── README.md
└── README.tr.md
```

Bağımlılık yönü klasör adlarında görünür. `domain/` içindeki bir dosya `infrastructure/`'dan import
ederse, mimari testi bir gözden geçiren kişi fark etmeden önce başarısız olur.

---

## 6. Kullanılan Teknolojiler

| Kaygı | Seçim | Sürüm kısıtı |
|---|---|---|
| Dil | Python | 3.12+ (3.14 üzerinde doğrulandı) |
| Web framework | FastAPI | `>=0.115,<1.0` |
| ASGI sunucu | Uvicorn | `>=0.30,<1.0` |
| ORM | SQLAlchemy 2.x | `>=2.0.30,<3.0` |
| Doğrulama | Pydantic 2.x | `>=2.8,<3.0` |
| Ayarlar | pydantic-settings | `>=2.4,<3.0` |
| E-posta doğrulama | email-validator | `>=2.2,<3.0` |
| Veritabanı | SQLite | standart kütüphane sürücüsü |
| Testler | Pytest + HTTPX / TestClient | `pytest>=8.3,<9.0`, `httpx>=0.27,<1.0` |

### Bilinçli olarak olmayan teknolojiler

- **Alembic.** Şema evrimi buradaki ders değil ve `create_all()` kurulumu küçük tutar. Aşama 1 ve Aşama 2
  bunu bir sınırlama olarak belgeler.
- **Bir dependency-injection container kütüphanesi.** `build_container()` ve FastAPI bağımlılıkları,
  bağlamayı açık kılmaya yeter.
- **Docker.** Her aşama yerel bir süreç olarak çalışır.
- **Redis / RabbitMQ.** Cache ve mesajlaşma aşamalarına kadar gerekli değil.

---

## 7. Bu Teknolojileri Neden Seçtik?

**Python 3.12+.** Mimari kodda görünmelidir. Python, entity'lerin, protocol'lerin ve use case'lerin
boilerplate altında kaybolmak yerine diyagramlar gibi okunmasını sağlar.

**FastAPI.** Tipli istek ayrıştırma, dependency injection ve OpenAPI üretimi sağlar. En önemlisi, tamamen
`presentation/` içinde tutulabilir. Framework bir teslim detayıdır, uygulama değil.

**SQLAlchemy 2.x.** Gerçek transaction'lar, kısıtlar ve koşullu güncellemeler stok dersi için önemlidir.
SQLAlchemy adapter sınırını da dürüst kılar: ORM yalnızca `infrastructure/persistence/` içinde görünür.

**Pydantic 2.x.** HTTP girdisini doğrular ve çıktıyı serileştirir. Bu aşamada bilinçli olarak domain
entity'leri veya application command'ları için *kullanılmaz*. `to_command()` / `from_entity()` metotları
çeviriyi açık kılar.

**SQLite.** Sıfır kurulum ve fazla satışı engelleyen koşullu `UPDATE ... WHERE stock >= n` ifadesini
destekler. Yerel timezone tipinin olmaması, adapter'daki bir `UTCDateTime` dekoratörü ile çözülür.

**Pytest + HTTPX.** Hızlı süreç içi API testleri, basit fixture'lar ve container'ı bellek içi SQLite
engine'i üzerine kurulmuş biriyle değiştirebilme.

**ABC yerine `typing.Protocol`.** Port'lar adapter'ların bir şeyden miras almasını gerektirmez. Doğru
metotlara sahip olduğu sürece bir fake geçerli bir uygulamadır; bu testleri ve adapter'ları gevşek bağlı
tutar.

### Değerlendirilen alternatifler

| Karar | Alternatif | Burada neden seçmedik |
|---|---|---|
| Framework'süz domain | İş metotlu Active Record / ORM entity'leri | Yazması hızlı, ama kuralları SQLAlchemy'ye bağlar ve saf testleri imkânsız kılar |
| `Protocol` port'ları | Soyut temel sınıflar (ABC) | Daha fazla miras ve import bağlaşımı; `Protocol` yapısal ve daha hafif |
| Elle yazılmış mapper'lar | Her yerde Pydantic `from_attributes` | Domain veya application'da Pydantic bağımlılık kuralını ihlal eder |
| Operasyon başına bir use case | Çok metotlu tek service | Küçük uygulamalarda basit; bağımlılıkları gizler ve mini-monolite dönüşür |
| Açık composition root | Service locator / global container | Gizli bağımlılıklar, zor testler, framework sızıntısı |

---

## 8. Önemli Kavramlar

### Bağımlılıkların tersine çevrilmesi

Üst düzey politika (checkout kuralları) alt düzey detaya (SQL) bağımlı olmamalıdır. İkisi de politikanın
sahip olduğu bir soyutlamaya bağımlı olur. Bu aşamada politika application katmanıdır ve soyutlama
`UnitOfWork` / repository protocol'leridir.

```python
# app/application/ports.py
class UnitOfWork(Protocol):
    customers: CustomerRepository
    products: ProductRepository
    carts: CartRepository
    orders: OrderRepository
    payments: PaymentRepository
    notifications: NotificationRepository

    def commit(self) -> None: ...
    def rollback(self) -> None: ...
    def close(self) -> None: ...
```

Use case bu protocol'ü import eder. SQLAlchemy use case içinde asla görünmez.

### Entity'ler ve kalıcılık modelleri

Bir domain entity'si davranışı ve değişmezleri olan bir Python nesnesidir. Bir kalıcılık modeli bir
veritabanı satırıdır. Farklı olmalarına izin verilir.

```python
# domain: davranış ve değişmezler
@dataclass(slots=True)
class Product:
    id: int | None
    name: str
    price: Money
    stock_quantity: int
    is_active: bool
    ...

    def set_stock(self, stock_quantity: int, now: datetime) -> None:
        if stock_quantity < 0:
            raise ValidationError("Stock cannot be negative")
        self.stock_quantity = stock_quantity
        self.touch(now)
```

```python
# infrastructure: bir satır, iş akışı yok
class ProductModel(TimestampMixin, Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    price_cents: Mapped[int] = mapped_column(Integer)
    stock_quantity: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean)
```

İki şekli de bilen tek yer `mappers.py`'dir.

### Value object'ler

`Money` ve `Email` değişmezlerini oluşturulma anında korur:

```python
@dataclass(frozen=True, slots=True)
class Money:
    cents: int

    def __post_init__(self) -> None:
        if not isinstance(self.cents, int):
            raise ValidationError("Money must be expressed in integer cents")
        if self.cents < 0:
            raise ValidationError("Money cannot be negative")

    @classmethod
    def from_amount(cls, amount: Decimal | str | int) -> "Money":
        ...
        if cents != cents.to_integral_value():
            raise ValidationError("Amount must have at most two decimal places")
        return cls(int(cents))
```

Hiçbir use case bir e-postayı küçük harfe çevirmeyi veya kuruşların tam sayı olduğunu doğrulamayı
hatırlamak zorunda değildir.

### Use case'ler

Operasyon başına bir sınıf. Her `execute()` değişmek için tek bir nedene sahiptir.

```python
class GetOrderUseCase(UseCase):
    def execute(self, order_id: int) -> Order:
        order = self.uow.orders.get(order_id)
        if order is None:
            raise NotFoundError.for_resource("order", order_id)
        return order
```

Constructor injection açıktır:

```python
class UseCase:
    def __init__(self, uow: UnitOfWork, clock: Clock) -> None:
        self.uow = uow
        self.clock = clock
```

Service locator yok, gizli global durum yok.

### Command'lar ve `UNSET`

PATCH her alan için üç duruma ihtiyaç duyar: gönderilmedi, değerle gönderildi, null olarak gönderildi.
Pydantic modelleri `model_fields_set` bilir, ama application katmanı Pydantic import edemez. Çözüm,
değişmez bir command artı bir sentinel'dir:

```python
class _UnsetType:
    __slots__ = ()

UNSET: Final = _UnsetType()

@dataclass(frozen=True, slots=True)
class UpdateCustomer:
    customer_id: int
    name: str | _UnsetType = UNSET
    email: str | _UnsetType = UNSET
    phone: str | None | _UnsetType = UNSET
```

HTTP şeması hangi alanların mevcut olduğuna karar verir ve command'ı buna göre kurar. Use case bir
değişikliği uygulamadan önce `is not UNSET` kontrol eder.

### Port'lar ve adapter'lar

Port'lar kullanıldıkları yerde (application) tanımlanır, uygulandıkları yerde (infrastructure) değil.
Bağımlılığı içe bakan şey budur.

```python
class PaymentGateway(Protocol):
    provider_name: str

    def charge(
        self,
        *,
        amount_cents: int,
        card_number: str,
        card_holder: str,
        order_reference: str,
    ) -> PaymentResult: ...

    def refund(self, *, provider_reference: str | None, amount_cents: int) -> bool: ...
```

`SimulatedPaymentGateway` ve `FakePaymentGateway`, ondan miras almadan bu protocol'ü karşılar.

### Unit of Work ve transaction sınırı

Repository'ler asla commit etmez. Use case iş operasyonunun ne zaman tamamlandığına karar verir.

```python
class SqlAlchemyUnitOfWork:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.customers = SqlAlchemyCustomerRepository(session)
        self.products = SqlAlchemyProductRepository(session)
        self.carts = SqlAlchemyCartRepository(session)
        self.orders = SqlAlchemyOrderRepository(session)
        self.payments = SqlAlchemyPaymentRepository(session)
        self.notifications = SqlAlchemyNotificationRepository(session)

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()

    def close(self) -> None:
        self.session.close()
```

FastAPI istek başına bir UnitOfWork oluşturur ve bir `finally` bloğunda kapatır. Commit edilmemiş bir
oturumu kapatmak otomatik olarak geri alır.

### Composition root

Application katmanı infrastructure'ı import edemez. İkisinin de dışında bir şey onları bağlamalıdır. O şey
`composition.py`'dir:

```python
def build_container(
    settings: Settings,
    *,
    engine: Engine | None = None,
    session_factory: sessionmaker[Session] | None = None,
    gateway: PaymentGateway | None = None,
    clock: Clock | None = None,
) -> Container:
    engine = engine or build_engine(settings.database_url)
    factory = session_factory or sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    clock = clock or SystemClock()
    return Container(
        engine=engine,
        session_factory=factory,
        gateway=gateway or SimulatedPaymentGateway(),
        notification_sender=SimulatedEmailSender(clock),
        clock=clock,
        health_probe=DatabaseHealthProbe(factory),
    )
```

Container bir engine, session factory, geçit ve saat kabul ettiği için, testler iç kısımları yamalamadan
her dış bağımlılığı değiştirebilir.

### Açık DTO eşlemesi

Presentation katmanı domain nesneleri için `from_attributes`'a güvenmez. Açıkça eşler:

```python
class CustomerRead(BaseModel):
    ...
    @classmethod
    def from_entity(cls, customer: Customer) -> "CustomerRead":
        return cls(
            id=customer.id,
            name=customer.name,
            email=customer.email.value,
            phone=customer.phone,
            created_at=customer.created_at,
            updated_at=customer.updated_at,
        )
```

API, veritabanından ve domain'den bağımsız olarak evrilebilir.

### Domain hataları ve HTTP durum kodları

Domain `ValidationError` veya `BusinessRuleViolation` fırlatır. Application `NotFoundError`,
`ConflictError` veya `PaymentDeclinedError` fırlatır. İkisi de FastAPI import etmez.
`presentation/api/errors.py` bunları durum kodlarına ve tek bir JSON zarfına eşler.

### Atomik stok rezervasyonu

Yarış koşulunun sahibi domain değil, adapter'dır:

```python
statement = (
    update(ProductModel)
    .where(
        ProductModel.id == product_id,
        ProductModel.is_active.is_(True),
        ProductModel.stock_quantity >= quantity,
    )
    .values(stock_quantity=ProductModel.stock_quantity - quantity)
)
result = self.session.execute(statement)
return result.rowcount == 1
```

Hakem veritabanıdır. `rowcount == 0`, başka bir isteğin yarışı kazandığı anlamına gelir; use case bunu
bir çakışmaya dönüştürür ve geri alır.

### Durum geçişleri için compare-and-set

İptal ve karşılama mevcut durumu `WHERE` cümlesinde kullanır, böylece iki eşzamanlı istek ikisi de
başarılı olamaz:

```python
update(OrderModel)
.where(OrderModel.id == order_id, OrderModel.status == expected)
.values(status=target)
```

Geçişin yasal olup olmadığına hâlâ domain karar verir. Adapter yalnızca yazmayı koşullu kılar.

### Bu aşamada WHY / WHAT / HOW / WHEN

- **WHY** domain'i saf tutmak: kurallar framework'lerden, veritabanlarından ve taşıma katmanlarından
  daha uzun yaşar.
- **WHAT** entity'ler + value object'ler, use case'ler + port'lar, adapter'lar, composition root, HTTP
  eşlemesi.
- **HOW** `Protocol` ile bağımlılıkların tersine çevrilmesi; transaction'lar için `UnitOfWork`;
  satır/entity çevirisi için mapper'lar; açık DTO'lar; CI'da bir import testi.
- **WHEN** domain karmaşık veya uzun ömürlüyse, ya da her kural veritabanı gerektirdiği için testler
  yavaşladığında.

---

## 9. Bir İstek Uygulamadan Nasıl Geçer?

### Checkout: `POST /api/v1/customers/1/orders`

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant R as FastAPI router
    participant S as OrderCreate schema
    participant UC as CheckoutOrderUseCase
    participant U as UnitOfWork
    participant DB as SQLite
    participant G as PaymentGateway
    participant N as NotificationSender

    C->>R: POST /api/v1/customers/1/orders
    R->>S: validate JSON
    S-->>R: Checkout command
    R->>UC: execute(command)
    UC->>U: customers.get(1)
    U->>DB: SELECT customer
    UC->>U: carts.get_by_customer(1)
    U->>DB: SELECT cart + items + products
    UC->>UC: validate availability and stock
    UC->>UC: Order.create() snapshots lines and total
    UC->>U: orders.add(order)
    U->>DB: INSERT order + items
    UC->>U: products.reserve_stock(product, qty)
    U->>DB: UPDATE products ... WHERE stock >= qty
    UC->>G: charge(amount, card, order reference)
    alt approved
        G-->>UC: PaymentResult(success, SIM-...)
        UC->>U: payment.mark_succeeded(), order.mark_confirmed()
        UC->>U: cart.clear(), notifications.add(...)
        UC->>U: commit()
        UC-->>R: Order
        R-->>C: 201 CONFIRMED
    else declined
        G-->>UC: PaymentResult(declined)
        UC->>U: payment.mark_failed(), order.mark_payment_failed()
        UC->>U: release_stock() for every line
        UC->>U: commit() failure record
        UC-->>R: PaymentDeclinedError
        R-->>C: 402 payment_declined
    end
```

Router dört şey yapar: doğrular, bir command kurar, tek bir use case çağırır, sonucu eşler. SQL'i, stok
kurallarını veya ödeme kurallarını bilmez.

### Bir okuma isteği: `GET /api/v1/products?search=keyboard`

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant R as Product router
    participant UC as ListProductsUseCase
    participant U as UnitOfWork
    participant DB as SQLite

    C->>R: GET /api/v1/products?search=keyboard
    R->>UC: execute(ListProducts(...))
    UC->>U: products.list(...)
    U->>DB: SELECT ... WHERE name ILIKE '%keyboard%'
    DB-->>U: rows
    U-->>UC: PageResult[Product]
    UC-->>R: PageResult[Product]
    R->>R: ProductRead.from_entity() per item
    R-->>C: 200 Page[ProductRead]
```

Okumalar aynı yolu izler. Router'dan SQLAlchemy'ye bir kısayol yoktur.

### Önlenen anti-pattern

```python
# Bu Aşama 2'de yok.
@router.get("/products")
def list_products(db: Session = Depends(get_db)):
    return db.scalars(select(ProductModel)).all()
```

Bu kısayol HTTP sözleşmesini kalıcılık modeline bağlar ve doğrulama ile eşlemeyi atlar.

---

## 10. Adım Adım Çalışma Akışı

### Uygulama başlangıcı

1. `create_app()` ayarları `get_settings()` üzerinden okur.
2. Eğer container verilmediyse, `build_container(settings)` engine, session factory, geçit, bildirim
   gönderici, saat ve sağlık yoklayıcıyı oluşturur.
3. `create_app()` container'ı `app.state.container` üzerine koyar.
4. FastAPI lifespan, testler devre dışı bırakmadıysa `init_database(container)` çağırır.
5. `init_db()` kalıcılık modellerini import eder (mapper'ları kaydederek) ve
   `Base.metadata.create_all()` çalıştırır.
6. Router'lar `/api/v1` altında yer alır; `/health` sürümlü önekin dışındadır.

### Mutlu yol checkout

1. Router `OrderCreate`'i doğrular; `to_command()` bir `Checkout` command'ı üretir.
2. `get_uow()` bu istek için bir `SqlAlchemyUnitOfWork` oluşturur.
3. `CheckoutOrderUseCase` müşteriyi ve sepeti port'lar üzerinden yükler.
4. Use case ürün kullanılabilirliğini ve güncel stoğu doğrular.
5. `Order.create()` ürün adlarını ve fiyatlarını dondurur ve toplamı `Money` ile hesaplar.
6. `orders.add(order)` siparişi ve satırlarını ekler, sipariş id'sini atar.
7. Her satır koşullu bir `UPDATE` ile rezerve edilir. Kaybedilen bir yarış çakışma fırlatır ve geri alır.
8. `PENDING` durumunda bir `Payment` entity'si oluşturulur ve siparişe eklenir.
9. Geçit toplamı çeker. Başarıda ödeme `SUCCESS`, sipariş `CONFIRMED` olur.
10. Sepet temizlenir ve bir `ORDER_CREATED` bildirimi kaydedilir.
11. `commit()` sipariş, stok, ödeme, sepet ve bildirim değişikliklerini birlikte kalıcı kılar.
12. Use case siparişi yeniden yükler ve bir domain entity'si döndürür.
13. Router `OrderRead.from_entity()` ile eşler ve `201` döndürür.

### Reddedilen ödeme

1. Stok zaten rezerve edilmiştir.
2. Geçit bir nedenle başarısızlık döndürür.
3. Ödeme `FAILED`, sipariş `PAYMENT_FAILED` olur.
4. `release_stock()` rezerve edilmiş her satırı geri verir.
5. `commit()` başarısız denemeyi kaydeder.
6. Use case `PaymentDeclinedError` fırlatır.
7. Presentation katmanı bunu `code = payment_declined` ve sipariş id'si ile `402`'ye eşler.
8. Sepet, müşteri başka bir kartla tekrar deneyebilsin diye bilinçli olarak korunur.

### İptal

1. Sipariş, satırları ve ödemesiyle birlikte yüklenir.
2. `order.cancel(now)` durum makinesini kontrol eder ve `CANCELLED` + `cancelled_at` ayarlar.
3. `orders.try_transition(expected=CONFIRMED, target=CANCELLED, cancelled_at=now)` bir compare-and-set
   yapar. Eşzamanlı bir iptal kaybeder ve `409` alır.
4. Her sipariş satırı için stok geri verilir.
5. Başarılı ödeme geçit üzerinden iade edilir ve `REFUNDED` olarak işaretlenir.
6. Bir `ORDER_CANCELLED` bildirimi kaydedilir.
7. `commit()` hepsini kalıcı kılar.
8. Yanıt, iptal edilmiş siparişle birlikte `200`'dür.

### Karşılama durumu

1. Sipariş yüklenir.
2. `order.transition_to(target)` `CONFIRMED → SHIPPED → DELIVERED` geçişini doğrular.
3. `orders.try_transition(expected=current, target=target)` yazmayı koşullu kılar.
4. Geçersiz bir geçiş `BusinessRuleViolation` fırlatır ve `409 invalid_transition`'a eşlenir.
5. `PATCH /orders/{id}/status` asla iptal edemez; iptal ayrı bir use case'tir.

---

## 11. Önemli Kod Dosyalarının Açıklaması

### `app/domain/value_objects.py`

`Money` ve `Email` tanımlar. `Money` tam sayı kuruş saklar ve iki ondalıklı bir `Decimal` görünümü sunar.
Float'ları, negatif değerleri ve kesirli kuruşları reddeder. `Email` oluşturulma anında kırpar ve küçük
harfe çevirir ve şekli bir kez doğrular.

Neden önemli: her use case, doğrulamayı tekrarlamadan kesin para ve normalize bir e-posta elde eder.

Alternatif: bir para kütüphanesi veya doğrudan `Decimal`. Geçersiz paranın var olamaması için bir value
object seçtik.

### `app/domain/entities/order.py`

Sipariş en zengin entity'dir. `Order.create()` satırları dondurur; `attach_payment()` denemeyi bağlar;
`cancel()` ve `transition_to()` durum makinesini zorlar.

```python
def cancel(self, now: datetime) -> None:
    if self.status == OrderStatus.CANCELLED:
        raise BusinessRuleViolation(
            "Order is already cancelled",
            details={"reason": "already_cancelled", "order_id": self.id},
        )
    if self.status != OrderStatus.CONFIRMED:
        raise BusinessRuleViolation(
            f"Order in status {self.status.value} cannot be cancelled",
            details={
                "reason": "invalid_transition",
                "current_status": self.status.value,
                "allowed_statuses": [OrderStatus.CONFIRMED.value],
            },
        )
    self.status = OrderStatus.CANCELLED
    self.cancelled_at = now
    self.touch(now)
```

Hata detayları bilinçli olarak yapılandırılmıştır: presentation katmanı bunları değiştirmeden döndürür,
böylece istemciler metni ayrıştırmadan `reason` üzerine hareket edebilir.

### `app/application/ports.py`

Application ile dış dünya arasındaki sözleşme. Repository'ler domain entity'leri döndürür, asla ORM
satırları değil. `UnitOfWork` repository'leri ve transaction metotlarını sunar. `PaymentGateway`,
`NotificationSender`, `Clock` ve `HealthProbe` da birer port'tur.

Bu dosya bağımlılıkların tersine çevrildiği noktadır. Eğer SQLAlchemy import ederse mimari bozulur. Koruma
testi bunun olmamasını zorlar.

### `app/application/use_cases/orders.py`

Checkout orkestrasyonu aşamanın en net örneğidir. Şunları yapar:

- port'lar üzerinden yükler,
- domain'e doğrulama ve dondurma işini yaptırır,
- stoğu atomik olarak rezerve eder,
- ödeme port'unu çağırır,
- bir bildirim kaydeder,
- transaction sınırına karar verir,
- HTTP exception'ları yerine application hataları fırlatır.

```python
if not result.success:
    reason = result.failure_reason or "declined"
    payment.mark_failed(reason, now)
    order.mark_payment_failed(now)
    for product, quantity in lines:
        self.uow.products.release_stock(product.id or 0, quantity)

    self.uow.orders.save(order)
    self.uow.payments.save(payment)
    self.uow.commit()
    raise PaymentDeclinedError(order_id=order.id, reason=reason)
```

Aşama 1'den bilinçli farka dikkat edin: Aşama 1 de başarısızlık kaydını commit ediyordu, ama transaction
sınırı `Session` import eden bir service içindeydi. Burada use case, yalnızca bir protocol'e bağlı kalarak
sınırın sahibidir.

### `app/infrastructure/persistence/mappers.py`

Saf fonksiyonlar: `to_customer(row)`, `to_product(row)`, `to_cart(row)`, `to_order(row)`,
`to_notification(row)` ve ters yön için `apply_*` fonksiyonları. İş kuralı yok, sorgu yok.

Eşlemeyi ayırmak her iki tarafı da test edilebilir kılar ve ORM modellerinin kazara domain nesnesine
dönüşmesini önler.

### `app/infrastructure/persistence/repositories.py`

SQL adapter'ı. İki detay dikkat hak eder:

1. **Eager loading.** `selectinload(CartModel.items).selectinload(CartItemModel.product)`, her satırı
   eşlemenin yol açacağı N+1 sorgularını önler.
2. **Koşullu yazmalar.** `reserve_stock()` ve `try_transition()` ön koşulu `WHERE` cümlesine koyar.

```python
statement = (
    update(ProductModel)
    .where(
        ProductModel.id == product_id,
        ProductModel.is_active.is_(True),
        ProductModel.stock_quantity >= quantity,
    )
    .values(stock_quantity=ProductModel.stock_quantity - quantity)
)
result = self.session.execute(statement)
return result.rowcount == 1
```

### `app/infrastructure/persistence/unit_of_work.py`

Tek oturum, tüm repository'ler onu paylaşır. `commit()`, `rollback()` ve `close()`, application'ın
çağırabileceği tek transaction işlemleridir. Commit edilmemiş bir oturumu kapatmak geri alır.

### `app/composition.py`

Composition root. `SimulatedPaymentGateway`, `SimulatedEmailSender`, `DatabaseHealthProbe` ve
`SqlAlchemyUnitOfWork`'ü bir arada bilen tek modüldür. Testler `build_container(...)`'ı bellek içi bir
engine ve bir fake geçitle çağırır.

### `app/presentation/api/schemas/customer.py`

Sınırın iki yönünü de gösterir:

```python
def to_command(self) -> CreateCustomer:
    return CreateCustomer(name=self.name, email=str(self.email), phone=self.phone)

@classmethod
def from_entity(cls, customer: Customer) -> "CustomerRead":
    return cls(
        id=customer.id,
        name=customer.name,
        email=customer.email.value,
        ...
    )
```

`model_fields_set` yalnızca burada, gönderilmeyen alanlar için `UNSET` içeren bir command kurmak amacıyla
kullanılır.

### `app/presentation/api/deps.py`

FastAPI bağlaması. İstek başına bir UnitOfWork ve her bağımlılık için bir use case oluşturur. Use case'ler
container'ın saatini, geçidini ve göndericisini alır, böylece HTTP katmanı infrastructure'ı asla
örneklemez.

```python
def get_uow(container: Container = Depends(get_container)):
    uow = container.unit_of_work()
    try:
        yield uow
    finally:
        uow.close()
```

### `app/presentation/api/errors.py`

Domain ve application hatalarını HTTP'ye eşler. FastAPI'yi, SQLAlchemy'nin `IntegrityError`'ını ve iki iç
hata hiyerarşisini import eder. Hiçbir iç modül onu import etmez.

### `tests/test_architecture.py`

Kural belgelenmez, zorlanır:

```python
def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return modules
```

Eğer `app/domain/` `sqlalchemy` veya `app/infrastructure` import ederse, test paketi tam dosya ve modülle
başarısız olur.

### İlk nereye bakmalı

1. `app/domain/entities/order.py` — kurallar.
2. `app/application/ports.py` — tersine çevirme.
3. `app/application/use_cases/orders.py` — orkestrasyon.
4. `app/infrastructure/persistence/repositories.py` — adapter.
5. `app/presentation/api/schemas/customer.py` — sınır eşlemesi.
6. `tests/test_architecture.py` — koruma.

---

## 12. Veritabanı Tasarımı

Şema bilinçli olarak Aşama 1 ile aynıdır. Mimari değişti; veri modeli değişmedi.

### ER diyagramı

```mermaid
erDiagram
    CUSTOMERS ||--|| CARTS : owns
    CUSTOMERS ||--o{ ORDERS : places
    CUSTOMERS ||--o{ NOTIFICATIONS : receives

    CARTS ||--o{ CART_ITEMS : contains
    PRODUCTS ||--o{ CART_ITEMS : referenced_by

    ORDERS ||--o{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : referenced_by
    ORDERS ||--o| PAYMENTS : has
    ORDERS ||--o{ NOTIFICATIONS : about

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
        int customer_id FK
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
        datetime created_at
        datetime updated_at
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
        datetime created_at
    }
```

### Tablolar ve kısıtlar

| Tablo | Önemli kısıtlar |
|---|---|
| `customers` | `email` tekil ve indeksli; `Email` value object'i tarafından küçük harfe çevrilir |
| `products` | `price_cents > 0`; `stock_quantity >= 0` |
| `carts` | `customer_id` tekil, müşteri başına bir sepet |
| `cart_items` | `(cart_id, product_id)` tekil; `quantity > 0` |
| `orders` | `total_cents >= 0`; `(customer_id, created_at)` indeksi |
| `order_items` | `unit_price_cents > 0`; `quantity > 0`; `line_total_cents > 0` |
| `payments` | `amount_cents > 0`; siparişle bire bir ilişki |
| `notifications` | müşteriye göre indeksli; `order_id` nullable ve `ON DELETE SET NULL` |

### Fiyatlar neden tam sayı

SQLite'ta kesin bir `DECIMAL` depolama sınıfı yoktur. Kayan nokta `0.1 + 0.2 != 0.3` yapar. Tam sayı
kuruş her yerde kesindir: veritabanında, `Money` içinde ve aritmetikte.

### Sipariş satırları neden donmuş kopya

`order_items.product_name`, `unit_price_cents` ve `line_total_cents` checkout sırasında kopyalanır. Domain
`OrderItem` donmuş bir kopyadır. Sonraki bir fiyat değişikliği geçmişi yeniden yazmamalıdır.

### Sepet toplamı neden saklanmaz

`Cart.total`, `CartItem.line_total` toplamıdır ve her satır ürünün güncel fiyatını kullanır. Saklanan bir
toplam, bir fiyat değiştiği anda bayatlar. Bu bilinçli bir ödünleşimdir: okumalar daha çok iş yapar, ama
sepet her zaman doğrudur.

### Müşteri başına neden bir sepet

Müşteri aggregate'i tam olarak bir sepete sahiptir. `CreateCustomerUseCase` onu aynı transaction içinde
oluşturur, böylece `GET /cart` hiçbir zaman durum uydurmak zorunda kalmaz.

### Durum değerleri

- `OrderStatus`: `PENDING`, `CONFIRMED`, `PAYMENT_FAILED`, `SHIPPED`, `DELIVERED`, `CANCELLED`.
- `PaymentStatus`: `PENDING`, `SUCCESS`, `FAILED`, `REFUNDED`.
- `NotificationType`: `ORDER_CREATED`, `ORDER_CANCELLED`.
- `NotificationStatus`: `SENT`, `FAILED`.

SQLAlchemy enum'ları string olarak saklar (`native_enum=False`, length 32); bu SQLite'ı taşınabilir tutar
ve yalnızca PostgreSQL'e özgü enum tiplerinden kaçınır.

### Migration yok

`Base.metadata.create_all()` kullanılır. Bu, boş bir veritabanıyla başlayan ve açıkça bir dağıtım
stratejisi olmayan bir laboratuvar için kabul edilebilir. Bir kolon eklemek SQLite dosyasını silmeyi
gerektirir.

Üretim sistemi Alembic kullanırdı ve infrastructure katmanı bunun doğru yeridir.

---

## 13. API Uç Noktaları ve Örnek İstekler

HTTP sözleşmesi **Aşama 1 ile birebir aynıdır**: 14 yol ve 19 operasyon.

| Metot | Yol | Amaç |
|---|---|---|
| `POST` | `/api/v1/customers` | Müşteri ve sepetini oluştur |
| `GET` | `/api/v1/customers/{customer_id}` | Müşteriyi oku |
| `PATCH` | `/api/v1/customers/{customer_id}` | Müşteriyi kısmi güncelle |
| `POST` | `/api/v1/products` | Ürün oluştur |
| `GET` | `/api/v1/products` | Listele, sayfala, ara, filtrele |
| `GET` | `/api/v1/products/{product_id}` | Ürünü oku |
| `PATCH` | `/api/v1/products/{product_id}` | Ürünü kısmi güncelle |
| `PATCH` | `/api/v1/products/{product_id}/stock` | Stok belirle |
| `GET` | `/api/v1/customers/{customer_id}/cart` | Sepeti oku |
| `POST` | `/api/v1/customers/{customer_id}/cart/items` | Ürün ekle veya birleştir |
| `PATCH` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | Adet değiştir |
| `DELETE` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | Ürün çıkar |
| `POST` | `/api/v1/customers/{customer_id}/orders` | Checkout |
| `GET` | `/api/v1/customers/{customer_id}/orders` | Sipariş geçmişi |
| `GET` | `/api/v1/orders/{order_id}` | Siparişi oku |
| `POST` | `/api/v1/orders/{order_id}/cancel` | İptal et ve iade yap |
| `PATCH` | `/api/v1/orders/{order_id}/status` | Karşılamayı ilerlet |
| `GET` | `/api/v1/customers/{customer_id}/notifications` | Simüle e-postaları listele |
| `GET` | `/health` | Servis ve veritabanı sağlığı |

### Örnek akış (bash / curl)

```bash
BASE=http://127.0.0.1:8000

# 1. Müşteri (sepeti otomatik oluşturulur)
curl -s -X POST $BASE/api/v1/customers \
  -H "Content-Type: application/json" \
  -d '{"name":"Ada Lovelace","email":"ada@example.com","phone":"555-0100"}'

# 2. Ürün
curl -s -X POST $BASE/api/v1/products \
  -H "Content-Type: application/json" \
  -d '{"name":"Mechanical Keyboard","price":"129.90","stock_quantity":10}'

# 3. Sepete iki adet ekle
curl -s -X POST $BASE/api/v1/customers/1/cart/items \
  -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":2}'

# 4. Sepeti incele
curl -s $BASE/api/v1/customers/1/cart

# 5. Checkout — onaylanan kart
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'

# 6. Reddedilen kart (dolu sepette) -> HTTP 402
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'

# 7. Siparişi iptal et -> stok geri verilir + ödeme iade edilir
curl -s -X POST $BASE/api/v1/orders/1/cancel

# 8. Karşılama durumu
curl -s -X PATCH $BASE/api/v1/orders/1/status \
  -H "Content-Type: application/json" \
  -d '{"status":"SHIPPED"}'

# 9. Geçmiş ve bildirimler
curl -s "$BASE/api/v1/customers/1/orders?limit=10&offset=0"
curl -s "$BASE/api/v1/customers/1/notifications"
```

### Filtre parametreleri

| Uç nokta | Parametre | Kurallar |
|---|---|---|
| `GET /products` | `limit` | 1–100, varsayılan 20 |
| | `offset` | ≥ 0, varsayılan 0 |
| | `search` | 1–100 karakter, büyük/küçük harf duyarsız ad eşleşmesi |
| | `is_active` | boolean |
| `GET /customers/{id}/orders` | `limit` | 1–100, varsayılan 20 |
| | `offset` | ≥ 0, varsayılan 0 |
| | `status` | sipariş durumlarından biri |
| `GET /customers/{id}/notifications` | `limit` | 1–100, varsayılan 20 |
| | `offset` | ≥ 0, varsayılan 0 |

---

## 14. Örnek Yanıtlar

### `201 Created` — müşteri

```json
{
  "id": 1,
  "name": "Ada Lovelace",
  "email": "ada@example.com",
  "phone": "555-0100",
  "created_at": "2026-01-01T10:00:00Z",
  "updated_at": "2026-01-01T10:00:00Z"
}
```

### `201 Created` — ürün

```json
{
  "id": 1,
  "name": "Mechanical Keyboard",
  "description": "Hot-swappable",
  "price": "129.90",
  "stock_quantity": 10,
  "is_active": true,
  "created_at": "2026-01-01T10:00:00Z",
  "updated_at": "2026-01-01T10:00:00Z"
}
```

Para, iki ondalıklı bir ondalık string olarak serileştirilir. Asla JSON float değildir.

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
  "created_at": "2026-01-01T10:00:00Z",
  "updated_at": "2026-01-01T10:05:00Z"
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
    "provider_reference": "SIM-444AD8CD6C16",
    "failure_reason": null,
    "amount": "259.80",
    "created_at": "2026-01-01T10:05:00Z"
  },
  "created_at": "2026-01-01T10:05:00Z",
  "updated_at": "2026-01-01T10:05:00Z",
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
    "provider_reference": "SIM-444AD8CD6C16",
    "failure_reason": null,
    "amount": "259.80",
    "created_at": "2026-01-01T10:05:00Z"
  },
  "created_at": "2026-01-01T10:05:00Z",
  "updated_at": "2026-01-01T10:10:00Z",
  "cancelled_at": "2026-01-01T10:10:00Z"
}
```

### `200 OK` — sayfalanmış sipariş geçmişi

```json
{
  "items": [
    {
      "id": 2,
      "customer_id": 1,
      "status": "CONFIRMED",
      "total": "259.80",
      "items": [],
      "payment": null,
      "created_at": "2026-01-01T10:10:00Z",
      "updated_at": "2026-01-01T10:10:00Z",
      "cancelled_at": null
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

(Yukarıdaki kısaltılmış öğe yalnızca zarfı gösterir; gerçek yanıtlar her zaman sipariş satırlarını ve
ödemeyi içerir.)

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

Başarısız sipariş `GET /orders/{id}` üzerinden `PAYMENT_FAILED` durumuyla okunabilir kalır ve sepet hâlâ
ürünleri içerir.

### `409 Conflict` — yetersiz stok

```json
{
  "error": {
    "code": "conflict",
    "message": "Only 2 unit(s) of 'Mechanical Keyboard' are available",
    "details": {
      "reason": "insufficient_stock",
      "product_id": 1,
      "requested": 3,
      "available": 2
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
      "body": "Hello Ada Lovelace,\n\nYour order #1 has been cancelled.\nRefunded amount: 259.80\n\nThis is a simulated email from the clean architecture lab.",
      "status": "SENT",
      "created_at": "2026-01-01T10:10:00Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

---

## 15. Hata Yönetimi

### Her şey için tek zarf

```json
{
  "error": {
    "code": "not_found",
    "message": "Customer 999 was not found",
    "details": {
      "resource": "customer",
      "id": 999
    }
  }
}
```

Aynı şekil iş hatalarını, doğrulama hatalarını, HTTP hatalarını ve veritabanı kısıt ihlallerini kapsar.
İstemciler `error.code` üzerine dallanabilir ve `error.details.reason`'ı inceleyebilir.

### Eşleme tablosu

| Kaynak | Exception | HTTP | `error.code` |
|---|---|---|---|
| Domain | `ValidationError` | 422 | `validation_error` |
| Domain | `BusinessRuleViolation` | 409 | `conflict` |
| Application | `NotFoundError` | 404 | `not_found` |
| Application | `ConflictError` | 409 | `conflict` |
| Application | `PaymentDeclinedError` | 402 | `payment_declined` |
| FastAPI | `RequestValidationError` | 422 | `validation_error` |
| SQLAlchemy | `IntegrityError` | 409 | `conflict` with `reason = constraint_violation` |
| Starlette | `HTTPException` 404 | 404 | `not_found` |
| Starlette | `HTTPException` 405 | 405 | `method_not_allowed` |
| Starlette | diğer `HTTPException` | aynı | `http_error` |

### İç katmanlar neden `HTTPException` fırlatmaz

Domain ve application katmanları framework'ten bağımsızdır. Bir CLI, bir worker veya bir test onları
yeniden kullanabilir. `NotFoundError`'ın `404` anlamına geldiğini yalnızca `presentation/api/errors.py`
bilir.

### Doğrulama hataları

Pydantic, bir use case çalışmadan önce hatalı istekleri reddeder. İşleyici hata konumlarını korur:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": {
      "errors": [
        {
          "loc": ["body", "payment", "card_number"],
          "msg": "String should have at least 13 characters",
          "type": "string_too_short"
        }
      ]
    }
  }
}
```

Domain `ValidationError` aynı durum kodunu ve kodu kullanır, böylece bir value object reddi taşıma
düzeyinde bir istek şekli reddinden ayırt edilemez. Bu bilinçlidir: ikisi de istemci hatasıdır.

### Veritabanı kısıt yarışları

Use case'ler kopyaları önceden kontrol eder, ama iki eşzamanlı istek yine de tekil kısıta ulaşabilir.
`IntegrityError` işleyicisi SQL'i loglar ve genel bir `409` döndürür. Tablo veya kolon adlarını asla
sızdırmaz.

### Bilinçli olarak ele alınmayanlar

- Geçit hataları için retry politikası yok.
- Checkout veya iptal için idempotency anahtarı yok.
- Dead-letter queue yok, çünkü broker yok.
- Reddedilen kart ile sağlayıcı kesintisi arasında ayrım yok; bu simülasyonda ikisi de başarısızlıktır.

Bunlar gizli davranış değil, belgelenmiş sınırlamalardır. Sonraki aşamalar bunları ele alır.

---

## 16. Test Stratejisi

### Test düzeni

```mermaid
flowchart TB
    A["3 mimari test<br/>import kuralları"]
    B["34 API testi<br/>FastAPI + bellek içi SQLite"]
    C["8 altyapı testi<br/>SQLAlchemy + bellek içi SQLite"]
    D["38 application testi<br/>use case'ler + bellek içi fake'ler"]
    E["35 domain testi<br/>saf entity'ler ve value object'ler"]

    E --> D --> C --> B --> A
```

| Paket | Sayı | Neyi kanıtlar | Bağımlılıklar |
|---|---:|---|---|
| `tests/domain` | 35 | Value object'ler, sepet kuralları, sipariş durum makinesi, stok değişmezleri | yok |
| `tests/application` | 38 | Use case orkestrasyonu, transaction'lar, fazla satışı önleme, bildirimler | yalnızca bellek içi fake'ler |
| `tests/infrastructure` | 8 | Eşleme, eager loading, sepet satırı senkronu, atomik stok, geri alma | bellek içi SQLite |
| `tests/api` | 34 | HTTP sözleşmesi, durum kodları, hata zarfı, OpenAPI eşliği | FastAPI + bellek içi SQLite |
| `tests/test_architecture.py` | 3 | Domain/application import kuralları | yalnızca kaynak dosyalar |
| **Toplam** | **118** | | |

### Test veritabanı

Her API veya altyapı testi taze bir bellek içi SQLite engine'i alır:

```python
@pytest.fixture()
def engine() -> Iterator[Engine]:
    test_engine = build_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(test_engine)
    try:
        yield test_engine
    finally:
        Base.metadata.drop_all(test_engine)
        test_engine.dispose()
```

`StaticPool` tek bir bağlantıyı canlı tutar, böylece bellek içi veritabanı her oturumdan görünür olur.
Testler `ecommerce.db`'ye asla dokunmaz.

### Use case'ler için veritabanı yerine fake'ler

`tests/fakes.py` her port'u bellek içinde uygular:

- `InMemoryUnitOfWork` tüm repository'leri sahiplenir.
- `commit()` bir anlık görüntü saklar; `rollback()` son commit edilmiş anlık görüntüyü geri yükler.
- `InMemoryCartRepository` her satırı ürün repository'sinden yeniden doldurur, tıpkı bir JOIN gibi.
- `InMemoryOrderRepository` ödemeyi ödeme repository'sinden yeniden doldurur, tıpkı ayrı bir tablo gibi.
- `FakePaymentGateway` `0002` red kuralını yeniden üretir ve çekim/iadeleri kaydeder.
- `RecordingNotificationSender` I/O olmadan mesajları oluşturur.
- `FakeClock` her çağrıda bir saniye ilerler ve zaman damgalarını deterministik kılar.

Bu, aşamanın merkezi test edilebilirlik iddiasıdır. Aşama 1'in service testleri SQLite gerektiriyordu.
Aşama 2'nin use case testleri milisaniyeler içinde, veritabanı, FastAPI ve ağ olmadan çalışır.

Fake'ler adapter'lara bilinçli olarak sadıktır: bir fake kaydığında, gerçek SQLAlchemy'ye karşı çalışan
API testleri farkı yakalar.

### Domain testleri gerçek unit testlerdir

Fixture yok, veritabanı yok, framework yok. Örneğin:

```python
def test_cart_total_uses_current_product_price() -> None:
    cart = _cart()
    product = make_product(price="10.00")
    cart.add_product(product, 2, NOW)

    product.price = Money.from_amount(Decimal("11.00"))

    assert cart.total.amount == Decimal("22.00")
```

### Mimari koruma

```python
FORBIDDEN_IMPORTS = {
    "domain": (*FRAMEWORK_MODULES, "app.application", "app.infrastructure", "app.presentation"),
    "application": (*FRAMEWORK_MODULES, "app.infrastructure", "app.presentation"),
}
```

Test katmandaki her `.py` dosyasını gezer, import'ları `ast` ile ayrıştırır ve yasak bir bağımlılık
görünürse `<file> imports <module>` ile başarısız olur. Bir mimari diyagramı ile bir mimari arasındaki fark
budur.

### OpenAPI sözleşme testi

`tests/api/test_openapi_contract.py` 14 yol üzerindeki tam 19 operasyonu doğrular. Bir rota yeniden
adlandırılır, eklenir veya düşerse test başarısız olur. Aşama 1 / Aşama 2 karşılaştırmasını güvenilir
kılan şey budur: iki uygulama da aynı sözleşmeyi sunar.

### Testlerin kanıtladıkları

- Para aritmetiği kesindir ve kesirli kuruşları reddeder.
- Sepet kopyaları birleştirir, stoğa uyar ve güncel fiyatları kullanır.
- Sipariş satırları değişmez donmuş kopyalardır.
- Checkout stoğu rezerve eder, çeker, onaylar, sepeti temizler ve bildirim gönderir.
- Reddedilen ödeme stoğu geri verir, sepeti korur, `PAYMENT_FAILED` kaydeder ve `402` döndürür.
- İki müşteri son birimi fazla satamaz.
- İptal stoğu geri verir, tam olarak bir kez iade eder ve bildirim gönderir.
- Geçersiz geçişler `409` döndürür.
- Birleşik hata zarfı kararlıdır.
- Dış katmanlar domain veya application'a asla sızmaz.

### Testleri çalıştırma

```bash
pytest
# veya
python -m pytest -q
```

Beklenen sonuç:

```text
118 passed
```

### Deprecation uyarısı hakkında bir not

Starlette'in `TestClient`'ı şu anda `httpx` ile `httpx2` arasında bir uyarı verir. Zararsızdır ve
mimariyle ilgili değildir. Daha yeni bir `httpx` sabitlemek veya test istemcisini değiştirmek onu
kaldırırdı.

---

## 17. Yerelde Nasıl Çalıştırılır?

### Gereksinimler

- Python 3.12 veya daha yeni
- `pip`
- Docker yok, harici veritabanı yok, broker yok

### Windows (PowerShell)

```powershell
cd 02-clean-architecture
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# testler
python -m pytest -q

# çalıştır
python -m uvicorn app.main:app --reload
```

PowerShell aktivasyonu engellerse:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### macOS / Linux

```bash
cd 02-clean-architecture
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

python -m pytest -q
python -m uvicorn app.main:app --reload
```

### Ne başlar

- API: <http://127.0.0.1:8000>
- Swagger UI: <http://127.0.0.1:8000/docs>
- ReDoc: <http://127.0.0.1:8000/redoc>
- OpenAPI JSON: <http://127.0.0.1:8000/openapi.json>
- Sağlık: <http://127.0.0.1:8000/health>

İlk açılış `ecommerce.db` ve tüm tabloları oluşturur.

### Veritabanını sıfırla

Sunucuyu durdurun ve SQLite dosyasını silin:

```powershell
Remove-Item ecommerce.db
```

```bash
rm ecommerce.db
```

Sonraki açılış boş bir şemayı yeniden oluşturur.

### Yapılandırma

Varsayılanları geçersiz kılmak isterseniz `.env.example`'ı `.env` olarak kopyalayın:

```text
DATABASE_URL=sqlite:///./ecommerce.db
ENVIRONMENT=development
LOG_LEVEL=INFO
```

`Settings`, ortam değişkenlerinden veya `.env`'den yüklenir ve `get_settings()` süreç başına bir örneği
önbelleğe alır.

---

## 18. Sık Yapılan Hatalar

### 1. İş mantığını router'a koymak

```python
# yanlış: HTTP katmanı artık stok ve ödeme kurallarını biliyor
@router.post("/customers/{customer_id}/orders")
def checkout(customer_id: int, payload: OrderCreate, db: Session = Depends(get_db)):
    cart = db.scalar(select(CartModel).where(...))
    if not cart.items:
        raise HTTPException(409)
    ...
```

Router doğrulamalı, bir command kurmalı, tek bir use case çağırmalı ve sonucu eşlemelidir.

### 2. ORM modellerinin domain entity'sine dönüşmesine izin vermek

Eğer `OrderModel`'in `cancel()` ve `transition_to()` metotları varsa, domain SQLAlchemy'ye bağımlıdır ve
saf testler imkânsızdır. Davranışı `app/domain/entities/` içinde, eşlemeyi `mappers.py` içinde tutun.

### 3. Pydantic'i domain veya application'a import etmek

Pydantic bir teslim/doğrulama detayıdır. Command'lar dataclass'tır; port'lar domain entity'leri döndürür;
DTO'lar `presentation/api/schemas/` içinde yaşar. İhlalde mimari testi başarısız olur.

### 4. Use case'e SQL koymak

```python
# yanlış: application artık SQLAlchemy'ye bağımlı
self.uow.session.execute(update(ProductModel)...)
```

Use case `products.reserve_stock(...)` çağırmalıdır. SQL'in sahibi adapter'dır.

### 5. Repository içinde commit etmek

Commit eden bir repository unit of work'ü bozar. Bir iş operasyonu o zaman birkaç transaction üretebilir
ve sonraki bir hata önceki yazmaları geri alamaz.

### 6. UnitOfWork'ü kapatmayı unutmak

Hiç kapatılmayan commit edilmemiş bir oturum bir bağlantı tutar ve lock tutabilir. FastAPI bağımlılığı
tam bu nedenle onu bir `finally` bloğunda kapatır.

### 7. Sepeti stok rezervasyonu sanmak

Sepete eklemek stoğu düşürmemelidir. Terk edilmiş sepetler envanteri sonsuza kadar kilitler. Stok checkout
sırasında atomik olarak rezerve edilir.

### 8. Önce kontrol sonra güncelle stok

```python
if product.stock_quantity >= quantity:      # iki istek de geçebilir
    product.stock_quantity -= quantity
```

Koşullu `UPDATE ... WHERE stock_quantity >= quantity` veritabanını hakem yapar.

### 9. Para için float kullanmak

`0.1 + 0.2 != 0.3`. `Money` tam sayı kuruş saklar ve kesirli kuruşları oluşturulma anında reddeder.

### 10. Fiyat dondurmayı unutmak

Eğer `order_items` güncel ürün fiyatına başvurursa, katalog değiştiğinde geçmiş siparişler değişir. Adı ve
fiyatı checkout sırasında dondurun.

### 11. Durum endpoint'i üzerinden iptal etmek

`PATCH /orders/{id}/status` `CONFIRMED → SHIPPED → DELIVERED` ilerletir. İptalin stok ve iade yan etkileri
vardır, bu yüzden ayrı bir use case ve ayrı bir uç noktadır.

### 12. Veritabanı transaction'ı içinde gerçek e-posta göndermek

Bu aşama, laboratuvarı görülebilir tutmak için transaction içinde simüle bir bildirim kaydeder. Orada
gerçek bir ağ çağrısı tehlikelidir: transaction geri alınırken başarılı olabilir veya veritabanı commit
ettikten sonra başarısız olabilir. Aşama 8 bir outbox kullanır.

### 13. HTTP DTO'larını domain nesneleri üzerinde `from_attributes` ile eşlemek

API o zaman kazara domain iç yapısını takip eder. Sözleşmenin bilinçli bir karar olması için açık
`from_entity()` metotları kullanın.

### 14. Her sınıfı use case yapmak

Kural *iş operasyonu* başına bir sınıftır. Alan başına veya sorgu parçası başına bir sınıf aşırı
mühendisliktir. `GetProductUseCase` iyidir, çünkü kendi hata yönetimi ve eşlemesi vardır.

### 15. Port'ların framework tiplerini sızdırmasına izin vermek

```python
class ProductRepository(Protocol):
    def list(self, session: Session) -> list[ProductModel]: ...  # yanlış
```

Bir port yalnızca domain tipleriyle konuşmalıdır. Aksi halde bağımlılıkların tersine çevrilmesi kozmetiktir.

### 16. PATCH'i işlerken `UNSET`'i unutmak

`None`'ı hem "gönderilmedi" hem "bu alanı temizle" olarak kullanmak, bir telefon numarasını, atlanan bir
alanı da temizleme olarak ele almadan temizlemeyi imkânsız kılar. Sentinel üç durumu ayrı tutar.

### 17. `create_all()`'ı bir migration aracı sanmak

Eksik tabloları oluşturur; mevcutları değiştirmez. Mevcut bir SQLite dosyasına kolon eklemek bir
migration veya sıfırlama gerektirir. Bu bir sınırlama olarak belgelenmiştir.

### 18. Tek bir UnitOfWork'ü istekler arasında paylaşmak

Bir oturum thread-safe değildir ve transaction durumu taşır. `get_uow()`'ün yaptığı gibi istek başına bir
tane oluşturun.

### 19. Yalnızca HTTP üzerinden test etmek

HTTP testleri değerlidir, ama bir domain kuralını izole edemez. Bir checkout testi başarısız olursa sorun
router'da mı, use case'te mi, adapter'da mı, entity'de mi? Katmanlı test paketi bunu daha hızlı yanıtlar.

### 20. Fake'lerin gerçek adapter'lardan kopmasına izin vermek

Farklı veri döndüren bir fake entegrasyon hatalarını gizler. API ve repository testleri gerçek SQLAlchemy
adapter'ını çalıştırmalıdır, böylece fake dürüst kalır.

---

## 19. Avantajlar

- **Framework bağımsızlığı.** Domain ve application kodu FastAPI, SQLAlchemy veya Pydantic import etmez.
  Mimari testi bunu kanıtlar.
- **Hızlı, odaklı testler.** 38 use case testi veritabanı olmadan çalışır. Hatalar SQL'i değil,
  orkestrasyonu işaret eder.
- **Açık bağımlılıklar.** Bir use case'in constructor'ı ihtiyaç duyduğu port'ları tam olarak listeler.
  Gizli bir service locator yoktur.
- **Değiştirilebilir adapter'lar.** SQLite PostgreSQL'e, simüle geçit gerçek bir sağlayıcıya, yalnızca
  infrastructure ve composition değiştirilerek dönüşebilir.
- **Kararlı API sözleşmesi.** HTTP DTO'ları açıkça eşlenir, böylece veritabanı değişiklikleri genel API'yi
  sessizce değiştirmez.
- **Net transaction sınırları.** Use case, `UnitOfWork` üzerinden bir kez commit eder.
- **Kurallar tek yerde.** Sipariş durum makinesi ve stok sınırları entity'lerdedir ve her taşıma
  katmanından yeniden kullanılabilir.
- **Karmaşık domainlerde daha iyi onboarding.** Yeni bir geliştirici framework'ü öğrenmeden önce domain'i
  okuyabilir.
- **Mimari zorlanır.** Import testi bir geleneği başarısız bir derlemeye dönüştürür.

---

## 20. Dezavantajlar

- **Daha fazla dosya ve daha fazla dolaylılık.** Aynı checkout bir entity, bir command, bir use case, bir
  port, bir repository, bir mapper ve bir DTO gerektirir. Aşama 2, aynı özellikler için yaklaşık 3.233
  satır uygulama koduna sahipken Aşama 1 yaklaşık 1.793 satırdır.
- **Eşleme maliyeti.** Satır ↔ entity ve entity ↔ DTO eşlemesi manuelidir ve bir alan eklendiğinde
  unutulması kolaydır.
- **Daha dik öğrenme eğrisi.** Yeni bir geliştirici güvenli bir değişiklik yapmadan önce port'ları,
  adapter'ları, composition'ı ve bağımlılık kuralını anlamalıdır.
- **CRUD için aşırı mühendislik riski.** Sistem çoğunlukla tablolar üzerinde formlardan oluşuyorsa domain
  katmanı anemik boilerplate'e dönüşür.
- **Yinelenen modeller.** Domain entity'leri ve kalıcılık modelleri sıklıkla aynı alanları taşır. Bu
  yineleme bilinçlidir ama gerçektir.
- **Transaction tasarımı manueldir.** Nerede commit edileceğine ve neyin geri alınacağına karar vermek
  artık açıktır; bu güçlüdür ve aynı zamanda yanlış yapılması kolaydır.
- **Adapter'lar arasında bedava tutarlılık yok.** Gerçek adapter'da bir hata varken bir fake geçebilir;
  entegrasyon testleri hâlâ gereklidir.
- **Dağıtık bir mimari değildir.** Hâlâ tek deployable ve tek veritabanı vardır; dışa ölçekleme sonraki
  aşamanın problemi.

---

## 21. Bu Mimariyi Ne Zaman Kullanmalıyız?

Clean Architecture'ı şu durumlarda kullanın:

- iş kuralları önemsiz değilse ve mevcut framework'ten daha uzun yaşayacaksa;
- aynı kurallar HTTP, bir CLI, bir worker veya bir mesaj tüketicisinden çağrılabilecekse;
- ekip use case'ler için veritabanı olmadan hızlı testler istiyorsa;
- altyapının değişmesi bekleniyorsa (veritabanı, ödeme sağlayıcısı, e-posta sağlayıcısı);
- birden fazla ekip açık ve ortak bir domain sözlüğüne ihtiyaç duyuyorsa;
- checkout, envanter veya ödemelerde bir hatanın maliyeti açık sınırları haklı çıkaracak kadar yüksekse;
- proje uzun ömürlüyse ve onboarding netliği önemliyse.

İyi bir sinyal: "bu service'i test etmek zor çünkü veritabanı gerektiriyor" gibi bir yorum yazdıysanız.
Clean Architecture doğrudan bunu ele alır.

---

## 22. Bu Mimariyi Ne Zaman KULLANMAMALIYIZ?

Şu durumlarda kaçının:

- uygulama birkaç tablo üzerinde ince bir CRUD admin ise;
- domain'in doğrulama dışında neredeyse hiç davranışı yoksa;
- ekip küçük ve süre kısaysa, katmanlı bir monolit gözden geçirmesi daha kolaysa;
- tam olarak bir taşıma katmanı varsa ve başka bir tane eklemek için makul bir plan yoksa;
- ek eşleme ve dolaylılık, önlediği hatalardan daha fazla değişikliği yavaşlatacaksa;
- organizasyon disiplini sürdüremeyecekse, yani domain sessizce SQLAlchemy import edecekse (koruma testi
  yardımcı olur, ama kültür önemlidir);
- domain'i keşfetmek için hızlı bir prototip gerekiyorsa. Basit başlayın, davranış oturduğunda sınırları
  ayıklayın.

Clean Architecture, sonradan değişebilirlik için önceden ödenen bir bedeldir. Sistem çok değişmeyecekse
bedel geri ödenmez.

---

## 23. Önceki Uygulamalarla Karşılaştırma

### Aşama 1 — Katmanlı vs Aşama 2 — Clean

| Boyut | Aşama 1 Katmanlı | Aşama 2 Clean |
|---|---|---|
| Düzenleme ilkesi | Teknik katmanlar (HTTP, service, repository, model) | Domain'e olan uzaklık (domain, application, adapter'lar) |
| Bağımlılık yönü | Yukarıdan aşağıya; service'ler SQLAlchemy import eder | İçe; domain hiçbir şey import etmez, application domain'i import eder, adapter'lar port'ları uygular |
| İş kuralları | ORM modelleri + service kontrolleri üzerindeki metotlar | Domain entity'leri ve value object'leri |
| Kalıcılık | Repository'ler ORM nesneleri döndürür | Repository'ler satırları domain entity'lerine eşler |
| HTTP DTO'ları | Pydantic şemaları service DTO'su olarak da kullanılır | Pydantic şemaları yalnızca sınırda; açık `to_command()` / `from_entity()` |
| Transaction'lar | Service'ler `session.commit()` çağırır | Use case'ler `UnitOfWork.commit()` çağırır |
| Hatalar | Service exception'ları API'de eşlenir | Domain + application hataları presentation'da eşlenir |
| Test stratejisi | Testlerin çoğu SQLite gerektirir | Domain testleri saf; use case testleri bellek içi fake kullanır |
| Test sayısı | 87 | 118 |
| Uygulama kodu | ~1.793 satır | ~3.233 satır |
| Test kodu | ~1.148 satır | ~2.033 satır |
| Framework bağlaşımı | Service'ler ve router'lar SQLAlchemy/FastAPI bilir | Domain/application ikisini de bilmez; bir import testi zorlar |
| İlk özelliğe süre | Daha düşük | Daha yüksek |
| Değişiklik maliyeti | Domain karmaşıklığıyla artar | Domain ve altyapı değişiklikleri için daha düşük |
| En uygun olduğu yer | CRUD, admin araçları, MVP'ler | Gerçek iş kuralları olan uzun ömürlü ürünler |

### Gerçekte ne iyileşti

1. **Use case testleri artık veritabanına ihtiyaç duymuyor.** Aşama 1'in `test_order_service.py`'si
   fixture'lara, bir oturuma ve SQLite'a ihtiyaç duyuyordu. Aşama 2'nin
   `tests/application/test_orders.py`'si use case'leri milisaniyeler içinde fake'lerle bağlar. Bu en somut
   kazançtır.
2. **Domain yeniden kullanılabilir.** `Order.create()`, `Order.cancel()` ve `Cart.add_product()` FastAPI
   olmadan bir CLI'da veya bir worker'da çalışabilir.
3. **HTTP ve kalıcılık ayrı ayrı evrilebilir.** Bir veritabanı kolonunun adını değiştirmek bir JSON
   alanını otomatik olarak yeniden adlandırmaz.
4. **Transaction sınırları açıktır.** `UnitOfWork`, bir iş operasyonunun tam olarak nerede kalıcı hale
   geldiğini gösterir.
5. **Mimari test edilebilir.** Bir lint benzeri test bağımlılık kuralı ihlal edilirse başarısız olur.

### Ne zorlaştı

1. **Daha fazla kod.** Aynı 19 operasyon için yaklaşık %80 daha fazla uygulama kodu ve %77 daha fazla test
   kodu.
2. **Eşleme yükü.** Her yeni alan entity, satır, mapper, DTO ve command'da değişiklik gerektirebilir.
3. **Daha fazla kavram.** Port'lar, adapter'lar, composition, `UNSET`, `PageResult`, `UnitOfWork`.
4. **Hata ayıklarken dolaylılık.** Bir stack trace SQL'e ulaşmadan önce daha fazla dosyadan geçer.
5. **Yineleme.** Domain entity'leri ve ORM modelleri alan tanımlarını bilinçli olarak tekrarlar.

### Dürüst sonuç

Aşama 1 "kötü mimari" değildir. Basit domainler için maliyet etkin bir mimaridir. Aşama 2 "bedava"
değildir. Bağımsızlığı kod hacmi ve dolaylılıkla satın alır. Doğru seçim, domain'in ne kadar değişeceğine
ve kaç teslim mekanizmasını desteklemesi gerektiğine bağlıdır.

İki uygulamayı karşılaştırmanın en faydalı sonucu bir kazanan seçmek değildir. Aşama 1'in tam olarak hangi
satırlarının bağlaşım kodladığını ve bunları kaldırmanın neye mal olduğunu görmektir.

---

## 24. İleri Öğrenme Egzersizleri

1. **Bağımlılık kuralını kırın.** Bir domain entity'sine `import sqlalchemy` ekleyin ve
   `tests/test_architecture.py`'nin başarısız olduğunu görün. Geri alın ve test paketinin yeniden yeşil
   olduğunu doğrulayın.
2. **Veritabanını değiştirin.** Bir PostgreSQL URL'si ekleyin ve altyapı testlerini ona karşı çalıştırın.
   Adapter'larda ne değişir? Domain'de ne değişmez?
3. **Geçidi değiştirin.** Her zaman onaylayan ikinci bir `PaymentGateway` uygulayın ve
   `build_container()` içinde bağlayın. Hangi dosyalara dokundunuz?
4. **Bir use case ekleyin.** `ListCustomers` command'ı ve yeni bir port metoduyla `ListCustomersUseCase`
   uygulayın. Düzenlemeniz gereken her katmanı listeleyin.
5. **`selectinload`'u kaldırın.** `SqlAlchemyCartRepository.get_by_customer()` içindeki eager loading'i
   silin ve N+1 sorgularını gözlemleyin. Bir teste sorgu sayacı ekleyin.
6. **Fake'i dürüst yapın.** `InMemoryProductRepository.reserve_stock()` içine kasıtlı bir hata sokun ve
   hangi testlerin hâlâ geçtiğini görün. Sonra fake'i düzeltin ve entegrasyon testlerinin neden önemli
   olduğunu açıklayın.
7. **Bir idempotency anahtarı ekleyin.** Checkout'un istemci tarafından verilen bir anahtar kabul etmesini
   ve tekrar denemenin iki kez çekmek yerine aynı siparişi döndürmesini sağlayın. Anahtar nereye aittir:
   domain, application veya adapter?
8. **Bildirimleri transaction dışına taşıyın.** `PENDING` bir bildirim kaydedin ve commit sonrası
   çağrılan simüle bir dağıtıcı ekleyin. Hangi yeni başarısızlık modları ortaya çıkar?
9. **Bir CLI adapter'ı ekleyin.** FastAPI olmadan `CreateCustomerUseCase` ve `CheckoutOrderUseCase`
   kullanan küçük bir script yazın. Çekirdeğin taşıma katmanından bağımsız olduğunu kanıtlayın.
10. **Transaction sınırını test edin.** Stok rezerve edildikten sonra bildirim repository'sinin hata
    fırlatmasını sağlayın. Sipariş, stok ve ödeme değişikliklerinin geri alındığını doğrulayın.
11. **`Protocol`'ü ABC ile değiştirin.** Okunabilirliği ve test bağlamayı karşılaştırın. Hangisini tercih
    ediyorsunuz ve neden?
12. **Maliyeti ölçün.** `pytest --durations` kullanın ve Aşama 1 ile Aşama 2 paketlerini karşılaştırın.
    Use case testleri ne kadar daha hızlı?
13. **İkinci bir domain kuralı ekleyin.** Örneğin, müşterinin ödenmemiş bir `PAYMENT_FAILED` siparişi
    varsa checkout'u reddedin. Kural nerede yaşar ve HTTP olmadan nasıl test edersiniz?
14. **API sözleşmesini gözden geçirin.** Bir domain alanının adını değiştirin ve DTO'yu düzenlemedikçe JSON
    yanıtının değişmediğini doğrulayın. Sonra DTO'yu değiştirin ve domain'in etkilenmediğini onaylayın.

---

## Buradan Başla

→ [Aşama 1 — Katmanlı Mimari](../01-layered-architecture/README.tr.md) ·
[English](README.md)

→ [Aşama 3 — Hexagonal Architecture](../03-hexagonal-architecture/README.tr.md) ·
[English](../03-hexagonal-architecture/README.md)
