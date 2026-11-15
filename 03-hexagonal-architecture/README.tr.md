# Aşama 3 — Hexagonal Architecture (Ports & Adapters)

**FastAPI, SQLAlchemy, Pydantic ve SQLite** ile geliştirilmiş eğitim amaçlı bir **E-Ticaret / Sipariş Yönetimi API'si**.

Bu, Software Architecture Learning Lab'in üçüncü uygulamasıdır. Aşama 2 iş kurallarını framework'ten bağımsız
bir çekirdeğe taşımıştı, ancak HTTP katmanı hâlâ somut use-case sınıflarını adlandırıyordu ve kompozisyon kökü
`Engine` ile `sessionmaker` içeren bir container veriyordu. Aşama 3 sınırı **her iki tarafta** açık hâle
getirir:

```text
yönlendiren adapter  →  yönlendiren port  →  çekirdek  →  yönlendirilen port  →  yönlendirilen adapter
   (HTTP, CLI)                             (use case'ler)                       (SQL, ödeme, e-posta)
```

Aynı çekirdeğe artık birbirinden tamamen farklı iki teslimat mekanizması ulaşabilir. HTTP adapter'ı ile
komut satırı adapter'ı hiçbir kod paylaşmaz ve birbirlerini bilmez. İkisi de aynı giriş port'larına bağlıdır
ve aynı use case'leri çağırır.

Amaç daha fazla özellik değil. Amaç, "domain SQLAlchemy'yi import etmiyor" ile "çekirdeğe dokunmadan herhangi
bir adapter değiştirilebilir" arasındaki farkı hissetmek — ve bu farkı temenni olmaktan çıkarıp test
edilebilir kılmak.

---

## İçindekiler

