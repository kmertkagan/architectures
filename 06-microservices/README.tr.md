# Aşama 6 — Mikroservisler

**FastAPI, SQLAlchemy, Pydantic, SQLite ve HTTP** ile geliştirilmiş eğitim amaçlı bir
**E-Ticaret / Sipariş Yönetimi API'si**.

Bu, Yazılım Mimarisi Öğrenme Laboratuvarı'nın altıncı uygulamasıdır. Aşama 5 tek bir süreci ve tek bir
veritabanını korudu ve yalnızca bildirimi bir olayla ayırdı. Aşama 6 bu iki ortak varsayımı da ortadan
kaldırır:

> **Müşteriler**, **katalog**, **sipariş**, **ödemeler** ve **bildirimler** olmak üzere beş bağımsız
> çalıştırılabilir servis — her biri kendi FastAPI uygulaması, kendi Python paketi, kendi SQLite
> veritabanı ve kendi TCP portuyla. Bir **API geçidi (gateway)** Aşama 1–5 ile aynı on dokuz işlemi
> sunar ve her isteği verinin sahibi olan servise yönlendirir.

Bu tek karar, aşamanın merkezî ödünleşimini "tek işlem, dört modül"den şuraya taşır:

```text
Aşama 5: tek süreç, tek veritabanı          Aşama 6: beş süreç, beş veritabanı
-----------------------------------         --------------------------------------------
BEGIN                                       paylaşılan işlem yok
  sipariş + stok + ödeme + bildirim         rezervasyon  --HTTP-->  katalog
COMMIT                                        ödeme        --HTTP-->  ödemeler
                                              sipariş commit'i   (ordering veritabanı)
                                              e-posta      --HTTP-->  bildirimler
 yerelde ya hep ya hiç                       her adım yerel; hatalar telafi gerektirir
```

Ödeme akışı artık atomik değildir. Açık telafi içeren bir **dağıtık iş akışıdır**:

```text
PENDING sipariş oluştur (yerel)
  -> katalogda stoğu rezerve et          (uzak, geri alınabilir)
  -> ödemelerde kartı çek               (uzak, iade ile geri alınabilir)
  -> reddedildi: stoğu bırak, PAYMENT_FAILED tut
  -> başarılı: CONFIRMED işaretle, sepeti temizle, yerelde commit et
  -> commit sonrası: bildirimlerden e-postayı iste (en iyi çaba)
```

Bu adımlar arasında ters gidebilecek her şey bu belgede gizlenmek yerine adlandırılır. Eksik saga, outbox,
yeniden deneme ve idempotency deposu Aşama 8'in konusudur.

Genel API, Aşama 1–5 ile bilinçli olarak aynıdır: **14 yolda 19 işlem** (18 iş işlemi artı `/health`).
Aşama 1 için yazılmış bir istemci hâlâ çalışır. Değişen şey, API'nin arkasındaki mimaridir.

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

Önceki aşamalarla aynı yeteneklere sahip bir sipariş yönetimi arka ucu:

| Yetenek | Davranış |
|---|---|
| Müşteriler | Oluştur, oku, kısmi güncelle. Sepetler `ordering` tarafından tembel oluşturulur. |
| Ürünler | Oluştur, listele, ara, oku, güncelle, stok belirle. |
| Sepet | Ekle, birleştir, adet değiştir, kaldır, toplamları güncel fiyatlardan hesapla. |
| Ödeme akışı | Sepeti siparişe çevir, fiyatları dondur, stoğu rezerve et, ödemeyi simüle et. |
| Ödemeler | Simüle sağlayıcı: onayla, reddet, referans tut, iptalde iade et. |
| Siparişler | Detay, geçmiş, iptal, karşılama durumu geçişleri. |
| Envanter | Atomik rezervasyon, red veya iptal sonrası bırakma, fazla satışı önleme. |
| Bildirimler | Simüle e-postalar, kalıcı olarak saklanır ve API'den görülebilir. |

### Altı çalıştırılabilir birim

| Çalıştırılabilir birim | Paket | Port | Sahip olduğu | Veritabanı |
|---|---|---:|---|---|
| Müşteriler servisi | `customer_service` | 8001 | Müşteri kimliği | `customers.db` |
| Katalog servisi | `catalog_service` | 8002 | Ürünler ve stok | `catalog.db` |
| Sipariş servisi | `ordering_service` | 8003 | Sepetler ve siparişler | `ordering.db` |
| Ödemeler servisi | `payment_service` | 8004 | Ödeme kayıtları | `payments.db` |
| Bildirimler servisi | `notification_service` | 8005 | Gönderilmiş mesaj günlüğü | `notifications.db` |
| API geçidi | `gateway` | 8000 | Yalnızca yönlendirme | yok |

Her servis kendi `main.py`'si, kendi yapılandırması, kendi hata işleyicileri, kendi veritabanı dosyası ve
kendi testleriyle tam bir FastAPI uygulamasıdır. `python -m uvicorn ordering_service.main:app`, sipariş
dizininde, istek anında çağırdığı komşuları dışında hiçbir şey çalışmıyorken çalışır.

### Paylaşılan iş kuralları

Bu kurallar Aşama 1–5 ile bilinçli olarak aynıdır. Aynı kalmaları karşılaştırmayı adil kılar.

1. **Para keskindir.** Tam sayı kuruş olarak saklanır, `Decimal` olarak sunulur.
2. **Sipariş geçmişi değişmezdir.** Sipariş satırları ürün adını ve birim fiyatı dondurur.
3. **Sepet niyettir, rezervasyon değildir.** Stok yalnızca ödeme akışı sırasında rezerve edilir.
4. **Fazla satış imkânsızdır.** Stok rezervasyonu katalog servisinde atomiktir.
5. **Reddedilen ödeme stok tüketmemelidir.** Yanıt oluşturulmadan önce stok bırakılır.
6. **İptal bir kez olur.** Stoğu geri yükler ve başarılı ödemeyi tam olarak bir kez iade eder.
7. **Karşılama bir durum makinesidir.** `CONFIRMED → SHIPPED → DELIVERED`; iptal, envanter ve finansal
   yan etkileri olduğu için ayrı bir işlemdir.
8. **İstemci asla fiyat veya toplam sağlamaz.** Sunucu hesaplar.

### Ödeme simülasyon kuralı

Gerçek bir ödeme geçidi yoktur. `0002` ile biten her kart numarası reddedilir; diğerleri onaylanır:

```text
4242 4242 4242 4242  -> onaylandı
4000 0000 0000 0002  -> reddedildi
```

Kural **ödemeler servisinde** yaşar, sipariş servisinde değil. Aşama 5'ten görünen fark budur; orada
simüle sağlayıcı sipariş modülünün sahibiydi.

### Bu aşamada yeni olan

| Eklenen | Neden var |
|---|---|
| Beş servis paketi | Bir sınır ancak tek başına derlenip, başlatılıp, test edilebildiğinde gerçektir. |
| Beş SQLite veritabanı | Veri sahipliği paylaşılan tabloların yerini alır; hiçbir servis başka servisin dosyasını okumaz. |
| İç HTTP uç noktaları | Stok rezervasyonu, ödeme çekimi ve bildirim yazımı yalnızca servis API'si olarak erişilebilir. |
| Orkestratör olarak sipariş | İş akışının sahibi tek servistir; diğerleri yan yönlü çağrı yapmaz. |
| Giden portlar (`CustomersPort`, `CatalogPort`, `PaymentsPort`, `NotificationsPort`) | Uygulama kodu protokollere bağlıdır; testler gerçek iş akışını sahtelerle çalıştırabilir. |
| HTTP adaptörleri | `httpx` istemcileri taşıma hatalarını iki uygulama hatasına çevirir. |
| API geçidi | Servisler evrilirken genel sözleşme sabit kalır; yönlendirme ve kenar doğrulaması tek yerde yaşar. |
| Dağıtık ödeme akışı | Yerel sipariş + uzak rezervasyon + uzak çekim + açık telafi. |
| Commit sonrası kancalar | E-posta yalnızca sipariş işlemi commit edildikten sonra istenir; hata siparişi bozamaz. |
| İş anahtarıyla idempotency | Ödemeler `order_id` başına bir kez çeker; genel bir çözüm değil, dar bir koruma olarak belgelenir. |
| Uçtan uca taşıma testi | Altı çalıştırılabilir birimin tamamı tek süreçte çalışır ve gerçek adaptörlerle konuşur. |
| Mimari koruma testleri | Bir servis başka paketi içe aktarır, veritabanı paylaşır veya ödeme tablosu büyütürse testler başarısız olur. |

### Kapsam sınırları

Bilinçli olarak yok:

- Docker, Compose ve Kubernetes; her çalıştırılabilir birim yerel bir süreçtir,
- servis keşfi ve yapılandırma sunucusu; URL'ler statik ortam değişkenleridir,
- kimlik doğrulama, yetkilendirme ve servisler arası karşılıklı TLS,
- yeniden denemeler, tek istek zaman aşımının ötesi, devre kesiciler ve bölmeler,
- saga orkestratörü, saga günlüğü ve telafi yeniden denemeleri (Aşama 8),
- işlemsel outbox ve idempotency deposu (Aşama 8),
- ölü mektup kuyrukları, mesaj aracıları ve asenkron mesajlaşma (Aşama 5 aracıyı kapsadı),
- dağıtık izleme, korelasyon kimlikleri, metrikler ve günlük toplama,
- birden çok örnek, yük dengeleme ve sağlık tabanlı yönlendirme,
- Alembic göçleri (`create_all()` her şemayı kurar),
- Redis, önbellekleme ve okuma modeli projeksiyonları.

Bunlar sonraki aşamalara aittir. Bu aşama tek bir dersi yalıtır: **bağımsız dağıtılabilirlik gerçek bir
mimari sınırdır ve ucuz yerel işlemi, hata biçimleri üretimde keşfedilmek yerine tasarlanması gereken bir
dağıtık iş akışına dönüştürür.**

---

## 2. Bu Mimari / Desen Hangi Sorunu Çözer?

Aşama 5'te her monolitin sahip olduğu ve her mikroservis sisteminin kaybettiği bir özellik vardı: ödeme
akışı tek süreçte tek bir veritabanı işlemiydi.

```python
order = Order.create(...)
orders.add(order)
catalog.reserve(...)       # aynı veritabanı, aynı işlem
payments.charge(...)       # aynı veritabanı, aynı işlem
notifications.record(...)  # aynı veritabanı, aynı işlem
# tek COMMIT
```

Bir şey başarısız olursa her şey geri alınırdı. Kısmi durum hayatta kalamadığı için telafi eylemine gerek
yoktu.

Mikroservisler, bu kolaylığın organizasyonel ve operasyonel sınırları olduğu için vardır.

### Sorun 1: tek dağıtım her ekibi bloke eder

Modüler monolitte dört modül tek sürümü paylaşır. Bildirimlerdeki tek satırlık düzeltme, katalog kodunun da
yeniden derlenip dağıtılmasını gerektirir. Her ekip en yavaş test paketini ve en riskli değişikliği bekler.

Bağımsız dağıtım, her servisin kendi derleme çıktısı, kendi sürüm temposu ve kendi geri dönüşü olduğu
anlamına gelir. Laboratuvarda bu, klasör düzeninde ve `run_all.py`'de görünür: altı süreç, altı dizin, altı
paket adı.

### Sorun 2: tek süreç kullanılabilirliği ve ölçeklemeyi birbirine bağlar

Bildirim modülü bellek sızdırırsa tüm API ölür. Ürün araması iptalden on kat daha fazla CPU gerektiriyorsa
tüm API on kat donanım gerektirir.

Ayrılmış servisler ayrı ayrı başarısız olabilir ve ölçeklenebilir. Laboratuvar başarısızlık kısmını
doğrudan gösterir: katalog servisini durdurmak veya bozmak, sipariş sürecinin çökmesine değil, kataloğa
bağlı yollarda `502`'ye yol açar. Aynı ayrım bağımsız ölçeklemeyi mümkün kılar, gerçi bu laboratuvar yük
dengeleyici eklemez.

### Sorun 3: paylaşılan şema gizli bir sözleşmedir

Aşama 4 ve Aşama 5'te modüller birbirlerinin tablolarını okumamayı kabul etmişti, ama kural tek bir kod
tabanında testler ve disiplinle uygulanıyordu. Yine de herhangi bir geliştirici bildirim modülünden
`select(OrderModel)` çalıştırabilirdi.

Ayrı veritabanları sınırı fiziksel yapar. Sipariş servisi `catalog_products` tablosunu birleştiremez,
çünkü o tablo hiç açmadığı bir dosyadadır. Bir ürünü okumanın tek yolu katalog servisini çağırmaktır. Bu,
kod incelemesinden daha güçlü bir garantidir.

### Sorun 4: ödeme akışı artık dağıtık bir işlemdir

Bu aşamanın görünür kılmak için var olduğu maliyet budur. Beş veritabanını kapsayan bir `BEGIN` yoktur.
İş akışı yerel işlemlerden ve uzak çağrılardan kurulmalıdır:

```text
ordering:   INSERT order (PENDING)                 yerel, commit edilmemiş
catalog:    UPDATE stock WHERE stock >= qty        yerel işlem, commit edildi
payments:   INSERT payment (SUCCESS)               yerel işlem, commit edildi
ordering:   UPDATE order SET status = CONFIRMED    yerel işlem, commit edildi
```

Bu satırlar arasında ağ kopabilir, bir süreç çö kebilir, yinelenen bir istek gelebilir ve bir telafi kendi
başına başarısız olabilir. Aşama 6 yaygın yolu açıkça ele alır ve boşlukları adlandırır.

### Sorun 5: API yüzeyi parçalanır

Naif bir ayrıştırma istemciye beş temel URL ve beş hata biçimi verir. Bir mobil uygulama hangi alanın hangi
servise ait olduğunu bilmek zorunda kalır.

**API geçidi** tek bir genel sözleşmeyi geri getirir. Girdiyi doğrular, sahibine yönlendirir ve yanıtı
iletir. Bilinçli olarak incedir: veritabanı yok, iş kuralı yok, yanıt birleştirme yok. Onu değiştirilebilir
kılan budur.

### Sorun 6: dağıtık bir akışı test etmek pahalıdır

Beş süreci kapsayan bir iş akışını, tek test "her şeyi başlat ve umut et" ise test etmek zordur. Laboratuvar
bunu iki düzeyde çözer:

- **portlar ve sahteler** sipariş iş mantığı için, böylece telafi yolları hızlı birim testleri olur;
- **gerçek adaptörler ve süreç içi taşıma** tek bir uçtan uca paketi için, böylece serileştirme ve hata
  zarfları soket olmadan sınanır.

### Bu aşamanın önlemek için var olduğu anti-desen

Mikroservis göçünün en yaygın başarısızlığı **dağıtık monolittir**:

| Belirti | Burada nasıl görünür |
|---|---|
| Paylaşılan veritabanı | Tüm servisler tek `ecommerce.db`'ye bağlanır ve tablolar arası birleştirme yapar. |
| Paylaşılan kod paketi | Her servis ortak bir `models.py` ve `service.py` içe aktarır. |
| Kilitli dağıtım | Şema değişikliği beş servisin birlikte sürümlenmesini gerektirir. |
| Senkron zincir | Her istek beş servise yayılır, kullanılabilirlik aşağı doğru çarpılır. |
| Telafi yok | Çekimden sonraki bir hata, var olmayan bir sipariş için ödenmiş parayı bırakır. |
| İş mantığı olan geçit | Geçit toplamları hesaplar veya sipariş yazar, ikinci bir doğruluk kaynağı olur. |

Aşama 6 ilk üçünü yapısal olarak önler, son üçünü açık telafi, dar sorumluluklar ve testlerle hafifletir.
Tamamen **çözmez** ve dezavantajlar bölümü bunu söyler.

### Mikroservislerin somut kazandırdıkları

| Kazanç | Bu kod tabanında görünür |
|---|---|
| Bağımsız dağıtılabilirlik | Altı dizin, altı `main.py`, altı port, paylaşılan paket yok. |
| Bağımsız veri sahipliği | Beş ayrı SQLite dosyası; mimari testleri dosya adlarının farklı olduğunu doğrular. |
| Hata yalıtımı | Ölü katalog etkilenen yolda `502` verir; diğer servisler hizmet vermeye devam eder. |
| Yerel akıl yürütme | Ödemeler servisi yaklaşık 740 satırdır; geri kalanı okumadan anlaşılabilir. |
| Değiştirilebilir iç yapı | Sipariş servisi komşularına somut modüller değil, dört protokol üzerinden ulaşır. |
| Sabit genel sözleşme | Geçit, Aşama 1–5'in tam 19 işlemlik yüzeyini korur. |

### Mikroservislerin somut maliyetleri

| Maliyet | Bu kod tabanında görünür |
|---|---|
| Ağ gecikmesi | Ödeme akışı en az 6 uzak çağrı yapar; sipariş listeleme sipariş başına bir ödeme çağrısı yapar. |
| Kısmi başarısızlık | Çekim başarılı olurken yerel commit başarısız olabilir; kod günlükler ve durur. |
| Atomiklik yok | Redler açık stok bırakması gerektirir; iptal iade artı bırakma gerektirir. |
| Yinelenen veri | Sipariş satırları ürün adlarını ve fiyatları kopyalar; ödeme anlık görüntüsü yanıtlara kopyalanır. |
| Sürümlenmiş sözleşmeler | Ödemelerde bir alan adı değişikliği, iki taraf birlikte değişmezse siparişi bozar. |
| Operasyonel yüzey | İzlenecek altı süreç, altı günlük, altı veritabanı, altı sağlık uç noktası. |
| Daha zor testler | Depo sahteler, süreç içi yığın ve sınır koruma testleri taşır. |
| Daha zor hata ayıklama | Hatada servis adı vardır ama korelasyon kimliği yoktur; günlükler yan yana okunmalıdır. |

Belgenin geri kalanı bu maliyetlerin her birinin tam olarak nerede göründüğünü gösterir.

---

## 3. Mimari Nedir?

### Biçim

```text
                        ┌──────────────────────────────┐
   istemci ──HTTP─────► │   API geçidi       :8000     │
                        │   doğrulama + yönlendirme    │
                        └───────┬───────────┬──────────┘
                                │           │
             ┌──────────────────┘           └─────────────────┐
             ▼                                                ▼
   ┌───────────────────┐                            ┌────────────────────┐
   │ müşteriler :8001  │◄───────┐                   │ bildirimler :8005  │
   │ customers.db      │        │                   │ notifications.db   │
   └───────────────────┘        │                   └────────────────────┘
                                │                             ▲
   ┌───────────────────┐        │                             │
   │ katalog    :8002  │◄───────┤                             │
   │ catalog.db        │        │                             │
   └───────────────────┘        │                             │
                        ┌───────┴────────────┐                │
                        │ sipariş    :8003   │────────────────┘
                        │ ordering.db        │  commit sonrası
                        └───────┬────────────┘
                                │
                                ▼
                        ┌───────────────────┐
                        │ ödemeler   :8004  │
                        │ payments.db       │
                        └───────────────────┘
```

Bunlar altı bağımsız işletim sistemi sürecidir. Oklar `127.0.0.1` üzerinden HTTP çağrılarıdır, fonksiyon
çağrıları değil. Diyagram bir dağıtım görünümüdür; sonraki bölüm çağrı grafiğini ve veri sahipliğini
gösterir.

### İş akışı tek cümlede

Geçit hiçbir kimliği doğrulamaz ve hiçbir şeye sahip değildir; genel isteği doğrular ve verinin sahibi olan
servise iletir; yazma sırasında birden çok sahibi koordine eden tek bileşen sipariş servisidir.

### Kurallar

1. **Servis başına bir veritabanı.** Dosya adı bir test tarafından doğrulanır; bir servis başkasının
   dosyasını asla açmaz.
2. **Servisler arası içe aktarma yok.** `ordering_service`, `catalog_service` içe aktarmamalıdır; normal
   ifade tabanlı bir mimari testi bunu uygular.
3. **Yalnızca yayımlanmış uç noktalar kullanılır.** Sipariş servisi okumalar için `/api/v1/...`, stok ve
   ödeme mutasyonları için `/internal/...` çağırır; tıpkı harici bir ekip gibi.
4. **Orkestratör sipariştir.** Katalog, ödemeler, müşteriler ve bildirimler birbirlerini asla çağırmaz.
5. **Yalnızca yerel işlemler.** İstek kapsamlı her oturum kendi veritabanını commit eder, başkasını değil.
6. **Uzak hata açıktır.** Bir `4xx`, bir `502` veya günlüğe yazılmış bir telafi denemesi olur; asla sessiz
   bir başarı olmaz.
7. **Geçit bir yönlendiricidir.** Şekli doğrular, gövdeyi ve sorgu parametrelerini iletir, üst akışın durum
   kodunu ve gövdesini değiştirmeden döndürür.
8. **Genel sözleşme dondurulmuştur.** On dokuz işlem, kazara fazladan uç nokta yok.

### Her parça ne bilir

| Çalıştırılabilir birim | Bilir | Bilmez |
|---|---|---|
| Geçit | Servis URL'lerini, istek şekillerini, 19 işlemlik genel sözleşmeyi | Herhangi bir alan kuralını, tabloyu, toplamı |
| Müşteriler | Müşteri satırlarını, e-posta benzersizliğini | Sepetleri, ürünleri, siparişleri, ödemeleri |
| Katalog | Ürünleri, fiyatları, stok seviyelerini | Kimin aldığını, kaç sepetin bir ürünü içerdiğini |
| Sipariş | Sepetleri, sipariş anlık görüntülerini, ödeme akışı iş akışını | Bir ödemenin nasıl yetkilendirildiğini, stoğun nasıl saklandığını |
| Ödemeler | `order_id` başına bir ödemeyi, sağlayıcı referansını, iade durumunu | Müşteri kimliğini, ürün satırlarını, sipariş toplamlarının kaynağını |
| Bildirimler | Kendi kendine yeterli e-posta mesajlarını | Müşterinin var olup olmadığını |
| Testler | Yukarıdaki her sınırı | Hiçbir şeyi; sahteler yalnızca `tests/` içinde yaşar |

### Bilinçli basitleştirmeler

- **Statik URL'ler.** Servis adresleri kayıt defterinden değil, ortam değişkenlerinden gelir. Gerçek bir
  dağıtım DNS artı bir platform servisi veya keşif mekanizması kullanırdı.
- **Her yerde senkron HTTP.** Bu aşamada aracı yoktur. Aşama 5 asenkron alternatifi gösterdi; Aşama 6
  senkron olanı gösterir. Gerçek bir sistem genellikle ikisini karıştırır.
- **Servis başına SQLite.** Veri sahipliğini, okuyucudan bir veritabanı sunucusu çalıştırmasını istemeden
  kanıtlar. Kod her yerde SQLAlchemy kullanır, yani PostgreSQL bir URL değişikliği artı göçlerdir.
- **Geçit düzeyinde dayanıklılık yok.** Yeniden deneme, devre kesici, hız sınırlama, önbellekleme yok.
- **En iyi çaba bildirimi.** Başarısız e-posta çağrısı günlüğe yazılır, yeniden denenmez; sipariş geçerli
  kalır.
- **Dağıtık işlem yok.** Akış iki fazlı commit değil, telafi ile orkestrasyondur.
- **Yalnızca iş anahtarı idempotency.** Ödemeler `order_id` ile tekilleştirir. Bu genel bir idempotency
  anahtarı değildir ve HTTP kenarındaki ödeme akışı yeniden denemelerini korumaz.
