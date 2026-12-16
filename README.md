# KüreHaber 360° (v3 — az dosyalı sürüm)

Yüklenecek dosyalar (önem sırasıyla):

| Dosya | Ne işe yarar |
|---|---|
| `kurehaber.py` | **Her şey burada:** tarayıcı, editör, X/Telegram yayıncı, veritabanı, web sunucusu, API, PWA, ikonlar, 197 ülke listesi |
| `index.html` | Web arayüzü (sunucu `/` adresinden bunu servis eder) |
| `Dockerfile` + `docker-compose.yml` | Docker ile tek komut kurulum (Docker kullanmayacaksan gerekmez) |
| `README.md` | Bu dosya |

Eski dosyaların hepsi (`api.py`, `bot.py`, `db.py`, `editor.py`, `publisher.py`, `scanner.py`, `countries.json`, `manifest.json`, `sw.js`, `start.sh`, `requirements.txt`, ikon dosyaları) artık gereksizdir.

## Kurulum
Docker:
```bash
# aynı klasöre .env dosyasını oluşturun (aşağıdaki listeden)
docker compose up -d --build
```
Docker'sız:
```bash
pip install requests feedparser beautifulsoup4 tweepy google-genai python-dotenv Pillow starlette uvicorn tzdata
python kurehaber.py          # sunucu + bot
python kurehaber.py --once   # tek tarama, test için
```
Tarayıcıdan `http://SUNUCU:8000` açın. Veritabanı `data/` klasöründe tutulur.

## .env ayarları
| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `API_TOKEN` | (boş) | **Arayüzdeki /tara /ozet /paylas düğmeleri için şifre.** Boşsa komutlar kapalıdır. |
| `TZ_NAME` | Europe/Istanbul | Aktif saat hesabının saat dilimi |
| `ACTIVE_START_HOUR` / `ACTIVE_END_HOUR` | 8 / 23 | Botun çalıştığı saat aralığı |
| `SCAN_INTERVAL_SEC` | 300 | Tarama aralığı |
| `TOP_PER_REGION` | 3 | Döngü başına bölge başı kaydedilecek haber |
| `X_API_KEY`, `X_API_SECRET`, `X_ACCESS_TOKEN`, `X_ACCESS_SECRET` | | X anahtarları (yoksa paylaşım yapılmaz, sadece günlüğe önizleme yazılır) |
| `X_AUTO_POST` | 1 | **0 yaparsanız bot kendiliğinden paylaşmaz;** arayüzdeki "/paylas" düğmesiyle siz onaylarsınız (önerilir) |
| `X_MIN_SCORE` | 70 | Otomatik paylaşım için asgari önem puanı |
| `X_MIN_SOURCES` | 1 | Otomatik paylaşım için asgari teyit eden kaynak sayısı |
| `X_MAX_POSTS_PER_CYCLE` | 2 | Döngü başına en çok paylaşım |
| `X_DAILY_TWEET_LIMIT` | 15 | Günlük en çok tweet (ücretsiz X katmanı ayda ~500 yazma) |
| `GEMINI_API_KEY` | | Varsa tweet metnini Gemini yeniden yazar (yalnız paylaşılacak haberlerde) |
| `TELEGRAM_CHANNELS` | | Taranacak kanallar, virgülle: `trthaber,anadoluajansi` |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_REPORT_CHAT_ID` | | Rapor ve özet bildirimi |
| `BRAND_HANDLE` | @kurehaber360 | Haber kartındaki imza |
| `CORS_ORIGINS` | * | Arayüz başka adresten açılacaksa o adres |

## Arayüzü sunucuya bağlama
Sayfa sunucudan (`http://SUNUCU:8000`) açıldığında otomatik bağlanır; "KüreHaber Sunucu" kaynağı botun haberlerini getirir. Başka yerden açıyorsanız bot URL kutusuna sunucu adresini, şifre kutusuna `API_TOKEN` değerini yazın.

## API
- `GET /api/news?region=Avrupa&limit=50&hours=24`
- `GET /api/health`
- `POST /api/command` (başlık `X-Token`): `{"command":"/tara"}`, `/ozet`, `/paylas 2`

> Uyarı: Makine çevirili haberlerin otomatik paylaşımı yanlış bilgi riski taşır. `X_AUTO_POST=0` ile başlayıp paylaşımları `/paylas` ile onaylamanız önerilir.
