# Kişisel İngilizce Sözlüğüm

Windows için **PySide6 + SQLite** tabanlı kişisel İngilizce–Türkçe sözlük uygulaması. Herhangi bir PDF, tarayıcı veya belgede İngilizce bir kelime ya da cümle seçip kısayola bastığınızda otomatik çevrilir, sözlüğünüze eklenir ve isterseniz sesli telaffuzunu dinleyebilirsiniz.

## Özellikler

- **Global kısayol yakalama:** Varsayılan `Ctrl + Shift + Z` (Windows `RegisterHotKey` tabanlı; uygulama içinden tek tıkla **Tuşla Değiştir** ile özelleştirilebilir).
- **Ekran görüntüsüyle OCR çeviri:** Varsayılan `Ctrl + Shift + X` veya üst çubuktaki **📷 Ekran Çevir** butonu ile video altyazısı, resim ya da kopyalanamayan PDF'lerden alan seçip `RapidOCR` ile çevirme.
- **Kelimeler ve Cümleler ayrı sekmelerde:** Tek kelimeler otomatik olarak **Kelimeler**, birden fazla kelimeden oluşan ifadeler **Cümleler** sekmesine kaydedilir.
- **Otomatik çeviri & İngilizce tanım:** API anahtarı gerektirmeyen ücretsiz servislerle Türkçe çeviri ve tek kelimelerde `dictionaryapi.dev` üzerinden İngilizce tanım / IPA okunuş.
- **Sesli telaffuz (`🔊 Dinle`):** Bildirim kartında, detay panelinde ve Flashcard sekmesinde MP3 önbellekli (`data/audio_cache`) sesli dinleme.
- **Sağ alt hızlı bildirim kartı:** Varsayılan **3.5 sn** ekranda kalır; fare üzerindeyken veya düzenleme yaparken açık kalır.
- **Tekrar (Flashcard) & CSV dışa aktarma:** Öğrenilen kelimelerle kart tekrarı ve CSV dışa aktarma.
- **Sistem tepsisi (System Tray):** Pencere kapatılsa da arka planda kısayolu dinlemeye devam eder.

## Kurulum ve Çalıştırma

1. Depoyu klonlayın veya ZIP olarak indirin:
   ```powershell
   git clone https://github.com/Abemre/Ingilizce_Sozluk.git
   cd Ingilizce_Sozluk
   ```
2. Sanal ortam oluşturup bağımlılıkları yükleyin:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. Uygulamayı başlatın:
   - `run.bat` dosyasına çift tıklayın **veya**
   - terminalde çalıştırın:
     ```powershell
     .\.venv\Scripts\python.exe main.py
     ```

## `.exe` Olarak Derleme

Sanal ortam hazır olduktan sonra `build_exe.bat` dosyasını çalıştırın:

```powershell
.\build_exe.bat
```

Derlenen uygulama `dist\IngilizceSozluk\IngilizceSozluk.exe` konumunda oluşur. Veritabanı ve ayarlar `.exe` dosyasının yanındaki `data\` klasöründe saklanır ve `build_exe.bat` yeniden derleme sırasında mevcut `data\` klasörünü otomatik yedekleyip geri yükler.

## Testleri Çalıştırma

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