- **İç uç noktalarda yetkilendirme yok.** Localhost üzerinde erişilebilirler; gerçek bir dağıtım onları
  özel ağda ve kimlik tabanlı erişimle tutardı.
- **Tek bir birleşik okuma.** Geçit, bildirimleri listelemeden önce müşterinin varlığını kontrol eder,
  çünkü bildirimler servisi müşterileri bilmeyi reddeder. İki servisi çağırdığı tek yer burasıdır.

### WHY / WHAT / HOW / WHEN

| Soru | Bu aşamanın yanıtı |
|---|---|
| **NEDEN** mikroservisler? | Dağıtımı, ölçeklemeyi ve veri sahipliğini bağımsız kılmak ve bu bağımsızlığın maliyetini öğrenmek için. |
| **NE** ayrıldı? | Kimlik, katalog/stok, sepet/sipariş/ödeme akışı, ödemeler, bildirimler ve bir kenar geçidi. |
| **NASIL** iletişim kurarlar? | Tipli adaptörler ve ince bir geçit üzerinden senkron HTTP; yerel işlemler artı açık telafi. |
| **NE ZAMAN** uygundur? | Ekipler, ölçekleme veya sürüm temposu gerçekten yetenek başına farklıysa ve organizasyon dağıtık sistemleri işletebiliyorsa. |

---

## 4. Mimari Diyagramı

### Dağıtım görünümü

```mermaid
flowchart LR
    Client([İstemci]) -->|HTTP :8000| Gateway[API Geçidi<br/>veritabanı yok]
    Gateway -->|/api/v1/customers| Customers[Müşteriler :8001<br/>customers.db]
    Gateway -->|/api/v1/products| Catalog[Katalog :8002<br/>catalog.db]
    Gateway -->|/api/v1/cart, /orders| Ordering[Sipariş :8003<br/>ordering.db]
    Gateway -->|/api/v1/.../notifications| Notifications[Bildirimler :8005<br/>notifications.db]

    Ordering -->|müşteri bilgisi| Customers
    Ordering -->|ürünler + reserve/release| Catalog
    Ordering -->|charge/get/refund| Payments[Ödemeler :8004<br/>payments.db]
    Ordering -.->|commit sonrası e-posta| Notifications

    subgraph Databases[Servis başına bir veritabanı]
        Customers
        Catalog
        Ordering
        Payments
        Notifications
    end
```

Geçit ödemelerle asla konuşmaz. Ödeme durumu genel API'ye yalnızca sipariş üzerinden ulaşır; sipariş,
yanıtlarına bir ödeme anlık görüntüsü ekler.

### Ödeme akışı çağrı grafiği

```mermaid
sequenceDiagram
    autonumber
    participant C as İstemci
    participant G as Geçit :8000
    participant O as Sipariş :8003
    participant CU as Müşteriler :8001
    participant CA as Katalog :8002
    participant P as Ödemeler :8004
    participant N as Bildirimler :8005

    C->>G: POST /api/v1/customers/1/orders
    G->>O: POST /api/v1/customers/1/orders
    O->>CU: GET /api/v1/customers/1
    CU-->>O: müşteri
    O->>CA: GET /api/v1/products/{id} (sepet satırı başına)
    CA-->>O: ad, fiyat, stok
    O->>O: INSERT order PENDING
    loop her satır
        O->>CA: POST /internal/products/{id}/reserve
        CA-->>O: {reserved: true|false}
    end
    O->>P: POST /internal/payments/charge
    P-->>O: SUCCESS | FAILED
    alt reddedildi
        O->>CA: POST /internal/products/{id}/release (telafi)
        O->>O: UPDATE order PAYMENT_FAILED
        O-->>G: 402 payment_declined
    else onaylandı
        O->>O: UPDATE order CONFIRMED, sepeti temizle
        O-->>G: 201 sipariş
        O-)N: POST /internal/notifications/order-placed
    end
    G-->>C: 201 veya 402
```

Kesikli çağrı commit sonrası kancadır. Sipariş veritabanı commit'inden sonra gerçekleşir ve yanıtı
değiştirmeden başarısız olmasına izin verilir.

### Veri sahipliği ve bağımlılık yönü

```mermaid
flowchart TD
    subgraph Public edge
        GW[Geçit]
    end

    subgraph Owners
        CU[Müşteriler<br/>customers.db]
        CA[Katalog<br/>catalog.db]
        OR[Sipariş<br/>ordering.db]
        PA[Ödemeler<br/>payments.db]
        NO[Bildirimler<br/>notifications.db]
    end

    GW --> CU
    GW --> CA
    GW --> OR
    GW --> NO

    OR --> CU
    OR --> CA
    OR --> PA
    OR --> NO

    CA -. "asla çağırmaz" .-> OR
    PA -. "asla çağırmaz" .-> OR
    CU -. "asla çağırmaz" .-> OR
    NO -. "asla çağırmaz" .-> OR

    style OR stroke-width:2px
```

Oklar izin verilen çağrılardır. Her servis tam olarak bir veritabanına sahiptir ve kimse aralarında
birleştirme yapmaz. En yüksek yayılım sipariştedir; onu işletmesi en pahalı servis yapan da tam olarak
budur.

### Genel ve iç yüzey

```mermaid
flowchart LR
    subgraph Public[Genel sözleşme: 19 işlem]
        C1[Müşteriler CRUD benzeri]
        P1[Katalog okuma/yazma]
        K1[Sepet]
        O1[Siparişler]
        N1[Bildirim okuma]
        H1[Sağlık]
    end

    subgraph Internal[İç uç noktalar: sipariş çağırır]
        R1[stok reserve / release]
        R2[ödeme charge / get / refund]
        R3[bildirim yazma]
    end

    G[Geçit] --> Public
    OR[Sipariş] --> Internal
    G -. "tek birleşik okuma" .-> N1
```

İç uç noktalar geçidin OpenAPI belgesinin parçası değildir. Var olmaları, bir servis sınırının yalnızca
okumalar için değil, mutasyonlar için de bir sözleşmeye ihtiyaç duymasındandır.

### Hata yalıtımı

```mermaid
flowchart LR
    Client([İstemci]) --> Gateway
    Gateway --> Customers
    Gateway --> Catalog
    Gateway --> Ordering

    Catalog:::down
    Ordering --> Catalog
    Ordering --> Payments

    classDef down fill:#fee,stroke:#c00,stroke-width:2px,color:#900
    linkStyle 4 stroke:#c00,stroke-width:2px
```

Katalog kapalıysa ürün yolları başarısız olur ve ödeme akışı `502` ile biter. Müşteri okumaları, sipariş
okumaları ve bildirim okumaları çalışmaya devam eder. Bir monolitte tek bir sağlık durumu olurdu; burada
hata kısmidir; bu hem kazanç hem de operasyonel yüktür.

---

## 5. Klasör Yapısı

```text
06-microservices/
├── gateway/
│   └── gateway/
│       ├── main.py                 # geçit uygulama fabrikası, /health
│       ├── config.py               # servis URL'leri, zaman aşımı
│       ├── routes.py               # 19 genel işlem, yalnızca yönlendirme
│       ├── schemas.py              # kenar doğrulaması + ortak hata zarfı
│       ├── handlers.py             # yönlendirme, doğrulama ve taşıma hataları
│       └── upstream.py             # httpx istemcileri, UpstreamResponse, UpstreamUnavailable
│
├── services/
│   ├── customers/
│   │   └── customer_service/
│   │       ├── main.py             # uygulama fabrikası, lifespan, /health
│   │       ├── config.py           # PORT 8001, data/customers.db
│   │       ├── database.py         # engine, session, Base, UTCDateTime
│   │       ├── domain.py           # Email, Customer
│   │       ├── models.py           # customers_accounts
│   │       ├── repository.py       # yalnızca kalıcılık
│   │       ├── service.py          # kullanım senaryoları
│   │       ├── schemas.py          # HTTP DTO'ları
│   │       ├── handlers.py         # hata zarfı
│   │       ├── router.py           # 3 genel işlem
│   │       └── schema.py           # create_all / drop_all
│   │
│   ├── catalog/
│   │   └── catalog_service/
│   │       ├── main.py
│   │       ├── config.py           # PORT 8002, data/catalog.db
│   │       ├── domain.py           # Product
│   │       ├── models.py           # catalog_products
│   │       ├── repository.py       # atomik reserve/release
│   │       ├── service.py
│   │       ├── router.py           # 5 genel + 2 iç işlem
│   │       ├── schemas.py
│   │       └── ...
│   │
│   ├── ordering/
│   │   └── ordering_service/
│   │       ├── main.py             # dört HTTP adaptörünü bağlar
│   │       ├── config.py           # PORT 8003 + komşu URL'leri
│   │       ├── domain.py           # Cart, Order, durum kuralları
│   │       ├── models.py           # 4 ordering_* tablosu, ödeme tablosu yok
│   │       ├── repository.py
│   │       ├── service.py          # dağıtık ödeme akışı
│   │       ├── remotes.py          # dört giden port + anlık görüntüler
│   │       ├── http_clients.py     # dört adaptör
│   │       ├── hooks.py            # AfterCommit toplayıcısı
│   │       ├── routers/
│   │       │   ├── dependencies.py # oturum + commit + kancalar
│   │       │   ├── cart.py         # 4 işlem
│   │       │   └── orders.py       # 5 işlem
│   │       ├── schemas.py
│   │       └── ...
│   │
│   ├── payments/
│   │   └── payment_service/
│   │       ├── config.py           # PORT 8004, data/payments.db
│   │       ├── domain.py           # Payment, PaymentStatus
│   │       ├── models.py           # payments_charges, benzersiz order_id
│   │       ├── service.py          # simüle sağlayıcı + sipariş başına koruma
│   │       └── router.py           # 3 iç işlem
│   │
│   └── notifications/
│       └── notification_service/
│           ├── config.py           # PORT 8005, data/notifications.db
│           ├── domain.py           # Notification türleri ve durumu
│           ├── models.py           # notifications_entries
│           ├── service.py          # simüle e-postayı oluşturur
│           └── router.py           # 1 genel okuma + 2 iç yazma
│
├── tests/
│   ├── conftest.py                 # FakeClock, bellek içi veritabanı yardımcısı
│   ├── fakes.py                    # dört giden portun süreç içi sahteleri
│   ├── fakes_gateway.py            # çağrıları kaydeden FakeUpstream
│   ├── stack.py                    # altı uygulama + süreç içi HTTP taşıması
│   ├── helpers.py                  # sipariş API yardımcıları
│   ├── services/
│   │   ├── test_customers_service.py
│   │   ├── test_catalog_service.py
│   │   ├── test_payments_service.py
│   │   ├── test_notifications_service.py
│   │   ├── test_ordering_service.py
│   │   └── test_ordering_units.py
│   ├── gateway/
│   │   ├── test_gateway.py
│   │   └── test_gateway_routes.py
│   ├── test_end_to_end.py
│   └── test_architecture.py
│
├── run_all.py                      # altı uvicorn süreci, Ctrl+C hepsini durdurur
├── requirements.txt
├── pytest.ini                      # pythonpath her servis paketini içerir
├── .env.example
├── README.md
└── README.tr.md
```

Üç ayrıntı bilinçlidir:

1. **Her servisin kendi paket adı vardır.** Altısı da `app` kullansaydı, iki servisi tek yorumlayıcıda
   (veya tek test sürecinde) çalıştırmak yanlış modülü içe aktarırdı. Farklı adlar çakışmayı imkânsız kılar
   ve içe aktarmaları kendi kendini belgeler hâle getirir.
2. **`shared/` dizini yoktur.** `database.py`, `errors.py` ve `clock.py` her serviste yinelenir. Yinelenme
   amaçtır: paylaşılan bir paket, aşamanın kaldırdığı bağlılığı yeniden yaratırdı.
3. **Testler altı paketi de bilebilir.** Üretim kodu bilemez. `pytest.ini` her servis dizinini
   `pythonpath`'e ekler, böylece test süreci onları içe aktarabilir; mimari testi üretim içe aktarmalarını
   kısıtlar.

### Bir servisin iç düzeni

Her servis aynı iç katmanları yineler:

```text
main.py        uygulama fabrikası, lifespan, /health
config.py      ortamdan ayarlar
database.py    engine, Base, UTCDateTime, utc_now
domain.py      varlıklar ve değişmezler, çerçeveden bağımsız
models.py      SQLAlchemy tabloları
repository.py  sorgular ve eşleme, iş kuralı yok
service.py     kullanım senaryoları, commit yok
schemas.py     Pydantic istek/yanıt modelleri
handlers.py    hata zarfı
router.py      FastAPI uç noktaları, oturum bağımlılığı
schema.py      create_all / drop_all
```

Bu yineleme hayal gücü eksikliği değildir. Bir servis, kardeşinden bir çerçeve sürüklemeden kendi
deposuna taşınabilmelidir. Aşama 2'nin temiz mimari dersi her servisin **içinde** hâlâ geçerlidir; Aşama 6
aynı dersi servisler **arasında** uygular.

---

## 6. Kullanılan Teknolojiler

| Konu | Seçim | Sürüm kısıtı |
|---|---|---|
| Dil | Python | 3.12+ (laboratuvar 3.14 üzerinde çalışır) |
| Web çerçevesi | FastAPI | `>=0.115,<1.0` |
| ASGI sunucusu | Uvicorn | `>=0.30,<1.0` |
| ORM | SQLAlchemy 2.x | `>=2.0.30,<3.0` |
| Doğrulama ve DTO'lar | Pydantic 2.x | `>=2.8,<3.0` |
| Ayarlar | pydantic-settings | `>=2.4,<3.0` |
| E-posta doğrulaması | email-validator | `>=2.2,<3.0` |
| Servisler arası istemci | HTTPX | `>=0.27,<1.0` |
| Veritabanı | SQLite (servis başına bir dosya) | standart kütüphane |
| Testler | Pytest + FastAPI TestClient | `>=8.3,<9.0` |

### Bilinçli olarak bulunmayan teknolojiler

| Yok | Bu aşamadaki sonucu |
|---|---|
| Docker / Compose / Kubernetes | Altı yerel süreç; dağıtım bir manifest değil, `run_all.py`. |
| RabbitMQ veya Kafka | Tüm koordinasyon HTTP; Aşama 5 aracı yolunu zaten gösterdi. |
| Servis keşfi | Yapılandırmada sabit URL'ler; gerçek bir sistem DNS veya kayıt defteri gerektirir. |
| Redis | Önbellek yok, dağıtık kilit yok; Aşama 8 önbellekleme getirir. |
| Alembic | Her şemayı `create_all()` kurar; göçler kapsam dışıdır. |
| Yük dengeleyici / ters vekil | Her servisin tam olarak bir örneği vardır. |
| OpenTelemetry / Prometheus / Jaeger | İzleme, metrik veya korelasyon kimliği yok. |
| API anahtarları veya mTLS | İç uç noktalar ağa güvenir. |
| Paylaşılan Python paketi | Servis başına yineleme bilinçlidir. |

---

## 7. Bu Teknolojileri Neden Seçtik?

### Neden servis başına bir FastAPI uygulaması?

Çünkü dağıtım birimi mimari ifadenin kendisidir. Tek bir uygulamanın içinde yönlendirici olarak
gerçeklenen bir "servis", adlandırma kuralı olan bir monolittir. Burada her servisin kendi `create_app()`
fonksiyonu, kendi lifespan'i, kendi `/health` ucu, kendi hata işleyicileri ve kendi süreci vardır.
`services/payments/` dizinini boş bir depoya kopyalayıp `uvicorn payment_service.main:app` çalıştırabilirsiniz
ve çalışır.

FastAPI ayrıca her servise kendi kendini tanımlayan bir OpenAPI belgesi verir; bu, laboratuvarın
"yayımlanmış sözleşme"ye en yakın şeyidir.

### Neden `requests` değil HTTPX?

HTTPX tek bir istemci API'siyle açık zaman aşımları, temel URL, JSON kodlama ve bu laboratuvar için önemli
olan **taşıma enjeksiyonu** sunar. `tests/stack.py` ağı süreç içi bir taşımayla değiştirir ve üretim
adaptörlerini gerçek servis uygulamalarına karşı çalıştırır. `requests` maymun yamalama veya gerçek bir
soket gerektirirdi.

### Neden aracı yerine senkron HTTP?

Aşama 5 bir olay veriyolu zaten gösteriyor. Aşama 6 da aracı kullansaydı okuyucu aracıyı iki kez öğrenir
ve senkron orkestrasyon ile asenkron koreografi arasındaki farkı hiç görmezdi.

Senkron çağrılar dağıtık işlemi **görünür** kılar: ödeme akışının bir işlem sırası vardır, her adım
başarısız olabilir ve yanıt çekim sonucu bilinmeden üretilemez. Bu, çoğu sipariş akışının dürüst şeklidir.
Aşama 7 ve Aşama 8 ardından olayların ve outbox yayınlamanın nereye oturduğunu gösterir.

### Neden servis başına SQLite?

Ders **sahiplik**tir, veritabanı işlemleri değil. Beş SQLite dosyası, hiçbir servisin başkasının
tablolarını birleştiremediğini kanıtlar. Servis başına bir PostgreSQL konteyneri, dersi değiştirmeden
kurulum maliyeti eklerdi.

Kod, servis katmanında SQLite'a özgü özelliklere asla yaslanmaz. Atomik rezervasyon tek bir koşullu
`UPDATE ... WHERE stock_quantity >= :quantity` kullanır; bu her ilişkisel veritabanında geçerlidir ve
hepsinde doğru eşzamanlılık ilkelidir.

### Neden ayrı bir geçit paketi?

Geçit tek başına dağıtılabilir ve test edilebilir olmalıdır ve bir veritabanına erişememelidir.
`database.py`'si ve SQLAlchemy içe aktarması olmayan ayrı bir paket (bir test bunu doğrular), sorumluluğunu
tartışmasız kılar: HTTP'yi HTTP'ye çevirmek.

### Neden farklı paket adları?

`customer_service`, `catalog_service`, `ordering_service`, `payment_service`, `notification_service` ve
`gateway`, `app`'ten daha uzundur. İki şey kazandırırlar:

- testler sırasında altı uygulama `sys.modules` çakışması olmadan tek Python sürecinde çalışabilir;
- bir içe aktarma satırı hangi servisin kullanıldığını söyler, bu da yasak bir bağımlılığı incelemede
  belirgin kılar.

### Neden orkestrasyon siparişin elinde?

Adımların sırasını birinin bilmesi gerekir. Alternatifler şunlardır:

- **koreografi** — her servis bir olaya tepki verir ve sonrakini yayınlar;
- **orkestrasyon** — bir servis diğerlerini çağırır ve hatada ne olacağına karar verir.

Koreografi iş akışını servisler arasında gizler ve telafiyi akıl yürütmeyi zorlaştırır. Aracısız senkron
bir akışta orkestrasyon doğal seçimdir. Ayrıca dağıtık karmaşıklığı beş tüketiciye yaymak yerine tek
okunabilir dosyada (`ordering_service/service.py`) toplar.

### Değerlendirilen alternatifler

| Alternatif | Burada neden kullanılmadı |
|---|---|
| Servisler arası gRPC | Güçlü sözleşmeler ve performans, ama kod üretimi ve öğrenilecek ikinci bir protokol ekler; HTTP+JSON sınırı görünür tutar. |
| Paylaşılan bir `contracts` paketi | Kullanışlı, ama kilitli dağıtımı yeniden yaratır ve tam olarak dağıtık monolit kokusudur. |
| Servis başına Django | Daha çok hazır bileşen, ama aşamanın öğrettiği istek/işlem sınırını gizler. |
| Beş yönlendiriciyi tek uygulamaya bağlamak | Bu Aşama 4/5'tir, mikroservis değil; hiçbir şey bağımsız dağıtılamazdı. |
| Geçit olarak NGINX / Kong / Envoy | Üretim kalitesinde ama opak; birkaç yüz satırlık bir FastAPI geçidi "yönlendirme"nin ne olduğunu tam olarak gösterir. |
| İki fazlı commit | Bu servisler arasında desteklenmez ve operasyonel olarak pahalıdır; laboratuvar telafiyi öğretir. |
| Olay güdümlü ödeme akışı | Uygulanabilir, ama Aşama 5'in dersini yineler ve senkron hata biçimlerini gizler. |

---

## 8. Önemli Kavramlar

### Servis bir dağıtım ve veri sınırıdır

Modül bir kod sınırıdır. Servis daha güçlüdür: kendi süreci, kendi sürümü, kendi veritabanı ve kendi hata
alanı vardır. Bu aşamada fark somuttur:

```text
modül sınırı (Aşama 4/5):   içe aktarma yasak, tablo önekleri, tek veritabanı, tek işlem
servis sınırı (Aşama 6):    içe aktarma yasak, ayrı veritabanları, tek HTTP sözleşmesi, paylaşılan işlem yok
```

### Zor kısım veri sahipliğidir

Kodu ayırmak kolaydır. Mimarisi gerçek yapan şey veriyi ayırmaktır. Bunun üç sonucu vardır:

1. **Birleştirme yok.** Sipariş geçmişi ürün adlarını ve fiyatlarını ödeme akışında kopyalamalıdır;
   kataloğu sonradan birleştiremez.
2. **Servisler arası yabancı anahtar yok.** Sipariş veritabanındaki `customer_id` ve `product_id` düz tam
   sayılardır. Veritabanı onları doğrulayamaz ve doğruluyormuş gibi yapmamalıdır.
3. **Paylaşılan işlem yok.** Servisler arası tutarlılık `COMMIT` ile değil, iş akışı ve telafi ile sağlanır.

### Dağıtık işlem

Aşama 5'in ödeme akışı tek bir işlemdi. Aşama 6'nın ödeme akışı **saga günlüğü olmayan saga biçimli bir iş
akışı**dır:

```mermaid
stateDiagram-v2
    [*] --> OrderPending: yerel sipariş INSERT
    OrderPending --> StockReserved: her satırı rezerve et
    OrderPending --> RolledBack: rezervasyon başarısız
    StockReserved --> Charged: çekim başarılı
    StockReserved --> Compensated: çekim başarısız
    Charged --> Confirmed: yerel commit
    Charged --> OrphanCharge: yerel commit başarısız
    Compensated --> OrderFailed: stoğu bırak, PAYMENT_FAILED işaretle
    RolledBack --> [*]
    Confirmed --> [*]
    OrderFailed --> [*]
    OrphanCharge --> [*]
```

`OrphanCharge` bu laboratuvarda gerçek bir durumdur: kart çekildi, ama sipariş veritabanı geri alındığı
için sipariş kayboldu. Bir uzlaştırma işi yoktur. README bunu gizlemek yerine adlandırır.

### Orkestrasyon ve koreografi

```mermaid
flowchart LR
    subgraph Orchestration[Aşama 6: sipariş karar verir]
        O[Sipariş] -->|reserve| CA[Katalog]
        O -->|charge| PA[Ödemeler]
        O -->|e-posta| NO[Bildirimler]
        O --> CU[Müşteriler]
    end

    subgraph Choreography[Alternatif: olaylar karar verir]
        EV[(order.placed)] --> C1[Katalog tüketicisi]
        EV --> C2[Ödeme tüketicisi]
        EV --> C3[Bildirim tüketicisi]
    end
```

