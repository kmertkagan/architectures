# Aşama 5 — Olay Güdümlü Mimari

**FastAPI, SQLAlchemy, Pydantic, SQLite ve RabbitMQ** ile geliştirilmiş eğitim amaçlı bir
**E-Ticaret / Sipariş Yönetimi API'si**.

Bu, Yazılım Mimarisi Öğrenme Laboratuvarı'nın beşinci uygulamasıdır. Aşama 4, tek bir sürecin
uygulanabilir sözleşmelere ve tek bir atomik istek işlemine sahip dört gerçek iş modülü
barındırabildiğini kanıtladı. Aşama 5 aynı dört modülü ve aynı HTTP sözleşmesini korur, ardından iş
akışının bir parçasını bu işlemden çıkarır:

> Başarılı bir ödeme akışı siparişi yazmaya ve stoğu atomik olarak rezerve etmeye devam eder. Onay
> e-postası artık ödeme akışı isteği tarafından yazılmaz. Sipariş modülü, veritabanı commit'inden
> sonra bir `OrderPlaced` entegrasyon olayı yayınlar ve bir tüketici bildirimi kendi işlemi içinde
> yazar.

Bu tek değişiklik, aşamanın merkezî ödünleşimini ortaya çıkarır:

```text
Önce: tek işlem                   Sonra: iki işlem, bir olay
--------------------              ----------------------------------
sipariş + stok + bildirim         sipariş + stok  --commit-->  olay  -->  bildirim
ya hepsi commit ya hepsi geri     bugün atomik                zamanla tutarlı
```

Varsayılan arka uç bir **bellek içi olay veriyoludur**; böylece testler ve bir dizüstü bilgisayar
hiçbir altyapı olmadan çalışır. `BROKER_BACKEND=rabbitmq` ayarı `pika` ve `python -m app.worker`
üzerinden gerçek bir aracıya geçer.

API yüzeyi Aşama 1–4 ile bilinçli olarak aynıdır: **14 yolda 19 işlem**. Aşama 1 için yazılmış bir
istemci burada da çalışır. Değişen şey, API'nin arkasındaki mimaridir.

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

Bu kurallar Aşama 1–4 ile bilinçli olarak aynıdır. Aynı kalmaları karşılaştırmayı adil kılan şeydir.

1. **Para kesindir.** Tam sayı sent olarak saklanır, `Decimal` olarak sunulur.
2. **Sipariş geçmişi değişmezdir.** Sipariş satırları ürün adını ve birim fiyatı dondurur.
3. **Sepet niyettir, rezervasyon değildir.** Stok yalnızca ödeme akışında rezerve edilir.
4. **Fazla satış imkânsızdır.** Stok rezervasyonu katalog modülünde atomiktir.
5. **Reddedilen ödeme stok tüketmemelidir.** Stok, yanıt oluşturulmadan önce serbest bırakılır.
6. **İptal bir kez olur.** Stoğu geri yükler ve başarılı ödemeyi tam olarak bir kez iade eder.
7. **Karşılama bir durum makinesidir.** `CONFIRMED → SHIPPED → DELIVERED`; iptal, envanter ve finansal
   yan etkileri olduğu için ayrı bir işlemdir.
8. **İstemci asla fiyat veya toplam göndermez.** Sunucu hesaplar.

### Ödeme simülasyon kuralı

Gerçek bir ödeme geçidi yoktur. `0002` ile biten her kart numarası reddedilir; diğer her şey onaylanır:

```text
4242 4242 4242 4242  -> onaylandı
4000 0000 0000 0002  -> reddedildi
```

### Bu aşamada yeni olan ne?

| Eklenti | Neden var |
|---|---|
| Entegrasyon olayı sözlüğü | `OrderPlaced` ve `OrderCancelled` paylaşılan olgulardır, modül içi nesneler değildir. |
| `EventCollector` | Bir istek çalışırken olayları kaydeder; bileşim kökü bunları commit'ten sonra yayınlar. |
| Yayıncı ve abone portları | Uygulama `pika` veya bir test veriyoluna değil, bir soyutlamaya bağlıdır. |
| Bellek içi olay veriyolu | Testler ve yerel çalıştırmalar için sıfır altyapıyla deterministik varsayılan. |
| RabbitMQ adaptörü | Kalıcı topic exchange, kalıcı kuyruk ve manuel onaylarla gerçek aracı yolu. |
| Bildirim tüketicisi | Bildirimler modülü artık kendi işlemi içinde olaylar tarafından yönlendirilir. |
| Bağımsız worker | `BROKER_BACKEND=rabbitmq` iken `python -m app.worker` olayları tüketir. |
| Commit sonrası yayınlama | Sipariş işlemi, herhangi bir olay yayınlanmadan önce commit edilir. |
| Zamanla tutarlılık | Bildirim ödeme akışı yanıtından sonra görünebilir; API bunu açıkça söyler. |
| Mesajlaşma sınırı testleri | Modüller olay DTO'larını paylaşabilir ama asla bir aracı adaptörünü paylaşamaz; `pika`'yı yalnızca bir dosya içe aktarır. |

### Kapsam sınırları

Bilinçli olarak yok:

- kimlik doğrulama ve yetkilendirme,
- Docker / Compose / Kubernetes,
- işlemsel outbox tablosu (Aşama 8),
- idempotency deposu (Aşama 8),
- yeniden denemeler, ölü mektup kuyrukları ve zehirli mesaj yönetimi,
- yayıncı onayları (publisher confirms), tüketici grupları ve aracı kümelemesi,
- Kafka, Redis Streams veya bulut mesajlaşması,
- gerçek ödeme veya e-posta sağlayıcısı,
- dağıtık işlemler veya saga'lar (Aşama 8),
- Alembic göçleri (şemayı `create_all()` kurar),
- Redis, önbellekleme ve okuma modelleri.

Bunlar sonraki aşamalara aittir. Bu aşama tek bir dersi izole eder: **bir iş işlemi ile bir bildirim
teslimatı iki farklı tutarlılık sınırıdır ve olay, ikisi arasındaki dikiştir.**

---

## 2. Bu Mimari / Desen Hangi Sorunu Çözer?

Aşama 4'ün gerçek bir avantajı vardı: tek istek, tek oturum, tek commit. Ödeme akışı siparişi yazıyor,
stoğu rezerve ediyor, ödemeyi kaydediyor ve bildirimi atomik olarak ekliyordu. Bir şey başarısız olursa
her şey geri alınıyordu. Bu güçlü bir garantidir ve bir monolitin tam olarak kullanması gereken şeydir.

Aynı zamanda, bildirim ayrı bir kaygı hâline geldiği anda doğru olmaktan çıkan bir garantidir.

### Sorun 1: eşzamanlı yan etkiler kritik yolu uzatır

Aşama 4'te müşterinin ödeme akışı isteği, bildirim satırının eklenmesini bekler. Bugün bu tek bir yerel
`INSERT`'tir. Gerçekçi bir sistemde bu bir SMTP çağrısı, bir push sağlayıcısı veya bir webhook olurdu.
Bunu isteğin içinde yapmak şu anlamlara gelir:

- HTTP yanıtı, en yavaş yan etki kadar yavaştır;
- üçüncü taraf kesintisi bir ödeme akışı kesintisi hâline gelir;
- bir yeniden deneme aynı e-postayı iki kez gönderebilir;
- işlem, süreç ağla konuşurken açık kalır.

Bir veritabanı işlemi, kaçınılabiliyorsa ağ G/Ç'si içermemelidir.

### Sorun 2: çift yazma sorunu

Naif düzeltme caziptir:

```python
self.orders.save(order)
self.session.commit()

requests.post("https://mail.example.com/send", json=payload)
```

Artık ikisinin de başarılı olması gereken iki yazma vardır: veritabanı ve e-posta sağlayıcısı. Süreç
ikisi arasında ölürse sipariş vardır ve e-posta kaybolur. E-posta çağrısı körü körüne yeniden denenirse
müşteri aynı e-postayı iki kez alabilir. İki sistem arasında paylaşılan bir işlem yoktur.

Bu **çift yazma sorunudur** ve doğrudan olay yayınlama da aynı şekle sahiptir:

```text
commit(sipariş)  ->  süreç ölür  ->  publish(olay) asla olmaz
```

Aşama 5, bu sorunun bir yarısını görünür kılmak için bilinçli olarak kabul eder. Sipariş, olay
yayınlanmadan önce dayanıklıdır; yayınlama başarısız olursa bildirim kaybolur. Aşama 8'in outbox'ı,
olayı iş verisiyle aynı veritabanı işlemine yazarak bu boşluğu kapatır.

### Sorun 3: tüketici bağımsız evrilemez

Ordering, `Notifications`'ı içe aktarıp doğrudan `send_order_created()` çağırırsa iki modül birlikte
derlenir. Yeni bir tüketici — analitik, sahtekârlık tespiti, bir depo projeksiyonu — ordering'i
düzenlemek anlamına gelir. Üretici her tüketiciyi bilir ve her tüketicinin hatası üreticinin hatasıdır.

Bir olay bu bağımlılığı tersine çevirir. Ordering bir olgu belirtir: "bu sipariş verildi." Kimin
dinlediğini bilmez. Notifications ilgilendiği için abone olur. Gelecekteki bir tüketici, ordering
modülüne dokunmadan abone olur.

### Sorun 4: modül sınırları süreç sınırları değildir

Aşama 4 modülleri tek bir süreç içinde gerçek kıldı. Ancak aralarındaki çağrılar hâlâ tek bir
SQLAlchemy oturumu üzerinde eşzamanlı metot çağrılarıdır. Servislere çıkarma, yalnızca bir taşıma değil,
her modüller arası çağrının yeniden yazılması olurdu.

Entegrasyon olayı, çıkarmadan sağ çıkan şekildir. `OrderPlaced`, bildirimin ihtiyaç duyduğu her şeyi zaten
JSON olarak serileştirilmiş hâlde içerir. Tüketiciyi başka bir sürece taşımak taşımayı değiştirir,
yükü veya üreticinin kodunu değiştirmez.

### Sorun 5: eşzamansız davranışın test edilebilir olması için bir dikiş gerekir

Servis doğrudan bir aracıyı çağırırsa testlerin bir aracıya ihtiyacı olur. Servis bir SMTP sunucusunu
çağırırsa testlerin bir posta sunucusuna ihtiyacı olur. Kod, hata yönetiminin en çok önemli olduğu
noktada tam olarak test edilemez hâle gelir.

Aşama 5 iki küçük port sunar — `EventPublisher` ve `EventSubscriber` — ve istek içinde bir
`EventCollector`. Varsayılan adaptör deterministik ve bellek içidir. Böylece testler RabbitMQ kurmadan
hem başarı hem de hata yolunu doğrulayabilir.

### Bu aşamanın önlemek için var olduğu anti-desen

```python
# BUNU YAPMAYIN: veritabanı işlemi hâlâ açıkken yayınlayın.
# Bir geri alma, aracıda hiç var olmamış bir sipariş için olay bırakır
# ve bir aracı kesintisi geçerli bir ödeme akışını başarısız hâle getirir.
self.session.add(order)
self.channel.basic_publish(
    exchange="orders",
    routing_key="order.placed",
    body=json.dumps(payload),
)
self.session.commit()
```

Yayınlama **commit'ten sonra** olmalıdır, asla öncesinde değil:

```python
self.session.add(order)
self.session.commit()
self.channel.basic_publish(
    exchange="orders",
    routing_key="order.placed",
    body=json.dumps(payload),
)
```

Commit'ten sonra yayınlamak tam bir çözüm değildir — en küçük dürüst olandır. Hayalet olayları
önler; kaybolan olayları önlemez. Outbox'un sonra var olmasının nedeni budur.

### Olay güdümlü aşama neyi değiştirir?

| Konu | Aşama 4 | Aşama 5 |
|---|---|---|
| Bildirim tetikleyicisi | Doğrudan sözleşme çağrısı | `OrderPlaced` entegrasyon olayı |
| Bildirim işlemi | Siparişle aynı | Kendi işlemi |
| İş atomikliği | Sipariş, stok, ödeme, bildirim | Yalnızca sipariş, stok, ödeme |
| Bildirim zamanlaması | Yanıttan önce | Commit'ten sonra, muhtemelen daha sonra |
| Ordering'in bağımlılığı | `Notifications` sözleşmesi | Paylaşılan olay sözlüğü |
| Tüketici bilgisi | Derleme zamanı metot çağrısı | Çalışma zamanı aboneliği |
| Hata modu | Her şey geri alınır | Sipariş yaşar; bildirim kaybolabilir |
| Aracı gereksinimi | Yok | İsteğe bağlı (varsayılan bellek, gerçek için RabbitMQ) |
| Yeni test yüzeyi | Sözleşme davranışı | Olay zarfı, yönlendirme, commit sırası, hata |
| Çıkarmaya hazırlık | Sözleşmeler hizalı | Sözleşmeler ve mesaj yükleri hizalı |

Mesele Aşama 4'ün yanlış olduğu değildir. Aşama 4'ün atomikliği doğru varsayılandı. Aşama 5, bunun bir
kısmından vazgeçmenin maliyetini ve bir sistemin bunu neden bilerek yaptığını gösterir.

---

## 3. Mimari Nedir?

Aşama 5 hâlâ **dört iş modülüne sahip tek bir API sürecidir**. Bir mesajlaşma katmanı ve isteğe bağlı bir
worker süreci ekler. Modüller servis hâline gelmez; yalnızca bildirim teslimatı eşzamansız hâle gelir.

### Şekil

| Parça | İçerir | Şunlara bağlı olabilir |
|---|---|---|
| **HTTP kenarı** (`app/api`) | Router'lar, Pydantic şemaları, hata eşleme, `get_scope` | Modül sözleşmeleri, paylaşılan çekirdek, bileşim tipleri |
| **Modül sözleşmesi** | Protokol, dondurulmuş anlık görüntüler, genel enum'lar | Paylaşılan çekirdek ve standart kütüphane |
| **Modül servisi** | Sözleşme uygulaması, orkestrasyon, olay toplama | Kendi domain/deposu, diğer modüllerin sözleşmeleri, `app.messaging.events` |
| **Modül domain'i** | Varlıklar, değer nesneleri, kurallar | Paylaşılan çekirdek ve kendi sözleşme sözlüğü |
| **Modül deposu** | SQLAlchemy sorguları, eşleme, `flush()` | Kendi domain'i ve modelleri |
| **Modül modelleri** | Yalnızca o modülün tablo tanımları | Paylaşılan `Base` ve zaman damgası yardımcıları |
| **Olay sözlüğü** (`app/messaging/events.py`) | `OrderPlaced`, `OrderCancelled`, `EventCollector`, JSON dönüşümü | Yalnızca standart kütüphane |
| **Aracı portları** (`app/messaging/broker.py`) | `EventPublisher`, `EventSubscriber`, `EventPublishError` | Olay sözlüğü ve standart kütüphane |
| **Bellek adaptörü** (`app/messaging/memory.py`) | Eşzamanlı yayın/abone veriyolu | Aracı portları |
| **RabbitMQ adaptörü** (`app/messaging/rabbitmq.py`) | `pika` yayıncısı ve bloklayan tüketici | Aracı portları, yapılandırma, `pika` |
| **Bildirim tüketicisi** (`app/adapters/notification_events.py`) | Kendi oturumuna sahip olay-modül köprüsü | Olay sözlüğü, bildirimler modülü |
| **Worker** (`app/worker.py`) | Bağımsız RabbitMQ tüketim döngüsü | Tüketici adaptörü, bileşim kökü, RabbitMQ adaptörü |
| **Paylaşılan çekirdek** (`app/shared`) | `Money`, `Email`, hatalar, saat, `PageResult`, `UNSET`, `Base` | Yalnızca standart kütüphane ve SQLAlchemy primitifleri |
| **Bileşim kökü** (`app/composition.py`) | `Application`, `AppScope`, modül kablolaması, commit sonrası yayınlama | Her modül; tüm somut servisleri bilen tek yer |

### Tek cümlede olay akışı

Ordering servisi `OrderPlaced` olayını bir `EventCollector`'a kaydeder; `get_scope` siparişi ve stoğu
commit eder; `AppScope.commit` ardından collector'ı boşaltır ve her olayı yapılandırılmış yayıncıya
verir; bellek veriyolu bildirim tüketicisini hemen çağırır, RabbitMQ ise olayı `app.worker`'a teslim
eder; tüketici **yeni bir oturum** açar, bildirimi yazar, commit eder ve ancak ondan sonra mesajı onaylar.

### Kurallar

1. **Önce iş verisini commit edin.** İşlem commit edilmeden hiçbir olay yayınlanmaz.
2. **Servis olguları kaydeder; asla bir aracıyla konuşmaz.** Ordering yalnızca `EventCollector`'a ekler.
3. **Olaylar dondurulmuş, serileştirilebilir olgulardır.** Geçmiş zamanda adlandırılırlar ve bir
   tüketicinin ihtiyaç duyduğu her şeyi içerirler.
4. **Tüketici kendi işleminin sahibidir.** Kendi oturumunu açar ve yazdıktan sonra commit eder.
5. **Modüller yalnızca `app.messaging.events` içe aktarabilir.** Bir aracı adaptörünü içe aktaramazlar.
6. **`pika`'yı yalnızca RabbitMQ adaptörü içe aktarır.**
7. **İş yazımı atomik kalır.** Sipariş, stok ve ödeme hâlâ tek bir istek işlemini paylaşır.
8. **Bellek arka ucu testler ve yerel çalıştırmalar içindir; RabbitMQ gerçek taşımadır.**
9. **API yüzeyi değişmez.** Teslimat semantiği değişir; HTTP sözleşmesi değişmez.
10. **Commit'ten sonra yayınlamak bilinçlidir.** Hayalet olayları önler. Kaybolan olayları önlemez; bu
    boşluk adlandırılır, test edilir ve Aşama 8'e bırakılır.

### Her parça ne bilir?

**Ordering modülü**

- Sepetlerin, siparişlerin ve ödemelerin sahibidir.
- Müşterileri ve katalogu sözleşmeleri üzerinden okur.
- Başarılı ödeme akışında `OrderPlaced`, iptalde `OrderCancelled` ekler.
- Bildirimler sözleşmesini, `pika`'yı veya herhangi bir aracı adaptörünü içe aktarmaz.
- Hâlâ asla commit etmez.

**Bildirimler modülü**

- Sözleşme, domain, depo ve servise sahip küçük bir modül olmaya devam eder.
- Servisi simüle edilmiş bir e-postayı oluşturur ve kalıcılaştırır.
- Artık ordering tarafından değil, bir adaptör tarafından çağrılır.
- Hâlâ asla commit etmez.

**Olay sözlüğü**

- Tel şeklini ve desteklenen olay tiplerini tanımlar.
- `to_message` / `from_message`'ın sahibidir, böylece taşıma asla bir format icat etmez.
- İstek kapsamlı hazırlık alanı olan `EventCollector`'ın sahibidir.

**Aracı portları**

- Bileşim kökünün ve worker'ın ihtiyaç duyduğu şeyleri tanımlar: yayınla, abone ol, kapat.
- "Veritabanı commit etti ama olay edemedi" anlamına gelen `EventPublishError`'ı tanımlar.

**Bellek adaptörü**

- Testler ve yerel kullanım için varsayılan.
- `publish` içinde eşzamanlı teslim eder.
- Doğrulamalar için bir `published` listesi tutar.
- İşleyicileri olay tipine göre abone eder.

**RabbitMQ adaptörü**

- Kalıcı bir topic exchange bildirir.
- Kararlı bir `message_id` ile kalıcı JSON mesajları yayınlar.
- Worker'da kalıcı bir kuyruğu yönlendirme anahtarlarına bağlar.
- İşleyici commit ettikten sonra onaylar; hatada requeue olmadan nack eder.

**Bildirim tüketicisi**

