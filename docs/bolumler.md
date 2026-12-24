# Bölüm rehberi

Kod işine göre bölümlere ayrılır. Her bölüm `planfilm/` içinde bir klasördür. Taşıma sırayla yapılıyor: tabloda olmayan dosyalar henüz `planfilm/` kökündedir.

| Bölüm | Ne yapar | Ayarı nerede | Nasıl denenir |
| --- | --- | --- | --- |
| `lighting/` | Güneş, gökyüzü, oda lambaları, pozlama | `settings.py` | `python -m unittest discover -s tests -p test_film_style.py` |
| `grading/` | Film rengi, başlıklar, kararma | `color.py`, `titles.py` | aynı dosya ve `test_film_flow.py` |
| `camera/` | Çekim listesi, her karenin kamerası, turların yolu | Filmde `film_shots.py`, turlarda modülün başındaki sabitler | `test_film_flow.py`, `test_cinematography.py`, `test_tour.py` |
| `building/` | Evin kendisi: kat sınırı, çatı, cephe, kapı, merdiven, inşa sırası | `facades.py` (dört cephe), `showcase.py` (inşa saati) | `test_facades.py`, `test_roofs.py`, `test_staging.py` |
| `landscape/` | Bahçe ve çevre: zemin, ağaç, yatak, yol, havuz, uzak manzara | `environments.py` (on bahçe) | `test_environments.py`, `test_site_layout.py` |
| `materials/` | Yüzeyler: oda boyası ve zemini, dış kaplama, cam, yaprak | `looks.py`, `blend_cladding.py` | `test_looks.py`, `test_facades.py` |
| `furniture/` | Mobilya: kodla çizilen takımlar, model paketleri, indirme listesi, masa üstü küçük eşya | `packs/<paket>.json`, `furnishings.py` | `test_packs.py`, `test_furnishings.py` |
| `editing/` | Kareleri çizer, klipleri birleştirir, müziği besteler | `music.py`, `blend_join.py` | `test_edit.py` |
| `shared/` | Birden çok bölümün kullandığı küçük araçlar | yok | `test_cinematography.py` |

## Kurallar

- Başka bölüm yalnız kapıdan girer: `from planfilm.lighting import ...` (Blender gerekmez) ve `from planfilm.lighting.blend import ...` (Blender içinde). Klasörün öteki dosyaları o bölümündür; dışarıya açık olanı `__init__.py` içindeki `__all__` listesinde yazar.
- Adı `blend` ile başlayan dosya Blender ister.
- İki bölüm birbirini karşılıklı çağırmaz. Yön: `editing` kamerayı ve ışığı çağırır, `lighting` kamerayı çağırır, `camera` ikisini de çağırmaz; `building`, `landscape` ve `materials` kamerayı da ışığı da çağırmaz.
- Ortak ayar bir kez yazılır. Bahçe, saat ya da cephe yalnız kendi farkını yazar. Işıkta sıra: ortak değer, bahçenin farkı, seçilen saatin farkı.
- Dosya taşıma ile görüntü değişikliği ayrı commit'e girer.

İlk üç kuralı `tests/test_sections.py` denetler.

## Kontrol panosu

Işığa, renge, malzemeye, bahçeye ya da kameraya dokunan her değişiklikten önce ve sonra aynı 12 kareyi çizin:

```sh
python tools/quality_board.py local/pano/once
python tools/quality_board.py local/pano/sonra --beside local/pano/once
```

Her karede süre, beyazda patlayan alanın yüzdesi ve önceki panoya göre fark yazar. Yalnız kod taşındıysa fark %0,1'in altında kalmalıdır. `--plan` ile başka bir plan verilebilir.
