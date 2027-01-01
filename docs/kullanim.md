[English manual](manual.md) · [PlanFilm README sayfasına dön](../README.tr.md) · [English README](../README.md)

# PlanFilm

> **Lisans:** MIT. Kullanmak, değiştirmek, dağıtmak ve ticari işte kullanmak serbest; kopyalarda telif satırı
> ve lisans metni kalır (ayrıntı `LICENSE` dosyasında).

PlanFilm bir kat planını tarayıcıda düzeltip Blender ile görselleştirmeye yarar. Varsayılan akış yereldir. İsteğe bağlı model desteği, izninizle çizim görsellerini seçtiğiniz sağlayıcıya iletir. İlk deneme için `examples/avlu.json` hazır gelir. Aşağıdaki iki görüntü bu örnekten, isteğe bağlı doku paketiyle üretildi.

![Avlu örnek dairesinin salonu](example-interior.png)

## İlk çalıştırma

Python 3.11 veya üzeri ve render için Blender 4.5 LTS gerekir. Blender komut satırından bulunamıyorsa `PLANFILM_BLENDER` ortam değişkenine çalıştırılabilir dosyanın tam yolunu yazın. Windows’ta `start.cmd` proje klasörüne ayrı bir Python ortamı kurar ve Studio’yu açar. Sistem Blender’ı bulamazsa çalıştırılabilir dosyanın tam yolunu tek satır olarak `local/blender-path.txt` dosyasına da yazabilirsiniz. Diğer sistemlerde veya sanal ortamda şu komutları proje kökünde çalıştırın.

```sh
python -m pip install -r requirements.txt
python -m planfilm doctor
python -m planfilm studio --open
```

Tarayıcıda `http://127.0.0.1:8848/` açılır. Her yeni proje için ayrı klasör seçebilirsiniz. Örneğin `python -m planfilm studio --workspace local/ev2 --port 8849 --open`. Planı değiştirmeden önce saklamak istediğiniz sürümü ve çıktıları dışarı alın.

İlk açılışta Studio tarayıcı dili Türkçeyse Türkçe, diğer dillerde İngilizce açılır.
Üstteki **TR / EN** düğmesi iki sayfanın dilini değiştirir ve seçimi bu tarayıcıda saklar.
Dil değiştirirken çalışma açık kalır. Kayıtlı oda adları ve filmin üzerindeki yazılar aynı kalır.

## Dokular ve ışık

Studio’da ana çalışma alanının altındaki **Kurulum** bölümünü açın. Burada Blender’ın sürümünü
ve bulunduğu yolu görebilir, eksikse Blender’ı veya isteğe bağlı malzeme paketini indirebilirsiniz.
Düğmeler indirme boyutunu, Blender satırı gereken boş disk alanını gösterir. İndirme kesilirse
aynı düğmeyle yeniden deneyin. Studio yeni kurulan Blender’ı yeniden başlatmadan kullanır.

