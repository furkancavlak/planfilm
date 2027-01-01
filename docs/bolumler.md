# Bölüm rehberi

Kod işine göre bölümlere ayrılır. Her bölüm `planfilm/` içinde bir klasördür. Kökte kalanlar giriş dosyalarıdır: komut satırı, `engine.py` (Blender’ı çalıştırır), `film_style.py` ve Blender’ın açtığı sahne dosyaları (`blender_scene.py`, `blend_tour.py` ve yardımcıları).

| Bölüm | Ne yapar | Ayarı nerede | Nasıl denenir |
| --- | --- | --- | --- |
| `lighting/` | Güneş, gökyüzü, oda lambaları, pozlama | `settings.py` | `python -m unittest discover -s tests -p test_film_style.py` |
| `grading/` | Film rengi, başlıklar, kararma | `color.py`, `titles.py` | aynı dosya ve `test_film_flow.py` |
| `camera/` | Çekim listesi, her karenin kamerası, turların yolu | Filmde `film_shots.py`, turlarda modülün başındaki sabitler | `test_film_flow.py`, `test_cinematography.py`, `test_tour.py` |
| `building/` | Evin kendisi: kat sınırı, çatı, cephe, kapı, merdiven, inşa sırası | `facades.py` (on cephe), `parts.py` (cephe parçalarının listesi), `villa.py` (saçak, çerçeve, taş ve giriş parçaları), `fronts.py` (kemer, veranda, sütun, çıta, silme), `laying.py` (kiremit ve taş dizimi), `flight.py` (tuğlaların yeri, paletler, uçuş), `opened.py` (çatının ve üst katın açıldığı çekim), `showcase.py` (inşa saati), `sketch.py` (fotoğraftaki cepheden kurulan plan) | `test_facades.py`, `test_fronts.py`, `test_villa.py`, `test_roofs.py`, `test_staging.py`, `test_flight.py`, `test_opened.py`, `test_sketch.py` |
| `landscape/` | Bahçe ve çevre: zemin, ağaç, yatak, yol, havuz, uzak manzara | `environments.py` (on bahçe); eve göre kurulan bahçede `yard.py`, villada `villa_yard.py`; arsa sınırı ve duvarında `plot.py`, arsa dosyasında `plot_file.py`; komşu ev ve yolda `around.py`, uzaktaki dağ ve denizde `horizon.py` | `test_environments.py`, `test_site_layout.py`, `test_yard.py`, `test_villa_yard.py`, `test_plot.py`, `test_plot_file.py`, `test_around.py`, `test_horizon.py` |
| `materials/` | Yüzeyler: oda boyası ve zemini, dış kaplama, cam, yaprak | `surfaces/<ad>.json` (her kaplama ayrı kayıt), `looks.py`, `blend_cladding.py`, `blend_finish.py` | `test_looks.py`, `test_facades.py` |
| `furniture/` | Mobilya: kodla çizilen takımlar, model paketleri, indirme listesi, masa üstü küçük eşya | `models/<ad>.json` (her model ayrı kayıt), `packs/<paket>.json`, `furnishings.py`; odayı baştan dizen takımda `arrange.py`; modelin malzemeleri `skin.py` | `test_packs.py`, `test_skin.py`, `test_furnishings.py` |
| `editing/` | Kareleri çizer, klipleri birleştirir, müziği besteler | `music.py`, `blend_join.py` | `test_edit.py` |
| `reader/` | Çizimi okur: duvar, oda, kapı, pencere, yazı | modüllerin başındaki sabitler | `test_vision.py`, `test_structure.py`, `test_room_reader.py`, `test_straight.py`, `test_panes.py` |
| `agents/` | Planın kuralları, yazılı istek, yerleşim önerisi, eleştiri, model programları | `contract.py`, `brief.py` | `test_workflow.py`, `test_flow.py`, `test_autolayout.py`, `test_stairs.py` |
| `studio/` | Yerel sayfa: yükleme, istek, önizleme, onay, çıktı | `server.py` | `test_studio_*.py` |
| `shared/` | Birden çok bölümün kullandığı küçük araçlar | yok | `test_cinematography.py` |

## Kurallar

- Başka bölüm yalnız kapıdan girer: `from planfilm.lighting import ...` (Blender gerekmez) ve `from planfilm.lighting.blend import ...` (Blender içinde). Klasörün öteki dosyaları o bölümündür; dışarıya açık olanı `__init__.py` içindeki `__all__` listesinde yazar.
- Adı `blend` ile başlayan dosya Blender ister.
- İki bölüm birbirini karşılıklı çağırmaz. Yön: `editing` kamerayı ve ışığı çağırır, `lighting` kamerayı çağırır, `camera` ikisini de çağırmaz; `building`, `landscape` ve `materials` kamerayı da ışığı da çağırmaz.
- Ortak ayar bir kez yazılır. Bahçe, saat ya da cephe yalnız kendi farkını yazar. Işıkta sıra: ortak değer, bahçenin farkı, seçilen saatin farkı.
- Dosya taşıma ile görüntü değişikliği ayrı commit'e girer.

