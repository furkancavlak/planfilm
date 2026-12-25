# PlanFilm turunda peyzaj ve gün ışığı

Bu plan, mevcut Blender sahnesinde gerçekçiliği artırmak için önerilen deneyleri tarif eder. Sayısal eşikler ilk deneme hedefleridir. İlk çim ve ışık ölçümleri [yapım planında](tur-yapim.md) yer alıyor.

## Çekim ve karşılaştırma

Mevcut 360 karelik tur, 120 karelik bahçe çekimi ve 144 karelik kamera klibi korunur. `--showcase` seçeneği 24 kare/sn hızında 25 saniye sürer. Çim uçlarının yüksekliği yalnız bu seçenekte önceki boyun %52’sidir. Rüzgâr ve hareketli su aşağıda önerilen deneylerdir.

| Sunum kareleri | Görüntü | Öncelikli kontrol |
| --- | --- | --- |
| 1–48 | Plan | Çizgilerin okunurluğu |
| 49–144 | Katlar | Pencerelerin ve perdelerin yerleşmesi |
| 145–192 | Çatı | Saçak gölgelerinin yönü |
| 193–288 | Cephe ve bahçe | Çim, su ve ağaç siluetleri |
| 289–384 | Yaklaşma | Sıva, ahşap ve yakın yapraklar |
| 385–432 | Giriş | Eşikte pozlama geçişi |
| 433–480 | Yerleşim | Eşyalar ile perde arasındaki boşluk |
| 481–600 | Tam salon | Perde hareketi ve cam yansımaları |

1. `examples/avlu.json` ile her bilgisayarda mevcut görünümü A olarak kaydedin. B için tek etkeni değiştirin. Kamera, Blender sürümü, GPU arka ucu, malzeme dosyaları ve örnekleme tohumu her çiftte aynı kalsın.
2. [Mevcut kare inceleme yoluyla](contract.txt) `blend_tour.py` içinde tur için `--frames 157,185,224,239,315`, bahçe için `--exterior --frames 1,60,120` kullanın. Bahçe numaraları çekim içinde 1’den başlar. Bu komutlar mevcut çekimler içindir.
3. İlk taramayı 960×540 ve 12 örnekle yapın. Seçilen kareleri 1920×1080 ve 48 örnekle doğrulayın. Hareket için en az 48 ardışık kareyi normal hızda izleyin.
4. PNG üretimi `blend_motion.configure_movie` çağrısını atlar. `blender_scene.setup` PNG için ışığın en fazla 7 kez sekmesine izin verir. Video ayarı bu sınırı 6’ya indirir ve örnekleme tohumunu sabitler. İki yolun ayarları eşitlenene kadar PNG sonuçlarını aynı yoldan alınan PNG’lerle karşılaştırın.
5. Her cihazda ilk kareyi süre hesabından çıkarın. B’nin ortanca kare süresi A’nın en fazla 1,15 katı, en yüksek ekran kartı belleği kullanımı kapasitenin en fazla %85’i olsun. Sınır aşılırsa son değişikliği geri alıp aynı çekimi tekrarlayın.

## 1. Çimdeki koyu noktaları ayırın

