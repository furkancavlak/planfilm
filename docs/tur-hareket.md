# PlanFilm’de 25 saniyelik mimari tur

**Öneri** — `showcase` seçildiğinde kamera çizimden salona tek çekimde ilerler. Çatı arkadan öne kapanır, koltuklar ilk göründükleri anda gerçek boyutlarındadır. İzleyici tamamlanmış salonu beş saniye görür.

Bu belge, `--showcase` seçeneğini eklemek için bir uygulama planıdır. Geliştirme tamamlanana kadar mevcut [tur sözleşmesi](contract.txt) geçerlidir.

## Mevcut harekette sorun nerede?

- [Avlu](../examples/avlu.json) tek katlıdır. [Tur kurulumu](../planfilm/blend_tour.py) 120. karede (4,96 sn) çatı levhasının tamamını son konumunun 32 cm üstünde gösterir. Oda tavanları ve ışıklar da bu karede açılır. Sonraki 15 karede levha aşağı iner.
- [Eşya hareketi](../planfilm/blend_assembly.py) koltukları sıfıra yakın ölçekten büyütür. Avlu’da 12,85 saniyeye denk gelen 309. karede iki koltuğun doğrusal ölçekleri yaklaşık %72 ve %62’dir.
- Son bitki 329. karede yerini bulur. Tam salon için 360. kareye kadar 32 kare, yaklaşık 1,33 saniye kalır. Bu değerler mevcut kodun zamanlamasından hesaplandı.

## Tek çekimin zaman çizgisi

24 kare/sn hızda 600 kare tam 25 saniye sürer. Aralıkların iki ucu dahildir. İlk karenin zamanı sıfırdır. Bir karenin saniye karşılığı `(kare − 1) / 24` olur.

| Kareler | Süre | Görüntü ve hareket |
| --- | --- | --- |
| 1–48 | 2 sn | Planı tepeden göster. 36 mm odak uzaklığında çizgileri okumak için zaman bırak. |
| 49–144 | 4 sn | Duvarları yükselt. Kamera çapraza geçerken katları ve açıklıkları sırayla göster. |
| 145–192 | 2 sn | Çatıyı bahçeden girişe doğru kapat. Çatı kenarı kadrajdayken 30 mm’ye ulaş. |
| 193–288 | 4 sn | Cephe ile bahçeyi birlikte göster. Kamerayı giriş eksenine döndür. |
| 289–384 | 4 sn | Göz hizasına in. Kapıya yaklaşırken 23 mm’ye geç ve kanadı aç. |
| 385–432 | 2 sn | Eşikten doğrulanmış rota boyunca geç. Bakışı kademeli olarak salona çevir. |
| 433–480 | 2 sn | Koltukları, sehpayı ve bitkiyi sırayla yerlerine oturt. |
| 481–600 | 5 sn | Salon tamamlanmış halde kalsın. 481–528’de çok yavaş yaklaş. 529–600’de kamerayı sabitle. |

