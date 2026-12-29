"""Agent 8 - The Researcher (images & footage).
Finds real visuals for each scene:
  - Pixabay stock video clips (free key: PIXABAY_API_KEY)
  - NASA Image & Video Library clips for space topics (public domain, no key)
  - Pexels stock videos/photos (free key, if you have one)
  - Wikipedia / Wikimedia Commons photos (no key needed; only public-domain,
    CC0 and CC BY images are used, and the credit is shown on screen)
  - your own clips in assets/footage
Anything that fails is skipped and the scene falls back to 3D graphics."""
import glob
import hashlib
import json
import os
import random
import re
import urllib.parse
import urllib.request

from .common import ASSETS, log, retry

UA = "FacelessVideoFactory/2.0 (personal hobby project; python urllib)"
CACHE = os.path.join(ASSETS, "footage", "_cache")
BAD_NAME = re.compile(r"map|diagram|logo|icon|flag|chart|graph|locator|range|distribution|coat|symbol|seal|"
                      r"signature|plot|scheme|table|svg|drawing|sketch|stamp|banknote|coin", re.I)


def _get_json(url, headers=None):
    return retry(lambda: _get_json_once(url, headers), tries=3, wait=3, what="image search")


def _get_json_once(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read())


def _download(url, ext, headers=None, max_mb=80):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, hashlib.md5(url.encode()).hexdigest()[:16] + ext)
    if os.path.exists(path) and os.path.getsize(path) > 1000:
        return path
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    size = 0
    with urllib.request.urlopen(req, timeout=120) as r, open(path + ".part", "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            size += len(chunk)
            if size > max_mb * (1 << 20):
                f.close()
                os.remove(path + ".part")
                raise RuntimeError(f"file larger than {max_mb} MB, skipped")
            f.write(chunk)
    os.replace(path + ".part", path)
    return path


def _clean(html_text):
    return re.sub(r"<[^>]+>", "", html_text or "").strip()


# ---------------- Wikipedia / Commons ----------------
def wiki_images(title, limit=4):
    q = urllib.parse.urlencode({
        "action": "query", "format": "json", "formatversion": "2", "redirects": "1",
        "titles": title, "generator": "images", "gimlimit": "40",
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlheight": "1920",
    })
    try:
        data = _get_json(f"https://en.wikipedia.org/w/api.php?{q}")
    except Exception as e:
        log(f"  wikipedia lookup failed for '{title}': {e}")
        return []
    out = []
    for page in data.get("query", {}).get("pages", []):
        info = (page.get("imageinfo") or [{}])[0]
        name = page.get("title", "")
        if info.get("mime") != "image/jpeg" or BAD_NAME.search(name):
            continue
        if info.get("width", 0) < 700 or info.get("height", 0) < 500:
            continue
        meta = info.get("extmetadata", {})
        lic = _clean(meta.get("LicenseShortName", {}).get("value", ""))
        if meta.get("NonFree", {}).get("value") == "true":
            continue
        lic_l = lic.lower()
        ok = ("public domain" in lic_l or lic_l.startswith("pd") or "cc0" in lic_l or
              (lic_l.startswith("cc by") and "sa" not in lic_l.replace("cc by", "")))
        if not ok:
            continue
        artist = _clean(meta.get("Artist", {}).get("value", ""))[:40] or "Wikimedia Commons"
        url = info.get("thumburl") or info.get("url")
        out.append({"url": url, "credit": f"Photo: {artist} · {lic} · Wikimedia Commons", "w": info["width"], "h": info["height"]})
    out.sort(key=lambda x: -(x["w"] * x["h"]))
    return out[:limit]


# ---------------- verified reference pictures (owner, Dec 29: P3) ----------------
# A picture may be shown as a reference ("The real X" / "Asli X") only after three checks:
#   1. source + rights: it is the lead image of the subject's own Wikipedia article and its licence is free
#      (public domain, CC0, or CC BY without share-alike; NonFree excluded) - the same rule as wiki_images;
#   2. identity: a vision check confirms the picture really shows the subject (Wikipedia's lead image is NOT trusted
#      blindly - e.g. Venus's lead is a processed true-colour composite, the Wow! signal's is a printout scan);
#   3. kind: photograph / document scan / diagram / scientific visualisation / illustration are told apart, and the
#      label says which. AI renders, unclear pictures and failed checks get NO inset at all (never a wrong one).
REF_KINDS = ("photograph", "document_scan", "diagram", "scientific_visualization", "illustration")
REF_LABELS = {
    "en": {"photograph": "The real {x}", "document_scan": "Original record: {x}", "diagram": "Diagram: {x}",
           "scientific_visualization": "Visualisation: {x}", "illustration": "Illustration: {x}"},
    "hi": {"photograph": "Asli {x}", "document_scan": "Asli record: {x}", "diagram": "Diagram: {x}",
           "scientific_visualization": "Visualisation: {x}", "illustration": "Chitra: {x}"},
}
REF_PROMPT = """You check a reference picture for an educational video. Subject: "{subject}".
Wikipedia file name: "{name}". File description: "{desc}".
Look at the picture and answer ONLY with JSON:
{{"shows_subject": "yes" | "no" | "unsure",
  "kind": "photograph" | "document_scan" | "diagram" | "scientific_visualization" | "illustration" | "ai_or_render" | "other",
  "confidence": 0.0-1.0,
  "reason": "one short sentence"}}
Rules: "photograph" = an unedited or lightly processed camera photo of the real subject itself. A composite, false-colour
or spectra-based image is "scientific_visualization". A scan of a paper/printout is "document_scan". Drawings and
artist's impressions are "illustration". Anything that looks computer-generated or AI-made is "ai_or_render".
If the picture shows something else (another planet, species, place or object) say "no". If in doubt say "unsure"."""


def reference_label(kind, subject, lang="en"):
    """The on-screen label for a verified reference picture, or None (then nothing is shown)."""
    tpl = REF_LABELS.get(lang, REF_LABELS["en"]).get(kind)
    return tpl.format(x=subject)[:40] if tpl else None


def _free_license(meta):
    lic = _clean(meta.get("LicenseShortName", {}).get("value", ""))
    if meta.get("NonFree", {}).get("value") == "true":
        return None
    lic_l = lic.lower()
    ok = ("public domain" in lic_l or lic_l.startswith("pd") or "cc0" in lic_l or
          (lic_l.startswith("cc by") and "sa" not in lic_l.replace("cc by", "")))
    return lic if ok else None


def _lead_image(title):
    """The lead image of a Wikipedia article, with its licence data, or None."""
    q = urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": "2", "redirects": "1",
                                "prop": "pageimages", "piprop": "name", "titles": title})
    try:
        pages = _get_json(f"https://en.wikipedia.org/w/api.php?{q}").get("query", {}).get("pages", [])
    except Exception as e:
        log(f"  reference: wikipedia lookup failed for '{title}': {e}")
        return None
    page = next((p for p in pages if p.get("pageimage") and not p.get("missing")), None)
    if not page:
        return None
    q2 = urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": "2",
                                 "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlheight": "1080",
                                 "titles": "File:" + page["pageimage"]})
    try:
        fp = (_get_json(f"https://en.wikipedia.org/w/api.php?{q2}").get("query", {}).get("pages") or [{}])[0]
    except Exception as e:
        log(f"  reference: file lookup failed for '{title}': {e}")
        return None
    info = (fp.get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata", {})
    lic = _free_license(meta)
    if not lic:
        log(f"  reference: '{title}' lead image skipped - licence not free enough ({_clean(meta.get('LicenseShortName', {}).get('value', ''))})")
        return None
    if info.get("mime") not in ("image/jpeg", "image/png") or info.get("width", 0) < 400 or info.get("height", 0) < 300:
        return None
    artist = _clean(meta.get("Artist", {}).get("value", ""))[:80] or "Wikimedia Commons"
    lic_url = _clean(meta.get("LicenseUrl", {}).get("value", ""))
    source = info.get("descriptionurl", "") or f"https://commons.wikimedia.org/wiki/File:{page['pageimage']}"
    needs_attr = not ("public domain" in lic.lower() or lic.lower().startswith("pd") or "cc0" in lic.lower())
    return {"article": page.get("title", title), "name": page["pageimage"], "url": info.get("thumburl") or info.get("url"),
            "original_url": info.get("url", ""), "desc": _clean(meta.get("ImageDescription", {}).get("value", ""))[:300],
            "license": lic, "license_url": lic_url, "author": artist, "source": source,
            "attribution_required": needs_attr,
            "attribution": (f"{artist}, {lic}" + (f" ({lic_url})" if lic_url else "") + f", via Wikimedia Commons: {source}"),
            "credit": f"{artist[:40]} · {lic} · Wikimedia Commons"}


# Not-a-plain-photo words in the file's own name/description: these override any AI "photograph" verdict.
NOT_PHOTO_WORDS = ("artist", "illustration", "impression", "render", "cgi", "computer-generated", "simulat",
                   "reconstruction", "composite", "mosaic", "false colo", "true colo", "enhanced colo", "processed",
                   "spectra", "drawing", "painting", "diagram", "map", "model", "concept", "infographic")
REF_MAX_CALLS_PER_RUN = 6  # owner, Dec 29: keep the free Gemini quota for script writing (~10-20 checks a day max)
_REF_CALLS = [0, False]    # [calls this run, quota/limit error seen -> no more checks this run]


def _see(cfg, prompt, jpeg_bytes):
    """Free Gemini vision (the factory's own FREE key, GEMINI_API_KEY). Returns a dict or None. Never a paid call:
    never the paid VEO key, no fal fallback; at most REF_MAX_CALLS_PER_RUN calls a run; a quota error stops it."""
    import base64
    key = (cfg or {}).get("gemini_api_key", "").strip()
    if not key or key == os.environ.get("VEO_API_KEY", "").strip() or _REF_CALLS[1]:
        return None
    if _REF_CALLS[0] >= int((cfg or {}).get("reference_max_calls_per_run", REF_MAX_CALLS_PER_RUN)):
        log("  reference vision: per-run limit reached - no more checks this run (free quota kept for writing)")
        return None
    _REF_CALLS[0] += 1
    try:
        from .writer import _models
        models = _models(key)[:2]
    except Exception:
        return None
    body = json.dumps({"contents": [{"parts": [{"text": prompt}, {"inline_data": {
        "mime_type": "image/jpeg", "data": base64.b64encode(jpeg_bytes).decode()}}]}],
        "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"}}).encode()
    for model in models:
        try:
            req = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
            with urllib.request.urlopen(req, timeout=90) as r:
                txt = json.loads(r.read())["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(txt.strip().removeprefix("```json").removesuffix("```").strip())
        except Exception as e:
            log(f"  reference vision ({model}) failed: {str(e)[:100]}")
            if "429" in str(e) or "quota" in str(e).lower() or "resource_exhausted" in str(e).lower():
                _REF_CALLS[1] = True  # free quota used up: stop checking for this run, never switch to paid
                return None
    return None


def reference_image(title, cfg, subject=None, kinds=REF_KINDS, probe=False):
    """Verified reference picture for a Wikipedia subject: {"path", "kind", "subject", "credit", "license", "source"}
    or None. Fails closed: no licence, no vision answer, 'no'/'unsure', low confidence or an AI-looking image -> None.
    reference_mode (config): "dryrun" = DEFAULT (check and log only - nothing is used unless probe=True, which only the
    dry-run logger passes), "verify" (use verified pictures - only after the owner approves), "off" (none anywhere)."""
    mode = (cfg or {}).get("reference_mode", "dryrun")
    if mode == "off":
        return None
    subject = (subject or title).split(" (")[0]
    lead = _lead_image(title)
    if not lead:
        return None
    try:
        path = _download(lead["url"], ".img")
        from PIL import Image
        import io
        img = Image.open(path).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=88)
        jpg = path.rsplit(".", 1)[0] + ".jpg"
        img.save(jpg, quality=92)
    except Exception as e:
        log(f"  reference: could not read the picture for '{title}': {e}")
        return None
    verdict = _see(cfg, REF_PROMPT.format(subject=subject, name=lead["name"], desc=lead["desc"][:200]), buf.getvalue())
    if not isinstance(verdict, dict):
        log(f"  reference: '{subject}' not verified (vision unavailable) - no inset")
        return None
    kind = str(verdict.get("kind", "")).strip()
    try:
        conf = float(verdict.get("confidence", 0))
    except (TypeError, ValueError):
        conf = 0.0
    meta_txt = f"{lead['name']} {lead['desc']}".lower().replace("_", " ")
    hit = next((w for w in NOT_PHOTO_WORDS if w in meta_txt), None)
    if kind == "photograph" and hit:  # the AI verdict alone is never proof of a plain photograph
        kind = "scientific_visualization" if hit in ("composite", "mosaic", "false colo", "true colo", "enhanced colo",
                                                     "processed", "spectra", "simulat") else "illustration"
        log(f"  reference: '{subject}' file metadata says '{hit}' - treated as {kind}, not a photograph")
    record = {"subject": subject, "article": lead["article"], "file": lead["name"], "source": lead["source"],
              "original_url": lead["original_url"], "author": lead["author"], "license": lead["license"],
              "license_url": lead["license_url"], "attribution_required": lead["attribution_required"],
              "verdict": {"shows_subject": verdict.get("shows_subject"), "kind_ai": verdict.get("kind"),
                          "kind_final": kind, "confidence": conf, "reason": str(verdict.get("reason", ""))[:160]},
              "mode": mode}
    accepted = str(verdict.get("shows_subject", "")).lower() == "yes" and conf >= 0.8 and kind in kinds
    record["decision"] = "accepted" if accepted else "rejected"
    log("  REFLOG " + json.dumps(record, ensure_ascii=False))  # structured line for the owner's dry-run review
    if not accepted:
        log(f"  reference: '{subject}' rejected ({verdict.get('shows_subject')}, {kind}, {conf:.2f}: "
            f"{str(verdict.get('reason', ''))[:80]}) - no inset")
        return None
    log(f"  reference: '{subject}' verified as {kind} ({conf:.2f}), {lead['license']}")
    if mode == "dryrun" and not probe:
        log(f"  reference dry run: '{subject}' would be used as {kind} - not used")
        return None
    return {"path": jpg, "kind": kind, "subject": subject, "credit": lead["credit"], "license": lead["license"],
            "license_url": lead["license_url"], "author": lead["author"], "source": lead["source"], "file": lead["name"],
            "attribution": lead["attribution"], "attribution_required": lead["attribution_required"],
            "verified": True, "verdict": record["verdict"]}


