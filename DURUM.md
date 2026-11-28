# Durum — 2026-11-28

1. Repo ve Git akışı
   Yapılan: `/home/coder/cratedigger` içinde Git deposu başlatıldı; uygulama `ai/ilk` dalında hazırlandı ve testler geçtikten sonra `master` dalına birleştirildi. `ai/ilk` dalı korundu.
   Doğrulama: Git dal/commit geçmişi, temiz çalışma ağacı ve `git diff --check` kontrol edildi. `git remote -v` boş; origin olmadığı için push yapılmadı.

2. Navidrome arşivi ve kimlik
   Yapılan: getArtists/getArtist/getAlbumList2, rastgele salt ile u/t/s token auth, API 1.16.1 ve cratedigger istemcisi uygulandı. Ad, MBID, güncel albüm sayıları ve benzersiz albüm toplamı alınır; MBID yoksa en yüksek MusicBrainz skoru ≥90 aranır.
   Doğrulama: Sahte HTTP testleri token hesabını, API parametrelerini, detay önbelleğini, güncel envanteri, kimlik eşiğini ve eşleşmeyenden aday üretilmemesini doğruladı. Gerçek Navidrome hesabına bağlanılmadı.

3. Bağımsız kaynaklar ve hız sınırları
   Yapılan: ListenBrainz Labs, MusicBrainz artist-rels ve isteğe bağlı Discogs stil+etiket modülleri eklendi. MB saniyede bir, Discogs dakikada 60 istekle sınırlandı; 429/5xx için toplam üç deneme ve üstel bekleme uygulandı. Kaynak hataları turun kalanını durdurmaz.
   Doğrulama: Sahte HTTP testleri LB/MB yanıtlarını, Discogs stil+etiket kesişimini, hız beklemelerini, üç denemeyi ve 429 sonrasında başarıyı doğruladı. LB 503 verirken MB adayının not olarak yazılması uçtan uca doğrulandı.

4. Önbellek ve geri bildirim
   Yapılan: `/data/cratedigger.sqlite` içinde 90 günlük sorgu/kaynak önbelleği ve kalıcı `[x]`/`[+]` elemesi eklendi. Klasördeki Markdown tabloları okunur; eski notlar değiştirilmez.
   Doğrulama: Testler 90 günlük sürenin dolmasını, boş sonuç cache'ini, ikinci turda dış kaynak HTTP çağrısı yapılmamasını, işaret ayrıştırmayı ve not silindikten sonra kalıcı elemeyi doğruladı.

5. Puan, eleme ve albüm
   Yapılan: Farklı arşiv sanatçısı + 2×kaynak + ln(1+albüm) ağırlığı; aksan/The/Türkçe harf normalizasyonu ve MBID sahiplik elemesi uygulandı. İlk 50 seçilir, 30'a ulaşılamazsa bulunanlar yazılır. En erken tarihli, ikincil tipsiz Album release-group seçilir.
   Doğrulama: Testler sahip olunan/geri bildirim elemesini, kesin puan sırasını, tekrarsız albüm ağırlığını, 65 adaydan ilk 50'nin seçimini ve albüm sayfalamasını doğruladı.

6. Obsidian notları ve MOC
   Yapılan: Yalnız `20_wiki/kisisel/muzik-kesif/` altında Türkçe başlık/frontmatter, tablolar, işaret açıklaması ve MOC eklemesi eklendi. Dosyalar özel oluşturma ile açılır; çakışmada -2/-3 kullanılır. Güçlü aday eşiklerini karşılamayan yalnız-LB sonuçları için ek `Diğer benzerlik adayları` bölümü kullanıldı.
   Doğrulama: Testler ilk notun baytlarının korunmasını, -2 ekini, MOC'un önceki içeriğinin korunmasını, dışarı yönlenen klasör/MOC sembolik bağlantılarının reddini ve not sembolik bağlantısının üzerine yazılmamasını doğruladı. Bütün not testleri geçici klasörlerde yapıldı; gerçek Obsidian kullanılmadı.

7. Tek tur, kuru çalışma ve günlük
   Yapılan: `python -m cratedigger` ve `--kuru`, eşzamanlı tur kilidi, `/data/cratedigger.log` için boyut sınırlı günlük eklendi. Parola/token ve ham hata URL'leri günlüğe yazılmaz.
   Doğrulama: Entegrasyon testi kuru turda vault'a dosya yazılmadığını, normal turda not oluştuğunu ve sahte parolanın hata günlüğünde bulunmadığını doğruladı; SQLite cache'inde parola/token bulunmadığı ayrıca test edildi.

8. Docker ve kurulum belgeleri
   Yapılan: python:3.12-slim tabanlı, yalnız requests bağımlılığı olan Dockerfile; tek servis/iki volume içeren compose.yaml; .env.ornek; .gitignore/.dockerignore; guncelle.sh ve Türkçe README eklendi. Müzik volume'u ve port yok. README, DS220+ WebDAV paylaşımındaki Obsidian yolunun kullanıcı tarafından doğrulanması gerektiğini ve aylık DSM görev komutunu açıklar.
   Doğrulama: Dosyalar incelendi. `docker build -t cratedigger:local .` yalnız bir kez denendi; Docker kurulu, fakat `/var/run/docker.sock` erişimi `permission denied` ile reddedildi. İmaj oluşturma/çalıştırma bu ortamda doğrulanamadı. Docker build tekrar denenmedi.

9. Test sonuçları ve bütünlük
   Yapılan: Gerçek HTTP'yi yasaklayan fixture ve sahte HTTP yanıtlarıyla 17 test yazıldı. Ara adımlarda yalnız `python3 -m py_compile` kullanıldı.
   Doğrulama: İlk pytest çıktısı `2 failed, 15 passed in 0.45s`. İki başarısız test, mevcut Docker volume kökünü oluşturmayan test kurulumu nedeniyle başarısızdı; geçici vault kökü oluşturuldu, kuru turda boş kalması ve tüm güvenlik beklentileri korundu. Tek düzeltme sonrası sonuç `17 passed in 0.38s`. Hiçbir test iki kez başarısız olmadı; skip/xfail veya beklenti gevşetme yok. Çıktılar `/tmp/cratedigger-pytest.log`, `/tmp/cratedigger-pytest-retry.log` dosyalarına yönlendirildi ve `tail -30` ile okundu. Docker çıktısı `/tmp/cratedigger-docker-build.log` dosyasında. Bu geçici çıktılar Git'e eklenmedi.

10. Kullanıcının yapacakları
    Yapılan: GitHub deposunun kullanıcı tarafından açılması, DS220+ clone/.env/volume kurulumu ve aylık görev adımları README'ye yazıldı. Gerçek .env veya sır oluşturulmadı; diğer repolar, ~/tools ve müzik dosyaları değiştirilmedi.
    Doğrulama: Bu adımlar henüz kullanıcı ortamında uygulanmadı. GitHub'da boş `emrahoncu81/cratedigger` deposunu açın; yerelde `git remote add origin https://github.com/emrahoncu81/cratedigger.git` ve `git push -u origin master` çalıştırın (istenirse `git push origin ai/ilk`). NAS'ta clone edin, .env'yi doldurun, OBSIDIAN_HOST_DIR yolunu/izinlerini doğrulayın, imajı oluşturup önce `--kuru` turunu çalıştırın; ardından aylık DSM görevini kurun.
