# PlanFilm’de 25 saniyelik mimari tur

`--showcase` seçildiğinde kamera çizimden salona tek çekimde ilerler. Çatı arkadan öne kapanır, koltuklar ilk göründükleri anda gerçek boyutlarındadır. İzleyici tamamlanmış salonu beş saniye görür.

[Tur sözleşmesi](contract.txt) çıktı alanlarını ve Studio bağlantılarını anlatır. [Zamanlama](../planfilm/building/showcase.py) kamera, model ve olay listesi için ortaktır.

## 15 saniyelik turla karşılaştırma

- [Avlu](../examples/avlu.json) tek katlıdır. [Tur kurulumu](../planfilm/blend_tour.py) 120. karede (4,96 sn) çatı levhasının tamamını son konumunun 32 cm üstünde gösterir. Oda tavanları ve ışıklar da bu karede açılır. Sonraki 15 karede levha aşağı iner.
- [Eşya hareketi](../planfilm/blend_assembly.py) koltukları sıfıra yakın ölçekten büyütür. Avlu’da 12,85 saniyeye denk gelen 309. karede iki koltuğun doğrusal ölçekleri yaklaşık %72 ve %62’dir.
- Son bitki 329. karede yerini bulur. Tam salon için 360. kareye kadar 32 kare, yaklaşık 1,33 saniye kalır. Bu değerler mevcut kodun zamanlamasından hesaplandı.

## Tek çekimin zaman çizgisi

24 kare/sn hızda 600 kare tam 25 saniye sürer. Aralıkların iki ucu dahildir. İlk karenin zamanı sıfırdır. Bir karenin saniye karşılığı `(kare − 1) / 24` olur.

| Kareler | Süre | Görüntü ve hareket |
| --- | --- | --- |
| 1–48 | 2 sn | Planda 36 mm ile yavaşça yaklaş. Taslakta çizgiler için 32 örnek kullan. |
| 49–144 | 4 sn | Duvarları yükselt. Kamera çapraza geçerken katları ve açıklıkları sırayla göster. |
| 145–192 | 2 sn | Çatıyı bahçeden girişe doğru kapat. Çatı kenarı kadrajdayken 30 mm’ye ulaş. |
| 193–288 | 4 sn | Ağaçlar ve çalılar belirirken zemin kâğıdını yavaşça saydamlaştır. Kamerayı giriş eksenine döndür. |
| 289–384 | 4 sn | Göz hizasına in. Kapıya yaklaşırken 23 mm’ye geç ve kanadı aç. |
| 385–432 | 2 sn | Eşikten doğrulanmış rota boyunca geç. Bakışı kademeli olarak salona çevir. |
| 433–480 | 2 sn | Koltukları, sehpayı ve bitkiyi sırayla yerlerine oturt. |
| 481–600 | 5 sn | Salon tamamlanmış halde kalsın. 481–528’de çok yavaş yaklaş. 529–600’de kamerayı sabitle. |

