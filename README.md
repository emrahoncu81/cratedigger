# cratedigger v2

Navidrome arşivinden yola çıkarak arşive girmeye değer, baştan sona dinlenecek albümler öneren Python 3.12 aracı. Her tur iki Markdown notu üretir: yabancı ve yerli albümler. Her notta **Kanon** ve **Senin için** vardır. 1960'lardan bugüne on yılları kapsar. Kalite kaynağı Discogs topluluk oylarıdır; LLM, RYM/AllMusic/AOTY kazıma, Last.fm, Spotify ve web arayüzü kullanılmaz.

Kanon, havuzdaki albümleri arşiv zevkinden bağımsız kaliteye göre sıralar. Sitewide ListenBrainz tüm zamanlar istatistiğinin ilk 1000 release-group'u ve benzer sanatçı havuzunun albümleri kullanılır. Bu bir katalog örneklemesidir; dünyadaki tüm albümlerin kesin sıralaması değildir. Türkiye sanatçıları için MB ülke araması → LB popülerlik sırası → ilk 600 sanatçının albümleri kodda hazırdır; 2026-11-29 doğrulamasında MB araması HTTP 503 döndürdüğü için bu alt kaynak kapalıdır. Ayrıntılar DURUM.md'de. Diğer kaynaklar çalışmaya devam eder.

Senin için, arşivde olmayan benzer sanatçıların en kaliteli albümlerini sanatçı benzerliğiyle birlikte sıralar. Kanonda bulunan albüm burada tekrarlanmaz. Kanonda arşiv sanatçısının sahip olmadığınız albümü bulunabilir; Neden sütununda belirtilir. Arşivde bulunan albümler her iki bölümden de elenir.

## DSM ile kullanım

Repo public olduğunda token gerekmez. Projeyi `/volume1/docker/cratedigger` altında bulundurun. `.env.ornek` dosyasını `.env` adıyla kopyalayın; **DSM File Station + Metin Düzenleyici** ile Navidrome, Discogs ve Obsidian değerlerini doldurun. Mevcut `.env` dosyasının üzerine yazmayın; yeni ayarlar yazılmazsa varsayılanları kullanılır.

`OBSIDIAN_HOST_DIR`, NAS'taki Obsidian klasörünün gerçek yerel yoludur; WebDAV URL'si değildir. Örnekteki `/volume1/webdav/obsidian` varsayımsaldır. File Station/paylaşım ayarlarından doğrulayın. Container bu klasöre ve `data/` dizinine yazabilmelidir. Müzik dosyaları Docker'a bağlanmaz; Navidrome API'si okunur.

Görev Zamanlayıcı › Oluştur › Zamanlanmış Görev › Kullanıcı tanımlı komut dosyası:

| Görev | Kullanıcı | Zaman | Komut |
| --- | --- | --- | --- |
| cratedigger - aylik tur | root | Aylık, 1. gün 03:17 | `/volume1/docker/cratedigger/calistir.sh` |
| cratedigger - guncelle | root | Elle çalıştırma | `/volume1/docker/cratedigger/guncelle.sh` |

Önce güncelleme görevini, ardından aylık turu bir kez elle Çalıştır seçeneğiyle çalıştırın. İlk tur saatler sürebilir. Betikler `data/` yoksa oluşturur, tarihli başlıkla `data/zamanlayici.log` dosyasına ekler ve hata kodunu korur. Root dışında çağrılırsa sudo ile yeniden başlar. Güncelleme git pull'u klasör sahibi olarak (`sudo -u "$(stat -c %U .)" git pull --ff-only`), imaj derlemesini root olarak çalıştırır. Aylık görev imajı çalıştırıp çıkar; sunucu başlatmaz. Aynı veri klasöründeki eşzamanlı turlar kilitlenir.

## Ayarlar

Compose `.env` dosyasını yükler. Geçersiz sayısal değerler varsayılana döner ve sır değeri yazılmadan WARNING üretilir. Kotalar ve bekletme negatif olamaz; minimum oy, sanatçı sınırı ve benzer sayısı pozitiftir.