`blend_estate._turf` ince renk desenini ve [yüzey kabartmasını](https://docs.blender.org/manual/en/4.5/render/shader_nodes/vector/bump.html) aynı gürültüden üretir. `_turf_blades` her uygun noktaya dört üçgen ekler. `lighting/blend_rooms.canopy` görünmeyen bir yaprak ağıyla gölge düşürür.

- Her denemede A’ya dönün. Sırayla yalnız kabartma gücünü sıfırlayın, yalnız `Landscape | lawn blades` ağını gizleyin, yalnız `Sun filter` gölgesini kapatın. Çim ağını üretip gizlemek sonraki çiçeklerin rastgele dağılımını korur.
- Kabartma etkiliyse `Distance` değerini 0,026 metreden 0,002–0,004 metreye indirin. Üçgenler etkiliyse yol kenarındaki çimi koruyup uzak kümeleri seyreltin. Gölge etkiliyse gerçek ağaçların gölgesini turda tek başına deneyin.
- Aynı karede iki düz çim bölgesi seçin. 540p’de her pikseli çevresindeki 9×9 piksellik alanla karşılaştırın. Parlaklığı çevrenin ortancasından %35’ten fazla düşük olan 1–4 piksellik kopuk lekeleri sayın. 1080p’de 17×17 piksel ve 1–16 piksel alan kullanın. Sayı en az yarıya inmeli, bölgenin ortanca parlaklığı en fazla %10 değişmeli. Yaklaşmada pırıltı veya çıplak şerit oluşursa A’ya dönün.

## 2. Gün ışığını tek yönde sınayın

`blend_tour` içinde `landscape=True` seçildiği için `lighting/blend_rooms.interior` gökyüzünü `blend_landscape.sky` ile kurar. Yerel HDR panorama bu yolda kullanılmaz. `Afternoon` ile `West light` aynı anda gölge oluşturabilir.

- İlk B’de `West light` nesnesini koruyun. `lighting` ve `exterior_path` içindeki enerji anahtarlarını sıfırlayın. Pozlamayı sabit tutun. İkinci deneyde tek güneşle hizalanmış [Sky Texture](https://docs.blender.org/manual/en/4.5/render/shader_nodes/textures/sky.html) kullanıp güneş diskini kapatın.
- Bir bahçe direğinin dibinde tek gölge yönü arayın. Aynı açık sıva bölgesinde üç renk kanalı da 250/255 ve üzerine çıkan piksel oranı %1’i geçmesin. Girişte ani parlama veya salonda ayrıntı kaybı varsa önceki ışık ayarına dönün.

## 3. Havuz ve cepheyi ayrı sınayın

- `blend_estate._pool` mevcut suda 0,37 metaliklik ve 0,53 kaplama kullanır. İlk B’de [Principled BSDF](https://docs.blender.org/manual/en/4.5/render/shader_nodes/shader/principled.html) ile metaliklik ve kaplamayı sıfır, kırılma indisini 1,33, geçirgenliği 1 yapın. Koyu tabanı koruyun. Ardından yalnız kabartma dokusunu saniyede 1–2 cm kaydırın.
- Havuzun göründüğü bir açı seçin. 48 karede taş kenarın biçimi değişmemeli, yansıma kesilmemeli. Noktasal parlamalar çıkarsa önce hareketi geri alın. Geçirgenlik süre sınırını aşarsa ilk malzemeyi koruyun.
- `blend_facade.accents` çevresindeki dış sıva için `blend_materials` içinde ayrı bir malzeme deneyin. Mevcut 1K sıva taramasının kontrastını 0,115’ten 0,20’ye çıkarın. İç duvarları ve 2K ahşabı sabit tutun. Kutu izdüşümünde yükseklik haritasını koruyun.
- Yaklaşmanın başında, ortasında ve sonunda aynı pencereyi inceleyin. Sıvada parça sınırı veya ahşap damarında kayma görülürse dış sıva varyantını geri alın.

## 4. Yakın yapraklara ve perdeye hareket ekleyin

- `blend_grove.Specimen.foliage` içinde iki yakın ağacı seçin. Yaprak saplarını sabitleyin. Uçlarda 5–15 mm hareket için iki [göreli şekil anahtarı](https://docs.blender.org/manual/en/4.5/animation/shape_keys/workflow.html) kullanın. Ortak esintiyi dallara küçük gecikmelerle dağıtın. `blend_woodland` ve `blend_landscape.surround` içindeki uzak ağaçlar [ortak ağ verisini](https://docs.blender.org/manual/en/4.5/modeling/geometry_nodes/instances.html) korusun.
- Ayrı B’de `lighting/blend_rooms.curtain` için üst rayı sabit tutup eteği 10–25 mm hareket ettirin. Aynı pencerenin iki paneline farklı başlangıç fazları verin. Kapalı pencerelerde hareketi en düşük düzeyde sınayın.
- 48 kare boyunca sap ve ray bağlantıları yerel konumlarını korumalı. Duvar, cam ve eşya kesişmesi sayısı sıfır olmalı. Kesişme varsa genliği yarıya indirin. Sorun sürerse ilgili paneli sabit bırakın.

## Kaynak seçimi ve yayın

[Poly Haven](https://polyhaven.com/license) ve [ambientCG](https://docs.ambientcg.com/license/) varlıkları CC0 kapsamında yeniden dağıtılabilir. [Grass Medium 02](https://polyhaven.com/a/grass_medium_02) yakın çim için görsel karşılaştırma sağlar. Yeni tarama seçilirse kaynak bağlantısını, fiziksel ölçüyü ve SHA-256 özetini `tools/fetch_materials.py` içinde kaydedin.

[Easy Tree](https://github.com/jacobcjohnston/Easy-Tree) ve [Procedural Plant Generator](https://github.com/MiguelDLM/Procedural-plant-generator) rüzgâr davranışı için incelenebilir. İki proje de GPL-3.0 kapsamındadır. Bu plan bağımsız uygulama önerir. Kodlarını dağıtmayı düşünüyorsanız [GPL’nin 4–6. maddelerini](https://gcc.gnu.org/onlinedocs/libstdc%2B%2B/manual/appendix_gpl.html) ve [PlanFilm lisansını](../LICENSE) birlikte inceleyin.
