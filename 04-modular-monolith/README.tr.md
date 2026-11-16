# Aşama 4 — Modüler Monolit

**FastAPI, SQLAlchemy, Pydantic ve SQLite** ile geliştirilmiş eğitim amaçlı bir **E-Ticaret / Sipariş
Yönetimi API'si**.

Bu, Yazılım Mimarisi Öğrenme Laboratuvarı'nın dördüncü uygulamasıdır. Aşama 3, tek bir çekirdeğin iki
farklı adaptör tarafından yönetilebildiğini kanıtladı. Aşama 4 **tek süreç ve tek veritabanını** korur,
ancak uygulamayı dört iş modülüne ayırır:

| Modül | Sahip olduğu alan |
|---|---|
| `customers` | Müşteri hesapları |
| `catalog` | Ürünler ve stok |
| `ordering` | Sepetler, siparişler ve ödemeler |
| `notifications` | Simüle edilmiş e-posta kayıtları |

Her modülün özel bir iç dünyası ve tam olarak bir genel dosyası vardır: `contract.py`. Modüller birbirleriyle
yalnızca bu sözleşmeler üzerinden konuşur. Dördü de hâlâ istek kapsamında tek bir veritabanı işlemini
paylaşır; böylece bir ödeme akışı siparişi yazabilir, stoğu rezerve edebilir ve bildirimi atomik olarak
kaydedebilir.

Amaç mikroservisleri erken inşa etmek değil. Amaç, dağıtım maliyeti yükselmeden **dikişleri gerçek**
hâle getirmektir:

```text
tek dağıtılabilir birim
├── customers      ── sözleşme ──┐
├── catalog        ── sözleşme ──┤
├── notifications  ── sözleşme ──┼── ordering ── HTTP kenarı
└── paylaşılan çekirdek          ┘
        │
        └── tek SQLAlchemy oturumu, istek başına tek işlem
```

API yüzeyi, Aşama 1–3 ile tamamen aynı olan 14 yol üzerindeki 19 işlemdir. İş kuralları aynıdır. Yalnızca
sınırlar değişir; bu da bu aşamayı önceki üç aşamayla doğrudan karşılaştırılabilir kılar.

---

## İçindekiler

