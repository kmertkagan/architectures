# Software Architecture Learning Lab

Tek bir e-ticaret / sipariş yönetimi sistemi, **sekiz kez** ve sekiz farklı mimari ve desenle
gerçekleştirilmiştir. Aynı iş yetenekleri, anlamlı olduğu yerde aynı API şekli, bilinçli olarak farklı
yapı.

Amaç bir kazanan ilan etmek değil. Mimari ödünleşimleri somut hale getirmek: aynı checkout akışını
katmanlı bir monolitte, clean-architecture kod tabanında, modüler monolitte, olay tabanlı bir sistemde,
mikroservislerde, bir CQRS modelinde ve bir outbox/saga uygulamasında okuyup her birinin maliyetini
hissedebilmek.

> Her uygulama bağımsızdır. Aşama dizinleri arasında **paylaşılan uygulama kodu yoktur**.
> Tekrar bilinçlidir: her aşama kendi başına okunabilmelidir.

---

## İçindekiler

1. [İş Sistemi](#1-i̇ş-sistemi)
2. [Uygulamalar](#2-uygulamalar)
3. [Karşılaştırma Tablosu](#3-karşılaştırma-tablosu)
4. [Temel Karşılaştırmalar](#4-temel-karşılaştırmalar)
5. [Depo Yerleşimi](#5-depo-yerleşimi)
6. [Teknoloji Seçimleri](#6-teknoloji-seçimleri)
7. [Bu Lab Nasıl Kullanılır?](#7-bu-lab-nasıl-kullanılır)
8. [Dokümantasyon Konvansiyonları](#8-dokümantasyon-konvansiyonları)
9. [Yol Haritası](#9-yol-haritası)

---

## 1. İş Sistemi

Her aşama aynı temel yetenekleri gerçekleştirir:

| Yetenek | Davranış |
|---|---|
| Müşteriler | Oluşturma, okuma, kısmi güncelleme. Müşteri başına bir sepet. |
| Ürünler | Oluşturma, listeleme, arama, okuma, güncelleme, stok belirleme. |
| Sepet | Ekleme, birleştirme, adet değiştirme, çıkarma, toplamı güncel fiyatlardan hesaplama. |
| Checkout | Sepeti siparişe dönüştürme, fiyatları dondurma, stok ayırma, ödemeyi simüle etme. |
| Ödemeler | Simüle sağlayıcı: onaylama, reddetme, referans saklama, iptalde iade. |
| Siparişler | Detay, geçmiş, iptal, karşılama durumu geçişleri. |
| Stok | Atomik ayırma, red/iptal sonrası geri verme, fazla satışı engelleme. |
| Bildirimler | Kaydedilen ve API üzerinden incelenebilen simüle e-postalar. |

### Ortak iş kuralları

Bu kurallar sekiz uygulamanın tamamında değişmezdir. Karşılaştırmayı adil kılan şey budur.

1. **Para tamdır.** Tam sayı minor unit olarak saklanır, `Decimal` olarak sunulur.
2. **Sipariş geçmişi değiştirilemez.** Sipariş satırları ürün adını ve birim fiyatı dondurur.
3. **Sepet niyettir, rezervasyon değildir.** Stok yalnızca checkout'ta ayrılır.
4. **Fazla satış imkânsızdır.** Stok ayırma depolama seviyesinde atomiktir.
5. **Reddedilen ödeme stok tüketmemelidir.** Başarısızlık bildirilmeden önce stok geri verilir.
6. **İptal bir kez olur.** Stoğu geri verir ve başarılı ödemeyi tam olarak bir kez iade eder.
7. **Karşılama bir durum makinesidir.** `CONFIRMED → SHIPPED → DELIVERED`; iptal, stok ve finansal yan
   etkileri olduğu için ayrı bir use case'tir.
8. **Fiyatları ve toplamları istemci asla sağlamaz.** Sunucu hesaplar.

### Ödeme simülasyonu

Gerçek gateway yok. Sonu `0002` ile biten her kart numarası reddedilir; diğerleri onaylanır:

```
4242 4242 4242 4242  -> onaylandı
4000 0000 0000 0002  -> reddedildi
```

---

## 2. Uygulamalar

| # | Dizin | Mimari / desen | Durum |
|---|---|---|---|
| 01 | [`01-layered-architecture/`](01-layered-architecture/) | Katmanlı mimari (router → service → repository → model) | **Uygulandı** |
| 02 | [`02-clean-architecture/`](02-clean-architecture/) | Clean Architecture (domain, use case'ler, portlar, adapter'lar) | **Uygulandı** |
| 03 | [`03-hexagonal-architecture/`](03-hexagonal-architecture/) | Hexagonal / Ports & Adapters | **Uygulandı** |
| 04 | [`04-modular-monolith/`](04-modular-monolith/) | Açık modül sınırları olan modüler monolit | **Uygulandı** |
| 05 | [`05-event-driven/`](05-event-driven/) | RabbitMQ ile olay tabanlı mimari | **Uygulandı** |
| 06 | [`06-microservices/`](06-microservices/) | Bağımsız servisler ve bağımsız veri | **Uygulandı** |
| 07 | [`07-cqrs/`](07-cqrs/) | Okuma ve yazma modelleri ayrılmış CQRS | **Uygulandı** |
| 08 | [`08-advanced-patterns/`](08-advanced-patterns/) | Outbox, saga, idempotency, Redis önbellekleme | **Uygulandı** |

Her dizin şunları içerir:

- çalıştırılabilir kaynak kod,
- İngilizce `README.md`,
- aynı içerikle Türkçe `README.tr.md`,
- iş kurallarını kanıtlayan testler.

Aşamalar teker teker eklendi. Bir aşama ancak kodu çalışıyor ve testleri geçiyorsa "uygulandı"
olarak listelenir. Dokümantasyon koddan sonra, gerçekte var olan davranışa göre yazılır.

---

## 3. Karşılaştırma Tablosu

Sekiz satırın tamamı gerçek koda göre ölçülmüştür. Bir aşama ancak testleri geçtiğinde "uygulandı" olarak
işaretlenir.

| Mimari | Ana fikir | Karmaşıklık | Bakım kolaylığı | Ölçeklenebilirlik | Test edilebilirlik | Altyapı | En uygun kullanım |
|---|---|---|---|---|---|---|---|
| **01 Katmanlı** | Kodu HTTP, iş, kalıcılık ve veri katmanlarına ayır; bağımlılıklar aşağı baksın | Düşük | CRUD için iyi; domain karmaşıklaşınca bozulur | Yalnızca dikey; tek dağıtılabilir birim, tek veritabanı | Orta: saf kurallar kolay, use case'ler gerçek DB ister | Python süreci + SQLite | İç araçlar, admin arka uçları, MVP'ler, CRUD ağırlıklı sistemler |
| **02 Clean** | İş entity'leri ve use case'ler merkezde; framework ve DB kenarda | Orta | Yüksek: kurallar framework ve DB değişiminden sağ çıkar | Dikey; dağıtım sonradan bölünebilir | Yüksek: use case'ler fake'lerle test edilebilir | Python süreci + SQLite | İş kuralları önemsiz olmayan uzun ömürlü ürünler |
| **03 Hexagonal** | Uygulama çekirdeği etrafında açık portlar ve adapter'lar | Orta | Yüksek: adapter'lar taraflara göre değiştirilebilir | Dikey; adapter'lar bağımsız ölçeklenir | Yüksek: driven ve driving adapter'lar ikame edilebilir | Python süreci + SQLite | Birden fazla transport veya depolama arka ucu olan sistemler |
| **04 Modüler Monolit** | Tek dağıtım, güçlü modül sınırları ve modül sahipliğinde veri | Orta–Yüksek | Sınırlar korunursa yüksek | Modül bazında yatay (kopyalarla ölçekleme) | Modül içinde yüksek; sınırlarda sözleşme testleri | Tek süreç + modül şemalı tek DB | Dağıtık operasyon istemeden mikroservis disiplini isteyen ekipler |
| **05 Olay Tabanlı** | Modüller/servisler broker üzerinden olaylarla haberleşir | Yüksek | Orta: akışlar ayrışır ama izlemek zorlaşır | Yüksek: tüketiciler bağımsız ölçeklenir | Orta: broker ve async test düzeneği gerekir | RabbitMQ + worker'lar + DB | Bildirimler, entegrasyonlar, birden çok tüketicili iş akışları |
| **06 Mikroservisler** | Bağımsız dağıtılabilen, kendi verisi olan servisler | Çok yüksek | Orta: yerel akıl yürütme kolay, global akıl yürütme zor | En yüksek: bağımsız ölçekleme ve dağıtım | Servis başına yüksek, uçtan uca zor | Beş veritabanı + altı süreç + bir geçit | Bağımsız ekipleri ve ölçekleme ihtiyaçları olan büyük organizasyonlar |
| **07 CQRS** | Yazma modeli ile okuma modelini ayır, her birini optimize et | Yüksek | Orta: tutarlı tutulacak iki model | Yüksek: okuma ve yazma ayrı ölçeklenir | Orta: iki taraf ve projeksiyon doğruluğu test edilir | İki SQLite dosyası + süreç içi projeksiyon | Okuma ağırlıklı sistemler, panolar, karmaşık sorgu ihtiyaçları |
| **08 İleri Desenler** | Güvenilir olaylar için outbox, dağıtık işlemler için saga, idempotency, Redis cache | Çok yüksek | Orta: daha çok parça, ama hatalar açık | Yüksek | Orta–Yüksek: hata yolları bilinçli test edilmeli | RabbitMQ, Redis, DB, worker'lar | Ödeme akışları, dağıtık işlemler, at-least-once teslimat |

Karmaşıklık, kod satırıyla değil, güvenli bir değişiklik yapmadan önce yeni bir geliştiricinin öğrenmesi
gereken kavram sayısıyla ölçülür.

### Ölçülen boyut

| Aşama | Uygulama dosyası | Uygulama satırı (boş olmayan) | Test dosyası | Test satırı (boş olmayan) | Test |
|---|---:|---:|---:|---:|---:|
| 01 Katmanlı | 49 | 1.793 | 18 | 1.148 | 87 |
| 02 Clean | 58 | 3.233 | 29 | 2.033 | 118 |
| 03 Hexagonal | 63 | 3.650 | 35 | 2.471 | 161 |
| 04 Modüler Monolit | 62 | 3.159 | 24 | 1.635 | 138 |
| 05 Olay Tabanlı | 69 | 3.785 | 25 | 2.014 | 159 |
| 06 Mikroservisler | 86 | 5.375 | 18 | 2.079 | 111 |
| 07 CQRS | 51 | 3.619 | 25 | 1.846 | 130 |
| 08 İleri Desenler | 90 | 5.625 | 29 | 2.825 | 189 |

Sayılar her aşamanın üretim ve test Python dosyaları üzerinden sayılmıştır. Bir kalite puanı değildirler;
her sınırın maliyetini gösterirler. Hexagonal, açık port'lar, ikinci bir taşıma ve adapter ikame testleri
karşılığında Clean'e göre yaklaşık %13 daha fazla uygulama kodu ve %22 daha fazla test kodu ekler.
Modüler Monolit, CLI adapter'ını ve işlem başına port katmanını bıraktığı için Hexagonal'den biraz daha
küçüktür; ama katmanlı sürümden daha fazla sınıra özgü test taşır: taşıma kaldırmak boyut kazancıdır,
sözleşmeleri ve tablo sahipliğini zorlamak ise test maliyetidir. Olay Tabanlı, aynı HTTP API için Modüler
Monolit'ten boş olmayan uygulama satırlarında yaklaşık %20, boş olmayan test satırlarında %23 daha büyüktür:
büyüme bir olay sözlüğü, iki broker adapter'ı, bir tüketici, bir worker ve onların hata modlarını sabitleyen
testlerdir. Mikroservisler, aynı on dokuz işlem için Olay Tabanlı'dan boş olmayan uygulama satırlarında
yaklaşık %42 daha büyüktür, çünkü her servis kendi yapılandırmasını, veritabanı modülünü, hata sınıflarını,
saatini ve işleyicilerini, artı geçidi ve dört HTTP adaptörünü taşır. Test sayısı Aşama 3 ve Aşama 5'ten
düşüktür: servisler daha küçüktür ve uçtan uca kapsam süreç sınırlarını aşan sekiz senaryoda
yoğunlaşmıştır. Aşama 7, tek dağıtılabilir birime döndüğü için uygulama satırlarında Aşama 6'dan
küçüktür; ama komutlar, sorgular, projeksiyonlar ve mimari korumalar ayrı kapsam istediği için daha fazla
test dosyası vardır. Beş yerine iki veritabanı kullanır ve genel sözleşmeyi on dokuz işlemde tutar. Aşama 8,
tek aşamadaki en büyük büyümedir: dört altyapı sınırı (outbox, saga, idempotency deposu, önbellek) ve dört
yeni hata yolu test dosyası ekler; buna karşılık aynı on dokuz işlemi korur. Bu büyüme; yeniden denemeleri,
çökmeleri ve önbellek bayatlığını ummak yerine görünür karmanın bedelidir.

---

## 4. Temel Karşılaştırmalar

Bu lab'ın var olma nedeni bu sorulardır. Her biri burada tanıtılır ve kodun gerçekten kanıtlayabildiği
aşamada gösterilir. Bağlantılar aşamalar eklendikçe eklenir.

### Katmanlı vs Clean Architecture

Katmanlı mimari kodu **teknik katmana** (HTTP, iş, SQL) göre düzenler. Clean Architecture kodu **domain'e
uzaklığa** göre düzenler: entity'ler ve use case'ler merkezde, framework'ler ve veritabanları kenarda,
bağımlılıklar içe doğru.

Pratik fark altyapıyı değiştirdiğinizde ortaya çıkar. Aşama 1'de bir servis SQLAlchemy'nin `Session`'ını
import eder ve transaction'ları kendisi commit eder; Aşama 2'de bir use case repository arayüzlerine
bağımlıdır ve ORM bir adapter içinde yaşar. Aşama 1 testleri SQLite ister; Aşama 2 use-case testleri
bellek içi fake'ler kullanabilir.

Katmanlı başlaması daha ucuzdur. Clean, domain ve entegrasyon sayısı büyüdüğünde bakımı daha ucuzdur.

### Clean vs Hexagonal Architecture

Aynı çekirdek fikri paylaşırlar: domain, teslimat mekanizmalarına veya depolamaya bağımlı olmamalıdır.
Hexagonal sınırı **portlar** (arayüzler) ve **adapter'lar** (uygulamalar) ile açık hale getirir ve her
dış aktörü simetrik ele alır: HTTP, CLI, mesaj tüketicisi, veritabanı, ödeme sağlayıcısı.

Clean Architecture, adlandırılmış halkaları ve use-case interactor'ları olan katmanlı bir soğandır.
Hexagonal, bir çekirdek ile bir sol taraf (driving adapter'lar) ve bir sağ taraftır (driven adapter'lar).
Pratikte çoğu Hexagonal kod tabanı, farklı sözlüğe sahip Clean kod tabanıdır. Faydalı ayrım, her birinin
neyi vurguladığıdır: Clean bağımlılık yönünü ve use-case sınırlarını; Hexagonal simetriyi ve
değiştirilebilir adapter'ları vurgular.

### Modüler Monolit vs Mikroservisler

İkisi de modül sınırlarını uygular. Modüler monolit bunları **tek süreç ve tek dağıtımda** tutar;
mikroservis mimarisi her modülü **kendi sürecine ve genellikle kendi veritabanına** koyar.

Mikroservisler bağımsız dağıtım, bağımsız ölçekleme ve hata izolasyonu satın alır; karşılığında ağ
çağrıları, kısmi hata, dağıtık transaction'lar, sürümlenmiş sözleşmeler, kopya veri ve operasyonel yük
öder. Modüler monolit tasarım disiplininin çoğunu (açık sözleşmeler, modül sahipliğinde veri, başka
modülün tablolarına uzanmama) dağıtık sistem vergisi olmadan elde eder.

Doğru soru "monolit mi mikroservis mi" değil, "sınırlar ne kadar güçlü olmalı ve kim bağımsız dağıtım
yapmalı?" sorusudur.

Aşama 4 bu sorunun ilk yarısını kodla yanıtlar: dört modül, modül başına tek sözleşme dosyası, önekli
tablolar, modüller arası yabancı anahtar yokluğu ve istek kapsamlı tek transaction. Aşama 6 aynı
yetenekleri korur, ama her modüle kendi sürecini ve veritabanını verir; işte o noktada ucuz atomik
checkout bir saga veya outbox iş akışına dönüşür.

### Senkron vs Asenkron

Senkron çağrılar basittir: çağıran başarıyı veya hatayı hemen bilir ve tek transaction işi kapsayabilir.
Aynı zamanda erişilebilirlik ve gecikmeyi birbirine bağlar: çağrılan yavaş veya kapalıysa, çağıran da
yavaş veya kapalıdır.

Asenkron mesajlaşma zamanı ve erişilebilirliği ayırır, tekrar denemeleri ve birden çok tüketiciyi
mümkün kılar ve kısmi hatayı normal hale getirir. Maliyet nihai tutarlılıktır: çağıran sonucu değil, bir
onay alır. Bug'lar zamanlamaya bağımlı hale gelir ve hata ayıklama broker'a yayılır.

Pratik kural: sorgular ve sonucu kullanıcının şimdi bilmesi gereken işlemler için senkron çağrı; sonradan
olabilecek yan etkiler (bildirimler, projeksiyonlar, analitik) için asenkron mesaj kullanın.

Aşama 5 bu çizgiyi tek bir ödeme akışının içinde çizer. Sipariş, stok rezervasyonu ve ödeme senkron kalır,
çünkü onlar başarılı olmadan müşteriye "sipariş verildi" denemez. Onay e-postası, veritabanı commit'inden
sonra tüketilen bir olay olur; böylece ödenmiş bir siparişi geri almadan başarısız olabilir veya gecikebilir.
API yanıtı değişmez; yalnızca teslimat garantisi değişir.

Aşama 6 aynı çizgiyi yeniden çizer, ama süreç sınırlarında. Ödeme akışındaki her çağrı ağı aşar ve her
çağrı bağımsız başarısız olabilir; bu yüzden akış yanıtın hemen gerektiği yerlerde (stoğu rezerve et, kartı
çek) senkron, yerel commit sonrasında (e-posta) en iyi çabadır. Çağrılan süreç içi bir fonksiyon değil de
ayrı bir dağıtılabilir birim olduğunda senkron iletişimin maliyetini gösterir.

### Mesaj Kuyruğu vs Olay Otobüsü (Event Bus)

**Mesaj kuyruğu** noktadan noktaya çalışır: üretici bir komut veya iş gönderir, bir tüketici işler ve
mesaj kaldırılır. Yarışan tüketicileri olan bir iş kuyruğudur.

**Olay otobüsü** yayınla/abone ol modelidir: üretici bir olgu yayınlar, birçok abone tepki verebilir ve
üretici kimin dinlediğini bilmez veya önemsemez. Yeni bir tüketici eklemek üreticiyi değiştirmez.

Ayrım niyettedir. "E-posta gönder" bir kuyruk için komuttur. "OrderConfirmed gerçekleşti" bir otobüs
için olaydır. RabbitMQ ikisini de farklı exchange tipleriyle uygulayabilir; bu yüzden lab Aşama 5'te
yalnızca teknolojiyi değil, anlamsal farkı da gösterir.

Aşama 5'in topolojisi bilinçli olarak en küçük olay otobüsüdür: bir topic exchange (`ecommerce.events`),
olay tipi başına bir yönlendirme anahtarı (`order.placed`, `order.cancelled`) ve tüketici başına bir kalıcı
kuyruk (`ecommerce.notifications`). İkinci bir tüketici aynı exchange'e bağlı kendi kuyruğunu alırdı; tek
kuyruğu paylaşmak tüketicileri her olguyu almak yerine rekabete sokardı.

### CQRS vs CRUD

CRUD okuma ve yazma için tek model kullanır: aynı tablolar, aynı şekil, aynı kod yolu. Basittir ve okuma
ile yazmanın farklı şekillere, hacimlere veya performans ihtiyaçlarına sahip olduğu noktaya kadar çalışır.

CQRS yazma modelini (komutlar, değişmezler, normalize durum) okuma modelinden (belirli sorgular için
optimize edilmiş denormalize projeksiyonlar) ayırır. Yazma tarafı otorite olmaya devam eder; okuma tarafı
türetilmiştir ve nihai tutarlıdır.

CQRS "daha iyi"nin eş anlamlısı değildir. Model yüzeyini kabaca ikiye katlar ve projeksiyon bakımı,
yeniden inşa ve tutarlılık düşüncesi gerektirir. Okuma ve yazma iş yükleri gerçekten ayrıştığında
kullanın.

[Aşama 7](07-cqrs/README.tr.md) bunu harfiyen uygular: `write_*` tabloları bir SQLite dosyasında,
`read_*` tabloları diğerindedir ve `app/projections.py` iki tarafı birleştirmesine izin verilen tek
modüldür. Komutlar DTO döndürür, sorgular denormalize görünümlerden aynı DTO'ları üretir; projeksiyon
başarısız olursa yazma zaten commit edildiği için `503 projection_error` ortaya çıkar. Yeniden inşa komutu
ve mimari testler iki tarafı dürüst tutar.

### CQRS vs Event Sourcing

CQRS **nasıl okuduğunuzu** yazmaktan ayırır. Event sourcing **neyi sakladığınızı** değiştirir: mevcut
durum yerine, o durumu üreten sıralı olay dizisini saklarsınız ve durum bu dizi üzerinde bir fold'dur.

Sıklıkla birlikte kullanılırlar ama bağımsızdırlar. Normal durum saklayan bir yazma modeliyle CQRS
(Aşama 7) olabilir ve ayrı okuma modelleri olmadan event sourcing olabilir. Event sourcing mükemmel bir
denetim kaydı ve zamansal sorgular verir; karşılığında olaylar için şema evrimi, snapshot'lar, replay'ler
ve daha dik bir öğrenme eğrisi ister.

[Aşama 7](07-cqrs/README.tr.md), event sourcing olmadan CQRS'un somut örneğidir: yazma deposu güncel
durumu normalleştirilmiş tablolarında tutar, okuma deposu ondan türetilir. Projeksiyon olayları yalnızca
aggregate anahtarları taşır, olay geçmişini değil; bu yüzden yeniden inşa günlük oynatmak yerine güncel
durumu yeniden kopyalar.

### Saga vs Veritabanı Transaction'ları

Bir veritabanı transaction'ı **tek veritabanında atomiklik** sağlar: tüm yazmalar commit edilir veya
hiçbiri edilmez, izolasyonla birlikte. Operasyonel olarak pahalı ve uçtan uca nadiren desteklenen dağıtık
transaction'lar olmadan servisler arasına yayılamaz.

Saga atomikliği **bir dizi yerel transaction ve telafi edici eylem** ile değiştirir. 3. adım başarısız
olursa, 1. ve 2. adımlar açık telafilerle (iade, stok serbest bırakma) geri alınır. İzolasyon yoktur:
ara durumlar görünür, bu yüzden idempotency ve dikkatli sıralamaya ihtiyaç vardır.

İş tek bir veritabanına sığıyorsa transaction kullanın. İş gerçekten servisler arasına yayılıyorsa saga
kullanın ve tutarlılık garantilerini erişilebilirlik ve bağımsızlık için takas ettiğinizi kabul edin.

Aşama 6 bir saga'nın **şekline** sahiptir ve dayanıklılığının hiçbirine sahip değildir: ödeme akışı önce
katalogda rezervasyon yapar, sonra ödemelerde çeker ve sonraki bir adım başarısız olursa bırakma/iade ile
telafi eder. Ama saga günlüğü ve kurtarma işçisi yoktur, bu yüzden çekim ile yerel commit arasındaki bir
çökme siparişsiz bir çekim bırakır. [Aşama 8](08-advanced-patterns/README.md) bu boşluğu dayanıklı saga
günlüğü, telafiler ve kayıtlı durumdan devam eden kurtarma CLI'si ile kapatır.

### Outbox vs Doğrudan Yayınlama

Doğrudan yayınlama, veritabanına yazmayı ve broker'a yayınlamayı iki ayrı işlem olarak yapar. Süreç
aralarında çökerse olay kaybolur veya olay varken veritabanı yazması kaybolur: klasik dual-write problemi.

**Outbox deseni** iş değişikliğini ve olay satırını **aynı veritabanı transaction'ında** yazar. Ayrı bir
relay yayınlanmamış outbox satırlarını okur, yayınlar ve gönderildi olarak işaretler. Teslimat
at-least-once olur, bu yüzden tüketiciler idempotent olmalıdır, ama iş değişikliği ile olay artık
birbiriyle çelişemez.

Aşama 5 doğrudan yayınlamayı ve hata modunu gösterir; Aşama 8 outbox çözümünü gösterir. Aşama 5'te iş
yazımı önce commit edilir ve olay sonradan yayınlanır, böylece bir geri alma asla hayalet olay üretemez.
Ters durum gerçektir ve test edilir: commit'ten sonra yayınlama başarısız olursa sipariş ve stok sağ kalır,
bildirim kaybolur ve yayınlama bağımlılık teardown'ında gerçekleştiği için HTTP istemcisi `201`'i yine de
almış olabilir. Aşama 8'de olay satırı iş verisiyle birlikte commit edilir, relay bekleyen satırları yeniden
dener ve işlenen olay kaydı yinelenen bildirimleri engeller. Sessiz kaybın yerini at-least-once alır;
exactly-once vaat edilmez.

---

## 5. Depo Yerleşimi

```text
architecture/
├── README.md                       # bu dosya
├── README.tr.md                    # Türkçe versiyon
├── .gitignore
│
├── 01-layered-architecture/        # uygulandı
│   ├── app/
│   ├── tests/
│   ├── README.md
│   ├── README.tr.md
│   ├── requirements.txt
│   └── pytest.ini
│
├── 02-clean-architecture/          # uygulandı
│   ├── app/                        # domain, application, infrastructure, presentation
│   ├── tests/
│   ├── README.md
│   ├── README.tr.md
│   ├── requirements.txt
│   └── pytest.ini
│
├── 03-hexagonal-architecture/      # uygulandı
│   ├── app/                        # core (domain, application, ports), adapters, composition
│   ├── tests/
│   ├── README.md
│   ├── README.tr.md
│   ├── requirements.txt
│   └── pytest.ini
│
├── 04-modular-monolith/            # uygulandı
│   ├── app/                        # shared, modules/{customers,catalog,ordering,notifications}, api
│   ├── tests/
│   ├── README.md
│   ├── README.tr.md
│   ├── requirements.txt
│   └── pytest.ini
│
├── 05-event-driven/                # uygulandı
│   ├── app/                        # shared, messaging, modules/{customers,catalog,ordering,notifications}, api
│   ├── tests/
│   ├── README.md
│   ├── README.tr.md
│   ├── requirements.txt
│   └── pytest.ini
│
├── 06-microservices/               # uygulandı
│   ├── gateway/                    # genel API, yalnızca yönlendirme, veritabanı yok
│   ├── services/                   # müşteriler, katalog, sipariş, ödemeler, bildirimler
│   ├── tests/                      # servis başına, geçit, uçtan uca yığın, mimari korumalar
│   ├── run_all.py                  # altı uvicorn süreci başlatır
│   ├── README.md
│   ├── README.tr.md
│   ├── requirements.txt
│   └── pytest.ini
│
├── 07-cqrs/                        # uygulandı
│   ├── app/                        # shared, adapters, write, read, projections, api
│   ├── tests/                      # API, domain, write, read, projeksiyon, mimari korumalar
│   ├── app/rebuild.py              # okuma modeli kurtarma komutu
│   ├── README.md
│   ├── README.tr.md
│   ├── requirements.txt
│   └── pytest.ini
│
└── 08-advanced-patterns/           # uygulandı
    ├── app/                        # modüller, outbox, saga, cache, idempotency, messaging, api
    ├── tests/                      # API, domain, modül, outbox, saga, cache, idempotency korumaları
    ├── data/                       # yerel SQLite dosyası (git tarafından yok sayılır)
    ├── app/relay.py                # outbox teslim komutu
    ├── app/recover.py              # saga kurtarma komutu
    ├── README.md
    ├── README.tr.md
    ├── requirements.txt
    └── pytest.ini
```

Her aşama dizini kendi kendine yeterlidir: kendi sanal ortamı, testleri ve dokümantasyonu vardır ve hiçbir
aşama başka bir aşamanın uygulama kodunu içe aktarmaz.

---

## 6. Teknoloji Seçimleri

| Konu | Seçim | Neden |
|---|---|---|
| Dil | Python 3.12+ | Okunabilir, kısa, geniş kitlelerce anlaşılır; mimariyi boilerplate içinde gömmek yerine görünür tutar |
| Web framework | FastAPI | Tipli DTO'lar, dependency injection, kutudan çıkan OpenAPI dokümantasyonu |
| ORM | SQLAlchemy 2.x | Gerçek transaction ve kısıt semantiği; SQLite ve PostgreSQL ile çalışır |
| Doğrulama | Pydantic 2.x | İstek/yanıt sözleşmeleri ve açık doğrulama hataları |
| Veritabanı | SQLite (Aşama 6'da servis başına bir dosya, Aşama 7'de iki dosya, Aşama 8'de altyapı tablolarıyla bir dosya) | Sıfır kurulum; ayrı dosyalar veri sahipliğini ve okuma/yazma ayrımını fiziksel kılar |
| Testler | Pytest + HTTPX | Hızlı süreç içi testler, fixture'lar, net assertion'lar |
| Mesajlaşma | RabbitMQ (Aşama 5) | Gerçek broker semantiği: kuyruklar, exchange'ler, yönlendirme, acknowledgement |
| Servisler arası çağrılar | HTTPX (Aşama 6) | Açık zaman aşımları ve takılabilir taşımalar; ağ test edilebilir bir adapter olur |
| Önbellek | Redis (yalnızca Aşama 8) | Haklı olduğu yerde cache-aside ve invalidation gösterir |
| Migration | Alembic (şema evrimi önemli olduğunda) | `create_all()` bir dağıtım stratejisi değildir |

### Açıkça hariç tutulanlar

- **Docker / Compose / Kubernetes.** Lab mimariyle ilgilidir, container orkestrasyonuyla değil; her aşama
  yerel süreçler olarak çalışır.
- **Aşamalar arası paylaşılan kütüphaneler.** Her aşama tek başına okunabilmelidir. Tekrarlanan
  yardımcılar, bir öğretim deposundaki gizli bağlaşımdan daha ucuzdur.
- **Kimlik doğrulama ve yetkilendirme.** Bir aşamanın dersi gerektirmedikçe tüm aşamalarda kapsam
  dışıdır; mimari karşılaştırmayı değiştirmeden gürültü ekler.
- **Bulut servisleri.** Her şey yerelde çalışır.

---

## 7. Bu Lab Nasıl Kullanılır?

### Mimari öğreniyorsanız

1. Aşama 1'i tamamen okuyun ve çalıştırın. Checkout ve iptal akışlarını çalıştırmak için `/docs` kullanın.
2. Bozun: `selectinload`'u kaldırın, fiyatı float yapın, koşullu stok güncellemesini check-then-act ile
   değiştirin ve testlerin başarısız olduğunu görün. Ders, başarısızlığın kendisidir.
3. Aşama 2'yi okuyun ve aynı checkout use case'ini karşılaştırın. Neyin kolaylaştığını, neyin
   zorlaştığını sorun.
4. Sırayla devam edin. Her aşamanın README'sinde "Önceki Uygulamalarla Karşılaştırma" bölümü ve bir
   öncekinin üzerine inşa eden egzersizler vardır.

### Kendi sisteminiz için bir tasarım değerlendiriyorsanız

Karşılaştırma tablosunu okuyun, sonra kısıtlarınıza uyan aşamayı okuyun. "Dezavantajlar" ve "Bu mimariyi
ne zaman KULLANMAMALIYIZ" bölümlerine avantajlardan daha fazla dikkat edin; gerçek karar orada yaşar.

### Kodu inceliyorsanız

Her aşama bağımsızdır. README'sinden başlayın, sonra "İlk nereye bakmalı?" altında listelenen beş dosyayı
okuyun. Her aşamada ortak iş kurallarını kodlayan bir test seti vardır; bu, aşamalar arası davranışsal
karşılaştırmayı mümkün kılar.

---

## 8. Dokümantasyon Konvansiyonları

- Her aşama README'si, aşamaların yan yana okunabilmesi için **aynı 24 bölümlük yapıyı** kullanır.
- İngilizce (`README.md`) ve Türkçe (`README.tr.md`) sürümler aynı içeriği taşır.
- Diyagramlar Mermaid'dir ve GitHub'da render edilir.
- Kod parçaları çalışan uygulamadan alınmıştır, uydurulmamıştır.
- Dokümanlardaki durum kodları, yollar ve hata kodları koda ve testlere karşı doğrulanır.
- Sınırlamalar sınırlama olarak belgelenir. Bilinçli bir basitleştirme öyle etiketlenir, asla en iyi
  uygulama gibi sunulmaz.

---

## 9. Yol Haritası

| Aşama | Odak | Neyi açık hale getirmeli |
|---|---|---|
| 01 | Katmanlı | Kodun nereye ait olduğu; servislerin ORM'i bilmesinin maliyeti |
| 02 | Clean | Bağımlılık tersine çevirme; use case'leri veritabanı olmadan test etme |
| 03 | Hexagonal | Simetrik adapter'lar; tek çekirdek üzerinde çoklu transport |
| 04 | Modüler Monolit | Dağıtık operasyon olmadan güçlü sınırlar |
| 05 | Olay Tabanlı | Yan etkileri ayırma; nihai tutarlılık ve doğrudan yayınlama hatası |
| 06 | Mikroservisler | Bağımsız dağıtım; dağıtımın gerçek maliyeti |
| 07 | CQRS | Okuma/yazma ayrışması; projeksiyonlar ve tutarlılıkları |
| 08 | İleri Desenler | Hata altında outbox, saga, idempotency, önbellekleme |

Her aşama, bir sonraki başlamadan önce inceleme için durur. Depo bilinçli olarak artımlı inşa edilir: bir
anda üretilen bir mimari lab, her kararın gözünüzün önünde verildiği bir labdan çok daha az şey öğretir.

---

## Buradan Başlayın

→ [Aşama 1 — Katmanlı Mimari](01-layered-architecture/README.tr.md) ·
[English](01-layered-architecture/README.md)

→ [Aşama 2 — Clean Architecture](02-clean-architecture/README.tr.md) ·
[English](02-clean-architecture/README.md)

→ [Aşama 3 — Hexagonal Architecture](03-hexagonal-architecture/README.tr.md) ·
[English](03-hexagonal-architecture/README.md)

→ [Aşama 4 — Modüler Monolit](04-modular-monolith/README.tr.md) ·
[English](04-modular-monolith/README.md)

→ [Aşama 5 — Olay Tabanlı Mimari](05-event-driven/README.tr.md) ·
[English](05-event-driven/README.md)

→ [Aşama 6 — Mikroservisler](06-microservices/README.tr.md) ·
[English](06-microservices/README.md)

→ [Aşama 7 — CQRS](07-cqrs/README.tr.md) ·
[English](07-cqrs/README.md)
