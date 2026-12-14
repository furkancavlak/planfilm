# PlanFilm · 25 saniyelik tur için yapım planı

**İlk sürüm kullanılabilir.** [Komut satırından veya Studio’dan](../README.md) 25 saniyelik sunumu, 15 saniyelik turu ve 5 saniyelik bahçe çekimini ayrı ayrı üretebilirsiniz. `--showcase` tek plan çizimini, katları, çatıyı, bahçeyi ve salonu aynı kamerada birleştirir. İki planda çatı, eşya ve kamera denetimleri yapıldı. Rota elle tanımlanır. Devam eden deneyler arasında otomatik rota, rüzgâr ve yarıda kalan çekimi sürdürme var.

İlk hedef, bir kat planından başlayan kesintisiz çekimde evin nasıl oluştuğunu göstermek ve izleyiciye salonu inceleyecek zaman bırakmak. İkinci hedef, bağımsız bir plan üzerinde aynı işlemleri tekrarlayabilmek.

İlk okuma için [çekim çizelgesi](tur-hareket.md), [peyzaj deneyleri](tur-peyzaj.md) ve [plan otomasyonu](tur-otomasyon.md) birbirinden bağımsız kullanılabilir.

## Üretim sırası ve hedefler

| Sıra | Sorumlu ve somut çıktı | Bağımlılık ve geçiş koşulu |
| --- | --- | --- |
| 1 | Motor sorumlusu, tek bir kare çizelgesi ve iki plan için deneme listesi | Mevcut 360, 120 ve 144 karelik yolları koru. Yeni modda 1–600 arasındaki her kare yalnız bir aşamaya ait olsun. |
| 2A | [Hareket sorumlusu](tur-hareket.md), çatı ve gerçek boyutlu mobilya prototipi | 1’den sonra Avlu ve iki katlı örnekte üstten çatı kontrolünü ve salon yerleşimini ayrı üret. |
| 2B | [Peyzaj sorumlusu](tur-peyzaj.md), çim, su, cephe ve rüzgâr karşılaştırmaları | 2A ile paralel başla. Son kabul edilen sahneyi sabit tut. Tek değişkenli deneme geçmeden diğer etkiyi ekleme. |
| 2C | [Geometri ve rota sorumlusu](tur-otomasyon.md), dört hata testi ve ikinci deneme planı | 2A ile paralel çalış. Kısa duvar, dolap, pencere ve eski plan sürümünü önce testte göster. |
| 3 | Yönetmen ve motor sorumlusu, kapı geçişi, odak, pozlama ve ses olay listesi | 2A ve 2C sonrasında eşya ve kapı hareketiyle aynı karelerde kamera boşluğunu tekrar doğrula. |
| 4 | Studio sorumlusu, ayrı tur seçenekleri ve inceleme ekranı | 2B ile 3 birleştikten sonra iki planın deneme karelerini yan yana incele. Hatalı sonuç eski kaydı silmesin. |
| 5 | Çıktı denetimi, 600 karelik taslak ve kabul raporu | Önce 960×540, 12 örnek. Onaylanan sürüm için 1920×1080, 48 örnek. 24 kare/sn ve tüm karelerin okunabilirliğini kontrol et. |

[Hareket planı](tur-hareket.md) sekiz aralığın tam kare numaralarını içerir. İlk 8 saniyede çizimden çatıya ilerle. 8–16 arasında bahçeyi gösterip kapıya yaklaş. 16–20 arasında eşikten salona geç ve eşyaları yerleştir. 20–25 arasında bitmiş salonu göster. Son 3 saniyede kamera sabit kalsın.

### Deneme kartları

| Konu | İlk denenmesi gereken değişiklik | Başarı göstergesi |
| --- | --- | --- |
| Mobilyalar | Mevcut iki katlı örnekte son eşya 330. karede yerine geliyor. Yeni çekimde büyümeyi kaldır, güvenli alanda kısa bir öteleme uygula. | Döşenmiş salonun süresi 31 kareden 120 kareye çıkar. Kasa, duvar ve eşyalar kesişmez. |
| Çatı | Eski turda 119 ve 120. kareleri karşılaştır. Yeni turda levhayı, saçağı ve aydınlatmayı ayrı zamanla. | Çatının tüm yüzeyi tek karede açılmaz. Üstten kontrol ve teras kontrolü geçer. |
| Kamera | Yol boyunca kat edilen mesafeyi, bakışı ve netlik mesafesini ayrı yönet. Eşik öncesinde 23 mm’ye ulaş. | Geçişte anlık hız sıçraması, kırpılan kasa ve örtülen görüş sıfır. |
| Pozlama | Eski anahtarları saniyeye göre büyütmek yerine yeni eşik geçişine bağla. İç mekân malzemelerini ve gün ışığını sabit tut. | Aynı sıva parçasında eşikten hemen önce ve sonra doku korunur. Parlamayı ve kısa kararmayı kare kare denetle. |