Orkestrasyon iş akışını merkezileştirir: okunması kolay, test edilmesi kolay, adım eklemek için tek yer.
Ayrıca her ödeme akışının bağlı olduğu, kullanılabilirliği tek servise bağlayan bir servis yaratır.
Koreografi bunu dağıtır: servisler bağımsız tepki verir, ama tüm akışı gösteren tek bir yer yoktur ve
telafi dağıtık bir bulmaca hâline gelir.

Bu aşama orkestrasyonu seçer, çünkü yanıt müşteriye ödemenin **şimdi** başarılı olup olmadığını
söylemelidir.

### Geri alma değil, telafi

Veritabanı geri alması sahip olduğu yazmaları geri alır. Telafi, önceki commit edilmiş bir eylemi tersine
çeviren yeni bir iş eylemidir:

| İleri eylem | Telafi | Notlar |
|---|---|---|
| Stoğu rezerve et | Aynı miktarı bırak | Zaten rezerve edilmiş her satır için denenmelidir. |
| Kartı çek | Ödemeyi iade et | Yalnızca ödemenin başarılı olduğu bilindikten sonra. |
| Siparişi oluştur | `PAYMENT_FAILED` işaretle | Başarısız sipariş denetim ve destek için tutulur. |
| Commit et ve e-posta gönder | Yok | E-posta en iyi çabadır; sipariş zaten geçerlidir. |

Telafilerin başarılı olacağı garanti değildir. Kod bırakma hatalarını yakalar, ürün kimliğiyle günlüğe
yazar ve bir hatanın kalan bırakmaları engellememesi için devam eder:

```python
def _release_reserved(self, lines: list[OrderLineInput]) -> None:
    for line in lines:
        try:
            self.remotes.catalog.release(line.product_id, line.quantity)
        except Exception:  # telafi devam etmeli
            logger.exception(
                "Failed to release stock for product %s; manual repair needed",
                line.product_id,
            )
```

Bu günlük iletisi laboratuvarın otomatik olarak tutamayacağı bir sözdür. Üretim sistemi dayanıklı bir saga
günlüğü ve yeniden deneme işçisi gerektirir.

### İdempotency, dar anlamda

Ödemeler `order_id` başına bir çekim garanti eder:

```python
existing = self.repository.get_by_order(order_id)
if existing is not None:
    return self._snapshot(existing)
```

Bu, aynı sipariş için yinelenen bir `charge` çağrısına, yani sipariş iş akışındaki gerçekçi yeniden
denemeye karşı korur. **Genel** bir idempotency katmanı değildir:

- ödeme akışını tetikleyen HTTP isteğinin idempotency anahtarı yoktur;
- bir istemci yeniden denemesi ikinci bir sipariş ve dolayısıyla ikinci bir çekim yaratır;
- bildirim yazmaları tekilleştirilmez;
- geçit tekilleştirme yapmadan iletir.

Aşama 8 genel mekanizmayı ekler. Aşama 6 dar olanı belgeler.

### Commit sonrası kanca

Bildirim ayrı bir servistir, bu yüzden sipariş işleminin parçası olamaz. Naif seçeneklerin ikisi de
yanlıştır:

```python
# Yanlış: commit'ten önce e-posta
charge()
notify()          # e-posta geri alınacak bir siparişi anlatabilir
commit()

# Yanlış: istek içinde, commit'ten sonra, ama hata isteği düşürür
commit()
notify()          # burada hata, başarılı siparişi 500'e çevirir
```

Laboratuvar küçük bir toplayıcı kullanır:

```python
class AfterCommit:
    def add(self, action: Callable[[], None]) -> None: ...
    def run(self) -> None:
        for action in actions:
            try:
                action()
            except Exception:
                logger.exception("Post-commit side effect failed")
```

Oturum bağımlılığı commit eder, sonra kancaları çalıştırır. Başarısız bir kanca günlüğe yazar ve döner;
istemci yine de `201` alır. Boşluk — commit başarılı, süreç kancadan önce ölür — Aşama 8'de outbox'ın
kapattığı şeydir.

### Senkron hata biçimleri

| Hata | İstemci ne görür | Hangi durum kalır |
|---|---|---|
| Müşteri yok | `404` | Hiçbir şey yazılmadı. |
| Ödeme akışında ürün yok/pasif | `409 product_unavailable` | Yerel sipariş geri alındı. |
| Rezervasyondan önce stok kaybedildi | `409 insufficient_stock` | Önceki rezervasyonlar bırakıldı; sipariş geri alındı. |
| Bazı satırlardan sonra rezervasyon çağrısı başarısız | `502` | Önceki rezervasyonlar en iyi çabayla bırakıldı. |
| Çekim reddedildi | `402 payment_declined` | `PAYMENT_FAILED` sipariş commit edildi; stok bırakıldı; sepet korundu. |
| Çekim çağrısı başarısız | `502` | Stok en iyi çabayla bırakıldı; sipariş geri alındı. |
| Başarılı çekimden sonra yerel commit başarısız | `500` | **Çekim siparişsiz kalır.** |
| Commit sonrası bildirim çağrısı başarısız | `201` | Sipariş onaylandı; e-posta eksik; günlüğe yazıldı. |
| İptalde iade başarılı, stok bırakma başarısız | `502` | **Ödeme iade edildi, sipariş iptal edilmedi.** |
| Siparişleri listelerken ödeme servisi okuması başarısız | `502` | Okumalar başarısız; saklanan veri değişmedi. |

Kalın iki satır bu gerçeklemenin dürüst sınırlarıdır. Gizlenecek hatalar değil, Aşama 8'in var olma
nedenidir.

### API geçidi deseni

Bir geçit, kesişen kenar kaygılarını merkezileştirir:

| Sorumluluk | Bu laboratuvarda |
|---|---|
| Tek temel URL | `http://127.0.0.1:8000` |
| Tek sözleşme | Tek OpenAPI belgesinde 19 işlem |
| İstek doğrulama | Herhangi bir ağ çağrısından önce kenarda Pydantic modelleri |
| Yönlendirme | İşlem başına açık tek çağrı, yol büyüsü yok |
| Hata aktarımı | Üst akış zarfı değiştirilmeden döndürülür |
| Taşıma hatası | `502 upstream_unavailable` |
| Birleşik okuma | Bildirimlerden önce müşteri varlığı kontrolü |

Yapmaması gerekenler: veri saklamak, toplam hesaplamak, değişmezlerin sahibi olmak veya iş kurallarının
biriktiği yer olmak. Geçit sipariş yazmaya başlarsa sınır, fazladan ağ atlamaları olan bir monolite geri
çöker.

### İç uç noktalar da bir sözleşmedir

Sipariş servisinin, hiçbir genel istemcinin çağırmaması gereken işlemlere ihtiyacı vardır:

| Uç nokta | Neden iç |
|---|---|
| `POST /internal/products/{id}/reserve` | Genel istemciler stoğu doğrudan azaltmamalıdır; bu sıra ödeme akışına aittir. |
| `POST /internal/products/{id}/release` | Telafi bir sistem eylemidir. |
| `POST /internal/payments/charge` | Kart çekimi genel bir API'ye değil, ödeme akışına aittir. |
| `POST /internal/payments/orders/{id}/refund` | İadeler iptal tarafından tetiklenir. |
| `POST /internal/notifications/order-placed` | Mesajları istemciler değil, sipariş oluşturur. |

Laboratuvar onları kimlik doğrulamasız bırakır, çünkü her şey localhost üzerinde çalışır. Üretim dağıtımı
onları özel ağda tutar ve servis kimliği ister. Test paketi, sipariş servisinin **hiçbir** iç rotayı genel
olarak sunmadığını ve geçidin onları duyurmadığını doğrular.

### Sözleşme evrimi

Her servisin OpenAPI belgesi bir sözleşmedir. Ödemeler servisinde `payment.provider_reference` alanını
değiştirmek, `HttpPayments` içinde koordineli bir değişiklik ve ancak ondan sonra genel `PaymentRead`
içinde bir değişiklik gerektirir. Laboratuvar her değişikliği tek depoda yapar, bu yüzden kolaydır; ayrı
depolarda bu bir sürümleme problemidir.

"Bağımsız dağıtabilirsiniz, ama bağımsız değiştiremezsiniz" sözünün pratik anlamı budur.

### Sağlık ve başlangıç

Her servis, oturum fabrikası enjekte edilmediğinde başlangıçta şemasını oluşturur ve `/health` gerçek bir
`SELECT 1` çalıştırır:

```json
{"status": "ok", "database": "ok", "service": "catalog", "environment": "development"}
```

Geçidin sağlığı bilinçli olarak yüzeyseldir: `{"status": "ok", "service": "gateway"}`. Bir komşu kapalı
diye sağlıksız raporlayan bir geçit, çalışan yolları da kaldırırdı. Gerçek sistemler canlılık, hazır olma
ve bağımlılık sağlığını ayırır; bu laboratuvar ayrımı görünür ama asgari tutar.

### Dağıtım olarak yapılandırma

Her URL bir ortam değişkenidir:

```text
CUSTOMERS_URL=http://127.0.0.1:8001
CATALOG_URL=http://127.0.0.1:8002
PAYMENTS_URL=http://127.0.0.1:8004
NOTIFICATIONS_URL=http://127.0.0.1:8005
```

Sipariş kodu portları bilmez. Aynı imajın farklı adreslerle farklı bir ortamda çalışmasını sağlayan budur.
Geçit ayna görüntüsü yapılandırmaya sahiptir.

### Mimari testler neyi korur

Bir mikroservis deposu sessizce bozulur. `tests/test_architecture.py` şu durumlarda başarısız olur:

- herhangi bir servis başka bir servisin paketini içe aktarır;
- bir servis kendi `database.py`, `errors.py` veya `clock.py` dosyasını kaybeder;
- iki servis aynı SQLite dosya adını gösterir;
- geçit SQLAlchemy içe aktarır;
- sipariş veritabanında bir ödeme tablosu belirir;
- sipariş servisi genel uygulamasında bir iç rota sunar;
- bir Dockerfile veya Compose dosyası belirir.

Bunlar stil kontrolleri değildir. Her biri, sınırların gerçek projelerde aşındığı bir yola karşılık gelir.

### Bu aşamada WHY / WHAT / HOW / WHEN

| Soru | Yanıt |
|---|---|
| **NEDEN** bir geçit? | Altı çalıştırılabilir birim bağımsız değişirken tek genel sözleşmeyi korumak için. |
| **NE**'ye sahiptir? | Doğrulama ve yönlendirme. Başka hiçbir şey. |
| **NASIL** ödeme akışı doğru kalır? | Yerel yazmalar artı açık telafi; hatalar sessiz başarı değil, durum kodları olur. |
| **NE ZAMAN** uzak çağrı doğru sınırdır? | Başka bir ekip veya ölçekleme profili veriye sahipse ve işlem ağ hatası anlamlarını tolere edebiliyorsa. |

---

## 9. Bir İstek Uygulamadan Nasıl Geçer?

### İstek hattı

```mermaid
flowchart TD
    A[İstemci isteği] --> B[Geçit: Pydantic doğrulaması]
    B -->|geçersiz| B1[422 hata zarfı<br/>ağ çağrısı yok]
    B --> C{Rota sahibi}
    C -->|müşteriler| D1[Müşteriler servisi]
    C -->|ürünler| D2[Katalog servisi]
    C -->|sepet / siparişler| D3[Sipariş servisi]
    C -->|bildirimler| D4[Müşteri kontrolü]
    D4 --> D5[Bildirimler servisi]
    D1 --> E[Servis oturumu: yerel işlem]
    D2 --> E
    D3 --> E
    D5 --> E
    E --> F[Yerel veritabanını commit et]
    F --> G[Commit sonrası kancalar<br/>yalnızca sipariş]
    G --> H[Yanıt gövdesi]
    H --> I[Geçit durum + JSON iletir]
    I --> J[İstemci]
```

Bu resimde iki bağımsız hata sınırı vardır: gereksiz bir ağ çağrısını önleyen geçit doğrulaması ve yerel
durumun değişip değişmeyeceğine karar veren sahip servisin işlemi.

### Bir okuma isteği: `GET /api/v1/customers/1/cart`

1. Geçit yol parametresini doğrular ve sipariş servisine iletir.
2. Sipariş, müşterinin var olduğunu kanıtlamak için müşteriler servisini çağırır. `404` olduğu gibi döner.
3. Sipariş, kendi veritabanında sepet satırını yükler veya tembel oluşturur.
4. Her sepet satırı için sipariş, ad, fiyat ve stok almak üzere katalog servisini çağırır.
5. Sipariş toplamları bellekte kurar. Sepette fiyat saklanmaz.
6. Yanıt serileştirilir ve geçit tarafından değiştirilmeden iletilir.

Monolitin iki SQL sorgusuyla sunduğu bir okuma için iki uzak çağrı (müşteri + satır başına bir)
gerçekleşir. Sahipliğin gecikme maliyeti budur.

### Bir yazma isteği: sepete ekleme

1. Geçit `product_id` ve `quantity` alanlarını doğrular.
2. Sipariş müşteriyi doğrular ve sepeti yükler.
3. Sipariş katalog servisinden ürünü ister; eksik ürün `404`, pasif ürün `409 product_unavailable` olur.
4. Sipariş yazmadan önce `mevcut + istenen <= kullanılabilir` kontrolünü yapar.
5. Sipariş sepet satırlarını günceller ve oturum commit eder.
6. Stok rezerve edilmez. Sepet niyettir (kural 3) ve burada uzak bir rezervasyon, laboratuvarın sahip
   olmadığı bir sona erme politikası gerektirirdi.

### Ödeme akışı: `POST /api/v1/customers/1/orders`

```mermaid
sequenceDiagram
    autonumber
    participant G as Geçit
    participant O as Sipariş
    participant CU as Müşteriler
    participant CA as Katalog
    participant P as Ödemeler

    G->>O: POST orders {payment:{card_number, card_holder}}
    O->>CU: GET customer 1
    CU-->>O: ad, e-posta
    O->>CA: GET product (her satır)
    CA-->>O: ad, fiyat, stok, aktif
    Note over O: satırları doğrula, Order(PENDING) kur
    O->>O: INSERT order + items (flush, commit değil)
    loop her satır
        O->>CA: POST reserve
        alt reserved=false
            CA-->>O: {"reserved": false}
            O->>CA: önceki rezerve satırları bırak
            O-->>G: 409 insufficient_stock
        else reserved=true
            CA-->>O: {"reserved": true}
        end
    end
    O->>P: POST charge(order_id, toplam)
    alt FAILED
        P-->>O: status=FAILED, reason=card_declined
        O->>CA: tüm rezerve satırları bırak
        O->>O: order.status = PAYMENT_FAILED
        O-->>G: 402 payment_declined
    else SUCCESS
        P-->>O: status=SUCCESS, referans
        O->>O: order.status = CONFIRMED, cart.clear()
        O-->>G: 201 sipariş + ödeme anlık görüntüsü
        Note over O: commit, sonra kancaları çalıştır
        O-)N: POST order-placed e-postası
    end
```

Sipariş satırı herhangi bir uzak mutasyondan önce oturumda vardır. İstek başarısız olursa oturum geri
alınır ve bekleyen sipariş kaybolur; başarılı olursa satır commit anında son durumuna zaten sahiptir. Bu,
"önce yerel kimliği ayır" hilesidir: ödeme servisinin idempotent olabilmesi için bir `order_id` gerekir.

### Sipariş neden çekimden önce eklenir

Ödeme servisinin idempotency anahtarı `order_id`'dir. Çağrıdan önce var olmalıdır, bu yüzden sipariş
bekleyen satırı bir kimlik elde etmek için flush eder (hâlâ commit edilmemiş). Satır diğer servisler
tarafından görülmez; paylaşılan durum değil, yerel bir sıra değeridir.

### İptal

```mermaid
sequenceDiagram
    autonumber
    participant G as Geçit
    participant O as Sipariş
    participant P as Ödemeler
    participant CA as Katalog
    participant CU as Müşteriler

    G->>O: POST /api/v1/orders/1/cancel
    O->>O: siparişi yükle, CONFIRMED doğrula
    O->>P: GET payment for order 1
    P-->>O: SUCCESS
    O->>O: koşullu UPDATE status=CANCELLED
    O->>P: POST refund
    P-->>O: REFUNDED
    loop her sipariş satırı
        O->>CA: POST release
    end
    O->>CU: GET customer
    CU-->>O: ad, e-posta
    O-->>G: 200 CANCELLED + REFUNDED
    Note over O: commit, sonra kancayı çalıştır
    O-)N: POST order-cancelled e-postası
```

İptal, aşamanın en açıkta kalan akışıdır: iki geri alınamaz uzak yazma ve ardından yerel bir commit
gerçekleştirir. İade sonrası bırakma başarısız olursa istek `502` döner ve sipariş yerelde `CONFIRMED`
kalırken müşteriye para iadesi yapılmış olur. README bu durumu gizlemek yerine adlandırır.

### Siparişleri listeleme

```text
GET /api/v1/customers/1/orders
  -> customers.get(1)                     varlık kontrolü
  -> SELECT orders WHERE customer_id=1    yerel
  -> her sipariş için: payments.get(order)  sipariş başına bir uzak okuma
```

Aşama 5 bunu tek bir yerel `selectinload` ile sunuyordu. Aşama 6, ödeme durumu başka bir serviste yaşadığı
için N+1 uzak maliyet öder. Bir önbellek veya yerel projeksiyon bunu kaldırırdı (Aşama 7/8 malzemesi);
laboratuvar maliyetin ölçülebilmesi için naif sürümü korur.

### Bildirim okuması

Bildirimler servisinin müşteri tablosu yoktur. Bilinmeyen bir müşteri için boş bir sayfa döndürseydi genel
sözleşme sessizce değişirdi. Bu yüzden geçit önce varlık kontrolünü yapar:

```python
customer = upstream.request("customers", "GET", f"/api/v1/customers/{customer_id}")
if customer.status_code != 200:
    return _forward(customer)
return _forward(upstream.request("notifications", "GET", ...))
```

Bu, sistemdeki tek birleşik okumadır ve açıktır. Kontrolü bildirimler servisine koymak ona bir müşteri
bağımlılığı verirdi; istemciye koymak bir sözleşme kuralını API'nin dışına taşırdı.

### Bir ödeme akışının tek bakışta yaşam döngüsü

| Aşama | Sahip | Kalıcı durum | Şununla başarısız olabilir |
|---|---|---|---|
| Gövdeyi doğrula | Geçit | yok | `422` |
| Müşteriyi oku | Müşteriler | yok | `404`, `502` |
| Ürünleri oku | Katalog | yok | `404`, `409`, `502` |
| Bekleyen sipariş ekle | Sipariş | commit edilmemiş satır | `409` kısıt ihlali |
| Stoğu rezerve et | Katalog | commit edilmiş stok azalması | `409`, `502` |
| Çek | Ödemeler | commit edilmiş ödeme satırı | `402` sonucu, `502` taşıma |
| Siparişi commit et | Sipariş | commit edilmiş sipariş | `500` (sahipsiz çekim riski) |
| E-posta gönder | Bildirimler | commit edilmiş mesaj | yalnızca günlük |

---

## 10. Adım Adım İş Akışı

### Uygulama başlangıcı

Orkestratör ve kayıt defteri yoktur. Bir servisi başlatmak bir Python sürecini başlatmaktır:

```python
# services/catalog/catalog_service/main.py
engine = build_engine(settings.database_url)      # data/catalog.db
session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

@asynccontextmanager
async def lifespan(_: FastAPI):
    create_schema(engine)                         # ilk çalıştırmada create_all
    yield
    engine.dispose()
```

`run_all.py` altı uvicorn sürecini doğru çalışma diziniyle başlatır, hiçbir şeyi beklemez ve Ctrl+C'de tüm
çocukları sonlandırır. Sipariş ve geçit yalnızca kolaylık için son başlar; ikisi de başlangıçta bağlantı
kontrolü yapmaz.

Bilinçli boşluk: hazır olma el sıkışması yoktur. Sipariş, katalogdan önce başlarsa kataloğa dokunan ilk
istek `502` döner, yeniden denemede başarılı olur. Üretim sistemleri bağımlılık farkındalıklı hazır olma
gerektirir; laboratuvar başlangıcı bağımsız tutarak bunun nedenini gösterir.

### Mutlu yol ödeme akışı

Ön koşul: bir müşteri, stoklu bir ürün ve bir veya daha fazla sepet satırı.

1. Kart yüküyle `POST /api/v1/customers/1/orders` geçide ulaşır.
2. Geçit `card_number` (13–19 hane, boşluk ve tire normalleştirilir) ve `card_holder` alanlarını doğrular.
3. Geçit gövdeyi siparişe iletir: `POST /api/v1/customers/1/orders`.
4. Sipariş müşterilerden alıcıyı ister. Alıcı yoksa → `404`, yerel yazma yok.
5. Sipariş sepeti yükler. Yok veya boşsa → `409 empty_cart`.
6. Her sepet satırı için sipariş ürünü okur. Yok veya pasifse → `409 product_unavailable`; adet mevcut
   stoktan fazlaysa → `409 insufficient_stock` (bu bir ön kontroldür, garanti değil).
7. Sipariş değişmez satır anlık görüntülerini ve `Order(PENDING)` kurar, ekler ve kimlik almak için flush
   eder.
8. Her satır için sipariş `POST /internal/products/{id}/reserve` çağırır. Katalog koşullu bir güncelleme
   yürütür; `reserved=false` yarışın kaybedildiği anlamına gelir.
9. İlk başarısız rezervasyonda sipariş önceden rezerve edilmiş her satırı bırakır ve `409` yükseltir.
   Oturum geri alınır, hiçbir sipariş hayatta kalmaz.
10. Sipariş `POST /internal/payments/charge` çağırır; sipariş kimliği, toplam, kart ve `ORDER-{id}` ile.
11. Ödemeler `SUCCESS` ve sağlayıcı referansı döndürür (veya yinelenen sipariş kimliği için saklanmış
    sonucu).
12. Sipariş siparişi `CONFIRMED` işaretler, sepeti temizler, ikisini de kaydeder ve anlık görüntüyü
    döndürür.
13. İstek kapsamlı oturum commit eder. Sipariş, temizlenmiş sepet ve her yerel satır kalıcı olur.
14. Commit sonrası kanca `POST /internal/notifications/order-placed` çağırır; yük **kendi kendine
    yeterlidir**: sipariş kimliği, müşteri kimliği, müşteri adı, alıcı, tutar.
15. Bildirimler mesajı oluşturur, saklar ve `201` döndürür. Başarısız olursa kanca günlüğe yazar ve istemci
    yine de `201` alır.
16. Geçit `201` gövdesini iletir.

```mermaid
flowchart TD
    A[Geçit doğrular] --> B[Müşteriler: alıcıyı oku]
    B --> C[Katalog: her satırı oku]
    C --> D[Sipariş: INSERT PENDING]
    D --> E[Katalog: her satırı rezerve et]
    E -->|hepsi rezerve| F[Ödemeler: çek]
    E -->|biri başarısız| E1[Önceki satırları bırak<br/>409, geri al]
    F -->|SUCCESS| G[CONFIRMED işaretle<br/>sepeti temizle<br/>commit]
    F -->|FAILED| F1[Tüm satırları bırak<br/>PAYMENT_FAILED işaretle<br/>402]
    G --> H[Commit sonrası bildir]
    H --> I[İstemciye 201]
```

