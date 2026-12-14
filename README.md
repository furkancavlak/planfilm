# PlanFilm

> **Kullanım şartı:** Kullanmak, kodu alıp geliştirmek ve üstüne kendi işini yapmak serbest. Alıp "ben yaptım"
> diye sahiplenmek, kendi sisteminmiş gibi tanıtmak yasak. Video çekerken ya da paylaşırken kaynağı göster:
> PlanFilm, Furkan Cavlak, https://github.com/furkancavlak/planfilm (ayrıntı `LICENSE` dosyasında).

PlanFilm bir kat planını tarayıcıda düzeltip Blender ile görselleştirmeye yarar. Yerel çalışır. İlk deneme için `examples/avlu.json` hazır gelir. Aşağıdaki iki görüntü bu örnekten, isteğe bağlı doku paketiyle üretildi.

![Avlu örnek dairesinin salonu](docs/example-interior.png)

## İlk çalıştırma

Python 3.11 veya üzeri ve render için Blender 4.5 LTS gerekir. Blender komut satırından bulunamıyorsa `PLANFILM_BLENDER` ortam değişkenine çalıştırılabilir dosyanın tam yolunu yazın. Windows'ta `start.cmd` bağımlılıkları kontrol edip stüdyoyu açar. Diğer sistemlerde veya sanal ortamda şu komutları proje kökünde çalıştırın.

```sh
python -m pip install -r requirements.txt
python -m planfilm doctor
python -m planfilm studio --open
```

Tarayıcıda `http://127.0.0.1:8848/` açılır. Her yeni proje için ayrı klasör seçebilirsiniz. Örneğin `python -m planfilm studio --workspace local/ev2 --port 8849 --open`. Planı değiştirmeden önce saklamak istediğiniz sürümü ve çıktıları dışarı alın.

## Dokular ve ışık

