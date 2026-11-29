# Cratedigger

Emrah'ın Navidrome FLAC arşivindeki sanatçılardan yeni sanatçılar keşfeden, tek tur çalışıp çıkan Python 3.12 aracı. Yerel kural tabanlı puanlama kullanır; LLM, yapay zekâ modeli, müzik dosyası erişimi, web sunucusu ve açık port yoktur. Çalışma zamanı bağımlılığı yalnız `requests` paketidir. Intel J4025 ve 6 GB RAM'li DS220+ için tek süreç ve tek Docker imajı kullanılır; Compose bellek sınırı 512 MB'tır. `cpus:` sınırı Synology çekirdeğinde (CPU CFS kotası) desteklenmediği için compose.yaml'dan kaldırılmıştır; geri eklemeyin.

## Kurulum

DS220+'ta Container Manager ve Git bulunan bir SSH terminalinde (DSM'de Docker komutları yönetici yetkisiyle, `sudo docker compose ...` biçiminde çalışır):

```sh
git clone https://github.com/emrahoncu81/cratedigger.git
cd cratedigger
cp .env.ornek .env
chmod 600 .env
mkdir -p data   # Synology bind mount ./data klasörünü kendisi oluşturmaz.
# .env dosyasını kendi bilgilerinizle düzenleyin.
sudo docker compose build
sudo docker compose run --rm cratedigger --kuru
sudo docker compose run --rm cratedigger
```

`OBSIDIAN_HOST_DIR`, DS220+ üzerindeki WebDAV paylaşımındaki **obsidian klasörünün NAS'taki gerçek yerel yoludur**; WebDAV URL'si veya bilgisayardaki sürücü yolu değildir. Örnekteki `/volume1/webdav/obsidian` varsayımsaldır. Kullanıcı bu yolu DSM File Station/paylaşım ayarlarından doğrulamalıdır. Yanlış yol seçilirse Docker boş bir klasör oluşturabilir. Çalıştırmadan önce `test -d /gercek/yol/obsidian` ile kontrol edin. Container'ın bu klasöre ve `./data` dizinine yazma izni olmalıdır.

Müzik arşivi Docker'a volume olarak **bağlanmaz**. Navidrome'a yalnız API üzerinden erişilir. Obsidian kök klasörü `/obsidian` olarak bağlanır; uygulama yalnız `20_wiki/kisisel/muzik-kesif/` altını okur ve yazar. Bu alt yoldaki sembolik bağlantılar reddedilir. Aynı veri klasörünü kullanan eşzamanlı turlar kilitle engellenir. Hedef klasörü eşzamanlı başka süreçlerle taşımayın.

## .env ayarları

| Değişken | Açıklama |
| --- | --- |
| `NAVIDROME_URL` | Navidrome kök URL'si; varsa alt yol dahil, `/rest` eklemeden |
| `NAVIDROME_USER` | Kütüphaneyi okuyabilen kullanıcı |
| `NAVIDROME_PASS` | Parola; her istekte rastgele salt ve MD5 token ile kullanılır |
| `CRATEDIGGER_EPOSTA` | MusicBrainz User-Agent iletişim adresi; gerçek e-posta girin |
| `DISCOGS_TOKEN` | İsteğe bağlı kişisel Discogs token; boşsa modül atlanır |
| `OBSIDIAN_HOST_DIR` | NAS üzerindeki doğrulanmış Obsidian klasör yolu |

Compose `.env` dosyasını yükler. Doğrudan Python çalıştırmak isterseniz değişkenleri kendiniz ortama aktarın; Python `.env` dosyasını otomatik okumaz. `DATA_DIR` varsayılan `/data`, `OBSIDIAN_DIR` varsayılan `/obsidian` değerindedir. Compose bunları volume hedeflerine sabitler. `.env` içinde `$`, boşluk veya `#` içeren sırları Compose kurallarına göre tek tırnakla yazın. `.env` ve `data/` Git'e, `.env` Docker build bağlamına girmez.

## Bir turda ne olur?

