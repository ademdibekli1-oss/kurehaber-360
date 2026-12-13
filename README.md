# KüreHaber 360° — Tam Sistem (Bot + FastAPI + Web + Docker)

Bu paket, 197 ülkenin yerel medyasını ve Telegram kanallarını tarayan **Python botunu**, verileri saklayan **SQLite veritabanını**, yerel **FastAPI sunucusunu** ve **web arayüzünü (`web/index.html`)** tek bir çatı altında sunar.

## Dosya Yapısı
- `bot.py`: Ana tarama ve X paylaşım orkestratörü (`--once` ile tek döngü test edilebilir)
- `scanner.py`: 197 ülke yerel dil taraması, yeniden deneme ve Telegram/RSS toplayıcısı
- `editor.py`: Önem puanlama, kümeleme, Türkçe çeviri ve otomatik 2'li X zincir üreticisi
- `publisher.py`: Türkçe TrueType (`DejaVuSans`) fontlu 1200×675 PNG kart üreticisi ve X/Telegram yayıncısı
- `db.py`: SQLite (`kurehaber.db`) kalıcı arşivi
- `api.py`: `http://localhost:8000` adresinde web arayüzünü ve `/api/news`, `/api/health` uç noktalarını sunan FastAPI servisi
- `Dockerfile` & `docker-compose.yml`: Tek komutla 7/24 kurulum

## Kurulum (Docker ile Tek Komut)
```bash
cp .env.example .env
docker compose up -d --build
```
Tarayıcıdan `http://localhost:8000` adresine giderek web arayüzüne, `/api/news` ve `/api/health` adreslerinden canlı verilere ulaşabilirsiniz.

## Kurulum (Doğrudan Python ile)
```bash
pip install -r requirements.txt
cp .env.example .env
python bot.py --once          # Tek seferlik tarama testi
uvicorn api:app --port 8000   # Web ve API sunucusunu başlat
```
