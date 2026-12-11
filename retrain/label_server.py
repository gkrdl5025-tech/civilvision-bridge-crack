"""검수 화면 서버: retrain/data/<묶음>/ 의 타일을 보여 주고, 판정을 그 묶음의 labels.json 에 저장.

  python retrain/label_server.py [묶음이름] [포트]     (보통은 python retrain/loop.py label)

'아님'의 종류 (11/17): 검수 화면에서 아님을 '곧은 이음·거푸집선'(joint) / '모서리·경계'(edge) / '그 밖'(other) 로 나눠 누르면 그 종류를
labels_kind.json ({타일: "joint"|"edge"|"other"|null}) 에 따로 저장한다. labels.json 은 예전 그대로 yes/no/skip 만 담아서 판정을 읽는
다른 도구(재학습·주요 균열 이어받기·팀 검수 합치기)는 그대로 돈다. 아님이 아닌 판정으로 바꾸면 종류는 null 로 지운다.

보는 순서 (11/19): retrain/queue/<묶음>.json 이 있으면 검수 화면이 그 순서로 보여 준다. 묶음 폴더(tiles.json·labels.json·set.json)는
건드리지 않으므로 판정은 원래 묶음에 쌓이고 시험용(split)·이어받기·팀 합치기는 그대로다. 예전에는 tiles.json 순서(묶음을 만들 때
섞은 순서)로만 보여 주고 loop.py label 이 이름 순 마지막 묶음(r14)을 열어, 사람 확인이 하나도 없는 P2 상행·교량부(r13)를 먼저 볼
방법이 없었다 (인사팀 수습 평가, modeling-data-curator 대기열 계획 방법 A).
  {"출처": ..., "items": [{"id": "t0129", "rank": 1, "round": 1, "block": 1, "label": "1차 세션 1"}, ...]}
  rank = 묶음을 넘나드는 전체 순위, round = 차수 (먼저 볼 200장 = 1차), block = 한 번에 이어서 볼 몫의 차례 (묶음 하나 안),
  label = 화면에 보일 몫 이름. 큐에 없는 타일은 뒤에 원래 순서로.
한 서버가 다른 묶음도 /s/<묶음>/label.html 로 보여 준다: 한 몫을 다 보면 화면이 다음 몫이 있는 묶음으로 넘어가자고 알려 준다.
검수 화면 판 (11/27): 디자인을 바꿨다가 사용자가 '전부 이상하다'고 해서 기본(/label.html)은 바꾸기 전 화면으로 되돌렸다.
바꾸기 전 화면은 /label_old.html, 합친 디자인은 /label_new.html 로도 열린다 (다른 묶음은 /s/<묶음>/...). 판정 저장·키는 모두 같고,
다음 묶음으로 넘어가는 단추만 각자 자기 판에 머물게 고쳤다.
"""
import json
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent
QUEUE = ROOT / "queue"
OLD_PAGE = ROOT / "label_이전화면_20261127.html"  # 디자인 바꾸기 전 검수 화면 (/label_old.html)
NEW_PAGE = ROOT / "label_새화면_20261127.html"  # 합친 디자인 검수 화면 (/label_new.html, 기본에서 내림)


# 12/1 배관·철물(metal: 배수관·점검통로 같은 콘크리트가 아닌 것), 얼룩·물자국·백태(stain) 추가 - 사용자 '이런 파이프에 난 건 균열이 아니잖아'
KINDS = ("joint", "edge", "other", "metal", "stain")