- `OrderPlaced`'i `ORDER_CREATED`, `OrderCancelled`'ı `ORDER_CANCELLED` olarak eşler.
- `Application.new_session`'dan yeni bir oturum açar.
- `NotificationService` üzerinden yazar ve commit eder.
- Bellek veriyoluna bileşim kökü tarafından, RabbitMQ'ya worker tarafından bağlanır.

**Bileşim kökü**

- Modülleri, saati, geçidi ve yayıncıyı kablolar.
- Tüketiciler ve istek dışı işler için `new_session()` sağlar.
- `AppScope.commit` içinde commit sonrası yayınlamayı uygular.
- Arka uç bellek veriyolu olduğunda bildirim tüketicisini abone eder.

**HTTP kenarı**

- Şekil olarak değişmez.
- Hâlâ işlem başına bir sözleşme çağrısı, varlık kontrolü için iki çağrı yapar.
- Bildirimin henüz var olup olmadığını bilmez.

### Bilinçli basitleştirmeler

| Basitleştirme | Neden | Üretim sistemi ne yapardı |
|---|---|---|
| Varsayılan olarak bellek içi veriyolu | Sıfır altyapı, deterministik testler | Her ortamda gerçek bir aracı |
| Commit sonrası doğrudan yayınlama | Çift yazma boşluğunu görünür kılar | İşlemsel outbox artı bir aktarıcı |
| Idempotency deposu yok | Olay yolunu küçük tutar | Tüketicide `event_id` ile tekilleştirme |
| Yeniden deneme veya ölü mektup kuyruğu yok | Hata semantiği açık kalır | Yeniden deneme politikası, DLQ, uyarı, tekrar oynatma araçları |
| Yayıncı onayı yok | Laboratuvar için bloklayan yayın yeterli | `confirm_delivery` ve yeniden deneme döngüsü |
| Olay sürümlemesi yok | Bir üretici ve bir tüketici | Sürümlü zarf ve hoşgörülü okuyucular |
| Tüketici başına bir kalıcı kuyruk | Laboratuvarda bir tüketici var | Tüketici grubu başına bir kuyruk |
| Manuel ayrıştırmalı JSON | Tel formatı incelenebilir kalır | Şema kayıt defteri veya Avro/Protobuf |
| Tek SQLite veritabanı | Laboratuvar sunucusuz çalışmalı | PostgreSQL artı servis başına veritabanı |
| Göçler yerine `create_all()` | Şema evrimi bu aşamanın dersi değil | Modül başına sürümlü Alembic |

Bunlar en iyi uygulamalar değil, etiketlenmiş basitleştirmelerdir.

### WHY / WHAT / HOW / WHEN

| Soru | Bu aşamanın cevabı |
|---|---|
| **WHY (Neden)** | Kritik olmayan bir yan etkiyi ödeme akışı işleminden çıkarmak ve derleme zamanı bağımlılığını süreç sınırını aşabilen bir olayla değiştirmek için. |
| **WHAT (Ne)** | Dört modül, tek paylaşılan olay sözlüğü, bellek ve RabbitMQ adaptörleri olan bir yayıncı portu, kendi işlemine sahip bir bildirim tüketicisi ve isteğe bağlı bir worker. |
| **HOW (Nasıl)** | Olayları istek kapsamlı bir collector'a kaydet, veritabanını commit et, commit sonrası yayınla, yeni bir oturumla tüket, tüketici commit ettikten sonra onayla. |
| **WHEN (Ne zaman)** | Bir iş akışının gecikebilen, yeniden denenebilen veya başka bir ekibe ait olabilecek bir yan etkisi olduğunda ya da gelecekte servislere çıkarma olasıysa. |

---
## 4. Mimari Diyagramı

### Bir API süreci, isteğe bağlı bir aracı, isteğe bağlı bir worker

```mermaid
flowchart TB
    subgraph API["API süreci - app/main.py"]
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

        subgraph Messaging["Mesajlaşma - app/messaging"]
            E["events.py<br/>OrderPlaced, OrderCancelled, EventCollector"]
            P["broker.py<br/>EventPublisher, EventSubscriber"]
            M["memory.py<br/>InMemoryEventBus"]
            Q["rabbitmq.py<br/>RabbitMQEventBus (pika)"]
        end

        CR["Bileşim kökü - app/composition.py<br/>AppScope.commit: DB commit, sonra yayınla"]
        SK["Paylaşılan çekirdek - app/shared<br/>Money, Email, hatalar, saat, Base"]
        DB[("SQLite<br/>tek veritabanı, önekli tablolar")]

        R --> S
        R --> D
        D --> C
        D --> K
        D --> O
        D --> N
        O --> C
        O --> K
        O --> E
        CR --> D
        CR --> P
        P --> M
        P -. "BROKER_BACKEND=rabbitmq" .-> Q
        C --> DB
        K --> DB
        O --> DB
        N --> DB
        C --- SK
        K --- SK
        O --- SK
        N --- SK
    end

    subgraph Worker["İsteğe bağlı worker - python -m app.worker"]
        W["tüketim döngüsü<br/>prefetch 1, manuel onay"]
        NC["NotificationEventConsumer<br/>kendi oturumu, kendi commit'i"]
        W --> NC
    end

    subgraph Broker["RabbitMQ - isteğe bağlı"]
        EX{{"topic exchange<br/>ecommerce.events"}}
        QU[["kalıcı kuyruk<br/>ecommerce.notifications"]]
        EX --> QU
    end

    Q -- "publish routing_key=event_type" --> EX
    QU -- "teslim" --> W
    M -. "süreç içi abonelik" .-> NC
```

Varsayılan bellek arka ucunda tüketici API sürecinin içinde yaşar ve aracı ile worker kullanılmaz.
`BROKER_BACKEND=rabbitmq` ile API RabbitMQ'ya yayınlar ve worker tüketir. **Üretici kodu her iki durumda
da aynıdır**: ordering collector'a bir olay ekler ve `AppScope.commit` `EventPublisher.publish` çağırır.

### Yayınlama commit'ten sonra gerçekleşir

```mermaid
sequenceDiagram
    autonumber
    participant Client as İstemci
    participant Router as Orders router
    participant Scope as AppScope
    participant Ordering as OrderingService
    participant DB as SQLAlchemy oturumu
    participant Collector as EventCollector
    participant Bus as EventPublisher
    participant Consumer as NotificationEventConsumer

    Client->>Router: POST /customers/1/orders
    Router->>Scope: get_scope oturum oluşturur
    Router->>Ordering: checkout(...)
    Ordering->>DB: sipariş, ödeme INSERT; stok rezerve et
    Ordering->>Collector: add(OrderPlaced)
    Note over Collector: olay yalnızca hazırlanır, asla yayınlanmaz
    Ordering-->>Router: CheckoutResult(declined=False)
    Router-->>Client: yanıt oluşturulur (201)
    Scope->>DB: sipariş + stok + ödeme COMMIT
    Scope->>Collector: drain()
    Scope->>Bus: publish(OrderPlaced)
    alt bellek arka ucu
        Bus->>Consumer: handler(olay)
        Consumer->>DB: yeni oturum + bildirim COMMIT
    else RabbitMQ arka ucu
        Bus->>Bus: exchange'e kalıcı mesaj
        Note over Bus: worker daha sonra tüketir ve bildirimi commit eder
    end
```

Sipariş, olay var olmadan önce dayanıklıdır. Bir geri alma asla yayınlamaz, çünkü `commit()`'e
ulaşılmaz. Tersi — commit başarılı olur ve yayınlama başarısız olur — mümkündür ve bilinçlidir.

### Modül ve olay bağımlılık grafiği

```mermaid
flowchart TB
    API["HTTP kenarı<br/>app/api"]
    CUS["customers<br/>hesaplar"]
    CAT["catalog<br/>ürünler ve stok"]
    ORD["ordering<br/>sepetler, siparişler, ödemeler"]
    NOT["notifications<br/>mesajlar"]
    EV["app.messaging.events<br/>paylaşılan olay sözlüğü"]
    PUB["app.messaging.broker<br/>yayıncı portu"]
    MEM["app.messaging.memory<br/>InMemoryEventBus"]
    RMQ["app.messaging.rabbitmq<br/>RabbitMQEventBus"]
    CONS["app.adapters.notification_events<br/>tüketici adaptörü"]
    SK["paylaşılan çekirdek"]

    API --> CUS
    API --> CAT
    API --> ORD
    API --> NOT

    ORD --> CUS
    ORD --> CAT
    ORD --> EV

    CONS --> EV
    CONS --> NOT
    PUB --> EV
    MEM --> PUB
    RMQ --> PUB
    MEM -. "abone olur" .-> CONS

    CUS --- SK
    CAT --- SK
    ORD --- SK
    NOT --- SK
    EV --- SK
```

Oklar "bağımlıdır" anlamına gelir. Ordering'in artık bildirimlere bir kenarı yoktur. Her iki taraf da
paylaşılan olay sözlüğüne bağımlıdır; bu, tüketicinin daha sonra başka bir sürece taşınmasını sağlayan
bağımlılık tersine çevirmesidir. Mimari testi, modüllerin mesajlaşma paketinden yalnızca
`app.messaging.events` içe aktarmasını zorunlu kılar.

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

Aşama 5'te **yeni tablo yoktur**. Olay collector'ı bellekte yaşar ve bildirim hâlâ
`notifications_entries` içinde saklanır. Outbox tablosu yeni bir kalıcılık kaygısı olurdu; Aşama 8'e
aittir. Bu yokluk kendi başına bir derstir: doğrudan yayınlama tasarımının, aracıya ulaşamayan bir olay
için dayanıklı hiçbir kaydı yoktur.

---

## 5. Klasör Yapısı

```text
05-event-driven/
├── app/
│   ├── shared/                             # küçük sözlük; modül bilgisi yok
│   │   ├── errors.py                       # AppError, ValidationError, NotFoundError, ConflictError
│   │   ├── money.py                        # Money, Email
│   │   ├── pagination.py                   # PageResult[T]
│   │   ├── updates.py                      # PATCH semantiği için UNSET sentinel'i
│   │   ├── clock.py                        # Clock Protokolü
│   │   ├── health.py                       # HealthProbe Protokolü
│   │   └── database.py                     # Base, UTCDateTime, TimestampMixin, build_engine
│   │
│   ├── messaging/                          # Aşama 5'te YENİ
│   │   ├── events.py                       # OrderPlaced, OrderCancelled, EventCollector, JSON
│   │   ├── broker.py                       # EventPublisher, EventSubscriber, EventPublishError
│   │   ├── memory.py                       # InMemoryEventBus (varsayılan)
│   │   └── rabbitmq.py                     # pika kullanan RabbitMQEventBus
│   │
│   ├── modules/
│   │   ├── customers/
│   │   │   ├── contract.py                 # Customers Protokolü + CustomerSnapshot
│   │   │   ├── domain.py                   # Customer varlığı
│   │   │   ├── models.py                   # customers_accounts
│   │   │   ├── repository.py               # müşteri sorguları
│   │   │   └── service.py                  # sözleşme uygulaması
│   │   ├── catalog/
│   │   │   ├── contract.py                 # Catalog Protokolü + ProductSnapshot
│   │   │   ├── domain.py                   # Product varlığı
│   │   │   ├── models.py                   # catalog_products
│   │   │   ├── repository.py               # ürün sorguları + atomik stok
│   │   │   └── service.py
│   │   ├── ordering/
│   │   │   ├── contract.py                 # Ordering Protokolü + anlık görüntüler + enum'lar
│   │   │   ├── domain.py                   # Cart, Order, OrderItem, Payment
│   │   │   ├── rules.py                    # izin verilen karşılama geçişleri
│   │   │   ├── payments.py                 # PaymentGateway portu + PaymentResult
│   │   │   ├── models.py                   # ordering_* tabloları
│   │   │   ├── repository.py               # sepet, sipariş, ödeme depoları
│   │   │   └── service.py                  # ödeme akışı, iptal, olay toplama
│   │   └── notifications/
│   │       ├── contract.py                 # Notifications Protokolü + OrderEmail
│   │       ├── domain.py                   # Notification varlığı
│   │       ├── models.py                   # notifications_entries
│   │       ├── repository.py
│   │       └── service.py
│   │
│   ├── adapters/                           # küçük güdümlü adaptörler
│   │   ├── clock.py                        # SystemClock
│   │   ├── payments.py                     # SimulatedPaymentGateway
│   │   ├── health.py                       # DatabaseHealthProbe
│   │   └── notification_events.py          # YENİ: olay tüketicisi, kendi oturumu + commit
│   │
│   ├── api/                                # HTTP kenarı, şekil olarak değişmez
│   │   ├── routers/                        # customers, products, carts, orders, notifications, health
│   │   ├── schemas/                        # Pydantic istek ve yanıt modelleri
│   │   ├── dependencies.py                 # get_application, get_scope
│   │   └── errors.py                       # tek HTTP hata zarfı
│   │
│   ├── composition.py                      # Application, AppScope, commit sonrası yayınlama
│   ├── config.py                           # aracı arka ucu ve URL dahil ayarlar
│   ├── main.py                             # FastAPI fabrikası
│   ├── schema.py                           # her modülün tablolarını kaydeder
│   └── worker.py                           # YENİ: bağımsız RabbitMQ tüketicisi
│
├── tests/
│   ├── domain/                             # saf varlık ve değer nesnesi testleri
│   ├── modules/                            # istek kapsamında sözleşme düzeyi servis testleri
│   ├── api/                                # HTTP sözleşmesi, hata zarfı, OpenAPI eşitliği
│   ├── test_architecture.py                # sınır, sahiplik, işlem ve mesajlaşma korumaları
│   ├── test_messaging.py                   # YENİ: olaylar, veriyolu, commit sonrası yayınlama, hata
│   ├── conftest.py                         # engine, application, scope, client, event_bus fixture'ları
│   └── fakes.py                            # FakeClock, FakePaymentGateway, FailingEventPublisher
│
├── .env.example
├── requirements.txt
├── pytest.ini
├── README.md
└── README.tr.md
```

Ağaç tam olarak yedi uygulama dosyası büyüdü: dört yeni mesajlaşma modülü artı `__init__.py`,
`app/worker.py` ve `app/adapters/notification_events.py`. Hiçbir modül klasörü şekil değiştirmedi.
Aşamanın amacı budur: kesişen bir teslimat mekanizması her modülün içine değil, modül grafiğinin
kenarına eklendi.

---

## 6. Kullanılan Teknolojiler

| Teknoloji | Hedef sürüm | Bu aşamadaki rolü |
|---|---|---|
| Python | 3.12+ | Dil ve çalışma zamanı |
| FastAPI | 0.115+ | HTTP kenarı, bağımlılık enjeksiyonu, OpenAPI |
| SQLAlchemy | 2.0+ | ORM, oturum, koşullu stok güncellemeleri |
| Pydantic | 2.8+ | İstek/yanıt doğrulama ve ayarlar |
| SQLite | Standart kütüphane | Tek veritabanı, önekli tablolar |
| Pytest | 8.3+ | Test paketi |
| httpx / Starlette TestClient | Güncel | HTTP düzeyi testler |
| `pika` | 1.3+ | RabbitMQ yayıncısı ve bloklayan tüketici |
| RabbitMQ | 3.x+ (isteğe bağlı) | `BROKER_BACKEND=rabbitmq` için gerçek aracı |

### Bilinçli olarak bulunmayan teknolojiler

| Teknoloji | Neden yok | Nereye ait |
|---|---|---|
| Docker / Compose | Laboratuvar doğrudan ana makinede çalışır | Dağıtım, mimari değil |
| Kafka | Bir üretici ve bir tüketici için çok ağır | Yüksek hacimli olay akışı |
| Redis Streams | Kurulup anlatılacak bir başka aracı | Hafif akış veya önbellekleme |
| Celery | Kendi soyutlamalarına sahip bir görev kuyruğu | Arka plan iş işleme |
| Outbox tablosu | Ders doğrudan yayınlamadır | Aşama 8 |
| Idempotency deposu | Şimdilik en az bir kez teslimat kabul edilir | Aşama 8 |
| Ölü mektup kuyruğu | Hata yönetimi bilinçli olarak asgari | Üretim sağlamlaştırması |
| Alembic | Yeni tablolar için `create_all()` yeterli | Şema evrimi |
| Redis önbelleği | Okumalar henüz darboğaz değil | Aşama 8 |
| Kubernetes | Bir API süreci ve bir worker yeterli | Operasyonlar |

Laboratuvar `pika`'yı kurar çünkü en küçük gerçek RabbitMQ istemcisidir. RabbitMQ'yu sizin için
**kurmez**, Docker kullanmaz ve testleri ya da varsayılan yerel modu çalıştırmak için bir aracı
gerektirmez.

---

## 7. Bu Teknolojileri Neden Seçtik?

### Neden eşzamansız bir istemci yerine `pika`?

Laboratuvarın geri kalanı eşzamanlıdır: FastAPI uç noktaları `def`'tir, SQLAlchemy senkron bir `Session`
ile kullanılır ve test istemcisi bloklayıcıdır. `pika.BlockingConnection` bu modelle uyuşur ve onay
sırasını okumayı kolaylaştırır:

```python
channel.basic_consume(queue=queue_name, on_message_callback=on_message, auto_ack=False)
channel.start_consuming()
```

Eşzamansız bir istemci (`aio-pika`) eşzamansız bir uygulamada doğru seçim olurdu, ancak bilinçli olarak
tek bir eşzamanlılık modeline sahip bir kod tabanına ikinci bir model eklerdi.

### Neden topic exchange?

Topic exchange yönlendirme anahtarına göre yönlendirir. Olay tipini yönlendirme anahtarı olarak
kullanmak okunabilir bir eşleme verir:

```text
yönlendirme anahtarı        olay
-------------------         -----
order.placed                OrderPlaced
order.cancelled             OrderCancelled
```

Fanout exchange her olayı her kuyruğa teslim ederdi. Direct exchange bugün çalışırdı ama yine de her
olay tipi için yeni bir bağlama gerekirdi. Topic exchange, `order.*` gibi desenler için üreticiyi
değiştirmeden alan bırakır.

### Neden tüketici başına bir kalıcı kuyruk?

Kuyruk bir **tüketici grubudur**: her mesaj grubun bir üyesine gider. Aynı olaylara ihtiyaç duyan ikinci
bir tüketici, aynı exchange'e bağlı kendi kuyruğunu alır. RabbitMQ'nun rekabetçi tüketicilerle pub/sub'u
ifade etme biçimi budur. Laboratuvarda bir tüketici vardır, dolayısıyla bir kuyruk vardır.

### Neden hem bellek hem RabbitMQ adaptörü?

Bellek adaptörü mimarinin oyuncak bir yedeği değil, test dikişidir. Commit sonrası davranışı
deterministik kılar:

```python
def test_checkout_publishes_order_placed_after_commit(client, event_bus) -> None:
    ...
    assert len(event_bus.published) == 1
```

RabbitMQ adaptörü aynı tasarımın süreç sınırı boyunca çalıştığını kanıtlar. İkisini de aynı
`EventPublisher` portu arkasında tutmak, uygulama kodunun arka uca göre dallanmaması anlamına gelir.

### Neden Avro veya Protobuf yerine JSON?

Yük küçüktür, üretici ve tüketici aynı depodadır ve bir insan RabbitMQ yönetim arayüzünde mesajı
okuyabilmelidir. JSON tel formatını incelenebilir tutar:

```json
{"event_id":"...","event_type":"order.placed","occurred_at":"...","data":{...}}
```

Çok sayıda üreticisi ve uzun ömürlü olayları olan bir üretim sistemi şema kayıt defterinden ve kompakt
bir ikili formattan fayda görürdü. Bu bir araç seçimidir, mimari kararı değil.

### Değerlendirilen alternatifler

