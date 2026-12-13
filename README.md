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

İlk kurulumda yerleşik malzemeler kullanılır. Örnekteki ahşap, taş, sıva, kumaş, halı ve gün ışığı için [Poly Haven](https://polyhaven.com/) CC0 paketini bir kez indirin. Yaklaşık 41 MB veri `local/materials` altında tutulur. Araç her dosyanın SHA-256 özetini denetler. Özel malzemeler için `PLANFILM_MATERIALS` kullanılabilir.

```sh
python tools/fetch_materials.py --list
python tools/fetch_materials.py --install
python tools/fetch_materials.py --check
```

## Çizimden sunuma

1. JPG veya PNG yükleyin. Ölçek için en geniş katın gerçek enini metre olarak girin. Hazır PlanFilm JSON da kullanılabilir.
2. Kaynak çizimi açıp duvarları, açıklıkları, odaları ve merdivenleri kat kat karşılaştırın. Tarayıcı yatay ve dikey duvarları arar. Ölçü çizgileri ve mobilyalar duvar sanılabilir. Otomatik sonuç bir taslaktır.
3. İsterseniz yerel Ollama üzerinden yerleşim önerisi alın. Öneri mevcut planı ve varsa kaynak görseli yerel model servisine iletir. Oda türü ve adı, eşya ve kamera önerilerini inceleyip kabul veya reddedin. Duvar ve açıklık değişikliklerini siz yaparsınız.
4. Üstten, izometrik veya iç mekân görünümünü seçin. Önce taslakla kadrajı kontrol edin. Son görüntü 1920 piksel genişliğindedir. BLEND sahnesi dokuları saklar. GLB sadeleştirilmiş malzemelerle taşınabilir önizleme verir.
5. Kamera hareketini veya izometrik kurulum animasyonunu seçin. Son kalite MP4 klip 6 saniye, 24 kare/sn ve 1280 × 720 boyutundadır. Kurulum sırası görsel sunum içindir.

![Aynı dairenin izometrik görünümü](docs/example-iso.png)

Fotoğraf karşılaştırması dışarıda hazırlanmış ikinci bir görüntü gerektirir. Stüdyoda dosya seçin veya PNG çıktısının yanında aynı kök ada `-photo.png` ekleyin. Bu özellik görsel üretmez. Dışarıda işlenmiş karelerde manzara, eşya ve mimari ayrıntılar değişebilir. Cephe, yükseklik ve malzeme bilgisi eksikse sonuç bir tasarım yorumudur. Ölçüleri uygulama öncesinde mimari projeden doğrulayın.

## Komut satırı

Kat numarası sıfırdan başlar. `inspect` ile alınan özeti `--revision` ile render veya motion komutuna verirseniz plan değiştiğinde üretim durur. Kamera turu için `--assembly` seçeneğini kaldırın.

```sh
python -m planfilm inspect examples/avlu.json
python -m planfilm render examples/avlu.json --view interior --floor 0 --quality final --out local/out
python -m planfilm motion examples/avlu.json --view iso --assembly --quality final --out local/out
```

Kendi çiziminizi `local/example.jpg` olarak kaydedip 12 yerine gerçek eni girin. İkinci komut isteğe bağlıdır ve ilgili görsel modelin Ollama'da kurulu olmasını gerektirir.

```sh
python -m planfilm trace local/example.jpg --width 12 --out local/draft.json
python -m planfilm advise local/draft.json --image local/example.jpg --model qwen3.5:2b --rounds 2 --out local/proposal.json
```

[Plan biçimi](docs/contract.txt) metre kullanır. Yerel çalışma dosyalarını `local/` altında tutun. Testleri `python -m unittest discover -s tests -v` ile çalıştırın.