# ---------------- Pexels ----------------
def pexels_video(query, key):
    q = urllib.parse.urlencode({"query": query, "orientation": "portrait", "per_page": 8, "size": "medium"})
    try:
        vids = _get_json(f"https://api.pexels.com/videos/search?{q}", {"Authorization": key}).get("videos", [])
    except Exception as e:
        log(f"  pexels video search failed for '{query}': {e}")
        return None
    random.shuffle(vids)
    for v in vids:
        # Dec 22 (owner): good quality only - a full 1080x1920 (or sharper) portrait file, never 720x1280 blown up
        files = [f for f in v.get("video_files", []) if (f.get("height") or 0) >= 1920 and (f.get("width") or 0) < f["height"]]
        if files:
            best = min(files, key=lambda f: abs(f["height"] - 1920))
            try:
                return _download(best["link"], ".mp4", max_mb=200)
            except Exception as e:
                log(f"  pexels download failed: {e}")
    return None


def pexels_photo(query, key):
    q = urllib.parse.urlencode({"query": query, "orientation": "portrait", "per_page": 10})
    try:
        photos = _get_json(f"https://api.pexels.com/v1/search?{q}", {"Authorization": key}).get("photos", [])
    except Exception as e:
        log(f"  pexels photo search failed for '{query}': {e}")
        return None
    if not photos:
        return None
    p = random.choice(photos[:6])
    try:
        return _download(p["src"]["large2x"], ".jpg")
    except Exception:
        return None