1. Önceki keşif notlarının tablo satırlarındaki `[x]` ve `[+]` işaretleri SQLite'a kalıcı olarak kaydedilir. Not silinse bile eleme sürer; ret kararı sonradan `[+]` ile silinmez. Keşif klasöründeki Markdown notları okunur; eski notlar değiştirilmez.
2. `getArtists`, `getArtist`, `getAlbumList2` ile sanatçı adları, MBID'ler, sanatçı başına albüm sayıları ve benzersiz albüm toplamı alınır. Envanter her tur günceldir; sanatçı ayrıntısı 90 gün önbellektedir.
3. MBID'si olmayan/geçersiz olan sanatçı MusicBrainz'de aranır. En yüksek skorlu sonuç en az 90 ise kullanılır. Bu, ad tabanlı bir eşleştirmedir; adaşlarda hata yapabilir. Eşleşmeyen sanatçıdan aday üretilmez.
4. ListenBrainz Labs `similar-artists`, MusicBrainz sanatçı ilişkileri ve token varsa Discogs ayrı ayrı çalışır. Bir kaynak hata verirse diğerleri devam eder. ListenBrainz hazır benzerlik verisi kullanılır; uygulama model çalıştırmaz/eğitmez. Her 25 arşiv sanatçısında günlüğe ilerleme satırı yazılır (`125/601 sanatçı, önbellekten 90`).
5. Sahip olunanlar ve geri bildirim listesi elenir. Kalan adayların dinleyici sayısı ListenBrainz popülerlik API'sinden (`POST /1/popularity/artist`, istek başına 100 MBID) alınır ve 90 gün önbellekte tutulur; API hata verirse ceza uygulanmaz, günlüğe tek uyarı yazılır ve tur sürer.
6. En çok 50 aday bölümlere ayrılır (aşağıya bakın). Eleme sonrası 30'dan az aday kalırsa bulunanların tamamı yazılır.
7. Seçilen her aday için MusicBrainz'de resmî (`Official`) albüm yayınları release-group bilgisiyle taranır. Yalnız ikincil tipi olmayan `Album` release-group'ları (Compilation, Live, Demo, Remix, Soundtrack, Mixtape/Street, Interview, Spokenword, DJ-mix hariç) aday olur; en çok yayını olan, eşitlikte en erken tarihli olan yazılır. Uygun albüm yoksa hücre `—` olur.

Puan formülü:

```text
ağırlık(arşiv sanatçısı) = min(2, 1 + log2(1 + albüm sayısı) / 4)
katkı(arşiv sanatçısı)  = ağırlık × en yüksek kaynak katkısı (0–1)
ham puan = Σ katkı + 2 × farklı kaynak sayısı (LB/MB/DC)
puan     = ham puan / (1 + log10(1 + dinleyici sayısı / 1000))
```

ListenBrainz'de her arşiv sanatçısının benzer listesinin yalnız ilk 10'u sayılır; katkı, listedeki en yüksek skora bölünerek 0–1'e getirilir. MusicBrainz ilişki katkısı 1'dir; Discogs katkısı listedeki en yüksek ağırlığa göre 0–1'dir. Aynı arşiv sanatçısı üç kaynakta da görünse katkısı yalnız bir kez eklenir; çok albümlü sanatçının ağırlığı 2 ile sınırlıdır. Popülerlik cezası, her sanatçının benzeri çıkan ünlülerin listeyi doldurmasını engeller. Puan eşitse normalleştirilmiş ad ve MBID sırası belirleyicidir. Ad normalizasyonu küçük harf, aksan kaldırma, Türkçe ı→i, boşluk birleştirme ve baştaki `The ` kaldırmayı kapsar. MBID ile sahiplik de kontrol edilir.

MusicBrainz ilişkilerinde yalnız `member of band` (iki yön: üyeler ve üyesi olunan gruplar) ve `collaboration` kullanılır; `is person`/gerçek ad, `supporting musician`, tribute gibi ilişkiler aday üretmez. Discogs, kaynak sanatçının ilk 20 yayınından en sık üç stil+etiket çiftini çıkarır; her çiftin ilk 50 arama sonucundan koleksiyon sahipliği (`community.have`) yüksek ilk 10 yayının gerçek sanatçı kredilerini inceler. En fazla 30 sanatçı adı MusicBrainz'de doğrulanır. Bu sınırlı bir katalog örneklemesidir, Discogs genelinde kesin popülerlik sıralaması değildir.

## Notlar ve geri bildirim

Not adı `2026-11_muzik-kesif_yeni-sanatci-onerileri.md` biçimindedir. Aynı ay ikinci tur `-2`, üçüncü tur `-3` eki alır; mevcut dosya asla açılıp üzerine yazılmaz. MOC yoksa oluşturulur; varsa içeriği korunarak sonuna tek bağlantı satırı eklenir.

Her aday yalnız bir bölümde görünür:

- `Güçlü adaylar`: en az iki farklı kaynak ya da en az üç arşiv sanatçısından katkı alan, popülerlik cezası sonrası ilk 20.
- `Yan projeler ve ilişkiler`: MusicBrainz ilişki katkısı en büyük 10 aday.
- `Stil ve plak şirketi keşfi`: Discogs katkısı en büyük 10 aday; token yoksa bölümde yalnız `Discogs anahtarı yok.` yazar.
- `Diğer adaylar`: toplam 50'ye kadar kalanlar, puan sırasıyla.

Neden alanında katkısı en yüksek en çok üç arşiv sanatçısı (katkı sırasıyla) ve LB/MB/DC kaynak kısaltmaları bulunur. Bağlantı sütunu `[MB](https://musicbrainz.org/artist/<mbid>)` biçimindedir. Notun sonunda, MBID'si olmayan ve MusicBrainz'de bulunamayan arşiv sanatçıları `Kimliği bulunamayan arşiv sanatçıları` bölümünde virgülle listelenir (Picard ile etiketlemek için); hepsi eşleşmişse bölüm yazılmaz.

