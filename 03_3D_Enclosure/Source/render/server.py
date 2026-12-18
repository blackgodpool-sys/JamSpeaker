import base64, http.server, os, sys, urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)


class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def do_POST(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        name = os.path.basename(q["name"][0])
        data = self.rfile.read(int(self.headers["Content-Length"])).decode()
        png = base64.b64decode(data.split(",", 1)[1])
        with open(os.path.join(OUT, name), "wb") as f:
            f.write(png)
        print("saved", name, len(png), flush=True)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")


http.server.ThreadingHTTPServer(("127.0.0.1", 8765), H).serve_forever()
