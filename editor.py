import os
import re
import logging
import requests

try:
    from google import genai
except ImportError:
    genai = None

CRITICAL_KEYWORDS = re.compile(
    r"\b(son dakika|zirve|g20|merkez bankası|enflasyon|yapay zeka|siber|deprem|ateşkes|savaş|ekonomi|enerji|seçim|kriz|rekor|summit|central bank|war|ceasefire|earthquake|cyber|ai|election|crisis|inflation)\b",
    re.IGNORECASE,
)


def translate_to_turkish(text):
    clean = (text or "").strip()
    if not clean:
        return ""
    if re.search(r"[çğıöşüÇĞİÖŞÜ]", clean):
        return clean
    try:
        res = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "auto", "tl": "tr", "dt": "t", "q": clean[:500]},
            timeout=5,
        )
        if res.ok:
            data = res.json()
            if isinstance(data, list) and data and isinstance(data[0], list):
                joined = "".join(part[0] for part in data[0] if part and part[0]).strip()
                if joined:
                    return joined
    except Exception:
        pass
    return clean


def compute_importance(item, corroboration_count=1):
    score = 40
    blob = f"{item['title']} {item['summary']}"
    matches = CRITICAL_KEYWORDS.findall(blob)
    score += min(30, len(matches) * 10)
    score += min(25, (corroboration_count - 1) * 12)
    if item["region"] == "Türkiye":
        score += 10
    return min(99, score)


def cluster_and_rank_by_region(items):
    clusters = {}
    for it in items:
        key = re.sub(r"[^a-zçğıöşü0-9]", "", it["title"].lower())[:36]
        if not key:
            continue
        if key in clusters:
            clusters[key]["sources"].add(it["source"])
        else:
            clusters[key] = {**it, "sources": {it["source"]}}

    by_region = {}
    for _, cl in clusters.items():
        cl["corroboration_count"] = len(cl["sources"])
        cl["sources"] = sorted(cl["sources"])
        cl["importance_score"] = compute_importance(cl, cl["corroboration_count"])
        by_region.setdefault(cl["region"], []).append(cl)

    for reg in by_region:
        by_region[reg].sort(key=lambda x: x["importance_score"], reverse=True)
    return by_region


def rewrite_regionally_in_turkish(item):
    tr_title = translate_to_turkish(item["title"])
    tr_summary = translate_to_turkish(item["summary"])
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()

    if gemini_key and genai is not None:
        try:
            client = genai.Client(api_key=gemini_key)
            prompt = (
                f"Bölge: {item['region']} | Ülke: {item['country']} | Önem Skoru: {item['importance_score']}/100\n"
                "Bu haberi kendi editoryal üslubunla, tamamen Türkçe, link içermeyen, "
                "en fazla 240 karakterlik tek bir X gönderisi olarak yeniden yaz ve sonuna 2 Türkçe hashtag ekle:\n"
                f"Başlık: {tr_title}\nÖzet: {tr_summary}"
            )
            resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
            text = (resp.text or "").strip()
            if text:
                return tr_title, tr_summary, [text[:280]]
        except Exception as exc:
            logging.warning("Gemini yeniden yazım hatası: %s", exc)

    reg_tag = "#" + re.sub(r"[^a-zA-ZçğıöşüÇĞİÖŞÜ0-9]", "", item["region"])
    country_tag = "#" + re.sub(r"[^a-zA-ZçğıöşüÇĞİÖŞÜ0-9]", "", item["country"])
    tags = f"{country_tag} {reg_tag}".strip()

    if item["importance_score"] >= 80 and len(tr_summary) > 120:
        t1 = f"🚨 {item['country']} ({item['region']}): {tr_title}"[:275]
        t2_body = f"🔎 Detaylar: {tr_summary}"
        limit = 280 - len(tags) - 2
        if len(t2_body) > limit:
            t2_body = t2_body[: limit - 3].strip() + "..."
        t2 = f"{t2_body}\n\n{tags}"
        return tr_title, tr_summary, [t1, t2]

    body = f"📍 {item['country']} ({item['region']}): {tr_title}. {tr_summary}".strip()
    limit = 280 - len(tags) - 2
    if len(body) > limit:
        body = body[: limit - 3].strip() + "..."
    return tr_title, tr_summary, [f"{body}\n\n{tags}"]
