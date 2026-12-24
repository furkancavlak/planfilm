# Bölüm rehberi

Kod işine göre bölümlere ayrılır. Her bölüm `planfilm/` içinde bir klasördür. Taşıma sırayla yapılıyor: tabloda olmayan dosyalar henüz `planfilm/` kökündedir.

| Bölüm | Ne yapar | Ayarı nerede | Nasıl denenir |
| --- | --- | --- | --- |
| `lighting/` | Güneş, gökyüzü, oda lambaları, pozlama | `settings.py` | `python -m unittest discover -s tests -p test_film_style.py` |
| `grading/` | Film rengi, başlıklar, kararma | `color.py`, `titles.py` | aynı dosya ve `test_film_flow.py` |

## Kurallar

- Başka bölüm yalnız iki kapıdan girer: `from planfilm.lighting import ...` (Blender gerekmez) ve `from planfilm.lighting.blend import ...` (Blender içinde). Klasörün öteki dosyaları o bölümündür.
- Adı `blend` ile başlayan dosya Blender ister.
- İki bölüm birbirini karşılıklı çağırmaz.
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