Yanıt gövdesi, siparişin anlık görüntüsü artı çekimin döndürdüğü ödeme görünümünden kurulur. Sipariş
veritabanı hiçbir zaman bir ödeme satırı saklamaz.

### Reddedilen ödeme

1. 1–9 adımları başarılıdır: sipariş beklemededir ve tüm stok rezerve edilmiştir.
2. Ödemeler `FAILED` ve `failure_reason=card_declined` olan bir satır saklar ve o durumla `200` döndürür.
   Ret, ödeme sınırında bir HTTP hatası değil, bir iş sonucudur.
3. Sipariş tüm rezervasyonları bırakır ve siparişi `PAYMENT_FAILED` işaretler.
4. Sipariş `CheckoutResult(declined=True)` döndürür.
5. Yönlendirici `402` ve `{"error": {"code": "payment_declined", ...}}` döndürür.
6. Oturum başarısız siparişi commit eder. Sepete dokunulmaz, böylece alışverişi yapan yeniden deneyebilir.
7. Commit sonrası kanca kaydedilmediği için e-posta gönderilmez.

Başarısız sipariş bilinçli olarak tutulur. Bir denemenin denetim izi ve sonraki yeniden deneme veya destek
eyleminin hedefidir. Silmek, ona işaret eden ödeme kaydını gizlerdi.

### Stok yarışı

İki alışveriş yapan son birimi aynı anda ödemeye çalışır:

```text
İstek A                                İstek B
-------                                -------
ön kontrol: stok = 1, ihtiyaç 1        ön kontrol: stok = 1, ihtiyaç 1
reserve: UPDATE ... WHERE stock >= 1   reserve: UPDATE ... WHERE stock >= 1
  rowcount = 1 -> reserved=true          rowcount = 0 -> reserved=false
charge -> SUCCESS                      409 insufficient_stock
commit CONFIRMED                       geri al; sipariş yok
```

6. adımdaki ön kontrol dostça bir hızlı başarısızlıktır, doğruluk garantisi değil. Garanti, katalog
deposundaki tek atomik ifadedir:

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
return self.session.execute(statement).rowcount == 1
```

Oku-sonra-yaz penceresi yoktur. Bu, Aşama 4'ün tek veritabanında öğrettiği dersin, artık katalog servisi
içinde uygulanıp sipariş tarafından güvenilmesidir.

### Çekimden önce yetersiz stok

Ön kontrol zaten başarısızsa sipariş herhangi bir rezervasyondan önce `409` yükseltir. Geçer ama yarış
kaybedilirse sipariş zaten yaptığı rezervasyonları telafi eder. İki yol da stoğu değiştirmez ve sipariş
yaratmaz. API testleri ikisini de kapsar.

### İptal

1. Geçit `POST /api/v1/orders/{id}/cancel` iletir.
2. Sipariş siparişi yükler; yoksa → `404`.
3. Alan `CONFIRMED` doğrular; `PENDING`, `PAYMENT_FAILED`, `SHIPPED`, `DELIVERED` ve ikinci `CANCELLED`
   hepsi `reason=invalid_transition` veya `already_cancelled` ile `409` yükseltir.
4. Sipariş ödemeyi okur. Eksik ödeme `None`'dır, hata değil.
5. Sipariş koşullu `WHERE status = CONFIRMED` güncellemesi yapar; kaybedilen yarış `409 concurrent_update`
   olur.
6. Ödeme `SUCCESS` ise sipariş iade ucunu çağırır. İade zaten iade edilmiş ödeme için idempotenttir ve
   başarısız ödemeyi `409` ile reddeder.
7. Her sipariş satırı için sipariş stoğu bırakır.
8. Sipariş e-posta yükü için müşteriyi okur, iptal edilmiş anlık görüntüyü döndürür.
9. Commit, ardından kanca iptal mesajını yazar.

Döndürülen sipariş `payment.status = "REFUNDED"` taşır, çünkü anlık görüntü iade çağrısından sonra
tazelenmiştir. Bu, saklanan bir durum değil, okuma sırasında birleştirmedir.

### Taşıma hatası

| Yer | İstisna | Eşleme |
|---|---|---|
| Geçit bir servise ulaşamaz | `UpstreamUnavailable` | `502 upstream_unavailable` |
| Sipariş bir komşuya ulaşamaz | `RemoteUnavailableError` | `502 upstream_unavailable` |
| Bir komşu `404` yanıtlar | `NotFoundError` | `404 not_found` |
| Bir komşu başka bir `4xx/5xx` yanıtlar | `RemoteUnavailableError` (mesaj kopyalanır) | `502` |

Çekim taşıması başarısız olursa sipariş rezervasyonları bırakır ve istisnayı yeniden yükseltir. Yerel işlem
geri alınır, böylece alışveriş yapan `502` görür ve sipariş yoktur. Bırakma da başarısız olursa günlük
manuel onarım ihtiyacını kaydeder.

Geçit siparişe ulaşamazsa çekimin olup olmadığını asla öğrenemez. `502` döndürür ve istemci sonucu
bilinmeyen olarak ele almalıdır. İdempotency anahtarı yoktur, bu yüzden otomatik bir istemci yeniden
denemesi çift çekim yapabilir. Bu, tüm laboratuvarda Aşama 8'in en güçlü argümanıdır.

### Bildirim hatası

`AfterCommit.run()` istisnaları tasarım gereği yutar. Bir bildirim kesintisi bu yüzden şunu üretir:

```text
HTTP 201, sipariş CONFIRMED, stok rezerve, ödeme SUCCESS, mesaj satırı yok
```

Sipariş geçerlidir; müşteri simüle e-postayı hiç almaz. Üretim sistemi ya dayanıklı bir olay yayınlar ya da
mesajı bir outbox'a kuyruklar ve yeniden dener. Laboratuvar `Post-commit side effect failed` iletisini yığın
iziyle günlüğe yazar ve devam eder.

### Karşılama durumu

`PATCH /api/v1/orders/{id}/status` siparişe yereldir:

1. Siparişi yükle; yoksa → `404`.
2. Alan yalnızca `CONFIRMED → SHIPPED` ve `SHIPPED → DELIVERED` izin verir.
3. Sipariş okuduğu durumu kullanarak koşullu güncelleme yapar.
4. Kaybedilen yarış `409 concurrent_update` olur.
5. Yanıt güncel ödeme anlık görüntüsünü içerir, yani bir uzak okuma gerektirir.

Burada stok veya ödeme yan etkisi yoktur; iptalin ayrı bir işlem olmasının nedeni budur.

### Testlerin kapsadığı hata senaryoları

| Senaryo | Beklenen sonuç |
|---|---|
| Boş sepet | `409 empty_cart`; çekim denemesi yok |
| Ödeme akışında eksik müşteri | `404`; sipariş yok |
| Sepette eksik ürün | Eklemede `404`; ödeme akışında `409 product_unavailable` |
| Sepette pasif ürün | `409 product_unavailable` |
| Eklemede stoktan fazla adet | `409 insufficient_stock` |
| Rezervasyondan önce stok kaybedildi | `409`; stok değişmedi; sipariş yok |
| Bir rezervasyon diğerinden sonra başarısız | önceki rezervasyon bırakıldı; stok değişmedi |
| Reddedilen kart | `402`; `PAYMENT_FAILED`; stok geri yüklendi; sepet korundu; e-posta yok |
| Çekim taşıma hatası | `502`; stok bırakıldı; sipariş yok; sepet korundu |
| Commit sonrası bildirim hatası | `201`; sipariş onaylandı; mesaj yok |
| Onaylı siparişi iptal et | iade + stok geri yükleme + iptal mesajı |
| İki kez iptal et | `409 already_cancelled` |
| Başarısız ödemeyi iptal et | `409 invalid_transition` |
| Geçersiz karşılama geçişi | `409 invalid_transition` |
| Ödeme akışında ölü katalog | `502`; sipariş yok |
| Ürün okumasında ölü katalog | Geçitte `502` |
| Eksik müşteri bildirimleri | Boş sayfa değil, geçit üzerinden `404` |

---

## 11. Önemli Kod Dosyalarının Açıklaması

### `gateway/gateway/routes.py`

Tek dosyada tüm genel sözleşme. Her rota aynı üç şeyi yapar: bir Pydantic modeliyle doğrular,
`upstream.request(service, method, path, ...)` çağırır ve `forward(response)` döndürür.

```python
@router.post("/api/v1/customers/{customer_id}/orders", response_model=JSON, ...)
def create_order(customer_id: int, payload: OrderCreate, upstream=Depends(get_upstream)):
    return _forward(
        upstream.request(
            "ordering",
            "POST",
            f"/api/v1/customers/{customer_id}/orders",
            json=body(payload),
        )
    )
```

`body(payload)` `model_dump(exclude_unset=True)` kullanır, böylece PATCH istekleri yalnızca istemcinin
gerçekten gönderdiği alanları iletir. Bu önemlidir: servisler "yok" ile "açıkça null" arasındaki farkı
ayırt eder.

Tek birleşik rota bildirimlerdir. Önce müşteriyi kontrol eder, çünkü bildirimler servisi müşterileri
bilmeyi reddeder.

### `gateway/gateway/upstream.py`

`GatewayClient`, ada göre anahtarlanmış servis başına bir `httpx.Client` tutar. `request()`, üst akışın
durumunu ve ayrıştırılmış gövdesini taşıyan bir veri sınıfı döndürür; bağlantı hatası
`UpstreamUnavailable` yükseltir.

```python
try:
    response = self._clients[service].request(method, path, json=json, params=params)
except httpx.HTTPError as exc:
    raise UpstreamUnavailable(service) from exc

try:
    body = response.json()
except ValueError:
    body = None
return UpstreamResponse(status_code=response.status_code, body=body)
```

`transport_factory` parametresi test dikişidir: üretim hiçbir şey geçmez, uçtan uca yığın süreç içi bir
taşıma geçer.

### `gateway/gateway/handlers.py`

`forward()`, üst akış gövdesini üst akış durumuyla döndürür. JSON olmayan gövde `502`'dir, çünkü geçidin
iletecek yararlı bir şeyi yoktur. Yalnızca taşıma hataları ve istek doğrulaması geçit tarafından yazılmış
hatalar üretir.

### `services/ordering/ordering_service/service.py`

Aşamanın kalbi, yaklaşık 500 satır. Bu sırayla okuyun:

1. `checkout()` — dağıtık iş akışı, rezervasyonlar, çekim, telafi.
2. `cancel_order()` — koşullu geçiş, iade, bırakma, e-posta.
3. `get_cart()` / `add_cart_item()` — uzak zenginleştirme ve ön kontroller.
4. `list_orders()` — N+1 ödeme okuması.
5. `_release_reserved()` — en iyi çaba telafi.

Dosyadaki iki yorum yük taşıyıcıdır:

```python
# Uzak rezervasyonlar yerel işlemin parçası değildir.
# Bir hatadan önce yapılan her rezervasyon açıkça telafi edilmelidir.
```

ve

```python
except Exception:
    # Çekim olmadı (veya sonucu bilinmiyor). Stoğu bırak ve istek
    # işleminin bekleyen siparişi geri almasına izin ver.
    self._release_reserved(reserved)
    raise
```

İkinci yorum belirsizlik konusunda dürüsttür: bir taşıma hatası çekimin olmadığını kanıtlamaz. Laboratuvar
stoğu bırakmayı ve geri almayı seçer; iş anahtarına sahip bir ödeme servisi yeniden denemede saklanmış
sonucu döndürürdü.

### `services/ordering/ordering_service/remotes.py`

Dört protokol ve anlık görüntüleri:

```python
@runtime_checkable
class CatalogPort(Protocol):
    def get_product(self, product_id: int) -> ProductView: ...
    def reserve(self, product_id: int, quantity: int) -> bool: ...
    def release(self, product_id: int, quantity: int) -> None: ...
```

`Remotes` onları bir arada tutar, böylece `create_app(remotes=...)` sahte bir demet enjekte edebilir.
Uygulama `httpx` içe aktarmaz.

### `services/ordering/ordering_service/http_clients.py`

Dört küçük adaptör. `_HttpPort._request`, taşımanın uygulama hatasına dönüştüğü tek yerdir:

```python
if response.status_code == 404 and not_found is not None:
    raise NotFoundError.for_resource(*not_found)
if response.status_code >= 400:
    raise RemoteUnavailableError(self.service_name, self._upstream_message(response))
if response.status_code == 204:
    return None
return response.json()
```

Para ondalık bir dize (`"129.90"`) olarak gelir ve bir kez, `float` değil `Decimal` ile dönüştürülür:

```python
def _to_cents(amount: str | int | float | Decimal) -> int:
    return int((Decimal(str(amount)) * Decimal("100")).to_integral_value())
```

### `services/ordering/ordering_service/hooks.py`

Yirmi satır, "yan etkiler commit'ten sonra çalışır ve başarısızlıkları isteğin başarısızlığı değildir"
ilkesini kodlar. Bir hazırlama listesidir, outbox değildir: commit sonrası çökme eylemi kalıcı olarak
kaybeder.

### `services/ordering/ordering_service/routers/dependencies.py`

İşlem sınırı:

```python
session = request.app.state.session_factory()
try:
    yield session
    session.commit()
    hooks.run()
except Exception:
    session.rollback()
    raise
finally:
    session.close()
```

`commit()` sonra `hooks.run()` sırası, commit sonrası tasarımın tamamıdır. Servisler `commit()` çağırmaz;
bu, sınırı Aşama 2–5'te olduğu gibi her serviste tek yerde tutar.

### `services/catalog/catalog_service/repository.py`

`reserve_stock()` envanterin doğruluk çekirdeğidir:

```python
result = self.session.execute(
    update(ProductModel)
    .where(
        ProductModel.id == product_id,
        ProductModel.is_active.is_(True),
        ProductModel.stock_quantity >= quantity,
    )
    .values(stock_quantity=ProductModel.stock_quantity - quantity)
)
if result.rowcount == 1:
    return True
if self.session.get(ProductModel, product_id) is None:
    raise NotFoundError.for_resource("product", product_id)
return False
```

`release_stock()` koşulsuz bir artırmadır ve eksik ürün için `NotFoundError` ile korunur. Orijinal stokla
sınırlanmaz, çünkü uzlaştırılacak bir rezervasyon defteri yoktur.

### `services/payments/payment_service/service.py`

Simüle sağlayıcı ve dar idempotency koruması. Ret yükseltilmez, saklanır. İade zaten iade edilmiş ödeme
için idempotent, başarısız ödeme için `409`'dur. Kart haneleri günlük için son dörde indirilir; tam numara
asla saklanmaz.

### `services/notifications/notification_service/service.py`

Mesajı **kendi kendine yeterli bir yükten** oluşturur. Müşteriyi, siparişi veya tutarı aramaz. Genel
okumanın geçidin varlık kontrolüne ihtiyaç duymasının nedeni budur.

Mesaj alt bilgisi aşamanın kimliğinin parçasıdır:

```text
This is a simulated email from the microservices lab.
```

### `tests/stack.py`

Beş servisi ve geçidi ayrı bellek içi veritabanlarıyla kurar, sonra ağı `ServiceTransport` ile değiştirir;
bu, bir `TestClient` çağıran ve gerçek bir `httpx.Response` döndüren senkron bir `httpx.BaseTransport`'tur.
Üretim adaptörleri ve üretim serileştirmesi değişmeden çalışır.

`fail` bayrağı ölü bir komşuyu simüle eder. Uçtan uca paket bir süreci durdurmadan `502`'yi böyle kanıtlar.

### `tests/test_end_to_end.py`

Geçitte başlayıp sahibi veritabanında biten sekiz test: tam satın alma, ret telafisi, iptal iadesi, stok
yarışı, bildirim 404'ü, eksik kaynak zarfları, ölü komşu ve sağlık. İki servis arasındaki yük kaymasını
yakalayacak testler bunlardır.

### `tests/test_architecture.py`

Daha önce listelenen koruma testleri. Bir kestirme derlendiğinde, incelemecinin fark eden tarafı bu
testlerdir.

### İlk nereye bakmalı

1. `gateway/gateway/routes.py` — dondurulmuş genel sözleşme.
2. `services/ordering/ordering_service/service.py` — dağıtık iş akışı.
3. `services/ordering/ordering_service/remotes.py` — dört sınır.
4. `services/catalog/catalog_service/repository.py` — atomik stok.
5. `tests/stack.py` ve `tests/test_end_to_end.py` — altı sürecin birlikte nasıl kanıtlandığı.

---

## 12. Veritabanı Tasarımı

### Beş veritabanı, her birinin tek sahibi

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
        string description
        int price_cents
        int stock_quantity
        bool is_active
        datetime created_at
        datetime updated_at
    }

    ORDERING_CARTS {
        int id PK
        int customer_id UK
        datetime created_at
        datetime updated_at
    }
    ORDERING_CART_ITEMS {
        int id PK
        int cart_id FK
        int product_id
        int quantity
    }
    ORDERING_ORDERS {
        int id PK
        int customer_id
        string status
        int total_cents
        datetime cancelled_at
        datetime created_at
        datetime updated_at
    }
    ORDERING_ORDER_ITEMS {
        int id PK
        int order_id FK
        int product_id
        string product_name
        int unit_price_cents
        int quantity
        int line_total_cents
    }

    PAYMENTS_CHARGES {
        int id PK
        int order_id UK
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
        int customer_id
        int order_id
        string type
        string channel
        string recipient
        string subject
        string body
        string status
        datetime created_at
    }
```

Diyagram okunabilirlik için tek resimdir. Gerçekte bu tablolar beş ayrı dosyada yaşar ve hiçbir yabancı
anahtar dosya sınırını aşmaz.

### Tablolar ve sahipleri

| Veritabanı | Tablo | Sahip | Amaç |
|---|---|---|---|
| `customers.db` | `customers_accounts` | Müşteriler | Kimlik ve iletişim verisi. |
| `catalog.db` | `catalog_products` | Katalog | Ürün bilgileri, kuruş cinsinden fiyat, stok, aktif bayrağı. |
| `ordering.db` | `ordering_carts` | Sipariş | Müşteri başına bir sepet. |
| `ordering.db` | `ordering_cart_items` | Sipariş | Yalnızca ürün kimliği ve adet. |
| `ordering.db` | `ordering_orders` | Sipariş | Durum, toplam, iptal zamanı. |
| `ordering.db` | `ordering_order_items` | Sipariş | Dondurulmuş ad, birim fiyat, adet, satır toplamı. |
| `payments.db` | `payments_charges` | Ödemeler | Sipariş başına bir çekim, sağlayıcı referansı, iade durumu. |
| `notifications.db` | `notifications_entries` | Bildirimler | Oluşturulmuş simüle e-posta. |

### Sipariş veritabanında neden ödeme tablosu yok

Aşama 5'te sipariş `ordering_payments` tablosuna sahipti. Aşama 6'da o tablo başka bir veritabanındaki
`payments_charges`'a taşındı. Mimari testi taşımanın tamamlandığını doğrular:

```python
tables = set(models.Base.metadata.tables)
assert tables == {
    "ordering_carts", "ordering_cart_items",
    "ordering_orders", "ordering_order_items",
}
assert not any("payment" in table for table in tables)
```

Gölge bir ödeme tablosu tutmak iki doğruluk kaynağı ve klasik dağıtık monolit başarısızlık biçimi
yaratırdı. Sipariş ödeme durumu saklamaz; sorar ve bir anlık görüntü ekler.

### Ödemeler tablosunda `order_id` neden benzersiz

İdempotency koruması odur. Aynı sipariş için yinelenen bir çekim isteği yeni bir satır eklemek yerine
saklanmış satırı döndürür. Benzersizlik hem veritabanında uygulanır hem de serviste kontrol edilir, çünkü
eşzamanlılık altında son hakem veritabanı kısıtıdır.

### Stok neden rezervasyon defteri değil, tam sayı sütun

Laboratuvar atomik olarak stoğu azaltarak rezerve eder ve artırarak telafi eder. Gerçek bir envanter
servisi genellikle sona erme, sahip ve durum içeren bir rezervasyon tablosu tutar, böylece sızmış
rezervasyonları uzlaştırabilir. O defter olmadan rezervasyon ile çekim arasındaki bir çökme, stoğu sahibi
olmadan azaltılmış bırakır. Laboratuvar bu boşluğu adlandırır; outbox ve saga aşamaları envanteri de
düzeltmez, ama üretim sistemi sona erme eklerdi.

### Sipariş satırları neden ürün adını ve fiyatını kopyalar

Çünkü birleştirme yoktur. Katalog bir ürünü yeniden adlandırabilir veya fiyatını her an değiştirebilir;
sipariş yine de müşterinin ne aldığını ve ne ödediğini göstermelidir. Bu, hız için denormalizasyon değil,
sahipliğin zorladığı denormalizasyondur.

### Sepetler neden yalnızca ürün kimliği ve adet saklar

Sepet niyettir. Fiyatlar ve adlar görüntüleme anında katalogdan okunur, böylece fiyat değişikliği ödeme
akışından önce görünür. Sipariş onları ödeme akışında dondurur. Bu, Aşama 1–5'i yansıtır ve mikroservis
kuralı değil, iş kuralıdır.

### Veritabanları arası referanslar

| Referans | Saklanışı | Tarafından uygulanır |
|---|---|---|
| `ordering_carts.customer_id` | tam sayı | Hiçbir şey; müşteri kontrolü serviste yapılır. |
| `ordering_cart_items.product_id` | tam sayı | Hiçbir şey; katalog okumaları ve ön kontroller. |
| `ordering_orders.customer_id` | tam sayı | Hiçbir şey; sipariş anlık görüntüsüne kopyalanır. |
| `ordering_order_items.product_id` | tam sayı | Hiçbir şey; ad ve fiyat zaten dondurulmuştur. |
| `payments_charges.order_id` | tam sayı, benzersiz | Hiçbir şey; sipariş kimliği sağlar. |
| `notifications_entries.customer_id` | tam sayı | Hiçbir şey; geçit okuma sırasında kontrol eder. |

Bunların her biri bilinçli bir ödünleşimdir: veritabanı referansı uygulayamaz, bu yüzden servis düzeyinde
bir kontrol veya bir iş akışı uygulamalıdır. Bazı kontroller eksiktir (bildirimler) ve bu eksiklik geçit
testinde görünür.

### Durum değerleri

| Tablo | Sütun | Değerler |
|---|---|---|
| `ordering_orders` | `status` | `PENDING`, `CONFIRMED`, `PAYMENT_FAILED`, `SHIPPED`, `DELIVERED`, `CANCELLED` |
| `payments_charges` | `status` | `SUCCESS`, `FAILED`, `REFUNDED` |
| `notifications_entries` | `type` | `ORDER_CREATED`, `ORDER_CANCELLED` |
| `notifications_entries` | `status` | `SENT` |
| `notifications_entries` | `channel` | `email` |

`PENDING` normal işleyişte kısa ömürlüdür: yerel ekleme ile onay veya başarısızlık arasında var olur.
Yalnızca süreç ödeme akışının ortasında çökerse uzun ömürlü olur ve henüz hiçbir şey onu uzlaştırmaz.

### Para

Fiyatlar ve toplamlar her yerde tam sayı kuruştur. HTTP katmanı ondalık (`129.90`) sunar, adaptörler
`Decimal` ile dönüştürür ve paraya hiçbir `float` dokunmaz. `Money`, negatif veya tam sayı olmayan kuruşu
reddeden dondurulmuş bir veri sınıfıdır.

