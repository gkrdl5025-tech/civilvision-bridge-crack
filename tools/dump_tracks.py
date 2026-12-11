"""OpenSfM 트랙 파일(tracks.csv - 이진 형식)에서 관측을 꺼내 npz 로 저장 (2026-11-17)

ODM 의 파이썬으로 실행해야 한다 (opensfm 모듈이 거기에만 있음). piece_align.observations() 가 SfM 폴더에 복사해서 부른다.
  python dump_tracks.py <tracks.csv> <observations.npz>
저장: shots (사진 이름), shot (관측 -> 사진 번호), track (관측 -> 트랙 번호 = reconstruction.json 의 점 id), xy (사진 정규 좌표)
"""
import sys

import numpy as np
from opensfm import pymap

tm = pymap.TracksManager.instanciate_from_file(sys.argv[1])
shots = sorted(tm.get_shot_ids())
si, ti, xy = [], [], []
for k, s in enumerate(shots):
    for t, o in tm.get_shot_observations(s).items():
        si.append(k)
        ti.append(t)
        xy.append((o.point[0], o.point[1]))
try:
    track = np.array([int(t) for t in ti], np.int64)
except ValueError:
    track = np.array(ti, dtype=str)
np.savez_compressed(sys.argv[2], shots=np.array(shots, dtype=str), shot=np.array(si, np.int32), track=track, xy=np.array(xy, np.float32))
print("observations:", len(si), "shots:", len(shots), "tracks:", len(set(ti)))
