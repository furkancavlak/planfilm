# PlanFilm'e katkı

[English](CONTRIBUTING.md) · Türkçe

Baktığın için teşekkürler. PlanFilm küçük bir proje; her boyda yardım işe yarar, hiç kod gerektirmeyen yardım da.

## Kod yazmadan yardım etmenin yolları

- **Dene ve ne olduğunu anlat.** PlanFilm'i kur, Avlu örneğini ya da kendi çizimini dene, bir şey ters giderse [hata bildir](https://github.com/furkancavlak/planfilm/issues/new/choose). Form, `python install.py --check` çıktısını ister; bu komut bilgisayarında hiçbir şeyi değiştirmez.
- **Gerçek bir Mac'te dene.** Denetimler bulutta macOS'ta da çalışıyor, ama gerçek Mac'lerden gelen raporlar hâlâ eksik. Bkz. [konu #4](https://github.com/furkancavlak/planfilm/issues/4).
- **Yaptığını göster.** Bir görseli ya da filmi [Show and tell](https://github.com/furkancavlak/planfilm/discussions/categories/show-and-tell) bölümünde paylaş.
- **Anlatımı düzelt.** README'de, kılavuzda ya da Studio'da anlaşılmayan bir cümle varsa bir konu açıp söyle ya da düzeltmeyi gönder.

Sorular [Discussions'taki Q&A](https://github.com/furkancavlak/planfilm/discussions/categories/q-a) bölümüne. Gizli kalmasını istediğin çizimleri ekleme: depo herkese açık.

## Nereden başlamalı

- [`good first issue`](https://github.com/furkancavlak/planfilm/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) etiketli konular küçük ve kendi içinde tamamdır.
- [`roadmap`](https://github.com/furkancavlak/planfilm/issues?q=is%3Aissue+is%3Aopen+label%3Aroadmap) etiketli konular büyük yönlerdir. Aynı iş iki kez yapılmasın diye başlamadan önce konunun altına yaz.

## Geliştirme için kurulum

Git ve Python 3.11 ya da daha yenisi gerekir. Blender 4.5 LTS yalnızca görsel ve film için gerekir.

```sh
git clone https://github.com/furkancavlak/planfilm.git
cd planfilm
python install.py --no-start
```

Windows'ta `py -3 install.py --no-start` kullan; macOS ve Linux'ta `python` bulunmazsa `python3`. Bu komut `.venv` klasörünü kurar ve paketleri yükler, Studio'yu başlatmaz. Diğer seçenekler: `--blender` Blender 4.5 LTS'yi `local/blender` içine indirir, `--mcp` MCP sunucusunun paketlerini ekler (bunlar olmadan bazı MCP testleri atlanır), `--help` hepsini listeler. Her birinin açıklaması [INSTALL.md](INSTALL.md) içinde (İngilizce).

Testleri ve plan denetimini `.venv` içindeki Python ile çalıştır:

```sh
# Windows
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m planfilm inspect examples/avlu.json

# macOS ve Linux
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m planfilm inspect examples/avlu.json
```

İlk komut birkaç dakika sürer. `tools/run_tests.py` aynı dosyaları yan yana, yaklaşık bir dakikada çalıştırır; kelime verirsen yalnız o bölümü (`tools/run_tests.py packs`):

```sh
.venv/bin/python tools/run_tests.py
```

Işığa, renge, malzemeye, bahçeye, mobilyaya ya da kameraya dokunduysan 12 karelik panoyu önce ve sonra çiz, ikisine de bak. Blender ve mobilya paketleri gerekir. Programın kendi denetiminin reddettiği kare (boş, önü kapalı, siyaha gömülmüş) `KUSUR` diye işaretlenir ve sonda listelenir; bu denetim gözün yerini tutmaz.

```sh
.venv/bin/python tools/quality_board.py local/pano/once
.venv/bin/python tools/quality_board.py local/pano/sonra --beside local/pano/once
```

Windows'ta `.venv/bin/python` yerine `.venv\Scripts\python.exe` yaz.

Blender kuruluysa hızlı bir render için: `.venv/bin/python -m planfilm render examples/avlu.json --view top --quality draft --out local/out` (Windows'ta onun yerine `.venv\Scripts\python.exe`). Görsel `local/out` içine düşer.

## Beş satırda kod haritası

Hepsi [`planfilm/`](planfilm/) içinde, yalnız web sayfaları [`web/`](web/) içinde.

- `planfilm/reader/` çizimi okur ve planın ilk taslağını çıkarır.
- `planfilm/agents/contract.py` planın geçerli olduğunu denetler.
- `planfilm/agents/adviser.py` yalnızca sınırlı değişiklik önerir; öneri kullanıcı onayı olmadan kaynak plana uygulanmaz.
- `planfilm/studio/` ve `web/` Studio'yu yürütür; kullanıcı orada düzenler ve inceler.
- `engine.py` denetlenen planı Blender'a gönderir ve çıktıları denetler; `blend_*.py` dosyaları sahneyi, ışığı, eşyayı ve hareketi kurar.

Plan biçimi [docs/contract.txt](docs/contract.txt) içinde anlatılıyor (İngilizce).

## Bir değişikliğin kuralları

[Pull request şablonu](.github/PULL_REQUEST_TEMPLATE.md) bunları sorar:

- **Önce issue (konu).** Açık bir konunun altına yaz ya da [yeni bir tane aç](https://github.com/furkancavlak/planfilm/issues/new/choose); her pull request tek bir konuyu çözsün. Yazım hatası, kırık bağlantı gibi küçük düzeltmeler doğrudan pull request olarak gelebilir.
- Neyin neden değiştiğini bir iki cümleyle yaz ve konuyu bağla.
- Bütün testler (`python tools/run_tests.py`) ve `python -m planfilm inspect examples/avlu.json` geçiyor.
- Bir Blender betiğini değiştirdiysen bir örnek kare üret ve ona bak; ışık, renk, malzeme, bahçe, mobilya ya da kamera değiştiyse 12 karelik panoyu önce ve sonra çiz. Görsel testlerde `examples/avlu.json` kullan.
- Görüntü değişiyorsa aynı karenin öncesini ve sonrasını ekle.
- Kişisel çizimleri, model çıktılarını, bilgisayarına ait mutlak yolları ve anahtarları commit etme. `local/` klasörü bu yüzden Git dışında tutulur.
- Ortak bir veri biçimi değişiyorsa `docs/contract.txt` dosyasını, onu yazan kodu, okuyan kodu ve testleri birlikte güncelle.
- Yapay zekâ yardımı memnuniyetle karşılanır. Kullandıysan pull request'te belirt.

## Neyi kabul etmiyoruz

- Önceden bir konuda anlaşılmamış büyük değişiklikler.
- Lisansı burada paylaşmaya izin vermeyen kod, model, görsel ya da ses.
- Yalnız biçim değiştiren ya da göndereninin okuyup denemediği kod.

## Bir değişiklik kullanıcıya nasıl ulaşır

Birleşen değişiklik `main` dalına girer. Kullanıcılar onu bir sonraki [sürümle](https://github.com/furkancavlak/planfilm/releases) alır, çünkü tek satırlık kurulum `main` dalını değil son sürümü indirir. Büyük değişiklikler önce deneme sürümü olarak çıkar, örneğin `v2.0.0-beta.1`. Sürümü ve [CHANGELOG.md](CHANGELOG.md) dosyasını bakımcı yazar; senin bir şey eklemen gerekmez.

## Denetimler ne yapar

Her pull request GitHub'da [PlanFilm denetimlerini](.github/workflows/verify.yml) çalıştırır:

- **contracts** (Ubuntu): paketleri kurar, testleri ve `inspect examples/avlu.json` komutunu çalıştırır, Python dosyalarını derler, `web/` içindeki JavaScript'i denetler ve MCP testlerini çalıştırır.
- **tests** (Ubuntu, macOS, Windows): testleri çalıştırır; Windows'ta kodlama testlerini eski kod sayfasında da çalıştırır.
- **install** (Ubuntu, macOS, Windows): Studio'yu `install.py` ile başlatır, denetler ve durdurur.
- **render** (Ubuntu, macOS, Windows): resmi Blender 4.5 LTS'yi adında boşluk ve Türkçe harf olan bir klasöre indirir ve örneğin taslağını CPU'da render eder.

İlk katkınsa denetimler başlamadan önce bir bakımcının çalıştırmayı onaylaması gerekir. Bu GitHub'ın bir güvenlik ayarıdır, değişikliğin hakkında bir yargı değildir.

## README panelleri

README'deki görseller üretilir. Şablonları ve metinleri [`tools/readme/`](tools/readme/) içindedir; `tools/readme/build.py` bunları `.github/readme/` içindeki `.webp` dosyalarına çevirir. Bu `.webp` dosyalarını asla elle düzenleme: şablonu ya da metni değiştirip yeniden üret. README'de bir bağlantıyı değiştirdikten sonra şunu çalıştır:

```sh
python tools/readme/check_links.py README.md README.tr.md
```

## Katkı şartları

Pull request'teki kutuyu işaretleyerek şu dört maddeyi kabul edersin:

- **Lisans.** Katkın (kod, metin, görsel, model) PlanFilm'in geri kalanı gibi [MIT lisansıyla](LICENSE) yayımlanır. Katkın senin kalır; herkes onu bu lisansla kullanabilir, ücretli ürünlerde de.
- **Gönderme hakkı.** Gönderdiğini sen yaptın ya da bu lisansla paylaşmaya hakkın var. Gönderdiğini okudun. Yapay zekâya yazdırdıysan da sorumlusu sensin.
- **Ödeme yok.** Katkı gönüllüdür. PlanFilm ya da ona dayanan ücretli bir ürün ileride para kazansa bile, Furkan Cavlak ile yazılı bir anlaşman yoksa sana ödeme ya da pay hakkı doğurmaz.
- **Garanti ve destek borcu yok.** Katkını olduğu gibi verirsin, ona destek vermek zorunda değilsin. PlanFilm de sana destek borçlu değildir; bir katkıyı almayabilir ya da sonradan çıkarabilir.

## Dil

Konular ve pull request'ler İngilizce de Türkçe de olabilir.