### Göç yok

Her servis `Base.metadata.create_all()` çağırır. Bu yalnızca veritabanları tek kullanımlık olduğu için
kabul edilebilir. Beş bağımsız şema göçleri kolaylaştırmaz, zorlaştırır: yıkıcı bir değişiklik servisler
arasında koordine edilmeli ve her servis kendi Alembic geçmişine ihtiyaç duyar. Bu, mimarinin gerçek bir
maliyetidir ve Aşama 8 veya üretim için meşru bir kaygıdır.

---

## 13. API Uç Noktaları ve Örnek İstekler

### Genel yüzey (geçit, port 8000)

| # | Yöntem | Yol | Sahibi |
|---:|---|---|---|
| 1 | POST | `/api/v1/customers` | Müşteriler |
| 2 | GET | `/api/v1/customers/{customer_id}` | Müşteriler |
| 3 | PATCH | `/api/v1/customers/{customer_id}` | Müşteriler |
| 4 | POST | `/api/v1/products` | Katalog |
| 5 | GET | `/api/v1/products` | Katalog |
| 6 | GET | `/api/v1/products/{product_id}` | Katalog |
| 7 | PATCH | `/api/v1/products/{product_id}` | Katalog |
| 8 | PATCH | `/api/v1/products/{product_id}/stock` | Katalog |
| 9 | GET | `/api/v1/customers/{customer_id}/cart` | Sipariş |
| 10 | POST | `/api/v1/customers/{customer_id}/cart/items` | Sipariş |
| 11 | PATCH | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | Sipariş |
| 12 | DELETE | `/api/v1/customers/{customer_id}/cart/items/{product_id}` | Sipariş |
| 13 | POST | `/api/v1/customers/{customer_id}/orders` | Sipariş |
| 14 | GET | `/api/v1/customers/{customer_id}/orders` | Sipariş |
| 15 | GET | `/api/v1/orders/{order_id}` | Sipariş |
| 16 | POST | `/api/v1/orders/{order_id}/cancel` | Sipariş |
| 17 | PATCH | `/api/v1/orders/{order_id}/status` | Sipariş |
| 18 | GET | `/api/v1/customers/{customer_id}/notifications` | Bildirimler (+ müşteri kontrolü) |
| 19 | GET | `/health` | Geçit |

Bu, Aşama 1–5 ile tam olarak aynı 18 iş işlemi artı sağlıktır. Geçitteki `OPENAPI` tek genel sözleşmedir.

### İç yüzey (geçit tarafından duyurulmaz)

| Yöntem | Yol | Servis | Çağıran |
|---|---|---|---|
| POST | `/internal/products/{product_id}/reserve` | Katalog | Sipariş ödeme akışı |
| POST | `/internal/products/{product_id}/release` | Katalog | Sipariş reddi, hata, iptal |
| POST | `/internal/payments/charge` | Ödemeler | Sipariş ödeme akışı |
| GET | `/internal/payments/orders/{order_id}` | Ödemeler | Sipariş okumaları |
| POST | `/internal/payments/orders/{order_id}/refund` | Ödemeler | Sipariş iptali |
| POST | `/internal/notifications/order-placed` | Bildirimler | Sipariş commit sonrası |
| POST | `/internal/notifications/order-cancelled` | Bildirimler | Sipariş commit sonrası |

Bunlar localhost üzerinde kimlik doğrulamasızdır. Geçidin OpenAPI belgesinde yokturlar ve geçit üzerinden
erişilemezler.

### Örnek akış (bash / curl)

```bash
BASE=http://127.0.0.1:8000

# 1. Bir müşteri oluştur
curl -s -X POST $BASE/api/v1/customers \
  -H 'Content-Type: application/json' \
  -d '{"name":"Ada Lovelace","email":"ada@example.com","phone":"+90 555 000 0000"}'

# 2. Bir ürün oluştur
curl -s -X POST $BASE/api/v1/products \
  -H 'Content-Type: application/json' \
  -d '{"name":"Mechanical Keyboard","description":"Clicky","price":"129.90","stock_quantity":10}'

# 3. (Tembel oluşturulan) sepeti oku
curl -s $BASE/api/v1/customers/1/cart

# 4. İki adet ekle
curl -s -X POST $BASE/api/v1/customers/1/cart/items \
  -H 'Content-Type: application/json' \
  -d '{"product_id":1,"quantity":2}'

# 5. Ödeme akışı (onaylanan kart)
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H 'Content-Type: application/json' \
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'

# 6. Simüle e-postayı oku
curl -s $BASE/api/v1/customers/1/notifications

# 7. İptal et ve iadeyi gözle
curl -s -X POST $BASE/api/v1/orders/1/cancel

# 8. Reddedilen bir kartı dene
curl -s -X POST $BASE/api/v1/customers/1/orders \
  -H 'Content-Type: application/json' \
  -d '{"payment":{"card_number":"4000000000000002","card_holder":"Ada Lovelace"}}'
```

### Filtre parametreleri

| Uç nokta | Parametreler |
|---|---|
| `GET /api/v1/products` | `limit` (1–100, varsayılan 20), `offset` (≥0), `search` (1–100 karakter), `is_active` |
| `GET /api/v1/customers/{id}/orders` | `limit`, `offset`, `status` |
| `GET /api/v1/customers/{id}/notifications` | `limit`, `offset` |

Geçit yalnızca istemcinin gerçekten sağladığı parametreleri iletir. Üst akışa `search=null` göndermek, onu
atlamaktan farklı bir istek olurdu.

### Eksik tek uç nokta bilinçlidir

Genel yüzeyde `GET /api/v1/payments/{order_id}` yoktur. Aşama 5'te de yoktu ve eklemek dondurulmuş
sözleşmeyi aşardı. Ödeme durumu sipariş yanıtından ve ödemeler servisinin iç API'sinden görülebilir.

### Geçidin OpenAPI belgesi

`GET http://127.0.0.1:8000/openapi.json` tam olarak 19 işlem listeler. Docstring'ler ve yanıt modelleri
bilinçli olarak yüzeyseldir (`dict`), çünkü doğruluk kaynağı sahip servistir. Geçit *yönlendirmeyi ve durum
kodlarını* belgeler, her alan nesnesinin her alanını değil.

---

## 14. Örnek Yanıtlar

### `201 Created` — müşteri

```json
{
  "id": 1,
  "name": "Ada Lovelace",
  "email": "ada@example.com",
  "phone": "+90 555 000 0000",
  "created_at": "2026-01-15T12:00:00+00:00",
  "updated_at": "2026-01-15T12:00:00+00:00"
}
```

### `201 Created` — ürün

```json
{
  "id": 1,
  "name": "Mechanical Keyboard",
  "description": "Clicky",
  "price": "129.90",
  "stock_quantity": 10,
  "is_active": true,
  "created_at": "2026-01-15T12:00:00+00:00",
  "updated_at": "2026-01-15T12:00:00+00:00"
}
```

### `200 OK` — boş sepet

```json
{
  "id": 1,
  "customer_id": 1,
  "items": [],
  "total": "0.00",
  "created_at": "2026-01-15T12:00:00+00:00",
  "updated_at": "2026-01-15T12:00:00+00:00"
}
```

### `200 OK` — tek satırlı sepet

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
  "created_at": "2026-01-15T12:00:00+00:00",
  "updated_at": "2026-01-15T12:00:00+00:00"
}
```

### `201 Created` — onaylanmış sipariş

Ödeme nesnesi ödemeler servisinden birleştirildi ve sipariş veritabanında saklanmaz.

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
    "provider_reference": "SIM-6FB4EDC751AA",
    "failure_reason": null,
    "amount": "259.80",
    "created_at": "2026-01-15T12:00:00+00:00"
  },
  "created_at": "2026-01-15T12:00:00+00:00",
  "updated_at": "2026-01-15T12:00:00+00:00",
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
    "provider_reference": "SIM-6FB4EDC751AA",
    "failure_reason": null,
    "amount": "259.80",
    "created_at": "2026-01-15T12:00:00+00:00"
  },
  "created_at": "2026-01-15T12:00:00+00:00",
  "updated_at": "2026-01-15T12:05:00+00:00",
  "cancelled_at": "2026-01-15T12:05:00+00:00"
}
```

### `402 Payment Required` — reddedilen ödeme

Sipariş `PAYMENT_FAILED` olarak commit edildi; kimliği destek için tutamaçtır.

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
    "message": "Not enough stock for 'Mechanical Keyboard' anymore",
    "details": {
      "reason": "insufficient_stock",
      "product_id": 1,
      "requested": 2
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

### `404 Not Found` — eksik müşteri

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

### `200 OK` — simüle bildirimler

```json
{
  "items": [
    {
      "id": 2,
      "order_id": 1,
      "customer_id": 1,
      "type": "ORDER_CANCELLED",
      "channel": "email",
      "recipient": "ada@example.com",
      "subject": "Your order #1 has been cancelled",
      "body": "Hello Ada Lovelace,\n\nYour order #1 has been cancelled.\nRefunded amount: 259.80\n\nThis is a simulated email from the microservices lab.",
      "status": "SENT",
      "created_at": "2026-01-15T12:05:00+00:00"
    },
    {
      "id": 1,
      "order_id": 1,
      "customer_id": 1,
      "type": "ORDER_CREATED",
      "channel": "email",
      "recipient": "ada@example.com",
      "subject": "Your order #1 is confirmed",
      "body": "Hello Ada Lovelace,\n\nYour order #1 has been confirmed.\nTotal charged: 259.80\n\nThis is a simulated email from the microservices lab.",
      "status": "SENT",
      "created_at": "2026-01-15T12:00:00+00:00"
    }
  ],
  "total": 2,
  "limit": 20,
  "offset": 0
}
```

Bildirimler en yeniden eskiye döner. İptal mesajı onaydan önce görünür, çünkü daha sonra yazılmıştır.

### `502 Bad Gateway` — bir komşuya ulaşılamıyor

```json
{
  "error": {
    "code": "upstream_unavailable",
    "message": "The catalog service could not be reached",
    "details": {
      "service": "catalog"
    }
  }
}
```

İleti ve ayrıntılar katmana göre değişir. Sipariş
`"The catalog service is unavailable: connection failed"` bildirir; geçit siparişe yapılan bir bağlantı
hatasını `"The ordering service could not be reached"` olarak sarar. İkisi de aynı zarfı ve aynı kodu
kullanır.

### `200 OK` — sağlık

Katalog, müşteriler, sipariş, ödemeler ve bildirimler:

```json
{
  "status": "ok",
  "database": "ok",
  "service": "catalog",
  "environment": "development"
}
```

Geçit:

```json
{"status": "ok", "service": "gateway"}
```

### `422 Unprocessable Entity` — kenarda doğrulama

Bu yanıt hiçbir servise ulaşmaz; geçit onu önce reddeder.

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": {
      "errors": [
        {
          "loc": ["body", "email"],
          "msg": "value is not a valid email address",
          "type": "value_error"
        }
      ]
    }
  }
}
```

---

## 15. Hata Yönetimi

### Tek zarf, beş servis, tek geçit

Her servis aynı hata sınıflarını ve aynı işleyicileri tanımlar, paket başına kopyalanmış olarak. Bir
istemci hatayı hangi servisin yazdığını anlayamaz, çünkü servise özgü bir şekil asla görmez:

```json
{
  "error": {
    "code": "conflict",
    "message": "Not enough stock for 'Mechanical Keyboard' anymore",
    "details": {
      "reason": "insufficient_stock",
      "product_id": 1,
      "requested": 2
    }
  }
}
```

Geçidin iki işi vardır. Bir servisin zarfını **olduğu gibi** iletir ve yalnızca hiçbir servis zarf üretmediğinde
(kenarda geçersiz istek veya erişilemeyen komşu) kendi zarfını yazar.

```python
def forward(response: UpstreamResponse) -> JSONResponse:
    """Return exactly what the owning service answered."""
    if response.body is None:
        return error_response(502, "invalid_upstream_response", ...)
    return JSONResponse(status_code=response.status_code, content=response.body)
```

### Eşleme tablosu

| Yükselten | Hata | HTTP | `code` |
|---|---|---|---|
| Herhangi bir servis | `NotFoundError` | `404` | `not_found` |
| Herhangi bir servis | `BusinessRuleViolation` | `409` | `conflict` |
| Herhangi bir servis | `ConflictError` | `409` | `conflict` |
| Herhangi bir servis | `ValidationError` | `422` | `validation_error` |
| Herhangi bir servis | `RequestValidationError` | `422` | `validation_error` |
| Herhangi bir servis | `IntegrityError` | `409` | `conflict` |
| Sipariş | reddedilen ödeme | `402` | `payment_declined` |
| Sipariş adaptörü | komşu `404` | `404` | `not_found` |
| Sipariş adaptörü | komşu `4xx/5xx` veya taşıma hatası | `502` | `upstream_unavailable` |
| Geçit | komşuya ulaşılamıyor | `502` | `upstream_unavailable` |
| Geçit | JSON olmayan üst akış gövdesi | `502` | `invalid_upstream_response` |
| Geçit | istek doğrulaması | `422` | `validation_error` |

Aynı tablonun ilk beş satırı Aşama 1–5'te de vardır. Son dört satır yalnızca bir isteğin artık bir süreç
sınırını aşmasından dolayı vardır.

### Ret bir değerdir, istisna değil

Ödemeler servisi reddedilen kart için `status=FAILED` ile `200` döndürür. Ret, taşıma hatası değil bir iş
sonucudur ve sipariş işlemi `PAYMENT_FAILED` siparişini commit etmelidir:

```python
if payment.status != PaymentStatus.SUCCESS:
    self._release_reserved(reserved)
    order.mark_payment_failed(now)
    self.orders.save(order)
    return CheckoutResult(order=..., declined=True, reason=...)
```

Ödeme akışı istisna yükseltseydi oturum bağımlılığı geri alırdı ve denetim izi kaybolurdu. `declined=True`
değerini `402`'ye çeviren servis değil yönlendiricidir:

```python
result = service.checkout(customer_id, card_number=..., card_holder=...)
if result.declined:
    raise PaymentDeclined(order_id=result.order.id, reason=result.reason or "declined")
```

### İki farklı hata sınırı

| Sınır | Sahibi | Geri alma mümkün mü? |
|---|---|---|
| Yerel veritabanı işlemi | İsteği işleyen servisin oturum bağımlılığı | Evet |
| Zaten commit edilmiş uzak yazma | Komşu servis | Hayır; telafi gerekir |

Commit edilmiş herhangi bir uzak yazmadan **önce** yükseltilen bir `404`, `409` veya `422` temizdir: yerel
işlem geri alınır ve telafi gerekmez. Katalog bir rezervasyonu veya ödemeler bir çekimi commit ettikten
sonra istek yalnızca telafi edebilir ve telafi en iyi çabadır.

### Telafi boşluğu, kodda

```python
for item in order.items:
    self.remotes.catalog.release(item.product_id, item.quantity)
```

Dört bırakmanın üçüncüsü istisna yükseltirse döngü durur, istek `502` döner ve iade zaten gerçekleşmişken
yerel sipariş `CONFIRMED` kalır. Yeniden deneme, saga günlüğü ve uzlaştırma işi yoktur. Üretim sistemi
telafi niyetini denemeden önce kalıcılaştırırdı.

Aynı dürüstlük, telafinin hataları bilinçli olarak yuttuğu ret yolunda da görünür; böylece bir hata kalan
bırakmaları engellemez:

```python
except Exception:  # compensation must keep going
    logger.exception(
        "Failed to release stock for product %s; manual repair needed",
        line.product_id,
    )
```

### Sahipsiz çekim

Hata tablosundaki en önemli satır:

```text
ordering:   INSERT order (PENDING)          uncommitted
catalog:    reserve                          committed
payments:   charge                           committed
ordering:   COMMIT                           fails
```

Müşteri çekilir, stok azalır ve sipariş oluşmaz. Hiçbir servis bunu tek başına tespit edemez: sipariş geri
alınmıştır, ödemeler geçerli bir `SUCCESS` satırı görür, katalog geçerli bir rezervasyon görür.

Laboratuvar bunu gizlemez. Günlüğe yazar, `500` döndürür ve README bunu adlandırır. Gerçek bir çözüm
şunlardan birini gerektirir:

- commit edilmiş her adım için telafi eylemi olan bir saga günlüğü;
- outbox artı bir uzlaştırma işçisi;
- yeniden denemenin aynı mantıksal ödeme akışını bitirebilmesi için bir idempotency anahtarı.

Aşama 8 bunları kapsar. Aşama 6 neden var olduklarını gösterir.

### Kenarda doğrulama

Geçit, ağ çağrısı yapmadan önce gövdeyi doğrular, böylece hatalı biçimli bir istek sıfır atlama maliyetinde
olur. Sahip servis aynı gövdeyi tekrar doğrular, çünkü geçit bir kolaylıktır, otorite değil: küme içindeki
ikinci bir çağıran servise doğrudan ulaşabilir.

```python
# gateway: only the fields the client sent are forwarded
def body(payload: BaseModel) -> dict[str, Any]:
    return payload.model_dump(mode="json", exclude_unset=True)
```

`exclude_unset` kozmetik değildir. `{"phone": "555"}` içeren bir PATCH, `{"phone": "555", "name": null,
"email": null}` olmamalıdır; servisler "yok" ile "açıkça null" arasını ayırt etmek için
`model_fields_set` kullanır.

### Geçidin yutmaması gerekenler

| Durum | Geçit davranışı | Neden |
|---|---|---|
| Üst akış `404` | `404` + üst akış gövdesini ilet | Kaynak gerçekten yok. |
| Üst akış `409` | `409` + üst akış gövdesini ilet | Bu bir iş yanıtıdır, geçit sorunu değil. |
| Üst akış `500` | `500` + üst akış gövdesini ilet | İstemci yeniden yazılmış bir hata değil, servisin hatasını hak eder. |
| Bağlantı reddedildi | `502 upstream_unavailable` | İletilecek bir yanıt yok. |
| Zaman aşımı | `502 upstream_unavailable` | Aynı: sonuç bilinmiyor. |
| JSON olmayan gövde | `502 invalid_upstream_response` | Bir geçit sözleşme uyduramaz. |

### Testlerin sabitlediği hatalar

| Test | Doğrulama |
|---|---|
| `test_upstream_404_becomes_a_not_found_error` | Bir adaptör `404`'ü üst akış ayrıntılarıyla `NotFoundError`'a eşler. |
| `test_upstream_500_becomes_unavailable_with_the_upstream_message` | `500`, `RemoteUnavailableError` olur ve iletiyi korur. |
| `test_connection_failure_becomes_unavailable` | `httpx.ConnectError`, `RemoteUnavailableError` olur. |
| `test_a_dead_peer_surfaces_as_502_not_a_fake_success` | Uçtan uca: katalog kapalıysa `502` ve sipariş yok. |
| `test_notifications_keep_the_public_404_for_unknown_customer` | Geçidin birleşik okuması genel sözleşmeyi korur. |

### İzleme yerine günlükleme

Korelasyon kimliği yoktur. Her servis kendi satırını günlüğe yazar ve operatör bunları yan yana okur:

```text
ordering   Order 7 confirmed for customer 3 across four services
payments   Charged order 7: 259.80 (SUCCESS)
catalog    Reserved 2 x product 1
gateway    (no log entry: forwarding is silent)
```

Altı süreçli bir laboratuvar için bu iş görür, gerçek bir sistem için görmez. Dağıtık izleme, gözden
kaçırılmış değil, bilinçli olarak yoktur.

---

## 16. Test Stratejisi

### Sorun: dağıtık bir sistemin gözlemlenecek tek bir işlemi yoktur

Bir monolit testi tek bir istekten sonra "veritabanı tam olarak bunu içeriyor" diyebilir. Burada
gözlemlenebilir durum beş veritabanına ve her ödeme akışı için üç sürece yayılmıştır. Bu yüzden paket her
biri diğerinden daha ucuz dört düzey kullanır:

| Düzey | Neyi kanıtlar | Maliyet |
|---|---|---|
| Alan ve değer nesnesi birimleri | Para, geçişler, sepet kuralları | milisaniyeler, G/Ç yok |
| `httpx.MockTransport` ile adaptör birimleri | Kablodaki durum kodları ve yük şekilleri | milisaniyeler, ağ yok |
| Sahte portlarla servis API testleri | Sipariş iş akışı ve telafileri | hızlı, bellek içi SQLite |
| Gerçek adaptörlerle uçtan uca yığın | Altı uygulama, gerçek serileştirme, gerçek hata zarfları | bir süreç, yine de çevrimdışı |

### Sayılar

| Metrik | Değer |
|---|---|
| Test fonksiyonları | 95 |
| Toplanan testler (parametreleştirme dahil) | 111 |
| Test dosyaları (yardımcılar ve yığın dahil) | 18 |
| Test satırları | 2,638 |
| Üretim Python dosyaları | 86 |
| Üretim Python satırları | 6,691 |

Geçit rota tablosu 17 istek şekli üzerinde parametreleştirilmiştir; bu yüzden toplanan sayı fonksiyon
sayısından yüksektir.

### Düzey 1: alan ve adaptör birimleri

`tests/services/test_ordering_units.py` (15 test) sessizce bozulan parçaları kapsar:

- `Money` kuruşla toplar, bir adetle çarpar, negatif veya tam sayı olmayan değerleri reddeder;
- `Order.create` adları, fiyatları ve satır toplamlarını anlık görüntüler;
- geçiş tablosu yalnızca `CONFIRMED → SHIPPED → DELIVERED` izin verir;
- iki kez iptal etmek `already_cancelled` bildirir;
- `Cart` yinelenen ürün kimliklerini birleştirir ve `quantity=0` reddeder;
- her HTTP adaptörü beklenen yöntemi, yolu ve gövdeyi gönderir;
- `404`, `500` ve `ConnectError` doğru uygulama hatasına eşlenir;
- bir `204` bırakma yanıtı gövdesiz kabul edilir.

Adaptörler `httpx.MockTransport` ile test edilir, yani sunucu ve port yoktur:

```python
def _transport(handler) -> httpx.MockTransport:
    return httpx.MockTransport(handler)