# ---------------- Pixabay (free stock videos) ----------------
def pixabay_video(query, key, used):
    q = urllib.parse.urlencode({"key": key, "q": query[:90], "per_page": 20, "safesearch": "true"})
    try:
        hits = _get_json(f"https://pixabay.com/api/videos/?{q}").get("hits", [])
    except Exception as e:
        log(f"  pixabay search failed for '{query}': {e}")
        return None
    random.shuffle(hits)
    for h in hits:
        if h.get("id") in used:
            continue
        vids = h.get("videos", {})
        for size in ("large", "medium"):  # Dec 22 (owner): sharpest first; "small" (540p) is never used
            v = vids.get(size) or {}
            pw, ph = (v.get("width") or 0), (v.get("height") or 0)
            if v.get("url") and ((ph > pw and ph >= 1920) or (pw >= ph and pw >= 1920)) \
                    and (v.get("size") or 0) < 200 * (1 << 20):  # full-screen portrait, or a full-width card
                try:
                    path = _download(v["url"], ".mp4", max_mb=200)
                except Exception as e:
                    log(f"  pixabay download failed: {e}")
                    break
                used.add(h.get("id"))
                portrait = (v.get("height") or 0) > (v.get("width") or 1)
                return {"type": "clip", "path": path, "credit": "Video: Pixabay",
                        "fit": "full" if portrait else "card"}
    return None