İlk üç kuralı `tests/test_sections.py` denetler.

## Yeni mobilya eklemek

`furniture/models/` içine bir kayıt eklemek yeter: ad, tür, ölçü, kaynak, lisans, önizleme ve indirme adresi. `python tools/furniture_record.py` kaydı yazar, `python -m planfilm.furniture.film_pack --install --model <ad>` yalnız onu indirir. Paylaşmayacağınız modeller depoya değil `local/furniture/` klasörüne (`packs/` ve `models/`) girer.

## Kurgu filminde oda lambaları

Alacakaranlıkta ve gece sarkıt, tavan lambası, lambader ve abajur odayı aydınlatır.
Modelin `glow` kaydı yoksa başlığın yeri modelin türüne ve yüksekliğine göre belirlenir.
Sabah, gün ışığı ve altın saat ayarlarında bu lambalar kapalıdır.

Bir odada lamba ya da gömme spot yanıyorsa o odanın büyük tavan panelleri söner.
Diğer odalarda paneller gücünün %20’sini korur. `Softbox` adını gömme spotlar da kullanır.
Yalnızca 0,5 metreden büyük olanlar panel sayılır.

Güç ve konum kuralları `lighting/lamps.py` içinde, Blender uygulaması `lighting/blend_lamps.py` içindedir.
Kuralları Blender olmadan `python -m unittest tests.test_lamps` ile sınayabilirsiniz.

## Yeni kaplama eklemek

`materials/surfaces/` içine bir kayıt eklemek yeter: ad, tür (duvar, çatı, zemin), gerçek ölçü, kaynak, lisans, önizleme, indirme adresi ve onu kendiliğinden kullanan cepheler. `python tools/surface_record.py` kaydı yazar, `python -m planfilm.furniture.film_pack --install --surface <ad>` yalnız onu indirir. Paylaşmayacağınız kaplamalar depoya değil `local/surfaces/` klasörüne girer.

## Hazır modelin kumaşı

Kumaşı ile ahşabı tek resimde duran bir model, kaydına `fabric` yazılınca paketin rengini alır: `key` paketteki renk adı, `like` kumaşın o resimdeki renkleri, `unlike` ahşabın ve metalin renkleri. Ayırmayı `furniture/upholstery.py` yapar; yeni renk ya da paket için modele yeniden dokunulmaz.

## Modelin malzemeleri

Hazır bir model çoğu zaman her yerinde aynı parlaklıkla gelir: kumaşı da ahşabı da plastik gibi durur. Kaydına `surface` yazılınca her malzeme kendi parlaklığını ve kabartmasını alır:

```json
"surface": ["wood", "metal", {"kind": "fabric", "scan": "linen", "tile_m": 0.3, "sat": [0, 0.1]}]
```

- Malzemeler sırayla aranır ve modelin kendi resmindeki renginden bulunur. Bir nokta, kendisine uyan ilk malzemeye gider. Türler ve değerleri `furniture/skin.py` başındadır.
- Yalnız ad yazılırsa o türün hazır değerleri kullanılır. Ayraç içinde yazılan değer hazır değerin yerine geçer: `hue`, `sat`, `val` renk aralığıdır, `roughness` donukluk, `relief` kabartmadır.
- `fabric`, `cloth` ve `timber` bir taramayı kullanır. Tarama paketin `scans` listesinde, indirme adresi `files` listesinde yazar. Tarama bilgisayarda yoksa model kendi resmiyle kalır.
- `timber` damarı parçanın uzun kenarı boyunca akar. `along` başka bir yön verir (`x`, `y`, `z`). `legs` metre olarak bir yüksekliktir: onun altında ve parçanın iki ucundaki yüzlerde damar dikey akar, masa ayağı gibi.
- `surface` yazmayan model eskisi gibi çizilir. Dışa aktarılan GLB dosyası değişmez.

Evin kendi yüzeyleri (duvar, zemin, doğrama, cam, perde) `materials/blend_finish.py` içindedir ve her evde çalışır. Duvar karosu, halı ve tablo camı `furniture/blend_trim.py` içindedir.

## Kontrol panosu

Plan okuma, yerleşim, kamera, ışık ölçümü ve kare sürelerini aynı girdilerle karşılaştırmak için [hız ölçümünü](performance.md) kullanın. Yeni özellik eklerken ortak işlemin ürettiği sonucu da karşılaştırın.

Işığa, renge, malzemeye, bahçeye ya da kameraya dokunan her değişiklikten önce ve sonra aynı 12 kareyi çizin:

```sh
python tools/quality_board.py local/pano/once
python tools/quality_board.py local/pano/sonra --beside local/pano/once
```

Her karede süre, beyazda patlayan alanın yüzdesi, dış karelerde ön ağacın örttüğü pay ve önceki panoya göre fark yazar. Boş, önü kapalı ya da siyaha gömülmüş kare `KUSUR` diye işaretlenir ve sonda listelenir. Yalnız kod taşındıysa fark %0,1'in altında kalmalıdır. `--plan` ile başka bir plan verilebilir.