port = HttpCatalog("http://service.test", 5, _transport(handler))
```

### Düzey 2: her servisin kendi API'si

Her servis kendi `TestClient`'ı, bellek içi SQLite veritabanı ve dondurulmuş saatle test edilir. Testler
servisin komşuları **olmadan** tam olduğunu doğrular:

| Dosya | Testler | Odak |
|---|---:|---|
| `test_customers_service.py` | 6 | Oluştur, oku, güncelle, yinelenen e-posta, doğrulama, 404. |
| `test_catalog_service.py` | 8 | Oluştur, listele/ara, güncelle, stok, atomik rezervasyon, bırakma, pasif ürün. |
| `test_payments_service.py` | 7 | Onayla, reddet, sipariş başına bir çekim, oku, iade, iki kez iade, başarısız ödemeyi iade. |
| `test_notifications_service.py` | 6 | Sipariş-verildi ve sipariş-iptal yazmaları, yeniden eskiye listeleme, sayfalama, bilinmeyen alıcı kuralları. |
| `test_ordering_service.py` | 22 | Sepet CRUD, ödeme akışı, telafi, iptal, karşılama, uzak hatalar. |
| `test_ordering_units.py` | 15 | Değer nesneleri, alan kuralları, adaptörler. |

`tests/fakes.py` dört giden portun süreç içi uygulamalarını sağlar. Bir sahte çağrıları kaydeder ve
başarısız olması söylenebilir; telafi yolları ağ olmadan böyle çalıştırılır:

```python
context.fakes.catalog.fail_reserve_for.add(2)
response = checkout(client)
assert response.status_code == 409
assert context.fakes.catalog.stock(1) == 10   # first reservation released
assert context.fakes.catalog.stock(2) == 5    # second never happened
```

Aynı sahteler iş akışını her dalı test etmek için yeterince hızlı kılar: boş sepet, eksik müşteri, pasif
ürün, stok yarışı, ret, çekim taşıma hatası, iptal, geçersiz geçiş.

### Düzey 3: geçit

`tests/gateway/test_gateway.py` (13 test) ve `tests/gateway/test_gateway_routes.py` (17 parametreleştirilmiş
durum artı iki test) `(service, method, path, json, params)` kaydeden ve hazır yanıtlar döndüren
`FakeUpstream` kullanır.

Önemli olan rota testidir: **her** genel işlem için hangi servisin onu hangi yolla, gövdeyle ve durum
koduyla aldığını sabitler.

```python
response = getattr(client, method)(url, json=payload)
call = upstream.calls[-1]
assert (call.service, call.method.upper(), call.path) == (service, method.upper(), path)
```

İkinci bir test geçidin OpenAPI belgesini kapsanan küme ile karşılaştırır ve her iki tarafta da **19**
işlem olduğunu doğrular. Kazara fazladan bir uç nokta paketi düşürür; unutulmuş bir test de düşürür.

### Düzey 4: tam yığın, gerçek adaptörler

`tests/stack.py` beş servis uygulamasını ve geçidi tek süreçte kurar, her biri kendi bellek içi SQLite
veritabanıyla. Sonra **üretim** `httpx` adaptörlerini hedef `TestClient`'ı doğrudan çağıran bir taşımayla
bağlar:

```python
class ServiceTransport(httpx.BaseTransport):
    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = self._client.request(
            request.method, request.url.path,
            params=list(request.url.params.multi_items()),
            content=request.content,
            headers={"content-type": ...},
        )
        if self.fail:
            raise httpx.ConnectError("simulated outage", request=request)
        return httpx.Response(response.status_code, headers=..., content=..., request=request)
```

Hiçbir şey sahte değildir: istek modelleri, yanıt modelleri, durum kodları, hata zarfı, para serileştirmesi
ve telafi mantığı gerçek çalışır. Yalnızca soket değiştirilmiştir.

`tests/test_end_to_end.py` (8 test) tüm sistemi geçit üzerinden sürer:

| Test | Kanıtlar |
|---|---|
| `test_full_purchase_flow_crosses_all_five_services` | Müşteri, ürün, sepet, sipariş, stok azalması, ödeme anlık görüntüsü, sepet temizliği, e-posta. |
| `test_declined_payment_compensates_stock_across_services` | `402`, `PAYMENT_FAILED`, stok geri yüklendi, sepet korundu, e-posta yok. |
| `test_cancellation_refunds_and_restocks_through_three_services` | Ödemelerde iade, katalogda bırakma, bildirimlerde iptal mesajı. |
| `test_stock_is_reserved_atomically_under_competition` | Bir kazanan, bir `409`, son stok sıfır. |
| `test_notifications_keep_the_public_404_for_unknown_customer` | Geçidin birleşik okuması sözleşmeyi korur. |
| `test_missing_resources_keep_their_envelopes_end_to_end` | `404` zarfları üç atlamayı atlatır. |
| `test_a_dead_peer_surfaces_as_502_not_a_fake_success` | Ölü katalog `502` ve sipariş yok üretir. |
| `test_health_endpoints_stay_local` | Her servis kendi veritabanını bildirir; geçit yüzeysel kalır. |

Yük kaymasını yakalayan düzey budur: ödemeler yanıtındaki `provider_reference` alanını yeniden adlandırın,
ödeme birim testleri hâlâ geçerken uçtan uca test başarısız olur.

### Düzey 5: mimari koruma

`tests/test_architecture.py` (7 test) yürütülebilir biçimde bir kod incelemesidir:

| Test | Şu durumda başarısız olur |
|---|---|
| `test_services_never_import_another_service_package` | Bir servis kardeş paketi içe aktarır. |
| `test_each_service_owns_its_infrastructure_files` | Bir servis `database.py`, `errors.py` veya `clock.py` dosyasını kaybeder veya paylaşılan bir dizin belirir. |
| `test_services_have_distinct_database_files` | İki servis aynı SQLite dosya adını yapılandırır. |
| `test_ordering_database_has_no_payment_table` | Siparişe gölge bir ödeme tablosu geri döner. |
| `test_gateway_is_database_free` | Geçit SQLAlchemy içe aktarır veya bir veritabanı modülü büyütür. |
| `test_ordering_exposes_only_its_public_surface` | Bir iç rota genel uygulamaya sızar. |
| `test_no_container_or_orchestration_artifacts` | Bir Dockerfile, Compose dosyası veya Kubernetes manifesti belirir. |

Bu testler geçtiğinde sıkıcıdır ve birisi son tarih altında kısa yol aldığında paha biçilmezdir.

### Bilinçli olarak test edilmeyenler

| Test edilmez | Neden |
|---|---|
| Gerçek bir ağ soketi | Uçtan uca yığın yalnızca taşımayı değiştirir; soketi manuel bir duman çalıştırması kapsar. |
| Ödeme akışı ortasında süreç çökmesi | Hata README'de akıl yürütülür; simüle etmek işletim sistemi düzeyinde hata enjeksiyonu gerektirir. |
| Tek SQLite dosyasına eşzamanlı HTTP istekleri | SQLite kilitlemesi ders değildir; atomik güncelleme doğrudan test edilir. |
| Bildirim yeniden denemeleri | Yeniden deneme yoktur. |
| İstemci yeniden denemesiyle yinelenen ödeme akışı | İdempotency anahtarı yoktur. |
| Bir servisin bağımsız dağıtımı | Bir depo operasyonel bağımsızlığı kanıtlayamaz; klasör düzeni kanıttır. |

### Paketi çalıştırma

```bash
cd 06-microservices
python -m venv .venv
source .venv/bin/activate          # Windows: .\\.venv\\Scripts\\activate
pip install -r requirements.txt
pytest -q
```

Beklenen çıktı:

```text
111 passed, 1 warning in ~6s
```

Uyarı, `TestClient` içindeki `httpx` hakkında bir Starlette kullanımdan kaldırma bildirimidir; bu koddan
gelmez.

### Bir hatayı ayıklama

1. Başarısız dosyayı tek başına çalıştırın: `pytest tests/services/test_ordering_service.py -q`.
2. İlk doğrulamayı ve tam yığın izini görmek için `-x -vv` ekleyin.
3. Uçtan uca test başarısız olur ama servis testi geçerse hata iş mantığında değil, bir sınırda bir yük
   şekli veya durum kodundadır.
4. Bir test yalnızca tüm paket çalıştığında başarısız olursa modül içe aktarma sırasından şüphelenin: her
   servis tam bu nedenle kendi farklı paket adını korumalıdır.

---

## 17. Yerelde Nasıl Çalıştırılır?

### Ön koşullar

- Python 3.12 veya daha yeni (laboratuvar 3.14 üzerinde doğrulandı),
- veritabanı sunucusu, aracı veya konteyner çalışma zamanı yok,
- altı boş TCP portu: `8000`–`8005`.

### Kurulum

```bash
cd 06-microservices
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

macOS / Linux:

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

### Her şeyi başlat

```bash
python run_all.py
```

`run_all.py` altı uvicorn süreci başlatır, her biri kendi çalışma diziniyle, böylece paket içe aktarmaları
doğru servise çözülür:

| Süreç | Çalışma dizini | Modül | URL |
|---|---|---|---|
| müşteriler | `services/customers` | `customer_service.main:app` | http://127.0.0.1:8001 |
| katalog | `services/catalog` | `catalog_service.main:app` | http://127.0.0.1:8002 |
| sipariş | `services/ordering` | `ordering_service.main:app` | http://127.0.0.1:8003 |
| ödemeler | `services/payments` | `payment_service.main:app` | http://127.0.0.1:8004 |
| bildirimler | `services/notifications` | `notification_service.main:app` | http://127.0.0.1:8005 |
| geçit | `gateway` | `gateway.main:app` | http://127.0.0.1:8000 |

Ctrl+C her çocuğu sonlandırır. Bir çocuk kendi kendine çıkarsa `run_all.py` adı bildirir ve o da çıkar.

İstemcinin yapacağı her şey için **geçidi** kullanın. Diğer portlar hata ayıklama ve tek bir servisin
OpenAPI belgesini incelemek için vardır.

### İlk çalıştırma veritabanlarını oluşturur

Başlangıçta her servis kendi dosyasına karşı `create_all()` çağırır:

```text
06-microservices/data/customers.db
06-microservices/data/catalog.db
06-microservices/data/ordering.db
06-microservices/data/payments.db
06-microservices/data/notifications.db
```

Dizin otomatik oluşturulur. Sıfırdan başlamak için beş dosyayı silin; göç adımı yoktur.

### Tek bir servisi yalnız başına çalıştır

```bash
cd services/payments
python -m uvicorn payment_service.main:app --port 8004 --reload
```

Hiçbir komşu olmadan başlar ve `/health` sunar. İç uç noktaları da çalışır. İşe yarar iş yapmak için
komşulara ihtiyaç duyan tek servis sipariştir.

### İlk beş dakikanız

```bash
# 1. Geçit üzerinden sağlık
curl -s http://127.0.0.1:8000/health

# 2. Bir müşteri oluştur
curl -s -X POST http://127.0.0.1:8000/api/v1/customers \
  -H 'Content-Type: application/json' \
  -d '{"name":"Ada Lovelace","email":"ada@example.com"}'

# 3. Bir ürün oluştur
curl -s -X POST http://127.0.0.1:8000/api/v1/products \
  -H 'Content-Type: application/json' \
  -d '{"name":"Mechanical Keyboard","price":"129.90","stock_quantity":10}'

# 4. Sepete iki adet koy
curl -s -X POST http://127.0.0.1:8000/api/v1/customers/1/cart/items \
  -H 'Content-Type: application/json' \
  -d '{"product_id":1,"quantity":2}'

# 5. Ödeme akışı
curl -s -X POST http://127.0.0.1:8000/api/v1/customers/1/orders \
  -H 'Content-Type: application/json' \
  -d '{"payment":{"card_number":"4242424242424242","card_holder":"Ada Lovelace"}}'
```

Sonra ayrımı doğrulayın:

```bash
# stok katalog servisine ait: 8 kalır
curl -s http://127.0.0.1:8002/api/v1/products/1

# çekim ödemeler servisine ait
curl -s http://127.0.0.1:8004/internal/payments/orders/1

# mesaj bildirimler servisine ait
curl -s http://127.0.0.1:8005/api/v1/customers/1/notifications
```

Ödeme ve bildirim servislerini doğrudan okumak, geçidin paylaşılan bir veritabanını gizlemediğini görmenin
en hızlı yoludur.

### PowerShell karşılıkları

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/customers `
  -ContentType 'application/json' `
  -Body '{"name":"Ada Lovelace","email":"ada@example.com"}'
```

### Yapılandırma

Her ayarın çalışan bir varsayılanı vardır. Onları ortam değişkenleriyle geçersiz kılın:

| Değişken | Kullanan | Varsayılan |
|---|---|---|
| `DATABASE_URL` | Her servis | `sqlite:///.../data/<servis>.db` |
| `CUSTOMERS_URL` | Sipariş | `http://127.0.0.1:8001` |
| `CATALOG_URL` | Sipariş | `http://127.0.0.1:8002` |
| `PAYMENTS_URL` | Sipariş | `http://127.0.0.1:8004` |
| `NOTIFICATIONS_URL` | Sipariş | `http://127.0.0.1:8005` |
| `REMOTE_TIMEOUT_SECONDS` | Sipariş | `5` |
| `CUSTOMERS_SERVICE_URL` | Geçit | `http://127.0.0.1:8001` |
| `CATALOG_SERVICE_URL` | Geçit | `http://127.0.0.1:8002` |
| `ORDERING_SERVICE_URL` | Geçit | `http://127.0.0.1:8003` |
| `NOTIFICATIONS_SERVICE_URL` | Geçit | `http://127.0.0.1:8005` |
| `GATEWAY_TIMEOUT_SECONDS` | Geçit | `5` |

Bir `.env` dosyası her sürecin çalışma dizininden okunur. `run_all.py` her servise kendi dizinini verdiği
için tek bir kök `.env` **paylaşılmaz**; ya değişkenleri başlatmadan önce kabukta dışa aktarın ya da ilgili
dosyayı `services/<ad>/.env` içine koyun.

### İki terminal deneyi

Terminal A:

```bash
cd 06-microservices
python run_all.py
```

Terminal B:

```bash
# Bir komşuyu boz.
# Katalog sürecini durdurun (ayrı bir çalıştırmada Ctrl+C) veya siparişi yanlış porta yönlendirin:
CUSTOMERS_URL=http://127.0.0.1:8001 CATALOG_URL=http://127.0.0.1:9999 \
  python -m uvicorn ordering_service.main:app --port 8003
```

Sonra gözlemleyin:

```text
GET  /api/v1/products/1          -> 502 upstream_unavailable   (gateway -> catalog)
GET  /api/v1/customers/1         -> 200                          (customers is healthy)
POST /api/v1/customers/1/orders  -> 502                          (ordering needs catalog)
```

Bu, konteyner orkestratörü olmadan görülebilen hata yalıtımıdır.

### Bir portu değiştirme

En fazla üç yerde değiştirin: süreç komutu, sipariş URL değişkeni ve geçit URL değişkeni. İş kodunda
hiçbir şey sabit değildir, ki dağıtım olarak yapılandırmanın amacı budur.

### Testleri çalıştırma

```bash
cd 06-microservices
pytest -q
```

`pytest.ini` her servis dizinini `pythonpath`'e koyar, böylece tek komut altı paketi görür.

### Sorun giderme

| Belirti | Olası neden | Çözüm |
|---|---|---|
| `ModuleNotFoundError: customer_service` | Uvicorn'u yanlış dizinden başlattınız. | Önce `cd services/customers`, ya da `run_all.py` kullanın. |
| `address already in use` | Önceki bir süreç hâlâ çalışıyor. | Durdurun veya portu ve URL'leri değiştirin. |
| Her ürün rotasında `502` | Katalog çalışmıyor. | Başlatın; `:8002/health` kontrol edin. |
| Yalnızca ödeme akışında `502` | Ödemeler veya katalog kapalı. | İki sağlık ucunu da kontrol edin. |
| Ödeme akışı `201` ama e-posta yok | Bildirimler kapalı; kanca hatayı günlüğe yazar. | Beklenen: e-posta en iyi çabadır. |
| Stok azaldı ama sipariş yok | Süreç rezervasyon ile commit arasında öldü. | Manuel onarım; README bunu saga boşluğu olarak adlandırır. |
| `sqlite3.OperationalError: database is locked` | SQLite altında aynı dosyaya iki yazıcı. | Laboratuvarda beklenmez; servis başına bir süreç kullanın. |
| Konsolda Türkçe karakterler bozuk | PowerShell kod sayfası. | Dosyalar UTF-8'dir; `chcp 65001` kullanın veya belgeleri bir düzenleyicide okuyun. |

### Bu kurulumun bilinçli olarak vermediği şeyler

- süpervizör, yeniden başlatma politikası, günlük toplama yok;
- hazır olma sıralaması yok: başlangıç sırası bir kolaylık, garanti değil;
- TLS, kimlik doğrulama, ağ sınırı yok;
- metrik, iz, korelasyon kimliği yok.

Bunlar üretim kaygılarıdır. Bu aşama mimari sınırı yalıtır; altı süreçli bir laboratuvarın işletilen bir
platform olduğunu iddia etmez.

---

## 18. Sık Yapılan Hatalar

### 1. Tek bir veritabanını paylaşırken mikroservis demek

```python
# Yanlış: beş servis, bir dosya, görünmez bağlılık
DATABASE_URL = "sqlite:///data/ecommerce.db"
```

İki servis aynı tabloları okuduğu anda sınır yalnızca belgedir. HTTP sözleşmesinin var olmasını zorlayan
şey ayrı veritabanlarıdır.

### 2. Servisler arasında bir Python paketi paylaşmak

```python
# Yanlış: paylaşılan bir "common" paketi kilitli dağıtımdır
from common.models import OrderModel
```

Her servis aynı koda karşı derlenir, yani her değişiklik koordine edilir. Buradaki yineleme bu bağlılıktan
daha ucuzdur. Mimari testi tam bu nedenle servisler arası içe aktarmalarda başarısız olur.

### 3. Geçidin iş kuralları tutmasına izin vermek

Geçit toplamları hesaplar, stoğu doğrular veya sipariş yazarsa ikinci bir doğruluk kaynağı olur ve ayrım
ağ atlamaları olan bir monolite çöker. Şekli doğrula, yönlendir, ilet. Başka hiçbir şey.

### 4. Bildirimi ödeme akışı işleminin içine koymak

```python
# Yanlış: e-posta geri alınabilecek bir siparişi anlatır
session.add(order)
notify_customer(order)
session.commit()
```

Bildirim commit edilmiş bir olgunun yan etkisidir. Ya commit'ten sonra çalıştırın (bu aşama) ya da bir
outbox'tan yayınlayın (Aşama 8).

### 5. Commit sonrası kancayı güvenilir saymak

`AfterCommit` bellekte bir hazırlama listesidir. Süreç commit ile kanca arasında ölürse mesaj sonsuza dek
kaybolur. Bu tam olarak outbox deseninin kaldırdığı boşluktur. Bunu "garantili teslim" olarak
tanımlamayın.

### 6. Başarılı bir çekimin başarılı bir sipariş anlamına geldiğini varsaymak

Yerel commit hâlâ başarısız olabilir. Bir saga günlüğü veya idempotent bir yeniden deneme olmadan,
siparişsiz bir çekim gerçek bir durumdur. "Ödeme başarılı, o hâlde sipariş var" diyen her kod yanlıştır.

### 7. Kenarda idempotent olmayan istekleri yeniden denemek

`POST /orders` isteğinin istemci yeniden denemesi ikinci bir sipariş ve ikinci bir çekim yaratır.
Laboratuvardaki tek idempotency, ödemelerin `order_id` korumasıdır ve o anahtar her ödeme akışı denemesi
için sunucu tarafından üretilir.

### 8. Ödeme durumunu sipariş veritabanında saklamak

Bir kopya kullanışlı görünür ve iki taraf ilk kez anlaşmazlığa düştüğünde yanlış olur. Sipariş servisi
ödemeyi ister ve bir anlık görüntü ekler; satıra sahip değildir.

### 9. Servisler arasında SQL ile birleştirme yapmak

Burada imkânsızdır ve özellik budur. Kendinizi bir tabloyu dışa aktarırken veya paylaşılan bir salt okunur
veritabanı kurarken bulursanız, monoliti daha kötü gecikmeyle yeniden inşa ediyorsunuz demektir.

### 10. Sipariş satırlarının anlık görüntü olması gerektiğini unutmak

Katalog bir ürünü yeniden adlandırabilir veya fiyatını değiştirebilir. Sipariş yalnızca `product_id`
saklarsa geçmiş bozulur. Adı ve birim fiyatı ödeme akışında dondurun.

### 11. Ön kontrolü yapıp onu garanti sanmak

```python
if product.stock_quantity >= quantity:      # dostça, otoriter değil
    reserve(product_id, quantity)           # otoriter
```

Okuma ile rezervasyon arasında başka bir alışverişçi kazanabilir. Fazla satışı yalnızca koşullu güncelleme
önler.

### 12. Stoğu iki kez bırakmak

Başarısız bir rezervasyon bırakılmamalıdır. Ödeme akışında telafi yalnızca gerçekten rezerve edilmiş
satırları bırakır, `reserved` içinde izlenir. Başarısız satırı bırakmak stoğu şişirir.

### 13. Sipariş durumunu kontrol etmeden iade etmek

İadeler ve bırakmalar geri alınamaz. Önce `CANCELLED` geçişini doğrulayın, sonra iade edin, sonra bırakın.
Laboratuvar koşullu bir güncelleme yapar, böylece eşzamanlı bir iptal iki kez iade edemez.

### 14. HTTP durum kodlarını iş sonuçları için tutarsız kullanmak

Bir ret ödemelerden `200`, genel kenarda `402`'dir. Ödemeler servisi `402` döndürseydi sipariş servisi bir
reddi taşıma hatasından ayıramazdı ve denetim satırı kaybolurdu.

### 15. Geçit zaman aşımının bilinmeyen bir sonuç olduğunu unutmak

`502` "hiçbir şey olmadı" demek değildir. "Ne olduğunu bilmiyorum" demektir. Bir çağıran onu belirsiz
olarak ele almalıdır ve idempotency anahtarı olmadan otomatik yeniden deneme güvenli değildir.

### 16. İç uç noktaların genel kalmasına izin vermek

Laboratuvar her şeyi localhost üzerinde çalıştırır ve `/internal/...` uç noktalarını kimlik doğrulamasız
bırakır. Bunu gerçek bir dağıtıma kopyalamak, stok ve çekim işlemlerini porta erişebilen herkese açar.
Özel ağ ve servis kimliği üretimde isteğe bağlı değildir.

### 17. Zaman aşımı olmadan yeniden deneme eklemek

Zaman aşımı olmayan bir yeniden deneme en kötü durum gecikmesini çarpar ve bir kesintiyi kaskadlayabilir.
Gerçek dayanıklılık zaman aşımları, geri çekilmeli sınırlı yeniden denemeler ve bir devre kesici demektir.
Hiçbiri burada yoktur.

### 18. `/health`'i geçitte toplamak

Bir komşu kapalı diye `/health` başarısız olursa platform geçidi ve sağlıklı rotaları da kaldırır. Geçidin
canlılığı ile her bağımlılığın hazır olması farklı sorulardır.

### 19. Hata zarfını her serviste "yaratıcı biçimde" yinelemek

Beş biraz farklı hata şekli geçidin iletmesini istemciye görünür kılar. Aynı zarfı kopyalamak amaçtır:
genel sözleşme hangi servisin yanıt verdiğine bağlı olmamalıdır.

### 20. Senkron zinciri gereğinden uzun yapmak

Eklenen her atlama kullanılabilirliği ve gecikmeyi çarpar. Ödeme akışı zaten dört komşuyu çağırır.
Katalogdan siparişe veya bildirimlerden müşterilere senkron bir çağrı bir tasarım kokusudur: bağımlılıklar
tek yöne gitmeli ve okumalar gelişigüzel zincirlenmemelidir.

### 21. Teknik katmana göre ayırmak

"controllers", "services", "repositories" adlı beş servis bir hafta içinde bir veritabanı paylaşırdı. Ayrım
bir sahiplik sınırını izlemelidir: müşteriler, katalog, sipariş, ödemeler, bildirimler.

### 22. Hiçbir şeyi sürümlememek