Tablodaki `[ ]` hücresini elle değiştirin: `[x]` ilgilenmiyorum, `[+]` aldım/dinleyeceğim. İkisi de sonraki turlarda elenir. Önceki işaretsiz öneriler yeniden gelebilir. Çıktı saf Markdown'dır; eklenti, HTML veya callout gerekmez.

`--kuru` not/MOC oluşturmaz veya değiştirmez; stdout'a sayısal özet verir. API sorguları, önbellek, geri bildirim SQLite kaydı ve günlük yine çalışır. Gerçek not yazılmadan önce bağlantı/izin kontrolü için kullanın.

## Önbellek, sınırlar ve hata ayıklama

`/data/cratedigger.sqlite` başarılı sorguları ve tam kaynak sonuçlarını 90 gün saklar. Boş başarılı sonuçlar da saklanır; hata yanıtları saklanmaz. Yeni/süresi dolan sanatçılar tekrar sorgulanır. Navidrome envanter çağrıları bu kuralın dışındadır. Discogs token'ı sonradan eklenirse bu kaynak ilk kez sorgulanır. Gerektiğinde `LISTENBRAINZ_ALGORITHM` ortam değişkeniyle Labs algoritması değiştirilebilir; varsayılan `session_based_days_7500_session_300_contribution_5_threshold_10_limit_100_filter_True_skip_30`.

MusicBrainz en fazla saniyede bir, Discogs en fazla dakikada 60 istek alır. 429/5xx ve bağlantı hatalarında toplam üç deneme, üstel bekleme uygulanır; sayısal `Retry-After` beklemesi de korunur. İlk tur büyük arşivde saatler sürebilir; sonraki turlar cache kullanır. İşlem sıralıdır; paralel istek veya arka plan sunucusu yoktur.

Günlük `data/cratedigger.log` altında tutulur; 1 MB sınırında iki yedekle döner. Her hata satırında kaynak (LB/MB/DC/Navidrome), sanatçı adı ve HTTP kodu ya da istisna sınıfı bulunur, örneğin `MB hatası: sanatçı=Tarkan, HTTP 503`. Parola/token, istek URL'si/sorgu parametreleri ve ham istisna mesajları günlüğe yazılmaz. Özet hata sayısını gösterir. Kaynaklardan hiç sonuç alınamayan tur da boş not üretebilir; günlük ve bağlantıyı kontrol edin. Yerel önbellek ve günlük yalnız size ait olmalıdır.

Tek turu güncellemek için `./guncelle.sh` çalıştırın. Bu betik yalnız `git pull --ff-only && docker compose build` yapar; kaynak depoda `origin` ayarlanmış olmalıdır. DSM'de Docker yetkisi gerektiğinden `sudo ./guncelle.sh` ya da yönetici kabuğu kullanın.

## DSM Görev Zamanlayıcı

DSM → Denetim Masası → Görev Zamanlayıcı → Oluştur → Zamanlanmış Görev → Kullanıcı tanımlı komut dosyası. Docker erişimi ve vault yazma izni olan kullanıcıyı seçin. Ayda bir, örneğin her ayın 1'inde 04:00'te çalıştırın. Aşağıdaki repo yolunu NAS'taki gerçek clone yoluyla değiştirin:

```sh
cd /volume1/docker/cratedigger && /usr/local/bin/docker compose run --rm cratedigger
```

Görevi `root` kullanıcısıyla çalıştırın; elle SSH'den çalıştırırken aynı komutun başına `sudo` ekleyin.

NAS'ta Docker komutunun konumunu `command -v docker` ile doğrulayın; gerekiyorsa `/usr/local/bin/docker` yolunu değiştirin. Önce elle `--kuru` turu yapın. Çalışan tur varken ikinci görev başlayamaz. Zamanlayıcı bir sunucu başlatmaz; her tur biter ve konteyner silinir.

## Geliştirme ve test

Python 3.12:

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[test]'
.venv/bin/python -m py_compile cratedigger/*.py cratedigger/kaynaklar/*.py
.venv/bin/python -m pytest -q > /tmp/cratedigger-pytest.log 2>&1
tail -30 /tmp/cratedigger-pytest.log
```

Testler sahte HTTP yanıtları kullanır; gerçek HTTP ağ çağrıları test fixture'ı tarafından yasaklanır. Test bağımlılığı yalnız geliştirme ortamındadır, Docker imajına eklenmez.

API referansları: [Subsonic](https://www.subsonic.org/pages/api.jsp), [MusicBrainz API](https://musicbrainz.org/doc/MusicBrainz_API), [MusicBrainz arama](https://musicbrainz.org/doc/MusicBrainz_API/Search), [ListenBrainz popülerlik API](https://listenbrainz.readthedocs.io/en/latest/users/api/popularity.html), [ListenBrainz benzer sanatçı şeması](https://github.com/metabrainz/listenbrainz-server/blob/master/listenbrainz/labs_api/labs/api/similar_artists.py), [Discogs API](https://www.discogs.com/developers).