| Değişken | Varsayılan | Açıklama |
| --- | --- | --- |
| NAVIDROME_URL | — | Kök URL; varsa alt yol dahil, `/rest` eklemeden |
| NAVIDROME_USER | — | Kütüphaneyi okuyabilen kullanıcı |
| NAVIDROME_PASS | — | Parola; API isteğinde rastgele salt + MD5 token |
| CRATEDIGGER_EPOSTA | — | MB User-Agent için iletişim e-postası |
| DISCOGS_TOKEN | — | Kalite doğrulaması için kişisel Discogs token; yoksa albüm önerilmez |
| OBSIDIAN_HOST_DIR | — | NAS'taki gerçek Obsidian klasörü |
| YABANCI_KANON | 90 | Yabancı Kanon kotası |
| YABANCI_SENIN | 40 | Yabancı Senin için kotası |
| YERLI_KANON | 50 | Yerli Kanon kotası |
| YERLI_SENIN | 20 | Yerli Senin için kotası |
| SANATCI_BASINA_EN_FAZLA | 5 | Notun tamamında sanatçı başına albüm sınırı |
| DEKAD_BASLANGIC | 1960 | İlk on yıl; 10'un katı, 1960–bugün |
| BEKLETME_AY | 3 | İşaretsiz albümün tekrar gösterilmesine kadar takvim ayı |
| BENZER_SAYISI | 20 | Her arşiv sanatçısı için LB benzer listesinin ilk N'i |
| YABANCI_MIN_OY | 20 | Kesin asgari Discogs oy sayısı |
| YERLI_MIN_OY | 5 | Kesin asgari Discogs oy sayısı |
| YABANCI_ESIK | 3.90 | Yabancı kalite eşiği (0–5) |
| YERLI_ESIK | 3.70 | Yerli kalite eşiği (0–5) |
| MB_ILISKI | 0 | 0 kapalı; 1 MB ilişki kaynağını açar |

`.env` içinde `$`, boşluk ve `#` içeren sırları Compose kurallarına göre tek tırnakla yazın. `.env` ve `data/` Git'e, `.env` Docker build bağlamına girmez. Doğrudan Python çağrısı `.env` okumaz; değişkenleri ortama aktarın. `DATA_DIR=/data`, `OBSIDIAN_DIR=/obsidian`; Compose bunları volume hedeflerine sabitler.

## Seçim ve puan

Albüm birimi MusicBrainz release-group'tur: primary-type Album, secondary-types boş ve en az bir Official release. Compilation, Live, Demo, Remix ve diğer ikincil tipler elenir. Önce MB url-rels içindeki Discogs master bağlantısı kullanılır. Yoksa Discogs master aramasında normalize başlık ve yıl ±1 eşleşmesi aranır; birden çok master eşleşirse albüm atlanır. Puan master'ın `main_release` yayınının `community.rating` alanından gelir:

```text
v = oy sayısı; R = ortalama; m = listenin MIN_OY ayarı
C = o listeye ait 90 günlük albüm önbelleğinin ortalama R değeri (boşsa 3.8)
kalite = (v×R + m×C)/(v+m) + min(0.25, 0.05×log10(1+have+want))
```

Oy minimumun veya kalite eşiğin altındaysa albüm girmez. Kotalar zayıf albümlerle tamamlanmaz. Sanatçının MB country/area bilgisi Türkiye ise veya Discogs main_release ülkesi Turkey ise yerli; belirsizse yabancıdır.

Kanon kotası on yıllara eşit bölünür; kalan ilk on yıllara birer eklenir. Boş pay en yakın on yıla, eşit uzaklıkta önce sonrakiye aktarılır. Her on yıl ayrı alt başlıktır. Özet hem ilk boş payı hem aktarım sonrasındaki açıkları kaynak on yıla göre gösterir. Sanatçı sınırını geçen albümler arasında kalite puanı en yüksek olanlar korunur.

Benzer sanatçı puanlaması önceki ağırlık tavanını ve popülerlik cezasını korur:

```text
ağırlık = min(2, 1 + log2(1 + arşiv albüm sayısı)/4)
katkı = ağırlık × kaynak içi normalize benzerlik (0–1)
ham sanatçı puanı = Σ arşiv sanatçısı katkısı + 2×farklı kaynak sayısı
sanatçı puanı = ham / (1 + log10(1 + LB dinleyici/1000))
Senin için puanı = adaylar arasında 0–1 normalize sanatçı puanı × kalite
```

LB popülerlik hatasında ceza uygulanmaz ve tek WARNING yazılır. Neden sütununda en yüksek katkılı en çok üç tekil ana arşiv sanatçısı görünür. Adlar ` & `, ` and `, ` ve `, `, `, ` feat. `, ` ft. `, ` x `, ` with `, ` / ` ile bölündüğünde tüm parçalar arşivdeyse ortak ad Senin için'e girmez. Neden tekilleştirmesinde ilk parça kullanılır. Normalizasyon: küçük harf, aksanları kaldırma, Türkçe ı→i, boşluk birleştirme, baştaki The kaldırma.

Navidrome `getAlbumList2` tüm sayfalardan güncel envanteri getirir. MBID varsa release/release-group eşleşmesi, MBID yoksa normalize sanatçı+albüm adıyla sahiplik denetlenir. Release kimliği MB üzerinden release-group'a çözülür; çözüm hatası günlükte belirtilir.

## Notlar ve geri bildirim