| Alternatif | Ne sağlar | Neden burada değil |
|---|---|---|
| FastAPI `BackgroundTasks` | Aracı yok, yanıttan sonra çalışır | Dayanıklılık, yeniden deneme yok, süreçle birlikte ölür |
| Veritabanı yoklama işi | Mevcut veritabanını kullanır | Yoklama gecikmesi; bir iş tablosu gerekir; olay veriyolu değil |
| `asyncio.Queue` | Basit süreç içi kuyruk | Dayanıklı değil ve süreçler arası değil |
| Kafka | Dayanıklı günlük, tekrar oynatma, bölümler | Bir tüketici için operasyonel ağırlık |
| Redis Streams | Hafif dayanıklı akış | Bir başka bağımlılık; Redis sonradan önbellekleme için ayrıldı |
| SQS / SNS | Yönetilen kuyruk ve fan-out | Bulut satıcısına bağlılık; yerel kurulum yok |
| NATS | Çok hızlı pub/sub | Anlatılacak bir başka aracı; daha az öğrenme materyali |
| Celery | Kutudan çıkan yeniden denemeler ve görev yönlendirme | Bu aşamanın öğrettiği aracı semantiğini gizler |

Laboratuvar, semantiği görünür kılan en küçük gerçek aracıyı seçer.

---
## 8. Önemli Kavramlar

### Entegrasyon olayı, domain olayı ve komut

Bu üç kelime sık sık birbirinin yerine kullanılır ve bu tasarım hatalarına yol açar.

| Tür | Anlam | Örnek | Kim tüketir |
|---|---|---|---|
| **Komut** | Bir şey yapma isteği | `PlaceOrder` | Tam olarak bir işleyici |
| **Domain olayı** | Tek bir sınırlı bağlam içindeki olgu | Ordering domain'inde `OrderConfirmed` | Aynı bağlamın diğer parçaları |
| **Entegrasyon olayı** | Diğer bağlamlar için yayınlanan olgu | Tel üzerinde `OrderPlaced` | Herhangi bir abone |

Aşama 5 yalnızca **entegrasyon olaylarını** sunar. Ordering domain'i domain olayları yaymaz ve komut
mesajları yoktur. `OrderPlaced` geçmişle ilgili bir olgudur: sipariş vardır, ödeme başarılıdır, stok
rezerve edilmiştir ve işlem commit edilmiştir.

Bu ayrım önemlidir çünkü entegrasyon olayı bir **genel sözleşmedir**. Onu değiştirmek, bir HTTP yanıt
şeklini değiştirmek kadar ciddidir. Bir domain olayı kendi bağlamı içinde serbestçe yeniden
düzenlenebilir; bir entegrasyon olayı uyumluluk planlaması gerektirir.

### Olaylar geçmiş zamanda adlandırılır

`PlaceOrder` değil `OrderPlaced`; `CancelOrder` değil `OrderCancelled`. Bir komut başarısız olabilir.
Bir olgu zaten olmuştur. Geçmiş zamanda adlandırmak, bir tüketicinin olayı reddedebileceği bir istek
olarak görmesini engeller.

Tel adı küçük harfli ve noktayla ayrılmıştır:

```text
order.placed
order.cancelled
```

Bu ad aynı zamanda RabbitMQ yönlendirme anahtarıdır, dolayısıyla olay tipi aracı araçlarında görünür.

### Olay zarfı

Her mesaj aynı dış şekle sahiptir:

```json
{
  "event_id": "8f14e45fceea167a5a36dedd4bea2543",
  "event_type": "order.placed",
  "occurred_at": "2026-01-01T12:00:00+00:00",
  "data": {
    "order_id": 1,
    "customer_id": 1,
    "customer_name": "Ada Lovelace",
    "recipient": "ada@example.com",
    "amount_cents": 25980,
    "items": [
      {
        "product_id": 1,
        "product_name": "Mechanical Keyboard",
        "quantity": 2,
        "unit_price_cents": 12990,
        "line_total_cents": 25980
      }
    ]
  }
}
```

Zarf operasyonel soruları yanıtlar; `data` iş sorularını yanıtlar:

| Alan | Amaç |
|---|---|
| `event_id` | Günlükler, tekilleştirme ve izleme için kararlı tanımlayıcı |
| `event_type` | Yönlendirme anahtarı ve ayrıştırıcı seçici |
| `occurred_at` | Olgunun ne zaman olduğu, tüketildiği zaman değil |
| `data` | Kendi kendine yeten iş yükü |

Laboratuvar `event_id`'yi RabbitMQ `message_id`'si olarak da kullanır, böylece aracının mesaj kimliği ile
uygulamanın olay kimliği aynı olur.

### Olay yükü kendi kendine yeterlidir

`OrderPlaced` müşteri adını, alıcı adresini, tutarı ve her sipariş satırını taşır. Tüketici mesajı
zenginleştirmek için customers veya ordering modülünü **çağırmaz**.

```python
@dataclass(frozen=True, slots=True)
class OrderLinePayload:
    product_id: int
    product_name: str
    quantity: int
    unit_price_cents: int
    line_total_cents: int
```

Bu, Aşama 4'ün `OrderEmail` için yaptığı seçimin aynısıdır: tüketicinin ihtiyaç duyduğu her şeyi değer
olarak geçir. Bir maliyeti vardır — olay, veritabanında zaten var olan veriyi çoğaltır — ve bir faydası
vardır — tüketici, üreticinin veri modeli değiştikten sonra bile başka bir süreçte çalışabilir.

### Olay tanecikliği: ne çok ince ne çok kalın

**İnce** bir olay yalnızca "sipariş 1 verildi" der ve tüketiciyi ordering'e geri çağırmaya zorlar. Bu, olayın
kaldırmak için var olduğu eşzamanlı bağımlılığı yeniden yaratır.

**Kalın** bir olay tüm aggregate'i serileştirir, tüketicinin bilmemesi gereken iç alanlar dahil. Bu,
üreticinin modelini sızdırır ve her değişikliği bir uyumluluk sorunu hâline getirir.

`OrderPlaced` ortada durur: bildirimin ihtiyaç duyduğu olguları ve gelecekteki bir depo veya analitik
tüketicisinin ihtiyaç duyabileceği satırları taşır. Ödeme sağlayıcı referanslarını, veritabanı zaman
damgalarını veya iç durum makinesi ayrıntılarını taşımaz.

### Commit sonrası yayınlama

Aşamanın en önemli satırı bu iki deyimin sırasıdır:

```python
def commit(self) -> None:
    self.session.commit()
    pending = self.events.drain()
    for event in pending:
        self.publisher.publish(event)
```

- **Önce commit**, bir geri almanın var olmayan bir sipariş için asla olay üretememesi anlamına gelir.
- **Sonra yayınla**, HTTP yanıtının aracı çağrısı tamamlanmadan üretilebileceği anlamına gelir.

İkinci nokta bir kaza değildir. FastAPI bir `yield` bağımlılığının teardown'ını uç nokta döndükten ve
yanıt üretildikten sonra çalıştırır. Varsayılan `TestClient(raise_server_exceptions=False)` ile bir
yayınlama hatası bu nedenle istemcide `201` olarak görünürken sunucu bir istisna günlükler. Sipariş ve
stok dayanıklıdır; bildirim kaybolur. Bu doğrudan yayınlama hata modudur ve testler bunu açıkça
doğrular.

### Neden işlemin içinde yayınlamıyoruz?

Üç neden:

1. **Hayalet olaylar.** Aracı mesajı kabul eder ve veritabanı sonra geri alınırsa tüketiciler hiç var
   olmamış bir siparişe tepki verir.
2. **Uzun işlemler.** Bir veritabanı işlemi içindeki ağ G/Ç'si, aracı ne kadar sürerse o kadar kilit ve
   bağlantı tutar.
3. **Bağımlılık hataları.** İş yazımı başarılı olabilecekken bir aracı kesintisi bir ödeme akışı
   kesintisi hâline gelir.

Commit'ten sonra yayınlamak, hayalet olayları kaybolan olaylarla takas eder. Outbox daha sonra kaybolan
olayları, bir tablo ve bir arka plan süreci maliyetiyle yeniden deneyebilen bir aktarıcıyla takas eder.

### `EventCollector` bir hazırlık alanıdır, outbox değil

```python
@dataclass(slots=True)
class EventCollector:
    _events: list[IntegrationEvent] = field(default_factory=list)

    def add(self, event: IntegrationEvent) -> None:
        self._events.append(event)

    def drain(self) -> list[IntegrationEvent]:
        events = self._events
        self._events = []
        return events
```

Bellekte, tek bir istek kapsamı içinde yaşar. Süreç commit'ten önce ölürse istekle birlikte kaybolur.
Commit başarılı olur ve yayınlama başarısız olursa collector zaten boşaltılmıştır ve olaylar gitmiştir.

Bir outbox bir noktada kesin olarak farklıdır: olay, **iş verisiyle aynı işlem içinde** bir veritabanı
tablosuna yazılır. Bir çökmeden sağ çıkar ve bir aktarıcı tarafından yeniden denenebilir. Aşama 5'te bu
tablo yoktur ve yokluk bilinçlidir.

### Zamanla tutarlılık

Sistemin artık iki tutarlılık sınırı vardır:

```text
ödeme akışı isteği               tüketici işlemi
-------------------              ----------------
sipariş + stok + ödeme           bildirim satırı
birlikte commit edilir           ayrı commit edilir
```

Ödeme akışından hemen sonra sipariş görünür ama bildirim görünmeyebilir. Bu **zamanla tutarlılıktır**:
yeterince uzun bekleyen bir okuyucu ikisini de görür, ancak ikisinin de garanti edildiği bir an yoktur.

API bunu gizlemez. `GET /customers/{id}/notifications`, okuma anında var olan satırları döndürür. Bellek
arka ucunda tüketici `publish` sırasında çalışır, dolayısıyla pratikte satır istek tamamen bitmeden
vardır. RabbitMQ ile satır, worker mesajı tükettiğinde görünür. İkisi de doğrudur; bellek arka ucu
yalnızca pencereyi sıkıştırır.

### Burada eşzamanlı ve eşzamansız

Bu aşama bir melezdir ve melez olması meselenin kendisidir:

| Adım | Mod | Neden |
|---|---|---|
| İsteği doğrula | Eşzamanlı | İstemcinin hemen geri bildirime ihtiyacı var |
| Müşteri ve katalogu oku | Eşzamanlı | Ödeme akışı onlar olmadan ilerleyemez |
| Stoğu rezerve et | Eşzamanlı | Sipariş fazla satmamalı |
| Kartı çek | Eşzamanlı (simüle) | Müşterinin onay/ret cevabına ihtiyacı var |
| Sipariş ve ödemeyi yaz | Eşzamanlı | İş işlemi |
| `OrderPlaced` yayınla | Commit'ten sonra | Bildirim cevabın parçası değil |
| Bildirimi yaz | Eşzamansız | Daha sonra ve kendi işleminde olabilir |

Her şeyi eşzamansız yapmak yanlış olurdu. Kartın çekilip çekilmediğini bilmeden `202 Accepted` döndüren
bir ödeme akışı daha iyi bir mimari değil, farklı bir üründür.

### En çok bir kez, en az bir kez, tam olarak bir kez

Laboratuvarın iki arka ucunun farklı teslimat semantiği vardır:

| Arka uç | Semantik | Ne olabilir |
|---|---|---|
| Bellek | Pratikte en çok bir kez | Eşzamanlı işleyici çağrısı; hata verirse olay gider |
| RabbitMQ | En az bir kez | Commit sonrası manuel onay; onaydan önce çökme yeniden teslim eder |
| İdeal | Etkin olarak bir kez | En az bir kez teslimat artı idempotent tüketiciler |

RabbitMQ tam olarak bir kez teslimat sağlamaz. Onay, yeniden teslim ve tekilleştirme primitifleri sağlar.
Tüketici yazımını idempotent yapmalıdır, genellikle `event_id`'yi benzersiz bir sütunda saklayarak.
Aşama 5 bunu **yapmaz**, dolayısıyla yeniden teslim edilen bir `OrderPlaced` ikinci bir bildirim satırı
oluşturabilir. Aşama 8 idempotency deposunu ekler.

### Kuyruk ve olay veriyolu

Kelimeler sık sık karıştırılır. Bu laboratuvarda:

- **Olay veriyolu** mantıksal soyutlamadır: bir yayıncı olgular gönderir, sıfır veya daha fazla abone
  bunları alır. `EventPublisher` ve `EventSubscriber` onun portlarıdır.
- **Mesaj kuyruğu** bir taşıma mekanizmasıdır: mesajlar bir tüketici alana kadar dayanıklı bir tamponda
  bekler. RabbitMQ kuyruk ve exchange uygulamasıdır.
- **Topic exchange** yönlendirme katmanıdır: bir mesajı yönlendirme anahtarıyla eşleşen her kuyruğa
  kopyalar.

Kuyruk noktadan noktaya iş dağıtımıdır: bir mesaj, gruptaki bir worker. Olay veriyolu pub/sub'dir: bir
olgu, birçok ilgili tüketici. RabbitMQ her iki şekli destekler; laboratuvar bir kalıcı kuyruklu bir topic
exchange kullanır, ki bu en küçük kullanışlı olay veriyolu topolojisidir.

### Yayıncı ve abone portları

```python
@runtime_checkable
class EventPublisher(Protocol):
    def publish(self, event: IntegrationEvent) -> None: ...
    def close(self) -> None: ...


@runtime_checkable
class EventSubscriber(Protocol):
    def subscribe(
        self,
        event_type: type[IntegrationEvent],
        handler: MessageHandler,
    ) -> None: ...
```

Portlar bileşim kökünü dürüst tutar. Testlerdeki hata veren sahte yayıncı dahil herhangi bir yayıncıyı
kabul edebilir:

```python
class FailingEventPublisher:
    def publish(self, event: IntegrationEvent) -> None:
        self.attempts.append(event)
        raise RuntimeError("broker unavailable")
```

Hata yolunu test etmek için `pika` içe aktarımı gerekmez.

### Bellek veriyolu deterministiktir

```python
def publish(self, event: IntegrationEvent) -> None:
    if self.closed:
        raise EventPublishError("The in-memory event bus is closed")

    self.published.append(event)
    for handler in list(self._handlers.get(type(event), ())):
        handler(event)
```

Tam olay tipine göre yönlendirir, neyin yayınlandığını kaydeder ve işleyicileri eşzamanlı çağırır.
Serileştirme ve iş parçacığı yoktur. Testlerin uyumadan veya yoklamadan `len(event_bus.published) == 1`
doğrulayabilmesinin nedeni budur.

Veriyolu `reset()`'ten sonra aboneliklerini de korur, böylece bir test tüketiciyi yeniden kablolamadan
yayınlanan listeyi temizleyebilir.

### RabbitMQ adaptörü

Yayınlama:

```python
channel.basic_publish(
    exchange=self.settings.broker_exchange,
    routing_key=event.event_type,
    body=json.dumps(to_message(event)).encode("utf-8"),
    properties=pika.BasicProperties(
        content_type="application/json",
        delivery_mode=2,          # kalıcı
        message_id=event.event_id,
        type=event.event_type,
        timestamp=int(event.occurred_at.timestamp()),
    ),
)
```

Tüketme:

```python
channel.basic_qos(prefetch_count=1)
channel.basic_consume(queue=queue_name, on_message_callback=on_message, auto_ack=False)
channel.start_consuming()
```

Tüketici geri çağrısı yalnızca işleyici döndükten sonra onaylar:

```python
try:
    event = from_message(json.loads(body.decode("utf-8")))
    handler(event)
except Exception:
    _channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
else:
    _channel.basic_ack(delivery_tag=method.delivery_tag)
```

Bu sıralama tüm güvenilirlik hikâyesidir: tüketici commit eder ve onaydan önce süreç ölürse RabbitMQ
yeniden teslim eder ve bildirim çoğaltılabilir. İşleyici başarısız olursa mesaj requeue olmadan nack
edilir ve bu laboratuvarda **kaybolur**, çünkü ölü mektup kuyruğu yoktur.

### Topolojiyi bildirme: kim neyi oluşturur?

Yayıncı yalnızca exchange'i bildirir:

```python
channel.exchange_declare(
    exchange=settings.broker_exchange,
    exchange_type="topic",
    durable=True,
)
```

Worker kuyruğu ve bağlamaları bildirir:

```python
channel.queue_declare(queue=queue_name, durable=True)
for event_type in selected:
    channel.queue_bind(
        queue=queue_name,
        exchange=settings.broker_exchange,
        routing_key=_routing_key(event_type),
    )
```

Bu önemli bir operasyonel uyarıdır: exchange'e herhangi bir kuyruk bağlanmadan önce yayınlanan bir mesaj
düşürülür. Üretimde topoloji, üreticiler başlamadan önce sağlanır veya üretici tüketicinin kuyruğunu da
bildirir. Laboratuvar üreticiyi ince tutar ve gereksinimi belgeler: **worker'ı ödeme akışı trafiğinden
önce başlatın ya da erken olayların kuyruğu olmadığını kabul edin.**

### Tüketici işlemin sahibidir

Bildirimler modülü hâlâ Aşama 4 ile aynı kurala sahiptir: servisi asla commit etmez. Tüketici adaptörü,
mesaj işlemeye özgü sınırın sahibidir:

```python
with self.session_factory() as session:
    service = NotificationService(NotificationRepository(session), self.clock)
    getattr(service, sender)(email)
    session.commit()
```

Bu bir çelişki değildir. "Servisler asla commit etmez", bir modülün bir istek işleminin ne zaman
biteceğine karar vermemesi anlamına gelir. Tüketici bir istek değildir; ayrı bir teslimat sınırıdır ve
birinin onu commit etmesi gerekir. Adaptör doğru kişidir.

### Mimari testleri artık mesajlaşmayı da korur

| Kural | Test |
|---|---|
| Modüller mesajlaşmadan yalnızca olay sözlüğünü içe aktarır | `test_modules_may_only_import_the_event_vocabulary` |
| Modüller asla bir aracı adaptörü veya dış katman içe aktarmaz | `test_modules_do_not_import_broker_adapters_or_outer_layers` |
| `pika`'yı yalnızca RabbitMQ adaptörü içe aktarır | `test_only_the_rabbitmq_adapter_imports_pika` |
| Olay DTO'ları ve portlar çerçeveden bağımsızdır | `test_event_vocabulary_and_broker_ports_are_framework_free` |
| Ordering'in bildirim bağımlılığı yoktur | `test_ordering_does_not_depend_on_notifications` |
| Modül servisleri hâlâ asla commit etmez | `test_module_services_never_commit` |

Bu testler yeni sınırı eski sınırlar kadar gerçek kılar. Bir modül içinde `app.messaging.memory`'nin
kısa yoldan içe aktarılması derlemeyi başarısız kılar.

### Bu aşamada WHY / WHAT / HOW / WHEN

| Soru | Cevap |
|---|---|
| **WHY (Neden)** | Bir yan etkiyi iş işleminden çıkarmak ve üretici ile tüketici arasındaki bağımlılığı tersine çevirmek için. |
| **WHAT (Ne)** | Entegrasyon olayları, bellek içi bir collector, bir yayıncı portu, bellek ve RabbitMQ adaptörleri ve kendi işlemine sahip bir tüketici. |
| **HOW (Nasıl)** | Veritabanını commit et, commit sonrası yayınla, yeni bir oturumla tüket, tüketici commit ettikten sonra onayla. |
| **WHEN (Ne zaman)** | Bir yan etki gecikebiliyor, yeniden denenebiliyor veya başka bir ekibe ait olabiliyorsa ve gelecekte bir süreç ayrımı olasıysa. |

---
## 9. Bir İstek Uygulamadan Nasıl Geçer?

### İstek hattı

```mermaid
flowchart LR
    REQ["HTTP isteği"] --> VAL["FastAPI doğrulaması<br/>Pydantic şemaları"]
    VAL --> DEP["get_scope<br/>oturum, servisler, collector, yayıncı"]
    DEP --> ROUTER["router<br/>yalnızca sözleşme"]
    ROUTER --> SERVICE["modül servisi"]
    SERVICE --> DOMAIN["modül domain'i<br/>kurallar"]
    SERVICE --> REPO["modül deposu<br/>SQL ve flush"]
    SERVICE --> EVT["EventCollector<br/>olguları hazırla"]
    REPO --> DB[("SQLite")]
    DEP --> COMMIT["başarıda commit"]
    COMMIT --> PUB["toplanan olayları yayınla"]
    PUB --> BUS["bellek veriyolu veya RabbitMQ"]
    DEP --> ROLLBACK["istisnada geri al<br/>olay yayınlanmaz"]
```