İlk kurulumda yerleşik malzemeler kullanılır. Örnekteki ahşap, taş, sıva, kumaş, halı ve gün ışığı için [Poly Haven](https://polyhaven.com/) CC0 paketini bir kez indirin. Yaklaşık 71 MB veri `local/materials` altında tutulur. Araç her dosyanın SHA-256 özetini denetler. Özel malzemeler için `PLANFILM_MATERIALS` kullanılabilir.

```sh
python tools/fetch_materials.py --list
python tools/fetch_materials.py --install
python tools/fetch_materials.py --check
```

**Sinematik** kalite iç mekânda yandan gelen güneşi, cam yansımalarını ve kamera hareketiyle değişen netliği kullanır. [Autumn Forest 04](https://polyhaven.com/a/autumn_forest_04) panoraması ışık ve yansımalar için temsili bir çevredir. Paketin eski sürümü kuruluysa `python tools/fetch_materials.py --install cinema` ile yalnızca 4K panoramayı ekleyin. Panorama yoksa mevcut gün ışığı ya da yerleşik gökyüzü kullanılır. Render sırasında dosya indirilmez.

## Çizimden sunuma

1. JPG veya PNG yükleyin. Ölçek için en geniş katın gerçek enini metre olarak girin. Hazır PlanFilm JSON da kullanılabilir.
2. Kaynak çizimi açıp duvarları, açıklıkları, odaları ve merdivenleri kat kat karşılaştırın. Tarayıcı yatay ve dikey duvarları arar. Ölçü çizgileri ve mobilyalar duvar sanılabilir. Otomatik sonuç bir taslaktır.
3. İsterseniz yerel Ollama üzerinden yerleşim önerisi alın. Öneri mevcut planı ve varsa kaynak görseli yerel model servisine iletir. Oda türü ve adı, eşya ve kamera önerilerini inceleyip kabul veya reddedin. Duvar ve açıklık değişikliklerini siz yaparsınız.
4. Üstten, izometrik veya iç mekân görünümünü seçin. Önce taslakla kadrajı kontrol edin. Yüksek kalite 1920 piksel genişliğinde çıktı verir. Sinematik iç mekân görüntüsü 2304 × 1440 piksel ve en fazla 128 örnektir. BLEND sahnesi dokuları saklar. GLB sadeleştirilmiş malzemelerle taşınabilir önizleme verir.
5. Kamera hareketini veya izometrik kurulum animasyonunu seçin. Yüksek ve Sinematik kalitede MP4 klip 6 saniye, 24 kare/sn ve 1280 × 720 boyutundadır. Sinematik klipte kare başına örnek sayısı 8’den 32’ye çıkar. Kurulum sırası görsel sunum içindir.

![Aynı dairenin izometrik görünümü](docs/example-iso.png)

Aynı planı ve kamerayı koruyup yeni bir iç mekân görüntüsü aldığınızda **Önce / sonra** düğmesiyle iki Blender çıktısını karşılaştırabilirsiniz. 1× düğmesiyle 2× veya 4× büyütün. Görüntüyü sürükleyerek dikiş, ahşap damarı ve yansıma gibi ayrıntılara bakın.

Ayrı bir yakın plan için proje JSON’unun bir kopyasında katın `camera` değerini değiştirin. Göz ve hedef konumlarını metreyle girin. Örneğin Avlu sahnesinde `"camera": {"eye": [4.42, 6.12, 1.05], "target": [1.92, 5.45, 0.68], "lens": 37}` ile koltuğa odaklanabilirsiniz. Yeni PNG’yi stüdyodaki ana iç mekân görüntüsünün yanına aynı kök adla, sonuna `-detail.png` ekleyerek kaydedin. Sayfayı yenilediğinizde **Detay** sekmesi görünür.

Fotoğraf karşılaştırması dışarıda hazırlanmış ikinci bir görüntü gerektirir. Stüdyoda dosya seçin veya PNG çıktısının yanında aynı kök ada `-photo.png` ekleyin. Bu özellik görsel üretmez. Dışarıda işlenmiş karelerde manzara, eşya ve mimari ayrıntılar değişebilir. Cephe, yükseklik ve malzeme bilgisi eksikse sonuç bir tasarım yorumudur. Ölçüleri uygulama öncesinde mimari projeden doğrulayın.

## Plandan odaya kesintisiz yürüyüş

**Yürüyüş** tek kamerayla çekilir. İlk 48 karede zemin kat planını görürsünüz. Katlar yükselir, çatı kapanır ve kamera bahçeden giriş kapısına yaklaşır. Kamera `tour.path` boyunca içeri girip 684. karede (28,5 saniye) giriş yolunu tamamlar. Ardından sizin belirlediğiniz noktalar arasında kesintisiz ilerler.

Denemek için [Avlu planını](examples/avlu.json) `local/avlu-walk.json` adıyla kopyalayın. Kopyadaki `tour` nesnesinde `entry`, `path` ve `target` alanlarını koruyun. Aynı nesneye `walk` alanını ekleyip aşağıdaki listeyi bu alana atayın.

```json
[
  {"frames": 72, "eye": [6.34, 6.76, 1.5], "yaw": -58, "pitch": -4, "label": "Salon", "floor": 0, "room": 1},
  {"frames": 60, "eye": [6.4, 5.8, 1.46], "yaw": -65, "pitch": -7}
]
```

İlk `eye`, giriş yolunun son noktasıyla aynı olmalı. Burada kamera önce 72 kare boyunca yerinde yön değiştirir, sonra 60 karede salonda ilerler. Çekim 24 kare/sn hızında toplam **816 kare, 34 saniye** sürer.

**Studio’da** düzenlediğiniz JSON’u yükleyin. Zemin katta **İç mekân → Taslak → Plandan yürüyüşe** seçin. Düğme yalnızca `tour.walk` listesi doluysa görünür. Birden çok çıktı varsa **Yürüyüş** sekmesini açın. Videonun altındaki **Plandan seç** düğmesine basıp kat planında salonun numarasına dokunun. Menü ve oklarla diğer bölümlere geçin. **Zaman çizelgesi** bölüm aralıklarını JSON olarak indirir.

**Komut satırında** aynı kopyadan sessiz MP4 üretmek için proje kökünde çalıştırın.

```sh
python -m planfilm tour local/avlu-walk.json --walk --quality draft --out local/out
```

Kendi rotanızı hazırlarken şu kuralları izleyin.

- Her katta en az bir oda bulunmalı. Yürüyüş için 2–200 nokta girin. `frames` o noktaya ulaşmak için ayrılan 4–480 kareyi belirtir. Açılıştan sonraki adımların toplamı en fazla 5760 kare (4 dakika) olabilir.
- `eye` metre cinsinden [x, y, z] konumudur. Yüksekliği zemin katın tabanından ölçün. `yaw` yatay dönüşü, `pitch` yukarı veya aşağı bakışı derece cinsinden belirler. İlk noktaya ve her yeni bölümün başına `label` ekleyin. Planda seçilebilen bir bölüm için aynı noktaya sıfırdan başlayan `floor` ve `room` numaralarını birlikte yazın.
- Kamerayı odalar arasında açık kapı veya geçitten yönlendirin. Üst kata çıkarken basamakları izleyin. Ara döşemeyi geçerken üst kat planında `stairs` olarak işaretlenen merdiven boşluğunu kullanın. Sahanlığa ve dönüşlere ara noktalar ekleyin. Motor yürüyüş boyunca kamera merkezinin duvarlara, pencere ve kapı kasalarına, döşemelere, dolaplara ve bazı yüksek eşyalara göre konumunu denetler. Bu kontrol tüm hareket boyunca çarpışmasız geçişi garanti etmez. Taslakta özellikle kapı kanadını, merdiven tavanını ve mobilya kenarlarını kontrol edin.

## Bahçeden üst kata keşif turu

Zemin katta **İç mekân → Keşif turu** seçin. Çekim bittikten sonra videonun altındaki menüden doğrudan bir odaya geçebilirsiniz. **Plandan seç** düğmesiyle katı açıp plandaki bir çekim numarasına tıklayabilirsiniz. Oklarla komşu bölümleri seçin. **Zaman çizelgesi** bölüm adlarını ve kare aralıklarını JSON olarak indirir.

Keşif turu evi tamamlanmış haliyle gösterir. Kamera girişte plandaki rotayı izler. Her odada kısa bir kaydırma yapar, konum değiştirirken yeni bir çekime keser. Bahçe, cephe ve varsa yansıma havuzu aynı 3B ortamda üretilir. Havuz, giriş yolunun yanına yeterli alan olduğunda eklenen bir peyzaj önerisidir. Planda ölçülmüş bir yüzme havuzunu temsil etmez.

Çekim sayısı plana göre değişir. Motor en fazla 24 çekimi katlar arasında paylaştırır. Örnek Avlu planı 9 bölüm ve 25,5 saniyedir. Aynı katta aynı isim ve türdeki hücrelerin en büyüğünü kullanır. Dar geçitler, 6 m² altındaki odalar, kısa kenarı 2,1 m altındaki alanlar, küvetsiz banyolar ve güvenli bir kamera kaydırması bulunamayan alanlar atlanabilir. Bağımsız çekimlerde duvarlar ve bazı yüksek eşyalar kontrol edilir. Yeni bir çizimde önce taslak alın ve her bölümün başı ile sonunu gözden geçirin.

## Plandan salona 25 saniyelik sunum

Örnek projede zemin katı ve **İç mekân** görünümünü seçin. Önce **Taslak** kalitede **25 sn sunum turu** düğmesine basın. Çekim bitince videonun altındaki bölüm adlarıyla istediğiniz ana atlayabilir, **Zaman çizelgesi** ile hareketlerin kare numaralarını indirebilirsiniz.

| Studio seçimi | Komut seçeneği | Kayıt bağlantısının sonu | Kare |
| --- | --- | --- | ---: |
| Plandan yürüyüşe | `--walk` | `#1/interior/walk` | 684 + rota kareleri |
| Keşif turu | `--explore` | `#1/interior/explore` | Plana göre |
| 25 sn sunum turu | `--showcase` | `#1/interior/showcase` | 600 |
| 15 sn villa turu | Varsayılan | `#1/interior/tour` | 360 |
| 5 sn bahçe çekimi | `--exterior` | `#1/interior/exterior` | 120 |

Beş çekim ve 6 saniyelik kamera klibi aynı plan sürümünde ayrı saklanır. İki sekmeden çalışıyorsanız eski sekme yeni kaydı değiştiremez. Sürüm uyarısı alırsanız yerel değişiklikleri JSON olarak indirin ve sayfayı yenileyin.

```sh
python -m planfilm tour examples/avlu.json --explore --quality draft --out local/out
python -m planfilm tour examples/avlu.json --showcase --quality draft --out local/out
python -m planfilm tour examples/avlu.json --quality draft --out local/out
python -m planfilm tour examples/avlu.json --exterior --quality draft --out local/out
```

Blender zemin kat çizimini aynı plandaki duvarlardan, açıklıklardan ve eşyalardan üretir. Sunumda kamera plana yaklaşır. Katlar yükselir, çatı arkadan öne kapanır. Kamera bahçeden içeri geçer. Salon eşyaları ilk anda gerçek boyutlarındadır. Yer varsa 6–12 cm kayarak otururlar. Son 5 saniye boyunca salonu tamamlanmış halde görürsünüz. Son 3 saniyede kamera sabit kalır.

Her çekim 24 kare/sn, sessiz H.264 MP4 olarak üretilir. Taslak 960 × 540, yüksek kalite 1920 × 1080 çözünürlüktedir. Motor her kareyi okuyup boyutu ve görüntü içeriğini denetler.

Beş çekimde de arazi, ağaçlar ve çiçekler aynı 3B sahnededir. Ağaçların konumu katların sınırlarına göre belirlenir. Kamerayı hareket ettirdiğinizde yakın ve uzak bitkilerin birbirine göre konumu değişir. Gökyüzü ve ilkbahar bahçesi için harici bir arka plan dosyası gerekmez. Bağımsız iç mekân renderlarının ışık ayarları korunur.

Bahçe çekiminde kamera tamamlanmış evin önünde 44 derecelik bir yay çizerek alçalır. 120 karelik çekime stüdyo adresinde `#1/interior/exterior` ile erişebilirsiniz. Önce taslak alarak geniş parsellerde kadrajı ve bitkilerin görüşü kapatıp kapatmadığını kontrol edin.

Kendi planınızda `examples/avlu.json` içindeki `tour` alanını örnek alın. `entry` zemin katın `openings` dizisindeki kapının sıfırdan başlayan sıra numarasıdır. `path` dışarıdan içeriye metre cinsinden [x, y, z] noktaları, `target` son bakış noktasıdır. Yatay giriş duvarına planın altından yaklaşın. Rota elle verilir. JPG/PNG taraması otomatik rota çizmez. Rota eklendikten sonra JSON dosyasını stüdyoya yükleyebilirsiniz.

Duvar, açıklık ve dolap denetimi kamera merkezini izler. Diğer mobilyaları, kapı kanadını, objektifin görüş alanını ve dış yaklaşmayı taslakta gözden geçirin. Çatı, cephe, bahçe, ağaçlar, ışıklar, kapı kanadı ve yer varsa yansıma havuzu temsili tasarım öğeleridir. Parsel sınırı, kotlar ve gerçek peyzaj için vaziyet planını ayrıca doğrulayın.

## Geliştirme planı

[25 saniyelik turun yapım planı](docs/tur-yapim.md) çekim sırasını, iki bilgisayardaki denemeleri ve kabul ölçütlerini anlatır. [Hareket belgesinde](docs/tur-hareket.md) Blender sahnesini görüntü üretmeden denetleme komutu da var.

## Komut satırı

Kat numarası sıfırdan başlar. `inspect` ile alınan özeti `--revision` ile `render`, `motion` veya `tour` komutuna verirseniz plan değiştiğinde üretim durur. Kamera turu için `--assembly` seçeneğini kaldırın.

```sh
python -m planfilm inspect examples/avlu.json
python -m planfilm render examples/avlu.json --view interior --floor 0 --quality cinema --out local/out
python -m planfilm motion examples/avlu.json --view interior --floor 0 --quality cinema --out local/out
python -m planfilm motion examples/avlu.json --view iso --assembly --quality final --out local/out
```

Kendi çiziminizi `local/example.jpg` olarak kaydedip 12 yerine gerçek eni girin. İkinci komut isteğe bağlıdır ve ilgili görsel modelin Ollama'da kurulu olmasını gerektirir.

```sh
python -m planfilm trace local/example.jpg --width 12 --out local/draft.json
python -m planfilm advise local/draft.json --image local/example.jpg --model qwen3.5:2b --rounds 2 --out local/proposal.json
```

[Plan biçimi](docs/contract.txt) metre kullanır. Yerel çalışma dosyalarını `local/` altında tutun. Testleri `python -m unittest discover -s tests -v` ile çalıştırın.