Ödemelerde bir alan adı değişikliği siparişi bozar. Her servisin bir OpenAPI belgesi vardır, ama
laboratuvarda sürüm anlaşması yoktur. Ayrı depolarda bu gerçek bir sözleşme problemi olur; laboratuvar
bunun ilk yarısını gösterir.

### 23. Yalnızca her servisi izolasyonda test etmek

Her servis yeşilken kompozisyon bozuk olabilir. Uçtan uca yığın, yük kayması birim testlerine görünmez
olduğu için vardır.

### 24. Başarısız siparişi silmek

`PAYMENT_FAILED` denetim verisidir ve destek için bir tutamaçtır. Geri alma zaten bir iş sonucuna
ulaşmamış siparişleri kaldırır; reddedilen bir deneme bir iş sonucudur ve tutulmalıdır.

### 25. SQLite'ın burada üretim seçimi olduğunu varsaymak

SQLite sahipliği ucuza kanıtlar. Tek yazıcısı, ağ protokolü ve operasyonel araçları yoktur. SQLAlchemy kodu
PostgreSQL'e taşınabilir, ama dağıtım göçler ve bağlantı yönetimi gerektirirdi.

### 26. Koruma testlerini bir kod inceleme kontrol listesiyle değiştirmek

Sınırlar sessizce aşınır. Servisler arası bir içe aktarmada başarısız olan bir test saniyeler sürer; onu
kaçıran bir inceleme bir yeniden yazma maliyetindedir.

### 27. Orkestrasyona saga demek

Bir saga'nın dayanıklı günlüğü, tanımlı telafileri ve bir kurtarma mekanizması vardır. Bu aşama bir
saga'nın **şekline** sahiptir ve dayanıklılığının hiçbirine sahip değildir. Dürüst adlandırma önemlidir,
çünkü fark tam olarak Aşama 8'in eklediğidir.

---

## 19. Avantajlar

### Gerçek anlamda bağımsız dağıtılabilirlik

Her servis kendi paketi, yapılandırması, hata işleyicileri ve veritabanıyla tam bir uygulamadır.
`services/payments/` kendi deposuna taşınıp `uvicorn payment_service.main:app` ile başlatılabilir. Hiçbir
derleme adımı kardeşe uzanmaz ve hiçbir içe aktarma sınırı aşmaz.

Modüler monolit ile mikroservis arasındaki fark budur: modül sınırı bir kod inceleme kuralıdır; servis
sınırı bir süreç, bir port ve bir veritabanı dosyasıdır.

### Bağımsız veri sahipliği

Beş SQLite dosyası kazara birleştirme, paylaşılan göç veya "sadece bu seferlik" bir okuma olmadığı anlamına
gelir. Sınır dosya sistemi tarafından uygulanır, gelenek tarafından değil. Başka bir servisin verisine
ihtiyaç duyan bir servis onun API'sini çağırmalıdır, bu da bağımlılığı görünür ve test edilebilir kılar.

### Hata yalıtımı

Ölü bir katalog, ürün rotalarında ve ödeme akışında `502` üretirken müşteri okumaları, sipariş okumaları ve
bildirim okumaları çalışmaya devam eder. Bir monolitte tek bir sızıntı veya işlenmemiş istisna her şeyi
düşürebilir; burada hata kısmidir ve gözlemlenebilirdir.

```text
catalog down  ->  product routes 502, checkout 502, everything else 200
payments down ->  checkout 502, order detail 502 (payment read), customers/catalog 200
notifications down -> 201 checkout, order valid, e-mail missing
```

### Bağımsız ölçekleme profilleri

Ürün okumaları ve sipariş yazmaları farklı yük şekillerine sahiptir. Ayrım, üç katalog örneği ve bir sipariş
örneği çalıştırmayı mümkün kılar. Laboratuvar bir yük dengeleyici eklemez, ama yapısal engeli kaldırır.

### Küçük, anlaşılır kod tabanları

Ödemeler servisi şemalar, modeller ve testlere komşu kod dahil yaklaşık 740 satırdır. Bir geliştirici sepet
veya bildirim okumadan tüm çekim modelini anlayabilir. Yerel akıl yürütme, büyük bir monolitte elde etmesi
zor, gerçek bir kazançtır.

### Portlar üzerinden değiştirilebilir iç yapı

Sipariş servisi somut HTTP sınıflarına değil, dört protokole (`CustomersPort`, `CatalogPort`,
`PaymentsPort`, `NotificationsPort`) bağlıdır. Bir HTTP adaptörünü gRPC adaptörüyle veya testlerde bir
sahteyle değiştirmek uygulama servisine dokunmaz.

### Sabit genel sözleşme

Geçit, Aşama 1–5'in tam 19 işlemini korur. İstemciler arka ucun bölündüğünü öğrenmez. Mimari değişikliği
yayınlanabilir kılan bu istikrardır.

### Daha iyi organizasyonel hizalama

Bir ekip müşterileri uçtan uca sahiplenebilir: şema, API, dağıtım, nöbet. Mikroservisleri benimseyen
kuruluşların gerçek nedeni budur ve laboratuvarın klasör düzeni bunu yansıtır.

### Açık hata semantiği

Her uzak çağrı başarısız olabildiği için kod bir hatanın ne anlama geldiğine karar vermek zorundadır. Sonuç,
kesin durum kodları döndüren, başarısız siparişleri denetim için tutan ve telafi boşluklarını gizlemek yerine
günlüğe yazan bir sistemdir. Bu netlik, kısmi bir hatanın sıklıkla genel bir `500` olarak yüzeye çıktığı bir
monolitten bir adım ileridir.

### Hiçbir diyagramın değiştiremeyeceği öğrenme değeri

Dağıtık işlem maliyeti kodda görünür: rezervasyon döngüsü, telafi döngüsü, commit sonrası kanca, sahipsiz
çekim. Bir kez okumak, herhangi bir mimari slayttan fazlasını öğretir.

---

## 20. Dezavantajlar

### Dağıtık işlemin atomikliği yoktur

Baskın maliyet budur. Ödeme akışı telafileri olan bir iş akışıdır ve telafiler başarısız olabilir. Üç
durumun otomatik onarımı yoktur:

1. çekim commit edildi, sipariş geri alındı (`sahipsiz çekim`);
2. iade commit edildi, iptal geri alındı (sipariş hâlâ `CONFIRMED`, müşteriye iade yapıldı);
3. rezervasyon commit edildi, sonraki adımlar başarısız oldu ve bırakma başarısız oldu (stok kayboldu).

Bir monolit tek bir `COMMIT`'i olduğu için bu durumlara giremez.

### Gecikme çoğalır

Ödeme akışı en az altı uzak çağrı yapar: müşteri, satır başına bir ürün okuması, satır başına bir
rezervasyon, çekim, sonra commit sonrası e-posta. Sipariş listelemek bir ödeme çağrısı yapar; yirmi sipariş
listelemek yirmi yapar. Bir monolit aynı işlemleri yerel sorgularla sunardı.

### Kullanılabilirlik aşağı doğru çoğalır

Herhangi bir komşu kapalıysa ona bağlı işlem başarısız olur. Her biri %99,9 olan dört bağımlılıkla naif bir
senkron zincir kendi hatalarından önce %99,6'nın altındadır. Laboratuvarda yeniden deneme, devre kesici ve
yedek yol yoktur, bu yüzden zincir her an en zayıf halkası kadar güçlüdür.

### Hata ayıklama daha zordur

Korelasyon kimliği, izleme, altı günlük akışı yok. Bir ödeme akışını yeniden kurmak, sipariş, katalog,
ödemeler ve bildirimler günlüklerini sırayla okumak demektir. Bir monolitte tek bir yığın izi vardır.

### Test daha pahalıdır

Paket iş akışı için sahteler, geçit için sahte bir üst akış, serileştirme için süreç içi bir yığın ve sınırlar
için koruma testleri gerektirir. Bu, 6,691 satır üretim kodu için 2,638 satır test kodudur ve uçtan uca düzey
hâlâ gerçek bir soketi kapsamaz.

### Operasyonel yüzey büyür

Altı süreç, altı sağlık ucu, altı veritabanı, altı bağımlılık kümesi. Birinin onları başlatması, izlemesi,
yeniden başlatması ve yedeklemesi gerekir. Laboratuvar 80 satırlık bir `run_all.py` kullanır; üretim
laboratuvarın bilinçli olarak dışladığı bir orkestratör gerektirir.

### Veri yinelemesi ve kayması

Sipariş satırları ürün adlarını ve fiyatlarını kopyalar; yanıtlar ödeme anlık görüntülerini kopyalar.
Yineleme sahipliğin gerektirdiğidir, ama bir hata kısa süreliğine iki farklı doğruluk üretebilir. Uzlaştırma
süreci yoktur.

### Sözleşme bağlılığı devam eder

Servisler bağımsız dağıtılabilir, ama koordinasyon olmadan bağımsız **değiştirilemez**. Ödemelerde bir alan
adı değişikliği sipariş için kırıcı bir değişikliktir. Bağımsız dağıtılabilirlik bağımsız evrim demek
değildir.

### Tutarlılık bazı yerlerde nihaidir

Bir sipariş yanıtı yanıt anında getirilen bir ödeme anlık görüntüsü içerir. Aynı siparişi okuyan iki istemci,
okumalar arasında bir iade olursa farklı ödeme durumları görebilir. Laboratuvarda okuma modeli, önbellek
geçersizleştirme ve sürümleme yoktur.

### Geçit kritik bir bağımlılık olur

Her genel istek ondan geçer. Laboratuvar onu ince tutar, bu yardımcı olur, ama bir geçit kesintisi tam bir
kesintidir. Bu, monolitin sahip olmadığı yeni bir tek arıza noktasıdır.

### Yapılandırma ve ortam kayması

Altı süreç altı yapılandırma okur. Bir ortamda yanlış `CATALOG_URL` kesintiye benzeyen `502`'ler üretir.
Servis keşfi yoktur ve Pydantic varsayılanlarının ötesinde yapılandırma doğrulaması yoktur.

### Güvenlik yüzeyi büyür

Yedi iç uç nokta, beş servis, kimlik doğrulama yok, TLS yok. Üretimde servis kimliği, ağ politikası ve sır
yönetimi bir monolitin ihtiyaç duymadığı zorunlu işler hâline gelir.

### Organizasyonel maliyet gerçektir

Mikroservisler dağıtımları ve operasyonları sahiplenebilen ekipler varsayar. Bu şekli benimseyen küçük bir
ekip bağımsız ekipler kazanmadan dağıtık sistemler vergisini öder. Bu en yaygın başarısızlık biçimidir ve
hiçbir kod kalitesi onu düzeltmez.

---

## 21. Bu Mimariyi Ne Zaman Kullanmalıyız?

Mikroservisleri, **en az biri** doğruysa ve organizasyon operasyonel faturayı ödeyebiliyorsa kullanın.

### Yetenek başına farklı ölçekleme profilleri

Ürün taraması okuma ağırlıklı ve önbelleklenebilirdir; ödeme akışı stok tarafından serileştirilen yazma
ağırlıklıdır; ödemelerin sıkı denetim ve güvenlik gereksinimleri vardır. Bir yetenek diğerinin on katı kaynak
gerektiriyorsa bağımsız ölçekleme bir donanım problemini bir dağıtım ayarına dönüştürür.

### Farklı sürüm temposu ve sahiplik

Bir ekip müşterileri, bir diğeri ödemeleri sahipleniyorsa ve değişiklikleri gerçekten kilitli sürümler
gerektirmiyorsa, bir servis sınırı organizasyon şemasıyla eşleşir. Conway Yasası aleyhinize değil, lehinize
çalışır: mimari gerçekte sahip olduğunuz iletişim yapısını yansıtır.

### Katı yalıtım gereksinimleri

Ödemeler genellikle uyumluluk için yalıtılmalıdır: ayrı kimlik bilgileri, ayrı denetim günlükleri, ayrı ağ
politikası. Bir süreç ve veritabanı sınırı, bir denetçiyi tatmin eden minimumdur.

### Bağımsız hata alanları gecikmeden daha önemliyse

Bir bildirim hatası ödeme akışını asla düşürmemeli veya bir katalog deneyi siparişleri riske atmamalıysa,
bir süreç sınırı gerçek bir güvenlik mekanizmasıdır — hatayı zarif kılan dayanıklılığı eklediğiniz sürece.

### Alanın zaten doğal sahiplik sınırları varsa

Müşteriler, katalog, siparişler, ödemeler ve bildirimler gerçekten farklı yaşam döngüleri ve farklı tutarlılık
ihtiyaçları olan farklı yeteneklerdir. Bu, mikroservisler için neredeyse en iyi durumdur; burada bile maliyet
görünürdür.

### Uzun vadeli platform, birden çok istemci

Bir mobil uygulama, bir iş ortağı API'si ve bir iç yönetim aynı yetenekleri tükettiğinde, istikrarlı bir
geçit artı bağımsız evrilen servisler, herkesi aynı anda tatmin etmesi gereken tek bir dağıtımdan yönetmesi
daha kolay olabilir.

### Ayırmadan önce somut bir kontrol listesi

| Soru | Yanıt hayırsa |
|---|---|
| Her servis tek başına dağıtılıp geri alınabilir mi? | Dağıtık bir monolitiniz var. |
| Her servis verisini özel olarak sahipleniyor mu? | Veritabanı paylaşımı sınırı siler. |
| Ekip altı gösterge paneli, günlük ve veritabanını işletebilir mi? | Modüler monolit ile başlayın. |
| Zaman aşımları, yeniden denemeler, izleme ve nöbet var mı? | Daha fazla ayırmadan önce bunu düzeltin. |
| İş akışı nihai tutarlılığı tolere edebilir mi? | İşlemi yerel tutun. |
| Servis başına gerçek bir sahip var mı? | Sahipsiz bir servis yetimdir. |

Birden fazla yanıt "hayır" ise Aşama 4 daha iyi bir başlangıç noktasıdır. Modüler bir monolit sonradan
çıkarılabilir; erken bir ayrımı geri almak çok daha zordur.

---

## 22. Bu Mimariyi Ne Zaman KULLANMAMALIYIZ?

### Küçük bir ekip, tek dağıtım, tek veritabanı

İki veya üç geliştirici portlara, süreçlere, günlüklere ve sınır hatalarına üründen daha fazla zaman
harcayacaktır. Aşama 4'teki modüler monolit aynı iç sınırları tek bir işlem ve tek bir dağıtımla verir.

### İş akışı güçlü tutarlılık gerektiriyorsa

"Sipariş ancak ve ancak kart çekildiyse ve stok azaldıysa vardır" katı bir gereksinimse, dağıtık bir iş
akışı yanlış araçtır. Tek veritabanı ve tek işlem dürüst yanıttır. Telafiler nihai onarımdır, atomiklik
değil.

### Gecikme ürünün kendisiyse

Bu aşamadaki ödeme akışı en az altı ağ çağrısı yapar. Bütçe onlarca milisaniyeyse ekstra atlamalar doğrudan
bir ürün gerilemesidir. Yerel çağrılı bir monolit kazanır.

### Alan sınırları hâlâ bilinmiyorsa

Sınırları anlamadan ayırmak en kötü sonucu üretir: yanlış sınırlarla birçok servis ve her düzeltme için bir
yeniden yazma. Modüler başlayın, bağlılığı gözlemleyin, sınır kanıtlandığında çıkarın.

### Operasyonel yetenek yoksa

İzleme, merkezî günlükler, metrikler, nöbet, dağıtım otomasyonu yok. Mikroservisler yüksek sesle
başarısız olmaz; belirsiz kısmi durumlarda başarısız olur. Gözlemlenebilirlik olmadan her olay bir
arkeolojiye dönüşür.

### Veri yüksek derecede ilişkiselse

Çoğu işlem müşteriler, siparişler, ürünler ve ödemeler arasında birleştirme gerektiriyorsa, ayırma ya
konuşkan kompozisyonu ya da yinelenen okuma modellerini zorlar. Tek bir veritabanı bu ilişkileri doğru
modeller.

### Uyumluluk veya basitlik ağ güvenini dışlıyorsa

Buradaki iç uç noktalar kimlik doğrulamasızdır. Düzenlenmiş bir ortam servis kimliği, mTLS ve ağ politikasını
ilk günden gerektirir; bu bir dipnot değil, bir projedir.

### Özgeçmiş için yapıyorsanız

En pahalı neden. Mikroservisler organizasyonel ve operasyonel bir ödünleşimdir, bir yükseltme değil. İyi
yapılandırılmış bir monolit meşru bir son durumdur, bir başarısızlık değil.

### Dürüst özet

```text
Microservices are justified when the boundary buys something specific:
  independent scaling, independent deployment, independent failure, or independent ownership.

They are not justified by:
  fashion, a desire for "modern", a large framework, or a diagram.
```

Bu laboratuvar bir öğretim ortamıdır. Maliyeti görünür kılmak için onu bilinçli olarak öder. Çoğu üretim
sistemi Aşama 4'ün bittiği yerde başlamalıdır.

---

## 23. Önceki Uygulamalarla Karşılaştırma

### Aynı sistem, altı kez

| Aşama | Mimari | Süreçler | Veritabanları | Testler | Ana özellik |
|---|---|---:|---:|---:|---|
| 1 | Katmanlı | 1 | 1 | 87 | Teknik katmanlar |
| 2 | Temiz | 1 | 1 | 118 | Bağımlılık tersine çevirme |
| 3 | Altıgen | 1 | 1 | 161 | Portlar ve adaptörler |
| 4 | Modüler monolit | 1 | 1 | 138 | Zorlanan modül sözleşmeleri |
| 5 | Olay güdümlü | 1 + işçi | 1 | 159 | Asenkron bildirim |
| 6 | Mikroservisler | 6 | 5 | 111 | Bağımsız dağıtılabilir birimler |

Test sayısı bir kalite sıralaması değildir. Aşama 6, Aşama 3'ten ve Aşama 5'ten daha az test içerir, çünkü
her servis daha küçüktür ve uçtan uca kapsam birçok doğrulamayı tek seferde yürüten sekiz testte
yoğunlaşmıştır.

### Ölçülen boyut, Aşama 5 ile Aşama 6

| Metrik | Aşama 5 Olay Güdümlü | Aşama 6 Mikroservisler |
|---|---:|---:|
| Uygulama dosyaları | 69 | 86 |
| Uygulama satırları (toplam) | 4,672 | 6,691 |
| Uygulama satırları (boş olmayan) | 3,785 | 5,375 |
| Test dosyaları | 25 | 18 |
| Test satırları (toplam) | 2,635 | 2,638 |
| Test satırları (boş olmayan) | 2,014 | 2,079 |
| Testler | 159 | 111 |

Aşama 6, aynı on dokuz işlem için **boş olmayan uygulama satırlarında yaklaşık %42 daha büyüktür.** Büyüme
yinelemedir: her servis kendi yapılandırmasını, veritabanı modülünü, hata sınıflarını, saatini ve
işleyicilerini, artı geçit ve dört HTTP adaptörünü taşır.

Bu yineleme tembellik değildir. Her servisi taşınabilir tutmanın tek yoludur. Ama gerçek bir maliyettir ve
mimari diyagramlarında görünmez.

### Servis başına boyut

| Çalıştırılabilir birim | Dosyalar | Satırlar |
|---|---:|---:|
| Müşteriler servisi | 14 | 779 |
| Katalog servisi | 15 | 1,018 |
| Sipariş servisi | 21 | 2,393 |
| Ödemeler servisi | 14 | 740 |
| Bildirimler servisi | 14 | 793 |
| Geçit | 7 | 888 |
| Paylaşılan kök betikler | 1 | 80 |

Sipariş açık ara aykırıdır: sepetleri, siparişleri, ödeme akışı orkestrasyonunu ve dört adaptörü sahiplenir.
Orkestrasyonun bedeli budur. Aşama devam etseydi sipariş, daha ileri ayrıştırma için ilk aday olurdu
(örneğin özel bir ödeme akışı servisi).

### Ödeme akışı, yan yana

Aşama 4 ve Aşama 5 tek bir veritabanına tek bir işlem içinde yazar:

```python
order = Order.create(customer_id, lines, now)
orders.save(order)                 # same session
catalog.reserve(lines)             # same session
payment = payments.charge(order.id, total, card)   # same session
notifications.record(order_event)  # same session (Phase 4) or after commit (Phase 5)
session.commit()                   # one atomic decision
```

Aşama 6 aynı iş adımlarını bir iş akışı olarak yapar:

```python
order = Order.create(customer_id, lines, now)
orders.add(order)                                    # local, uncommitted
for line in lines:
    if not self.remotes.catalog.reserve(line.product_id, line.quantity):
        self._release_reserved(reserved)
        raise ConflictError(...)                     # compensation, not rollback
payment = self.remotes.payments.charge(...)          # committed remotely
if payment.status is not PaymentStatus.SUCCESS:
    self._release_reserved(reserved)
    order.mark_payment_failed(now)                   # audit row
    return CheckoutResult(..., declined=True)
order.mark_confirmed(now)
cart.clear(now)
self.hooks.add(lambda: self.remotes.notifications.order_placed(...))
```

İkinci sürüm daha uzundur, daha çok duruma sahiptir ve hep ya da hiç garantisi veremez. Birinci sürüm
ödemeleri bağımsız dağıtamaz. İkisi de farklı kısıtlara doğru yanıtlardır.

### Katmanlı ve mikroservisler

| Yön | Aşama 1 Katmanlı | Aşama 6 Mikroservisler |
|---|---|---|
| Dağıtım birimi | Bir uygulama | Altı uygulama |
| Sınır mekanizması | Katman adlandırma ve içe aktarma yönü | Süreç + veritabanı + HTTP sözleşmesi |
| İşlem | Bir | Servis başına bir, artı telafi |
| Ödemelerde bir değişiklik | Monoliti etkiler | Bir servisi ve sözleşmesini etkiler |
| Hata | Tüm uygulama | Kısmi |
| Veri erişimi | Doğrudan depo çağrıları | Uzak çağrılar |
| Hata ayıklama | Tek yığın izi | Altı günlük, korelasyon kimliği yok |
| Katılım | Tek klasör yapısını oku | Altı servisi ve sözleşmelerini oku |

Katmanlı bir monolit tamamen disiplinli olabilir ve yine de ödemeleri tek başına yayınlayamaz. Mikroservisler
ödemeleri tek başına yayınlayabilir ve ödeme akışını atomik yapamaz. Bunlar ödünleşimin iki ucu.

### Temiz mimari ve mikroservisler

Temiz mimari (Aşama 2) **bir kod tabanı içindeki bağımlılık yönü** ile ilgilidir: alan merkezde, çerçeveler
kenarda. Mikroservisler **dağıtım ve veri sahipliği** ile ilgilidir.

Diktirler ve iyi bileşirler. Her Aşama 6 servisi içten temizdir: `domain.py` çerçeve içe aktarmaz,
`repository.py` SQLAlchemy'yi yalıtır, `service.py` test edilebilir, `http_clients.py` bir protokolün
arkasında bir adaptördür.

Fark "kenar"ın anlamındadır. Aşama 2'de kenar bir çerçevedir; Aşama 6'da kenar aynı zamanda bağımsız
başarısız olabilen bir ağ sınırıdır.

### Altıgen mimari ve mikroservisler

Altıgen (Aşama 3) portları ve adaptörleri tanıttı. Aşama 6 tam olarak o fikri servisler **arasında**
kullanır: `CatalogPort` bir porttur, `HttpCatalog` bir adaptördür ve testlerdeki sahte katalog başka bir
adaptördür.