# ---------------- NASA Image & Video Library (public domain) ----------------
def nasa_video(query, used):
    q = urllib.parse.urlencode({"q": query[:90], "media_type": "video"})
    try:
        items = _get_json(f"https://images-api.nasa.gov/search?{q}").get("collection", {}).get("items", [])
    except Exception as e:
        log(f"  NASA search failed for '{query}': {e}")
        return None
    items = items[:12]
    random.shuffle(items)
    for it in items:
        href = it.get("href")
        nid = (it.get("data") or [{}])[0].get("nasa_id")
        if not href or nid in used:
            continue
        try:
            assets = _get_json(href)
        except Exception:
            continue
        mp4 = [a for a in assets if isinstance(a, str) and a.lower().endswith(".mp4")]
        pick = next((a for tag in ("~mobile", "~small", "~medium") for a in mp4 if tag in a), None)
        if not pick:
            continue
        try:
            path = _download(pick.replace("http://", "https://"), ".mp4")
        except Exception as e:
            log(f"  NASA download failed: {e}")
            continue
        used.add(nid)
        return {"type": "clip", "path": path, "credit": "Video: NASA", "fit": "card", "start": 6}
    return None


# ---------------- per-scene plan ----------------
def unsplash_photos(query, limit=4):
    """Beautiful free photos from Unsplash (GitHub secret UNSPLASH_ACCESS_KEY), credited to the photographer."""
    key = os.environ.get("UNSPLASH_ACCESS_KEY", "").strip()
    if not key:
        return []
    hdr = {"Authorization": f"Client-ID {key}", "Accept-Version": "v1"}
    q = urllib.parse.urlencode({"query": query, "orientation": "portrait", "per_page": limit, "content_filter": "high"})
    try:
        res = _get_json(f"https://api.unsplash.com/search/photos?{q}", hdr).get("results", [])
    except Exception as e:
        log(f"  unsplash search failed for '{query}': {e}")
        return []
    out = []
    for p in res:
        raw = (p.get("urls") or {}).get("raw")
        if not raw:
            continue
        name = ((p.get("user") or {}).get("name") or "Unsplash")[:40]
        out.append({"url": raw + "&w=1080&h=1920&fit=crop&crop=entropy&q=85&fm=jpg", "credit": f"Photo: {name} · Unsplash",
                    "track": (p.get("links") or {}).get("download_location"), "hdr": hdr})
    return out


