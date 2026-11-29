# Durum — 2026-11-29 (puan düzeltme turu, dal `ai/puan`)

1. Benzerlik katkısı ve albüm ağırlığı
   Yapılan: ListenBrainz benzer listesinin yalnız ilk 10'u sayılır; katkı = skor / listedeki en yüksek skor (0–1). Arşiv sanatçısı ağırlığı = min(2, 1 + log2(1 + albüm)/4); bir arşiv sanatçısının katkısı kaynak başına tekrar toplanmaz. Kaynak önbellek anahtarı `source-v2` oldu (skorlar saklanır); ham HTTP yanıtları zaten önbellekte olduğu için yeni dış istek gerekmez.
   Doğrulama: `test_listenbrainz_top_ten_normalized` (15 sonuçtan ilk 10, kendisi hariç, 1.0…0.91), `test_album_weight_cap` (0 albüm → 1, 15 ve 500 albüm → 2, aynı puan).

2. Popülerlik cezası — SONUÇ: ETKİN
   Yapılan: Yanıt biçimi önce doğrulandı: ListenBrainz dokümanı (popularity.html) ve kaynak kodu gövde `{"artist_mbids": [...]}`, yanıt `[{artist_mbid, total_listen_count, total_user_count}]`, bilinmeyen MBID için null sayılar veriyor (sunucu sınırı 1000; biz 100'lük paket kullanıyoruz). Tek bir gerçek POST (Radiohead + sahte MBID) aynı biçimi döndürdü. Uyuşma olduğu için modül açık: puan /= (1 + log10(1 + user_count/1000)); sonuç MBID başına 90 gün önbellekte. API/biçim hatasında hiçbir adaya ceza uygulanmaz, günlüğe tek WARNING (HTTP kodu ile) yazılır, tur sürer; özet satırı "Popülerlik cezası: uygulandı/uygulanamadı" der.
   Doğrulama: `test_popular_candidate_penalty` (aynı katkıda 400 000 dinleyicili aday 50 dinleyicilinin altına düşer, kesin formül), `test_popularity_fetch_batches_and_cache` (150 MBID → 2 istek, ≤100/istek, null → 0, ikinci çağrı önbellekten), `test_popularity_failure_run_continues` (HTTP 500 → tur tamamlanır, not yazılır, tek uyarı).

3. Kaynak sayısı bonusu
   Yapılan: ×2 bonus korundu; yalnız LB/MB/DC içinden gerçekten sonuç vermiş farklı kaynaklar sayılır (`Aday.source_count`).
   Doğrulama: `test_score_ranking_and_duplicate_weight` (LB+MB aynı arşiv sanatçısı: ağırlık + 2×2).

4. Öne çıkan albüm
   Yapılan: MusicBrainz `release` taraması (`artist`, `inc=release-groups`, `status=official`, `type=album`, en çok 10 sayfa, HTTP önbelleğinde 90 gün). Yalnız status Official ve ikincil tipi boş `Album` release-group'lar sayılır; en çok yayınlı olan, eşitlikte en erken tarihli seçilir. Uygun yoksa `—`. Gerçek bir MB yanıtında `release-group` alanlarının (primary-type, secondary-types, first-release-date) bulunduğu doğrulandı.
   Doğrulama: `test_release_group_selection` (Compilation/Demo/Live ve Promotion sampler seçilmez; 1 yayınlı "Infinite" yerine 3 yayınlı ve daha erken "Ana Albüm"; yalnız Compilation → `—`), `test_mb_identity_threshold_and_album_pagination` (sayfalama; beklenti onaylı biçimde güncellendi).

5. MusicBrainz ilişkileri — SONUÇ: DÜZELTİLDİ
   Teşhis: `inc=artist-rels` parametresi ve ayrıştırma doğruydu; gerçek bir MB yanıtında (Radiohead) ilişkiler `type`, `direction` (çoğunlukla backward), `target-type: artist` ve `artist` nesnesiyle geliyor ve eski kod bunları alıyordu. Asıl neden seçimdi: tüm adaylar tek puan sırasından ilk 50'ye kesiliyordu; çok sayıda arşiv sanatçısından gelen LB adayları her zaman öndeydi, tek arşiv sanatçısından gelen MB ilişki adayları ilk 50'ye hiç giremiyordu. Ayrıca MB 503 hataları günlükte yalnız "ApiHatasi" olarak görünüyordu (madde 10 ile artık kod yazılıyor).
   Yapılan: İlişki türleri `member of band` (iki yön) ve `collaboration` ile sınırlandı (is person, supporting musician, tribute, artist rename, subgroup, founder çıkarıldı); hedef türü artist, tekrar ve kendisi elenir. Bölümleme (madde 6) MB adaylarına ayrı kontenjan verir.
   Doğrulama: `test_mb_relationship_candidates_both_directions` (backward/forward üyelik + collaboration aday olur, is person/supporting musician olmaz, hepsi "Yan projeler ve ilişkiler" bölümüne düşer), `test_listenbrainz_and_mb_relationships`.

6. Bölümleme
   Yapılan: Güçlü adaylar = (≥2 farklı kaynak ya da ≥3 arşiv sanatçısı) ve ceza sonrası ilk 20; Yan projeler = MB katkısı en büyük 10; Stil ve plak şirketi = DC katkısı en büyük 10 (token yoksa "Discogs anahtarı yok." tek satır); kalanlar toplam 50'ye kadar "## Diğer adaylar". Her aday tek bölümde.
   Doğrulama: `test_sections_unique_and_limits` (20 güçlü, 10 ilişki, 50 benzersiz aday), `test_popularity_failure_run_continues` (Discogs satırı).

7. Neden sütunu
   Yapılan: Katkısı en yüksek en çok 3 arşiv sanatçısı, katkı sırasıyla + LB/MB/DC kısaltmaları.
   Doğrulama: `test_link_reason_and_unmatched_section` (4 arşiv sanatçısından "Çok, Orta, Az · LB+MB").

8. Bağlantı sütunu
   Yapılan: `[MB](https://musicbrainz.org/artist/<mbid>)`; [x]/[+] ayrıştırması bozulmaz.
   Doğrulama: `test_link_reason_and_unmatched_section` (satır sonu ve geri bildirim ayrıştırması).

9. Kimliği bulunamayan arşiv sanatçıları
   Yapılan: Notun sonuna virgülle ayrılmış, Markdown kaçışlı ad listesi; eşleşmeyen yoksa bölüm yazılmaz.
   Doğrulama: `test_link_reason_and_unmatched_section` (yoksa bölüm yok, varsa sonda), `test_popularity_failure_run_continues` (uçtan uca "Etiketsiz").

10. Günlük
   Yapılan: Hata satırları `<LB|MB|DC|Navidrome> hatası: sanatçı=<ad>, <HTTP kod | istisna sınıfı>` biçiminde; `ApiHatasi` artık HTTP kodunu taşır. URL, sorgu parametresi, parola/token yazılmaz. Her 25 arşiv sanatçısında `125/601 sanatçı, önbellekten 90` biçiminde INFO satırı ve sonda toplam satırı.
   Doğrulama: `test_popularity_failure_run_continues` ("HTTP 500"), `test_source_failure_run_continues_dry_then_writes` (sahte parola/hata gövdesi günlükte yok). İlerleme satırı kod incelemesiyle doğrulandı; ayrı test yok.

11. README
   Yapılan: Kurulumda `mkdir -p data` açıklamalı (Synology bind mount klasörü oluşturmuyor), `cpus:` sınırının Synology çekirdeğinde desteklenmediği ve geri eklenmemesi notu, DSM'de `sudo docker compose ...`; yeni puan formülü, bölümler, albüm seçimi, ilişki türleri, günlük biçimi belgelendi. compose.yaml değiştirilmedi.
   Doğrulama: Dosya incelendi.

Testler: Ara adımlarda yalnız `py_compile`. Tur sonunda tek pytest: `26 passed in 1.04s` (17 mevcut + 9 yeni); hiçbir test başarısız olmadı, skip/xfail yok. Mevcut testlerde değişen beklentiler yalnız onaylı kapsamda: puan değeri ve bölüm ataması (`test_score_ranking_and_duplicate_weight`), albüm seçimi (`test_mb_identity_threshold_and_album_pagination`). `test_top_fifty_and_second_round_uses_source_cache` beklentileri (50 seçim, Yeni 00…Yeni 49 sırası, ikinci turda dış istek yok) aynen korundu; ilk 10 sınırı (madde 1) nedeniyle 65 aday tek arşiv sanatçısından üretilemediğinden yalnız kurulum 7 arşiv sanatçısına bölündü ve popülerlik yanıtı eklendi. FakeSession'a `post` eklendi.
Not: MB hız sınırı (saniyede 1) değiştirilmedi; mevcut hız testi beklentisini korumak için.