Kapsam, tıpkı Aşama 4'te olduğu gibi router çalışmadan önce oluşturulur. Yeni öznitelikler collector ve
yayıncıdır. Bir router ikisini de görmez; hâlâ tek bir modül sözleşmesi çağırır.

### Ödeme akışı: `POST /api/v1/customers/1/orders`

```mermaid
sequenceDiagram
    autonumber
    participant Client as İstemci
    participant Router as Orders router
    participant Scope as AppScope / get_scope
    participant Ordering as OrderingService
    participant Customers as Customers sözleşmesi
    participant Catalog as Catalog sözleşmesi
    participant DB as SQLAlchemy oturumu
    participant Events as EventCollector
    participant Bus as EventPublisher
    participant Mail as NotificationEventConsumer

    Client->>Router: POST /customers/1/orders
    Router->>Scope: get_scope oturum + collector oluşturur
    Router->>Ordering: checkout(customer_id, card)
    Ordering->>Customers: get(customer_id)
    Customers->>DB: SELECT customers_accounts
    Ordering->>DB: INSERT ordering_orders (PENDING)
    loop her sepet satırı
        Ordering->>Catalog: reserve_stock(product_id, quantity)
        Catalog->>DB: UPDATE catalog_products WHERE stock >= quantity
    end
    Ordering->>Ordering: gateway.charge(...)
    alt ödeme onaylandı
        Ordering->>DB: ödeme SUCCESS + sipariş CONFIRMED + sepeti temizle
        Ordering->>Events: add(OrderPlaced)
        Ordering-->>Router: CheckoutResult(declined=False)
        Router-->>Client: 201 CONFIRMED
        Scope->>DB: sipariş + stok + ödeme COMMIT
        Scope->>Events: drain()
        Scope->>Bus: publish(OrderPlaced)
        Bus->>Mail: handler(olay)
        Mail->>DB: yeni oturum + bildirim INSERT + COMMIT
    else ödeme reddedildi
        Ordering->>DB: ödeme FAILED + sipariş PAYMENT_FAILED
        Ordering->>Catalog: release_stock(...)
        Ordering-->>Router: CheckoutResult(declined=True)
        Scope->>DB: başarısız siparişi COMMIT (olay hazırlanmadı)
        Router-->>Client: 402 payment_declined
    end
```

Dışarıdan içeriye doğru okuyun:

1. FastAPI gövdeyi doğrular ve `AppScope`'u oluşturur. Kapsam bir oturum, dört modül servisi, bir
   `EventCollector` ve yapılandırılmış yayıncıyı içerir.
2. Router `scope.ordering.checkout(...)` çağırır. Bildirimlerin var olduğunu bilmez.
3. `OrderingService` müşteriyi customers sözleşmesi üzerinden okur, katalog anlık görüntülerinden
   dondurulmuş sipariş satırları oluşturur, siparişi ekler ve stoğu satır satır rezerve eder.
4. Geçit çağrılır. Bu simüle edilmiştir, ancak kod gerçek bir çağrının olacağı yere yazılmıştır.
5. Onayda ödeme ve sipariş güncellenir, sepet temizlenir ve collector'a bir `OrderPlaced` olayı eklenir.
   **Servis onu yayınlamaz.**
6. `get_scope` bir kez commit eder. Bir istisna kaçarsa oturum geri alınır ve collector terk edilir,
   dolayısıyla hiçbir olay yayınlanmaz.
7. Commit'ten sonra `AppScope.commit` collector'ı boşaltır ve her olay için `publish` çağırır.
8. Bellek arka ucunda `publish` tüketiciyi eşzamanlı çağırır. Tüketici **yeni** bir oturum açar,
   bildirimi yazar, commit eder ve döner. RabbitMQ ile mesaj exchange'e gider ve worker onu daha sonra
   işler.

Bildirim 1–6 adımlarının parçası değildir. Aşama bu ayrımdır.

### Bir okuma isteği: `GET /api/v1/customers/1/cart`

1. `get_scope` bir oturum, servisler, boş bir collector ve yayıncı oluşturur.
2. `scope.ordering.get_cart(1)` müşteriyi customers sözleşmesi üzerinden okur.
3. Sepet yoksa ordering onu tembel oluşturur. Müşteri oluşturma yalnızca customers'ın kaygısı olarak
   kalır.
4. Sepet satırı yalnızca ürün kimliklerini ve miktarları saklar. Servis her satırı
   `catalog.find_product()` üzerinden zenginleştirir.
5. Bir ürün kaybolduysa satır yine `(unavailable product)` ve sıfır fiyatla görüntülenir.
6. İstek anlamlı bir şey commit etmez, hiçbir şey yayınlamaz ve `CartSnapshot`'ı JSON'a eşler.

Okumalar asla olay hazırlamaz. Boş bir collector, `commit()`'i bir no-op ve ardından boş bir drain yapar.

### Bildirimleri listeleme

1. Kenar önce `scope.customers.get(customer_id)` çağırır, böylece bilinmeyen bir müşteri yine de `404`
   döndürür.
2. Ardından `scope.notifications.list_for_customer(...)` çağırır.
3. Yanıt, o anda commit edilmiş satırları yansıtır. Hâlâ tüketilmekte olan bir ödeme akışının gerisinde
   kalabilir.
4. Bildirimler modülü hiçbir zaman customers veya orders tablolarını okumaz.

HTTP sözleşmesi değişmez. **Zamanlama** değişir: önceki aşamalarda bildirimin ödeme akışı döndüğünde var
olması garantiydi. Burada yalnızca zamanla var olması garanti edilir.

### İstemci açısından eşzamansız bir istek neye benzer?

| Arka uç | Bildirim ne zaman görünür |
|---|---|
| `memory` | Ödeme akışı isteğinin teardown'ı sırasında, istemci bir sonraki okumasına başlamadan önce |
| `rabbitmq` | Worker mesajı tükettikten sonra; milisaniyeler veya saniyeler olabilir |

`201`'den hemen sonra `GET /notifications` çağıran bir istemci RabbitMQ ile boş bir liste görebilir. Bu,
API'de bir hata değil tutarlılık modelidir. Bir arayüz "onay yolda" gösterir veya yoklama yapar ve
belge bunu söyler.

### Bu aşamanın önlediği anti-desen

```python
# BUNU YAPMAYIN: commit'ten önce yayınlayın.
# Tüketiciler, veritabanının sonunda geri aldığı bir siparişi gözlemleyebilir.
order = self.orders.add(order)
self.publisher.publish(OrderPlaced(...))
self.session.commit()
```

```python
# BUNU YAPMAYIN: tüketiciyi doğrudan servisten çağırın.
# Üretici artık tüketicisini bilir ve "olay" sadece bir metot çağrısıdır.
self.notification_consumer(OrderPlaced(...))
```

Birincisi hayalet olaylar yaratır. İkincisi Aşama 4'ün bağımlılığını fazladan adımlarla yeniden yaratır.
Doğru şekil, hazırlanmış bir olgu artı commit'ten sonra çalışan bir yayıncıdır.

---

## 10. Adım Adım İş Akışı

### Uygulama başlangıcı

1. `create_app()` `get_settings()` üzerinden `Settings` okur.
2. Bir `Application` verilmediyse `build_application(settings)` çağırır.
3. `build_application()` engine'i, oturum fabrikasını, saati, geçidi ve sağlık yoklayıcısını oluşturur.
4. `_create_publisher(settings)` ile bir yayıncı seçer. `BROKER_BACKEND=memory` bir `InMemoryEventBus`
   döndürür; `rabbitmq` RabbitMQ adaptörünü tembel içe aktarır ve bir `RabbitMQEventBus` döndürür.
5. Yayıncı bir `InMemoryEventBus` ise bileşim kökü bir `NotificationEventConsumer` oluşturur ve onu
   `OrderPlaced` ve `OrderCancelled`'a abone eder.
6. `create_app()` `Application`'ı `app.state.application` üzerine koyar ve hata işleyicilerini kaydeder.
7. Router'lar `/api/v1` altına bağlanır; `/health` sürüm önekinin dışında kalır.
8. FastAPI'nin lifespan'i, bir test devre dışı bırakmadıkça `initialize()` çağırır. `initialize()` şemayı
   oluşturur.
9. Başlangıçta hiçbir aracı bağlantısı açılmaz. RabbitMQ adaptörü ilk `publish` veya `consume` sırasında
   tembel bağlanır.

Tembel bağlantı, uygulamayı içe aktarmanın RabbitMQ olmayan bir makinede çalışmasının nedenidir.

### HTTP üzerinden mutlu yol ödeme akışı

1. FastAPI `OrderCreate`'i doğrular; geçersiz bir kart numarası veya eksik kart sahibi asla iş koduna
   ulaşmaz.
2. `get_scope()` bir oturum oluşturur, dört modül servisini ona bağlar, boş bir `EventCollector` yaratır
   ve yayıncıyı saklar.
3. Orders router'ı `scope.ordering.checkout(customer_id, card_number=..., card_holder=...)` çağırır.
4. `OrderingService` müşteriyi customers sözleşmesi üzerinden okur. Bilinmeyen müşteri `NotFoundError`
   fırlatır.
5. Sepeti kendi deposu üzerinden yükler. Eksik veya boş sepet, `reason = empty_cart` ile bir
   `ConflictError` fırlatır.
6. `_checkout_lines()` her ürünü `catalog.find_product()` üzerinden okur, etkin olmayan veya stoğu
   yetersiz ürünleri reddeder ve dondurulmuş ad ve fiyatlarla `OrderLineInput` değerleri oluşturur.
7. `Order.create()` toplamı `Money` ile hesaplar ve siparişi `PENDING` olarak ekler.
8. Her satır `catalog.reserve_stock(product_id, quantity)` ile rezerve edilir. Katalog deposu koşullu bir
   `UPDATE` çalıştırır; kaybedilen bir yarış `insufficient_stock` fırlatır ve istek işlemi geri alınır.
9. Bir `PENDING` ödeme oluşturulur, siparişe bağlanır ve geçit toplamı çeker.
10. Onayda: ödeme `SUCCESS`, sipariş `CONFIRMED` olur, sepet temizlenir ve sipariş satırları ile alıcıyı
    içeren bir `OrderPlaced` olayı collector'a eklenir.
11. Router dönen `OrderSnapshot`'ı `OrderRead`'e eşler ve `201` döndürür.
12. `get_scope()` siparişi, stoğu, ödemeyi ve sepet değişikliğini **bir kez** commit eder.
13. `AppScope.commit()` collector'ı boşaltır ve `OrderPlaced`'i yayınlar.
14. Bellek arka ucunda tüketici hemen yeni bir oturum açar, `notifications_entries` ekler ve commit eder.
    RabbitMQ ile worker bunu daha sonra yapar.

12–14 adımları aşamanın Aşama 4'ten farklılaştığı tek yerdir. Öncesindeki her şey aynı iş akışıdır.

### Reddedilen ödeme

1. Stok zaten rezerve edilmiştir, dolayısıyla serbest bırakılmalıdır.
2. Geçit `PaymentResult(success=False, failure_reason="card_declined")` döndürür.
3. Servis ödemeyi `FAILED`, siparişi `PAYMENT_FAILED` olarak işaretler.
4. Her satır için `catalog.release_stock()` çağırır.
5. Siparişi ve ödemeyi kaydeder ve `CheckoutResult(declined=True, reason=...)` döndürür.
6. **Hiçbir olay hazırlanmaz.** Reddedilen ödeme bir `OrderPlaced` değildir.
7. `get_scope()` istisna görmez, dolayısıyla commit eder. Başarısız sipariş saklanmaya değer geçmiştir.
8. Yayıncının yayınlayacak bir şeyi yoktur, dolayısıyla hiçbir bildirim üretilmez.
9. Router dönen değeri `order_id` ve `reason` ile `402 payment_declined`'a çevirir.
10. Sepet bilinçli olarak korunur, böylece müşteri yeniden deneyebilir.

`test_declined_checkout_publishes_nothing` testi iki yarıyı da doğrular: `402` ve boş
`event_bus.published`.

### Ödeme akışında yetersiz stok

1. Başka bir ödeme akışı kalan stoğu rezerve ettiği için sepet geçersiz hâle gelmiştir.
2. Bir veya daha fazla önceki satır zaten başarılı olduktan sonra `catalog.reserve_stock()` `False`
   döndürür.
3. Servis `reason = insufficient_stock` ile `ConflictError` fırlatır.
4. `get_scope()` istisnayı yakalar ve oturumu geri alır. Önceki rezervasyonlar, sipariş satırı ve bekleyen
   ödeme veritabanında geri alınır.
5. Collector hâlâ servisin hazırladığı şeyi tutar — bu yolda hiçbir şey — ama asla boşaltılmaz, çünkü
   `commit()`'e ulaşılmaz.
6. Router'ın hata işleyicisi `409` döndürür.

Bu, Aşama 4 ile aynı atomiklik garantisidir ve **iş yazımı** için geçerlidir, bildirim için değil.

### İptal

1. Sipariş satırları ve ödemesiyle yüklenir.
2. `order.cancel(now)` durum makinesini doğrular ve `CANCELLED` ile `cancelled_at` ayarlar.
3. Müşteri, olayın bir alıcısı ve adı olsun diye customers sözleşmesi üzerinden okunur.
4. `orders.try_transition(expected=CONFIRMED, target=CANCELLED)` bir karşılaştır-ve-ayarla yapar.
   Eşzamanlı bir iptal kaybeder ve `409 concurrent_update` alır.
5. Her satır için stok katalog sözleşmesi üzerinden geri verilir.
6. Başarılı ödeme geçit üzerinden iade edilir ve `REFUNDED` işaretlenir; olaya `refunded` kaydedilir.
7. Collector'a bir `OrderCancelled` olayı eklenir.
8. `get_scope()` durum değişikliğini, stoğu ve iadeyi birlikte commit eder.
9. Commit'ten sonra olay yayınlanır. Tüketici kendi işleminde bir `ORDER_CANCELLED` bildirimi yazar.
10. Ödeme akışı ve iptal **aynı kapsamda** olursa — bir modül testinde olduğu gibi — collector iki olay
    tutar ve ikisini de tek commit'ten sonra yayınlar. HTTP'de bunlar iki istek, iki commit ve iki
    yayındır.

### Tüketici iş başında

1. Bellek veriyolu tüketiciyi `publish` içinde çağırır. Worker aynı nesneyi RabbitMQ geri çağrısından
   çağırır.
2. Tüketici olay tipini inceler. `OrderPlaced` `ORDER_CREATED` olur; `OrderCancelled` `ORDER_CANCELLED`
   olur.
3. Olay yükünden kendi kendine yeten `OrderEmail`'i oluşturur.
4. `session_factory()` ile **yeni** bir oturum açar.
5. O oturum üzerinde bir `NotificationService` kurar ve eşleşen `send_*` metodunu çağırır.
6. Oturumu commit eder.
7. RabbitMQ yolunda geri çağrı, mesajı ancak 6. adım döndükten sonra onaylar.

Yeni oturum önemlidir. İstek oturumunu yeniden kullanmak, tüketicinin ya commit edilmemiş bir sipariş
görmesi ya da kapanmak üzere olan bir işleme yazması anlamına gelirdi. Tüketici, ödeme akışına hiç
hizmet etmemiş bir süreçte çalışabilmelidir.

### Karşılama durumu

1. Mevcut sipariş yüklenir; bilinmeyen bir kimlik `404` döndürür.
2. `order.transition_to(target)` `CONFIRMED → SHIPPED → DELIVERED` geçişini doğrular.
3. Beklenen durum geçişten **önce** yakalanır ve karşılaştır-ve-ayarla `UPDATE` içinde kullanılır.
4. Geçersiz geçiş `BusinessRuleViolation` fırlatır ve `409 invalid_transition`'a eşlenir.
5. `PATCH /orders/{id}/status` asla iptal etmez, çünkü iptalin envanter ve finansal yan etkileri vardır.
6. Bugün hiçbir olay yayınlanmaz. Bir üretim sistemi `OrderShipped` ve `OrderDelivered` ekleyebilir;
   alıştırma bölümü tam olarak bunu yapmanızı ister.

### Worker'ı başlatma (RabbitMQ modu)

1. `BROKER_BACKEND=rabbitmq` ve erişilebilir bir `BROKER_URL` ayarlayın.
2. RabbitMQ'yu ayrıca başlatın. Laboratuvar onu kurmaz ve Docker kullanmaz.
3. İkinci bir terminalde `python -m app.worker` çalıştırın.
4. Worker aynı `Application`'ı oluşturur, şemayı başlatır, bir `NotificationEventConsumer` ve bir
   `RabbitMQEventBus` oluşturur.
5. Kalıcı kuyruğu bildirir ve `order.placed` ile `order.cancelled`'ı topic exchange'e bağlar.
6. `prefetch_count=1` ayarlar ve `start_consuming` içinde bloklar.
7. Her mesaj ayrıştırılır, işlenir, commit edilir ve onaylanır. İşleyici istisnası requeue olmadan nack
   eder.

Worker çalışmıyorsa API yine exchange'e yayınlar. Hiçbir kuyruk bağlı olmadığı için o mesajlar atılır. Bu,
ince üretici topolojisinin operasyonel sonucudur.

### İki zaman çizelgesi yan yana

```text
Bellek arka ucu
---------------
POST /orders
  iş işlemi commit edilir
  publish -> tüketici -> bildirim COMMIT
  istek teardown'ı döner
GET /notifications -> satır vardır

RabbitMQ arka ucu
-----------------
POST /orders
  iş işlemi commit edilir
  publish -> exchange -> kuyruk
  istek 201 döndürür
GET /notifications -> satır eksik olabilir (worker henüz tüketmemiştir)
worker
  tüket -> bildirim COMMIT -> onay
GET /notifications -> satır vardır
```

### Testlerin kapsadığı hata senaryoları

| Senaryo | Sipariş verisi | Bildirim | Test |
|---|---|---|---|
| Ödeme reddedildi | `PAYMENT_FAILED` commit edildi | yok | `test_declined_checkout_publishes_nothing` |
| Yetersiz stok | geri alındı | yok | mevcut ödeme akışı geri alma testleri |
| Commit sonrası yayınlama başarısız | `CONFIRMED`, stok rezerve | kayıp | `test_commit_raises_after_a_publish_failure_but_keeps_the_order` |
| HTTP kenarında yayınlama başarısız | `CONFIRMED`, stok rezerve | kayıp, istemci yine de `201` görebilir | `test_publish_failure_is_silent_at_http_level_but_loses_the_notification` |
| İşlem geri alındı | yok | yok, olay asla yayınlanmadı | `test_events_are_not_published_when_the_transaction_rolls_back` |
| Tüketici yazar | commit edildi | kendi işlemi | `test_consumer_writes_in_its_own_transaction` |
| Yinelenen teslimat | commit edildi | **yinelenme mümkün** | Aşama 5'te ele alınmaz |

Son satır dürüst boşluktur. En az bir kez teslimat artı idempotent olmayan bir tüketici, yinelenenler
demektir. Bunu adlandırmak tasarımın parçasıdır.

---
## 11. Önemli Kod Dosyalarının Açıklaması

### `app/messaging/events.py`

Bu dosya aşamanın paylaşılan dilidir. Dondurulmuş DTO'ları, olay tipi kayıt defterini, JSON dönüşümünü
ve istek kapsamlı collector'ı içerir:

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

    @property
    def event_type(self) -> str:
        return "order.placed"
