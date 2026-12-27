#!/usr/bin/env python3
"""FitFirst server — Python stdlib only.

Default path needs NO external API and NO photo: POST /api/preview
renders a parametric, to-scale fit schematic (fitfirst/preview.py) for
the recommended vs runner-up size. The Clothsy photo try-on client is
retained only as an optional, mock-tested extra: no live key was ever
obtained for this entry, that login path was abandoned by the entrant
and must not be retried, and nothing in the core flow depends on it.
Without a key /api/tryon returns a labelled schematic, never a fake
AI result.

Run: python3 app.py [port]
"""
import base64, binascii, html, json, os, re, sys, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from fitfirst.catalog import CATALOG
from fitfirst.engine import recommend, rank_garments
from fitfirst.clothsy import Clothsy, ClothsyError, validate_image
from fitfirst.chart_import import parse_chart_csv, validate_garment
from fitfirst.preview import preview
from fitfirst.store import SessionStore

ROOT = Path(__file__).parent
KEY = os.environ.get("CLOTHSY_API_KEY", "").strip()
MAX_TRYONS_PER_SESSION = 3  # credit guard: free tier is 20 credits total
# In-memory by default; FITFIRST_STATE_DB=/path/state.sqlite3 makes the
# credit cap + idempotency survive restarts on a hosted deployment.
_store = SessionStore(os.environ.get("FITFIRST_STATE_DB") or None)