Kamera, yapı ve eşyalar aynı kare numarasından hesaplanır. [Sagrada Família’nın çekim çizelgesi](https://github.com/krishnerkar/sagrada-familia/blob/main/work/README.md) kare ile film zamanı eşlemesine, [Display Anatomy](https://github.com/potatoesareathing/display-anatomy) tek zaman çizgisinden yönetilen parçalara örnektir.
Grubun bitişi, en geç tamamlanan parçanın son karesidir. [Manim’in zamanlama hesabı](https://github.com/ManimCommunity/manim/blob/main/manim/animation/composition.py#L112-L169) bu kuralı gösterir.
Bu örnekler yöntem kaynağıdır. Uygulama mevcut Blender araçlarıyla yapılır. Harici kod veya model alınmaz. [Sagrada’daki kaynakların kullanım koşulları](https://github.com/krishnerkar/sagrada-familia/blob/main/CREDITS.md) ayrı ayrı belirtilmiştir.

## Katlar ve çatı

[Yapı üreticisi](../planfilm/blend_showcase_build.py) her katı kendi kotunda kurar. [Avlu](../examples/avlu.json) için 49–132 arasında duvarlar yükselir. Doğramalar ve camlar 133–144 arasında oturur. İki katlı örnekte zemin kat 49–96, üst kat 97–144 aralığında kurulur. Alt kat tavanı ve üst kat döşemesi aynı çizgiyi izler. Merdiven boşluğu korunur.

[Çatı](../planfilm/building/blend_facade.py) bitişik odaların üzerini örter ve açık terasları dışarıda bırakır. Blender’da şekil anahtarı (Shape Key) her levhanın yalnızca ön kenarını ilerletir. Arka kenar sabit kalır. Ana levha 145–186 boyunca kapanır. Saçaklar altı kare gecikmeyle 192’ye kadar gelir. Spotlar tavan altına gelince görünür ve aydınlatma on karede hedef güce ulaşır.

## Zeminden bahçeye geçiş

Çatı tamamlanıncaya kadar çizim kâğıdı evin altında sabit kalır. Duvarlar yükselirken zemin gün ışığını ve gölgeleri almaya başlar. Ağaçlar ve çalılar görünürken 201–236 arasında kâğıt saydamlaşır. 236. karede kâğıt sahneden kalkar. Zemini yana taşıma hareketi yoktur. Bu değişiklik yalnızca 25 saniyelik sunumda uygulanır.

## Kamera, kapı ve salon

- [Kamera](../planfilm/camera/showcase_camera.py) 385. karede `tour.path` başlangıcına ilk parçayla aynı yönde ve hızda ulaşır. İçeride yol köşelerini kesmeden kat edilen mesafeye göre ilerler. [Rota denetimi](../planfilm/camera/tour.py) kameranın merkezini izler. Dış yaklaşma, yakın kırpma düzlemi ve kapı hareketini ayrıca kontrol edin.
- Uygun boyuttaki kapı kanadı 345–383 arasında 90° açılır. Açık geçitte kanat yoktur. 385. kareden sonra 23 mm odak uzaklığı korunur. Kamera `tour.target` yönüne döner. 481–528 arası son parçanın en çok 10 cm’sine ayrılır. 529–600’de konum, bakış, netlik mesafesi ve pozlama sabittir.
- [Salon eşyaları](../planfilm/blend_showcase_room.py) ilk göründüklerinde gerçek boyuttadır. Her eşyanın parçaları aynı `item_id` ile hareket eder. Salon koltukları, sandalyeler, sehpa ve bitkiler 433–480 aralığında yerleşir. Gruplar arasında uzak olan önce hareket eder. Koltuk minderleri ve dikişleri beraber hafifçe oturur.
- Her eşya için 12 cm, 8,5 cm ve 6 cm hareket dört yönde denenir. Duvar, eşya ve kamera yolunun çevresindeki dikdörtgenler boyunca yeterli yer yoksa eşya son konumunda sabit kalır. Bu yöntem köşegen yollarda hareketi gereğinden fazla sınırlayabilir. Halı sabittir. Kumaş simülasyonu kullanılmaz.

## Blender içinde kontrol

Aşağıdaki komut örnek sahneyi bellekte kurar. Görüntü üretmez ve açık bir Blender oturumunu değiştirmez.

```sh
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/check_showcase.py -- --plan examples/avlu.json
```

[Kontrol](../tools/check_showcase.py) hareket edebilen salon eşyaları bulunan örnekler içindir. 144–192 aralığında her levhanın alanını ve görünürlük anahtarını inceler. Tek karede kapanan alanın oranı Avlu’da en çok %3,66, iki katlı denemede %4,13 ölçüldü. Kâğıdın kaymadığı, çatı aşamasında çimi örttüğü ve bahçeyi kademeli gösterdiği kontrol edilir. Mobilya ölçeği ve konumu seçili karelerde, kamera ve pozlama son 72 karenin tamamında kontrol edilir. Kadraj ve kapı teması için görüntüyü ayrıca izleyin.

## Kabul ve geri dönüş

- Avlu’da sabit üst görünümde 144–193 arasındaki her kareyi karşılaştır. Tek karede yeni kapanan alan toplam çatının %6’sını aşmasın. İki katlı örnekte alt tavan zamanında kapansın ve açık terasın üstü boş kalsın.
- Kapı ve salon geçişini kare kare izle. Kamera, yakın kırpma düzlemi ve hareketli kanat duvar ya da eşyaları kesmesin. Girişte ani yön veya hız değişimi görülmesin.
- Koltuk grubunun ölçeği her eksende 1 ± 0,001 olsun. 480. karede eşya konumları plandaki hedefe en fazla 1 mm uzakta olsun. Son 120 karede eşya hareketi, son 72 karede kamera hareketi olmasın.
- Varsayılan tur 360, bahçe çekimi 120, izometrik kurulum 144 kare kalsın. Yeni seçenekte hata olursa eksik klibi yayımlama. Önceki kayıtları koru ve 15 saniyelik turu kullanılabilir bırak.
