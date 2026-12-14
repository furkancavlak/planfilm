# PlanFilm tur otomasyonu için uygulama planı

Amaç, farklı çizimlerden aynı ölçü kurallarıyla tur hazırlamak ve kameranın geçemediği yeri üretimden önce göstermek.
Tur bilgisi olan planlarda Studio altı durum satırı gösteriyor. Kamera ve rota satırı duvar, açıklık ve dolap denetiminin sonucunu gösterir. Sürüm kilidi ve aşağıdaki dört düzeltme uygulandı. Otomatik yol arama, DXF ve IFC sonraki geliştirme hedefleri. Tabloda mevcut işlevler ve geliştirme hedefleri birlikte yer alır.

## Altı görev ve sorumlulukları

| Görev | Girdi | Sorumluluk ve çıktı |
| --- | --- | --- |
| Plan okuyucu | Çizim ve bilinen bir uzunluk | `vision.analyze` ve yeni DXF, IFC okuyucuları katları, duvarları, açıklık adaylarını ve kaynak konumlarını içeren metre cinsinden taslak çıkarır. |
| Geometri denetimi | Taslak, kaynak çizim ve ikinci ölçü | `agents.inspect` ölçü farkını, kopuk duvarları ve eksik açıklıkları listeler. Studio kullanıcının doğruladığı sürümü kaydeder. |
| Yerleşim | Doğrulanmış plan ve isteğe bağlı yerel model | `adviser.propose` oda adı, oda türü, eşya ve kamera için değişiklik önerir. Kullanıcı kabul edene kadar kaynak korunur. |
| Kamera ve rota | Kabul edilen yerleşim, giriş ve hedef | `tour.validate_tour` ile yeni rota araması geçilen kapıları, yolu, en dar mesafeyi veya engelin kimliğini bildirir. |
| Blender | Sabitlenmiş sürüm, rota ve çekim seçenekleri | `engine.render_tour` önce kritik kareleri, ardından onaylanan çekimi üretir. Her işe sürümü ve çekim ayarlarını ekler. |
| Çıktı denetimi | Beklenen sürüm, hareket kaydı ve klip | `engine.check_motion` kareleri doğrular. Rapor her sorun için kare aralığını, nedeni ve ilgili nesneyi gösterir. |

## 1. Ölçüleri ve katları doğrula

1. Önce [plan sözleşmesini](contract.txt), okuyucuları, Studio’yu, Blender tarafını ve testleri birlikte güncelle. Eski v1 planları okunabilsin.
2. PNG veya JPG üzerinde iki nokta seçip gerçek uzaklığı gir. Başka bir doğrultudaki ikinci uzunluğu ölçeği değiştirmeden karşılaştır.
3. Her katı kaynak üzerinde göster. Kat sırasını, ortak başlangıç noktasını, dış sınırı, duvar eksenlerini, kapıları ve pencereleri kullanıcı doğrulasın.
4. Çizim eğikse hizalama öner. Desteklenmeyen eğik duvarları ve yaklaşık dikdörtgen zemini işaretle. Belirsiz açıklıkları kullanıcı seçene kadar kapı sayma.
5. Her öğe için kaynak konumunu, önerilen değeri ve kullanıcı düzeltmesini sakla. Ölçümle belirlenmeyen yükseklikleri varsayım olarak göster.

## 2. Değişiklikleri ve onayı izle

- `agents.digest` ile planın SHA-256 özetini üret. Önerinin dayandığı sürümü ve kabul edilen değişiklikleri ayrı kaydet. Kaydederken eski sürüme ait öneriyi reddet.
- Ölçek, duvar veya açıklık değiştiğinde geometri, yerleşim ve rotayı tekrar denetle. Eşya veya kamera değiştiğinde rota ve kadraj denetimini yenile.
- `inspect` eksik taslak için de tanı raporu versin. Studio ve komut satırı son üretimi aynı onaylı sürüme bağlasın. Eski çıktıları güncel diye gösterme.
- Her görev girdisinin sürümünü, sonucunu ve hata nedenini kaydetsin. Düzeltmeden sonra etkilenen ilk görevden devam et.

## 3. Kamera yolunu kur ve denetle

1. Zemin kattaki dış kapıyı veya geçidi seç. Dört cepheden yaklaşım için bütün katları ortak bir eksene dönüştür. Sonucu kaynak koordinatlarına geri taşı.
2. Geçilebilen oda bağlantılarını çıkar. Pencereyi engel say. Kamera yüksekliğindeki engelleri kamera yarıçapı kadar genişletip boş alanda A* ile yol ara.
3. Yolu sadeleştirip dönüşleri yumuşat. Duvar kalınlığı, kasa, eşik ve kapı üstünü her parça boyunca yeniden denetle. Yol yoksa hangi geçidin dar kaldığını bildir.
4. `blend_tour.draw_path` içindeki dış yaklaşmayı da kapsa. Mevcut 360 karelik turda tanımlı iç rota 238. karede başlıyor.
5. Hareketli kapı kanadını, yerleşen mobilyayı ve kameranın yakın kırpma düzlemini aynı zaman çizelgesinde denetle. İki kare arasında taranan hacmi de kontrol et.
6. Yaklaşma, kapıdan geçiş, en dar dönüş ve son bakış karelerini incelemeye sun. Kullanıcı bu sürümü onaylayınca tam çekimi başlat.

## 4. Giderilen hataların yeniden ortaya çıkmasını önle

[Geometri testleri](../tests/test_plan_preflight.py), [komut satırı denetimleri](../tests/test_showcase.py) ve [Studio testleri](../tests/test_studio_tour.py) bu dört durumu kapsar. Orta sütun eski sürümün davranışını gösterir. İndisler sıfırdan başlar.

