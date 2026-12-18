# Kendi hesabınızla görsel inceleme

PlanFilm ilk açılışta yerel çalışır. Bir model bağlamak isteğe bağlıdır. Blender kendi bilgisayarınızda çalışır. Model çağrıları seçtiğiniz sağlayıcıya gider ve o hesaptaki kullanım hakkını tüketebilir. Hesabınızda ücretli kullanım açıksa ücret doğabilir.

## Bağlantı

1. Kullanmak istediğiniz aracı kendi bilgisayarınıza kurun. [Claude Code kurulumu](https://code.claude.com/docs/en/setup) veya [Codex CLI kurulumu](https://developers.openai.com/codex/cli/) ile başlayabilirsiniz. Gerekirse kurulumdan sonra Studio’yu kapatıp açın.
2. Plan adımında sağlayıcıyı seçin. Opus için Claude Code, Astra için Codex kullanılır. Studio, komut satırı aracındaki mevcut oturumu kontrol eder. Oturum yoksa resmi giriş akışını açın. Şifre veya erişim anahtarını PlanFilm’e yazmayın.
3. Giriş sağlayıcının ekranında tamamlanınca bağlantıyı yenileyin. Bir hesabın açık olması, belirli bir modele erişim veya kalan kota garantisi vermez. Erişim sorunu olduğunda yerel akış kullanılabilir.
4. Yalnızca göndermeye yetkili olduğunuz planlar için veri paylaşımını açın. Bu seçenek açıkken yeni bir JPG veya PNG seçmeniz ilk çağrıyı başlatır. Çizimi önceden seçtiyseniz “Ajanları başlat” düğmesini kullanın. Sağlayıcı seçimi ve onay bu sekmede saklanır. En geniş katın teraslar dahil gerçek enini metre cinsinden girin ve devam edin. Onaylı bir çizim aynı ölçekte yeniden kullanıldığında kayıt korunur.

Terminalden giriş yapmak isterseniz Claude Code için `claude auth login`, Codex için `codex login` kullanın. Hesap değiştirme ve çıkış işlemleri de ilgili araçtan yönetilir. Studio’da yerel moda dönmek sağlayıcının oturumunu kapatmaz.

## Çizimden önizlemeye

- **Mimar** çizimin görselini inceler. Siz ölçüyü yazarken oda ilişkilerini ve kontrol gerektiren alanları değerlendirir.
- **İç mimar** yerel olarak ölçülendirilen planı ve olası yerleşimleri ilk bulgularla birlikte değerlendirir. Seçilen öneri önizlemeye taşınır. Yerleşim seçimini değiştirebilirsiniz.
- **Görsel inceleme** Blender kuruluysa geçici bir kare kullanır. Model, çizimle karşılaştırarak kadrajı ve yerleşimi yorumlar. Uygun bir alternatif varsa tek bir düzeltme denemesi yapılabilir.

İş başına en fazla üç model çağrısı yapılır. Tekrar denemek yeni bir iş başlatır. Yükleme sırasındaki taslak genel yerleşim içindir. İstek adımındaki mobilya, çevre, kamera ve metin seçimlerinizi son önizlemede ayrıca kontrol edin. Kayıt ve nihai üretim için sizin onayınız gerekir. Çizimdeki ölçüleri, duvarları ve geçişleri kontrol edin. Bir model görünmeyen ayrıntıları yanlış yorumlayabilir.

## Veriler ve sınırlar

- Yalnızca kendi bilgisayarınızdaki güvenilir Studio oturumunda kullanın. Yerel sunucuyu internete açmayın.
- Seçilen sağlayıcı küçültülmüş çizim görüntüsünü, sayısal özeti, yerleşim şemalarını ve varsa taslak kareyi işleyebilir. Dosya üstverisi temizlense de görselin üzerinde yazılı isimler, adresler ve proje bilgileri görünür. Önce bunları kapatın. Sağlayıcının kendi veri ve saklama ayarları geçerlidir.
- İptal etmek sonraki adımları durdurur. Daha önce gönderilen veriyi veya kullanılan kotayı geri almaz. Başlatılmış yerel Blender işleminin bitmesi zaman alabilir.
- JSON, Avlu örneği ve kayıtlı proje ile devam etme seçenekleri otomatik model çağrısı başlatmaz. Editördeki [MCP bağlantısı](mcp.md) kayıtlı planı harici bir ajanın kullanması içindir ve ayrıca açılır.

## Dağıtım

PlanFilm, kurulu resmi CLI aracını kullanır ve hesabı kendisi yönetmez. Özellikle bir müşteri hizmeti sunmadan veya aracı ürününüze dahil etmeden önce [Claude Code kullanım koşullarını](https://code.claude.com/docs/en/legal-and-compliance), [Codex kimlik doğrulama seçeneklerini](https://developers.openai.com/codex/auth/) ve [Codex otomasyon kılavuzunu](https://developers.openai.com/codex/noninteractive/) inceleyin. Paylaşılan bir sağlayıcı hesabını başkaları adına kullanmayın.