def _proof_insets(script, scenes, cfg):
    """A small framed reference picture in the corner over the 3D art on some shots (e.g. 'The real Lake Hillier').
    Owner, Dec 29 (P3): only VERIFIED pictures (lead image of the subject's own Wikipedia article, free licence,
    vision-confirmed identity) and labelled by kind (photo / record / diagram / visualisation / illustration).
    No keyword stock photos and no AI images are ever shown as references. Nothing verified -> no inset."""
    if not cfg.get("proof_insets", True) or cfg.get("reference_mode", "dryrun") == "off":
        return
    insets = []
    for title in (script.get("wiki") or [])[:3]:
        ref = reference_image(title, cfg, probe=True)
        if ref:
            insets.append({"path": ref["path"], "kind": ref["kind"], "subject": ref["subject"],
                           "caption": reference_label(ref["kind"], ref["subject"], "en"),
                           "credit": ref["credit"][:60], "license": ref["license"], "source": ref["source"],
                           "attribution": ref["attribution"], "verified": True})
    if cfg.get("reference_mode", "dryrun") == "dryrun":
        log(f"  reference dry run: {len(insets)} verified (not shown): " + "; ".join(f"{i['subject']}={i['kind']}" for i in insets))
        return
    slots = [k for k, sc in enumerate(scenes) if k > 0 and sc.get("media") and sc["media"].get("ai")]
    for j, k in enumerate(slots[1::3][:len(insets)]):  # about every third AI shot, never the hook
        scenes[k]["media"] = dict(scenes[k]["media"], inset=insets[j])
    if insets:
        log(f"  reference pictures: {len(insets)} verified inset(s) added")