```

Burada iki tasarım seçimi görünür:

1. **Dondurulmuş ve slots.** Bir olay oluşturulduktan sonra değişmezdir. Tüketici olguyu değiştiremez.
2. **Her şey içeri kopyalanır.** Tüketicinin olayı anlamak için veritabanı aramasına ihtiyacı yoktur.

`to_message` daha önce gösterilen zarfı üretir; `from_message` dataclass'ı yeniden kurar. Ayrıştırma,
şema güdümlü yerine açıktır, bu da tel varsayımlarını görünür tutar:

```python
if event_type == "order.placed":
    return OrderPlaced(
        event_id=event_id,
        occurred_at=occurred_at,
        order_id=data["order_id"],
        ...
    )
```

`EVENT_TYPES`, yönlendirme anahtarlarını sınıflara eşler, böylece RabbitMQ adaptörü bir dizi `if`
ifadesi olmadan bir tip için yönlendirme anahtarı çözebilir.

### `app/messaging/broker.py`

Portlar ve domaine özgü tek istisna:

```python
class EventPublishError(RuntimeError):
    """İşlem commit etti ama olay yayınlanamadı."""


@runtime_checkable
class EventPublisher(Protocol):
    def publish(self, event: IntegrationEvent) -> None: ...
    def close(self) -> None: ...
```

`EventPublishError` bilinçli olarak genel bir `RuntimeError` değildir. Bileşim kökü adaptör hatalarını
yakalar ve sarar, böylece çağıranlar "veritabanı başarısız oldu" ile "veritabanı başarılı oldu ama olay
olmadı" arasını ayırt edebilir. Bu ayrım, çift yazma sorununun tip hâlidir.

### `app/messaging/memory.py`

Varsayılan adaptör ve test dikişi:

```python
class InMemoryEventBus:
    def __init__(self) -> None:
        self.published: list[IntegrationEvent] = []
        self._handlers: dict[type[IntegrationEvent], list[MessageHandler]] = {}
        self.closed = False

    def publish(self, event: IntegrationEvent) -> None:
        if self.closed:
            raise EventPublishError("The in-memory event bus is closed")

        self.published.append(event)
        for handler in list(self._handlers.get(type(event), ())):
            handler(event)
```

Bilinçli olarak eşzamanlıdır. Deterministik testler burada gerçekçi gecikmeden daha değerlidir ve
RabbitMQ adaptörü eşzamansız yolu kapsar.

### `app/messaging/rabbitmq.py`

`pika`'yı içe aktaran tek dosya. Sahip olduğu şeyler:

- tembel bağlantı oluşturma,
- exchange bildirimi,
- kalıcı özelliklerle JSON kodlama,
- `consume` içinde kuyruk ve bağlama bildirimi,
- manuel ack/nack,
- en iyi çaba bağlantı temizliği.

Yayın metodu herhangi bir `AMQPError`'ı `EventPublishError`'a çevirir ve bağlantıyı sıfırlar, böylece
sonraki istek yeni bir bağlantıyı deneyebilir:

```python
except pika.exceptions.AMQPError as exc:
    self._reset()
    raise EventPublishError(
        f"Could not publish {event.event_type} for order {event.order_id}: {exc}"
    ) from exc
```

### `app/adapters/notification_events.py`

Olay dünyası ile bildirimler modülü arasındaki köprü:

```python
def __call__(self, event: IntegrationEvent) -> None:
    if isinstance(event, OrderPlaced):
        email = OrderEmail(
            kind=NotificationType.ORDER_CREATED,
            customer_id=event.customer_id,
            customer_name=event.customer_name,
            recipient=event.recipient,
            order_id=event.order_id,
            amount_cents=event.amount_cents,
        )
        sender = "send_order_created"
    elif isinstance(event, OrderCancelled):
        ...
        sender = "send_order_cancelled"

    with self.session_factory() as session:
        service = NotificationService(NotificationRepository(session), self.clock)
        getattr(service, sender)(email)
        session.commit()
```

`app/adapters` içinde yaşar, bildirimler modülünün içinde değil, çünkü bir oturum açmak ve commit etmek
bir **adaptör** sorumluluğudur. Modül "servisler asla commit etmez" kuralını korur.

### `app/composition.py`

Bileşim kökü iki şeyle büyüdü: `Application` içinde bir yayıncı ve `AppScope` içinde bir collector artı
commit sonrası mantık.

```python
@dataclass(slots=True)
class AppScope:
    session: Session
    customers: Customers
    catalog: Catalog
    notifications: Notifications
    ordering: Ordering
    events: EventCollector
    publisher: EventPublisher

    def commit(self) -> None:
        self.session.commit()
        for event in self.events.drain():
            try:
                self.publisher.publish(event)
            except EventPublishError:
                raise
            except Exception as exc:
                raise EventPublishError(
                    f"Failed to publish {event.event_type} for order {event.order_id}"
                ) from exc
```

Tüketicinin kendi işlemini açmasını sağlayan şey `Application.new_session()`'dır:

```python
def new_session(self) -> Session:
    return self._session_factory()
```

`build_application`, tüketiciyi yalnızca yayıncı bellek veriyolu olduğunda abone eder, çünkü RabbitMQ
yolu worker'ı kullanır:

```python
if isinstance(bus, InMemoryEventBus):
    consumer = NotificationEventConsumer(factory, clock)
    bus.subscribe(OrderPlaced, consumer)
    bus.subscribe(OrderCancelled, consumer)
```

### `app/modules/ordering/service.py`

Ordering `Notifications` bağımlılığını kaybetti ve bir `EventCollector` kazandı. Başarılı dal artık şöyle
bitiyor:

```python
cart.clear(now)
self.carts.save(cart)
self.events.add(
    OrderPlaced(
        event_id=uuid4().hex,
        occurred_at=now,
        order_id=order.id,
        customer_id=customer.id,
        customer_name=customer.name,
        recipient=customer.email,
        amount_cents=order.total.cents,
        items=tuple(
            OrderLinePayload(
                product_id=item.product_id,
                product_name=item.product_name,
                quantity=item.quantity,
                unit_price_cents=item.unit_price.cents,
                line_total_cents=item.line_total.cents,
            )
            for item in order.items
        ),
    )
)
```

İptal, iadenin olup olmadığını kaydeden bir `OrderCancelled` olayıyla biter:

```python
self.events.add(
    OrderCancelled(
        event_id=uuid4().hex,
        occurred_at=now,
        order_id=order_id,
        customer_id=customer.id,
        customer_name=customer.name,
        recipient=customer.email,
        amount_cents=order.total.cents,
        refunded=refunded,
    )
)
```

Burada neyin **olmadığına** dikkat edin: `publish` yok, aracı yok, `commit` yok. Servis olguları
belirtir; kapsam onları teslim eder.

### `app/worker.py`

Worker mevcut parçaların ince bir bileşimidir:

```python
application = build_application(settings)
application.initialize()
consumer = NotificationEventConsumer(application.new_session, application.clock)
bus = RabbitMQEventBus(settings)

try:
    bus.consume(
        consumer,
        queue=settings.broker_notification_queue,
        event_types=(OrderPlaced, OrderCancelled),
    )
```

`BROKER_BACKEND=rabbitmq` olmadıkça başlamayı reddeder, çünkü bellek veriyolu başka bir süreçten
tüketilemez. HTTP sunmaz, FastAPI router'larını içe aktarmaz ve hiçbir iş mantığını çoğaltmaz.

### `app/config.py`

Yeni ayarlar küçük ve açıktır:

```python
broker_backend: str = "memory"
broker_url: str = "amqp://guest:guest@localhost:5672/%2F"
broker_exchange: str = "ecommerce.events"
broker_notification_queue: str = "ecommerce.notifications"
broker_timeout_seconds: int = 5
```

Varsayılan `memory`'dir, böylece `pip install -r requirements.txt && pytest` her makinede çalışır.
RabbitMQ arka ucu isteğe bağlıdır.

### `tests/test_messaging.py`

Bu dosyadaki on test aşamanın spesifikasyonudur:

| Test | Neyi kanıtlar |
|---|---|
| `test_order_placed_round_trips_through_json` | Tel formatı kayıpsızdır |
| `test_order_cancelled_round_trips_through_json` | İptal formatı kayıpsızdır |
| `test_in_memory_bus_dispatches_only_to_matching_handlers` | Yönlendirme olay tipine göredir |
| `test_checkout_publishes_order_placed_after_commit` | Sipariş var olduktan sonra tam olarak bir olay |
| `test_declined_checkout_publishes_nothing` | Ret bir yerleştirme değildir |
| `test_cancel_publishes_order_cancelled` | İptal ikinci olayı yayınlar |
| `test_events_are_not_published_when_the_transaction_rolls_back` | Hayalet olay yok |
| `test_consumer_writes_in_its_own_transaction` | Tüketici commit edilmiş siparişi görebilir |
| `test_commit_raises_after_a_publish_failure_but_keeps_the_order` | Çift yazma boşluğu gerçektir |
| `test_publish_failure_is_silent_at_http_level_but_loses_the_notification` | Bu boşluğun HTTP semptomu |

### `tests/test_architecture.py`

Paket artık 33 teste sahiptir çünkü modül/olay sınırı parametrelenmiştir. Yeni kurallar eskiler kadar
önemlidir:

```python
def test_modules_may_only_import_the_event_vocabulary(module: str) -> None:
    for path in _python_files(MODULES_ROOT / module):
        for imported in _imports(path):
            if imported.startswith("app.messaging"):
                assert imported == "app.messaging.events"
```

```python
def test_only_the_rabbitmq_adapter_imports_pika() -> None:
    ...