1. [Ne İnşa Ediyoruz?](#1-ne-inşa-ediyoruz)
2. [Bu Mimari / Desen Hangi Problemi Çözüyor?](#2-bu-mimari--desen-hangi-problemi-çözüyor)
3. [Mimari Nedir?](#3-mimari-nedir)
4. [Mimari Diyagramı](#4-mimari-diyagramı)
5. [Klasör Yapısı](#5-klasör-yapısı)
6. [Kullanılan Teknolojiler](#6-kullanılan-teknolojiler)
7. [Bu Teknolojileri Neden Seçtik?](#7-bu-teknolojileri-neden-seçtik)
8. [Önemli Kavramlar](#8-önemli-kavramlar)
9. [Bir İstek Uygulamadan Nasıl Geçer?](#9-bir-istek-uygulamadan-nasıl-geçer)
10. [Adım Adım Çalışma Akışı](#10-adım-adım-çalışma-akışı)
11. [Önemli Kod Dosyalarının Açıklaması](#11-önemli-kod-dosyalarının-açıklaması)
12. [Veritabanı Tasarımı](#12-veritabanı-tasarımı)
13. [API Uç Noktaları ve Örnek İstekler](#13-api-uç-noktaları-ve-örnek-istekler)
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
24. [İleri Öğrenme Egzersizleri](#24-ileri-öğrenme-egzersizleri)

---

## 1. Ne İnşa Ediyoruz?

Aşağıdaki iş yeteneklerine sahip bir sipariş yönetimi arka ucu:

| Yetenek | Davranış |
|---|---|
| Müşteriler | Oluşturma, okuma, kısmi güncelleme. Her müşterinin bir sepeti vardır. |
| Ürünler | Oluşturma, listeleme, arama, okuma, güncelleme, stok belirleme. |
| Sepet | Ekleme, birleştirme, adet değiştirme, çıkarma, toplamları güncel fiyatlardan hesaplama. |
| Checkout | Sepeti siparişe dönüştürme, fiyatları dondurma, stok ayırma, ödemeyi simüle etme. |
| Ödemeler | Simüle edilmiş sağlayıcı: onaylama, reddetme, referans saklama, iptalde geri ödeme. |
| Siparişler | Detay, geçmiş, iptal, karşılama durumu geçişleri. |
| Envanter | Atomik rezervasyon, ret veya iptal sonrası stok iadesi, aşırı satışın önlenmesi. |
| Bildirimler | API ve CLI üzerinden görülebilen, kalıcı hâle getirilmiş simüle e-postalar. |

### Ortak iş kuralları

Bu kurallar Aşama 1 ve Aşama 2 ile bilinçli olarak aynıdır. Aynı tutmak, karşılaştırmayı adil kılan şeydir.

1. **Para kesindir.** Tam sayı kuruş olarak saklanır, `Decimal` olarak dışa açılır.
2. **Sipariş geçmişi değişmezdir.** Sipariş satırları ürün adını ve birim fiyatı dondurur.
3. **Sepet bir niyettir, rezervasyon değildir.** Stok yalnızca checkout sırasında ayrılır.
4. **Aşırı satış imkânsızdır.** Stok rezervasyonu kalıcılık adapter'ında atomiktir.
5. **Reddedilen ödeme stok tüketmemelidir.** Hata bildirilmeden önce stok iade edilir.
6. **İptal bir kez gerçekleşir.** Stoku geri yükler ve başarılı ödemeyi tam olarak bir kez iade eder.
7. **Karşılama bir durum makinesidir.** `CONFIRMED → SHIPPED → DELIVERED`; iptal, envanter ve finansal
   yan etkileri olduğu için ayrı bir use case'tir.
8. **İstemci hiçbir zaman fiyat veya toplam göndermez.** Sunucu hesaplar.

### Ödeme simülasyonu kuralı

Gerçek bir ödeme geçidi yoktur. `0002` ile biten her kart numarası reddedilir; diğerleri onaylanır:

```text
4242 4242 4242 4242  -> onaylandı
4000 0000 0000 0002  -> reddedildi
```

### Bu aşamada yeni olanlar

| Ekleme | Neden var |
|---|---|
| `app/core/ports/driving.py` | Çekirdeğin genel yüzeyi: adapter'ların çağırabileceği 18 giriş port'u. |
| `app/core/ports/driven.py` | Çekirdeğin gereksinimleri: repository'ler, unit of work, gateway, sender, clock, health. |
| `Application` façade | Her use case'i bir yönlendiren port olarak sunar; adapter'lar use-case sınıfı import etmez. |
| CLI adapter | Aynı port'ları FastAPI olmadan çağıran ikinci bir yönlendiren adapter. |
| Port uyum testleri | Her use case'in port'unu, her UoW'nin yönlendirilen sözleşmeyi karşıladığını kanıtlar. |
| Adapter sözleşme paketi | Aynı beklentileri SQLAlchemy ve bellek içi fake'e karşı çalıştırır. |
| Simetri koruması | Mimari testi artık yönlendiren adapter'ların yönlendirilen adapter'ları import etmesini yasaklar. |

### Kapsam sınırları

Bilinçli olarak yok:

- kimlik doğrulama ve yetkilendirme,
- Docker / Compose / Kubernetes,
- gerçek ödeme veya e-posta sağlayıcısı,
- Alembic migration'ları (şemayı `create_all()` kurar),
- yatay ölçekleme, önbellekleme, mesaj aracıları.

Bunlar sonraki aşamalara aittir. Bu aşama tek bir dersi izole eder: **her sınırı açık bir port yap ve
adapter'ların yerine konulabilir olduğunu kanıtla.**

---

## 2. Bu Mimari / Desen Hangi Problemi Çözüyor?

Aşama 2 zaten temiz bir mimariydi. Domain SQLAlchemy'yi import etmiyordu, use case'ler Protocol'lere bağlıydı
ve testler hızlıydı. Peki hâlâ ne yanlıştı?

### Problem 1: yönlendiren tarafta port yoktu

Router'lar somut use-case sınıflarını import ediyordu:

```python
from app.application.use_cases.orders import CheckoutOrderUseCase

@router.post("/customers/{customer_id}/orders")
def checkout(
    customer_id: int,
    payload: OrderCreate,
    use_case: CheckoutOrderUseCase = Depends(get_checkout_order_use_case),
):
    ...
```

Bağımlılık okları hâlâ içe bakıyordu, ama HTTP adapter'ı bir implementasyona yapışmıştı. Checkout'u dekore
edilmiş veya birleştirilmiş bir varyantla değiştirmek için router'ı düzenlemek gerekiyordu. Daha da önemlisi,
"uygulama sınırı" yalnızca bir gelenek olarak vardı: *bir adapter'ın çağırmasına izin verilen şey budur* diyen
tek bir tip yoktu.

### Problem 2: kompozisyon kökü altyapıyı sızdırıyordu

Aşama 2'nin `Container`'ı `engine` ve `session_factory` sunuyordu. Bu testler için kullanışlıydı, ama bir
adapter'ın port'ları atlayıp doğrudan SQL yazmaya başlayabileceği anlamına geliyordu. Atlanabilen bir sınır
öneridir, sınır değildir.

### Problem 3: yerine konulabilirlik hiç test edilmemişti

Repository'de bir HTTP adapter'ı ve bir SQL adapter'ı vardı. Test paketinde hiçbir şey, yönlendiren adapter
değişse HTTP katmanının hâlâ çalışacağını veya bellek içi fake'in gerçekten SQL unit of work gibi
davrandığını kanıtlamıyordu. Fake kayması entegrasyon hatalarını gizleyebilirdi.

### Problem 4: kelime dağarcığı asimetrikti

Çekirdeğin dışındaki her şey "infrastructure" veya "presentation" olarak adlandırılıyordu. Bu, yararlı bir
simetriyi gizler: HTTP ve veritabanı ikisi de **adapter**'dır, yalnızca çekirdeğin zıt taraflarındadır.
Biri uygulamayı yönlendirir; diğeri uygulama tarafından yönlendirilir.

### Bu aşamanın önlemek için var olduğu anti-pattern

```python
# YAPMAYIN: bir yönlendiren adapter use case'i doğrudan kurar ve
# veritabanına uzanır; bu yüzden asla değiştirilemez veya izole test edilemez.
from app.core.application.use_cases.orders import CheckoutOrderUseCase
from app.adapters.driven.persistence.repositories import SqlAlchemyOrderRepository

def checkout(customer_id: int, card: str) -> None:
    session = SessionLocal()
    use_case = CheckoutOrderUseCase(
        uow=SqlAlchemyUnitOfWork(session),
        clock=SystemClock(),
        gateway=SimulatedPaymentGateway(),
        notifications=SimulatedEmailSender(SystemClock()),
    )
    use_case.execute(Checkout(customer_id, card, "Ada"))
```

Bu şekilde yazılmış bir CLI veritabanını, gateway'i ve use-case kurucusunu bilir. Herhangi birini değiştirin,
CLI de değişir.

### Hexagonal neyi değiştirir

| Konu | Aşama 2 | Aşama 3 |
|---|---|---|
| HTTP → çekirdek | Router somut use-case sınıfına bağlı | Router yönlendiren port Protocol'üne bağlı |
| Çekirdek yüzeyi | Örtük: "bir use case import et" | Açık: `app/core/ports/driving.py` |
| Kompozisyon çıktısı | Engine ve session factory içeren `Container` | Port'ları ve `initialize` kancasını sunan `Application` |
| Teslimat mekanizmaları | Yalnızca HTTP | HTTP ve CLI, sıfır adapter kodu paylaşarak |
| Adapter değiştirilebilirliği | Mimari tarafından iddia edilir | Port ve sözleşme testleriyle kanıtlanır |
| Adapter kelime dağarcığı | presentation / infrastructure | yönlendiren / yönlendirilen |
| Adapter eşleşmesi | Kontrol edilmez | Mimari testi çapraz adapter import'larını yasaklar |

Mesele Aşama 2'nin yanlış olması değil. O doğru bir temiz mimariydi. Mesele şu: bir sınır ancak
**adlandırıldığında, daraltıldığında ve test edildiğinde** gerçek olur.

---

## 3. Mimari Nedir?

Hexagonal Architecture — diğer adıyla **Ports & Adapters** — uygulama çekirdeğini ortaya koyar ve etrafını
adapter'larla sarar. Çekirdek **port'lar** sunar: ne sunduğunu ve neye ihtiyaç duyduğunu tanımlayan arayüzler.
Adapter'lar bu port'ları uygular veya çağırır. Çekirdekteki hiçbir şey hangi adapter'ın bağlı olduğunu bilmez.

### Şekil

| Parça | İçerir | Bağımlı olduğu |
|---|---|---|
| **Çekirdek — domain** | Entity'ler, value object'ler, enum'lar, domain hataları, durum kuralları | Standart kütüphane ve kendisi |
| **Çekirdek — application** | Use case'ler, command'lar, `PageResult`, application hataları | Domain |
| **Çekirdek — ports** | Yönlendiren ve yönlendirilen `Protocol` tanımları | Domain ve application tipleri |
| **Yönlendiren adapter'lar** | HTTP router'ları, Pydantic şemaları, bağımlılık kablolaması, CLI | Yönlendiren port'lar, command'lar, domain tipleri |
| **Yönlendirilen adapter'lar** | SQLAlchemy modelleri, mapper'lar, repository'ler, UoW, gateway, sender, clock, health | Yönlendirilen port'lar, domain tipleri |
| **Kompozisyon kökü** | `Application`, `build_application()` | Her şey; tüm somut tipleri bilmesine izin verilen tek modül |

### Yönlendiren ve yönlendirilen

- Bir **yönlendiren adapter** (birincil / giriş) bir işlemi başlatır. HTTP bir tanesidir. CLI bir diğeridir.
  Bir test, bir worker veya bir mesaj tüketicisi de başkaları olurdu.
- Bir **yönlendirilen adapter** (ikincil / çıkış) çekirdek tarafından çağrılır. Repository'ler, ödeme
  geçidi, bildirim göndericisi, saat ve sağlık yoklaması yönlendirilen adapter'lardır.
- Bir **yönlendiren port**, çekirdeğin uyguladığı ve bir adapter'ın çağırdığı arayüzdür. Bu aşamada her use
  case, `CheckoutPort` gibi bir Protocol'ü karşılar.
- Bir **yönlendirilen port**, çekirdeğin çağırdığı ve bir adapter'ın uyguladığı arayüzdür; `UnitOfWork`
  veya `PaymentGateway` gibi.

### Bağımlılık kuralı

```text
yönlendiren adapter ──▶ yönlendiren port ◀── çekirdek (uygular)
                                              │
                                              ▼
                                         yönlendirilen port ◀── yönlendirilen adapter (uygular)
```

- `app/core/**` hiçbir framework, adapter veya kompozisyon kökü import etmez.
- Yönlendiren adapter'lar port'ları ve command'ları import eder; asla bir use-case sınıfı veya yönlendirilen
  adapter import etmez.
- Yönlendirilen adapter'lar port'ları ve domain tiplerini import eder; asla bir yönlendiren adapter import
  etmez.
- `app/composition.py`, her somut adapter'ı adlandıran tek modüldür.
- `tests/test_architecture.py` import'ları ayrıştırır ve ihlallerde başarısız olur.

### Her parça ne bilir

**Domain**

- `Money` kesin, negatif olmayan bir kuruş tutarıdır.
- `Email` kendini oluşturulurken bir kez normalize eder.
- `Cart.add_product()` kullanılabilirliği ve stok sınırlarını zorlar.
- `Order.cancel()` ve `Order.transition_to()` durum makinesini zorlar.
- Domain hataları bir `code`, bir mesaj ve yapılandırılmış `details` taşır.

**Application**

- Her iş operasyonu için bir sınıf: `CreateCustomerUseCase`, `CheckoutOrderUseCase`, …
- Command'lar değişmez dataclass'lardır. `UNSET`, "gönderilmedi" ile "null olarak gönderildi"yi ayırır.
- Use case'ler orkestre eder: yükle → domaine sor → kalıcılaştır → commit et → domain nesnesi döndür.

**Ports**

- `driving.py` 18 use-case şeklinde sözleşme tanımlar.
- `driven.py` repository, UoW, gateway, sender, clock ve health sözleşmelerini tanımlar.
- Her Protocol `@runtime_checkable`'dır, böylece yerine konulabilirlik `isinstance` ile doğrulanabilir.
- `app/core/ports/__init__.py` bilinçli olarak hiçbir şeyi yeniden dışa aktarmaz. Kastettiğin tarafı import et.

**Yönlendiren adapter'lar**

- HTTP doğrular, bir command kurar, tam olarak bir port çağırır, sonucu bir DTO'ya eşler.
- CLI argümanları ayrıştırır, aynı command'ları kurar, aynı port'ları çağırır, JSON'a serileştirir.
- Hiçbir adapter bir iş kuralı veya SQL ifadesi içermez.

**Yönlendirilen adapter'lar**

- `models.py` aptal SQLAlchemy satırlarını tutar.
- `mappers.py` satırları ↔ domain entity'lerini çevirir.
- `repositories.py` SQL'e, eager loading'e, atomik stok güncellemelerine ve compare-and-set geçişlerine
  sahiptir.
- `unit_of_work.py` tüm repository'ler arasında tek bir session ve tek bir transaction paylaşır.
- `payments.py`, `notifications.py`, `clock.py`, `health.py` simüle ve sistem adapter'larını sağlar.

**Kompozisyon kökü**

- Yönlendirilen adapter'ları ayarlardan kurar.
- Fabrika metotları yönlendiren port olarak tiplenmiş bir `Application` döndürür.
- Saati, gateway'i ve sender'ı checkout/cancel use case'lerine enjekte eder.
- `initialize()` sağlar, böylece şemayı dış kenar oluşturur — çekirdek asla `create_all()` çağırmaz.

### Bilinçli basitleştirmeler

| Basitleştirme | Neden | Üretim sisteminde ne yapılırdı |
|---|---|---|
| Migration yerine `create_all()` | Şema evrimi bu aşamanın dersi değil | Alembic ile sürümlenmiş migration'lar |
| Senkron FastAPI endpoint'leri | Use case'leri düz Python tutar | Async endpoint'ler ve async port'lar |
| Simüle ödeme ve e-posta | Tekrarlanabilir testler ve demolara | Sağlayıcı SDK'ları, token'lar, retry'lar, idempotency anahtarları |
| Tek süreç, tek SQLite dosyası | Sıfır altyapı | PostgreSQL, connection pool, replikalar |
| Kimlik doğrulama yok | Mimari karşılaştırmasını değiştirmeyen gürültü | Kenarda OAuth2 / JWT |
| Bildirimin sipariş transaction'ı içinde kalıcılaştırılması | Laboratuvarı gözlemlenebilir tutar | Outbox + relay, çünkü ağ I/O'su DB transaction'ı içinde yaşamamalı |
| CLI aynı SQLite veritabanını kullanır | İkinci adapter'ı ucuza gösterir | Uzak API veya kuyruk çağıran ayrı bir istemci süreci |

Bunlar en iyi uygulamalar değil, basitleştirmeler olarak etiketlenmiştir.

### WHY / WHAT / HOW / WHEN

| Soru | Bu aşamanın yanıtı |
|---|---|
| **WHY** | Uygulama sınırını her iki tarafta açık kılmak ve adapter'ların değiştirilebilir olduğunu iddia etmek yerine kanıtlamak. |
| **WHAT** | Yönlendiren ve yönlendirilen port'lara sahip framework'süz bir çekirdek; solda ve sağda adapter'lar; yalnızca port'ları sunan bir kompozisyon kökü. |
| **HOW** | `Protocol` port'ları, port döndüren `Application` façade'ı, HTTP ve CLI yönlendiren adapter'ları, SQLAlchemy yönlendirilen adapter'ları, port uyum testleri, adapter sözleşme testleri ve bir import koruması. |
| **WHEN** | Sistemde birden fazla teslimat mekanizması varsa, depolama veya sağlayıcılar değişebilecekse ya da ekip sınırın incelenebilir ve test edilebilir olmasını istiyorsa. |

---

## 4. Mimari Diyagramı

### Altıgen

```mermaid
flowchart LR
    subgraph Driving["Driving adapters (left)"]
        HTTP["HTTP<br/>FastAPI routers + schemas"]
        CLI["CLI<br/>argparse commands"]
        TEST["Tests<br/>ports + fakes"]
    end

    subgraph Core["Application core"]
        direction TB
        IN["Driving ports<br/>CreateCustomerPort … ListNotificationsPort"]
        UC["Use cases<br/>customers, products, carts, orders, notifications"]
        OUT["Driven ports<br/>UnitOfWork, PaymentGateway, …"]
        DOM["Domain<br/>entities, value objects, rules"]
        IN --> UC
        UC --> OUT
        UC --> DOM
    end

    subgraph Driven["Driven adapters (right)"]
        SQL["SQLAlchemy<br/>repositories + UoW"]
        PAY["Simulated<br/>payment gateway"]
        MAIL["Simulated<br/>e-mail sender"]
        SYS["Clock +<br/>health probe"]
    end

    HTTP --> IN
    CLI --> IN
    TEST --> IN
    OUT -. implemented by .-> SQL
    OUT -. implemented by .-> PAY
    OUT -. implemented by .-> MAIL
    OUT -. implemented by .-> SYS
```

Sol ve sağ taraflar simetriktir. HTTP çekirdeğin "üstünde", veritabanı da "altında" durmaz. İkisi de
kenardaki detaylardır.

### Bağımlılık kuralı ayrıntıda

```mermaid
flowchart LR
    HA["HTTP adapter"] --> PIN["Driving port"]
    CA["CLI adapter"] --> PIN
    PIN -. implemented by .-> UC["Use case"]
    UC --> POUT["Driven port"]
    POUT -. implemented by .-> SQL["SQL adapter"]
    POUT -. implemented by .-> SIM["Simulated adapters"]
    COMP["Composition root"] --> HA
    COMP --> CA
    COMP --> UC
    COMP --> SQL
    COMP --> SIM

    classDef core fill:#eef,stroke:#446,stroke-width:2px;
    class PIN,UC,POUT core;
```

Noktalı oklar bağımlılık tersine çevirmesidir: arayüzü çekirdek sahiplenir, implementasyonu adapter sağlar.
Kompozisyon kökü altıgenin dışındadır çünkü somut tipleri *birinin* bilmesi gerekir.

### Port simetrisi

```mermaid
flowchart TB
    subgraph Left["Driving ports: what the world can ask"]
        direction LR
        L1["CreateCustomerPort"]
        L2["CheckoutPort"]
        L3["CancelOrderPort"]
        L4["… 15 more"]
    end

    subgraph Right["Driven ports: what the core needs"]
        direction LR
        R1["UnitOfWork<br/>6 repositories"]
        R2["PaymentGateway"]
        R3["NotificationSender"]
        R4["Clock / HealthProbe"]
    end

    Left --- Core["Core"] --- Right
```

Bir yönlendiren port **çekirdek tarafından** uygulanır. Bir yönlendirilen port **bir adapter tarafından**
uygulanır. Aynı "port" kelimesi, ters implementasyon yönü.

### Modül düzeyinde görünüm

```mermaid
flowchart TB
    main["app/main.py<br/>create_app"]
    comp["app/composition.py<br/>Application + build_application"]
    hdeps["adapters/driving/http/deps.py"]
    routers["adapters/driving/http/routers"]
    schemas["adapters/driving/http/schemas"]
    errors["adapters/driving/http/errors.py"]
    cli["adapters/driving/cli/main.py"]
    ucs["core/application/use_cases"]
    pin["core/ports/driving.py"]
    pout["core/ports/driven.py"]
    domain["core/domain"]
    repos["adapters/driven/persistence"]
    adapters["adapters/driven/*.py"]

    main --> comp
    main --> routers
    main --> errors
    routers --> schemas
    routers --> hdeps
    hdeps --> pin
    hdeps --> comp
    cli --> comp
    cli --> pin
    ucs -. satisfies .-> pin
    ucs --> pout
    ucs --> domain
    repos -. implements .-> pout
    adapters -. implements .-> pout
    comp --> repos
    comp --> adapters
```

---

## 5. Klasör Yapısı

```text
03-hexagonal-architecture/
├── app/
│   ├── core/                              # altıgen: framework yok, adapter yok
│   │   ├── domain/
│   │   │   ├── entities/
│   │   │   │   ├── customer.py            # yeniden adlandır / e-posta değiştir / telefon değiştir
│   │   │   │   ├── product.py             # fiyat, stok ve kullanılabilirlik kuralları
│   │   │   │   ├── cart.py                # birleştirme, stok sınırları, türetilmiş toplam
│   │   │   │   ├── order.py               # donmuş satırlar, durum makinesi, iptal
│   │   │   │   ├── payment.py             # pending / success / failed / refunded
│   │   │   │   └── notification.py
│   │   │   ├── enums.py
│   │   │   ├── exceptions.py              # DomainError, ValidationError, BusinessRuleViolation
│   │   │   ├── rules.py                   # izin verilen sipariş geçişleri
│   │   │   ├── value_objects.py           # Money, Email
│   │   │   └── __init__.py
│   │   │
│   │   ├── application/
│   │   │   ├── commands.py                # değişmez girdiler + UNSET sentinel
│   │   │   ├── common.py                  # PageResult[T]
│   │   │   ├── exceptions.py              # NotFoundError, ConflictError, PaymentDeclinedError
│   │   │   ├── use_cases/
│   │   │   │   ├── base.py                # UseCase(uow, clock)
│   │   │   │   ├── customers.py
│   │   │   │   ├── products.py
│   │   │   │   ├── carts.py
│   │   │   │   ├── orders.py              # checkout, iptal, geçmiş, durum
│   │   │   │   └── notifications.py
│   │   │   └── __init__.py
│   │   │
│   │   └── ports/                         # sınır, iki yönde
│   │       ├── driving.py                 # 18 giriş port'u (çekirdeğin genel API'si)
│   │       ├── driven.py                  # repository'ler, UoW, gateway, sender, clock, health
│   │       └── __init__.py                # yalnızca dokümantasyon; yeniden dışa aktarım yok
│   │
│   ├── adapters/
│   │   ├── driving/                       # bir use case başlatırlar
│   │   │   ├── http/
│   │   │   │   ├── routers/               # customers, products, carts, orders, notifications, health
│   │   │   │   ├── schemas/               # Pydantic DTO'ları + to_command()/from_entity()
│   │   │   │   ├── deps.py                # istek kapsamlı UoW, port tipli use case'ler
│   │   │   │   └── errors.py              # exception → HTTP zarfı
│   │   │   └── cli/
│   │   │       └── main.py                # argparse → aynı port'lar → JSON
│   │   │
│   │   └── driven/                        # çekirdek onları çağırır
│   │       ├── persistence/
│   │       │   ├── models.py              # yalnızca SQLAlchemy satırları
│   │       │   ├── mappers.py             # satır ↔ domain
│   │       │   ├── repositories.py        # SQL, eager loading, atomik güncellemeler
│   │       │   └── unit_of_work.py        # tek session, tek transaction
│   │       ├── clock.py                   # SystemClock
│   │       ├── database.py                # engine, SQLite pragma'ları, create_all
│   │       ├── health.py                  # DatabaseHealthProbe
│   │       ├── notifications.py           # SimulatedEmailSender
│   │       └── payments.py                # SimulatedPaymentGateway
│   │
│   ├── composition.py                     # Application + build_application()
│   ├── config.py                          # pydantic-settings
│   ├── main.py                            # create_app()
│   └── __init__.py
│
├── tests/
│   ├── domain/                            # 35 saf test
│   ├── application/                       # fake'lerle 38 use-case testi
│   ├── infrastructure/                    # 8 SQLAlchemy adapter testi
│   ├── api/                               # 34 HTTP sözleşme testi
│   ├── core/                              # 20 port uyum testi
│   ├── contracts/                         # 16 paylaşılan adapter sözleşme testi
│   ├── cli/                               # 3 CLI yönlendiren adapter testi
│   ├── fakes.py
│   ├── helpers.py
│   ├── conftest.py
│   └── test_architecture.py               # 7 import koruması
│
├── .env.example
├── pytest.ini
├── requirements.txt
├── README.md
└── README.tr.md
```

Klasör adları artık bağımlılık kuralını söylüyor. `core/` içeridir. `adapters/driving/` sol kenardır.
`adapters/driven/` sağ kenardır. `composition.py` üçüne de dokunan tek yerdir.

---

## 6. Kullanılan Teknolojiler

| Konu | Seçim | Sürüm kısıtı |
|---|---|---|
| Dil | Python | 3.12+ (3.14 üzerinde doğrulandı) |
| Web framework | FastAPI | `>=0.115,<1.0` |
| ASGI sunucusu | Uvicorn | `>=0.30,<1.0` |
| ORM | SQLAlchemy 2.x | `>=2.0.30,<3.0` |
| Doğrulama | Pydantic 2.x | `>=2.8,<3.0` |
| Ayarlar | pydantic-settings | `>=2.4,<3.0` |
| E-posta doğrulama | email-validator | `>=2.2,<3.0` |
| Veritabanı | SQLite | standart kütüphane sürücüsü |
| CLI | `argparse` | standart kütüphane |
| Testler | Pytest + HTTPX / TestClient | `pytest>=8.3,<9.0`, `httpx>=0.27,<1.0` |

### Bilinçli olarak bulunmayan teknolojiler

- **Alembic.** Şema evrimi bu aşamanın dersi değil; `create_all()` kurulumu küçük tutar.
- **Bir dependency-injection container kütüphanesi.** `build_application()` ve FastAPI bağımlılıkları
  kablolamayı açık tutmaya yeter. Bir container framework'ü, bu aşamanın anlattığı okları gizlerdi.
- **Docker.** Her aşama yerel bir süreç olarak çalışır.
- **Redis / RabbitMQ.** Önbellekleme ve mesajlaşma sonraki aşamalara aittir.
- **Click / Typer / Rich.** CLI bilinçli olarak `argparse`'dır; böylece adapter framework sihri içermez:
  argümanlar, command'lar, port'lar, JSON.

---

## 7. Bu Teknolojileri Neden Seçtik?

**Python 3.12+.** Mimari kodda görünmelidir. Python, entity'lerin, Protocol'lerin ve use case'lerin
diyagramlar gibi okunmasını sağlar; boilerplate altında kaybolmaz.

**FastAPI.** Tipli istek ayrıştırma, dependency injection ve OpenAPI üretimi. En önemlisi, tamamen
`adapters/driving/http/` içinde yaşayabilir. Framework bir teslimat detayıdır, uygulama değil.

**SQLAlchemy 2.x.** Gerçek transaction'lar, kısıtlar ve koşullu güncellemeler stok dersi için önemlidir.
Aynı zamanda adapter sınırını dürüst tutar: ORM yalnızca `adapters/driven/persistence/` içinde görünür.

**Pydantic 2.x.** HTTP girdisini doğrular ve çıktıyı serileştirir. Domain entity'leri veya application
command'ları için bilinçli olarak kullanılmaz. `to_command()` / `from_entity()` çeviriyi açık kılar.

**SQLite.** Sıfır kurulum ve aşırı satışı önleyen koşullu `UPDATE ... WHERE stock >= n` ifadesini destekler.
Yerel timezone tipinin olmaması adapter'daki bir `UTCDateTime` dekoratörüyle ele alınır.

**ABC yerine `typing.Protocol`.** Port'lar adapter'ları bir şeyden miras almaya zorlamaz. Fake, doğru
metotlara sahip olduğu sürece geçerli bir implementasyondur. `@runtime_checkable`, testlerin yerine
koymanın gerçekten geçerli olduğunu doğrulamasını sağlar.

**`argparse`.** CLI, çekirdeğin taşıma bağımsız olduğunu kanıtlamak için vardır. Ağır bir CLI framework'ü,
mimari kanıt eklemeden gürültü eklerdi.

### Değerlendirilen alternatifler

| Karar | Alternatif | Burada neden seçmedik |
|---|---|---|
| Yapısal `Protocol` port'ları | Abstract base class'lar | Daha fazla miras ve import eşleşmesi; `Protocol` daha hafif ve fake'lere doğal uyar |
| Her use case için bir yönlendiren port | 18 metotlu tek `ApplicationService` arayüzü | Kullanışlı, ama tek şişkin arayüz değişimi kaba yapar ve hangi operasyonun değiştiğini gizler |
| Port döndüren `Application` façade | Adapter'lara service locator vermek | Locator bağımlılıkları gizler; açık fabrika metotları onları görünür tutar |
| Elle yazılmış mapper'lar | Her yerde Pydantic `from_attributes` | Pydantic'i domain veya application sınırına çekerdi |
| Operasyon başına bir use case | Çok metotlu bir service | Küçük uygulamalarda daha basit; bağımlılıkları gizler ve mini-monolite dönüşür |
| `argparse` ile CLI | Click / Typer | Daha az bağımlılık ve "web framework'ü gerekmez"in daha net kanıtı |
| Açık kompozisyon kökü | Global singleton container | Gizli bağımlılıklar, zor testler, framework sızıntısı |

---

## 8. Önemli Kavramlar

### Yönlendiren port ile yönlendirilen port

Yönlendiren port, **çekirdeğin dışarıya verdiği** bir sözdür: "bu operasyonu çağırabilirsin". Yönlendirilen
port, **dışarının çekirdeğe verdiği** bir sözdür: "bir müşteriyi yükleyebilirim" veya "bir kartı
ücretlendirebilirim".

```python
# app/core/ports/driving.py
@runtime_checkable
class CheckoutPort(Protocol):
    def execute(self, command: Checkout) -> Order: ...


# app/core/ports/driven.py
@runtime_checkable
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

`CheckoutOrderUseCase` asla `CheckoutPort`'tan miras almaz. Doğru `execute` imzasına sahip olduğu için onu
yapısal olarak karşılar. Test paketi bunu doğrular:

```python
assert isinstance(CheckoutOrderUseCase(...), CheckoutPort)
```

### Yapısal tiplendirme ve `@runtime_checkable`

`@runtime_checkable` yalnızca gerekli niteliklerin var olduğunu kontrol eder. Tipleri, argüman adlarını veya
dönüş değerlerini kontrol etmez. Bu bilinçli bir ödünleşimdir:

- "metot yeniden adlandırıldı" ve "adapter'da bir yetenek eksik" durumlarını yakalar;
- statik tiplendirmenin veya sözleşme testlerinin yerini almaz;
- adapter sözleşme paketi, `isinstance`'ın yakalayamadığı davranışı kapsar.

Birlikte iki farklı soruyu yanıtlarlar: *şekil uyuşuyor mu?* ve *davranış uyuşuyor mu?*

### `Application` façade'ı

Adapter'lar `CheckoutOrderUseCase` import etmemelidir. Bir `Application` alır ve bir port isterler:

```python
@dataclass(frozen=True, slots=True)
class Application:
    _unit_of_work: Callable[[], UnitOfWork]
    clock: Clock
    gateway: PaymentGateway
    notifications: NotificationSender
    health_probe: HealthProbe
    initialize: Callable[[], None]

    def checkout(self, uow: UnitOfWork) -> CheckoutPort:
        return CheckoutOrderUseCase(
            uow, self.clock, self.gateway, self.notifications
        )

    def cancel_order(self, uow: UnitOfWork) -> CancelOrderPort:
        return CancelOrderUseCase(
            uow, self.clock, self.gateway, self.notifications
        )
```

Dönüş anotasyonu sözleşmedir. Bir use case port'unu karşılamayı bırakırsa, derleyici ve port testleri
burada şikâyet eder.

### Kompozisyon kökü

Çekirdek adapter'ları import edemez, adapter'lar kendilerini kablolayamaz. `composition.py` altıgenin
dışındadır ve her somut tipi bilir:

```python
def build_application(
    settings: Settings,
    *,
    engine: Engine | None = None,
    session_factory: sessionmaker[Session] | None = None,
    gateway: PaymentGateway | None = None,
    clock: Clock | None = None,
) -> Application:
    engine = engine or build_engine(settings.database_url)
    factory = session_factory or sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    clock = clock or SystemClock()
    return Application(
        _unit_of_work=lambda: SqlAlchemyUnitOfWork(factory()),
        clock=clock,
        gateway=gateway or SimulatedPaymentGateway(),
        notifications=SimulatedEmailSender(clock),
        health_probe=DatabaseHealthProbe(factory),
        initialize=lambda: init_db(engine),
    )
```

**Dışa açmadığı** şeye dikkat edin: `engine` yok, `session_factory` yok, repository yok. Çekirdeği atlamak
isteyen bir adapter'ın tutunacak bir şeyi yoktur.

### Port sahipliği

Port'lar kullanıldıkları yerde tanımlanır, uygulandıkları yerde değil:

- yönlendiren port'lar çekirdekte yaşar çünkü onları çekirdek uygular;
- yönlendirilen port'lar çekirdekte yaşar çünkü onları çekirdek çağırır.

Bağımlılık tersine çevirmesinin noktası burasıdır. `driven.py` SQLAlchemy import etseydi, tersine çevirme
kozmetik olurdu.

### Unit of Work ve transaction sınırı

Repository'ler asla commit etmez. İş operasyonunun ne zaman tamamlandığına use case karar verir.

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

FastAPI istek başına bir UoW oluşturur ve `finally` bloğunda kapatır. CLI komut başına aynısını yapar.
Commit edilmemiş bir session'ı kapatmak rollback yapar.

### Command'lar ve `UNSET`

PATCH her alan için üç duruma ihtiyaç duyar: gönderilmedi, değerle gönderildi, null olarak gönderildi.
Pydantic modelleri `model_fields_set` bilir, ama application katmanı Pydantic import edemez. Çözüm, değişmez
bir command ve bir sentinel'dir:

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

HTTP şeması hangi alanların mevcut olduğuna karar verir ve command'ı kurar. Use case bir değişikliği
uygulamadan önce `is not UNSET` kontrol eder. CLI, Pydantic olmadan aynısını yapabilir.

### CLI neden command'ları import eder ama use case'leri etmez

Command bir giriş DTO'sudur. Port'un argüman tipi gibi çağrı sözleşmesinin parçasıdır. Use-case sınıfı bir
implementasyondur. CLI `Checkout` adını kullanabilir; `CheckoutOrderUseCase` adını kullanamaz.

```python
# izin verilir: bir yönlendiren adapter girdiyi kurar ve bir port çağırır
port = application.checkout(uow)
order = port.execute(Checkout(customer_id=1, card_number="4242…", card_holder="Ada"))
```

### Açık DTO eşlemesi

HTTP adapter'ı domain nesneleri için `from_attributes`'a güvenmez. Açıkça eşler:

```python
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

API, veritabanından ve domainden bağımsız evrilebilir.

### Atomik stok rezervasyonu

Yarış adapter'a aittir, domaine değil:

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

Hakem veritabanıdır. `rowcount == 0`, başka bir isteğin yarışı kazandığı anlamına gelir; use case bunu bir
çakışmaya çevirir ve rollback yapar.

### Compare-and-set geçişleri

İptal ve karşılama, mevcut durumu `WHERE` cümlesinde kullanır; böylece iki eşzamanlı istek birden
başarılı olamaz:

```python
update(OrderModel)
.where(OrderModel.id == order_id, OrderModel.status == expected)
.values(status=target)
```

Geçişin yasal olup olmadığına hâlâ domain karar verir. Adapter yalnızca yazmayı koşullu kılar.

### Kenarda hatalar

Domain `ValidationError` veya `BusinessRuleViolation`; application `NotFoundError`, `ConflictError` veya
`PaymentDeclinedError`. Hiçbiri FastAPI import etmez. `adapters/driving/http/errors.py` bunları durum
kodlarına ve tek bir JSON zarfına eşler. CLI aynı hataları bir JSON hata nesnesine ve `1` çıkış koduna
eşler.

### Bu aşamada WHY / WHAT / HOW / WHEN

- **WHY** altıgenin her iki tarafını açık kılmak: adlandıramadığınız bir sınırı inceleyemez veya
  değiştiremezsiniz.
- **WHAT** yönlendiren ve yönlendirilen port'lar, port döndüren bir `Application`, iki yönlendiren adapter,
  yönlendirilen adapter'lar, bir kompozisyon kökü ve uyum testleri.
- **HOW** `Protocol` + `runtime_checkable`, açık fabrika metotları, adapter'ı izole eden import'lar,
  operasyon başına bir UoW ve ihlallerde başarısız olan bir AST testi.
- **WHEN** birden fazla taşıma varsa, depolama veya sağlayıcılar değişebilecekse ya da ekip adapter
  değiştirilebilirliğinin test edilmiş bir gerçek olmasını istiyorsa.

---

## 9. Bir İstek Uygulamadan Nasıl Geçer?

### HTTP checkout: `POST /api/v1/customers/1/orders`

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant R as HTTP router
    participant D as deps.py
    participant A as Application
    participant P as CheckoutPort
    participant U as UnitOfWork
    participant DB as SQLite
    participant G as PaymentGateway
    participant N as NotificationSender

    C->>R: POST /api/v1/customers/1/orders
    R->>D: Depends(get_checkout_order_use_case)
    D->>A: get_application(request)
    D->>A: unit_of_work()
    D->>A: checkout(uow)
    A-->>D: CheckoutPort
    D-->>R: CheckoutPort
    R->>R: OrderCreate.to_command()
    R->>P: execute(command)
    P->>U: customers.get(1)
    U->>DB: SELECT customer
    P->>U: carts.get_by_customer(1)
    U->>DB: SELECT cart + items + products
    P->>P: validate stock and availability
    P->>P: Order.create() freezes lines and total
    P->>U: orders.add(order)
    U->>DB: INSERT order + items
    P->>U: products.reserve_stock(...)
    U->>DB: UPDATE ... WHERE stock >= qty
    P->>G: charge(amount, card, reference)
    alt approved
        G-->>P: PaymentResult(success, SIM-...)
        P->>U: mark succeeded, clear cart, add notification
        P->>U: commit()
        P-->>R: Order
        R-->>C: 201 CONFIRMED
    else declined
        G-->>P: PaymentResult(declined)
        P->>U: mark failed, release stock
        P->>U: commit() failure record
        P-->>R: PaymentDeclinedError
        R-->>C: 402 payment_declined
    end
```

Router doğrular, bir command kurar, tam olarak bir port çağırır ve sonucu eşler. SQL, stok kuralları veya
ödeme kuralları hakkında hiçbir şey bilmez. Port, use-case sınıfını tamamen gizler.

### CLI checkout: aynı çekirdek, HTTP yok

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant C as CLI adapter
    participant A as Application
    participant P as CheckoutPort
    participant UC as CheckoutOrderUseCase
    participant DB as SQLite

    U->>C: python -m app.adapters.driving.cli.main checkout ...
    C->>C: argparse → Checkout command
    C->>A: build_application(settings)
    C->>A: initialize()
    A->>DB: create_all()
    C->>A: unit_of_work()
    C->>A: checkout(uow)
    A-->>C: CheckoutPort
    C->>P: execute(command)
    P->>UC: same orchestration as HTTP
    UC->>DB: same repositories, same transaction
    UC-->>P: Order
    P-->>C: Order
    C-->>U: JSON
```

İki sequence diyagramı `CheckoutPort`'ta buluşur. Port'un üstündeki her şey taşımaya özgüdür. Altındaki her
şey paylaşılır.

### Bir okuma isteği: `GET /api/v1/products?search=keyboard`

1. Router `limit`, `offset`, `search` ve `is_active` alır.
2. Bir `ListProducts` command'ı kurar.
3. `application.list_products(uow).execute(command)` çağırır.
4. `ListProductsUseCase` `uow.products.list(...)` ister.
5. SQL adapter'ı filtrelenmiş, sayfalanmış bir sorgu çalıştırır ve satırları entity'lere eşler.
6. Router her entity'yi `ProductRead.from_entity()` ile eşler.

Router'dan SQLAlchemy'ye kısayol yoktur.

### Bu aşamanın önlediği anti-pattern

```python
# Aşama 3'te yok: router doğrudan ORM'e uzanır.
@router.get("/products")
def list_products(db: Session = Depends(get_db)):
    return db.scalars(select(ProductModel)).all()
```

Bu kısayol HTTP sözleşmesini kalıcılık modeline bağlar ve doğrulamayı, eşlemeyi ve çekirdeği atlar. Mimari
koruması bunu mümkün kılacak import'ları da engeller.

---

## 10. Adım Adım Çalışma Akışı

### Uygulama başlangıcı

1. `create_app()` ayarları `get_settings()` üzerinden okur.
2. Eğer bir `Application` verilmediyse `build_application(settings)` çağırır.
3. `build_application()` engine, session factory, clock, gateway, sender, health probe ve bir `initialize`
   callable'ı oluşturur.
4. `create_app()` `Application`'ı `app.state.application` üzerine koyar.
5. FastAPI lifespan, testler devre dışı bırakmadıysa `application.initialize()` çağırır.
6. `initialize()` kalıcılık modellerini import eder ve `Base.metadata.create_all()` çalıştırır.
7. Router'lar `/api/v1` altına bağlanır; `/health` sürüm önekinin dışında kalır.
8. Router'lar use-case tiplerine değil port tiplerine bağımlıdır.

### HTTP üzerinden mutlu yol checkout

1. Router `OrderCreate`'i doğrular; `to_command()` bir `Checkout` command'ı üretir.
2. `get_uow()` istek için bir `SqlAlchemyUnitOfWork` oluşturur.
3. `deps.py` `Application.checkout(uow)` ile bir `CheckoutPort` ister.
4. `CheckoutOrderUseCase` müşteriyi ve sepeti yönlendirilen port'lar üzerinden yükler.
5. Ürün kullanılabilirliğini ve güncel stoğu doğrular.
6. `Order.create()` adları ve fiyatları dondurur ve toplamı `Money` ile hesaplar.
7. `orders.add(order)` siparişi ve satırları ekler ve id'yi atar.
8. Her satır koşullu bir `UPDATE` ile rezerve edilir. Kaybedilen yarış bir çakışma fırlatır ve rollback
   yapar.
9. `PENDING` bir `Payment` oluşturulur ve siparişe bağlanır.
10. Gateway toplamı ücretlendirir. Başarıda ödeme `SUCCESS`, sipariş `CONFIRMED` olur.
11. Sepet temizlenir ve bir `ORDER_CREATED` bildirimi kaydedilir.
12. `commit()` siparişi, stoğu, ödemeyi, sepeti ve bildirimi birlikte kalıcılaştırır.
13. Use case siparişi yeniden yükler ve bir domain entity'si döndürür.
14. Router `OrderRead.from_entity()` ile eşler ve `201` döndürür.

### CLI üzerinden mutlu yol checkout

1. `argparse` `checkout --customer 1 --card … --holder …` komutunu ayrıştırır.
2. Adapter aynı ayarlardan bir `Application` kurar ve `initialize()` çağırır.
3. Bir UoW açar ve `CheckoutPort` ister.
4. Aynı `Checkout` command'ı aynı use case üzerinden çalışır.
5. Adapter dönen siparişi JSON'a serileştirir ve yazdırır.

HTTP, router, Pydantic şeması veya FastAPI bağımlılığı devrede değildir. Kanıt budur.

### Reddedilen ödeme

1. Stok zaten rezerve edilmiştir.
2. Gateway bir başarısızlık nedeni döndürür.
3. Ödeme `FAILED`, sipariş `PAYMENT_FAILED` olur.
4. `release_stock()` rezerve edilen her satırı iade eder.
5. `commit()` başarısız denemeyi kaydeder.
6. Use case `PaymentDeclinedError` fırlatır.
7. HTTP bunu sipariş id'siyle `402 payment_declined`'a eşler; CLI bir hata nesnesi yazdırır ve `1` ile
   çıkar.
8. Sepet, müşteri başka bir kartla tekrar deneyebilsin diye bilinçli olarak korunur.

### İptal

1. Sipariş satırları ve ödemesiyle birlikte yüklenir.
2. `order.cancel(now)` durum makinesini kontrol eder ve `CANCELLED` ile `cancelled_at` ayarlar.
3. `orders.try_transition(expected=CONFIRMED, target=CANCELLED, cancelled_at=now)` bir compare-and-set
   gerçekleştirir. Eşzamanlı bir iptal kaybeder ve `409` alır.
4. Her satır için stok iade edilir.
5. Başarılı ödeme gateway üzerinden iade edilir ve `REFUNDED` işaretlenir.
6. Bir `ORDER_CANCELLED` bildirimi kaydedilir.
7. `commit()` hepsini kalıcılaştırır.
8. Yanıt, iptal edilmiş siparişle `200`'dür.

### Karşılama durumu

1. Sipariş yüklenir.
2. `order.transition_to(target)` `CONFIRMED → SHIPPED → DELIVERED` geçişini doğrular.
3. `orders.try_transition(expected=current, target=target)` yazmayı koşullu kılar.
4. Geçersiz bir geçiş `BusinessRuleViolation` fırlatır ve `409 invalid_transition`'a eşlenir.
5. `PATCH /orders/{id}/status` asla iptal edemez; iptal, finansal yan etkileri olan ayrı bir use case'tir.

---

## 11. Önemli Kod Dosyalarının Açıklaması

### `app/core/ports/driving.py`

Aşamanın merkezi dersi. Her iş operasyonu için bir tane olmak üzere 18 giriş port'u tanımlar:

```python
@runtime_checkable
class CheckoutPort(Protocol):
    def execute(self, command: Checkout) -> Order: ...
```

Neden önemli: bir yönlendiren adapter yalnızca bu dosyaya karşı yazılabilir. `CheckoutOrderUseCase`'in var
olduğunu bilmesi gerekmez.

Alternatif: 18 metotlu tek bir `ApplicationService` Protocol'ü. Enjekte etmesi daha basit, ama bir
adapter'ın hangi operasyonu kullandığını gizler ve değişimi kaba yapar.

### `app/core/ports/driven.py`

Çekirdeğin gereksinimleri: altı repository Protocol'ü, `UnitOfWork`, `PaymentGateway`,
`NotificationSender`, `Clock` ve `HealthProbe`, ayrıca `PaymentResult` value object'i.

Bağımlılık tersine çevirmesinin gerçekleştiği yer burasıdır. Bu dosya SQLAlchemy import ederse mimari
kırılır. Koruma testi etmediğini zorlar.

### `app/composition.py`

`SimulatedPaymentGateway`, `SimulatedEmailSender`, `DatabaseHealthProbe` ve `SqlAlchemyUnitOfWork`'ü
birlikte bilen tek modül.

Fabrika metotları yönlendiren port'larla anotasyonlanmış bir `Application` döndürür. Hiçbir engine veya
session factory dışa açmaz. Testler bellek içi bir engine ve fake bir gateway geçirir; üretim hiçbir şey
geçirmez.

`initialize` callable'ı şema kancasıdır. Çekirdek asla kendisi `create_all()` çağırmaz.

### `app/core/application/use_cases/orders.py`

Checkout orkestrasyonu aşamanın en net örneğidir. Şunları yapar:

- port'lar üzerinden yükler,
- domainden doğrulamasını ve dondurmasını ister,
- stoğu atomik olarak rezerve eder,
- ödeme port'unu çağırır,
- bir bildirim kaydeder,
- transaction sınırına sahiptir,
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

### `app/adapters/driving/http/deps.py`

Altıgenin sol tarafı için FastAPI bağlaması:

```python
def get_application(request: Request) -> Application:
    return request.app.state.application


def get_uow(application: Application = Depends(get_application)) -> Iterator[UnitOfWork]:
    uow = application.unit_of_work()
    try:
        yield uow
    finally:
        uow.close()


def get_checkout_order_use_case(
    uow: UnitOfWork = Depends(get_uow),
    application: Application = Depends(get_application),
) -> CheckoutPort:
    return application.checkout(uow)
```

Her bağımlılık bir port ile anotasyonlanmıştır. Router'lar asla bir use-case sınıfı görmez.

### `app/adapters/driving/http/routers/orders.py`

Router bir çevirmendir:

```python
def create_order(
    customer_id: int,
    payload: OrderCreate,
    use_case: CheckoutPort = Depends(get_checkout_order_use_case),
) -> OrderRead:
    command = payload.to_command(customer_id)
    return OrderRead.from_entity(use_case.execute(command))
```

Doğrulama, tek command, tek port, tek DTO eşlemesi.

### `app/adapters/driving/cli/main.py`

İkinci yönlendiren adapter. `Application`, port'lar, command'lar ve domain tiplerini import eder — asla bir
use-case sınıfını, asla FastAPI veya SQLAlchemy'yi. `application.initialize()` çağırır, bir UoW açar, bir
port ister ve JSON yazdırır.

Bu dosya, çekirdeğin taşıma bağımsız olduğunun çalıştırılabilir kanıtıdır.

### `app/adapters/driven/persistence/repositories.py`

SQL adapter'ı. İki ayrıntı dikkati hak eder:

1. **Eager loading.** `selectinload(CartModel.items).selectinload(CartItemModel.product)`, her satırı
   eşlemenin yol açacağı N+1 sorgularını önler.
2. **Koşullu yazmalar.** `reserve_stock()` ve `try_transition()` ön koşulu `WHERE` cümlesine koyar.

### `app/adapters/driven/persistence/unit_of_work.py`

Her repository tarafından paylaşılan tek session. `commit()`, `rollback()` ve `close()`, uygulamanın
çağırabileceği tek transaction operasyonlarıdır. Commit edilmemiş bir session'ı kapatmak rollback yapar.

### `app/adapters/driving/http/schemas/customer.py`

Sınırın her iki yönünü gösterir:

```python
def to_command(self) -> CreateCustomer:
    return CreateCustomer(name=self.name, email=str(self.email), phone=self.phone)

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

`model_fields_set` burada ve yalnızca burada, eksik alanlar için `UNSET` içeren command'lar kurmak üzere
kullanılır.

### `tests/core/test_ports.py`

"Her use case kendi yönlendiren port'unu karşılar" iddiasının çalıştırılabilir testi:

```python
assert isinstance(CheckoutOrderUseCase(...), CheckoutPort)
assert isinstance(InMemoryUnitOfWork(), UnitOfWork)
```

Ayrıca 18 `Application` fabrika metodunun tamamını gezer ve dönen nesnenin beklenen port'u karşıladığını
doğrular.

### `tests/contracts/test_unit_of_work_contract.py`

Tek beklenti seti, iki implementasyon. Aynı yedi davranış `SqlAlchemyUnitOfWork` ve `InMemoryUnitOfWork`
üzerinde çalışır. Fake kayarsa bu paket başarısız olur. Fake kaymasının entegrasyon hatalarını gizlemesini
işte böyle durdurursunuz.

### `tests/test_architecture.py`

Kural belgelenir ve zorlanır:

```python
FORBIDDEN_IMPORTS = {
    "core": (*FRAMEWORK_MODULES, "app.adapters", "app.composition", "app.config", "app.main"),
    "core/application": (... plus "app.core.ports.driving"),
    "adapters/driving": ("app.adapters.driven",),
    "adapters/driven": ("app.adapters.driving",),
}
```

`app/core/` FastAPI veya SQLAlchemy import ederse, ya da bir yönlendiren adapter bir yönlendirilen adapter
import ederse, paket tam dosya ve modülle başarısız olur.

### İlk nereye bakmalı

1. `app/core/ports/driving.py` — çekirdeğin genel yüzeyi.
2. `app/core/ports/driven.py` — bağımlılık tersine çevirmesi.
3. `app/composition.py` — port'ların adapter'larla nasıl buluştuğu.
4. `app/adapters/driving/cli/main.py` — ikinci bir taşıma.
5. `app/adapters/driven/persistence/repositories.py` — SQL adapter'ı.
6. `tests/contracts/` — test olarak yerine konulabilirlik.

---

## 12. Veritabanı Tasarımı

Şema Aşama 1 ve Aşama 2 ile bilinçli olarak aynıdır. Mimari değişti; veri modeli değişmedi.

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
| `customers` | `email` benzersiz ve indeksli; `Email` value object'i tarafından normalize edilir |
| `products` | `price_cents > 0`; `stock_quantity >= 0` |
| `carts` | `customer_id` benzersiz, müşteri başına bir sepet |
| `cart_items` | `(cart_id, product_id)` benzersiz; `quantity > 0` |
| `orders` | `total_cents >= 0`; `(customer_id, created_at)` üzerinde indeks |
| `order_items` | `unit_price_cents > 0`; `quantity > 0`; `line_total_cents > 0` |
| `payments` | `amount_cents > 0`; sipariş başına bir ödeme |
| `notifications` | müşteriye göre indeksli; `order_id` nullable, `ON DELETE SET NULL` |

### Fiyatlar neden tam sayı

SQLite'ta kesin bir `DECIMAL` depolama sınıfı yoktur. Kayan nokta `0.1 + 0.2 != 0.3` yapar. Tam sayı kuruş
her yerde kesindir: veritabanında, `Money` içinde ve aritmetikte.

### Sipariş satırları neden donmuş kopyalar

`order_items.product_name`, `unit_price_cents` ve `line_total_cents` checkout sırasında kopyalanır. Domain
`OrderItem` donmuş bir anlık görüntüdür. Sonraki bir fiyat değişikliği geçmişi yeniden yazmamalıdır.

### Sepet toplamı neden saklanmaz

`Cart.total` `CartItem.line_total` değerlerini toplar ve her satır ürünün güncel fiyatını kullanır.
Saklanan bir toplam, fiyat değiştiği anda bayatlar. Bu bilinçli bir ödünleşimdir: okumalar daha fazla iş
yapar, ama sepet her zaman doğrudur.

### Müşteri başına neden tek sepet

Müşteri aggregate'i tam olarak bir sepete sahiptir. `CreateCustomerUseCase` onu aynı transaction içinde
oluşturur, böylece `GET /cart` hiçbir zaman durum uydurmak zorunda kalmaz.

### Durum değerleri

- `OrderStatus`: `PENDING`, `CONFIRMED`, `PAYMENT_FAILED`, `SHIPPED`, `DELIVERED`, `CANCELLED`.
- `PaymentStatus`: `PENDING`, `SUCCESS`, `FAILED`, `REFUNDED`.
- `NotificationType`: `ORDER_CREATED`, `ORDER_CANCELLED`.
- `NotificationStatus`: `SENT`, `FAILED`.

SQLAlchemy enum'ları string olarak saklanır (`native_enum=False`, length 32); bu SQLite'ı taşınabilir tutar
ve PostgreSQL'e özgü enum tiplerinden kaçınır.

### Migration yok

`Base.metadata.create_all()` kullanılır. Boş bir veritabanından başlayan ve dağıtım stratejisi olmayan bir
laboratuvar için bu kabul edilebilir. Bir sütun eklemek SQLite dosyasını silmeyi gerektirir.

Üretim sistemi Alembic kullanırdı ve altyapı adapter'ı bunun için doğru yerdir.

---

## 13. API Uç Noktaları ve Örnek İstekler

HTTP sözleşmesi **Aşama 1 ve Aşama 2 ile tamamen aynıdır**: 14 yol ve 19 operasyon.

| Metot | Yol | Amaç |
|---|---|---|
| `POST` | `/api/v1/customers` | Müşteri ve sepetini oluştur |
| `GET` | `/api/v1/customers/{customer_id}` | Müşteriyi oku |
| `PATCH` | `/api/v1/customers/{customer_id}` | Müşteriyi kısmen güncelle |
| `POST` | `/api/v1/products` | Ürün oluştur |
| `GET` | `/api/v1/products` | Listele, sayfala, ara, filtrele |
| `GET` | `/api/v1/products/{product_id}` | Ürünü oku |
| `PATCH` | `/api/v1/products/{product_id}` | Ürünü kısmen güncelle |
| `PATCH` | `/api/v1/products/{product_id}/stock` | Stok belirle |
| `GET` | `/api/v1/customers/{customer_id}/cart` | Sepeti oku |
| `POST` | `/api/v1/customers/{customer_id}/cart/items` | Ürün ekle veya birleştir |
| `PATCH` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | Adet değiştir |
| `DELETE` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | Ürünü çıkar |
| `POST` | `/api/v1/customers/{customer_id}/orders` | Checkout |
| `GET` | `/api/v1/customers/{customer_id}/orders` | Sipariş geçmişi |
| `GET` | `/api/v1/orders/{order_id}` | Siparişi oku |
| `POST` | `/api/v1/orders/{order_id}/cancel` | İptal et ve iade et |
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

# 6. Reddedilen kart (sepet dolu) -> HTTP 402
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'

# 7. İptal -> stok geri yüklenir + ödeme iade edilir
curl -s -X POST $BASE/api/v1/orders/1/cancel

# 8. Karşılama durumu
curl -s -X PATCH $BASE/api/v1/orders/1/status \
  -H "Content-Type: application/json" \
  -d '{"status":"SHIPPED"}'

# 9. Geçmiş ve bildirimler
curl -s "$BASE/api/v1/customers/1/orders?limit=10&offset=0"
curl -s "$BASE/api/v1/customers/1/notifications"
```

### Aynı akış CLI üzerinden

```bash
# 03-hexagonal-architecture içinden, virtualenv aktifken
python -m app.adapters.driving.cli.main health
python -m app.adapters.driving.cli.main create-customer --name "Ada Lovelace" --email ada@example.com
python -m app.adapters.driving.cli.main create-product --name "Mechanical Keyboard" --price 129.90 --stock 10
python -m app.adapters.driving.cli.main add-item --customer 1 --product 1 --quantity 2
python -m app.adapters.driving.cli.main cart --customer 1
python -m app.adapters.driving.cli.main checkout --customer 1 --card 4242424242424242 --holder "Ada Lovelace"
python -m app.adapters.driving.cli.main show-order --order 1
python -m app.adapters.driving.cli.main ship-order --order 1
python -m app.adapters.driving.cli.main cancel-order --order 1
python -m app.adapters.driving.cli.main list-orders --customer 1
```

İki adapter da aynı `DATABASE_URL`'i kullanır ve aynı durumu üretir.

### Filtre parametreleri

| Endpoint | Parametre | Kurallar |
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

Para, JSON float olarak değil, iki basamaklı ondalık string olarak serileştirilir.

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

Başarısız sipariş `GET /orders/{id}` ile `PAYMENT_FAILED` durumunda okunabilir kalır ve sepet hâlâ
öğelerini içerir.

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
      "body": "Hello Ada Lovelace,\n\nYour order #1 has been cancelled.\nRefunded amount: 259.80\n\nThis is a simulated email from the hexagonal architecture lab.",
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
İstemciler `error.code` üzerinden dallanabilir ve `error.details.reason` alanını inceleyebilir.

### Eşleme tablosu

| Kaynak | Exception | HTTP | `error.code` |
|---|---|---|---|
| Domain | `ValidationError` | 422 | `validation_error` |
| Domain | `BusinessRuleViolation` | 409 | `conflict` |
| Application | `NotFoundError` | 404 | `not_found` |
| Application | `ConflictError` | 409 | `conflict` |
| Application | `PaymentDeclinedError` | 402 | `payment_declined` |
| FastAPI | `RequestValidationError` | 422 | `validation_error` |
| SQLAlchemy | `IntegrityError` | 409 | `reason = constraint_violation` ile `conflict` |
| Starlette | `HTTPException` 404 | 404 | `not_found` |
| Starlette | `HTTPException` 405 | 405 | `method_not_allowed` |
| Starlette | diğer `HTTPException` | aynı | `http_error` |

### İç katmanlar neden `HTTPException` fırlatmaz

Domain ve application katmanları framework bağımsızdır. Bir CLI, bir worker veya bir test onları yeniden
kullanabilir. `NotFoundError`'ın `404` anlamına geldiğini yalnızca HTTP adapter'ı bilir. CLI aynı hataları
bir JSON hata nesnesine ve `1` çıkış koduna eşler:

```json
{
  "error": {
    "code": "payment_declined",
    "message": "Payment was declined",
    "details": {
      "order_id": 1,
      "reason": "card_declined"
    }
  }
}
```

### Doğrulama hataları

Pydantic, bozuk istekleri bir use case çalışmadan önce reddeder. Handler hata konumlarını korur:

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

Bir domain `ValidationError` aynı durum kodunu ve kodu kullanır; bu yüzden bir value object reddi, taşıma
düzeyinde istek şekli reddinden ayırt edilemez. Bu bilinçlidir: ikisi de istemci hatasıdır.

### Veritabanı kısıt yarışları

Use case'ler kopyaları önceden kontrol eder, ama iki eşzamanlı istek yine de benzersiz bir kısıta
ulaşabilir. `IntegrityError` handler'ı SQL'i loglar ve genel bir `409` döndürür. Tablo veya sütun adlarını
asla sızdırmaz.

### Bilinçli olarak ele alınmayanlar

- gateway hataları için retry politikası yok,
- checkout veya iptal için idempotency anahtarı yok,
- broker olmadığı için dead-letter queue yok,
- reddedilen kart ile sağlayıcı kesintisi arasında ayrım yok; bu simülasyonda ikisi de başarısızlıktır.

Bunlar gizli davranış değil, belgelenmiş sınırlamalardır. Sonraki aşamalar bunları ele alır.

---

## 16. Test Stratejisi

### Test yerleşimi

```mermaid
flowchart TB
    A["7 architecture tests<br/>import and cross-adapter rules"]
    B["34 API tests<br/>FastAPI + in-memory SQLite"]
    C["3 CLI tests<br/>same core, no HTTP"]
    D["16 contract tests<br/>2 UoW implementations × 8 behaviors"]
    E["20 port tests<br/>18 use cases + driven ports"]
    F["8 infrastructure tests<br/>SQLAlchemy + in-memory SQLite"]
    G["38 application tests<br/>use cases + in-memory fakes"]
    H["35 domain tests<br/>pure entities and value objects"]

    H --> G --> F --> B --> A
    E --> A
    D --> F
    C --> B
```

| Paket | Sayı | Neyi kanıtlar | Bağımlılıklar |
|---|---:|---|---|
| `tests/domain` | 35 | Value object'ler, sepet kuralları, sipariş durum makinesi, stok değişmezleri | yok |
| `tests/application` | 38 | Use-case orkestrasyonu, transaction'lar, aşırı satış önleme, bildirimler | yalnızca bellek içi fake'ler |
| `tests/infrastructure` | 8 | Eşleme, eager loading, sepet satırı senkronizasyonu, atomik stok, rollback | bellek içi SQLite |
| `tests/api` | 34 | HTTP sözleşmesi, durum kodları, hata zarfı, OpenAPI eşliği | FastAPI + bellek içi SQLite |
| `tests/core` | 20 | Her use case kendi yönlendiren port'unu, her UoW yönlendirilen port'u karşılar | fake'ler + `Application` |
| `tests/contracts` | 16 | SQLAlchemy ve bellek içi UoW için tek davranış sözleşmesi | iki implementasyon |
| `tests/cli` | 3 | CLI, HTTP ile aynı checkout, ret ve iptal akışlarını çalıştırır | bellek içi SQLite |
| `tests/test_architecture.py` | 7 | Çekirdek izolasyonu, port yönü, adapter izolasyonu | yalnızca kaynak dosyalar |
| **Toplam** | **161** | | |

### Test veritabanı

Her API, CLI, altyapı veya sözleşme testi taze bir bellek içi SQLite engine'i alır:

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

`StaticPool` tek bir bağlantıyı canlı tutar, böylece bellek içi veritabanı her session tarafından görülebilir.
Testler `ecommerce.db` dosyasına asla dokunmaz.

### Use case'ler için veritabanı yerine fake'ler

`tests/fakes.py` her yönlendirilen port'u bellekte uygular:

- `InMemoryUnitOfWork` tüm repository'leri sahiplenir.
- `commit()` bir anlık görüntü saklar; `rollback()` son commit edilmiş anlık görüntüyü geri yükler.
- `InMemoryCartRepository` her satırı ürün repository'sinden yeniden oluşturur, bir JOIN gibi.
- `InMemoryOrderRepository` ödemeyi ödeme repository'sinden yeniden oluşturur, ayrı bir tablo gibi.
- `FakePaymentGateway` `0002` ret kuralını yeniden üretir ve ücretlendirme/iade kayıtlarını tutar.
- `RecordingNotificationSender` mesajları I/O olmadan oluşturur.
- `FakeClock` çağrı başına bir saniye ilerler ve zaman damgalarını deterministik yapar.

Bu, test edilebilirliğin merkezi iddiasıdır. Aşama 1'in service testleri SQLite'a ihtiyaç duyuyordu.
Aşama 3'ün use-case testleri milisaniyeler içinde, veritabanı, FastAPI veya ağ olmadan çalışır.

### Port uyumu: şekil

`tests/core/test_ports.py` yapısal yerine konulabilirliği doğrular:

- 18 use case'in tamamı kendi yönlendiren `Protocol`'ünü karşılar;
- `InMemoryUnitOfWork` `UnitOfWork` `Protocol`'ünü karşılar;
- her `Application` fabrika metodu duyurduğu port'u döndürür.

`runtime_checkable` bir Protocol'e karşı `isinstance`, yeniden adlandırılmış veya eksik metotları yakalar.
Yanlış davranışı yakalayamaz; bu yüzden bir sonraki paket vardır.

### Adapter sözleşmesi: davranış

`tests/contracts/test_unit_of_work_contract.py` tek bir beklenti setini iki implementasyon üzerinde
çalıştırır:

1. müşteri ve sepet gidiş-dönüşü,
2. atomik rezervasyon ve iade,
3. pasif ürünler rezerve edilemez,
4. sayfalama ve arama,
5. sipariş ve ödeme gidiş-dönüşü,
6. compare-and-set geçişleri,
7. rollback commit edilmemiş satırları atar,
8. ikisi de aynı `UnitOfWork` port'unu karşılar.

Fake SQL'den kayarsa bu paket başarısız olur. "Fake'in dürüst olduğunu nasıl biliyorsunuz?" sorusunun
yanıtı budur.

### CLI testleri

`tests/cli/test_cli.py` gerçek CLI adapter'ını bellek içi SQLite'a bağlı bir `Application`'a karşı sürer.
Sağlık yoklamasını, tam create → cart → checkout → cancel → history akışını ve reddedilen ödeme yolunu
kontrol eder. CLI, HTTP ile aynı command'ları ve port'ları kullanır; dolayısıyla bir sapma gerçek bir hatadır.

### Domain testleri gerçek birim testleridir

Fixture yok, veritabanı yok, framework yok. Örneğin:

```python
def test_cart_total_uses_current_product_price() -> None:
    cart = _cart()
    product = make_product(price="10.00")
    cart.add_product(product, 2, NOW)

    product.price = Money.from_amount(Decimal("11.00"))

    assert cart.total.amount == Decimal("22.00")
```

### Mimari koruması

Kural belgelenip umut edilmez; çalıştırılır:

```python
FORBIDDEN_IMPORTS = {
    "core": (*FRAMEWORK_MODULES, "app.adapters", "app.composition", "app.config", "app.main"),
    "core/application": CORE_FORBIDDEN + ("app.core.ports.driving",),
    "adapters/driving": ("app.adapters.driven",),
    "adapters/driven": ("app.adapters.driving",),
}
```

Test her `.py` dosyasını gezer, import'ları `ast` ile ayrıştırır ve bir sınır aşılırsa `<dosya> imports
<modül>` ile başarısız olur. Mimari diyagramı ile mimari arasındaki fark budur.

### OpenAPI sözleşme testi

`tests/api/test_openapi_contract.py` API'yi tam olarak 14 yol ve 19 operasyonda kilitler. Bir route yeniden
adlandırılır, eklenir veya kaldırılırsa test başarısız olur. Aşama 1 / Aşama 2 / Aşama 3 karşılaştırmasını
güvenilir kılan şey budur: üçü de aynı sözleşmeyi sunar.

### Testler neyi kanıtlar

- Para aritmetiği kesindir ve kesirli kuruşu reddeder.
- Sepet kopyaları birleştirir, stoğa saygı duyar ve güncel fiyatları kullanır.
- Sipariş satırları değişmez donmuş anlık görüntülerdir.
- Checkout stoğu rezerve eder, ücretlendirir, onaylar, sepeti temizler ve bir bildirim kaydeder.
- Reddedilen ödeme stoğu iade eder, sepeti korur, `PAYMENT_FAILED` kaydeder ve `402` döndürür.
- İki müşteri son birimi birlikte satamaz.
- İptal stoğu geri yükler, tam olarak bir kez iade eder ve bir bildirim kaydeder.
- Geçersiz geçişler `409` döndürür.
- Birleşik hata zarfı kararlıdır.
- CLI ve HTTP adapter'ları aynı iş sonuçlarını üretir.
- Her use case kendi yönlendiren port'unu, iki UoW de aynı yönlendirilen sözleşmeyi karşılar.
- Dış katmanlar asla çekirdeğe sızmaz.

### Testleri çalıştırma

```bash
pytest
# veya
python -m pytest -q
```

Beklenen sonuç:

```text
161 passed
```

### Deprecation uyarısı hakkında bir not

Starlette'in `TestClient`'ı şu anda `httpx` ile `httpx2` hakkında bir uyarı veriyor. Zararsızdır ve
mimariyle ilgisi yoktur. Daha yeni bir `httpx` sabitlemek veya test istemcisini değiştirmek uyarıyı
kaldırırdı.

---

## 17. Yerelde Nasıl Çalıştırılır?

### Gereksinimler

- Python 3.12 veya daha yeni
- `pip`
- Docker yok, harici veritabanı yok, broker yok

### Windows (PowerShell)

```powershell
cd 03-hexagonal-architecture
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# testler
python -m pytest -q

# HTTP adapter
python -m uvicorn app.main:app --reload

# CLI adapter, ikinci terminalde
python -m app.adapters.driving.cli.main health
```

PowerShell aktivasyonu engelliyorsa:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### macOS / Linux

```bash
cd 03-hexagonal-architecture
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

python -m pytest -q
python -m uvicorn app.main:app --reload
```

### Neler başlar

- API: <http://127.0.0.1:8000>
- Swagger UI: <http://127.0.0.1:8000/docs>
- ReDoc: <http://127.0.0.1:8000/redoc>
- OpenAPI JSON: <http://127.0.0.1:8000/openapi.json>
- Health: <http://127.0.0.1:8000/health>

İlk başlangıç `ecommerce.db` dosyasını ve tüm tabloları oluşturur.

### Veritabanını sıfırlama

Sunucuyu durdurun ve SQLite dosyasını silin:

```powershell
Remove-Item ecommerce.db
```

```bash
rm ecommerce.db
```

Bir sonraki başlangıç boş bir şemayı yeniden oluşturur.

### Yapılandırma

Varsayılanları geçersiz kılmak istiyorsanız `.env.example` dosyasını `.env` olarak kopyalayın:

```text
DATABASE_URL=sqlite:///./ecommerce.db
ENVIRONMENT=development
LOG_LEVEL=INFO
```

`Settings` ortam değişkenlerinden veya `.env` dosyasından yüklenir ve `get_settings()` süreç başına bir
örneği önbelleğe alır.

### İkinci adapter'ı deneyin

Aynı `.env` ile CLI, HTTP API ile aynı veritabanıyla konuşur:

```bash
python -m app.adapters.driving.cli.main create-customer --name "Grace Hopper" --email grace@example.com
python -m app.adapters.driving.cli.main create-product --name "USB Cable" --price 7.50 --stock 20
python -m app.adapters.driving.cli.main add-item --customer 2 --product 2 --quantity 3
python -m app.adapters.driving.cli.main checkout --customer 2 --card 4242424242424242 --holder "Grace Hopper"
```

Sonra aynı siparişi `GET /api/v1/orders/{id}` ile okuyun. Tek çekirdek, iki taşıma, tek veritabanı.

---

## 18. Sık Yapılan Hatalar

### 1. Router'a iş mantığı koymak

```python
# yanlış: HTTP katmanı artık stok ve ödeme kurallarını biliyor
@router.post("/customers/{customer_id}/orders")
def checkout(customer_id: int, payload: OrderCreate, db: Session = Depends(get_db)):
    cart = db.scalar(select(CartModel).where(...))
    if not cart.items:
        raise HTTPException(409)
    ...
```

Bir router doğrular, bir command kurar, bir port çağırır ve sonucu eşler.

### 2. Yönlendiren adapter'da use-case sınıfı import etmek

Bir router veya CLI `CheckoutOrderUseCase` import ediyorsa, yönlendiren port dekoratiftir. Bunun yerine
`Application`'dan port isteyin.

### 3. Yönlendiren adapter'ın yönlendirilen adapter import etmesine izin vermek

`SqlAlchemyUnitOfWork` import eden bir HTTP router kendi transaction'ını kurabilir ve çekirdeği atlayabilir.
Mimari testi bunu yasaklar; kısayolun derlenmesi için testi zayıflatmayın.

### 4. Kompozisyon kökünden engine veya session factory sunmak

Adapter'lar bir `Engine` edinebilirse SQL yazabilirler. Altyapıyı değil port'ları sunun. Testler
`build_application()`'a bir engine geçirebilir, ama üretim kodu bir tane vermez.

### 5. Port'ları adapter'lardan miras aldırmak

Port'lar çekirdeğe aittir. Bir adapter bir port'u uygulayabilir; asla bir port tanımlamamalı veya
sahiplenmemelidir.

### 6. Çekirdeğin kompozisyon kökünü import etmesine izin vermek

`app/core/**` `app.composition` import etmemelidir. Çekirdek sözleşmeleri tanımlar; hangi
implementasyonların var olduğuna kenar karar verir.

### 7. `Application`'ı service locator yapmak

Genel bir `get(name)` metodu bağımlılıkları gizler. Açık fabrika metotları (`checkout`, `cancel_order`, …)
yüzeyi okunabilir ve grep'lenebilir tutar.

### 8. Her adapter'da farklı bir use case kurmak

HTTP `CheckoutOrderUseCase` çağırıyor ve CLI kendi varyantını kuruyorsa, zamanla ayrışırlar. İkisi de aynı
port fabrikasından geçmelidir.

### 9. UnitOfWork'ü kapatmayı unutmak

Kapatılmamış bir session bir bağlantı tutar ve kilitleri tutabilir. İki adapter de onu `finally` bloğunda
kapatır.

### 10. Use case'e SQL koymak

```python
# yanlış: application artık SQLAlchemy'ye bağımlı
self.uow.session.execute(update(ProductModel)...)
```

Use case `products.reserve_stock(...)` çağırır. SQL adapter'a aittir.

### 11. Repository içinde commit etmek

Commit eden bir repository unit of work'ü kırar. Bir iş operasyonu artık birkaç transaction üretebilir ve
sonraki bir hata önceki yazmaları geri alamaz.

### 12. Sepeti stok rezervasyonu sanmak

Sepete eklemek stoğu azaltmamalıdır. Terk edilen sepetler envanteri sonsuza kadar kilitleyebilir. Stok
checkout sırasında atomik olarak rezerve edilir.

### 13. Önce kontrol sonra güncelle stok

```python
if product.stock_quantity >= quantity:      # iki istek de geçebilir
    product.stock_quantity -= quantity
```

Koşullu `UPDATE ... WHERE stock_quantity >= quantity` kullanın ve hakemliği veritabanına bırakın.

### 14. Para için float kullanmak

`0.1 + 0.2 != 0.3`. `Money` tam sayı kuruş saklar ve oluşturulurken kesirli kuruşu reddeder.

### 15. Fiyatları dondurmayı unutmak

`order_items` güncel ürün fiyatına başvurursa, katalog değiştiğinde geçmiş siparişler de değişir. Adı ve
fiyatı checkout sırasında dondurun.

### 16. Durum endpoint'i üzerinden iptal etmek

`PATCH /orders/{id}/status` `CONFIRMED → SHIPPED → DELIVERED` ilerletir. İptalin envanter ve iade yan
etkileri vardır; bu yüzden ayrı bir use case ve ayrı bir endpoint'tir.

### 17. Bildirimi transaction içinde yayınlamak

Bu aşama, gözlemlenebilir kalmak için sipariş transaction'ı içinde simüle bir bildirim kaydı tutar. Orada
gerçek bir ağ çağrısı tehlikelidir: transaction rollback olurken başarılı olabilir veya veritabanı commit
ettikten sonra başarısız olabilir. Aşama 8 bir outbox kullanır.

### 18. HTTP DTO'larını domain nesnelerinde `from_attributes` ile eşlemek

API o zaman kazara domainin iç şeklini izler. Sözleşmenin bilinçli bir karar olması için açık
`from_entity()` metotları kullanın.

### 19. `isinstance`'a tam sözleşme olarak güvenmek

`runtime_checkable` nitelik varlığını kontrol eder, davranışı değil. Adapter sözleşme paketini koruyun;
yoksa doğru metot adlarına ve yanlış semantiğe sahip bir fake geçer.

### 20. Fake'in adapter'dan kaymasına izin vermek

Farklı veri döndüren bir fake entegrasyon hatalarını gizler. Sözleşme paketi aynı beklentileri ikisine
karşı çalıştırır ve API testleri gerçek SQLAlchemy adapter'ını kullanır.

---

## 19. Avantajlar

- **Her iki tarafta açık sınır.** Yönlendiren ve yönlendirilen port'lar adlandırılmış dosyalardır. Bir
  inceleyici, her adapter'ı okumadan çekirdeğin ne sunduğunu ve neye ihtiyaç duyduğunu görebilir.
- **Adapter'lar gerçekten değiştirilebilir.** HTTP ve CLI adapter'ları hiçbir kod paylaşmaz ve sözleşme
  paketi iki UoW implementasyonuna karşı çalışır.
- **Framework bağımsızlığı zorlanır.** Çekirdek FastAPI, SQLAlchemy veya Pydantic import etmez ve bir AST
  testi ihlallerde başarısız olur.
- **Hızlı, odaklı testler.** 38 use-case testi veritabanı olmadan çalışır. Port ve sözleşme testleri
  yerine konulabilirlik kanıtını ucuza ekler.
- **Simetri tasarımı netleştirir.** "Yönlendiren vs yönlendirilen", "presentation vs infrastructure"dan daha
  iyi bir zihinsel modeldir çünkü çağrının hangi yöne gittiğini gösterir.
- **Kararlı API sözleşmesi.** HTTP DTO'ları açıkça eşlenir, böylece veritabanı değişiklikleri genel API'yi
  sessizce değiştirmez.
- **Net transaction sınırı.** Use case `UnitOfWork` üzerinden bir kez commit eder.
- **Kurallar tek yerde yaşar.** Sipariş durum makinesi ve stok sınırları entity'lerdedir ve herhangi bir
  adapter'dan yeniden kullanılabilir.
- **CLI, mimarinin bir regresyon testidir.** Çekirdek bir gün FastAPI'ye bağımlı olursa CLI kurulamaz; var
  olması kanıttır.
- **Daha iyi onboarding.** Yeni bir geliştirici `core/`'u, sonra bir adapter'ı, sonra kompozisyon kökünü
  okuyabilir.

---

## 20. Dezavantajlar

- **Aşama 2'ye göre daha fazla dolaylılık.** Bir checkout artık bir command, bir yönlendiren port, bir use
  case, yönlendirilen port'lar, repository'ler, bir mapper ve bir DTO'ya dokunur. Aşama 3 yaklaşık 3.650
  boş olmayan uygulama satırına sahiptir; Aşama 2'nin 3.233'üne karşı (+%13).
- **Daha fazla test ve daha fazla kavram.** Port'lar, uyum, sözleşmeler, iki adapter. Test kodu yaklaşık
  2.033'ten 2.471 boş olmayan satıra çıktı (+%22).
- **Adapter kablolamasında tekrar.** Hem HTTP hem CLI command kurmalı, UoW açmalı ve sonuçları
  serileştirmelidir. Bunu paylaşmak adapter'ları eşlerdi, bu yüzden bir miktar tekrar bilinçlidir.
- **Port patlaması.** Operasyon başına bir port kesindir ama ayrıntılıdır. Şişkin bir arayüz daha kısadır ve
  değişimi izole etmede daha kötüdür.
- **Elle eşleme maliyeti.** Satır ↔ entity ve entity ↔ DTO eşlemesi elle yazılır ve bir alan eklendiğinde
  unutulması kolaydır.
- **Runtime-checkable Protocol'ler sığdır.** `isinstance` imzaları veya davranışı doğrulamaz; sözleşme
  testleri ve statik tiplendirme ile eşleştirilmelidir.
- **Adapter'lar arasında bedava tutarlılık yok.** Bir hata HTTP'de olup CLI'da olmayabilir veya fake'te olup
  SQL'de olmayabilir. Sözleşme ve API paketleri bunu azaltır ama ortadan kaldırmaz.
- **Hâlâ tek dağıtılabilir birim.** Bu dağıtık bir mimari değildir ve adapter'lar sonraki bir aşamaya kadar
  bağımsız ölçeklenmez.
- **Basit CRUD için mimari vergisi.** Sistem çoğunlukla tablolar üzerinde formlardan oluşuyorsa, port'lar ve
  adapter'lar seremoni olur.

---

## 21. Bu Mimariyi Ne Zaman Kullanmalıyız?

Hexagonal Architecture'ı şu durumlarda kullanın:

- aynı iş kurallarına birden fazla taşımadan (HTTP, CLI, worker, kuyruk tüketicisi) ulaşılması gerekiyorsa;
- depolama veya harici sağlayıcıların değişmesi bekleniyorsa (veritabanı, ödeme sağlayıcısı, e-posta
  sağlayıcısı);
- ekip adapter değiştirilebilirliğinin bir vaat değil, test edilmiş bir özellik olmasını istiyorsa;
- iş operasyonları için testlerin veritabanı veya web sunucusu olmadan çalışması gerekiyorsa;
- büyük bir kod tabanı "kim kimi çağırır" için net bir kelime dağarcığına ihtiyaç duyuyorsa: yönlendiren vs
  yönlendirilen;
- birden fazla ekip adapter'lara katkıda bulunuyor ve kararlı bir çekirdek sözleşmesine ihtiyaç duyuyorsa;
- bir checkout, envanter veya ödeme hatasının maliyeti açık sınırları haklı çıkarıyorsa.

İyi bir işaret: "bu servis web framework'ü gerektirdiği için test edilmesi zor" veya "CLI, API'yi yeniden
uyguluyor" dediğinizi fark etmek. Hexagonal ikisini de doğrudan ele alır.

---

## 22. Bu Mimariyi Ne Zaman KULLANMAMALIYIZ?

Şu durumlarda kaçının:

- uygulama birkaç tablo üzerinde ince bir CRUD yönetimiyse;
- tam olarak tek taşıma varsa ve gerçekçi bir başka taşıma planı yoksa;
- domainin doğrulamanın ötesinde neredeyse hiç davranışı yoksa;
- ekip küçük, süre kısa ve katmanlı bir monolit incelenmesi daha kolaysa;
- ekstra eşleme ve dolaylılık, önlediği hatalardan daha fazla değişimi yavaşlatacaksa;
- organizasyon disiplini sürdüremiyorsa ve çekirdek sessizce SQLAlchemy import ediyorsa (koruma testi
  yardımcı olur, ama kültür önemlidir);
- domaini keşfetmek için hızlı bir prototip gerekiyorsa. Basit başlayın, davranış oturduğunda sınırları
  çıkarın.

Hexagonal Architecture, değiştirilebilirlik için peşin ödenen bir bedeldir. Sistem değişmeyecekse bedel geri
kazanılmaz.

---

## 23. Önceki Uygulamalarla Karşılaştırma

### Aşama 2 — Clean vs Aşama 3 — Hexagonal

| Boyut | Aşama 2 Clean | Aşama 3 Hexagonal |
|---|---|---|
| Düzenleme ilkesi | Domaine uzaklığa göre eşmerkezli katmanlar | Çekirdek ve etrafında yönlendiren/yönlendirilen adapter'lar |
| Sürücü tarafı | Router'lar somut use-case sınıflarını import eder | Router'lar yönlendiren port Protocol'lerine bağlıdır |
| Çekirdek yüzeyi | Örtük; use case'i bul ve import et | Açık `core/ports/driving.py` |
| Yönlendirilen taraf | `application/ports.py` içinde `Protocol` port'ları | `core/ports/driven.py` içinde `Protocol` port'ları |
| Kompozisyon çıktısı | Engine ve session factory içeren `Container` | Port'ları ve initialize kancasını sunan `Application` |
| Adapter'lar | `presentation` ve `infrastructure` | `adapters/driving` ve `adapters/driven` |
| Taşıma sayısı | Bir (HTTP) | İki (HTTP, CLI) |
| Adapter izolasyonu | Kontrol edilmez | Yönlendiren yönlendirileni import edemez ve tersi |
| Yerine konulabilirlik kanıtı | Use-case fake'leri | Port testleri + paylaşılan adapter sözleşme paketi |
| Test stratejisi | Domain saf; use case'ler fake'lerle; API SQLite ile | Aynısı, artı port'lar, sözleşmeler ve CLI |
| Test sayısı | 118 | 161 |
| Uygulama kodu | ~3.233 satır | ~3.650 satır |
| Test kodu | ~2.033 satır | ~2.471 satır |
| Framework eşleşmesi | Domain/application temiz | Domain/application/ports temiz, zorlanmış |
| İlk özelliğe süre | Daha düşük | Daha yüksek |
| Değişim maliyeti | Domain ve altyapı değişiklikleri için daha düşük | Adapter ve taşıma değişiklikleri için daha da düşük |
| En iyi uyum | Gerçek iş kuralları olan uzun ömürlü ürünler | Birden fazla taşıması veya değiştirilebilir sağlayıcıları olan sistemler |

### Gerçekte ne iyileşti

1. **Çekirdeğin adlandırılmış bir genel API'si var.** Yeni bir adapter, tek bir use case okumadan
   `core/ports/driving.py` ve `core/application/commands.py` ile yazılabilir.
2. **Yerine konulabilirlik test ediliyor.** 20 port testi ve 16 sözleşme testi merkezi iddiayı
   çalıştırılabilir kanıta dönüştürür.
3. **İkinci adapter gerçek eşleşmeyi ortaya çıkardı.** CLI'ı FastAPI olmadan yazmak kolaydı, çünkü Aşama 2
   çekirdeği zaten ayırmıştı; kalan iş kablolamaydı.
4. **Çapraz adapter import'ları engelleniyor.** Yönlendiren ve yönlendirilen adapter'lar birbirine
   ulaşamaz, böylece bir kısayol sessizce mimari hâline gelemez.
5. **Kompozisyon artık altyapıyı sızdırmıyor.** `Application` hiçbir engine veya session factory dışa
   açmaz.
6. **Kelime dağarcığı daha net.** "Yönlendiren" ve "yönlendirilen" yönü tanımlar; "presentation" ve
   "infrastructure" yalnızca bir katmanı tanımlar.

### Neyin zorlaştığı

1. **Daha fazla kod.** Aşama 2'ye göre yaklaşık %13 daha fazla uygulama kodu ve %22 daha fazla test kodu.
2. **Daha fazla kavram.** İki tür port, yapısal tiplendirme, bir façade, adapter simetrisi, sözleşme
   testleri.
3. **Daha fazla kablolama.** Her yeni operasyon bir yönlendiren port, bir fabrika metodu ve bir bağımlılık
   fonksiyonu gerektirir.
4. **Dolaylılıkta hata ayıklama.** Bir stack trace SQL'e ulaşmadan önce daha fazla küçük dosyadan geçer.
5. **Adapter'lar arasında tekrar.** HTTP ve CLI girdileri ve çıktıları çevirir; paylaşmak adapter
   izolasyonunu ihlal ederdi.

### Dürüst sonuç

Aşama 2 "yanlış" değildi. Temiz bir çekirdeği ve içe bakan bağımlılıkları vardı. Aşama 3 belirli bir şey
satın alır: her iki tarafta açık, test edilmiş bir sınır ve çekirdeğin gizliden bir web framework'ü
olmadığını kanıtlayan ikinci bir adapter.

Bedel gerçektir: daha fazla kod, daha fazla arayüz, daha fazla test. Fayda da gerçektir: yeni bir taşıma
veya yeni bir depolama adapter'ı geldiğinde değişiklik yereldir ve sözleşme zaten yazılıdır.

İki implementasyonu karşılaştırmanın en faydalı sonucu bir kazanan seçmek değildir. Aşama 2'de hangi
satırların hâlâ bir implementasyonu adlandırdığını ve bu adlandırmayı kaldırmanın neye mal olduğunu tam
olarak görmektir.

---

## 24. İleri Öğrenme Egzersizleri

1. **Bağımlılık kuralını kırın.** Bir domain entity'sine `import sqlalchemy` ekleyin ve
   `tests/test_architecture.py`'nin başarısız olduğunu görün. Geri alın ve paketin yeniden yeşil olduğunu
   doğrulayın.
2. **Adapter izolasyonunu kırın.** Bir HTTP router'ında `SqlAlchemyUnitOfWork` import edin ve koruma
   hatasını gözlemleyin. Sonra aynı davranışı UoW port'u üzerinden uygulayın.
3. **Üçüncü bir yönlendiren adapter ekleyin.** Bir ortam değişkeninden sipariş id'si alıp `CancelOrderPort`
   çağıran küçük, tek seferlik bir worker yazın. Hangi dosyalara dokundunuz? Hangi dosyalara dokunmadınız?
4. **Gateway'i değiştirin.** Her zaman onaylayan bir `PaymentGateway` uygulayın ve `build_application()`
   içinde bağlayın. Hiçbir çekirdek dosyasının değişmediğini kanıtlayın.
5. **Depolamayı değiştirin.** Bir PostgreSQL URL'i ekleyin ve altyapı ile sözleşme paketlerini ona karşı
   çalıştırın. Adapter'larda ne değişir? Çekirdekte ne değişmez?
6. **Bir use case ekleyin.** Yeni bir command, port, use case, fabrika metodu ve bağımlılıkla
   `ListCustomers` uygulayın. Düzenlemek zorunda kaldığınız her katmanı listeleyin.
7. **`selectinload`'u kaldırın.** `SqlAlchemyCartRepository.get_by_customer()` içindeki eager loading'i
   silin ve N+1 sorgularını gözlemleyin. Bir teste sorgu sayacı ekleyin.
8. **Fake'i dürüst olmayan hâle getirin.** `InMemoryProductRepository.reserve_stock()` içine kasıtlı bir
   hata koyun ve hangi testlerin hâlâ geçtiğini görün. Sözleşme paketinin neden güvenlik ağı olduğunu
   açıklayın.
9. **Bir idempotency anahtarı ekleyin.** Checkout'un istemci tarafından verilen bir anahtarı kabul etmesini
   ve tekrar denemede iki kez ücretlendirmek yerine aynı siparişi döndürmesini sağlayın. Anahtar nereye
   aittir: domain, application veya adapter?
10. **Bildirimleri transaction dışına taşıyın.** `PENDING` bir bildirim kaydedin ve commit sonrası simüle
    bir dispatcher ekleyin. Hangi yeni başarısızlık modları ortaya çıkar?
11. **`Protocol`'ü ABC ile değiştirin.** Okunabilirliği ve test kablolamasını karşılaştırın. Hangisini tercih
    ediyorsunuz ve neden?
12. **Bedeli ölçün.** `pytest --durations` kullanın ve Aşama 1, Aşama 2 ve Aşama 3 paketlerini
    karşılaştırın. Use-case testleri ne kadar daha hızlı?
13. **Bir iş kuralı ekleyin.** Örneğin, müşterinin ödenmemiş bir `PAYMENT_FAILED` siparişi varsa checkout'u
    reddedin. Kural nerede yaşar ve HTTP veya veritabanı olmadan nasıl test edersiniz?
14. **API sözleşmesini değiştirin.** Bir domain alanını yeniden adlandırın ve DTO'yu düzenlemedikçe JSON
    yanıtının değişmediğini doğrulayın. Sonra DTO'yu değiştirin ve domainin etkilenmediğini onaylayın.

---

## Buradan Başlayın

→ [Aşama 2 — Clean Architecture](../02-clean-architecture/README.tr.md) ·
[English](README.md)

→ [Aşama 4 — Modüler Monolit](../04-modular-monolith/README.tr.md) ·
[English](../04-modular-monolith/README.md)