PICTURE_WAIT = False  # set when a video had to wait for on-topic pictures (cloud.make reschedules it)


class PictureWait(RuntimeError):
    pass


def _real_clips(script, scenes, cfg, only_missing=False):
    """Dec 16 test (owner's yes): REAL footage of the creature for every shot instead of AI pictures - the real-clip eel
    Short got 912 views, the AI-picture one on the same eel 7. Free stock clips (Pexels/Pixabay), each one picked by
    LOOKING at it (fal.ai vision, about $0.001 a shot = about 1 cent a Short; Dec 16: the free Gemini vision was busy
    or out of quota for 20+ minutes and would also use up the free quota the scripts need) so it shows the line.
    Returns False (-> AI pictures as before) when fewer than 3 of 4 shots found a fitting clip."""
    import tempfile
    from . import real_shorts
    lines = [script.get("hook", ""), *(script.get("body") or []), script.get("cta", ""),
             *([script["outro"]] if script.get("outro") else [])]
    visuals = script.get("visuals") or []
    animal = str(script.get("animal") or (script.get("keywords") or [script.get("theme", "animal")])[0]).strip()
    tmp, used, found = tempfile.mkdtemp(prefix="realclip_"), set(), {}
    for k, sc in enumerate(scenes):
        i = sc.get("i", k)
        if only_missing and sc.get("media"):  # an AI picture is already there
            continue
        if i in found:  # a long line split into 2 scenes: the same clip, later in it
            sc["media"] = dict(found[i], start=found[i].get("start", 0) + 3.0)
            continue
        line = lines[i] if i < len(lines) else lines[-1]
        q = [x for x in [visuals[i] if i < len(visuals) else "", animal, f"{animal} close up"] if x]
        try:
            c = real_shorts._pick_real(cfg, animal, line, q, used, gemini_ok=False)
        except Exception as e:
            log(f"  real clip search failed: {str(e)[:120]}")
            c = None
        if not c:
            continue
        try:
            path = real_shorts._get(c["url"], os.path.join(tmp, f"{c['id']}.mp4"))
        except Exception as e:
            log(f"  real clip download failed: {str(e)[:120]}")
            continue
        used.add(c["id"])
        sc["media"] = found[i] = {"type": "clip", "path": path, "credit": "", "id": c["id"]}
        log(f"  shot {k}: real clip {c['id']} ({c.get('why', '')})")
    have = sum(1 for sc in scenes if sc.get("media"))
    if only_missing:
        return have > 0
    if have * 4 < len(scenes) * 3:
        log(f"  real clips: only {have}/{len(scenes)} shots found - using AI pictures instead")
        for sc in scenes:
            sc["media"] = None
        script["visual_mode"] = "ai"
        return False
    pool = [sc["media"] for sc in scenes if sc.get("media")]
    for k, sc in enumerate(scenes):
        if not sc.get("media"):
            sc["media"] = dict(pool[k % len(pool)], start=2.0)
    log(f"  media: {have}/{len(scenes)} shots are real footage of the {animal}")
    return True