[Blender’ın kamera yolu kılavuzu](https://docs.blender.org/manual/en/4.5/animation/constraints/relationship/follow_path.html) yolun hızını ve bakış hedefini ayrı yönetme olanağını gösteriyor. PlanFilm’de doğrulanmış koordinatları kullan. Kamerayı bir eğriye oturtursan duvarların ve kapı kanadının yeniden denetlenmesi gerekir.

[Cycles hareket bulanıklığı](https://docs.blender.org/manual/en/latest/render/cycles/render_settings/motion_blur.html) için aynı yaklaşmayı önce kapalı, ardından merkezlenmiş 0,25 kare poz süresiyle karşılaştır. Çizim aşamasını keskin tut. Kapı kolu çift görünürse veya çizgiler silikleşirse kapalı ayara dön. Kumaş simülasyonu seçilirse önce hareketi hesaplayıp sabitle.

## İki bilgisayardaki ilk deneyler

14 Aralık 2026 · Başlangıç sürümü `d9fbdae`. Aynı özel iki katlı planın yerel kopyaları, 18 sahne modülü ve 33 malzeme dosyası SHA-256 ile eşleşti. Görseller ve kaynak plan bu depoya dahil edilmedi. Aşağıdaki rakamlar bu tek sahnenin ölçümleridir.

| İş | Ana bilgisayar | İkinci bilgisayar |
| --- | --- | --- |
| Ortam | RTX 4060 Ti 16 GB, Blender 4.5.14 LTS | RTX 4060 8 GB, Blender 5.3.1 |
| Aynı dört karede ortanca süre | 4,88 sn/kare | 3,22 sn/kare |
| Önerilen iş bölümü | Katlar, çatı, kamera, mobilya, geometri testleri ve inceleme | Işık, çim, dış mekân denemeleri ve doğrulanmış sahneyle bağımsız çekim |

**Süre yöntemi.** Cycles ve OptiX ile 960×540, 12 örnek, sabit tohum 0, en çok 6 ışık sekmesi. Turun 172, 230, 309 ve 360. kareleri art arda iki defa üretildi. İkinci geçişteki dört PNG üretiminin ortancası alındı. Sahnenin kurulumu ve aktarım hariç. Araç sürümü ve makine yükü de farklı olduğu için sürelerden donanım sıralaması veya final süresi çıkarılmamalı.

**Görüntü uyumu.** Aynı dört karede kanal başına ortalama mutlak fark 0,20–0,96/255 arasında. 309. karede en az bir kanalında 10’dan büyük fark olan piksel oranı %0,249. Tek çekimin ardışık karelerini bu iki kurulum arasında dönüşümlü dağıtma. Ortak sürüm ve ayarlar doğrulanana kadar tek çekimi tek makinede tut.

**Çim.** Bahçe çekiminin 110. karesinde iki bölgeyi ölçtük. 960×540 için yarı açık piksel aralıkları x=5–90, y=409–510 ve x=610–950, y=471–533. 1080p için koordinatları ikiyle çarp. PNG’yi OpenCV ile griye dönüştür. Yerel ortancanın %65’inden koyu pikselleri sekiz komşulukla grupla. [Pencere ve leke alanı sınırları](tur-peyzaj.md) çözünürlüğe göre değişir. Aynı satır grubundaki sonuçları karşılaştır.

| Çözünürlük ve örnek | Değişiklik | Koyu leke sayısı | Ortanca parlaklık / 255 |
| --- | --- | ---: | ---: |
| 540p · 12 | Mevcut | 40 | 72 |
| 540p · 12 | Yüzey kabartması kapalı | 51 | 74 |
| 540p · 12 | Yapay yaprak gölgesi kapalı | 38 | 72 |
| 540p · 12 | Çim yaprakları gizli | 0 | 75 |
| 1080p · 48 | Mevcut | 640 | 73 |
| 1080p · 48 | Çim ucu yüksekliği özgün boyun %52’si | 281 | 73 |
| 1080p · 48 | Çim yaprakları gizli | 0 | 74 |

Sunum turunda çimin kökleri ve yatay dağılımı korunarak uç yüksekliği önceki boyun %52’sine indirildi. Tek açıdaki azalma %56,1. Tüm yaprakları gizlemek, sorunun kaynağını ayıran bir kontrol. Filmde doğal örtü ve farklı açılardaki hareket ayrıca değerlendirilmeli.

**Hareket örneği.** İkinci bilgisayarda bahçe çekiminin 97–120. kareleri iki çim boyuyla üretildi. Yol ve çiçekleri dışarıda tutmak için sabit ekran bölgeleri daraltıldı (540p, x=8–80 ve y=420–470, x=635–950 ve y=484–533). Aynı leke ölçütüyle 24 eşleşmenin tümünde kısa çim daha az iz bıraktı. Kare başına sayımların toplamı 311’den 8’e indi. Bir iz ardışık karelerde birden çok kez sayılabilir. Bölgenin kare başına ortanca parlaklık değişimi en fazla %1,4 oldu. Her grubun ilk karesi hariç ortanca süre 3,043 ve 3,046 sn/kare. Bu inceleme bir saniyeyi kapsar. Tam çekimdeki titreşimi ve doğal görünümü ayrıca kontrol et.

**Işık.** Aynı 540p bahçe karesinde `West light` kapandığında üst kattaki açık sıva bölgesinde (x=591–714, y=218–230) ortanca parlaklık 180’den 124’e indi. İlk sürümde mevcut ışığı koru. Tek güneş denemesinde gökyüzü dolgusunu ve yönü birlikte ayarlayıp parlaklık eşleştikten sonra çift gölgeyi denetle.

**Deney sınırı.** Otomatik anahtarlanan görünürlüğü geçersiz kılmak için deney kopyasında çim ağının görünürlük animasyonunu kaldırıp nesneyi gizle. Tur kamerasını ve bahçe kamerasını ayrı sahnelerde ölç. Bahçe hareketini sonradan eklemek 360. karenin yakınındaki ışık ve kamera değerlerini değiştirebilir. Bu nedenle tur zamanları ve farkları, bahçe kamerasının eklenmediği tekrardan alındı.

## Dağıtım ve yeniden başlatma

- Önce iki bilgisayarda bağımsız çekimler çalıştır. Her işin plan özeti, motor sürümü, Blender derlemesi, malzeme özetleri, kamera, kare aralığı, renk yönetimi ve örnek sayısı kayıtlı olsun. Parametre değişirse yeni bir çıktı dizini aç.
- Bugünkü motor Blender’dan doğrudan MP4 alır. Uzun işler için numaralı kayıpsız kare dizisi, yarım kalan karelerin yeniden üretimi ve doğrulama ekle. En ağır deneme karesinin dosya boyutunu kalan kare sayısıyla çarp. Geçici çıktı, kopyalama ve işletim sistemi payı için boş alanı yeniden kontrol et.
- [Flamenco’nun kare dizisi işleri](https://flamenco.blender.org/usage/job-types/builtin/) ortak sürüm, ayrı kare dizisi ve [paylaşılan depolama](https://flamenco.blender.org/usage/shared-storage/) sağlandıktan sonra değerlendirilebilir. Windows’ta her işçiye erişebildiği sürücü harfini tanımla. Bu aşamada servis kurulmadı.
- Uyuşma denemesinde iki makineye aynı ardışık 24 kareyi ver. Onay öncesinde sürüm ve ayar özetlerinin eşleşmesini, her karede kanal başına ortalama farkın 0,5/255 altında kalmasını ve normal hızda görünür titreşim olmamasını hedefle. Fark varsa bağımsız çekimlere dön.

## Ses ve son teslim

PlanFilm sessiz 3B kaynak klibi ve kare numaralı olay listesini üretir. Komut çıktısındaki `events` dizisi ve Studio’daki **Zaman çizelgesi** her olayın adını, başlangıç ve bitiş karesini, sahnedeki nesneyi içerir. Listeyi [hareket zamanlamasından](../planfilm/showcase.py) hesaplarız. Aşağıdaki sesler sonraki kurgu için öneridir.

| Aralık | Ses kararı |
| --- | --- |
| 1–48 | Çizginin ilk hareketinde kısa kalem dokusu |
| 49–192 | Kat ve çatı parçalarının oturduğu anlarda hafif temas sesleri |
| 193–384 | Bahçede rüzgâr ve uzaktan kuş, kanat hareketiyle eşleşen kapı sesi |
| 385–432 | Eşikten geçerken dış ortamı yavaşça azalt, iç mekânın oda sesini aç |
| 433–480 | Koltuk ve sehpanın durduğu karede kısa kumaş ve ahşap sesi |
| 481–600 | Sakin oda sesi, istenirse düşük seviyede müzik |

İlk adaylar [Kenney Impact Sounds](https://kenney.nl/assets/impact-sounds) ve [RPG Audio](https://kenney.nl/assets/rpg-audio) içindeki CC0 efektler. Her ses için indirilen dosyanın kaynağını ve lisansını kaydet. Ortam ve müzik için kullanım izni açıklanmış kayıt seç. YouTube yayını için ses, metin, birleştirme ve son kalite kontrolünü FC Youtube Editör’de yap. Eksik motor adımlarını motorun iş listesine ekle.

**Teslim kontrolü.** İki planda da zaman çizelgesini, engelli rotayı ve eksik kareden kurtarmayı dene. Çıktıların çözünürlüğünü ve süresini doğrula. Kaynak planın onaylanmış sürümü korunmalı. Açık yayın öncesinde bağımlılık lisanslarını, [PlanFilm kaynak koşulunu](../LICENSE) ve örnek verilerin izinlerini ayrı incele.