def demo_preview(title: str) -> str:
    safe = html.escape(str(title)[:48])
    svg = f"""<svg xmlns='http://www.w3.org/2000/svg' width='640' height='800'>
<rect width='640' height='800' fill='#f3ede4'/><circle cx='320' cy='190' r='70' fill='#d9c7a7'/>
<path d='M190 800 L230 330 Q320 270 410 330 L450 800 Z' fill='#7a8b6f'/>
<text x='320' y='740' font-family='sans-serif' font-size='26' text-anchor='middle' fill='#333'>
DEMO schematic — not an AI try-on</text>
<text x='320' y='775' font-family='sans-serif' font-size='20' text-anchor='middle' fill='#666'>
{safe}</text></svg>"""
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # keep demo logs clean; never log keys/bodies
        pass

    def _send(self, code, body, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj).encode(), "application/json")

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ValueError("bad Content-Length") from None
        if n < 0 or n > 12 * 1024 * 1024:
            raise ValueError("request too large")
        try:
            req = json.loads(self.rfile.read(n) or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ValueError("body must be JSON") from None
        if not isinstance(req, dict):
            raise ValueError("body must be a JSON object")
        return req

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._send(200, (ROOT / "static" / "index.html").read_bytes(),
                       "text/html; charset=utf-8")
        elif path == "/api/health":
            self._json(200, {"ok": True, "mode": "live" if KEY else "demo",
                             "preview": "local-parametric (no API key, "
                                        "no photo)",
                             "garments": len(CATALOG),
                             "tryon_cap_per_session": MAX_TRYONS_PER_SESSION,
                             "state_persistent": _store.persistent})
        elif path == "/api/catalog":
            self._json(200, {"garments": CATALOG, "sample_data": True})
        elif path.startswith("/api/tryon/"):
            if not KEY:
                return self._json(400, {"error": "demo mode has no pending try-ons"})
            tryon_id = path.rsplit("/", 1)[1]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", tryon_id):
                return self._json(400, {"error": "bad try-on id"})
            try:
                self._json(200, Clothsy(KEY).poll(tryon_id))
            except ClothsyError as e:
                self._json(e.status, {"error": str(e), "code": e.code})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        try:
            req = self._body()
            if path == "/api/import-chart":
                garment, warnings = parse_chart_csv(
                    req.get("csv"), unit=req.get("unit", "cm"),
                    title=req.get("title", "Imported garment"),
                    closure=req.get("closure", "pullover"),
                    stretch_pct=req.get("stretch_pct", 0),
                    sensory=req.get("sensory"),
                    seated_friendly=req.get("seated_friendly", False))
                return self._json(200, {"garment": garment,
                                        "warnings": warnings,
                                        "sample_data": False})
            if path == "/api/recommend":
                if req.get("custom_garment") is not None:
                    # Retailer-imported chart echoed by the browser:
                    # re-validate server-side, never trust the echo.
                    garment, warnings = validate_garment(req["custom_garment"])
                    out = recommend(req.get("measurements"), garment,
                                    req.get("prefs", {}))
                    out["chart_warnings"] = warnings
                    out["sample_data"] = False
                    return self._json(200, out)
                garment = next((g for g in CATALOG
                                if g["id"] == req.get("garment_id")), None)
                if garment is None:
                    raise ValueError("unknown garment_id")
                return self._json(200, recommend(req.get("measurements"),
                                                 garment, req.get("prefs", {})))
            if path == "/api/rank":
                return self._json(200, {
                    "ranked": rank_garments(req.get("measurements"), CATALOG,
                                            req.get("prefs", {})),
                    "sample_data": True,
                    "weights": {"fit": 0.55, "low_return_risk": 0.25,
                                "accessibility": 0.20}})
            if path == "/api/preview":
                # Parametric fit schematic: no photo, no external API.
                if req.get("custom_garment") is not None:
                    garment, warnings = validate_garment(req["custom_garment"])
                    out = preview(req.get("measurements"), garment,
                                  req.get("prefs", {}),
                                  compare=req.get("compare", True))
                    out["chart_warnings"] = warnings
                    out["sample_data"] = False
                    return self._json(200, out)
                garment = next((g for g in CATALOG
                                if g["id"] == req.get("garment_id")), None)
                if garment is None:
                    raise ValueError("unknown garment_id")
                out = preview(req.get("measurements"), garment,
                              req.get("prefs", {}),
                              compare=req.get("compare", True))
                out["sample_data"] = True
                return self._json(200, out)
            if path == "/api/tryon":
                return self._tryon(req)
            self._json(404, {"error": "not found"})
        except ValueError as e:
            self._json(400, {"error": str(e)})
        except ClothsyError as e:
            self._json(e.status, {"error": str(e), "code": e.code})

    def _tryon(self, req):
        if not req.get("consent_adult"):
            return self._json(403, {"error": "confirm the person is an adult who "
                                             "consented to this try-on",
                                    "code": "CONSENT_REQUIRED"})
        garment = next((g for g in CATALOG if g["id"] == req.get("garment_id")), None)
        title = garment["title"] if garment else str(req.get("title", "garment"))
        try:
            person = base64.b64decode(req.get("person_image_b64", ""), validate=True)
            garment_img = base64.b64decode(req.get("garment_image_b64", ""), validate=True)
        except (binascii.Error, ValueError, TypeError):
            return self._json(400, {"error": "images must be base64 JPEG/PNG"})
        validate_image(person)
        validate_image(garment_img)
        session = str(req.get("session", "anon"))[:64]
        idem = str(req.get("idempotency_key") or "")[:128]
        replay = _store.replay(session, idem)
        if replay is not None:
            return self._json(replay[0], replay[1])
        if _store.count(session) >= MAX_TRYONS_PER_SESSION:
            return self._json(429, {"error": f"session cap {MAX_TRYONS_PER_SESSION} "
                                             "try-ons (protects free credits)"})
        # Count only after success: a rejected upload / failed create must
        # not burn the shopper's session cap (uploads are free; the credit
        # is spent per finished try-on).
        if not KEY:
            code, payload = 200, {"status": "success", "mode": "demo",
                                  "resultUrl": demo_preview(title),
                                  "label": "DEMO schematic — set CLOTHSY_API_KEY "
                                           "for a real AI-generated try-on"}
        else:
            client = Clothsy(KEY)
            pid = client.upload(person, "person.jpg")
            gid = client.upload(garment_img, "garment.jpg")
            created = client.create_tryon(pid, gid, title, idem or None)
            code, payload = 202, {**created, "mode": "live",
                                  "label": "AI-generated try-on preview"}
        _store.increment(session)
        _store.remember(session, idem, code, payload)
        self._json(code, payload)


def bind_address(argv=None, env=None):
    """(host, port) for serving. Local default stays loopback-only;
    a hosted deployment sets HOST=0.0.0.0 and PORT (platform-assigned).
    An explicit CLI port still wins for local runs."""
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    host = env.get("HOST", "127.0.0.1").strip() or "127.0.0.1"
    raw_port = argv[0] if argv else env.get("PORT", "8000")
    try:
        port = int(raw_port)
    except (TypeError, ValueError):
        raise ValueError(f"port must be an integer, got {raw_port!r}") from None
    if not (0 < port < 65536):
        raise ValueError(f"port out of range: {port}")
    return host, port


if __name__ == "__main__":
    host, port = bind_address()
    print(f"FitFirst on http://{host}:{port}  mode={'live' if KEY else 'demo'}")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