| Deneme | Düzeltme öncesi gözlem | Düzeltmenin kabul koşulu |
| --- | --- | --- |
| Kısa duvar | `vision._rooms` için 1000 × 400 piksel kapalı çevre kur. Düşey çizgiyi (200, 50) ile (200, 400), yatayı (200, 100) ile (1000, 100) arasına koy. `_joins(line, line, bridge)` aynı çizgiyi sınadığı için iki oda çıkıyor. | 55 piksel bağlama sınırında komşu çizgiyle karşılaştır. Oda hesabında üç oda bulunmalı, özgün boşluk düzenlenebilir kalmalı. |
| Dolap | `adviser._apply` ile `floor=0, room=3, op=item, kind=cabinet, rotation=0, rect=[7.57,7.22,0.65,0.52]` işlemini öner. Nesne sayısı 23’ten 24’e çıkıyor. `inspect` ve `validate_tour` geçiyor. | `draw_path` zamanlaması ve dolap ölçüleriyle hesaplanan 269–276. karelerde kamera dolabın içinde. Çakışmayı bildir ve yeni rota doğrulanana kadar çekimi durdur. |
| Pencere | `floors[0].openings[4]` için `kind=window` ve `sill=0.4` ver. `inspect` uyarı vermiyor, `validate_tour` girişi reddediyor. | Her iki denetim de aynı geçersiz girişe işaret etmeli. Blender başlamamalı. |
| Eski sürüm | Dolap eklenen kopyanın özetini özgün planla `--revision` olarak ver. `render` ve `motion` sürüm farkını yakalıyor. `tour` seçeneği tanımıyor. | Tur ve Studio da sürüm farkını üretimden önce açıklamalı. Eski öneriyi kabul etmek güncel planı değiştirmemeli. |

## 5. Bağımsız örnek ve teslim ölçütleri

- Avlu’dan türetilmemiş, yandan girişli, dar koridorlu ve L biçimli ikinci bir plan hazırla. Referans ölçüleri, kapı listesini ve beklenen oda bağlantılarını okuyucudan bağımsız kaydet.
- Aynı örneğin PNG, DXF ve IFC sürümlerini ayrı ayrı içe aktar. Otomatik taslak hatalarını ve gereken kullanıcı düzeltmelerini ayrı say.
- Önerilen ilk hedef, bağımsız kontrol ölçüsünde en fazla %1 sapma. Doğrulama sonunda kat sayısı, açıklık türleri ve tüm oda bağlantıları referansla eşleşmeli.
- Geçerli yolda sıfır çakışma bekle. Koridoru kapatarak denemeyi tekrarla. Geçiş kalmadığında sistem engeli göstermeli ve tam çekimi başlatmamalı.
- Mevcut 360 karelik tur, 120 karelik bahçe çekimi ve 144 karelik klip korunsun. İsteğe bağlı yeni `showcase` modu 25 saniye ve 600 kare olsun.
- Her modda 24 kare/sn, tam kare sayısı, seçilen çözünürlük ve tüm karelerin okunabilirliği doğrulansın. Beklenmedik donma, boş kare veya kapanan görüş incelemeye ayrılsın. Kamera 529–600 arasında bilerek sabit tutulur. Bu bölümde konum değişmemesi hata sayılmasın.
- Tanılama ile son üretimi ayrı kaydet. Başarısız işi teslim listesine alma. YouTube için doğrulanmış 3B klibi FC Youtube Editör’e kaynak olarak aktar. Ses, yazı, birleştirme ve son kontroller motor zincirinde kalsın.

## Araç ve lisans kararları

- Mevcut [OpenCV 4.5 ve üzeri](https://opencv.org/license/) Apache-2.0 lisanslı. Çizgi arama ve hizalamada kullan. [Python paketleme betikleri MIT, dağıtımdaki FFmpeg LGPLv2.1](https://github.com/opencv/opencv-python#licensing).
- DXF için [ezdxf MIT](https://github.com/mozman/ezdxf/blob/master/LICENSE) seç. [Belge birimini ve blok ölçeklerini](https://ezdxf.readthedocs.io/en/stable/concepts/units.html) ayrı denetle. Birimsiz çizimde referans ölçü iste.
- IFC için [IfcOpenShell Python LGPL-3.0-or-later](https://github.com/IfcOpenShell/IfcOpenShell#contents) isteğe bağlı olsun. [Açıklıklar uygulanmış geometriyi](https://docs.ifcopenshell.org/ifcopenshell-python/geometry_processing.html) ikinci kez kesme.
- Karmaşık çok katlı dolaşım gerektiğinde [Recast ve Detour zlib](https://github.com/recastnavigation/recastnavigation) değerlendirilebilir. [Geçiş genişliği ve yüksekliği](https://recastnav.com/structrcConfig.html) yanında hareketli nesne kontrolünü koru.
- Bu dört araçla önerilen işlemler hazır model ağırlığı veya eğitim kümesi gerektirmiyor. İsteğe bağlı yerel modelin lisansını ayrıca kaydet.
- CubiCasa5K’yı varsayılan pakete alma. [Depo lisansı CC BY-NC 4.0](https://github.com/CubiCasa/CubiCasa5k/blob/master/LICENSE), [veri kümesi CC BY-NC-SA 4.0](https://zenodo.org/records/2613548/export/json). [Model ağırlıkları](https://github.com/CubiCasa/CubiCasa5k#evaluation) için ayrı ticari izin doğrulanamadı.