Kamera, yapı ve eşyalar aynı kare numarasından hesaplanır. [Sagrada Família’nın çekim çizelgesi](https://github.com/krishnerkar/sagrada-familia/blob/main/work/README.md) kare ile film zamanı eşlemesine, [Display Anatomy](https://github.com/potatoesareathing/display-anatomy) tek zaman çizgisinden yönetilen parçalara örnektir.
Grubun bitişi, en geç tamamlanan parçanın son karesidir. [Manim’in zamanlama hesabı](https://github.com/ManimCommunity/manim/blob/main/manim/animation/composition.py#L112-L169) bu kuralı gösterir.
Bu örnekler yöntem kaynağıdır. Uygulama mevcut Blender araçlarıyla yapılır. Harici kod veya model alınmaz. [Sagrada’daki kaynakların kullanım koşulları](https://github.com/krishnerkar/sagrada-familia/blob/main/CREDITS.md) ayrı ayrı belirtilmiştir.

## Katlar ve çatı

**Avlu.** [Cephe üreticisi](../planfilm/blend_facade.py) bitişik odaları birleştirdiği için çatı tek bir 12 × 8 m dikdörtgene dönüşür. Duvarlar 49–132’de yükselsin. Doğramalar ve camlar 133–144’te yerine otursun.

1. Çatı levhası ile üst kaplamayı saçaklardan ayır. [İç aydınlatma](../planfilm/blend_lighting.py) kurulurken tavanları, spotları ve alan ışıklarını oda bazında kaydet.
2. 145–186’da görünmez bir kutunun ön kenarını planda artan Y yönünde, Blender’da eksi Y yönünde ilerlet. [Blender 4.5 Boolean INTERSECT](https://docs.blender.org/api/4.5/bpy.types.BooleanModifier.html) ile levha ve tavanların yalnız kutu içinde kalan kısmını göster. Dokuları sabit tut.
3. Saçaklar kapanma çizgisini 4–6 kare geriden izlesin. Spotlar bağlı oldukları tavanın altında belirsin. Oda kapanırken ışık gücü 8–12 karede hedefe çıksın. Son saçak 192. karede tamamlansın.

**İki katlı yapı.** 49–96’da zemin katı, 97–144’te üst katı kur. Alt tavanı üst kat döşemesiyle eşleştir. 145–192 yalnız en üst çatıyı kapatsın. Her katın kendi sınırlarını kullan. Merdiven boşluklarını ve açık terasları koru.

**Alternatif.** Kesişim işlemi kenarda titreşim yaratırsa veya taslağı fazla yavaşlatırsa her çatı açıklığını 4–6 panele böl. Her paneli arka kenarından öne doğru aç. Bitişik kenarlarda ışık sızıntısını ve doku sürekliliğini kontrol et.

## Kamera, kapı ve salon

- [Rota denetimini](../planfilm/tour.py) koru. Dışarıdan yaklaşırken 385. karede `tour.path` başlangıcına ilk parçayla aynı yönde ve hızda ulaş. Yolun köşelerini kesmeden kat edilen mesafeye göre ilerle. Eşik geçişini ilk 48 giriş karesine sığdır.
- Avlu’da [kapı kanadı](../planfilm/blend_facade.py) 345–383 arasında 90° açılsın. Diğer planlarda kamera eşiğe 30 cm yaklaştığında kapı tamamen açık olsun. Gerektiğinde açılışın başlangıcını ve bitişini birlikte erkene al. Açık geçitte kanat üretme.
- 385. kareden sonra odak uzaklığını 23 mm’de tut. Bakışı `tour.target` yönüne yumuşakça döndür. Avlu’da doğrulanmış son rota parçasının son 10 cm’sini 481–528’e ayır. Daha kısa parçada kalan güvenli mesafeyi kullan.
- 529–600’de konum, bakış, odak uzaklığı, netlik mesafesi ve pozlama sabit kalsın. Kamerayı son rota noktasının ötesine taşıma.
- Halı ilk koltuk ayağı görünmeden açılmış olsun. Koltuk parçalarını `item_id` ile grupla ve [ebeveyn dönüşümünde dünya konumunu koru](https://docs.blender.org/manual/en/5.4/scene_layout/object/editing/parent.html). Pencereden görülebilen eşyaları da ilk görünüşten önce gerçek ölçekte hazırla.
- 433–480’de uzak koltuk, yakın koltuk, sehpa ve bitki 5–6 kare arayla harekete başlasın. Yeterli boşluk varsa her biri zeminde 6–12 cm kayıp yavaşça dursun. Duvarla, başka bir eşyayla veya kamera rotasıyla çakışacak parçayı doğrudan son konumuna koy.

**İkinci deneme.** Boş odadan döşenmiş odaya geçişi daha belirgin kılmak için halıyı kenarından açan bir eğrilik kontrolü ve minderin oturduğu anda kısa bir sıkışma dene. Doku ölçeği ve halı kenarının uzunluğu sabit kalsın. Koltuk ayağı halının hareketli kısmına basmasın. Yastık oturma yüzeyini delerse hareketi azalt. Kamera salona girerken yerleşim zaten camdan görünüyorsa bu numarayı o planda kullanma.

## Uygulama sırası

1. `showcase` için kare aralıklarını tek yerde tanımla. [Komut satırında](../planfilm/__main__.py) `--showcase` ve `--exterior` birlikte seçilirse Blender başlamadan hata ver. Seçim kaynak plana yazılmasın.
2. [Motor](../planfilm/engine.py) seçimi yalnız istendiğinde Blender’a iletsin. Çıktıyı 600 kare ve 24 kare/sn ile doğrulasın. Klip süresini kare sayısından hesapla. `seconds` üretimin ne kadar sürdüğünü gösterir.
3. [Tur sahnesinde](../planfilm/blend_tour.py) önce kat ve çatıyı, sonra kamera ve kapıyı, son olarak eşyaları zamanla. Altı saniyelik kurulumun ortak hareket yordamını koru.
4. [Studio](../planfilm/studio.py) kayıt eşlemesinde ve [arayüzde](../web/app.js) iki turu ayrı tut. Aynı planın 15 ve 25 saniyelik sürümleri birlikte açılabilsin. Sözleşme ile [tur](../tests/test_tour.py) ve [Studio](../tests/test_studio_tour.py) testlerini birlikte güncelle.
5. Önce Avlu’da, ardından iki katlı ve açık teraslı bir deneme planında düşük çözünürlüklü kare dizisini incele. Kontroller geçince tam turu üret.

## Kabul ve geri dönüş

- Avlu’da sabit üst görünümde 144–193 arasındaki her kareyi karşılaştır. Tek karede yeni kapanan alan toplam çatının %6’sını aşmasın. İki katlı örnekte alt tavan zamanında kapansın ve açık terasın üstü boş kalsın.
- Kapı ve salon geçişini kare kare izle. Kamera, yakın kırpma düzlemi ve hareketli kanat duvar ya da eşyaları kesmesin. Girişte ani yön veya hız değişimi görülmesin.
- Koltuk grubunun ölçeği her eksende 1 ± 0,001 olsun. 480. karede eşya konumları plandaki hedefe en fazla 1 mm uzakta olsun. Son 120 karede eşya hareketi, son 72 karede kamera hareketi olmasın.
- Varsayılan tur 360, bahçe çekimi 120, izometrik kurulum 144 kare kalsın. Yeni seçenekte hata olursa eksik klibi yayımlama. Önceki kayıtları koru ve 15 saniyelik turu kullanılabilir bırak.