def _jload(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def read_queue(name, queue_dir=QUEUE):
    """묶음 name 의 보는 순서 항목 목록 (block, rank 순). 파일이 없거나 읽을 수 없으면 []."""
    q = _jload(Path(queue_dir) / f"{name}.json", {})
    items = [it for it in (q.get("items") or []) if isinstance(it, dict) and it.get("id")] if isinstance(q, dict) else []
    return sorted(items, key=lambda it: (it.get("block", 1e9), it.get("rank", 1e9)))


def queue_left(data, queue_dir=QUEUE):
    """묶음마다 아직 판정 안 된 보는 순서 항목 {묶음 이름: [항목, ...]} (그 묶음에 실제로 있는 타일만, block·rank 순)."""
    out = {}
    qd = Path(queue_dir)
    for p in sorted(qd.glob("*.json")) if qd.is_dir() else []:
        d = Path(data) / p.stem
        if not (d / "tiles.json").exists():
            continue
        lab = _jload(d / "labels.json", {})
        ids = {t["id"] for t in _jload(d / "tiles.json", [])}
        left = [it for it in read_queue(p.stem, qd) if it["id"] in ids and it["id"] not in lab]
        if left:
            out[p.stem] = left
    return out


def pick_set(data, queue_dir=QUEUE):
    """보는 순서에서 가장 먼저 볼 판정 안 된 타일이 든 묶음 폴더 (없으면 None). loop.py label 이 묶음을 정하지 않았을 때."""
    left = queue_left(data, queue_dir)
    if not left:
        return None
    name = min(left, key=lambda n: (left[n][0].get("block", 1e9), left[n][0].get("rank", 1e9)))
    return Path(data) / name


def queue_info(d, data, queue_dir=QUEUE, can_train=False):
    """검수 화면에 줄 보는 순서: 이 묶음의 항목, 다른 묶음마다 다음에 볼 몫과 차수별 남은 수, 화면에서 학습을 시작할 수 있는지."""
    others = []
    for name, left in queue_left(data, queue_dir).items():
        if name == d.name:
            continue
        rounds = {}
        for it in left:
            rounds[str(it.get("round"))] = rounds.get(str(it.get("round")), 0) + 1
        first = left[0]
        others.append({"set": name, "block": first.get("block"), "label": first.get("label"), "round": first.get("round"),
                       "left": len(left), "rounds": rounds})
    return {"items": read_queue(d.name, queue_dir), "others": others, "train": bool(can_train)}


def make_handler(set_dir, on_train=None, queue_dir=None):
    """set_dir = 처음 보여 줄 묶음. 같은 retrain/data 의 다른 묶음은 /s/<묶음>/... 로.
    on_train: 화면의 '지금 학습·평가' 단추 (POST train) 를 눌렀을 때 부를 함수 (loop.py label --train-when-done). 없으면 단추를 안 보임."""
    set_dir = Path(set_dir)
    data = set_dir.parent
    queue_dir = Path(queue_dir) if queue_dir else QUEUE

    def merge(path, data_in, ok=lambda v: True):
        """저장된 값에 합친다: 검수 탭이 둘 열려 있어도 서로 지우지 않게 (판정은 바꿀 수만 있고 지우지는 않음).
        값이 null 이면 그 항목을 지운다 (아님의 종류: 다른 판정으로 바꿨을 때)."""
        old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        for k, v in data_in.items():
            if v is None:
                old.pop(k, None)
            elif ok(v):
                old[k] = v
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(old, ensure_ascii=False, indent=0), encoding="utf-8")
        tmp.replace(path)  # 반쯤 쓴 파일을 다른 도구가 읽지 않게

    def route(raw):
        """요청 경로 -> (묶음 폴더, 묶음 안 경로). /s/<묶음>/... 은 그 묶음, 나머지는 처음 연 묶음.
        없는 묶음·이상한 이름이면 (None, None), '/s/<묶음>' 처럼 끝 / 가 없으면 (폴더, None) - 끝에 / 를 붙여 다시 부르게."""
        path = unquote(raw.split("?")[0].split("#")[0])
        if not path.startswith("/s/"):
            return set_dir, path
        name, slash, rest = path[3:].partition("/")
        d = data / name
        if not name or name != Path(name).name or name.startswith(".") or not (d / "tiles.json").exists():
            return None, None
        return d, ("/" + rest) if slash else None

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(set_dir), **kw)

        def send_bytes(self, body, ctype):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            d, path = route(self.path)
            if d is None:
                self.send_error(404)
                return
            if path is None:
                self.send_response(301)
                self.send_header("Location", self.path.split("?")[0] + "/")
                self.end_headers()
                return
            labels_path, kinds_path = d / "labels.json", d / "labels_kind.json"
            if path in ("/", "/label.html"):
                self.send_bytes((ROOT / "label.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/label_old.html" and OLD_PAGE.exists():  # 이전 검수 화면 (11/27 디자인 바꾸기 전)
                self.send_bytes(OLD_PAGE.read_bytes(), "text/html; charset=utf-8")
            elif path == "/label_new.html" and NEW_PAGE.exists():  # 합친 디자인 검수 화면 (11/27, 기본에서 내림)
                self.send_bytes(NEW_PAGE.read_bytes(), "text/html; charset=utf-8")
            elif path == "/labels":
                self.send_bytes(labels_path.read_bytes() if labels_path.exists() else b"{}", "application/json")
            elif path == "/kinds":
                self.send_bytes(kinds_path.read_bytes() if kinds_path.exists() else b"{}", "application/json")
            elif path == "/queue":
                body = json.dumps(queue_info(d, data, queue_dir, on_train is not None), ensure_ascii=False)
                self.send_bytes(body.encode("utf-8"), "application/json")
            else:  # 타일 그림·tiles.json·set.json: 그 묶음 폴더에서 (요청마다 폴더를 다시 정함 - 연결을 이어 쓸 때도)
                self.directory, self.path = str(d), path
                super().do_GET()

        def do_POST(self):
            d, path = route(self.path)
            if d is None or path not in ("/labels", "/kinds", "/train"):
                self.send_error(404)
                return
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else b"{}"
            if path == "/train":
                if on_train is None:
                    self.send_error(404)
                    return
                on_train()
            else:
                data_in = json.loads(body)
                if path == "/labels":
                    merge(d / "labels.json", data_in)
                else:  # 아님의 종류: 정한 값만 받고, null 은 지움
                    merge(d / "labels_kind.json", data_in, lambda v: v in KINDS)
            self.send_response(204)
            self.end_headers()

        def log_message(self, *a):
            pass

    return Handler


def serve(set_dir, port=8766):
    set_dir = Path(set_dir)
    print(f"http://localhost:{port}/label.html  ({set_dir.name})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), make_handler(set_dir)).serve_forever()


if __name__ == "__main__":
    sets = sorted(d for d in (ROOT / "data").iterdir() if (d / "tiles.json").exists())
    name = sys.argv[1] if len(sys.argv) > 1 else sets[-1].name
    serve(ROOT / "data" / name, int(sys.argv[2]) if len(sys.argv) > 2 else 8766)
