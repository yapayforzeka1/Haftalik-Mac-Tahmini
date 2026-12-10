# 10 Aralik 2026 – hedefli güncelleme paketi

Bu ZIP, GitHub deposunun ana dizinine yuklenecek **4 degistirilmis dosyayi** icerir: `ai_pool.py`, `learning.py`, `match_report.py`, `runner.py`.

## Altı başlık ve bu ZIP'teki durum

1. **Beş aktif AL için tahmin kapsamı:** Her maç turundan sonra `AI COVERAGE` satırı hangi modellerin tahmin ürettiğini ve hangilerinin eksik kaldığını gösterir. Var olan başarısız model yeniden deneme akışı korunmuştur; sonraki 5 dakikalık dış tetikleyici çalıştırmalarında uygun hata/limit penceresi oluşursa yeniden denenir. Sağlayıcı kesintisi, kota ve maç başlangıcı sınırı nedeniyle 5/5 garantisi verilemez; sistem eksik oyu uydurmaz.
2. **Son dönem performansının dengeli kullanımı:** Arşivde sonuçlandırılmış ve modele ait puanı mevcut kayıtlar üzerinden son 14 gün için tahmin kapsaması, ortalama puan, tam skor ve maç sonucu oranı çıkarılır. Bu veriler yalnızca yardımcı bağlamdır; küçük örneklem uyarısı taşır ve tahmini belirlemez.
3. **Resmî ilk 11 kaynağı:** UEFA kontrolü gönderilen ZIP'te zaten ilk kaynaktı. Bu paket sıralamayı korur; yeniden yazıp başka davranış eklemez.
4. **Hava durumu:** Harici hava servisi/API çağrısı eklenmedi. Yalnızca maç yeri ve zamanı belli, mevcut yapılandırılmış veride kayıtlı olağan dışı ağır koşullar (yoğun kar, fırtına, aşırı yağış/su baskını) ikincil olarak dikkate alınabilir. Hafif yağmur/sıradan sıcaklık etkisiz; hava tek başına kazanan kararını değiştiremez. Hakem analizi eklenmedi.
5. **Ortak skor yoksa görsel:** Ortak skor alanında, en az beş geçmiş geçerli tahmini bulunan modeller arasından arşiv ortalama puan liderinin bu maça verdiği bireysel skor, açıkça “Arşiv puan lideri” etiketiyle gösterilir. Bu değer ortak skor/uzlaşı gibi sunulmaz; diğer AL tahminleri ayrı kutularda kalır.
6. **Maça 15 dakika kala gelen eksik AL yanıtı:** Önceden gönderilmiş görsel, yeni yanıt geldiğinde güncel tahmin görseli olarak tekrar gönderilir. Ortak karar veya skor değişmişse görsel açıklamasında kırmızı alarm emojili değişiklik belirtilir. Belirsiz Telegram teslimatı otomatik tekrar gönderilmez; çift mesaj riskini önlemek için kayıt belirsiz olarak tutulur. Bu pencerenin dışındaki değişikliklerde mevcut yazılı güncelleme ve uyarı akışı sürer.

## Yükleme

ZIP içindeki dört `.py` dosyasını GitHub deposunun **ana dizinindeki aynı adlı dosyaların üzerine** yükleyin. README bu ZIP'e özel kurulum notudur; depoya yüklenmesi gerekmez.

Bu paket mevcut `match_predictions.json`, sağlayıcı önbelleği, Gemini kullanım sayacı, workflow veya secret dosyalarını içermez ve değiştirmez. Değişiklikler yerel kopyada hazırlandı; GitHub'a gönderim yapılmadı. Test komutları bu çalışma kapsamında çalıştırılmadı.