```python
class CatalogPort(Protocol):
    def get_product(self, product_id: int) -> ProductView: ...
    def reserve(self, product_id: int, quantity: int) -> bool: ...
    def release(self, product_id: int, quantity: int) -> None: ...
```

Yani Aşama 6, Aşama 3'ün yerine geçmez; Aşama 3'ün süreç düzeyinde uygulanmış hâlidir ve ağ yalnızca bir
başka adaptör ayrıntısıdır. Protokoller, iş akışının soketsiz test edilebilmesinin nedenidir.

### Modüler monolit ve mikroservisler

Bu, aşamadaki en önemli karşılaştırmadır.

| Yön | Aşama 4 Modüler Monolit | Aşama 6 Mikroservisler |
|---|---|---|
| Modül sınırı | İçe aktarma kuralları + koruma testleri | Süreç + veritabanı + HTTP |
| Uygulama | Testler ve disiplin | Dosya sistemi ve ağ |
| İşlem | Bir, atomik | Dağıtık, telafili |
| Veri | Tek şema, önekli tablolar | Beş veritabanı |
| Dağıtım | Tek yapıt | Altı yapıt |
| Gecikme | Süreç içi çağrılar | Ağ çağrıları |
| Hata | Paylaşılan kader | Yalıtılmış, kısmi |
| Test | Tek uygulama, adaptörler için sahteler | Sahteler, geçit sahtesi, süreç içi yığın |
| Modüller arası yeniden düzenleme | IDE yeniden adlandırma artı testler | Sözleşme değişikliği artı iki dağıtım |
| Operasyonel maliyet | Düşük | Yüksek |
| Ekip ölçekleme | Paylaşılan sürüm treni | Bağımsız sürümler |
| Tutarlılık | Anlık | Yerelde anlık, servisler arasında nihai |
| Seçmek için en iyi neden | Sınırlar biliniyor, tutarlılık önemli | Sınırlar biliniyor, ekipler ve ölçek farklı |

Kritik içgörü: **Aşama 4 zaten sınırlara sahiptir.** Aşama 4'ten Aşama 6'ya geçmek bağımsız dağıtım ve hata
yalıtımı satın alır ve dağıtık işlemlerle öder. Satın almaya ihtiyacınız yoksa ödemeyin.

Kullanışlı bir deneyim kuralı:

```text
If a module boundary is enforced by tests and nobody bypasses it,
you already have 80% of the microservice benefit at 20% of the cost.
```

### Olay güdümlü ve mikroservisler

Aşama 5 ve Aşama 6 sıklıkla karıştırılır çünkü ikisi de bir şeyi "böler". Farklı şeyleri bölerler.

| Yön | Aşama 5 Olay Güdümlü | Aşama 6 Mikroservisler |
|---|---|---|
| Ayrılan şey | Bildirim yan etkisi | Tüm yetenek ve verisi |
| Süreç sayısı | Bir API + isteğe bağlı işçi | Altı |
| İletişim | Aracı üzerinden olay (veya bellek veriyolu) | Senkron HTTP |
| Bağlılık | Üretici bir olay şemasına bağlı | Tüketici bir HTTP sözleşmesine bağlı |
| Bildirim zamanlaması | Commit sonrası, asenkron | Commit sonrası, senkron denenir |
| Bildirim hatası | Günlüğe yazılır/nack; sipariş geçerli | Günlüğe yazılır; sipariş geçerli |
| Katalog hatası | İmkânsız (süreç içi) | 502, ödeme akışı başarısız |
| Tutarlılık | Bildirim için nihai | Yerelde anlık, servisler arası iş akışı |
| Gerekli aracı | Laboratuvarda isteğe bağlı | Yok |

Aşama 5 bir **yan etkiyi** yalıtır; Aşama 6 **sahipliği** yalıtır. Üretim sistemi genellikle ikisini de
ister: yetenek başına servisler ve yan etkiler için olaylar. Bu bileşim, Aşama 8'in outbox ile yaklaştığı
şeydir.

### Senkron ve asenkron, somut olarak

```text
Phase 5 checkout (synchronous request, asynchronous notification)
  write order + reserve stock + charge payment + stage event   one transaction
  commit
  publish OrderPlaced
  return 201
                                    consumer: write notification

Phase 6 checkout (synchronous, with compensation)
  read customer (HTTP)
  read products (HTTP)
  insert PENDING order (local)
  reserve each line (HTTP, compensable)
  charge (HTTP)
  commit order (local)
  call notifications (HTTP, best effort)
  return 201
```

Aşama 5'in bir tutarlılık sınırı ve asenkron bir kuyruğu vardır. Aşama 6'nın beş tutarlılık sınırı ve
senkron bir kuyruğu vardır. Aşama 5'in bildirimi güvenle geciktirilebilir; Aşama 6'nın ödeme akışı
geciktirilemez, çünkü istemci kartın çekilip çekilmediğini bilmelidir.

Genel kural:

- **Senkron** çağıran devam etmek için yanıta ihtiyaç duyduğunda (ödeme yetkilendirmesi).
- **Asenkron** iş daha sonra olabiliyorsa ve hata yeniden denenebiliyorsa (e-posta, analitik, arama
  indeksleme).

Çoğu gerçek sistem bunları sistem başına değil, adım başına karıştırır.

### Kuyruk ve olay veriyolu, yeniden

| Soru | Kuyruk | Olay veriyolu |
|---|---|---|
| Tüketiciler | Bir grupta bir işçi | Her abone tüketici grubu |
| Niyet | İşi dağıt | Olguları yayınla |
| Laboratuvar aşaması | Aşama 5 RabbitMQ kuyruğu | Aşama 5 yayıncı/abone portları |
| Aşama 6 benzeri | Bir sahibe HTTP çağrısı | Benzeri yok; yayın yok |

Aşama 6 ikisini de noktadan noktaya HTTP ile değiştirir, çünkü her çağrının tam olarak bir sahibi vardır.
İki servis `OrderPlaced` olayına tepki vermek zorunda olsaydı, HTTP siparişi ikisini de çağırmaya zorlardı,
bu da dağıtık monolite geri dönüşün ilk adımıdır. Aşama 8'in outbox ve olaylarının ait olduğu dikiş budur.

### CQRS ve CRUD

Bu aşamanın parçası değil, ama sonrakinin ne olduğu için karşılaştırma önemlidir.

| Yön | CRUD (Aşama 1–6) | CQRS (Aşama 7) |
|---|---|---|
| Model | Okuma ve yazma için tek model | Ayrı komut ve sorgu modelleri |
| Yanıt | Güncel durum | Güncel durum veya bir projeksiyon |
| Karmaşıklık | Düşük | Daha yüksek: iki model ve eşitleme |
| Uygunluk | Küçük alanlar, basit okumalar | Okuma ağırlıklı, farklı okuma şekilleri, raporlama |

Aşama 6'daki `list_orders` N+1 uzak okuması tam olarak bir okuma modelinin çözdüğü problemdir: sipariş,
sipariş başına ödemeleri çağırmak yerine ödeme durumunun yerel bir projeksiyonunu tutabilirdi.

### Saga ve veritabanı işlemi

| Yön | Tek veritabanı işlemi | Saga |
|---|---|---|
| Atomiklik | Gerçek | Gerçek değil; telafiler |
| İzolasyon | Veritabanı tarafından sağlanır | Tasarlanmalıdır |
| Hata kurtarma | Otomatik geri alma | Açık telafi, muhtemelen başarısız |
| Gecikme | Yerel | Ağ |
| Karmaşıklık | Düşük | Yüksek |
| Laboratuvar aşaması | 1–5 | Aşama 6 şekle, Aşama 8 mekanizmaya sahip |

Aşama 6 **günlüğü olmayan bir saga**dır: telafiler kodda vardır, ama dayanıklı bir kayıt ve bir kurtarma
işçisi yoktur. Bu ayrım Aşama 8'in tüm içeriğidir.

### Outbox ve doğrudan yayınlama

| Yön | Aşama 5 doğrudan yayın | Aşama 6 commit sonrası HTTP | Aşama 8 outbox |
|---|---|---|---|
| Dayanıklılık | Yalnızca aracı | Yok | Veritabanı satırı |
| İş commit'inden sonra çökme | Olay kaybolur | Mesaj kaybolur | Aktarıcı yeniden dener |
| Bağlılık | Olay şeması | HTTP sözleşmesi | Olay şeması |
| Yinelenenler | Mümkün | Mümkün | Mümkün, artı tekilleştirme |
| Kurtarma | Manuel | Yok | Otomatik aktarıcı |

Aşama 6'nın `AfterCommit` listesi üçünün en zayıfıdır: bellek içi bir listedir ve bir çökme onu sessizce
kaybeder. README bunu kavramlar bölümünde ve hata tablosunda söyler.

### Aşama 5'e göre gerçekte ne iyileşti

1. **Her yeteneğin bir sahibi vardır** ve sahip tek başına dağıtılabilir.
2. **Veritabanı sınırı fizikseldir**, adlandırma kuralı değil.
3. **Hata kısmidir**: bir ölü servis her şeyi durdurmaz.
4. **Ödeme modelinin tek bir evi vardır**, bu yüzden kart kuralları iki modül arasında kaymaz.
5. **Genel sözleşme büyük bir iç değişiklik boyunca sabit kanıtlanmıştır.**
6. **Dağıtık iş akışı açık ve test edilebilirdir**, dört port sayesinde.
7. **Sınırın otomatik koruma testleri vardır**, yalnızca belge değil.

### Aşama 5'ten daha zor hâle gelen şeyler

1. **Ödeme akışı atomikliği kaybetti** ve başarısız olabilen telafiler kazandı.
2. **Her okuma bir uzak çağrı gerektirebilir**, sipariş başına bir ödeme okuması dahil.
3. **Başlatma ve yapılandırma yüzeyin altı katıdır**.
4. **Hata ayıklama korelasyon gerektirir**, laboratuvarda yoktur.
5. **Gecikme** yerel çağrılardan ağ çağrılarına büyüdü.
6. **Testler kompozisyonu kapsamak için bir yığın ve sahteler gerektirir**.
7. **`order_id` idempotency koruması dardır** ve istemci yeniden denemelerini korumaz.
8. **Saga günlüğü, outbox, yeniden deneme, devre kesici yok** — çözülmüş problemler değil, adlandırılmış
   boşluklar.

### Çıkarma dikişleri

Aşama 4'ü kademeli olarak Aşama 6'ya taşısaydınız dikişler zaten görünürdü:

```mermaid
flowchart LR
    subgraph M["Phase 4: one process"]
        C[customers module]
        K[catalog module]
        O[ordering module]
        P[payments module]
        N[notifications module]
        DB[(one schema)]
    end

    subgraph S["Phase 6: five services"]
        CS[customers service<br/>customers.db]
        KS[catalog service<br/>catalog.db]
        OS[ordering service<br/>ordering.db]
        PS[payments service<br/>payments.db]
        NS[notifications service<br/>notifications.db]
    end

    C --> CS
    K --> KS
    O --> OS
    P --> PS
    N --> NS
```

Çıkarmayı güvenli kılan sıra:

1. Hâlâ süreç içindeyken modüller arası çağrıların önüne portlar koyun (Aşama 3 disiplini).
2. Bildirim yan etkisini asenkron olarak taşıyın (Aşama 5).
3. Ödemelere kendi tablolarını verin ve siparişten birleştirmeyi bırakın.
4. En küçük, en az işlemsel servisi önce çıkarın (bildirimler veya ödemeler).
5. Atomik stok değişmezine sahip kataloğu, ancak rezervasyon API'si istikrarlı olduktan sonra çıkarın.
6. İş akışına sahip olduğu için siparişi en son çıkarın.

Aşama 6 göçü değil, son durumu gerçekleştirir. Bu yüzden varış noktasını net gösterebilir ve gerçek bir
monolit için kötü bir ilk adım olmasının nedeni budur.

### Dürüst sonuç

Aşama 6, laboratuvarda mimarinin maliyetinin yalnızca kod organizasyonunda değil üretim davranışında
öndendiği ilk uygulamadır:

- ödeme akışı siparişsiz bir çekim bırakabilir;
- bir iptal iptal etmeden iade edebilir;
- bir sipariş e-postası olmadan var olabilir;
- ilgisiz bir servis kapalı diye bir okuma başarısız olabilir.

Bunların her biri belgelenir, mümkün olduğunda test edilir ve bilinçli olarak görünür bırakılır. Aşamanın
değeri bunları çözmesi değildir. Değeri, onları Aşama 8'in outbox ve saga'sının moda sözcükler olmaktan
çıkıp apaçık zorunluluklar hâline geleceği kadar somut kılmasıdır.

---

## 24. İleri Düzey Öğrenme Alıştırmaları

### Alıştırma 1 — Bildirimi güvenilir yapın

Sipariş servisine işlemsel bir outbox ekleyin: siparişle aynı işlemde yazılan bir `ordering_outbox` tablosu,
artı bekleyen satırları POST eden ve gönderildi olarak işaretleyen bir arka plan aktarıcısı.

Yanıtlanacak sorular:

- Aktarıcı POST'tan sonra ama güncellemeden önce çökerse ne olur?
- Outbox satırı neden siparişle aynı işlemde yazılmalıdır?
- Aktarıcının yeniden denemesini güvenli kılan nedir ve hâlâ ne eksiktir?

### Alıştırma 2 — Genel bir idempotency anahtarı ekleyin

`POST /orders` üzerinde bir `Idempotency-Key` başlığı kabul edin, `(key, request_hash, response)` saklayın
ve yeniden oynatmada saklanan yanıtı döndürün. Ödemelerin `order_id` korumasıyla karşılaştırın.

- Bu, mevcut korumanın düzeltmediği hangi hatayı düzeltir?
- Anahtar nerede saklanmalıdır ve neden geçidin belleğinde yaşayamaz?
- Aynı anahtar farklı bir gövdeyle gelirse ne olmalıdır?

### Alıştırma 3 — Ödeme akışını gerçek bir saga'ya çevirin

`(order_id, step, status, attempts)` içeren bir `saga_steps` tablosu ekleyin. Her adımı gerçekleştirmeden
önce kalıcılaştırın ve sonra güncelleyin. Tamamlanmamış saga'ları sürdüren bir kurtarma komutu ekleyin.

- Hangi adım körü körüne yeniden denenmeye güvenlidir ve hangisi değildir?
- Sahipsiz bir çekimi nasıl tespit edersiniz?
- İadenin kendisi başarısız olursa telafi eylemi nedir?

### Alıştırma 4 — Bir rezervasyon defteri ekleyin

Çıplak stok azalmasını bir rezervasyon tablosuyla değiştirin: `(id, product_id, quantity, order_id, status,
expires_at)`.

- Defter sızmış rezervasyonları tespit etmenizi nasıl sağlar?
- Ne sona ermeli ve onları bırakmalıdır?
- İki tabloyla "fazla satış yok" garantisini nasıl korursunuz?

### Alıştırma 5 — Devre kesicili yeniden denemeler ekleyin

Her HTTP adaptörünü üstel geri çekilmeli sınırlı bir yeniden deneme ve bir devre kesiciyle sarın.

- Hangi işlemleri yeniden denemek güvenlidir? (İpucu: `get` ve `release`, `charge` ile aynı değildir.)
- `POST /internal/payments/charge` isteğini burada yeniden denemek neden güvenlidir ve ne zaman güvenli
  olmaz?
- Devre kesici hata yalıtımı hikâyesine ne yapar?

### Alıştırma 6 — Korelasyon kimlikleri ekleyin

Geçitte bir istek kimliği üretin, başlık olarak iletin, her serviste günlüğe yazın ve hata ayrıntılarına
dahil edin.

- Neden bir başlık gövdeye gömmekten daha iyidir?
- Commit sonrası kanca boyunca nasıl yayardınız?
- Bir izin korelasyon kimliğinin sağlamadığı neye ihtiyacı vardır?

### Alıştırma 7 — Bir HTTP atlamasını mesajla değiştirin

Siparişten bir aracı üzerinden `OrderPlaced` yayınlayın (isterseniz Aşama 5'in `pika` kodunu yeniden
kullanın) ve bildirimlerin onu tüketmesine izin verin.

- Hangi hata biçimleri iyileşir ve hangileri kötüleşir?
- Aracı kapalıysa API yanıtına ne olur?
- Sistem başka bir yerde nihai tutarlı hâle gelir mi?

### Alıştırma 8 — Ödeme okumasını bir projeksiyona taşıyın

Sipariş şu anda siparişleri listelerken sipariş başına ödemeleri bir kez çağırır. Bir ödeme olayıyla (veya
ödeme akışı ve iptalde yazma yoluyla) güncellenen yerel bir `ordering_order_payments` projeksiyonu ekleyin.

- Projeksiyon ne kadar eskimiş olabilir?
- Projeksiyon bir satırı kaçırdığında ne olur?
- Bu küçük bir CQRS okuma modelidir; neye mal oldu ve ne kazandırdı?

### Alıştırma 9 — Siparişi bölün

Sipariş 2,393 satırdır ve sepetleri ve siparişleri sahiplenir. İş akışını sahiplenen ve sepet ile sipariş
yazmaları için sipariş servisini çağıran bir ödeme akışı servisi çıkarın.

- Ayrım, ödeme akışı başına uzak çağrı sayısını azaltır mı yoksa artırır mı?
- `PENDING` sipariş durumuna artık kim sahiptir?
- Hangi yeni hata biçimi belirir?

### Alıştırma 10 — Servis sözleşmelerini sürümleyin

Ödemeler servisine `/api/v2` ekleyin ve `/api/v1`'i çalışır tutun. Sipariş adaptörünü ve geçidi güncelleyin.

- Laboratuvarın tek depo kurulumu bunu neden kolay, çok depolu bir kurulumu neden zor kılar?
- Geriye uyumlu bir değişiklik nedir? Üç örnek ve bir karşı örnek verin.

### Alıştırma 11 — Servisler arası kimlik doğrulama ekleyin

`/internal/...` uç noktalarında paylaşılan bir belirteç veya mTLS isteyin ve genel API'yi anahtarsız tutun.

- "Localhost'a kimse ulaşamaz" neden bir güvenlik argümanı değildir?
- Burada kimlik doğrulama ile yetkilendirme arasındaki fark nedir?
- Geçit, siparişi çağırmaya yetkili olduğunu nasıl kanıtlar?

### Alıştırma 12 — Sahipsiz çekimi bir hata enjeksiyonu testiyle kanıtlayın

Başarılı bir çekimden sonra sipariş oturum commit'ini başarısız yapın. Ödemenin var olduğunu ve siparişin
olmadığını doğrulayın, sonra böyle çekimleri bulan ve iade eden bir uzlaştırma işi yazın.

- Çekimi başarısız siparişe bağlayan tanımlayıcı nedir?
- İade etmeden önce beklemek ne kadar güvenlidir?
- Bu test bilinçli olarak tutarsız durum bırakır; sonrasında nasıl temizlersiniz?

### Alıştırma 13 — İstek zaman aşımları ekleyin ve hatayı kanıtlayın

Sipariş uzak zaman aşımını 1 ms'ye ayarlayın ve ödeme akışını çalıştırın. `502`'yi ve telafi günlüğünü
gözlemleyin.

- Hangi telafi çalıştı ve hangisi çalışmadı?
- Ödeme çekildi mi? Ödemeler günlüğünü okumadan bunu nasıl bilirdiniz?
- Bir devre kesici neyi değiştirirdi?

### Alıştırma 14 — Sipariş olaylarına bir tüketici daha ekleyin

`OrderPlaced` kaydeden analitik ekleyin. Önce siparişten doğrudan bir HTTP çağrısıyla, sonra bir olayla
yapın.

- Birinci sürümde sipariş ne bilmek zorundadır?
- İkinci sürüm ekipler arasında neden daha iyi ölçeklenir?
- Hangi tutarlılık garantisini kaybettiniz?

### Alıştırma 15 — Gecikmeyi ölçün

Her servise zamanlama ara katmanı ekleyin ve bir ödeme akışı için atlama başına süreleri yazdırın.

- Hangi atlama baskındır?
- Toplamın ne kadarı serileştirme, ne kadarı ağdır? (Ayırmak için süreç içi yığını kullanın.)
- Bir önbellek neyi kaldırır ve neyi kaldırmaz?

### Alıştırma 16 — Aynı uç noktayı iki mimaride inşa edin

`GET /api/v1/customers/{id}/orders` uç noktasını Aşama 4 ve Aşama 6'da aynı yanıt gövdesiyle uygulayın,
sonra karşılaştırın:

| Metrik | Aşama 4 | Aşama 6 |
|---|---|---|
| Kod satırları | | |
| Veritabanı sorguları / uzak çağrılar | | |
| p50 gecikme (yerel) | | |
| Hata biçimleri | | |
| Gerekli testler | | |

Bu alıştırma tek bir uç noktada tüm laboratuvardır: aynı sözleşme, iki mimari, ölçülebilir maliyetler.

### Alıştırma 17 — Hata tablosunu okumadan önce çizin

Bu README'yi kapatın, ödeme akışındaki her uzak çağrıyı listeleyin ve her hata için istemcinin ne gördüğünü
ve hangi durumun kaldığını yazın. Sonra bölüm 8 ve 15'teki tablolarla karşılaştırın.

- Hangi satırı kaçırdınız?
- Hangi satırın otomatik onarımı yok?
- Hangi satırı bir saga günlüğü düzeltir ve hangisini düzeltmez?

### Alıştırma 18 — Monolit lehine tartışın

Bu sistemin modüler bir monolit olması gerektiğini savunan iki sayfalık bir not yazın. Sonra karşı notu
yazın.

- Beş kişilik bir ekip için hangi argüman daha güçlüdür?
- On kişilik beş ekip için hangisi daha güçlüdür?
- Karar vermeden önce hangi kanıtı toplardınız?

---

## Özet

Aşama 6, laboratuvarda mimarinin bedava olmaktan çıktığı noktadır.

```text
One transaction, one database        ->  five local transactions, five databases
in-process module calls              ->  HTTP with timeouts and no retries
rollback on failure                  ->  compensation that can itself fail
one deployment                       ->  six deployments
one log                              ->  six logs
exactly-once-ish local state         ->  eventual consistency and orphan states
```

Aynı zamanda önceki aşamaların veremediğini de sunar:

```text
independent deployability
independent data ownership
partial failure isolation
one public contract over six moving parts
a workflow testable without sockets
```

Aşamanın en değerli yapıtı kod değildir. Hata tablosudur: bir monolitin giremeyeceği ve bir mikroservis
sisteminin girebileceği durumların listesi. Aşama 7 okumaların nasıl modellendiğini değiştirir. Aşama 8 bu
aşamanın boşluklarını onarılabilir kılan dayanıklılığı — outbox, saga, idempotency, önbellekleme — ekler.

O zamana kadar dürüst özet şudur:

> Mikroservisler mimari bir yükseltme değil, organizasyonel ve operasyonel bir ödünleşimdir. Bu laboratuvar
> faturayı görebilmeniz için ödünleşimi tam olarak öder.

---

## Buradan Başlayın

← [Aşama 5 — Olay Tabanlı Mimari](../05-event-driven/README.tr.md) · [Laboratuvar Ana Sayfası](../README.tr.md) · [English](README.md)

**Sonraki:** [Aşama 7 — CQRS (uygulandı)](../07-cqrs/README.tr.md).
