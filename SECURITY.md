# Security

English · [Türkçe](#güvenlik-türkçe)

## Supported version

The [latest release](https://github.com/furkancavlak/planfilm/releases/latest) and `main` are supported. A fix goes to `main` first and reaches users with a new release; older releases get no fixes.

## What counts as a security problem

PlanFilm runs on your own computer. The Studio listens only on `127.0.0.1` and refuses requests whose `Host` or `Origin` is not its own local address. The Blender download is checked against a pinned size and SHA-256 before it is unpacked. A problem that gets around protections like these counts, for example:

- a way for a web page, a drawing or a plan file to make the local Studio do something the user did not ask for;
- a downloaded archive (Blender, textures, models) that is used without being verified;
- a path in a plan, a request or an archive that makes PlanFilm write or delete files outside the project folder or the Studio workspace;
- a drawing or a plan being sent to a model provider while sharing is turned off.

A bug that only breaks a render or crashes the Studio, without one of these effects, is a normal bug: please use the [bug report form](https://github.com/furkancavlak/planfilm/issues/new/choose).

## How to report

Report it privately at <https://github.com/furkancavlak/planfilm/security/advisories/new>. Do not open a public issue or discussion about it.

Please include:

- what an attacker can do, in one or two sentences;
- the steps or a small file that shows it;
- your operating system and the version you tested (`git describe --tags --always`);
- how you would fix it, if you have an idea.

## What to expect

The maintainer will answer as soon as possible. This is a small volunteer project, so there is no bug bounty. Once a release has the fix, the advisory can be published with credit to you if you want it.

---

## Güvenlik (Türkçe)

### Desteklenen sürüm

[Son sürüm](https://github.com/furkancavlak/planfilm/releases/latest) ve `main` desteklenir. Düzeltme önce `main` dalına girer, kullanıcılara yeni bir sürümle ulaşır; eski sürümler düzeltme almaz.

### Ne güvenlik sorunu sayılır

PlanFilm kendi bilgisayarında çalışır. Studio yalnızca `127.0.0.1` adresini dinler ve `Host` ya da `Origin` başlığı kendi yerel adresi olmayan istekleri reddeder. Blender indirmesi açılmadan önce sabitlenmiş boyut ve SHA-256 değeriyle denetlenir. Bu tür korumaların etrafından dolaşan bir sorun güvenlik sorunu sayılır, örneğin:

- bir web sayfasının, bir çizimin ya da bir plan dosyasının yerel Studio'ya kullanıcının istemediği bir şey yaptırabilmesi;
- indirilen bir arşivin (Blender, dokular, modeller) denetlenmeden kullanılması;
- bir plandaki, bir istekteki ya da bir arşivdeki yolun PlanFilm'e proje klasörünün ya da Studio çalışma alanının dışında dosya yazdırması ya da sildirmesi;
- paylaşım kapalıyken bir çizimin ya da planın bir model sağlayıcısına gönderilmesi.

Bu etkilerden biri olmadan yalnızca render'ı bozan ya da Studio'yu çökerten bir hata normal hatadır: lütfen [hata bildirme formunu](https://github.com/furkancavlak/planfilm/issues/new/choose) kullan.

### Nasıl bildirilir

Gizli olarak <https://github.com/furkancavlak/planfilm/security/advisories/new> adresinden bildir. Bu konuda herkese açık bir konu ya da tartışma açma.

Şunları ekle:

- bir saldırganın ne yapabildiğini, bir iki cümleyle;
- bunu gösteren adımları ya da küçük bir dosyayı;
- işletim sistemini ve denediğin sürümü (`git describe --tags --always`);
- bir fikrin varsa nasıl düzeltilebileceğini.

### Ne beklemeli

Bakımcı olabildiğince çabuk yanıt verir. Bu küçük, gönüllü bir proje; ödül (bug bounty) yoktur. Düzeltme bir sürümle yayımlandıktan sonra, istersen adın anılarak bildirim yayımlanabilir.