Yalnız `20_wiki/kisisel/muzik-kesif/` altında okuma/yazma yapılır. Alt yol ve MOC sembolik bağlantıları reddedilir. Notlar `2026-11_muzik-kesif_yabanci-albumler.md` ve `2026-11_muzik-kesif_yerli-albumler.md` biçimindedir. Çakışmada `-2`, `-3` eklenir; mevcut notun üzerine yazılmaz. MOC'a her yeni not için bir satır eklenir, mevcut satırlar korunur.

Tablodaki İşaret hücresini değiştirin: `[x]` albüme kalıcı ret, `[+]` kalıcı alındı. İşaretsiz gösterim ayarlanan ay süresince bekletilir; ilk/son gösterim ve karar SQLite'ta kalır. Eski sanatçı notları yalnız okunur: `[x]` sanatçıyı Senin için'den çıkarır, `[+]` bilgi olarak saklanır ve tek başına sanatçıyı elemez. Albüm kararları MB release-group bağlantısından okunur. Eski ret daha sonraki artı işaretiyle silinmez.

Her notta kesintisiz sıra numarası, albüm, sanatçı, yıl, ilk iki Discogs stili, iki ondalıklı kalite puanı, oy sayısı, neden ve DC/MB bağlantıları vardır. Kimliği bulunamayan arşiv sanatçıları yalnız yabancı notta bir kez yer alır. Özet havuz, eleme ve kota eksiklerini gösterir.

## Önbellek ve günlük

SQLite şeması ek tablolarla genişler; mevcut önbellek ve geri bildirim silinmez. Başarılı HTTP sonuçları ve tamamlanan her albüm 90 gün saklanır. Hatalar başarı gibi saklanmaz; yarıda kesilen tur yeniden çalıştırıldığında tamamlanmış albümler önbellekten gelir. Navidrome envanteri her tur günceldir. Gösterimler yalnız not yazıldıktan sonra kaydedilir.

MB 1 istek/sn, Discogs 60 istek/dk; Discogs kalan kota başlıkları izlenir ve tükenince beklenir. LB istekleri arasında kısa bekleme vardır. 429/5xx ve bağlantı hatalarında en çok üç deneme ve Retry-After beklemesi korunur. Her 50 albümde INFO ilerleme yazılır. Günlük `data/cratedigger.log` (1 MB, iki yedek), betik çıktıları `data/zamanlayici.log`. Günlüğe URL, parola/token veya ham istisna mesajı yazılmaz. Kaynak hatası diğer kaynakları durdurmaz; boş not çıkarsa özet ve günlüğü inceleyin.

## İleri düzey

Intel J4025 / 6 GB DS220+ için tek süreç, Compose bellek sınırı 512 MB. `cpus:` sınırı Synology çekirdeğinde CPU CFS kotası desteklenmediği için eklenmemelidir. Docker komutları DSM'de yönetici yetkisi gerektirir; SSH'de `sudo` kullanın. Repo önceden klonlanmışsa:

```sh
cd /volume1/docker/cratedigger
cp .env.ornek .env  # Yalnız .env henüz yoksa.
chmod 600 .env
mkdir -p data       # Synology bind mount klasörünü önceden oluşturun.
chmod +x calistir.sh guncelle.sh
sudo ./guncelle.sh
sudo ./calistir.sh --kuru
sudo ./calistir.sh
```

`--kuru` not/MOC ve gösterim kaydı yazmaz; API, önbellek, geri bildirim içe alma ve günlük çalışır. Önce klasör yolunu/izinleri doğrulayın. NAS'ta `command -v docker` ile Docker yolunu kontrol edin; görev ortamında bulunamıyorsa betikte tam yolu kullanın.

Geliştirme:

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[test]'
.venv/bin/python -m py_compile cratedigger/*.py cratedigger/kaynaklar/*.py
bash -n calistir.sh guncelle.sh
.venv/bin/python -m pytest -q > /tmp/cratedigger-pytest.log 2>&1
tail -30 /tmp/cratedigger-pytest.log
```

Testler sahte yanıtlar kullanır; gerçek ağ çağrıları fixture tarafından engellenir. API referansları: [MB API](https://musicbrainz.org/doc/MusicBrainz_API), [MB arama](https://musicbrainz.org/doc/MusicBrainz_API/Search), [LB istatistik](https://listenbrainz.readthedocs.io/en/latest/users/api/statistics.html), [LB sınırlar](https://listenbrainz.readthedocs.io/en/latest/users/api/core.html#constants), [LB popülerlik](https://listenbrainz.readthedocs.io/en/latest/users/api/popularity.html), [LB benzer sanatçı şeması](https://github.com/metabrainz/listenbrainz-server/blob/master/listenbrainz/labs_api/labs/api/similar_artists.py), [Discogs API](https://www.discogs.com/developers), [Subsonic](https://www.subsonic.org/pages/api.jsp).