```

`app.messaging.rabbitmq`'yu içe aktaran bir modül başarısız olur. `pika`'yı içe aktaran ikinci bir dosya
başarısız olur. `commit()` çağıran bir servis başarısız olur. Sınır belgelenmez, zorlanır.

### İlk nereye bakmalı?

1. `app/messaging/events.py` — bir olgunun neye benzediği ve nasıl hazırlandığı.
2. `app/composition.py` — commit/publish sırasının kararlaştırıldığı yer.
3. `app/modules/ordering/service.py` — üreticinin ne yaptığı ve ne yapmadığı.
4. `app/adapters/notification_events.py` — tüketicinin kendi işlemi.
5. `app/messaging/rabbitmq.py` — gerçek taşıma.
6. `tests/test_messaging.py` — çalıştırılabilir iddialar olarak hata modları.

---

## 12. Veritabanı Tasarımı

### ER diyagramı

```mermaid
erDiagram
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
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    ORDERING_CARTS {
        int id PK
        int customer_id
        datetime created_at
        datetime updated_at
    }

    ORDERING_CART_ITEMS {
        int id PK
        int cart_id FK
        int product_id
        int quantity
        datetime created_at
        datetime updated_at
    }

    ORDERING_ORDERS {
        int id PK
        int customer_id
        string status
        int total_cents
        datetime created_at
        datetime updated_at
        datetime cancelled_at
    }

    ORDERING_ORDER_ITEMS {
        int id PK
        int order_id FK
        int product_id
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
        string status
        string provider
        string provider_reference
        string failure_reason
        int amount_cents
        datetime created_at
        datetime updated_at
    }

    NOTIFICATIONS_ENTRIES {
        int id PK
        int customer_id
        int order_id
        string type
        string channel
        string recipient
        string subject
        text body
        string status
        datetime created_at
        datetime updated_at
    }

    ORDERING_CARTS ||--o{ ORDERING_CART_ITEMS : contains
    ORDERING_ORDERS ||--o{ ORDERING_ORDER_ITEMS : contains
    ORDERING_ORDERS ||--o{ ORDERING_PAYMENTS : has
```

### Tablolar ve sahipleri

| Modül | Tablolar |
|---|---|
| `customers` | `customers_accounts` |
| `catalog` | `catalog_products` |
| `ordering` | `ordering_carts`, `ordering_cart_items`, `ordering_orders`, `ordering_order_items`, `ordering_payments` |
| `notifications` | `notifications_entries` |

Şema **Aşama 4'ten değişmemiştir**. Aşama 5 hiçbir tablo eklemez. Bunu açıkça belirtmek gerekir, çünkü
olay güdümlü mimari hakkında ilk soru genellikle "olay nerede saklanıyor?" olur.

Cevap: bu aşamada hiçbir yerde kalıcı olarak değil. Collector bellektir ve aracı mesajı yalnızca bir
tüketici onaylayana kadar tutar. Commit sonrası yayınlama başarısız olursa olay kaybolur. Aşama 8 bir
outbox tablosu ve muhtemelen bir işlenmiş olaylar tablosu ekler; bunlar burada bilinçli olarak yoktur.

### Neden henüz bir olay tablosu yok?

Outbox bir günlükleme özelliği değildir. İşlemsel bir garantidir:

```sql
BEGIN;
INSERT INTO ordering_orders (...);
INSERT INTO orders_outbox (event_id, event_type, payload);
COMMIT;
```

İki satır ya birlikte commit eder ya da hiçbiri. Bir aktarıcı daha sonra gönderilmemiş satırları okuyabilir,
yayınlayabilir ve gönderildi olarak işaretleyebilir. Bu tasarım bir tablo, bir aktarıcı worker, bir yeniden
deneme politikası ve bir temizlik işi ekler. Doğru üretim cevabıdır ve kendi aşamasını hak edecek kadar
büyüktür.

### Bildirimler neden hâlâ kendi tablosuna sahip?

Bildirim olayla değiştirilmez. Olay **mesajdır**, tablo **kayıttır**. Bir operatör simüle edilen sistemin
ne gönderdiğini inceleyebilir ve API onu listeleyebilir. Kaydı tutmak, zamanla tutarlılık penceresini de
gözlemlenebilir kılar: tüketici commit etmeden önce tablo boştur; sonra bir satırı vardır.

Bildirim yalnızca bir aracı mesajı olsaydı, geçmişi sorgulamanın yolu olmazdı ve mesajı zaten onaylamış
bir tüketicinin onunla ilgili dayanıklı bir hafızası olmazdı.

### Durum değerleri

Sipariş durumu:

```text
PENDING -> CONFIRMED -> SHIPPED -> DELIVERED
   |            |
   v            v
PAYMENT_FAILED CANCELLED
```

Ödeme durumu:

```text
PENDING -> SUCCESS -> REFUNDED
   |
   v
 FAILED
```

Bildirim tipi:

```text
ORDER_CREATED
ORDER_CANCELLED
```

Olay tipi ayrı bir sözlüktür (`order.placed`, `order.cancelled`) ve bilinçli olarak bildirim satırında
saklanmaz. Bildirim satırı **iş sınıflandırmasını** saklar, taşıma adını değil.

### Fiyatlar neden tam sayı senttir?

SQLite'ta kesin ondalık saklama sınıfı yoktur ve ikili kayan nokta `0.10`'u tam olarak temsil edemez.
Her tutar tam sayı küçük birim olarak saklanır ve API kenarında `Decimal`'a çevrilir. Olay yükü aynı
kuralı izler: `amount_cents`, `unit_price_cents`, `line_total_cents`. Hiçbir JSON kayan noktası asla para
taşımaz.

### Modüller arası referanslar düz tam sayı olarak kalır

`notifications_entries.customer_id` ve `order_id` yabancı anahtar değil, düz tam sayılardır. Bildirimler
modülü customers veya ordering tablolarının sahibi değildir ve tüketici farklı bir süreçte veya farklı bir
veritabanına karşı çalışabilir. Bir yabancı anahtar, çıkarmanın kaldırması gereken bir bağ olurdu.

Ordering içinde yabancı anahtarlar gerçektir ve modül içinde kalır:

- `ordering_cart_items.cart_id → ordering_carts.id`
- `ordering_order_items.order_id → ordering_orders.id`
- `ordering_payments.order_id → ordering_orders.id`

### Bu aşamada göç yok

`create_all()` şemayı başlangıçta kurar. Aşama 5'te şema değişikliği yoktur, dolayısıyla göç edilecek bir
şey de yoktur. Outbox aşaması göç hikâyesini daha ilginç kılacaktır; bu aşama veritabanını bilinçli olarak
sıkıcı tutar, böylece tek değişken teslimat değişikliğidir.

---

## 13. API Uç Noktaları ve Örnek İstekler

HTTP sözleşmesi **Aşama 1–4 ile tamamen aynıdır**: 14 yol ve 19 işlem. Aynı tutmak, mimari karşılaştırmayı
anlamlı kılan şeydir. Aşama 1 için yazılmış bir istemci burada değişmeden çalışır.

| Metot | Yol | Kullanılan modül | Yayınlanan olay |
|---|---|---|---|
| `POST` | `/api/v1/customers` | customers | — |
| `GET` | `/api/v1/customers/{customer_id}` | customers | — |
| `PATCH` | `/api/v1/customers/{customer_id}` | customers | — |
| `POST` | `/api/v1/products` | catalog | — |
| `GET` | `/api/v1/products` | catalog | — |
| `GET` | `/api/v1/products/{product_id}` | catalog | — |
| `PATCH` | `/api/v1/products/{product_id}` | catalog | — |
| `PATCH` | `/api/v1/products/{product_id}/stock` | catalog | — |
| `GET` | `/api/v1/customers/{customer_id}/cart` | ordering (+ customers) | — |
| `POST` | `/api/v1/customers/{customer_id}/cart/items` | ordering (+ customers, catalog) | — |
| `PATCH` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | ordering (+ customers, catalog) | — |
| `DELETE` | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | ordering (+ customers) | — |
| `POST` | `/api/v1/customers/{customer_id}/orders` | ordering + diğerleri | başarıda `order.placed` |
| `GET` | `/api/v1/customers/{customer_id}/orders` | ordering (+ customers) | — |
| `GET` | `/api/v1/orders/{order_id}` | ordering | — |
| `POST` | `/api/v1/orders/{order_id}/cancel` | ordering + catalog | `order.cancelled` |
| `PATCH` | `/api/v1/orders/{order_id}/status` | ordering | — (gelecekteki `order.shipped` buraya ait) |
| `GET` | `/api/v1/customers/{customer_id}/notifications` | notifications (+ customers kontrolü) | — |
| `GET` | `/health` | paylaşılan + veritabanı | — |

Üçüncü sütun değişmemiştir. Dördüncü sütun yeni mimari yüzeydir: iki işlem entegrasyon olayı üretir ve
hiçbir uç nokta aracıyı açığa çıkarmaz.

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

# 3. Sepete iki birim ekle
curl -s -X POST $BASE/api/v1/customers/1/cart/items \
  -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":2}'

# 4. Sepeti incele
curl -s $BASE/api/v1/customers/1/cart

# 5. Ödeme akışı - onaylanan kart
#    RabbitMQ olmadan yanıt 201'dir ve bildirim zaten kaydedilmiştir.
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'

# 6. Sepeti yeniden doldur ve reddedilen kartla dene -> HTTP 402, olay yok
curl -s -X POST $BASE/api/v1/customers/1/cart/items \
  -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":1}'
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'

# 7. İptal -> stok geri yüklendi, ödeme iade edildi, order.cancelled yayınlandı
curl -s -X POST $BASE/api/v1/orders/1/cancel

# 8. Karşılama durumu
curl -s -X PATCH $BASE/api/v1/orders/1/status \
  -H "Content-Type: application/json" \
  -d '{"status":"SHIPPED"}'

# 9. Geçmiş ve bildirimler
curl -s "$BASE/api/v1/customers/1/orders?limit=10&offset=0"
curl -s "$BASE/api/v1/customers/1/notifications"
```

`BROKER_BACKEND=rabbitmq` ile worker'ı ekleyin ve 5. ile 9. adımlar arasında kısa bir gecikmeye hazır
olun:

```bash
python -m uvicorn app.main:app --reload
python -m app.worker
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

### Bir eksik uç nokta bilinçlidir

`POST /customers/{id}/cart` yoktur. Sepet, ordering'in ona ilk ihtiyaç duyduğu anda tembel oluşturulur.
Aşama 1 onu müşteri oluşturma sırasında oluşturuyordu; Aşama 4 bu ayrıntıyı sepetlerin sahibi olan modüle
taşıdı ve Aşama 5 onu orada tutar. Bir mesajlaşma aşaması ilgisiz sahiplik kurallarını değiştirmemelidir.

### Hiçbir uç nokta olay döndürmez

Olay bir API kaynağı değil, iç entegrasyon mekanizmasıdır. `GET /events` ve webhook yoktur. Olay akışını
açığa çıkarmak, kendi kimlik doğrulaması, saklama ve sıralama garantileriyle farklı bir ürün kararı olurdu.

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

Para iki basamaklı ondalık bir dizedir, asla JSON float'tır.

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

### `200 OK` — satırlı sepet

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

Yanıt Aşama 4'ten değişmemiştir. Bildirimin yazılıp yazılmadığını söylemez, çünkü sipariş API'sinin
sorumluluğu iş işleminde biter.

### O siparişin yayınladığı olay

```json
{
  "event_id": "8f14e45fceea167a5a36dedd4bea2543",
  "event_type": "order.placed",
  "occurred_at": "2026-01-01T10:05:00+00:00",
  "data": {
    "order_id": 1,
    "customer_id": 1,
    "customer_name": "Ada Lovelace",
    "recipient": "ada@example.com",
    "amount_cents": 25980,
    "items": [
      {
        "product_id": 1,
        "product_name": "Mechanical Keyboard",
        "quantity": 2,
        "unit_price_cents": 12990,
        "line_total_cents": 25980
      }
    ]
  }
}
```

### İptalin yayınladığı olay

```json
{
  "event_id": "2c624232cdd221771294dfbb310aca00",
  "event_type": "order.cancelled",
  "occurred_at": "2026-01-01T10:10:00+00:00",
  "data": {
    "order_id": 1,
    "customer_id": 1,
    "customer_name": "Ada Lovelace",
    "recipient": "ada@example.com",
    "amount_cents": 25980,
    "refunded": true
  }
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

Başarısız sipariş `GET /api/v1/orders/2` üzerinden `PAYMENT_FAILED` durumuyla okunabilir, ödemesi
`"status": "FAILED"` ve `"failure_reason": "card_declined"` içerir, stok geri yüklenmiştir ve sepet hâlâ
ürünlerini tutar. Hiçbir `order.placed` olayı hazırlanmamıştır, dolayısıyla hiçbir bildirim görünmez.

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

İşlem geri alınmıştır, dolayısıyla hiçbir olay yayınlanmamıştır.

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

### `200 OK` — simüle edilmiş bildirimler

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
      "body": "Hello Ada Lovelace,\n\nYour order #1 has been cancelled.\nRefunded amount: 259.80\n\nThis is a simulated email from the event-driven lab.",
      "status": "SENT",
      "created_at": "2026-01-01T10:10:00Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

RabbitMQ ile bu liste ödeme akışından hemen sonra boş olabilir ve sonra dolabilir. Bu beklenen bir şeydir.

### `200 OK` — sağlık

```json
{
  "status": "ok",
  "database": "ok",
  "environment": "development"
}
```

### `500 Internal Server Error` — yayınlama hatası

Laboratuvar `EventPublishError` için özel bir HTTP gövdesi tanımlamaz. Pratikte FastAPI bağımlılık
teardown'ı ile istemci, yayınlamadan önce üretilen `201`'i yine de alabilir. Hata sunucu günlüğünde ve
eksik bildirimde görünür. Bu bilinçli olarak çirkindir: doğrudan yayınlama hatasının temiz bir HTTP cevabı
yoktur, çünkü iş işlemi zaten başarılı olmuştur.

---
## 15. Hata Yönetimi

### Her şey için tek zarf

Her beklenen iş hatası ve her doğrulama hatası aynı JSON şekline dönüşür:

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

Mesajlaşma katmanı bu zarfı değiştirmez. HTTP sözleşme hatası olmayan bir hata ekler:
`EventPublishError`.

### Eşleme tablosu

| Fırlatan | Hata | HTTP | `code` |
|---|---|---|---|
| Customers/catalog/ordering | `NotFoundError` | `404` | `not_found` |
| Customers/catalog/ordering | `ConflictError` | `409` | `conflict` |
| Ordering durum makinesi | `BusinessRuleViolation` | `409` | `invalid_transition` |
| Domain/değer nesneleri | `ValidationError` | `422` | `validation_error` veya alt tipi |
| FastAPI/Pydantic | `RequestValidationError` | `422` | `validation_error` |
| SQLAlchemy | `IntegrityError` | `409` | `conflict` / `constraint_reason` |
| Starlette | `HTTPException` | kendi durumu | `not_found`, `method_not_allowed`, `http_error` |
| Ödeme akışı | reddedilen ödeme | `402` | `payment_declined` |
| Bileşim kökü | `EventPublishError` | eşlenmez | sunucu günlüğü; yanıt zaten gönderilmiş olabilir |

### Ret hâlâ bir değerdir

`OrderingService.checkout` `CheckoutResult(declined=True, reason=...)` döndürür. Fırlatmaz. Başarısız
sipariş ve ödeme commit edilmelidir ve bir istisna kaçsaydı `get_scope` onları geri alırdı.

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

Bu dalda hiçbir olay eklenmez. HTTP router'ı dönen değeri `402`'ye eşler.

### Doğrulama hataları

FastAPI router çalışmadan önce geçersiz bir gövdeyi reddeder. Kötü bir kart şekli, negatif bir miktar veya
eksik bir kart sahibi asla bir servise ulaşmaz ve asla bir olay hazırlamaz. Hata işleyicisi alan hataları
listesiyle `422` döndürür:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": {
      "errors": [
        {"loc": ["body", "payment", "card_number"], "msg": "String should match pattern ...", "type": "string_pattern_mismatch"}
      ]
    }
  }
}
```

### Hatada atomiklik: commit'ten önce

Kısmi bir yazımdan sonra fırlatılan her hatayı `scope.rollback()` izler. Ödeme akışı için bu şu anlama
gelir:

- sipariş satırı kaldırılır,
- rezervasyonlar geri alınır,
- hiçbir ödeme satırı sağ kalmaz,
- sepet değişmez,
- collector atılır ve **hiçbir olay yayınlanmaz**.

Testler son noktayı doğrudan doğrular:

```python
def test_events_are_not_published_when_the_transaction_rolls_back(scope, event_bus) -> None:
    ...
    assert len(scope.events.pending) == 1
    assert event_bus.published == []

    scope.rollback()

    assert event_bus.published == []
```

### Hatada atomiklik: commit'ten sonra

`self.session.commit()`'ten sonra geri alınacak bir işlem kalmaz. Yayınlama başarısız olursa:

- sipariş, stok rezervasyonu ve ödeme dayanıklıdır;
- bildirim yoktur;
- istemci zaten bir başarı yanıtı almış olabilir;
- bir operatör tekrar oynatmadıkça olay kaybolur.

Bu **çift yazma hata modudur** ve uygulamada bir hata değildir. Doğrudan yayınlamanın sonucudur. Aşama
8'in outbox'ı, olayı iş işleminin parçası yaparak bunu ortadan kaldırır.

### Yayınlama hatası kodda neye benzer?

`AppScope.commit` adaptöre özgü istisnaları yakalar ve normalleştirir:

```python
for event in self.events.drain():
    try:
        self.publisher.publish(event)
    except EventPublishError:
        raise
    except Exception as exc:
        raise EventPublishError(
            f"Failed to publish {event.event_type} for order {event.order_id}"
        ) from exc
```

Bir test her zaman hata veren bir yayıncı kullanır:

```python
with pytest.raises(EventPublishError):
    scope.commit()

# Yeni bir kapsam açıldıktan sonra sipariş hâlâ oradadır.
```

### Tüketici hataları

**Bellek veriyolu** ile tüketici `publish` içinde çalışır. Hata verirse istisna `publish` ve
`AppScope.commit` üzerinden yayılır ve `EventPublishError` ile sarılır. Sipariş commit edilmiş kalır ve
bildirim eksiktir. İstek teardown'ı hatayı günlükler.

**RabbitMQ** ile tüketici worker'da çalışır. İşleyici hata verirse adaptör mesajı nack eder:

```python
except Exception:
    logger.exception("Consumer failed for delivery_tag=%s; nacking without requeue", ...)
    _channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
```

Requeue olmadan nack, mesajın **düşürülmesi** anlamına gelir. Ölü mektup kuyruğu, yeniden deneme ve
günlük dışında uyarı yoktur. Bu bilinçli bir basitleştirmedir; üretim tüketicisi geri çekilmeli yeniden
dener, zehirli mesajları DLQ'ya yönlendirir ve bir metrik yayar.

### Yinelenen teslimat ele alınmaz

Worker, işleyici commit ettikten sonra ve onaydan önce çökerse RabbitMQ bir mesajı yeniden teslim edebilir.
`notifications_entries` üzerinde `event_id` üzerinde benzersiz bir kısıt olmadığı için yeniden teslimat
ikinci bir satır ekler. Testler bunu kapsamaz, çünkü laboratuvarın kapsayacak bir idempotency mekanizması
yoktur. Aşama 8 işlenmiş olaylar deposu ve benzersiz bir anahtar ekler.

### Kısıt yarışları

Servisler yinelenenleri önceden kontrol eder, ancak iki eşzamanlı istek yine de benzersiz e-posta kısıtına
ulaşabilir. `IntegrityError` işleyicisi SQL'i günlükler ve genel bir `409` döndürür; asla tablo veya sütun
adlarını sızdırmaz.

### Bilinçli olarak ele alınmayanlar

- geçit hataları için yeniden deneme politikası yok,
- aracı hataları için yeniden deneme veya DLQ yok,
- ödeme akışı, iptal veya olay tüketimi için idempotency anahtarı yok,
- yayıncı onayı yok,
- outbox aktarıcısı yok,
- bildirimsiz siparişler için uzlaştırma işi yok,
- `EventPublishError` üzerine uyarı yok.

Her yokluk kodda veya alıştırmalarda etiketlenmiştir. Aşama çözmediği konusunda dürüsttür.

---

## 16. Test Stratejisi

### Test düzeni

```text
tests/
├── domain/              34  saf varlık ve değer nesnesi testleri
├── modules/             43  istek kapsamında sözleşme düzeyi servis testleri
├── api/                 39  HTTP sözleşmesi, hata zarfı, OpenAPI eşitliği
├── test_architecture.py 33  sınır, sahiplik, işlem ve mesajlaşma korumaları
└── test_messaging.py    10  olaylar, yönlendirme, commit sonrası yayınlama, hata modları
                        ---
                        159
```

| Paket | Sayı | Neyi kanıtlar | Bağımlılıklar |
|---|---:|---|---|
| `tests/domain` | 34 | Money, e-posta, sepet kuralları, sipariş durum makinesi, stok değişmezleri | yok |
| `tests/modules` | 43 | Her modülün sözleşme davranışı, modüller arası ödeme akışı, ret, iptal | bellek içi SQLite + sahteler |
| `tests/api` | 39 | HTTP durum kodları, hata zarfı, sayfalama, OpenAPI eşitliği | FastAPI + bellek içi SQLite |
| `tests/test_architecture.py` | 33 | İçe aktarımlar, modül grafiği, tablo sahipliği, yabancı anahtarlar, commit ve mesajlaşma korumaları | kaynak dosyalar + metadata |
| `tests/test_messaging.py` | 10 | Olay gidiş-dönüşleri, yönlendirme, commit sonrası yayınlama, geri alma, çift yazma hatası | bellek içi SQLite + bellek veriyolu |
| **Toplam** | **159** | | |

Sayı 138'den 159'a çıktı. Yeni 21 testin hepsi `test_messaging.py`'de değildir: mimari paketi dört modül
üzerinde parametrelenmiştir ve artık yeni mesajlaşma sınırını da kontrol eder.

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

`StaticPool` bir bağlantıyı canlı tutar, böylece her oturum aynı veritabanını görür. `create_schema()`
üretimin kullandığı aynı fonksiyondur, dolayısıyla testler gerçek kayıt yolunu çalıştırır.

### Scope fixture'ı entegrasyonun birimidir

Modül ve mesajlaşma testleri, tıpkı bir istek gibi uygulamadan bir `AppScope` ister:

```python
@pytest.fixture()
def scope(application: Application) -> Iterator[AppScope]:
    request_scope = application.scope()
    try:
        yield request_scope
    finally:
        request_scope.close()
```

Kapsam artık bir `EventCollector` ve yayıncı içerir. Bir test `scope.ordering.checkout(...)` çağırabilir,
`scope.events.pending`'i inceleyebilir, sonra `scope.commit()` çağırıp veriyolunun yayınladığını
doğrulayabilir. İki işlem sınırını görmenin en temiz yolu budur.

### Olay veriyolu fixture'ı

```python
@pytest.fixture()
def event_bus(application: Application) -> InMemoryEventBus:
    assert isinstance(application.publisher, InMemoryEventBus)
    return application.publisher
```

Varsayılan test uygulaması bellek veriyolunu kullanır, dolayısıyla tüketici abonedir ve eşzamanlı teslim
eder. `event_bus.published` doğrulama yüzeyidir.

### Sahteler

`tests/fakes.py` üç deterministik adaptör sağlar:

- `FakeClock` sabit bir zaman damgası döndürür ve her seferinde bir saniye ilerleyebilir.
- `FakePaymentGateway` `0002` ret kuralını yeniden üretir ve çekimleri ve iadeleri kaydeder.
- `FailingEventPublisher` yayın denemelerini kaydeder ve her zaman hata verir, bu da çift yazma testini
  bozuk bir aracı olmadan mümkün kılar.

Geri kalan her şey gerçektir: gerçek SQL, gerçek depolar, gerçek modül servisleri, gerçek olay DTO'ları.

### Domain testleri gerçek birim testleridir

Veritabanı, FastAPI, fixture yok:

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
geri yüklemesi, iptal ve karşılama.

### API testleri

`tests/api/test_openapi_contract.py` yüzeyi 19 işlem ve 14 yolda kilitler ve ödeme akışı yanıtının `402`'yi
belgelediğini doğrular. Diğer API dosyaları şunları kapsar:

| Dosya | Odak |
|---|---|
| `test_customers_api.py` | oluşturma, yinelenen e-posta, PATCH semantiği, hata zarfı |
| `test_products_api.py` | para serileştirmesi, sayfalama, arama, aktif filtre, doğrulama |
| `test_carts_api.py` | tembel sepet, birleştirme, stok sınırları, güncel fiyat, eksik kaynaklar |
| `test_orders_api.py` | ödeme akışı, ret, geri alma, iptal, iade, geçişler, geçmiş |
| `test_notifications_api.py` | mesaj içeriği, `404` eşitliği, sayfalama |
| `test_health_api.py` | veritabanı yoklaması |

Ödeme akışı testleri yalnızca yanıtı değil, tüm gözlemlenebilir sonucu doğrular:

```python
assert product_after["stock_quantity"] == 8
assert cart_after["items"] == []
assert notifications["total"] == 1
```

Bellek arka ucu ile bildirim, istek döndüğünde görünürdür. RabbitMQ ile görünmeyebilir; test paketi
bilinçli olarak belleği kullanır, böylece doğrulama deterministiktir.

### Mesajlaşma paketi

On test üç gruba ayrılır:

**Sözlük ve adaptör**

- her iki olay tipi JSON üzerinden gidiş-dönüş yapar,
- veriyolu yalnızca eşleşen işleyicilere dağıtır.

**Sipariş işleminden sonra yayınlama**

- ödeme akışı doğru sipariş, müşteri, tutar ve satırlarla tam olarak bir `OrderPlaced` yayınlar,
- bir ret hiçbir şey yayınlamaz,
- iptal `OrderPlaced`'ten sonra `OrderCancelled` yayınlar,
- bir geri alma hiçbir şey yayınlamaz,
- tüketici kendi işleminde yazar ve yeni bir kapsam satırı okuyabilir.

**Bilinçli hata**

- hata veren bir yayıncı, sipariş ve stok commit edilmiş kalırken `commit`'in hata vermesini sağlar,
- HTTP kenarında istemci yine de `201` görebilir ve bildirim kaybolur.

Son iki test en değerlileridir. Çift yazma sorununu README'de bir paragraftan çalıştırılabilir kanıta
dönüştürürler.

### Mimari paketi isteğe bağlı değildir

Otomatik sınır kontrolleri olmayan bir modüler monolit bir klasör geleneğidir. 33 test zorlama
mekanizmasıdır. Yeni mesajlaşma kuralları:

| Kural | Test |
|---|---|
| Modüller yalnızca `app.messaging.events` içe aktarır | `test_modules_may_only_import_the_event_vocabulary` |
| Modüller asla bir aracı adaptörü veya dış katman içe aktarmaz | `test_modules_do_not_import_broker_adapters_or_outer_layers` |
| `pika`'yı yalnızca RabbitMQ adaptörü içe aktarır | `test_only_the_rabbitmq_adapter_imports_pika` |
| Olay DTO'ları ve aracı portları çerçeveden bağımsızdır | `test_event_vocabulary_and_broker_ports_are_framework_free` |
| Ordering bildirimlere bağımlı değildir | `test_ordering_does_not_depend_on_notifications` |
| Modül servisleri hâlâ asla commit etmez | `test_module_services_never_commit` |

Önceden var olan kurallar kalır:

| Kural | Test |
|---|---|
| Modüller arası içe aktarımlar `contract` üzerinden gider | `test_module_cross_imports_only_the_contract` |
| Sözleşmeler kendi kendine yeterlidir | `test_contracts_do_not_depend_on_other_module_contracts` |
| Modül grafiği çevrimsizdir | `test_module_dependency_graph_is_acyclic` |
| API yalnızca sözleşmeleri içe aktarır | `test_api_edge_imports_only_module_contracts` |
| Paylaşılan çekirdek modülleri bilmez | `test_shared_kernel_does_not_know_about_modules_or_outer_layers` |
| Domain, sözleşmeler, kurallar ve portlar çerçeveden bağımsızdır | `test_domain_contract_rules_and_ports_are_framework_free` |
| Her tablo sahibine göre öneklidir | `test_every_table_is_prefixed_with_its_owner` |
| Modüller arası yabancı anahtar yoktur | `test_no_foreign_key_crosses_a_module_boundary` |

### Testleri çalıştırma

```bash
pytest
# veya
python -m pytest -q
```

Beklenen sonuç:

```text
159 passed
```

### Paketin kanıtladığı şeyler

- Her Aşama 4 iş davranışı hâlâ çalışır.
- Ödeme akışı, sipariş commit edildikten sonra tam olarak bir `OrderPlaced` yayınlar.
- Bir ret ve yetersiz stok geri alması hiçbir şey yayınlamaz.
- İptal, iade bayrağıyla `OrderCancelled` yayınlar.
- Bir tüketici kendi işleminde çalışır ve yeni bir kapsamdan okunabilir.
- Bir yayınlama hatası siparişi ve stoğu dayanıklı bırakır ve bildirimi kaybeder.
- Modüller bir aracı adaptörünü içe aktaramaz ve yalnızca bir dosya `pika`'yı içe aktarır.
- API yüzeyi hâlâ 14 yolda 19 işlemdir.

### Paketin kanıtlamadığı şeyler

- RabbitMQ'nun erişilebilir veya doğru yapılandırılmış olduğunu. RabbitMQ adaptörü okunarak ve bir
  derleme/içe aktarma kontrolüyle çalıştırılır, canlı bir aracıya karşı entegrasyon testiyle değil.
- Yeniden teslim edilen bir olayın tekilleştirildiğini. Tekilleştirilmez.
- Kaybolan bir olayın kurtarılabilir olduğunu. Outbox olmadan değildir.
- Worker'ın bozuk mesajlardan sağ çıktığını. Nack eder ve düşürür.

Bu boşluklar sonraki aşamaların işidir, gizli hatalar değil.

### Kullanımdan kaldırma uyarısı hakkında bir not

Starlette'in `TestClient`'ı `httpx` ile `httpx2` hakkında bir uyarı yayar. Zararsızdır ve mimariyle
ilgisizdir. Daha yeni bir `httpx` sabitlemek veya test istemcisini değiştirmek onu ortadan kaldırır.

---

## 17. Yerelde Nasıl Çalıştırılır?

### Gereksinimler

- Python 3.12 veya daha yeni
- `pip`
- Docker yok, harici veritabanı yok
- RabbitMQ yalnızca gerçek aracı yolunu istiyorsanız; varsayılan bellek arka ucu hiçbir şey gerektirmez

### Windows (PowerShell)

```powershell
cd 05-event-driven
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# testler
python -m pytest -q

# varsayılan bellek içi veriyolu ile API
python -m uvicorn app.main:app --reload
```

PowerShell etkinleştirmeyi engelliyorsa:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### macOS / Linux

```bash
cd 05-event-driven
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

İlk başlatma, Aşama 4 ile aynı sekiz tabloya sahip `ecommerce.db`'yi oluşturur. Bir API süreci, bir
Uvicorn worker'ı ve bir veritabanı dosyası vardır.

### Veritabanını sıfırla

Sunucuyu durdurun ve dosyayı silin:

```powershell
Remove-Item ecommerce.db
```

```bash
rm ecommerce.db
```

Sonraki başlatma boş bir şema oluşturur. Göç olmadığı için bir şema değişikliği de dosyayı silmeyi
gerektirir.

### Yapılandırma

Varsayılanları geçersiz kılmak için `.env.example`'ı `.env` olarak kopyalayın:

```text
DATABASE_URL=sqlite:///./ecommerce.db
ENVIRONMENT=development
LOG_LEVEL=INFO

BROKER_BACKEND=memory
BROKER_URL=amqp://guest:guest@localhost:5672/%2F
BROKER_EXCHANGE=ecommerce.events
BROKER_NOTIFICATION_QUEUE=ecommerce.notifications
BROKER_TIMEOUT_SECONDS=5
```

| Ayar | Varsayılan | Anlamı |
|---|---|---|
| `BROKER_BACKEND` | `memory` | `memory` veya `rabbitmq` |
| `BROKER_URL` | `amqp://guest:guest@localhost:5672/%2F` | `pika`'nın kullandığı AMQP URL'si |
| `BROKER_EXCHANGE` | `ecommerce.events` | Kalıcı topic exchange adı |
| `BROKER_NOTIFICATION_QUEUE` | `ecommerce.notifications` | Worker'ın tükettiği kalıcı kuyruk |
| `BROKER_TIMEOUT_SECONDS` | `5` | Bloklanan bağlantı zaman aşımı |

`Settings` ortam değişkenlerinden veya `.env`'den yüklenir ve `get_settings()` süreç başına bir örneği
önbelleğe alır.

### Olay yolunun çalışma zamanında göründüğü yer

Başlatma komutunda hiçbir şey olaylardan bahsetmez; mesele de budur. Modülerlik ve mesajlaşma sürecin
içindedir:

```text
uvicorn app.main:app
└── create_app()
    └── build_application()
        ├── dört modül servisi
        ├── istek başına bir EventCollector
        ├── InMemoryEventBus (varsayılan) veya RabbitMQEventBus
        └── istek başına bir SQLAlchemy oturumu
```

Sınırı görmek için Swagger UI'ı açın ve API yüzeyinin önceki aşamalarla aynı olduğunu fark edin. Sonra
`app/modules/ordering/service.py` dosyasını okuyun ve hiçbir aracı içe aktarımı olmadığını doğrulayın.

### Bellek modu: beş dakikalık tur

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

# 3. bildirim zaten vardır
curl -s localhost:8000/api/v1/customers/1/notifications

# 4. ret yolu hiçbir olay yayınlamaz
curl -s -X POST localhost:8000/api/v1/customers/1/cart/items -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":1}'
curl -s -X POST localhost:8000/api/v1/customers/1/orders -H "Content-Type: application/json" \
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'
curl -s localhost:8000/api/v1/customers/1/notifications

# 5. iptal ikinci olayı yayınlar
curl -s -X POST localhost:8000/api/v1/orders/1/cancel
curl -s localhost:8000/api/v1/customers/1/notifications
```

### RabbitMQ modu

Laboratuvar RabbitMQ'yu kurmaz. Kullanılabilir olduğu bir makinede:

```bash
# terminal 1 - aracının zaten çalıştığı varsayılır
# terminal 2 - API
export BROKER_BACKEND=rabbitmq
python -m uvicorn app.main:app --reload

# terminal 3 - worker
export BROKER_BACKEND=rabbitmq
python -m app.worker
```

PowerShell:

```powershell
$env:BROKER_BACKEND = "rabbitmq"
python -m uvicorn app.main:app --reload
```

İkinci bir terminalde:

```powershell
$env:BROKER_BACKEND = "rabbitmq"
python -m app.worker
```

Sonra aynı curl akışını çalıştırın. Ödeme akışı, worker bildirimi yazmadan önce `201` döndürür. Görünmesi
için bildirimler uç noktasını yoklayın.

**Worker'ı ödeme akışı trafiğinden önce başlatın.** Üretici exchange'i bildirir ama kuyruğu bildirmez;
kuyruğu worker bildirir ve bağlar. Bir mesaj yayınlandığında hiçbir kuyruk bağlı değilse RabbitMQ onu
düşürür.

### Raporlanan sayılar

Bu makinede paket **159 passed, 1 warning** raporlar. Uyarı yukarıda açıklanan Starlette/httpx kullanımdan
kaldırma notudur.

---
## 18. Sık Yapılan Hatalar

### 1. İşlemin içinde yayınlamak

```python
# yanlış: aracı, veritabanının sonra geri alacağı bir olguyu kabul edebilir
self.session.add(order)
self.publisher.publish(OrderPlaced(...))
self.session.commit()
```

Commit'ten sonra yayınlayın. Hayalet olaylar kaybolan olaylardan daha kötüdür, çünkü tüketiciler olgunun
asla doğru olmadığını anlayamaz.

### 2. Commit sonrası yayınlamanın tam bir çözüm olmadığını unutmak

```python
# dürüst ama eksik: commit başarılı, yayınlama başarısız, olay gitti
self.session.commit()
self.publisher.publish(event)
```

Bu aşamanın bilinçli konumudur, üretim cevabı değil. Boşluğu outbox kapatır. Boşluğun yokmuş gibi
davranmak hatadır.

### 3. Bir modülün aracı adaptörünü içe aktarmasına izin vermek

```python
# yanlış: ordering artık taşımaya bağımlı
from app.messaging.rabbitmq import RabbitMQEventBus
# yanlış: modül olayların nasıl teslim edildiğini bilir
from app.messaging.memory import InMemoryEventBus
```

Modüller mesajlaşma paketinden `app.messaging.events` ve başka hiçbir şey içe aktaramaz. Mimari testi bunu
zorlar.

### 4. Bir modülün commit etmesine izin vermek

```python
# yanlış: sipariş stok veya ödemeden önce commit eder ve istek artık geri alınamaz
self.session.commit()
```

Modül servisleri ve depoları hâlâ `flush()` çağırır, asla `commit()` değil. İstek sınırının sahibi bileşim
köküdür; teslimat sınırının sahibi tüketici adaptörüdür.

### 5. Tüketicide istek oturumunu yeniden kullanmak

```python
# yanlış: tüketici zaten kapanmış veya kapanmak üzere olan bir işlemi paylaşır
def __call__(self, event):
    NotificationService(self.request_session, ...)
```

`Application.new_session`'dan yeni bir oturum açın. Tüketici, isteği hiç görmemiş bir worker'da çalışabilir.

### 6. Olayı komuta dönüştürmek

```python
# yanlış: olay tüketiciye ne yapacağını söyler
class SendOrderConfirmation:
    ...
```

Olay bir olgu belirtir: `OrderPlaced`. Tüketici, onay e-postasının doğru tepki olduğuna karar verir. Olay
kılığındaki bir komut gizli bir bağımlılık yaratır.

### 7. Olayları şimdiki zamanda veya emir kipinde adlandırmak

```python
# yanlış
class PlaceOrder: ...
class SendEmail: ...
```

Geçmiş zamanı kullanın: `OrderPlaced`, `OrderCancelled`. Bir olgu zaten olmuştur ve reddedilemez.

### 8. Olay DTO'larını değiştirilebilir yapmak

```python
# yanlış: bir tüketici olguyu yeniden yazabilir ve eşitlik güvenilmez hâle gelir
@dataclass
class OrderPlaced:
    order_id: int
```

`@dataclass(frozen=True, slots=True)` kullanın. Olaylar değerlerdir.

### 9. İnce bir olay gönderip üreticiye geri çağrı yapmak

```python
# yanlış: tüketici artık ordering'in veritabanına ihtiyaç duyar, olay hiçbir şey kazandırmadı
event = OrderPlaced(event_id=..., order_id=42)
# tüketici:
order = ordering_client.get_order(42)
```

Tüketicinin ihtiyaç duyduğu olguları taşıyın. `OrderPlaced` tam bu nedenle müşteri adını, alıcıyı, tutarı
ve satırları içerir.

### 10. Tüm aggregate'i göndermek

```python
# yanlış: iç durum, ORM alanları ve sağlayıcı referansları genel bir sözleşmeye sızar
payload = order.__dict__
```

Entegrasyon olayı serileştirilmiş bir veritabanı satırı değil, genel bir sözleşmedir. Başka bir bağlamın
meşru olarak görebileceği alanları seçin.

### 11. Olay kimliğini unutmak

Kararlı bir kimliği olmayan bir olay izlenemez, tekilleştirilemez veya uzlaştırılamaz. `event_id` zarfın
parçasıdır ve RabbitMQ `message_id`'si olur.

### 12. Tam olarak bir kez teslimat varsaymak

RabbitMQ en az bir kez teslim eder. Tüketici commit'i ile onay arasında bir çökme yeniden teslimata neden
olur. Bir idempotency anahtarı olmadan bildirim yinelenir. "Etkin olarak bir kez" deyin ancak tüketici
idempotent olduğunda.

### 13. Anında tutarlılık varsaymak

```python
# yanlış: RabbitMQ ile worker olayı henüz tüketmemiş olabilir
checkout(...)
notifications = get_notifications(customer_id)
assert notifications.total == count_before + 1
```

Bu doğrulama bellek modunda geçerli, RabbitMQ modunda geçersizdir. Determinizm gerektiren testler bellek
veriyolunu kullanır; üretim istemcileri bir gecikmeye tolerans göstermelidir.

### 14. Yayınlama hatalarını yutmak

```python
# yanlış: sipariş başarılı, bildirim kayıp ve kimse bilmiyor
try:
    self.publisher.publish(event)
except Exception:
    pass
```

`EventPublishError`'ın günlüğe veya çağırana yüzeye çıkmasına izin verin. Sessiz kayıp gürültülü hatadan
daha kötüdür.

### 15. Tüketici commit etmeden önce onaylamak

```python
# yanlış: onaydan sonra bir çökme mesajı sonsuza dek kaybeder
channel.basic_ack(delivery_tag=method.delivery_tag)
handler(event)
```

Yalnızca işleyici döndükten ve işlemi commit ettikten sonra onaylayın.

### 16. Zehirli bir mesajda requeue ile nack etmek

```python
# yanlış: her zaman başarısız olan bir mesaj sonsuza dek döner
channel.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
```

Laboratuvar requeue olmadan nack eder, bu mesajı kaybeder ama sonsuz döngüyü önler. Bir üretim sistemi
yeniden deneme sayacı ve ölü mektup kuyruğu kullanır.

### 17. Bellek içi veriyolunu üretim altyapısı olarak görmek

Bellek veriyolu tek bir süreçte yaşar. Bir worker'a teslim edemez, yeniden başlatmadan sağ çıkamaz veya
ikinci bir servise fan-out yapamaz. Deterministik testler ve altyapısız yerel çalıştırma için vardır.

### 18. Yalnızca bellek yolunu test etmek

Bellek yolu mimariyi kanıtlar, taşımayı değil. En azından RabbitMQ adaptörünü okuyun ve aracı erişilemez
hatasının `EventPublishError`'a dönüştüğünü doğrulayın. Laboratuvarın paketi yalnızca bellek yolunu
çalıştırır çünkü RabbitMQ kurulu değildir.

### 19. Kuyruğu yalnızca tüketicide bildirip önceki mesajları beklemek

Üretici exchange'i bildirir; worker kuyruğu ve bağlamaları bildirir. Bağlama var olmadan önce yayınlanan
bir mesaj düşürülür. Önce worker'ı başlatın veya topolojiyi üreticilerden önce sağlayın.

### 20. Yanlış yönlendirme anahtarına yayınlamak

```python
# yanlış: tüketici order.placed'e bağlıdır, bu mesaj asla ulaşmaz
routing_key="OrderPlaced"
```

`order.placed` olan `event.event_type` kullanın. Üreticiyi ve bağlamayı tek bir sözlükte tutun.

### 21. Farklı tüketici grupları arasında bir kuyruğu paylaşmak

Kuyruk bir tüketici grubudur. İki servis aynı olaya ihtiyaç duyuyorsa her birine exchange'e bağlı kendi
kuyruğunu verin. Bir kuyruğu paylaşmak onları rekabete sokar ve mesajları böler.

### 22. Olay şemasını plan olmadan değiştirmek

Zorunlu bir alan eklemek eski tüketicileri bozar; bir alanı yeniden adlandırmak ayrıştırıcıları bozar.
Zarfın bu aşamada sürüm alanı yoktur. Bir üretim değişikliği bir sürüm, hoşgörülü bir okuyucu veya
koordineli bir dağıtım gerektirir.

### 23. Olay yükünün Pydantic veya ORM nesneleri taşımasını sağlamak

```python
# yanlış: tel formatı üreticinin çerçevesini sızdırır
payload = OrderRead.model_dump()
```

Olaylar JSON uyumlu alanlara sahip düz dataclass'lardır. Taşıma Pydantic veya SQLAlchemy'yi bilmemelidir.

### 24. Tüketici adaptörüne iş mantığı koymak

Tüketici bir olayı bir modül çağrısına eşler. Toplam hesaplamaz, iptal kurallarına karar vermez veya SQL
yazmaz. Bunlar modül servisine aittir. Adaptör iş durumu hakkında bir `if` geliştirirse mantık yanlış
yerdedir.

### 25. Geçişi kaybeden iptalin yayın yapmasını beklemek

Eşzamanlı bir iptal `409 concurrent_update` alır ve hiçbir olay hazırlamaz. Yalnızca siparişi gerçekten
`CONFIRMED`'dan `CANCELLED`'a taşıyan istek `OrderCancelled` yayınlar. Her denemede yayınlamak yinelenen
olgular yaratırdı.

### 26. Bildirimler okumasında müşteri kontrolünü unutmak

Bildirimler modülü bilinçli olarak müşteriler hakkında hiçbir şey bilmez. HTTP kenarı önce
`scope.customers.get(customer_id)` çağırır, böylece bilinmeyen bir müşteri yine de `404` döndürür. Bu
kontrolü kaldırın ve uç nokta var olmayan bir müşteri için boş `200` döndürerek API sözleşmesini bozar.

### 27. Bir kısa yolun derlenmesi için koruma testini zayıflatmak

Bir modül içinde aracı adaptörünü içe aktarmak uygunsa doğru cevap çağrıyı bileşim köküne taşımaktır,
mimari testini silmek değil. Test mimaridir.

---

## 19. Avantajlar

1. **Ödeme akışı işlemi daha küçüktür.** Artık bildirim işi içermez. İş kritik yolu yalnızca siparişin
   ihtiyaç duyduğu şeyi yazar.
2. **Bağımlılık tersine çevrilmiştir.** Ordering bir olgu yayınlar; bildirimler abone olur. Ordering artık
   bildirimler sözleşmesini içe aktarmaz.
3. **Tüketici bağımsız başarısız olabilir.** Bir bildirim hatası, ödemesi yapılmış bir siparişi geri
   almaz.
4. **Üretici kodunu düzenlemeden tüketici ekleyebilir.** Yeni bir abone exchange'e bir kuyruk bağlar.
5. **Yük çıkarmaya hazırdır.** `OrderPlaced` zaten tüketicinin ihtiyaç duyduğu her şeyi içeren JSON'dur;
   tüketiciyi bir worker'a taşımak taşımayı değiştirir, üreticiyi değiştirmez.
6. **İş yazımı atomik kalır.** Sipariş, stok ve ödeme hâlâ tek işlemi paylaşır, dolayısıyla fazla satış ve
   kısmi siparişler imkânsız kalır.
7. **Tasarım aracı olmadan test edilebilir.** Portlar artı deterministik bir bellek veriyolu, başarı ve
   hata yollarını sıradan birim/entegrasyon testleri hâline getirir.
8. **Hata modu görünürdür.** Çift yazma boşluğu bir yeniden deneme kütüphanesinin arkasına gizlenmez;
   testler tam olarak neyin sağ kaldığını ve neyin kaybolduğunu gösterir.
9. **API değişmez.** İstemciler aynı 19 işlemi korur; yalnızca teslimat zamanlaması değişir.
10. **Mesajlaşma sınırı zorlanır.** Modüller bir aracı adaptörünü içe aktaramaz ve yalnızca bir dosya
    `pika`'yı içe aktarır.

---

## 20. Dezavantajlar

1. **Zamanla tutarlılığı akıl yürütmek daha zordur.** Bir istemci siparişi bildirimi olmadan gözlemleyebilir.
   Her okuma yolu pencereye tolerans göstermelidir.
2. **Kaybolan bir olay sessizdir.** Commit sonrası doğrudan yayınlama teslimatı garanti edemez. Outbox
   olmadan operatörün tekrar oynatacak dayanıklı bir kaydı yoktur.
3. **Yinelenenler mümkündür.** En az bir kez teslimat artı idempotent olmayan tüketici, yinelenen
   bildirimler demektir.
4. **Daha fazla hareketli parça.** Bir olay sözlüğü, iki adaptör, bir tüketici, bir worker ve beş yeni ayar
   vardır.
5. **Daha fazla hata modu.** Aracı kapalı, kuyruk bağlı değil, worker kapalı, işleyici hata veriyor, süreç
   commit'ten sonra ölüyor, süreç onaydan önce ölüyor.
6. **Operasyonel bilgi gerekir.** Exchange'ler, kuyruklar, bağlamalar, dayanıklılık, onaylar ve prefetch
   artık sistemin parçasıdır.
7. **Hata ayıklama daha az doğrusaldır.** Bir istek artık tüm hikâyeyi içermez; geri kalanı bir aracıda ve
   bir worker günlüğündedir.
8. **Gerçek taşımayı test etmek pahalıdır.** Paket bellek veriyolunu kullanır; RabbitMQ adaptörü burada bir
   entegrasyon testiyle kapsanmaz.
9. **Olay şeması bir sözleşme olur.** Değiştirmek koordinasyon, sürümleme ve hoşgörülü okuyucular gerektirir.
10. **Aynı HTTP davranışı için daha fazla kod.** Aşama 5, Aşama 4'ten daha büyüktür ve aynı API'yi sunar.
    Fazladan kod özellik değil, ayrışma satın alır.

### Dürüst ödünleşim

Aşama 4 güçlü tutarlılığı ve daha kısa bir mimariyi seçti. Aşama 5 daha küçük bir işlemi ve daha gevşek bir
bağı seçer. Hiçbiri bedava değildir. Doğru soru "hangisi daha iyi?" değil, "hangi yan etki anında olmalı ve
hangisi zamanla tutarlı olabilir?" sorusudur.

Onay e-postası bekleyebilir. Stok rezervasyonu bekleyemez. Aşama 5 bu çizgiyi açıkça çizer.

---

## 21. Bu Mimariyi Ne Zaman Kullanmalıyız?

Olay güdümlü bir tasarımı şu durumlarda kullanın:

- bir yan etki kullanıcının kararını değiştirmeden gecikebiliyorsa (e-posta, analitik, arama dizini,
  öneri yenileme),
- aynı olguyla sonunda birden fazla tüketici ilgilenecekse,
- üretici ve tüketici farklı ekiplere aitse veya ayrı dağıtılacaksa,
- üçüncü taraf bir entegrasyon yavaş veya güvenilmezse ve iş işlemini bloklamamalıysa,
- ani yükler için dayanıklı bir tampona veya olguları tekrar oynatma yeteneğine ihtiyacınız varsa,
- bir aracıyı işletmeye ve kuyruklarını izlemeye zaten hazırsanız,
- etkilenen okuma yolları için zamanla tutarlılık kabul edilebilirse,
- tüketicileri idempotent yapabiliyorsanız ve zehirli mesajlar için bir planınız varsa.

En güçlü sinyal, **bağımsız hata alanlarına sahip birden fazla tüketicidir**. Hemen her zaman başarılı
olması gereken tek bir tüketici genellikle kılık değiştirmiş eşzamanlı bir çağrıdır.

---

## 22. Bu Mimariyi Ne Zaman KULLANMAMALIYIZ?

Şu durumlarda olayları devreye sokmayın:

- yan etki aynı atomik kararın parçası olmalıysa (ödeme çekimi, stok rezervasyonu),
- tam olarak bir tüketici varsa ve hemen çalışması gerekiyorsa,
- ekip bir aracıyı işletemiyorsa,
- iş hiçbir gecikme veya yinelenmeye tolerans göstermiyorsa,
- basit bir fonksiyon çağrısı ve tek işlem gereksinimleri zaten karşılıyorsa,
- tek neden "mikroservisler modern" ise,
- idempotency yoksa ve eklemek için bir plan yoksa ama işlem doğal olarak idempotent değilse,
- hata ayıklama ve izlenebilirlik zaten zayıfsa; bir aracı onları daha kötü yapar,
- yük veritabanının büyük bölümünü çoğaltacaksa ve şemasının sahibi kimse yoksa.

Tek işleme sahip modüler bir monolit genellikle daha iyi cevaptır. Aşama 4 düzeltilmesi gereken bir hata
değil, Aşama 5'in bilinçli olarak ayrıldığı temeldir.

---

## 23. Önceki Uygulamalarla Karşılaştırma

### Aşama 5 nerede duruyor?

| Boyut | Aşama 1 Katmanlı | Aşama 2 Clean | Aşama 3 Altıgen | Aşama 4 Modüler Monolit | Aşama 5 Olay Güdümlü |
|---|---|---|---|---|---|
| Düzenleme ilkesi | Teknik katmanlar | Eş merkezli bağımlılık kuralı | Çekirdek artı adaptörler | İş yetenekleri | Yetenekler artı eşzamansız entegrasyon |
| Genel yüzey | Servis sınıfları | Kullanım durumu sınıfları | 18 sürücü portu | Modül başına bir `contract.py` | Sözleşmeler artı entegrasyon olayları |
| Özellikler arası erişim | Herhangi bir servis herhangi bir depoyu kullanabilir | Herhangi bir kullanım durumu herhangi bir depoyu kullanabilir | Herhangi bir kullanım durumu herhangi bir portu kullanabilir | Yalnızca başka bir modülün sözleşmesi | Okumalar için sözleşme; yan etkiler için olaylar |
| Veri sahipliği | Tek şema | Tek şema | Tek şema | Modül başına önekli tablolar | Aynı tablolar; tüketici kendi yazar |
| Modüller arası referanslar | Yabancı anahtarlar | Yabancı anahtarlar | Yabancı anahtarlar | Düz tam sayı kimlikler | Düz kimlikler; kendi kendine yeten olay yükleri |
| İşlem sınırı | Servis commit eder | İş birimi commit eder | İş birimi commit eder | İstek kapsamı bir kez commit eder | İş yazımı commit eder; tüketici ayrı commit eder |
| Bildirim teslimatı | İstek içinde eşzamanlı | İstek içinde eşzamanlı | İstek içinde eşzamanlı | İstek içinde eşzamanlı | Eşzamansız olay |
| Tutarlılık | Güçlü | Güçlü | Güçlü | Güçlü | Bildirimler için zamanla |
| Dağıtılabilir birimler | 1 | 1 | 1 | 1 | 1 API + isteğe bağlı worker |
| Taşımalar | HTTP | HTTP | HTTP + CLI | HTTP | HTTP + aracı |
| Test sayısı | 87 | 118 | 161 | 138 | 159 |
| Ana yeni ders | Kaygıların ayrılması | Bağımlılık tersine çevirme | Portlar ve ikame edilebilirlik | Özellik sahipliği ve zorlanabilir dikişler | Eşzamansız entegrasyon ve zamanla tutarlılık |
| En uygun olduğu yer | Kurallı basit CRUD | Domain ağırlıklı tek ürün | Birden fazla taşıma veya sağlayıcı | Birkaç yetenekle büyüyen ürün | Bağımsız tüketicileri olan bir yan etki veya gelecekteki bir ayrım |

Beşi de 14 yolda aynı 19 işlemi sunar. Satırları karşılaştırılabilir kılan şey budur: API bir sabittir,
dolayısıyla farklar işlevsel değil mimaridir.

### Ölçülen boyut, Aşama 4'e karşı Aşama 5

| Metrik | Aşama 4 Modüler Monolit | Aşama 5 Olay Güdümlü |
|---|---:|---:|
| Uygulama dosyaları | 62 | 69 |
| Uygulama satırları (toplam) | 3,891 | 4,672 |
| Uygulama satırları (boş olmayan) | 3,159 | 3,785 |
| Test dosyaları | 24 | 25 |
| Test satırları (toplam) | 2,173 | 2,635 |
| Test satırları (boş olmayan) | 1,635 | 2,014 |
| Testler | 138 | 159 |

Aşama 5, tamamen aynı HTTP davranışı için **boş olmayan uygulama satırlarında yaklaşık %20**, **boş
olmayan test satırlarında %23** daha büyüktür. Büyüme yedi yeni uygulama dosyası, bir yeni test dosyası ve
21 yeni testtir. Bu, eşzamansız bir dikişin dürüst maliyetidir.

Satır sayıları bir kalite puanı değildir. Ayrışmanın bedava olmadığını gösterirler: bir olay sözlüğü, iki
adaptör, bir tüketici ve bir worker yazılmalı ve test edilmelidir.

### Gerçekten ne iyileşti?

1. **Ödeme akışı işlemi artık bildirim işi içermiyor.** Sipariş yolu daha kısa ve yanıt artık bir yan
   etkiyi beklemiyor.
2. **Ordering bildirimlere bağımlı değil.** Bağımlılık artık paylaşılan bir sözlüğe işaret ediyor ve
   tüketici de aynı sözlüğe işaret ediyor.
3. **Tüketici kendi işleminin sahibi.** Bir bildirim hatası, ödenmiş bir siparişi geri almadan yeniden
   denenebilir veya incelenebilir.
4. **Olay yükü çıkarmaya hazır.** Serileştirilebilir, kendi kendine yeterli ve taşımadan bağımsızdır.
5. **Hata modu açık.** Testler, kayıp bildirimli commit edilmiş bir siparişi gösterir; bu tam olarak bir
   outbox'un çözdüğü sorundur.
6. **Aracı bir portun arkasında.** Testler ve yerel çalıştırmalar altyapı gerektirmez.

### Neyin zorlaştığı

1. **Sistem zamanla tutarlıdır.** Bir istemci siparişi onayından önce görebilir.
2. **Kaybolan olayların kurtarılması yoktur.** Outbox ve tekrar oynatma aracı yoktur.
3. **Yinelenenlerin savunması yoktur.** Idempotency deposu yoktur.
4. **Daha fazla hata modu vardır.** Aracı, kuyruk bağlaması, worker, işleyici, onay, yeniden teslimat.
5. **Daha fazla operasyonel yüzey vardır.** Beş ayar ve ikinci bir süreç.
6. **Olay şeması genel bir sözleşmedir.** HTTP API ile aynı özeni gerektirir.
7. **Gerçek taşıma entegrasyon testinden geçmez.** Bellek veriyolu tasarımı kanıtlar, RabbitMQ'yu değil.

### Eşzamanlı ve eşzamansız, somut olarak

```text
Eşzamanlı (Aşama 4)
-------------------
checkout()
  sipariş yaz
  stok rezerve et
  kartı çek
  bildirim yaz
  commit
201 döndür

Eşzamansız (Aşama 5)
--------------------
checkout()
  sipariş yaz
  stok rezerve et
  kartı çek
  OrderPlaced hazırla
  commit
OrderPlaced yayınla
201 döndür
                         consumer()
                           bildirim yaz
                           commit
```

Birincisinin bir hata alanı ve bir tutarlılık garantisi vardır. İkincisinin her birinden iki tane vardır ve
bir mesajla bağlanırlar. İkincisi "daha gelişmiş" değildir; bildirim gecikebiliyorsa uygundur.

### Kuyruk ve olay veriyolu, somut olarak

| Soru | Kuyruk | Olay veriyolu |
|---|---|---|
| Teslimat hedefi | Gruptaki bir worker | Her abone tüketici grubu |
| Tipik kullanım | İş dağıtımı | Olgular ve bildirimler |
| Hata yalıtımı | Başarısız bir iş başka bir worker tarafından yeniden denenir | Her tüketici bağımsız başarısız olur |
| Laboratuvar uygulaması | RabbitMQ kuyruğu + manuel onay | `EventPublisher` / `EventSubscriber` portları |
| Laboratuvar topolojisi | Bir kalıcı kuyruk | Topic exchange + tüketici başına bir kuyruk |

Laboratuvar, bir tüketicili olay veriyolunu uygulamak için bir kuyruk kullanır. İkinci bir tüketici aynı
exchange'e bağlı ikinci bir kuyruk eklerdi.

### Doğrudan yayınlama ve outbox

| Yön | Aşama 5 doğrudan yayınlama | Aşama 8 outbox |
|---|---|---|
| Olay dayanıklılığı | Yalnızca aracı | Veritabanı satırı artı aracı |
| Commit sonrası çökme | Olay kayıp | Aktarıcı yeniden başlatmada yeniden dener |
| İş işlemi | Commit et, sonra yayınla | İş satırları artı olay satırı, tek commit |
| Ekstra tablo | yok | var |
| Ekstra süreç | yok | aktarıcı worker |
| Yinelenme riski | en az bir kez | en az bir kez, artı tekilleştirme |
| Karmaşıklık | daha düşük | daha yüksek |
| Doğruluk | en iyi çaba | kurtarmalı en az bir kez |

Outbox teslimatı tam olarak bir kez yapmaz. Olayı **dayanıklı ve yeniden denenebilir** yapar. Aşama 5'in
eksik olduğu özellik budur.

### Çıkarma dikişleri

```mermaid
flowchart LR
    subgraph Today["Aşama 5: bir API süreci + isteğe bağlı worker"]
        OM["ordering modülü"]
        CM["customers modülü"]
        KM["catalog modülü"]
        NM["notifications modülü"]
        EV["olay sözlüğü<br/>OrderPlaced, OrderCancelled"]
        BUS["bellek veriyolu veya RabbitMQ"]
        DB[("tek SQLite şeması<br/>önekli tablolar")]

        OM -->|"Customers sözleşmesi"| CM
        OM -->|"Catalog sözleşmesi"| KM
        OM -->|"olay ekle"| EV
        EV --> BUS
        BUS -->|"tüket"| NM
        OM --> DB
        CM --> DB
        KM --> DB
        NM --> DB
    end

    subgraph Later["Aşama 6: servisler"]
        OS["ordering servisi"]
        CS["customers servisi"]
        KS["catalog servisi"]
        NS["notifications servisi"]
        MQ[["aracı"]]
        ODB[("ordering DB")]
        CDB[("customers DB")]
        KDB[("catalog DB")]
        NDB[("notifications DB")]

        OS -->|"HTTP"| CS
        OS -->|"HTTP"| KS
        OS -->|"olay"| MQ
        MQ -->|"olay"| NS
        OS --> ODB
        CS --> CDB
        KS --> KDB
        NS --> NDB
    end

    Today -. "olay zaten bir süreç sınırını aşıyor" .-> Later
```

Olay dikişi, Aşama 6'nın modülleri bildirim akışını yeniden tasarlamadan ayırabilmesinin nedenidir. Olayın
zaten serileştirilmiş bir yükü, bir yönlendirme anahtarı ve kendi işlemine sahip bir tüketicisi vardır.
Değişen şey taşıma uç noktasıdır, olgunun şekli değil.

**Sağ kalmayan** şey stok için paylaşılan ödeme akışı işlemidir. Ordering ve catalog hâlâ eşzamanlı bir
çağrıya (veya bir saga'ya) ihtiyaç duyar, çünkü stok rezerve edilmeden müşteriye "sipariş verildi"
denemez. Aşama 8'in saga çalışması bu sorunun dağıtık sürümünü ele alır.

### Dürüst sonuç

Aşama 4 "bu kararın ve bu verinin sahibi kim?" diye sordu. Aşama 5 farklı bir soru sorar: "bu etki
kullanıcı bir cevap almadan önce gerçekleşmek zorunda mı?"

Onay e-postası için cevap hayırdır. Stok rezervasyonu ve ödeme onayı için cevap evettir. İyi bir olay
güdümlü tasarım "her şeyi eşzamansız yap" değil, tutarlılık sınırını doğru yere çizmek ve sonuçları her
iki tarafta açıkça belirtmektir.

Aşama 4 ile Aşama 5'i karşılaştırmanın en faydalı sonucu, bir olayın bedava ayrışma olmadığını görmektir.
Bu bir takastır: daha küçük bir işlem ve tersine çevrilmiş bir bağımlılık, bedeli zamanla tutarlılık,
yinelenme riski ve yalnızca bir outbox'un kapatacağı kayıp olay boşluğudur.

---
## 24. İleri Düzey Öğrenme Alıştırmaları

1. **Pencereyi izleyin.** `BROKER_BACKEND=rabbitmq` ve çalışan bir worker ile çalıştırın. Ödeme akışını
   yapın, sonra bildirimler uç noktasını her 100 ms'de bir yoklayın. Worker zaten çalışırken zamanla
   tutarlılık penceresinin ne kadar sürdüğünü ve worker'ı on saniye durdurduktan sonra tekrar ölçün.
   İstemci her durumda ne görür?

2. **Commit ile onay arasında worker'ı öldürün.** Tüketici commit ettikten sonra ama RabbitMQ onayından
   önce geçici bir `time.sleep` ekleyin, sonra o uyku sırasında worker sürecini durdurun. Yeniden başlatın
   ve bildirim tablosunu inceleyin. Kaç satır var? Bunun neden tam olarak bir kez değil, en az bir kez
   olduğunu açıklayın.

3. **Tüketiciyi idempotent yapın.** `notifications_entries`'ye benzersiz kısıtlı bir `event_id` sütunu
   ekleyin veya küçük bir `processed_events` tablosu ekleyin. Yeniden teslimat deneyini tekrarlayın.
   Tekilleştirme kararı hangi katmana aittir: tüketici adaptörüne, bildirimler modülüne mi yoksa
   veritabanına mı?

4. **Minimal bir outbox inşa edin.** `event_id`, `event_type`, `payload` ve `published_at` içeren bir
   `ordering_outbox` tablosu ekleyin. Olayı siparişle aynı işlemde yazın. Yayınlanmamış satırları okuyup
   yayınlayan bir aktarıcı ekleyin. Commit ile yayınlama arasında süreci öldürün ve bildirimin sonunda
   geldiğini kanıtlayın.

5. **Commit sırasını bozun.** `AppScope.commit` içinde `self.publisher.publish(event)` satırını
   `self.session.commit()` üstüne taşıyın, sonra işlemi yayınlamadan sonra başarısız kılın. Hangi mevcut
   test hayalet olayı yakalar? Hiçbir test yakalamıyorsa bir tane yazın.

6. **Olay sözlüğü korumasını silin.** Bir modülü `app.messaging.memory` içe aktaracak şekilde değiştirin ve
   mimari paketini çalıştırın. Tam hata mesajını kaydedin. Sonra davranışı bileşim kökü üzerinden
   yönlendirin.

7. **Taşımayı değiştirin.** `asyncio.Queue` veya dosya destekli bir kuyruk kullanan ikinci bir
   `EventPublisher` uygulayın. Aynı olay DTO'larını ve aynı `AppScope.commit`'i koruyun. Uygulamada ne
   değişir, ne değişmez? RabbitMQ'nun hangi özelliklerini yeniden üretmek en zordur?

8. **İkinci bir tüketici ekleyin.** Her olayı bir metin dosyasına ekleyen küçük bir `audit` adaptörü
   oluşturun. RabbitMQ ile ona aynı exchange'e bağlı kendi kuyruğunu verin. Her iki tüketicinin de her
   olayı aldığını kanıtlayın. Neden bir kuyruğu paylaşmamalılar?

9. **`OrderShipped` ekleyin.** Durum `SHIPPED`'a geçtiğinde bir olay yayınlayın. Bildirim tüketicisini
   güncelleyin veya bir kargo tüketicisi ekleyin. Olayın hangi alanlara ihtiyacı var? Takip numarasını
   içermeli mi ve o numaranın sahibi kim?

10. **Olayı önce inceltip sonra kalınlaştırın.** `OrderPlaced`'ten `items` alanını çıkarın ve bir depo
    tüketicisinin ne yapmak zorunda kalacağını görün. Sonra tam ödeme sağlayıcı referansını ekleyin ve
    neden bu olaya ait olmadığını savunun. Orta yolu bulun ve gerekçelendirin.

11. **Olayı sürümleyin.** Zarfa `"version": 1` ekleyin ve `from_message`'ın yalnızca 1. sürümü kabul
    etmesini sağlayın. Sonra varsayımsal bir 2. sürümde zorunlu bir alan ekleyin ve hoşgörülü bir okuyucu
    tasarlayın. Kademeli bir dağıtım sırasında eski bir tüketiciye ne olur?

12. **Zehirli bir mesaj yayınlayın.** Bildirim kuyruğuna bilinmeyen `event_type` veya bozuk JSON içeren bir
    mesaj gönderin. Requeue'suz nack davranışını gözlemleyin. Bir ölü mektup kuyruğu ve yeniden deneme
    sayacı ekleyin. Bir mesaj ne zaman yeniden denenmeli ve ne zaman park edilmeli?

13. **Gecikmeyi ölçün.** Worker çalışırken ve durdurulmuşken bellek modu ile RabbitMQ modunda ödeme akışı
    yanıt süresini karşılaştırın. İsteğin hangi kısmı değişti? Fark aracıdan mı, tüketiciden mi yoksa
    işlem sınırından mı kaynaklanıyor?

14. **Kaybolan olayları uzlaştırın.** Bildirimi olmayan onaylanmış siparişleri bulan küçük bir betik yazın.
    Yayınlama hatasını zorladıktan sonra çalıştırın. Olayı doğru şekilde tekrar oynatmak için hangi
    bilgiye ihtiyacınız olurdu: yalnızca sipariş satırı mı yoksa bir outbox satırı mı? Farkı açıklayın.

15. **Aşama 6'yı tasarlayın.** Modüllerden servislere geçişi çizin. Hangi çağrılar eşzamanlı kalır
    (müşteri araması, stok rezervasyonu, ödeme) ve hangileri olay olur (bildirim, denetim, analitik)? Stok
    rezervasyonu bir ağı aştığında hangi yeni hata modları ortaya çıkar? Çizimi bir sonraki aşamaya
    getirin ve uygulamayla karşılaştırın.

---

## Buradan Başlayın

← [Aşama 4 — Modüler Monolit](../04-modular-monolith/README.tr.md) · [Laboratuvar Ana Sayfası](../README.tr.md) · [English](README.md)

**Sonraki:** [Aşama 6 — Mikroservisler](../06-microservices/README.tr.md) · [English](../06-microservices/README.md)
