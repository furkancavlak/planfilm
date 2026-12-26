# PlanFilm Studio’ya ajan bağlama

PlanFilm’in isteğe bağlı MCP bağlantısı, bir ajanın açık projeyi okumasını, yürüyüş rotası önermesini ve izninizle bir render başlatmasını sağlar. Rotayı Studio’da siz inceler ve kaydedersiniz.

## Windows’ta ilk kurulum

1. PlanFilm klasöründeki `setup-mcp.cmd` dosyasını çalıştırın. İlk kurulum için internet gerekir.
2. `start.cmd` ile Studio’yu açın. Deneme için **Örnek projeyi aç** seçeneğini kullanın. Studio çalışır durumda kalsın.
3. **Ajan bağla → İstemci ayarları → MCP ayarını kopyala** seçeneğine basın. Ayarı, yerel `stdio` sunucularını destekleyen istemcinizin MCP ayarlarına ekleyin. Mevcut sunucularınız varsa yalnızca PlanFilm kaydını ekleyin.
4. İstemcide PlanFilm’i etkinleştirin. Studio’da **Ajan bağla → Erişimi aç** seçeneğine basın.
5. Ajana “PlanFilm’de açık olan planın adını, kat sayısını ve denetim uyarılarını söyle” yazın. Bu adım için Blender gerekmez.

## macOS ve Linux’ta ilk kurulum

1. Terminal’de PlanFilm klasöründe `./start.sh --mcp --no-start` çalıştırın. İlk kurulum için internet gerekir.
2. `./start.sh` ile Studio’yu açın. Studio çalışır durumda kalsın.
3. Windows’taki 3–5. adımları aynen izleyin. Kopyalanan ayarda Python yolu `.venv/bin/python` olur.

Kopyalanan ayar bu bilgisayardaki Python’u ve `run_mcp.py` dosyasını kullanır. PlanFilm’i taşırsanız ya da Studio portunu değiştirirseniz ayarı yeniden kopyalayın. Yerel dosya yollarını içeren bu ayarı paylaşmayın.

**Gizlilik.** Bağlantı yalnızca aynı bilgisayarda çalışan Studio’ya gider. Planın oda adları, ölçüleri ve notları MCP istemcisine iletilir. İstemciniz bulut modeli kullanıyorsa bu verileri kendi sağlayıcısına gönderebilir. Özel çizimlerde istemcinin veri paylaşım ayarlarını önceden kontrol edin. İşiniz bittiğinde Studio’da erişimi kapatın. Studio yeniden başlatıldığında erişim kapalıdır.

## İlk yürüyüşü deneyin

Örnek Avlu planı açıkken ajana şu talebi gönderin.

> Planı oku. Giriş için 4 numaralı açıklığı seç. [7.95, 6.45] ve [6.42, 6.45] noktalarından geçerek salona ulaşan kısa bir yürüyüş öner. Studio’da incelememi bekle.

1. Studio’da **Rotayı incele** ile öneriyi açın. Kapı geçişlerini ve durakları kontrol edin. Uygunsa **Rotayı kaydet** seçeneğine basın.
2. Blender kuruluysa ve render almak istiyorsanız **Bir rendera izin ver** seçeneğine basın. Ajan bu izinle kayıtlı planın geçerli sürümünde tek bir iş başlatabilir. Planı değiştirirseniz yeniden izin gerekir.
3. Ajana “Güncel planı tekrar oku. Kaydettiğim yürüyüşü taslak kalitede üret. İş tamamlanınca durumu bildir” yazın. Sonucu Studio’da izleyin.

## Araçlar

| Araç | İşlev |
| --- | --- |
| `planfilm_get_plan` | Kayıtlı planı, `revision` sürümünü ve denetim sonuçlarını okur. |
| `planfilm_propose_route` | İnceleme için tek bir rota bırakır. Toplam kare sayısını ve zaman çizelgesini döndürür. |
| `planfilm_render` | Studio izniyle tek iş başlatır. İş arka planda sürer. |
| `planfilm_status` | Planı tekrarlamadan bekleyen öneriyi (`pending`), render iznini (`approved`), işlem durumunu (`busy`), hatayı ve çıktıları bildirir. |

Rota ve render istekleri için son okunan `revision` değerini kullanın. `entry`, zemin katın `openings` dizisinde sıfırdan başlayan giriş sırasıdır. `points`, metre cinsinden 1–99 adet `[x, y]` durağı içerir. İsteğe bağlı `doors` listesindeki her yeni kapıda `wall` duvar numarası, `offset` duvarın başlangıcından itibaren metre cinsinden uzaklıktır. Studio yeni kapıları mevcut açıklıkların sonuna ekleyerek öneriyi hazırlar.

Render türü (`kind`) için tek karede `still`, klipte `clip`, izometrik kurulumda `assembly`, turlarda `walk`, `showcase`, `explore`, `edit`, `exterior` veya `tour` seçin. Turlar zemin katta (`floor=0`) iç mekân görünümüyle (`view=interior`) başlar ve `draft` ya da `final` kalitesinde çalışır. Kurgu filmi (`edit`) ayrıca `360p`, `720p`, `1080p` ve `4k` boyutlarını kabul eder. `cinema` seçeneği iç mekân tek kare ve klipleri içindir.

## Elle kurulum ve sorun giderme

Studio’yu [ilk çalıştırma adımlarıyla](kullanim.md#ilk-çalıştırma) açın. MCP’yi çalıştıracak Python ortamında, proje kökünden aşağıdaki komutu çalıştırın.

```sh
python -m pip install -r requirements-mcp.txt
```

MCP istemcisi proje klasörünü çalışma dizini olarak destekliyorsa Windows’ta `py -3 -m planfilm.mcp --port 8848`, sanal ortamda ise o ortama ait `python -m planfilm.mcp --port 8848` komutunu kullanabilir. İstemci köprüyü kendi başlatır. Terminalden elle başlatırsanız `stdio` üzerinden komut beklediği için ekran boş kalabilir. Köprü yeni bir Studio veya çalışma klasörü açmaz. Yalnızca `127.0.0.1` adresindeki Studio’ya bağlanır.

| Belirti | Yapılacak işlem |
| --- | --- |
| Studio’ya ulaşılamıyor | Studio’nun açık olduğunu ve tarayıcı adresindeki portun MCP ayarıyla eşleştiğini kontrol edin. |
| HTTP 403 | Studio’da ajan erişimini açın. Render isteğinde güncel sürüme tek seferlik izin verin. |
| HTTP 412 | Plan değişti. Ajandan planı yeniden okumasını ve değişiklikleri incelemesini isteyin. |
| Bekleyen öneri var | Yeni rotadan önce mevcut öneriyi Studio’da inceleyin ve kaydedin veya reddedin. |
| MCP kurulumu eksik | İstemcinin kullandığı Python’a `requirements-mcp.txt` bağımlılıklarını kurun. |