def plan(script, scenes, cfg, seed):
    """Attach real visuals to scenes (sets scene["media"]). Hook gets the strongest image."""
    rng = random.Random(seed)
    n = len(scenes)
    for sc in scenes:
        sc["media"] = None
    own = glob.glob(os.path.join(ASSETS, "footage", "*.mp4")) + glob.glob(os.path.join(ASSETS, "footage", "*.mov"))
    key = cfg.get("pexels_api_key", "").strip()
    visuals = script.get("visuals") or []
    keywords = script.get("keywords") or [script.get("theme", "nature")]
    if script.get("visual_mode") == "real" and _real_clips(script, scenes, cfg):
        _proof_insets(script, scenes, cfg)
        return scenes
    # 3D-explainer look: an AI-generated 3D-render picture for every shot; real photos/footage
    # only fill the shots where the AI art failed
    if cfg.get("ai_visuals", True):
        try:
            import tempfile
            from . import aiart
            aiart.plan(script, scenes, cfg, seed, tempfile.mkdtemp(prefix="art_"))
        except Exception as e:
            log(f"  AI art skipped: {e}")
    targets = [k for k in range(n) if not scenes[k]["media"]]
    _proof_insets(script, scenes, cfg)
    if not targets:
        log(f"  media: all {n} shots are AI 3D art")
        return scenes
    # Dec 16 (owner): NEVER off-topic pictures. The old fallback (unchecked stock photos/clips found by keyword, e.g.
    # snowy mountains in a cave Short) is gone. Shots the AI art could not make get real footage of the animal that a
    # vision check confirmed; otherwise on-topic shots are shown again (another move/crop); otherwise the video WAITS.
    global PICTURE_WAIT
    if script.get("animal") or script.get("theme") in ("animals", "ocean"):
        try:
            _real_clips(script, scenes, cfg, only_missing=True)
        except Exception as e:
            log(f"  checked real footage failed: {str(e)[:120]}")
    pool = [sc["media"] for sc in scenes if sc["media"]]
    missing = [k for k in range(n) if not scenes[k]["media"]]
    if missing and len(pool) * 2 >= n:  # at least half the shots are on-topic: re-use them
        for j, k in enumerate(missing):
            scenes[k]["media"] = dict(pool[j % len(pool)], start=float(pool[j % len(pool)].get("start", 0)) + 2.0)
        missing = []
    if missing:
        PICTURE_WAIT = True
        raise PictureWait(f"only {len(pool)} of {n} shots have on-topic pictures (free AI pictures used up, "
                          f"no checked footage) - waiting instead of using off-topic pictures")
    log(f"  media: {n - len(targets)} AI pictures + {len(targets)} shots filled with checked footage or re-used on-topic shots")
    return scenes
