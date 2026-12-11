r"""
2D 탐지 결과(<부재>_cracks.json)를 메모리를 아껴 읽기 (2026-11-16)

사진 1,500장 분량이면 이 파일은 1.5 GB 쯤이고, json.load 로 통째로 읽으면 균열 중심선(skeleton_px = [x, y] 목록)이 파이썬 객체로
약 29 GB 가 된다 (후천교 P2 하행 전체 1,546장에서 탐지 프로세스가 그만큼 씀 - 사진 한 장에 약 19 MB). 16 GB PC 에서는 못 읽는다.
여기서는 파일을 조금씩 읽어 사진 한 장씩 풀고(JSONDecoder.raw_decode), 중심선은 정수 배열(np.int32, 한 점 8바이트)로 바꿔 준다.

  data = cracks_io.load(path)          # {"summary": dict, "photos": 한 장씩 읽는 목록} - json.load 결과와 같은 모양
  for ph in data["photos"]: ...        # 돌 때마다 파일을 처음부터 다시 읽음 (한 번에 한 장만 메모리에)
  for ph in cracks_io.iter_photos(path, keep_skeleton=False): ...   # 중심선·폭 곡선이 필요 없으면 버리고 읽음 (더 가벼움)

- 파일은 crack_pipeline.py 가 쓰는 모양: {"summary": {...}, "photos": [{...}, ...]} (키 순서는 상관없고 summary 가 없어도 됨)
- skeleton_px 는 (N, 2) 정수 배열로 온다. np.array(c["skeleton_px"], float) 처럼 쓰는 코드는 그대로 된다.
  다시 json 으로 쓰려면 json.dump(..., default=cracks_io.to_json) 을 쓴다.
"""
import json
from pathlib import Path

import numpy as np

CHUNK = 1 << 22  # 한 번에 읽는 글자 수 (4백만) - 사진 한 장 분량(1~수 MB)보다 조금 큼
_WS = " \t\r\n"


def to_json(o):
    """json.dump 의 default: 배열을 목록으로."""
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    raise TypeError(f"json 으로 못 바꾸는 값: {type(o).__name__}")


def _hook(keep_skeleton):
    def hook(d):
        sk = d.get("skeleton_px")
        if sk is not None:
            if keep_skeleton:
                a = np.asarray(sk)
                d["skeleton_px"] = (a.astype(np.int32) if a.dtype.kind in "iu" else a.astype(float)).reshape(-1, 2)  # 픽셀 좌표는 정수 (소수가 있으면 그대로)
            else:
                del d["skeleton_px"]
                d.pop("wcurve", None)
        return d
    return hook


class _Reader:
    """파일을 조금씩 읽으며 JSON 값을 하나씩 푼다."""

    def __init__(self, path, keep_skeleton, chunk=None):
        self.f = open(path, encoding="utf-8")
        self.chunk = chunk or CHUNK
        self.dec = json.JSONDecoder(object_hook=_hook(keep_skeleton))
        self.buf, self.pos = self.f.read(self.chunk), 0

    def close(self):
        self.f.close()

    def _more(self):
        more = self.f.read(self.chunk)
        if not more:
            return False
        self.buf, self.pos = self.buf[self.pos:] + more, 0
        return True

    def skip(self, chars=_WS):
        """chars 에 든 글자를 건너뛰고 다음 글자를 돌려줌 (파일 끝이면 '')."""
        while True:
            while self.pos < len(self.buf) and self.buf[self.pos] in chars:
                self.pos += 1
            if self.pos < len(self.buf):
                return self.buf[self.pos]
            if not self._more():
                return ""

    def find(self, token):
        """token 이 나올 때까지 읽어 그 뒤로 옮김."""
        while True:
            i = self.buf.find(token, self.pos)
            if i >= 0:
                self.pos = i + len(token)
                return
            keep = max(len(self.buf) - len(token), self.pos)  # 토큰이 조각 경계에 걸릴 수 있어 끝부분은 남김
            self.pos = keep
            if not self._more():
                raise ValueError(f"'{token}' 를 찾지 못함 - crack_pipeline 결과 파일이 아닌 것 같음")

    def value(self):
        """지금 자리의 JSON 값 하나."""
        self.skip()
        while True:
            try:
                obj, end = self.dec.raw_decode(self.buf, self.pos)
                if end >= len(self.buf) and self._more():  # 값이 조각 끝에서 잘렸을 수 있음(숫자 등) -> 더 읽고 다시
                    continue
                self.pos = end
                return obj
            except json.JSONDecodeError:
                if not self._more():
                    raise


def _walk(path, keep_skeleton, chunk, want):
    """맨 바깥 객체의 키를 차례로 읽음: want == "photos" 면 사진 항목을 하나씩, 아니면 그 키의 값 하나를 내놓고 끝.
    키 순서는 상관없다 (summary 가 없거나 photos 뒤에 있어도 됨 - 그때는 사진을 읽으면서 버림)."""
    r = _Reader(path, keep_skeleton, chunk)
    try:
        r.find("{")
        while True:
            ch = r.skip(_WS + ",")
            if ch in ("}", ""):
                return
            key = r.value()
            r.find(":")
            if key == "photos":
                r.find("[")
                while True:
                    ch = r.skip(_WS + ",")
                    if ch in ("]", ""):
                        break
                    item = r.value()
                    if want == "photos":
                        yield item
                r.find("]")
                if want == "photos":
                    return
            else:
                v = r.value()
                if want == key:
                    yield v
                    return
    finally:
        r.close()


def read_summary(path):
    """결과 파일의 summary (없으면 빈 dict)."""
    return next(_walk(path, False, None, "summary"), {})


def iter_photos(path, keep_skeleton=True, chunk=None):
    """사진 항목을 하나씩 (한 번에 한 장만 메모리에)."""
    return _walk(path, keep_skeleton, chunk, "photos")


class Photos:
    """data["photos"] 자리에 놓는 목록 흉내: for 로 돌 때마다 파일을 다시 읽는다. [0], len(), bool() 만 따로 지원."""

    def __init__(self, path, keep_skeleton=True):
        self.path, self.keep = Path(path), keep_skeleton
        self._first, self._n = None, None

    def __iter__(self):
        n = 0
        for ph in iter_photos(self.path, self.keep):
            n += 1
            yield ph
        self._n = n

    def __getitem__(self, i):
        if i != 0:
            raise IndexError("cracks_io.Photos 는 [0] 만 바로 읽습니다 - 나머지는 for 로 도세요")
        if self._first is None:
            self._first = next(iter_photos(self.path, False), None)
            if self._first is None:
                raise IndexError("사진 항목이 없음")
        return self._first

    def __bool__(self):
        try:
            self[0]
            return True
        except IndexError:
            return False

    def __len__(self):
        if self._n is None:
            self._n = sum(1 for _ in iter_photos(self.path, False))
        return self._n


def load(path, keep_skeleton=True):
    """json.load 와 같은 모양으로: {"summary": dict, "photos": Photos}."""
    return {"summary": read_summary(path), "photos": Photos(path, keep_skeleton)}