1. [Ne İnşa Ediyoruz?](#1-ne-inşa-ediyoruz)
2. [Bu Mimari / Desen Hangi Sorunu Çözer?](#2-bu-mimari--desen-hangi-sorunu-çözer)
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
17. [Yerelde Nasıl Çalıştırılır?](#17-yerelde-nasıl-çalıştırılır)
18. [Sık Yapılan Hatalar](#18-sık-yapılan-hatalar)
19. [Avantajlar](#19-avantajlar)
20. [Dezavantajlar](#20-dezavantajlar)
21. [Bu Mimariyi Ne Zaman Kullanmalıyız?](#21-bu-mimariyi-ne-zaman-kullanmalıyız)
22. [Bu Mimariyi Ne Zaman KULLANMAMALIYIZ?](#22-bu-mimariyi-ne-zaman-kullanmamalıyız)
23. [Önceki Uygulamalarla Karşılaştırma](#23-önceki-uygulamalarla-karşılaştırma)
24. [İleri Düzey Öğrenme Alıştırmaları](#24-ileri-düzey-öğrenme-alıştırmaları)

---

## 1. Ne İnşa Ediyoruz?

Önceki aşamalarla aynı yeteneklere sahip bir sipariş yönetimi arka uç uygulaması:

| Yetenek | Davranış |
|---|---|
| Müşteriler | Oluştur, oku, kısmi güncelle. Sepetler `ordering` tarafından tembel oluşturulur. |
| Ürünler | Oluştur, listele, ara, oku, güncelle, stok belirle. |
| Sepet | Ekle, birleştir, miktar değiştir, çıkar, toplamı güncel fiyatlardan hesapla. |
| Ödeme akışı | Sepeti siparişe çevir, fiyatları dondur, stoğu rezerve et, ödemeyi simüle et. |
| Ödemeler | Simüle sağlayıcı: onayla, reddet, referans tut, iptalde iade et. |
| Siparişler | Detay, geçmiş, iptal, karşılama durumu geçişleri. |
| Envanter | Atomik rezervasyon, ret veya iptal sonrası serbest bırakma, fazla satışı önleme. |
| Bildirimler | Simüle edilmiş e-postaları kalıcılaştır ve API'den görünür kıl. |

### Ortak iş kuralları

Bu kurallar Aşama 1–3 ile bilinçli olarak aynıdır. Aynı kalmaları karşılaştırmayı adil kılan şeydir.

1. **Para kesindir.** Tam sayı sent olarak saklanır, `Decimal` olarak sunulur.
2. **Sipariş geçmişi değişmezdir.** Sipariş satırları ürün adını ve birim fiyatı dondurur.
3. **Sepet niyettir, rezervasyon değildir.** Stok yalnızca ödeme akışında rezerve edilir.
4. **Fazla satış imkânsızdır.** Stok rezervasyonu katalog modülünde atomiktir.
5. **Reddedilen ödeme stok tüketmemelidir.** Stok, yanıt oluşturulmadan önce serbest bırakılır.
6. **İptal bir kez olur.** Stoğu geri yükler ve başarılı ödemeyi tam olarak bir kez iade eder.
7. **Karşılama bir durum makinesidir.** `CONFIRMED → SHIPPED → DELIVERED`; iptal, envanter ve finansal yan
   etkileri olduğu için ayrı bir işlemdir.
8. **İstemci asla fiyat veya toplam göndermez.** Sunucu hesaplar.

### Ödeme simülasyon kuralı

Gerçek bir ödeme geçidi yoktur. Sonu `0002` ile biten her kart reddedilir; diğerleri onaylanır:

```text
4242 4242 4242 4242  -> onaylandı
4000 0000 0000 0002  -> reddedildi
```

### Bu aşamada yeni olan ne?

| Ekleme | Neden var |
|---|---|
| Dört iş modülü | Kod yalnızca teknik katmana göre değil, iş yeteneğine göre gruplanır. |
| Modül başına `contract.py` | Dar ve açık bir genel yüzey: Protocol + donmuş anlık görüntü DTO'ları. |
| Modül özelinde iç yapı | `domain`, `models`, `repository` ve `service` dışarıdan içe aktarılamaz. |
| Paylaşılan çekirdek | Her modülün kullanabileceği küçük sözlük: `Money`, `Email`, hatalar, saat, sayfalama. |
| Modüle ait tablolar | Her tablo sahibinin önekiyle başlar; hiçbir yabancı anahtar modül sınırını geçmez. |
| İstek kapsamlı `AppScope` | Tek oturum, tek işlem, tüm modüller buna katılır. |
| `app/schema.py` | Paylaşılan çekirdeğe modülleri öğretmeden tüm modül tablolarını kaydeder. |
| Sınır testleri | Modüller arası içe aktarımlar, tablo sahipliği, yabancı anahtarlar ve commit'ler testlerle
  zorlanır. |

### Kapsam sınırları

Bilinçli olarak yok:

- kimlik doğrulama ve yetkilendirme,
- Docker / Compose / Kubernetes,
- mesaj aracısı veya nihai tutarlılık,
- gerçek ödeme veya e-posta sağlayıcısı,
- Alembic göçleri (şemayı `create_all()` kurar),
- Redis, önbellekleme ve okuma modelleri,
- fiziksel olarak ayrı veritabanları veya servisler.

Bunlar sonraki aşamalara aittir. Bu aşama tek bir dersi izole eder: **bir monolitin gerçek modül sınırları
olabilir ve bu sınırlar ağ olmadan zorlanabilir.**

---

## 2. Bu Mimari / Desen Hangi Sorunu Çözer?

Aşama 3 temiz bir altıgen uygulamaydı. Çekirdek FastAPI veya SQLAlchemy'i içe aktarmıyordu, adaptörler
değiştirilebiliyordu ve testler bunu kanıtlıyordu. Peki hâlâ ne eksikti?

### Sorun 1: katmanlar özellik değildir

Altıgen veya temiz mimari size kodun **nasıl** başka koda bağımlı olduğunu söyler. **Hangi özelliğin**
hangi veriye dokunabileceğini söylemez. Tek çekirdekli bir uygulamada her kullanım senaryosu, iş birimi
üzerinden her depoyu yükleyebilir:

```python
class CheckoutOrderUseCase(UseCase):
    def execute(self, command: Checkout) -> Order:
        customer = self.uow.customers.get(command.customer_id)
        cart = self.uow.carts.get_by_customer(command.customer_id)
        product = self.uow.products.get(cart.items[0].product_id)
        # ... ve her gelecek kullanım senaryosu tamamen aynısını yapabilir
```

Hiçbir şey gelecekteki bir "yorumlar" özelliğinin doğrudan sipariş tablosuna yazmasını engellemez. Bağımlılık
kuralı okları içe doğru tutar, ama ekipleri veya özellikleri birbirinden ayırmaz.

### Sorun 2: tek model sahipliği gizler

Her varlık tek bir `domain/entities` paketinde ve her depo tek bir `persistence/repositories.py` dosyasında
yaşadığında, "sipariş durumunun sahibi kim?" veya "bildirimler sipariş tablosunu okuyabilir mi?" sorularının
cevabı yoktur. Kod derlenir; yani cevap fiilen "herkes"tir.

### Sorun 3: işlem sınırı örtüktür

Aşama 3, iş biriminin içinde commit yapar. Tek dağıtılabilir birim için bu rahattır, ancak hangi işlemlerin
atomik olması gerektiğini belirsizleştirir. Kod modüllere ayrıldığında "kim commit eder?" doğruluk sonuçları
olan bir tasarım sorusuna dönüşür. `ordering` commit eder ve sonra `notifications` başarısız olursa,
müşterinin bir siparişi olur ama onay kaydı olmaz.

### Sorun 4: çıkarma bir yeniden yazımdır

Amaç katalogu sonunda ayrı çalıştırmaksa, paylaşılan bir tablo ve doğrudan depo içe aktarımı küçük bir engel
değildir. Bunlar yeniden yazımın kendisidir:

- `ordering` kodu `ProductRepository`'yi doğrudan içe aktarır;
- `orders.product_id` alanı `products.id` alanına yabancı anahtardır;
- iki özellik tek bir SQLAlchemy modelini ve tek bir göç geçmişini paylaşır;
- sınırda DTO yoktur, dolayısıyla iç model her yere sızar.

### Sorun 5: sözleşmeler çok geç icat edilir

Ekipler bir modülün genel yüzeyini genellikle başka bir ekip ona ihtiyaç duyduğunda keşfeder. O zamana kadar
"genel yüzey", içe aktarılabilen iç sınıflardan ibarettir. Modüler monolit, yüzeyi değiştirme maliyeti hâlâ
düşükken açık hâle getirir.

### Bu aşamanın önlemek için var olduğu anti-desen

```python
# BUNU YAPMAYIN: ordering, catalog'un deposuna ve tablosuna uzanıyor.
# Modüller artık bir uygulama detayını paylaşıyor, bu yüzden hiçbiri tek başına evrilemez.
from app.modules.catalog.repository import ProductRepository
from app.modules.catalog.models import ProductModel


class OrderingService:
    def __init__(self, session: Session) -> None:
        self.products = ProductRepository(session)

    def checkout(self, product_id: int) -> None:
        row = self.session.get(ProductModel, product_id)
        row.stock_quantity -= 1  # katalogun kurallarını ve sözleşmesini atlar
```

İçe aktarım semptomdur. Gerçek hasar, stok kurallarının artık iki modülde yaşaması ve gelecekteki bir
çıkarmanın ikisini de çözmesi gerektiğidir.

### Modüler monolit neyi değiştirir?

| Konu | Aşama 3 | Aşama 4 |
|---|---|---|
| Birincil gruplama | Teknik katman (`core`, `adapters`) | İş modülü (`customers`, `catalog`, …) |
| Genel yüzey | Tüm çekirdek için portlar | Modül başına tek `contract.py` |
| Özellikler arası erişim | Her kullanım senaryosu her depoyu kullanabilir | Yalnızca diğer modülün sözleşmesi |
| Veri sahipliği | Tek paylaşılan şema | Bir modüle ait önekli tablolar |
| Modüller arası referanslar | Yabancı anahtarlar | Düz tam sayı kimlikler |
| İşlem sınırı | İş birimi commit eder | İstek kapsamı bir kez commit eder |
| Çıkarmaya hazırlık | Yeniden tasarım gerektirir | Sözleşmeler ve tablolar zaten hizalı |
| Zorlama | Katman başına içe aktarma koruması | İçe aktarma, sahiplik, FK ve commit korumaları |

Mesele Aşama 3'ün yanlış olduğu değil. O doğru bir tek çekirdek tasarımıydı. Mesele, mimarinin yalnızca
bağımlılık yönü sorularını değil, **özellik sahipliği** sorularını da yanıtlaması gerektiğidir.

---

## 3. Mimari Nedir?

**Modüler monolit**, açık ve içeride zorlanan modül sınırlarına sahip tek dağıtılabilir birimdir. Monolitin
operasyonel sadeliğini korur ve servislerin sahiplik disiplinini ödünç alır.

### Şekil

| Parça | İçerir | Bağımlı olabilir |
|---|---|---|
| **HTTP kenarı** (`app/api`) | Router'lar, Pydantic şemaları, hata eşlemesi, `get_scope` | Modül sözleşmeleri, paylaşılan çekirdek, composition tipleri |
| **Modül sözleşmesi** | Protocol, donmuş anlık görüntüler, genel enum'lar | Paylaşılan çekirdek ve standart kütüphane |
| **Modül servisi** | Sözleşme uygulaması, orkestrasyon, işleme katılım | Kendi domain/deposu, diğer modüllerin sözleşmeleri |
| **Modül domaini** | Varlıklar, değer nesneleri, kurallar | Paylaşılan çekirdek ve kendi sözleşme sözlüğü |
| **Modül deposu** | SQLAlchemy sorguları, eşleme, `flush()` | Kendi domaini ve modelleri |
| **Modül modelleri** | Yalnızca o modülün tablo tanımları | Paylaşılan `Base` ve zaman damgası yardımcıları |
| **Paylaşılan çekirdek** (`app/shared`) | `Money`, `Email`, hatalar, saat, `PageResult`, `UNSET`, `Base` | Standart kütüphane ve yalnızca SQLAlchemy temelleri |
| **Composition kökü** (`app/composition.py`) | `Application`, `AppScope`, modül kablolaması | Her modül; tüm somut servisleri bilen tek yer |

### Dört modül

| Modül | Genel sözleşme | Sorumluluklar | Bağımlı olduğu sözleşmeler |
|---|---|---|---|
| `customers` | `Customers`, `CustomerSnapshot` | Hesap oluştur/oku/güncelle, benzersiz e-posta | yok |
| `catalog` | `Catalog`, `ProductSnapshot` | Ürün CRUD, stok, atomik rezerv/serbest bırakma | yok |
| `notifications` | `Notifications`, `OrderEmail`, `NotificationSnapshot` | Simüle mesajları oluştur ve kalıcılaştır | yok |
| `ordering` | `Ordering`, `CartSnapshot`, `OrderSnapshot`, `CheckoutResult` | Sepetler, ödeme akışı, iptal, karşılama | customers, catalog, notifications |

Bağımlılık grafiği döngüsüzdür. `ordering` koordinatördür çünkü ödeme akışı gerçekten müşteri, katalog ve
bildirim verisine ihtiyaç duyar. Diğer üç modül bağımsızdır.

### Kurallar

1. **Modül başına tek genel dosya.** Başka bir modül veya HTTP kenarı yalnızca
   `app.modules.<ad>.contract` içe aktarabilir.
2. **Sözleşmeler kendi kendine yeterlidir.** Bir sözleşme başka bir modülün sözleşmesini içe aktarmaz.
   Ordering'in bağımlılığı genel yüzeyinde değil, servisinde ifade edilir.
3. **Paylaşılan çekirdek modülleri bilmez.** İçinde iş akışları değil, sözlük bulunur.
4. **Her modül kendi tablolarına sahiptir.** Tablo adları modül adıyla öneklenir.
5. **Modüller arası yabancı anahtar yoktur.** Başka bir modüle işaret eden `customer_id`, `product_id` ve
   `order_id` düz tam sayılardır. Modül içi yabancı anahtarlar serbesttir.
6. **Yalnızca istek kapsamı commit eder.** Modül servisleri ve depolar `flush()` çağırır, asla `commit()`
   çağırmaz.
7. **HTTP kenarı sözleşmelerle konuşur.** Router'lar servis, depo, model veya domain sınıfı içe aktarmaz.
8. **Tek istekteki değişiklikler tek işlemi paylaşır.** Sipariş, ödemesi, stok rezervasyonu ve bildirim ya
   hep birlikte commit olur ya da hep birlikte geri alınır.

### Her parça neyi bilir?

**Customers modülü**

- `Customer.create()` adı kırpar ve doğrular.
- E-posta, paylaşılan `Email` değer nesnesi tarafından normalize edilir; benzersizlik uygulamada büyük/küçük
  harf duyarsızdır.
- Servis çift kayıtları önceden kontrol eder ve ORM satırı değil anlık görüntü döndürür.

**Catalog modülü**

- `Product` fiyat, stok ve ad değişmezlerini korur.
- `reserve_stock()` tek bir koşullu `UPDATE ... WHERE stock_quantity >= :quantity` çalıştırır. Hakem
  veritabanıdır; iki ödeme akışı aynı anda kazanamaz.
- `release_stock()` ret veya iptal sonrası stoğu geri verir.
- Depo tüm SQL ifadelerine sahiptir ve asla commit etmez.

**Ordering modülü**

- Sepet satırı yalnızca `product_id` ve `quantity` saklar. Ürün adları ve fiyatlar anlık görüntü
  oluşturulurken katalog sözleşmesinden okunur.
- `Order` ödeme akışında satır anlık görüntülerini dondurur. Geçmiş siparişler katalog fiyat değişikliklerini
  izlemez.
- `Order.cancel()` ve `Order.transition_to()` durum makinesini zorlar.
- `OrderingService` birden fazla modülü koordine eden tek servistir.
- Ödeme geçidi portu bu modüle aittir çünkü ödeme, ordering kullanım senaryosunun parçasıdır.

**Notifications modülü**

- Alıcı, müşteri adı ve tutarı içeren kendi kendine yeterli bir `OrderEmail` DTO'su kabul eder.
- `customers` veya `ordering` sözleşmelerini içe aktarmaz; bu, bağımlılık grafiğini döngüsüz tutar ve modülün
  çıkarılmasını kolaylaştırır.
- Mesajı, onu tetikleyen siparişle aynı işlemde kaydeder.

**HTTP kenarı**

- Girdiyi doğrular, tam olarak bir sözleşme çağırır, anlık görüntüyü yanıt şemasına eşler.
- Bildirimleri listelemeden önce müşterinin varlığını kontrol eder çünkü notifications modülü bilinçli olarak
  müşterileri bilmez.
- Reddedilen ödemeyi `402` olarak eşler, ancak başarısız ödeme kaydının commit edilmesine izin verir.

**Composition kökü**

- İstek başına bir `Session` ve o oturum üzerinde her modül için bir servis oluşturur.
- Saati ve ödeme geçidini enjekte eder.
- Kenarın şemayı yönetebilmesi için `initialize()` ve `drop()` sağlar.
- Router'ın bir depo veya somut servis görmesine asla izin vermez.

### Bilinçli sadeleştirmeler

| Sadeleştirme | Neden | Üretim sistemi ne yapardı |
|---|---|---|
| Tek veritabanı, önekli tablolar | Laboratuvarı SQLite ile çalışır tutar | Modül başına şema veya servis başına veritabanı |
| Düz tam sayı modüller arası kimlikler | Modüller arası FK'dan kaçınır | Kimlikler artı nihai tutarlılık kontrolleri |
| Süreç içi senkron sözleşme çağrıları | İşlem hikâyesini gözlemlenebilir kılar | Kuyruklar, olaylar veya yeniden denemeli RPC |
| Göçler yerine `create_all()` | Şema evrimi bu aşamanın dersi değil | Modül başına sürümlü Alembic |
| Paylaşılan domain nesneleri yerine anlık görüntüler | İç modellerin sızmasını engeller | Sürümlü API sözleşmeleri |
| Bildirimin sipariş işleminde saklanması | Demoyu incelenebilir tutar | Outbox + aktarıcı, çünkü ağ I/O'su DB işleminde olmamalı |
| Tek süreç, tek SQLite dosyası | Sıfır altyapı | PostgreSQL, bağlantı havuzu, replikalar |
| Kimlik doğrulama yok | Sınır karşılaştırmasını değiştirmez | Kenarda OAuth2 / JWT |

Bunlar en iyi uygulamalar değil, sadeleştirmelerdir.

### WHY / WHAT / HOW / WHEN

| Soru | Bu aşamanın yanıtı |
|---|---|
| **WHY (Neden)** | Tek dağıtılabilir birimin operasyonel sadeliğini korurken özellik sahipliğini açık ve zorlanabilir kılmak için. |
| **WHAT (Ne)** | Her biri tek genel sözleşmeye sahip dört modül, paylaşılan bir çekirdek, modüle ait tablolar ve istek kapsamlı tek işlem. |
| **HOW (Nasıl)** | Protocol'ler ve donmuş DTO'lar, yalnızca sözleşme içe aktarımı, önekli tablolar, modüller arası FK yokluğu, tek `get_scope` commit noktası ve AST/metadata mimari testleri. |
| **WHEN (Ne zaman)** | Bir ekip veya küçük bir grup, özellik bazında büyüyen bir sisteme sahipse, gelecekte bir ayrılma olasıysa veya "bu tabloya kim dokunabilir?" sorusu incelemelerde sürekli çıkıyorsa. |

---

## 4. Mimari Diyagramı

### Tek süreç, dört modül

```mermaid
flowchart TB
    subgraph Process["Tek süreç - tek dağıtılabilir birim - app/main.py"]
        direction TB

        subgraph Edge["HTTP kenarı - app/api"]
            R["Router'lar<br/>customers, products, carts, orders, notifications"]
            S["Pydantic şemaları<br/>anlık görüntüden yanıta"]
            D["get_scope<br/>istek başına bir oturum"]
        end

        subgraph Modules["İş modülleri - app/modules"]
            C["customers"]
            K["catalog"]
            O["ordering"]
            N["notifications"]
        end

        SK["Paylaşılan çekirdek - app/shared<br/>Money, Email, hatalar, saat, PageResult, UNSET, Base"]
        DB[("SQLite<br/>tek veritabanı, önekli tablolar")]

        R --> S
        R --> D
        D --> C
        D --> K
        D --> O
        D --> N

        O -. "sözleşme" .-> C
        O -. "sözleşme" .-> K
        O -. "sözleşme" .-> N

        C --> DB
        K --> DB
        O --> DB
        N --> DB

        C --- SK
        K --- SK
        O --- SK
        N --- SK
    end
```

Süreç sınırı değişmedi. Değişen **iç** sınırdır: bir modülün başka bir modülün uygulamasına uzanmasına izin
verilmez.

### Modül bağımlılık grafiği

```mermaid
flowchart TB
    API["HTTP kenarı<br/>app/api"]
    CUS["customers<br/>hesaplar"]
    CAT["catalog<br/>ürünler ve stok"]
    ORD["ordering<br/>sepetler, siparişler, ödemeler"]
    NOT["notifications<br/>mesajlar"]
    SK["paylaşılan çekirdek"]

    API --> CUS
    API --> CAT
    API --> ORD
    API --> NOT

    ORD --> CUS
    ORD --> CAT
    ORD --> NOT

    CUS --- SK
    CAT --- SK
    ORD --- SK
    NOT --- SK
```

Oklar "bağımlıdır" anlamına gelir. `notifications`'dan `ordering`'e veya `catalog`'dan `ordering`'e kenar
yoktur; dolayısıyla grafik döngüsüzdür. Bir döngü `tests/test_architecture.py` tarafından yakalanır.

### Bir modülün içi

```mermaid
flowchart LR
    subgraph Module["app/modules/ad"]
        CON["contract.py<br/>Protocol + donmuş anlık görüntüler"]
        SRV["service.py<br/>sözleşmeyi uygular"]
        DOM["domain.py<br/>varlıklar ve kurallar"]
        REP["repository.py<br/>sorgular ve flush"]
        MOD["models.py<br/>sahip olunan tablolar"]
        SRV --> CON
        SRV --> DOM
        SRV --> REP
        REP --> DOM
        REP --> MOD
    end

    OUT["diğer modüller / HTTP kenarı"] --> CON
```

Sözleşme dışa bakar. Domain en içteki parçadır ve framework içe aktarımı yoktur. Depo, modülde SQLAlchemy
modellerini bilen tek yerdir.

### Veri sahipliği

```mermaid
flowchart TB
    subgraph Customers["customers modülü"]
        CA[("customers_accounts")]
    end

    subgraph Catalog["catalog modülü"]
        CP[("catalog_products")]
    end

    subgraph Ordering["ordering modülü"]
        OC[("ordering_carts")]
        OCI[("ordering_cart_items")]
        OO[("ordering_orders")]
        OOI[("ordering_order_items")]
        OP[("ordering_payments")]
        OCI -->|"modül içi FK"| OC
        OOI -->|"modül içi FK"| OO
        OP -->|"modül içi FK"| OO
    end

    subgraph Notifications["notifications modülü"]
        NE[("notifications_entries")]
    end

    OC -. "düz customer_id" .-> CA
    OCI -. "düz product_id" .-> CP
    OO -. "düz customer_id" .-> CA
    OOI -. "düz product_id" .-> CP
    NE -. "düz customer_id ve order_id" .-> CA
```

Düz oklar gerçek yabancı anahtarlardır ve tek modülün içinde kalır. Noktalı çizgiler veritabanı kısıtıyla
değil, değerle yapılan referanslardır. Bu, bir modülün paylaşılan şemayı çözmeden daha sonra çıkarılmasını
sağlayan ödündür.

---

## 5. Klasör Yapısı

```text
04-modular-monolith/
├── app/
│   ├── shared/                             # küçük sözlük; modül bilgisi yok
│   │   ├── errors.py                       # AppError, ValidationError, NotFoundError, ConflictError
│   │   ├── money.py                        # Money, Email
│   │   ├── pagination.py                   # PageResult[T]
│   │   ├── updates.py                      # PATCH semantiği için UNSET sentinel'i
│   │   ├── clock.py                        # Clock Protocol
│   │   ├── health.py                       # HealthProbe Protocol
│   │   └── database.py                     # Base, UTCDateTime, TimestampMixin, build_engine
│   │
│   ├── modules/
│   │   ├── customers/
│   │   │   ├── contract.py                 # Customers Protocol + CustomerSnapshot
│   │   │   ├── domain.py                   # Customer varlığı
│   │   │   ├── models.py                   # customers_accounts
│   │   │   ├── repository.py               # müşteri sorguları
│   │   │   └── service.py                  # sözleşme uygulaması
│   │   ├── catalog/
│   │   │   ├── contract.py                 # Catalog Protocol + ProductSnapshot
│   │   │   ├── domain.py                   # Product varlığı
│   │   │   ├── models.py                   # catalog_products
│   │   │   ├── repository.py               # ürün sorguları + atomik stok
│   │   │   └── service.py
│   │   ├── ordering/
│   │   │   ├── contract.py                 # Ordering Protocol + anlık görüntüler + enum'lar
│   │   │   ├── domain.py                   # Cart, Order, OrderItem, Payment
│   │   │   ├── rules.py                    # izin verilen karşılama geçişleri
│   │   │   ├── payments.py                 # PaymentGateway portu + PaymentResult
│   │   │   ├── models.py                   # ordering_* tabloları
│   │   │   ├── repository.py               # sepet, sipariş, ödeme depoları
│   │   │   └── service.py                  # ödeme akışı, iptal, koordinasyon
│   │   └── notifications/
│   │       ├── contract.py                 # Notifications Protocol + OrderEmail
│   │       ├── domain.py                   # Notification varlığı
│   │       ├── models.py                   # notifications_entries
│   │       ├── repository.py
│   │       └── service.py
│   │
│   ├── adapters/                           # küçük driven adaptörler
│   │   ├── clock.py                        # SystemClock
│   │   ├── payments.py                     # SimulatedPaymentGateway
│   │   └── health.py                       # DatabaseHealthProbe
│   │
│   ├── api/                                # driving kenar
│   │   ├── routers/                        # customers, products, carts, orders, notifications, health
│   │   ├── schemas/                        # Pydantic istek/yanıt DTO'ları
│   │   ├── dependencies.py                 # get_application, get_scope
│   │   └── errors.py                       # istisnadan HTTP zarfına
│   │
│   ├── composition.py                      # Application, AppScope, build_application()
│   ├── schema.py                           # her modülün modellerini kaydeder
│   ├── config.py                           # pydantic-settings
│   ├── main.py                             # create_app()
│   └── __init__.py
│
├── tests/
│   ├── domain/                             # 34 saf varlık/değer nesnesi testi
│   ├── modules/                            # 43 sözleşme düzeyinde modül testi
│   ├── api/                                # 39 HTTP sözleşme testi
│   ├── test_architecture.py                # 22 sınır, sahiplik ve kablolama koruması
│   ├── fakes.py                            # deterministik saat + ödeme geçidi
│   ├── helpers.py                          # HTTP yardımcıları
│   ├── conftest.py                         # bellek içi SQLite ve kapsam fixture'ları
│   └── __init__.py
│
├── .env.example
├── pytest.ini
├── requirements.txt
├── README.md
└── README.tr.md
```

Klasör adları sahiplik sorusunu doğrudan yanıtlar. `modules/ordering/service.py` ordering'e özeldir.
`modules/catalog/contract.py`, başka bir modülün içe aktarabileceği tek katalog dosyasıdır. `api/` iş
katmanı değil, kenardır.

---

## 6. Kullanılan Teknolojiler

| Konu | Seçim | Sürüm kısıtı |
|---|---|---|
| Dil | Python | 3.12+ (3.14.10 üzerinde doğrulandı) |
| Web çerçevesi | FastAPI | `>=0.115,<1.0` |
| ASGI sunucusu | Uvicorn | `>=0.30,<1.0` |
| ORM | SQLAlchemy 2.x | `>=2.0.30,<3.0` |
| Doğrulama | Pydantic 2.x | `>=2.8,<3.0` |
| Ayarlar | pydantic-settings | `>=2.4,<3.0` |
| E-posta doğrulama | email-validator | `>=2.2,<3.0` |
| Veritabanı | SQLite | standart kütüphane sürücüsü |
| Testler | Pytest + HTTPX / TestClient | `pytest>=8.3,<9.0`, `httpx>=0.27,<1.0` |

Bu aşama için yeni bir kütüphane eklenmedi. Modüler monolit bir bağımlılık değil, organizasyonel ve sınır
kararıdır. Onu çekici kılan tam olarak budur: aynı teknoloji yığını platform göçü olmadan yeniden
düzenlenebilir.

### Bilinçli olarak bulunmayan teknolojiler

- **Alembic.** Şema evrimi bu aşamanın dersi değil; `create_all()` kurulumu küçük tutar.
- **Bağımlılık enjeksiyonu konteyneri.** `build_application()` ve FastAPI bağımlılıkları kablolamayı açık
  tutar. Bir konteyner, bu aşamanın anlattığı modül oklarını gizlerdi.
- **Docker / Compose / Kubernetes.** Her aşama yerel bir süreç olarak çalışır.
- **Redis / RabbitMQ.** Önbellekleme ve mesajlaşma sonraki aşamalara aittir.
- **Modül başına ayrı veritabanı veya şema.** Laboratuvar önce mantıksal sahipliği gösterir; fiziksel ayırma
  mikroservisler aşamasına aittir.
- **Spring Modulith benzeri bir modül çerçevesi.** Python'da aynı olgunlukta bir eşdeğer yoktur ve korumaları
  elle yazmak eğiticidir.

---

## 7. Bu Teknolojileri Neden Seçtik?

| Seçim | Neden |
|---|---|
| **Python 3.12+** | Domain kodu sade ve okunabilir kalır; dataclass'lar ve protocol'ler açık sınırlar için yeterlidir. |
| **FastAPI** | API ince bir kenardır. Bağımlılık enjeksiyonu, konteyner olmadan istek kapsamını görünür tutar. |
| **SQLAlchemy 2.x** | Koşullu `UPDATE` ifadeleri atomik stok rezervasyonu için gereklidir ve ORM tablo sahipliğini açık kılar. |
| **Pydantic 2.x** | İstek doğrulama ve yanıt serileştirme modüllerde değil, kenarda olmalıdır. |
| **SQLite** | Tek dosya, altyapı yok; işlem sınırını göstermek ve test etmek kolaydır. |
| **Pytest** | Parametreli testler sınır korumalarını kompakt ve okunabilir kılar. |
| **Mesaj aracısı yok** | Aşama 5 asenkron iletişimi getirir. Şimdi eklemek, senkron işlem ödününü gizlerdi. |

### Değerlendirilen alternatifler

| Alternatif | Bu aşamada neden değil |
|---|---|
| **Teknik katman başına tek paket** | Bu Aşama 3'tür. "SQL nerede yaşar?" sorusunu yanıtlar, "siparişlerin sahibi kim?" sorusunu değil. |
| **Django uygulamaları** | Geçerli bir modüler monolit tarzıdır, ama laboratuvar tüm aşamalarda FastAPI üzerinde standartlaşır. |
| **Ayrı paketler ve özel indeks** | Daha güçlü zorlama, ama yerel laboratuvar için ağır ve okuyucunun görmesi gereken içe aktarımları gizler. |
| **İlk günden ayrı şemalar** | Ölçekte daha gerçekçi, ama SQLite ve tek dosya işlem hikâyesini apaçık tutar. |
| **Doğrudan çağrılar yerine iç olay veriyolu** | Yararlı, ama okuyucu senkron bir sözleşme çağrısı gördükten sonra gelmeli. Aşama 5 mesajlaşmayı ekler. |
| **Mimari lint kütüphanesi** | Elle yazılmış AST testi kısa, bağımlılıksız ve hangi kuralların önemli olduğunu tam olarak gösterir. |
| **Şimdi mikroservisler** | Sınırları öğrenmenin en pahalı yolu. Dağıtım, dikişler anlaşılmadan önce hata modları ekler. |

Yol gösterici ilke: **önce sınırı zorlanabilir kıl, sonra dağıt.** Yerel bir içe aktarma kontrolünden geçemeyen
bir sınır, ağda da yaşayamaz.

---

## 8. Önemli Kavramlar

### Modül ile katman

Katman "bu ne tür kod?" sorusunu yanıtlar. Modül "hangi iş yeteneği bu karara sahip?" sorusunu yanıtlar. İki
soru da önemlidir, ama aynı değildir:

```text
Katman görünümü (Aşama 3)     Modül görünümü (Aşama 4)
-------------------           ---------------------
domain/                       customers/
application/                  catalog/
adapters/                     ordering/
                              notifications/
```

Aşama 4, her modülün **içinde** hâlâ katmanlama kullanır. Dış gruplama artık yeteneğe göredir, çünkü bir
değişikliğin yerel mi ekipler arası mı olduğunu belirleyen şey yetenek sahipliğidir.

### Sözleşme tek genel yüzeydir

Her modül tam olarak bir dosya açar:

```python
# app/modules/customers/contract.py
@dataclass(frozen=True, slots=True)
class CustomerSnapshot:
    id: int
    name: str
    email: str
    phone: str | None
    created_at: datetime
    updated_at: datetime


@runtime_checkable
class Customers(Protocol):
    def create(self, *, name: str, email: str, phone: str | None = None) -> CustomerSnapshot: ...
    def get(self, customer_id: int) -> CustomerSnapshot: ...
    def find(self, customer_id: int) -> CustomerSnapshot | None: ...
    def update(self, customer_id: int, **fields: object) -> CustomerSnapshot: ...
```

İki detay önemlidir:

1. **Anlık görüntüler donmuştur.** Çağıran, döndürülen nesneyi tutarak modül durumunu değiştiremez.
2. **Çağıranın gördüğü tip Protocol'dür.** Somut `CustomerService`, composition kökünün bağladığı ve başka
   kimsenin içe aktarmadığı bir uygulama detayıdır.

AST testi kuralı mekanik olarak zorlar:

```python
for owner, imported in _module_imports(path):
    if owner != module:
        assert imported == f"app.modules.{owner}.contract"
```

### Sözleşmeler neden kendi kendine yeterli?

`ordering/contract.py` yalnızca paylaşılan çekirdeği ve standart kütüphaneyi içe aktarır. `CustomerSnapshot`'ı
yeniden kullanmak için `customers.contract`'ı içe aktarmaz. Neden?

- Sözleşmeler sürümlenen genel yüzeylerdir. Ordering'in sözleşmesi customers'ın sözleşmesini içe aktarırsa,
  müşteri DTO'sundaki bir değişiklik iki genel yüzeye yayılır.
- Kendi kendine yeterli sözleşmeler bağımlılık grafiğini döngüsüz tutar ve çıkarmayı kolaylaştırır.
- Ordering'in **servisi** diğer sözleşmeleri içe aktarır; **genel yüzeyi** aktarmaz.

### Paylaşılan çekirdek, paylaşılan iş değil

`app/shared` yalnızca küçük ve istikrarlı kavramlar içerir:

| Dosya | İçerik | Neden paylaşılan |
|---|---|---|
| `money.py` | `Money`, `Email` | Her modül kesin paraya ve normalize adrese ihtiyaç duyar |
| `errors.py` | `AppError`, `ValidationError`, `NotFoundError`, `ConflictError` | Kenarda tek hata sözlüğü |
| `pagination.py` | `PageResult[T]` | Her sözleşme sayfaları aynı biçimde döndürür |
| `updates.py` | `UNSET` | PATCH semantiği her yerde aynıdır |
| `clock.py` | `Clock` Protocol | Zaman enjekte edilir, servis doğrudan okumaz |
| `health.py` | `HealthProbe` Protocol | Operasyonel kenar konusu |
| `database.py` | `Base`, `UTCDateTime`, `TimestampMixin`, `build_engine` | Tek teknik kurulum, tek veri modeli değil |

Çekirdeğin dürüst bir istisnası vardır: `database.py` SQLAlchemy'i içe aktarır. Bu, iş sözlüğü değil,
paylaşılan bir altyapı temelidir. Yine de modülleri bilmez: modül modellerini çekirdek değil, `app/schema.py`
içe aktarır.

Paylaşılan bir tip "hangi müşteri?" veya "hangi sipariş?" diye sormaya başlarsa, yeri bir modüldür.

### Modül başına mantıksal veritabanı

Her modül kendi tablolarına sahiptir. Sahiplik adında görünür:

| Modül | Tablolar |
|---|---|
| `customers` | `customers_accounts` |
| `catalog` | `catalog_products` |
| `ordering` | `ordering_carts`, `ordering_cart_items`, `ordering_orders`, `ordering_order_items`, `ordering_payments` |
| `notifications` | `notifications_entries` |

Önek kozmetik değildir. Sahipliği sorgu kaydında, göçte, yedekleme planında ve mimari testte okunabilir
kılar. Sahibi olmayan tablo, kimsenin bakımını yapmadığı tablodur.

### Modüller arası yabancı anahtar yerine düz kimlikler

Ordering içinde yabancı anahtarlar gerçektir:

```python
class OrderItemModel(TimestampMixin, Base):
    __tablename__ = "ordering_order_items"
    order_id: Mapped[int] = mapped_column(
        ForeignKey("ordering_orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(nullable=False)  # bu kimlik catalog'a aittir
```

`order_id` bir ordering satırına işaret eder, bu yüzden veritabanı onu zorlayabilir. `product_id` catalog'a
işaret eder, bu yüzden düz bir tam sayıdır. Ödün açıktır:

- **Kazanç:** catalog, bir kısıtı düşürmeden veya şema paylaşmadan çıkarılabilir.
- **Kayıp:** veritabanı modüller arası referans bütünlüğünü garanti edemez; uygulama etmelidir.

Daha sonra tanıtılacak saga'lar ve telafi edici işlemler, dağıtık sistemlerin "kayıp" tarafını yönetme
biçimidir.

### Tek istek, tek oturum, tek işlem

Composition kökü her istek için yeni bir kapsam oluşturur:

```python
@dataclass(slots=True)
class AppScope:
    session: Session
    customers: Customers
    catalog: Catalog
    notifications: Notifications
    ordering: Ordering

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()
```

`get_scope` tek commit noktasıdır:

```python
def get_scope(application: Application = Depends(get_application)) -> Iterator[AppScope]:
    scope = application.scope()
    try:
        yield scope
        scope.commit()
    except Exception:
        scope.rollback()
        raise
    finally:
        scope.close()
```

Bu neden önemli: ödeme akışı **üç farklı modüle ait üç veya dört tabloya** yazar. Her modül bağımsız commit
etseydi, sipariş eklendikten sonra bildirim eklenmeden önce bir hata tutarsız durum bırakırdı. Tek işlem
yerel iş akışını atomik kılar; bu bir monolitin gerçek avantajıdır.

Modül servisleri asla `commit()` çağırmaz. Mimari test bunu reddeder:

```python
if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "commit":
    raise AssertionError("module services must leave the transaction to the edge")
```

### Servis, domain, depo: neye kim karar verir?

| Soru | Yanıtlayan |
|---|---|
| Ad yeterince uzun mu? Fiyat pozitif mi? | Domain varlığı/değer nesnesi |
| Bu müşteri var mı? Hangi modülü çağırmalıyım? | Modül servisi |
| Bu satırı nasıl yükler ve kaydederim? | Depo |
| Bu istek commit mi etmeli, geri mi alınmalı? | HTTP kenarı (`get_scope`) |
| Bu hata hangi HTTP durumuna dönüşür? | API hata işleyicileri |

Ordering servisi orkestre eder, ama domain kurallarını yeniden uygulamaz. İptalin yasal olup olmadığına
`Order.cancel()` karar verir; servis yan etkileri (stok, iade, bildirim) yönetir.

### Sözleşme üzerinden atomik stok rezervasyonu

Katalog sözleşmesi bir tabloyu değil, niyeti açığa vuran bir metodu sunar:

```python
def reserve_stock(self, product_id: int, quantity: int) -> bool:
    statement = (
        update(ProductModel)
        .where(
            ProductModel.id == product_id,
            ProductModel.is_active.is_(True),
            ProductModel.stock_quantity >= quantity,
        )
        .values(stock_quantity=ProductModel.stock_quantity - quantity)
    )
    return self.session.execute(statement).rowcount == 1
```

Oku-sonra-yaz bir yarıştır. `WHERE` yan tümcesi kararı veritabanına bırakır ve `False`, çağırana başkasının
kazandığını söyler. Ordering servisi sonra bir çakışma fırlatır ve istek işlemi yazdığı her şeyi geri alır.

### Karşılaştır-ve-değiştir durum geçişleri

İptal ve karşılama güncellemeleri durum için aynı fikri kullanır:

```python
statement = (
    update(OrderModel)
    .where(OrderModel.id == order_id, OrderModel.status == expected)
    .values(status=target)
)
return self.session.execute(statement).rowcount == 1
```

Başka bir istek durumu önce değiştirdiyse `rowcount` sıfırdır ve servis çakışma döndürür. Domain kuralı ve
eşzamanlılık koruması ayrıdır: varlık "bu geçişe izin var" der, depo "ve şu anda hâlâ geçerli" der.

### Reddedilen ödeme bir istisna değil, değerdir

Ödeme akışı `declined=True` olan bir `CheckoutResult` döndürür. İstisna fırlatmaz:

```python
if not result.success:
    payment.mark_failed(reason, now)
    order.mark_payment_failed(now)
    for line in lines:
        self.catalog.release_stock(line.product_id, line.quantity)
    self.orders.save(order)
    self.payments.save(payment)
    return CheckoutResult(order=self._order_snapshot(order), declined=True, reason=reason)
```

Neden? Başarısız sipariş ve ödeme kaydı **yararlı geçmiştir** ve commit edilmelidir. Servis istisna
fırlatsaydı, `get_scope` `PAYMENT_FAILED` kaydını geri alırdı. HTTP router döndürülen değeri
`402 Payment Required`'a çevirir. Bu, Aşama 1–3'ten bilinçli bir farktır; orada hata fırlatılıyor ve adaptör
eşliyordu. Aşama 4'ün işlem sınırı, değer tabanlı sürümü daha basit ve daha güvenli kılar.

### Bildirimler kendi kendine yeterli mesaj kabul eder

Ordering şu DTO'yu gönderir:

```python
@dataclass(frozen=True, slots=True)
class OrderEmail:
    kind: NotificationType
    customer_id: int
    customer_name: str
    recipient: str
    order_id: int
    amount_cents: int
```

Notifications modülü `ordering.contract` veya `customers.contract` içe aktarmaz. İhtiyaç duyduğu her şeyi
değer olarak alır. Bu, modülü bağımsız tutar ve gelecekteki olay yükünü apaçık kılar: DTO zaten bir mesaj
biçimindedir.

**Listeleme** tarafı bir ek kontrol gerektirir. Notifications modülü müşterinin var olup olmadığını bilmez;
bu yüzden HTTP kenarı sayfa istemeden önce doğrular:

```python
scope.customers.get(customer_id)
result = scope.notifications.list_for_customer(customer_id, limit=limit, offset=offset)
```

Bu küçük ve açık bir kenar sorumluluğudur. Notifications'ı customers'a bağlamadan önceki aşamalarla aynı
`404` davranışını korur.

### `UNSET` Pydantic'ten modüle yolculuk eder

PATCH üç duruma ihtiyaç duyar: alan yok, alan null, alan değerli. Pydantic'in `model_fields_set` özelliği ilk
ayrımı bilir; çekirdeğin `UNSET` değeri bunu modüle taşır:

```python
scope.customers.update(
    customer_id,
    name=payload.name if "name" in payload.model_fields_set else UNSET,
    email=str(payload.email) if "email" in payload.model_fields_set else UNSET,
    phone=payload.phone if "phone" in payload.model_fields_set else UNSET,
)
```

Hiçbir modül Pydantic içe aktarmaz ve hiçbir servis `None` değerinin "temizle" mi "değiştirme" mi olduğunu
tahmin etmek zorunda kalmaz.

### Sınır testleri mimarinin parçasıdır

Zorlama olmayan modüler monolit, klasörleri olan tek bir çekirdeğe dönüşür. Bu aşama şunları test eder:

| Kural | Test |
|---|---|
| Modüller arası içe aktarımlar `contract` üzerinden | `test_module_cross_imports_only_the_contract` |
| Sözleşmeler başka sözleşmeleri içe aktarmaz | `test_contracts_do_not_depend_on_other_module_contracts` |
| Modül grafiği döngüsüz | `test_module_dependency_graph_is_acyclic` |
| API yalnızca sözleşmeleri içe aktarır | `test_api_edge_imports_only_module_contracts` |
| Paylaşılan çekirdek modülleri bilmez | `test_shared_kernel_does_not_know_about_modules_or_outer_layers` |
| Domain ve sözleşmeler framework'süz | `test_domain_contract_rules_and_ports_are_framework_free` |
| Yalnızca composition kökü commit eder | `test_only_the_composition_root_commits` |
| Her modül tek oturumu paylaşır | `test_every_module_shares_the_request_session` |
| Tablolar sahibine göre önekli | `test_every_table_is_prefixed_with_its_owner` |
| Modüller arası yabancı anahtar yok | `test_no_foreign_key_crosses_a_module_boundary` |

Bu testler tasarımın iyi olduğunu kanıtlayamaz. Bu README'deki okların koddaki oklarla hâlâ eşleştiğini
kanıtlar.

### Bu aşamada WHY / WHAT / HOW / WHEN

| Soru | Yanıt |
|---|---|
| **WHY** | Dağıtım hataları pahalılaşmadan özellik sahipliğini açık kılmak için. |
| **WHAT** | Dört modül, dört sözleşme, küçük bir paylaşılan çekirdek, modüle ait tablolar, tek istek işlemi. |
| **HOW** | Yalnızca sözleşme içe aktarımı, donmuş anlık görüntüler, özel iç yapı, düz modüller arası kimlikler, `get_scope`, AST + metadata korumaları. |
| **WHEN** | Tek dağıtılabilir birim hâlâ doğru operasyonel seçimken kod tabanının net sahipliğe ve servislere inandırıcı bir yola ihtiyacı olduğunda. |

---

## 9. Bir İstek Uygulamadan Nasıl Geçer?

### İstek hattı

```mermaid
flowchart LR
    REQ["HTTP isteği"] --> VAL["FastAPI doğrulaması<br/>Pydantic şemaları"]
    VAL --> DEP["get_scope<br/>oturum + tüm modül servisleri"]
    DEP --> ROUTER["router<br/>yalnızca sözleşme"]
    ROUTER --> SERVICE["modül servisi"]
    SERVICE --> DOMAIN["modül domaini<br/>kurallar"]
    SERVICE --> REPO["modül deposu<br/>SQL ve flush"]
    REPO --> DB[("SQLite")]
    DEP --> COMMIT["başarıda commit"]
    DEP --> ROLLBACK["istisnada rollback"]
```

Önemli detay, bağımlılığın tüm kapsamı router çalışmadan **önce** oluşturmasıdır. Bir router yanlışlıkla
başka bir modül için farklı oturum kullanamaz.

### Ödeme akışı: `POST /api/v1/customers/1/orders`

```mermaid
sequenceDiagram
    autonumber
    participant Client as İstemci
    participant Router as Orders router
    participant Scope as get_scope
    participant Ordering as OrderingService
    participant Customers as Customers sözleşmesi
    participant Catalog as Catalog sözleşmesi
    participant Mail as Notifications sözleşmesi
    participant DB as SQLAlchemy oturumu

    Client->>Router: POST /customers/1/orders
    Router->>Scope: istek kapsamı oluştur
    Scope->>Ordering: checkout(customer_id, kart)
    Ordering->>Customers: get(customer_id)
    Customers->>DB: SELECT customers_accounts
    Ordering->>DB: INSERT ordering_orders (PENDING)
    loop her sepet satırı
        Ordering->>Catalog: reserve_stock(product_id, quantity)
        Catalog->>DB: UPDATE catalog_products WHERE stock >= quantity
    end
    Ordering->>Ordering: gateway.charge(...)
    alt ödeme onaylandı
        Ordering->>DB: INSERT ordering_payments (SUCCESS)
        Ordering->>DB: UPDATE ordering_orders (CONFIRMED)
        Ordering->>DB: ordering_cart_items temizle
        Ordering->>Mail: send_order_created(OrderEmail)
        Mail->>DB: INSERT notifications_entries
        Scope->>DB: COMMIT
        Router-->>Client: 201 CONFIRMED
    else ödeme reddedildi
        Ordering->>DB: payment FAILED + order PAYMENT_FAILED
        Ordering->>Catalog: release_stock(...)
        Scope->>DB: COMMIT
        Router-->>Client: 402 payment_declined
    end
```

Dışarıdan içeriye okuyun:

1. FastAPI gövdeyi doğrular ve `AppScope` oluşturur.
2. Router `scope.ordering.checkout(...)` çağırır. Catalog, customers veya notifications'ın var olduğunu
   bilmez.
3. `OrderingService` müşteriyi sözleşme üzerinden okur, katalog anlık görüntülerinden donmuş sipariş satırları
   oluşturur, siparişi ekler ve stoğu satır satır rezerve eder.
4. Geçit çağrılır. Simüle edilmiştir, ama kod gerçek bir çağrının olacağı yerde yazılmıştır.
5. Onayda ödeme ve sipariş güncellenir, sepet temizlenir ve notifications modülü mesajı kaydeder. Hepsi aynı
   oturumdadır.
6. `get_scope` bir kez commit eder. Herhangi bir istisnada bir kez geri alır.

### Bir okuma isteği: `GET /api/v1/customers/1/cart`

1. `get_scope` bir oturum ve tüm modül servislerini oluşturur.
2. `scope.ordering.get_cart(1)` müşteriyi customers sözleşmesi üzerinden okur.
3. Sepet yoksa ordering onu tembel oluşturur. Müşteri oluşturma yalnızca customers'ın konusu kalır.
4. Sepet satırı yalnızca ürün kimliklerini ve miktarları saklar. Servis her satırı
   `catalog.find_product()` ile zenginleştirir.
5. Bir ürün kaybolduysa satır yine `(unavailable product)` ve sıfır fiyatla görünür.
6. Yanıt şeması `CartSnapshot`'ı JSON'a eşler. Hiçbir domain nesnesi doğrudan serileştirilmez.

### Bildirimleri listeleme

1. Kenar önce `scope.customers.get(customer_id)` çağırır; böylece bilinmeyen müşteri yine `404` döner.
2. Sonra `scope.notifications.list_for_customer(...)` çağırır.
3. Notifications en yeniden eskiye sıralı donmuş anlık görüntü sayfası döndürür.
4. Notifications modülü customers veya orders tablolarına asla bakmaz.

### Bu aşamanın önlediği anti-desen

```python
# BUNU YAPMAYIN: HTTP kenarı üç modülü doğrudan orkestre ediyor.
# Ödeme akışındaki bir kural değişikliği artık router'ın da düzenlenmesini gerektiriyor.
customer = scope.customers.get(customer_id)
cart = scope.ordering.get_cart(customer_id)
for item in cart.items:
    scope.catalog.reserve_stock(item.product_id, item.quantity)
scope.notifications.send_order_created(...)
```

Ödeme akışı HTTP detayı değil, bir iş akışıdır. Router olmadan test edilebilen ve gelecekteki bir worker
tarafından yeniden kullanılabilen ordering servisine aittir. Kenar çevirmeli, orkestre etmemelidir.

---

## 10. Adım Adım İş Akışı

### Uygulama başlangıcı

1. `create_app()` ayarları `get_settings()` ile okur.
2. `Application` verilmediyse `build_application(settings)` çağırır.
3. `build_application()` engine'i, oturum fabrikasını, saati, ödeme geçidini, sağlık yoklayıcısını ve iki
   çağrılabilir nesneyi oluşturur: `initialize` ve `drop`.
4. `create_app()` `Application`'ı `app.state.application` üzerine koyar ve hata işleyicilerini kaydeder.
5. Router'lar `/api/v1` altına bağlanır; `/health` sürüm önekinin dışında kalır.
6. FastAPI lifespan'i, test devre dışı bırakmadıysa `core.initialize()` çağırır.
7. `initialize()`, `create_schema(engine)`'dir: her modülün modellerini içe aktarır ve
   `Base.metadata.create_all()` çalıştırır.
8. Bir router asla servis, depo veya model almaz. Öznitelikleri modül sözleşmeleri olarak tiplenmiş bir
   `AppScope` alır.

Başlangıç yolunda **`app/schema.py` ve `app/composition.py` dışında modül bilgisi yoktur**. Paylaşılan
çekirdek, SQLAlchemy'nin bunları kaydetmesi gerektiği için iş modülleriyle kirletilmez.

### HTTP üzerinden mutlu yol ödeme akışı

1. FastAPI `OrderCreate`'i doğrular; geçersiz kart numarası veya eksik kart sahibi iş koduna ulaşmaz.
2. `get_scope()` bir oturum oluşturur ve dört modül servisini ona bağlar.
3. Orders router'ı `scope.ordering.checkout(customer_id, card_number=..., card_holder=...)` çağırır.
4. `OrderingService` müşteriyi customers sözleşmesi üzerinden okur. Bilinmeyen müşteri `NotFoundError`
   fırlatır.
5. Sepeti kendi deposu üzerinden yükler. Eksik veya boş sepet `reason = empty_cart` ile `ConflictError`
   fırlatır.
6. `_checkout_lines()` her ürünü `catalog.find_product()` üzerinden okur, pasif veya yetersiz stoklu ürünleri
   reddeder ve donmuş ad ve fiyatlarla `OrderLineInput` değerleri oluşturur.
7. `Order.create()` toplamı `Money` ile hesaplar ve siparişi `PENDING` olarak ekler.
8. Her satır `catalog.reserve_stock(product_id, quantity)` ile rezerve edilir. Katalog deposu koşullu bir
   `UPDATE` çalıştırır; kaybedilen yarış `insufficient_stock` fırlatır ve istek işlemi geri alınır.
9. `PENDING` bir ödeme oluşturulur, siparişe bağlanır ve geçit toplamı tahsil eder.
10. Onayda: ödeme `SUCCESS`, sipariş `CONFIRMED` olur, sepet temizlenir ve notifications sözleşmesi üzerinden
    `ORDER_CREATED` bir `OrderEmail` gönderilir.
11. Notifications modülü konu ve gövdeyi oluşturur ve `notifications_entries` ekler.
12. `get_scope()` **bir kez** commit eder. Sipariş, stoklar, ödeme, sepet ve bildirim birlikte kalıcı olur.
13. Router döndürülen `OrderSnapshot`'ı `OrderRead`'e eşler ve `201` döndürür.

### Reddedilen ödeme

1. Stok zaten rezerve edilmiştir, bu yüzden serbest bırakılmalıdır.
2. Geçit `PaymentResult(success=False, failure_reason="card_declined")` döndürür.
3. Servis ödemeyi `FAILED`, siparişi `PAYMENT_FAILED` olarak işaretler.
4. Her satır için `catalog.release_stock()` çağırır.
5. Siparişi ve ödemeyi kaydeder ve `CheckoutResult(declined=True, reason=...)` döndürür.
6. `get_scope()` istisna görmez, bu yüzden commit eder. Başarısız sipariş saklanmaya değer geçmiştir.
7. Router döndürülen değeri `order_id` ve `reason` ile `402 payment_declined`'a çevirir.
8. Sepet müşterinin başka kartla yeniden denemesi için bilinçli olarak korunur.

Bu, Aşama 4'ün Aşama 1–3'ten bilinçli olarak ayrıldığı tek yerdir. Önceki aşamalar
`PaymentDeclinedError` fırlatıyordu; burada ret bir değerdir çünkü başarısız kayıt **commit edilmelidir**.
Fırlatmak `get_scope`'un geri almasını tetikler ve kanıtı silerdi.

### İptal

1. Sipariş, satırları ve ödemesiyle yüklenir.
2. `order.cancel(now)` durum makinesini doğrular ve `CANCELLED` ile `cancelled_at` ayarlar.
3. Bildirimin alıcısı ve adı olsun diye müşteri customers sözleşmesi üzerinden okunur.
4. `orders.try_transition(expected=CONFIRMED, target=CANCELLED)` karşılaştır-ve-değiştir yapar. Eşzamanlı
   iptal kaybeder ve `409 concurrent_update` alır.
5. Her satır için stok katalog sözleşmesi üzerinden geri verilir.
6. Başarılı ödeme geçit üzerinden iade edilir ve `REFUNDED` işaretlenir.
7. Notifications modülü `ORDER_CANCELLED` bir `OrderEmail` kaydeder.
8. `get_scope()` durum değişikliğini, stoğu, iadeyi ve bildirimi birlikte commit eder.

### Karşılama durumu

1. Mevcut sipariş yüklenir; bilinmeyen kimlik `404` döndürür.
2. `order.transition_to(target)` `CONFIRMED → SHIPPED → DELIVERED` geçişini doğrular.
3. Beklenen durum geçişten **önce** yakalanır ve karşılaştır-ve-değiştir `UPDATE`'inde kullanılır.
4. Geçersiz geçiş `BusinessRuleViolation` fırlatır ve `409 invalid_transition` olarak eşlenir.
5. `PATCH /orders/{id}/status` asla iptal edemez: iptalin envanter ve finansal yan etkileri vardır, bu yüzden
   ayrı bir işlem olarak kalır.

### Sepeti okuma

1. Ordering servisi müşterinin var olup olmadığını customers sözleşmesine sorar.
2. Sepeti kendi deposu üzerinden yükler. Yoksa tembel oluşturur.
3. Sepet satırları yalnızca `product_id` ve `quantity` içerir; adlar ve fiyatlar anlık görüntü oluşturulurken
   `catalog.find_product()` üzerinden okunur.
4. Kaybolmuş bir ürün okumayı bozmak yerine `(unavailable product)` ve sıfır fiyatla görünür.
5. `CartSnapshot` kenarda Pydantic'e eşlenir; hiçbir ORM nesnesi serileştirilmez.

Tembel sepet oluşturma bilinçli bir sahiplik seçimidir: müşteri oluşturma yalnızca customers'ın konusu kalır
ve sepet yaşam döngüsü ordering modülüne aittir.

### Bildirimleri listeleme

1. Router önce `scope.customers.get(customer_id)` çağırır; böylece bilinmeyen müşteri yine `404` döner.
2. Sonra `scope.notifications.list_for_customer(...)` çağırır.
3. Notifications en yeniden eskiye donmuş anlık görüntü sayfası döndürür.
4. Notifications modülü customers veya orders tablolarını asla okumaz. Varlık kontrolü HTTP kenarında yaşar;
   yanıt biçimi için iki sözleşmeyi birleştirmesine izin verilen tek yer orasıdır.

### Müşteri oluşturma ve güncelleme

1. Router, eksik PATCH alanları için `model_fields_set` değerini `UNSET`'e eşler.
2. Customers servisi e-postayı paylaşılan `Email` değer nesnesiyle normalize eder.
3. Benzersiz e-postayı önceden kontrol eder ve `409 email_already_exists` döndürür.
4. Depo `flush()` çağırır, böylece üretilen kimlik kullanılabilir; asla commit etmez.
5. İstek başarılıysa `get_scope()` commit eder.

### Ürün veya stoğunu güncelleme

1. İstek katalog servisine sözleşmesi üzerinden ulaşır.
2. Ürün varlığı pozitif parayı, negatif olmayan stoğu ve boş olmayan adı doğrular.
3. Depo flush eder ve bir `ProductSnapshot` döndürür.
4. Aşama koşullu stok ifadeleri kullandığı için eşzamanlı bir stok yenileme `stock_quantity >= 0` değişmezini
   bozamaz.

---

## 11. Önemli Kod Dosyalarının Açıklaması

### `app/modules/customers/contract.py`

Her modül için şablondur. Yalnızca bir Protocol ve donmuş anlık görüntüler içerir:

```python
@dataclass(frozen=True, slots=True)
class CustomerSnapshot:
    id: int
    name: str
    email: str
    phone: str | None
    created_at: datetime
    updated_at: datetime


@runtime_checkable
class Customers(Protocol):
    def create(self, *, name: str, email: str, phone: str | None = None) -> CustomerSnapshot: ...
    def get(self, customer_id: int) -> CustomerSnapshot: ...
    def find(self, customer_id: int) -> CustomerSnapshot | None: ...
    def update(self, customer_id: int, **fields: object) -> CustomerSnapshot: ...
```

İki detay önemlidir:

1. **Anlık görüntüler donmuştur.** Çağıran, döndürülen nesneyi tutarak modül durumunu değiştiremez.
2. **Protocol çağıranın tipidir.** Somut `CustomerService`, yalnızca composition kökünün içe aktardığı bir
   uygulama detayıdır.

`find`/`get` çifti küçük ama yararlı bir ayrımdır: yokluğa tolerans gösteren iç iş akışları `find` kullanır,
genel HTTP okumaları `get` kullanır ve standart `404` alır. Hiçbiri ORM satırı sızdırmaz.

### `app/modules/catalog/repository.py`

Katalog deposu, monolitte yanlış yapılması kolay iki doğruluğa sahiptir:

```python
def reserve_stock(self, product_id: int, quantity: int) -> bool:
    statement = (
        update(ProductModel)
        .where(
            ProductModel.id == product_id,
            ProductModel.is_active.is_(True),
            ProductModel.stock_quantity >= quantity,
        )
        .values(stock_quantity=ProductModel.stock_quantity - quantity)
        .execution_options(synchronize_session="fetch")
    )
    result = self.session.execute(statement)
    return result.rowcount == 1
```

Oku-sonra-yaz bir yarıştır. `WHERE` yan tümcesi kararı veritabanına bırakır ve `False`, ordering servisine
başkasının kazandığını söyler. `release_stock()` aynı koşullu güncelleme tarzını ters yönde kullanır. Depo
yalnızca flush ettiği için rezervasyon çağıranın işlemine katılır ve sonraki bir satır başarısız olursa geri
alınır.

### `app/modules/ordering/service.py`

Birden fazla modülü koordine eden tek servis. Kurucusu bağımlılıkları açık kılar:

```python
class OrderingService(Ordering):
    def __init__(
        self,
        *,
        carts: CartRepository,
        orders: OrderRepository,
        payments: PaymentRepository,
        customers: Customers,
        catalog: Catalog,
        notifications: Notifications,
        gateway: PaymentGateway,
        clock: Clock,
    ) -> None: ...
```

Tip açıklamalarını mimari olarak okuyun: sepet, sipariş ve ödeme depoları kendisine aittir; müşteri, katalog
ve bildirim tipleri **sözleşmelerdir**, asla servis, depo veya model değildir. Ödeme akışı Bölüm 9'da
belgelenmiştir. Yapısal olarak önemli özellik, iş akışının serviste olmasıdır; böylece gelecekteki bir arka
plan worker'ı HTTP isteği olmadan onu çağırabilir.

### `app/composition.py`

Composition kökü ve tüm somut sınıfları birlikte bilen tek yer:

```python
@dataclass(slots=True)
class AppScope:
    session: Session
    customers: Customers
    catalog: Catalog
    notifications: Notifications
    ordering: Ordering

    def commit(self) -> None:
        self.session.commit()
```

`Application.scope()` bir oturum oluşturur, üzerinde dört servis kurar ve bunları sözleşme olarak tiplenmiş
şekilde döndürür. `build_application()` isteğe bağlı engine, oturum fabrikası, geçit, saat ve sağlık
yoklayıcısı kabul eder; böylece testler üretim kodu altyapı açığa çıkarmadan bellek içi SQLite ve
deterministik fake'ler kullanabilir.

`initialize` ve `drop`, metot değil çağrılabilir nesnelerdir; böylece composition kökü FastAPI içe aktarmak
zorunda kalmaz ve paylaşılan çekirdek modülleri bilmez.

### `app/api/dependencies.py`

Dokuz satırdaki işlem sınırı:

```python
def get_scope(application: Application = Depends(get_application)) -> Iterator[AppScope]:
    scope = application.scope()
    try:
        yield scope
        scope.commit()
    except Exception:
        scope.rollback()
        raise
    finally:
        scope.close()
```

Bu, uygulamadaki **tek** commit'tir. Modüler monolitin merkezi vaadini gerçek kılar: bir istekte birkaç modül
yazar ve herhangi bir yerdeki hata hepsini geri alır. Aynı zamanda Aşama 6'da modüller kendi işlemlerini
aldığında ve tutarlılık nihai hâle geldiğinde kaybolacak dikiştir.

### `app/api/routers/orders.py`

Router HTTP ile tek sözleşme arasında çeviri yapar:

```python
def create_order(customer_id: int, payload: OrderCreate, scope: AppScope = Depends(get_scope)):
    result = scope.ordering.checkout(
        customer_id,
        card_number=payload.payment.card_number,
        card_holder=payload.payment.card_holder,
    )
    if result.declined:
        body = ErrorResponse(
            error=ErrorBody(
                code="payment_declined",
                message="Payment was declined",
                details={"order_id": result.order.id, "reason": result.reason},
            )
        )
        return JSONResponse(status_code=402, content=body.model_dump(mode="json"))
    return OrderRead.from_snapshot(result.order)
```

Diğer tüm rotalar aynı biçimdedir: doğrula, tam olarak bir sözleşme metodunu çağır, anlık görüntüyü yanıt
modeline eşle. `OrderRead.from_snapshot()` bilinçli olarak açıktır; bir domain nesnesinde
`from_attributes` kullanmak, iç alan değiştiğinde genel API'yi sessizce değiştirirdi.

`JSONResponse` döndürmek `response_model` doğrulamasını atlar; burada tam olarak gereken budur: işlem
başarısız siparişi yine commit eder, istemci ise belgelenmiş hata zarfını alır.

### `app/modules/notifications/contract.py`

Notifications modülü, çağıran daha fazlasını bilse bile bir sözleşmenin bağımlılıksız olabileceğini kanıtlar:

```python
@dataclass(frozen=True, slots=True)
class OrderEmail:
    kind: NotificationType
    customer_id: int
    customer_name: str
    recipient: str
    order_id: int
    amount_cents: int
```

Modül `customers.contract` veya `ordering.contract` içe aktarmaz. İhtiyaç duyduğu her şey değer olarak gelir;
bu, modül grafiğini döngüsüz tutar ve yükü gelecekteki bir olaya benzetir. HTTP kenarı listeleme için
müşteri varlık kontrolünü yapar çünkü bu bir yanıt biçimi konusudur, e-posta konusu değildir.

### `app/schema.py`

Büyük bir mimari görevi olan küçük bir dosya: SQLAlchemy `Base.metadata.create_all()` öncesinde her modelin
içe aktarılmasını ister, ama `app/shared/database.py` iş modüllerini içe aktarmamalıdır. `schema.py` montaj
noktasıdır:

```python
def register_models() -> None:
    from app.modules.catalog import models as _catalog  # noqa: F401
    from app.modules.customers import models as _customers  # noqa: F401
    from app.modules.notifications import models as _notifications  # noqa: F401
    from app.modules.ordering import models as _ordering  # noqa: F401
```

Bu tören değildir. "Çekirdek modülleri bilmez" ile "çekirdek şimdilik onları içe aktarmıyor" arasındaki
farktır.

### `app/api/errors.py`

Her iki sözlüğü bilen tek dosya. Modüller `NotFoundError`, `ConflictError`, `BusinessRuleViolation` veya
`ValidationError` fırlatır; işleyiciler bunları `404`, `409`, `409` ve `422`'ye eşler. `IntegrityError`
işleyicisi bir kısıt yarışını SQL sızdırmadan `409 constraint_violation`'a çevirir. HTTP durum kodları bir
modülün içinde asla görünmez.

### `tests/test_architecture.py`

README'nin iddialarını çalıştırılabilir kontrollere çevirir: yalnızca sözleşme içe aktarımı, kendi kendine
yeterli sözleşmeler, döngüsüz modül grafiği, yalnızca sözleşme kullanan API kenarı, modülsüz paylaşılan
çekirdek, framework'süz domain ve sözleşmeler, modüllerde `commit()` yokluğu, tek paylaşılan oturum, önekli
tablolar, modüller arası yabancı anahtar yokluğu ve alt tabloların yalnızca ordering içinde olması.

### `tests/conftest.py`

Test kablolaması üretimle aynı composition köküdür, farklı adaptörlerle:

```python
application = build_application(
    get_settings(),
    engine=engine,
    session_factory=session_factory,
    gateway=fake_gateway,
    clock=clock,
)
```

`scope` fixture'ı modül testleri için isteğe benzer bir kapsam oluşturur. `client` fixture'ı aynı uygulamayı
`init_database_on_startup=False` ile FastAPI içine sarar; böylece testler `ecommerce.db` dosyasına asla
dokunmaz.

### İlk nereye bakmalı

1. `app/modules/customers/contract.py` — her modülün izlediği biçim.
2. `app/modules/ordering/service.py` — tek modüller arası iş akışı.
3. `app/composition.py` — tek oturum, dört modül.
4. `app/api/dependencies.py` — tek commit noktası.
5. `tests/test_architecture.py` — klasörleri dürüst tutan kurallar.
6. `app/modules/catalog/repository.py` — dağıtık kilit olmadan atomik stok.

---

## 12. Veritabanı Tasarımı

Şema **mantıksal olarak bölünmüş ama fiziksel olarak paylaşılmıştır**. Tek SQLite dosyası vardır, ama her
tablonun bir sahip modülü vardır ve sahiplik tablo adında görünür.

### ER diyagramı

```mermaid
erDiagram
    CUSTOMERS_ACCOUNTS ||..o| ORDERING_CARTS : "düz customer_id"
    CUSTOMERS_ACCOUNTS ||..o{ ORDERING_ORDERS : "düz customer_id"
    CUSTOMERS_ACCOUNTS ||..o{ NOTIFICATIONS_ENTRIES : "düz customer_id"

    CATALOG_PRODUCTS ||..o{ ORDERING_CART_ITEMS : "düz product_id"
    CATALOG_PRODUCTS ||..o{ ORDERING_ORDER_ITEMS : "düz product_id"

    ORDERING_CARTS ||--o{ ORDERING_CART_ITEMS : "FK cart_id"
    ORDERING_ORDERS ||--o{ ORDERING_ORDER_ITEMS : "FK order_id"
    ORDERING_ORDERS ||--o| ORDERING_PAYMENTS : "FK order_id"
    ORDERING_ORDERS ||..o{ NOTIFICATIONS_ENTRIES : "düz order_id"

    CUSTOMERS_ACCOUNTS {
        int id PK
        string name
        string email UK
        string phone
        datetime created_at
        datetime updated_at
    }

    CATALOG_PRODUCTS {
        int id PK
        string name
        text description
        int price_cents
        int stock_quantity
        bool is_active
        datetime created_at
        datetime updated_at
    }

    ORDERING_CARTS {
        int id PK
        int customer_id "düz referans"
        datetime created_at
        datetime updated_at
    }

    ORDERING_CART_ITEMS {
        int id PK
        int cart_id FK
        int product_id "düz referans"
        int quantity
        datetime created_at
        datetime updated_at
    }

    ORDERING_ORDERS {
        int id PK
        int customer_id "düz referans"
        string status
        int total_cents
        datetime cancelled_at
        datetime created_at
        datetime updated_at
    }

    ORDERING_ORDER_ITEMS {
        int id PK
        int order_id FK
        int product_id "düz referans"
        string product_name
        int unit_price_cents
        int quantity
        int line_total_cents
        datetime created_at
        datetime updated_at
    }

    ORDERING_PAYMENTS {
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

    NOTIFICATIONS_ENTRIES {
        int id PK
        int customer_id "düz referans"
        int order_id "düz referans"
        string type
        string channel
        string recipient
        string subject
        text body
        string status
        datetime created_at
        datetime updated_at
    }
```

Düz çizgiler gerçek yabancı anahtarlardır ve her zaman tek modülün içinde kalır. Noktalı çizgiler değerle
yapılan referanslardır: kimlik saklanır, ama veritabanı onu zorlayamaz. Bu, çıkarma ödününün görsel
hâlidir.

### Tablolar ve sahipler

| Modül | Tablo | Önemli kısıtlar |
|---|---|---|
| `customers` | `customers_accounts` | `email` benzersiz ve indeksli; `Email` tarafından küçük harfle saklanır |
| `catalog` | `catalog_products` | `price_cents > 0`; `stock_quantity >= 0`; ad indeksli |
| `ordering` | `ordering_carts` | `customer_id` benzersiz: müşteri başına bir sepet |
| | `ordering_cart_items` | `(cart_id, product_id)` benzersiz; `quantity > 0`; sepete FK |
| | `ordering_orders` | `total_cents >= 0`; `(customer_id, created_at)` indeksi |
| | `ordering_order_items` | `unit_price_cents > 0`; `quantity > 0`; siparişe FK |
| | `ordering_payments` | `amount_cents > 0`; siparişe FK; sipariş başına bir ödeme |
| `notifications` | `notifications_entries` | `customer_id` indeksli; `order_id` nullable; modüller arası FK yok |

Mimari test hepsini doğrular:

```python
for model in tables:
    assert model.__tablename__.startswith(prefix)
```

### Şema yerine neden önek?

SQLite'ta PostgreSQL'in `CREATE SCHEMA` komutu gibi davranan modül başına şema yoktur. Önekler aynı inceleme
yararını sıfır altyapıyla verir: bir sorgu kaydı satırı, göç adı veya yedekleme betiği hangi modülün veriye
sahip olduğunu hemen söyler. PostgreSQL'de aynı sahiplik modül başına bir şema olarak ifade edilebilirdi ve
kodun biçimi değişmezdi.

### Modüller arası referanslar neden düz tam sayı?

`ordering_orders.customer_id` ve `ordering_order_items.product_id` başka modüllerdeki satırları tanımlar,
ama yabancı anahtar değildir. Sonuçlar bilinçlidir:

- **Kazanç:** catalog ve customers, bir kısıt düşürmeden veya göç geçmişi paylaşmadan çıkarılabilir.
- **Kayıp:** veritabanı sarkan bir referansı durdurmaz. Uygulama yazmadan önce doğrular ve gelecekteki
  dağıtık sürüm nihai tutarlılık kontrollerine ihtiyaç duyar.

Modül içinde yabancı anahtarlar hâlâ gerçektir ve çocuğun ebeveynden uzun yaşayamayacağı yerde cascade
eder:

```python
class OrderItemModel(TimestampMixin, Base):
    __tablename__ = "ordering_order_items"
    order_id: Mapped[int] = mapped_column(
        ForeignKey("ordering_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(nullable=False)  # bu kimlik catalog'a aittir
```

`test_no_foreign_key_crosses_a_module_boundary` ayrımı iki yönde de zorlar.

### Sepet neden yalnızca ürün referansı saklar?

Sepet niyettir, fiyat teklifi değildir. `ordering_cart_items` içinde `product_name` veya `price_cents`
saklamak katalog gerçeklerini çoğaltır ve bayatlar. Servis okuma anında sözleşme üzerinden birleştirir ve
toplamı güncel fiyatlardan hesaplar. Maliyet satır başına ek bir sözleşme çağrısıdır; yarar, bir fiyat
değişikliğinin her sepette anında görünmesidir.

Siparişler bilinçli olarak tersini yapar: `ordering_order_items` `product_name`, `unit_price_cents` ve
`line_total_cents` değerlerini dondurur. Geçmiş katalogu izlememelidir.

### Durum değerleri

- `OrderStatus`: `PENDING`, `CONFIRMED`, `PAYMENT_FAILED`, `SHIPPED`, `DELIVERED`, `CANCELLED`.
- `PaymentStatus`: `PENDING`, `SUCCESS`, `FAILED`, `REFUNDED`.
- `NotificationType`: `ORDER_CREATED`, `ORDER_CANCELLED`.
- `NotificationStatus`: `SENT`, `FAILED`.

Enum'lar string olarak saklanır (`native_enum=False`, uzunluk 32); bu SQLite'ı taşınabilir tutar ve
veritabanına özgü enum tiplerinden kaçınır. Değerler modül sözleşmelerinde tanımlanır çünkü sınırı geçerler;
veritabanı temsili modül içi bir karardır.

### Fiyatlar neden tam sayı sent?

SQLite'ta kesin `DECIMAL` depolama sınıfı yoktur ve kayan nokta parayı bozar (`0.1 + 0.2 != 0.3`). Tam sayı
sent veritabanında, `Money` içinde ve her hesaplamada kesindir. API iki ondalıklı ondalık string'e çevirir.

### Bu aşamada göç yok

`create_schema()` `Base.metadata.create_all()` çağırır. Boş bir dosyadan başlayan ve dağıtım stratejisi
olmayan bir laboratuvar için bu kabul edilebilir. Gerçek bir modüler monolit Alembic kullanırdı; ideal olarak
şema değişikliklerinin kodla aynı sahiplik sınırlarını izlemesi için modül başına bir göç dalı veya sürüm
tablosuyla. Göçler, modüllerin artık aynı dağıtımı paylaşmadığı Aşama 6'da kaçınılmaz hâle gelir.

### Şemanın işlem görünümü

Tek bir ödeme akışı isteğinde oturum şunlara dokunur:

```text
customers_accounts    SELECT
catalog_products      UPDATE (satır başına bir kez)
ordering_orders       INSERT, UPDATE
ordering_order_items  INSERT
ordering_payments     INSERT, UPDATE
ordering_cart_items   DELETE
notifications_entries INSERT
```

Hepsi tek işlemi paylaşır. Bir monolitin satın aldığı şey budur: saga yok, telafi yok, nihai tutarlılık yok;
çok modüllü tek atomik iş akışı. Aşama 5 bu işlemi korur ve bildirimin nasıl teslim edildiğini değiştirir;
Aşama 6 paylaşılan işlemi kaldırır ve bedelini ödemek zorunda kalır.

---

## 13. API Uç Noktaları ve Örnek İstekler

HTTP sözleşmesi **Aşama 1–3 ile tamamen aynıdır**: 14 yol ve 19 işlem. Aynı tutmak mimari karşılaştırmayı
anlamlı kılan şeydir. Aşama 1 için yazılmış bir istemci burada değişmeden çalışır.

| Metot | Yol | Kullanılan modül | Amaç |
|---|---|---|---|
| `POST` | `/api/v1/customers` | customers | Müşteri oluştur |
| `GET` | `/api/v1/customers/{customer_id}` | customers | Müşteri oku |
| `PATCH` | `/api/v1/customers/{customer_id}` | customers | Müşteriyi kısmi güncelle |
| `POST` | `/api/v1/products` | catalog | Ürün oluştur |
| `GET` | `/api/v1/products` | catalog | Listele, sayfala, ara, filtrele |
| `GET` | `/api/v1/products/{product_id}` | catalog | Ürün oku |
| `PATCH` | `/api/v1/products/{product_id}` | catalog | Ürünü kısmi güncelle |
| `PATCH` | `/api/v1/products/{product_id}/stock` | catalog | Stok belirle |
| `GET` | `/api/v1/customers/{customer_id}/cart` | ordering (+ customers) | Sepeti oku |
| `POST` | `/api/v1/customers/{customer_id}/cart/items` | ordering (+ customers, catalog) | Ürün ekle veya birleştir |
| `PATCH` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | ordering (+ customers, catalog) | Miktarı değiştir |
| `DELETE` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | ordering (+ customers) | Ürünü çıkar |
| `POST` | `/api/v1/customers/{customer_id}/orders` | ordering + diğerleri | Ödeme akışı |
| `GET` | `/api/v1/customers/{customer_id}/orders` | ordering (+ customers) | Sipariş geçmişi |
| `GET` | `/api/v1/orders/{order_id}` | ordering | Sipariş oku |
| `POST` | `/api/v1/orders/{order_id}/cancel` | ordering + catalog, notifications | İptal ve iade |
| `PATCH` | `/api/v1/orders/{order_id}/status` | ordering | Karşılamayı ilerlet |
| `GET` | `/api/v1/customers/{customer_id}/notifications` | notifications (+ customers kontrolü) | Simüle e-postaları listele |
| `GET` | `/health` | shared + veritabanı | Servis ve veritabanı sağlığı |

Üçüncü sütun ilginç olanıdır. **Yol biçimi** değişmedi, ama kenar artık işlem başına tek sözleşme, yanıt
varlık kontrolü gerektirdiğinde iki sözleşme çağırır. Hiçbir router sözleşmelerden fazlasını içe aktarmaz.

### Örnek akış (bash / curl)

```bash
BASE=http://127.0.0.1:8000

# 1. Müşteri
curl -s -X POST $BASE/api/v1/customers \
  -H "Content-Type: application/json" \
  -d '{"name":"Ada Lovelace","email":"ada@example.com","phone":"555-0100"}'

# 2. Ürün
curl -s -X POST $BASE/api/v1/products \
  -H "Content-Type: application/json" \
  -d '{"name":"Mechanical Keyboard","description":"Hot-swappable","price":"129.90","stock_quantity":10}'

# 3. Sepete iki adet ekle
curl -s -X POST $BASE/api/v1/customers/1/cart/items \
  -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":2}'

# 4. Sepeti incele
curl -s $BASE/api/v1/customers/1/cart

# 5. Ödeme akışı - onaylanan kart
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'

# 6. Sepeti yeniden doldur ve reddedilen kartı kullan -> HTTP 402
curl -s -X POST $BASE/api/v1/customers/1/cart/items \
  -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":1}'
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

### Eksik bir uç nokta bilinçlidir

`POST /customers/{id}/cart` yoktur. Sepet, ordering ona ilk ihtiyaç duyduğunda tembel oluşturulur. Aşama 1
müşteri oluştururken sepeti de oluşturuyordu; Aşama 4 bu detayı sepetin sahibi olan modüle taşıdı ve okumayı
kendini onaran hâle getirerek API'yi aynı tuttu. Bu, sahipliğin sözleşmeyi değiştirmeden uygulamayı
değiştirmesine küçük bir örnektir.

---

## 14. Örnek Yanıtlar

### `201 Created` — müşteri

```json
{
  "id": 1,
  "name": "Ada Lovelace",
  "email": "ada@example.com",
  "phone": "+90 555 000 0000",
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

Para iki ondalıklı ondalık string'dir, asla JSON float değildir.

### `200 OK` — boş sepet

```json
{
  "id": 1,
  "customer_id": 1,
  "items": [],
  "total": "0.00",
  "created_at": "2026-01-01T10:00:00Z",
  "updated_at": "2026-01-01T10:00:00Z"
}
```

### `200 OK` — satır içeren sepet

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

Yukarıdaki ürün adı ve fiyatı `catalog.find_product()` üzerinden okundu, `ordering_cart_items` içinde
saklanmadı.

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

Başarısız sipariş `GET /api/v1/orders/2` ile `PAYMENT_FAILED` durumunda okunabilir; ödemesi
`"status": "FAILED"` ve `"failure_reason": "card_declined"` taşır, stok geri yüklenmiştir ve sepet hâlâ
ürünlerini içerir. Bütün bunlar `402`'ye rağmen commit edilmiştir.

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

### `409 Conflict` — yinelenen e-posta

```json
{
  "error": {
    "code": "conflict",
    "message": "A customer with this email already exists",
    "details": {
      "reason": "email_already_exists",
      "email": "ada@example.com"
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
      "body": "Hello Ada Lovelace,\n\nYour order #1 has been cancelled.\nRefunded amount: 259.80\n\nThis is a simulated email from the modular monolith lab.",
      "status": "SENT",
      "created_at": "2026-01-01T10:10:00Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

### `200 OK` — sağlık

```json
{
  "status": "ok",
  "database": "ok"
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

Aynı biçim modül hatalarını, FastAPI doğrulama hatalarını, HTTP hatalarını ve veritabanı kısıt ihlallerini
kapsar. İstemciler `error.code` üzerinden dallanır ve `error.details.reason` değerini inceler.

### Eşleme tablosu

| Kaynak | İstisna veya değer | HTTP | `error.code` |
|---|---|---|---|
| Domain | `ValidationError` | 422 | `validation_error` |
| Domain | `BusinessRuleViolation` | 409 | `conflict` |
| Modül servisi | `NotFoundError` | 404 | `not_found` |
| Modül servisi | `ConflictError` | 409 | `conflict` |
| Ordering servisi | `CheckoutResult(declined=True)` | 402 | `payment_declined` |
| FastAPI | `RequestValidationError` | 422 | `validation_error` |
| SQLAlchemy | `IntegrityError` | 409 | `conflict`, `reason = constraint_violation` |
| Starlette | `HTTPException` 404 | 404 | `not_found` |
| Starlette | `HTTPException` 405 | 405 | `method_not_allowed` |
| Starlette | diğer `HTTPException` | aynı | `http_error` |

İlk dört satır paylaşılan çekirdek hatalarıdır. Hiçbir modül FastAPI içe aktarmaz ve `app/modules` içinde
hiçbir durum kodu görünmez.

### Burada ret bir istisna değildir

Aşama 1–3 `PaymentDeclinedError` fırlatıyor ve bir istisna işleyicisinde eşliyordu. Aşama 4 bir
`CheckoutResult` döndürür:

```python
if not result.success:
    ...
    # Normal dön: istek işlemi başarısız ödeme kaydını commit etmelidir.
    # HTTP kenarı ``declined`` değerini 402'ye eşler.
    return CheckoutResult(order=self._order_snapshot(order), declined=True, reason=reason)
```

Neden değişti? `get_scope()` istisnada geri alır. Fırlatmak `PAYMENT_FAILED` siparişini ve `FAILED` ödemesini
silerdi; oysa bunlar bir operatörün ihtiyaç duyduğu kayıtlardır. Router aynı hata zarfını oluşturur ve
`JSONResponse` ile `402` döndürür; API sözleşmesi değişmezken kalıcılık davranışı doğru olur.

Bu genel bir derstir: **her iş başarısızlığı istisna değildir**. Kaydedilmesi gereken başarısızlık bir dönüş
değeridir; isteği iptal etmesi gereken başarısızlık istisnadır.

### Doğrulama hataları

Pydantic bozuk gövdeleri bir modül çağrılmadan reddeder:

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

Domain `ValidationError` aynı durumu ve kodu kullanır; böylece reddedilen bir değer nesnesi, taşıma
katmanında reddedilen bir istek biçiminden ayırt edilemez. İkisi de istemci hatasıdır.

### Hatada atomiklik

Kısmi yazımdan sonra fırlatılan her hata `scope.rollback()` ile izlenir. Başarısız bir ödeme akışını güvenli
kılan budur:

- sipariş satırı kaldırılır,
- rezervasyonlar geri alınır,
- hiçbir ödeme satırı yaşamaz,
- sepet değişmez,
- hiçbir bildirim kaydedilmez.

Kuralın istisnası, başarısız denemenin commit edilmesi için bilinçli olarak normal dönen ret yoludur. Testler
iki davranışı da doğrular:
`test_insufficient_stock_at_checkout_returns_409_and_rolls_back` ve
`test_declined_payment_returns_402_and_keeps_cart`.

### Kısıt yarışları

Servisler çift kayıtları önceden kontrol eder, ama iki eşzamanlı istek yine de benzersiz e-posta kısıtına
ulaşabilir. `IntegrityError` işleyicisi SQL'i kaydeder ve genel bir `409` döndürür; tablo veya sütun adlarını
asla sızdırmaz.

### Bilinçli olarak işlenmeyenler

- geçit hataları için yeniden deneme politikası yok,
- ödeme akışı veya iptal için idempotency anahtarı yok,
- aracı olmadığı için dead-letter kuyruğu yok,
- reddedilen kart ile sağlayıcı kesintisi arasında ayrım yok,
- referanslar düz kimlik olduğu için modüller arası referans bütünlüğü onarım işi yok.

Bunlar belgelenmiş sınırlamalardır. Sonraki aşamalar bunları ele alır ve modüler monolit, dağıtımın tam olarak
neye mal olacağını gösteren temel çizgi olur.

---

## 16. Test Stratejisi

### Test yerleşimi

```text
tests/
├── domain/              34  saf varlık ve değer nesnesi testi
├── modules/             43  istek kapsamı üzerinde sözleşme düzeyinde servis testi
├── api/                 39  HTTP sözleşmesi, hata zarfı, OpenAPI eşliği
└── test_architecture.py 22  sınır, sahiplik, işlem ve kablolama koruması
                        ---
                        138
```

| Paket | Sayı | Neyi kanıtlar | Bağımlılıklar |
|---|---:|---|---|
| `tests/domain` | 34 | Money, e-posta, sepet kuralları, sipariş durum makinesi, stok değişmezleri | yok |
| `tests/modules` | 43 | Her modülün sözleşme davranışı, modüller arası ödeme akışı, ret, iptal | bellek içi SQLite + fake'ler |
| `tests/api` | 39 | HTTP durum kodları, hata zarfı, sayfalama, OpenAPI eşliği | FastAPI + bellek içi SQLite |
| `tests/test_architecture.py` | 22 | İçe aktarımlar, modül grafiği, tablo sahipliği, yabancı anahtarlar, tek commit noktası | kaynak dosyalar + metadata |
| **Toplam** | **138** | | |

Sayılar bilinçli olarak ayrı verilir çünkü toplam tek başına paketin biçimini gizler. Testlerin çoğu gerçek
oturum üzerinde entegrasyon testleridir: bir modüler monolitin riski birim testi eksikliği değil, sınır
erozyonudur.

### Test veritabanı

Her paket taze bir bellek içi SQLite engine'i alır:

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

`StaticPool` tek bir bağlantıyı canlı tutar, böylece her oturum aynı veritabanını görür. `create_schema()`
üretimin kullandığı fonksiyonun aynısıdır; testler elle yazılmış bir `create_all()` listesi değil, gerçek
kayıt yolunu çalıştırır.

### Kapsam fixture'ı entegrasyonun birimidir

Modül testleri servisleri elle kurmaz. Uygulamadan, tıpkı bir istek gibi, `AppScope` ister:

```python
@pytest.fixture()
def scope(application: Application) -> Iterator[AppScope]:
    request_scope = application.scope()
    try:
        yield request_scope
    finally:
        request_scope.close()
```

Bu, bir modül testinin `scope.ordering.checkout(...)` çağırdığında HTTP ile aynı kablolamayı, aynı fake'leri
ve aynı paylaşılan oturumu alması demektir. Eksik olan tek şey router'dır.

### Fake'ler

`tests/fakes.py` iki deterministik adaptör sağlar:

- `FakeClock` her çağrıda bir saniye ilerler; zaman damgaları ve sıralama kararlıdır.
- `FakePaymentGateway` `0002` ret kuralını yeniden üretir ve tahsilat/iade kaydeder.

Geri kalan her şey gerçektir: gerçek SQL, gerçek depolar, gerçek modül servisleri. Fake'ler sistem sınırında
durur; üretimde de sınır orasıdır.

### Domain testleri gerçek birim testleridir

Veritabanı, FastAPI ve fixture yok:

```python
def test_order_total_freezes_prices() -> None:
    order = Order.create(
        customer_id=1,
        lines=[OrderLineInput(product_id=1, product_name="Keyboard", unit_price_cents=12990, quantity=2)],
        now=NOW,
    )

    assert order.total.cents == 25980
```

Modül testleri kalıcılık gerektiren davranışı kapsar: sepet birleştirme, stok sınırları, ödeme akışı, ret
sonrası geri yükleme, iptal ve karşılama.

### API testleri

`tests/api/test_openapi_contract.py` yüzeyi 19 işlem ve 14 yolda kilitler ve ödeme akışı yanıtının `402`
belgelediğini doğrular. Diğer API dosyaları şunları kapsar:

| Dosya | Odak |
|---|---|
| `test_customers_api.py` | oluşturma, yinelenen e-posta, PATCH semantiği, hata zarfı |
| `test_products_api.py` | para serileştirme, sayfalama, arama, aktif filtresi, doğrulama |
| `test_carts_api.py` | tembel sepet, birleştirme, stok sınırları, güncel fiyat, eksik kaynaklar |
| `test_orders_api.py` | ödeme akışı, ret, geri alma, iptal, iade, geçişler, geçmiş |
| `test_notifications_api.py` | mesaj içeriği, `404` eşliği, sayfalama |
| `test_health_api.py` | veritabanı yoklaması |

Ödeme akışı testleri yalnızca yanıtı değil, tüm gözlemlenebilir sonucu doğrular:

```python
assert product_after["stock_quantity"] == 8
assert cart_after["items"] == []
assert notifications["total"] == 1
```

Bu tek test üç modülü geçer. Herhangi bir sınır yanlışsa başarısız olur.

### Mimari paketi isteğe bağlı değildir

Otomatik sınır kontrolleri olmayan modüler monolit bir klasör geleneğidir. 22 test zorlama mekanizmasıdır:

| Kural | Test |
|---|---|
| Modüller arası içe aktarımlar `contract` üzerinden | `test_module_cross_imports_only_the_contract` |
| Sözleşmeler kendi kendine yeterli | `test_contracts_do_not_depend_on_other_module_contracts` |
| Modül grafiği döngüsüz | `test_module_dependency_graph_is_acyclic` |
| API yalnızca sözleşmeleri içe aktarır | `test_api_edge_imports_only_module_contracts` |
| Paylaşılan çekirdek modülleri bilmez | `test_shared_kernel_does_not_know_about_modules_or_outer_layers` |
| Domain, sözleşmeler, kurallar ve portlar framework'süz | `test_domain_contract_rules_and_ports_are_framework_free` |
| Paylaşılan değer nesneleri framework'süz | `test_shared_value_objects_and_errors_are_framework_free` |
| Yalnızca composition kökü commit eder | `test_only_the_composition_root_commits` |
| Her modül istek oturumunu paylaşır | `test_every_module_shares_the_request_session` |
| Tablolar sahibine göre önekli | `test_every_table_is_prefixed_with_its_owner` |
| Modüller arası yabancı anahtar yok | `test_no_foreign_key_crosses_a_module_boundary` |
| Modüller arası kimlikler düz sütun | `test_cross_module_reference_columns_are_plain_integers` |
| Alt tablolar ordering içinde kalır | `test_cart_and_order_lines_are_the_only_child_tables` |

İçe aktarma testleri dosyaları `ast` ile ayrıştırır; veri testleri `Base.metadata` inceler. Hiçbiri bir
yorumla tatmin edilemez.

### Testleri çalıştırma

```bash
pytest
# veya
python -m pytest -q
```

Beklenen sonuç:

```text
138 passed
```

### Paketin kanıtladığı şeyler

- Müşteri, sepet, ödeme akışı ve iptal akışı uçtan uca çalışır.
- Stok atomik rezerve edilir ve ret ile iptalde serbest bırakılır.
- Reddedilen ödeme `402` döndürür **ve** başarısız siparişi ile ödemesini commit eder.
- Yetersiz stoklu ödeme akışı tüm yazımları geri alır.
- Bildirimler olay başına bir kez kaydedilir ve başka bir modülün tablosunu asla okumaz.
- Sepet toplamı güncel katalog fiyatlarını kullanır; sipariş satırları onları dondurur.
- Her tablo tam olarak bir modüle aittir ve hiçbir yabancı anahtar sınırı geçmez.
- Modüller birbirlerinin uygulamasına uzanamaz ve yalnızca `get_scope()` commit eder.

### Kullanımdan kaldırma uyarısı hakkında not

Starlette'in `TestClient`'ı `httpx` ile `httpx2` hakkında bir uyarı üretir. Zararsızdır ve mimariyle ilgisi
yoktur. Daha yeni bir `httpx` sabitlemek veya test istemcisini değiştirmek uyarıyı kaldırır.

---

## 17. Yerelde Nasıl Çalıştırılır?

### Gereksinimler

- Python 3.12 veya daha yeni
- `pip`
- Docker yok, harici veritabanı yok, aracı yok

### Windows (PowerShell)

```powershell
cd 04-modular-monolith
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# testler
python -m pytest -q

# API
python -m uvicorn app.main:app --reload
```

PowerShell etkinleştirmeyi engellerse:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### macOS / Linux

```bash
cd 04-modular-monolith
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

python -m pytest -q
python -m uvicorn app.main:app --reload
```

### Ne başlar?

- API: <http://127.0.0.1:8000>
- Swagger UI: <http://127.0.0.1:8000/docs>
- ReDoc: <http://127.0.0.1:8000/redoc>
- OpenAPI JSON: <http://127.0.0.1:8000/openapi.json>
- Sağlık: <http://127.0.0.1:8000/health>

İlk başlangıç `ecommerce.db` dosyasını sekiz tabloyla oluşturur. Mimarinin anlattığı gibi tek süreç, tek
Uvicorn worker'ı ve tek veritabanı dosyası vardır.

### Veritabanını sıfırlama

Sunucuyu durdurun ve dosyayı silin:

```powershell
Remove-Item ecommerce.db
```

```bash
rm ecommerce.db
```

Sonraki başlangıç boş bir şema oluşturur. Göç olmadığı için şema değişikliği de dosyayı silmeyi gerektirir.

### Yapılandırma

Varsayılanları geçersiz kılmak istiyorsanız `.env.example` dosyasını `.env` olarak kopyalayın:

```text
DATABASE_URL=sqlite:///./ecommerce.db
ENVIRONMENT=development
LOG_LEVEL=INFO
```

`Settings` ortam değişkenlerinden veya `.env` dosyasından yüklenir ve `get_settings()` süreç başına tek bir
örneği önbelleğe alır.

### Modüller çalışma anında nerede görünür?

Başlatma komutunda hiçbir modül adı geçmez; mesele budur. Modülerlik sürecin içindedir:

```text
uvicorn app.main:app
└── create_app()
    └── build_application()
        ├── dört modül servisi
        ├── bir paylaşılan çekirdek
        └── istek başına bir SQLAlchemy oturumu
```

Sınırı görmek için Swagger UI'ı açın ve API yüzeyinin önceki aşamalarla aynı olduğunu fark edin. Sonra
kaynağı okuyun ve `/orders` rotasının bir ürün servisini asla içe aktarmadığını görün.

### Beş dakikalık tur

```bash
# 1. veri oluştur
curl -s -X POST localhost:8000/api/v1/customers -H "Content-Type: application/json" \
  -d '{"name":"Ada Lovelace","email":"ada@example.com"}'
curl -s -X POST localhost:8000/api/v1/products -H "Content-Type: application/json" \
  -d '{"name":"Mechanical Keyboard","price":"129.90","stock_quantity":10}'
curl -s -X POST localhost:8000/api/v1/customers/1/cart/items -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":2}'

# 2. mutlu yol
curl -s -X POST localhost:8000/api/v1/customers/1/orders -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'

# 3. ret yolu
curl -s -X POST localhost:8000/api/v1/customers/1/cart/items -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":1}'
curl -s -X POST localhost:8000/api/v1/customers/1/orders -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'

# 4. etkileri incele
curl -s localhost:8000/api/v1/customers/1/notifications
curl -s localhost:8000/api/v1/products/1
```

Sonra `app/api/routers/orders.py` ile `app/modules/ordering/service.py` dosyalarını yan yana okuyun. Router
HTTP'yi bilir; servis iş akışını bilir. Bu ayrım bu aşamadır.

---

## 18. Sık Yapılan Hatalar

### 1. Modül klasörlerini mimari sanmak

`modules/customers/` ve `modules/ordering/` oluşturmak, ordering hâlâ `customers.repository` içe
aktarıyorsa hiçbir şeyi değiştirmez. Sınır yalnızca içe aktarımlar, tablolar ve işlemler ona uyduğunda
vardır. Klasörleri anlamlı kılan şey mimari testlerdir.

### 2. Başka bir modülün servisini içe aktarmak

```python
# yanlış: ordering artık yayımlanmış yüzeye değil somut uygulamaya bağımlı
from app.modules.customers.service import CustomerService
```

`app.modules.customers.contract` içe aktarın ve bağımlılığı `Customers` olarak tiplayin. `CustomerService`
adını anmasına izin verilen tek yer composition köküdür.

### 3. Başka bir modülün modelini içe aktarmak

```python
# yanlış: iki modül artık tek tablo tanımını paylaşıyor
from app.modules.catalog.models import ProductModel
```

Model bir modülün en özel parçasıdır: depolama kararlarını kodlar. Ordering'den okumak, catalog'un başka
bir ekibi kırmadan bir sütunu asla değiştirememesi demektir.

### 4. Modüller arası yabancı anahtar tanımlamak

```python
# yanlış: veritabanı artık ordering'i catalog'un tablosuna bağlıyor
product_id = mapped_column(ForeignKey("catalog_products.id"))
```

Bu monolitte zararsız görünür ve catalog çıkarıldığı anda göç engelleyicisine dönüşür. Düz tam sayı saklayın
ve sözleşme üzerinden doğrulayın.

### 5. Bir modülün commit etmesine izin vermek

```python
# yanlış: sonraki bir hata bu yazımı geri alamaz
self.session.commit()
```

Commit eden modül istek işlemini bozar ve modüller arası atomikliği imkânsız kılar. Modüller `flush()`
çağırır; `get_scope()` commit eder.

### 6. Router'da tek bir özel durum için commit etmek

Ödeme akışı "yalnızca başarısız ödeme için" ek commit gerektiriyorsa işlem sınırı bir adaptöre taşınmıştır.
Bu aşamada olduğu gibi servisten bir değer döndürün ve normal şekilde `get_scope()` commit etsin.

### 7. Paylaşılan çekirdeğe iş mantığı koymak

`app/shared` sözlüktür, iş akışı değildir. `shared/checkout.py` benzeri bir yardımcı, her modülü sahip
olmadığı bir iş akışına bağımlı kılar ve tek çekirdek sorununu başka bir klasörde yeniden yaratır.

### 8. Sözleşmeleri şişirmek

Her iç metodu yansıtan bir sözleşme sınır değil, fazladan adımlarla uygulamanın kendisidir. Yalnızca diğer
modüllerin ihtiyaç duyduğunu yayımlayın: anlık görüntüler, niyeti açığa vuran işlemler ve sınırı geçen
enum'lar.

### 9. Sözleşmelerden ORM nesnesi sızdırmak

Bir SQLAlchemy satırı döndürmek, çağıranların ilişkileri tembel yüklemesine, oturumu değiştirmesine ve iç
sütunlara bağımlı olmasına izin verir. Donmuş anlık görüntü dataclass'ları üçünü de engeller.

### 10. Anlık görüntüleri değiştirilebilir yapmak

Değiştirilebilir bir DTO, çağıranın kalıcı görünen ama olmayan bir değeri değiştirmesine izin verir.
`frozen=True` süs değildir; sözleşmenin anlamının parçasıdır.

### 11. Notifications'ın ordering'i içe aktarmasına izin vermek

`notifications/contract.py` `Ordering` içe aktardığı anda modül grafiğinde döngü adayı oluşur ve modül tek
başına çıkarılamaz. Kendi kendine yeterli bir `OrderEmail` kabul edin.

### 12. Modülleri router'da orkestre etmek

```python
# yanlış: HTTP katmanında bir iş akışı
customer = scope.customers.get(customer_id)
cart = scope.ordering.get_cart(customer_id)
for item in cart.items:
    scope.catalog.reserve_stock(item.product_id, item.quantity)
```

Ödeme akışı ordering servisine aittir; orada HTTP olmadan test edilebilir ve bir worker tarafından yeniden
kullanılabilir.

### 13. Tek veritabanının sahiplik olmadığını sanmak

Tek dosya bir dağıtım detayıdır. Mantıksal sahiplik kuralları hâlâ geçerlidir ve sonraki çıkarmayı ucuz
kılan şey onlardır.

### 14. Paylaşılan işlemin sonsuza kadar süreceğini varsaymak

Sürmeyecek. Aşama 6 onu kaldırır ve modüller arası geri almaya sessizce güvenen her iş akışı bir saga veya
telafi edici işleme dönüşür. İş akışını şimdi tek serviste yazmak bu değişikliği görünür kılar; router'lara
dağıtmak gizler.

### 15. Flush öncesi veritabanı üretimli kimliği modüller arası kullanmak

Ordering kendi uydurduğu bir `product_id` saklarsa referans anlamsızdır. Gerçek kimlikleri sözleşme
üzerinden okuyun ve `flush()` çağrısına yalnızca mevcut modülün sahip olduğu kimlikler için güvenin.

### 16. Koşullu güncellemelerde `synchronize_session` unutmak

Oturumun kimlik haritasını atlayan toplu bir `UPDATE`, yüklenmiş bir nesneyi bayat stokla bırakabilir.
Katalog deposu oturum içi durumu tutarlı tutmak için `synchronize_session="fetch"` kullanır.

### 17. Stokta önce-kontrol-sonra-güncelle

```python
if product.stock_quantity >= quantity:   # iki istek de geçebilir
    product.stock_quantity -= quantity
```

`UPDATE ... WHERE stock_quantity >= :quantity` kullanın ve hakemin veritabanı olmasına izin verin. Modül
sınırı yarış koşullarını ortadan kaldırmaz; yalnızca yerelleştirir.

### 18. Sepeti rezervasyon sanmak

Sepete eklemek stoğu azaltmamalıdır. Terk edilen sepetler envanteri sonsuza kadar kilitleyebilir.
Rezervasyon ödeme akışında atomik olarak yapılır.

### 19. Sepette fiyat saklamak

Saklanan sepet fiyatı bayatlar. Güncel fiyatları catalog üzerinden okuyup toplamı hesaplayın; fiyatları
yalnızca sipariş oluşturulurken dondurun.

### 20. İşlemin içinden aracıya yayın yapmak

Bu aşama bildirimi aynı işlemde kaydeder, böylece demo incelenebilir olur. Veritabanı işlemi içinde gerçek
bir ağ gönderimi, işlem geri alınırken başarılı olabilir veya işlem commit edildikten sonra başarısız
olabilir. Aşama 8 tam bu nedenle outbox desenini getirir.

### 21. Bildirimlerde müşteri kontrolünü unutmak

Kenar kontrolünü kaldırmak HTTP sözleşmesini değiştirir: bilinmeyen müşteri `404` yerine boş sayfa ile `200`
döndürür. Kontrol bilinçlidir, belgelenmiştir ve test edilmiştir.

### 22. Kısayol derlensin diye koruma testini zayıflatmak

Bir sınır testi başarısız olursa sınır bozulmuştur. İçe aktarımı düzeltin veya tasarımı değiştirin; assert'i
silmeyin. Zorlaması olmayan modüler monolit, klasörleri olan monolittir.

---

## 19. Avantajlar

- **Özellik sahipliği açıktır.** Bir incelemeci "sipariş durumunun sahibi kim?" sorusunu her çağrı yerini
  izleyerek değil, klasöre bakarak yanıtlar.
- **Sözleşmeler küçük ve adlandırılmıştır.** Bir örtük çekirdek yerine dört genel yüzey; bir değişikliğin
  etki alanı yapılmadan önce görünürdür.
- **Modüller arası atomiklik bedavadır.** Tek oturum ve tek işlem, ödeme akışını, reddi ve iptali saga, yeniden
  deneme veya telafi olmadan tutarlı kılar.
- **Operasyonel sadelik korunur.** Tek süreç, tek dağıtım, tek veritabanı, tek log akışı, tek işlem.
  Çalıştırılacak aracı ve hata ayıklanacak kısmi başarısızlık yoktur.
- **Çıkarma yolu gerçektir.** Sözleşmeler, anlık görüntü DTO'ları, önekli tablolar ve düz kimlikler, bir
  modülün önce genel yüzeyini yeniden tasarlamadan servise dönüşebilmesi demektir.
- **Sınırlar vaat değil, test edilir.** 22 mimari test, bir içe aktarım, yabancı anahtar veya commit çizgiyi
  geçtiğinde derlemeyi düşürür.
- **Modül içi refaktör güvenlidir.** Sözleşme ayakta kaldığı sürece catalog şemasını değiştirebilir, bir
  depoyu bölebilir veya bir sorguyu değiştirebilir; ordering'e dokunmaz.
- **Aşama 3'ten daha küçük bir kod tabanı.** CLI adaptörü ve işlem başına port katmanı yoktur; aynı iş
  davranışı yaklaşık 3.650 yerine 3.159 boş olmayan uygulama satırı alır.
- **İşlem hikâyesi öğretilebilir.** Bu aşama ile Aşama 6 arasındaki fark tam olarak tek satırdır
  (`scope.commit()`); bu, dağıtık tutarlılığı soyut değil somut kılar.
- **İyi bir katılım sözlüğü.** "Modül", "sözleşme", "anlık görüntü", "sahip olunan tablo" ve "istek kapsamı"
  yeni bir geliştiricinin bir öğleden sonrada öğrenebileceği kavramlardır.

---

## 20. Dezavantajlar

- **Tek dağıtılabilir birim tek hata alanıdır.** Catalog'daki bir bellek sızıntısı, kötü göç veya CPU artışı
  ödeme akışını, bildirimleri ve müşterileri birlikte düşürür.
- **Ölçekleme ya hep ya hiçtir.** Ödeme akışı ile ürün listesi, yük profilleri farklı olsa bile birlikte
  ölçeklenir.
- **Veritabanı paylaşılan kaynaktır.** Tek bağlantı havuzu ve (bu laboratuvarda) tek SQLite dosyası, bir
  modüldeki uzun raporun veya kilidin her modülü yavaşlatması demektir.
- **Sınırlar disipline ve testlere bağlıdır.** Python paket gizliliğini zorlamaz. AST paketi olmadan tek bir
  içe aktarım, kod incelemesinin kaçırabileceği şekilde bir sınırı çökertebilir.
- **Sözleşmeler dolaylılık ekler.** Basit bir okuma artık bir Protocol, bir anlık görüntü ve bir eşleyiciden
  geçer. Maliyet Aşama 3'ün port katmanından düşüktür, ama sıfır değildir.
- **Paylaşılan çekirdek kayması.** Modüller arası bir yardımcıyı `app/shared` içine koymak cezbedicidir.
  Çekirdek bir iş akışını bildiği anda her modül ona bağımlı olur ve mimari sessizce yeniden merkezileşir.
- **Süreç içi çağrılar ağ semantiğini gizler.** `catalog.reserve_stock()` şimdi bir metot çağrısı, sonra bir
  RPC'dir. Gecikme, kısmi başarısızlık ve yeniden denemeler burada yoktur; bu yüzden kod dağıtık sürümden
  daha kolaydır.
- **Çıkarma hâlâ iştir.** Sözleşme ve önekli tablolar daha ucuz kılar, ama veri göçü, dağıtım,
  gözlemlenebilirlik ve tutarlılık modeli hâlâ tasarlanmalıdır.
- **Test paketi entegrasyona ağırlıklıdır.** Testlerin çoğu SQLAlchemy ve FastAPI'ye ihtiyaç duyar; geri
  bildirim döngüsü Aşama 3'ün saf kullanım senaryosu testlerinden yavaştır.
- **Ölçülen maliyet.** Yaklaşık 3.159 boş olmayan uygulama satırı ve 1.635 test satırı; Aşama 3'te 3.650 ve
  2.471 idi. Aşama 4 daha büyük değil, daha küçüktür çünkü bir adaptör ve bir port katmanı kaldırıldı. Bu, bu
  iki uygulamanın adil karşılaştırmasıdır, genel bir yasa değil.

### Dürüst ödün

Modüler monolit, sahiplik sorularını yanıtlayabilen en ucuz mimaridir. Katmanlı monolite göre bedava bir
yükseltme değildir: sözleşmeler, anlık görüntüler ve koruma testleri gerçek iştir. Bu işin getirisi, sistem
özellik bazında büyüdüğünde ve ekip bir yeteneği diğerlerini okumadan değiştirmek zorunda kaldığında gelir.

---

## 21. Bu Mimariyi Ne Zaman Kullanmalıyız?

Modüler monoliti şu durumlarda kullanın:

- tek dağıtılabilir birim hâlâ doğru operasyonel seçimken kod tabanı özellik bazında büyüyor ve net sahipliğe
  ihtiyaç duyuyorsa;
- birkaç ekip veya alt ekip aynı depoda çalışıyor ve "bu tabloya kim dokunabilir?" sorusu incelemelerde
  sürekli çıkıyorsa;
- gelecekte servislere ayrılma olası ama fonlanmamışsa; seçeneği şimdi dağıtım bedeli ödemeden istiyorsanız;
- özellikler arası işlemler gerçekten gerekliyse (sipariş, stok ve bildirim tek commit'te);
- modül sınırlarının gelenekle değil testlerle zorlanmasını istiyorsanız;
- domainde yetenekleri kapsayan gerçek iş akışları varsa ve tek paylaşılan işlem onları basit tutuyorsa;
- düşük riskli bir göç yolu istiyorsanız: en az gelen bağımlılığa sahip modülden başlayarak her seferinde bir
  modül çıkarın.

İyi bir işaret: mimari diyagramınız "uygulama" etiketli tek kutuya dönüşmüşse ve hiç kimse hangi parçanın
hangi veriye sahip olduğunu söyleyemiyorsa. Modüler monolit iç çizgileri çizmenin en ucuz yoludur.

Bir başka işaret: mikroservisleri ölçekleme değil organizasyonel nedenlerle düşündüyseniz. Buradan başlayın.
Dağıtım operasyonel bir karardır; sahiplik tasarım kararıdır ve sahipliği dağıtım olmadan elde edebilirsiniz.

---

## 22. Bu Mimariyi Ne Zaman KULLANMAMALIYIZ?

Şu durumlarda kaçının:

- uygulama küçük bir CRUD servisiyse ve anlamlı modül sınırları yoksa; sözleşmeler ve koruma testleri
  gereksiz yüktür;
- her şey tek ekibe aitse, domain istikrarlıysa ve katmanlı monolit incelemesi daha kolaysa;
- modüller gerçekten bağımsız ölçekleme, bağımsız sürüm temposu veya farklı erişilebilirlik hedefleri
  gerektiriyorsa; bir monolit sizinle savaşır;
- düzenleyici veya organizasyonel sınırlar verinin ve dağıtımın fiziksel ayrılmasını gerektiriyorsa;
- sistem bir yeteneğin kısmi başarısızlığına diğerlerini etkilemeden dayanmalıysa;
- kod tabanı zaten büyük bir çamur yumağıysa ve kimse yeni sınırları zorlamaya yatırım yapmayacaksa; yarım
  uygulanmış modüler monolit dürüst bir katmanlı monolitten daha kafa karıştırıcıdır;
- çok dilli modüllere veya yetenek başına bağımsız teknoloji seçimlerine ihtiyaç varsa;
- ekip yalnızca sözleşme içe aktarımı disiplinini sürdüremezse. Testler yardımcı olur, ama onları yeşil
  tutma isteği kadar güçlüdür.

Ayrıca **sahte** mikroservis mimarisi olarak kaçının: tek süreç, ama her modül her diğerini senkron çağırır,
tabloları paylaşır ve bağımsız commit eder. Bu birleşim size dağıtımın karmaşıklığını faydaları olmadan verir.

Modüler monolit sahipliğe bir bağlılıktır. Sahiplik sahip olduğunuz bir sorun değilse, maliyeti getirisi
olmayan bir giderdir.

---

## 23. Önceki Uygulamalarla Karşılaştırma

### Aşama 4 nerede duruyor?

| Boyut | Aşama 1 Katmanlı | Aşama 2 Temiz | Aşama 3 Altıgen | Aşama 4 Modüler Monolit |
|---|---|---|---|---|
| Düzenleme ilkesi | Teknik katmanlar | İç içe bağımlılık kuralı | Çekirdek artı driving/driven adaptörler | İş yetenekleri |
| Genel yüzey | Servis sınıfları | Kullanım senaryosu sınıfları | 18 driving port | Modül başına tek `contract.py` |
| Özellikler arası erişim | Her servis her depoyu kullanabilir | Her kullanım senaryosu her depoyu kullanabilir | Her kullanım senaryosu her portu kullanabilir | Yalnızca diğer modülün sözleşmesi |
| Veri sahipliği | Tek paylaşılan şema | Tek paylaşılan şema | Tek paylaşılan şema | Modül başına önekli tablolar |
| Modüller arası referanslar | Yabancı anahtarlar | Yabancı anahtarlar | Yabancı anahtarlar | Düz tam sayı kimlikler |
| İşlem sınırı | Servis commit eder | İş birimi commit eder | İş birimi commit eder | İstek kapsamı bir kez commit eder |
| Zorlama | Gelenekle katmanlama | İçe aktarma koruması | İçe aktarma koruması | İçe aktarma, grafik, FK, commit ve oturum korumaları |
| Dağıtılabilir birim | 1 | 1 | 1 | 1 |
| Taşıma yolları | HTTP | HTTP | HTTP + CLI | HTTP |
| Test sayısı | 87 | 118 | 161 | 138 |
| Ana yeni ders | Sorumlulukların ayrılması | Bağımlılık tersine çevirme | Portlar ve değiştirilebilirlik | Özellik sahipliği ve zorlanabilir dikişler |
| En uygun olduğu yer | Kurallı basit CRUD | Domain ağırlıklı tek ürün | Çok taşımalı veya sağlayıcı değiştiren sistemler | Birkaç yeteneğe sahip büyüyen ürün |

Dördü de aynı 14 yol üzerinde aynı 19 işlemi sunar. Satırları karşılaştırılabilir kılan budur: API sabittir,
dolayısıyla farklar işlevsel değil mimaridir.

### Ölçülen boyut, Aşama 3 ile Aşama 4

| Metrik | Aşama 3 Altıgen | Aşama 4 Modüler Monolit |
|---|---:|---:|
| Uygulama dosyaları | 63 | 62 |
| Uygulama satırları (toplam) | 4.565 | 3.891 |
| Uygulama satırları (boş olmayan) | 3.650 | 3.159 |
| Test dosyaları | 35 | 24 |
| Test satırları (toplam) | 3.201 | 2.173 |
| Test satırları (boş olmayan) | 2.471 | 1.635 |
| Testler | 161 | 138 |

Aşama 4, boş olmayan uygulama satırlarında yaklaşık %13, boş olmayan test satırlarında %34 daha küçüktür.
Bu, modül sınırlarının ucuz olduğu anlamına **gelmez**. Aşama 4 CLI adaptörünü ve işlem başına port katmanını
bıraktı; Aşama 3 ikisini de taşıyordu. Adil ifade şudur: aynı davranış verildiğinde, modüler monolit tam
altıgen sürümden daha az hareketli parçaya ihtiyaç duydu, ama katmanlı sürümden daha fazla sınıra özgü teste.

### Gerçekte ne iyileşti?

1. **Sahiplik birinci sınıf soru oldu.** "Sipariş durumunun sahibi kim?" artık dosya sisteminde bir yanıta
   sahip.
2. **Modüller arası erişim daraldı.** Bir modülün tek genel yüzeyi vardır; geri kalanı gelenekle özeldir ve
   testlerle zorlanır.
3. **Atomiklik açık hâle geldi.** Tek `get_scope()` commit'i, çok modüllü ödeme akışı işlemini bir iş
   biriminde örtük olmak yerine tek yerde görünür kılar.
4. **Çıkarma yeniden tasarım olmaktan çıktı.** Sözleşmeler, anlık görüntüler ve düz kimlikler zaten bir
   servis sınırının ihtiyaç duyduğu biçimdir.
5. **Şema organizasyonu yansıtıyor.** Tablo önekleri sahipliği loglarda, göçlerde ve yedeklerde okunabilir
   kılar.
6. **Modül grafiği yapı gereği döngüsüzdür.** Ordering koordine eder; diğer modüller onun var olduğunu bilmez.
   Bu, gelecekteki servis topolojisinin ihtiyaç duyacağı bağımlılık yönüdür.

### Ne zorlaştı?

1. **Daha fazla sınır kararı önceden gerekir.** Her yeni işlem bir karar gerektirir: hangi modül sahip,
   sözleşme neye benziyor ve ihtiyaç duyduğu veri bir çizgiyi geçiyor mu?
2. **Sözleşme disiplini süreklidir.** Bir kısayol içe aktarımı derlenir; yalnızca testler ve inceleme durdurur.
3. **Artık "sadece join" yok.** SQL join daha kısa olsa bile modüller arası okumalar sözleşmeler ve anlık
   görüntüler üzerinden gider.
4. **Paylaşılan işlem kaybolacak bir konfordur.** Kod dağıtık sürümden daha basittir, bu da sonraki değişikliği
   küçük değil büyük yapar.
5. **Potansiyel veri çoğaltma.** Sipariş satırları ürün gerçeklerini dondurur, bildirimler alıcı verisini
   taşır ve sepetler her istekte katalogu okur. Her biri tutarlılık maliyeti olan bilinçli bir ödündür.
6. **Daha az saf birim testi.** Paket gerçek bir oturuma yaslanır, bu yüzden Aşama 3'ün kullanım senaryosu
   testlerinden yavaş çalışır.

### Çıkarma dikişleri

```mermaid
flowchart LR
    subgraph Today["Bugün: tek süreç, tek işlem"]
        OM["ordering modülü"]
        CM["customers modülü"]
        KM["catalog modülü"]
        NM["notifications modülü"]
        DB[("tek SQLite şeması<br/>önekli tablolar")]

        OM -->|"Customers sözleşmesi"| CM
        OM -->|"Catalog sözleşmesi"| KM
        OM -->|"Notifications sözleşmesi"| NM
        OM --> DB
        CM --> DB
        KM --> DB
        NM --> DB
    end

    subgraph Later["Sonra: servisler, nihai tutarlılık"]
        OS["ordering servisi"]
        CS["customers servisi"]
        KS["catalog servisi"]
        NS["notifications servisi"]
        ODB[("ordering DB")]
        CDB[("customers DB")]
        KDB[("catalog DB")]
        NDB[("notifications DB")]

        OS -->|"HTTP veya kuyruk"| CS
        OS -->|"HTTP"| KS
        OS -->|"olay"| NS
        OS --> ODB
        CS --> CDB
        KS --> KDB
        NS --> NDB
    end

    Today -. "sözleşme istemci + API olur" .-> Later
```

Bu oku ucuz kılan üç dikiş vardır:

1. **Sözleşme servis API'si olur.** `Catalog.reserve_stock(product_id, quantity) -> bool` zaten RPC
   biçiminde bir işlemdir. Uygulama metot çağrısından HTTP istemcisine dönüşür.
2. **Tablolar zaten ayrıdır.** `catalog_products` çıkarmak, paylaşılan bir şemayı çözmek değil, bir veritabanı
   oluşturup tek tabloyu taşımak demektir.
3. **Kimlikler zaten düz tam sayıdır.** Düşürülecek yabancı anahtar ve yeniden tasarlanacak cascade yoktur.

Taşınmadan **sağ çıkmayan** şey paylaşılan işlemdir. Çıkarılmış sürümde ödeme akışı siparişi, stok
rezervasyonunu ve bildirimi atomik olarak yazamaz. Telafili bir saga veya nihai tutarlılık için outbox
gerekir. Aşama 4 bilinçli olarak basit sürümü korur: garantiyi hangi kod satırının kodladığını tam olarak
gösterir.

### Dürüst sonuç

Aşama 1–3 "kod başka koda nasıl bağımlı olmalı?" sorusunu yanıtladı. Aşama 4 farklı bir soruyu yanıtlar:
"hangi yetenek hangi karara ve hangi veriye sahip?". İki soru da önemlidir ve iyi bir mimari ikisini de
yanıtlar.

Modüler monolit, yalnızca terk edilmek için var olan bir basamak değildir. Birçok sistem için doğru varış
noktasıdır: tek dağıtım, gerçek sınırlar, atomik iş akışları ve organizasyon gerektirirse servislere
inandırıcı bir yol. Maliyet altyapı değil, yönetişimdir.

Aşama 3 ile Aşama 4'ü karşılaştırmanın en yararlı sonucu, bir sınırın klasör olmadığını görmektir. Sınır bir
sözleşme, bir sahiplik kuralı, bir işlem kararı ve bunlardan biri ihlal edildiğinde düşen bir testtir.

---

## 24. İleri Düzey Öğrenme Alıştırmaları

1. **Sözleşme kuralını bozun.** `ordering/service.py` içine
   `from app.modules.catalog.service import ProductService` ekleyin ve mimari paketin düştüğünü görün.
   Sonra aynı çağrıyı `Catalog` üzerinden yönlendirin. Hangi testin hangi dosyayı bildirdiğini kaydedin.
2. **Veri sahipliğini bozun.** `ordering_order_items` içine `ForeignKey("catalog_products.id")` ekleyin ve
   metadata testlerini çalıştırın. Hata iletisi neden iki modülü de anıyor?
3. **İşlemi bozun.** `OrderingService.checkout()` içine `self.session.commit()` ekleyin ve ret ile
   yetersiz stok testlerini çalıştırın. Tam olarak hangi assert'in değiştiğini ve nedenini açıklayın.
4. **Bir modül ekleyin.** `contract.py`, `domain.py`, `models.py`, `repository.py` ve `service.py` içeren
   minimal bir `reviews` modülü uygulayın. `reviews_entries` tablosuna sahip olmalı, `product_id` ve
   `customer_id` değerlerini düz tam sayı olarak referans almalı ve `add_review` / `list_reviews`
   sunmalıdır. Sonra `composition.py`, `schema.py` ve mimari testin modül listesine ekleyin. İlk ne bozuldu?
5. **Bir modülü kâğıt üzerinde çıkarın.** `notifications` seçin. Taşınacak her dosyayı, tabloyu,
   yapılandırma değerini ve testi listeleyin. Hangi paylaşılan çekirdek tipleri kopyalanmalı, hangileri
   istemci olmalı?
6. **Senkron bildirimi olayla değiştirin.** API'yi aynı tutun, ama siparişi bildirim yazılmadan önce
   döndürün. Sistemin hangi yeni duruma ihtiyacı var ve süreç iki yazım arasında ölürse ne olur?
7. **Sözleşmeyi sürümleyin.** `ProductSnapshot` içine `version: int` ekleyin ve kaç çağrı yerinin etkilendiğini
   görün. Sonra sürümün anlık görüntüde mi yoksa API yolunda mı olması gerektiğine karar verin.
8. **Paylaşılan çekirdeği küçültün.** `app/shared` içinden bir tipi kaldırın ve ona ihtiyaç duyan modüle
   modüle özgü bir kopya koyun. Hangi tipi taşımak en kolaydı ve neden?
9. **Grafiği bozmadan modüller arası okuma ekleyin.** Sipariş yanıtı müşterinin adını içermelidir.
   Zenginleştirme nerede yaşar: ordering servisi, HTTP kenarı veya yeni bir okuma modeli? Her seçeneğin
   bağlaşımını karşılaştırın.
10. **Modül grafiğini test edin.** `catalog` ile `ordering` arasında geçici bir içe aktarma döngüsü ekleyin ve
    `test_module_dependency_graph_is_acyclic` hatasını görün. Sonra kaldırın ve paketin yeşil olduğunu
    doğrulayın.
11. **İkinci bir veritabanı şeması ekleyin.** `catalog_products` tablosunu ayrı bir SQLite dosyasına veya
    PostgreSQL şemasına taşıyın ve katalog deposunu uyarlayın. Ne bozulur: işlem, testler veya sözleşme?
12. **İdempotency ekleyin.** Ödeme akışı istemci tarafından verilen bir anahtar kabul etsin ve yeniden denemede
    aynı siparişi döndürsün. Anahtarın sahibi hangi modül: ordering, customers veya kenar? Benzersiz kısıt
    neyi korur?
13. **Kısmi başarısızlığı simüle edin.** Notifications servisinin sipariş eklendikten sonra hata fırlatmasını
    sağlayın ve geri almayı gözlemleyin. Sonra bildirimleri işlemin dışına taşıyın ve yeni hata modunu
    açıklayın.
14. **Sınırları ölçün.** `pytest --durations` kullanın ve Aşama 1–4 paketlerini karşılaştırın. Hangi aşamanın
    testleri en yavaş ve bu maliyet sınır kanıtı mı yoksa entegrasyon kanıtı mı satın alıyor?
15. **Sonraki adımı tasarlayın.** Aşama 5 değişikliğini çizin: hangi çağrı mesaj olur, hangi kısım senkron
    kalır ve bildirim beklemedeyken API ne döndürmelidir. Çizimi sonraki aşamaya getirin ve uygulamayla
    karşılaştırın.

---

## Buradan Başlayın

← [Aşama 3 — Altıgen Mimari](../03-hexagonal-architecture/README.tr.md) · [English](README.md)

→ [Aşama 5 — Olay Tabanlı Mimari](../05-event-driven/README.tr.md) ·
[English](../05-event-driven/README.md)