Doku paketi kurulmadıysa yerleşik malzemeler kullanılır. Örnekteki ahşap, taş, sıva, kumaş, halı ve gün ışığı için [Poly Haven](https://polyhaven.com/) CC0 paketini bir kez indirin. Yaklaşık 71 MB veri `local/materials` altında tutulur. Araç her dosyanın SHA-256 özetini denetler. Özel malzemeler için `PLANFILM_MATERIALS` kullanılabilir.

```sh
python tools/fetch_materials.py --list
python tools/fetch_materials.py --install
python tools/fetch_materials.py --check
```

**Sinematik** kalite iç mekânda yandan gelen güneşi, cam yansımalarını ve kamera hareketiyle değişen netliği kullanır. [Autumn Forest 04](https://polyhaven.com/a/autumn_forest_04) panoraması ışık ve yansımalar için temsili bir çevredir. Paketin eski sürümü kuruluysa `python tools/fetch_materials.py --install cinema` ile yalnızca 4K panoramayı ekleyin. Panorama yoksa mevcut gün ışığı ya da yerleşik gökyüzü kullanılır. Render sırasında dosya indirilmez.

## Kurgu filmi

Studio’nun kendiliğinden seçtiği filmdir. Çekimleri, güneşi, oda pozlamasını, film rengini, müziği, açılış ve kapanış yazılarını program plandan hesaplar. Hangi cepheyi, çevreyi, mobilyayı ve saati seçerseniz seçin film aynı işçilikle hazırlanır; tek ve iki katlı, eğik duvarlı evler de buna dahildir.

Studio yedi hazır görünüm sunar. **Taş ev**: taş duvar, kiremit çatı, bahçe ve Akdeniz mobilyaları. **Lüks villa**: geniş saçak, taş ve ahşap cephe, büyük camlar, havuzlu bahçe. **Taş villa**: taş kemerli revak. **Japon esintili villa**: alçak arduvaz çatı, derin saçak, ahşap çıtalar. **Modern çiftlik evi**: dik metal çatı, beyaz ahşap kaplama, veranda. **Beton villa**: geniş beton çerçeve. **Klasik konak**: kesme taş, sütunlar, saçak kornişi. Parçalar sizin planınıza göre yerleşir; revak ya da veranda için boş duvar yoksa o parça konmaz. Bu görünümler filmde salon ve yatak odası pencerelerini yere kadar indirir, kayıtlı planınızdaki pencereler değişmez. Daha önce başka cephe, mobilya grubu ya da bahçeyle kaydettiğiniz plan açılır ve seçimlerini korur; ekranda hangileri olduğu yazar. İsterseniz o planı da bu görünümlerden birine çevirebilirsiniz. Ek yazı, ışık ve müzik olmayan eski film için `tour --edit` komutuna `--film sade` ekleyin.

**Beğendiğiniz evin fotoğrafı** da görünüm olabilir. Film seçiminin en üstünden bir ev fotoğrafı (JPEG ya da PNG) seçin; Claude Code ya da Codex evin mimarisini okur: çatının biçimi, eğimi ve kaplaması, duvar, evin önündeki revak, veranda ya da sütunlar, ön alınlık, pencerelerin sayısı, boyu ve bölmeleri, kepenk, kapı, baca ve renkler. Ekranda ne bulduğunu ve programda karşılığı olmayan parçaları görürsünüz; bulunanlar kendi planınıza yerleşir. Filmde dış pencereler fotoğraftaki düzene göre dizilir; kapılar, iç duvarlar ve banyo pencereleri yerinde kalır, kayıtlı planınız değişmez. Odalar ve evin biçimi planınızdan gelir, bu yüzden sonuç fotoğraftaki evin kopyası değil, sizin evinizin o mimariyle hâlidir. Bunun için bu bilgisayarda Claude Code ya da Codex oturumu açık olmalıdır; fotoğraf yalnız seçtiğinizde ve yalnız o hesaba gönderilir, PlanFilm onu saklamaz. Adres ya da kişi görünüyorsa göndermeden önce kırpın.

**Planınız yoksa** ilk sayfadaki **Planın yok mu?** kutusuna evin ön cephesini gösteren bir fotoğraf ekleyin. Model cephenin genişliğini, kat sayısını, öne çıkan bölümleri, pencereleri ve kapıyı ölçer; PlanFilm bunlardan eşyalı bir kat planı kurar. Cephe fotoğraftan gelir. Derinlik, arka cephe ve odalar tahmindir, çünkü fotoğrafta görünmezler; editörde değiştirebilirsiniz. Ölçüler de modelin tahminidir, uygulama projesi yerine geçmez.

**Bahçe** adımında evin önünde neler olacağını seçersiniz. Seçili görünüm, bu bilgisayarda kurulu ve bahçe düzenini destekleyen bir mobilya takımı kullanıyorsa bahçe eve göre kurulur: havuz, dinlenme köşesi, yemek köşesi, çiçekler, ışıklar, köpek ve kedi, süs eşyaları ayrı ayrı kapatılabilir, bahçenin tamamı da kapatılabilir. Eve göre bahçe kurulamıyorsa yalnız havuz sorulur. Aynı düğmeler editörde **Mobilya ve çevre → Bahçe** altındadır.

**Mobilya ve çevre → Arsa** bölümünde arsa sınırını belirleyince **Çevreyi haritadan al** görünür. openstreetmap.org üzerinde küçük bir alan seçip **Export** ile .osm dosyasını indirin. Dosyayı açın, arsayı sürükleyerek veya ok tuşlarıyla taşıyın ve sokağa göre döndürün. **Uygula** komşu evleri ve yolları yeniler, kırmızı evleri atlar. Silmek için **Çevreyi kaldır** ve ardından **Uygula** düğmesine basın. Dosya yerel olarak okunur ve saklanmaz. Kurgu filmini paylaşırken “Harita verisi © OpenStreetMap katkıcıları (ODbL)” satırını ekleyin.

Doku ve mobilya paketi ücretsizdir, yaklaşık 200 MB yer tutar. Çoğu Poly Haven’dan gelir (CC0); taş evin bütün odaları ve bahçeyi döşeyen takımı PlanFilm’in GitHub sayfasından iner (MIT). İstek ekranındaki **Paketi indir** düğmesi ya da aşağıdaki komut indirir. Her dosyanın boyutu ve SHA-256 özeti denetlenir, var olan dosyanın üstüne yazılmaz. Paket yoksa film kodla çizilen dokularla ve daha az eşyayla hazırlanır.

```sh
python install.py --film-pack
python -m planfilm tour examples/avlu.json --edit --quality draft --out local/film
```

Filmin dört boyutu vardır: **360p taslak**, **720p**, **1080p** ve **4K**. Her birinin yaklaşık süresi, siz
başlatmadan önce yanında yazar.
Stüdyo süreyi hesaplarken oda ve iç mekân ayrıntı çekimlerindeki kareleri ayrı sayar.
Bu karelerde piksel başına en fazla örnek sayısı iki taslak boyutunda 16, 720p ve 1080p'de 128,
4K'da 64'tür. Dış çekimlerde taslaklar 12, diğer boyutlar 28 örnek kullanır.
Süre önce RTX 4060 Ti ekran kartında ölçülen hızdan gelir; ilk filmden sonra kendi bilgisayarınızın hızı
kullanılır. Hangisinin kullanıldığı ekranda yazar. 4K film hazırlanırken diskte geçici olarak yaklaşık 15 GB
boş yer ister; film bitince kareler silinir. Komutta `--quality 360p` gibi yazılır; `draft` (540p) ve
`final` (1080p) da çalışır. Müzik `planfilm/editing/music.py` ile her filmin süresine göre bestelenir,
dışarıdan ses dosyası kullanılmaz.

## Sahne kartları

Mobilya, doku, çevre ve ışık kartları şimdilik ekranda gösterilmez; Studio yalnız taş evi sunar. Kartların görselleri ve seçenekleri programda durur, komut satırından ve plan dosyasından kullanılabilir.

Kartlar örnek Avlu planındaki Blender modellerinden üretilir. Kendi projenizin sahnesi **Önizleme** aşamasında hesaplanır. Model ve ışık kartlarını yeniden üretmek için taranmış malzeme paketi, Blender ve FFmpeg kurulu bir bilgisayarda `python tools/render_scene_cards.py` çalıştırın. Bahçe ve editör kartları için `python tools/render_catalog.py` kullanın.

## Dört adımda çıktı

1. **Plan** · JPG veya PNG yükleyin ve teraslar dahil en geniş katın toplam enini metre olarak yazın. PlanFilm JSON dosyasını, kayıtlı projeyi veya Avlu örneğini de açabilirsiniz.
2. **İstek** · Plandaki yerleşimi onaylayın, bahçede ne olacağını seçin, sonra filmin boyutunu belirleyin. Dört boyutun yaklaşık süresi yanında yazar. Film yerine tek görsel, yürüyüş ya da kısa klip isterseniz **Çekim** listesinden seçin; bu çekimlerde “Salonu pencereye doğru göster” gibi bir cümle de yazabilirsiniz.
3. **Önizleme** · Katları, yürüyüş rotasını, eşleşen ayarları, süreyi ve uyarıları kontrol edin. Blender kuruluysa görsel için bir, hareketli çekimler için genellikle üç, kurgu filmi için en fazla beş taslak kare hazırlanabilir. Kalite ve örnek sayısı son çıktıdan farklı olabilir. İsteğinizi değiştirebilirsiniz. Önizleme sırasında etkin plan korunur. Önizleme 15 dakika geçerlidir.
4. **Çıktı** · **Filmi oluştur** veya **Görseli oluştur** onayınızla plan kaydedilir ve yerel üretim başlar. Çıktı ekranından MP4 veya PNG indirin. Görsellerle birlikte GLB ve BLEND dosyaları da gelir. Üretim sırasında Studio sunucusunu açık tutun.

Yalnızca önizleme özetindeki seçenekler uygulanır. Özel süre, konuşma, müzik ve çizimde olmayan yeni yapılar serbest metinle üretilemez. Yürüyüş için doğrulanabilir bir zemin kat rotası gerekir. **Planı uygula ve editörde aç** ile önizlenen planı kaydedip rotayı kendiniz çizebilirsiniz. Üstteki **Editörü aç** doğrudan kayıtlı projeyi ayrı sekmede açar. Önceki bağlantılar da aynı editöre yönlenir.

## Ayrıntılı editörde çizimden sunuma

1. **Plan yükle** ile JPG veya PNG seçin. Ölçek için teraslar dahil en geniş katın toplam enini metre olarak girin. **Planı önizle** ile katları ayrı ayrı inceleyin. Hazır PlanFilm JSON da açabilirsiniz.
2. **Çizimle karşılaştır** ile duvarları orijinal çizimin üzerinde kontrol edin. Özellikle giriş kapısına, merdiven boşluğuna, kat sırasına ve belirsiz alanlara bakın. Yerleşim ve cephe önerilerini ayrı ayrı seçin. **Planı uygula** seçtiğiniz taslağı etkin projenin yerine kaydeder.
3. İsterseniz yerel Ollama üzerinden yerleşim önerisi alın. Öneri mevcut planı ve varsa kaynak görseli yerel model servisine iletir. Oda türü ve adı, eşya ve kamera önerilerini inceleyip kabul veya reddedin. Duvar ve açıklık değişikliklerini siz yaparsınız.
4. Üstten, izometrik veya iç mekân görünümünü seçin. Önce taslakla kadrajı kontrol edin. Yüksek kalite 1920 piksel genişliğinde çıktı verir. Sinematik iç mekân görüntüsü 2304 × 1440 piksel ve en fazla 128 örnektir. BLEND sahnesi dokuları saklar. GLB sadeleştirilmiş malzemelerle taşınabilir önizleme verir.
5. Kamera hareketini veya izometrik kurulum animasyonunu seçin. Yüksek ve Sinematik kalitede MP4 klip 6 saniye, 24 kare/sn ve 1280 × 720 boyutundadır. Sinematik klipte kare başına örnek sayısı 8’den 32’ye çıkar. Kurulum sırası görsel sunum içindir.

### Neler otomatik okunur?

- Tek katlı, dokulu satış planlarında ilk okuma kapanmazsa okuyucu duvar kalınlığını ve eşik çizgilerini tekrar inceler. Giriş okunu, kapı yayını ve renkli sahanlığı değerlendirir. Dış duvarlar arasındaki genişliği girin. Veranda dahil toplam genişlik, oda ölçeğini değiştirebilir.
- Renkli ve eğik cepheli bazı çizimlerde dış duvarlar ve pencereler eğik kalabilir. Zemin küçük dikdörtgenlerden oluşur. Eğik duvarda kapı ve korkuluk desteklenmez. Önizlemede özellikle köşeleri, iç bölmeleri ve mobilyaları kontrol edin. Turun çalışması, bütün odaların doğru okunduğu anlamına gelmez.
- Okuyucu aynı sayfadaki katları, yatay ve düşey duvarları, kapı yaylarını ve cam çizgilerini arar. Sık basamaklar merdiveni (iki kollu, düz ya da köşeli dar), düzenli döşeme çizgileri ve korkuluklar yan terasları bulmaya yardımcı olur. Düz, okunaklı, ölçeği katlar arasında değişmeyen çizimler en iyi sonucu verir. Ölçü çizgileri, taramalar ve ince duvarlar hata kaynağıdır.
- CAD çizimlerinde okuyucu paralel ince duvarları ve kapı boşluklarıyla ayrılmış parçaları arar. L biçimli evlerde dışarıda kalan köşeyi açık tutmaya çalışır. Açık mutfak, yemek alanı ve salon etiketleri netse aralarına duvar eklemeden yerleşim alanları önerebilir. Ölçüyü ve dış sınırı orijinal paftayla karşılaştırın. Açık teraslar, kapı açılış yönü, cam yükseklikleri ve mobilya konumları birebir aktarılmayabilir.
- Oda yazıları için yerel Tesseract kullanılabilir. Türkçe ve İngilizce dil verilerini destekler. Windows’ta Tesseract yoksa sistemin OCR özelliği denenir. OCR olmadan geometri okunabilir. Yazısı çözülemeyen alanlar numaralandırılır.
- Kat sınırının tam okunamadığına dair uyarı çıkarsa o katta otomatik eşya yerleşimi yapılmaz. Zemin kat belirsizse otomatik yürüyüş de önerilmez. Editörde duvarları, oda sınırlarını ve girişleri çizimle karşılaştırın. Diğer katları ayrıca inceleyebilirsiniz.
- **Yerleşim önerisi** oda adı, boş alan, kapı ve geçişlere göre gruplar seçer. Masa çevresindeki sandalye çizgileri ve yan yana iki yatak da seçime yardımcı olur. Tek tek eşyaların modeli, sayısı ve konumu değişebilir. Giriş ve geçişler doğrulanabiliyorsa zemin katta bir yürüyüş rotası eklenir. Bu aşama Blender çalıştırmaz.
- Öneri sayısını gösteren **Cepheye 2 pencere ekle** gibi bir seçenek varsa isteğe bağlıdır ve başlangıçta kapalıdır. Turuncu pencere önerileri çizimde açıklık bulunamayan dış duvarlar içindir. Açıklık sayacında ayrı gösterilir. Uygulama projesi için ölçüleri ve tüm açıklıkları mimarınızla doğrulayın.
- Öneri sayısını gösteren **1 geçiş önerisini ekle** gibi bir seçenek varsa pencere önerilerinden bağımsızdır ve başlangıçta kapalıdır. Yeterli yer varsa geniş terasın mevcut camına bir kapı veya yatak odasıyla giyinme odası arasına bir geçiş önerilir. Bu öneriler turuncu görünür. Teras kapısı seçildiğinde tek cam üç açıklığa ayrılır. Bir kapı ve iki yan cam oluşur.

**Planı önizle** ile kat seçip **Çizimle karşılaştır** seçeneğini açın. Taralı alanlara veya listedeki adlarına tıklayarak yerlerini kontrol edin. Bir oda birden fazla dikdörtgenden oluşabilir. Alan sayacı bu parçaları ayrı sayar. **Rota** zemin kattaki kamera yolunu ve numaralı durakları gösterir. Mobilya ve rota, cephe pencereleri ve geçişler birbirinden bağımsız seçilir. **Planı uygula** seçiminize kadar mevcut çalışma korunur.

Küçültülmüş, yoğun çizimlerde okuyucu önce duvarları uygun ölçekte yeniden arar. Yazılar için kaynak çözünürlüğünü kullanır. Sıkıştırma yan yana camları birleştirebilir ve küçük yazıları silebilir. En iyi sonuç için orijinal görseli yükleyin. Çalışma alanındaki mevcut kaynak görseli tekrar okumak için Studio adresinin sonuna `#review` ekleyin. İçe aktarma ekranı kayıtlı çizimin ölçeğiyle yeni bir önizleme açar.

### Aynı çizimle devam etme

Düzenlenmiş projeyi daha sonra aynı JPG veya PNG ile açmak için **Plan yükle → Bu çizimi yerelde hatırla** seçeneğini kullanın. Kayıt yalnızca seçilen çalışma klasörünün `approved-plans/` dizininde tutulur. Aynı dosyayı seçtiğinizde kayıtlı genişlik ve proje gelir. Yeni bir tarama için **Kayıtlı projeyi kullan** seçimini kaldırın. Dosya adı değişebilir. Görseli yeniden sıkıştırmak, kırpmak veya dönüştürmek eşleşmeyi kaldırır.

Kayıt planı, yerleşimi ve varsa rotayı içerir. Render dosyalarını yedeklemez. Etkin proje ve kaynak aynı kalırsa mevcut çıktılar korunur. Özel planlarınızı, görselleri, kayıtları ve çıktı dizinlerini herkese açık depolara yüklemeyin.

![Aynı dairenin izometrik görünümü](example-iso.png)

Aynı planı ve kamerayı koruyup yeni bir iç mekân görüntüsü aldığınızda **Önce / sonra** düğmesiyle iki Blender çıktısını karşılaştırabilirsiniz. 1× düğmesiyle 2× veya 4× büyütün. Görüntüyü sürükleyerek dikiş, ahşap damarı ve yansıma gibi ayrıntılara bakın.

Ayrı bir yakın plan için proje JSON’unun bir kopyasında katın `camera` değerini değiştirin. Göz ve hedef konumlarını metreyle girin. Örneğin Avlu sahnesinde `"camera": {"eye": [4.42, 6.12, 1.05], "target": [1.92, 5.45, 0.68], "lens": 37}` ile koltuğa odaklanabilirsiniz. Yeni PNG’yi stüdyodaki ana iç mekân görüntüsünün yanına aynı kök adla, sonuna `-detail.png` ekleyerek kaydedin. Sayfayı yenilediğinizde **Detay** sekmesi görünür.

Fotoğraf karşılaştırması dışarıda hazırlanmış ikinci bir görüntü gerektirir. Stüdyoda dosya seçin veya PNG çıktısının yanında aynı kök ada `-photo.png` ekleyin. Bu özellik görsel üretmez. Dışarıda işlenmiş karelerde manzara, eşya ve mimari ayrıntılar değişebilir. Cephe, yükseklik ve malzeme bilgisi eksikse sonuç bir tasarım yorumudur. Ölçüleri uygulama öncesinde mimari projeden doğrulayın.

## Plandan odaya kesintisiz yürüyüş

**Yürüyüş** tek kamerayla çekilir. İlk 48 karede zemin kat planını görürsünüz. Katlar yükselir, çatı kapanır ve kamera bahçeden giriş kapısına yaklaşır. Kamera `tour.path` boyunca içeri girip 684. karede (28,5 saniye) giriş yolunu tamamlar. Ardından sizin belirlediğiniz noktalar arasında kesintisiz ilerler.

### Hazır örnek

Windows’ta `avlu.cmd` ile mevcut projeye dokunmadan ayrı bir örnek çalışma alanı açabilirsiniz. Bu pencere `http://127.0.0.1:8858/` adresini ve `local/avlu-studio` klasörünü kullanır. Ana ekranda **Avlu örneğini dene** ile başlayıp **Çekim** listesinden **Plandan yürüyüşe** seçin. Ayrıntılı editörde **Plandan yürüyüşe** düğmesi hazır gelir. Eski bir oturum açılırsa, önce saklamak istediğiniz projeyi ve çıktıları indirin. **Plan yükle → Örnek projeyi aç** mevcut çalışmanın yerini alır.

[Avlu örneğinde](../examples/avlu.json) **Taslak → Plandan yürüyüşe** ile sessiz, 50 saniyelik bir MP4 üretin. Salon 28,5, açık mutfak 35,5 ve yatak odası yaklaşık 45,3. saniyede başlar. **Plandan seç** ile doğrudan bir odaya geçin. **Zaman çizelgesi** bölüm adlarını ve kare aralıklarını indirir. Render süresi donanıma bağlıdır.

### Kendi çiziminiz

1. **Plan yükle** ile JPG veya PNG seçip gerçek genişliği girin. Algılanan duvarları ve oda zeminlerini inceleyin. Her katta en az bir oda olmalı. Eksik pencereleri **Kapı / pencere (K)** aracıyla ekleyin.
2. **Rota çiz** ile zemin kattaki dış kapıyı seçin. Dört cepheden de giriş yapabilirsiniz. Yeşil ok kameranın ilerleyeceği yönü gösterir. Kapı yoksa duvara tıklayın. Studio, 95 cm genişliğinde bir kapı önerir.
3. Geçilecek noktaları sırayla tıklayın. **Kapı ekle** ile iç duvarlara yeni geçişler ekleyebilirsiniz. Dönüşlerde ara duraklar bırakın. **Geri al** son işlemi geri alır.
4. **Rotayı kontrol et** ile süreyi ve varışları görün. Duvar ya da eşya çakışması varsa belirtilen durağı düzeltin. **Rotayı kaydet** ile onaylayın. **Plandan yürüyüşe** ile çekimi başlatın. İçe aktarma sırasında açıklık ve yürüyüş rotası önerilebilir. Önerileri kontrol edin veya kendi rotanızı çizin.

Bu editör zemin katta 1–99 durak alır. Katlar arası kesintisiz yürüyüş için [gelişmiş rota biçimi](contract.txt) gerekir. Çok katlı projeler için aşağıdaki **Keşif turu** odalar arasında kesmelerle ilerler. Kamera denetimi tüm mobilya kenarlarını ve kapı kanatlarını garanti etmez. Yüksek kaliteden önce taslağı izleyin.

Komut satırında aynı örneği çalıştırmak için şu komutu kullanabilirsiniz.

```sh
python -m planfilm tour examples/avlu.json --walk --quality draft --out local/out
```

## Mobilya ve çevre

**Mobilya ve çevre** bölümünde üç ayrı seçim yapabilirsiniz.

- **Görünüm** şu an yalnız **Taş ev**dir. Başka bir görünümle kaydedilmiş plan onu korur; ekranda hangileri olduğu yazar. Görünümü ya da kaydedilmiş stil seçimi olmayan planda render başlatınca taş ev plana yazılır, **Geri al** ile kaldırılır.
- **Bahçe** ile evin önünde neler olacağını seçin. Eve göre bahçe kurulabiliyorsa bahçenin tamamını ve parçalarını açıp kapatabilirsiniz. Seçim kurgu filminde görünür. Havuz yakın peyzajla birlikte turlarda da kurulur.
- **Oda takımı** ile seçili kattaki boş bir odaya hazır eşya grubu ekleyin. 10 seçenek bulunur. Öneriyi planda kontrol edip **Seçimi uygula** ile kaydedin. Başka bir oda için işlemi tekrarlayın. Sığmayan veya kapıyı kapatan bir grup reddedilebilir.

Değişiklikler planın yeni bir sürümünü oluşturur. Eski çıktılar listeden kalkar. Yeniden render almadan önce gereken dosyaları indirin.

## Kendi ajanınızla çalışma

**Plan** ekranındaki **Öneri ajanları** bölümünde **Claude Code** ile **Opus 5.5**, **Codex** ile **Astra 6.3** veya Claude Code üzerinden **Fable 5.2** seçin. Kendi bilgisayarınızda kurulu resmi araçta oturum açın ve çizim paylaşımını etkinleştirin. Yeni bir JPG veya PNG seçince mimar çizimi inceler. Genişliği girip devam ettiğinizde iç mimar yerleşimleri karşılaştırır. Blender varsa görsel eleştirmen taslak kareye bakar. Öneriyi kaydetmek ve son çıktıyı almak için onayınız gerekir.

Model kullanımı kendi hesabınızın kotasını tüketebilir veya ücret doğurabilir. [Bağlantı, gizlilik ve sınırlar](model-agents.md) bölümüne bakın.

**Harici istemciden yönetim**

[Ajan bağlantısı kılavuzu](mcp.md) yerel MCP kurulumunu anlatır. Windows’ta önce `setup-mcp.cmd`, ardından `start.cmd` çalıştırın. **Ajan bağla** bölümünden ayarı kopyalayıp MCP istemcinize ekleyin. Erişimi açınca ajan kayıtlı planı okuyabilir ve haritada incelemeniz için rota önerebilir. **Bir rendera izin ver** ile güncel sürüm için tek iş başlatabilir. Yeni plan yüklediğinizde erişim kapanır. Bağlı istemci bulut kullanıyorsa plan verilerini sağlayıcısına iletebilir.

## Bahçeden üst kata keşif turu

Zemin katta **İç mekân → Keşif turu** seçin. Çekim bittikten sonra videonun altındaki menüden doğrudan bir odaya geçebilirsiniz. **Plandan seç** düğmesiyle katı açıp plandaki bir çekim numarasına tıklayabilirsiniz. Oklarla komşu bölümleri seçin. **Zaman çizelgesi** bölüm adlarını ve kare aralıklarını JSON olarak indirir.

Keşif turu evi tamamlanmış haliyle gösterir. Kamera girişte plandaki rotayı izler. Her odada kısa bir kaydırma yapar, konum değiştirirken yeni bir çekime keser. Bahçe, cephe ve varsa yansıma havuzu aynı 3B ortamda üretilir. Havuz, giriş yolunun yanına yeterli alan olduğunda eklenen bir peyzaj önerisidir. Planda ölçülmüş bir yüzme havuzunu temsil etmez.

Çekim sayısı plana göre değişir. Motor en fazla 24 çekimi katlar arasında paylaştırır. Örnek Avlu planı 8 bölüm ve 22,5 saniyedir. Havuz açıldığında 9 bölüm ve 25,5 saniye olur. Aynı katta aynı isim ve türdeki hücrelerin en büyüğünü kullanır. Dar geçitler, 6 m² altındaki odalar, kısa kenarı 2,1 m altındaki alanlar, küvetsiz banyolar ve güvenli bir kamera kaydırması bulunamayan alanlar atlanabilir. Bağımsız çekimlerde duvarlar ve bazı yüksek eşyalar kontrol edilir. Yeni bir çizimde önce taslak alın ve her bölümün başı ile sonunu gözden geçirin.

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

Studio’da kaydettiğiniz rotayı proje dosyasıyla birlikte indirebilirsiniz. Özel kamera çalışmaları için giriş, bakış ve kare bilgileri [plan biçiminde](contract.txt) açıklanır.

Duvar, açıklık ve dolap denetimi kamera merkezini izler. Diğer mobilyaları, kapı kanadını, objektifin görüş alanını ve dış yaklaşmayı taslakta gözden geçirin. Çatı, cephe, bahçe, ağaçlar, ışıklar, kapı kanadı ve yer varsa yansıma havuzu temsili tasarım öğeleridir. Parsel sınırı, kotlar ve gerçek peyzaj için vaziyet planını ayrıca doğrulayın.

## Geliştirme planı

[25 saniyelik turun yapım planı](tur-yapim.md) çekim sırasını, iki bilgisayardaki denemeleri ve kabul ölçütlerini anlatır. [Hareket belgesinde](tur-hareket.md) Blender sahnesini görüntü üretmeden denetleme komutu da var.

## Komut satırı

Kat numarası sıfırdan başlar. `inspect` ile alınan özeti `--revision` ile `render`, `motion` veya `tour` komutuna verirseniz plan değiştiğinde üretim durur. Kamera turu için `--assembly` seçeneğini kaldırın.

```sh
python -m planfilm inspect examples/avlu.json
python -m planfilm render examples/avlu.json --view interior --floor 0 --quality cinema --out local/out
python -m planfilm motion examples/avlu.json --view interior --floor 0 --quality cinema --out local/out
python -m planfilm motion examples/avlu.json --view iso --assembly --quality final --out local/out
```

`python -m planfilm advise examples/avlu.json` çizimdeki bilgileri cephe ve oda önerilerinden ayrı gösterir. Sığmayan eşyayı neden önermediğini ve tam takımın hangi eşyaların yerini alacağını açıklar. [JSON raporu](contract.txt) için `--json` ekleyin. Bu yerel inceleme model gerektirmez, dosya yazmaz ve film başlatmaz.

Kendi çiziminizi `local/example.jpg` olarak kaydedip 12 yerine gerçek eni girin. İkinci komut isteğe bağlıdır ve ilgili görsel modelin Ollama'da kurulu olmasını gerektirir.

```sh
python -m planfilm trace local/example.jpg --width 12 --out local/draft.json
python -m planfilm advise local/draft.json --image local/example.jpg --model qwen3.5:2b --rounds 2 --out local/proposal.json
```

PlanFilm eğik veya gölgeli kâğıt fotoğraflarını okumadan önce düzeltmeyi dener. Görsel düzeltildiyse `trace` düzeltilmiş resmi çıktının yanına `draft-duz.png` adıyla yazar; `advise` komutunda `--image` için onu kullanın.

[Plan biçimi](contract.txt) metre kullanır. Yerel çalışma dosyalarını `local/` altında tutun. Testleri `python -m unittest discover -s tests -v` ile çalıştırın.

## Lisans

PlanFilm [MIT lisansı](../LICENSE) ile dağıtılır. Depoyla birlikte indirilen üçüncü taraf dokular ve modeller kendi lisanslarını taşır.
